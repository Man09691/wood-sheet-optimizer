"""Independent 0.005 mm Shapely + STRtree validator, containment depth analyzer, and safety alerts."""

from __future__ import annotations

from collections import Counter
from typing import Sequence

from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.strtree import STRtree

from backend.engine.preflight import resolve_allowed_rotations
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NormalizedPart,
    Placement,
    PreFlightReport,
    SafetyWarning,
    SheetResult,
    StockSheet,
    UnplacedPart,
    ValidationReport,
)

_EPS_BOUNDARY_MM = 1e-4
_EPS_GAP_MM = 1e-4
_EPS_OVERLAP_AREA = 1e-6


def transform_shapely_polygon(
    poly: ShapelyPolygon, x_mm: float, y_mm: float, angle_deg: float, mirror: bool = False
) -> ShapelyPolygon:
    """Apply Contract 1 transform: (1) mirror -> (2) rotate(origin) -> (3) translate."""
    g = poly
    if mirror:
        g = affinity.scale(g, xfact=-1.0, yfact=1.0, origin=(0.0, 0.0))
    if abs(angle_deg) > 1e-12:
        g = affinity.rotate(g, angle_deg, origin=(0.0, 0.0))
    return affinity.translate(g, xoff=x_mm, yoff=y_mm)


def validate_and_enrich_solution(
    parts: Sequence[NormalizedPart],
    sheets: Sequence[SheetResult],
    stock_by_id: dict[str, StockSheet],
    machine: MachineSettings,
    material: MaterialSettings,
    unplaced_parts: Sequence[UnplacedPart] = (),
    preflight: PreFlightReport | None = None,
) -> tuple[list[SheetResult], ValidationReport, list[SafetyWarning]]:
    """Verify placement math on 0.005 mm immutable curves, compute containment depth, and emit safety warnings."""
    part_by_id = {p.part_id: p for p in parts}
    val_poly_cache = {p.part_id: p.validation_polygon.to_shapely() for p in parts}

    requested_by_id: dict[str, int] = {p.part_id: int(p.quantity) for p in parts}
    requested_total = sum(requested_by_id.values())

    placed_by_id: Counter[str] = Counter()
    unplaced_by_id: Counter[str] = Counter()
    for u in unplaced_parts:
        unplaced_by_id[u.part_id] += int(u.unplaced_quantity)

    min_euclid_dist: float | None = None
    overlap_count = 0
    spacing_violation_count = 0
    boundary_violation_count = 0
    max_overshoot_mm = 0.0
    rotation_violation_count = 0
    parts_in_holes_count = 0
    diagnostics: list[str] = []
    warnings: list[SafetyWarning] = []
    enriched_sheets: list[SheetResult] = []

    # Map preflight unreachable features by part_id
    preflight_unreachable: dict[str, list[str]] = {}
    if preflight is not None:
        for issue in preflight.issues:
            if issue.code == "unreachable_feature" and issue.part_id:
                preflight_unreachable.setdefault(issue.part_id, []).append(issue.message)

    warned_unreachable_per_part: set[str] = set()

    for sheet in sheets:
        if not sheet.placements:
            diagnostics.append(f"Empty sheet {sheet.sheet_index} was not stripped.")
            continue

        stock = stock_by_id.get(sheet.stock_sheet_id)
        placed_polys: list[ShapelyPolygon] = []

        for pl in sheet.placements:
            part = part_by_id.get(pl.part_id)
            if part is None:
                diagnostics.append(f"Unknown part_id {pl.part_id!r} on sheet {sheet.sheet_index}.")
                continue

            placed_by_id[pl.part_id] += 1
            placed_poly = transform_shapely_polygon(
                val_poly_cache[pl.part_id],
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            placed_polys.append(placed_poly)

            # 1. Boundary check against [margin, w - margin] x [margin, h - margin]
            minx, miny, maxx, maxy = placed_poly.bounds
            overshoot = max(
                sheet.margin_mm - minx,
                sheet.margin_mm - miny,
                maxx - (sheet.width_mm - sheet.margin_mm),
                maxy - (sheet.height_mm - sheet.margin_mm),
                0.0,
            )
            if overshoot > max_overshoot_mm:
                max_overshoot_mm = float(overshoot)
            if overshoot > _EPS_BOUNDARY_MM:
                boundary_violation_count += 1
                diagnostics.append(
                    f"Boundary violation on sheet {sheet.sheet_index} ({pl.instance_id}, "
                    f"part {pl.part_id}): overshoot={overshoot:.4f} mm, bbox=({minx:.2f},{miny:.2f})..({maxx:.2f},{maxy:.2f})."
                )

            # 2. Rotation / grain compliance
            if stock is not None:
                allowed = resolve_allowed_rotations(stock, part, material)
            else:
                allowed = [int(a) % 360 for a in material.allowed_rotations_deg]
            if int(round(pl.angle_deg)) % 360 not in allowed:
                rotation_violation_count += 1
                diagnostics.append(
                    f"Rotation violation on sheet {sheet.sheet_index} ({pl.instance_id}): "
                    f"angle={pl.angle_deg} not in allowed {allowed}."
                )

            # 3. CNC small-part vacuum shift warning
            area_cm2 = part.area_mm2 / 100.0
            if (
                machine.preset == "cnc_router"
                and machine.small_part_threshold_cm2 > 0.0
                and area_cm2 < machine.small_part_threshold_cm2
            ):
                warnings.append(
                    SafetyWarning(
                        warning_type="small_part_vacuum_shift",
                        severity="warning",
                        sheet_index=sheet.sheet_index,
                        instance_id=pl.instance_id,
                        part_id=pl.part_id,
                        message=(
                            f"Part '{pl.label}' ({pl.instance_id}, {area_cm2:.1f} cm^2) is below "
                            f"{machine.small_part_threshold_cm2:.0f} cm^2 CNC vacuum threshold; add tabs or onion skin."
                        ),
                        metric_value=round(area_cm2, 2),
                    )
                )

            # 4. Carry forward preflight unreachable feature warnings per part_id
            if pl.part_id in preflight_unreachable and pl.part_id not in warned_unreachable_per_part:
                warned_unreachable_per_part.add(pl.part_id)
                for msg in preflight_unreachable[pl.part_id]:
                    wtype = (
                        "unreachable_hole_or_slot"
                        if "hole" in msg.lower() or "slot" in msg.lower()
                        else "unreachable_internal_corner"
                    )
                    warnings.append(
                        SafetyWarning(
                            warning_type=wtype,
                            severity="warning",
                            sheet_index=sheet.sheet_index,
                            instance_id=pl.instance_id,
                            part_id=pl.part_id,
                            message=msg,
                            metric_value=machine.bit_diameter_mm,
                        )
                    )

        # 5. Pair-wise STRtree distance & overlap check (on 0.005 mm curves)
        n_placed = len(placed_polys)
        if n_placed >= 2:
            tree = STRtree(placed_polys)
            indices, distances = tree.query_nearest(
                placed_polys, exclusive=True, all_matches=True, return_distance=True
            )
            seen_pairs: set[tuple[int, int]] = set()
            for idx_a, idx_b, dist in zip(indices[0], indices[1], distances):
                a, b = int(idx_a), int(idx_b)
                pair = (min(a, b), max(a, b))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                d = float(dist)
                if min_euclid_dist is None or d < min_euclid_dist:
                    min_euclid_dist = d

                inter_area = placed_polys[a].intersection(placed_polys[b]).area
                if inter_area > _EPS_OVERLAP_AREA:
                    overlap_count += 1
                    diagnostics.append(
                        f"Overlap on sheet {sheet.sheet_index} between "
                        f"{sheet.placements[a].instance_id} and {sheet.placements[b].instance_id}: "
                        f"area={inter_area:.4f} mm^2."
                    )
                if d + _EPS_GAP_MM < machine.clearance_mm:
                    spacing_violation_count += 1
                    diagnostics.append(
                        f"Clearance breach on sheet {sheet.sheet_index} between "
                        f"{sheet.placements[a].instance_id} and {sheet.placements[b].instance_id}: "
                        f"distance={d:.4f} mm < required {machine.clearance_mm:.2f} mm."
                    )

        # 6. Compute containment depth & parent_placement_id on this sheet
        hole_polys_by_idx: list[list[ShapelyPolygon]] = [
            [ShapelyPolygon(ring) for ring in p.interiors] for p in placed_polys
        ]
        immediate_parent_idx: list[int | None] = [None] * n_placed
        depths: list[int] = [0] * n_placed

        for i in range(n_placed):
            pi = placed_polys[i]
            enclosing: list[tuple[float, int]] = []
            for j in range(n_placed):
                if i == j or not hole_polys_by_idx[j]:
                    continue
                for hp in hole_polys_by_idx[j]:
                    if hp.area > pi.area and hp.buffer(1e-4).covers(pi):
                        enclosing.append((hp.area, j))
                        break
            depths[i] = len(enclosing)
            if enclosing:
                enclosing.sort(key=lambda item: item[0])
                immediate_parent_idx[i] = enclosing[0][1]

        updated_placements: list[Placement] = []
        for idx, pl in enumerate(sheet.placements):
            depth = depths[idx]
            parent_idx = immediate_parent_idx[idx]
            parent_id = sheet.placements[parent_idx].instance_id if parent_idx is not None else None
            if depth >= 1:
                parts_in_holes_count += 1
                warnings.append(
                    SafetyWarning(
                        warning_type="loose_waste_ring",
                        severity="warning",
                        sheet_index=sheet.sheet_index,
                        instance_id=pl.instance_id,
                        part_id=pl.part_id,
                        message=(
                            f"Part '{pl.label}' ({pl.instance_id}) is nested inside hole of {parent_id} "
                            f"(depth D{depth}); add tabs or onion skin so inner waste ring does not shift."
                        ),
                        metric_value=float(depth),
                    )
                )
            updated_placements.append(
                pl.model_copy(
                    update={
                        "containment_depth": depth,
                        "parent_placement_id": parent_id,
                    }
                )
            )

        enriched_sheets.append(sheet.model_copy(update={"placements": updated_placements}))

    # 7. Exact quantity accounting: placed + unplaced == requested
    placed_total = sum(placed_by_id.values())
    unplaced_total = sum(unplaced_by_id.values())
    accounting_ok = (placed_total + unplaced_total) == requested_total
    if not accounting_ok:
        diagnostics.append(
            f"Quantity mismatch: placed({placed_total}) + unplaced({unplaced_total}) != requested({requested_total})."
        )
    for pid, req_qty in requested_by_id.items():
        got = placed_by_id[pid] + unplaced_by_id[pid]
        if got != req_qty:
            accounting_ok = False
            diagnostics.append(
                f"Part {pid!r} accounting mismatch: placed({placed_by_id[pid]}) + "
                f"unplaced({unplaced_by_id[pid]}) != requested({req_qty})."
            )

    passed = (
        placed_total > 0
        and accounting_ok
        and overlap_count == 0
        and spacing_violation_count == 0
        and boundary_violation_count == 0
        and rotation_violation_count == 0
    )

    report = ValidationReport(
        passed=passed,
        dxf_export_allowed=passed,
        validation_chord_tol_mm=0.005,
        requested_count=requested_total,
        placed_count=placed_total,
        unplaced_count=unplaced_total,
        min_euclidean_distance_mm=round(min_euclid_dist, 6) if min_euclid_dist is not None else None,
        overlap_count=overlap_count,
        boundary_violation_count=boundary_violation_count,
        max_overshoot_mm=round(max_overshoot_mm, 6),
        rotation_violation_count=rotation_violation_count,
        parts_in_holes_count=parts_in_holes_count,
        diagnostics=diagnostics,
    )
    return enriched_sheets, report, warnings
