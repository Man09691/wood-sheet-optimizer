"""Canonical Pydantic v2 models for WoodNest MVP v1.0 (1:1 with SCHEMAS.json)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator
from shapely.geometry import Polygon as ShapelyPolygon

Point2D = tuple[float, float]
BBox2D = tuple[float, float, float, float]


class CurveSegment(BaseModel):
    """Immutable 2D curve primitive in millimetres, Y-up."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["line", "quad_bezier", "cubic_bezier", "arc"]
    start: Point2D | None = None
    end: Point2D | None = None
    ctrl1: Point2D | None = None
    ctrl2: Point2D | None = None
    center: Point2D | None = None
    radius: float | None = Field(default=None, gt=0.0)
    start_angle_deg: float | None = None
    end_angle_deg: float | None = None
    ccw: bool | None = None


class CurveLoop(BaseModel):
    """Closed contour loop composed of immutable CurveSegments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_hole: bool
    segments: tuple[CurveSegment, ...] = Field(min_length=1)


class PolygonData(BaseModel):
    """Flattened polygon representation (exterior + holes) in mm, Y-up."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chord_tol_mm: float = Field(gt=0.0)
    exterior_mm: tuple[Point2D, ...] = Field(min_length=3)
    holes_mm: tuple[tuple[Point2D, ...], ...] = ()

    def to_shapely(self) -> ShapelyPolygon:
        """Return a Shapely Polygon with exterior and interior hole rings."""
        return ShapelyPolygon(self.exterior_mm, list(self.holes_mm))

    @property
    def area_mm2(self) -> float:
        return float(self.to_shapely().area)

    @property
    def bbox_mm(self) -> BBox2D:
        minx, miny, maxx, maxy = self.to_shapely().bounds
        return (float(minx), float(miny), float(maxx), float(maxy))


class StockSheet(BaseModel):
    """Stock sheet or leftover offcut with explicit grain axis."""

    model_config = ConfigDict(extra="forbid")

    sheet_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    width_mm: float = Field(gt=0.0)
    height_mm: float = Field(gt=0.0)
    quantity: int = Field(ge=1)
    use_first: bool = False
    grain_axis: Literal["X", "Y", "NONE"] = "X"
    cost_inr: float | None = Field(default=None, ge=0.0)


class MachineSettings(BaseModel):
    """Machine bed bounds, tool diameter, clearance, edge margin, and nest direction settings."""

    model_config = ConfigDict(extra="forbid")

    preset: Literal["cnc_router", "co2_laser"]
    bed_width_mm: float = Field(gt=0.0)
    bed_height_mm: float = Field(gt=0.0)
    bit_diameter_mm: float = Field(ge=0.0)
    extra_clearance_mm: float | None = Field(default=None, ge=0.0)
    clearance_mm: float = Field(default=0.0, ge=0.0)
    margin_mm: float = Field(ge=0.0)
    small_part_threshold_cm2: float = Field(ge=0.0)
    nest_direction: Literal["auto", "along_x", "along_y"] = "auto"

    @model_validator(mode="after")
    def _sync_clearance_formula(self) -> "MachineSettings":
        if "clearance_mm" not in self.model_fields_set and self.extra_clearance_mm is not None:
            self.clearance_mm = round(self.bit_diameter_mm + self.extra_clearance_mm, 4)
        elif self.extra_clearance_mm is None:
            self.extra_clearance_mm = round(max(0.0, self.clearance_mm - self.bit_diameter_mm), 4)
        return self


MachineConfig = MachineSettings


class MaterialSettings(BaseModel):
    """Material thickness, grain preset, and rotation steps."""

    model_config = ConfigDict(extra="forbid")

    preset: Literal["plywood_grain", "mdf_plain", "locked_zero"]
    thickness_mm: float = Field(gt=0.0)
    rotation_step_deg: Literal[180, 90, 15] = 90
    allowed_rotations_deg: list[int] = Field(min_length=1)

    @field_validator("allowed_rotations_deg")
    @classmethod
    def _validate_angles(cls, vals: list[int]) -> list[int]:
        out: list[int] = []
        for v in vals:
            ang = int(v) % 360
            if ang % 15 != 0:
                raise ValueError(f"Allowed rotation {v} must be a multiple of 15 degrees.")
            out.append(ang)
        return out


class NormalizedPart(BaseModel):
    """Canonical part normalized to mm Y-up with source bbox origin at (0, 0)."""

    model_config = ConfigDict(extra="forbid")

    part_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    source_mode: Literal["font_text", "dxf", "svg"]
    char_group_id: str | None = None
    sign_name: str | None = None
    piece_index: int = Field(ge=0)
    quantity: int = Field(ge=1)
    grain_angle_deg: Literal[0, 90, 180, 270] = 0
    width_mm: float = Field(gt=0.0)
    height_mm: float = Field(gt=0.0)
    area_mm2: float = Field(gt=0.0)
    exterior_mm: list[Point2D] = Field(min_length=3)
    holes_mm: list[list[Point2D]] = Field(default_factory=list)
    source_curves: list[CurveLoop] = Field(min_length=1)
    repair_log: list[str] = Field(default_factory=list)

    _validation_polygon_cache: PolygonData | None = PrivateAttr(default=None)

    def set_validation_polygon(self, poly_data: PolygonData) -> None:
        """Attach precomputed 0.005 mm validation polygon."""
        self._validation_polygon_cache = poly_data

    @property
    def nesting_polygon(self) -> PolygonData:
        """0.05 mm flattened polygon used by packingsolver."""
        return PolygonData(
            chord_tol_mm=0.05,
            exterior_mm=tuple(self.exterior_mm),
            holes_mm=tuple(tuple(h) for h in self.holes_mm),
        )

    @property
    def validation_polygon(self) -> PolygonData:
        """0.005 mm flattened polygon derived from immutable source_curves."""
        if self._validation_polygon_cache is None:
            from backend.geometry.curves import flatten_curve_loops_to_polygon

            poly = flatten_curve_loops_to_polygon(self.source_curves, chord_tol_mm=0.005)
            self._validation_polygon_cache = PolygonData(
                chord_tol_mm=0.005,
                exterior_mm=tuple((float(x), float(y)) for x, y in poly.exterior.coords[:-1]),
                holes_mm=tuple(
                    tuple((float(x), float(y)) for x, y in ring.coords[:-1])
                    for ring in poly.interiors
                ),
            )
        return self._validation_polygon_cache

    @property
    def group_id(self) -> str | None:
        return self.char_group_id

    @property
    def holes(self) -> list[list[Point2D]]:
        return self.holes_mm

    @property
    def solid_area_mm2(self) -> float:
        return self.area_mm2

    @property
    def bbox_mm(self) -> BBox2D:
        return (0.0, 0.0, self.width_mm, self.height_mm)


class PreFlightIssue(BaseModel):
    """Pre-flight blocker or warning detected before solving."""

    model_config = ConfigDict(extra="forbid")

    code: Literal[
        "oversize_part",
        "sheet_exceeds_bed",
        "cnc_clearance_below_bit",
        "grain_rotation_conflict",
        "open_contour",
        "unreachable_feature",
        "missing_glyph",
        "unit_unconfirmed",
    ]
    severity: Literal["blocker", "warning"]
    part_id: str | None = None
    message: str = Field(min_length=1)


class PreFlightReport(BaseModel):
    """Aggregate pre-flight report gating solver execution."""

    model_config = ConfigDict(extra="forbid")

    can_solve: bool
    issues: list[PreFlightIssue] = Field(default_factory=list)


class NestJobRequest(BaseModel):
    """Complete nesting job request payload."""

    model_config = ConfigDict(extra="forbid")

    job_name: str = Field(min_length=1)
    machine: MachineSettings
    material: MaterialSettings
    stock_sheets: list[StockSheet] = Field(min_length=1)
    parts: list[NormalizedPart] = Field(min_length=1)
    time_limit_sec: Literal[5, 10, 30]
    unit_confirmed: Literal[True]


class Placement(BaseModel):
    """Canonical part placement: (1) mirror -> (2) rotate(origin) -> (3) translate."""

    model_config = ConfigDict(extra="forbid")

    instance_id: str = Field(min_length=1)
    part_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    sign_name: str | None = None
    sheet_index: int = Field(ge=0)
    x_mm: float
    y_mm: float
    angle_deg: float
    mirror: Literal[False] = False
    containment_depth: int = Field(ge=0)
    parent_placement_id: str | None = None

    @field_validator("angle_deg")
    @classmethod
    def _validate_angle(cls, v: float) -> float:
        ang = round(float(v)) % 360
        if abs(float(v) - round(float(v))) > 1e-4 or ang % 15 != 0:
            raise ValueError(f"Placement angle_deg {v} must be a 15-degree multiple.")
        return float(ang)

    @property
    def depth(self) -> int:
        return self.containment_depth


class SafetyWarning(BaseModel):
    """Non-blocking shop-floor manufacturing alert."""

    model_config = ConfigDict(extra="forbid")

    warning_type: Literal[
        "small_part_vacuum_shift",
        "loose_waste_ring",
        "unreachable_internal_corner",
        "unreachable_hole_or_slot",
    ]
    severity: Literal["warning", "info"]
    sheet_index: int = Field(ge=0)
    instance_id: str | None = None
    part_id: str | None = None
    message: str = Field(min_length=1)
    metric_value: float | None = None


class ValidationReport(BaseModel):
    """Independent 0.005 mm Shapely + STRtree audit report."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    dxf_export_allowed: bool
    validation_chord_tol_mm: Literal[0.005] = 0.005
    requested_count: int = Field(ge=0)
    placed_count: int = Field(ge=0)
    unplaced_count: int = Field(ge=0)
    min_euclidean_distance_mm: float | None = None
    overlap_count: int = Field(ge=0)
    boundary_violation_count: int = Field(ge=0)
    max_overshoot_mm: float = Field(default=0.0, ge=0.0)
    rotation_violation_count: int = Field(ge=0)
    parts_in_holes_count: int = Field(default=0, ge=0)
    diagnostics: list[str] = Field(default_factory=list)

    @property
    def export_allowed(self) -> bool:
        return self.dxf_export_allowed

    @property
    def min_real_gap_mm(self) -> float | None:
        return self.min_euclidean_distance_mm

    @property
    def boundary_violations(self) -> int:
        return self.boundary_violation_count

    @property
    def parts_in_holes(self) -> int:
        return self.parts_in_holes_count


class SheetResult(BaseModel):
    """Non-empty nested sheet result."""

    model_config = ConfigDict(extra="forbid")

    sheet_index: int = Field(ge=0)
    stock_sheet_id: str
    sheet_name: str
    is_offcut: bool
    grain_axis: Literal["X", "Y", "NONE"]
    width_mm: float
    height_mm: float
    margin_mm: float
    used_length_x_mm: float
    gross_utilization_pct: float
    net_utilization_pct: float
    waste_pct: float
    largest_offcut_x_mm: float = 0.0
    largest_offcut_y_mm: float = 0.0
    largest_offcut_w_mm: float
    largest_offcut_h_mm: float
    placements: list[Placement] = Field(default_factory=list)


class UnplacedPart(BaseModel):
    """Explicitly tracked unplaced part."""

    model_config = ConfigDict(extra="forbid")

    part_id: str
    label: str
    unplaced_quantity: int = Field(ge=1)
    reason: str


class KpiSummary(BaseModel):
    """Job-level yield, offcut, cost, and performance metrics."""

    model_config = ConfigDict(extra="forbid")

    new_full_sheets_used: int = Field(ge=0)
    offcut_sheets_used: int = Field(ge=0)
    total_sheets_used: int = Field(ge=0)
    gross_utilization_pct: float
    net_utilization_pct: float
    waste_pct: float
    last_sheet_used_length_mm: float
    largest_reusable_offcut_w_mm: float
    largest_reusable_offcut_h_mm: float
    estimated_extra_full_sheets_needed: int = Field(ge=0)
    total_cost_inr: float | None = None
    solve_wall_time_sec: float
    peak_ram_mb: float


class NestCandidateOption(BaseModel):
    """One candidate strategy in dual offcut vs full-sheet solving."""

    model_config = ConfigDict(extra="forbid")

    strategy: Literal["with_offcuts", "full_sheets_only"]
    solver_objective: Literal["bin_packing", "knapsack_fallback"]
    kpis: KpiSummary
    sheets: list[SheetResult] = Field(default_factory=list)
    unplaced_parts: list[UnplacedPart] = Field(default_factory=list)
    validation: ValidationReport
    warnings: list[SafetyWarning] = Field(default_factory=list)


class NestJobResponse(BaseModel):
    """Complete nesting response payload."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1)
    status: Literal[
        "completed",
        "partial_knapsack",
        "preflight_blocked",
        "cancelled",
        "timeout",
        "memory_limit",
        "crashed",
    ]
    kerf_notice: str
    cam_disclaimer: str
    preflight: PreFlightReport
    selected_strategy: Literal["with_offcuts", "full_sheets_only"]
    candidates: list[NestCandidateOption] = Field(default_factory=list)
    kpis: KpiSummary
    sheets: list[SheetResult] = Field(default_factory=list)
    unplaced_parts: list[UnplacedPart] = Field(default_factory=list)
    validation: ValidationReport
    warnings: list[SafetyWarning] = Field(default_factory=list)
