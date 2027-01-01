"""SVG vector importer via svgelements with group transform resolution and background <rect> filtering."""

from __future__ import annotations

import io
import math
import re
from pathlib import Path
from typing import Literal
import xml.etree.ElementTree as ET

from pydantic import BaseModel, Field
import svgelements

from backend.geometry.dxf_importer import (
    UnsupportedCADFormatError,
    group_closed_loops_to_parts,
    stitch_chains_to_closed_loops,
)
from backend.models.schemas import BBox2D, CurveSegment, NormalizedPart, Point2D


class SVGImportError(ValueError):
    """Raised when an SVG file cannot be parsed or produces no closed parts."""


class SvgImportResult(BaseModel):
    """Result of SVG vector ingestion."""

    parts: list[NormalizedPart] = Field(default_factory=list)
    detected_unit: Literal["mm", "cm", "inch", "px", "unknown"]
    unit_confirmed: bool
    bbox_mm: BBox2D
    warnings: list[str] = Field(default_factory=list)
    repair_log: list[str] = Field(default_factory=list)


_UNIT_RE = re.compile(r"^\s*[-+]?(?:\d+\.?\d*|\.\d+)\s*([a-zA-Z%]*)\s*$")
_UNIT_FACTORS: dict[Literal["mm", "cm", "inch", "px"], float] = {
    "mm": 1.0,
    "cm": 10.0,
    "inch": 25.4,
    "px": 25.4 / 96.0,
}


def _detect_svg_unit(svg_text: str) -> Literal["mm", "cm", "inch", "px", "unknown"]:
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return "unknown"
    for attr in ("width", "height"):
        val = root.attrib.get(attr)
        if not val:
            continue
        m = _UNIT_RE.match(val)
        if m:
            u = m.group(1).lower()
            if u == "mm":
                return "mm"
            if u == "cm":
                return "cm"
            if u == "in":
                return "inch"
            if u == "px":
                return "px"
    return "unknown"


def _is_full_canvas_bg_rect(el: svgelements.SVGElement, svg: svgelements.SVG) -> bool:
    if not isinstance(el, svgelements.Rect):
        return False
    bbox = svgelements.Path(el).bbox()
    if bbox is None:
        return False
    rx0, ry0, rx1, ry1 = bbox
    rw = rx1 - rx0
    rh = ry1 - ry0
    cw = float(svg.width or 0.0)
    ch = float(svg.height or 0.0)
    if cw <= 0.0 or ch <= 0.0:
        if svg.viewbox is not None:
            cw = float(svg.viewbox.width or 0.0)
            ch = float(svg.viewbox.height or 0.0)
    if cw <= 0.0 or ch <= 0.0:
        return False
    tol = max(1.0, 0.015 * max(cw, ch))
    return (
        abs(rx0) <= tol
        and abs(ry0) <= tol
        and abs(rw - cw) <= tol
        and abs(rh - ch) <= tol
    )


def _svg_path_to_chains(
    path: svgelements.Path, scale: float, flip_ref_y: float
) -> list[list[CurveSegment]]:
    def _pt(p) -> Point2D:
        return (float(p.x) * scale, flip_ref_y - float(p.y) * scale)

    chains: list[list[CurveSegment]] = []
    cur_segs: list[CurveSegment] = []
    cur_pt: Point2D | None = None
    sub_start: Point2D | None = None

    for seg in path:
        if isinstance(seg, svgelements.Move):
            if cur_segs:
                chains.append(cur_segs)
                cur_segs = []
            cur_pt = _pt(seg.end)
            sub_start = cur_pt
        elif isinstance(seg, svgelements.Line):
            p0 = _pt(seg.start)
            p1 = _pt(seg.end)
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 1e-9:
                cur_segs.append(CurveSegment(kind="line", start=p0, end=p1))
                cur_pt = p1
        elif isinstance(seg, svgelements.QuadraticBezier):
            p0 = _pt(seg.start)
            c1 = _pt(seg.control)
            p1 = _pt(seg.end)
            cur_segs.append(CurveSegment(kind="quad_bezier", start=p0, ctrl1=c1, end=p1))
            cur_pt = p1
        elif isinstance(seg, svgelements.CubicBezier):
            p0 = _pt(seg.start)
            c1 = _pt(seg.control1)
            c2 = _pt(seg.control2)
            p1 = _pt(seg.end)
            cur_segs.append(
                CurveSegment(kind="cubic_bezier", start=p0, ctrl1=c1, ctrl2=c2, end=p1)
            )
            cur_pt = p1
        elif isinstance(seg, svgelements.Arc):
            # Convert SVG elliptical arc to exact cubic Bezier segments via svgelements
            for cubic in seg.as_cubic_curves():
                p0 = _pt(cubic.start)
                c1 = _pt(cubic.control1)
                c2 = _pt(cubic.control2)
                p1 = _pt(cubic.end)
                cur_segs.append(
                    CurveSegment(kind="cubic_bezier", start=p0, ctrl1=c1, ctrl2=c2, end=p1)
                )
                cur_pt = p1
        elif isinstance(seg, svgelements.Close):
            if cur_pt is not None and sub_start is not None:
                if math.hypot(sub_start[0] - cur_pt[0], sub_start[1] - cur_pt[1]) > 1e-9:
                    cur_segs.append(CurveSegment(kind="line", start=cur_pt, end=sub_start))
            if cur_segs:
                chains.append(cur_segs)
                cur_segs = []
            cur_pt = sub_start

    if cur_segs:
        chains.append(cur_segs)
    return chains


def import_svg(
    file_path_or_text: str | Path | bytes,
    filename: str | None = None,
    confirmed_unit: Literal["mm", "cm", "inch", "px"] | None = "mm",
    filter_background_rect: bool = True,
    stitch_tol_mm: float = 0.05,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
    keep_inner_grouped: bool = True,
) -> SvgImportResult:
    """Import SVG using svgelements (preserving <g> transforms), filter canvas bg rects, and stitch <= 0.05 mm."""
    if isinstance(file_path_or_text, Path) or (
        isinstance(file_path_or_text, str) and "<svg" not in file_path_or_text.lower()
    ):
        p = Path(file_path_or_text)
        ext = p.suffix.lower()
        if ext in (".cdr", ".dwg"):
            raise UnsupportedCADFormatError(
                f"Unsupported CAD format {ext!r}. Please export as DXF or SVG."
            )
        svg_text = p.read_text(encoding="utf-8", errors="replace")
        name = filename or p.stem
    elif isinstance(file_path_or_text, bytes):
        svg_text = file_path_or_text.decode("utf-8", errors="replace")
        name = filename or "svg_part"
    else:
        svg_text = file_path_or_text
        name = filename or "svg_part"

    detected_unit = _detect_svg_unit(svg_text)
    svg = svgelements.SVG.parse(io.StringIO(svg_text), reify=True, ppi=25.4)

    # Physical unit attributes (mm, cm, in) were already converted to ~mm by ppi=25.4.
    if detected_unit in ("mm", "cm", "inch"):
        scale = 1.0
    elif confirmed_unit is not None:
        scale = _UNIT_FACTORS[confirmed_unit]
    else:
        scale = 1.0

    warnings: list[str] = []
    repair_log: list[str] = []

    raw_shapes: list[tuple[str | None, svgelements.Path]] = []
    bg_filtered_count = 0
    for el in svg.elements():
        if isinstance(el, svgelements.Text):
            msg = "Live SVG <text> element detected; convert text to outlines/paths before cutting."
            if msg not in warnings:
                warnings.append(msg)
            continue
        if not isinstance(el, svgelements.Shape):
            continue
        if filter_background_rect and _is_full_canvas_bg_rect(el, svg):
            bg_filtered_count += 1
            continue
        path = svgelements.Path(el)
        if len(path) > 0:
            raw_shapes.append((getattr(el, "id", None), path))

    if bg_filtered_count > 0:
        repair_log.append(
            f"Filtered {bg_filtered_count} full-canvas background <rect> element(s)."
        )

    if not raw_shapes:
        raise SVGImportError("No vector shape geometry found in SVG.")

    # Compute overall max_y in scaled coordinates to flip SVG Y-down -> canonical Y-up
    bboxes = [p.bbox() for _, p in raw_shapes if p.bbox() is not None]
    if not bboxes:
        raise SVGImportError("SVG shapes produced empty bounding boxes.")
    min_x = min(b[0] for b in bboxes) * scale
    min_y = min(b[1] for b in bboxes) * scale
    max_x = max(b[2] for b in bboxes) * scale
    max_y = max(b[3] for b in bboxes) * scale
    flip_ref_y = max_y

    # Process each SVG shape element (preserving element id labels and compound path holes)
    parts: list[NormalizedPart] = []
    all_loops: list[list[CurveSegment]] = []
    loop_labels: list[str] = []

    for idx, (el_id, path) in enumerate(raw_shapes):
        chains = _svg_path_to_chains(path, scale=scale, flip_ref_y=flip_ref_y)
        if not chains:
            continue
        closed_loops = stitch_chains_to_closed_loops(
            chains, stitch_tol_mm=stitch_tol_mm, repair_log=repair_log
        )
        base_label = el_id or f"{Path(name).stem}_{idx + 1:02d}"
        for loop_segs in closed_loops:
            all_loops.append(loop_segs)
            loop_labels.append(base_label)

    parts = group_closed_loops_to_parts(
        all_loops,
        source_mode="svg",
        id_prefix=Path(name).stem or "svg_part",
        grain_angle_deg=grain_angle_deg,
        repair_log=repair_log,
        labels=loop_labels,
        keep_inner_grouped=keep_inner_grouped,
    )
    if not parts:
        raise SVGImportError("SVG contained no closed positive-area parts.")

    return SvgImportResult(
        parts=parts,
        detected_unit=detected_unit,
        unit_confirmed=confirmed_unit is not None or detected_unit in ("mm", "cm", "inch"),
        bbox_mm=(0.0, 0.0, max_x - min_x, max_y - min_y),
        warnings=warnings,
        repair_log=repair_log,
    )
