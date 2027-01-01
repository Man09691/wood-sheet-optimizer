"""
Standalone feasibility benchmark for wood-nesting using:
- fontTools (Arial Bold glyph extraction & 0.05 mm curve flattening)
- Shapely (non-zero unary_union cleaning + independent STRtree verification)
- packingsolver.irregular (2D irregular nesting with holes, rotation, spacing)
- psutil (peak process RAM measurement)
"""

from __future__ import annotations

import importlib.metadata
import math
import threading
import time
from pathlib import Path

import fontTools
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
import packingsolver
import packingsolver.irregular as ir
import psutil
import shapely
from shapely import affinity
from shapely.geometry import Polygon, box
from shapely.geometry.polygon import orient
from shapely.strtree import STRtree


FONT_PATH = Path(r"C:\Windows\Fonts\arialbd.ttf")
SHEET_W = 2440.0
SHEET_H = 1220.0
MARGIN = 15.0
SPACING = 8.1
TIME_LIMIT_SEC = 10.0
CHORD_TOL_MM = 0.05

PART_SPECS = [
    ("A", 300.0, 12),
    ("B", 300.0, 12),
    ("L", 300.0, 12),
    ("T", 300.0, 12),
    ("O", 300.0, 12),
    ("V", 300.0, 12),
    ("I", 80.0, 5),
]

COLORS = {
    "A": "#3b82f6",
    "B": "#10b981",
    "L": "#8b5cf6",
    "T": "#06b6d4",
    "O": "#6366f1",
    "V": "#ec4899",
    "I": "#f59e0b",
}


def _point_to_segment_dist(
    p: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


class FlatteningPen(BasePen):
    """FontTools pen that scales contours and flattens curves within chord_tol (mm)."""

    def __init__(self, glyph_set, scale: float, chord_tol: float) -> None:
        super().__init__(glyph_set)
        self.scale = scale
        self.chord_tol = chord_tol
        self.contours: list[list[tuple[float, float]]] = []
        self._current: list[tuple[float, float]] = []

    def _pt(self, pt: tuple[float, float]) -> tuple[float, float]:
        return (pt[0] * self.scale, pt[1] * self.scale)

    def _append_unique(self, pt: tuple[float, float]) -> None:
        if not self._current or (
            abs(self._current[-1][0] - pt[0]) > 1e-9
            or abs(self._current[-1][1] - pt[1]) > 1e-9
        ):
            self._current.append(pt)

    def _moveTo(self, pt: tuple[float, float]) -> None:
        if self._current:
            self.contours.append(self._current)
        self._current = [self._pt(pt)]

    def _lineTo(self, pt: tuple[float, float]) -> None:
        self._append_unique(self._pt(pt))

    def _flatten_quad(
        self,
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        depth: int = 0,
    ) -> None:
        # For quadratic Bezier, max deviation from chord p0-p2 is <= 0.5 * dist(p1, seg(p0, p2)).
        err = 0.5 * _point_to_segment_dist(p1, p0, p2)
        if err <= self.chord_tol or depth >= 16:
            self._append_unique(p2)
            return
        m01 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        m12 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
        m012 = ((m01[0] + m12[0]) * 0.5, (m01[1] + m12[1]) * 0.5)
        self._flatten_quad(p0, m01, m012, depth + 1)
        self._flatten_quad(m012, m12, p2, depth + 1)

    def _qCurveToOne(
        self, pt1: tuple[float, float], pt2: tuple[float, float]
    ) -> None:
        p0 = self._current[-1] if self._current else self._pt(pt1)
        self._flatten_quad(p0, self._pt(pt1), self._pt(pt2))

    def _flatten_cubic(
        self,
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
        depth: int = 0,
    ) -> None:
        err = 0.75 * max(
            _point_to_segment_dist(p1, p0, p3),
            _point_to_segment_dist(p2, p0, p3),
        )
        if err <= self.chord_tol or depth >= 16:
            self._append_unique(p3)
            return
        p01 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
        p12 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
        p23 = ((p2[0] + p3[0]) * 0.5, (p2[1] + p3[1]) * 0.5)
        p012 = ((p01[0] + p12[0]) * 0.5, (p01[1] + p12[1]) * 0.5)
        p123 = ((p12[0] + p23[0]) * 0.5, (p12[1] + p23[1]) * 0.5)
        p0123 = ((p012[0] + p123[0]) * 0.5, (p012[1] + p123[1]) * 0.5)
        self._flatten_cubic(p0, p01, p012, p0123, depth + 1)
        self._flatten_cubic(p0123, p123, p23, p3, depth + 1)

    def _curveToOne(
        self,
        pt1: tuple[float, float],
        pt2: tuple[float, float],
        pt3: tuple[float, float],
    ) -> None:
        p0 = self._current[-1] if self._current else self._pt(pt1)
        self._flatten_cubic(p0, self._pt(pt1), self._pt(pt2), self._pt(pt3))

    def _closePath(self) -> None:
        if len(self._current) >= 3:
            if (
                abs(self._current[-1][0] - self._current[0][0]) <= 1e-9
                and abs(self._current[-1][1] - self._current[0][1]) <= 1e-9
            ):
                self._current.pop()
            if len(self._current) >= 3:
                self.contours.append(self._current)
        self._current = []

    def _endPath(self) -> None:
        self._closePath()


def signed_area(pts: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _extract_polygons(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom] if geom.area > 1e-6 else []
    if geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        out = []
        for g in geom.geoms:
            out.extend(_extract_polygons(g))
        return out
    return []


def extract_glyph_polygon(
    font: TTFont, char: str, target_cap_height_mm: float, chord_tol: float
) -> Polygon:
    cap_height = float(font["OS/2"].sCapHeight)
    scale = target_cap_height_mm / cap_height

    cmap = font.getBestCmap()
    glyph_name = cmap[ord(char)]
    glyph_set = font.getGlyphSet()

    pen = FlatteningPen(glyph_set, scale=scale, chord_tol=chord_tol)
    glyph_set[glyph_name].draw(pen)

    if not pen.contours:
        raise ValueError(f"No contours extracted for glyph {char!r}")

    # Determine outer contour winding sign from the largest-area contour (TrueType outers are CW < 0).
    areas = [signed_area(c) for c in pen.contours]
    outer_sign = -1.0 if areas[max(range(len(areas)), key=lambda i: abs(areas[i]))] < 0 else 1.0

    outer_polys: list[Polygon] = []
    hole_polys: list[Polygon] = []
    for contour, area in zip(pen.contours, areas):
        poly = Polygon(contour)
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        cleaned = _extract_polygons(poly)
        if (area * outer_sign) >= 0:
            outer_polys.extend(cleaned)
        else:
            hole_polys.extend(cleaned)

    outer_union = shapely.unary_union(outer_polys) if outer_polys else Polygon()
    hole_union = shapely.unary_union(hole_polys) if hole_polys else Polygon()
    merged = outer_union.difference(hole_union) if not hole_union.is_empty else outer_union
    merged = shapely.unary_union(merged)

    polys = _extract_polygons(merged)
    if not polys:
        raise ValueError(f"Cleaned geometry empty for glyph {char!r}")
    poly = max(polys, key=lambda p: p.area)
    poly = orient(poly, sign=1.0)

    # Normalize origin so bounding box starts at (0, 0).
    minx, miny, _, _ = poly.bounds
    return affinity.translate(poly, xoff=-minx, yoff=-miny)


def _ring_ccw_coords(ring) -> list[tuple[float, float]]:
    pts = [(float(x), float(y)) for x, y in ring.coords[:-1]]
    if signed_area(pts) < 0:
        pts.reverse()
    return pts


def shapely_to_packingsolver(poly: Polygon) -> ir.ShapeWithHoles:
    outer_pts = _ring_ccw_coords(poly.exterior)
    outer_shape = ir.build_shape(outer_pts)
    hole_shapes = [ir.build_shape(_ring_ccw_coords(interior)) for interior in poly.interiors]
    swh = ir.ShapeWithHoles(outer_shape, hole_shapes)
    if not swh.check():
        raise ValueError("ShapeWithHoles failed packingsolver check()")
    return swh


def polygon_to_svg_path_d(poly: Polygon, y_flip_top: float, x_off: float = 0.0, y_off: float = 0.0) -> str:
    parts = []
    rings = [poly.exterior, *poly.interiors]
    for ring in rings:
        coords = list(ring.coords)[:-1]
        if not coords:
            continue
        cmds = []
        for idx, (x, y) in enumerate(coords):
            sx = x + x_off
            sy = y_flip_top - (y + y_off)
            prefix = "M" if idx == 0 else "L"
            cmds.append(f"{prefix}{sx:.3f},{sy:.3f}")
        cmds.append("Z")
        parts.append(" ".join(cmds))
    return " ".join(parts)


def write_input_parts_svg(
    out_path: Path,
    specs: list[tuple[str, float, int]],
    glyph_polys: dict[str, Polygon],
) -> None:
    cols = 12
    gap = 25.0
    margin = 25.0

    # Group rows by letter spec (12 per row for A..V, 5 on final row for small I).
    rows: list[list[tuple[str, Polygon, int]]] = []
    for ch, _, count in specs:
        poly = glyph_polys[ch]
        row = [(ch, poly, idx + 1) for idx in range(count)]
        for start in range(0, len(row), cols):
            rows.append(row[start : start + cols])

    row_heights = [max(p.bounds[3] - p.bounds[1] for _, p, _ in r) for r in rows]
    row_widths = [
        sum((p.bounds[2] - p.bounds[0]) for _, p, _ in r) + gap * max(0, len(r) - 1)
        for r in rows
    ]
    total_w = max(row_widths) + 2 * margin
    total_h = sum(row_heights) + gap * max(0, len(rows) - 1) + 2 * margin

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w:.2f}mm" height="{total_h:.2f}mm" viewBox="0 0 {total_w:.2f} {total_h:.2f}">',
        f'  <rect x="0" y="0" width="{total_w:.2f}" height="{total_h:.2f}" fill="#ffffff"/>',
    ]

    cur_y = margin
    for r_idx, row in enumerate(rows):
        rh = row_heights[r_idx]
        cur_x = margin
        for ch, poly, copy_num in row:
            minx, miny, maxx, maxy = poly.bounds
            pw = maxx - minx
            ph = maxy - miny
            # Place upright in SVG coordinates inside this cell.
            y_flip_top = cur_y + ph
            d = polygon_to_svg_path_d(poly, y_flip_top=y_flip_top, x_off=cur_x, y_off=0.0)
            color = COLORS[ch]
            svg_lines.append(
                f'  <path id="{ch}_{copy_num:02d}" d="{d}" fill="{color}" fill-opacity="0.75" '
                f'fill-rule="evenodd" stroke="#0f172a" stroke-width="0.6"/>'
            )
            cur_x += pw + gap
        cur_y += rh + gap

    svg_lines.append("</svg>")
    out_path.write_text("\n".join(svg_lines), encoding="utf-8")


def place_polygon(poly: Polygon, item: ir.SolutionItem) -> Polygon:
    g = poly
    if item.mirror:
        g = affinity.scale(g, xfact=-1.0, yfact=1.0, origin=(0.0, 0.0))
    if abs(item.angle) > 1e-12:
        g = affinity.rotate(g, item.angle, origin=(0.0, 0.0))
    return affinity.translate(g, xoff=item.bl_corner.x, yoff=item.bl_corner.y)


def write_result_preview_svg(
    out_path: Path,
    sheets_placed: list[list[tuple[str, Polygon, ir.SolutionItem]]],
    sheet_w: float,
    sheet_h: float,
    margin: float,
) -> None:
    pad = 40.0
    header_h = 45.0
    sheet_gap = 60.0
    n_sheets = max(1, len(sheets_placed))
    total_w = sheet_w + 2 * pad
    total_h = pad + n_sheets * (header_h + sheet_h) + max(0, n_sheets - 1) * sheet_gap + pad

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w:.2f}" height="{total_h:.2f}" viewBox="0 0 {total_w:.2f} {total_h:.2f}">',
        '  <style>text { font-family: Arial, sans-serif; }</style>',
        f'  <rect x="0" y="0" width="{total_w:.2f}" height="{total_h:.2f}" fill="#f1f5f9"/>',
    ]

    usable_area = (sheet_w - 2 * margin) * (sheet_h - 2 * margin)
    for s_idx, items in enumerate(sheets_placed):
        sx0 = pad
        sy_header = pad + s_idx * (header_h + sheet_h + sheet_gap)
        sy0 = sy_header + header_h

        parts_area = sum(p.area for _, p, _ in items)
        util_usable = 100.0 * parts_area / usable_area
        util_gross = 100.0 * parts_area / (sheet_w * sheet_h)

        svg_lines.append(
            f'  <text x="{sx0:.1f}" y="{sy_header + 30:.1f}" font-size="24" font-weight="bold" fill="#0f172a">'
            f'Sheet {s_idx + 1} — {len(items)} parts | Usable area fill: {util_usable:.1f}% (Gross: {util_gross:.1f}%)</text>'
        )
        # Sheet rectangle
        svg_lines.append(
            f'  <rect x="{sx0:.2f}" y="{sy0:.2f}" width="{sheet_w:.2f}" height="{sheet_h:.2f}" '
            f'fill="#ffffff" stroke="#1e293b" stroke-width="2"/>'
        )
        # Margin box [15, 2425] x [15, 1205]
        svg_lines.append(
            f'  <rect x="{sx0 + margin:.2f}" y="{sy0 + margin:.2f}" '
            f'width="{sheet_w - 2 * margin:.2f}" height="{sheet_h - 2 * margin:.2f}" '
            f'fill="none" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="10,6"/>'
        )

        # Placed items (flip Y inside sheet: y_svg = sy0 + (sheet_h - y))
        y_flip_top = sy0 + sheet_h
        for ch, placed_poly, sol_item in items:
            d = polygon_to_svg_path_d(placed_poly, y_flip_top=y_flip_top, x_off=sx0, y_off=0.0)
            color = COLORS[ch]
            svg_lines.append(
                f'  <path d="{d}" fill="{color}" fill-opacity="0.80" fill-rule="evenodd" '
                f'stroke="#0f172a" stroke-width="1.0">'
                f'<title>{ch} angle={sol_item.angle:.0f} deg</title></path>'
            )

    svg_lines.append("</svg>")
    out_path.write_text("\n".join(svg_lines), encoding="utf-8")


def main() -> None:
    ps_version = importlib.metadata.version("packingsolver")
    print("=" * 72)
    print(f"packingsolver version : {ps_version} (__version__={packingsolver.__version__})")
    print(f"fontTools version     : {fontTools.__version__}")
    print(f"shapely version       : {shapely.__version__}")
    print(f"psutil version        : {psutil.__version__}")
    print("=" * 72)

    if not FONT_PATH.exists():
        raise FileNotFoundError(f"Font not found: {FONT_PATH}")

    font = TTFont(str(FONT_PATH))
    glyph_polys: dict[str, Polygon] = {}
    for ch, cap_h, _ in PART_SPECS:
        poly = extract_glyph_polygon(font, ch, cap_h, CHORD_TOL_MM)
        glyph_polys[ch] = poly
        minx, miny, maxx, maxy = poly.bounds
        print(
            f"Glyph {ch} ({cap_h:5.1f} mm): "
            f"bbox={maxx - minx:6.2f} x {maxy - miny:6.2f} mm, "
            f"holes={len(poly.interiors)}, "
            f"ext_verts={len(poly.exterior.coords) - 1}, "
            f"area={poly.area:8.1f} mm^2"
        )

    base_dir = Path(__file__).resolve().parent
    input_svg_path = base_dir / "test_input_parts.svg"
    write_input_parts_svg(input_svg_path, PART_SPECS, glyph_polys)
    total_requested = sum(c for _, _, c in PART_SPECS)
    print(f"\nSaved {total_requested} un-nested parts to: {input_svg_path}")

    # Configure packingsolver.irregular instance
    builder = ir.InstanceBuilder()
    builder.set_objective(ir.Objective.BinPacking)
    builder.set_item_item_minimum_spacing(SPACING)

    bin_shape = ir.build_rectangle(0.0, SHEET_W, 0.0, SHEET_H)
    builder.add_bin_type(bin_shape, copies=-1, item_bin_minimum_spacing=MARGIN)

    item_type_chars: list[str] = []
    for ch, _, copies in PART_SPECS:
        swh = shapely_to_packingsolver(glyph_polys[ch])
        type_id = builder.add_item_type(
            swh,
            allowed_rotations=[(0.0, 0.0, False), (180.0, 180.0, False)],
            copies=copies,
        )
        assert type_id == len(item_type_chars)
        item_type_chars.append(ch)

    instance = builder.build()

    params = ir.OptimizeParameters()
    params.time_limit = TIME_LIMIT_SEC
    params.verbosity_level = 0

    proc = psutil.Process()
    rss_before_mb = proc.memory_info().rss / (1024.0 * 1024.0)
    peak_rss_mb = rss_before_mb
    stop_event = threading.Event()

    def _sample_ram() -> None:
        nonlocal peak_rss_mb
        while not stop_event.is_set():
            rss_mb = proc.memory_info().rss / (1024.0 * 1024.0)
            if rss_mb > peak_rss_mb:
                peak_rss_mb = rss_mb
            time.sleep(0.02)

    sampler = threading.Thread(target=_sample_ram, daemon=True)
    sampler.start()
    t0 = time.perf_counter()
    output = ir.optimize(instance, params)
    wall_time = time.perf_counter() - t0
    stop_event.set()
    sampler.join(timeout=1.0)

    mem_after = proc.memory_info()
    rss_after_mb = mem_after.rss / (1024.0 * 1024.0)
    peak_rss_mb = max(peak_rss_mb, rss_after_mb)
    peak_wset_mb = getattr(mem_after, "peak_wset", 0) / (1024.0 * 1024.0)

    sol = output.solution
    print(
        f"\nSolve finished: wall_time={wall_time:.3f}s (solver_time={output.time:.3f}s), "
        f"feasible={sol.feasible()}, optimal={output.is_proven_optimal()}, "
        f"peak_rss={peak_rss_mb:.1f} MB (peak_wset={peak_wset_mb:.1f} MB)"
    )

    # Independent Shapely (STRtree) verification on placed original 0.05 mm polygons
    usable_box = box(MARGIN, MARGIN, SHEET_W - MARGIN, SHEET_H - MARGIN)
    eps_tol = 1e-6

    sheets_placed: list[list[tuple[str, Polygon, ir.SolutionItem]]] = []
    placed_counts: dict[str, int] = {ch: 0 for ch, _, _ in PART_SPECS}

    min_euclid_dist = float("inf")
    overlap_pairs = 0
    spacing_violations = 0
    boundary_violations = 0
    max_boundary_overshoot = 0.0
    i_in_o_hole_count = 0
    i_in_any_hole_count = 0

    for bin_pos in range(sol.number_of_bins()):
        sbin = sol.bin(bin_pos)
        for _copy in range(sbin.copies):
            sheet_items: list[tuple[str, Polygon, ir.SolutionItem]] = []
            sheet_polys: list[Polygon] = []

            for sol_item in sbin.items:
                ch = item_type_chars[sol_item.item_type_id]
                placed_poly = place_polygon(glyph_polys[ch], sol_item)
                sheet_items.append((ch, placed_poly, sol_item))
                sheet_polys.append(placed_poly)
                placed_counts[ch] += 1

                # Boundary check against [15, 2425] x [15, 1205]
                minx, miny, maxx, maxy = placed_poly.bounds
                overshoot = max(
                    MARGIN - minx,
                    MARGIN - miny,
                    maxx - (SHEET_W - MARGIN),
                    maxy - (SHEET_H - MARGIN),
                    0.0,
                )
                if overshoot > max_boundary_overshoot:
                    max_boundary_overshoot = overshoot
                if overshoot > eps_tol or not usable_box.buffer(eps_tol).covers(placed_poly):
                    boundary_violations += 1

            # STRtree pair-wise clearance & overlap check
            if len(sheet_polys) >= 2:
                tree = STRtree(sheet_polys)
                indices, distances = tree.query_nearest(
                    sheet_polys, exclusive=True, all_matches=True, return_distance=True
                )
                seen_pairs: set[tuple[int, int]] = set()
                for idx_a, idx_b, dist in zip(indices[0], indices[1], distances):
                    a, b = int(idx_a), int(idx_b)
                    pair = (min(a, b), max(a, b))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                    if dist < min_euclid_dist:
                        min_euclid_dist = float(dist)
                    if dist <= 1e-6:
                        overlap_pairs += 1
                    if dist + 1e-6 < SPACING:
                        spacing_violations += 1

            # Check if any small 'I' is nested inside an 'O' hole (or any hole)
            o_holes = [
                Polygon(p.interiors[0])
                for ch, p, _ in sheet_items
                if ch == "O" and len(p.interiors) > 0
            ]
            all_holes = [
                Polygon(hole_ring)
                for _, p, _ in sheet_items
                for hole_ring in p.interiors
            ]
            for ch, p, _ in sheet_items:
                if ch == "I":
                    if any(hp.covers(p) for hp in o_holes):
                        i_in_o_hole_count += 1
                    if any(hp.covers(p) for hp in all_holes):
                        i_in_any_hole_count += 1

            sheets_placed.append(sheet_items)

    total_sheets = len(sheets_placed)
    total_placed = sum(placed_counts.values())
    total_unplaced = total_requested - total_placed

    preview_svg_path = base_dir / "test_result_preview.svg"
    write_result_preview_svg(preview_svg_path, sheets_placed, SHEET_W, SHEET_H, MARGIN)
    print(f"Saved result preview to: {preview_svg_path}")

    # Evaluate PASS / FAIL checks
    checks = [
        (
            "All 77 parts placed",
            total_placed == total_requested and total_unplaced == 0,
            f"placed={total_placed}/{total_requested}, unplaced={total_unplaced}",
        ),
        (
            "Boundary violations == 0",
            boundary_violations == 0,
            f"violations={boundary_violations}, max_overshoot={max_boundary_overshoot:.6f} mm",
        ),
        (
            f"Min Euclidean spacing >= {SPACING} mm",
            min_euclid_dist + 1e-6 >= SPACING and overlap_pairs == 0,
            f"min_dist={min_euclid_dist:.4f} mm, overlaps={overlap_pairs}, <{SPACING}mm_pairs={spacing_violations}",
        ),
        (
            "At least one small 'I' in an 'O' hole",
            i_in_o_hole_count >= 1,
            f"I_in_O_hole={i_in_o_hole_count} (I_in_any_hole={i_in_any_hole_count})",
        ),
        (
            f"Time limit <= {TIME_LIMIT_SEC:.1f}s (wall)",
            wall_time <= TIME_LIMIT_SEC + 1.0,
            f"wall={wall_time:.3f}s, solver={output.time:.3f}s",
        ),
    ]

    print("\n" + "=" * 88)
    print("FEASIBILITY BENCHMARK SUMMARY")
    print("=" * 88)
    print(f"{'Metric / Check':<40} | {'Status':<6} | {'Details'}")
    print("-" * 88)
    print(f"{'packingsolver version':<40} | {'INFO':<6} | {ps_version}")
    print(f"{'Total sheets used (2440x1220 mm)':<40} | {'INFO':<6} | {total_sheets}")
    print(
        f"{'Per-letter placed counts':<40} | {'INFO':<6} | "
        + ", ".join(f"{ch}:{placed_counts[ch]}/{req}" for ch, _, req in PART_SPECS)
    )
    print(
        f"{'Peak process RAM (psutil)':<40} | {'INFO':<6} | "
        f"peak_rss={peak_rss_mb:.1f} MB, peak_wset={peak_wset_mb:.1f} MB"
    )
    print("-" * 88)
    all_passed = True
    for name, passed, details in checks:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"{name:<40} | {status:<6} | {details}")
    print("=" * 88)
    print(f"OVERALL BENCHMARK RESULT: {'PASS' if all_passed else 'FAIL'}")
    print("=" * 88)


if __name__ == "__main__":
    main()
