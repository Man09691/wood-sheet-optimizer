import React, { useRef, useState } from "react";
import type {
  CandidateStrategy,
  HealthResponse,
  NestJobResponse,
} from "../types/schemas";

interface HeaderBarProps {
  health: HealthResponse | null;
  healthError: string | null;
  hasToken: boolean;
  onOpenTokenModal: () => void;
  timeLimitSec: 5 | 10 | 30;
  onChangeTimeLimit: (val: 5 | 10 | 30) => void;
  isSolving: boolean;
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
  onOpenTokenModal,
  timeLimitSec,
  onChangeTimeLimit,
  isSolving,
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
  const [exportOpen, setExportOpen] = useState(false);

  const exportAllowed = Boolean(activeJob?.validation.dxf_export_allowed);
  const dxfDisabledReason = !activeJob
    ? "Run nesting first to export DXF."
    : !exportAllowed
      ? `DXF blocked: ${activeJob.validation.diagnostics.join("; ") || "0.005 mm validation failed"}`
      : "";

  return (
    <header className="border-b border-slate-800 bg-slate-900 px-4 py-2.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {/* Brand & Engine Status */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded bg-amber-500 font-black text-slate-950">
              W
            </span>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">
                WoodNest
              </h1>
              <p className="text-[11px] text-slate-400">
                2D Sheet Cutting &amp; Material Optimization
              </p>
            </div>
          </div>

          {health ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-700/60 bg-emerald-950/60 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              packingsolver {health.packingsolver_version}
            </span>
          ) : (
            <span
              title={healthError || "Backend offline"}
              className="inline-flex items-center gap-1.5 rounded-full border border-rose-700/60 bg-rose-950/60 px-2.5 py-0.5 text-xs font-medium text-rose-300"
            >
              <span className="h-2 w-2 rounded-full bg-rose-400" />
              API Offline
            </span>
          )}

          <button
            type="button"
            onClick={onOpenTokenModal}
            className={`rounded border px-2 py-0.5 text-xs font-medium transition ${
              hasToken
                ? "border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700"
                : "border-amber-500 bg-amber-500/20 text-amber-300 hover:bg-amber-500/30"
            }`}
          >
            {hasToken ? "Token Set" : "Enter Session Token"}
          </button>
        </div>

        {/* Job File + Time Preset + Run/Cancel + Exports */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onSaveJob}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            Save Job
          </button>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
          >
            Open Job
          </button>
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

          <div className="mx-1 h-5 w-px bg-slate-700" />

          {/* Time Limit Presets */}
          <div className="flex items-center rounded border border-slate-700 bg-slate-950 p-0.5 text-xs">
            {(
              [
                [5, "Fast (5s)"],
                [10, "Balanced (10s)"],
                [30, "Max Yield (30s)"],
              ] as const
            ).map(([sec, label]) => (
              <button
                key={sec}
                type="button"
                disabled={isSolving}
                onClick={() => onChangeTimeLimit(sec)}
                className={`rounded px-2 py-1 font-medium transition ${
                  timeLimitSec === sec
                    ? "bg-amber-500 text-slate-950"
                    : "text-slate-300 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {!isSolving ? (
            <button
              type="button"
              disabled={!canRunNesting}
              title={blockReason || "Run 2D nesting optimization"}
              onClick={onRunNesting}
              className="rounded bg-amber-500 px-4 py-1.5 text-xs font-bold text-slate-950 shadow hover:bg-amber-400 disabled:cursor-not-allowed disabled:bg-slate-700 disabled:text-slate-400"
            >
              Run Nesting
            </button>
          ) : (
            <div className="flex items-center gap-2">
              <span className="rounded bg-amber-500/20 px-2.5 py-1 text-xs font-mono text-amber-300">
                Solving {elapsedSec.toFixed(1)}s / {timeLimitSec}s
              </span>
              <button
                type="button"
                onClick={onCancelNesting}
                className="rounded bg-rose-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-rose-500"
              >
                Cancel
              </button>
            </div>
          )}

          {/* Export Dropdown / Bar */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setExportOpen((v) => !v)}
              className="rounded border border-emerald-600/70 bg-emerald-600/20 px-3 py-1.5 text-xs font-semibold text-emerald-300 hover:bg-emerald-600/30"
            >
              Exports &#9662;
            </button>

            {exportOpen && (
              <div className="absolute right-0 z-50 mt-2 w-80 rounded-lg border border-slate-700 bg-slate-900 p-3 shadow-2xl">
                <div className="mb-2 text-xs font-semibold text-slate-300">
                  DXF Curve Mode
                </div>
                <div className="mb-3 flex flex-col gap-1 text-xs">
                  <label className="flex cursor-pointer items-center gap-2 text-slate-200">
                    <input
                      type="radio"
                      name="dxfMode"
                      checked={dxfMode === "polyline_arc"}
                      onChange={() => onChangeDxfMode("polyline_arc")}
                    />
                    Polyline/Arc (Recommended for VCarve / LightBurn / RDWorks)
                  </label>
                  <label className="flex cursor-pointer items-center gap-2 text-slate-300">
                    <input
                      type="radio"
                      name="dxfMode"
                      checked={dxfMode === "smooth"}
                      onChange={() => onChangeDxfMode("smooth")}
                    />
                    Smooth Curves (ARC + SPLINE)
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
                    className="w-full rounded bg-emerald-600 px-3 py-1.5 text-left text-xs font-bold text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-slate-800 disabled:text-slate-500"
                  >
                    Export Layered DXF ({dxfMode === "polyline_arc" ? "Polyline/Arc" : "Smooth"})
                  </button>
                  {!exportAllowed && (
                    <p className="text-[11px] text-rose-400">{dxfDisabledReason}</p>
                  )}

                  <button
                    type="button"
                    disabled={!activeJob || activeJob.sheets.length === 0}
                    onClick={() => {
                      setExportOpen(false);
                      onOpenShopSheet();
                    }}
                    className="w-full rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-left text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                  >
                    Printable Labelled Shop Sheet (HTML/SVG)
                  </button>

                  <button
                    type="button"
                    disabled={!activeJob || activeJob.sheets.length === 0}
                    onClick={() => {
                      setExportOpen(false);
                      onOpenCamRecipe();
                    }}
                    className="w-full rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-left text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                  >
                    One-Page Machine CAM Recipe (HTML)
                  </button>

                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      type="button"
                      disabled={!activeJob}
                      onClick={() => {
                        setExportOpen(false);
                        onDownloadManifest("json");
                      }}
                      className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                    >
                      Manifest JSON
                    </button>
                    <button
                      type="button"
                      disabled={!activeJob}
                      onClick={() => {
                        setExportOpen(false);
                        onDownloadManifest("csv");
                      }}
                      className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
                    >
                      Manifest CSV
                    </button>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setExportOpen(false);
                      onDownloadCalibrationDxf();
                    }}
                    className="mt-1 w-full rounded border border-amber-600/50 bg-amber-950/40 px-3 py-1.5 text-left text-xs font-medium text-amber-300 hover:bg-amber-900/40"
                  >
                    Download Calibration Test-Cut DXF
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};
