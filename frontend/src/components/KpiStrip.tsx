import React from "react";
import type { KpiSummary, ValidationReport } from "../types/schemas";

interface KpiStripProps {
  kpis: KpiSummary;
  validation: ValidationReport;
}

export const KpiStrip: React.FC<KpiStripProps> = ({ kpis, validation }) => {
  const ready = validation.dxf_export_allowed;

  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-6">
      <div className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2">
        <div className="text-[10px] uppercase text-slate-400">Sheets Used</div>
        <div className="text-base font-bold text-white">
          {kpis.total_sheets_used}
        </div>
        <div className="text-[10px] text-slate-400">
          Full: {kpis.new_full_sheets_used} · Offcut: {kpis.offcut_sheets_used}
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2">
        <div className="text-[10px] uppercase text-slate-400">Utilization</div>
        <div className="text-base font-bold text-white">
          {kpis.gross_utilization_pct.toFixed(1)}%
        </div>
        <div className="text-[10px] text-slate-400">
          Net: {kpis.net_utilization_pct.toFixed(1)}% · Waste: {kpis.waste_pct.toFixed(1)}%
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2">
        <div className="text-[10px] uppercase text-slate-400">Parts Placed</div>
        <div className="text-base font-bold text-white">
          {validation.placed_count} / {validation.requested_count}
        </div>
        <div className="text-[10px] text-slate-400">
          In holes: {validation.parts_in_holes_count}
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2">
        <div className="text-[10px] uppercase text-slate-400">Largest Offcut</div>
        <div className="text-base font-bold text-emerald-300">
          {kpis.largest_reusable_offcut_w_mm.toFixed(0)} &times;{" "}
          {kpis.largest_reusable_offcut_h_mm.toFixed(0)}
        </div>
        <div className="text-[10px] text-slate-400">mm usable</div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900 px-3 py-2">
        <div className="text-[10px] uppercase text-slate-400">Cost / Perf</div>
        <div className="text-base font-bold text-white">
          {kpis.total_cost_inr !== null
            ? `₹${kpis.total_cost_inr.toLocaleString()}`
            : `${kpis.solve_wall_time_sec.toFixed(1)}s`}
        </div>
        <div className="text-[10px] text-slate-400">
          {kpis.solve_wall_time_sec.toFixed(2)}s · {kpis.peak_ram_mb.toFixed(0)} MB
        </div>
      </div>

      <div
        title={
          ready
            ? `Min real gap: ${validation.min_euclidean_distance_mm?.toFixed(3) ?? "N/A"} mm`
            : validation.diagnostics.join("; ")
        }
        className={`rounded-lg border px-3 py-2 ${
          ready
            ? "border-emerald-700 bg-emerald-950/50"
            : "border-rose-700 bg-rose-950/50"
        }`}
      >
        <div className="text-[10px] uppercase text-slate-300">
          0.005 mm Audit
        </div>
        <div
          className={`text-sm font-bold ${
            ready ? "text-emerald-300" : "text-rose-300"
          }`}
        >
          {ready ? "Verified — Export Ready" : "Export Blocked"}
        </div>
        <div className="text-[10px] text-slate-300">
          Gap:{" "}
          {validation.min_euclidean_distance_mm !== null
            ? `${validation.min_euclidean_distance_mm.toFixed(2)} mm`
            : "—"}
        </div>
      </div>
    </div>
  );
};
