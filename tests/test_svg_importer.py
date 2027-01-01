"""TDD tests for svgelements SVG importer, group transforms, background rect filter, and holes."""

from pathlib import Path
import pytest

from backend.geometry.svg_importer import import_svg


def test_svg_nested_group_transforms_and_background_rect_filter(tmp_path: Path) -> None:
    svg_path = tmp_path / "grouped.svg"
    svg_path.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="1000mm" height="500mm" viewBox="0 0 1000 500">
  <rect x="0" y="0" width="1000" height="500" fill="#ffffff"/>
  <g transform="translate(100, 50) scale(2)">
    <rect x="0" y="0" width="50" height="25"/>
    <rect x="100" y="0" width="40" height="30"/>
  </g>
</svg>""",
        encoding="utf-8",
    )

    filtered = import_svg(svg_path, confirmed_unit="mm", filter_background_rect=True)
    assert len(filtered.parts) == 2
    widths = sorted(round(p.width_mm, 2) for p in filtered.parts)
    heights = sorted(round(p.height_mm, 2) for p in filtered.parts)
    assert widths == [80.0, 100.0]
    assert heights == [50.0, 60.0]
    assert any("background" in msg.lower() for msg in filtered.repair_log)

    # With filter disabled, the 1000x500 background rect stays and inverts the 2 inner shapes into holes
    unfiltered = import_svg(svg_path, confirmed_unit="mm", filter_background_rect=False)
    assert len(unfiltered.parts) == 1
    assert unfiltered.parts[0].width_mm == pytest.approx(1000.0, abs=0.05)
    assert len(unfiltered.parts[0].holes_mm) == 2


def test_svg_benchmark_input_parts_background_filtered_and_holes(benchmark_input_svg: Path) -> None:
    res = import_svg(benchmark_input_svg, confirmed_unit="mm", filter_background_rect=True)
    # 12*6 + 5 = 77 parts (full-canvas rect removed, letters not inverted into holes)
    assert len(res.parts) == 77
    assert any("background" in msg.lower() for msg in res.repair_log)

    # Verify hollow letters (A=12, B=12, O=12) have holes and dual flattening
    parts_with_1_hole = [p for p in res.parts if len(p.holes_mm) == 1]
    parts_with_2_holes = [p for p in res.parts if len(p.holes_mm) == 2]
    assert len(parts_with_1_hole) == 24  # 12 A + 12 O
    assert len(parts_with_2_holes) == 12  # 12 B
    sample_o = parts_with_1_hole[0]
    assert sample_o.nesting_polygon.chord_tol_mm == 0.05
    assert sample_o.validation_polygon.chord_tol_mm == 0.005
