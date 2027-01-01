# WoodNest — Local-First 2D Wood Sheet Cutting & Material Waste Optimizer

**WoodNest** is an offline-capable, native Windows 2D irregular nesting and cutting-stock optimization web application built for CNC wood routers and CO2 lasers. It turns custom typography/sign phrases (`.TTF`/`.OTF`) and CAD vectors (`.DXF`/`.SVG`) into validated, cut-order-layered DXF files, printable shop-floor sheets, and one-page CAM setup recipes.

---

## Key Features (MVP v1.0)
- **Dual Geometry Ingestion:**
  - **Text & "Type the Sign":** Extracts `.TTF`/`.OTF` outlines via `fontTools`, splits disconnected glyphs (`i`, `%`), cleans self-intersections with `shapely.unary_union`, and tags placed pieces with `sign_name`.
  - **CAD Upload (`.DXF` / `.SVG`):** Handles `ARC`, `CIRCLE`, `SPLINE`, `LWPOLYLINE` bulges, nested/mirrored `INSERT` blocks (`ezdxf`), and nested SVG `<g>` transforms (`svgelements`) with automatic `0.05 mm` micro-gap stitching, background `<rect>` filtering, and an explicit unit confirmation gate.
- **Verified Nesting Engine (`packingsolver==0.1.1558`):**
  - Isolated Windows `spawn` child-process solver with single-solve lock, `psutil` RAM watchdog, timeout protection, and safe cancel preserving the previous valid layout.
  - Pre-Flight checker (oversize parts, bed size, CNC `clearance >= bit_diameter`, unreachable corners/slots by `part_id`).
  - Dual Offcut vs. Full-Sheet solve with 3-tier ranking (fewest new full sheets -> lowest cost ₹ -> last-sheet length / largest free offcut) and automatic `Knapsack` fallback when stock is insufficient.
- **Independent `0.005 mm` Verification & Hard Export Gate:**
  - Reconstructs placed parts from immutable source curves flattened at `0.005 mm` (10× finer than `0.05 mm` nesting polygons) and verifies clearance, zero overlaps, and margin compliance via `Shapely` `STRtree`.
- **CAM-Grade Exports:**
  - Layered DXF (`$INSUNITS = 4`, mm) in strict `D{n}_INSIDE` -> `D{n}_OUTSIDE` -> ... -> `D0_INSIDE` -> `D0_OUTSIDE` cut order (`Polyline/Arc` compatibility mode and `Smooth` mode) with mandatory disk round-trip verification.
  - Printable Labelled Shop Sheet (HTML/SVG), One-Page CAM Setup Recipe, Calibration Test-Cut DXF, `JSON`/`CSV` Cut Manifests, and `.woodnest.json` job save/reopen.

---

## Native Windows Prerequisites
- **OS:** Windows 10 / Windows 11 (x64), zero WSL or Docker required.
- **Python:** 3.12+ (`.venv` with `requirements.lock`, pinning `packingsolver==0.1.1558`).
- **Node.js:** 20+ (`npm` for the Vite + React + TypeScript UI).

---

## One-Click Startup (PowerShell)
```powershell
.\scripts\start_dev.ps1
```
Then open **Chrome** or **Edge** at:
`http://127.0.0.1:5173`

> The launcher binds the FastAPI backend strictly to `127.0.0.1:8765` and automatically injects a fresh per-session `X-WoodNest-Token`.

---

## Running Tests & Benchmarks
Run the full automated `pytest` suite across geometry ingestion, pre-flight, solver edge cases, `0.005 mm` validation, DXF disk round-trip verification, FastAPI routes, and both 77-letter Windows benchmarks:
```powershell
.\.venv\Scripts\pytest.exe -v
```
- **Observed Windows Benchmark Summary (77 letters `12x A,B,L,T,O,V` @ 300 mm + `5x I` @ 80 mm on `2440 x 1220 mm` sheets, 10s limit):**
  - Plywood `[0°, 180°]`: **2 sheets**, `77/77` placed, `113.9 MB` peak RAM, `8.0640 mm` verified gap (`0.005 mm` audit), `0.000000 mm` overshoot.
  - Plain MDF `[0°, 90°, 180°, 270°]`: **2 sheets**, `77/77` placed, `129.9 MB` peak RAM, `8.0895 mm` verified gap (`0.005 mm` audit), `0.000000 mm` overshoot.

---

## CAM Kerf & Shop Safety Notice
Exported DXF files contain **exact `1:1` finished part outlines** (never pre-offset cutting lines). Apply toolpath kerf / bit radius compensation in your CAM software (VCarve, Aspire, ArtCAM, LightBurn, RDWorks), verify the imported layers and cut order in CAM, and run an **air cut or scrap test cut** before cutting production stock.
