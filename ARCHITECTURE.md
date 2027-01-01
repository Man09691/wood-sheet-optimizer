# ARCHITECTURE.md — WoodNest System Architecture & Build Roadmap

## 1. Repository Structure

```text
wood-nesting-test/
├── AGENT_RULES.md                  # Mandatory AI coding guardrails
├── PROJECT_BRIEF.md                # Product scope & workflow
├── ARCHITECTURE.md                 # This file: tree, data flow, roadmap
├── CONTRACTS.md                    # 7 Locked Engineering Contracts & math
├── SCHEMAS.json                    # Single-source JSON Schema & examples
├── ACCEPTANCE_TESTS.md             # 9 TDD tests + 77-letter benchmark gate
├── pyproject.toml                  # Project metadata & pinned dependencies
├── requirements.lock               # Exact locked Python environment
├── start_dev.ps1                   # One-click Windows dev launcher (backend + UI)
├── benchmark_test.py               # Standalone Phase 0 feasibility benchmark
│
├── backend/
│   ├── __init__.py
│   ├── main.py                     # FastAPI app, CORS, lifecycle, static serving
│   ├── config.py                   # Machine & material presets, defaults, limits
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── models.py               # Pydantic v2 models (1:1 with SCHEMAS.json)
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── text_glyphs.py          # fontTools extractor, 0.05mm flatten, unary_union, piece splitting
│   │   ├── dxf_importer.py         # ezdxf reader, OCS/mirror/arc handling, unit scaling, stitch log
│   │   └── svg_importer.py         # svgelements reader, viewBox bg rect filter, 0.05mm stitch
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── solver_adapter.py       # ONLY module allowed to import packingsolver==0.1.1558
│   │   ├── worker.py               # multiprocessing ('spawn') child runner + psutil monitor
│   │   ├── queue_manager.py        # Single-solve-at-a-time lock + hard timeout kill
│   │   └── scorer.py               # Tier 1 (sheets/placed) & Tier 2 (last-sheet length / free offcut)
│   ├── validation/
│   │   ├── __init__.py
│   │   ├── geometry_audit.py       # Independent Shapely + STRtree verification (hard export gate)
│   │   └── safety_alerts.py        # CNC small-part, loose waste-ring, unreachable corner checks
│   ├── export/
│   │   ├── __init__.py
│   │   ├── dxf_exporter.py         # Depth-ordered CUT_DEPTH_N..0 + REF_* + disk round-trip check
│   │   ├── print_sheet.py          # Printable labelled SVG/HTML shop sheet generator
│   │   └── manifest.py             # Structured JSON & CSV cut manifest + KPI calculator
│   └── api/
│       ├── __init__.py
│       ├── routes_ingest.py        # Font list, text preview, CAD upload & unit confirmation
│       ├── routes_nest.py          # Start/poll/cancel nest job, presets
│       └── routes_export.py        # Download DXF (gated), SVG print sheet, JSON/CSV manifest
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
│       │   └── client.ts           # Typed fetch wrapper for FastAPI endpoints
│       ├── components/
│       │   ├── InputPanel.tsx      # Mode A (Text/Font) & Mode B (DXF/SVG + Unit Gate)
│       │   ├── MachineStockPanel.tsx # Bed size, machine/grain presets, stock & offcuts
│       │   ├── SheetViewer.tsx     # Lightweight SVG viewer (zoom/pan, tabs, halos, warnings)
│       │   ├── KpiStrip.tsx        # Sheets, Gross/Net util %, Waste %, Offcut W×H, Cost ₹
│       │   ├── WarningsPanel.tsx   # Safety alerts & repair logs
│       │   └── ExportBar.tsx       # Gated DXF download, Print Sheet, JSON/CSV Manifest
│       └── App.tsx
│
├── tests/
│   ├── conftest.py
│   ├── fixtures/                   # Synthetic DXF, SVG, and font test fixtures
│   ├── test_ingestion_text.py      # TDD cases (c), (g), (h)
│   ├── test_ingestion_cad.py       # TDD cases (d), (e), (f)
│   ├── test_solver_and_validation.py # TDD cases (a), (b)
│   ├── test_dxf_export_roundtrip.py  # TDD case (i)
│   └── test_benchmark_77.py        # Automated 77-letter Windows benchmark gate
│
└── scripts/
    └── verify_env.py               # Native Windows dependency & packingsolver check
```

---

## 2. End-to-End Data Flow

```text
[Mode A: fontTools] ──┐
[Mode B: ezdxf/svg] ──┼──> NormalizedPart (Immutable source_curves + 0.05mm Shapely polygon + repair_log)
                      │
                      ▼
        [Unit Confirmation & Stock/Bed Validation Gate]
                      │
                      ▼
        [queue_manager (single-solve lock)]
                      │
                      ▼ (multiprocessing 'spawn' child process)
        [solver_adapter -> packingsolver==0.1.1558]
          - Bin: sheet_w × sheet_h, item_bin_minimum_spacing = margin_mm
          - Spacing: item_item_minimum_spacing = clearance_mm + 0.1 mm
          - Rotations: [0] | [0, 180] | [0, 90, 180, 270]
                      │
                      ▼ (canonicalPlacement: mirror -> rotate(origin) -> translate)
        [scorer] (Tier 1: min sheets / max placed; Tier 2: last-sheet length / free offcut)
                      │
                      ▼
        [geometry_audit (Shapely + STRtree)] ──(FAIL)──> Hard Block DXF Export + Diagnostics
                      │ (PASS)
                      ▼
        [safety_alerts] (non-blocking shop-floor warnings)
                      │
                      ▼
        [dxf_exporter] -> write 1:1 depth-ordered DXF -> re-read from disk (ezdxf) & verify
                       -> print_sheet (labelled SVG/HTML) + manifest (JSON/CSV)
```

---

## 3. Module Responsibilities
- **`backend/ingestion/*`**: Converts fonts, DXF, and SVG into `NormalizedPart` objects in canonical `mm` Y-up coordinates. Preserves immutable `source_curves` (exact Béziers, circular arcs, line segments) alongside `0.05 mm` flattened `nesting_polygon`s. Emits explicit `repair_log` entries and rejects unsupported inputs cleanly.
- **`backend/engine/solver_adapter.py`**: Sole bridge to `packingsolver==0.1.1558`. Converts `NormalizedPart` polygons into `ShapeWithHoles` (enforcing CCW winding for both exterior and holes), sets `BinPacking` / `leftover` parameters, and translates `SolutionItem.bl_corner` into Canonical Placements.
- **`backend/engine/worker.py` & `queue_manager.py`**: Runs solves in a `spawn` child process with a mutex lock, `time_limit + 5s` watchdog kill, `psutil` RSS cap check, and typed exception mapping.
- **`backend/validation/geometry_audit.py`**: Independent auditor using the `0.05 mm` source polygons and `STRtree` to verify zero overlaps, `min_distance >= clearance_mm`, zero boundary violations, allowed rotations, and strict `placed + unplaced == requested`. Controls `dxf_export_allowed`.
- **`backend/validation/safety_alerts.py`**: Computes non-blocking shop-floor warnings: small-part vacuum shift (`< 300 cm²` configurable), loose waste-ring detection for parts inside holes, and unreachable internal corner areas via `waste_region.buffer(-bit_radius).buffer(bit_radius)`.
- **`backend/export/dxf_exporter.py`**: Computes containment depth per contour on each sheet, exports `CUT_DEPTH_N` → `CUT_DEPTH_0` (`1:1` exact curves, no kerf offset) plus non-cutting `REF_*` layers, writes to disk, and immediately re-reads via `ezdxf` to verify contour fidelity and clearance before returning.

---

## 4. 4-Phase Build Roadmap

| Phase | Deliverable | Exit Gate |
| :--- | :--- | :--- |
| **Phase 1: Geometry, Ingestion & TDD Tests** | `pyproject.toml`, `requirements.lock`, `schemas/models.py`, `ingestion/` (`text_glyphs`, `dxf_importer`, `svg_importer`), fixtures | TDD tests **(c), (d), (e), (f), (g), (h)** written first and passing 100% in `pytest`. |
| **Phase 2: Engine Adapter, Child Runner & Validator** | `engine/` (`solver_adapter`, `worker`, `queue_manager`, `scorer`), `validation/` (`geometry_audit`, `safety_alerts`) | TDD tests **(a), (b)** and **77-letter benchmark gate** passing 100% in `pytest`. |
| **Phase 3: Exporters, Round-Trip Gate & FastAPI** | `export/` (`dxf_exporter`, `print_sheet`, `manifest`), `api/` (`routes_*`), `main.py` | TDD test **(i)** passing + full API integration tests passing via `TestClient`. |
| **Phase 4: Frontend UI & Windows Packaging** | `frontend/` (React + TS + Tailwind + SVG Viewer), `start_dev.ps1`, `scripts/verify_env.py` | TypeScript compiles cleanly (`tsc --noEmit`), production build succeeds, end-to-end smoke test passes on Windows. |
