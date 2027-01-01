import React from "react";
import type {
  MachineSettings,
  MaterialSettings,
  NestDirection,
  RotationStepDeg,
} from "../types/schemas";

interface MachinePanelProps {
  machine: MachineSettings;
  material: MaterialSettings;
  onChangeMachine: (m: MachineSettings) => void;
  onChangeMaterial: (mat: MaterialSettings) => void;
}

const ANGLES_90 = [0, 90, 180, 270];
const ANGLES_15 = Array.from({ length: 24 }, (_, idx) => idx * 15);

export const MachinePanel: React.FC<MachinePanelProps> = ({
  machine,
  material,
  onChangeMachine,
  onChangeMaterial,
}) => {
  const extraClearance =
    machine.extra_clearance_mm ??
    Math.max(0, Number((machine.clearance_mm - machine.bit_diameter_mm).toFixed(3)));

  const nestDirection: NestDirection = machine.nest_direction ?? "auto";
  const mdfRotationStep: RotationStepDeg =
    material.rotation_step_deg === 15 ? 15 : 90;

  const applyPreset = (preset: "cnc_router" | "co2_laser") => {
    if (preset === "cnc_router") {
      onChangeMachine({
        preset: "cnc_router",
        bed_width_mm: machine.bed_width_mm,
        bed_height_mm: machine.bed_height_mm,
        bit_diameter_mm: 6.0,
        extra_clearance_mm: 2.0,
        clearance_mm: 8.0,
        margin_mm: 15.0,
        small_part_threshold_cm2: 300.0,
        nest_direction: nestDirection,
      });
    } else {
      onChangeMachine({
        preset: "co2_laser",
        bed_width_mm: machine.bed_width_mm,
        bed_height_mm: machine.bed_height_mm,
        bit_diameter_mm: 0.2,
        extra_clearance_mm: 2.3,
        clearance_mm: 2.5,
        margin_mm: 10.0,
        small_part_threshold_cm2: 0.0,
        nest_direction: nestDirection,
      });
    }
  };

  const applyMaterial = (preset: "plywood_grain" | "mdf_plain") => {
    if (preset === "plywood_grain") {
      onChangeMaterial({
        preset: "plywood_grain",
        thickness_mm: material.thickness_mm,
        rotation_step_deg: 180,
        allowed_rotations_deg: [0, 180],
      });
    } else {
      onChangeMaterial({
        preset: "mdf_plain",
        thickness_mm: material.thickness_mm,
        rotation_step_deg: 90,
        allowed_rotations_deg: ANGLES_90,
      });
    }
  };

  const applyMdfRotationStep = (step: 90 | 15) => {
    onChangeMaterial({
      preset: "mdf_plain",
      thickness_mm: material.thickness_mm,
      rotation_step_deg: step,
      allowed_rotations_deg: step === 15 ? ANGLES_15 : ANGLES_90,
    });
  };

  const num = (v: string, fallback: number) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  };

  return (
    <div className="flex flex-1 flex-col gap-4 overflow-y-auto scroll-smooth p-3.5 studio-scroll">
      {/* Machine Preset */}
      <div>
        <div className="mb-2 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[var(--wn-text-muted)]">
            Machine Profile
          </span>
          <span className="font-mono text-[11px] text-[var(--wn-text-subtle)]">
            mm · Y-up
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => applyPreset("cnc_router")}
            className={`rounded-md border p-2.5 text-left text-[13px] transition ${
              machine.preset === "cnc_router"
                ? "border-amber-500 bg-amber-500/10 text-[var(--wn-text)]"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
            }`}
          >
            <div className="font-semibold">CNC Wood Router</div>
            <div className="mt-0.5 font-mono text-[11px] text-[var(--wn-text-muted)]">
              6mm bit · 8mm gap
            </div>
          </button>

          <button
            type="button"
            onClick={() => applyPreset("co2_laser")}
            className={`rounded-md border p-2.5 text-left text-[13px] transition ${
              machine.preset === "co2_laser"
                ? "border-amber-500 bg-amber-500/10 text-[var(--wn-text)]"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
            }`}
          >
            <div className="font-semibold">CO2 Laser</div>
            <div className="mt-0.5 font-mono text-[11px] text-[var(--wn-text-muted)]">
              2.5mm gap · 10mm margin
            </div>
          </button>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2.5 text-[13px]">
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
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
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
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
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
            Bit / Kerf Dia (mm)
            <input
              type="number"
              min={0}
              step={0.1}
              value={machine.bit_diameter_mm}
              onChange={(e) => {
                const nextBit = Math.max(0, num(e.target.value, 6));
                onChangeMachine({
                  ...machine,
                  bit_diameter_mm: nextBit,
                  extra_clearance_mm: extraClearance,
                  clearance_mm: Number((nextBit + extraClearance).toFixed(3)),
                });
              }}
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
            Extra Clearance (mm)
            <input
              type="number"
              min={0}
              step={0.5}
              value={extraClearance}
              onChange={(e) => {
                const nextExtra = Math.max(0, num(e.target.value, 2));
                onChangeMachine({
                  ...machine,
                  extra_clearance_mm: nextExtra,
                  clearance_mm: Number(
                    (machine.bit_diameter_mm + nextExtra).toFixed(3)
                  ),
                });
              }}
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
          <div className="col-span-2 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-app)] px-2.5 py-1.5 font-mono text-xs text-[var(--wn-text-muted)]">
            Bit ({machine.bit_diameter_mm.toFixed(1)} mm) + Extra (
            {extraClearance.toFixed(1)} mm) ={" "}
            <strong className="text-amber-400">
              {machine.clearance_mm.toFixed(1)} mm Total Gap
            </strong>
          </div>
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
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
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-[var(--wn-text-muted)]">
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
              className="rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2.5 py-1.5 font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
        </div>
      </div>

      {/* Material & Grain */}
      <div className="border-t border-[var(--wn-border)] pt-3.5">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[var(--wn-text-muted)]">
            Material &amp; Grain Lock
          </span>
          <label className="flex items-center gap-1.5 text-xs text-[var(--wn-text-muted)]">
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
              className="w-16 rounded border border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] px-2 py-1 text-right font-mono text-[13px] tabular-nums text-[var(--wn-text)] outline-none focus:border-amber-500"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-2 text-[13px]">
          <button
            type="button"
            onClick={() => applyMaterial("plywood_grain")}
            className={`rounded-md border p-2.5 text-left transition ${
              material.preset === "plywood_grain"
                ? "border-amber-500 bg-amber-500/10 text-[var(--wn-text)]"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
            }`}
          >
            <div className="font-semibold">Veneered Plywood</div>
            <div className="mt-0.5 font-mono text-[11px] text-[var(--wn-text-muted)]">
              0&deg;/180&deg; grain · No mirror
            </div>
          </button>

          <button
            type="button"
            onClick={() => applyMaterial("mdf_plain")}
            className={`rounded-md border p-2.5 text-left transition ${
              material.preset === "mdf_plain"
                ? "border-amber-500 bg-amber-500/10 text-[var(--wn-text)]"
                : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
            }`}
          >
            <div className="font-semibold">Plain MDF</div>
            <div className="mt-0.5 font-mono text-[11px] text-[var(--wn-text-muted)]">
              {material.preset === "mdf_plain" && mdfRotationStep === 15
                ? "15° steps (24 angles)"
                : "0°/90°/180°/270°"}
            </div>
          </button>
        </div>

        {material.preset === "mdf_plain" && (
          <div className="mt-3 rounded-md border border-[var(--wn-border)] bg-[var(--wn-bg-app)] p-2.5">
            <div className="mb-1.5 flex items-center justify-between text-xs text-[var(--wn-text-muted)]">
              <span className="font-semibold">MDF Rotation Step</span>
              <span className="font-mono text-[11px]">No Grain Lock</span>
            </div>
            <div className="grid grid-cols-2 gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => applyMdfRotationStep(90)}
                className={`rounded border px-2.5 py-1.5 font-medium transition ${
                  mdfRotationStep === 90
                    ? "border-amber-500 bg-amber-500/15 text-[var(--wn-text)]"
                    : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
                }`}
              >
                90&deg; (4 angles)
              </button>
              <button
                type="button"
                onClick={() => applyMdfRotationStep(15)}
                className={`rounded border px-2.5 py-1.5 font-medium transition ${
                  mdfRotationStep === 15
                    ? "border-amber-500 bg-amber-500/15 text-[var(--wn-text)]"
                    : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:text-[var(--wn-text)]"
                }`}
              >
                15&deg; (24 angles)
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Nest Direction */}
      <div className="border-t border-[var(--wn-border)] pt-3.5">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-[var(--wn-text-muted)]">
            Nest Compaction Direction
          </span>
          <span className="font-mono text-[11px] text-[var(--wn-text-subtle)]">
            Offcut shape
          </span>
        </div>
        <div className="grid grid-cols-3 gap-1.5 text-xs">
          {(
            [
              { id: "auto", label: "Auto", hint: "Best yield" },
              { id: "along_x", label: "Along X", hint: "Right strip" },
              { id: "along_y", label: "Along Y", hint: "Top strip" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() =>
                onChangeMachine({ ...machine, nest_direction: opt.id })
              }
              className={`rounded-md border px-2 py-2 text-left transition ${
                nestDirection === opt.id
                  ? "border-amber-500 bg-amber-500/10 text-[var(--wn-text)]"
                  : "border-[var(--wn-border)] bg-[var(--wn-bg-elevated)] text-[var(--wn-text-muted)] hover:border-[var(--wn-border-strong)]"
              }`}
            >
              <div className="font-semibold">{opt.label}</div>
              <div className="mt-0.5 text-[11px] text-[var(--wn-text-subtle)]">
                {opt.hint}
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
};
