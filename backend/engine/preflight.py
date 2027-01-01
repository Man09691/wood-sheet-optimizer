"""Pre-Flight checker: bed bounds, CNC tool-size guard, grain-axis & 15-deg rotation guard, oversize & unreachable features."""

from __future__ import annotations

from typing import Sequence

from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon, box

from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NormalizedPart,
    PreFlightIssue,
    PreFlightReport,
    StockSheet,
)


def resolve_allowed_rotations(
    sheet: StockSheet,
    part: NormalizedPart,
    material: MaterialSettings,
) -> list[int]:
    """Resolve allowed rotation angles (deg) relative to stock.grain_axis and part.grain_angle_deg."""
    if material.preset == "mdf_plain":
        if material.rotation_step_deg == 15:
            return [i * 15 for i in range(24)]
        return sorted({int(a) % 360 for a in material.allowed_rotations_deg})

    if sheet.grain_axis == "NONE":
        if material.rotation_step_deg == 15:
            return [i * 15 for i in range(24)]
        return sorted({int(a) % 360 for a in material.allowed_rotations_deg})

    base_angles = [0, 180] if material.preset == "plywood_grain" else [0]
    axis_offset = 0 if sheet.grain_axis == "X" else 90
    resolved = sorted(
        {(axis_offset + base - int(part.grain_angle_deg)) % 360 for base in base_angles}
    )
    return resolved


def _rotated_bbox_dims(part: NormalizedPart, angle_deg: int) -> tuple[float, float]:
    a = angle_deg % 360
    if a in (0, 180):
        return (part.width_mm, part.height_mm)
    if a in (90, 270):
        return (part.height_mm, part.width_mm)
    rot = affinity.rotate(part.validation_polygon.to_shapely(), float(a), origin=(0.0, 0.0))
    minx, miny, maxx, maxy = rot.bounds
    return (float(maxx - minx), float(maxy - miny))


def _check_unreachable_cnc_features(
    part: NormalizedPart, bit_diameter_mm: float
) -> list[str]:
    """Detect holes, narrow slots, and sharp concave corners unreachable by a circular CNC bit."""
    if bit_diameter_mm <= 0.0:
        return []

    r = bit_diameter_mm / 2.0
    poly = part.validation_polygon.to_shapely()
    findings: list[str] = []

    for idx, hole_ring in enumerate(poly.interiors):
        hole_poly = ShapelyPolygon(hole_ring)
        if hole_poly.buffer(-r).is_empty:
            findings.append(
                f"hole #{idx + 1} (area {hole_poly.area:.1f} mm^2) is narrower than {bit_diameter_mm:.1f} mm bit"
            )

    minx, miny, maxx, maxy = poly.bounds
    pad = bit_diameter_mm * 3.0 + 5.0
    outer_env = box(minx - pad, miny - pad, maxx + pad, maxy + pad).buffer(r)
    waste = outer_env.difference(poly)
    reachable_waste = waste.buffer(-r).buffer(r)
    unreachable = waste.difference(reachable_waste)

    if unreachable.area > 0.5:
        findings.append(
            f"{unreachable.area:.1f} mm^2 of narrow slot / sharp internal corner area cannot be reached by {bit_diameter_mm:.1f} mm bit"
        )
    return findings


def run_preflight(
    parts: Sequence[NormalizedPart],
    stock_sheets: Sequence[StockSheet],
    machine: MachineSettings,
    material: MaterialSettings,
    unit_confirmed: bool = True,
) -> PreFlightReport:
    """Validate all manufacturing & geometry prerequisites BEFORE invoking packingsolver."""
    issues: list[PreFlightIssue] = []

    # 1. Unit confirmation gate
    if not unit_confirmed:
        issues.append(
            PreFlightIssue(
                code="unit_unconfirmed",
                severity="blocker",
                part_id=None,
                message="Import units (mm / cm / inch) must be explicitly confirmed before nesting.",
            )
        )

    # 2. Hard CNC tool-size guard: clearance_mm >= bit_diameter_mm
    if machine.preset == "cnc_router" and machine.clearance_mm + 1e-6 < machine.bit_diameter_mm:
        issues.append(
            PreFlightIssue(
                code="cnc_clearance_below_bit",
                severity="blocker",
                part_id=None,
                message=(
                    f"CNC part-to-part clearance ({machine.clearance_mm:.2f} mm) cannot be less than "
                    f"router bit diameter ({machine.bit_diameter_mm:.2f} mm)."
                ),
            )
        )

    # 3. 15-degree fine rotation guard: forbidden when grain is active
    uses_fine_angles = material.rotation_step_deg == 15 or any(
        (int(a) % 90) != 0 for a in material.allowed_rotations_deg
    )
    if uses_fine_angles:
        has_grain_sheet = any(s.grain_axis != "NONE" for s in stock_sheets)
        if material.preset != "mdf_plain" or has_grain_sheet:
            issues.append(
                PreFlightIssue(
                    code="grain_rotation_conflict",
                    severity="blocker",
                    part_id=None,
                    message=(
                        "15-degree fine rotation is only allowed on non-directional materials "
                        "(Plain MDF with stock grain_axis='NONE'). Disable 15° steps or switch to Plain MDF."
                    ),
                )
            )

    # 4. Machine bed size guard
    valid_sheets: list[StockSheet] = []
    for sheet in stock_sheets:
        if (
            sheet.width_mm > machine.bed_width_mm + 1e-6
            or sheet.height_mm > machine.bed_height_mm + 1e-6
        ):
            issues.append(
                PreFlightIssue(
                    code="sheet_exceeds_bed",
                    severity="blocker",
                    part_id=None,
                    message=(
                        f"Stock sheet '{sheet.name}' ({sheet.width_mm:.1f} x {sheet.height_mm:.1f} mm) "
                        f"exceeds machine bed ({machine.bed_width_mm:.1f} x {machine.bed_height_mm:.1f} mm)."
                    ),
                )
            )
        else:
            valid_sheets.append(sheet)

    # 5. Oversize part check against usable area of available stock sheets at allowed grain rotations
    eps = 1e-6
    candidate_sheets = valid_sheets if valid_sheets else list(stock_sheets)
    for part in parts:
        fits_any = False
        for sheet in candidate_sheets:
            usable_w = sheet.width_mm - 2.0 * machine.margin_mm
            usable_h = sheet.height_mm - 2.0 * machine.margin_mm
            if usable_w <= 0.0 or usable_h <= 0.0:
                continue
            for angle in resolve_allowed_rotations(sheet, part, material):
                rw, rh = _rotated_bbox_dims(part, angle)
                if rw <= usable_w + eps and rh <= usable_h + eps:
                    fits_any = True
                    break
            if fits_any:
                break

        if not fits_any:
            issues.append(
                PreFlightIssue(
                    code="oversize_part",
                    severity="blocker",
                    part_id=part.part_id,
                    message=(
                        f"Part '{part.label}' ({part.part_id}, {part.width_mm:.1f} x {part.height_mm:.1f} mm) "
                        f"does not fit inside usable sheet margins ({machine.margin_mm:.1f} mm) "
                        f"at allowed grain rotations."
                    ),
                )
            )

    # 6. Unreachable holes / slots / corners check in CNC Router mode
    if machine.preset == "cnc_router" and machine.bit_diameter_mm > 0.0:
        for part in parts:
            findings = _check_unreachable_cnc_features(part, machine.bit_diameter_mm)
            if findings:
                issues.append(
                    PreFlightIssue(
                        code="unreachable_feature",
                        severity="warning",
                        part_id=part.part_id,
                        message=f"Part '{part.label}' ({part.part_id}): " + "; ".join(findings),
                    )
                )

    can_solve = not any(issue.severity == "blocker" for issue in issues)
    return PreFlightReport(can_solve=can_solve, issues=issues)
