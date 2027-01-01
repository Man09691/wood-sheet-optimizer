"""CAM-grade layered DXF exporter with strict cut order and Contract 5 disk round-trip verification."""

from __future__ import annotations

from collections import defaultdict
import math
from pathlib import Path
import re
from typing import Literal, Sequence
import zipfile

import ezdxf
import ezdxf.path
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.strtree import STRtree

from backend.engine.validator import transform_shapely_polygon
from backend.geometry.curves import (
    flatten_curve_loop,
    flatten_curve_segment,
    transform_curve_loops,
)
from backend.geometry.dxf_importer import stitch_chains_to_closed_loops
from backend.models.schemas import (
    CurveLoop,
    CurveSegment,
    NormalizedPart,
    Point2D,
    SheetResult,
    ValidationReport,
)

_CUT_LAYER_RE = re.compile(r"^D(\d+)_(INSIDE|OUTSIDE)$")


class ExportBlockedError(RuntimeError):
    """Raised when DXF export is hard-blocked by failed validation."""


class RoundTripVerificationError(RuntimeError):
    """Raised when disk re-read verification of an exported DXF fails."""


def _emit_loop_smooth(msp, loop: CurveLoop, layer: str) -> None:
    """Emit a CurveLoop preserving exact ARC and SPLINE primitives."""
    segs = loop.segments
    if all(s.kind == "line" for s in segs):
        pts = [s.start for s in segs if s.start is not None]
        if len(pts) >= 3:
            msp.add_lwpolyline(pts, format="xy", close=True, dxfattribs={"layer": layer})
        return

    for seg in segs:
        if seg.kind == "line":
            assert seg.start is not None and seg.end is not None
            msp.add_line(seg.start, seg.end, dxfattribs={"layer": layer})
        elif seg.kind == "quad_bezier":
            assert seg.start is not None and seg.ctrl1 is not None and seg.end is not None
            msp.add_open_spline(
                [seg.start, seg.ctrl1, seg.end],
                degree=2,
                knots=[0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
                dxfattribs={"layer": layer},
            )
        elif seg.kind == "cubic_bezier":
            assert (
                seg.start is not None
                and seg.ctrl1 is not None
                and seg.ctrl2 is not None
                and seg.end is not None
            )
            msp.add_open_spline(
                [seg.start, seg.ctrl1, seg.ctrl2, seg.end],
                degree=3,
                knots=[0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
                dxfattribs={"layer": layer},
            )
        elif seg.kind == "arc":
            assert (
                seg.center is not None
                and seg.radius is not None
                and seg.start_angle_deg is not None
                and seg.end_angle_deg is not None
            )
            ccw = True if seg.ccw is None else seg.ccw
            msp.add_arc(
                center=seg.center,
                radius=seg.radius,
                start_angle=seg.start_angle_deg,
                end_angle=seg.end_angle_deg,
                is_counter_clockwise=ccw,
                dxfattribs={"layer": layer},
            )


def _emit_loop_polyline_arc(msp, loop: CurveLoop, layer: str) -> None:
    """Emit a CurveLoop using only LWPOLYLINE and ARC (zero SPLINEs for CAM compatibility)."""
    segs = loop.segments
    if not any(s.kind == "arc" for s in segs):
        pts = flatten_curve_loop(loop, chord_tol_mm=0.005)
        if len(pts) >= 3:
            msp.add_lwpolyline(pts, format="xy", close=True, dxfattribs={"layer": layer})
        return

    # Emit contiguous non-arc runs as LWPOLYLINEs and arcs as ARC entities
    poly_pts: list[Point2D] = []

    def _flush_poly() -> None:
        if len(poly_pts) >= 2:
            msp.add_lwpolyline(poly_pts, format="xy", close=False, dxfattribs={"layer": layer})
        poly_pts.clear()

    for seg in segs:
        if seg.kind == "arc":
            _flush_poly()
            assert (
                seg.center is not None
                and seg.radius is not None
                and seg.start_angle_deg is not None
                and seg.end_angle_deg is not None
            )
            ccw = True if seg.ccw is None else seg.ccw
            msp.add_arc(
                center=seg.center,
                radius=seg.radius,
                start_angle=seg.start_angle_deg,
                end_angle=seg.end_angle_deg,
                is_counter_clockwise=ccw,
                dxfattribs={"layer": layer},
            )
        else:
            pts = flatten_curve_segment(seg, chord_tol_mm=0.005)
            for pt in pts:
                if not poly_pts or math.hypot(pt[0] - poly_pts[-1][0], pt[1] - poly_pts[-1][1]) > 1e-9:
                    poly_pts.append(pt)
    _flush_poly()


def _path_to_segments(dxf_path: ezdxf.path.Path) -> list[list[CurveSegment]]:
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
                segs.append(CurveSegment(kind="quad_bezier", start=cur, ctrl1=ctrl, end=end))
                cur = end
            elif cmd.type == ezdxf.path.Command.CURVE4_TO:
                end = (float(cmd.end.x), float(cmd.end.y))
                c1 = (float(cmd.ctrl1.x), float(cmd.ctrl1.y))
                c2 = (float(cmd.ctrl2.x), float(cmd.ctrl2.y))
                segs.append(
                    CurveSegment(kind="cubic_bezier", start=cur, ctrl1=c1, ctrl2=c2, end=end)
                )
                cur = end
        if segs:
            chains.append(segs)
    return chains


def verify_dxf_roundtrip(
    dxf_path: Path,
    sheet: SheetResult,
    parts: Sequence[NormalizedPart],
    clearance_mm: float,
    export_mode: Literal["smooth", "polyline_arc"],
    delete_on_failure: bool = True,
) -> None:
    """Contract 5: Re-read written DXF from disk via ezdxf and verify 1:1 geometry & clearance."""
    def _fail(msg: str) -> None:
        if delete_on_failure:
            dxf_path.unlink(missing_ok=True)
        raise RoundTripVerificationError(msg)

    try:
        doc = ezdxf.readfile(str(dxf_path))
    except Exception as exc:
        _fail(f"Failed to re-read exported DXF from disk: {exc}")
        return

    if int(doc.header.get("$INSUNITS", 0)) != 4:
        _fail(f"Exported DXF header $INSUNITS={doc.header.get('$INSUNITS')} != 4 (mm).")

    msp = doc.modelspace()
    if export_mode == "polyline_arc":
        if any(e.dxftype() == "SPLINE" for e in msp):
            _fail("Polyline/Arc compatibility DXF unexpectedly contains SPLINE entities.")

    # Group cutting entities by (depth, side)
    by_layer: dict[tuple[int, str], list[list[CurveSegment]]] = defaultdict(list)
    for ent in msp:
        lyr = ent.dxf.layer
        m = _CUT_LAYER_RE.match(lyr)
        if not m:
            continue
        depth = int(m.group(1))
        side = m.group(2)
        try:
            p = ezdxf.path.make_path(ent)
        except Exception as exc:
            _fail(f"Unsupported entity {ent.dxftype()} on cutting layer {lyr}: {exc}")
            return
        by_layer[(depth, side)].extend(_path_to_segments(p))

    part_by_id = {p.part_id: p for p in parts}
    expected_polys: list[ShapelyPolygon] = []
    expected_outside_count = len(sheet.placements)
    expected_inside_count = 0

    for pl in sheet.placements:
        part = part_by_id[pl.part_id]
        expected_inside_count += len(part.holes_mm)
        expected_polys.append(
            transform_shapely_polygon(
                part.validation_polygon.to_shapely(),
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
        )

    # Reconstruct closed loops per (depth, side)
    outside_polys: dict[int, list[ShapelyPolygon]] = defaultdict(list)
    inside_polys: dict[int, list[ShapelyPolygon]] = defaultdict(list)
    actual_outside_count = 0
    actual_inside_count = 0

    for (depth, side), chains in by_layer.items():
        try:
            closed = stitch_chains_to_closed_loops(chains, stitch_tol_mm=0.02)
        except Exception as exc:
            _fail(f"DXF round-trip failed on D{depth}_{side}: {exc}")
            return
        for segs in closed:
            pts = flatten_curve_loop(CurveLoop(is_hole=(side == "INSIDE"), segments=tuple(segs)), 0.005)
            if len(pts) < 3:
                continue
            poly = ShapelyPolygon(pts)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if poly.is_empty or poly.area <= 1e-4:
                continue
            if side == "OUTSIDE":
                actual_outside_count += 1
                outside_polys[depth].append(poly)
            else:
                actual_inside_count += 1
                inside_polys[depth].append(poly)

    if actual_outside_count != expected_outside_count or actual_inside_count != expected_inside_count:
        _fail(
            f"DXF contour count mismatch: expected {expected_outside_count} outside / {expected_inside_count} inside, "
            f"got {actual_outside_count} outside / {actual_inside_count} inside."
        )

    # Assemble complete part polygons (outer - matching same-depth inside holes)
    reconstructed_parts: list[ShapelyPolygon] = []
    for depth, out_list in outside_polys.items():
        holes_at_depth = inside_polys.get(depth, [])
        for op in out_list:
            matched_holes = [hp for hp in holes_at_depth if op.buffer(0.05).contains(hp.representative_point())]
            full_poly = op
            for hp in matched_holes:
                full_poly = full_poly.difference(hp)
            reconstructed_parts.append(full_poly)

    # Verify 1:1 fidelity against canonical 0.005 mm source polygons
    remaining_expected = list(expected_polys)
    for rpoly in reconstructed_parts:
        best_idx = -1
        best_dist = float("inf")
        for idx, epoly in enumerate(remaining_expected):
            hd = rpoly.hausdorff_distance(epoly)
            if hd < best_dist:
                best_dist = hd
                best_idx = idx
        if best_idx == -1 or best_dist > 0.25:
            _fail(f"DXF round-trip geometry deviation exceeded 0.25 mm (hausdorff={best_dist:.4f} mm).")
        epoly = remaining_expected.pop(best_idx)
        sym_area = rpoly.symmetric_difference(epoly).area
        if sym_area / max(1.0, epoly.area) > 0.01:
            _fail(f"DXF round-trip area mismatch (sym_diff={sym_area:.2f} mm^2 vs {epoly.area:.2f} mm^2).")

        # Boundary check on DXF entity coordinates
        minx, miny, maxx, maxy = rpoly.bounds
        overshoot = max(
            sheet.margin_mm - minx,
            sheet.margin_mm - miny,
            maxx - (sheet.width_mm - sheet.margin_mm),
            maxy - (sheet.height_mm - sheet.margin_mm),
            0.0,
        )
        if overshoot > 0.05:
            _fail(f"DXF round-trip boundary violation (overshoot={overshoot:.4f} mm).")

    # STRtree clearance & overlap verification on re-read DXF
    if len(reconstructed_parts) >= 2:
        tree = STRtree(reconstructed_parts)
        indices, distances = tree.query_nearest(
            reconstructed_parts, exclusive=True, all_matches=True, return_distance=True
        )
        for ia, ib, dist in zip(indices[0], indices[1], distances):
            if float(dist) + 0.05 < clearance_mm:
                _fail(
                    f"DXF round-trip clearance violation between part {ia} and {ib}: "
                    f"{float(dist):.4f} mm < {clearance_mm:.2f} mm."
                )
            if reconstructed_parts[int(ia)].intersection(reconstructed_parts[int(ib)]).area > 1e-4:
                _fail(f"DXF round-trip overlap detected between part {ia} and {ib}.")


def export_sheet_dxf(
    sheet: SheetResult,
    parts: Sequence[NormalizedPart],
    validation: ValidationReport,
    out_path: str | Path,
    export_mode: Literal["smooth", "polyline_arc"] = "polyline_arc",
    clearance_mm: float = 0.0,
) -> Path:
    """Export one validated sheet as a depth-ordered 1:1 DXF and run disk round-trip verification."""
    if not validation.dxf_export_allowed:
        raise ExportBlockedError(
            "DXF export is hard-blocked because independent 0.005 mm validation did not pass: "
            + "; ".join(validation.diagnostics or ["Validation failed."])
        )

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # millimetres

    max_depth = max((pl.containment_depth for pl in sheet.placements), default=0)
    # Register cutting layers deepest-first: D{n}_INSIDE -> D{n}_OUTSIDE -> ... -> D0_INSIDE -> D0_OUTSIDE
    for d in range(max_depth, -1, -1):
        doc.layers.add(f"D{d}_INSIDE", color=3)
        doc.layers.add(f"D{d}_OUTSIDE", color=7)
    doc.layers.add("REF_SHEET_BORDER", color=8)
    doc.layers.add("REF_PART_LABELS", color=5)
    doc.layers.add("REF_OFFCUT_LINE", color=2)

    msp = doc.modelspace()
    part_by_id = {p.part_id: p for p in parts}
    emitter = _emit_loop_smooth if export_mode == "smooth" else _emit_loop_polyline_arc

    # Emit cutting contours in strict cut order: D{n}_INSIDE -> D{n}_OUTSIDE -> ... -> D0_INSIDE -> D0_OUTSIDE
    placements_by_depth: dict[int, list] = defaultdict(list)
    for pl in sheet.placements:
        placements_by_depth[pl.containment_depth].append(pl)

    transformed_loops_cache: list[tuple[object, list[CurveLoop]]] = []
    for d in range(max_depth, -1, -1):
        d_placements = placements_by_depth.get(d, [])
        # First all INSIDE (holes) at depth d
        for pl in d_placements:
            part = part_by_id[pl.part_id]
            t_loops = transform_curve_loops(
                part.source_curves,
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            transformed_loops_cache.append((pl, t_loops))
            for loop in t_loops:
                if loop.is_hole:
                    emitter(msp, loop, f"D{d}_INSIDE")
        # Then all OUTSIDE (perimeters) at depth d
        for pl in d_placements:
            part = part_by_id[pl.part_id]
            t_loops = transform_curve_loops(
                part.source_curves,
                x_mm=pl.x_mm,
                y_mm=pl.y_mm,
                angle_deg=float(pl.angle_deg),
                mirror=pl.mirror,
            )
            for loop in t_loops:
                if not loop.is_hole:
                    emitter(msp, loop, f"D{d}_OUTSIDE")

    # Reference layers (strictly non-cutting)
    msp.add_lwpolyline(
        [
            (0.0, 0.0),
            (sheet.width_mm, 0.0),
            (sheet.width_mm, sheet.height_mm),
            (0.0, sheet.height_mm),
        ],
        format="xy",
        close=True,
        dxfattribs={"layer": "REF_SHEET_BORDER"},
    )
    m = sheet.margin_mm
    msp.add_lwpolyline(
        [
            (m, m),
            (sheet.width_mm - m, m),
            (sheet.width_mm - m, sheet.height_mm - m),
            (m, sheet.height_mm - m),
        ],
        format="xy",
        close=True,
        dxfattribs={"layer": "REF_SHEET_BORDER"},
    )

    if sheet.largest_offcut_w_mm > 1.0 and sheet.largest_offcut_h_mm > 1.0:
        ox1 = sheet.width_mm - m
        ox0 = max(m, ox1 - sheet.largest_offcut_w_mm)
        oy0 = m
        oy1 = min(sheet.height_mm - m, oy0 + sheet.largest_offcut_h_mm)
        msp.add_lwpolyline(
            [(ox0, oy0), (ox1, oy0), (ox1, oy1), (ox0, oy1)],
            format="xy",
            close=True,
            dxfattribs={"layer": "REF_OFFCUT_LINE"},
        )

    for pl in sheet.placements:
        part = part_by_id[pl.part_id]
        placed_poly = transform_shapely_polygon(
            part.validation_polygon.to_shapely(),
            x_mm=pl.x_mm,
            y_mm=pl.y_mm,
            angle_deg=float(pl.angle_deg),
            mirror=pl.mirror,
        )
        rp = placed_poly.representative_point()
        txt = f"{pl.instance_id}" + (f" [{pl.sign_name}]" if pl.sign_name else "")
        msp.add_text(
            txt,
            height=max(4.0, min(14.0, min(part.width_mm, part.height_mm) * 0.15)),
            dxfattribs={"layer": "REF_PART_LABELS", "insert": (rp.x, rp.y)},
        )

    doc.saveas(str(out_file))

    effective_clearance = clearance_mm
    if effective_clearance <= 0.0 and validation.min_euclidean_distance_mm is not None:
        effective_clearance = 0.0
    verify_dxf_roundtrip(
        dxf_path=out_file,
        sheet=sheet,
        parts=parts,
        clearance_mm=effective_clearance,
        export_mode=export_mode,
        delete_on_failure=True,
    )
    return out_file


def export_job_dxf_bundle(
    sheets: Sequence[SheetResult],
    parts: Sequence[NormalizedPart],
    validation: ValidationReport,
    out_dir: str | Path,
    job_name: str,
    export_mode: Literal["smooth", "polyline_arc"] = "polyline_arc",
    clearance_mm: float = 0.0,
) -> tuple[Path, str]:
    """Export 1 sheet as .dxf or multiple sheets bundled into a .zip (each round-trip verified)."""
    if not validation.dxf_export_allowed:
        raise ExportBlockedError(
            "DXF export is hard-blocked because validation failed: "
            + "; ".join(validation.diagnostics or ["Validation failed."])
        )
    if not sheets:
        raise ExportBlockedError("No non-empty sheets available to export.")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", job_name).strip("_") or "woodnest_job"

    if len(sheets) == 1:
        single_path = target_dir / f"{safe_name}_sheet1_{export_mode}.dxf"
        export_sheet_dxf(
            sheet=sheets[0],
            parts=parts,
            validation=validation,
            out_path=single_path,
            export_mode=export_mode,
            clearance_mm=clearance_mm,
        )
        return single_path, "application/dxf"

    sheet_paths: list[Path] = []
    for s in sheets:
        sp = target_dir / f"{safe_name}_sheet{s.sheet_index + 1}_{export_mode}.dxf"
        export_sheet_dxf(
            sheet=s,
            parts=parts,
            validation=validation,
            out_path=sp,
            export_mode=export_mode,
            clearance_mm=clearance_mm,
        )
        sheet_paths.append(sp)

    zip_path = target_dir / f"{safe_name}_{export_mode}_dxf_bundle.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for sp in sheet_paths:
            zf.write(sp, arcname=sp.name)
    return zip_path, "application/zip"
