"""Post-solve Shapely-verified Hole-Filler & Last-Sheet Compactor."""

from __future__ import annotations

from collections import Counter
import threading
from typing import Literal, Sequence

from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon, box

from backend.engine.preflight import resolve_allowed_rotations
from backend.engine.solver_adapter import AdapterPlacement, run_packingsolver_isolated
from backend.engine.validator import transform_shapely_polygon
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NormalizedPart,
    StockSheet,
)


def _find_fit_in_hole(
    cand_val_poly: ShapelyPolygon,
    host_outer_poly: ShapelyPolygon,
    host_hole_raw: ShapelyPolygon,
    existing_in_hole: Sequence[ShapelyPolygon],
    usable_sheet_box: ShapelyPolygon,
    allowed_angles: Sequence[int],
    clearance_mm: float,
) -> tuple[float, float, float, ShapelyPolygon] | None:
    """Try placing cand_val_poly inside host_hole_raw with strict >= clearance_mm + 0.05 mm safety."""
    safe_gap = float(clearance_mm) + 0.05
    hole_rem = host_hole_raw
    for ep in existing_in_hole:
        hole_rem = hole_rem.difference(ep.buffer(safe_gap))
    usable_hole = hole_rem.buffer(-safe_gap)
    if usable_hole.is_empty or usable_hole.area < 10.0:
        return None

    uh_minx, uh_miny, uh_maxx, uh_maxy = usable_hole.bounds
    rep = usable_hole.representative_point()
    cen = usable_hole.centroid
    uh_cx = 0.5 * (uh_minx + uh_maxx)
    uh_cy = 0.5 * (uh_miny + uh_maxy)

    for ang in allowed_angles:
        rot_poly = affinity.rotate(cand_val_poly, float(ang), origin=(0.0, 0.0))
        if rot_poly.area > usable_hole.area + 1e-3:
            continue
        r_minx, r_miny, r_maxx, r_maxy = rot_poly.bounds
        rw = r_maxx - r_minx
        rh = r_maxy - r_miny
        if rw > (uh_maxx - uh_minx) + 1e-3 or rh > (uh_maxy - uh_miny) + 1e-3:
            continue

        r_cx = 0.5 * (r_minx + r_maxx)
        r_cy = 0.5 * (r_miny + r_maxy)
        r_cen = rot_poly.centroid

        candidate_offsets: list[tuple[float, float]] = [
            (uh_cx - r_cx, uh_cy - r_cy),
            (cen.x - r_cen.x, cen.y - r_cen.y),
            (rep.x - r_cen.x, rep.y - r_cen.y),
        ]

        dx_min = uh_minx - r_minx
        dx_max = uh_maxx - r_maxx
        dy_min = uh_miny - r_miny
        dy_max = uh_maxy - r_maxy
        if dx_max >= dx_min and dy_max >= dy_min:
            for ix in (0.0, 0.25, 0.5, 0.75, 1.0):
                for iy in (0.0, 0.25, 0.5, 0.75, 1.0):
                    candidate_offsets.append(
                        (dx_min + ix * (dx_max - dx_min), dy_min + iy * (dy_max - dy_min))
                    )

        for tx, ty in candidate_offsets:
            placed = affinity.translate(rot_poly, xoff=tx, yoff=ty)
            if not usable_sheet_box.covers(placed):
                continue
            if not host_hole_raw.covers(placed):
                continue
            if placed.distance(host_outer_poly) < safe_gap:
                continue
            if any(placed.distance(ep) < safe_gap for ep in existing_in_hole):
                continue
            return (float(tx), float(ty), float(ang), placed)
    return None


def optimize_holes_and_compact(
    bins: list[tuple[StockSheet, list[AdapterPlacement]]],
    parts: Sequence[NormalizedPart],
    machine: MachineSettings,
    material: MaterialSettings,
    direction: Literal["along_x", "along_y"],
    cancel_event: threading.Event | None = None,
    memory_limit_mb: float = 2048.0,
) -> tuple[list[tuple[StockSheet, list[AdapterPlacement]]], float, float]:
    """Relocate eligible small last-sheet parts into unused holes, drop emptied sheet, and re-compact."""
    if not bins:
        return bins, 0.0, 0.0

    part_by_id = {p.part_id: p for p in parts}
    val_poly_cache = {p.part_id: p.validation_polygon.to_shapely() for p in parts}
    working_bins: list[tuple[StockSheet, list[AdapterPlacement]]] = [
        (s, list(pls)) for s, pls in bins if pls
    ]
    if not working_bins:
        return [], 0.0, 0.0

    # Build Shapely polygons for all placed parts per sheet
    sheet_polys: list[list[ShapelyPolygon]] = []
    for _stock, pls in working_bins:
        polys = [
            transform_shapely_polygon(
                val_poly_cache[pl.part_id],
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            for pl in pls
        ]
        sheet_polys.append(polys)

    # Identify host holes across sheets 0..K-2 (or sheet 0 when K==1)
    K = len(working_bins)
    host_sheet_indices = list(range(K - 1)) if K >= 2 else [0]

    # Track each host hole: (sheet_idx, host_pl_idx, host_outer_poly, hole_poly, existing_in_hole)
    host_holes: list[tuple[int, int, ShapelyPolygon, ShapelyPolygon, list[ShapelyPolygon]]] = []
    for s_idx in host_sheet_indices:
        polys = sheet_polys[s_idx]
        for h_idx, h_poly in enumerate(polys):
            for ring in h_poly.interiors:
                hole_raw = ShapelyPolygon(ring)
                if hole_raw.buffer(-(machine.clearance_mm + 0.1)).is_empty:
                    continue
                existing = [
                    other
                    for o_idx, other in enumerate(polys)
                    if o_idx != h_idx and hole_raw.buffer(1e-4).covers(other)
                ]
                host_holes.append((s_idx, h_idx, h_poly, hole_raw, existing))

    if not host_holes:
        return working_bins, 0.0, 0.0

    last_idx = K - 1
    last_stock, last_pls = working_bins[last_idx]
    last_polys = sheet_polys[last_idx]

    # Candidate indices from last sheet (smallest area first; if K==1, trailing right/top parts first)
    def _is_inside_any_hole(s_idx: int, pl_idx: int) -> bool:
        p = sheet_polys[s_idx][pl_idx]
        for j, other in enumerate(sheet_polys[s_idx]):
            if j == pl_idx:
                continue
            if any(ShapelyPolygon(r).buffer(1e-4).covers(p) for r in other.interiors):
                return True
        return False

    def _hosts_any_part(s_idx: int, pl_idx: int) -> bool:
        hp = sheet_polys[s_idx][pl_idx]
        if not hp.interiors:
            return False
        holes = [ShapelyPolygon(r) for r in hp.interiors]
        return any(
            j != pl_idx and any(hr.buffer(1e-4).covers(other) for hr in holes)
            for j, other in enumerate(sheet_polys[s_idx])
        )

    cand_indices = [
        idx
        for idx in range(len(last_pls))
        if not _is_inside_any_hole(last_idx, idx) and not _hosts_any_part(last_idx, idx)
    ]
    if K >= 2:
        cand_indices.sort(key=lambda idx: part_by_id[last_pls[idx].part_id].area_mm2)
    else:
        # On a single sheet, only relocate smaller trailing parts near the frontier
        cand_indices.sort(
            key=lambda idx: (
                part_by_id[last_pls[idx].part_id].area_mm2,
                -(last_polys[idx].bounds[2] if direction == "along_x" else last_polys[idx].bounds[3]),
            )
        )

    moved_indices: set[int] = set()
    max_hole_area = max(h[3].area for h in host_holes)

    for c_idx in cand_indices:
        cpl = last_pls[c_idx]
        cpart = part_by_id[cpl.part_id]
        if cpart.area_mm2 > max_hole_area:
            continue
        c_val = val_poly_cache[cpl.part_id]

        for h_entry in host_holes:
            h_sheet_idx, h_pl_idx, host_outer, hole_raw, existing = h_entry
            if h_sheet_idx == last_idx and h_pl_idx == c_idx:
                continue
            host_stock, host_pls = working_bins[h_sheet_idx]
            usable_box = box(
                machine.margin_mm,
                machine.margin_mm,
                host_stock.width_mm - machine.margin_mm,
                host_stock.height_mm - machine.margin_mm,
            )
            allowed = resolve_allowed_rotations(host_stock, cpart, material)
            fit = _find_fit_in_hole(
                cand_val_poly=c_val,
                host_outer_poly=host_outer,
                host_hole_raw=hole_raw,
                existing_in_hole=existing,
                usable_sheet_box=usable_box,
                allowed_angles=allowed,
                clearance_mm=machine.clearance_mm,
            )
            if fit is not None:
                tx, ty, ang, placed_poly = fit
                existing.append(placed_poly)
                host_pls.append(
                    AdapterPlacement(
                        item_index=cpl.item_index,
                        part_id=cpl.part_id,
                        x_mm=tx,
                        y_mm=ty,
                        angle_deg=ang,
                        mirror=False,
                    )
                )
                sheet_polys[h_sheet_idx].append(placed_poly)
                moved_indices.add(c_idx)
                break

    if not moved_indices:
        return working_bins, 0.0, 0.0

    remaining_last = [pl for i, pl in enumerate(last_pls) if i not in moved_indices]
    if not remaining_last:
        # Sheet eliminated!
        working_bins.pop(last_idx)
        return working_bins, 0.0, 0.0

    working_bins[last_idx] = (last_stock, remaining_last)

    # Re-compact the remaining parts on the last sheet if K >= 2 (quick 2s compaction solve)
    extra_wall = 0.0
    extra_ram = 0.0
    if K >= 2:
        rem_counts = Counter(pl.part_id for pl in remaining_last)
        rem_parts = [
            part_by_id[pid].model_copy(update={"quantity": qty})
            for pid, qty in rem_counts.items()
        ]
        rots = {
            p.part_id: resolve_allowed_rotations(last_stock, p, material)
            for p in rem_parts
        }
        old_polys = [
            transform_shapely_polygon(
                val_poly_cache[pl.part_id],
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            for pl in remaining_last
        ]
        old_span = (
            max(p.bounds[2] for p in old_polys)
            if direction == "along_x"
            else max(p.bounds[3] for p in old_polys)
        )

        obj = (
            "bin_packing_leftover_x"
            if direction == "along_x"
            else "bin_packing_leftover_y"
        )
        single_stock = last_stock.model_copy(update={"quantity": 1})
        try:
            comp_res = run_packingsolver_isolated(
                parts=rem_parts,
                stock_sheets=[single_stock],
                rotations_by_part_id=rots,
                clearance_mm=machine.clearance_mm,
                margin_mm=machine.margin_mm,
                time_limit_sec=2.0,
                objective=obj,
                memory_limit_mb=memory_limit_mb,
                cancel_event=cancel_event,
            )
            extra_wall = comp_res.wall_time_sec
            extra_ram = comp_res.peak_ram_mb
            if (
                comp_res.feasible
                and len(comp_res.bins) == 1
                and len(comp_res.bins[0].placements) == len(remaining_last)
            ):
                new_pls = comp_res.bins[0].placements
                new_polys = [
                    transform_shapely_polygon(
                        val_poly_cache[pl.part_id],
                        x_mm=pl.x_mm,
                        y_mm=pl.y_mm,
                        angle_deg=float(pl.angle_deg),
                        mirror=pl.mirror,
                    )
                    for pl in new_pls
                ]
                new_span = (
                    max(p.bounds[2] for p in new_polys)
                    if direction == "along_x"
                    else max(p.bounds[3] for p in new_polys)
                )
                if new_span < old_span - 1.0:
                    working_bins[last_idx] = (last_stock, new_pls)
        except Exception:
            pass

    return working_bins, extra_wall, extra_ram
