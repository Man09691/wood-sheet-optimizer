"""Phase 2 Windows acceptance benchmarks (77-letter Plywood 0/180 & Plain MDF 4-rotation)."""

from __future__ import annotations

from pathlib import Path
import pytest

from backend.engine.orchestrator import run_nesting_job
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NestJobRequest,
    StockSheet,
)


def _build_77_letter_parts(font_path: Path):
    specs = [
        ("A", 300.0, 12),
        ("B", 300.0, 12),
        ("L", 300.0, 12),
        ("T", 300.0, 12),
        ("O", 300.0, 12),
        ("V", 300.0, 12),
        ("I", 80.0, 5),
    ]
    parts = []
    for ch, cap_h, qty in specs:
        parts.extend(extract_char_parts(font_path, ch, cap_height_mm=cap_h, quantity=qty))
    return parts


@pytest.mark.benchmark
def test_77_letter_plywood_benchmark(windows_arial_bold: Path) -> None:
    parts = _build_77_letter_parts(windows_arial_bold)
    req = NestJobRequest(
        job_name="benchmark_77_plywood",
        machine=MachineSettings(
            preset="cnc_router",
            bed_width_mm=2500.0,
            bed_height_mm=1300.0,
            bit_diameter_mm=6.0,
            clearance_mm=8.0,
            margin_mm=15.0,
            small_part_threshold_cm2=300.0,
        ),
        material=MaterialSettings(
            preset="plywood_grain",
            thickness_mm=18.0,
            allowed_rotations_deg=[0, 180],
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="ply_8x4",
                name="18mm Plywood 2440x1220",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=5,
                use_first=False,
                grain_axis="X",
                cost_inr=2400.0,
            )
        ],
        parts=parts,
        time_limit_sec=10,
        unit_confirmed=True,
    )

    resp = run_nesting_job(req)
    print(
        f"\n[BENCHMARK Plywood 0/180] sheets={resp.kpis.total_sheets_used} | "
        f"placed={resp.validation.placed_count}/77 | "
        f"wall={resp.kpis.solve_wall_time_sec:.3f}s | "
        f"peak_ram={resp.kpis.peak_ram_mb:.1f} MB | "
        f"min_gap_0.005mm={resp.validation.min_real_gap_mm:.4f} mm | "
        f"max_overshoot={resp.validation.max_overshoot_mm:.6f} mm | "
        f"parts_in_holes={resp.validation.parts_in_holes} | "
        f"largest_offcut={resp.kpis.largest_reusable_offcut_w_mm:.1f}x{resp.kpis.largest_reusable_offcut_h_mm:.1f} mm"
    )
    assert resp.status == "completed"
    assert resp.kpis.total_sheets_used <= 2
    assert resp.validation.placed_count == 77
    assert resp.validation.unplaced_count == 0
    assert resp.validation.export_allowed is True
    assert resp.validation.min_real_gap_mm is not None
    assert resp.validation.min_real_gap_mm >= 8.0
    assert resp.validation.boundary_violations == 0
    assert resp.validation.max_overshoot_mm == pytest.approx(0.0, abs=1e-4)
    assert resp.validation.rotation_violation_count == 0
    assert resp.kpis.peak_ram_mb < 500.0


@pytest.mark.benchmark
def test_mdf_four_rotation_benchmark(windows_arial_bold: Path) -> None:
    parts = _build_77_letter_parts(windows_arial_bold)
    req = NestJobRequest(
        job_name="benchmark_77_mdf_4rot",
        machine=MachineSettings(
            preset="cnc_router",
            bed_width_mm=2500.0,
            bed_height_mm=1300.0,
            bit_diameter_mm=6.0,
            clearance_mm=8.0,
            margin_mm=15.0,
            small_part_threshold_cm2=300.0,
        ),
        material=MaterialSettings(
            preset="mdf_plain",
            thickness_mm=18.0,
            allowed_rotations_deg=[0, 90, 180, 270],
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="mdf_8x4",
                name="18mm Plain MDF 2440x1220",
                width_mm=2440.0,
                height_mm=1220.0,
                quantity=5,
                use_first=False,
                grain_axis="NONE",
                cost_inr=1900.0,
            )
        ],
        parts=parts,
        time_limit_sec=10,
        unit_confirmed=True,
    )

    resp = run_nesting_job(req)
    print(
        f"\n[BENCHMARK Plain MDF 0/90/180/270] sheets={resp.kpis.total_sheets_used} | "
        f"placed={resp.validation.placed_count}/77 | "
        f"wall={resp.kpis.solve_wall_time_sec:.3f}s | "
        f"peak_ram={resp.kpis.peak_ram_mb:.1f} MB | "
        f"min_gap_0.005mm={resp.validation.min_real_gap_mm:.4f} mm | "
        f"max_overshoot={resp.validation.max_overshoot_mm:.6f} mm | "
        f"parts_in_holes={resp.validation.parts_in_holes} | "
        f"largest_offcut={resp.kpis.largest_reusable_offcut_w_mm:.1f}x{resp.kpis.largest_reusable_offcut_h_mm:.1f} mm"
    )
    assert resp.status == "completed"
    assert resp.kpis.total_sheets_used <= 2
    assert resp.validation.placed_count == 77
    assert resp.validation.unplaced_count == 0
    assert resp.validation.export_allowed is True
    assert resp.validation.min_real_gap_mm is not None
    assert resp.validation.min_real_gap_mm >= 8.0
    assert resp.validation.boundary_violations == 0
    assert resp.validation.max_overshoot_mm == pytest.approx(0.0, abs=1e-4)
    assert resp.validation.rotation_violation_count == 0
    assert resp.kpis.peak_ram_mb < 500.0
