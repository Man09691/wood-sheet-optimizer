"""Phase 3 TDD tests for FastAPI localhost security, ingestion, nesting, cancel, exports, and .woodnest.json."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import time
import zipfile

import ezdxf
from fastapi.testclient import TestClient
import pytest

from backend.main import create_app


@pytest.fixture
def api_client():
    os.environ["WOODNEST_SESSION_TOKEN"] = "test-session-token-12345"
    app = create_app()
    with TestClient(app) as client:
        yield client, {"X-WoodNest-Token": "test-session-token-12345"}


def test_auth_and_health(api_client) -> None:
    client, headers = api_client

    # Health is public and reports pinned packingsolver version
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["packingsolver_version"] == "0.1.1558"

    # Protected route without token -> 401
    unauth = client.get("/api/fonts")
    assert unauth.status_code == 401

    # With token -> 200
    authed = client.get("/api/fonts", headers=headers)
    assert authed.status_code == 200
    assert isinstance(authed.json()["fonts"], list)


def test_ingest_text_cad_and_rejections(api_client, windows_arial_bold: Path) -> None:
    client, headers = api_client

    # 1. Sign phrase ingestion ("SHREE RAM")
    resp = client.post(
        "/api/ingest/text",
        headers=headers,
        json={
            "font_path": str(windows_arial_bold),
            "text": "SHREE RAM",
            "mode": "sign",
            "cap_height_mm": 300.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["parts"]) == 6
    assert all(p["sign_name"] == "SHREE RAM" for p in data["parts"])

    # 2. DXF upload with inches -> requires unit confirmation, then converts when confirmed
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 1
    doc.modelspace().add_lwpolyline([(0, 0), (10, 0), (10, 5), (0, 5)], close=True)
    buf = io.StringIO()
    doc.write(buf)
    dxf_bytes = buf.getvalue().encode("utf-8")

    pending = client.post(
        "/api/ingest/cad",
        headers=headers,
        files={"file": ("plate.dxf", dxf_bytes, "application/dxf")},
    )
    assert pending.status_code == 200
    assert pending.json()["detected_unit"] == "inch"
    assert pending.json()["unit_confirmed"] is False

    confirmed = client.post(
        "/api/ingest/cad",
        headers=headers,
        data={"confirmed_unit": "inch"},
        files={"file": ("plate.dxf", dxf_bytes, "application/dxf")},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["unit_confirmed"] is True
    assert confirmed.json()["parts"][0]["width_mm"] == pytest.approx(254.0, abs=0.1)

    # 3. Clean .CDR rejection
    cdr = client.post(
        "/api/ingest/cad",
        headers=headers,
        files={"file": ("bad.cdr", b"cdrdata", "application/octet-stream")},
    )
    assert cdr.status_code == 422
    assert "DXF" in cdr.json()["detail"]


def test_full_nest_export_save_offcut_and_woodnest_roundtrip(
    api_client, windows_arial_bold: Path
) -> None:
    client, headers = api_client

    # Ingest "EXIT" + small "I"
    sign_resp = client.post(
        "/api/ingest/text",
        headers=headers,
        json={
            "font_path": str(windows_arial_bold),
            "text": "EXIT",
            "mode": "sign",
            "cap_height_mm": 300.0,
        },
    )
    assert sign_resp.status_code == 200
    parts = sign_resp.json()["parts"]

    # Add an "O" so we also exercise hollow glyph + small "I"
    o_resp = client.post(
        "/api/ingest/text",
        headers=headers,
        json={
            "font_path": str(windows_arial_bold),
            "text": "O",
            "mode": "manual",
            "cap_height_mm": 300.0,
            "quantities": {"O": 2},
        },
    )
    assert o_resp.status_code == 200
    parts.extend(o_resp.json()["parts"])

    job_req = {
        "job_name": "exit_sign_batch",
        "machine": {
            "preset": "cnc_router",
            "bed_width_mm": 2500.0,
            "bed_height_mm": 1300.0,
            "bit_diameter_mm": 6.0,
            "clearance_mm": 8.0,
            "margin_mm": 15.0,
            "small_part_threshold_cm2": 300.0,
        },
        "material": {
            "preset": "plywood_grain",
            "thickness_mm": 18.0,
            "allowed_rotations_deg": [0, 180],
        },
        "stock_sheets": [
            {
                "sheet_id": "ply_full",
                "name": "18mm Ply 8x4",
                "width_mm": 2440.0,
                "height_mm": 1220.0,
                "quantity": 3,
                "use_first": False,
                "grain_axis": "X",
                "cost_inr": 2400.0,
            }
        ],
        "parts": parts,
        "time_limit_sec": 5,
        "unit_confirmed": True,
    }

    # Preflight
    pf = client.post("/api/preflight", headers=headers, json=job_req)
    assert pf.status_code == 200
    assert pf.json()["can_solve"] is True

    # Start nest job and poll
    start = client.post("/api/jobs/nest", headers=headers, json=job_req)
    assert start.status_code == 202
    job_id = start.json()["job_id"]

    job_data = None
    for _ in range(40):
        poll = client.get(f"/api/jobs/{job_id}", headers=headers)
        assert poll.status_code == 200
        body = poll.json()
        if body["job_status"] != "running":
            job_data = body["result"]
            break
        time.sleep(0.25)

    assert job_data is not None
    assert job_data["status"] == "completed"
    assert job_data["validation"]["dxf_export_allowed"] is True

    # Export DXF (both smooth and polyline_arc)
    dxf_smooth = client.get(f"/api/jobs/{job_id}/export/dxf?mode=smooth", headers=headers)
    assert dxf_smooth.status_code == 200
    assert len(dxf_smooth.content) > 100

    dxf_poly = client.get(f"/api/jobs/{job_id}/export/dxf?mode=polyline_arc", headers=headers)
    assert dxf_poly.status_code == 200
    assert len(dxf_poly.content) > 100

    # Export Shop Sheet HTML (verify sign_name + part IDs appear)
    shop_html = client.get(f"/api/jobs/{job_id}/export/shop-sheet", headers=headers)
    assert shop_html.status_code == 200
    assert "EXIT" in shop_html.text
    assert "<svg" in shop_html.text

    # Export One-Page CAM Recipe (verify 1:1 kerf notice + air-cut disclaimer)
    recipe_html = client.get(f"/api/jobs/{job_id}/export/cam-recipe?format=html", headers=headers)
    assert recipe_html.status_code == 200
    assert "1:1" in recipe_html.text
    assert "air cut" in recipe_html.text.lower()

    # Calibration test-cut DXF
    cal_dxf = client.get("/api/export/calibration-test-cut?mode=polyline_arc", headers=headers)
    assert cal_dxf.status_code == 200

    # Manifest JSON & CSV
    man_json = client.get(f"/api/jobs/{job_id}/export/manifest?format=json", headers=headers)
    assert man_json.status_code == 200
    assert man_json.json()["validation_report"]["dxf_export_allowed"] is True

    man_csv = client.get(f"/api/jobs/{job_id}/export/manifest?format=csv", headers=headers)
    assert man_csv.status_code == 200
    assert "part_id" in man_csv.text

    # Save offcut to stock
    offcut_resp = client.post(
        "/api/stock/save-offcut",
        headers=headers,
        json={
            "name": "Offcut Sheet 1",
            "width_mm": job_data["sheets"][0]["largest_offcut_w_mm"],
            "height_mm": job_data["sheets"][0]["largest_offcut_h_mm"],
            "grain_axis": job_data["sheets"][0]["grain_axis"],
        },
    )
    assert offcut_resp.status_code == 200
    saved_sheet = offcut_resp.json()
    assert saved_sheet["use_first"] is True
    assert saved_sheet["grain_axis"] == "X"

    # .woodnest.json save & reload round-trip
    save_file = client.post("/api/jobs/save-file", headers=headers, json=job_req)
    assert save_file.status_code == 200
    loaded = client.post(
        "/api/jobs/load-file",
        headers=headers,
        files={"file": ("job.woodnest.json", save_file.content, "application/json")},
    )
    assert loaded.status_code == 200
    assert loaded.json()["job_name"] == "exit_sign_batch"
    assert len(loaded.json()["parts"]) == len(parts)


def test_cancel_preserves_previous_valid_job(api_client, windows_arial_bold: Path) -> None:
    client, headers = api_client

    # First complete a valid job
    parts_resp = client.post(
        "/api/ingest/text",
        headers=headers,
        json={
            "font_path": str(windows_arial_bold),
            "text": "AB",
            "mode": "sign",
            "cap_height_mm": 300.0,
        },
    )
    parts = parts_resp.json()["parts"]
    req_base = {
        "job_name": "valid_first",
        "machine": {
            "preset": "cnc_router",
            "bed_width_mm": 2500.0,
            "bed_height_mm": 1300.0,
            "bit_diameter_mm": 6.0,
            "clearance_mm": 8.0,
            "margin_mm": 15.0,
            "small_part_threshold_cm2": 300.0,
        },
        "material": {
            "preset": "mdf_plain",
            "thickness_mm": 18.0,
            "allowed_rotations_deg": [0, 90, 180, 270],
        },
        "stock_sheets": [
            {
                "sheet_id": "mdf_1",
                "name": "MDF",
                "width_mm": 2440.0,
                "height_mm": 1220.0,
                "quantity": 3,
                "use_first": False,
                "grain_axis": "NONE",
            }
        ],
        "parts": parts,
        "time_limit_sec": 5,
        "unit_confirmed": True,
    }
    first = client.post("/api/jobs/nest", headers=headers, json=req_base).json()
    first_id = first["job_id"]
    first_status = "running"
    for _ in range(120):
        st = client.get(f"/api/jobs/{first_id}", headers=headers).json()
        first_status = st["job_status"]
        if first_status != "running":
            break
        time.sleep(0.2)
    assert first_status == "completed"

    # Start a heavier 10s job and cancel immediately
    heavy_parts = [dict(p, quantity=12) for p in parts]
    req_heavy = dict(req_base, job_name="heavy_cancel", parts=heavy_parts, time_limit_sec=10)
    second = client.post("/api/jobs/nest", headers=headers, json=req_heavy).json()
    second_id = second["job_id"]
    time.sleep(0.2)
    cancel = client.post(f"/api/jobs/{second_id}/cancel", headers=headers)
    assert cancel.status_code == 200
    assert cancel.json()["previous_valid_job_id"] == first_id

    # Previous valid job remains accessible
    prev = client.get(f"/api/jobs/{first_id}", headers=headers)
    assert prev.status_code == 200
    assert prev.json()["result"]["status"] == "completed"
