import React, { useState } from "react";
import { AlertTriangle, ChevronDown, ShieldAlert, X } from "lucide-react";
import type { PreFlightReport, SafetyWarning } from "../types/schemas";

interface PreFlightPanelProps {
  report: PreFlightReport | null;
  shopWarnings: SafetyWarning[];
}

export const PreFlightPanel: React.FC<PreFlightPanelProps> = ({
  report,
  shopWarnings,
}) => {
  const [open, setOpen] = useState(false);

  const blockers = report?.issues.filter((i) => i.severity === "blocker") || [];
  const pfWarnings = report?.issues.filter((i) => i.severity === "warning") || [];

  const totalCount = blockers.length + pfWarnings.length + shopWarnings.length;
  if (totalCount === 0) return null;

  const isBlocked = blockers.length > 0;

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold transition ${
          isBlocked
            ? "border-rose-500/60 bg-rose-500/15 text-rose-300 hover:bg-rose-500/25"
            : "border-amber-500/50 bg-amber-500/15 text-amber-300 hover:bg-amber-500/25"
        }`}
      >
        {isBlocked ? (
          <ShieldAlert className="h-3.5 w-3.5" />
        ) : (
          <AlertTriangle className="h-3.5 w-3.5" />
        )}
        <span>
          {blockers.length > 0 && `${blockers.length} Blocker${blockers.length > 1 ? "s" : ""}`}
          {blockers.length > 0 && (pfWarnings.length > 0 || shopWarnings.length > 0) && " · "}
          {pfWarnings.length > 0 && `${pfWarnings.length} Pre-Flight`}
          {pfWarnings.length > 0 && shopWarnings.length > 0 && " · "}
          {shopWarnings.length > 0 && `${shopWarnings.length} Shop Warnings`}
        </span>
        <ChevronDown className={`h-3 w-3 transition ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="absolute right-0 top-9 z-40 w-[430px] max-w-[90vw] rounded-lg border border-[var(--wn-border-strong)] bg-[var(--wn-bg-panel)] p-3 shadow-2xl">
          <div className="mb-2 flex items-center justify-between border-b border-[var(--wn-border)] pb-1.5">
            <span className="text-xs font-bold text-[var(--wn-text)]">
              Pre-Flight &amp; Manufacturing Diagnostics
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded p-0.5 text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="flex max-h-72 flex-col gap-2.5 overflow-y-auto pr-1 text-xs studio-scroll">
            {blockers.length > 0 && (
              <div className="rounded-md border border-rose-500/40 bg-rose-500/10 p-2">
                <div className="mb-1 text-[11px] font-bold text-rose-400">
                  Hard Blockers ({blockers.length}) — Nesting Disabled
                </div>
                <ul className="space-y-1 text-[11px] text-rose-200">
                  {blockers.map((b, i) => (
                    <li key={i}>
                      {b.part_id && (
                        <code className="mr-1 rounded bg-rose-950 px-1 py-0.5 text-[10px]">
                          {b.part_id}
                        </code>
                      )}
                      {b.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {pfWarnings.length > 0 && (
              <div className="rounded-md border border-amber-500/35 bg-amber-500/10 p-2">
                <div className="mb-1 text-[11px] font-bold text-amber-400">
                  CNC Bit Accessibility ({pfWarnings.length})
                </div>
                <ul className="space-y-1 text-[11px] text-[var(--wn-text)]">
                  {pfWarnings.map((w, i) => (
                    <li key={i}>
                      {w.part_id && (
                        <code className="mr-1 rounded bg-[var(--wn-bg-app)] px-1 py-0.5 text-[10px] text-amber-400">
                          {w.part_id}
                        </code>
                      )}
                      {w.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {shopWarnings.length > 0 && (
              <div className="rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] p-2">
                <div className="mb-1 text-[11px] font-bold text-amber-400">
                  Shop-Floor Sheet Alerts ({shopWarnings.length})
                </div>
                <ul className="space-y-1 text-[11px] text-[var(--wn-text-muted)]">
                  {shopWarnings.map((w, i) => (
                    <li key={i}>
                      <span className="mr-1 font-mono text-[10px] text-[var(--wn-text)]">
                        S{w.sheet_index + 1}
                      </span>
                      {w.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
