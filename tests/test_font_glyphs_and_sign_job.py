"""TDD tests for fontTools glyph extraction, sign phrases, and non-zero cleanup."""

from pathlib import Path
import pytest

from backend.geometry.font_extractor import (
    MissingGlyphError,
    UnsupportedScriptError,
    clean_self_intersecting_contours,
    extract_char_parts,
    extract_sign_parts,
)


def test_hollow_and_disconnected_glyphs(windows_arial_bold: Path) -> None:
    o_parts = extract_char_parts(windows_arial_bold, "O", cap_height_mm=300.0)
    assert len(o_parts) == 1
    assert len(o_parts[0].holes_mm) == 1
    assert o_parts[0].nesting_polygon.chord_tol_mm == 0.05
    assert o_parts[0].validation_polygon.chord_tol_mm == 0.005

    i_parts = extract_char_parts(windows_arial_bold, "i", cap_height_mm=300.0)
    assert len(i_parts) == 2
    assert i_parts[0].char_group_id is not None
    assert i_parts[0].char_group_id == i_parts[1].char_group_id
    assert [p.piece_index for p in i_parts] == [0, 1]

    pct_parts = extract_char_parts(windows_arial_bold, "%", cap_height_mm=300.0)
    assert len(pct_parts) == 3
    assert len({p.char_group_id for p in pct_parts}) == 1
    hole_counts = sorted(len(p.holes_mm) for p in pct_parts)
    assert hole_counts == [0, 1, 1]


def test_uniform_cap_height_vs_stretch_override(windows_arial_bold: Path) -> None:
    a_parts = extract_char_parts(windows_arial_bold, "A", cap_height_mm=300.0)
    dot_parts = extract_char_parts(windows_arial_bold, ".", cap_height_mm=300.0)

    assert len(a_parts) == 1
    assert len(dot_parts) == 1
    assert a_parts[0].height_mm == pytest.approx(300.0, abs=0.5)
    # Period must stay proportionally tiny, NOT stretched to 300 mm
    assert dot_parts[0].height_mm < 80.0

    # Explicit W x H stretch override
    stretched = extract_char_parts(
        windows_arial_bold,
        "A",
        cap_height_mm=300.0,
        stretch_wh_mm=(450.0, 200.0),
    )
    assert len(stretched) == 1
    assert stretched[0].width_mm == pytest.approx(450.0, abs=0.5)
    assert stretched[0].height_mm == pytest.approx(200.0, abs=0.5)


def test_type_the_sign_get_the_job(windows_arial_bold: Path) -> None:
    parts = extract_sign_parts(windows_arial_bold, "SHREE RAM", cap_height_mm=300.0)
    # Unique non-space characters in "SHREE RAM": S(1), H(1), R(2), E(2), A(1), M(1)
    by_label = {p.label: p for p in parts}
    assert set(by_label.keys()) == {"S", "H", "R", "E", "A", "M"}
    assert by_label["S"].quantity == 1
    assert by_label["H"].quantity == 1
    assert by_label["R"].quantity == 2
    assert by_label["E"].quantity == 2
    assert by_label["A"].quantity == 1
    assert by_label["M"].quantity == 1
    assert all(p.sign_name == "SHREE RAM" for p in parts)


def test_self_intersecting_stroke_nonzero_cleanup() -> None:
    # Bowtie self-intersecting contour + overlapping same-winding stroke
    bowtie = [(0.0, 0.0), (100.0, 100.0), (100.0, 0.0), (0.0, 100.0)]
    overlap_bar = [(20.0, 10.0), (80.0, 10.0), (80.0, 90.0), (20.0, 90.0)]
    cleaned = clean_self_intersecting_contours([bowtie, overlap_bar], outer_sign=1.0)
    assert len(cleaned) >= 1
    for poly in cleaned:
        assert poly.is_valid
        assert poly.area > 0.0


def test_missing_glyph_and_indic_script_rejection(windows_arial_bold: Path) -> None:
    with pytest.raises(UnsupportedScriptError):
        extract_sign_parts(windows_arial_bold, "नमस्ते", cap_height_mm=300.0)

    with pytest.raises(UnsupportedScriptError):
        extract_sign_parts(windows_arial_bold, "નમસ્તે", cap_height_mm=300.0)

    # Unmapped private-use / obscure glyph
    with pytest.raises(MissingGlyphError):
        extract_char_parts(windows_arial_bold, "\ue001", cap_height_mm=300.0)
