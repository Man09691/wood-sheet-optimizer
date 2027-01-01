"""Canonical immutable curve primitives, exact transforms, and dual chordal flattening."""

from __future__ import annotations

import math
from typing import Literal, Sequence

import shapely
from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry.polygon import orient

from backend.models.schemas import (
    CurveLoop,
    CurveSegment,
    NormalizedPart,
    Point2D,
    PolygonData,
)


def signed_area(pts: Sequence[Point2D]) -> float:
    """Compute signed area of a closed 2D ring (positive = CCW in Y-up)."""
    area = 0.0
    n = len(pts)
    if n < 3:
        return 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _point_to_segment_dist(p: Point2D, a: Point2D, b: Point2D) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def transform_point(
    pt: Point2D,
    x_mm: float = 0.0,
    y_mm: float = 0.0,
    angle_deg: float = 0.0,
    mirror: bool = False,
) -> Point2D:
    """Canonical Contract 1 transform: (1) mirror -> (2) rotate(origin) -> (3) translate."""
    x, y = pt
    if mirror:
        x = -x
    a = angle_deg % 360.0
    if abs(a - 90.0) < 1e-9:
        rx, ry = -y, x
    elif abs(a - 180.0) < 1e-9:
        rx, ry = -x, -y
    elif abs(a - 270.0) < 1e-9:
        rx, ry = y, -x
    elif abs(a) < 1e-9:
        rx, ry = x, y
    else:
        rad = math.radians(a)
        c, s = math.cos(rad), math.sin(rad)
        rx, ry = x * c - y * s, x * s + y * c
    return (rx + x_mm, ry + y_mm)


def transform_curve_loops(
    loops: Sequence[CurveLoop],
    x_mm: float = 0.0,
    y_mm: float = 0.0,
    angle_deg: float = 0.0,
    mirror: bool = False,
) -> list[CurveLoop]:
    """Return new transformed CurveLoops without mutating input source curves."""
    transformed: list[CurveLoop] = []
    for loop in loops:
        segs: list[CurveSegment] = []
        for seg in loop.segments:
            kwargs: dict = {"kind": seg.kind}
            if seg.start is not None:
                kwargs["start"] = transform_point(seg.start, x_mm, y_mm, angle_deg, mirror)
            if seg.end is not None:
                kwargs["end"] = transform_point(seg.end, x_mm, y_mm, angle_deg, mirror)
            if seg.ctrl1 is not None:
                kwargs["ctrl1"] = transform_point(seg.ctrl1, x_mm, y_mm, angle_deg, mirror)
            if seg.ctrl2 is not None:
                kwargs["ctrl2"] = transform_point(seg.ctrl2, x_mm, y_mm, angle_deg, mirror)
            if seg.center is not None:
                kwargs["center"] = transform_point(seg.center, x_mm, y_mm, angle_deg, mirror)
            if seg.radius is not None:
                kwargs["radius"] = seg.radius
            if seg.start_angle_deg is not None and seg.end_angle_deg is not None:
                sa = seg.start_angle_deg
                ea = seg.end_angle_deg
                ccw = seg.ccw if seg.ccw is not None else True
                if mirror:
                    sa = 180.0 - sa
                    ea = 180.0 - ea
                    ccw = not ccw
                kwargs["start_angle_deg"] = sa + angle_deg
                kwargs["end_angle_deg"] = ea + angle_deg
                kwargs["ccw"] = ccw
            segs.append(CurveSegment(**kwargs))
        transformed.append(CurveLoop(is_hole=loop.is_hole, segments=tuple(segs)))
    return transformed


def _flatten_quad(
    p0: Point2D, p1: Point2D, p2: Point2D, tol: float, out: list[Point2D], depth: int = 0
) -> None:
    if 0.5 * _point_to_segment_dist(p1, p0, p2) <= tol or depth >= 18:
        out.append(p2)
        return
    m01 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    m12 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
    m012 = ((m01[0] + m12[0]) * 0.5, (m01[1] + m12[1]) * 0.5)
    _flatten_quad(p0, m01, m012, tol, out, depth + 1)
    _flatten_quad(m012, m12, p2, tol, out, depth + 1)


def _flatten_cubic(
    p0: Point2D,
    p1: Point2D,
    p2: Point2D,
    p3: Point2D,
    tol: float,
    out: list[Point2D],
    depth: int = 0,
) -> None:
    err = 0.75 * max(
        _point_to_segment_dist(p1, p0, p3),
        _point_to_segment_dist(p2, p0, p3),
    )
    if err <= tol or depth >= 18:
        out.append(p3)
        return
    p01 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    p12 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
    p23 = ((p2[0] + p3[0]) * 0.5, (p2[1] + p3[1]) * 0.5)
    p012 = ((p01[0] + p12[0]) * 0.5, (p01[1] + p12[1]) * 0.5)
    p123 = ((p12[0] + p23[0]) * 0.5, (p12[1] + p23[1]) * 0.5)
    p0123 = ((p012[0] + p123[0]) * 0.5, (p012[1] + p123[1]) * 0.5)
    _flatten_cubic(p0, p01, p012, p0123, tol, out, depth + 1)
    _flatten_cubic(p0123, p123, p23, p3, tol, out, depth + 1)


def flatten_curve_segment(seg: CurveSegment, chord_tol_mm: float = 0.05) -> list[Point2D]:
    """Flatten a single CurveSegment within chord_tol_mm (returns endpoints inclusive)."""
    if seg.kind == "line":
        assert seg.start is not None and seg.end is not None
        return [seg.start, seg.end]
    if seg.kind == "quad_bezier":
        assert seg.start is not None and seg.ctrl1 is not None and seg.end is not None
        pts: list[Point2D] = [seg.start]
        _flatten_quad(seg.start, seg.ctrl1, seg.end, chord_tol_mm, pts)
        return pts
    if seg.kind == "cubic_bezier":
        assert (
            seg.start is not None
            and seg.ctrl1 is not None
            and seg.ctrl2 is not None
            and seg.end is not None
        )
        pts = [seg.start]
        _flatten_cubic(seg.start, seg.ctrl1, seg.ctrl2, seg.end, chord_tol_mm, pts)
        return pts
    if seg.kind == "arc":
        assert (
            seg.center is not None
            and seg.radius is not None
            and seg.start_angle_deg is not None
            and seg.end_angle_deg is not None
        )
        cx, cy = seg.center
        r = seg.radius
        ccw = True if seg.ccw is None else seg.ccw
        sa = math.radians(seg.start_angle_deg)
        ea = math.radians(seg.end_angle_deg)
        if ccw:
            while ea <= sa:
                ea += 2.0 * math.pi
            sweep = ea - sa
        else:
            while ea >= sa:
                ea -= 2.0 * math.pi
            sweep = ea - sa
        if r > chord_tol_mm:
            max_step = 2.0 * math.acos(max(-1.0, 1.0 - chord_tol_mm / r))
        else:
            max_step = math.pi / 4.0
        max_step = min(max_step, math.pi / 4.0)
        steps = max(2, int(math.ceil(abs(sweep) / max_step)))
        pts = []
        for i in range(steps + 1):
            ang = sa + sweep * (i / steps)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        if seg.start is not None:
            pts[0] = seg.start
        if seg.end is not None:
            pts[-1] = seg.end
        return pts
    raise ValueError(f"Unsupported CurveSegment kind: {seg.kind!r}")


def flatten_curve_loop(loop: CurveLoop, chord_tol_mm: float = 0.05) -> list[Point2D]:
    """Flatten a closed CurveLoop into unique ordered ring vertices."""
    ring: list[Point2D] = []
    for seg in loop.segments:
        pts = flatten_curve_segment(seg, chord_tol_mm=chord_tol_mm)
        for pt in pts:
            if not ring or math.hypot(pt[0] - ring[-1][0], pt[1] - ring[-1][1]) > 1e-9:
                ring.append(pt)
    if len(ring) >= 2 and math.hypot(ring[-1][0] - ring[0][0], ring[-1][1] - ring[0][1]) <= 1e-9:
        ring.pop()
    return ring


def extract_polygons(geom) -> list[ShapelyPolygon]:
    """Extract valid non-empty Polygon geometries from any Shapely geometry."""
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom] if geom.area > 1e-6 else []
    if geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        out: list[ShapelyPolygon] = []
        for sub in geom.geoms:
            out.extend(extract_polygons(sub))
        return out
    return []


def flatten_curve_loops_to_polygon(
    loops: Sequence[CurveLoop], chord_tol_mm: float = 0.005
) -> ShapelyPolygon:
    """Flatten CurveLoops at chord_tol_mm and return a clean oriented Shapely Polygon."""
    outer_polys: list[ShapelyPolygon] = []
    hole_polys: list[ShapelyPolygon] = []

    for loop in loops:
        pts = flatten_curve_loop(loop, chord_tol_mm=chord_tol_mm)
        if len(pts) < 3:
            continue
        poly = ShapelyPolygon(pts)
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        cleaned = extract_polygons(poly)
        if loop.is_hole:
            hole_polys.extend(cleaned)
        else:
            outer_polys.extend(cleaned)

    if not outer_polys:
        raise ValueError("Cannot build polygon: no valid outer contour loops.")

    outer_union = shapely.unary_union(outer_polys)
    hole_union = shapely.unary_union(hole_polys) if hole_polys else ShapelyPolygon()
    merged = outer_union.difference(hole_union) if not hole_union.is_empty else outer_union
    merged = shapely.unary_union(merged)
    polys = extract_polygons(merged)
    if not polys:
        raise ValueError("Polygon geometry collapsed after union/difference cleanup.")
    best = max(polys, key=lambda p: p.area)
    return orient(best, sign=1.0)


def build_normalized_part(
    part_id: str,
    label: str,
    source_mode: Literal["font_text", "dxf", "svg"],
    source_curves: Sequence[CurveLoop],
    quantity: int = 1,
    char_group_id: str | None = None,
    sign_name: str | None = None,
    piece_index: int = 0,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
    repair_log: Sequence[str] = (),
) -> NormalizedPart:
    """Normalize source curves to bbox origin (0, 0) and precompute 0.05mm + 0.005mm polygons."""
    raw_val_poly = flatten_curve_loops_to_polygon(source_curves, chord_tol_mm=0.005)
    minx, miny, maxx, maxy = raw_val_poly.bounds

    shifted_curves = transform_curve_loops(source_curves, x_mm=-minx, y_mm=-miny)
    nest_poly = flatten_curve_loops_to_polygon(shifted_curves, chord_tol_mm=0.05)
    val_poly = affinity.translate(raw_val_poly, xoff=-minx, yoff=-miny)

    ext_coords = [(float(x), float(y)) for x, y in nest_poly.exterior.coords[:-1]]
    holes_coords = [
        [(float(x), float(y)) for x, y in ring.coords[:-1]]
        for ring in nest_poly.interiors
    ]

    val_ext = tuple((float(x), float(y)) for x, y in val_poly.exterior.coords[:-1])
    val_holes = tuple(
        tuple((float(x), float(y)) for x, y in ring.coords[:-1])
        for ring in val_poly.interiors
    )

    width_mm = float(maxx - minx)
    height_mm = float(maxy - miny)

    part = NormalizedPart(
        part_id=part_id,
        label=label,
        source_mode=source_mode,
        char_group_id=char_group_id,
        sign_name=sign_name,
        piece_index=piece_index,
        quantity=quantity,
        grain_angle_deg=grain_angle_deg,
        width_mm=width_mm,
        height_mm=height_mm,
        area_mm2=float(val_poly.area),
        exterior_mm=ext_coords,
        holes_mm=holes_coords,
        source_curves=shifted_curves,
        repair_log=list(repair_log),
    )
    part.set_validation_polygon(
        PolygonData(
            chord_tol_mm=0.005,
            exterior_mm=val_ext,
            holes_mm=val_holes,
        )
    )
    return part
