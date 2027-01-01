import type { NormalizedPart, Placement, Point2D } from "../types/schemas";

export function transformPoint(
  pt: Point2D,
  xMm: number,
  yMm: number,
  angleDeg: number,
  mirror: boolean
): Point2D {
  let [x, y] = pt;
  if (mirror) x = -x;
  const a = ((angleDeg % 360) + 360) % 360;
  let rx = x;
  let ry = y;
  if (Math.abs(a - 90) < 1e-6) {
    rx = -y;
    ry = x;
  } else if (Math.abs(a - 180) < 1e-6) {
    rx = -x;
    ry = -y;
  } else if (Math.abs(a - 270) < 1e-6) {
    rx = y;
    ry = -x;
  }
  return [rx + xMm, ry + yMm];
}

export function buildPlacedSvgPath(
  part: NormalizedPart,
  placement: Placement,
  sheetHeightMm: number
): { d: string; centerX: number; centerY: number } {
  const rings: Point2D[][] = [part.exterior_mm, ...part.holes_mm];
  const segments: string[] = [];
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  for (let rIdx = 0; rIdx < rings.length; rIdx++) {
    const ring = rings[rIdx];
    if (ring.length < 3) continue;
    const cmds: string[] = [];
    for (let i = 0; i < ring.length; i++) {
      const [wx, wy] = transformPoint(
        ring[i],
        placement.x_mm,
        placement.y_mm,
        placement.angle_deg,
        placement.mirror
      );
      const sx = wx;
      const sy = sheetHeightMm - wy;
      if (rIdx === 0) {
        if (sx < minX) minX = sx;
        if (sx > maxX) maxX = sx;
        if (sy < minY) minY = sy;
        if (sy > maxY) maxY = sy;
      }
      cmds.push(`${i === 0 ? "M" : "L"}${sx.toFixed(2)},${sy.toFixed(2)}`);
    }
    cmds.push("Z");
    segments.push(cmds.join(" "));
  }

  return {
    d: segments.join(" "),
    centerX: Number.isFinite(minX) ? (minX + maxX) * 0.5 : 0,
    centerY: Number.isFinite(minY) ? (minY + maxY) * 0.5 : 0,
  };
}

export function buildPartPreviewPath(part: NormalizedPart): string {
  const rings: Point2D[][] = [part.exterior_mm, ...part.holes_mm];
  return rings
    .filter((r) => r.length >= 3)
    .map((ring) => {
      const cmds = ring.map(
        ([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${(part.height_mm - y).toFixed(1)}`
      );
      cmds.push("Z");
      return cmds.join(" ");
    })
    .join(" ");
}
