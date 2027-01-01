import React, { useMemo, useState } from "react";
import { Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { ingestCad, ingestText } from "../api/client";
import type {
  CadImportResult,
  FontEntry,
  NormalizedPart,
  RotationDeg,
} from "../types/schemas";
import { buildPartPreviewPath } from "../utils/geometry";

interface PartsPanelProps {
  fonts: FontEntry[];
  parts: NormalizedPart[];
  onChangeParts: (parts: NormalizedPart[]) => void;
  onError: (msg: string) => void;
}

function pickPreferredFontPath(fonts: FontEntry[]): string {
  if (fonts.length === 0) return "";
  const exactRules = [
    (f: FontEntry) => /(?:^|[\\/])arialbd\.(ttf|otf)$/i.test(f.path),
    (f: FontEntry) => /(?:^|[\\/])segoeuib\.(ttf|otf)$/i.test(f.path),
    (f: FontEntry) => /dejavu.*sans.*bold/i.test(f.name) && !/oblique|italic|condensed/i.test(f.name),
    (f: FontEntry) => /liberation.*sans.*bold/i.test(f.name) && !/italic/i.test(f.name),
    (f: FontEntry) => /bold/i.test(f.name) && !/narrow|italic|oblique|cond/i.test(f.name),
    (f: FontEntry) => /(?:^|[\\/])arial\.(ttf|otf)$/i.test(f.path),
  ];
  for (const rule of exactRules) {
    const match = fonts.find(rule);
    if (match) return match.path;
  }
  return fonts[0].path;
}

export const PartsPanel: React.FC<PartsPanelProps> = ({
  fonts,
  parts,
  onChangeParts,
  onError,
}) => {
  const [tab, setTab] = useState<"text" | "cad">("text");
  const [selectedFont, setSelectedFont] = useState<string>("");
  const [textMode, setTextMode] = useState<"sign" | "manual">("sign");
  const [textInput, setTextInput] = useState("SHREE RAM");
  const [capHeight, setCapHeight] = useState(300);
  const [signCopies, setSignCopies] = useState(1);
  const [manualQty, setManualQty] = useState(1);
  const [useStretch, setUseStretch] = useState(false);
  const [stretchW, setStretchW] = useState(300);
  const [stretchH, setStretchH] = useState(300);
  const [busy, setBusy] = useState(false);

  // CAD upload + Unit Confirmation + Open-Contour Join state
  const [cadFile, setCadFile] = useState<File | null>(null);
  const [cadPreview, setCadPreview] = useState<CadImportResult | null>(null);
  const [cadUnit, setCadUnit] = useState<"mm" | "cm" | "inch">("mm");
  const [filterBgRect, setFilterBgRect] = useState(true);
  const [keepInnerGrouped, setKeepInnerGrouped] = useState(true);
  const [stitchTolMm, setStitchTolMm] = useState<0.05 | 0.2 | 0.5>(0.05);
  const [openContourGapMm, setOpenContourGapMm] = useState<number | null>(null);
  const [cadGrainAngle, setCadGrainAngle] = useState<RotationDeg>(0);

  const effectiveFontPath = useMemo(() => {
    if (selectedFont) return selectedFont;
    return pickPreferredFontPath(fonts);
  }, [selectedFont, fonts]);

  const appendOrMergeParts = (incoming: NormalizedPart[]) => {
    const merged = [...parts];
    for (const np of incoming) {
      const existingIdx = merged.findIndex(
        (p) =>
          p.part_id === np.part_id &&
          p.sign_name === np.sign_name &&
          Math.abs(p.width_mm - np.width_mm) < 0.01 &&
          Math.abs(p.height_mm - np.height_mm) < 0.01
      );
      if (existingIdx >= 0) {
        merged[existingIdx] = {
          ...merged[existingIdx],
          quantity: merged[existingIdx].quantity + np.quantity,
        };
      } else {
        merged.push(np);
      }
    }
    onChangeParts(merged);
  };

  const handleAddTextParts = async () => {
    if (!effectiveFontPath) {
      onError("No font available. Check backend connection or C:\\Windows\\Fonts.");
      return;
    }
    if (!textInput.trim()) {
      onError("Enter characters or a sign phrase first.");
      return;
    }
    setBusy(true);
    try {
      const quantities: Record<string, number> = {};
      if (textMode === "manual") {
        for (const ch of textInput) {
          if (!/\s/.test(ch)) quantities[ch] = manualQty;
        }
      }
      const res = await ingestText({
        font_path: effectiveFontPath,
        text: textInput,
        mode: textMode,
        cap_height_mm: capHeight,
        stretch_wh_mm: useStretch ? [stretchW, stretchH] : null,
        quantities: textMode === "manual" ? quantities : null,
      });
      const scaledParts =
        textMode === "sign" && signCopies > 1
          ? res.parts.map((p) => ({ ...p, quantity: p.quantity * signCopies }))
          : res.parts;
      appendOrMergeParts(scaledParts);
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleLoadSampleOrder = async () => {
    if (!effectiveFontPath) {
      onError("No font available to build the sample order.");
      return;
    }
    setBusy(true);
    try {
      const large = await ingestText({
        font_path: effectiveFontPath,
        text: "ABLTOV",
        mode: "manual",
        cap_height_mm: 300,
        quantities: { A: 12, B: 12, L: 12, T: 12, O: 12, V: 12 },
      });
      const small = await ingestText({
        font_path: effectiveFontPath,
        text: "I",
        mode: "manual",
        cap_height_mm: 80,
        quantities: { I: 5 },
      });
      onChangeParts([...large.parts, ...small.parts]);
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const runCadPreview = async (
    file: File,
    tol: 0.05 | 0.2 | 0.5,
    grouped: boolean,
    unitOverride?: "mm" | "cm" | "inch"
  ) => {
    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    setBusy(true);
    setOpenContourGapMm(null);
    try {
      const res = await ingestCad({
        file,
        confirmed_unit: unitOverride ?? (ext === "svg" ? cadUnit : undefined),
        filter_background_rect: filterBgRect,
        grain_angle_deg: cadGrainAngle,
        stitch_tol_mm: tol,
        keep_inner_grouped: grouped,
      });
      setCadPreview(res);
      if (
        res.detected_unit === "mm" ||
        res.detected_unit === "cm" ||
        res.detected_unit === "inch"
      ) {
        setCadUnit(res.detected_unit);
      }
    } catch (err) {
      setCadPreview(null);
      const msg = err instanceof Error ? err.message : String(err);
      const gapMatch = msg.match(/open contour.*gap\s+([\d.]+)\s*mm/i);
      if (gapMatch) {
        setOpenContourGapMm(Number(gapMatch[1]));
      }
      onError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleCadSelected = async (file: File) => {
    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    if (ext === "cdr" || ext === "dwg") {
      onError(
        `Unsupported proprietary .${ext.toUpperCase()} file. Please export as DXF (R2010/R2018) or SVG from CorelDRAW/AutoCAD.`
      );
      return;
    }
    setCadFile(file);
    setStitchTolMm(0.05);
    await runCadPreview(file, 0.05, keepInnerGrouped);
  };

  const handleConfirmAddCad = async () => {
    if (!cadFile) return;
    setBusy(true);
    try {
      const res = await ingestCad({
        file: cadFile,
        confirmed_unit: cadUnit,
        filter_background_rect: filterBgRect,
        grain_angle_deg: cadGrainAngle,
        stitch_tol_mm: stitchTolMm,
        keep_inner_grouped: keepInnerGrouped,
      });
      if (res.parts.length === 0) {
        onError("No closed parts extracted after unit confirmation.");
        return;
      }
      appendOrMergeParts(res.parts);
      setCadFile(null);
      setCadPreview(null);
      setOpenContourGapMm(null);
      setStitchTolMm(0.05);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const gapMatch = msg.match(/open contour.*gap\s+([\d.]+)\s*mm/i);
      if (gapMatch) {
        setOpenContourGapMm(Number(gapMatch[1]));
      }
      onError(msg);
    } finally {
      setBusy(false);
    }
  };

  const totalPieceCount = parts.reduce((acc, p) => acc + p.quantity, 0);

  return (
    <div className="flex flex-1 flex-col min-h-0">
      {/* Compact Input Builder Section */}
      <div className="shrink-0 border-b border-[var(--wn-border)] p-3">
        <div className="mb-2.5 flex items-center justify-between">
          <div className="inline-flex rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setTab("text")}
              className={`rounded px-2.5 py-1 font-medium transition ${
                tab === "text"
                  ? "bg-[var(--wn-bg-elevated)] text-[var(--wn-text)] shadow-sm"
                  : "text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              Text / Sign
            </button>
            <button
              type="button"
              onClick={() => setTab("cad")}
              className={`rounded px-2.5 py-1 font-medium transition ${
                tab === "cad"
                  ? "bg-[var(--wn-bg-elevated)] text-[var(--wn-text)] shadow-sm"
                  : "text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
              }`}
            >
              CAD (.DXF/.SVG)
            </button>
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={handleLoadSampleOrder}
            className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-xs font-medium text-amber-400 transition hover:bg-amber-500/20 disabled:opacity-40"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Sample (77)
          </button>
        </div>

        {tab === "text" ? (
          <div className="flex flex-col gap-2.5 text-[13px]">
            <div className="flex items-center justify-between gap-2">
              <select
                value={effectiveFontPath}
                onChange={(e) => setSelectedFont(e.target.value)}
                className="min-w-0 flex-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 text-[13px] text-[var(--wn-text)] outline-none focus:border-amber-500"
              >
                {fonts.map((f) => (
                  <option key={f.path} value={f.path}>
                    {f.name}
                  </option>
                ))}
              </select>
              <div className="inline-flex shrink-0 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setTextMode("sign")}
                  className={`rounded px-2 py-1 font-medium ${
                    textMode === "sign"
                      ? "bg-amber-500 text-slate-950"
                      : "text-[var(--wn-text-muted)]"
                  }`}
                >
                  Sign
                </button>
                <button
                  type="button"
                  onClick={() => setTextMode("manual")}
                  className={`rounded px-2 py-1 font-medium ${
                    textMode === "manual"
                      ? "bg-amber-500 text-slate-950"
                      : "text-[var(--wn-text-muted)]"
                  }`}
                >
                  Chars
                </button>
              </div>
            </div>

            <div className="grid grid-cols-12 gap-1.5">
              <input
                type="text"
                value={textInput}
                onChange={(e) => setTextInput(e.target.value)}
                placeholder={textMode === "sign" ? "SHREE RAM" : "ABLTOV"}
                className="col-span-6 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 text-[13px] text-[var(--wn-text)] outline-none focus:border-amber-500"
              />
              <label className="col-span-3 flex items-center gap-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1.5 text-xs text-[var(--wn-text-muted)]">
                <span>H</span>
                <input
                  type="number"
                  min={10}
                  value={capHeight}
                  onChange={(e) =>
                    setCapHeight(Math.max(10, Number(e.target.value) || 100))
                  }
                  className="min-w-0 flex-1 bg-transparent text-right font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none"
                />
              </label>
              <label className="col-span-3 flex items-center gap-1 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1.5 text-xs text-[var(--wn-text-muted)]">
                <span>&times;</span>
                <input
                  type="number"
                  min={1}
                  value={textMode === "sign" ? signCopies : manualQty}
                  onChange={(e) => {
                    const v = Math.max(1, Math.round(Number(e.target.value) || 1));
                    if (textMode === "sign") setSignCopies(v);
                    else setManualQty(v);
                  }}
                  className="min-w-0 flex-1 bg-transparent text-right font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none"
                />
              </label>
            </div>

            <div className="flex items-center justify-between gap-2">
              <label className="flex cursor-pointer items-center gap-1.5 text-xs text-[var(--wn-text-muted)]">
                <input
                  type="checkbox"
                  className="accent-amber-500"
                  checked={useStretch}
                  onChange={(e) => setUseStretch(e.target.checked)}
                />
                Stretch W&times;H
              </label>

              <button
                type="button"
                disabled={busy}
                onClick={handleAddTextParts}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--wn-border-strong)] bg-[var(--wn-bg-elevated)] px-3 py-1.5 text-[13px] font-semibold text-[var(--wn-text)] transition hover:border-amber-500/60 hover:text-amber-400 disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" />
                {busy ? "Extracting..." : "Add Letters"}
              </button>
            </div>

            {useStretch && (
              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <label className="flex items-center justify-between rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1 text-[var(--wn-text-muted)]">
                  W (mm)
                  <input
                    type="number"
                    min={10}
                    value={stretchW}
                    onChange={(e) =>
                      setStretchW(Math.max(10, Number(e.target.value) || 100))
                    }
                    className="w-16 bg-transparent text-right font-mono text-[var(--wn-text)] outline-none"
                  />
                </label>
                <label className="flex items-center justify-between rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1 text-[var(--wn-text-muted)]">
                  H (mm)
                  <input
                    type="number"
                    min={10}
                    value={stretchH}
                    onChange={(e) =>
                      setStretchH(Math.max(10, Number(e.target.value) || 100))
                    }
                    className="w-16 bg-transparent text-right font-mono text-[var(--wn-text)] outline-none"
                  />
                </label>
              </div>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-2 text-xs">
            <label className="flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-[var(--wn-border-strong)] bg-[var(--wn-bg-elevated)] p-2.5 text-center text-[var(--wn-text)] transition hover:border-amber-500">
              <Upload className="h-4 w-4 text-amber-400" />
              <div className="text-left">
                <div className="text-xs font-semibold">
                  {cadFile ? cadFile.name : "Choose .DXF or .SVG file"}
                </div>
                <div className="text-[10px] text-[var(--wn-text-muted)]">
                  .CDR / .DWG must be exported as DXF/SVG
                </div>
              </div>
              <input
                type="file"
                accept=".dxf,.svg,.cdr,.dwg"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) handleCadSelected(f);
                  e.currentTarget.value = "";
                }}
              />
            </label>

            <div className="flex flex-col gap-1.5 text-xs text-[var(--wn-text-muted)]">
              <div className="flex items-center justify-between gap-2">
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    className="accent-amber-500"
                    checked={filterBgRect}
                    onChange={(e) => setFilterBgRect(e.target.checked)}
                  />
                  Filter SVG bg &lt;rect&gt;
                </label>
                <label className="flex items-center gap-1">
                  Grain&deg;:
                  <select
                    value={cadGrainAngle}
                    onChange={(e) =>
                      setCadGrainAngle(Number(e.target.value) as RotationDeg)
                    }
                    className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-1.5 py-0.5 font-mono text-[var(--wn-text)]"
                  >
                    <option value={0}>0&deg;</option>
                    <option value={90}>90&deg;</option>
                    <option value={180}>180&deg;</option>
                    <option value={270}>270&deg;</option>
                  </select>
                </label>
              </div>
              <label className="flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  className="accent-amber-500"
                  checked={keepInnerGrouped}
                  onChange={(e) => {
                    const next = e.target.checked;
                    setKeepInnerGrouped(next);
                    if (cadFile) {
                      runCadPreview(cadFile, stitchTolMm, next);
                    }
                  }}
                />
                Keep inner shapes grouped (holes stay locked to outer part)
              </label>
            </div>

            {openContourGapMm !== null && cadFile && (
              <div className="rounded-md border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs">
                <div className="font-semibold text-rose-300">
                  Open contour detected ({openContourGapMm.toFixed(3)} mm gap)
                </div>
                <div className="mt-1 text-[11px] text-[var(--wn-text-muted)]">
                  Default strict stitch is 0.05 mm. Join open contours manually:
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {([0.05, 0.2, 0.5] as const).map((tol) => (
                    <button
                      key={tol}
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setStitchTolMm(tol);
                        runCadPreview(cadFile, tol, keepInnerGrouped, cadUnit);
                      }}
                      className={`rounded border px-2 py-1 font-mono text-[11px] font-semibold transition ${
                        stitchTolMm === tol
                          ? "border-amber-500 bg-amber-500 text-slate-950"
                          : "border-[var(--wn-border-strong)] bg-[var(--wn-bg-panel)] text-[var(--wn-text)] hover:border-amber-500"
                      }`}
                    >
                      Join &le; {tol.toFixed(2)} mm
                    </button>
                  ))}
                </div>
              </div>
            )}

            {cadPreview && (
              <div className="rounded-md border border-amber-500/40 bg-amber-500/10 p-2">
                <div className="text-[11px] font-semibold text-amber-400">
                  Unit Confirmation Gate
                </div>
                <div className="mt-0.5 font-mono text-[10px] text-[var(--wn-text)]">
                  Detected: <strong>{cadPreview.detected_unit}</strong>
                  {cadPreview.bbox_raw &&
                    ` · Raw ${(cadPreview.bbox_raw[2] - cadPreview.bbox_raw[0]).toFixed(1)}×${(
                      cadPreview.bbox_raw[3] - cadPreview.bbox_raw[1]
                    ).toFixed(1)}`}
                  {cadPreview.bbox_mm &&
                    ` · ${(cadPreview.bbox_mm[2] - cadPreview.bbox_mm[0]).toFixed(1)}×${(
                      cadPreview.bbox_mm[3] - cadPreview.bbox_mm[1]
                    ).toFixed(1)} mm`}
                </div>
                {cadPreview.repair_log.length > 0 && (
                  <div className="mt-1 rounded bg-[var(--wn-bg-app)] px-1.5 py-0.5 text-[10px] text-emerald-400">
                    {cadPreview.repair_log.join(" | ")}
                  </div>
                )}
                {cadPreview.warnings.length > 0 && (
                  <div className="mt-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                    {cadPreview.warnings.join(" | ")}
                  </div>
                )}
                <div className="mt-1.5 flex gap-1.5">
                  <select
                    value={cadUnit}
                    onChange={(e) =>
                      setCadUnit(e.target.value as "mm" | "cm" | "inch")
                    }
                    className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-2 py-1 text-[11px] text-[var(--wn-text)]"
                  >
                    <option value="mm">mm</option>
                    <option value="cm">cm</option>
                    <option value="inch">inch</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleConfirmAddCad}
                    className="flex-1 rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                  >
                    Confirm &amp; Add
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Dedicated Full-Height Scrollable Active Queue */}
      <div className="flex items-center justify-between px-3 py-2 text-xs text-[var(--wn-text-muted)]">
        <span>
          Active Queue · <strong className="font-mono text-[var(--wn-text)]">{totalPieceCount}</strong> pcs ({parts.length} shapes)
        </span>
        {parts.length > 0 && (
          <button
            type="button"
            onClick={() => onChangeParts([])}
            className="text-xs font-medium text-rose-400 hover:underline"
          >
            Clear
          </button>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-1.5 overflow-y-auto scroll-smooth px-3 pb-3 studio-scroll">
        {parts.length === 0 ? (
          <div className="my-auto rounded-md border border-dashed border-[var(--wn-border)] p-4 text-center text-[13px] text-[var(--wn-text-muted)]">
            No parts queued. Add a sign phrase, upload CAD, or click{" "}
            <strong className="text-amber-400">Sample (77)</strong>.
          </div>
        ) : (
          parts.map((p, idx) => (
            <div
              key={`${p.part_id}_${idx}`}
              className="flex items-center gap-2.5 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-2 text-[13px] transition hover:border-[var(--wn-border-strong)]"
            >
              <svg
                viewBox={`0 0 ${Math.max(1, p.width_mm)} ${Math.max(1, p.height_mm)}`}
                className="h-9 w-9 shrink-0 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-1"
              >
                <path
                  d={buildPartPreviewPath(p)}
                  fill="#f59e0b"
                  fillRule="evenodd"
                />
              </svg>

              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="font-semibold text-[var(--wn-text)]">
                    {p.label}
                  </span>
                  {p.sign_name && (
                    <span className="truncate rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-1.5 py-0.5 text-[11px] text-[var(--wn-text-muted)]">
                      {p.sign_name}
                    </span>
                  )}
                </div>
                <div className="font-mono text-[11px] tabular-nums text-[var(--wn-text-muted)]">
                  {p.width_mm.toFixed(1)}&times;{p.height_mm.toFixed(1)} mm ·{" "}
                  {(p.area_mm2 / 100).toFixed(1)} cm&sup2;
                </div>
              </div>

              <select
                value={p.grain_angle_deg}
                title="Part grain angle"
                onChange={(e) => {
                  const g = Number(e.target.value) as RotationDeg;
                  onChangeParts(
                    parts.map((item, i) =>
                      i === idx ? { ...item, grain_angle_deg: g } : item
                    )
                  );
                }}
                className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-1.5 py-1 font-mono text-[11px] text-[var(--wn-text-muted)]"
              >
                <option value={0}>0&deg;</option>
                <option value={90}>90&deg;</option>
                <option value={180}>180&deg;</option>
                <option value={270}>270&deg;</option>
              </select>

              <input
                type="number"
                min={1}
                value={p.quantity}
                onChange={(e) => {
                  const q = Math.max(1, Math.round(Number(e.target.value) || 1));
                  onChangeParts(
                    parts.map((item, i) =>
                      i === idx ? { ...item, quantity: q } : item
                    )
                  );
                }}
                className="w-12 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-panel)] px-1.5 py-1 text-center font-mono text-xs tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
              />

              <button
                type="button"
                onClick={() => onChangeParts(parts.filter((_, i) => i !== idx))}
                className="rounded p-1 text-[var(--wn-text-muted)] hover:bg-rose-500/15 hover:text-rose-400"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
