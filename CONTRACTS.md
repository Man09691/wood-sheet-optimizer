# CONTRACTS.md — The 7 Locked Engineering Contracts & Technical Specifications

Every module and test in **WoodNest** MUST comply with these 7 non-negotiable contracts.

---

## Contract 1 — Canonical Geometry & Immutable Source Curves
1. **Units & Axes:** All internal coordinates are **millimetres (`mm`)** in a right-handed **Y-up** 2D Cartesian plane (`+X` right, `+Y` up).
   - SVG Y-down coordinates (`+Y` down) MUST be flipped (`y_up = max_y - y_down` or `viewBox_height - y_down`) during SVG ingestion before normalization.
2. **Immutable Source Curves:** Every `NormalizedPart` stores:
   - `source_curves`: exact immutable vector primitives (`line`, `quad_bezier`, `cubic_bezier`, `arc`, `polyline`) normalized so the source bounding box starts at `(0.0, 0.0)` (`source_origin = (0.0, 0.0)`).
   - `nesting_polygon`: polygon flattened at `0.05 mm` chord tolerance used exclusively for nesting and validation.
   - `source_curves` are NEVER mutated, simplified, or pre-offset during nesting; `dxf_exporter` transforms `source_curves` directly.
3. **Canonical Placement Transform Order:** A `Placement(x_mm, y_mm, angle_deg, mirror)` ALWAYS transforms a point `p` in `source_curves` or `nesting_polygon` in this exact order:
   1. **Mirror (if `mirror == True`):** reflect across Y-axis about source origin `(0, 0)`: `(x, y) -> (-x, y)`.
   2. **Rotate:** rotate counter-clockwise by `angle_deg` about source origin `(0, 0)`.
   3. **Translate:** shift by `(+x_mm, +y_mm)`.
   - Allowed `angle_deg` values in v1.0 are strictly subsets of `{0.0, 90.0, 180.0, 270.0}` (`mirror=False` for material presets).

---

## Contract 2 — Engine Adapter Isolation (`packingsolver==0.1.1558`)
1. `packingsolver` MUST NOT be imported anywhere outside `backend/engine/solver_adapter.py`.
2. **Verified `packingsolver==0.1.1558` API Rules (inspected on target Windows `.venv`):**
   - `ShapeWithHoles(outer_shape, hole_shapes)` requires **CCW winding (positive signed area)** for BOTH the outer polygon AND every hole polygon (`swh.check() == True`). Note: Shapely `orient(poly, sign=1.0)` gives CCW exterior and CW interiors, so interior rings MUST be reversed to CCW before calling `ir.build_shape(...)`.
   - `builder.set_objective(ir.Objective.BinPacking)` (or `Leftover` mode when optimizing offcuts per verified API).
   - `builder.set_item_item_minimum_spacing(clearance_mm + 0.1)`.
   - `builder.add_bin_type(ir.build_rectangle(0.0, sheet_w, 0.0, sheet_h), copies=sheet_copies, item_bin_minimum_spacing=margin_mm)`.
   - `builder.add_item_type(swh, allowed_rotations=[(a, a, False) for a in allowed_angles], copies=qty)`.
   - `SolutionItem.bl_corner` is the exact `(x_mm, y_mm)` translation applied after rotating `item_shape_orig` around `(0, 0)` by `SolutionItem.angle`. It maps directly 1-to-1 to Canonical `Placement(x_mm=bl_corner.x, y_mm=bl_corner.y, angle_deg=item.angle, mirror=item.mirror)`.
3. **2-Tier Solution Scoring (`scorer.py`):**
   - **Tier 1 (Primary):** Minimize total sheets used; maximize total placed parts count (`placed_count == requested_count` always preferred over partial solutions).
   - **Tier 2 (Secondary):** Minimize **Last-Sheet Used Length** (smallest `max_x` bounding span on the final sheet) / maximize **Largest Free Rectangular Offcut** (`W × H`). Never rank equal-sheet solutions by total solid part utilization % (which is invariant once all parts fit).

---

## Contract 3 — Child Process Safety
1. **Windows Process Isolation:** Every solve executes in a fresh `multiprocessing.get_context("spawn")` child process (`backend/engine/worker.py`).
2. **Single-Solve Queue Lock:** `queue_manager.py` serializes active solves with a lock so an 8 GB laptop never runs concurrent C++ solver trees.
3. **Hard Resource Watchdogs:**
   - **Timeout:** Parent kills child process if wall clock exceeds `time_limit_sec + 5.0` seconds -> raises `SolverTimeoutError`.
   - **Memory:** Child/parent monitors RSS via `psutil` against configured cap (default `2048 MB` safety cap on 8 GB hosts; benchmark target `< 500 MB`) -> terminates and raises `SolverMemoryError`.
   - **Crash:** Non-zero exit code without valid serialized solution -> raises `SolverCrashError`.

---

## Contract 4 — Zero Silent Failures & Hard Export Gate
1. **Quantity Accounting:** `placed_count + unplaced_count == requested_count` is strictly asserted per `item_type` and globally. Unplaced parts are returned explicitly in `NestJobResponse.unplaced_parts`.
2. **Independent Audit (`geometry_audit.py`):** Runs using the `0.05 mm` `nesting_polygon`s (never trusting solver internal checks alone) with `Shapely` `STRtree`:
   - `overlap_count == 0` (no two placed polygons intersect with area > `1e-6 mm²`).
   - `min_euclidean_distance_mm >= clearance_mm - 1e-6` across all pairs on each sheet (including parts nested inside holes).
   - `boundary_violation_count == 0` outside `[margin_mm, sheet_w - margin_mm] × [margin_mm, sheet_h - margin_mm]` (tolerance `1e-6 mm`).
   - Placed angles strictly match allowed preset rotations.
   - `placed_count + unplaced_count == requested_count`.
3. **Hard Export Gate:** If any audit check fails, `ValidationReport.dxf_export_allowed = False` and `/export/dxf` MUST refuse with HTTP `422` and exact diagnostic coordinates.

---

## Contract 5 — Explicit Kerf Compensation & Round-Trip Verification
1. **1:1 Finished Outlines:** Exported DXF geometry represents exact finished part dimensions (`1:1`). WoodNest NEVER offsets cutting contours for kerf; CAM software (e.g., ArtCAM, Aspire, VCarve, RDWorks) applies toolpath kerf/bit compensation. Both the UI and `manifest.json` must display this notice explicitly.
2. **Depth-Based Cut-Order DXF Layers:**
   - Compute nesting containment depth for every closed contour on a sheet (`depth = 0` for outermost contour, `depth = 1` for its hole, `depth = 2` for a part nested inside that hole, etc.).
   - Export deepest contours first (`CUT_DEPTH_N` → ... → `CUT_DEPTH_1` → `CUT_DEPTH_0`) so inner holes and parts-in-holes are always cut before outer perimeters detach from the sheet.
   - Reference layers (NOT cut layers, clearly named and separated):
     - `REF_SHEET_BORDER` — outer stock rectangle (`0..sheet_w × 0..sheet_h`) and usable margin box.
     - `REF_PART_LABELS` — part IDs (`A_01`, `I_03`, etc.) placed at safe interior/centroid labels.
     - `REF_OFFCUT_LINE` — largest reusable rectangular offcut boundary line.
3. **Mandatory Disk Round-Trip Check:** Before returning a `.dxf` file, `dxf_exporter.py` MUST save the DXF to disk, re-open it using `ezdxf.readfile(...)`, reconstruct the cutting contours from `CUT_DEPTH_*` layers, and verify via `Shapely` `STRtree` against the canonical placed parts (`Hausdorff / symmetric difference` fidelity within tolerance, zero overlaps, and `min_distance >= clearance_mm`). On mismatch, delete/block the file and raise an export verification error.

---

## Contract 6 — Tests First (TDD for Geometry)
Automated `pytest` tests MUST be written first and pass for all 9 mandatory cases `(a)`–`(i)` plus the 77-letter Windows benchmark defined in `ACCEPTANCE_TESTS.md`.

---

## Contract 7 — One-Click Native Windows Setup
1. `pyproject.toml` + `requirements.lock` pin `packingsolver==0.1.1558` and all runtime/test dependencies for native Windows Python 3.12+.
2. `start_dev.ps1` launches backend (`uvicorn`) and frontend (`vite`) cleanly on Windows PowerShell without WSL or Docker.

---

## Tolerance Budget & Machine/Material Presets

### Tolerance Budget
| Parameter | Value | Owner | Purpose |
| :--- | :--- | :--- | :--- |
| Curve flattening chord tolerance | `0.05 mm` | `ingestion/` | High-precision polygon approximation for nesting |
| CAD/SVG micro-gap auto-stitch | `0.05 mm` | `ingestion/` | Closes tiny export gaps only (never `0.5 mm`) with repair log |
| Solver spacing compensation | `clearance_mm + 0.1 mm` | `solver_adapter.py` | Compensates for up to two facing `0.05 mm` chords (`2 × 0.05 = 0.1 mm`) |
| Validation numeric epsilon | `1e-6 mm` | `geometry_audit.py` | Floating-point boundary/distance comparison tolerance |

### Machine Presets
| Preset | Default Bit / Beam Dia | Default Part Clearance (`clearance_mm`) | Solver Spacing Passed | Default Edge Margin (`margin_mm`) | Default Small-Part Alert |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cnc_router` | `6.0 mm` (configurable) | `8.0 mm` | `8.1 mm` | `15.0 mm` | `< 300.0 cm²` |
| `co2_laser` | `0.2 mm` (kerf) | `2.5 mm` (2–3 mm range) | `2.6 mm` | `10.0 mm` | Disabled / `0 cm²` (configurable) |

### Material / Grain Presets
| Preset | Allowed Rotations (`angle_deg`) | Mirror Allowed |
| :--- | :--- | :--- |
| `plywood_grain` (Veneered / Pre-lam Plywood) | `[0, 180]` | `False` |
| `mdf_plain` (Plain MDF / Non-directional) | `[0, 90, 180, 270]` | `False` |
| `locked_zero` (Strict orientation lock) | `[0]` | `False` |

### Shop-Floor Safety Alerts (`safety_alerts.py`)
1. **Small-Part Vacuum Shift (CNC):** Triggered when `part.area_cm2 < small_part_threshold_cm2` (default `300.0 cm²` in CNC mode) -> recommend tabs or onion-skin pass.
2. **Loose Waste-Ring (Part-in-Hole):** Triggered whenever a placed part lies inside a hole of another part (`containment_depth >= 2`) -> warn that inner cut piece/ring may shift before outer perimeter finishes; recommend tabs/onion skin.
3. **Unreachable Internal Corner (CNC):** For bit radius `r = bit_diameter_mm / 2`, compute `unreachable = waste_region.buffer(-r).buffer(r)` difference vs `waste_region` (or `part_concave_clearance`) to detect sharp internal corners where material larger than `0.5 mm²` cannot be reached by the round bit (informational alert only; never auto-adds dogbones).
