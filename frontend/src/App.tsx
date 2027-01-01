import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { X } from "lucide-react";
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
  ingestText,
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
  extra_clearance_mm: 2.0,
  clearance_mm: 8.0,
  margin_mm: 15.0,
  small_part_threshold_cm2: 300.0,
  nest_direction: "auto",
};

const INITIAL_MATERIAL: MaterialSettings = {
  preset: "plywood_grain",
  thickness_mm: 18.0,
  rotation_step_deg: 180,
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

function pickBoldFontPath(fonts: FontEntry[]): string {
  const exactRules = [
    (f: FontEntry) => /(?:^|[\\/])arialbd\.(ttf|otf)$/i.test(f.path),
    (f: FontEntry) => /(?:^|[\\/])segoeuib\.(ttf|otf)$/i.test(f.path),
    (f: FontEntry) =>
      /bold/i.test(f.name) && !/narrow|italic|oblique|cond/i.test(f.name),
  ];
  for (const r of exactRules) {
    const m = fonts.find(r);
    if (m) return m.path;
  }
  return fonts[0]?.path || "";
}

export const App: React.FC = () => {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [sidebarTab, setSidebarTab] = useState<"parts" | "stock" | "machine">("parts");

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [token, setTokenState] = useState<string>(getRuntimeToken());

  const [fonts, setFonts] = useState<FontEntry[]>([]);
  const [jobName, setJobName] = useState<string>("woodnest_job");
  const [machine, setMachine] = useState<MachineSettings>(INITIAL_MACHINE);
  const [material, setMaterial] = useState<MaterialSettings>(INITIAL_MATERIAL);
  const [stockSheets, setStockSheets] = useState<StockSheet[]>(INITIAL_STOCK);
  const [parts, setParts] = useState<NormalizedPart[]>([]);
  const [timeLimitSec, setTimeLimitSec] = useState<5 | 10 | 30>(10);
  const [dxfMode, setDxfMode] = useState<"polyline_arc" | "smooth">("polyline_arc");

  const [preflight, setPreflight] = useState<PreFlightReport | null>(null);

  const [isSolving, setIsSolving] = useState(false);
  const [activeSolveId, setActiveSolveId] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [lastJob, setLastJob] = useState<NestJobResponse | null>(null);
  const [solvedSignature, setSolvedSignature] = useState<string | null>(null);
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
    } catch {
      // Status dot shows missing token cleanly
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

  const currentSignature = useMemo(() => {
    if (!currentRequest) return "";
    return JSON.stringify({
      machine: currentRequest.machine,
      material: currentRequest.material,
      stock_sheets: currentRequest.stock_sheets,
      parts: currentRequest.parts.map((p) => ({
        id: p.part_id,
        qty: p.quantity,
        grain: p.grain_angle_deg,
      })),
      time_limit_sec: currentRequest.time_limit_sec,
    });
  }, [currentRequest]);

  const isResultStale = Boolean(
    lastJob && solvedSignature && currentSignature !== solvedSignature
  );

  const refreshPreflight = useCallback(async () => {
    if (!currentRequest) {
      setPreflight(null);
      return;
    }
    try {
      const rep = await runPreflightCheck(currentRequest);
      setPreflight(rep);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  }, [currentRequest]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      refreshPreflight();
    }, 220);
    return () => window.clearTimeout(id);
  }, [refreshPreflight]);

  const stopElapsedTimer = () => {
    if (solveTimerRef.current !== null) {
      window.clearInterval(solveTimerRef.current);
      solveTimerRef.current = null;
    }
  };

  const executeNestRequest = async (req: NestJobRequest) => {
    setErrorBanner(null);
    setInfoToast(null);
    setIsSolving(true);
    setElapsedSec(0);
    const tStart = performance.now();
    solveTimerRef.current = window.setInterval(() => {
      setElapsedSec((performance.now() - tStart) / 1000);
    }, 100);

    try {
      const started = await startNestJob(req);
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
        setSolvedSignature(
          JSON.stringify({
            machine: req.machine,
            material: req.material,
            stock_sheets: req.stock_sheets,
            parts: req.parts.map((p) => ({
              id: p.part_id,
              qty: p.quantity,
              grain: p.grain_angle_deg,
            })),
            time_limit_sec: req.time_limit_sec,
          })
        );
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

  const handleRunNesting = () => {
    if (currentRequest) {
      executeNestRequest(currentRequest);
    }
  };

  const handleQuickDemo = async () => {
    const fontPath = pickBoldFontPath(fonts);
    if (!fontPath) {
      setErrorBanner("No font available or session token missing (click status dot top-left).");
      return;
    }
    try {
      const large = await ingestText({
        font_path: fontPath,
        text: "ABLTOV",
        mode: "manual",
        cap_height_mm: 300,
        quantities: { A: 12, B: 12, L: 12, T: 12, O: 12, V: 12 },
      });
      const small = await ingestText({
        font_path: fontPath,
        text: "I",
        mode: "manual",
        cap_height_mm: 80,
        quantities: { I: 5 },
      });
      const demoParts = [...large.parts, ...small.parts];
      setParts(demoParts);
      const demoReq: NestJobRequest = {
        job_name: "sample_77_letters",
        machine,
        material,
        stock_sheets: stockSheets,
        parts: demoParts,
        time_limit_sec: timeLimitSec,
        unit_confirmed: true,
      };
      await executeNestRequest(demoReq);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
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
      setInfoToast(
        `Saved offcut '${sheet.name}' (${sheet.width_mm.toFixed(0)}x${sheet.height_mm.toFixed(0)} mm) to Stock.`
      );
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSaveJob = async () => {
    if (!currentRequest) {
      setErrorBanner("Add at least 1 part and 1 stock sheet before saving.");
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
      setInfoToast(
        `Loaded '${loaded.job_name}' (${loaded.parts.length} part definitions).`
      );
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
      ? "Click status dot top-left to enter session token"
      : !currentRequest
        ? "Add parts and stock sheets first"
        : hasBlockers
          ? "Resolve Pre-Flight blockers first"
          : null;

  const totalPartsQty = parts.reduce((acc, p) => acc + p.quantity, 0);
  const totalSheetsQty = stockSheets.reduce((acc, s) => acc + s.quantity, 0);
  const showContextBar = Boolean(
    (displayedResult &&
      (displayedResult.candidates.length > 1 ||
        displayedResult.unplaced_parts.length > 0)) ||
      (preflight && preflight.issues.length > 0) ||
      (displayedResult && displayedResult.warnings.length > 0)
  );

  return (
    <div
      className={`flex h-screen w-screen flex-col overflow-hidden bg-[var(--wn-bg-app)] text-[var(--wn-text)] ${
        theme === "light" ? "theme-light" : ""
      }`}
    >
      <HeaderBar
        health={health}
        healthError={healthError}
        hasToken={Boolean(token)}
        tokenValue={token}
        onSaveToken={(tok) => {
          setRuntimeToken(tok);
          setTokenState(tok.trim());
        }}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        timeLimitSec={timeLimitSec}
        onChangeTimeLimit={setTimeLimitSec}
        isSolving={isSolving}
        isResultStale={isResultStale}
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

      {/* Main Locked Studio Workspace */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {/* Left Inspector Sidebar (400px fixed, 3 clean tabs) */}
        <aside className="flex w-[400px] shrink-0 flex-col min-h-0 border-r border-[var(--wn-border)] bg-[var(--wn-bg-panel)]">
          {/* 3 Clean Top Tabs */}
          <div className="grid shrink-0 grid-cols-3 border-b border-[var(--wn-border)] text-[13px]">
            <button
              type="button"
              onClick={() => setSidebarTab("parts")}
              className={`border-b-2 py-2.5 font-medium transition ${
                sidebarTab === "parts"
                  ? "border-amber-500 text-amber-400"
                  : "border-transparent text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              Parts <span className="font-mono text-xs">({totalPartsQty})</span>
            </button>
            <button
              type="button"
              onClick={() => setSidebarTab("stock")}
              className={`border-b-2 py-2.5 font-medium transition ${
                sidebarTab === "stock"
                  ? "border-amber-500 text-amber-400"
                  : "border-transparent text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              Stock <span className="font-mono text-xs">({totalSheetsQty})</span>
            </button>
            <button
              type="button"
              onClick={() => setSidebarTab("machine")}
              className={`border-b-2 py-2.5 font-medium transition ${
                sidebarTab === "machine"
                  ? "border-amber-500 text-amber-400"
                  : "border-transparent text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              Machine
            </button>
          </div>

          {/* Active Sidebar Tab Content */}
          {sidebarTab === "parts" && (
            <>
              <PartsPanel
                fonts={fonts}
                parts={parts}
                onChangeParts={setParts}
                onError={(msg) => setErrorBanner(msg)}
              />
              {/* Compact Active Machine & Stock Summary Pill */}
              <div className="flex shrink-0 items-center justify-between gap-2 border-t border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-3 py-2 text-xs text-[var(--wn-text-muted)]">
                <button
                  type="button"
                  onClick={() => setSidebarTab("machine")}
                  className="truncate text-left hover:text-[var(--wn-text)]"
                  title="Click to edit Machine & Material"
                >
                  {machine.preset === "cnc_router" ? "CNC" : "Laser"}{" "}
                  <span className="font-mono">{machine.bit_diameter_mm}mm</span> ·{" "}
                  <span className="font-mono">{machine.clearance_mm}mm</span> gap ·{" "}
                  {material.preset === "plywood_grain"
                    ? "Ply 0°/180°"
                    : material.rotation_step_deg === 15
                      ? "MDF 15°"
                      : "MDF 90°"}
                  {" · "}
                  {(machine.nest_direction ?? "auto") === "along_x"
                    ? "Along X"
                    : (machine.nest_direction ?? "auto") === "along_y"
                      ? "Along Y"
                      : "Auto"}
                </button>
                <button
                  type="button"
                  onClick={() => setSidebarTab("stock")}
                  className="shrink-0 font-mono text-xs font-semibold text-amber-400 hover:underline"
                  title="Click to edit Stock & Offcuts"
                >
                  {stockSheets.length} stock
                </button>
              </div>
            </>
          )}

          {sidebarTab === "stock" && (
            <StockPanel sheets={stockSheets} onChangeSheets={setStockSheets} />
          )}

          {sidebarTab === "machine" && (
            <MachinePanel
              machine={machine}
              material={material}
              onChangeMachine={setMachine}
              onChangeMaterial={setMaterial}
            />
          )}
        </aside>

        {/* Right Live Viewport */}
        <section className="relative flex flex-1 flex-col min-h-0 overflow-hidden">
          <KpiStrip
            kpis={displayedResult?.kpis || null}
            validation={displayedResult?.validation || null}
            isStale={isResultStale}
          />

          {/* Compact Contextual Strip (Dual Solve / Knapsack / Alert Popover Pill) */}
          {showContextBar && (
            <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-3 py-1.5">
              <div className="flex flex-wrap items-center gap-2">
                {displayedResult && (
                  <CandidateTabs
                    candidates={displayedResult.candidates}
                    selectedStrategy={selectedStrategy}
                    onSelectStrategy={setSelectedStrategy}
                    unplacedParts={displayedResult.unplaced_parts}
                    kpis={displayedResult.kpis}
                  />
                )}
              </div>
              <PreFlightPanel
                report={preflight}
                shopWarnings={displayedResult?.warnings || []}
              />
            </div>
          )}

          {/* Hero Drafting Canvas */}
          <SheetCanvas
            sheets={displayedResult?.sheets || []}
            parts={parts}
            warnings={displayedResult?.warnings || []}
            clearanceMm={machine.clearance_mm}
            onSaveOffcut={handleSaveOffcut}
            onQuickDemo={handleQuickDemo}
          />

          {/* Floating Toast / Error Overlays (never shift layout) */}
          {(errorBanner || infoToast) && (
            <div className="pointer-events-none absolute right-4 top-14 z-50 flex max-w-md flex-col gap-2">
              {errorBanner && (
                <div className="pointer-events-auto flex items-start justify-between gap-3 rounded-lg border border-rose-500/50 bg-[var(--wn-bg-panel)] px-3 py-2 text-xs text-rose-300 shadow-2xl">
                  <span>{errorBanner}</span>
                  <button
                    type="button"
                    onClick={() => setErrorBanner(null)}
                    className="shrink-0 text-rose-400 hover:text-white"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
              {infoToast && (
                <div className="pointer-events-auto flex items-start justify-between gap-3 rounded-lg border border-emerald-500/40 bg-[var(--wn-bg-panel)] px-3 py-2 text-xs text-emerald-300 shadow-2xl">
                  <span>{infoToast}</span>
                  <button
                    type="button"
                    onClick={() => setInfoToast(null)}
                    className="shrink-0 text-emerald-400 hover:text-white"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Ultra-Slim Status Footer (28px) */}
          <footer className="flex h-7 shrink-0 items-center justify-between border-t border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-3 font-mono text-[11px] text-[var(--wn-text-subtle)]">
            <span className="truncate">
              DXF ($INSUNITS=4, mm) exports exact 1:1 finished outlines · Apply kerf in CAM &amp; run air/scrap cut before production.
            </span>
            <span className="hidden shrink-0 sm:inline">
              127.0.0.1 Local Studio
            </span>
          </footer>
        </section>
      </div>
    </div>
  );
};

export default App;
