"""Phase 3 TDD tests for CAM-grade layered DXF export and Contract 5 disk round-trip verification."""

from __future__ import annotations

from pathlib import Path
import ezdxf
import pytest

from backend.engine.orchestrator import run_nesting_job
from backend.export.cam_recipe import export_calibration_test_cut_dxf
from backend.export.dxf_exporter import (
    ExportBlockedError,
    RoundTripVerificationError,
    export_sheet_dxf,
    verify_dxf_roundtrip,
)
from backend.geometry.font_extractor import extract_char_parts
from backend.models.schemas import (
    MachineSettings,
    MaterialSettings,
    NestJobRequest,
    StockSheet,
)


def _solve_o_and_i(font_path: Path):
    o_parts = extract_char_parts(font_path, "O", cap_height_mm=300.0, quantity=1, sign_name="EXIT")
    i_parts = extract_char_parts(font_path, "I", cap_height_mm=80.0, quantity=1, sign_name="EXIT")
    parts = [*o_parts, *i_parts]
    req = NestJobRequest(
        job_name="o_and_i_dxf_test",
        machine=MachineSettings(
            preset="cnc_router",
            bed_width_mm=2500.0,
            bed_height_mm=1300.0,
            bit_diameter_mm=6.0,
            clearance_mm=8.0,
            margin_mm=15.0,
            small_part_threshold_cm2=300.0,
        ),
        material=MaterialSettings(
            preset="plywood_grain",
            thickness_mm=18.0,
            allowed_rotations_deg=[0, 180],
        ),
        stock_sheets=[
            StockSheet(
                sheet_id="tight_o",
                name="Tight O Sheet",
                width_mm=325.0,
                height_mm=345.0,
                quantity=1,
                use_first=False,
                grain_axis="X",
            )
        ],
        parts=parts,
        time_limit_sec=5,
        unit_confirmed=True,
    )
    resp = run_nesting_job(req)
    assert resp.validation.export_allowed is True
    assert resp.validation.parts_in_holes >= 1
    return parts, resp


def test_dxf_layers_cut_order_insunits_and_modes(windows_arial_bold: Path, tmp_path: Path) -> None:
    parts, resp = _solve_o_and_i(windows_arial_bold)
    sheet = resp.sheets[0]

    # 1. Smooth mode
    smooth_path = tmp_path / "sheet_smooth.dxf"
    export_sheet_dxf(
        sheet=sheet,
        parts=parts,
        validation=resp.validation,
        out_path=smooth_path,
        export_mode="smooth",
    )
    assert smooth_path.exists()
    doc_s = ezdxf.readfile(str(smooth_path))
    assert int(doc_s.header.get("$INSUNITS", 0)) == 4

    # Verify cut order: D1_* before D0_*, and REF_* off cutting layers
    cut_layers_seen = []
    for ent in doc_s.modelspace():
        lyr = ent.dxf.layer
        if lyr.startswith("D"):
            if not cut_layers_seen or cut_layers_seen[-1] != lyr:
                cut_layers_seen.append(lyr)
    assert "D1_OUTSIDE" in cut_layers_seen
    assert "D0_INSIDE" in cut_layers_seen
    assert "D0_OUTSIDE" in cut_layers_seen
    assert cut_layers_seen.index("D1_OUTSIDE") < cut_layers_seen.index("D0_INSIDE")
    assert cut_layers_seen.index("D0_INSIDE") < cut_layers_seen.index("D0_OUTSIDE")

    all_layers = {lyr.dxf.name for lyr in doc_s.layers}
    assert {"REF_SHEET_BORDER", "REF_PART_LABELS", "REF_OFFCUT_LINE"}.issubset(all_layers)
    # Smooth mode retains SPLINE curves for curved glyphs like 'O'
    assert any(e.dxftype() == "SPLINE" for e in doc_s.modelspace() if e.dxf.layer.startswith("D"))

    # 2. Polyline/Arc CAM compatibility mode: zero SPLINE entities
    poly_path = tmp_path / "sheet_poly.dxf"
    export_sheet_dxf(
        sheet=sheet,
        parts=parts,
        validation=resp.validation,
        out_path=poly_path,
        export_mode="polyline_arc",
    )
    assert poly_path.exists()
    doc_p = ezdxf.readfile(str(poly_path))
    assert int(doc_p.header.get("$INSUNITS", 0)) == 4
    assert not any(e.dxftype() == "SPLINE" for e in doc_p.modelspace())
    assert any(e.dxftype() in ("LWPOLYLINE", "ARC") for e in doc_p.modelspace() if e.dxf.layer.startswith("D"))


def test_hard_export_gate_and_tamper_roundtrip_block(windows_arial_bold: Path, tmp_path: Path) -> None:
    parts, resp = _solve_o_and_i(windows_arial_bold)
    sheet = resp.sheets[0]

    # 1. Hard gate blocks when dxf_export_allowed == False
    blocked_val = resp.validation.model_copy(update={"passed": False, "dxf_export_allowed": False})
    blocked_path = tmp_path / "blocked.dxf"
    with pytest.raises(ExportBlockedError):
        export_sheet_dxf(
            sheet=sheet,
            parts=parts,
            validation=blocked_val,
            out_path=blocked_path,
            export_mode="polyline_arc",
        )
    assert not blocked_path.exists()

    # 2. Valid export then tamper on disk -> verify_dxf_roundtrip deletes bad file and raises RoundTripVerificationError
    tamper_path = tmp_path / "tampered.dxf"
    export_sheet_dxf(
        sheet=sheet,
        parts=parts,
        validation=resp.validation,
        out_path=tamper_path,
        export_mode="polyline_arc",
    )
    doc = ezdxf.readfile(str(tamper_path))
    # Corrupt DXF by shifting a cut entity out of margin & removing $INSUNITS
    doc.header["$INSUNITS"] = 1
    for e in doc.modelspace():
        if e.dxf.layer == "D0_OUTSIDE" and e.dxftype() == "LWPOLYLINE":
            pts = list(e.get_points("xy"))
            e.set_points([(x - 50.0, y) for x, y in pts], format="xy")
            break
    doc.saveas(tamper_path)

    with pytest.raises(RoundTripVerificationError):
        verify_dxf_roundtrip(
            dxf_path=tamper_path,
            sheet=sheet,
            parts=parts,
            clearance_mm=8.0,
            export_mode="polyline_arc",
            delete_on_failure=True,
        )
    assert not tamper_path.exists()


def test_calibration_test_cut_dxf(tmp_path: Path) -> None:
    out_path = tmp_path / "calibration_test_cut.dxf"
    export_calibration_test_cut_dxf(out_path, export_mode="polyline_arc")
    assert out_path.exists()
    doc = ezdxf.readfile(str(out_path))
    assert int(doc.header.get("$INSUNITS", 0)) == 4
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"D1_OUTSIDE", "D0_INSIDE", "D0_OUTSIDE", "REF_SHEET_BORDER"}.issubset(layers)
