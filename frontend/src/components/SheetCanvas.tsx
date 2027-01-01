import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  BookmarkPlus,
  Maximize2,
  Minus,
  Plus,
  Sparkles,
} from "lucide-react";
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
  onSaveOffcut: (params: {
    name: string;
    width_mm: number;
    height_mm: number;
    grain_axis: GrainAxis;
  }) => void;
  onQuickDemo?: () => void;
}

export const SheetCanvas: React.FC<SheetCanvasProps> = ({
  sheets,
  parts,
  warnings,
  clearanceMm,
  onSaveOffcut,
  onQuickDemo,
}) => {
  const [sheetTab, setSheetTab] = useState(0);
  const [showHalos, setShowHalos] = useState(false);
  const [showLabels, setShowLabels] = useState(true);
  const [showOffcut, setShowOffcut] = useState(true);
  const [showWarnings, setShowWarnings] = useState(true);
  const [hovered, setHovered] = useState<Placement | null>(null);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const [viewportSize, setViewportSize] = useState({ w: 960, h: 600 });

  // Pan & Zoom state in screen pixels / scale factor relative to auto-fitted SVG
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ x: number; y: number; active: boolean }>({
    x: 0,
    y: 0,
    active: false,
  });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const { width, height } = entry.contentRect;
        if (width > 0 && height > 0) {
          setViewportSize({ w: width, h: height });
        }
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const safeIndex = Math.min(sheetTab, Math.max(0, sheets.length - 1));
  const activeSheet = sheets[safeIndex];

  // Auto-fit to ~84% of viewport whenever active sheet or sheet dimensions change
  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setHovered(null);
  }, [activeSheet?.sheet_index, activeSheet?.width_mm, activeSheet?.height_mm]);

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
      <div
        ref={containerRef}
        className="drafting-grid relative flex flex-1 min-h-0 items-center justify-center overflow-hidden p-6"
      >
        <div className="max-w-lg rounded-xl border border-[var(--wn-border-strong)] bg-[var(--wn-bg-glass)] p-6 text-center shadow-2xl backdrop-blur-md">
          <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-amber-500/15 font-mono text-sm font-bold text-amber-400">
            2D
          </div>
          <h2 className="text-base font-semibold text-[var(--wn-text)]">
            Drafting Viewport Ready
          </h2>
          <p className="mt-1 text-xs text-[var(--wn-text-muted)]">
            Nest typography and CAD vectors onto plywood/MDF sheets with verified{" "}
            <span className="font-mono text-[var(--wn-text)]">0.005 mm</span>{" "}
            clearance checks.
          </p>

          <div className="mt-4 grid grid-cols-3 gap-2 text-left text-[11px]">
            <div className="rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] p-2.5">
              <div className="font-mono text-[10px] font-bold text-amber-400">
                01 · INPUT
              </div>
              <div className="mt-0.5 text-[var(--wn-text)]">
                Add Text / Sign or upload DXF/SVG
              </div>
            </div>
            <div className="rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] p-2.5">
              <div className="font-mono text-[10px] font-bold text-amber-400">
                02 · CHECK
              </div>
              <div className="mt-0.5 text-[var(--wn-text)]">
                Review Pre-Flight &amp; bit access
              </div>
            </div>
            <div className="rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] p-2.5">
              <div className="font-mono text-[10px] font-bold text-amber-400">
                03 · EXPORT
              </div>
              <div className="mt-0.5 text-[var(--wn-text)]">
                Run Nesting &amp; export 1:1 DXF
              </div>
            </div>
          </div>

          {onQuickDemo && (
            <button
              type="button"
              onClick={onQuickDemo}
              className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 shadow hover:bg-amber-400"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Load 77-Letter Sample &amp; Run
            </button>
          )}
        </div>
      </div>
    );
  }

  const sw = activeSheet.width_mm;
  const sh = activeSheet.height_mm;
  const m = activeSheet.margin_mm;

  // Compute tight viewBox padding so sheet fills ~84% of the live container
  const padLeft = Math.max(90, sw * 0.055);
  const padBottom = Math.max(90, sh * 0.085);
  const padTop = Math.max(85, sh * 0.08);
  const padRight = Math.max(70, sw * 0.045);

  const vbW = sw + padLeft + padRight;
  const vbH = sh + padTop + padBottom;
  const aspectContainer = viewportSize.w / Math.max(1, viewportSize.h);
  const aspectBox = vbW / vbH;
  // Expand viewBox slightly on the non-limiting axis only so auto-fit stays ~84%
  let fitW = vbW / 0.94;
  let fitH = vbH / 0.94;
  if (aspectContainer > aspectBox) {
    fitW = fitH * aspectContainer;
  } else {
    fitH = fitW / aspectContainer;
  }
  const viewW = fitW / zoom;
  const viewH = fitH / zoom;
  const centerX = -padLeft + vbW * 0.5 - pan.x * (viewW / Math.max(1, viewportSize.w));
  const centerY = -padTop + vbH * 0.5 - pan.y * (viewH / Math.max(1, viewportSize.h));
  const vbX = centerX - viewW * 0.5;
  const vbY = centerY - viewH * 0.5;

  const offcutW = activeSheet.largest_offcut_w_mm;
  const offcutH = activeSheet.largest_offcut_h_mm;
  const offcutX = activeSheet.largest_offcut_x_mm ?? Math.max(m, sw - m - offcutW);
  const offcutY =
    activeSheet.largest_offcut_y_mm !== undefined
      ? sh - (activeSheet.largest_offcut_y_mm + offcutH)
      : m;

  const handleWheel: React.WheelEventHandler<SVGSVGElement> = (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setZoom((z) => Math.max(0.4, Math.min(14, z * factor)));
  };

  const resetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const dimFont = Math.max(24, Math.min(44, Math.min(sw, sh) * 0.032));

  return (
    <div
      ref={containerRef}
      className="drafting-grid relative flex-1 min-h-0 overflow-hidden select-none"
    >
      {/* Top-Left Sheet Tabs */}
      <div className="pointer-events-auto absolute left-3 top-3 z-20 flex flex-wrap items-center gap-1.5">
        {sheets.map((s, idx) => {
          const active = safeIndex === idx;
          return (
            <button
              key={s.sheet_index}
              type="button"
              onClick={() => setSheetTab(idx)}
              className={`rounded-md border px-3 py-1.5 text-[13px] font-medium backdrop-blur-md transition ${
                active
                  ? "border-amber-500 bg-amber-500/20 text-amber-300 shadow"
                  : "border-[var(--wn-border)] bg-[var(--wn-bg-glass)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)] hover:text-[var(--wn-text)]"
              }`}
            >
              Sheet {idx + 1}
              <span className="ml-1.5 font-mono text-xs opacity-85">
                {s.placements.length} pcs · Grain {s.grain_axis}
              </span>
            </button>
          );
        })}
      </div>

      {/* Top-Right Save Offcut Floating Action */}
      {offcutW > 10 && offcutH > 10 && (
        <div className="pointer-events-auto absolute right-3 top-3 z-20">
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
            className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/50 bg-[var(--wn-bg-glass)] px-3 py-1.5 text-[13px] font-semibold text-emerald-400 shadow backdrop-blur-md transition hover:bg-emerald-500/20"
          >
            <BookmarkPlus className="h-4 w-4" />
            Save Offcut ({offcutW.toFixed(0)}&times;{offcutH.toFixed(0)} mm)
          </button>
        </div>
      )}

      {/* Full-Bleed Pure SVG Drafting Canvas */}
      <svg
        viewBox={`${vbX.toFixed(2)} ${vbY.toFixed(2)} ${viewW.toFixed(2)} ${viewH.toFixed(2)}`}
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
        className="h-full w-full cursor-grab active:cursor-grabbing"
      >
        <defs>
          <pattern
            id="offcut-hatch"
            width="28"
            height="28"
            patternTransform="rotate(45 0 0)"
            patternUnits="userSpaceOnUse"
          >
            <line
              x1="0"
              y1="0"
              x2="0"
              y2="28"
              stroke="#10b981"
              strokeOpacity="0.28"
              strokeWidth="4"
            />
          </pattern>
        </defs>

        {/* Sheet Drop Shadow */}
        <rect
          x={8}
          y={10}
          width={sw}
          height={sh}
          rx={2}
          fill="#000000"
          fillOpacity={0.28}
        />

        {/* Warm Birch / Plywood Sheet Board */}
        <rect
          x={0}
          y={0}
          width={sw}
          height={sh}
          fill="#F2E2B6"
          stroke="#475569"
          strokeWidth={Math.max(2, sw * 0.0014)}
        />

        {/* Usable Margin Box */}
        <rect
          x={m}
          y={m}
          width={sw - 2 * m}
          height={sh - 2 * m}
          fill="none"
          stroke="#DC2626"
          strokeOpacity={0.65}
          strokeWidth={Math.max(1.5, sw * 0.001)}
          strokeDasharray="14,8"
        />

        {/* Grain Direction Arrow along top edge */}
        {activeSheet.grain_axis === "X" && (
          <g fill="#475569" stroke="#475569">
            <line
              x1={sw * 0.35}
              y1={-dimFont * 0.9}
              x2={sw * 0.65}
              y2={-dimFont * 0.9}
              strokeWidth={2.5}
            />
            <polygon
              points={`${sw * 0.65},${-dimFont * 0.9} ${sw * 0.65 - 16},${-dimFont * 0.9 - 7} ${sw * 0.65 - 16},${-dimFont * 0.9 + 7}`}
            />
            <text
              x={sw * 0.5}
              y={-dimFont * 1.25}
              textAnchor="middle"
              fontSize={dimFont * 0.72}
              fontFamily="JetBrains Mono, monospace"
              fontWeight="600"
              stroke="none"
              fill="#94A3B8"
            >
              GRAIN &rarr; X
            </text>
          </g>
        )}
        {activeSheet.grain_axis === "Y" && (
          <text
            x={sw * 0.5}
            y={-dimFont * 0.9}
            textAnchor="middle"
            fontSize={dimFont * 0.72}
            fontFamily="JetBrains Mono, monospace"
            fontWeight="600"
            fill="#94A3B8"
          >
            &uarr; GRAIN Y (VERTICAL)
          </text>
        )}
        {activeSheet.grain_axis === "NONE" && (
          <text
            x={sw * 0.5}
            y={-dimFont * 0.9}
            textAnchor="middle"
            fontSize={dimFont * 0.72}
            fontFamily="JetBrains Mono, monospace"
            fontWeight="600"
            fill="#94A3B8"
          >
            NON-DIRECTIONAL (MDF)
          </text>
        )}

        {/* Dimension Line: Bottom Width (mm) */}
        <g stroke="#64748B" strokeWidth={2}>
          <line x1={0} y1={sh + dimFont * 0.45} x2={0} y2={sh + dimFont * 1.15} />
          <line x1={sw} y1={sh + dimFont * 0.45} x2={sw} y2={sh + dimFont * 1.15} />
          <line x1={0} y1={sh + dimFont * 0.85} x2={sw} y2={sh + dimFont * 0.85} />
          <text
            x={sw * 0.5}
            y={sh + dimFont * 1.65}
            textAnchor="middle"
            fontSize={dimFont * 0.85}
            fontFamily="JetBrains Mono, monospace"
            fontWeight="600"
            stroke="none"
            fill="#94A3B8"
          >
            {sw.toFixed(0)} mm
          </text>
        </g>

        {/* Dimension Line: Left Height (mm) */}
        <g stroke="#64748B" strokeWidth={2}>
          <line x1={-dimFont * 0.45} y1={0} x2={-dimFont * 1.15} y2={0} />
          <line x1={-dimFont * 0.45} y1={sh} x2={-dimFont * 1.15} y2={sh} />
          <line x1={-dimFont * 0.85} y1={0} x2={-dimFont * 0.85} y2={sh} />
          <text
            x={-dimFont * 1.4}
            y={sh * 0.5}
            textAnchor="middle"
            transform={`rotate(-90 ${-dimFont * 1.4} ${sh * 0.5})`}
            fontSize={dimFont * 0.85}
            fontFamily="JetBrains Mono, monospace"
            fontWeight="600"
            stroke="none"
            fill="#94A3B8"
          >
            {sh.toFixed(0)} mm
          </text>
        </g>

        {/* Reusable Offcut Region */}
        {showOffcut && offcutW > 10 && offcutH > 10 && (
          <g>
            <rect
              x={offcutX}
              y={offcutY}
              width={offcutW}
              height={offcutH}
              fill="url(#offcut-hatch)"
              stroke="#059669"
              strokeWidth={Math.max(2, sw * 0.0012)}
              strokeDasharray="10,6"
            />
            <text
              x={offcutX + offcutW * 0.5}
              y={offcutY + offcutH * 0.5}
              textAnchor="middle"
              dominantBaseline="central"
              fontSize={Math.max(20, Math.min(34, offcutW * 0.08))}
              fontFamily="JetBrains Mono, monospace"
              fontWeight="700"
              fill="#065F46"
            >
              OFFCUT {offcutW.toFixed(0)}&times;{offcutH.toFixed(0)}
            </text>
          </g>
        )}

        {/* Placed Parts */}
        {activeSheet.placements.map((pl, idx) => {
          const part = partMap.get(pl.part_id);
          if (!part) return null;
          const { d, centerX: cx, centerY: cy } = buildPlacedSvgPath(part, pl, sh);
          const instWarns = warningByInstance.get(pl.instance_id) || [];
          const hasWarn = showWarnings && instWarns.length > 0;
          const isInHole = pl.containment_depth >= 1;
          const fill = isInHole
            ? "#F59E0B"
            : hasWarn
              ? "#FB923C"
              : "#3B82F6";
          const isHovered = hovered?.instance_id === pl.instance_id;
          const labelSize = Math.max(
            11,
            Math.min(28, Math.min(part.width_mm, part.height_mm) * 0.16)
          );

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
                  stroke="#0284C7"
                  strokeOpacity={0.32}
                  strokeWidth={clearanceMm}
                  strokeLinejoin="round"
                />
              )}
              <path
                d={d}
                fill={fill}
                fillOpacity={isHovered ? 0.88 : 0.7}
                fillRule="evenodd"
                stroke={hasWarn ? "#B91C1C" : "#1E293B"}
                strokeWidth={isHovered ? 4 : 1.5}
              />
              {showLabels && (
                <text
                  x={cx}
                  y={cy}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fontSize={labelSize}
                  fontFamily="JetBrains Mono, monospace"
                  fontWeight="700"
                  fill="#0F172A"
                  pointerEvents="none"
                >
                  #{idx + 1}
                </text>
              )}
            </g>
          );
        })}
      </svg>

      {/* Bottom-Left Floating Hover Inspector */}
      {hovered && (
        <div className="pointer-events-none absolute bottom-16 left-3 z-20 max-w-xs rounded-lg border border-[var(--wn-border-strong)] bg-[var(--wn-bg-glass)] px-3.5 py-2.5 text-[13px] shadow-xl backdrop-blur-md">
          <div className="flex items-center gap-2 font-semibold text-amber-400">
            <span>{hovered.label}</span>
            <span className="font-mono text-xs text-[var(--wn-text-muted)]">
              {hovered.instance_id}
            </span>
          </div>
          <div className="mt-0.5 font-mono text-xs text-[var(--wn-text)]">
            Rot: {hovered.angle_deg}&deg; · Depth: D{hovered.containment_depth}
            {hovered.sign_name ? ` · ${hovered.sign_name}` : ""}
          </div>
          {partMap.get(hovered.part_id) && (
            <div className="font-mono text-xs text-[var(--wn-text-muted)]">
              {partMap.get(hovered.part_id)!.width_mm.toFixed(1)}&times;
              {partMap.get(hovered.part_id)!.height_mm.toFixed(1)} mm ·{" "}
              {(partMap.get(hovered.part_id)!.area_mm2 / 100).toFixed(1)} cm&sup2;
            </div>
          )}
          {(warningByInstance.get(hovered.instance_id) || []).map((w, i) => (
            <div key={i} className="mt-1 text-xs text-amber-300">
              &bull; {w.message}
            </div>
          ))}
        </div>
      )}

      {/* Bottom-Center Floating Glassmorphic Canvas Toolbar */}
      <div className="pointer-events-auto absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-[var(--wn-border-strong)] bg-[var(--wn-bg-glass)] px-3 py-1.5 text-xs shadow-xl backdrop-blur-md">
        {(
          [
            ["Halo", showHalos, () => setShowHalos((v) => !v)],
            ["Labels", showLabels, () => setShowLabels((v) => !v)],
            ["Offcut", showOffcut, () => setShowOffcut((v) => !v)],
            ["Warnings", showWarnings, () => setShowWarnings((v) => !v)],
          ] as const
        ).map(([lbl, active, toggle]) => (
          <button
            key={lbl}
            type="button"
            onClick={toggle}
            className={`rounded-full px-3 py-0.5 font-medium transition ${
              active
                ? "bg-amber-500 text-slate-950"
                : "text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
            }`}
          >
            {lbl}
          </button>
        ))}

        <div className="mx-1 h-4 w-px bg-[var(--wn-border)]" />

        <button
          type="button"
          title="Zoom Out"
          onClick={() => setZoom((z) => Math.max(0.4, z / 1.2))}
          className="rounded-full p-1 text-[var(--wn-text-muted)] hover:bg-[var(--wn-bg-elevated)] hover:text-[var(--wn-text)]"
        >
          <Minus className="h-3.5 w-3.5" />
        </button>
        <span className="w-12 text-center font-mono text-xs tabular-nums text-[var(--wn-text)]">
          {Math.round(zoom * 100)}%
        </span>
        <button
          type="button"
          title="Zoom In"
          onClick={() => setZoom((z) => Math.min(14, z * 1.2))}
          className="rounded-full p-1 text-[var(--wn-text-muted)] hover:bg-[var(--wn-bg-elevated)] hover:text-[var(--wn-text)]"
        >
          <Plus className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={resetView}
          className="inline-flex items-center gap-1 rounded-full border border-[var(--wn-border)] px-2.5 py-0.5 text-xs font-medium text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
        >
          <Maximize2 className="h-3 w-3" />
          Fit
        </button>
      </div>
    </div>
  );
};
