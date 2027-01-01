# ACCEPTANCE_TESTS.md — WoodNest Mandatory TDD & Benchmark Acceptance Gates

Every test below MUST be automated under `tests/` via `pytest` before the corresponding phase is considered complete.

---

## Part 1: The 14 Mandatory TDD Geometry, Pre-Flight, Solver & Export Cases

### Case (a) — Exact Margin Fit (`part + 2 * margin == sheet`)
- **Setup:** Rectangular sheet `1000 × 500 mm`, `margin_mm = 15.0` (usable `[15, 985] × [15, 485] = 970 × 470 mm`), single rectangular part `970.0 × 470.0 mm`, `clearance_mm = 8.0`, rotation `[0]`.
- **Expected:** `placed_count == 1`, `unplaced_count == 0`, `(x_mm, y_mm) == (15.0, 15.0)` within `1e-3 mm`, `geometry_audit.passed == True`. Same part at `970.5 × 470.0 mm` MUST be flagged oversize in Pre-Flight (`can_solve == False`) and never silently placed.

### Case (b) — Part-in-Hole Nesting Regression (`small I` inside `O`)
- **Setup:** Sheet sized for one `300 mm` `O` + margin (`340 × 350 mm`, `margin_mm = 15.0`), `1 × O (300 mm)` + `1 × I (80 mm)`, `clearance_mm = 8.0` (`8.1 mm` to solver), rotations `[0, 180]`.
- **Expected:** `placed_count == 2`, `sheets_used == 1`, `0.005 mm` `Shapely` audit confirms `I` strictly inside `O`'s hole with `min_euclidean_distance_mm >= 8.0`, and `safety_alerts` emits `loose_waste_ring`.

### Case (c) — Disconnected & Hollow Glyphs (`O`, `i`, `%`) + Sign Phrase
- **Setup:** Extract `O`, `i`, and `%` at `300 mm` Cap Height from Windows Arial Bold or open-licensed DejaVu/Liberation Sans; also parse sign phrase `"SHREE RAM"`.
- **Expected:** `O` has `1` exterior + `1` hole; `i` splits into `2` parts (`char_group_id` linked, `piece_index = 0, 1`); `%` splits into `3` parts; `"SHREE RAM"` auto-counts unique characters (`S:1, H:1, R:2, E:2, A:1, M:1`) and assigns `sign_name = "SHREE RAM"`.

### Case (d) — Inch-Unit DXF Import + Unit Confirmation Gate
- **Setup:** Synthetic DXF with `$INSUNITS = 1` (Inches) and a `10.0 × 5.0` rectangle.
- **Expected:** Importer detects `inch` (`254.0 × 127.0 mm`). `NestJobRequest` with `unit_confirmed = False` MUST fail validation (`422`). Confirming `inch` yields exact `254.0 × 127.0 mm` dimensions.

### Case (e) — Mirrored Arc DXF Entity Handling
- **Setup:** Synthetic DXF with an `ARC` or `LWPOLYLINE` bulge inside an `INSERT` block with `xscale = -1.0` or negative Z extrusion `(0, 0, -1)`.
- **Expected:** Valid positive-area `Shapely` polygon in canonical Y-up coordinates matching expected mirrored bounding box within `0.05 mm`.

### Case (f) — Full-Canvas Background `<rect>` Filtering in SVG
- **Setup:** Synthetic SVG with `viewBox="0 0 1000 500"`, full-canvas `<rect x="0" y="0" width="1000" height="500"/>`, and two nested `<g transform="translate(100, 50) scale(2)">` parts.
- **Expected:** With `filter_background_rect=True`, background `<rect>` is removed with a `repair_log` entry and the 2 transformed `<g>` parts preserve exact group transforms via `svgelements`.

### Case (g) — Self-Intersecting Font Stroke Non-Zero Union Cleanup
- **Setup:** Overlapping / bowtie self-intersecting stroke contour.
- **Expected:** `shapely.unary_union` pipeline produces a valid positive-area `Polygon` (`is_valid == True`).

### Case (h) — Missing Glyph / Indic Script Clean Rejection
- **Setup:** Request text containing an unmapped glyph or Devanagari/Gujarati characters (`"अआ"` / `"કખ"`).
- **Expected:** Raises `UnsupportedScriptError` / `MissingGlyphError` cleanly without broken outlines.

### Case (i) — Round-Trip DXF Re-Read Verification & Hard Export Block
- **Setup:** (1) Valid nested layout with nested part-in-hole (`D1` inside `D0` hole), exported in both smooth and Polyline/Arc modes. (2) Tampered validation state (`overlap_count > 0` or tampered DXF on disk).
- **Expected:**
  - Valid export: `$INSUNITS == 4`, layers exported in strict `D1_INSIDE -> D1_OUTSIDE -> D0_INSIDE -> D0_OUTSIDE` order, `REF_*` layers separated from cutting layers, `ezdxf.readfile` round-trip passes `0.005 mm` check.
  - Tampered / invalid: `dxf_export_allowed == False`, export hard-blocked.

### Case (j) — `test_oversize_part_preflight`
- **Setup:** `3` normal parts (`300 × 300 mm`) + `1` oversize part (`2600 × 400 mm`) on `2440 × 1220 mm` sheet (`margin_mm = 15.0`).
- **Expected:** Pre-Flight (`preflight.py`) catches and blocks the `1` oversize part by `part_id` before invoking `packingsolver` (`status == "preflight_blocked"`), NEVER returning silent `0/4 placed`.

### Case (k) — `test_insufficient_stock_knapsack_fallback`
- **Setup:** `12` parts (`500 × 500 mm`) against stock of only `1` sheet (`2440 × 1220 mm`, `margin_mm = 15.0`).
- **Expected:** `BinPacking` cannot fit all `12`; solver adapter automatically falls back to `Knapsack` mode (`solver_objective == "knapsack_fallback"`), places the maximum feasible subset (`8` parts), sets `status == "partial_knapsack"`, and explicitly lists the `4` unplaced parts + `estimated_extra_full_sheets_needed >= 1`.

### Case (l) — `test_tiny_offcut_empty_bin_dropped`
- **Setup:** Stock includes `1` tiny offcut (`200 × 200 mm`, `use_first=True`) + `1` full sheet (`2440 × 1220 mm`), and parts (`400 × 400 mm`) that cannot fit on the tiny offcut.
- **Expected:** Tiny offcut receives `0` parts, is stripped before counting/ranking/KPIs/export (`offcut_sheets_used == 0`, `total_sheets_used == 1`), and does not appear as an empty sheet in `sheets` or exported DXF.

### Case (m) — `test_offcut_vs_full_sheet_dual_solve`
- **Setup:** Stock includes `1` medium offcut (`1000 × 600 mm`, `use_first=True`, `cost_inr=0`) + full sheets (`2440 × 1220 mm`, `cost_inr=2400`), with a batch of parts that fits onto `1` single full sheet alone (whereas using the offcut first forces `1 offcut + 1 full sheet`).
- **Expected:** Dual solve runs both `with_offcuts` and `full_sheets_only`; 3-tier scorer ranks `full_sheets_only` (`1` new full sheet, `₹2400`, no extra sheet needed) vs `with_offcuts` and returns both candidates cleanly without forcing a 2-sheet waste.

### Case (n) — Grain Axis & CNC Tool-Size Guard Verification
- **Setup:** (1) `plywood_grain` (`[0, 180]`) on a `StockSheet` with `grain_axis = "Y"` and part `grain_angle_deg = 0`. (2) `cnc_router` with `bit_diameter_mm = 6.0` and `clearance_mm = 4.0`, plus a part containing a `4.0 mm` narrow slot.
- **Expected:** (1) Allowed rotations resolve to `[90, 270]`. (2) Pre-Flight hard-blocks `clearance_mm < bit_diameter_mm` (`cnc_clearance_below_bit`) and flags the `4.0 mm` unreachable slot by `part_id`.

---

## Part 2: Windows Benchmark Acceptance Gates (`test_benchmarks.py`)

### Benchmark 1 — 77-Letter Plywood Grain `[0, 180]` Benchmark
- **Workload:** `C:\Windows\Fonts\arialbd.ttf` — `12` copies each of `A, B, L, T, O, V` (`300 mm` Cap Height) + `5` copies of `I` (`80 mm` Cap Height) = `77` parts.
- **Settings:** Sheet `2440 × 1220 mm`, `margin_mm = 15.0`, `grain_axis = "X"`, `plywood_grain` `[0, 180]`, `clearance_mm = 8.0` (`8.1 mm` to solver), `time_limit_sec = 10`.
- **Mandatory Gates:** `sheets_used <= 2`, `placed == 77/77`, `peak_ram < 500 MB`, `0.005 mm` audit `min_euclidean_distance_mm >= 8.0 mm`, `overlap_count == 0`, `boundary_violation_count == 0`, `>= 1` small `I` inside an `O` hole.

### Benchmark 2 — `test_mdf_four_rotation_benchmark` (`[0, 90, 180, 270]`)
- **Workload:** Same `77`-part set (or representative `L/T/V/A/B/O/I` signage batch) under `mdf_plain` (`allowed_rotations_deg = [0, 90, 180, 270]`), sheet `2440 × 1220 mm`, `margin_mm = 15.0`, `clearance_mm = 8.0`, `time_limit_sec = 10`.
- **Mandatory Gates:** `placed == 77/77`, `sheets_used <= 2`, `peak_ram < 500 MB`, `0.005 mm` audit `min_euclidean_distance_mm >= 8.0 mm`, `overlap_count == 0`, `boundary_violation_count == 0`, all placed angles in `{0, 90, 180, 270}`, wall clock `<= 15.0s`.
