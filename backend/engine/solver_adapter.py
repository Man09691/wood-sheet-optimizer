"""Isolated packingsolver==0.1.1558 adapter with Windows spawn child-process safety.

Contract 2: NO other module or test may import packingsolver.
"""

from __future__ import annotations

from dataclasses import dataclass
import multiprocessing
import threading
import time
from typing import Literal, Sequence

import packingsolver.irregular as ir
import psutil

from backend.geometry.curves import signed_area, transform_point
from backend.models.schemas import NormalizedPart, StockSheet


class SolverTimeoutError(RuntimeError):
    """Raised when the solver child process exceeds the hard timeout watchdog."""


class SolverMemoryError(RuntimeError):
    """Raised when solver process RSS exceeds the configured memory cap."""


class SolverCrashError(RuntimeError):
    """Raised when the solver child process terminates abnormally."""


class SolverCancelledError(RuntimeError):
    """Raised when the user cancels an active nesting job."""


_SOLVE_LOCK = threading.Lock()

SolverObjectiveName = Literal[
    "bin_packing",
    "bin_packing_leftover_x",
    "bin_packing_leftover_y",
    "variable_sized_bin_packing",
    "variable_sized_bin_packing_leftover_x",
    "variable_sized_bin_packing_leftover_y",
    "knapsack",
]


@dataclass(frozen=True)
class AdapterPlacement:
    item_index: int
    part_id: str
    x_mm: float
    y_mm: float
    angle_deg: float
    mirror: Literal[False]


@dataclass(frozen=True)
class AdapterBinResult:
    bin_type_index: int
    stock_sheet_id: str
    placements: list[AdapterPlacement]


@dataclass(frozen=True)
class AdapterSolveResult:
    objective_used: SolverObjectiveName
    feasible: bool
    bins: list[AdapterBinResult]
    placed_counts_by_part_id: dict[str, int]
    solver_time_sec: float
    wall_time_sec: float
    peak_ram_mb: float


def _ensure_ccw_ring(coords: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    pts = [(float(x), float(y)) for x, y in coords]
    if signed_area(pts) < 0.0:
        pts.reverse()
    return pts


def _verify_canonical_rotation_bbox(
    inst: ir.Instance,
    item_type_id: int,
    exterior_mm: Sequence[tuple[float, float]],
    angle_deg: float,
) -> None:
    """Explicit round-trip assertion between packingsolver item_shape_orig and Contract 1."""
    sh_orig = inst.item_shape_orig(item_type_id, 0, float(angle_deg), False)
    mm = sh_orig.compute_min_max()
    rot_pts = [transform_point(pt, angle_deg=float(angle_deg), mirror=False) for pt in exterior_mm]
    xs = [p[0] for p in rot_pts]
    ys = [p[1] for p in rot_pts]
    if (
        abs(mm.x_min - min(xs)) > 1e-2
        or abs(mm.y_min - min(ys)) > 1e-2
        or abs(mm.x_max - max(xs)) > 1e-2
        or abs(mm.y_max - max(ys)) > 1e-2
    ):
        raise AssertionError(
            f"Canonical rotation mismatch at angle={angle_deg}: "
            f"packingsolver=({mm.x_min:.3f},{mm.y_min:.3f})..({mm.x_max:.3f},{mm.y_max:.3f}) "
            f"vs canonical=({min(xs):.3f},{min(ys):.3f})..({max(xs):.3f},{max(ys):.3f})"
        )


def _child_solve_worker(payload: dict, send_conn) -> None:
    """Isolated child-process worker executing packingsolver==0.1.1558."""
    try:
        multiprocessing.freeze_support()
        builder = ir.InstanceBuilder()

        obj_name: str = payload["objective"]
        if obj_name == "knapsack":
            builder.set_objective(ir.Objective.Knapsack)
        elif obj_name == "bin_packing_leftover_x":
            builder.set_objective(ir.Objective.BinPackingWithLeftovers)
            builder.set_leftover_mode(ir.LeftoverMode.Left)
            builder.set_leftover_value_type(ir.LeftoverValueType.SquaredArea)
        elif obj_name == "bin_packing_leftover_y":
            builder.set_objective(ir.Objective.BinPackingWithLeftovers)
            builder.set_leftover_mode(ir.LeftoverMode.Bottom)
            builder.set_leftover_value_type(ir.LeftoverValueType.SquaredArea)
        elif obj_name == "variable_sized_bin_packing_leftover_x":
            builder.set_objective(ir.Objective.VariableSizedBinPackingWithLeftovers)
            builder.set_leftover_mode(ir.LeftoverMode.Left)
            builder.set_leftover_value_type(ir.LeftoverValueType.SquaredArea)
        elif obj_name == "variable_sized_bin_packing_leftover_y":
            builder.set_objective(ir.Objective.VariableSizedBinPackingWithLeftovers)
            builder.set_leftover_mode(ir.LeftoverMode.Bottom)
            builder.set_leftover_value_type(ir.LeftoverValueType.SquaredArea)
        elif obj_name == "variable_sized_bin_packing":
            builder.set_objective(ir.Objective.VariableSizedBinPacking)
        else:
            builder.set_objective(ir.Objective.BinPacking)

        # Single spacing owner: clearance_mm + 0.1 mm compensates for two 0.05 mm chords
        builder.set_item_item_minimum_spacing(float(payload["spacing_mm"]))

        bin_specs: list[dict] = payload["bins"]
        margin_mm = float(payload["margin_mm"])
        for b in bin_specs:
            rect = ir.build_rectangle(0.0, float(b["width_mm"]), 0.0, float(b["height_mm"]))
            builder.add_bin_type(
                rect,
                copies=int(b["copies"]),
                cost=float(b["cost"]) if b.get("cost") is not None else None,
                item_bin_minimum_spacing=margin_mm,
            )

        item_specs: list[dict] = payload["items"]
        for it in item_specs:
            outer = ir.build_shape(_ensure_ccw_ring(it["exterior_mm"]))
            holes = [ir.build_shape(_ensure_ccw_ring(h)) for h in it["holes_mm"]]
            swh = ir.ShapeWithHoles(outer, holes)
            if not swh.check():
                raise ValueError(f"packingsolver ShapeWithHoles check() failed for {it['part_id']}")
            rots = [(float(a), float(a), False) for a in it["allowed_rotations"]]
            builder.add_item_type(
                swh,
                allowed_rotations=rots,
                copies=int(it["copies"]),
            )

        instance = builder.build()

        # Verify canonical coordinate contract on representative angles
        for type_id, it in enumerate(item_specs):
            for angle in it["allowed_rotations"][:4]:
                _verify_canonical_rotation_bbox(instance, type_id, it["exterior_mm"], float(angle))

        params = ir.OptimizeParameters()
        params.time_limit = float(payload["time_limit_sec"])
        params.verbosity_level = 0

        output = ir.optimize(instance, params)
        sol = output.solution

        bins_out: list[dict] = []
        placed_counts: dict[str, int] = {it["part_id"]: 0 for it in item_specs}

        for bin_pos in range(sol.number_of_bins()):
            sbin = sol.bin(bin_pos)
            if not sbin.items:
                continue  # Contract: always strip empty bins
            btype_id = int(sbin.bin_type_id)
            stock_sheet_id = bin_specs[btype_id]["stock_sheet_id"]
            for _copy in range(int(sbin.copies)):
                placements_out: list[dict] = []
                for sol_item in sbin.items:
                    tid = int(sol_item.item_type_id)
                    part_id = item_specs[tid]["part_id"]
                    angle_val = float(round(float(sol_item.angle)) % 360)
                    sh_orig = instance.item_shape_orig(tid, 0, float(sol_item.angle), bool(sol_item.mirror))
                    mm = sh_orig.compute_min_max()
                    placed_minx = mm.x_min + float(sol_item.bl_corner.x)
                    placed_miny = mm.y_min + float(sol_item.bl_corner.y)
                    if placed_minx < -1e-2 or placed_miny < -1e-2:
                        raise AssertionError(f"Invalid placed origin ({placed_minx}, {placed_miny}) for {part_id}")

                    placements_out.append(
                        {
                            "item_index": tid,
                            "part_id": part_id,
                            "x_mm": float(sol_item.bl_corner.x),
                            "y_mm": float(sol_item.bl_corner.y),
                            "angle_deg": angle_val,
                            "mirror": False,
                        }
                    )
                    placed_counts[part_id] += 1

                if placements_out:
                    bins_out.append(
                        {
                            "bin_type_index": btype_id,
                            "stock_sheet_id": stock_sheet_id,
                            "placements": placements_out,
                        }
                    )

        mem_info = psutil.Process().memory_info()
        child_peak_mb = max(
            mem_info.rss,
            getattr(mem_info, "peak_wset", 0),
        ) / (1024.0 * 1024.0)

        send_conn.send(
            {
                "ok": True,
                "feasible": bool(sol.feasible()),
                "bins": bins_out,
                "placed_counts": placed_counts,
                "solver_time_sec": float(output.time),
                "child_peak_ram_mb": float(child_peak_mb),
            }
        )
    except BaseException as exc:
        try:
            send_conn.send({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        except Exception:
            pass
    finally:
        send_conn.close()


def run_packingsolver_isolated(
    parts: Sequence[NormalizedPart],
    stock_sheets: Sequence[StockSheet],
    rotations_by_part_id: dict[str, list[int]],
    clearance_mm: float,
    margin_mm: float,
    time_limit_sec: float,
    objective: SolverObjectiveName = "bin_packing",
    hard_timeout_sec: float | None = None,
    memory_limit_mb: float = 2048.0,
    cancel_event: threading.Event | None = None,
) -> AdapterSolveResult:
    """Execute packingsolver==0.1.1558 in a spawn child process with lock, timeout, RAM cap, and cancel."""
    if not parts or not stock_sheets:
        return AdapterSolveResult(
            objective_used=objective,
            feasible=False,
            bins=[],
            placed_counts_by_part_id={p.part_id: 0 for p in parts},
            solver_time_sec=0.0,
            wall_time_sec=0.0,
            peak_ram_mb=0.0,
        )

    bins_payload = []
    for sheet in stock_sheets:
        if sheet.cost_inr is not None and sheet.cost_inr > 0.0:
            cost = float(sheet.cost_inr)
        elif sheet.use_first:
            cost = 0.01
        else:
            cost = float(sheet.width_mm * sheet.height_mm)
        bins_payload.append(
            {
                "stock_sheet_id": sheet.sheet_id,
                "width_mm": float(sheet.width_mm),
                "height_mm": float(sheet.height_mm),
                "copies": int(sheet.quantity),
                "cost": cost,
            }
        )

    items_payload = []
    for p in parts:
        rots = rotations_by_part_id.get(p.part_id, [0])
        items_payload.append(
            {
                "part_id": p.part_id,
                "exterior_mm": [list(pt) for pt in p.exterior_mm],
                "holes_mm": [[list(pt) for pt in hole] for hole in p.holes_mm],
                "allowed_rotations": [int(a) for a in rots],
                "copies": int(p.quantity),
            }
        )

    payload = {
        "objective": objective,
        "spacing_mm": float(clearance_mm) + 0.1,
        "margin_mm": float(margin_mm),
        "time_limit_sec": float(time_limit_sec),
        "bins": bins_payload,
        "items": items_payload,
    }

    timeout_cap = float(hard_timeout_sec) if hard_timeout_sec is not None else float(time_limit_sec) + 5.0
    ctx = multiprocessing.get_context("spawn")

    with _SOLVE_LOCK:
        recv_conn, send_conn = ctx.Pipe(duplex=False)
        proc = ctx.Process(target=_child_solve_worker, args=(payload, send_conn), daemon=True)
        t0 = time.perf_counter()
        proc.start()
        send_conn.close()

        peak_ram_mb = 0.0
        result_msg: dict | None = None

        try:
            child_ps: psutil.Process | None = None
            try:
                child_ps = psutil.Process(proc.pid)
            except psutil.Error:
                child_ps = None

            while True:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    proc.join(timeout=1.0)
                    if proc.is_alive():
                        proc.kill()
                        proc.join(timeout=1.0)
                    raise SolverCancelledError("Nesting solve cancelled by user.")

                elapsed = time.perf_counter() - t0
                if elapsed > timeout_cap:
                    proc.kill()
                    proc.join(timeout=1.0)
                    raise SolverTimeoutError(
                        f"Solver exceeded hard timeout ({timeout_cap:.1f}s)."
                    )

                if child_ps is not None:
                    try:
                        mem = child_ps.memory_info()
                        rss_mb = max(mem.rss, getattr(mem, "peak_wset", 0)) / (1024.0 * 1024.0)
                        if rss_mb > peak_ram_mb:
                            peak_ram_mb = rss_mb
                        if rss_mb > memory_limit_mb:
                            proc.kill()
                            proc.join(timeout=1.0)
                            raise SolverMemoryError(
                                f"Solver RAM ({rss_mb:.1f} MB) exceeded limit ({memory_limit_mb:.1f} MB)."
                            )
                    except psutil.NoSuchProcess:
                        pass

                if recv_conn.poll(0.03):
                    result_msg = recv_conn.recv()
                    break

                if not proc.is_alive():
                    if recv_conn.poll(0.05):
                        result_msg = recv_conn.recv()
                    break

            proc.join(timeout=2.0)
        finally:
            recv_conn.close()
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1.0)

        wall_time = time.perf_counter() - t0

        if result_msg is None:
            raise SolverCrashError(
                f"Solver child process exited unexpectedly (exitcode={proc.exitcode})."
            )
        if not result_msg.get("ok"):
            raise SolverCrashError(result_msg.get("error", "Unknown solver worker failure."))

        peak_ram_mb = max(peak_ram_mb, float(result_msg.get("child_peak_ram_mb", 0.0)))

        bins_parsed = [
            AdapterBinResult(
                bin_type_index=int(b["bin_type_index"]),
                stock_sheet_id=str(b["stock_sheet_id"]),
                placements=[
                    AdapterPlacement(
                        item_index=int(pl["item_index"]),
                        part_id=str(pl["part_id"]),
                        x_mm=float(pl["x_mm"]),
                        y_mm=float(pl["y_mm"]),
                        angle_deg=float(pl["angle_deg"]),
                        mirror=False,
                    )
                    for pl in b["placements"]
                ],
            )
            for b in result_msg["bins"]
            if b["placements"]
        ]

        return AdapterSolveResult(
            objective_used=objective,
            feasible=bool(result_msg["feasible"]),
            bins=bins_parsed,
            placed_counts_by_part_id={
                str(k): int(v) for k, v in result_msg["placed_counts"].items()
            },
            solver_time_sec=float(result_msg["solver_time_sec"]),
            wall_time_sec=float(wall_time),
            peak_ram_mb=float(peak_ram_mb),
        )
