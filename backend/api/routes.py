"""FastAPI REST endpoints for WoodNest ingestion, preflight, nesting, cancel, and exports."""

from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
import threading
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from backend.api.auth import require_session_token
from backend.api.job_store import JobStore
from backend.engine.orchestrator import run_nesting_job
from backend.engine.preflight import run_preflight
from backend.engine.solver_adapter import (
    SolverCancelledError,
    SolverCrashError,
    SolverMemoryError,
    SolverTimeoutError,
)
from backend.export.cam_recipe import (
    build_cam_recipe_data,
    export_calibration_test_cut_dxf,
    render_cam_recipe_html,
)
from backend.export.dxf_exporter import (
    ExportBlockedError,
    RoundTripVerificationError,
    export_job_dxf_bundle,
)
from backend.export.manifest_exporter import (
    build_cut_manifest_json,
    render_cut_manifest_csv,
)
from backend.export.shop_sheet import render_printable_shop_sheet_html
from backend.geometry.dxf_importer import (
    DXFImportError,
    OpenContourError,
    UnsupportedCADFormatError,
    import_dxf,
)
from backend.geometry.font_extractor import (
    FontNotFoundError,
    MissingGlyphError,
    UnsupportedScriptError,
    extract_char_parts,
    extract_sign_parts,
    list_available_fonts,
)
from backend.geometry.svg_importer import SVGImportError, import_svg
from backend.models.schemas import (
    NestJobRequest,
    NestJobResponse,
    NormalizedPart,
    PreFlightReport,
    StockSheet,
)

router = APIRouter(prefix="/api")


class TextIngestRequest(BaseModel):
    font_path: str = Field(min_length=1)
    text: str = Field(min_length=1)
    mode: Literal["sign", "manual"] = "sign"
    cap_height_mm: float = Field(default=300.0, gt=0.0)
    stretch_wh_mm: tuple[float, float] | None = None
    quantities: dict[str, int] | None = None
    grain_angle_deg: Literal[0, 90, 180, 270] = 0


class SaveOffcutRequest(BaseModel):
    name: str = Field(min_length=1)
    width_mm: float = Field(gt=0.0)
    height_mm: float = Field(gt=0.0)
    grain_axis: Literal["X", "Y", "NONE"] = "X"
    quantity: int = Field(default=1, ge=1)
    cost_inr: float | None = Field(default=0.0, ge=0.0)


def _get_store(request: Request) -> JobStore:
    return request.app.state.job_store


@router.get("/health")
def health() -> dict[str, str]:
    """Unprotected health endpoint reporting pinned packingsolver version."""
    return {
        "status": "ok",
        "app": "WoodNest",
        "packingsolver_version": importlib.metadata.version("packingsolver"),
    }


@router.get("/fonts", dependencies=[Depends(require_session_token)])
def get_fonts() -> dict:
    return {"fonts": list_available_fonts()}


@router.post("/ingest/text", dependencies=[Depends(require_session_token)])
def ingest_text(payload: TextIngestRequest) -> dict:
    try:
        if payload.mode == "sign":
            parts = extract_sign_parts(
                font_path=payload.font_path,
                sign_text=payload.text,
                cap_height_mm=payload.cap_height_mm,
                stretch_wh_mm=payload.stretch_wh_mm,
                grain_angle_deg=payload.grain_angle_deg,
            )
        else:
            chars = [ch for ch in payload.text if not ch.isspace()]
            if not chars:
                raise ValueError("Input text contains no printable characters.")
            parts = []
            seen: set[str] = set()
            for ch in chars:
                if ch in seen:
                    continue
                seen.add(ch)
                qty = (payload.quantities or {}).get(ch, 1)
                parts.extend(
                    extract_char_parts(
                        font_path=payload.font_path,
                        char=ch,
                        cap_height_mm=payload.cap_height_mm,
                        quantity=max(1, int(qty)),
                        stretch_wh_mm=payload.stretch_wh_mm,
                        grain_angle_deg=payload.grain_angle_deg,
                    )
                )
    except (UnsupportedScriptError, MissingGlyphError, FontNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return {"parts": [p.model_dump() for p in parts], "warnings": []}


@router.post("/ingest/cad", dependencies=[Depends(require_session_token)])
async def ingest_cad(
    file: UploadFile = File(...),
    confirmed_unit: Literal["mm", "cm", "inch", "px"] | None = Form(default=None),
    filter_background_rect: bool = Form(default=True),
    grain_angle_deg: Literal[0, 90, 180, 270] = Form(default=0),
    stitch_tol_mm: float = Form(default=0.05),
    keep_inner_grouped: bool = Form(default=True),
) -> dict:
    filename = file.filename or "upload.dxf"
    ext = Path(filename).suffix.lower()
    content = await file.read()

    if stitch_tol_mm < 0.01 or stitch_tol_mm > 0.5:
        raise HTTPException(
            status_code=422,
            detail="stitch_tol_mm must be between 0.01 mm and 0.50 mm.",
        )

    if ext in (".cdr", ".dwg"):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported proprietary format {ext!r}. Please export your artwork as "
                "DXF (R2010/R2018) or SVG from CorelDRAW/AutoCAD."
            ),
        )

    try:
        if ext == ".svg":
            svg_unit = confirmed_unit if confirmed_unit in ("mm", "cm", "inch", "px") else "mm"
            res = import_svg(
                content,
                filename=filename,
                confirmed_unit=svg_unit,
                filter_background_rect=filter_background_rect,
                stitch_tol_mm=stitch_tol_mm,
                grain_angle_deg=grain_angle_deg,
                keep_inner_grouped=keep_inner_grouped,
            )
            return res.model_dump()
        if ext == ".dxf":
            dxf_unit: Literal["mm", "cm", "inch"] | None = (
                confirmed_unit if confirmed_unit in ("mm", "cm", "inch") else None
            )
            res_dxf = import_dxf(
                content,
                filename=filename,
                confirmed_unit=dxf_unit,
                stitch_tol_mm=stitch_tol_mm,
                grain_angle_deg=grain_angle_deg,
                keep_inner_grouped=keep_inner_grouped,
            )
            return res_dxf.model_dump()
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported CAD extension {ext!r}. Upload .dxf or .svg.",
        )
    except (UnsupportedCADFormatError, OpenContourError, DXFImportError, SVGImportError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/preflight", response_model=PreFlightReport, dependencies=[Depends(require_session_token)])
def preflight(payload: NestJobRequest) -> PreFlightReport:
    return run_preflight(
        parts=payload.parts,
        stock_sheets=payload.stock_sheets,
        machine=payload.machine,
        material=payload.material,
        unit_confirmed=payload.unit_confirmed,
    )


@router.post("/jobs/nest", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_session_token)])
def start_nest_job(payload: NestJobRequest, request: Request) -> dict:
    store = _get_store(request)
    job_id = f"job_{uuid.uuid4().hex[:10]}"
    rec = store.create_job(job_id, payload)

    def _runner() -> None:
        try:
            resp = run_nesting_job(
                request=payload,
                cancel_event=rec.cancel_event,
                job_id=job_id,
            )
            store.mark_completed(job_id, resp)
        except SolverCancelledError:
            # cancel_job already updated status and preserved previous_valid_job_id
            pass
        except (SolverTimeoutError, SolverMemoryError, SolverCrashError, Exception) as exc:
            store.mark_failed(job_id, str(exc))

    threading.Thread(target=_runner, daemon=True).start()
    return {
        "job_id": job_id,
        "job_status": "running",
        "previous_valid_job_id": rec.previous_valid_job_id,
    }


@router.get("/jobs/{job_id}", dependencies=[Depends(require_session_token)])
def get_nest_job(job_id: str, request: Request) -> dict:
    store = _get_store(request)
    rec = store.get_job(job_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Job {job_id!r} not found.")
    return {
        "job_id": rec.job_id,
        "job_status": rec.job_status,
        "previous_valid_job_id": rec.previous_valid_job_id,
        "error": rec.error,
        "result": rec.result.model_dump() if rec.result is not None else None,
    }


@router.post("/jobs/{job_id}/cancel", dependencies=[Depends(require_session_token)])
def cancel_nest_job(job_id: str, request: Request) -> dict:
    store = _get_store(request)
    rec, prev_id = store.cancel_job(job_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Job {job_id!r} not found.")
    return {
        "job_id": rec.job_id,
        "status": "cancelled",
        "previous_valid_job_id": prev_id,
    }


def _require_completed_job(
    job_id: str,
    request: Request,
    strategy: Literal["with_offcuts", "full_sheets_only"] | None = None,
):
    store = _get_store(request)
    rec = store.get_job(job_id)
    if rec is None or rec.result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Completed job {job_id!r} not found.")
    result: NestJobResponse = rec.result
    if strategy is not None and result.candidates:
        match = next((c for c in result.candidates if c.strategy == strategy), None)
        if match is not None:
            result = result.model_copy(
                update={
                    "selected_strategy": match.strategy,
                    "kpis": match.kpis,
                    "sheets": match.sheets,
                    "unplaced_parts": match.unplaced_parts,
                    "validation": match.validation,
                    "warnings": match.warnings,
                }
            )
    return store, rec, result


@router.get("/jobs/{job_id}/export/dxf", dependencies=[Depends(require_session_token)])
def export_job_dxf(
    job_id: str,
    request: Request,
    mode: Literal["smooth", "polyline_arc"] = Query(default="polyline_arc"),
    strategy: Literal["with_offcuts", "full_sheets_only"] | None = Query(default=None),
):
    store, rec, active_result = _require_completed_job(job_id, request, strategy=strategy)
    if not active_result.validation.dxf_export_allowed:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "DXF export hard-blocked by 0.005 mm validation gate.",
                "diagnostics": active_result.validation.diagnostics,
            },
        )
    try:
        out_path, media_type = export_job_dxf_bundle(
            sheets=active_result.sheets,
            parts=rec.request.parts,
            validation=active_result.validation,
            out_dir=store.job_export_dir(job_id),
            job_name=rec.request.job_name,
            export_mode=mode,
            clearance_mm=rec.request.machine.clearance_mm,
        )
    except (ExportBlockedError, RoundTripVerificationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return FileResponse(path=str(out_path), media_type=media_type, filename=out_path.name)


@router.get("/jobs/{job_id}/export/shop-sheet", dependencies=[Depends(require_session_token)])
def export_shop_sheet(
    job_id: str,
    request: Request,
    strategy: Literal["with_offcuts", "full_sheets_only"] | None = Query(default=None),
) -> HTMLResponse:
    _, rec, active_result = _require_completed_job(job_id, request, strategy=strategy)
    html_str = render_printable_shop_sheet_html(active_result, rec.request.parts)
    return HTMLResponse(content=html_str)


@router.get("/jobs/{job_id}/export/cam-recipe", dependencies=[Depends(require_session_token)])
def export_cam_recipe(
    job_id: str,
    request: Request,
    format: Literal["html", "json"] = Query(default="html"),
    strategy: Literal["with_offcuts", "full_sheets_only"] | None = Query(default=None),
):
    _, rec, active_result = _require_completed_job(job_id, request, strategy=strategy)
    if format == "json":
        return JSONResponse(
            content=build_cam_recipe_data(active_result, rec.request.machine, rec.request.material)
        )
    return HTMLResponse(
        content=render_cam_recipe_html(active_result, rec.request.machine, rec.request.material)
    )


@router.get("/export/calibration-test-cut", dependencies=[Depends(require_session_token)])
def export_calibration_dxf(
    request: Request,
    mode: Literal["smooth", "polyline_arc"] = Query(default="polyline_arc"),
):
    store = _get_store(request)
    out_path = store.export_root / f"calibration_test_cut_{mode}.dxf"
    try:
        export_calibration_test_cut_dxf(out_path, export_mode=mode)
    except (ExportBlockedError, RoundTripVerificationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return FileResponse(
        path=str(out_path),
        media_type="application/dxf",
        filename=out_path.name,
    )


@router.get("/jobs/{job_id}/export/manifest", dependencies=[Depends(require_session_token)])
def export_manifest(
    job_id: str,
    request: Request,
    format: Literal["json", "csv"] = Query(default="json"),
    strategy: Literal["with_offcuts", "full_sheets_only"] | None = Query(default=None),
):
    _, _, active_result = _require_completed_job(job_id, request, strategy=strategy)
    if format == "csv":
        return PlainTextResponse(
            content=render_cut_manifest_csv(active_result),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{job_id}_manifest.csv"'},
        )
    return JSONResponse(content=build_cut_manifest_json(active_result))


@router.post("/stock/save-offcut", response_model=StockSheet, dependencies=[Depends(require_session_token)])
def save_offcut_to_stock(payload: SaveOffcutRequest) -> StockSheet:
    return StockSheet(
        sheet_id=f"offcut_{uuid.uuid4().hex[:8]}",
        name=payload.name,
        width_mm=payload.width_mm,
        height_mm=payload.height_mm,
        quantity=payload.quantity,
        use_first=True,
        grain_axis=payload.grain_axis,
        cost_inr=payload.cost_inr,
    )


@router.post("/jobs/save-file", dependencies=[Depends(require_session_token)])
def save_job_file(payload: NestJobRequest) -> PlainTextResponse:
    return PlainTextResponse(
        content=payload.model_dump_json(indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{payload.job_name}.woodnest.json"'},
    )


@router.post("/jobs/load-file", response_model=NestJobRequest, dependencies=[Depends(require_session_token)])
async def load_job_file(file: UploadFile = File(...)) -> NestJobRequest:
    raw = await file.read()
    try:
        data = json.loads(raw.decode("utf-8"))
        return NestJobRequest.model_validate(data)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid .woodnest.json job file: {exc}",
        )
