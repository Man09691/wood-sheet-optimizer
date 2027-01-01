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

  if (candidates.length <= 1 && !isKnapsack) return null;

  return (
    <div className="flex flex-wrap items-center gap-2">
      {candidates.length > 1 && (
        <div className="inline-flex rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-0.5 text-xs">
          {candidates.map((cand) => {
            const active = cand.strategy === selectedStrategy;
            const label =
              cand.strategy === "with_offcuts" ? "With Offcuts" : "Full Sheets Only";
            const costStr =
              cand.kpis.total_cost_inr !== null
                ? ` · ₹${cand.kpis.total_cost_inr.toLocaleString()}`
                : "";
            return (
              <button
                key={cand.strategy}
                type="button"
                onClick={() => onSelectStrategy(cand.strategy)}
                className={`rounded px-2.5 py-1 font-medium transition ${
                  active
                    ? "bg-amber-500 text-slate-950"
                    : "text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
                }`}
              >
                {label}{" "}
                <span className="font-mono text-[11px] opacity-85">
                  ({cand.kpis.new_full_sheets_used}F+{cand.kpis.offcut_sheets_used}O{costStr})
                </span>
              </button>
            );
          })}
        </div>
      )}

      {isKnapsack && unplacedParts.length > 0 && (
        <div className="inline-flex flex-wrap items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-xs text-amber-300">
          <span className="font-semibold">
            Knapsack Partial ({unplacedParts.reduce((s, u) => s + u.unplaced_quantity, 0)} unplaced · Est. +{kpis.estimated_extra_full_sheets_needed} full sheet)
          </span>
          {unplacedParts.slice(0, 4).map((u) => (
            <span
              key={u.part_id}
              className="rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-[11px]"
            >
              {u.label}&times;{u.unplaced_quantity}
            </span>
          ))}
        </div>
      )}
    </div>
  );
};
