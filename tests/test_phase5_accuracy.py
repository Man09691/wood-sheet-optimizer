"""Phase 5 (v1.1) TDD tests for Hole-Filler & Compactor, Nest Direction, 15 deg MDF rotation, and CAD join tolerance."""

from __future__ import annotations

from pathlib import Path
import ezdxf
import pytest

from backend.engine.orchestrator import run_nesting_job
from backend.engine.post_optimizer import optimize_holes_and_compact
from backend.engine.preflight import run_preflight
from backend.engine.solver_adapter import AdapterPlacement
from backend.engine.validator import validate_and_enrich_solution
from backend.export.dxf_exporter import export_sheet_dxf
from backend.geometry.dxf_importer import OpenContourError, import_dxf
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NestJobRequest,
    Placement,
    SheetResult,
    StockSheet,
)


def _cnc_machine(
    *,
    nest_direction: str = "auto",
    bit_diameter_mm: float = 6.0,
    extra_clearance_mm: float = 2.0,
    margin_mm: float = 15.0,
) -> MachineSettings:
    return MachineSettings(
        preset="cnc_router",
        bed_width_mm=2500.0,
        bed_height_mm=1300.0,
        bit_diameter_mm=bit_diameter_mm,
        extra_clearance_mm=extra_clearance_mm,
        clearance_mm=bit_diameter_mm + extra_clearance_mm,
        margin_mm=margin_mm,
        small_part_threshold_cm2=300.0,
        nest_direction=nest_direction,  # type: ignore[arg-type]
    )


def test_post_optimizer_relocates_small_parts_into_holes_and_saves_sheet(
    windows_arial_bold: Path, tmp_path: Path
) -> None:
    """Verify Hole-Filler moves small parts off Sheet 2 into empty O holes on Sheet 1,
    eliminating Sheet 2, passing 0.005 mm validation, and exporting D1_OUTSIDE / D0_* layers."""
    o_part = extract_char_parts(windows_arial_bold, "O", cap_height_mm=300.0, quantity=2)[0]
    i_part = extract_char_parts(windows_arial_bold, "I", cap_height_mm=80.0, quantity=2)[0]
    parts = [o_part, i_part]

    machine = _cnc_machine()
    material = MaterialSettings(
        preset="plywood_grain",
        thickness_mm=18.0,
        rotation_step_deg=180,
        allowed_rotations_deg=[0, 180],
    )
    stock = StockSheet(
        sheet_id="s_ply",
        name="Compact Sheet",
        width_mm=800.0,
        height_mm=500.0,
        quantity=2,
        use_first=False,
        grain_axis="X",
    )

    # Synthetic 2-sheet state where Sheet 1 holds two empty O's and Sheet 2 holds two small I's
    initial_bins = [
        (
            stock,
            [
                AdapterPlacement(0, o_part.part_id, 20.0, 20.0, 0.0, False),
                AdapterPlacement(1, o_part.part_id, 380.0, 20.0, 0.0, False),
            ],
        ),
        (
            stock,
            [
                AdapterPlacement(2, i_part.part_id, 20.0, 20.0, 0.0, False),
                AdapterPlacement(3, i_part.part_id, 80.0, 20.0, 0.0, False),
            ],
        ),
    ]

    optimized_bins, wall_s, peak_ram = optimize_holes_and_compact(
        bins=initial_bins,
        parts=parts,
        machine=machine,
        material=material,
        direction="along_x",
    )

    # Sheet 2 should be completely eliminated
    assert len(optimized_bins) == 1
    assert len(optimized_bins[0][1]) == 4
    assert peak_ram >= 0.0
    assert wall_s >= 0.0

    # Build SheetResult for Sheet 1 and pass through 0.005 mm validator
    placements_out = [
        Placement(
            instance_id=f"{apl.part_id}_{i+1:02d}",
            part_id=apl.part_id,
            label=o_part.label if apl.part_id == o_part.part_id else i_part.label,
            sign_name=None,
            sheet_index=0,
            x_mm=apl.x_mm,
            y_mm=apl.y_mm,
            angle_deg=apl.angle_deg,
            mirror=apl.mirror,
            containment_depth=0,
            parent_placement_id=None,
        )
        for i, apl in enumerate(optimized_bins[0][1])
    ]
    sheet_in = SheetResult(
        sheet_index=0,
        stock_sheet_id=stock.sheet_id,
        sheet_name=stock.name,
        is_offcut=stock.use_first,
        grain_axis=stock.grain_axis,
        width_mm=stock.width_mm,
        height_mm=stock.height_mm,
        margin_mm=machine.margin_mm,
        used_length_x_mm=700.0,
        gross_utilization_pct=10.0,
        net_utilization_pct=12.0,
        waste_pct=90.0,
        largest_offcut_x_mm=0.0,
        largest_offcut_y_mm=0.0,
        largest_offcut_w_mm=0.0,
        largest_offcut_h_mm=0.0,
        placements=placements_out,
    )
    sheets_out, validation, warnings = validate_and_enrich_solution(
        parts=parts,
        sheets=[sheet_in],
        stock_by_id={stock.sheet_id: stock},
        machine=machine,
        material=material,
    )
    assert validation.export_allowed is True
    assert validation.placed_count == 4
    assert validation.unplaced_count == 0
    assert validation.parts_in_holes_count == 2
    assert validation.min_euclidean_distance_mm is not None and validation.min_euclidean_distance_mm >= 8.0
    assert any(w.warning_type == "loose_waste_ring" for w in warnings)

    # Export DXF and verify D1_OUTSIDE + D0_INSIDE + D0_OUTSIDE order + round-trip check
    out_dxf = tmp_path / "hole_filled.dxf"
    export_sheet_dxf(
        sheet=sheets_out[0],
        parts=parts,
        validation=validation,
        out_path=out_dxf,
        export_mode="polyline_arc",
    )
    assert out_dxf.exists()
    doc = ezdxf.readfile(str(out_dxf))
    layers_seen: list[str] = []
    for ent in doc.modelspace():
        lyr = ent.dxf.layer
        if lyr.startswith("D") and (not layers_seen or layers_seen[-1] != lyr):
            layers_seen.append(lyr)
    assert "D1_OUTSIDE" in layers_seen
    assert "D0_INSIDE" in layers_seen
    assert "D0_OUTSIDE" in layers_seen
    assert layers_seen.index("D1_OUTSIDE") < layers_seen.index("D0_OUTSIDE")


def test_nest_direction_along_x_vs_along_y_valid(windows_arial_bold: Path) -> None:
    """Both Along X and Along Y must return valid canonical Y-up layouts with non-overlapping offcuts."""
    parts = [
        p
        for ch in "ABLT"
        for p in extract_char_parts(windows_arial_bold, ch, cap_height_mm=220.0, quantity=3)
    ]
    stock = [
        StockSheet(
            sheet_id="mdf_full",
            name="MDF 2440x1220",
            width_mm=2440.0,
            height_mm=1220.0,
            quantity=2,
            use_first=False,
            grain_axis="NONE",
        )
    ]
    mat = MaterialSettings(
        preset="mdf_plain",
        thickness_mm=18.0,
        rotation_step_deg=90,
        allowed_rotations_deg=[0, 90, 180, 270],
    )

    resp_x = run_nesting_job(
        NestJobRequest(
            job_name="dir_x",
            machine=_cnc_machine(nest_direction="along_x"),
            material=mat,
            stock_sheets=stock,
            parts=parts,
            time_limit_sec=5,
            unit_confirmed=True,
        )
    )
    resp_y = run_nesting_job(
        NestJobRequest(
            job_name="dir_y",
            machine=_cnc_machine(nest_direction="along_y"),
            material=mat,
            stock_sheets=stock,
            parts=parts,
            time_limit_sec=5,
            unit_confirmed=True,
        )
    )

    for resp in (resp_x, resp_y):
        assert resp.status == "completed"
        assert resp.validation.export_allowed is True
        assert resp.validation.overlap_count == 0
        assert resp.validation.boundary_violation_count == 0
        assert resp.validation.min_euclidean_distance_mm is not None and resp.validation.min_euclidean_distance_mm >= 8.0
        for sh in resp.sheets:
            assert sh.largest_offcut_w_mm > 0.0
            assert sh.largest_offcut_h_mm > 0.0


def test_mdf_15_degree_rotation_valid_and_grain_guarded(windows_arial_bold: Path) -> None:
    """15 deg rotation passes on grain-free Plain MDF and is hard-blocked on grained Plywood."""
    parts = [
        p
        for ch in "LTV"
        for p in extract_char_parts(windows_arial_bold, ch, cap_height_mm=240.0, quantity=2)
    ]
    angles_15 = [i * 15 for i in range(24)]

    # 1. Pre-flight MUST block 15 deg on Veneered Plywood / grained stock
    ply_req = NestJobRequest(
        job_name="ply_15_blocked",
        machine=_cnc_machine(),
        material=MaterialSettings(
            preset="plywood_grain",
            thickness_mm=18.0,
            rotation_step_deg=15,
            allowed_rotations_deg=angles_15,
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="ply1",
                name="Grained Ply",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=1,
                use_first=False,
                grain_axis="X",
            )
        ],
        parts=parts,
        time_limit_sec=5,
        unit_confirmed=True,
    )
    pf_bad = run_preflight(
        parts=ply_req.parts,
        stock_sheets=ply_req.stock_sheets,
        machine=ply_req.machine,
        material=ply_req.material,
        unit_confirmed=ply_req.unit_confirmed,
    )
    assert pf_bad.can_solve is False
    assert any(iss.code == "grain_rotation_conflict" and iss.severity == "blocker" for iss in pf_bad.issues)

    # 2. Solve cleanly on Plain MDF (grain_axis="NONE") with 15 deg rotations
    mdf_req = NestJobRequest(
        job_name="mdf_15_ok",
        machine=_cnc_machine(nest_direction="along_x"),
        material=MaterialSettings(
            preset="mdf_plain",
            thickness_mm=18.0,
            rotation_step_deg=15,
            allowed_rotations_deg=angles_15,
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="mdf1",
                name="Plain MDF",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=1,
                use_first=False,
                grain_axis="NONE",
            )
        ],
        parts=parts,
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(mdf_req)
    assert resp.status == "completed"
    assert resp.validation.export_allowed is True
    assert resp.validation.placed_count == 6
    assert resp.validation.min_euclidean_distance_mm is not None and resp.validation.min_euclidean_distance_mm >= 8.0


def test_cad_explicit_join_tolerance_and_repair_log(tmp_path: Path) -> None:
    """A 0.25 mm open contour gap fails at default 0.05 mm, succeeds at opt-in 0.50 mm, and logs repair."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    # 100 x 80 mm rectangle with an intentional 0.25 mm gap at the closing corner
    msp.add_line((0.0, 0.0), (100.0, 0.0))
    msp.add_line((100.0, 0.0), (100.0, 80.0))
    msp.add_line((100.0, 80.0), (0.0, 80.0))
    msp.add_line((0.0, 80.0), (0.0, 0.25))

    dxf_path = tmp_path / "open_gap_025.dxf"
    doc.saveas(str(dxf_path))

    # Strict default 0.05 mm must fail
    with pytest.raises(OpenContourError, match=r"0\.250 mm"):
        import_dxf(dxf_path, confirmed_unit="mm", stitch_tol_mm=0.05)

    # Explicit opt-in 0.50 mm join tolerance succeeds and records repair_log entry
    res = import_dxf(dxf_path, confirmed_unit="mm", stitch_tol_mm=0.50)
    assert res.unit_confirmed is True
    assert len(res.parts) == 1
    assert any("0.2500 mm" in entry and "0.50 mm" in entry for entry in res.repair_log)
