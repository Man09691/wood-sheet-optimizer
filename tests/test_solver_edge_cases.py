"""Phase 2 TDD tests for solver adapter edge cases, dual solve, knapsack fallback, and spawn safety."""

from __future__ import annotations

from pathlib import Path
import threading
import time

import pytest

from backend.engine.orchestrator import run_nesting_job
from backend.engine.solver_adapter import (
    SolverCancelledError,
    SolverTimeoutError,
    run_packingsolver_isolated,
)
from backend.geometry.curves import build_normalized_part
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import (
    CurveLoop,
    CurveSegment,
    MachineSettings,
    MaterialSettings,
    NestJobRequest,
    StockSheet,
)


def _rect_part(part_id: str, w: float, h: float, qty: int = 1, grain_angle_deg: int = 0):
    segs = (
        CurveSegment(kind="line", start=(0.0, 0.0), end=(w, 0.0)),
        CurveSegment(kind="line", start=(w, 0.0), end=(w, h)),
        CurveSegment(kind="line", start=(w, h), end=(0.0, h)),
        CurveSegment(kind="line", start=(0.0, h), end=(0.0, 0.0)),
    )
    return build_normalized_part(
        part_id=part_id,
        label=part_id,
        source_mode="dxf",
        source_curves=[CurveLoop(is_hole=False, segments=segs)],
        quantity=qty,
        grain_angle_deg=grain_angle_deg,
    )


def _cnc_machine(bed_w: float = 2500.0, bed_h: float = 1300.0, clearance: float = 8.0, margin: float = 15.0):
    return MachineSettings(
        preset="cnc_router",
        bed_width_mm=bed_w,
        bed_height_mm=bed_h,
        bit_diameter_mm=6.0,
        clearance_mm=clearance,
        margin_mm=margin,
        small_part_threshold_cm2=300.0,
    )


def test_exact_margin_fit() -> None:
    req = NestJobRequest(
        job_name="exact_margin_fit",
        machine=_cnc_machine(bed_w=1200.0, bed_h=600.0),
        material=MaterialSettings(preset="locked_zero", thickness_mm=18.0, allowed_rotations_deg=[0]),
        stock_sheets=[
            StockSheet(
                sheet_id="s1",
                name="Exact Sheet",
                width_mm=1000.0,
                height_mm=500.0,
                quantity=1,
                use_first=False,
                grain_axis="X",
            )
        ],
        parts=[_rect_part("exact", 970.0, 470.0, qty=1)],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "completed"
    assert resp.kpis.total_sheets_used == 1
    assert resp.validation.placed_count == 1
    assert resp.validation.unplaced_count == 0
    assert resp.validation.boundary_violation_count == 0
    assert resp.validation.export_allowed is True
    pl = resp.sheets[0].placements[0]
    assert pl.x_mm == pytest.approx(15.0, abs=1e-3)
    assert pl.y_mm == pytest.approx(15.0, abs=1e-3)


def test_part_in_hole_regression(windows_arial_bold: Path) -> None:
    o_parts = extract_char_parts(windows_arial_bold, "O", cap_height_mm=300.0, quantity=1)
    i_parts = extract_char_parts(windows_arial_bold, "I", cap_height_mm=80.0, quantity=1)

    req = NestJobRequest(
        job_name="part_in_hole",
        machine=_cnc_machine(bed_w=600.0, bed_h=600.0, clearance=8.0, margin=15.0),
        material=MaterialSettings(preset="plywood_grain", thickness_mm=18.0, allowed_rotations_deg=[0, 180]),
        stock_sheets=[
            StockSheet(
                sheet_id="tight",
                name="Tight O Sheet",
                width_mm=325.0,
                height_mm=345.0,
                quantity=1,
                use_first=False,
                grain_axis="X",
            )
        ],
        parts=[*o_parts, *i_parts],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "completed"
    assert resp.kpis.total_sheets_used == 1
    assert resp.validation.placed_count == 2
    assert resp.validation.export_allowed is True
    assert resp.validation.min_real_gap_mm is not None
    assert resp.validation.min_real_gap_mm >= 8.0
    assert resp.validation.parts_in_holes >= 1

    i_placement = next(p for p in resp.sheets[0].placements if p.label == "I")
    assert i_placement.containment_depth == 1
    assert i_placement.parent_placement_id is not None
    assert any(w.warning_type == "loose_waste_ring" for w in resp.warnings)


def test_insufficient_stock_knapsack_fallback() -> None:
    req = NestJobRequest(
        job_name="insufficient_stock",
        machine=_cnc_machine(),
        material=MaterialSettings(preset="mdf_plain", thickness_mm=18.0, allowed_rotations_deg=[0, 90, 180, 270]),
        stock_sheets=[
            StockSheet(
                sheet_id="full_1",
                name="Single Full Sheet",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=1,
                use_first=False,
                grain_axis="NONE",
                cost_inr=2400.0,
            )
        ],
        parts=[_rect_part("sq_500", 500.0, 500.0, qty=12)],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "partial_knapsack"
    assert resp.validation.placed_count + resp.validation.unplaced_count == 12
    assert resp.validation.placed_count == 8
    assert resp.validation.unplaced_count == 4
    assert sum(u.unplaced_quantity for u in resp.unplaced_parts) == 4
    assert resp.kpis.estimated_extra_full_sheets_needed >= 1
    assert resp.candidates[0].solver_objective == "knapsack_fallback"
    assert resp.validation.export_allowed is True


def test_tiny_offcut_empty_bin_dropped() -> None:
    req = NestJobRequest(
        job_name="tiny_offcut",
        machine=_cnc_machine(),
        material=MaterialSettings(preset="plywood_grain", thickness_mm=18.0, allowed_rotations_deg=[0, 180]),
        stock_sheets=[
            StockSheet(
                sheet_id="tiny_offcut",
                name="Tiny Unusable Offcut",
                width_mm=200.0,
                height_mm=200.0,
                quantity=1,
                use_first=True,
                grain_axis="X",
                cost_inr=0.0,
            ),
            StockSheet(
                sheet_id="full_1",
                name="Full Sheet",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=2,
                use_first=False,
                grain_axis="X",
                cost_inr=2400.0,
            ),
        ],
        parts=[_rect_part("sq_400", 400.0, 400.0, qty=4)],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "completed"
    assert resp.kpis.offcut_sheets_used == 0
    assert resp.kpis.total_sheets_used == 1
    assert len(resp.sheets) == 1
    assert all(len(s.placements) > 0 for s in resp.sheets)
    assert resp.validation.placed_count == 4


def test_offcut_vs_full_sheet_dual_solve() -> None:
    # 5 parts of 400x400 mm: fit easily on 1 full 2440x1220 sheet alone,
    # whereas forcing the 1000x600 offcut first consumes 1 offcut + 1 full sheet (2 sheets total).
    req = NestJobRequest(
        job_name="dual_solve_offcut",
        machine=_cnc_machine(),
        material=MaterialSettings(preset="plywood_grain", thickness_mm=18.0, allowed_rotations_deg=[0, 180]),
        stock_sheets=[
            StockSheet(
                sheet_id="offcut_1",
                name="Medium Offcut 1000x600",
                width_mm=1000.0,
                height_mm=600.0,
                quantity=1,
                use_first=True,
                grain_axis="X",
                cost_inr=0.0,
            ),
            StockSheet(
                sheet_id="full_1",
                name="Full Sheet",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=3,
                use_first=False,
                grain_axis="X",
                cost_inr=2400.0,
            ),
        ],
        parts=[_rect_part("sq_400", 400.0, 400.0, qty=5)],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "completed"
    strategies = {c.strategy for c in resp.candidates}
    assert strategies == {"with_offcuts", "full_sheets_only"}

    # Full sheet alone wins Tier 1/2/3 ranking over wasting offcut + full sheet
    assert resp.selected_strategy == "full_sheets_only"
    assert resp.kpis.new_full_sheets_used == 1
    assert resp.kpis.offcut_sheets_used == 0
    assert resp.kpis.total_sheets_used == 1
    assert resp.kpis.total_cost_inr == pytest.approx(2400.0)


def test_preflight_blocks_oversize_before_solve() -> None:
    req = NestJobRequest(
        job_name="oversize_blocked",
        machine=_cnc_machine(),
        material=MaterialSettings(preset="plywood_grain", thickness_mm=18.0, allowed_rotations_deg=[0, 180]),
        stock_sheets=[
            StockSheet(
                sheet_id="full_1",
                name="Full Sheet",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=2,
                grain_axis="X",
            )
        ],
        parts=[
            _rect_part("ok_1", 300.0, 300.0, qty=1),
            _rect_part("ok_2", 300.0, 300.0, qty=1),
            _rect_part("ok_3", 300.0, 300.0, qty=1),
            _rect_part("oversize_4", 2600.0, 400.0, qty=1),
        ],
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.status == "preflight_blocked"
    assert resp.preflight.can_solve is False
    assert any(i.code == "oversize_part" and i.part_id == "oversize_4" for i in resp.preflight.issues)
    assert resp.validation.export_allowed is False
    assert resp.validation.placed_count == 0
    assert resp.validation.unplaced_count == 4


def test_child_process_isolation_and_cancel() -> None:
    # 1. Verify safe cancellation kills child cleanly
    parts = [_rect_part(f"p_{i}", 220.0, 180.0, qty=3) for i in range(10)]
    sheets = [
        StockSheet(
            sheet_id="full_1",
            name="Full Sheet",
            width_mm=2440.0,
            height_mm=1220.0,
            quantity=4,
            grain_axis="NONE",
        )
    ]
    cancel_ev = threading.Event()
    timer = threading.Timer(0.25, cancel_ev.set)
    timer.start()
    try:
        with pytest.raises(SolverCancelledError):
            run_packingsolver_isolated(
                parts=parts,
                stock_sheets=sheets,
                rotations_by_part_id={p.part_id: [0, 90, 180, 270] for p in parts},
                clearance_mm=8.0,
                margin_mm=15.0,
                time_limit_sec=10.0,
                objective="bin_packing",
                cancel_event=cancel_ev,
            )
    finally:
        timer.cancel()

    # 2. Verify hard timeout watchdog raises SolverTimeoutError
    with pytest.raises(SolverTimeoutError):
        run_packingsolver_isolated(
            parts=parts,
            stock_sheets=sheets,
            rotations_by_part_id={p.part_id: [0, 90, 180, 270] for p in parts},
            clearance_mm=8.0,
            margin_mm=15.0,
            time_limit_sec=10.0,
            objective="bin_packing",
            hard_timeout_sec=0.3,
        )
