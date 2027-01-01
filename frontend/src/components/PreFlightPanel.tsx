import React from "react";
import type { PreFlightReport } from "../types/schemas";

interface PreFlightPanelProps {
  report: PreFlightReport | null;
  loading: boolean;
  onRefresh: () => void;
}

export const PreFlightPanel: React.FC<PreFlightPanelProps> = ({
  report,
  loading,
  onRefresh,
}) => {
  if (!report && !loading) return null;

  const blockers = report?.issues.filter((i) => i.severity === "blocker") || [];
  const warnings = report?.issues.filter((i) => i.severity === "warning") || [];

  if (report && blockers.length === 0 && warnings.length === 0) {
    return (
      <div className="flex items-center justify-between rounded-lg border border-emerald-800/60 bg-emerald-950/30 px-3 py-2 text-xs text-emerald-300">
        <span>
          <strong>Pre-Flight Passed:</strong> All parts fit usable margins, bed size, and CNC tool-size guards.
        </span>
        <button
          type="button"
          onClick={onRefresh}
          className="rounded border border-emerald-700 px-2 py-0.5 text-[11px] hover:bg-emerald-900/40"
        >
          Re-check
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {blockers.length > 0 && (
        <div className="rounded-lg border border-rose-700 bg-rose-950/50 p-3 text-xs text-rose-200">
          <div className="mb-1 font-bold text-rose-300">
            Pre-Flight Blockers ({blockers.length}) — Nesting Blocked
          </div>
          <ul className="list-disc space-y-1 pl-4">
            {blockers.map((b, idx) => (
              <li key={idx}>
                {b.part_id && (
                  <span className="mr-1 rounded bg-rose-900 px-1 py-0.5 font-mono text-[10px]">
                    {b.part_id}
                  </span>
                )}
                {b.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {warnings.length > 0 && (
        <details className="rounded-lg border border-amber-700/70 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
          <summary className="cursor-pointer font-semibold text-amber-300">
            CNC Tool-Accessibility Pre-Flight Warnings ({warnings.length})
          </summary>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11px]">
            {warnings.map((w, idx) => (
              <li key={idx}>
                {w.part_id && (
                  <span className="mr-1 rounded bg-amber-900/70 px-1 py-0.5 font-mono text-[10px]">
                    {w.part_id}
                  </span>
                )}
                {w.message}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
};
