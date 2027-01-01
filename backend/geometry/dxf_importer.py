"""DXF vector importer via ezdxf with unit confirmation, mirrored/arc/insert support, and 0.05 mm stitching."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Literal, Sequence

import ezdxf
import ezdxf.path
from pydantic import BaseModel, Field
from shapely.geometry import Polygon as ShapelyPolygon

from backend.geometry.curves import (
    build_normalized_part,
    flatten_curve_loop,
)
from backend.models.schemas import BBox2D, CurveLoop, CurveSegment, NormalizedPart, Point2D


class UnsupportedCADFormatError(ValueError):
    """Raised when unsupported proprietary CAD formats (.CDR, .DWG) are uploaded."""


class OpenContourError(ValueError):
    """Raised when contours remain open beyond the 0.05 mm micro-gap stitch tolerance."""


class DXFImportError(ValueError):
    """Raised when a DXF file cannot be parsed or yields no valid geometry."""


_INSUNITS_MAP: dict[int, Literal["mm", "cm", "inch", "unknown"]] = {
    4: "mm",
    5: "cm",
    1: "inch",
}

_UNIT_FACTORS: dict[Literal["mm", "cm", "inch"], float] = {
    "mm": 1.0,
    "cm": 10.0,
    "inch": 25.4,
}


class DxfImportResult(BaseModel):
    """Result of DXF inspection / import with unit confirmation gate."""

    parts: list[NormalizedPart] = Field(default_factory=list)
    detected_unit: Literal["mm", "cm", "inch", "unknown"]
    insunits_code: int
    unit_confirmed: bool
    bbox_raw: BBox2D
    bbox_mm_if_applied: BBox2D
    warnings: list[str] = Field(default_factory=list)
    repair_log: list[str] = Field(default_factory=list)


def _scale_pt(pt: Point2D, scale: float) -> Point2D:
    return (float(pt[0]) * scale, float(pt[1]) * scale)


def _scale_segment(seg: CurveSegment, scale: float) -> CurveSegment:
    kwargs: dict = {"kind": seg.kind}
    if seg.start is not None:
        kwargs["start"] = _scale_pt(seg.start, scale)
    if seg.end is not None:
        kwargs["end"] = _scale_pt(seg.end, scale)
    if seg.ctrl1 is not None:
        kwargs["ctrl1"] = _scale_pt(seg.ctrl1, scale)
    if seg.ctrl2 is not None:
        kwargs["ctrl2"] = _scale_pt(seg.ctrl2, scale)
    if seg.center is not None:
        kwargs["center"] = _scale_pt(seg.center, scale)
    if seg.radius is not None:
        kwargs["radius"] = float(seg.radius) * scale
    if seg.start_angle_deg is not None:
        kwargs["start_angle_deg"] = seg.start_angle_deg
    if seg.end_angle_deg is not None:
        kwargs["end_angle_deg"] = seg.end_angle_deg
    if seg.ccw is not None:
        kwargs["ccw"] = seg.ccw
    return CurveSegment(**kwargs)


def _path_to_segment_chains(dxf_path: ezdxf.path.Path) -> list[list[CurveSegment]]:
    chains: list[list[CurveSegment]] = []
    for sub in dxf_path.sub_paths():
        cur: Point2D = (float(sub.start.x), float(sub.start.y))
        segs: list[CurveSegment] = []
        for cmd in sub.commands():
            if cmd.type == ezdxf.path.Command.LINE_TO:
                end = (float(cmd.end.x), float(cmd.end.y))
                if math.hypot(end[0] - cur[0], end[1] - cur[1]) > 1e-9:
                    segs.append(CurveSegment(kind="line", start=cur, end=end))
                    cur = end
            elif cmd.type == ezdxf.path.Command.CURVE3_TO:
                end = (float(cmd.end.x), float(cmd.end.y))
                ctrl = (float(cmd.ctrl.x), float(cmd.ctrl.y))
                segs.append(
                    CurveSegment(kind="quad_bezier", start=cur, ctrl1=ctrl, end=end)
                )
                cur = end
            elif cmd.type == ezdxf.path.Command.CURVE4_TO:
                end = (float(cmd.end.x), float(cmd.end.y))
                c1 = (float(cmd.ctrl1.x), float(cmd.ctrl1.y))
                c2 = (float(cmd.ctrl2.x), float(cmd.ctrl2.y))
                segs.append(
                    CurveSegment(
                        kind="cubic_bezier", start=cur, ctrl1=c1, ctrl2=c2, end=end
                    )
                )
                cur = end
        if segs:
            chains.append(segs)
    return chains


def _arc_or_circle_to_chains(entity) -> list[list[CurveSegment]] | None:
    """Convert planar CIRCLE/ARC cleanly to exact circular CurveSegments in WCS."""
    dtype = entity.dxftype()
    ext = getattr(entity.dxf, "extrusion", (0.0, 0.0, 1.0))
    if abs(abs(float(ext[2])) - 1.0) > 1e-5:
        return None
    ocs = entity.ocs()
    center_wcs = ocs.to_wcs(entity.dxf.center)
    cx, cy = float(center_wcs.x), float(center_wcs.y)
    r = float(entity.dxf.radius)
    if r <= 1e-9:
        return []
    flipped = float(ext[2]) < 0.0

    if dtype == "CIRCLE":
        p0 = (cx + r, cy)
        p1 = (cx - r, cy)
        return [[
            CurveSegment(
                kind="arc",
                start=p0,
                end=p1,
                center=(cx, cy),
                radius=r,
                start_angle_deg=0.0,
                end_angle_deg=180.0,
                ccw=True,
            ),
            CurveSegment(
                kind="arc",
                start=p1,
                end=p0,
                center=(cx, cy),
                radius=r,
                start_angle_deg=180.0,
                end_angle_deg=360.0,
                ccw=True,
            ),
        ]]

    if dtype == "ARC":
        sa = float(entity.dxf.start_angle)
        ea = float(entity.dxf.end_angle)
        p_start = ocs.to_wcs(entity.start_point)
        p_end = ocs.to_wcs(entity.end_point)
        start_wcs = (float(p_start.x), float(p_start.y))
        end_wcs = (float(p_end.x), float(p_end.y))
        ang_start = math.degrees(math.atan2(start_wcs[1] - cy, start_wcs[0] - cx))
        ang_end = math.degrees(math.atan2(end_wcs[1] - cy, end_wcs[0] - cx))
        return [[
            CurveSegment(
                kind="arc",
                start=start_wcs,
                end=end_wcs,
                center=(cx, cy),
                radius=r,
                start_angle_deg=ang_start,
                end_angle_deg=ang_end,
                ccw=not flipped,
            )
        ]]
    return None


def _reverse_segment(seg: CurveSegment) -> CurveSegment:
    if seg.kind == "line":
        return CurveSegment(kind="line", start=seg.end, end=seg.start)
    if seg.kind == "quad_bezier":
        return CurveSegment(
            kind="quad_bezier", start=seg.end, ctrl1=seg.ctrl1, end=seg.start
        )
    if seg.kind == "cubic_bezier":
        return CurveSegment(
            kind="cubic_bezier",
            start=seg.end,
            ctrl1=seg.ctrl2,
            ctrl2=seg.ctrl1,
            end=seg.start,
        )
    if seg.kind == "arc":
        return CurveSegment(
            kind="arc",
            start=seg.end,
            end=seg.start,
            center=seg.center,
            radius=seg.radius,
            start_angle_deg=seg.end_angle_deg,
            end_angle_deg=seg.start_angle_deg,
            ccw=not (True if seg.ccw is None else seg.ccw),
        )
    raise ValueError(f"Unsupported segment kind: {seg.kind!r}")


def _reverse_chain(chain: Sequence[CurveSegment]) -> list[CurveSegment]:
    return [_reverse_segment(s) for s in reversed(chain)]


def _deduplicate_line_chains(
    chains: list[list[CurveSegment]], repair_log: list[str]
) -> list[list[CurveSegment]]:
    seen_lines: set[tuple[tuple[float, float], tuple[float, float]]] = set()
    kept: list[list[CurveSegment]] = []
    dup_count = 0
    for chain in chains:
        if len(chain) == 1 and chain[0].kind == "line":
            s = chain[0].start
            e = chain[0].end
            assert s is not None and e is not None
            p1 = (round(s[0], 5), round(s[1], 5))
            p2 = (round(e[0], 5), round(e[1], 5))
            key = (min(p1, p2), max(p1, p2))
            if key in seen_lines:
                dup_count += 1
                continue
            seen_lines.add(key)
        kept.append(chain)
    if dup_count > 0:
        repair_log.append(f"Removed {dup_count} duplicate line segment(s).")
    return kept


def stitch_chains_to_closed_loops(
    chains: list[list[CurveSegment]],
    stitch_tol_mm: float = 0.05,
    repair_log: list[str] | None = None,
) -> list[list[CurveSegment]]:
    """Chain open segment lists and stitch micro-gaps <= stitch_tol_mm; raise OpenContourError otherwise."""
    if repair_log is None:
        repair_log = []

    closed_loops: list[list[CurveSegment]] = []
    open_chains: list[list[CurveSegment]] = []

    for chain in chains:
        if not chain:
            continue
        start = chain[0].start
        end = chain[-1].end
        assert start is not None and end is not None
        gap = math.hypot(end[0] - start[0], end[1] - start[1])
        if gap <= 1e-5:
            closed_loops.append(chain)
        else:
            open_chains.append(list(chain))

    stitched_gaps: list[float] = []
    eps_exact = 1e-5

    # Greedily merge matching open chains (first within exact tol, then within stitch_tol_mm)
    while open_chains:
        cur = open_chains.pop(0)
        progressed = True
        while progressed:
            progressed = False
            c_start = cur[0].start
            c_end = cur[-1].end
            assert c_start is not None and c_end is not None

            # Check if cur is already closed within exact tol
            if math.hypot(c_end[0] - c_start[0], c_end[1] - c_start[1]) <= eps_exact:
                break

            best_idx = -1
            best_dist = float("inf")
            best_mode = ""  # "end_start", "end_end", "start_end", "start_start"

            for idx, cand in enumerate(open_chains):
                s = cand[0].start
                e = cand[-1].end
                assert s is not None and e is not None
                d_es = math.hypot(c_end[0] - s[0], c_end[1] - s[1])
                if d_es < best_dist:
                    best_dist, best_idx, best_mode = d_es, idx, "end_start"
                d_ee = math.hypot(c_end[0] - e[0], c_end[1] - e[1])
                if d_ee < best_dist:
                    best_dist, best_idx, best_mode = d_ee, idx, "end_end"
                d_se = math.hypot(c_start[0] - e[0], c_start[1] - e[1])
                if d_se < best_dist:
                    best_dist, best_idx, best_mode = d_se, idx, "start_end"
                d_ss = math.hypot(c_start[0] - s[0], c_start[1] - s[1])
                if d_ss < best_dist:
                    best_dist, best_idx, best_mode = d_ss, idx, "start_start"

            if best_idx != -1 and best_dist <= stitch_tol_mm:
                cand = open_chains.pop(best_idx)
                if best_mode == "end_start":
                    if best_dist > eps_exact:
                        cur.append(CurveSegment(kind="line", start=c_end, end=cand[0].start))
                        stitched_gaps.append(best_dist)
                    cur.extend(cand)
                elif best_mode == "end_end":
                    rev = _reverse_chain(cand)
                    if best_dist > eps_exact:
                        cur.append(CurveSegment(kind="line", start=c_end, end=rev[0].start))
                        stitched_gaps.append(best_dist)
                    cur.extend(rev)
                elif best_mode == "start_end":
                    if best_dist > eps_exact:
                        cand.append(CurveSegment(kind="line", start=cand[-1].end, end=c_start))
                        stitched_gaps.append(best_dist)
                    cur = cand + cur
                elif best_mode == "start_start":
                    rev = _reverse_chain(cand)
                    if best_dist > eps_exact:
                        rev.append(CurveSegment(kind="line", start=rev[-1].end, end=c_start))
                        stitched_gaps.append(best_dist)
                    cur = rev + cur
                progressed = True

        # Check closure of cur
        c_start = cur[0].start
        c_end = cur[-1].end
        assert c_start is not None and c_end is not None
        final_gap = math.hypot(c_end[0] - c_start[0], c_end[1] - c_start[1])
        if final_gap <= eps_exact:
            closed_loops.append(cur)
        elif final_gap <= stitch_tol_mm:
            cur.append(CurveSegment(kind="line", start=c_end, end=c_start))
            stitched_gaps.append(final_gap)
            closed_loops.append(cur)
        else:
            raise OpenContourError(
                f"Open contour detected with gap {final_gap:.3f} mm "
                f"(exceeds {stitch_tol_mm:.2f} mm micro-gap stitch tolerance). "
                "Please close the shape in CAD before importing."
            )

    if stitched_gaps:
        repair_log.append(
            f"Stitched {len(stitched_gaps)} micro-gap(s) <= {stitch_tol_mm:.2f} mm "
            f"(max gap {max(stitched_gaps):.4f} mm)."
        )
    return closed_loops


def group_closed_loops_to_parts(
    closed_loops: Sequence[list[CurveSegment]],
    source_mode: Literal["dxf", "svg"],
    id_prefix: str,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
    repair_log: Sequence[str] = (),
    labels: Sequence[str] | None = None,
    keep_inner_grouped: bool = True,
) -> list[NormalizedPart]:
    """Detect parent-child containment depth and assemble NormalizedParts with optional hole grouping."""
    loop_polys: list[tuple[int, CurveLoop, ShapelyPolygon]] = []
    for idx, segs in enumerate(closed_loops):
        cloop = CurveLoop(is_hole=False, segments=tuple(segs))
        pts = flatten_curve_loop(cloop, chord_tol_mm=0.05)
        if len(pts) < 3:
            continue
        poly = ShapelyPolygon(pts)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty or poly.area <= 1e-4 or poly.geom_type != "Polygon":
            continue
        loop_polys.append((idx, cloop, poly))

    if not loop_polys:
        return []

    n = len(loop_polys)
    depths = [0] * n
    immediate_parent: list[int | None] = [None] * n

    for i in range(n):
        _, _, pi = loop_polys[i]
        rep = pi.representative_point()
        enclosing: list[tuple[float, int]] = []
        for j in range(n):
            if i == j:
                continue
            _, _, pj = loop_polys[j]
            if pj.area > pi.area and pj.contains(rep):
                enclosing.append((pj.area, j))
        depths[i] = len(enclosing)
        if enclosing:
            enclosing.sort(key=lambda item: item[0])
            immediate_parent[i] = enclosing[0][1]

    effective_log = list(repair_log)
    if not keep_inner_grouped and any(d % 2 != 0 for d in depths):
        effective_log.append(
            "Keep Inner Shapes Grouped is OFF: separated nested inner contours into independent parts."
        )

    parts: list[NormalizedPart] = []
    part_counter = 0
    for i in range(n):
        if keep_inner_grouped and depths[i] % 2 != 0:
            continue  # hole; attached to its even-depth parent
        orig_idx, outer_loop, _ = loop_polys[i]
        child_holes = (
            [
                CurveLoop(is_hole=True, segments=loop_polys[j][1].segments)
                for j in range(n)
                if depths[j] == depths[i] + 1 and immediate_parent[j] == i
            ]
            if keep_inner_grouped
            else []
        )
        part_counter += 1
        label = labels[orig_idx] if labels and orig_idx < len(labels) else f"{id_prefix}_{part_counter:02d}"
        part = build_normalized_part(
            part_id=f"{id_prefix}_{part_counter:03d}",
            label=label,
            source_mode=source_mode,
            source_curves=[outer_loop, *child_holes],
            quantity=1,
            piece_index=0,
            grain_angle_deg=grain_angle_deg,
            repair_log=effective_log if part_counter == 1 else (),
        )
        parts.append(part)
    return parts


def _collect_dxf_entities(entities, warnings: list[str], chains: list[list[CurveSegment]]) -> None:
    for entity in entities:
        dtype = entity.dxftype()
        if dtype == "INSERT":
            _collect_dxf_entities(entity.virtual_entities(), warnings, chains)
        elif dtype in ("TEXT", "MTEXT"):
            msg = "Live TEXT/MTEXT entity detected in DXF; convert text to outlines/curves in CAD before cutting."
            if msg not in warnings:
                warnings.append(msg)
        elif dtype in ("ARC", "CIRCLE"):
            arc_chains = _arc_or_circle_to_chains(entity)
            if arc_chains is not None:
                chains.extend(arc_chains)
            else:
                chains.extend(_path_to_segment_chains(ezdxf.path.make_path(entity)))
        elif dtype in ("LINE", "LWPOLYLINE", "POLYLINE", "SPLINE", "ELLIPSE"):
            chains.extend(_path_to_segment_chains(ezdxf.path.make_path(entity)))


def _compute_chains_bbox(chains: Sequence[Sequence[CurveSegment]]) -> BBox2D:
    xs: list[float] = []
    ys: list[float] = []
    for chain in chains:
        pts = flatten_curve_loop(CurveLoop(is_hole=False, segments=tuple(chain)), chord_tol_mm=0.05)
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def import_dxf(
    file_path_or_bytes: str | Path | bytes,
    filename: str | None = None,
    confirmed_unit: Literal["mm", "cm", "inch"] | None = None,
    stitch_tol_mm: float = 0.05,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
    keep_inner_grouped: bool = True,
) -> DxfImportResult:
    """Read DXF via ezdxf, enforce unit confirmation, deduplicate, and stitch <= 0.05 mm gaps."""
    name = filename or (str(file_path_or_bytes) if isinstance(file_path_or_bytes, (str, Path)) else "upload.dxf")
    ext = Path(name).suffix.lower()
    if ext in (".cdr", ".dwg"):
        raise UnsupportedCADFormatError(
            f"Unsupported CAD format {ext!r}. Please export your design as DXF (R2010/R2018) or SVG."
        )

    if isinstance(file_path_or_bytes, bytes):
        doc = ezdxf.read(io.StringIO(file_path_or_bytes.decode("utf-8", errors="replace")))
    else:
        doc = ezdxf.readfile(str(file_path_or_bytes))

    insunits = int(doc.header.get("$INSUNITS", 0))
    detected_unit = _INSUNITS_MAP.get(insunits, "unknown")

    warnings: list[str] = []
    repair_log: list[str] = []
    raw_chains: list[list[CurveSegment]] = []
    _collect_dxf_entities(doc.modelspace(), warnings, raw_chains)

    if not raw_chains:
        raise DXFImportError("No supported vector geometry found in DXF modelspace.")

    bbox_raw = _compute_chains_bbox(raw_chains)
    preview_factor = _UNIT_FACTORS[detected_unit] if detected_unit in _UNIT_FACTORS else 1.0
    bbox_mm_if_applied: BBox2D = (
        bbox_raw[0] * preview_factor,
        bbox_raw[1] * preview_factor,
        bbox_raw[2] * preview_factor,
        bbox_raw[3] * preview_factor,
    )

    if confirmed_unit is None:
        return DxfImportResult(
            parts=[],
            detected_unit=detected_unit,
            insunits_code=insunits,
            unit_confirmed=False,
            bbox_raw=bbox_raw,
            bbox_mm_if_applied=bbox_mm_if_applied,
            warnings=warnings,
            repair_log=repair_log,
        )

    scale = _UNIT_FACTORS[confirmed_unit]
    scaled_chains = [[_scale_segment(seg, scale) for seg in chain] for chain in raw_chains]
    deduped = _deduplicate_line_chains(scaled_chains, repair_log)
    closed_loops = stitch_chains_to_closed_loops(
        deduped, stitch_tol_mm=stitch_tol_mm, repair_log=repair_log
    )

    stem = Path(name).stem or "dxf_part"
    parts = group_closed_loops_to_parts(
        closed_loops,
        source_mode="dxf",
        id_prefix=stem,
        grain_angle_deg=grain_angle_deg,
        repair_log=repair_log,
        keep_inner_grouped=keep_inner_grouped,
    )
    if not parts:
        raise DXFImportError("DXF contained no closed positive-area parts after cleanup.")

    return DxfImportResult(
        parts=parts,
        detected_unit=detected_unit,
        insunits_code=insunits,
        unit_confirmed=True,
        bbox_raw=bbox_raw,
        bbox_mm_if_applied=(
            bbox_raw[0] * scale,
            bbox_raw[1] * scale,
            bbox_raw[2] * scale,
            bbox_raw[3] * scale,
        ),
        warnings=warnings,
        repair_log=repair_log,
    )


def confirm_dxf_units(
    file_path_or_bytes: str | Path | bytes,
    confirmed_unit: Literal["mm", "cm", "inch"],
    filename: str | None = None,
    stitch_tol_mm: float = 0.05,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
    keep_inner_grouped: bool = True,
) -> DxfImportResult:
    """Explicit unit-confirmation helper converting DXF geometry into canonical mm NormalizedParts."""
    return import_dxf(
        file_path_or_bytes=file_path_or_bytes,
        filename=filename,
        confirmed_unit=confirmed_unit,
        stitch_tol_mm=stitch_tol_mm,
        grain_angle_deg=grain_angle_deg,
        keep_inner_grouped=keep_inner_grouped,
    )
