# ACCEPTANCE_TESTS.md — WoodNest Mandatory TDD & Benchmark Acceptance Gates

Every test below MUST be automated under `tests/` via `pytest` before the corresponding phase is considered complete.

---

## Part 1: The 9 Mandatory TDD Geometry, Solver & Export Cases

### Case (a) — Exact Margin Fit (`part + 2 * margin == sheet`)
- **Setup:** Rectangular sheet `1000 × 500 mm`, `margin_mm = 15.0` (usable `[15, 985] × [15, 485] = 970 × 470 mm`), single rectangular part `970.0 × 470.0 mm`, `clearance_mm = 8.0`, rotation `[0]`.
- **Expected:**
  - `placed_count == 1`, `unplaced_count == 0`, `sheets_used == 1`.
  - Placement `(x_mm, y_mm) == (15.0, 15.0)` within `1e-3 mm`.
  - `geometry_audit`: `passed == True`, `boundary_violation_count == 0`.
  - Same part at `970.5 × 470.0 mm` MUST NOT fit (`unplaced_count == 1`, zero boundary violations).

### Case (b) — Part-in-Hole Nesting Regression (`small I` inside `O`)
- **Setup:** Sheet sized to hold one `300 mm` `O` glyph + margin (`e.g. 340 × 350 mm`, `margin_mm = 15.0`), insufficient external space for a second outer part; parts = `1 × O (300 mm)` + `1 × I (80 mm)`, `clearance_mm = 8.0` (solver receives `8.1 mm`), rotations `[0, 180]`.
- **Expected:**
  - `placed_count == 2`, `sheets_used == 1`.
  - Independent `Shapely` check confirms `I` is strictly contained inside `O`'s interior hole ring with `min_euclidean_distance_mm >= 8.0`.
  - `safety_alerts` emits a `loose_waste_ring` warning for `I` (`containment_depth >= 2` or inside `O` hole).

### Case (c) — Disconnected & Hollow Glyphs (`O`, `i`, `%`)
- **Setup:** Extract `O`, `i`, and `%` at `300 mm` Cap Height from `C:\Windows\Fonts\arialbd.ttf`.
- **Expected:**
  - `O`: `1` `NormalizedPart` with `1` exterior and `1` hole (`holes_mm` length = `1`).
  - `i`: split into `2` separate physical `NormalizedPart`s (stem + dot) sharing the same `char_group_id` with `piece_index = 0, 1`.
  - `%`: split into `3` separate physical `NormalizedPart`s (slash + 2 rings, each ring having `1` hole) sharing the same `char_group_id` with `piece_index = 0, 1, 2`.

### Case (d) — Inch-Unit DXF Import + Unit Confirmation Gate
- **Setup:** Synthetic DXF fixture containing `$INSUNITS = 1` (Inches) and a `10.0 × 5.0` rectangle.
- **Expected:**
  - Importer reports detected unit `inch` and bounding box `254.0 × 127.0 mm` (when confirmed as inches).
  - Submitting a `NestJobRequest` with `unit_confirmed = False` MUST be rejected (`ValidationError` / HTTP `422`).
  - Confirming `inch` produces exact `254.0 × 127.0 mm` `NormalizedPart` dimensions.

### Case (e) — Mirrored Arc DXF Entity Handling
- **Setup:** Synthetic DXF fixture containing an `ARC` or `LWPOLYLINE` bulge inside an `INSERT` block with negative X scale (`xscale = -1.0`) or negative Z extrusion `(0, 0, -1)`.
- **Expected:**
  - `dxf_importer` transforms the mirrored entity accurately into canonical Y-up coordinates (no inverted winding, no flipped arc sweep).
  - Resulting `Shapely` polygon is valid (`is_valid == True`), positive area, and matches expected mirrored bounding box within `0.05 mm`.

### Case (f) — Full-Canvas Background `<rect>` Filtering in SVG
- **Setup:** Synthetic SVG fixture with `viewBox="0 0 1000 500"`, a full-canvas background `<rect x="0" y="0" width="1000" height="500" fill="#ffffff"/>`, and two nested `<g transform="translate(100, 50) scale(2)">` letter/part shapes.
- **Expected:**
  - With `filter_background_rect=True` (default): background `<rect>` is excluded, `repair_log` records its removal, and the 2 transformed `<g>` parts are extracted with exact transformed coordinates (proving `svgelements` handles group transforms).
  - With `filter_background_rect=False`: all 3 shapes are retained.

### Case (g) — Self-Intersecting Font Stroke Non-Zero Union Cleanup
- **Setup:** Synthetic font contour (or overlapping bowtie/crossing stroke fixture) with self-intersection / overlapping same-winding paths.
- **Expected:**
  - `shapely.unary_union` pipeline cleans the contour into a valid `Polygon` (`is_valid == True`, `area > 0`) without crashing or dropping valid area.

### Case (h) — Missing Glyph / Indic Script Clean Rejection
- **Setup:** Request text containing (1) an unmapped glyph / missing character in the font, and (2) Devanagari/Gujarati characters (e.g., `"अआ"` or `"કખ"`).
- **Expected:**
  - Cleanly raises a typed user-facing error (`UnsupportedScriptError` / `MissingGlyphError`) explaining that Latin/alphanumeric/basic symbols are supported in v1.0 and complex Indic shaping is unsupported. Zero broken or fallback tofu outlines emitted.

### Case (i) — Round-Trip DXF Re-Read Verification & Hard Export Block
- **Setup:**
  1. Valid nested layout exported via `dxf_exporter` -> written to disk -> re-read via `ezdxf.readfile`.
  2. Tampered/corrupted validation state (`overlap_count > 0` or `boundary_violation_count > 0`, or mocked tampered DXF contour on disk).
- **Expected:**
  - Valid export: DXF contains `CUT_DEPTH_N .. CUT_DEPTH_0` layers (deepest-first), `REF_SHEET_BORDER` / `REF_PART_LABELS` / `REF_OFFCUT_LINE` are separate from cutting layers, `1:1` finished outline dimensions match `source_curves`, and round-trip verification passes.
  - Failed validation / tampered DXF: `dxf_export_allowed == False` and exporter hard-blocks with diagnostic error (never returns an invalid DXF).

---

## Part 2: 77-Letter Native Windows Benchmark Acceptance Gate (`test_benchmark_77.py`)

- **Workload:** `C:\Windows\Fonts\arialbd.ttf` — `12` copies each of `A, B, L, T, O, V` at `300 mm` Cap Height + `5` copies of `I` at `80 mm` Cap Height (`77` parts total).
- **Settings:** Sheet `2440 × 1220 mm` (multiple allowed), `margin_mm = 15.0`, rotations `[0, 180]`, `clearance_mm = 8.0` (`8.1 mm` passed to `packingsolver==0.1.1558`), `time_limit_sec = 10`.
- **Mandatory Pass Thresholds:**
  1. **Sheets Used:** `<= 2` sheets.
  2. **Placement Accounting:** `placed_count == 77`, `unplaced_count == 0`.
  3. **Peak Child-Process RAM (`psutil`):** `< 500 MB`.
  4. **Clearance (`Shapely` `STRtree`):** `min_euclidean_distance_mm >= 8.0 mm`, `overlap_count == 0`.
  5. **Boundary Compliance:** `boundary_violation_count == 0` outside `[15, 2425] × [15, 1205]`.
  6. **Part-in-Hole:** At least `1` small `I` nested inside an `O` hole.
  7. **Wall-Clock Safety:** Child process finishes cleanly within `time_limit_sec + 5s`.
