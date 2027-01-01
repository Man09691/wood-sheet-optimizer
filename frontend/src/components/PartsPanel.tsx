import React, { useMemo, useState } from "react";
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

  // CAD upload + Unit Confirmation Gate state
  const [cadFile, setCadFile] = useState<File | null>(null);
  const [cadPreview, setCadPreview] = useState<CadImportResult | null>(null);
  const [cadUnit, setCadUnit] = useState<"mm" | "cm" | "inch">("mm");
  const [filterBgRect, setFilterBgRect] = useState(true);
  const [cadGrainAngle, setCadGrainAngle] = useState<RotationDeg>(0);

  const effectiveFontPath = useMemo(() => {
    if (selectedFont) return selectedFont;
    const arialBold = fonts.find((f) => /arialbd/i.test(f.path));
    return arialBold?.path || fonts[0]?.path || "";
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

  const handleCadSelected = async (file: File) => {
    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    if (ext === "cdr" || ext === "dwg") {
      onError(
        `Unsupported proprietary .${ext.toUpperCase()} file. Please export as DXF (R2010/R2018) or SVG from CorelDRAW/AutoCAD.`
      );
      return;
    }
    setCadFile(file);
    setBusy(true);
    try {
      const res = await ingestCad({
        file,
        confirmed_unit: ext === "svg" ? cadUnit : undefined,
        filter_background_rect: filterBgRect,
        grain_angle_deg: cadGrainAngle,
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
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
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
      });
      if (res.parts.length === 0) {
        onError("No closed parts extracted after unit confirmation.");
        return;
      }
      appendOrMergeParts(res.parts);
      setCadFile(null);
      setCadPreview(null);
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const totalPieceCount = parts.reduce((acc, p) => acc + p.quantity, 0);

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-900 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
          3. Parts Order ({totalPieceCount} pcs)
        </h2>
        <button
          type="button"
          disabled={busy}
          onClick={handleLoadSampleOrder}
          className="rounded border border-amber-600/60 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-40"
        >
          Load Sample Order (77)
        </button>
      </div>

      {/* Mode Tabs */}
      <div className="mb-2.5 grid grid-cols-2 rounded border border-slate-800 bg-slate-950 p-0.5 text-xs">
        <button
          type="button"
          onClick={() => setTab("text")}
          className={`rounded py-1 font-medium ${
            tab === "text"
              ? "bg-slate-800 text-white"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Text / &ldquo;Type the Sign&rdquo;
        </button>
        <button
          type="button"
          onClick={() => setTab("cad")}
          className={`rounded py-1 font-medium ${
            tab === "cad"
              ? "bg-slate-800 text-white"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Upload CAD (.DXF / .SVG)
        </button>
      </div>

      {tab === "text" ? (
        <div className="flex flex-col gap-2 text-xs">
          <label className="text-slate-400">
            Font (.TTF / .OTF)
            <select
              value={effectiveFontPath}
              onChange={(e) => setSelectedFont(e.target.value)}
              className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              {fonts.map((f) => (
                <option key={f.path} value={f.path}>
                  {f.name}
                </option>
              ))}
            </select>
          </label>

          <div className="flex gap-2">
            <label className="flex cursor-pointer items-center gap-1.5 text-slate-300">
              <input
                type="radio"
                checked={textMode === "sign"}
                onChange={() => setTextMode("sign")}
              />
              Type the Sign (auto-count)
            </label>
            <label className="flex cursor-pointer items-center gap-1.5 text-slate-300">
              <input
                type="radio"
                checked={textMode === "manual"}
                onChange={() => setTextMode("manual")}
              />
              Individual Chars
            </label>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <label className="col-span-2 text-slate-400">
              {textMode === "sign" ? "Sign Phrase" : "Characters"}
              <input
                type="text"
                value={textInput}
                onChange={(e) => setTextInput(e.target.value)}
                placeholder={textMode === "sign" ? "SHREE RAM" : "ABLTOV"}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="text-slate-400">
              {textMode === "sign" ? "Sign Sets" : "Qty Each"}
              <input
                type="number"
                min={1}
                value={textMode === "sign" ? signCopies : manualQty}
                onChange={(e) => {
                  const v = Math.max(1, Math.round(Number(e.target.value) || 1));
                  if (textMode === "sign") setSignCopies(v);
                  else setManualQty(v);
                }}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 items-end gap-2">
            <label className="text-slate-400">
              Cap Height (mm)
              <input
                type="number"
                min={10}
                value={capHeight}
                onChange={(e) => setCapHeight(Math.max(10, Number(e.target.value) || 100))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
              />
            </label>
            <label className="flex cursor-pointer items-center gap-1.5 pb-1 text-slate-300">
              <input
                type="checkbox"
                checked={useStretch}
                onChange={(e) => setUseStretch(e.target.checked)}
              />
              Stretch W&times;H
            </label>
          </div>

          {useStretch && (
            <div className="grid grid-cols-2 gap-2">
              <label className="text-slate-400">
                Width (mm)
                <input
                  type="number"
                  min={10}
                  value={stretchW}
                  onChange={(e) => setStretchW(Math.max(10, Number(e.target.value) || 100))}
                  className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                />
              </label>
              <label className="text-slate-400">
                Height (mm)
                <input
                  type="number"
                  min={10}
                  value={stretchH}
                  onChange={(e) => setStretchH(Math.max(10, Number(e.target.value) || 100))}
                  className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                />
              </label>
            </div>
          )}

          <button
            type="button"
            disabled={busy}
            onClick={handleAddTextParts}
            className="rounded bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-40"
          >
            {busy ? "Extracting Outlines..." : "+ Add Letters to Order"}
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2 text-xs">
          <label className="flex cursor-pointer flex-col items-center justify-center rounded border border-dashed border-slate-700 bg-slate-950 p-3 text-center text-slate-300 hover:border-amber-500">
            <span className="font-semibold">
              {cadFile ? cadFile.name : "Select .DXF or .SVG file"}
            </span>
            <span className="text-[11px] text-slate-500">
              (.CDR / .DWG must be exported to DXF or SVG first)
            </span>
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

          <div className="flex items-center justify-between gap-2">
            <label className="flex cursor-pointer items-center gap-1.5 text-slate-300">
              <input
                type="checkbox"
                checked={filterBgRect}
                onChange={(e) => setFilterBgRect(e.target.checked)}
              />
              Filter SVG background &lt;rect&gt;
            </label>
            <label className="flex items-center gap-1 text-slate-400">
              Grain&deg;:
              <select
                value={cadGrainAngle}
                onChange={(e) =>
                  setCadGrainAngle(Number(e.target.value) as RotationDeg)
                }
                className="rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-slate-100"
              >
                <option value={0}>0&deg;</option>
                <option value={90}>90&deg;</option>
                <option value={180}>180&deg;</option>
                <option value={270}>270&deg;</option>
              </select>
            </label>
          </div>

          {cadPreview && (
            <div className="rounded border border-amber-600/60 bg-amber-950/30 p-2.5">
              <div className="font-semibold text-amber-200">
                Unit Confirmation Gate
              </div>
              <div className="mt-1 text-[11px] text-slate-300">
                Detected unit:{" "}
                <span className="font-mono font-bold">
                  {cadPreview.detected_unit}
                </span>
                {cadPreview.bbox_raw && (
                  <>
                    {" "}
                    · Raw bbox:{" "}
                    {(cadPreview.bbox_raw[2] - cadPreview.bbox_raw[0]).toFixed(1)} &times;{" "}
                    {(cadPreview.bbox_raw[3] - cadPreview.bbox_raw[1]).toFixed(1)}
                  </>
                )}
                {cadPreview.bbox_mm && (
                  <>
                    {" "}
                    · BBox:{" "}
                    {(cadPreview.bbox_mm[2] - cadPreview.bbox_mm[0]).toFixed(1)} &times;{" "}
                    {(cadPreview.bbox_mm[3] - cadPreview.bbox_mm[1]).toFixed(1)} mm
                  </>
                )}
              </div>

              {cadPreview.repair_log.length > 0 && (
                <div className="mt-1 rounded bg-slate-900/80 px-2 py-1 text-[11px] text-emerald-300">
                  Repair log: {cadPreview.repair_log.join(" | ")}
                </div>
              )}
              {cadPreview.warnings.length > 0 && (
                <div className="mt-1 rounded bg-amber-900/40 px-2 py-1 text-[11px] text-amber-200">
                  {cadPreview.warnings.join(" | ")}
                </div>
              )}

              <div className="mt-2 flex items-center gap-2">
                <select
                  value={cadUnit}
                  onChange={(e) =>
                    setCadUnit(e.target.value as "mm" | "cm" | "inch")
                  }
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                >
                  <option value="mm">Millimetres (mm)</option>
                  <option value="cm">Centimetres (cm)</option>
                  <option value="inch">Inches (inch)</option>
                </select>
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleConfirmAddCad}
                  className="flex-1 rounded bg-emerald-600 px-3 py-1 font-semibold text-white hover:bg-emerald-500"
                >
                  Confirm Units &amp; Add Parts
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Active Parts Queue List */}
      <div className="mt-3 border-t border-slate-800 pt-2">
        <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-400">
          <span>Active Queue ({parts.length} unique shapes)</span>
          {parts.length > 0 && (
            <button
              type="button"
              onClick={() => onChangeParts([])}
              className="text-rose-400 hover:underline"
            >
              Clear All
            </button>
          )}
        </div>

        <div className="flex max-h-60 flex-col gap-1.5 overflow-y-auto pr-1">
          {parts.length === 0 ? (
            <div className="rounded border border-slate-800 bg-slate-950 p-3 text-center text-xs text-slate-500">
              No parts queued. Type a sign phrase, upload DXF/SVG, or click{" "}
              <strong className="text-slate-300">Load Sample Order</strong>.
            </div>
          ) : (
            parts.map((p, idx) => (
              <div
                key={`${p.part_id}_${idx}`}
                className="flex items-center gap-2 rounded border border-slate-800 bg-slate-950 px-2 py-1.5 text-xs"
              >
                <svg
                  viewBox={`0 0 ${Math.max(1, p.width_mm)} ${Math.max(1, p.height_mm)}`}
                  className="h-8 w-8 shrink-0 rounded bg-slate-900 p-0.5"
                >
                  <path
                    d={buildPartPreviewPath(p)}
                    fill="#fbbf24"
                    fillRule="evenodd"
                  />
                </svg>

                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-slate-100">{p.label}</span>
                    {p.sign_name && (
                      <span className="truncate rounded bg-sky-950 px-1.5 py-0.5 text-[10px] text-sky-300">
                        {p.sign_name}
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-slate-400">
                    {p.width_mm.toFixed(1)} &times; {p.height_mm.toFixed(1)} mm ·{" "}
                    {(p.area_mm2 / 100).toFixed(1)} cm&sup2;
                  </div>
                </div>

                <select
                  value={p.grain_angle_deg}
                  title="Part grain reference angle"
                  onChange={(e) => {
                    const g = Number(e.target.value) as RotationDeg;
                    onChangeParts(
                      parts.map((item, i) =>
                        i === idx ? { ...item, grain_angle_deg: g } : item
                      )
                    );
                  }}
                  className="rounded border border-slate-800 bg-slate-900 px-1 py-0.5 text-[10px] text-slate-300"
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
                  className="w-12 rounded border border-slate-800 bg-slate-900 px-1.5 py-0.5 text-center text-slate-100"
                />

                <button
                  type="button"
                  onClick={() =>
                    onChangeParts(parts.filter((_, i) => i !== idx))
                  }
                  className="rounded px-1.5 py-0.5 text-slate-400 hover:bg-rose-950 hover:text-rose-300"
                >
                  &times;
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </section>
  );
};
