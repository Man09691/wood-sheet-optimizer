import React from "react";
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
    const next = sheets.map((s, i) => (i === idx ? { ...s, ...patch } : s));
    onChangeSheets(next);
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
    <section className="rounded-lg border border-slate-800 bg-slate-900 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
          2. Stock &amp; Offcuts
        </h2>
        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={addOffcut}
            className="rounded border border-emerald-700/60 bg-emerald-950/50 px-2 py-0.5 text-[11px] font-medium text-emerald-300 hover:bg-emerald-900/50"
          >
            + Add Offcut
          </button>
          <button
            type="button"
            onClick={addFullSheet}
            className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
          >
            + Add Sheet
          </button>
        </div>
      </div>

      <div className="flex flex-col gap-2">
        {sheets.map((s, idx) => (
          <div
            key={s.sheet_id}
            className={`rounded border p-2 text-xs ${
              s.use_first
                ? "border-emerald-700/50 bg-emerald-950/20"
                : "border-slate-800 bg-slate-950"
            }`}
          >
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <input
                type="text"
                value={s.name}
                onChange={(e) => updateAt(idx, { name: e.target.value })}
                className="w-full rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 font-medium text-slate-100"
              />
              <button
                type="button"
                disabled={sheets.length <= 1}
                onClick={() => removeAt(idx)}
                title="Remove stock row"
                className="rounded px-1.5 py-0.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300 disabled:opacity-30"
              >
                &times;
              </button>
            </div>

            <div className="grid grid-cols-4 gap-1.5 text-[11px]">
              <label className="text-slate-400">
                W (mm)
                <input
                  type="number"
                  min={50}
                  value={s.width_mm}
                  onChange={(e) =>
                    updateAt(idx, { width_mm: Math.max(1, Number(e.target.value) || 1) })
                  }
                  className="mt-0.5 w-full rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-slate-100"
                />
              </label>
              <label className="text-slate-400">
                H (mm)
                <input
                  type="number"
                  min={50}
                  value={s.height_mm}
                  onChange={(e) =>
                    updateAt(idx, { height_mm: Math.max(1, Number(e.target.value) || 1) })
                  }
                  className="mt-0.5 w-full rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-slate-100"
                />
              </label>
              <label className="text-slate-400">
                Qty
                <input
                  type="number"
                  min={1}
                  value={s.quantity}
                  onChange={(e) =>
                    updateAt(idx, { quantity: Math.max(1, Math.round(Number(e.target.value) || 1)) })
                  }
                  className="mt-0.5 w-full rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-slate-100"
                />
              </label>
              <label className="text-slate-400">
                Cost (&#8377;)
                <input
                  type="number"
                  min={0}
                  value={s.cost_inr ?? 0}
                  onChange={(e) =>
                    updateAt(idx, { cost_inr: Math.max(0, Number(e.target.value) || 0) })
                  }
                  className="mt-0.5 w-full rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-slate-100"
                />
              </label>
            </div>

            <div className="mt-1.5 flex items-center justify-between text-[11px]">
              <label className="flex items-center gap-1.5 text-slate-300">
                Grain:
                <select
                  value={s.grain_axis}
                  onChange={(e) =>
                    updateAt(idx, { grain_axis: e.target.value as GrainAxis })
                  }
                  className="rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-slate-100"
                >
                  <option value="X">X (Horizontal)</option>
                  <option value="Y">Y (Vertical)</option>
                  <option value="NONE">NONE</option>
                </select>
              </label>

              <label className="flex cursor-pointer items-center gap-1.5 text-slate-300">
                <input
                  type="checkbox"
                  checked={s.use_first}
                  onChange={(e) => updateAt(idx, { use_first: e.target.checked })}
                />
                Use First (Offcut)
              </label>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
};
