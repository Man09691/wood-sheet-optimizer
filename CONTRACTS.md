# CONTRACTS.md — The 7 Locked Engineering Contracts & Technical Specifications

Every module and test in **WoodNest** MUST comply with these 7 non-negotiable contracts.

---

## Contract 1 — Canonical Geometry, Grain Axis & Immutable Source Curves
1. **Units & Axes:** All internal coordinates are **millimetres (`mm`)** in a right-handed **Y-up** 2D Cartesian plane (`+X` right, `+Y` up).
   - SVG Y-down coordinates (`+Y` down) MUST be flipped (`y_up = max_y - y_down` or `viewBox_height - y_down`) during SVG ingestion before normalization.
2. **Immutable Source Curves:** Every `NormalizedPart` stores:
   - `source_curves`: exact immutable vector primitives (`line`, `quad_bezier`, `cubic_bezier`, `arc`) normalized so the source bounding box starts at `(0.0, 0.0)`.
   - `nesting_polygon`: polygon flattened at `0.05 mm` chord tolerance for `packingsolver`.
   - `source_curves` are NEVER mutated, simplified, or pre-offset during nesting. Independent validation flattens `source_curves` at **`0.005 mm`** (10× finer), and `dxf_exporter` transforms `source_curves` directly.
3. **Grain Axis Contract:**
   - Every `StockSheet` (full sheets and leftover offcuts) MUST declare `grain_axis`: `"X"` (along width), `"Y"` (along height), or `"NONE"` (non-directional).
   - Every `NormalizedPart` MUST declare `grain_angle_deg` (default `0.0`).
   - When `material.preset == "plywood_grain"`, the `0° / 180°` grain-lock rotations on a sheet are resolved relative to `stock.grain_axis` and `part.grain_angle_deg`:
     - If `stock.grain_axis == "X"`, `allowed = [(0 - part.grain_angle_deg) % 360, (180 - part.grain_angle_deg) % 360]`.
     - If `stock.grain_axis == "Y"`, `allowed = [(90 - part.grain_angle_deg) % 360, (270 - part.grain_angle_deg) % 360]`.
     - If `stock.grain_axis == "NONE"`, all `[0, 90, 180, 270]` are valid unless locked.
4. **Canonical Placement Transform Order:** A `Placement(x_mm, y_mm, angle_deg, mirror)` ALWAYS transforms a point `p` in `source_curves` or `nesting_polygon` in this exact order:
   1. **Mirror (if `mirror == True`):** reflect across Y-axis about source origin `(0, 0)`: `(x, y) -> (-x, y)`.
   2. **Rotate:** rotate counter-clockwise by `angle_deg` about source origin `(0, 0)`.
   3. **Translate:** shift by `(+x_mm, +y_mm)`.
   - Allowed `angle_deg` values in v1.1 are `{0, 180}` for Plywood grain lock, `{0, 90, 180, 270}` (default) or `15°` steps (`0, 15, ..., 345`) on Plain MDF / `grain_axis="NONE"` (`mirror=False`). Hardware benchmark confirmed `5°` (72 angles) adds 3× branching with zero yield improvement over `15°`, so fine rotation steps are capped at `15°`.

---

## Contract 2 — Engine Adapter Isolation & Multi-Stock Behavior (`packingsolver==0.1.1558`)
1. `packingsolver` MUST NOT be imported anywhere outside `backend/engine/solver_adapter.py`.
2. **Verified `packingsolver==0.1.1558` API Rules (inspected on target Windows `.venv`):**
   - `ShapeWithHoles(outer_shape, hole_shapes)` requires **CCW winding (positive signed area)** for BOTH the outer polygon AND every hole polygon (`swh.check() == True`). Interior rings from Shapely `orient(poly, sign=1.0)` MUST be reversed to CCW before calling `ir.build_shape(...)`.
   - `builder.set_item_item_minimum_spacing(clearance_mm + 0.1)`.
   - `builder.add_bin_type(ir.build_rectangle(0.0, sheet_w, 0.0, sheet_h), copies=sheet_copies, item_bin_minimum_spacing=margin_mm)`.
   - `builder.add_item_type(swh, allowed_rotations=[(a, a, False) for a in resolved_angles], copies=qty)`.
   - `SolutionItem.bl_corner` is the exact `(x_mm, y_mm)` translation applied after rotating `item_shape_orig` around `(0, 0)` by `SolutionItem.angle`, mapping 1-to-1 to Canonical `Placement(x_mm=bl_corner.x, y_mm=bl_corner.y, angle_deg=item.angle, mirror=item.mirror)`.
3. **Mandatory Edge-Case Protections in `preflight.py` & `solver_adapter.py`:**
   - **Pre-Flight Oversize Check:** `packingsolver==0.1.1558` silently returns `0/N placed` if even 1 part exceeds usable bin dimensions. Before solving, verify every part fits inside at least one enabled stock sheet's usable area `[sheet_w - 2*margin, sheet_h - 2*margin]` at its resolved allowed rotations. Block & flag oversize parts in the Pre-Flight screen before solving.
   - **Insufficient Stock → Knapsack Fallback:** `packingsolver` silently returns `0/N placed` in `BinPacking` mode when total parts exceed available sheets. If `BinPacking` returns infeasible / `0` placed (after passing Pre-Flight), automatically re-run with `ir.Objective.Knapsack` to pack the maximum feasible subset, then report exact unplaced parts + estimated extra full sheets needed.
   - **Empty Bin Stripping:** Always filter/drop bins containing `0` placed items (e.g., offcuts too small for any part) before counting sheets, ranking, KPI calculation, or exporting.
   - **Offcut vs. Full-Sheet Dual Solve:** Listing `use_first` offcuts first can cause `packingsolver` to consume both an offcut and a full sheet when 1 full sheet alone suffices. Whenever `use_first` offcuts are present, execute both **(a) With Offcuts** and **(b) Full Sheets Only** and return both options for user comparison/selection.
   - **Nest Direction (`auto` / `along_x` / `along_y`):** `along_x` uses `BinPackingWithLeftovers(LeftoverMode.Left)` to maximize a tall right-hand offcut; `along_y` uses `BinPackingWithLeftovers(LeftoverMode.Bottom)` to maximize a wide top offcut; `auto` evaluates both and selects the 3-tier winner.
   - **Post-Solve Hole-Filler & Last-Sheet Compactor (`post_optimizer.py`):** After `packingsolver` returns and before `validator.py` runs, test relocating small last-sheet parts into unused holes (`O`, `B`, hollow CAD) on earlier sheets (strictly verified against `0.005 mm` curves and `clearance_mm`), drop emptied sheets, and re-compact the last sheet if parts moved off it.
4. **3-Tier Solution Ranking (`scorer.py`):**
   - **Tier 1:** Fewest **NEW full sheets** consumed (and maximum placed parts count).
   - **Tier 2:** Lowest total material cost (`₹`, summing `cost_inr` of used non-empty sheets).
   - **Tier 3:** Smallest **Last-Sheet Used Length** (`max_x` bounding span on the final sheet) / largest **Free Rectangular Offcut** (`W × H`). Never rank equal-sheet solutions by total solid utilization %.

---

## Contract 3 — Child Process Safety & Localhost Security
1. **Windows Spawn & Frozen Safety:** Every solve runs inside an isolated `multiprocessing.get_context("spawn")` child process (`backend/engine/worker.py`). `backend/main.py` and worker entrypoints MUST call `multiprocessing.freeze_support()` under `if __name__ == "__main__":` / app startup.
2. **Single-Solve Queue Lock & Safe Cancel:** `queue_manager.py` serializes active solves. Triggering **Cancel** cleanly terminates the child process (`terminate()` -> `kill()` fallback), cleans up temporary state, and preserves the previous valid layout in the UI.
3. **Hard Resource Watchdogs:**
   - **Timeout:** Kill child if wall clock > `time_limit_sec + 5.0`s -> `SolverTimeoutError`.
   - **Memory:** Monitor RSS via `psutil` against configured cap (`2048 MB` safety limit; `< 500 MB` benchmark gate) -> `SolverMemoryError`.
   - **Crash:** Non-zero exit code without valid result -> `SolverCrashError`.
4. **Local Security & Font Licensing:**
   - FastAPI binds strictly to `127.0.0.1` and requires a generated **per-session auth token** (`X-WoodNest-Token`) on API calls.
   - Never bundle copyrighted fonts; read Windows installed fonts at runtime and ship only open-licensed fonts (e.g., DejaVu / Liberation) in `fonts/`.

---

## Contract 4 — Zero Silent Failures, `0.005 mm` Audit & CNC Tool-Size Guard
1. **Quantity Accounting:** `placed_count + unplaced_count == requested_count` strictly asserted per `part_id` and globally. Unplaced parts are always surfaced explicitly.
2. **Hard CNC Tool-Size Guard (`preflight.py`):**
   - In `cnc_router` mode, **hard-block** any requested `clearance_mm < bit_diameter_mm` (cannot pass a bit wider than the gap).
   - Per-part bit-radius accessibility check (`r = bit_diameter_mm / 2`): detect unreachable holes, narrow slots (`width < bit_diameter_mm`), or sharp internal corners (`part.buffer(-r).buffer(r)` vs `part`, and `hole` / concave pocket morphology) and report them explicitly by `part_id` in Pre-Flight & `SafetyWarning`s.
3. **Independent `0.005 mm` Audit (`geometry_audit.py`):**
   - Flatten immutable `source_curves` at **`0.005 mm`** chord tolerance (10× finer than the `0.05 mm` nesting polygons) so curved chord intrusion cannot be hidden.
   - Build `Shapely` `STRtree` per non-empty sheet and assert:
     - `overlap_count == 0` (intersection area `<= 1e-6 mm²`).
     - `min_euclidean_distance_mm >= clearance_mm - 1e-6` across all pairs (including parts inside holes).
     - `boundary_violation_count == 0` outside `[margin_mm, sheet_w - margin_mm] × [margin_mm, sheet_h - margin_mm]`.
     - Placed angles match resolved allowed preset rotations for that sheet's `grain_axis`.
     - `placed_count + unplaced_count == requested_count`.
4. **Hard Export Gate:** If any audit check fails, `ValidationReport.dxf_export_allowed = False` and `/export/dxf` MUST refuse with HTTP `422` and exact diagnostic coordinates.

---

## Contract 5 — Explicit Kerf, CAM-Grade Cut-Order DXF & Round-Trip Verification
1. **1:1 Finished Outlines & `$INSUNITS`:** Exported DXF sets `$INSUNITS = 4` (millimetres) and contains exact `1:1` finished part outlines (CAM applies toolpath kerf/bit compensation).
2. **Inside/Outside + Depth Cut-Order Layers:**
   Compute containment depth `d` for every closed contour on each sheet (`d = 0` for outermost placed part perimeter; `d = 1` for a part nested inside a `d = 0` hole; etc.). Export layers in strict cut order:
   `D{n}_INSIDE` → `D{n}_OUTSIDE` → ... → `D1_INSIDE` → `D1_OUTSIDE` → `D0_INSIDE` → `D0_OUTSIDE`
   - `D{k}_INSIDE`: interior hole contours belonging to parts at nesting depth `k`.
   - `D{k}_OUTSIDE`: exterior perimeter contours belonging to parts at nesting depth `k`.
   - Non-cutting reference layers (kept strictly OFF cutting layers):
     - `REF_SHEET_BORDER` — stock rectangle (`0..sheet_w × 0..sheet_h`) and usable margin box.
     - `REF_PART_LABELS` — `part_id` / `label` / `sign_name` text annotations.
     - `REF_OFFCUT_LINE` — largest reusable rectangular offcut cutline.
3. **CAM Compatibility Export Modes:**
   - **Smooth Mode:** Preserves exact DXF `ARC` / `SPLINE` / `LWPOLYLINE` primitives from `source_curves`.
   - **Polyline/Arc Compatibility Mode:** Converts splines/curves to `LWPOLYLINE` / `ARC` segments (`0.005 mm` chord tolerance) for CAM tools (VCarve, LightBurn, RDWorks) that mishandle DXF splines.
4. **Mandatory Disk Round-Trip Check + Shop Disclaimer:**
   Before returning any `.dxf`, `dxf_exporter.py` MUST write it to disk, re-read it via `ezdxf.readfile(...)`, reconstruct all `D*_{INSIDE,OUTSIDE}` contours, and verify via `Shapely` `STRtree` against the `0.005 mm` source geometry (`min_distance >= clearance_mm`, zero overlaps, bounding fidelity). **Disclaimer:** `ezdxf` round-trip verifies geometry math only; operators must perform an actual CAM import check + air cut / scrap test cut before production.

---

## Contract 6 — Tests First (TDD for Geometry & Solver Edge Cases)
Automated `pytest` tests MUST exist and pass for all **14 mandatory cases** plus the **2 Windows benchmarks** defined in `ACCEPTANCE_TESTS.md`.

---

## Contract 7 — One-Click Native Windows Setup
1. `pyproject.toml` + `requirements.lock` pin `packingsolver==0.1.1558` and all runtime/test dependencies for native Windows Python 3.12+.
2. `wheels/WHEEL_MANIFEST.json` records the exact `packingsolver==0.1.1558` wheel filename and SHA256 digest.
3. `start_dev.ps1` launches backend (`uvicorn` on `127.0.0.1` with session token) and frontend (`vite`) cleanly without WSL or Docker.

---

## Tolerance Budget & Machine/Material Presets

### Tolerance Budget
| Parameter | Value | Owner | Purpose |
| :--- | :--- | :--- | :--- |
| Nesting curve flattening | `0.05 mm` | `ingestion/` | Fast polygon representation for `packingsolver` |
| Solver spacing compensation | `clearance_mm + 0.1 mm` | `solver_adapter.py` | Compensates for up to two facing `0.05 mm` chords |
| Independent validation flattening | `0.005 mm` | `geometry_audit.py` | 10× finer real-gap measurement against immutable curves |
| CAD/SVG micro-gap auto-stitch | `0.05 mm` (default) | `ingestion/` | Closes tiny export gaps only; user may explicitly opt into `0.2 mm` / `0.5 mm` join recovery with repair log |
| Validation numeric epsilon | `1e-6 mm` | `geometry_audit.py` | Floating-point comparison tolerance |

### Machine Presets
| Preset | Default Bit / Beam Dia | Default Clearance | Solver Spacing | Default Edge Margin | Hard Guard | Small-Part Alert |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `cnc_router` | `6.0 mm` | `8.0 mm` | `8.1 mm` | `15.0 mm` | `clearance >= bit_diameter_mm` | `< 300.0 cm²` |
| `co2_laser` | `0.2 mm` (kerf) | `2.5 mm` | `2.6 mm` | `10.0 mm` | `clearance >= 0.0 mm` | Disabled (`0 cm²`) |

### Material / Grain Presets
| Preset | Base Allowed Rotations | Grain Resolution | Mirror |
| :--- | :--- | :--- | :--- |
| `plywood_grain` | `[0, 180]` | Resolved vs `stock.grain_axis` (`X`/`Y`/`NONE`) & `part.grain_angle_deg` | `False` |
| `mdf_plain` | `[0, 90, 180, 270]` | Directionless (`4`-rotation nesting) | `False` |
| `locked_zero` | `[0]` | Strictly locked relative to `stock.grain_axis` | `False` |
