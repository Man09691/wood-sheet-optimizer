"""Nesting job orchestrator: Pre-Flight, Nest Direction, Dual Offcut Solve, Hole-Filler, 3-Tier Ranking."""

from __future__ import annotations

import math
import threading
from typing import Literal, Sequence
import uuid

from backend.engine.post_optimizer import optimize_holes_and_compact
from backend.engine.preflight import resolve_allowed_rotations, run_preflight
from backend.engine.solver_adapter import (
    AdapterSolveResult,
    SolverObjectiveName,
    run_packingsolver_isolated,
)
from backend.engine.validator import transform_shapely_polygon, validate_and_enrich_solution
from backend.models.schemas import (
    KpiSummary,
    MachineSettings,
    MaterialSettings,
    NestCandidateOption,
    NestJobRequest,
    NestJobResponse,
    NormalizedPart,
    Placement,
    PreFlightReport,
    SheetResult,
    StockSheet,
    UnplacedPart,
    ValidationReport,
)

KERF_NOTICE = (
    "Exported DXF ($INSUNITS=4, mm) contains exact 1:1 finished part outlines. "
    "Apply tool kerf compensation in your CAM software."
)
CAM_DISCLAIMER = (
    "ezdxf round-trip verifies geometry math only; verify in your CAM software "
    "and run an air cut or scrap cut before production."
)


def _largest_free_rectangle(
    usable_x0: float,
    usable_y0: float,
    usable_x1: float,
    usable_y1: float,
    bboxes: Sequence[tuple[float, float, float, float]],
) -> tuple[float, float, float, float]:
    """Compute exact largest obstacle-free axis-aligned rectangle (x, y, w, h) in Y-up mm."""
    if usable_x1 <= usable_x0 or usable_y1 <= usable_y0:
        return (usable_x0, usable_y0, 0.0, 0.0)
    if not bboxes:
        x0 = math.ceil(usable_x0 * 100.0) / 100.0
        y0 = math.ceil(usable_y0 * 100.0) / 100.0
        x1 = math.floor(usable_x1 * 100.0) / 100.0
        y1 = math.floor(usable_y1 * 100.0) / 100.0
        return (x0, y0, max(0.0, round(x1 - x0, 2)), max(0.0, round(y1 - y0, 2)))

    xs = sorted(
        {usable_x0, usable_x1}
        | {max(usable_x0, min(usable_x1, b[0])) for b in bboxes}
        | {max(usable_x0, min(usable_x1, b[2])) for b in bboxes}
    )
    ys = sorted(
        {usable_y0, usable_y1}
        | {max(usable_y0, min(usable_y1, b[1])) for b in bboxes}
        | {max(usable_y0, min(usable_y1, b[3])) for b in bboxes}
    )
    nx = len(xs) - 1
    ny = len(ys) - 1
    if nx <= 0 or ny <= 0:
        return (usable_x0, usable_y0, 0.0, 0.0)

    occ = [[False] * nx for _ in range(ny)]
    for bminx, bminy, bmaxx, bmaxy in bboxes:
        for iy in range(ny):
            cy = 0.5 * (ys[iy] + ys[iy + 1])
            if not (bminy < cy < bmaxy):
                continue
            for ix in range(nx):
                cx = 0.5 * (xs[ix] + xs[ix + 1])
                if bminx < cx < bmaxx:
                    occ[iy][ix] = True

    best_area = 0.0
    best_rect = (usable_x0, usable_y0, 0.0, 0.0)
    heights = [0.0] * nx

    for iy in range(ny):
        row_h = ys[iy + 1] - ys[iy]
        row_top = ys[iy + 1]
        for ix in range(nx):
            heights[ix] = 0.0 if occ[iy][ix] else heights[ix] + row_h

        for i in range(nx):
            if heights[i] <= 0.0:
                continue
            min_h = heights[i]
            for j in range(i, nx):
                if heights[j] <= 0.0:
                    break
                if heights[j] < min_h:
                    min_h = heights[j]
                w = xs[j + 1] - xs[i]
                area = w * min_h
                if area > best_area:
                    best_area = area
                    best_rect = (xs[i], row_top - min_h, w, min_h)

    rx0 = math.ceil(best_rect[0] * 100.0) / 100.0
    ry0 = math.ceil(best_rect[1] * 100.0) / 100.0
    rx1 = math.floor((best_rect[0] + best_rect[2]) * 100.0) / 100.0
    ry1 = math.floor((best_rect[1] + best_rect[3]) * 100.0) / 100.0
    return (
        rx0,
        ry0,
        max(0.0, round(rx1 - rx0, 2)),
        max(0.0, round(ry1 - ry0, 2)),
    )


def _resolve_sheet_group_rotations(
    sheets: Sequence[StockSheet],
    parts: Sequence[NormalizedPart],
    material: MaterialSettings,
) -> dict[str, list[int]]:
    ref_sheet = sheets[0]
    return {
        p.part_id: resolve_allowed_rotations(ref_sheet, p, material)
        for p in parts
    }


def _primary_objective(
    num_bin_types: int,
    direction: Literal["along_x", "along_y"],
    prefer_offcuts_first: bool,
) -> SolverObjectiveName:
    if prefer_offcuts_first and num_bin_types > 1:
        return "bin_packing"
    if num_bin_types == 1:
        return "bin_packing_leftover_x" if direction == "along_x" else "bin_packing_leftover_y"
    return (
        "variable_sized_bin_packing_leftover_x"
        if direction == "along_x"
        else "variable_sized_bin_packing_leftover_y"
    )


def _solve_stock_group(
    parts: Sequence[NormalizedPart],
    sheets: Sequence[StockSheet],
    machine: MachineSettings,
    material: MaterialSettings,
    direction: Literal["along_x", "along_y"],
    time_limit_sec: float,
    cancel_event: threading.Event | None,
    memory_limit_mb: float,
    prefer_offcuts_first: bool,
) -> tuple[list[tuple[StockSheet, list]], Literal["bin_packing", "knapsack_fallback"], float, float]:
    """Solve parts on a stock subset with direction control, Knapsack fallback, and empty-bin stripping."""
    if not parts or not sheets:
        return [], "bin_packing", 0.0, 0.0

    distinct_axes = {s.grain_axis for s in sheets}
    if len(distinct_axes) > 1 and material.preset != "mdf_plain":
        remaining = {p.part_id: p for p in parts}
        accum_bins: list[tuple[StockSheet, list]] = []
        total_wall = 0.0
        peak_ram = 0.0
        obj_used: Literal["bin_packing", "knapsack_fallback"] = "bin_packing"

        ordered_sheets = sorted(sheets, key=lambda s: (not s.use_first, s.grain_axis))
        groups: list[list[StockSheet]] = []
        for s in ordered_sheets:
            if not groups or groups[-1][0].grain_axis != s.grain_axis or groups[-1][0].use_first != s.use_first:
                groups.append([s])
            else:
                groups[-1].append(s)

        for g_idx, grp in enumerate(groups):
            rem_list = [p for p in remaining.values() if p.quantity > 0]
            if not rem_list:
                break
            is_last = g_idx == len(groups) - 1
            sub_obj: SolverObjectiveName
            if not is_last or grp[0].use_first:
                sub_obj = "knapsack"
            else:
                sub_obj = _primary_objective(len(grp), direction, False)

            rots = _resolve_sheet_group_rotations(grp, rem_list, material)
            res = run_packingsolver_isolated(
                parts=rem_list,
                stock_sheets=grp,
                rotations_by_part_id=rots,
                clearance_mm=machine.clearance_mm,
                margin_mm=machine.margin_mm,
                time_limit_sec=max(1.0, time_limit_sec / len(groups)),
                objective=sub_obj,
                memory_limit_mb=memory_limit_mb,
                cancel_event=cancel_event,
            )
            if is_last and not res.feasible and sub_obj != "knapsack":
                obj_used = "knapsack_fallback"
                res = run_packingsolver_isolated(
                    parts=rem_list,
                    stock_sheets=grp,
                    rotations_by_part_id=rots,
                    clearance_mm=machine.clearance_mm,
                    margin_mm=machine.margin_mm,
                    time_limit_sec=max(1.0, time_limit_sec / len(groups)),
                    objective="knapsack",
                    memory_limit_mb=memory_limit_mb,
                    cancel_event=cancel_event,
                )

            total_wall += res.wall_time_sec
            peak_ram = max(peak_ram, res.peak_ram_mb)
            sheet_map = {s.sheet_id: s for s in grp}
            for b in res.bins:
                if b.placements:
                    accum_bins.append((sheet_map[b.stock_sheet_id], b.placements))
            for pid, cnt in res.placed_counts_by_part_id.items():
                if cnt > 0 and pid in remaining:
                    new_qty = remaining[pid].quantity - cnt
                    if new_qty <= 0:
                        del remaining[pid]
                    else:
                        remaining[pid] = remaining[pid].model_copy(update={"quantity": new_qty})

        if remaining:
            obj_used = "knapsack_fallback"
        return accum_bins, obj_used, total_wall, peak_ram

    rots = _resolve_sheet_group_rotations(sheets, parts, material)
    primary_obj = _primary_objective(len(sheets), direction, prefer_offcuts_first)

    res: AdapterSolveResult = run_packingsolver_isolated(
        parts=parts,
        stock_sheets=sheets,
        rotations_by_part_id=rots,
        clearance_mm=machine.clearance_mm,
        margin_mm=machine.margin_mm,
        time_limit_sec=time_limit_sec,
        objective=primary_obj,
        memory_limit_mb=memory_limit_mb,
        cancel_event=cancel_event,
    )
    total_wall = res.wall_time_sec
    peak_ram = res.peak_ram_mb
    obj_used = "bin_packing"

    total_req = sum(p.quantity for p in parts)
    total_placed = sum(res.placed_counts_by_part_id.values())
    if (not res.feasible or total_placed < total_req) and total_req > 0:
        ks_res = run_packingsolver_isolated(
            parts=parts,
            stock_sheets=sheets,
            rotations_by_part_id=rots,
            clearance_mm=machine.clearance_mm,
            margin_mm=machine.margin_mm,
            time_limit_sec=time_limit_sec,
            objective="knapsack",
            memory_limit_mb=memory_limit_mb,
            cancel_event=cancel_event,
        )
        total_wall += ks_res.wall_time_sec
        peak_ram = max(peak_ram, ks_res.peak_ram_mb)
        res = ks_res
        obj_used = "knapsack_fallback"

    sheet_map = {s.sheet_id: s for s in sheets}
    bins = [(sheet_map[b.stock_sheet_id], b.placements) for b in res.bins if b.placements]
    return bins, obj_used, total_wall, peak_ram


def _build_candidate_for_direction(
    strategy: Literal["with_offcuts", "full_sheets_only"],
    parts: Sequence[NormalizedPart],
    sheets_subset: Sequence[StockSheet],
    machine: MachineSettings,
    material: MaterialSettings,
    direction: Literal["along_x", "along_y"],
    time_limit_sec: float,
    preflight: PreFlightReport,
    cancel_event: threading.Event | None,
    memory_limit_mb: float,
) -> NestCandidateOption:
    ordered_sheets = sorted(sheets_subset, key=lambda s: not s.use_first)
    bins, obj_used, wall_time, peak_ram = _solve_stock_group(
        parts=parts,
        sheets=ordered_sheets,
        machine=machine,
        material=material,
        direction=direction,
        time_limit_sec=time_limit_sec,
        cancel_event=cancel_event,
        memory_limit_mb=memory_limit_mb,
        prefer_offcuts_first=(strategy == "with_offcuts"),
    )

    # Algorithmic Upgrade A: Cross-sheet Hole-Filler & Last-Sheet Compactor
    bins, post_wall, post_ram = optimize_holes_and_compact(
        bins=bins,
        parts=parts,
        machine=machine,
        material=material,
        direction=direction,
        cancel_event=cancel_event,
        memory_limit_mb=memory_limit_mb,
    )
    wall_time += post_wall
    peak_ram = max(peak_ram, post_ram)

    part_by_id = {p.part_id: p for p in parts}
    val_poly_cache = {p.part_id: p.validation_polygon.to_shapely() for p in parts}
    placed_counts: dict[str, int] = {p.part_id: 0 for p in parts}
    copy_counters: dict[str, int] = {p.part_id: 0 for p in parts}

    sheet_results: list[SheetResult] = []
    stock_by_id = {s.sheet_id: s for s in ordered_sheets}

    for s_idx, (stock, adapter_placements) in enumerate(bins):
        if not adapter_placements:
            continue
        placements: list[Placement] = []
        bboxes: list[tuple[float, float, float, float]] = []
        parts_area_mm2 = 0.0

        for apl in adapter_placements:
            part = part_by_id[apl.part_id]
            copy_counters[apl.part_id] += 1
            placed_counts[apl.part_id] += 1
            inst_id = f"{part.label}_{copy_counters[apl.part_id]:02d}_{apl.part_id}"

            placed_poly = transform_shapely_polygon(
                val_poly_cache[apl.part_id],
                x_mm=apl.x_mm,
                y_mm=apl.y_mm,
                angle_deg=float(apl.angle_deg),
                mirror=apl.mirror,
            )
            bboxes.append(placed_poly.bounds)
            parts_area_mm2 += part.area_mm2

            placements.append(
                Placement(
                    instance_id=inst_id,
                    part_id=apl.part_id,
                    label=part.label,
                    sign_name=part.sign_name,
                    sheet_index=s_idx,
                    x_mm=apl.x_mm,
                    y_mm=apl.y_mm,
                    angle_deg=apl.angle_deg,
                    mirror=False,
                    containment_depth=0,
                    parent_placement_id=None,
                )
            )

        used_x = max(b[2] for b in bboxes) if bboxes else 0.0
        gross_area = stock.width_mm * stock.height_mm
        usable_w = max(0.0, stock.width_mm - 2.0 * machine.margin_mm)
        usable_h = max(0.0, stock.height_mm - 2.0 * machine.margin_mm)
        net_area = usable_w * usable_h
        gross_util = 100.0 * parts_area_mm2 / gross_area if gross_area > 0 else 0.0
        net_util = 100.0 * parts_area_mm2 / net_area if net_area > 0 else 0.0
        c_gap = float(machine.clearance_mm)
        clearance_bboxes = [
            (b[0] - c_gap, b[1] - c_gap, b[2] + c_gap, b[3] + c_gap)
            for b in bboxes
        ]
        offcut_x, offcut_y, offcut_w, offcut_h = _largest_free_rectangle(
            machine.margin_mm,
            machine.margin_mm,
            stock.width_mm - machine.margin_mm,
            stock.height_mm - machine.margin_mm,
            clearance_bboxes,
        )

        sheet_results.append(
            SheetResult(
                sheet_index=s_idx,
                stock_sheet_id=stock.sheet_id,
                sheet_name=stock.name,
                is_offcut=stock.use_first,
                grain_axis=stock.grain_axis,
                width_mm=stock.width_mm,
                height_mm=stock.height_mm,
                margin_mm=machine.margin_mm,
                used_length_x_mm=round(used_x, 2),
                gross_utilization_pct=round(gross_util, 2),
                net_utilization_pct=round(net_util, 2),
                waste_pct=round(max(0.0, 100.0 - gross_util), 2),
                largest_offcut_x_mm=offcut_x,
                largest_offcut_y_mm=offcut_y,
                largest_offcut_w_mm=offcut_w,
                largest_offcut_h_mm=offcut_h,
                placements=placements,
            )
        )

    unplaced_parts: list[UnplacedPart] = []
    unplaced_area = 0.0
    for p in parts:
        rem = p.quantity - placed_counts[p.part_id]
        if rem > 0:
            unplaced_area += rem * p.area_mm2
            unplaced_parts.append(
                UnplacedPart(
                    part_id=p.part_id,
                    label=p.label,
                    unplaced_quantity=rem,
                    reason="Insufficient stock sheet capacity.",
                )
            )

    extra_sheets = 0
    if unplaced_parts:
        full_sheets = [s for s in sheets_subset if not s.use_first] or list(sheets_subset)
        max_usable_area = max(
            max(1.0, (s.width_mm - 2.0 * machine.margin_mm) * (s.height_mm - 2.0 * machine.margin_mm))
            for s in full_sheets
        )
        extra_sheets = max(1, int(math.ceil(unplaced_area / (max_usable_area * 0.65))))

    enriched_sheets, validation, warnings = validate_and_enrich_solution(
        parts=parts,
        sheets=sheet_results,
        stock_by_id=stock_by_id,
        machine=machine,
        material=material,
        unplaced_parts=unplaced_parts,
        preflight=preflight,
    )

    new_full_count = sum(1 for s in enriched_sheets if not s.is_offcut)
    offcut_count = sum(1 for s in enriched_sheets if s.is_offcut)
    total_gross = sum(s.width_mm * s.height_mm for s in enriched_sheets)
    total_net = sum(
        max(0.0, (s.width_mm - 2.0 * s.margin_mm) * (s.height_mm - 2.0 * s.margin_mm))
        for s in enriched_sheets
    )
    total_parts_area = sum(
        part_by_id[pl.part_id].area_mm2 for s in enriched_sheets for pl in s.placements
    )
    gross_pct = 100.0 * total_parts_area / total_gross if total_gross > 0 else 0.0
    net_pct = 100.0 * total_parts_area / total_net if total_net > 0 else 0.0

    last_used_x = enriched_sheets[-1].used_length_x_mm if enriched_sheets else 0.0
    best_offcut = max(
        ((s.largest_offcut_w_mm, s.largest_offcut_h_mm) for s in enriched_sheets),
        key=lambda wh: wh[0] * wh[1],
        default=(0.0, 0.0),
    )

    has_any_cost = any(stock_by_id[s.stock_sheet_id].cost_inr is not None for s in enriched_sheets)
    total_cost: float | None = None
    if has_any_cost:
        total_cost = round(
            sum(float(stock_by_id[s.stock_sheet_id].cost_inr or 0.0) for s in enriched_sheets),
            2,
        )

    kpis = KpiSummary(
        new_full_sheets_used=new_full_count,
        offcut_sheets_used=offcut_count,
        total_sheets_used=len(enriched_sheets),
        gross_utilization_pct=round(gross_pct, 2),
        net_utilization_pct=round(net_pct, 2),
        waste_pct=round(max(0.0, 100.0 - gross_pct), 2),
        last_sheet_used_length_mm=last_used_x,
        largest_reusable_offcut_w_mm=best_offcut[0],
        largest_reusable_offcut_h_mm=best_offcut[1],
        estimated_extra_full_sheets_needed=extra_sheets,
        total_cost_inr=total_cost,
        solve_wall_time_sec=round(wall_time, 3),
        peak_ram_mb=round(peak_ram, 2),
    )

    return NestCandidateOption(
        strategy=strategy,
        solver_objective=obj_used,
        kpis=kpis,
        sheets=enriched_sheets,
        unplaced_parts=unplaced_parts,
        validation=validation,
        warnings=warnings,
    )


def _rank_key(cand: NestCandidateOption) -> tuple:
    """3-Tier ranking: (1) fewest unplaced + fewest NEW full sheets -> (2) lowest cost -> (3) total sheets, largest offcut, last-sheet length."""
    cost_key = cand.kpis.total_cost_inr if cand.kpis.total_cost_inr is not None else float(cand.kpis.new_full_sheets_used)
    offcut_area = cand.kpis.largest_reusable_offcut_w_mm * cand.kpis.largest_reusable_offcut_h_mm
    return (
        cand.validation.unplaced_count,
        cand.kpis.new_full_sheets_used,
        cost_key,
        cand.kpis.total_sheets_used,
        -offcut_area,
        cand.kpis.last_sheet_used_length_mm,
    )


def _build_candidate(
    strategy: Literal["with_offcuts", "full_sheets_only"],
    parts: Sequence[NormalizedPart],
    sheets_subset: Sequence[StockSheet],
    machine: MachineSettings,
    material: MaterialSettings,
    time_limit_sec: float,
    preflight: PreFlightReport,
    cancel_event: threading.Event | None,
    memory_limit_mb: float,
) -> NestCandidateOption:
    if machine.nest_direction in ("along_x", "along_y"):
        return _build_candidate_for_direction(
            strategy=strategy,
            parts=parts,
            sheets_subset=sheets_subset,
            machine=machine,
            material=material,
            direction=machine.nest_direction,
            time_limit_sec=time_limit_sec,
            preflight=preflight,
            cancel_event=cancel_event,
            memory_limit_mb=memory_limit_mb,
        )

    # Auto mode: split time budget between Along X and Along Y and pick the 3-tier winner
    half_time = max(1.5, time_limit_sec / 2.0)
    cand_x = _build_candidate_for_direction(
        strategy=strategy,
        parts=parts,
        sheets_subset=sheets_subset,
        machine=machine,
        material=material,
        direction="along_x",
        time_limit_sec=half_time,
        preflight=preflight,
        cancel_event=cancel_event,
        memory_limit_mb=memory_limit_mb,
    )
    cand_y = _build_candidate_for_direction(
        strategy=strategy,
        parts=parts,
        sheets_subset=sheets_subset,
        machine=machine,
        material=material,
        direction="along_y",
        time_limit_sec=half_time,
        preflight=preflight,
        cancel_event=cancel_event,
        memory_limit_mb=memory_limit_mb,
    )
    best = min([cand_x, cand_y], key=_rank_key)
    combined_wall = round(cand_x.kpis.solve_wall_time_sec + cand_y.kpis.solve_wall_time_sec, 3)
    combined_ram = round(max(cand_x.kpis.peak_ram_mb, cand_y.kpis.peak_ram_mb), 2)
    return best.model_copy(
        update={
            "kpis": best.kpis.model_copy(
                update={
                    "solve_wall_time_sec": combined_wall,
                    "peak_ram_mb": combined_ram,
                }
            )
        }
    )


def run_nesting_job(
    request: NestJobRequest,
    cancel_event: threading.Event | None = None,
    memory_limit_mb: float = 2048.0,
    job_id: str | None = None,
) -> NestJobResponse:
    """Run Pre-Flight, Dual Offcut Solve (when offcuts exist), Hole-Filler, 3-Tier ranking, and 0.005 mm Validation."""
    jid = job_id or f"job_{uuid.uuid4().hex[:10]}"
    preflight = run_preflight(
        parts=request.parts,
        stock_sheets=request.stock_sheets,
        machine=request.machine,
        material=request.material,
        unit_confirmed=request.unit_confirmed,
    )

    if not preflight.can_solve:
        requested_total = sum(p.quantity for p in request.parts)
        return NestJobResponse(
            job_id=jid,
            status="preflight_blocked",
            kerf_notice=KERF_NOTICE,
            cam_disclaimer=CAM_DISCLAIMER,
            preflight=preflight,
            selected_strategy="full_sheets_only",
            candidates=[],
            kpis=KpiSummary(
                new_full_sheets_used=0,
                offcut_sheets_used=0,
                total_sheets_used=0,
                gross_utilization_pct=0.0,
                net_utilization_pct=0.0,
                waste_pct=100.0,
                last_sheet_used_length_mm=0.0,
                largest_reusable_offcut_w_mm=0.0,
                largest_reusable_offcut_h_mm=0.0,
                estimated_extra_full_sheets_needed=0,
                total_cost_inr=0.0,
                solve_wall_time_sec=0.0,
                peak_ram_mb=0.0,
            ),
            sheets=[],
            unplaced_parts=[
                UnplacedPart(
                    part_id=p.part_id,
                    label=p.label,
                    unplaced_quantity=p.quantity,
                    reason="Blocked by Pre-Flight checks.",
                )
                for p in request.parts
            ],
            validation=ValidationReport(
                passed=False,
                dxf_export_allowed=False,
                validation_chord_tol_mm=0.005,
                requested_count=requested_total,
                placed_count=0,
                unplaced_count=requested_total,
                min_euclidean_distance_mm=None,
                overlap_count=0,
                boundary_violation_count=0,
                max_overshoot_mm=0.0,
                rotation_violation_count=0,
                parts_in_holes_count=0,
                diagnostics=[i.message for i in preflight.issues if i.severity == "blocker"],
            ),
            warnings=[],
        )

    has_offcuts = any(s.use_first for s in request.stock_sheets)
    full_sheets = [s for s in request.stock_sheets if not s.use_first]

    candidates: list[NestCandidateOption] = []
    if has_offcuts:
        candidates.append(
            _build_candidate(
                strategy="with_offcuts",
                parts=request.parts,
                sheets_subset=request.stock_sheets,
                machine=request.machine,
                material=request.material,
                time_limit_sec=float(request.time_limit_sec),
                preflight=preflight,
                cancel_event=cancel_event,
                memory_limit_mb=memory_limit_mb,
            )
        )
    if full_sheets:
        candidates.append(
            _build_candidate(
                strategy="full_sheets_only",
                parts=request.parts,
                sheets_subset=full_sheets,
                machine=request.machine,
                material=request.material,
                time_limit_sec=float(request.time_limit_sec),
                preflight=preflight,
                cancel_event=cancel_event,
                memory_limit_mb=memory_limit_mb,
            )
        )

    candidates.sort(key=_rank_key)
    best = candidates[0]

    status: Literal[
        "completed",
        "partial_knapsack",
        "preflight_blocked",
        "cancelled",
        "timeout",
        "memory_limit",
        "crashed",
    ] = "partial_knapsack" if best.unplaced_parts else "completed"

    return NestJobResponse(
        job_id=jid,
        status=status,
        kerf_notice=KERF_NOTICE,
        cam_disclaimer=CAM_DISCLAIMER,
        preflight=preflight,
        selected_strategy=best.strategy,
        candidates=candidates,
        kpis=best.kpis,
        sheets=best.sheets,
        unplaced_parts=best.unplaced_parts,
        validation=best.validation,
        warnings=best.warnings,
    )
