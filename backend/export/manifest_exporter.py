"""Structured JSON and CSV cut manifest exporters."""

from __future__ import annotations

import csv
import io

from backend.models.schemas import NestJobResponse


def build_cut_manifest_json(job: NestJobResponse) -> dict:
    """Build structured JSON cut manifest matching SCHEMAS.json + audit & safety summaries."""
    placements_rows = []
    for sheet in job.sheets:
        for pl in sheet.placements:
            placements_rows.append(
                {
                    "sheet_index": sheet.sheet_index,
                    "sheet_name": sheet.sheet_name,
                    "grain_axis": sheet.grain_axis,
                    "instance_id": pl.instance_id,
                    "part_id": pl.part_id,
                    "label": pl.label,
                    "sign_name": pl.sign_name,
                    "containment_depth": pl.containment_depth,
                    "parent_placement_id": pl.parent_placement_id,
                    "x_mm": round(pl.x_mm, 4),
                    "y_mm": round(pl.y_mm, 4),
                    "angle_deg": pl.angle_deg,
                }
            )

    return {
        "job_id": job.job_id,
        "status": job.status,
        "selected_strategy": job.selected_strategy,
        "kerf_notice": job.kerf_notice,
        "cam_disclaimer": job.cam_disclaimer,
        "kpis": job.kpis.model_dump(),
        "validation_report": job.validation.model_dump(),
        "unplaced_parts": [u.model_dump() for u in job.unplaced_parts],
        "safety_warnings": [w.model_dump() for w in job.warnings],
        "placements": placements_rows,
    }


def render_cut_manifest_csv(job: NestJobResponse) -> str:
    """Render cut manifest as clean CSV for shop-floor spreadsheets."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "sheet_index",
            "sheet_name",
            "grain_axis",
            "instance_id",
            "part_id",
            "label",
            "sign_name",
            "containment_depth",
            "parent_placement_id",
            "x_mm",
            "y_mm",
            "angle_deg",
            "status",
        ]
    )
    for sheet in job.sheets:
        for pl in sheet.placements:
            writer.writerow(
                [
                    sheet.sheet_index + 1,
                    sheet.sheet_name,
                    sheet.grain_axis,
                    pl.instance_id,
                    pl.part_id,
                    pl.label,
                    pl.sign_name or "",
                    f"D{pl.containment_depth}",
                    pl.parent_placement_id or "",
                    f"{pl.x_mm:.3f}",
                    f"{pl.y_mm:.3f}",
                    f"{pl.angle_deg:.0f}",
                    "PLACED",
                ]
            )
    for up in job.unplaced_parts:
        writer.writerow(
            [
                "",
                "",
                "",
                "",
                up.part_id,
                up.label,
                "",
                "",
                "",
                "",
                "",
                "",
                f"UNPLACED ({up.unplaced_quantity}): {up.reason}",
            ]
        )
    return buf.getvalue()
