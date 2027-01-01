"""TDD tests for ezdxf DXF importer, unit confirmation, arcs/inserts, and micro-gap stitching."""

from pathlib import Path
import ezdxf
import pytest

from backend.geometry.dxf_importer import (
    OpenContourError,
    UnsupportedCADFormatError,
    confirm_dxf_units,
    import_dxf,
)


def test_inch_unit_dxf_detection_and_confirmation(tmp_path: Path) -> None:
    dxf_path = tmp_path / "inch_rect.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 1  # Inches
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 5), (0, 5)], close=True)
    doc.saveas(dxf_path)

    # Without explicit confirmation, detected unit is reported but parts are gated
    pending = import_dxf(dxf_path, confirmed_unit=None)
    assert pending.detected_unit == "inch"
    assert pending.unit_confirmed is False
    assert pending.bbox_raw == pytest.approx((0.0, 0.0, 10.0, 5.0), abs=1e-6)
    assert pending.bbox_mm_if_applied == pytest.approx((0.0, 0.0, 254.0, 127.0), abs=1e-3)
    assert pending.parts == []

    # Confirmed as inch -> exact mm dimensions
    confirmed = confirm_dxf_units(dxf_path, confirmed_unit="inch")
    assert confirmed.unit_confirmed is True
    assert len(confirmed.parts) == 1
    assert confirmed.parts[0].width_mm == pytest.approx(254.0, abs=1e-3)
    assert confirmed.parts[0].height_mm == pytest.approx(127.0, abs=1e-3)


def test_unitless_dxf_requires_confirmation(tmp_path: Path) -> None:
    dxf_path = tmp_path / "unitless.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 0
    doc.modelspace().add_lwpolyline([(0, 0), (20, 0), (20, 10), (0, 10)], close=True)
    doc.saveas(dxf_path)

    pending = import_dxf(dxf_path, confirmed_unit=None)
    assert pending.detected_unit == "unknown"
    assert pending.unit_confirmed is False
    assert pending.bbox_raw == pytest.approx((0.0, 0.0, 20.0, 10.0), abs=1e-6)


def test_dxf_bulge_arc_circle_spline_and_mirrored_insert(tmp_path: Path) -> None:
    dxf_path = tmp_path / "complex_entities.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4  # mm

    # Block with D-shape (line + bulge arc) and mirrored INSERT
    blk = doc.blocks.new("MIRROR_D")
    blk.add_lwpolyline(
        [(0, 0, 0, 0, 0), (50, 0, 0, 0, 1.0), (50, 100, 0, 0, 0), (0, 100, 0, 0, 0)],
        format="xyseb",
        close=True,
    )
    msp = doc.modelspace()
    msp.add_blockref("MIRROR_D", (200, 0), dxfattribs={"xscale": -1.0, "yscale": 1.0})

    # Separate circle + spline closed part
    msp.add_circle((400, 100), radius=40.0)
    msp.add_spline(
        fit_points=[(500, 0), (600, 0), (600, 80), (500, 80), (500, 0)],
        degree=3,
    )
    doc.saveas(dxf_path)

    res = import_dxf(dxf_path, confirmed_unit="mm")
    assert res.unit_confirmed is True
    assert len(res.parts) == 3

    # Mirrored D-shape: semicircle of radius 50 on bulge side => width = 50 + 50 = 100 mm, height = 100 mm
    d_part = next(p for p in res.parts if abs(p.height_mm - 100.0) < 0.5)
    assert d_part.width_mm == pytest.approx(100.0, abs=0.2)
    assert d_part.validation_polygon.to_shapely().is_valid


def test_dxf_micro_gap_stitch_vs_large_open_gap(tmp_path: Path) -> None:
    # 0.04 mm gap -> stitched cleanly with repair_log
    small_gap_path = tmp_path / "stitch_ok.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_line((0.0, 0.0), (100.0, 0.0))
    msp.add_line((100.0, 0.0), (100.0, 50.0))
    msp.add_line((100.0, 50.0), (0.0, 50.0))
    msp.add_line((0.0, 50.0), (0.0, 0.04))  # 0.04 mm gap <= 0.05 mm
    doc.saveas(small_gap_path)

    res = import_dxf(small_gap_path, confirmed_unit="mm", stitch_tol_mm=0.05)
    assert len(res.parts) == 1
    assert any("stitch" in msg.lower() for msg in res.repair_log)

    # 0.5 mm open gap -> NOT stitched, raises OpenContourError
    large_gap_path = tmp_path / "open_gap.dxf"
    doc2 = ezdxf.new("R2010")
    doc2.header["$INSUNITS"] = 4
    msp2 = doc2.modelspace()
    msp2.add_line((0.0, 0.0), (100.0, 0.0))
    msp2.add_line((100.0, 0.0), (100.0, 50.0))
    msp2.add_line((100.0, 50.0), (0.0, 50.0))
    msp2.add_line((0.0, 50.0), (0.0, 0.5))  # 0.5 mm gap > 0.05 mm
    doc2.saveas(large_gap_path)

    with pytest.raises(OpenContourError):
        import_dxf(large_gap_path, confirmed_unit="mm", stitch_tol_mm=0.05)


def test_dxf_dedup_text_warning_and_cdr_dwg_rejection(tmp_path: Path) -> None:
    dxf_path = tmp_path / "dup_and_text.dxf"
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    # Closed rectangle + duplicate line + live MTEXT
    for seg in [((0, 0), (100, 0)), ((100, 0), (100, 50)), ((100, 50), (0, 50)), ((0, 50), (0, 0))]:
        msp.add_line(*seg)
    msp.add_line((0, 0), (100, 0))  # duplicate edge
    msp.add_mtext("CUT NOTE")
    doc.saveas(dxf_path)

    res = import_dxf(dxf_path, confirmed_unit="mm")
    assert len(res.parts) == 1
    assert any("duplicate" in msg.lower() for msg in res.repair_log)
    assert any("text" in w.lower() for w in res.warnings)

    for ext in (".cdr", ".dwg"):
        bad = tmp_path / f"sample{ext}"
        bad.write_bytes(b"binary")
        with pytest.raises(UnsupportedCADFormatError) as exc_info:
            import_dxf(bad)
        assert "DXF" in str(exc_info.value) or "SVG" in str(exc_info.value)
