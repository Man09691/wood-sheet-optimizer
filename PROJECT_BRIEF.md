# PROJECT_BRIEF.md — WoodNest MVP v1.0

## 1. Product Vision
**WoodNest** is a **Local-First 2D Wood Sheet Cutting & Material Waste Optimization Web Application** built specifically for woodworking, architectural signage, and CNC/laser fabrication workshops running on standard Windows laptops (8 GB RAM, CPU-only, 100% offline, bound strictly to `127.0.0.1`).

Workshops routinely cut custom typography (`A–Z`, numbers, symbols) and CAD parts (`DXF`/`SVG`) out of standard Plywood/MDF sheets (typically `2,440 × 1,220 mm`) plus leftover rectangular offcuts. WoodNest minimizes NEW full sheets consumed, reduces total material cost (`₹`), maximizes reusable rectangular offcut yield, prevents costly CNC/laser collisions, and outputs CAM-ready cut-order DXF files and labelled shop-floor print sheets.

---

## 2. Target Workshop Workflow (MVP v1.0)
1. **Part Ingestion (Dual Mode + Sign Phrases):**
   - **Text / Typography ("Type the Sign, Get the Job"):** Operators can type full sign phrases (e.g., `"SHREE RAM"`, `"EXIT"`) with target Cap Height (`mm`, uniform scaling default + optional `W×H` override) or enter manual character lists. WoodNest auto-counts letters, splits disconnected glyphs (`i, j, :, =, %, ?`), and tags every placed piece with its `sign_name`. Uses Windows installed fonts + bundled open-licensed fonts (DejaVu / Liberation).
   - **CAD Vector Upload:** Upload `.DXF` or `.SVG`, inspect detected bounding box & `0.05 mm` stitch repair log, set part `grain_angle_deg`, and explicitly confirm units (`mm` / `cm` / `inch`).
2. **Machine, Material & Stock Setup:**
   - Select machine preset (**CNC Router** or **CO2 Laser**) and machine bed bounds (`bed_width_mm`, `bed_height_mm`). In CNC mode, clearance `< bit_diameter_mm` is hard-blocked.
   - Select material/grain preset (**Veneered / Pre-lam Plywood** `[0°, 180°]` resolved against `stock.grain_axis` `"X" | "Y" | "NONE"`, or **Plain MDF** `[0°, 90°, 180°, 270°]`).
   - Define stock sheets and `use_first` leftover rectangular offcuts (each with `grain_axis` and optional `cost_inr`).
3. **Pre-Flight Check Screen (Before Solving):**
   - Surfaces oversize parts (vs. usable sheet area), open contours, unreachable holes/slots/corners per `part_id` for the selected bit radius, and missing glyphs *before* invoking the solver—preventing silent `0/N` failures.
4. **Nesting Optimization & Dual Offcut Comparison:**
   - Choose time preset (`Fast: 5s`, `Balanced: 10s`, `Max Yield: 30s`) and run isolated background solve via `packingsolver==0.1.1558` (with safe **Cancel** button that kills the child process and preserves any previous valid layout).
   - When `use_first` offcuts exist, run Dual Solve **(a) With Offcuts** vs **(b) Full Sheets Only** so the operator can compare/pick without wasting an offcut + full sheet when 1 full sheet suffices.
   - If stock is insufficient, automatically fall back to `Knapsack` mode to place the maximum subset and report exact unplaced parts + extra full sheets required.
5. **Independent Validation (`0.005 mm`) & Shop-Floor Safety:**
   - Automated `Shapely` + `STRtree` audit against `0.005 mm` flattened source curves verifies zero overlaps, `min_distance >= clearance_mm`, zero margin violations, and exact piece counts.
   - Non-blocking safety alerts flag small parts (`< 300 cm²` CNC vacuum shift), loose waste rings (part-in-hole), and unreachable internal corners/slots per `part_id`.
6. **CAM-Grade Exports, Calibration & Job Persistence:**
   - **CAM-Grade Layered DXF (`$INSUNITS = 4`):** `1:1` finished outlines in strict `D{n}_INSIDE` → `D{n}_OUTSIDE` → ... → `D0_INSIDE` → `D0_OUTSIDE` order (both smooth curve and Polyline/Arc compatibility modes), verified by disk round-trip re-read.
   - **One-Page CAM Recipe + Built-in Small Test-Cut DXF:** Concise 1-page machine setup sheet (layers, cut side, cut order, origin corner, grain arrow, CAM import & air-cut reminder) plus a small calibration test-cut DXF.
   - **Printable Labelled Shop Sheet (SVG/Print HTML)** with `sign_name` + part IDs, **JSON/CSV Cut Manifest**, **One-Click "Save Offcut to Stock"**, and **Local Job Save/Reopen (`.woodnest.json`)**.

---

## 3. MVP v1.0 Scope Matrix

| Area | IN SCOPE (MVP v1.0) | STRICTLY OUT OF SCOPE (Deferred) |
| :--- | :--- | :--- |
| **Core Solver** | Pinned `packingsolver==0.1.1558` (MIT), time presets (`5s`/`10s`/`30s`), `nest_direction` (`auto` / `along_x` / `along_y` via `LeftoverMode.Left`/`Bottom`), cross-sheet Hole-Filler & Last-Sheet Compactor, `Knapsack` fallback, Dual Offcut vs Full-Sheet solve, 3-tier ranking | `pyckingsolver` (AGPL), `Dunnock`, `libnest2d`, custom NFP, custom 4 seed orders, custom max-edge-contact rules |
| **Typography Input** | `fontTools` (Windows fonts + open DejaVu/Liberation), "Type the Sign, Get the Job" phrase auto-count + `sign_name` tags, `shapely.unary_union` non-zero cleanup, split multi-piece glyphs (`i, j, :, =, %, ?`), clean rejection of missing glyphs / Indic shaping | HarfBuzz, Devanagari / Gujarati / complex script shaping, bundling copyrighted fonts |
| **CAD Vector Input** | `ezdxf` (`.DXF`) and `svgelements` (`.SVG`), background `<rect>` filter toggle, `0.05 mm` default micro-gap stitch + opt-in recovery tolerance (`0.2`/`0.5 mm`) & `keep_inner_grouped` toggle + repair log, `grain_angle_deg`, mandatory UI unit confirmation gate, explicit `.CDR`/`.DWG` rejection | `svgpathtools`, PNG/JPG raster tracing (`opencv`, `vtracer`, `potrace`), `clipper2-py` |
| **Machine & Stock** | Separate bed bounds vs stock sheets + `use_first` offcuts (`grain_axis` `"X"\|"Y"\|"NONE"`, `cost_inr`), CNC `bit_diameter_mm + extra_clearance_mm = clearance_mm` formula + hard tool-size guard, Plywood (`[0°, 180°]` vs `grain_axis`) & MDF (`90°` or opt-in `15°` steps when `grain_axis="NONE"`), single thickness per job, one-click "Save Offcut to Stock" | Multi-thickness mixing on same sheet, `5°` / continuous rotation steps, direct G-code generation |
| **Pre-Flight, Validation & Safety** | Pre-Flight Check screen (oversize parts, open contours, unreachable slots/corners by `part_id`, missing glyphs), `0.005 mm` `Shapely` + `STRtree` audit, hard DXF gate, CNC vacuum-shift alert (`< 300 cm²`), loose waste-ring alert | Auto-adding dogbones to lettering, structural FEA |
| **Exports & Persistence** | `D{n}_INSIDE`/`D{n}_OUTSIDE` -> `D0_INSIDE`/`D0_OUTSIDE` DXF (`$INSUNITS = 4`, smooth & Polyline/Arc modes) + round-trip disk check, One-Page CAM Recipe + Test-Cut DXF, Printable Labelled Shop Sheet, `JSON`/`CSV` Manifest, `.woodnest.json` save/reopen | Direct CAM/G-code post-processors |
| **Frontend UI & Security** | React + TypeScript + Tailwind CSS, lightweight interactive SVG viewer, safe Cancel (preserves prior layout), `127.0.0.1` binding + per-session token, `wheels/WHEEL_MANIFEST.json` SHA256 lock | `Konva.js`, manual drag-and-drop canvas editing, WSL, Docker, camera scrap scanner, XGBoost ML, LLM/AI chat |

---

## 4. Phase 2 Roadmap (Post-MVP)
- Complex script text shaping (HarfBuzz + Devanagari/Gujarati support).
- Interactive manual sheet adjustment / part pinning on canvas.
- Custom toolpath / dogbone corner options for non-typography engineering parts.
- Optional camera-based offcut capture and historical yield analytics.
