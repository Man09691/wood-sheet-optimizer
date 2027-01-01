"""Phase 2 TDD tests for independent 0.005 mm Shapely + STRtree validator."""

from __future__ import annotations

from pathlib import Path
import pytest

from shapely.geometry import box

from backend.engine.orchestrator import run_nesting_job
from backend.engine.preflight import run_preflight
from backend.engine.validator import transform_shapely_polygon, validate_and_enrich_solution
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NestJobRequest,
    Placement,
    SheetResult,
    StockSheet,
)


def test_validator_uses_0005mm_curves_and_blocks_tampering(windows_arial_bold: Path) -> None:
    o_part = extract_char_parts(windows_arial_bold, "O", cap_height_mm=300.0, quantity=2)[0]
    i_part = extract_char_parts(windows_arial_bold, "I", cap_height_mm=80.0, quantity=1)[0]

    machine = MachineSettings(
        preset="cnc_router",
        bed_width_mm=2500.0,
        bed_height_mm=1300.0,
        bit_diameter_mm=6.0,
        clearance_mm=8.0,
        margin_mm=15.0,
        small_part_threshold_cm2=300.0,
    )
    material = MaterialSettings(
        preset="plywood_grain",
        thickness_mm=18.0,
        allowed_rotations_deg=[0, 180],
    )
    stock = StockSheet(
        sheet_id="s1",
        name="Full",
        width_mm=2440.0,
        height_mm=1220.0,
        quantity=1,
        grain_axis="X",
    )
    preflight = run_preflight([o_part, i_part], [stock], machine, material, unit_confirmed=True)

    # 1. Valid placement: O1 at (15, 15), O2 at (15 + o_part.width + 8.1, 15), I inside O1's hole
    # O center is roughly (w/2, h/2); I is ~16x80 mm
    i_x = 15.0 + (o_part.width_mm - i_part.width_mm) / 2.0
    i_y = 15.0 + (o_part.height_mm - i_part.height_mm) / 2.0
    valid_sheet = SheetResult(
        sheet_index=0,
        stock_sheet_id="s1",
        sheet_name="Full",
        is_offcut=False,
        grain_axis="X",
        width_mm=2440.0,
        height_mm=1220.0,
        margin_mm=15.0,
        used_length_x_mm=15.0 + o_part.width_mm * 2 + 8.1,
        gross_utilization_pct=5.0,
        net_utilization_pct=5.0,
        waste_pct=95.0,
        largest_offcut_w_mm=1800.0,
        largest_offcut_h_mm=1190.0,
        placements=[
            Placement(
                instance_id="O_01",
                part_id=o_part.part_id,
                label="O",
                sheet_index=0,
                x_mm=15.0,
                y_mm=15.0,
                angle_deg=0,
                mirror=False,
                containment_depth=0,
            ),
            Placement(
                instance_id="O_02",
                part_id=o_part.part_id,
                label="O",
                sheet_index=0,
                x_mm=15.0 + o_part.width_mm + 8.1,
                y_mm=15.0,
                angle_deg=0,
                mirror=False,
                containment_depth=0,
            ),
            Placement(
                instance_id="I_01",
                part_id=i_part.part_id,
                label="I",
                sheet_index=0,
                x_mm=i_x,
                y_mm=i_y,
                angle_deg=0,
                mirror=False,
                containment_depth=0,
            ),
        ],
    )

    enriched, report, warnings = validate_and_enrich_solution(
        parts=[o_part, i_part],
        sheets=[valid_sheet],
        stock_by_id={"s1": stock},
        machine=machine,
        material=material,
        preflight=preflight,
    )
    assert report.validation_chord_tol_mm == 0.005
    assert report.passed is True
    assert report.export_allowed is True
    assert report.min_real_gap_mm is not None and report.min_real_gap_mm >= 8.0
    assert report.parts_in_holes == 1
    i_enriched = next(p for p in enriched[0].placements if p.instance_id == "I_01")
    assert i_enriched.containment_depth == 1
    assert i_enriched.parent_placement_id == "O_01"
    assert any(w.warning_type == "small_part_vacuum_shift" and w.instance_id == "I_01" for w in warnings)
    assert any(w.warning_type == "loose_waste_ring" and w.instance_id == "I_01" for w in warnings)

    # 2. Tamper spacing: nudge O_02 closer by 0.25 mm (gap ~ 7.85 mm < 8.0 mm) -> hard-blocked
    nudged = valid_sheet.model_copy(
        update={
            "placements": [
                valid_sheet.placements[0],
                valid_sheet.placements[1].model_copy(update={"x_mm": 15.0 + o_part.width_mm + 7.85}),
                valid_sheet.placements[2],
            ]
        }
    )
    _, rep_spacing, _ = validate_and_enrich_solution(
        parts=[o_part, i_part],
        sheets=[nudged],
        stock_by_id={"s1": stock},
        machine=machine,
        material=material,
    )
    assert rep_spacing.passed is False
    assert rep_spacing.export_allowed is False
    assert rep_spacing.min_real_gap_mm is not None and rep_spacing.min_real_gap_mm < 8.0

    # 3. Tamper boundary: nudge O_01 outside left margin (14.8 mm < 15.0 mm) -> hard-blocked
    oob = valid_sheet.model_copy(
        update={
            "placements": [
                valid_sheet.placements[0].model_copy(update={"x_mm": 14.8}),
                valid_sheet.placements[1],
                valid_sheet.placements[2],
            ]
        }
    )
    _, rep_oob, _ = validate_and_enrich_solution(
        parts=[o_part, i_part],
        sheets=[oob],
        stock_by_id={"s1": stock},
        machine=machine,
        material=material,
    )
    assert rep_oob.passed is False
    assert rep_oob.export_allowed is False
    assert rep_oob.boundary_violations >= 1

    # 4. Tamper count: drop I_01 without unplaced accounting -> hard-blocked
    dropped = valid_sheet.model_copy(update={"placements": valid_sheet.placements[:2]})
    _, rep_count, _ = validate_and_enrich_solution(
        parts=[o_part, i_part],
        sheets=[dropped],
        stock_by_id={"s1": stock},
        machine=machine,
        material=material,
    )
    assert rep_count.passed is False
    assert rep_count.export_allowed is False


def test_reusable_offcut_has_zero_overlap_with_parts_and_clearance(
    windows_arial_bold: Path,
) -> None:
    """Every sheet's reusable offcut rectangle must have 0.00 mm overlap with placed parts + clearance."""
    parts = []
    for ch, cap_h, qty in [("A", 300.0, 6), ("B", 300.0, 6), ("L", 300.0, 6), ("O", 300.0, 6), ("V", 300.0, 6), ("I", 80.0, 4)]:
        parts.extend(extract_char_parts(windows_arial_bold, ch, cap_height_mm=cap_h, quantity=qty))

    machine = MachineSettings(
        preset="cnc_router",
        bed_width_mm=2500.0,
        bed_height_mm=1300.0,
        bit_diameter_mm=6.0,
        clearance_mm=8.0,
        margin_mm=15.0,
        small_part_threshold_cm2=300.0,
    )
    req = NestJobRequest(
        job_name="offcut_non_overlap_check",
        machine=machine,
        material=MaterialSettings(
            preset="plywood_grain",
            thickness_mm=18.0,
            allowed_rotations_deg=[0, 180],
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="ply_8x4",
                name="18mm Plywood",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=4,
                use_first=False,
                grain_axis="X",
            )
        ],
        parts=parts,
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.validation.export_allowed is True

    part_by_id = {p.part_id: p.validation_polygon.to_shapely() for p in parts}
    for sheet in resp.sheets:
        if sheet.largest_offcut_w_mm <= 0.0 or sheet.largest_offcut_h_mm <= 0.0:
            continue
        offcut_rect = box(
            sheet.largest_offcut_x_mm,
            sheet.largest_offcut_y_mm,
            sheet.largest_offcut_x_mm + sheet.largest_offcut_w_mm,
            sheet.largest_offcut_y_mm + sheet.largest_offcut_h_mm,
        )
        usable = box(
            sheet.margin_mm,
            sheet.margin_mm,
            sheet.width_mm - sheet.margin_mm,
            sheet.height_mm - sheet.margin_mm,
        )
        assert usable.buffer(1e-6).covers(offcut_rect)

        for pl in sheet.placements:
            placed_poly = transform_shapely_polygon(
                part_by_id[pl.part_id],
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            assert offcut_rect.intersection(placed_poly).area == pytest.approx(0.0, abs=1e-6)
            assert offcut_rect.intersection(placed_poly.buffer(machine.clearance_mm)).area == pytest.approx(
                0.0, abs=1e-4
            )

