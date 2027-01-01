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
| Nesting Core | `packingsolver==0.1.1558` | Pinned MIT-licensed native Windows wheel. Accessed ONLY via `backend/engine/solver_adapter.py`. Wheel filename & SHA256 pinned in `wheels/WHEEL_MANIFEST.json` (Phase 1). |
| Geometry & Validation | `shapely` (`STRtree`, `unary_union`) | `0.05 mm` polygons for nesting; `0.005 mm` flattened immutable curves for independent validation & safety checks. |
| Font Ingestion | `fontTools` | Read Windows installed fonts (`C:\Windows\Fonts`) + bundled open-licensed fonts (DejaVu / Liberation). NEVER bundle copyrighted fonts. |
| DXF Ingestion & Export | `ezdxf` | DXF reading (OCS/mirror/arc handling), `$INSUNITS = 4` (mm), `D{n}_INSIDE`/`D{n}_OUTSIDE` layers, smooth & Polyline/Arc CAM compatibility modes, disk round-trip check. |
| SVG Ingestion | `svgelements` | Proper `<g>` transform resolution. |
| Process Monitoring | `psutil` | Child-process RAM tracking & enforcement. |
| Backend API | `FastAPI` + `Pydantic v2` + `uvicorn` | Strictly bound to `127.0.0.1` with per-session auth token + single-solve queue lock + `multiprocessing.freeze_support()`. |
| Testing | `pytest` | Strict TDD for geometry, pre-flight, solver adapter, validator, and round-trip exporter. |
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
- **Font licensing violations:** Never bundle Windows/proprietary fonts (`Arial`, `Times`, etc.) in the repository or installers; read system fonts at runtime and bundle only open-licensed fonts (e.g., DejaVu / Liberation).
- **Deferred / Out-of-Scope features:** Direct G-code generation, HarfBuzz / complex Indic (Devanagari/Gujarati) shaping, camera scrap scanner, XGBoost ML, LLM/AI chat features, WSL/Docker dependencies.

---

## 4. The 7 Locked Engineering Contracts (Non-Negotiable)
1. **Canonical Geometry & Immutable Source Curves:** Internal units are strictly `mm`, Y-up. Every `StockSheet` stores `grain_axis` (`"X" | "Y" | "NONE"`) and every part stores `grain_angle_deg`. Placement transform order is ALWAYS: `(1) optional mirror -> (2) rotate about source origin -> (3) translate (x, y)`.
2. **Engine Adapter Isolation:** Only `backend/engine/solver_adapter.py` may import `packingsolver`. It owns Pre-Flight oversize checks, empty-bin stripping, BinPacking→Knapsack fallback, offcut vs. full-sheet dual solve, and 3-tier ranking.
3. **Child Process Safety & Local Security:** Every solve runs inside an isolated `multiprocessing.get_context("spawn")` child process with `multiprocessing.freeze_support()`, hard timeout kill (`time_limit + 5s` grace), safe user Cancel preserving prior valid layouts, `psutil` memory enforcement, single-solve queue lock, and FastAPI bound to `127.0.0.1` with a per-session auth token.
4. **Zero Silent Failures & Hard Export Gate:** Unplaced parts are never dropped silently (`placed_count + unplaced_count == requested_count`). Independent validation uses `0.005 mm` source flattening (10× finer than `0.05 mm` nesting polygons) and CNC tool-size guards (`clearance_mm >= bit_diameter_mm`). If validation fails, DXF export is hard-blocked.
5. **Explicit Kerf Compensation & Round-Trip Verification:** Exported DXF (`$INSUNITS = 4`) contains exact `1:1` finished part outlines in `D{n}_INSIDE` -> `D{n}_OUTSIDE` -> ... -> `D0_INSIDE` -> `D0_OUTSIDE` cut order (plus Polyline/Arc compatibility mode). Every DXF MUST be re-read from disk with `ezdxf` to verify geometry math; actual CAM import check + air cut/scrap cut is required before machine production.
6. **Tests First (TDD for Geometry):** Write and verify all mandatory `pytest` tests in `ACCEPTANCE_TESTS.md` before or alongside each module implementation.
7. **One-Click Native Windows Setup:** Maintain pinned `pyproject.toml` + `requirements.lock` + `wheels/WHEEL_MANIFEST.json` (with exact wheel filename & SHA256) and native `start_dev.ps1` with zero WSL requirement.

---

## 5. API & Coding Discipline
- **Never Guess Library APIs:** Before calling any method or reading any attribute on `packingsolver`, `ezdxf`, `svgelements`, `fontTools`, or `shapely`, inspect the installed version in `.venv` (`dir(...)`, `inspect.signature`, docstrings) or verify against `CONTRACTS.md`.
- **Single Source of Truth for Data:** All Pydantic models in `backend/schemas/` and TypeScript interfaces in `frontend/src/types/` MUST match `SCHEMAS.json` field-for-field.
- **No Unrequested Scope Creep:** Follow the 4-phase roadmap in `ARCHITECTURE.md`. Never skip phase gates or silently invent features outside MVP v1.0.
- **Explicit Failure Over Silent Fallback:** Return structured actionable errors for oversize parts, insufficient stock (with Knapsack partial subset + extra sheet estimate), missing glyphs, Indic shaping, `.CDR`/`.DWG` files, or unconfirmed units.

---

## 6. Repo Hygiene Rule (Mandatory)
- **Zero Root Clutter:** No temporary scripts, scratch files, debug dumps, or random `.svg`/`.dxf`/`.json` artifacts may be left in the repository root.
- **Root Allowed Files Only:** The repository root may contain ONLY `.gitignore`, `LICENSE`, `README.md`, `pyproject.toml`, `requirements.lock`, `start_dev.ps1`, and the Phase 0 specification files (`AGENT_RULES.md`, `PROJECT_BRIEF.md`, `ARCHITECTURE.md`, `CONTRACTS.md`, `SCHEMAS.json`, `ACCEPTANCE_TESTS.md`).
- **Benchmark & Test Artifacts:** Benchmark scripts and sample outputs belong strictly under `scripts/benchmark/`; temporary runtime exports belong under `tmp_exports/` (gitignored).
- **End-of-Phase Cleanup:** Every phase MUST end by removing unused/dead files and verifying a clean `git status`.
