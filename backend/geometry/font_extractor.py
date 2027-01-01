"""Font glyph extraction, sign-phrase parsing, and non-zero stroke cleanup via fontTools."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Literal, Sequence

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
import shapely
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry.polygon import orient

from backend.geometry.curves import (
    build_normalized_part,
    extract_polygons,
    flatten_curve_loop,
    signed_area,
)
from backend.models.schemas import CurveLoop, CurveSegment, NormalizedPart, Point2D


class FontNotFoundError(FileNotFoundError):
    """Raised when a requested font file cannot be located."""


class MissingGlyphError(ValueError):
    """Raised when a character has no glyph mapping or outline in the selected font."""


class UnsupportedScriptError(ValueError):
    """Raised when input contains complex Indic/RTL scripts deferred from v1.0."""


_INDIC_OR_COMPLEX_RANGES: tuple[tuple[int, int], ...] = (
    (0x0590, 0x05FF),  # Hebrew
    (0x0600, 0x06FF),  # Arabic
    (0x0900, 0x097F),  # Devanagari
    (0x0980, 0x09FF),  # Bengali
    (0x0A00, 0x0A7F),  # Gurmukhi
    (0x0A80, 0x0AFF),  # Gujarati
    (0x0B00, 0x0B7F),  # Oriya
    (0x0B80, 0x0BFF),  # Tamil
    (0x0C00, 0x0C7F),  # Telugu
    (0x0C80, 0x0CFF),  # Kannada
    (0x0D00, 0x0D7F),  # Malayalam
    (0x0E00, 0x0E7F),  # Thai
    (0x1CD0, 0x1CFF),  # Vedic Extensions
    (0xA8E0, 0xA8FF),  # Devanagari Extended
)

_FONT_CACHE: dict[Path, TTFont] = {}
_GLYPH_CACHE: dict[tuple[str, str, float, tuple[float, float] | None], list[NormalizedPart]] = {}


def _is_complex_script_char(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _INDIC_OR_COMPLEX_RANGES)


def validate_supported_text(text: str) -> None:
    """Reject Indic/complex script characters cleanly in MVP v1.0."""
    for ch in text:
        if _is_complex_script_char(ch):
            raise UnsupportedScriptError(
                f"Character {ch!r} (U+{ord(ch):04X}) requires complex script shaping "
                "(Devanagari/Gujarati/Indic/RTL), which is unsupported in WoodNest v1.0. "
                "Please convert text to outlines in CorelDRAW/Illustrator and import as DXF or SVG."
            )


def list_available_fonts() -> list[dict[str, str]]:
    """List local open-licensed repo fonts and installed Windows fonts (never bundles copyrighted fonts)."""
    repo_fonts = Path(__file__).resolve().parent.parent.parent / "fonts"
    win_fonts = Path(r"C:\Windows\Fonts")
    found: list[dict[str, str]] = []
    for root in (repo_fonts, win_fonts):
        if not root.exists():
            continue
        for ext in ("*.ttf", "*.otf"):
            for p in sorted(root.glob(ext)):
                found.append({"name": p.stem, "path": str(p)})
    return found


def _load_font(font_path: str | Path) -> TTFont:
    p = Path(font_path).resolve()
    if not p.exists():
        raise FontNotFoundError(f"Font file not found: {p}")
    if p not in _FONT_CACHE:
        _FONT_CACHE[p] = TTFont(str(p))
    return _FONT_CACHE[p]


class _CurveRecordingPen(BasePen):
    """Records fontTools glyph contours directly into canonical CurveSegments."""

    def __init__(self, glyph_set, scale_x: float, scale_y: float) -> None:
        super().__init__(glyph_set)
        self.sx = scale_x
        self.sy = scale_y
        self.contours: list[list[CurveSegment]] = []
        self._segs: list[CurveSegment] = []
        self._start_pt: Point2D | None = None
        self._cur_pt: Point2D | None = None

    def _pt(self, pt: tuple[float, float]) -> Point2D:
        return (float(pt[0]) * self.sx, float(pt[1]) * self.sy)

    def _moveTo(self, pt: tuple[float, float]) -> None:
        if self._segs:
            self._closePath()
        p = self._pt(pt)
        self._start_pt = p
        self._cur_pt = p
        self._segs = []

    def _lineTo(self, pt: tuple[float, float]) -> None:
        assert self._cur_pt is not None
        p = self._pt(pt)
        if abs(p[0] - self._cur_pt[0]) > 1e-9 or abs(p[1] - self._cur_pt[1]) > 1e-9:
            self._segs.append(CurveSegment(kind="line", start=self._cur_pt, end=p))
            self._cur_pt = p

    def _qCurveToOne(self, pt1: tuple[float, float], pt2: tuple[float, float]) -> None:
        assert self._cur_pt is not None
        c = self._pt(pt1)
        p = self._pt(pt2)
        self._segs.append(CurveSegment(kind="quad_bezier", start=self._cur_pt, ctrl1=c, end=p))
        self._cur_pt = p

    def _curveToOne(
        self, pt1: tuple[float, float], pt2: tuple[float, float], pt3: tuple[float, float]
    ) -> None:
        assert self._cur_pt is not None
        c1 = self._pt(pt1)
        c2 = self._pt(pt2)
        p = self._pt(pt3)
        self._segs.append(
            CurveSegment(kind="cubic_bezier", start=self._cur_pt, ctrl1=c1, ctrl2=c2, end=p)
        )
        self._cur_pt = p

    def _closePath(self) -> None:
        if self._start_pt is not None and self._cur_pt is not None:
            if (
                abs(self._cur_pt[0] - self._start_pt[0]) > 1e-9
                or abs(self._cur_pt[1] - self._start_pt[1]) > 1e-9
            ):
                self._segs.append(
                    CurveSegment(kind="line", start=self._cur_pt, end=self._start_pt)
                )
        if self._segs:
            self.contours.append(self._segs)
        self._segs = []
        self._start_pt = None
        self._cur_pt = None

    def _endPath(self) -> None:
        self._closePath()


def _ring_to_line_loop(coords: Sequence[Point2D], is_hole: bool) -> CurveLoop:
    pts = [(float(x), float(y)) for x, y in coords[:-1]]
    segs = tuple(
        CurveSegment(kind="line", start=pts[i], end=pts[(i + 1) % len(pts)])
        for i in range(len(pts))
    )
    return CurveLoop(is_hole=is_hole, segments=segs)


def clean_self_intersecting_contours(
    contours: Sequence[Sequence[Point2D]], outer_sign: float | None = None
) -> list[ShapelyPolygon]:
    """Clean self-intersecting and overlapping contours via non-zero shapely.unary_union."""
    if not contours:
        return []
    areas = [signed_area(c) for c in contours]
    if outer_sign is None:
        max_idx = max(range(len(areas)), key=lambda i: abs(areas[i]))
        outer_sign = -1.0 if areas[max_idx] < 0 else 1.0

    outer_polys: list[ShapelyPolygon] = []
    hole_polys: list[ShapelyPolygon] = []
    for contour, area in zip(contours, areas):
        if len(contour) < 3:
            continue
        poly = ShapelyPolygon(contour)
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        cleaned = extract_polygons(poly)
        if (area * outer_sign) >= 0:
            outer_polys.extend(cleaned)
        else:
            hole_polys.extend(cleaned)

    if not outer_polys:
        return []

    outer_union = shapely.unary_union(outer_polys)
    hole_union = shapely.unary_union(hole_polys) if hole_polys else ShapelyPolygon()
    merged = outer_union.difference(hole_union) if not hole_union.is_empty else outer_union
    merged = shapely.unary_union(merged)
    return [orient(p, sign=1.0) for p in extract_polygons(merged)]


def _get_cap_height_units(font: TTFont) -> float:
    os2 = font.get("OS/2")
    if os2 is not None and getattr(os2, "sCapHeight", 0) > 0:
        return float(os2.sCapHeight)
    return float(font["head"].unitsPerEm)


def extract_char_parts(
    font_path: str | Path,
    char: str,
    cap_height_mm: float = 300.0,
    quantity: int = 1,
    stretch_wh_mm: tuple[float, float] | None = None,
    sign_name: str | None = None,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
) -> list[NormalizedPart]:
    """Extract normalized physical part(s) for a single character (splits i, j, %, :, =, ?)."""
    if len(char) != 1:
        raise ValueError(f"Expected a single character, got {char!r}")
    validate_supported_text(char)

    resolved = Path(font_path).resolve()
    cache_key = (str(resolved), char, round(cap_height_mm, 6), stretch_wh_mm)

    if cache_key not in _GLYPH_CACHE:
        font = _load_font(resolved)
        cmap = font.getBestCmap() or {}
        if ord(char) not in cmap:
            raise MissingGlyphError(
                f"Character {char!r} (U+{ord(char):04X}) is missing from font {resolved.name}."
            )
        glyph_name = cmap[ord(char)]
        glyph_set = font.getGlyphSet()

        if stretch_wh_mm is not None:
            raw_pen = _CurveRecordingPen(glyph_set, scale_x=1.0, scale_y=1.0)
            glyph_set[glyph_name].draw(raw_pen)
            if not raw_pen.contours:
                raise MissingGlyphError(f"Glyph {char!r} has no drawable contours.")
            raw_rings = [
                flatten_curve_loop(CurveLoop(is_hole=False, segments=tuple(segs)), 0.5)
                for segs in raw_pen.contours
            ]
            all_pts = [pt for ring in raw_rings for pt in ring]
            minx = min(p[0] for p in all_pts)
            maxx = max(p[0] for p in all_pts)
            miny = min(p[1] for p in all_pts)
            maxy = max(p[1] for p in all_pts)
            raw_w = maxx - minx
            raw_h = maxy - miny
            if raw_w <= 1e-6 or raw_h <= 1e-6:
                raise MissingGlyphError(f"Glyph {char!r} has zero bounding box.")
            sx = stretch_wh_mm[0] / raw_w
            sy = stretch_wh_mm[1] / raw_h
        else:
            cap_units = _get_cap_height_units(font)
            sx = sy = cap_height_mm / cap_units

        pen = _CurveRecordingPen(glyph_set, scale_x=sx, scale_y=sy)
        glyph_set[glyph_name].draw(pen)
        if not pen.contours:
            raise MissingGlyphError(f"Glyph {char!r} has no drawable contours.")

        raw_loops = [CurveLoop(is_hole=False, segments=tuple(segs)) for segs in pen.contours]
        flattened_rings = [flatten_curve_loop(loop, chord_tol_mm=0.05) for loop in raw_loops]
        areas = [signed_area(r) for r in flattened_rings]
        if not areas or max(abs(a) for a in areas) <= 1e-6:
            raise MissingGlyphError(f"Glyph {char!r} produced zero area.")

        outer_sign = -1.0 if areas[max(range(len(areas)), key=lambda i: abs(areas[i]))] < 0 else 1.0
        pieces = clean_self_intersecting_contours(flattened_rings, outer_sign=outer_sign)
        if not pieces:
            raise MissingGlyphError(f"Glyph {char!r} produced no valid polygons after cleanup.")

        # Order disconnected pieces deterministically (bottom-to-top, left-to-right).
        pieces.sort(key=lambda p: (round(p.bounds[1], 3), round(p.bounds[0], 3)))

        # Map original non-self-intersecting CurveLoops onto cleaned pieces to preserve exact curves.
        poly_by_ring: list[tuple[CurveLoop, ShapelyPolygon, bool]] = []
        for loop, ring, area in zip(raw_loops, flattened_rings, areas):
            rp = ShapelyPolygon(ring)
            is_hole_ring = (area * outer_sign) < 0
            poly_by_ring.append((CurveLoop(is_hole=is_hole_ring, segments=loop.segments), rp, rp.is_valid))

        group_id = f"grp_{ord(char):04x}_{int(round(cap_height_mm))}"
        cached_parts: list[NormalizedPart] = []

        for idx, piece in enumerate(pieces):
            matched_loops: list[CurveLoop] = []
            # Match original valid outer contour(s) & hole contours belonging to this piece
            piece_filled = ShapelyPolygon(piece.exterior)
            outer_matched = False
            for cloop, rp, valid in poly_by_ring:
                if not valid or cloop.is_hole:
                    continue
                if rp.area > 0 and abs(rp.area - piece_filled.area) / max(1.0, piece_filled.area) < 0.02:
                    if piece_filled.buffer(0.2).contains(rp.representative_point()):
                        matched_loops.append(cloop)
                        outer_matched = True
                        break
            if not outer_matched:
                matched_loops.append(_ring_to_line_loop(piece.exterior.coords, is_hole=False))

            for hole_ring in piece.interiors:
                hole_poly = ShapelyPolygon(hole_ring)
                hole_matched = False
                for cloop, rp, valid in poly_by_ring:
                    if not valid or not cloop.is_hole:
                        continue
                    if rp.area > 0 and abs(rp.area - hole_poly.area) / max(1.0, hole_poly.area) < 0.02:
                        if hole_poly.buffer(0.2).contains(rp.representative_point()):
                            matched_loops.append(cloop)
                            hole_matched = True
                            break
                if not hole_matched:
                    matched_loops.append(_ring_to_line_loop(hole_ring.coords, is_hole=True))

            part = build_normalized_part(
                part_id=f"glyph_{ord(char):04x}_{int(round(cap_height_mm))}_p{idx}",
                label=char,
                source_mode="font_text",
                source_curves=matched_loops,
                quantity=1,
                char_group_id=group_id,
                sign_name=None,
                piece_index=idx,
                grain_angle_deg=0,
            )
            cached_parts.append(part)

        _GLYPH_CACHE[cache_key] = cached_parts

    # Return fresh copies with requested quantity, sign_name, and grain_angle_deg
    return [
        p.model_copy(
            update={
                "quantity": quantity,
                "sign_name": sign_name,
                "grain_angle_deg": grain_angle_deg,
            }
        )
        for p in _GLYPH_CACHE[cache_key]
    ]


def extract_sign_parts(
    font_path: str | Path,
    sign_text: str,
    cap_height_mm: float = 300.0,
    stretch_wh_mm: tuple[float, float] | None = None,
    grain_angle_deg: Literal[0, 90, 180, 270] = 0,
) -> list[NormalizedPart]:
    """'Type the Sign, Get the Job': parse phrase, skip spaces, count unique chars, tag sign_name."""
    validate_supported_text(sign_text)
    chars = [ch for ch in sign_text if not ch.isspace()]
    if not chars:
        raise ValueError("Sign text contains no printable characters.")

    counts = Counter(chars)
    seen: set[str] = set()
    parts: list[NormalizedPart] = []
    for ch in chars:
        if ch in seen:
            continue
        seen.add(ch)
        parts.extend(
            extract_char_parts(
                font_path=font_path,
                char=ch,
                cap_height_mm=cap_height_mm,
                quantity=counts[ch],
                stretch_wh_mm=stretch_wh_mm,
                sign_name=sign_text,
                grain_angle_deg=grain_angle_deg,
            )
        )
    return parts
