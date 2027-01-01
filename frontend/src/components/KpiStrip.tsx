import React from "react";
import { CheckCircle2, Clock, ShieldAlert } from "lucide-react";
import type { KpiSummary, ValidationReport } from "../types/schemas";

interface KpiStripProps {
  kpis: KpiSummary | null;
  validation: ValidationReport | null;
  isStale?: boolean;
}

export const KpiStrip: React.FC<KpiStripProps> = ({
  kpis,
  validation,
  isStale = false,
}) => {
  if (!kpis || !validation) {
    return (
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-4 text-[13px] text-[var(--wn-text-muted)]">
        <span className="font-mono text-xs">
          Ready · Configure parts, stock &amp; machine to run 2D nesting
        </span>
        <span className="rounded-full border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-3 py-0.5 font-mono text-xs">
          0.005 mm Verification Armed
        </span>
      </div>
    );
  }

  const ready = validation.dxf_export_allowed;

  return (
    <div className="flex h-11 shrink-0 items-center justify-between gap-3 overflow-x-auto border-b border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-4 text-[13px] studio-scroll">
      <div className="flex items-center gap-3 whitespace-nowrap font-mono tabular-nums">
        <div className="flex items-baseline gap-1.5">
          <span className="text-[11px] uppercase text-[var(--wn-text-subtle)]">Sheets</span>
          <span className="font-semibold text-[var(--wn-text)]">
            {kpis.total_sheets_used}
          </span>
          <span className="text-xs text-[var(--wn-text-muted)]">
            ({kpis.new_full_sheets_used}F/{kpis.offcut_sheets_used}O)
          </span>
        </div>

        <div className="h-4 w-px bg-[var(--wn-border)]" />

        <div className="flex items-baseline gap-1.5">
          <span className="text-[11px] uppercase text-[var(--wn-text-subtle)]">Util</span>
          <span className="font-semibold text-[var(--wn-text)]">
            {kpis.gross_utilization_pct.toFixed(1)}%
          </span>
          <span className="text-xs text-[var(--wn-text-muted)]">
            (Net {kpis.net_utilization_pct.toFixed(1)}% · Waste {kpis.waste_pct.toFixed(1)}%)
          </span>
        </div>

        <div className="h-4 w-px bg-[var(--wn-border)]" />

        <div className="flex items-baseline gap-1.5">
          <span className="text-[11px] uppercase text-[var(--wn-text-subtle)]">Placed</span>
          <span className="font-semibold text-[var(--wn-text)]">
            {validation.placed_count}/{validation.requested_count}
          </span>
          {validation.parts_in_holes_count > 0 && (
            <span className="text-xs text-amber-400">
              ({validation.parts_in_holes_count} in holes)
            </span>
          )}
        </div>

        <div className="h-4 w-px bg-[var(--wn-border)]" />

        <div className="flex items-baseline gap-1.5">
          <span className="text-[11px] uppercase text-[var(--wn-text-subtle)]">Offcut</span>
          <span className="font-semibold text-emerald-400">
            {kpis.largest_reusable_offcut_w_mm.toFixed(0)}&times;
            {kpis.largest_reusable_offcut_h_mm.toFixed(0)}
          </span>
          <span className="text-xs text-[var(--wn-text-muted)]">mm</span>
        </div>

        {kpis.total_cost_inr !== null && (
          <>
            <div className="h-4 w-px bg-[var(--wn-border)]" />
            <div className="flex items-baseline gap-1.5">
              <span className="text-[11px] uppercase text-[var(--wn-text-subtle)]">Cost</span>
              <span className="font-semibold text-[var(--wn-text)]">
                &#8377;{kpis.total_cost_inr.toLocaleString()}
              </span>
            </div>
          </>
        )}

        <div className="h-4 w-px bg-[var(--wn-border)]" />

        <div className="flex items-baseline gap-1.5 text-xs text-[var(--wn-text-muted)]">
          <span>{kpis.solve_wall_time_sec.toFixed(2)}s</span>
          <span>·</span>
          <span>{kpis.peak_ram_mb.toFixed(0)} MB</span>
        </div>
      </div>

      {/* Right Status Pills */}
      <div className="flex shrink-0 items-center gap-2">
        {isStale && (
          <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/50 bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300">
            <Clock className="h-3.5 w-3.5" />
            Previous Run
          </span>
        )}
        <div
          title={
            ready
              ? `Min Euclidean gap: ${validation.min_euclidean_distance_mm?.toFixed(3) ?? "N/A"} mm`
              : validation.diagnostics.join("; ")
          }
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-xs font-semibold tabular-nums ${
            ready
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
              : "border-rose-500/50 bg-rose-500/15 text-rose-400"
          }`}
        >
          {ready ? (
            <CheckCircle2 className="h-3.5 w-3.5" />
          ) : (
            <ShieldAlert className="h-3.5 w-3.5" />
          )}
          <span>
            {ready
              ? `0.005 mm Verified${
                  validation.min_euclidean_distance_mm !== null
                    ? ` (${validation.min_euclidean_distance_mm.toFixed(2)}mm)`
                    : ""
                }`
              : "Blocked"}
          </span>
        </div>
      </div>
    </div>
  );
};
