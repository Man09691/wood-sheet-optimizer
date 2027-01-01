"""TDD tests for Phase 1 Pre-Flight checks (oversize, margin, bed, CNC bit guards)."""

import pytest

from backend.engine.preflight import run_preflight
from backend.geometry.curves import build_normalized_part
from backend.models.schemas import (
    CurveLoop,
    CurveSegment,
    MachineSettings,
    MaterialSettings,
    StockSheet,
)


def _rect_part(part_id: str, w: float, h: float, grain_angle_deg: int = 0):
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
        grain_angle_deg=grain_angle_deg,
    )


def test_oversize_part_preflight() -> None:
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
    sheet = StockSheet(
        sheet_id="s1",
        name="Full 8x4",
        width_mm=2440.0,
        height_mm=1220.0,
        quantity=2,
        use_first=False,
        grain_axis="X",
    )
    parts = [
        _rect_part("ok_1", 300.0, 300.0),
        _rect_part("ok_2", 300.0, 300.0),
        _rect_part("ok_3", 300.0, 300.0),
        _rect_part("too_big", 2600.0, 400.0),
    ]
    report = run_preflight(parts, [sheet], machine, material, unit_confirmed=True)
    assert report.can_solve is False
    oversize_issues = [i for i in report.issues if i.code == "oversize_part"]
    assert len(oversize_issues) == 1
    assert oversize_issues[0].part_id == "too_big"


def test_exact_margin_fit_passes_preflight() -> None:
    machine = MachineSettings(
        preset="cnc_router",
        bed_width_mm=1200.0,
        bed_height_mm=600.0,
        bit_diameter_mm=6.0,
        clearance_mm=8.0,
        margin_mm=15.0,
        small_part_threshold_cm2=300.0,
    )
    material = MaterialSettings(
        preset="locked_zero",
        thickness_mm=18.0,
        allowed_rotations_deg=[0],
    )
    sheet = StockSheet(
        sheet_id="s1",
        name="Exact",
        width_mm=1000.0,
        height_mm=500.0,
        quantity=1,
        grain_axis="X",
    )
    exact = _rect_part("exact", 970.0, 470.0)
    report = run_preflight([exact], [sheet], machine, material, unit_confirmed=True)
    assert report.can_solve is True
    assert not any(i.severity == "blocker" for i in report.issues)

    # Respects Y-grain axis: 970x470 with grain_axis="Y" and part grain_angle_deg=0 forces [90, 270] => 470x970 > 500 height!
    y_sheet = StockSheet(
        sheet_id="s_y",
        name="Y-grain",
        width_mm=1000.0,
        height_mm=500.0,
        quantity=1,
        grain_axis="Y",
    )
    report_y = run_preflight([exact], [y_sheet], machine, material, unit_confirmed=True)
    assert report_y.can_solve is False
    assert any(i.code == "oversize_part" and i.part_id == "exact" for i in report_y.issues)


def test_machine_bed_and_cnc_clearance_guards() -> None:
    machine = MachineSettings(
        preset="cnc_router",
        bed_width_mm=1200.0,
        bed_height_mm=600.0,
        bit_diameter_mm=6.0,
        clearance_mm=4.0,  # < bit_diameter_mm (6.0) -> hard block!
        margin_mm=15.0,
        small_part_threshold_cm2=300.0,
    )
    material = MaterialSettings(
        preset="mdf_plain",
        thickness_mm=18.0,
        allowed_rotations_deg=[0, 90, 180, 270],
    )
    oversize_sheet = StockSheet(
        sheet_id="huge",
        name="Too Big For Bed",
        width_mm=2440.0,
        height_mm=1220.0,
        quantity=1,
        grain_axis="NONE",
    )
    report = run_preflight([_rect_part("p1", 100.0, 100.0)], [oversize_sheet], machine, material)
    assert report.can_solve is False
    codes = {i.code for i in report.issues if i.severity == "blocker"}
    assert "cnc_clearance_below_bit" in codes
    assert "sheet_exceeds_bed" in codes


def test_unreachable_slot_and_corner_detection() -> None:
    # Part with a narrow 4 mm slot for a 6 mm router bit (radius 3 mm)
    pts = [
        (0.0, 0.0),
        (100.0, 0.0),
        (100.0, 100.0),
        (52.0, 100.0),
        (52.0, 40.0),
        (48.0, 40.0),
        (48.0, 100.0),
        (0.0, 100.0),
    ]
    segs = tuple(
        CurveSegment(kind="line", start=pts[i], end=pts[(i + 1) % len(pts)])
        for i in range(len(pts))
    )
    slotted = build_normalized_part(
        part_id="slot_part",
        label="slot_part",
        source_mode="dxf",
        source_curves=[CurveLoop(is_hole=False, segments=segs)],
    )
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
        preset="mdf_plain",
        thickness_mm=18.0,
        allowed_rotations_deg=[0, 90, 180, 270],
    )
    sheet = StockSheet(
        sheet_id="s1",
        name="Full",
        width_mm=2440.0,
        height_mm=1220.0,
        quantity=1,
        grain_axis="NONE",
    )
    report = run_preflight([slotted], [sheet], machine, material)
    assert report.can_solve is True
    unreachable = [i for i in report.issues if i.code == "unreachable_feature"]
    assert len(unreachable) >= 1
    assert unreachable[0].part_id == "slot_part"
