import React from "react";
import { Plus, Trash2 } from "lucide-react";
import type { GrainAxis, StockSheet } from "../types/schemas";

interface StockPanelProps {
  sheets: StockSheet[];
  onChangeSheets: (sheets: StockSheet[]) => void;
}

export const StockPanel: React.FC<StockPanelProps> = ({
  sheets,
  onChangeSheets,
}) => {
  const updateAt = (idx: number, patch: Partial<StockSheet>) => {
    onChangeSheets(sheets.map((s, i) => (i === idx ? { ...s, ...patch } : s)));
  };

  const addFullSheet = () => {
    onChangeSheets([
      ...sheets,
      {
        sheet_id: `sheet_${Date.now().toString(36)}`,
        name: "Full Sheet 8x4 ft",
        width_mm: 2440,
        height_mm: 1220,
        quantity: 2,
        use_first: false,
        grain_axis: "X",
        cost_inr: 2400,
      },
    ]);
  };

  const addOffcut = () => {
    onChangeSheets([
      {
        sheet_id: `offcut_${Date.now().toString(36)}`,
        name: "Shop Offcut",
        width_mm: 1000,
        height_mm: 600,
        quantity: 1,
        use_first: true,
        grain_axis: "X",
        cost_inr: 0,
      },
      ...sheets,
    ]);
  };

  const removeAt = (idx: number) => {
    if (sheets.length <= 1) return;
    onChangeSheets(sheets.filter((_, i) => i !== idx));
  };

  return (
    <div className="flex flex-1 flex-col min-h-0">
      <div className="flex items-center justify-between border-b border-[var(--wn-border)] px-3 py-2.5">
        <span className="text-xs font-semibold uppercase tracking-wider text-[var(--wn-text-muted)]">
          Sheets &amp; Leftover Offcuts
        </span>
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={addOffcut}
            className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-400 transition hover:bg-emerald-500/20"
          >
            <Plus className="h-3.5 w-3.5" />
            Offcut
          </button>
          <button
            type="button"
            onClick={addFullSheet}
            className="inline-flex items-center gap-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1 text-xs font-medium text-[var(--wn-text)] transition hover:border-[var(--wn-border-strong)]"
          >
            <Plus className="h-3.5 w-3.5" />
            Sheet
          </button>
        </div>
      </div>

      <div className="flex flex-1 flex-col gap-2.5 overflow-y-auto scroll-smooth p-3 studio-scroll">
        {sheets.map((s, idx) => (
          <div
            key={s.sheet_id}
            className={`rounded-md border p-3 text-[13px] transition ${
              s.use_first
                ? "border-emerald-500/40 bg-emerald-500/5"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)]"
            }`}
          >
            <div className="mb-2 flex items-center justify-between gap-2">
              <input
                type="text"
                value={s.name}
                onChange={(e) => updateAt(idx, { name: e.target.value })}
                className="min-w-0 flex-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2.5 py-1.5 text-[13px] font-medium text-[var(--wn-text)] outline-none focus:border-amber-500"
              />
              <button
                type="button"
                disabled={sheets.length <= 1}
                onClick={() => removeAt(idx)}
                title="Remove stock row"
                className="rounded p-1.5 text-[var(--wn-text-muted)] transition hover:bg-rose-500/15 hover:text-rose-400 disabled:opacity-30"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>

            <div className="grid grid-cols-4 gap-2 text-xs">
              <label className="text-[var(--wn-text-muted)]">
                W (mm)
                <input
                  type="number"
                  min={50}
                  value={s.width_mm}
                  onChange={(e) =>
                    updateAt(idx, { width_mm: Math.max(1, Number(e.target.value) || 1) })
                  }
                  className="mt-1 w-full rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
                />
              </label>
              <label className="text-[var(--wn-text-muted)]">
                H (mm)
                <input
                  type="number"
                  min={50}
                  value={s.height_mm}
                  onChange={(e) =>
                    updateAt(idx, { height_mm: Math.max(1, Number(e.target.value) || 1) })
                  }
                  className="mt-1 w-full rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
                />
              </label>
              <label className="text-[var(--wn-text-muted)]">
                Qty
                <input
                  type="number"
                  min={1}
                  value={s.quantity}
                  onChange={(e) =>
                    updateAt(idx, {
                      quantity: Math.max(1, Math.round(Number(e.target.value) || 1)),
                    })
                  }
                  className="mt-1 w-full rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
                />
              </label>
              <label className="text-[var(--wn-text-muted)]">
                Cost (&#8377;)
                <input
                  type="number"
                  min={0}
                  value={s.cost_inr ?? 0}
                  onChange={(e) =>
                    updateAt(idx, { cost_inr: Math.max(0, Number(e.target.value) || 0) })
                  }
                  className="mt-1 w-full rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
                />
              </label>
            </div>

            <div className="mt-2.5 flex items-center justify-between text-xs">
              <label className="flex items-center gap-1.5 text-[var(--wn-text-muted)]">
                Grain:
                <select
                  value={s.grain_axis}
                  onChange={(e) =>
                    updateAt(idx, { grain_axis: e.target.value as GrainAxis })
                  }
                  className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1 font-mono text-xs text-[var(--wn-text)] outline-none focus:border-amber-500"
                >
                  <option value="X">X (Horizontal)</option>
                  <option value="Y">Y (Vertical)</option>
                  <option value="NONE">NONE</option>
                </select>
              </label>

              <label className="flex cursor-pointer items-center gap-1.5 text-[var(--wn-text)]">
                <input
                  type="checkbox"
                  className="accent-emerald-500"
                  checked={s.use_first}
                  onChange={(e) => updateAt(idx, { use_first: e.target.checked })}
                />
                Use First (Offcut)
              </label>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
