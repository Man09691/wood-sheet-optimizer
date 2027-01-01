import React, { useMemo, useRef, useState } from "react";
import type {
  GrainAxis,
  NormalizedPart,
  Placement,
  SafetyWarning,
  SheetResult,
} from "../types/schemas";
import { buildPlacedSvgPath } from "../utils/geometry";

interface SheetCanvasProps {
  sheets: SheetResult[];
  parts: NormalizedPart[];
  warnings: SafetyWarning[];
  clearanceMm: number;
  kerfNotice: string;
  camDisclaimer: string;
  onSaveOffcut: (params: {
    name: string;
    width_mm: number;
    height_mm: number;
    grain_axis: GrainAxis;
  }) => void;
}

export const SheetCanvas: React.FC<SheetCanvasProps> = ({
  sheets,
  parts,
  warnings,
  clearanceMm,
  kerfNotice,
  camDisclaimer,
  onSaveOffcut,
}) => {
  const [sheetTab, setSheetTab] = useState(0);
  const [showHalos, setShowHalos] = useState(false);
  const [showLabels, setShowLabels] = useState(true);
  const [showOffcut, setShowOffcut] = useState(true);
  const [showWarnings, setShowWarnings] = useState(true);
  const [hovered, setHovered] = useState<Placement | null>(null);

  // Pan & Zoom state
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ x: number; y: number; active: boolean }>({
    x: 0,
    y: 0,
    active: false,
  });

  const safeIndex = Math.min(sheetTab, Math.max(0, sheets.length - 1));
  const activeSheet = sheets[safeIndex];

  const partMap = useMemo(() => {
    const m = new Map<string, NormalizedPart>();
    for (const p of parts) m.set(p.part_id, p);
    return m;
  }, [parts]);

  const warningByInstance = useMemo(() => {
    const m = new Map<string, SafetyWarning[]>();
    for (const w of warnings) {
      if (w.instance_id) {
        const list = m.get(w.instance_id) || [];
        list.push(w);
        m.set(w.instance_id, list);
      }
    }
    return m;
  }, [warnings]);

  if (!activeSheet) {
    return (
      <div className="flex h-96 items-center justify-center rounded-lg border border-dashed border-slate-800 bg-slate-900/60 text-sm text-slate-400">
        Configure your machine, stock sheets, and parts on the left, then click{" "}
        <strong className="mx-1 text-amber-400">Run Nesting</strong>.
      </div>
    );
  }

  const sw = activeSheet.width_mm;
  const sh = activeSheet.height_mm;
  const m = activeSheet.margin_mm;

  const offcutW = activeSheet.largest_offcut_w_mm;
  const offcutH = activeSheet.largest_offcut_h_mm;
  const offcutX = Math.max(m, sw - m - offcutW);
  const offcutY = m;

  const sheetWarnings = warnings.filter(
    (w) => w.sheet_index === activeSheet.sheet_index
  );

  const handleWheel: React.WheelEventHandler<SVGSVGElement> = (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setZoom((z) => Math.max(0.5, Math.min(12, z * factor)));
  };

  const resetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-slate-800 bg-slate-900 p-3">
      {/* Sheet Tabs & Display Toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {sheets.map((s, idx) => (
            <button
              key={s.sheet_index}
              type="button"
              onClick={() => {
                setSheetTab(idx);
                setHovered(null);
              }}
              className={`rounded border px-2.5 py-1 text-xs font-medium ${
                safeIndex === idx
                  ? "border-amber-500 bg-amber-500/20 text-amber-200"
                  : "border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600"
              }`}
            >
              Sheet {idx + 1} ({s.placements.length} pcs · Grain {s.grain_axis})
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
          <label className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={showHalos}
              onChange={(e) => setShowHalos(e.target.checked)}
            />
            Clearance Halo
          </label>
          <label className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={showLabels}
              onChange={(e) => setShowLabels(e.target.checked)}
            />
            Labels
          </label>
          <label className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={showOffcut}
              onChange={(e) => setShowOffcut(e.target.checked)}
            />
            Offcut
          </label>
          <label className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={showWarnings}
              onChange={(e) => setShowWarnings(e.target.checked)}
            />
            Warnings
          </label>
          <button
            type="button"
            onClick={resetView}
            className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-200 hover:bg-slate-700"
          >
            Fit to View
          </button>
        </div>
      </div>

      {/* Interactive SVG Canvas (Pure SVG, Y-up -> Y-down flipped) */}
      <div className="relative overflow-hidden rounded border border-slate-700 bg-slate-950">
        <svg
          viewBox={`-30 -30 ${sw + 60} ${sh + 60}`}
          onWheel={handleWheel}
          onMouseDown={(e) => {
            dragRef.current = { x: e.clientX, y: e.clientY, active: true };
          }}
          onMouseMove={(e) => {
            if (!dragRef.current.active) return;
            const dx = e.clientX - dragRef.current.x;
            const dy = e.clientY - dragRef.current.y;
            dragRef.current.x = e.clientX;
            dragRef.current.y = e.clientY;
            setPan((p) => ({ x: p.x + dx, y: p.y + dy }));
          }}
          onMouseUp={() => {
            dragRef.current.active = false;
          }}
          onMouseLeave={() => {
            dragRef.current.active = false;
          }}
          className="h-[440px] w-full cursor-grab select-none active:cursor-grabbing"
        >
          <g
            transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}
            style={{ transformOrigin: "center" }}
          >
            {/* Plywood / MDF Sheet Board */}
            <rect
              x={0}
              y={0}
              width={sw}
              height={sh}
              fill="#f3e5ab"
              stroke="#334155"
              strokeWidth={3}
            />
            {/* Usable Margin Box */}
            <rect
              x={m}
              y={m}
              width={sw - 2 * m}
              height={sh - 2 * m}
              fill="none"
              stroke="#dc2626"
              strokeWidth={2}
              strokeDasharray="12,8"
            />

            {/* Reusable Offcut Highlight */}
            {showOffcut && offcutW > 10 && offcutH > 10 && (
              <g>
                <rect
                  x={offcutX}
                  y={offcutY}
                  width={offcutW}
                  height={offcutH}
                  fill="#10b981"
                  fillOpacity={0.18}
                  stroke="#059669"
                  strokeWidth={2.5}
                  strokeDasharray="10,6"
                />
                <text
                  x={offcutX + offcutW / 2}
                  y={offcutY + offcutH / 2}
                  textAnchor="middle"
                  fontSize={24}
                  fontWeight="bold"
                  fill="#065f46"
                >
                  OFFCUT {offcutW.toFixed(0)}&times;{offcutH.toFixed(0)} mm
                </text>
              </g>
            )}

            {/* Placed Parts */}
            {activeSheet.placements.map((pl, idx) => {
              const part = partMap.get(pl.part_id);
              if (!part) return null;
              const { d, centerX, centerY } = buildPlacedSvgPath(part, pl, sh);
              const instWarns = warningByInstance.get(pl.instance_id) || [];
              const hasWarn = showWarnings && instWarns.length > 0;
              const isInHole = pl.containment_depth >= 1;
              const fill = isInHole
                ? "#f59e0b"
                : hasWarn
                  ? "#fb923c"
                  : "#2563eb";
              const isHovered = hovered?.instance_id === pl.instance_id;

              return (
                <g
                  key={pl.instance_id}
                  onMouseEnter={() => setHovered(pl)}
                  onMouseLeave={() => setHovered(null)}
                >
                  {showHalos && (
                    <path
                      d={d}
                      fill="none"
                      stroke="#0ea5e9"
                      strokeOpacity={0.35}
                      strokeWidth={clearanceMm}
                      strokeLinejoin="round"
                    />
                  )}
                  <path
                    d={d}
                    fill={fill}
                    fillOpacity={isHovered ? 0.85 : 0.62}
                    fillRule="evenodd"
                    stroke={hasWarn ? "#b91c1c" : "#0f172a"}
                    strokeWidth={isHovered ? 3.5 : 1.5}
                  />
                  {showLabels && (
                    <text
                      x={centerX}
                      y={centerY}
                      textAnchor="middle"
                      dominantBaseline="central"
                      fontSize={Math.max(
                        12,
                        Math.min(26, Math.min(part.width_mm, part.height_mm) * 0.18)
                      )}
                      fontWeight="bold"
                      fill="#0f172a"
                      pointerEvents="none"
                    >
                      #{idx + 1} {pl.label}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </svg>

        {/* Hover Inspector Floating Badge */}
        {hovered && (
          <div className="pointer-events-none absolute bottom-2 left-2 rounded border border-slate-700 bg-slate-900/95 px-3 py-2 text-xs text-slate-200 shadow-lg">
            <div className="font-bold text-amber-300">
              {hovered.instance_id} ({hovered.label})
            </div>
            <div>
              Part: <code>{hovered.part_id}</code> · Rot: {hovered.angle_deg}&deg; ·
              Depth: D{hovered.containment_depth}
              {hovered.sign_name ? ` · Sign: ${hovered.sign_name}` : ""}
            </div>
            {partMap.get(hovered.part_id) && (
              <div className="text-slate-400">
                Solid area:{" "}
                {((partMap.get(hovered.part_id)!.area_mm2) / 100).toFixed(1)} cm&sup2;
              </div>
            )}
            {(warningByInstance.get(hovered.instance_id) || []).map((w, i) => (
              <div key={i} className="text-amber-300">
                &bull; {w.message}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Offcut Save Action + Sheet Warnings + Footer Notice */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="text-slate-400">
          {offcutW > 10 && offcutH > 10 ? (
            <span>
              Reusable rectangular offcut:{" "}
              <strong className="text-emerald-300">
                {offcutW.toFixed(0)} &times; {offcutH.toFixed(0)} mm
              </strong>{" "}
              (Grain {activeSheet.grain_axis})
            </span>
          ) : (
            <span>No reusable rectangular offcut above 10 mm.</span>
          )}
        </div>
        {offcutW > 10 && offcutH > 10 && (
          <button
            type="button"
            onClick={() =>
              onSaveOffcut({
                name: `Offcut S${activeSheet.sheet_index + 1} (${offcutW.toFixed(0)}x${offcutH.toFixed(0)})`,
                width_mm: offcutW,
                height_mm: offcutH,
                grain_axis: activeSheet.grain_axis,
              })
            }
            className="rounded border border-emerald-600 bg-emerald-600/20 px-2.5 py-1 font-semibold text-emerald-300 hover:bg-emerald-600/30"
          >
            Save Offcut to Stock
          </button>
        )}
      </div>

      {showWarnings && sheetWarnings.length > 0 && (
        <details className="rounded border border-amber-800/60 bg-amber-950/30 px-2.5 py-1.5 text-xs text-amber-200">
          <summary className="cursor-pointer font-semibold text-amber-300">
            Shop-Floor CNC Warnings on Sheet {activeSheet.sheet_index + 1} ({sheetWarnings.length})
          </summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px]">
            {sheetWarnings.map((w, i) => (
              <li key={i}>{w.message}</li>
            ))}
          </ul>
        </details>
      )}

      <div className="border-t border-slate-800 pt-1.5 text-[11px] text-slate-400">
        {kerfNotice} · {camDisclaimer}
      </div>
    </div>
  );
};
