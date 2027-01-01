# AGENT_RULES.md — WoodNest Engineering & Coding Guardrails

> **Mandatory Session Startup Rule:** Read `AGENT_RULES.md`, `CONTRACTS.md`, `SCHEMAS.json`, and `ACCEPTANCE_TESTS.md` before writing or modifying any code in this repository.

---

## 1. Mission & Target Environment
- **Project:** **WoodNest** — Local-First 2D Wood Sheet Cutting & Material Waste Optimization Web Application for CNC Routers and CO2 Lasers.
- **Target OS & Hardware:** Native Windows 10/11 (x64), Python 3.12+, CPU-only laptop with 8 GB RAM, 100% offline-capable. No WSL, no Docker, no GPU assumptions.
- **Always use the project `.venv`** (`.\.venv\Scripts\python.exe` and `.\.venv\Scripts\pytest.exe`) for all Python execution and testing.

---

## 2. Locked Tech Stack (MVP v1.0)
| Layer | Approved Package / Tool | Notes |
| :--- | :--- | :--- |
| Nesting Core | `packingsolver==0.1.1558` | Pinned MIT-licensed native Windows wheel. Accessed ONLY via `backend/engine/solver_adapter.py`. |
| Geometry & Validation | `shapely` (`STRtree`, `unary_union`) | `0.05 mm` flattened polygons, independent clearance/boundary/hole validation, safety checks. |
| Font Ingestion | `fontTools` | `.TTF` / `.OTF` glyph outline extraction & flattening. |
| DXF Ingestion & Export | `ezdxf` | DXF reading (with mirrored/arc/OCS handling), layered cut-order export, round-trip disk verification. |
| SVG Ingestion | `svgelements` | Proper `<g>` transform resolution. |
| Process Monitoring | `psutil` | Child-process RAM tracking & enforcement. |
| Backend API | `FastAPI` + `Pydantic v2` + `uvicorn` | Local HTTP API + single-solve queue lock. |
| Testing | `pytest` | Strict TDD for geometry, solver adapter, validator, and round-trip exporter. |
| Frontend | `React` + `TypeScript` + `Tailwind CSS` | Lightweight interactive SVG sheet viewer (no canvas editors). |

---

## 3. Strictly Forbidden Libraries & Features (MVP v1.0)
Do **NOT** install, import, or implement any of the following in v1.0:
- **Nesting alternatives:** `pyckingsolver` (AGPL), `Dunnock`, `libnest2d`, or any custom NFP/Minkowski solver.
- **SVG parsers:** `svgpathtools` (ignores nested SVG group transforms — use `svgelements`).
- **Offsetting libraries:** `clipper2-py` or any custom integer-micrometre inflation pipeline (no double spacing; `packingsolver` owns spacing).
- **Raster tracing:** `opencv` / `cv2`, `vtracer`, `potrace`, PNG/JPG tracing.
- **Heavy Canvas UI:** `Konva.js`, `fabric.js`, or interactive drag-and-drop sheet editing.
- **Unsupported solver options:** 15° rotation steps (only `[0]`, `[0, 180]`, `[0, 90, 180, 270]`), custom 4 seed orders, custom holes-first rules, custom max-edge-contact rules, or dogbone auto-injection on lettering.
- **Deferred / Out-of-Scope features:** Direct G-code generation, HarfBuzz / complex Indic (Devanagari/Gujarati) shaping, camera scrap scanner, XGBoost ML, LLM/AI chat features, WSL/Docker dependencies.

---

## 4. The 7 Locked Engineering Contracts (Non-Negotiable)
1. **Canonical Geometry & Immutable Source Curves:** Internal units are strictly `mm`, Y-up. Source curves (Bézier/arcs/polylines) are immutable. Placement transform order is ALWAYS: `(1) optional mirror -> (2) rotate about source origin -> (3) translate (x, y)`.
2. **Engine Adapter Isolation:** Only `backend/engine/solver_adapter.py` may import `packingsolver`. All engine-specific quirks (such as `bl_corner` mapping and CCW hole orientation) are handled exclusively inside this adapter.
3. **Child Process Safety:** Every solve runs inside an isolated `multiprocessing` child process (`spawn` context on Windows) with hard timeout kill (`time_limit + 5s` grace), `psutil` memory limit enforcement, single-solve queue lock, and typed errors (`SolverTimeoutError`, `SolverMemoryError`, `SolverCrashError`).
4. **Zero Silent Failures & Hard Export Gate:** Unplaced parts are never dropped silently (`placed_count + unplaced_count == requested_count` always enforced). If independent verification fails, DXF export is hard-blocked with exact diagnostics.
5. **Explicit Kerf Compensation & Round-Trip Verification:** Exported DXF contains exact 1:1 finished part outlines (CAM applies kerf). Every exported DXF MUST be re-read from disk with `ezdxf` and verified against immutable source curves and clearance rules before returning to the user.
6. **Tests First (TDD for Geometry):** Write and verify the mandatory `pytest` tests in `ACCEPTANCE_TESTS.md` before or alongside each module implementation; never mark geometry/solver work done without passing tests.
7. **One-Click Native Windows Setup:** Maintain pinned `pyproject.toml` + `requirements.lock` and native `start_dev.ps1` with zero WSL requirement.

---

## 5. API & Coding Discipline
- **Never Guess Library APIs:** Before calling any method or reading any attribute on `packingsolver`, `ezdxf`, `svgelements`, `fontTools`, or `shapely`, inspect the installed version in `.venv` (`dir(...)`, `inspect.signature`, docstrings) or verify against `CONTRACTS.md`.
- **Single Source of Truth for Data:** All Pydantic models in `backend/schemas/` and TypeScript interfaces in `frontend/src/types/` MUST match `SCHEMAS.json` field-for-field.
- **No Unrequested Scope Creep:** Follow the 4-phase roadmap in `ARCHITECTURE.md`. Never skip phase gates or silently invent features outside MVP v1.0.
- **Explicit Failure Over Silent Fallback:** If a glyph is missing, a script is unsupported (Indic/complex shaping), a file format is `.CDR`/`.DWG`, or units are ambiguous, return a structured actionable error—never guess or silently drop parts.
