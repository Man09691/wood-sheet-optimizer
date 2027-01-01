"""Step 1 hardware benchmark: packingsolver direction/compaction and 90° vs 15° vs 5° rotation steps."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import packingsolver.irregular as ir
import psutil
from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon, box
from shapely.strtree import STRtree

from backend.engine.orchestrator import _largest_free_rectangle
from backend.engine.validator import transform_shapely_polygon
from backend.geometry.curves import build_normalized_part, signed_area
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import CurveLoop, CurveSegment, NormalizedPart

FONT_PATH = Path(r"C:\Windows\Fonts\arialbd.ttf")
SHEET_W = 2440.0
SHEET_H = 1220.0
MARGIN = 15.0
CLEARANCE = 8.0


def _to_swh(part: NormalizedPart, transpose: bool = False) -> ir.ShapeWithHoles:
    def _conv(ring):
        pts = [(float(y), float(x)) if transpose else (float(x), float(y)) for x, y in ring]
        if signed_area(pts) < 0.0:
            pts.reverse()
        return pts

    outer = ir.build_shape(_conv(part.exterior_mm))
    holes = [ir.build_shape(_conv(h)) for h in part.holes_mm]
    swh = ir.ShapeWithHoles(outer, holes)
    if not swh.check():
        raise ValueError(f"Invalid ShapeWithHoles for {part.part_id}")
    return swh


def _run_raw_solve(
    parts: list[NormalizedPart],
    angles: list[float],
    objective: str = "bin_packing",
    leftover_mode: ir.LeftoverMode | None = None,
    transpose_for_y: bool = False,
    time_limit: float = 10.0,
    sheet_w: float = SHEET_W,
    sheet_h: float = SHEET_H,
) -> dict:
    b = ir.InstanceBuilder()
    if objective == "bin_packing_leftover":
        b.set_objective(ir.Objective.BinPackingWithLeftovers)
        b.set_leftover_mode(leftover_mode or ir.LeftoverMode.Left)
        b.set_leftover_value_type(ir.LeftoverValueType.SquaredArea)
    else:
        b.set_objective(ir.Objective.BinPacking)

    b.set_item_item_minimum_spacing(CLEARANCE + 0.1)
    bw, bh = (sheet_h, sheet_w) if transpose_for_y else (sheet_w, sheet_h)
    b.add_bin_type(
        ir.build_rectangle(0.0, bw, 0.0, bh),
        copies=-1,
        item_bin_minimum_spacing=MARGIN,
    )

    rots = [(float(a), float(a), False) for a in angles]
    for p in parts:
        b.add_item_type(_to_swh(p, transpose=transpose_for_y), allowed_rotations=rots, copies=p.quantity)

    inst = b.build()
    params = ir.OptimizeParameters()
    params.time_limit = time_limit
    params.verbosity_level = 0

    proc = psutil.Process()
    peak_rss_mb = proc.memory_info().rss / (1024.0 * 1024.0)
    stop_ev = threading.Event()

    def _poll():
        nonlocal peak_rss_mb
        while not stop_ev.is_set():
            m = proc.memory_info()
            rss = max(m.rss, getattr(m, "peak_wset", 0)) / (1024.0 * 1024.0)
            if rss > peak_rss_mb:
                peak_rss_mb = rss
            time.sleep(0.02)

    th = threading.Thread(target=_poll, daemon=True)
    th.start()
    t0 = time.perf_counter()
    out = ir.optimize(inst, params)
    wall = time.perf_counter() - t0
    stop_ev.set()
    th.join(timeout=1.0)

    sol = out.solution
    min_gap = float("inf")
    best_offcut = (0.0, 0.0)
    best_offcut_area = 0.0
    total_placed = 0
    non_empty_bins = 0
    parts_in_holes = 0

    for bi in range(sol.number_of_bins()):
        sbin = sol.bin(bi)
        if not sbin.items:
            continue
        non_empty_bins += 1
        placed_polys: list[ShapelyPolygon] = []
        bboxes = []
        for it in sbin.items:
            total_placed += 1
            part = parts[it.item_type_id]
            val_poly = part.validation_polygon.to_shapely()
            if transpose_for_y:
                # In transposed space (u=y, v=x), shape was rotated by it.angle and shifted by (bl_x, bl_y).
                # Undo transpose back to canonical (x, y):
                # u' = u_rot + bl_x, v' = v_rot + bl_y -> canonical x = v', y = u'.
                poly_t = affinity.affine_transform(val_poly, [0, 1, 1, 0, 0, 0])
                poly_t = affinity.rotate(poly_t, float(it.angle), origin=(0, 0))
                poly_t = affinity.translate(poly_t, xoff=it.bl_corner.x, yoff=it.bl_corner.y)
                placed_poly = affinity.affine_transform(poly_t, [0, 1, 1, 0, 0, 0])
            else:
                placed_poly = transform_shapely_polygon(
                    val_poly, x_mm=it.bl_corner.x, y_mm=it.bl_corner.y, angle_deg=float(it.angle), mirror=False
                )
            placed_polys.append(placed_poly)
            bboxes.append(placed_poly.bounds)

        if len(placed_polys) >= 2:
            tree = STRtree(placed_polys)
            _, dists = tree.query_nearest(placed_polys, exclusive=True, return_distance=True)
            if len(dists) > 0:
                min_gap = min(min_gap, float(min(dists)))

        # Check holes
        hole_polys = [ShapelyPolygon(r) for p in placed_polys for r in p.interiors]
        for i, pi in enumerate(placed_polys):
            if any(hp.area > pi.area and hp.buffer(1e-4).covers(pi) for hp in hole_polys):
                parts_in_holes += 1

        cb = [(b[0] - CLEARANCE, b[1] - CLEARANCE, b[2] + CLEARANCE, b[3] + CLEARANCE) for b in bboxes]
        _, _, ow, oh = _largest_free_rectangle(MARGIN, MARGIN, sheet_w - MARGIN, sheet_h - MARGIN, cb)
        if ow * oh > best_offcut_area:
            best_offcut_area = ow * oh
            best_offcut = (ow, oh)

    parts_area = sum(p.area_mm2 * p.quantity for p in parts)
    net_area = non_empty_bins * (sheet_w - 2.0 * MARGIN) * (sheet_h - 2.0 * MARGIN)
    net_util = 100.0 * parts_area / net_area if net_area > 0 else 0.0

    return {
        "sheets": non_empty_bins,
        "placed": total_placed,
        "net_util_pct": round(net_util, 2),
        "wall_s": round(wall, 2),
        "peak_ram_mb": round(peak_rss_mb, 1),
        "min_gap_mm": round(min_gap, 4) if min_gap < float("inf") else None,
        "offcut": f"{best_offcut[0]:.0f}x{best_offcut[1]:.0f}",
        "offcut_area_cm2": round(best_offcut_area / 100.0, 1),
        "in_holes": parts_in_holes,
    }


def _angled_triangle_batch() -> list[NormalizedPart]:
    # Right triangles & narrow wedges that benefit from 15° nesting
    tri_pts = [(0.0, 0.0), (420.0, 0.0), (180.0, 260.0)]
    segs = tuple(
        CurveSegment(kind="line", start=tri_pts[i], end=tri_pts[(i + 1) % 3])
        for i in range(3)
    )
    tri = build_normalized_part(
        part_id="wedge_tri",
        label="WEDGE",
        source_mode="dxf",
        source_curves=[CurveLoop(is_hole=False, segments=segs)],
        quantity=18,
    )
    return [tri]


def _run_orchestrator_case(
    label: str,
    parts: list[NormalizedPart],
    stock: list,
    machine_dir: str,
    material,
    time_limit_sec: int = 10,
) -> dict:
    from backend.engine.orchestrator import run_nesting_job
    from backend.models.schemas import MachineSettings, NestJobRequest

    req = NestJobRequest(
        job_name=label,
        machine=MachineSettings(
            preset="cnc_router",
            bed_width_mm=2500.0,
            bed_height_mm=1300.0,
            bit_diameter_mm=6.0,
            extra_clearance_mm=2.0,
            clearance_mm=8.0,
            margin_mm=15.0,
            small_part_threshold_cm2=300.0,
            nest_direction=machine_dir,  # type: ignore[arg-type]
        ),
        material=material,
        stock_sheets=stock,
        parts=parts,
        time_limit_sec=time_limit_sec,  # type: ignore[arg-type]
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    return {
        "scenario": label,
        "sheets": resp.kpis.total_sheets_used,
        "placed": f"{resp.validation.placed_count}/{resp.validation.requested_count}",
        "net_util_pct": round(resp.kpis.net_utilization_pct, 2),
        "largest_offcut": f"{resp.kpis.largest_reusable_offcut_w_mm:.0f}x{resp.kpis.largest_reusable_offcut_h_mm:.0f}",
        "offcut_cm2": round((resp.kpis.largest_reusable_offcut_w_mm * resp.kpis.largest_reusable_offcut_h_mm) / 100.0, 1),
        "in_holes": resp.validation.parts_in_holes_count,
        "peak_ram_mb": round(resp.kpis.peak_ram_mb, 1),
        "min_gap_mm": round(resp.validation.min_euclidean_distance_mm or 0.0, 4),
    }


def run_before_vs_after_report() -> None:
    from backend.models.schemas import MaterialSettings, StockSheet

    parts_77: list[NormalizedPart] = []
    for ch, h, q in [("A", 300, 12), ("B", 300, 12), ("L", 300, 12), ("T", 300, 12), ("O", 300, 12), ("V", 300, 12), ("I", 80, 5)]:
        parts_77.extend(extract_char_parts(FONT_PATH, ch, h, quantity=q))

    # Borderline Hole-Fill job: large O & B letters + small I & L letters on tight 1-sheet/2-sheet stock
    hole_fill_parts: list[NormalizedPart] = []
    for ch, h, q in [("O", 320, 6), ("B", 320, 4), ("I", 80, 12), ("L", 75, 8)]:
        hole_fill_parts.extend(extract_char_parts(FONT_PATH, ch, h, quantity=q))

    ply_stock = [
        StockSheet(
            sheet_id="ply_full",
            name="Plywood 2440x1220",
            width_mm=2440.0,
            height_mm=1220.0,
            quantity=5,
            use_first=False,
            grain_axis="X",
        )
    ]
    mdf_stock = [
        StockSheet(
            sheet_id="mdf_full",
            name="Plain MDF 2440x1220",
            width_mm=2440.0,
            height_mm=1220.0,
            quantity=5,
            use_first=False,
            grain_axis="NONE",
        )
    ]
    ply_mat = MaterialSettings(preset="plywood_grain", thickness_mm=18.0, rotation_step_deg=180, allowed_rotations_deg=[0, 180])
    mdf_90_mat = MaterialSettings(preset="mdf_plain", thickness_mm=18.0, rotation_step_deg=90, allowed_rotations_deg=[0, 90, 180, 270])
    mdf_15_mat = MaterialSettings(preset="mdf_plain", thickness_mm=18.0, rotation_step_deg=15, allowed_rotations_deg=[i * 15 for i in range(24)])

    rows: list[dict] = []

    # Scenario 1: 77-letter Plywood (Before raw BinPacking vs After Phase 5 Auto + HoleFiller)
    b1 = _run_raw_solve(parts_77, [0, 180], objective="bin_packing", time_limit=10.0)
    rows.append({"scenario": "S1 Before: 77-Ply Raw BinPack", "sheets": b1["sheets"], "placed": f"{b1['placed']}/77", "net_util_pct": b1["net_util_pct"], "largest_offcut": b1["offcut"], "offcut_cm2": b1["offcut_area_cm2"], "in_holes": b1["in_holes"], "peak_ram_mb": b1["peak_ram_mb"], "min_gap_mm": b1["min_gap_mm"]})
    rows.append(_run_orchestrator_case("S1 After:  77-Ply Auto+HoleFill", parts_77, ply_stock, "auto", ply_mat, 10))

    # Scenario 2: 77-letter Plain MDF (90 deg vs 15 deg)
    rows.append(_run_orchestrator_case("S2 Before: 77-MDF 90 deg", parts_77, mdf_stock, "along_x", mdf_90_mat, 10))
    rows.append(_run_orchestrator_case("S2 After:  77-MDF 15 deg", parts_77, mdf_stock, "along_x", mdf_15_mat, 10))

    # Scenario 3: Borderline Hole-Fill job on tight sheets (1400 x 800)
    hf_stock = [StockSheet(sheet_id="hf_s", name="Tight 1400x800", width_mm=1400.0, height_mm=800.0, quantity=4, use_first=False, grain_axis="X")]
    b3 = _run_raw_solve(hole_fill_parts, [0, 180], objective="bin_packing", time_limit=10.0, sheet_w=1400.0, sheet_h=800.0)
    rows.append({"scenario": "S3 Before: HoleFill Raw BinPack", "sheets": b3["sheets"], "placed": f"{b3['placed']}/30", "net_util_pct": b3["net_util_pct"], "largest_offcut": b3["offcut"], "offcut_cm2": b3["offcut_area_cm2"], "in_holes": b3["in_holes"], "peak_ram_mb": b3["peak_ram_mb"], "min_gap_mm": b3["min_gap_mm"]})
    rows.append(_run_orchestrator_case("S3 After:  HoleFill Phase 5", hole_fill_parts, hf_stock, "auto", ply_mat, 10))

    # Scenario 4: Along X vs Along Y vs Auto offcut comparison on 77-letter Plywood
    rows.append(_run_orchestrator_case("S4: 77-Ply Along X", parts_77, ply_stock, "along_x", ply_mat, 10))
    rows.append(_run_orchestrator_case("S4: 77-Ply Along Y", parts_77, ply_stock, "along_y", ply_mat, 10))
    rows.append(_run_orchestrator_case("S4: 77-Ply Auto", parts_77, ply_stock, "auto", ply_mat, 10))

    print("\n=== PHASE 5 BEFORE vs AFTER ACCURACY BENCHMARK REPORT ===")
    hdr = f"{'Scenario':<32} {'Sht':>3} {'Plc':>6} {'Net%':>6} {'Offcut(mm)':>11} {'Off(cm2)':>9} {'Holes':>5} {'RAM(MB)':>8} {'MinGap':>8}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(
            f"{r['scenario']:<32} {r['sheets']:>3} {str(r['placed']):>6} {str(r['net_util_pct']):>6} "
            f"{r['largest_offcut']:>11} {r['offcut_cm2']:>9} {r['in_holes']:>5} {r['peak_ram_mb']:>8} {r['min_gap_mm']:>8}"
        )


def main() -> None:
    if "--report" in sys.argv:
        run_before_vs_after_report()
        return

    parts_77: list[NormalizedPart] = []
    for ch, h, q in [("A", 300, 12), ("B", 300, 12), ("L", 300, 12), ("T", 300, 12), ("O", 300, 12), ("V", 300, 12), ("I", 80, 5)]:
        parts_77.extend(extract_char_parts(FONT_PATH, ch, h, quantity=q))

    wedges = _angled_triangle_batch()

    print("=== 1. DIRECTION & COMPACTION TUNING (77 letters, Plywood 0/180, 10s) ===")
    for label, obj, lm, trans in [
        ("BinPacking (default)", "bin_packing", None, False),
        ("Leftover.Left (Along X)", "bin_packing_leftover", ir.LeftoverMode.Left, False),
        ("Leftover.Bottom (Along Y)", "bin_packing_leftover", ir.LeftoverMode.Bottom, False),
        ("BinPacking Transposed (Along Y)", "bin_packing", None, True),
    ]:
        res = _run_raw_solve(parts_77, [0, 180], objective=obj, leftover_mode=lm, transpose_for_y=trans, time_limit=10.0)
        print(f"  {label:<32} -> {res}")

    print("\n=== 2. ROTATION STEPS ON PLAIN MDF (77 letters, 10s) ===")
    for step_name, angles in [
        ("90 deg (4 angles)", [0, 90, 180, 270]),
        ("15 deg (24 angles)", [i * 15 for i in range(24)]),
        ("5 deg (72 angles)", [i * 5 for i in range(72)]),
    ]:
        res = _run_raw_solve(parts_77, angles, objective="bin_packing", time_limit=10.0)
        print(f"  77-letter {step_name:<20} -> {res}")

    print("\n=== 3. ROTATION STEPS ON ANGLED WEDGES (18x triangles, 10s) ===")
    for step_name, angles in [
        ("90 deg (4 angles)", [0, 90, 180, 270]),
        ("15 deg (24 angles)", [i * 15 for i in range(24)]),
        ("5 deg (72 angles)", [i * 5 for i in range(72)]),
    ]:
        res = _run_raw_solve(wedges, angles, objective="bin_packing_leftover", leftover_mode=ir.LeftoverMode.Left, time_limit=10.0)
        print(f"  Wedges {step_name:<23} -> {res}")


if __name__ == "__main__":
    main()
