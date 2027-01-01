export type Point2D = [number, number];
export type BBox2D = [number, number, number, number];
export type GrainAxis = "X" | "Y" | "NONE";
export type RotationDeg = 0 | 90 | 180 | 270;

export interface CurveSegment {
  kind: "line" | "quad_bezier" | "cubic_bezier" | "arc";
  start?: Point2D | null;
  end?: Point2D | null;
  ctrl1?: Point2D | null;
  ctrl2?: Point2D | null;
  center?: Point2D | null;
  radius?: number | null;
  start_angle_deg?: number | null;
  end_angle_deg?: number | null;
  ccw?: boolean | null;
}

export interface CurveLoop {
  is_hole: boolean;
  segments: CurveSegment[];
}

export interface StockSheet {
  sheet_id: string;
  name: string;
  width_mm: number;
  height_mm: number;
  quantity: number;
  use_first: boolean;
  grain_axis: GrainAxis;
  cost_inr?: number | null;
}

export type NestDirection = "auto" | "along_x" | "along_y";
export type RotationStepDeg = 180 | 90 | 15;

export interface MachineSettings {
  preset: "cnc_router" | "co2_laser";
  bed_width_mm: number;
  bed_height_mm: number;
  bit_diameter_mm: number;
  extra_clearance_mm?: number | null;
  clearance_mm: number;
  margin_mm: number;
  small_part_threshold_cm2: number;
  nest_direction?: NestDirection;
}

export interface MaterialSettings {
  preset: "plywood_grain" | "mdf_plain" | "locked_zero";
  thickness_mm: number;
  rotation_step_deg?: RotationStepDeg;
  allowed_rotations_deg: number[];
}

export interface NormalizedPart {
  part_id: string;
  label: string;
  source_mode: "font_text" | "dxf" | "svg";
  char_group_id: string | null;
  sign_name: string | null;
  piece_index: number;
  quantity: number;
  grain_angle_deg: RotationDeg;
  width_mm: number;
  height_mm: number;
  area_mm2: number;
  exterior_mm: Point2D[];
  holes_mm: Point2D[][];
  source_curves: CurveLoop[];
  repair_log: string[];
}

export type PreFlightIssueCode =
  | "oversize_part"
  | "sheet_exceeds_bed"
  | "cnc_clearance_below_bit"
  | "grain_rotation_conflict"
  | "open_contour"
  | "unreachable_feature"
  | "missing_glyph"
  | "unit_unconfirmed";

export interface PreFlightIssue {
  code: PreFlightIssueCode;
  severity: "blocker" | "warning";
  part_id: string | null;
  message: string;
}

export interface PreFlightReport {
  can_solve: boolean;
  issues: PreFlightIssue[];
}

export interface NestJobRequest {
  job_name: string;
  machine: MachineSettings;
  material: MaterialSettings;
  stock_sheets: StockSheet[];
  parts: NormalizedPart[];
  time_limit_sec: 5 | 10 | 30;
  unit_confirmed: true;
}

export interface Placement {
  instance_id: string;
  part_id: string;
  label: string;
  sign_name: string | null;
  sheet_index: number;
  x_mm: number;
  y_mm: number;
  angle_deg: number;
  mirror: false;
  containment_depth: number;
  parent_placement_id: string | null;
}

export interface SafetyWarning {
  warning_type:
    | "small_part_vacuum_shift"
    | "loose_waste_ring"
    | "unreachable_internal_corner"
    | "unreachable_hole_or_slot";
  severity: "warning" | "info";
  sheet_index: number;
  instance_id: string | null;
  part_id: string | null;
  message: string;
  metric_value: number | null;
}

export interface ValidationReport {
  passed: boolean;
  dxf_export_allowed: boolean;
  validation_chord_tol_mm: 0.005;
  requested_count: number;
  placed_count: number;
  unplaced_count: number;
  min_euclidean_distance_mm: number | null;
  overlap_count: number;
  boundary_violation_count: number;
  max_overshoot_mm: number;
  rotation_violation_count: number;
  parts_in_holes_count: number;
  diagnostics: string[];
}

export interface SheetResult {
  sheet_index: number;
  stock_sheet_id: string;
  sheet_name: string;
  is_offcut: boolean;
  grain_axis: GrainAxis;
  width_mm: number;
  height_mm: number;
  margin_mm: number;
  used_length_x_mm: number;
  gross_utilization_pct: number;
  net_utilization_pct: number;
  waste_pct: number;
  largest_offcut_x_mm: number;
  largest_offcut_y_mm: number;
  largest_offcut_w_mm: number;
  largest_offcut_h_mm: number;
  placements: Placement[];
}

export interface UnplacedPart {
  part_id: string;
  label: string;
  unplaced_quantity: number;
  reason: string;
}

export interface KpiSummary {
  new_full_sheets_used: number;
  offcut_sheets_used: number;
  total_sheets_used: number;
  gross_utilization_pct: number;
  net_utilization_pct: number;
  waste_pct: number;
  last_sheet_used_length_mm: number;
  largest_reusable_offcut_w_mm: number;
  largest_reusable_offcut_h_mm: number;
  estimated_extra_full_sheets_needed: number;
  total_cost_inr: number | null;
  solve_wall_time_sec: number;
  peak_ram_mb: number;
}

export type CandidateStrategy = "with_offcuts" | "full_sheets_only";

export interface NestCandidateOption {
  strategy: CandidateStrategy;
  solver_objective: "bin_packing" | "knapsack_fallback";
  kpis: KpiSummary;
  sheets: SheetResult[];
  unplaced_parts: UnplacedPart[];
  validation: ValidationReport;
  warnings: SafetyWarning[];
}

export interface NestJobResponse {
  job_id: string;
  status:
    | "completed"
    | "partial_knapsack"
    | "preflight_blocked"
    | "cancelled"
    | "timeout"
    | "memory_limit"
    | "crashed";
  kerf_notice: string;
  cam_disclaimer: string;
  preflight: PreFlightReport;
  selected_strategy: CandidateStrategy;
  candidates: NestCandidateOption[];
  kpis: KpiSummary;
  sheets: SheetResult[];
  unplaced_parts: UnplacedPart[];
  validation: ValidationReport;
  warnings: SafetyWarning[];
}

export interface HealthResponse {
  status: string;
  app: string;
  packingsolver_version: string;
}

export interface FontEntry {
  name: string;
  path: string;
}

export interface TextIngestRequest {
  font_path: string;
  text: string;
  mode: "sign" | "manual";
  cap_height_mm: number;
  stretch_wh_mm?: [number, number] | null;
  quantities?: Record<string, number> | null;
  grain_angle_deg?: RotationDeg;
}

export interface CadImportResult {
  parts: NormalizedPart[];
  detected_unit: "mm" | "cm" | "inch" | "px" | "unknown";
  insunits_code?: number;
  unit_confirmed: boolean;
  bbox_raw?: BBox2D;
  bbox_mm_if_applied?: BBox2D;
  bbox_mm?: BBox2D;
  warnings: string[];
  repair_log: string[];
}

export interface JobPollResponse {
  job_id: string;
  job_status: "running" | "completed" | "cancelled" | "failed";
  previous_valid_job_id: string | null;
  error: string | null;
  result: NestJobResponse | null;
}

export interface SaveOffcutRequest {
  name: string;
  width_mm: number;
  height_mm: number;
  grain_axis: GrainAxis;
  quantity: number;
  cost_inr?: number | null;
}
