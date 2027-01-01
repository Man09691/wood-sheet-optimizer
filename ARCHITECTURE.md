# ARCHITECTURE.md — WoodNest System Architecture & Build Roadmap

## 1. Repository Structure

```text
wood-nesting-test/
├── .gitignore
├── LICENSE
├── README.md
├── AGENT_RULES.md                  # Mandatory AI coding guardrails & Repo Hygiene Rule
├── PROJECT_BRIEF.md                # Product scope, pro UX features & workflow
├── ARCHITECTURE.md                 # This file: tree, data flow, roadmap
├── CONTRACTS.md                    # 7 Locked Engineering Contracts & math
├── SCHEMAS.json                    # Single-source JSON Schema & examples
├── ACCEPTANCE_TESTS.md             # 14 TDD tests + 2 benchmark gates
├── pyproject.toml                  # Project metadata & pinned dependencies (Phase 1)
├── requirements.lock               # Exact locked Python environment (Phase 1)
├── start_dev.ps1                   # One-click Windows dev launcher (Phase 4)
│
├── wheels/
│   └── WHEEL_MANIFEST.json         # Exact packingsolver==0.1.1558 wheel filename & SHA256
├── fonts/                          # Open-licensed bundled fonts ONLY (e.g., DejaVu / Liberation)
│
├── backend/
│   ├── __init__.py
│   ├── main.py                     # FastAPI app (127.0.0.1 only), per-session token auth, freeze_support
│   ├── config.py                   # Machine & material presets, defaults, limits
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── models.py               # Pydantic v2 models (1:1 with SCHEMAS.json)
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── text_glyphs.py          # fontTools extractor, sign-phrase parser, 0.05mm flatten, unary_union
│   │   ├── dxf_importer.py         # ezdxf reader, OCS/mirror/arc handling, unit scaling, stitch log
│   │   └── svg_importer.py         # svgelements reader, viewBox bg rect filter, 0.05mm stitch
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── preflight.py            # Oversize check, CNC clearance >= bit_dia guard, unreachable corner/slot scan
│   │   ├── solver_adapter.py       # ONLY module importing packingsolver==0.1.1558; Knapsack fallback; dual solve
│   │   ├── worker.py               # multiprocessing ('spawn' + freeze_support) child runner + psutil monitor
│   │   ├── queue_manager.py        # Single-solve lock, timeout kill, safe cancel preserving prior layout
│   │   └── scorer.py               # 3-Tier ranking: new full sheets -> cost INR -> last-sheet length / offcut
│   ├── validation/
│   │   ├── __init__.py
│   │   ├── geometry_audit.py       # Independent 0.005mm Shapely + STRtree audit (hard export gate)
│   │   └── safety_alerts.py        # CNC small-part, loose waste-ring, unreachable corner/hole alerts by part_id
│   ├── export/
│   │   ├── __init__.py
│   │   ├── dxf_exporter.py         # D{n}_INSIDE/OUTSIDE..D0 layers, $INSUNITS=4, smooth & Polyline/Arc, disk check
│   │   ├── cam_recipe.py           # 1-page CAM setup recipe + built-in calibration test-cut DXF
│   │   ├── print_sheet.py          # Printable labelled SVG/HTML shop sheet (part IDs + sign_name)
│   │   └── manifest.py             # Structured JSON & CSV cut manifest + KPIs + .woodnest.json job serializer
│   └── api/
│       ├── __init__.py
│       ├── auth.py                 # Per-session token middleware (localhost 127.0.0.1 only)
│       ├── routes_ingest.py        # Font list, sign-phrase & text preview, CAD upload, unit & pre-flight gate
│       ├── routes_nest.py          # Start/poll/cancel nest job, dual offcut comparison, save offcut to stock, .woodnest.json
│       └── routes_export.py        # Download DXF (gated), Polyline/Arc DXF, CAM recipe, Test-Cut DXF, Print Sheet, Manifest
│
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── tailwind.config.js
│   ├── index.html
│   └── src/
│       ├── types/
│       │   └── api.ts              # TypeScript types (1:1 with SCHEMAS.json)
│       ├── api/
│       │   └── client.ts           # Typed fetch wrapper + per-session auth token header
│       ├── components/
│       │   ├── InputPanel.tsx      # Mode A (Sign Phrase / Text / Font) & Mode B (DXF/SVG + Unit Gate)
│       │   ├── MachineStockPanel.tsx # Bed size, CNC/Laser presets, grain_axis stock & offcuts, cost ₹
│       │   ├── PreFlightPanel.tsx  # Pre-Flight screen (oversize, open contours, unreachable corners, missing glyphs)
│       │   ├── SheetViewer.tsx     # Lightweight SVG viewer (zoom/pan, tabs, dual-solve compare, halos, warnings)
│       │   ├── KpiStrip.tsx        # New full sheets, Gross/Net util %, Waste %, Offcut W×H, Cost ₹, Save Offcut btn
│       │   ├── WarningsPanel.tsx   # Safety alerts by part_id & repair logs
│       │   └── ExportBar.tsx       # Gated DXF (Smooth / Polyline-Arc), CAM Recipe, Test-Cut DXF, Print, .woodnest.json
│       └── App.tsx
│
├── tests/
│   ├── conftest.py
│   ├── fixtures/                   # Synthetic DXF, SVG, and open-font test fixtures
│   ├── test_ingestion_text.py      # TDD cases (c), (g), (h) + sign-phrase parsing
│   ├── test_ingestion_cad.py       # TDD cases (d), (e), (f)
│   ├── test_preflight_and_solver.py# TDD cases (a), (b) + oversize, knapsack fallback, empty bin, dual solve
│   ├── test_dxf_export_roundtrip.py# TDD case (i) + D{n}_INSIDE/OUTSIDE + Polyline/Arc mode
│   └── test_benchmarks.py          # 77-letter [0,180] benchmark + MDF 4-rotation [0,90,180,270] benchmark
│
└── scripts/
    ├── verify_env.py               # Native Windows dependency, wheel SHA256 & packingsolver check
    └── benchmark/                  # Phase 0 standalone benchmark & preview artifacts
        ├── benchmark_test.py
        ├── test_input_parts.svg
        └── test_result_preview.svg
```

---

## 2. End-to-End Data Flow

```text
[Mode A: fontTools + Sign Phrase] ──┐
[Mode B: ezdxf / svgelements]     ──┼──> NormalizedPart (Immutable source_curves + 0.05mm nesting_polygon + grain_angle_deg + repair_log)
                                    │
                                    ▼
                        [Pre-Flight Gate (preflight.py)]
                          - Unit confirmation check (mm/cm/inch)
                          - Hard CNC check: clearance_mm >= bit_diameter_mm
                          - Oversize check vs usable stock at resolved grain rotations
                          - Unreachable holes/slots/corners per part_id
                                    │ (PASS / User Proceeds)
                                    ▼
                        [queue_manager (single-solve lock + safe Cancel)]
                                    │ (multiprocessing 'spawn' + freeze_support)
                                    ▼
                        [solver_adapter -> packingsolver==0.1.1558]
                          - Resolve [0,180] vs stock.grain_axis ("X"|"Y"|"NONE") & part.grain_angle_deg
                          - If use_first offcuts exist -> Dual Solve: (a) With Offcuts vs (b) Full Sheets Only
                          - If BinPacking returns 0/N -> Fallback to Knapsack + report extra full sheets needed
                          - Strip all empty bins before counting/scoring/export
                                    │
                                    ▼
                        [scorer] Tier 1: New full sheets -> Tier 2: Cost ₹ -> Tier 3: Last-sheet length / Offcut
                                    │
                                    ▼
                        [geometry_audit (0.005mm source flattening + Shapely STRtree)]
                          ──(FAIL)──> Hard Block DXF Export + Diagnostics
                                    │ (PASS)
                                    ▼
                        [safety_alerts] (vacuum shift, loose waste-ring, unreachable corners by part_id)
                                    │
                                    ▼
                        [dxf_exporter] ($INSUNITS=4, D{n}_INSIDE->D{n}_OUTSIDE..D0, Smooth or Polyline/Arc)
                                    -> write to disk -> re-read via ezdxf & verify against 0.005mm source curves
                                    -> cam_recipe + calibration test_cut.dxf + print_sheet + manifest + .woodnest.json
```

---

## 3. 4-Phase Build Roadmap

| Phase | Deliverable | Exit Gate |
| :--- | :--- | :--- |
| **Phase 1: Environment, Geometry & TDD Ingestion** | `pyproject.toml`, `requirements.lock`, `wheels/WHEEL_MANIFEST.json`, `fonts/`, `schemas/models.py`, `ingestion/` (`text_glyphs`, `dxf_importer`, `svg_importer`) | TDD cases **(c), (d), (e), (f), (g), (h)** written first and passing 100% in `pytest`; clean `git status`. |
| **Phase 2: Pre-Flight, Solver Adapter, Child Runner & 0.005mm Validator** | `engine/` (`preflight`, `solver_adapter`, `worker`, `queue_manager`, `scorer`), `validation/` (`geometry_audit`, `safety_alerts`) | TDD cases **(a), (b)** + **4 new solver/preflight TDD tests** + **77-letter & MDF 4-rotation benchmarks** passing 100% in `pytest`. |
| **Phase 3: CAM-Grade Exporters, Round-Trip Gate & Local FastAPI** | `export/` (`dxf_exporter`, `cam_recipe`, `print_sheet`, `manifest`), `api/` (`auth`, `routes_*`), `main.py` (`127.0.0.1` + token + `freeze_support`) | TDD case **(i)** passing + full API integration tests (`TestClient` with token, safe cancel, `.woodnest.json`) passing. |
| **Phase 4: React + TypeScript UI & Windows Packaging** | `frontend/` (Input/Sign Phrase, Pre-Flight Screen, Dual-Solve Compare, SVG Viewer, Save Offcut, ExportBar), `start_dev.ps1`, `scripts/verify_env.py` | `tsc --noEmit` & Vite build pass, end-to-end Windows smoke test passes, repo hygiene verified clean. |
