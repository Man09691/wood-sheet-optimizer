import React from "react";
import type { MachineSettings, MaterialSettings } from "../types/schemas";

interface MachinePanelProps {
  machine: MachineSettings;
  material: MaterialSettings;
  onChangeMachine: (m: MachineSettings) => void;
  onChangeMaterial: (mat: MaterialSettings) => void;
}

export const MachinePanel: React.FC<MachinePanelProps> = ({
  machine,
  material,
  onChangeMachine,
  onChangeMaterial,
}) => {
  const applyPreset = (preset: "cnc_router" | "co2_laser") => {
    if (preset === "cnc_router") {
      onChangeMachine({
        preset: "cnc_router",
        bed_width_mm: machine.bed_width_mm,
        bed_height_mm: machine.bed_height_mm,
        bit_diameter_mm: 6.0,
        clearance_mm: 8.0,
        margin_mm: 15.0,
        small_part_threshold_cm2: 300.0,
      });
    } else {
      onChangeMachine({
        preset: "co2_laser",
        bed_width_mm: machine.bed_width_mm,
        bed_height_mm: machine.bed_height_mm,
        bit_diameter_mm: 0.2,
        clearance_mm: 2.5,
        margin_mm: 10.0,
        small_part_threshold_cm2: 0.0,
      });
    }
  };

  const applyMaterial = (preset: "plywood_grain" | "mdf_plain") => {
    if (preset === "plywood_grain") {
      onChangeMaterial({
        preset: "plywood_grain",
        thickness_mm: material.thickness_mm,
        allowed_rotations_deg: [0, 180],
      });
    } else {
      onChangeMaterial({
        preset: "mdf_plain",
        thickness_mm: material.thickness_mm,
        allowed_rotations_deg: [0, 90, 180, 270],
      });
    }
  };

  const num = (v: string, fallback: number) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  };

  return (
    <section className="rounded-lg border border-slate-800 bg-slate-900 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
          1. Machine &amp; Material
        </h2>
        <span className="text-[11px] text-slate-400">Units: mm</span>
      </div>

      {/* Machine Preset Buttons */}
      <div className="mb-2.5 grid grid-cols-2 gap-1.5">
        <button
          type="button"
          onClick={() => applyPreset("cnc_router")}
          className={`rounded border px-2 py-1.5 text-left text-xs transition ${
            machine.preset === "cnc_router"
              ? "border-amber-500 bg-amber-500/15 font-semibold text-amber-200"
              : "border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600"
          }`}
        >
          CNC Wood Router
          <div className="text-[10px] font-normal text-slate-400">
            6mm bit · 8mm gap · 15mm margin
          </div>
        </button>
        <button
          type="button"
          onClick={() => applyPreset("co2_laser")}
          className={`rounded border px-2 py-1.5 text-left text-xs transition ${
            machine.preset === "co2_laser"
              ? "border-amber-500 bg-amber-500/15 font-semibold text-amber-200"
              : "border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-600"
          }`}
        >
          CO2 Laser
          <div className="text-[10px] font-normal text-slate-400">
            2.5mm gap · 10mm margin
          </div>
        </button>
      </div>

      {/* Bed Size + Bit + Clearance + Margin */}
      <div className="grid grid-cols-2 gap-2 text-xs">
        <label className="flex flex-col gap-0.5 text-slate-400">
          Bed Width (mm)
          <input
            type="number"
            min={100}
            value={machine.bed_width_mm}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                bed_width_mm: num(e.target.value, 2500),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-slate-400">
          Bed Height (mm)
          <input
            type="number"
            min={100}
            value={machine.bed_height_mm}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                bed_height_mm: num(e.target.value, 1300),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-slate-400">
          Bit / Kerf Dia (mm)
          <input
            type="number"
            min={0}
            step={0.1}
            value={machine.bit_diameter_mm}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                bit_diameter_mm: num(e.target.value, 6),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-slate-400">
          Part Clearance (mm)
          <input
            type="number"
            min={0}
            step={0.5}
            value={machine.clearance_mm}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                clearance_mm: num(e.target.value, 8),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-slate-400">
          Edge Margin (mm)
          <input
            type="number"
            min={0}
            step={1}
            value={machine.margin_mm}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                margin_mm: num(e.target.value, 15),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
        <label className="flex flex-col gap-0.5 text-slate-400">
          Small-Part Alert (cm&sup2;)
          <input
            type="number"
            min={0}
            step={25}
            value={machine.small_part_threshold_cm2}
            onChange={(e) =>
              onChangeMachine({
                ...machine,
                small_part_threshold_cm2: num(e.target.value, 300),
              })
            }
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
          />
        </label>
      </div>

      {/* Material & Grain Preset */}
      <div className="mt-3 border-t border-slate-800 pt-2.5">
        <div className="mb-1.5 flex items-center justify-between text-xs">
          <span className="font-semibold text-slate-300">Material &amp; Grain</span>
          <label className="flex items-center gap-1.5 text-slate-400">
            Thickness (mm)
            <input
              type="number"
              min={1}
              step={1}
              value={material.thickness_mm}
              onChange={(e) =>
                onChangeMaterial({
                  ...material,
                  thickness_mm: num(e.target.value, 18),
                })
              }
              className="w-16 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => applyMaterial("plywood_grain")}
            className={`rounded border px-2 py-1.5 text-left transition ${
              material.preset === "plywood_grain"
                ? "border-amber-500 bg-amber-500/15 font-semibold text-amber-200"
                : "border-slate-700 bg-slate-950 text-slate-300"
            }`}
          >
            Veneered Plywood
            <div className="text-[10px] font-normal text-slate-400">
              0&deg;/180&deg; grain lock · No mirror
            </div>
          </button>
          <button
            type="button"
            onClick={() => applyMaterial("mdf_plain")}
            className={`rounded border px-2 py-1.5 text-left transition ${
              material.preset === "mdf_plain"
                ? "border-amber-500 bg-amber-500/15 font-semibold text-amber-200"
                : "border-slate-700 bg-slate-950 text-slate-300"
            }`}
          >
            Plain MDF
            <div className="text-[10px] font-normal text-slate-400">
              0&deg;/90&deg;/180&deg;/270&deg; · No mirror
            </div>
          </button>
        </div>
      </div>
    </section>
  );
};
