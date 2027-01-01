import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  buildCalibrationTestCutPath,
  buildCamRecipePath,
  buildExportDxfPath,
  buildManifestPath,
  buildShopSheetPath,
  cancelNestJob,
  downloadBlobEndpoint,
  fetchFonts,
  fetchHealth,
  getRuntimeToken,
  loadJobFile,
  openHtmlEndpointInNewTab,
  pollNestJob,
  runPreflightCheck,
  saveJobFile,
  saveOffcutToStock,
  setRuntimeToken,
  startNestJob,
} from "./api/client";
import { CandidateTabs } from "./components/CandidateTabs";
import { HeaderBar } from "./components/HeaderBar";
import { KpiStrip } from "./components/KpiStrip";
import { MachinePanel } from "./components/MachinePanel";
import { PartsPanel } from "./components/PartsPanel";
import { PreFlightPanel } from "./components/PreFlightPanel";
import { SheetCanvas } from "./components/SheetCanvas";
import { StockPanel } from "./components/StockPanel";
import type {
  CandidateStrategy,
  FontEntry,
  GrainAxis,
  HealthResponse,
  MachineSettings,
  MaterialSettings,
  NestJobRequest,
  NestJobResponse,
  NormalizedPart,
  PreFlightReport,
  StockSheet,
} from "./types/schemas";

const INITIAL_MACHINE: MachineSettings = {
  preset: "cnc_router",
  bed_width_mm: 2500,
  bed_height_mm: 1300,
  bit_diameter_mm: 6.0,
  clearance_mm: 8.0,
  margin_mm: 15.0,
  small_part_threshold_cm2: 300.0,
};

const INITIAL_MATERIAL: MaterialSettings = {
  preset: "plywood_grain",
  thickness_mm: 18.0,
  allowed_rotations_deg: [0, 180],
};

const INITIAL_STOCK: StockSheet[] = [
  {
    sheet_id: "ply_18_full",
    name: "18mm Plywood 8x4 ft",
    width_mm: 2440,
    height_mm: 1220,
    quantity: 5,
    use_first: false,
    grain_axis: "X",
    cost_inr: 2400,
  },
];

export const App: React.FC = () => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [token, setTokenState] = useState<string>(getRuntimeToken());
  const [tokenModalOpen, setTokenModalOpen] = useState<boolean>(false);
  const [tokenDraft, setTokenDraft] = useState<string>(getRuntimeToken());

  const [fonts, setFonts] = useState<FontEntry[]>([]);
  const [jobName, setJobName] = useState<string>("woodnest_job");
  const [machine, setMachine] = useState<MachineSettings>(INITIAL_MACHINE);
  const [material, setMaterial] = useState<MaterialSettings>(INITIAL_MATERIAL);
  const [stockSheets, setStockSheets] = useState<StockSheet[]>(INITIAL_STOCK);
  const [parts, setParts] = useState<NormalizedPart[]>([]);
  const [timeLimitSec, setTimeLimitSec] = useState<5 | 10 | 30>(10);
  const [dxfMode, setDxfMode] = useState<"polyline_arc" | "smooth">("polyline_arc");

  const [preflight, setPreflight] = useState<PreFlightReport | null>(null);
  const [preflightLoading, setPreflightLoading] = useState(false);

  const [isSolving, setIsSolving] = useState(false);
  const [activeSolveId, setActiveSolveId] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [lastJob, setLastJob] = useState<NestJobResponse | null>(null);
  const [selectedStrategy, setSelectedStrategy] =
    useState<CandidateStrategy>("full_sheets_only");

  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [infoToast, setInfoToast] = useState<string | null>(null);
  const solveTimerRef = useRef<number | null>(null);

  const loadHealthAndFonts = useCallback(async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : "Backend unreachable");
      return;
    }
    try {
      const f = await fetchFonts();
      setFonts(f);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (/401|token/i.test(msg)) {
        setTokenModalOpen(true);
      }
    }
  }, []);

  useEffect(() => {
    loadHealthAndFonts();
  }, [loadHealthAndFonts, token]);

  const currentRequest: NestJobRequest | null = useMemo(() => {
    if (parts.length === 0 || stockSheets.length === 0) return null;
    return {
      job_name: jobName || "woodnest_job",
      machine,
      material,
      stock_sheets: stockSheets,
      parts,
      time_limit_sec: timeLimitSec,
      unit_confirmed: true,
    };
  }, [jobName, machine, material, stockSheets, parts, timeLimitSec]);

  const refreshPreflight = useCallback(async () => {
    if (!currentRequest) {
      setPreflight(null);
      return;
    }
    setPreflightLoading(true);
    try {
      const rep = await runPreflightCheck(currentRequest);
      setPreflight(rep);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setPreflightLoading(false);
    }
  }, [currentRequest]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      refreshPreflight();
    }, 250);
    return () => window.clearTimeout(id);
  }, [refreshPreflight]);

  const stopElapsedTimer = () => {
    if (solveTimerRef.current !== null) {
      window.clearInterval(solveTimerRef.current);
      solveTimerRef.current = null;
    }
  };

  const handleRunNesting = async () => {
    if (!currentRequest) return;
    setErrorBanner(null);
    setInfoToast(null);
    setIsSolving(true);
    setElapsedSec(0);
    const tStart = performance.now();
    solveTimerRef.current = window.setInterval(() => {
      setElapsedSec((performance.now() - tStart) / 1000);
    }, 100);

    try {
      const started = await startNestJob(currentRequest);
      setActiveSolveId(started.job_id);

      while (true) {
        await new Promise((r) => setTimeout(r, 250));
        const poll = await pollNestJob(started.job_id);
        if (poll.job_status === "running") continue;

        if (poll.job_status === "cancelled") {
          setInfoToast(
            poll.previous_valid_job_id
              ? `Solve cancelled. Preserved previous layout (${poll.previous_valid_job_id}).`
              : "Solve cancelled."
          );
          break;
        }
        if (poll.job_status === "failed" || !poll.result) {
          setErrorBanner(poll.error || "Nesting solve failed.");
          break;
        }
        setLastJob(poll.result);
        setSelectedStrategy(poll.result.selected_strategy);
        break;
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    } finally {
      stopElapsedTimer();
      setIsSolving(false);
      setActiveSolveId(null);
    }
  };

  const handleCancelNesting = async () => {
    if (!activeSolveId) return;
    try {
      await cancelNestJob(activeSolveId);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const displayedResult: NestJobResponse | null = useMemo(() => {
    if (!lastJob) return null;
    if (!lastJob.candidates || lastJob.candidates.length === 0) return lastJob;
    const match = lastJob.candidates.find((c) => c.strategy === selectedStrategy);
    if (!match) return lastJob;
    return {
      ...lastJob,
      selected_strategy: match.strategy,
      kpis: match.kpis,
      sheets: match.sheets,
      unplaced_parts: match.unplaced_parts,
      validation: match.validation,
      warnings: match.warnings,
    };
  }, [lastJob, selectedStrategy]);

  const handleSaveOffcut = async (params: {
    name: string;
    width_mm: number;
    height_mm: number;
    grain_axis: GrainAxis;
  }) => {
    try {
      const sheet = await saveOffcutToStock({
        ...params,
        quantity: 1,
        cost_inr: 0,
      });
      setStockSheets((prev) => [sheet, ...prev]);
      setInfoToast(`Saved offcut '${sheet.name}' (${sheet.width_mm.toFixed(0)}x${sheet.height_mm.toFixed(0)} mm) to Stock.`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSaveJob = async () => {
    if (!currentRequest) {
      setErrorBanner("Add at least 1 part and 1 stock sheet before saving a job.");
      return;
    }
    try {
      await saveJobFile(currentRequest);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLoadJobFile = async (file: File) => {
    try {
      const loaded = await loadJobFile(file);
      setJobName(loaded.job_name);
      setMachine(loaded.machine);
      setMaterial(loaded.material);
      setStockSheets(loaded.stock_sheets);
      setParts(loaded.parts);
      setTimeLimitSec(loaded.time_limit_sec);
      setInfoToast(`Loaded job '${loaded.job_name}' (${loaded.parts.length} unique part definitions).`);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const hasBlockers = Boolean(
    preflight && preflight.issues.some((i) => i.severity === "blocker")
  );
  const canRunNesting = Boolean(
    health && token && currentRequest && !hasBlockers && !isSolving
  );
  const blockReason = !health
    ? "Backend API offline"
    : !token
      ? "Enter session token first"
      : !currentRequest
        ? "Add parts and stock sheets first"
        : hasBlockers
          ? "Resolve Pre-Flight blockers first"
          : null;

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <HeaderBar
        health={health}
        healthError={healthError}
        hasToken={Boolean(token)}
        onOpenTokenModal={() => {
          setTokenDraft(token);
          setTokenModalOpen(true);
        }}
        timeLimitSec={timeLimitSec}
        onChangeTimeLimit={setTimeLimitSec}
        isSolving={isSolving}
        elapsedSec={elapsedSec}
        canRunNesting={canRunNesting}
        blockReason={blockReason}
        onRunNesting={handleRunNesting}
        onCancelNesting={handleCancelNesting}
        onSaveJob={handleSaveJob}
        onLoadJobFile={handleLoadJobFile}
        activeJob={displayedResult}
        selectedStrategy={selectedStrategy}
        dxfMode={dxfMode}
        onChangeDxfMode={setDxfMode}
        onDownloadDxf={() => {
          if (!displayedResult) return;
          downloadBlobEndpoint(
            buildExportDxfPath(displayedResult.job_id, dxfMode, selectedStrategy),
            `${jobName}_${dxfMode}.dxf`
          ).catch((e) => setErrorBanner(e.message));
        }}
        onOpenShopSheet={() => {
          if (!displayedResult) return;
          openHtmlEndpointInNewTab(
            buildShopSheetPath(displayedResult.job_id, selectedStrategy)
          );
        }}
        onOpenCamRecipe={() => {
          if (!displayedResult) return;
          openHtmlEndpointInNewTab(
            buildCamRecipePath(displayedResult.job_id, "html", selectedStrategy)
          );
        }}
        onDownloadCalibrationDxf={() => {
          downloadBlobEndpoint(
            buildCalibrationTestCutPath(dxfMode),
            `calibration_test_cut_${dxfMode}.dxf`
          ).catch((e) => setErrorBanner(e.message));
        }}
        onDownloadManifest={(fmt) => {
          if (!displayedResult) return;
          downloadBlobEndpoint(
            buildManifestPath(displayedResult.job_id, fmt, selectedStrategy),
            `${displayedResult.job_id}_manifest.${fmt}`
          ).catch((e) => setErrorBanner(e.message));
        }}
      />

      {/* Error & Info Banners */}
      {(errorBanner || infoToast) && (
        <div className="mx-4 mt-3 flex flex-col gap-2">
          {errorBanner && (
            <div className="flex items-center justify-between rounded border border-rose-700 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
              <span>{errorBanner}</span>
              <button
                type="button"
                onClick={() => setErrorBanner(null)}
                className="ml-4 font-bold text-rose-300 hover:text-white"
              >
                &times;
              </button>
            </div>
          )}
          {infoToast && (
            <div className="flex items-center justify-between rounded border border-emerald-700 bg-emerald-950/50 px-3 py-2 text-xs text-emerald-200">
              <span>{infoToast}</span>
              <button
                type="button"
                onClick={() => setInfoToast(null)}
                className="ml-4 font-bold text-emerald-300 hover:text-white"
              >
                &times;
              </button>
            </div>
          )}
        </div>
      )}

      {/* Main 2-Column Shop-Floor Workspace */}
      <main className="grid flex-1 grid-cols-1 gap-4 p-4 lg:grid-cols-12">
        {/* Left Control Column */}
        <aside className="flex flex-col gap-3 lg:col-span-4">
          <MachinePanel
            machine={machine}
            material={material}
            onChangeMachine={setMachine}
            onChangeMaterial={setMaterial}
          />
          <StockPanel sheets={stockSheets} onChangeSheets={setStockSheets} />
          <PartsPanel
            fonts={fonts}
            parts={parts}
            onChangeParts={setParts}
            onError={(msg) => setErrorBanner(msg)}
          />
        </aside>

        {/* Right Live Workspace */}
        <section className="flex flex-col gap-3 lg:col-span-8">
          <PreFlightPanel
            report={preflight}
            loading={preflightLoading}
            onRefresh={refreshPreflight}
          />

          {displayedResult && (
            <>
              <CandidateTabs
                candidates={displayedResult.candidates}
                selectedStrategy={selectedStrategy}
                onSelectStrategy={setSelectedStrategy}
                unplacedParts={displayedResult.unplaced_parts}
                kpis={displayedResult.kpis}
              />
              <KpiStrip
                kpis={displayedResult.kpis}
                validation={displayedResult.validation}
              />
            </>
          )}

          <SheetCanvas
            sheets={displayedResult?.sheets || []}
            parts={parts}
            warnings={displayedResult?.warnings || []}
            clearanceMm={machine.clearance_mm}
            kerfNotice={
              displayedResult?.kerf_notice ||
              "Exported DXF ($INSUNITS=4, mm) contains exact 1:1 finished part outlines. Apply tool kerf compensation in CAM."
            }
            camDisclaimer={
              displayedResult?.cam_disclaimer ||
              "Verify in your CAM software and run an air cut or scrap test cut before production."
            }
            onSaveOffcut={handleSaveOffcut}
          />
        </section>
      </main>

      {/* Standalone Token Modal (when opened without start_dev.ps1) */}
      {tokenModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-md rounded-lg border border-slate-700 bg-slate-900 p-4 shadow-2xl">
            <h3 className="text-sm font-bold text-white">
              WoodNest Local Session Token
            </h3>
            <p className="mt-1 text-xs text-slate-400">
              Paste the <code>X-WoodNest-Token</code> printed by{" "}
              <code>backend/main.py</code> (automatically injected when launched
              via <code>scripts/start_dev.ps1</code>).
            </p>
            <input
              type="text"
              value={tokenDraft}
              onChange={(e) => setTokenDraft(e.target.value)}
              placeholder="Paste session token..."
              className="mt-3 w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-xs text-slate-100"
            />
            <div className="mt-3 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setTokenModalOpen(false)}
                className="rounded border border-slate-700 px-3 py-1 text-xs text-slate-300"
              >
                Close
              </button>
              <button
                type="button"
                onClick={() => {
                  setRuntimeToken(tokenDraft);
                  setTokenState(tokenDraft.trim());
                  setTokenModalOpen(false);
                }}
                className="rounded bg-amber-500 px-3 py-1 text-xs font-bold text-slate-950"
              >
                Save Token
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
export default App;
