import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  Download,
  FileCode2,
  FileSpreadsheet,
  FolderOpen,
  KeyRound,
  Lock,
  Moon,
  Play,
  Printer,
  Save,
  Square,
  Sun,
  Wrench,
} from "lucide-react";
import type {
  CandidateStrategy,
  HealthResponse,
  NestJobResponse,
} from "../types/schemas";

interface HeaderBarProps {
  health: HealthResponse | null;
  healthError: string | null;
  hasToken: boolean;
  tokenValue: string;
  onSaveToken: (tok: string) => void;
  theme: "dark" | "light";
  onToggleTheme: () => void;
  timeLimitSec: 5 | 10 | 30;
  onChangeTimeLimit: (val: 5 | 10 | 30) => void;
  isSolving: boolean;
  isResultStale: boolean;
  elapsedSec: number;
  canRunNesting: boolean;
  blockReason: string | null;
  onRunNesting: () => void;
  onCancelNesting: () => void;
  onSaveJob: () => void;
  onLoadJobFile: (file: File) => void;
  activeJob: NestJobResponse | null;
  selectedStrategy: CandidateStrategy;
  dxfMode: "polyline_arc" | "smooth";
  onChangeDxfMode: (mode: "polyline_arc" | "smooth") => void;
  onDownloadDxf: () => void;
  onOpenShopSheet: () => void;
  onOpenCamRecipe: () => void;
  onDownloadCalibrationDxf: () => void;
  onDownloadManifest: (format: "json" | "csv") => void;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  health,
  healthError,
  hasToken,
  tokenValue,
  onSaveToken,
  theme,
  onToggleTheme,
  timeLimitSec,
  onChangeTimeLimit,
  isSolving,
  isResultStale,
  elapsedSec,
  canRunNesting,
  blockReason,
  onRunNesting,
  onCancelNesting,
  onSaveJob,
  onLoadJobFile,
  activeJob,
  dxfMode,
  onChangeDxfMode,
  onDownloadDxf,
  onOpenShopSheet,
  onOpenCamRecipe,
  onDownloadCalibrationDxf,
  onDownloadManifest,
}) => {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const statusPopoverRef = useRef<HTMLDivElement | null>(null);
  const exportPopoverRef = useRef<HTMLDivElement | null>(null);

  const [statusOpen, setStatusOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [tokenDraft, setTokenDraft] = useState(tokenValue);

  useEffect(() => {
    setTokenDraft(tokenValue);
  }, [tokenValue]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (
        statusOpen &&
        statusPopoverRef.current &&
        !statusPopoverRef.current.contains(e.target as Node)
      ) {
        setStatusOpen(false);
      }
      if (
        exportOpen &&
        exportPopoverRef.current &&
        !exportPopoverRef.current.contains(e.target as Node)
      ) {
        setExportOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [statusOpen, exportOpen]);

  const exportAllowed = Boolean(activeJob?.validation.dxf_export_allowed);
  const dxfDisabledReason = !activeJob
    ? "Run nesting first to export DXF."
    : !exportAllowed
      ? `DXF blocked: ${activeJob.validation.diagnostics.join("; ") || "0.005 mm validation failed"}`
      : "Export verified 1:1 layered DXF";

  return (
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-3.5 select-none">
      {/* Left: Brand Mark + Status Dot Popover */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-amber-500 text-xs font-black tracking-tighter text-slate-950 shadow-sm">
            WN
          </div>
          <span className="text-[15px] font-semibold tracking-tight text-[var(--wn-text)]">
            WoodNest
          </span>
          <span className="hidden rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-0.5 font-mono text-[11px] text-[var(--wn-text-muted)] sm:inline">
            CAD/CAM Studio
          </span>
        </div>

        {/* Subtle Engine & Token Status Dot */}
        <div className="relative" ref={statusPopoverRef}>
          <button
            type="button"
            onClick={() => setStatusOpen((v) => !v)}
            title={
              health
                ? `Engine Online · packingsolver ${health.packingsolver_version}`
                : healthError || "API Offline"
            }
            className="flex items-center gap-1.5 rounded-full border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1 text-xs text-[var(--wn-text-muted)] transition hover:border-[var(--wn-border-strong)] hover:text-[var(--wn-text)]"
          >
            <span
              className={`h-2 w-2 rounded-full ${
                health && hasToken
                  ? "bg-emerald-400"
                  : health
                    ? "bg-amber-400"
                    : "bg-rose-500"
              }`}
            />
            <span className="font-mono text-[11px]">
              {health ? `v${health.packingsolver_version}` : "Offline"}
            </span>
          </button>

          {statusOpen && (
            <div className="absolute left-0 top-9 z-50 w-72 rounded-lg border border-[var(--wn-border-strong)] bg-[var(--wn-bg-panel)] p-3 shadow-2xl">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-[var(--wn-text)]">
                  Local Engine Connection
                </span>
                <span
                  className={`font-mono text-[11px] ${
                    health ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {health ? `packingsolver ${health.packingsolver_version}` : "Offline"}
                </span>
              </div>
              {healthError && (
                <p className="mt-1 text-[11px] text-rose-400">{healthError}</p>
              )}

              <div className="mt-2.5 border-t border-[var(--wn-border)] pt-2.5">
                <label className="flex items-center gap-1 text-[11px] font-medium text-[var(--wn-text-muted)]">
                  <KeyRound className="h-3.5 w-3.5" />
                  Session Token (<code>X-WoodNest-Token</code>)
                </label>
                <div className="mt-1.5 flex gap-1.5">
                  <input
                    type="password"
                    value={tokenDraft}
                    onChange={(e) => setTokenDraft(e.target.value)}
                    placeholder="Auto-injected by start_dev.ps1"
                    className="min-w-0 flex-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1 font-mono text-[11px] text-[var(--wn-text)] outline-none focus:border-amber-500"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      onSaveToken(tokenDraft);
                      setStatusOpen(false);
                    }}
                    className="rounded bg-amber-500 px-2.5 py-1 text-[11px] font-semibold text-slate-950 hover:bg-amber-400"
                  >
                    Save
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Right: Job File + Speed Segmented Control + Run/Cancel + Exports + Theme */}
      <div className="flex items-center gap-2">
        <div className="hidden items-center gap-1 sm:flex">
          <button
            type="button"
            onClick={onSaveJob}
            title="Save .woodnest.json"
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--wn-border)] bg-transparent px-2.5 py-1 text-[13px] font-medium text-[var(--wn-text-muted)] transition hover:border-[var(--wn-border-strong)] hover:bg-[var(--wn-bg-elevated)] hover:text-[var(--wn-text)]"
          >
            <Save className="h-3.5 w-3.5" />
            Save
          </button>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            title="Open .woodnest.json"
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--wn-border)] bg-transparent px-2.5 py-1 text-[13px] font-medium text-[var(--wn-text-muted)] transition hover:border-[var(--wn-border-strong)] hover:bg-[var(--wn-bg-elevated)] hover:text-[var(--wn-text)]"
          >
            <FolderOpen className="h-3.5 w-3.5" />
            Open
          </button>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept=".json,.woodnest.json"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onLoadJobFile(f);
            e.currentTarget.value = "";
          }}
        />

        <div className="h-4 w-px bg-[var(--wn-border)]" />

        {/* Speed Preset Segmented Control */}
        <div className="flex items-center rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-0.5 text-xs">
          {(
            [
              [5, "5s"],
              [10, "10s"],
              [30, "30s"],
            ] as const
          ).map(([sec, label]) => (
            <button
              key={sec}
              type="button"
              disabled={isSolving}
              title={
                sec === 5
                  ? "Fast (5s)"
                  : sec === 10
                    ? "Balanced (10s)"
                    : "Max Yield (30s)"
              }
              onClick={() => onChangeTimeLimit(sec)}
              className={`rounded px-2 py-0.5 font-mono font-medium transition ${
                timeLimitSec === sec
                  ? "bg-amber-500 text-slate-950"
                  : "text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Stale-Result Pill */}
        {!isSolving && isResultStale && (
          <span className="hidden rounded-full border border-amber-500/50 bg-amber-500/15 px-2.5 py-0.5 text-xs font-medium text-amber-300 xl:inline-flex">
            Inputs changed — Re-run to update
          </span>
        )}

        {/* Primary Run / Cancel Button */}
        {!isSolving ? (
          <button
            type="button"
            disabled={!canRunNesting}
            title={blockReason || "Run 2D nesting optimization"}
            onClick={onRunNesting}
            className="inline-flex items-center gap-1.5 rounded-md bg-amber-500 px-3.5 py-1.5 text-[13px] font-semibold text-slate-950 shadow-sm transition hover:bg-amber-400 disabled:cursor-not-allowed disabled:bg-[var(--wn-bg-elevated)] disabled:text-[var(--wn-text-subtle)]"
          >
            <Play className="h-3.5 w-3.5 fill-current" />
            Run Nesting
          </button>
        ) : (
          <div className="flex items-center gap-1.5">
            <span className="rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 font-mono text-xs tabular-nums text-amber-400">
              {elapsedSec.toFixed(1)}s / {timeLimitSec}s
            </span>
            <button
              type="button"
              onClick={onCancelNesting}
              className="inline-flex items-center gap-1 rounded-md bg-rose-600 px-2.5 py-1.5 text-[13px] font-semibold text-white transition hover:bg-rose-500"
            >
              <Square className="h-3 w-3 fill-current" />
              Cancel
            </button>
          </div>
        )}

        {/* Exports Dropdown */}
        <div className="relative" ref={exportPopoverRef}>
          <button
            type="button"
            title={dxfDisabledReason}
            onClick={() => setExportOpen((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[13px] font-medium transition ${
              exportAllowed
                ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
            }`}
          >
            {!exportAllowed && <Lock className="h-3.5 w-3.5 text-[var(--wn-text-subtle)]" />}
            <Download className="h-3.5 w-3.5" />
            <span>Exports{isResultStale && activeJob ? " (Prev)" : ""}</span>
            <ChevronDown className="h-3.5 w-3.5 opacity-70" />
          </button>

          {exportOpen && (
            <div className="absolute right-0 top-10 z-50 w-80 rounded-lg border border-[var(--wn-border-strong)] bg-[var(--wn-bg-panel)] p-3 shadow-2xl">
              <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--wn-text-muted)]">
                DXF Export Mode
              </div>
              <div className="mb-3 flex flex-col gap-1.5 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-2 text-xs">
                <label className="flex cursor-pointer items-start gap-2 text-[var(--wn-text)]">
                  <input
                    type="radio"
                    name="dxfMode"
                    className="mt-0.5 accent-amber-500"
                    checked={dxfMode === "polyline_arc"}
                    onChange={() => onChangeDxfMode("polyline_arc")}
                  />
                  <span>
                    Polyline / Arc
                    <span className="block text-[10px] text-[var(--wn-text-muted)]">
                      Recommended for VCarve, LightBurn &amp; RDWorks
                    </span>
                  </span>
                </label>
                <label className="flex cursor-pointer items-start gap-2 text-[var(--wn-text-muted)]">
                  <input
                    type="radio"
                    name="dxfMode"
                    className="mt-0.5 accent-amber-500"
                    checked={dxfMode === "smooth"}
                    onChange={() => onChangeDxfMode("smooth")}
                  />
                  <span>Smooth Curves (ARC + SPLINE)</span>
                </label>
              </div>

              <div className="flex flex-col gap-1.5">
                <button
                  type="button"
                  disabled={!exportAllowed}
                  title={dxfDisabledReason}
                  onClick={() => {
                    setExportOpen(false);
                    onDownloadDxf();
                  }}
                  className="inline-flex w-full items-center justify-between rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-[var(--wn-bg-elevated)] disabled:text-[var(--wn-text-subtle)]"
                >
                  <span className="inline-flex items-center gap-1.5">
                    {exportAllowed ? (
                      <Check className="h-3.5 w-3.5" />
                    ) : (
                      <Lock className="h-3.5 w-3.5" />
                    )}
                    Export Layered DXF
                  </span>
                  <span className="font-mono text-[10px] opacity-80">
                    {dxfMode === "polyline_arc" ? "POLY" : "SMOOTH"}
                  </span>
                </button>
                {!exportAllowed && (
                  <p className="text-[11px] leading-snug text-rose-400">
                    {dxfDisabledReason}
                  </p>
                )}

                <div className="my-1 h-px bg-[var(--wn-border)]" />

                <button
                  type="button"
                  disabled={!activeJob || activeJob.sheets.length === 0}
                  onClick={() => {
                    setExportOpen(false);
                    onOpenShopSheet();
                  }}
                  className="inline-flex w-full items-center gap-2 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 text-left text-xs text-[var(--wn-text)] transition hover:border-[var(--wn-border-strong)] disabled:opacity-40"
                >
                  <Printer className="h-3.5 w-3.5 text-[var(--wn-text-muted)]" />
                  Printable Labelled Shop Sheet
                </button>

                <button
                  type="button"
                  disabled={!activeJob || activeJob.sheets.length === 0}
                  onClick={() => {
                    setExportOpen(false);
                    onOpenCamRecipe();
                  }}
                  className="inline-flex w-full items-center gap-2 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 text-left text-xs text-[var(--wn-text)] transition hover:border-[var(--wn-border-strong)] disabled:opacity-40"
                >
                  <Wrench className="h-3.5 w-3.5 text-[var(--wn-text-muted)]" />
                  One-Page Machine CAM Recipe
                </button>

                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    type="button"
                    disabled={!activeJob}
                    onClick={() => {
                      setExportOpen(false);
                      onDownloadManifest("json");
                    }}
                    className="inline-flex items-center justify-center gap-1.5 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1.5 text-xs text-[var(--wn-text)] transition hover:border-[var(--wn-border-strong)] disabled:opacity-40"
                  >
                    <FileCode2 className="h-3.5 w-3.5 text-[var(--wn-text-muted)]" />
                    JSON
                  </button>
                  <button
                    type="button"
                    disabled={!activeJob}
                    onClick={() => {
                      setExportOpen(false);
                      onDownloadManifest("csv");
                    }}
                    className="inline-flex items-center justify-center gap-1.5 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1.5 text-xs text-[var(--wn-text)] transition hover:border-[var(--wn-border-strong)] disabled:opacity-40"
                  >
                    <FileSpreadsheet className="h-3.5 w-3.5 text-[var(--wn-text-muted)]" />
                    CSV
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setExportOpen(false);
                    onDownloadCalibrationDxf();
                  }}
                  className="mt-1 inline-flex w-full items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-left text-xs font-medium text-amber-400 transition hover:bg-amber-500/20"
                >
                  <Download className="h-3.5 w-3.5" />
                  Calibration Test-Cut DXF
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Dark / Light Studio Theme Toggle */}
        <button
          type="button"
          onClick={onToggleTheme}
          title={
            theme === "dark"
              ? "Switch to Workshop Light Mode"
              : "Switch to Charcoal CAD Dark Mode"
          }
          className="rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] p-1.5 text-[var(--wn-text-muted)] transition hover:border-[var(--wn-border-strong)] hover:text-[var(--wn-text)]"
        >
          {theme === "dark" ? (
            <Sun className="h-3.5 w-3.5" />
          ) : (
            <Moon className="h-3.5 w-3.5" />
          )}
        </button>
      </div>
    </header>
  );
};
