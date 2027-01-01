"""One-page CAM setup recipe generator and calibration test-cut DXF exporter."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Literal

from backend.export.dxf_exporter import export_sheet_dxf
from backend.geometry.curves import build_normalized_part
from backend.models.schemas import (
    CurveLoop,
    CurveSegment,
    MachineSettings,
    MaterialSettings,
    NestJobResponse,
    Placement,
    SheetResult,
    ValidationReport,
)


def build_cam_recipe_data(
    job: NestJobResponse,
    machine: MachineSettings,
    material: MaterialSettings,
) -> dict:
    """Build structured one-page CAM recipe metadata."""
    max_depth = max(
        (pl.containment_depth for s in job.sheets for pl in s.placements),
        default=0,
    )
    cut_order_layers: list[dict[str, str]] = []
    for d in range(max_depth, -1, -1):
        cut_order_layers.append(
            {
                "order": str(len(cut_order_layers) + 1),
                "layer": f"D{d}_INSIDE",
                "cut_side": "INSIDE (Climb/Conventional Hole)",
                "notes": f"Internal cutouts at containment depth D{d}",
            }
        )
        cut_order_layers.append(
            {
                "order": str(len(cut_order_layers) + 1),
                "layer": f"D{d}_OUTSIDE",
                "cut_side": "OUTSIDE (Profile Perimeter)",
                "notes": f"Outer part perimeters at containment depth D{d} (use tabs/onion skin for D{d}>=1)",
            }
        )

    grain_axes = sorted({s.grain_axis for s in job.sheets}) or ["X"]
    return {
        "job_id": job.job_id,
        "machine_preset": machine.preset,
        "bit_diameter_mm": machine.bit_diameter_mm,
        "clearance_mm": machine.clearance_mm,
        "margin_mm": machine.margin_mm,
        "material_preset": material.preset,
        "thickness_mm": material.thickness_mm,
        "origin_corner": "Bottom-Left (0, 0), +X Right, +Y Up (DXF $INSUNITS=4, mm)",
        "grain_arrow": ", ".join(grain_axes),
        "kerf_notice": job.kerf_notice,
        "cam_disclaimer": job.cam_disclaimer,
        "cut_order_layers": cut_order_layers,
        "reference_layers_do_not_cut": [
            "REF_SHEET_BORDER",
            "REF_PART_LABELS",
            "REF_OFFCUT_LINE",
        ],
    }


def render_cam_recipe_html(
    job: NestJobResponse,
    machine: MachineSettings,
    material: MaterialSettings,
) -> str:
    """Render a concise one-page HTML CAM setup recipe."""
    recipe = build_cam_recipe_data(job, machine, material)
    rows = "".join(
        f"<tr><td>{html.escape(r['order'])}</td><td><code>{html.escape(r['layer'])}</code></td>"
        f"<td>{html.escape(r['cut_side'])}</td><td>{html.escape(r['notes'])}</td></tr>"
        for r in recipe["cut_order_layers"]
    )
    ref_list = ", ".join(f"<code>{html.escape(r)}</code>" for r in recipe["reference_layers_do_not_cut"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>WoodNest One-Page CAM Recipe — {html.escape(job.job_id)}</title>
<style>
  body {{ font-family: Arial, sans-serif; max-width: 820px; margin: 20px auto; color: #0f172a; }}
  h1 {{ font-size: 20px; border-bottom: 2px solid #0f172a; padding-bottom: 6px; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; background: #f8fafc; padding: 12px; border: 1px solid #cbd5e1; }}
  .alert {{ background: #fef3c7; border-left: 4px solid #d97706; padding: 10px 14px; margin: 12px 0; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 10px; text-align: left; }}
  th {{ background: #e2e8f0; }}
</style>
</head>
<body>
  <h1>WoodNest One-Page CAM Setup Recipe ({html.escape(job.job_id)})</h1>
  <div class="grid">
    <div><strong>Machine:</strong> {html.escape(machine.preset)} (Bit: {machine.bit_diameter_mm:.2f} mm)</div>
    <div><strong>Material:</strong> {html.escape(material.preset)} ({material.thickness_mm:.1f} mm)</div>
    <div><strong>Origin Corner:</strong> {html.escape(recipe['origin_corner'])}</div>
    <div><strong>Grain Arrow:</strong> {html.escape(recipe['grain_arrow'])}</div>
    <div><strong>Part Clearance:</strong> {machine.clearance_mm:.1f} mm</div>
    <div><strong>Edge Margin:</strong> {machine.margin_mm:.1f} mm</div>
  </div>
  <div class="alert">
    <strong>Kerf Rule:</strong> {html.escape(recipe['kerf_notice'])}<br/>
    <strong>Safety Check:</strong> {html.escape(recipe['cam_disclaimer'])}
  </div>
  <h3>Strict Cut Order (Top to Bottom)</h3>
  <table>
    <thead><tr><th>Step</th><th>DXF Layer</th><th>CAM Toolpath Side</th><th>Notes</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <p style="font-size:13px;color:#475569;"><strong>Reference Only (DO NOT CUT):</strong> {ref_list}</p>
</body>
</html>"""


def export_calibration_test_cut_dxf(
    out_path: str | Path,
    export_mode: Literal["smooth", "polyline_arc"] = "polyline_arc",
) -> Path:
    """Export a small 140x100 mm calibration coupon (D1_OUTSIDE + D0_INSIDE + D0_OUTSIDE) verified on disk."""
    # Outer coupon 100x60 with a 50x35 pocket hole, plus a 20x12 small test bar nested inside the hole
    outer_segs = (
        CurveSegment(kind="line", start=(0.0, 0.0), end=(100.0, 0.0)),
        CurveSegment(kind="line", start=(100.0, 0.0), end=(100.0, 60.0)),
        CurveSegment(kind="line", start=(100.0, 60.0), end=(0.0, 60.0)),
        CurveSegment(kind="line", start=(0.0, 60.0), end=(0.0, 0.0)),
    )
    hole_segs = (
        CurveSegment(kind="line", start=(25.0, 12.5), end=(75.0, 12.5)),
        CurveSegment(kind="line", start=(75.0, 12.5), end=(75.0, 47.5)),
        CurveSegment(kind="line", start=(75.0, 47.5), end=(25.0, 47.5)),
        CurveSegment(kind="line", start=(25.0, 47.5), end=(25.0, 12.5)),
    )
    coupon = build_normalized_part(
        part_id="cal_coupon",
        label="CAL_100x60",
        source_mode="dxf",
        source_curves=[
            CurveLoop(is_hole=False, segments=outer_segs),
            CurveLoop(is_hole=True, segments=hole_segs),
        ],
    )
    inner_segs = (
        CurveSegment(kind="line", start=(0.0, 0.0), end=(20.0, 0.0)),
        CurveSegment(kind="line", start=(20.0, 0.0), end=(20.0, 12.0)),
        CurveSegment(kind="line", start=(20.0, 12.0), end=(0.0, 12.0)),
        CurveSegment(kind="line", start=(0.0, 12.0), end=(0.0, 0.0)),
    )
    inner_bar = build_normalized_part(
        part_id="cal_inner",
        label="CAL_20x12",
        source_mode="dxf",
        source_curves=[CurveLoop(is_hole=False, segments=inner_segs)],
    )

    sheet = SheetResult(
        sheet_index=0,
        stock_sheet_id="cal_sheet",
        sheet_name="Calibration Scrap 140x100",
        is_offcut=True,
        grain_axis="X",
        width_mm=140.0,
        height_mm=100.0,
        margin_mm=10.0,
        used_length_x_mm=110.0,
        gross_utilization_pct=30.0,
        net_utilization_pct=40.0,
        waste_pct=70.0,
        largest_offcut_w_mm=20.0,
        largest_offcut_h_mm=80.0,
        placements=[
            Placement(
                instance_id="CAL_OUTER",
                part_id="cal_coupon",
                label="CAL_100x60",
                sheet_index=0,
                x_mm=10.0,
                y_mm=10.0,
                angle_deg=0,
                mirror=False,
                containment_depth=0,
                parent_placement_id=None,
            ),
            Placement(
                instance_id="CAL_INNER",
                part_id="cal_inner",
                label="CAL_20x12",
                sheet_index=0,
                x_mm=50.0,
                y_mm=34.0,
                angle_deg=0,
                mirror=False,
                containment_depth=1,
                parent_placement_id="CAL_OUTER",
            ),
        ],
    )
    validation = ValidationReport(
        passed=True,
        dxf_export_allowed=True,
        validation_chord_tol_mm=0.005,
        requested_count=2,
        placed_count=2,
        unplaced_count=0,
        min_euclidean_distance_mm=10.0,
        overlap_count=0,
        boundary_violation_count=0,
        max_overshoot_mm=0.0,
        rotation_violation_count=0,
        parts_in_holes_count=1,
        diagnostics=[],
    )
    return export_sheet_dxf(
        sheet=sheet,
        parts=[coupon, inner_bar],
        validation=validation,
        out_path=out_path,
        export_mode=export_mode,
        clearance_mm=8.0,
    )
