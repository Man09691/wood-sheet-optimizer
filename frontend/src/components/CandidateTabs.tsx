import React from "react";
import type {
  CandidateStrategy,
  KpiSummary,
  NestCandidateOption,
  UnplacedPart,
} from "../types/schemas";

interface CandidateTabsProps {
  candidates: NestCandidateOption[];
  selectedStrategy: CandidateStrategy;
  onSelectStrategy: (strategy: CandidateStrategy) => void;
  unplacedParts: UnplacedPart[];
  kpis: KpiSummary;
}

export const CandidateTabs: React.FC<CandidateTabsProps> = ({
  candidates,
  selectedStrategy,
  onSelectStrategy,
  unplacedParts,
  kpis,
}) => {
  const activeCandidate =
    candidates.find((c) => c.strategy === selectedStrategy) || candidates[0];
  const isKnapsack =
    activeCandidate?.solver_objective === "knapsack_fallback" ||
    unplacedParts.length > 0;

  return (
    <div className="flex flex-col gap-2">
      {candidates.length > 1 && (
        <div className="grid grid-cols-2 gap-2">
          {candidates.map((cand) => {
            const active = cand.strategy === selectedStrategy;
            const title =
              cand.strategy === "with_offcuts"
                ? "Option A: With Leftover Offcuts"
                : "Option B: Full Sheets Only";
            return (
              <button
                key={cand.strategy}
                type="button"
                onClick={() => onSelectStrategy(cand.strategy)}
                className={`rounded-lg border p-2.5 text-left text-xs transition ${
                  active
                    ? "border-amber-500 bg-amber-500/10"
                    : "border-slate-800 bg-slate-900 hover:border-slate-700"
                }`}
              >
                <div className="flex items-center justify-between font-bold text-slate-100">
                  <span>{title}</span>
                  {active && (
                    <span className="rounded bg-amber-500 px-1.5 py-0.5 text-[10px] text-slate-950">
                      ACTIVE
                    </span>
                  )}
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-300">
                  <span>
                    New Full: <strong>{cand.kpis.new_full_sheets_used}</strong>
                  </span>
                  <span>
                    Offcuts: <strong>{cand.kpis.offcut_sheets_used}</strong>
                  </span>
                  {cand.kpis.total_cost_inr !== null && (
                    <span>
                      Cost: <strong>&#8377;{cand.kpis.total_cost_inr.toLocaleString()}</strong>
                    </span>
                  )}
                  <span>
                    Offcut:{" "}
                    <strong>
                      {cand.kpis.largest_reusable_offcut_w_mm.toFixed(0)}&times;
                      {cand.kpis.largest_reusable_offcut_h_mm.toFixed(0)} mm
                    </strong>
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {isKnapsack && unplacedParts.length > 0 && (
        <div className="rounded-lg border border-amber-600 bg-amber-950/50 p-3 text-xs text-amber-200">
          <div className="font-bold text-amber-300">
            Insufficient Stock — Knapsack Partial Subset Placed (Est.{" "}
            {kpis.estimated_extra_full_sheets_needed} extra full sheet(s) needed)
          </div>
          <div className="mt-1 flex flex-wrap gap-2 text-[11px]">
            {unplacedParts.map((u) => (
              <span
                key={u.part_id}
                className="rounded border border-amber-700/70 bg-amber-900/50 px-2 py-0.5"
              >
                {u.label}: {u.unplaced_quantity} unplaced
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
