# PROJECT_BRIEF.md — WoodNest MVP v1.0

## 1. Product Vision
**WoodNest** is a **Local-First 2D Wood Sheet Cutting & Material Waste Optimization Web Application** built specifically for woodworking, architectural signage, and CNC/laser fabrication workshops running on standard Windows laptops (8 GB RAM, CPU-only, 100% offline).

Workshops routinely cut custom typography (`A–Z`, numbers, symbols) and CAD parts (`DXF`/`SVG`) out of standard Plywood/MDF sheets (typically `2,440 × 1,220 mm`) plus leftover rectangular offcuts. WoodNest minimizes total sheets consumed, maximizes reusable rectangular offcut yield, prevents costly CNC/laser collisions, and outputs cut-order-layered DXF files and labelled shop-floor print sheets.

---

## 2. Target Workshop Workflow
1. **Part Ingestion (Dual Mode):**
   - **Text / Typography:** Enter characters, pick a `.TTF`/`.OTF` font, set Cap Height (`mm`, uniform scaling by default with optional `W×H` override), and set per-character quantities.
   - **CAD Vector Upload:** Upload `.DXF` or `.SVG`, inspect detected bounding box & repair log, and explicitly confirm units (`mm` / `cm` / `inch`).
2. **Machine, Material & Stock Setup:**
   - Select machine preset (**CNC Router** or **CO2 Laser**) and verify machine bed bounds (`bed_width_mm`, `bed_height_mm`).
   - Select material/grain preset (**Veneered / Pre-lam Plywood** `[0°, 180°]` or **Plain MDF** `[0°, 90°, 180°, 270°]`).
   - Define stock sheets and `use_first` leftover rectangular offcuts (with optional cost in `₹`).
3. **Nesting Optimization:**
   - Choose time preset (`Fast: 5s`, `Balanced: 10s`, `Max Yield: 30s`) and run isolated background solve via `packingsolver==0.1.1558`.
4. **Independent Verification & Shop-Floor Safety:**
   - Automated `Shapely` + `STRtree` audit verifies zero overlaps, `min_distance >= clearance_mm`, zero margin violations, and exact piece counts.
   - Non-blocking safety alerts flag small parts (`< 300 cm²` CNC vacuum shift), loose waste rings (part-in-hole), and unreachable sharp internal corners for the selected router bit radius.
5. **Shop-Floor Exports:**
   - **Depth-Ordered DXF (`1:1` finished outlines)** verified by disk round-trip re-read.
   - **Printable Labelled Shop Sheet (SVG / Print HTML)** with numbered part IDs for sorting 70+ cut letters.
   - **Cut Manifest (`JSON` & `CSV`)** and **KPI Summary**.

---

## 3. MVP v1.0 Scope Matrix

| Area | IN SCOPE (MVP v1.0) | STRICTLY OUT OF SCOPE (Deferred) |
| :--- | :--- | :--- |
| **Core Solver** | Pinned `packingsolver==0.1.1558` (MIT), time presets (`5s`/`10s`/`30s`), `leftover` compaction, native spacing (`clearance + 0.1 mm`) | `pyckingsolver` (AGPL), `Dunnock`, `libnest2d`, custom NFP, custom 4 seed orders, custom holes-first / max-edge-contact rules |
| **Typography Input** | `fontTools` `.TTF`/`.OTF`, Latin/alphanumeric/basic symbols, `shapely.unary_union` non-zero cleanup, split multi-piece glyphs (`i, j, :, =, %, ?`) linked by group ID, clean rejection of missing glyphs / Indic shaping | HarfBuzz, Devanagari / Gujarati / complex script shaping |
| **CAD Vector Input** | `ezdxf` (`.DXF`) and `svgelements` (`.SVG`), background `<rect>` filter toggle, `0.05 mm` micro-gap auto-stitch + repair log, automatic hole detection, mandatory UI unit confirmation gate, explicit `.CDR`/`.DWG` rejection message | `svgpathtools`, PNG/JPG raster tracing (`opencv`, `vtracer`, `potrace`), `clipper2-py` |
| **Machine & Stock** | Separate machine bed bounds vs stock sheets + `use_first` offcuts + optional `cost_inr`, CNC Router & CO2 Laser presets, Plywood (`[0°, 180°]`) & MDF (`[0°, 90°, 180°, 270°]`), single thickness per job | Multi-thickness mixing on same sheet, 15° rotation increments, direct G-code generation |
| **Validation & Safety** | `Shapely` + `STRtree` audit (clearance, boundary, counts), hard DXF export gate on failure, CNC vacuum-shift alert (`< 300 cm²`), loose waste-ring alert, unreachable corner area alert | Auto-adding dogbones to lettering, structural FEA |
| **Exports** | Depth-ordered DXF (`CUT_DEPTH_N` -> `CUT_DEPTH_0`) with `REF_*` layers off cut layers + round-trip disk check, Printable Labelled Shop Sheet, `JSON`/`CSV` Manifest + KPIs | Direct CAM/G-code post-processors |
| **Frontend UI** | React + TypeScript + Tailwind CSS, lightweight interactive SVG sheet viewer (zoom/pan, sheet tabs, clearance halo toggle, warning highlights, KPI strip) | `Konva.js`, manual drag-and-drop canvas editing |
| **Deployment & Extras** | Native Windows 10/11, Python 3.12+, `pyproject.toml` + `requirements.lock`, `start_dev.ps1`, 100% offline | WSL, Docker, camera scrap scanner, XGBoost ML, LLM/AI chat |

---

## 4. Phase 2 Roadmap (Post-MVP)
- Complex script text shaping (HarfBuzz + Devanagari/Gujarati support).
- Interactive manual sheet adjustment / part pinning on canvas.
- Custom toolpath / dogbone corner options for non-typography engineering parts.
- Optional camera-based offcut capture and historical yield analytics.
