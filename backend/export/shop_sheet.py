"""Printable labelled shop-floor sheet (print-ready HTML + crisp per-sheet SVGs)."""

from __future__ import annotations

import html
from typing import Sequence

from backend.engine.validator import transform_shapely_polygon
from backend.models.schemas import NestJobResponse, NormalizedPart


def _poly_to_svg_d(poly, sheet_h: float) -> str:
    parts = []
    for ring in [poly.exterior, *poly.interiors]:
        coords = list(ring.coords)[:-1]
        if not coords:
            continue
        cmds = [
            f"{'M' if idx == 0 else 'L'}{x:.2f},{sheet_h - y:.2f}"
            for idx, (x, y) in enumerate(coords)
        ]
        cmds.append("Z")
        parts.append(" ".join(cmds))
    return " ".join(parts)


def render_printable_shop_sheet_html(
    job: NestJobResponse,
    parts: Sequence[NormalizedPart],
) -> str:
    """Render a self-contained printable HTML shop sheet with numbered IDs, sign tags, grain arrows, and offcuts."""
    part_by_id = {p.part_id: p for p in parts}

    sheet_blocks: list[str] = []
    for sheet in job.sheets:
        sh = sheet.height_mm
        sw = sheet.width_mm
        m = sheet.margin_mm

        paths_svg: list[str] = []
        labels_svg: list[str] = []
        table_rows: list[str] = []

        for idx, pl in enumerate(sheet.placements, start=1):
            part = part_by_id[pl.part_id]
            poly = transform_shapely_polygon(
                part.validation_polygon.to_shapely(),
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            d = _poly_to_svg_d(poly, sh)
            fill = "#f59e0b" if pl.containment_depth >= 1 else "#60a5fa"
            paths_svg.append(
                f'<path d="{d}" fill="{fill}" fill-opacity="0.35" fill-rule="evenodd" '
                f'stroke="#0f172a" stroke-width="1.5"/>'
            )
            rp = poly.representative_point()
            lx, ly = rp.x, sh - rp.y
            font_sz = max(11.0, min(22.0, min(part.width_mm, part.height_mm) * 0.16))
            sign_badge = f" ({html.escape(pl.sign_name)})" if pl.sign_name else ""
            labels_svg.append(
                f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" dominant-baseline="central" '
                f'font-size="{font_sz:.1f}" font-weight="bold" fill="#0f172a">#{idx} {html.escape(pl.label)}</text>'
            )
            if pl.sign_name:
                labels_svg.append(
                    f'<text x="{lx:.1f}" y="{ly + font_sz * 0.95:.1f}" text-anchor="middle" '
                    f'font-size="{max(9.0, font_sz * 0.55):.1f}" fill="#334155">{html.escape(pl.sign_name)}</text>'
                )

            table_rows.append(
                f"<tr><td>#{idx}</td><td>{html.escape(pl.instance_id)}</td>"
                f"<td>{html.escape(pl.label)}{sign_badge}</td>"
                f"<td>D{pl.containment_depth}</td><td>{pl.angle_deg:.0f}&deg;</td>"
                f"<td>({pl.x_mm:.1f}, {pl.y_mm:.1f})</td></tr>"
            )

        # Offcut box (exact Y-up -> SVG Y-down conversion)
        offcut_svg = ""
        if sheet.largest_offcut_w_mm > 5.0 and sheet.largest_offcut_h_mm > 5.0:
            ox = sheet.largest_offcut_x_mm
            oy = sh - (sheet.largest_offcut_y_mm + sheet.largest_offcut_h_mm)
            offcut_svg = (
                f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{sheet.largest_offcut_w_mm:.1f}" '
                f'height="{sheet.largest_offcut_h_mm:.1f}" fill="#10b981" fill-opacity="0.12" '
                f'stroke="#059669" stroke-width="2" stroke-dasharray="12,6"/>'
                f'<text x="{ox + sheet.largest_offcut_w_mm / 2:.1f}" y="{oy + 35:.1f}" '
                f'text-anchor="middle" font-size="22" font-weight="bold" fill="#047857">'
                f'OFFCUT {sheet.largest_offcut_w_mm:.0f} x {sheet.largest_offcut_h_mm:.0f} mm</text>'
            )

        grain_label = (
            "Grain -> X (Horizontal)"
            if sheet.grain_axis == "X"
            else ("Grain ^ Y (Vertical)" if sheet.grain_axis == "Y" else "Grain: NONE (MDF)")
        )

        sheet_warnings = [w for w in job.warnings if w.sheet_index == sheet.sheet_index]
        warn_html = ""
        if sheet_warnings:
            items_li = "".join(f"<li>{html.escape(w.message)}</li>" for w in sheet_warnings)
            warn_html = f'<div class="warn-box"><strong>CNC / Shop Warnings:</strong><ul>{items_li}</ul></div>'

        svg = (
            f'<svg viewBox="0 0 {sw:.1f} {sh:.1f}" class="sheet-svg">'
            f'<rect x="0" y="0" width="{sw:.1f}" height="{sh:.1f}" fill="#ffffff" stroke="#0f172a" stroke-width="3"/>'
            f'<rect x="{m:.1f}" y="{m:.1f}" width="{sw - 2 * m:.1f}" height="{sh - 2 * m:.1f}" '
            f'fill="none" stroke="#ef4444" stroke-width="2" stroke-dasharray="10,6"/>'
            f"{offcut_svg}"
            f"{''.join(paths_svg)}"
            f"{''.join(labels_svg)}"
            f"</svg>"
        )

        sheet_blocks.append(
            f'<section class="sheet-page">'
            f'<h2>Sheet {sheet.sheet_index + 1}: {html.escape(sheet.sheet_name)} '
            f'({sw:.0f} &times; {sh:.0f} mm) &mdash; {html.escape(grain_label)}</h2>'
            f'<p class="meta">Parts: {len(sheet.placements)} | Gross Util: {sheet.gross_utilization_pct:.1f}% | '
            f'Net Util: {sheet.net_utilization_pct:.1f}% | Largest Offcut: '
            f'{sheet.largest_offcut_w_mm:.0f} &times; {sheet.largest_offcut_h_mm:.0f} mm</p>'
            f"{svg}"
            f"{warn_html}"
            f'<table><thead><tr><th>#</th><th>Instance ID</th><th>Part / Sign</th>'
            f'<th>Depth</th><th>Rot</th><th>Origin (mm)</th></tr></thead>'
            f"<tbody>{''.join(table_rows)}</tbody></table>"
            f"</section>"
        )

    cost_text = f" | Est. Cost: INR {job.kpis.total_cost_inr:,.0f}" if job.kpis.total_cost_inr is not None else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>WoodNest Printable Shop Sheet — {html.escape(job.job_id)}</title>
<style>
  body {{ font-family: Arial, sans-serif; margin: 20px; color: #0f172a; }}
  .kpi-bar {{ background: #f1f5f9; padding: 12px 16px; border-radius: 6px; margin-bottom: 18px; }}
  .notice {{ font-size: 13px; color: #334155; margin-top: 4px; }}
  .sheet-page {{ page-break-after: always; margin-bottom: 28px; }}
  .sheet-svg {{ width: 100%; max-height: 520px; border: 1px solid #cbd5e1; background: #fff; }}
  .meta {{ color: #334155; font-size: 14px; margin: 4px 0 10px; }}
  .warn-box {{ background: #fffbeb; border: 1px solid #f59e0b; padding: 10px; margin: 10px 0; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4px 8px; text-align: left; }}
  th {{ background: #e2e8f0; }}
</style>
</head>
<body>
  <div class="kpi-bar">
    <strong>WoodNest Shop Sheet ({html.escape(job.job_id)})</strong> &mdash;
    Sheets Used: {job.kpis.total_sheets_used} (New Full: {job.kpis.new_full_sheets_used}, Offcuts: {job.kpis.offcut_sheets_used}) |
    Placed: {job.validation.placed_count}/{job.validation.requested_count} |
    Gross Util: {job.kpis.gross_utilization_pct:.1f}%{cost_text}
    <div class="notice">{html.escape(job.kerf_notice)}</div>
  </div>
  {''.join(sheet_blocks)}
</body>
</html>"""
