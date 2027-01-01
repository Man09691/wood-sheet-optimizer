"""Shared pytest fixtures for WoodNest Phase 1 geometry & pre-flight tests."""

from pathlib import Path

import pytest


@pytest.fixture
def windows_arial_bold() -> Path:
    font_path = Path(r"C:\Windows\Fonts\arialbd.ttf")
    if not font_path.exists():
        pytest.skip(f"Windows system font not available: {font_path}")
    return font_path


@pytest.fixture
def benchmark_input_svg() -> Path:
    svg_path = Path(__file__).resolve().parent.parent / "scripts" / "benchmark" / "test_input_parts.svg"
    assert svg_path.exists(), f"Missing benchmark SVG fixture: {svg_path}"
    return svg_path
