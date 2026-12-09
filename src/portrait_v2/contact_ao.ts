// (V2 Gate 4) Fast (< 0.4 ms) 3D Voxel Contact-AO & Directional Key-Light Penumbra Solver:
//  - Grounds hair & beards onto head skin (`aAttachAO`)
//  - Grounds royal crowns & turbans onto underlying hair locks (`aHairMeta.x`)
//  - Grounds beards & long locks onto collars, scarves & chainmail (`aWardAO`)
import type { Vector3 } from 'three/webgpu';

export const AO_NX = 48;
export const AO_NY = 56;
export const AO_NZ = 48;
const AO_MIN_X = -0.18;
const AO_MIN_Y = -0.21;
const AO_MIN_Z = -0.18;
const AO_INV_CELL = 1 / 0.0075;

export interface AoOccluderSource {
  pos: Float32Array;
  kind: 'hair' | 'beard' | 'headwear';
}

/** Samples a pre-populated 3D contact-AO voxel grid onto any vertex array (head skin, hair under crowns, or collars under beards!). */
export function sampleAoGrid(
  pos: Float32Array,
  grid: Float32Array,
  outAo: Float32Array,
  strength: number,
  stride = 1,
  offset = 0,
  multiply = false,
): void {
  const strideY = AO_NX;
  const strideZ = AO_NX * AO_NY;
  const nv = pos.length / 3;
  for (let i = 0; i < nv; i++) {
    const i3 = i * 3;
    const fx = (pos[i3]! - AO_MIN_X) * AO_INV_CELL;
    const fy = (pos[i3 + 1]! - AO_MIN_Y) * AO_INV_CELL;
    const fz = (pos[i3 + 2]! - AO_MIN_Z) * AO_INV_CELL;
    if (fx < 0 || fx >= AO_NX - 1.001 || fy < 0 || fy >= AO_NY - 1.001 || fz < 0 || fz >= AO_NZ - 1.001) continue;
    const x0 = Math.floor(fx);
    const y0 = Math.floor(fy);
    const z0 = Math.floor(fz);
    const tx = fx - x0;
    const ty = fy - y0;
    const tz = fz - z0;
    const base = z0 * strideZ + y0 * strideY + x0;
    const c00 = grid[base]! + (grid[base + 1]! - grid[base]!) * tx;
    const c10 = grid[base + strideY]! + (grid[base + strideY + 1]! - grid[base + strideY]!) * tx;
    const c01 = grid[base + strideZ]! + (grid[base + strideZ + 1]! - grid[base + strideZ]!) * tx;
    const c11 =
      grid[base + strideZ + strideY]! + (grid[base + strideZ + strideY + 1]! - grid[base + strideZ + strideY]!) * tx;
    const d = (c00 + (c10 - c00) * ty) * (1 - tz) + (c01 + (c11 - c01) * ty) * tz;
    const shade = 1 - (1 - Math.exp(-d * 0.45)) * strength;
    const oi = i * stride + offset;
    outAo[oi] = multiply ? outAo[oi]! * shade : shade;
  }
}

/** Populates a 3D contact-AO voxel grid with omnidirectional contact + directional -keyDirLocal penumbra (< 0.4 ms!). */
export function buildContactAoGrid(attachments: AoOccluderSource[], keyDirLocal: Vector3, grid: Float32Array): void {
  grid.fill(0);
  if (attachments.length === 0) return;
  const strideY = AO_NX;
  const strideZ = AO_NX * AO_NY;

  const splat = (x: number, y: number, z: number, weight: number) => {
    const gx = Math.round((x - AO_MIN_X) * AO_INV_CELL);
    const gy = Math.round((y - AO_MIN_Y) * AO_INV_CELL);
    const gz = Math.round((z - AO_MIN_Z) * AO_INV_CELL);
    if (gx < 1 || gx >= AO_NX - 1 || gy < 1 || gy >= AO_NY - 1 || gz < 1 || gz >= AO_NZ - 1) return;
    for (let oz = -1; oz <= 1; oz++) {
      for (let oy = -1; oy <= 1; oy++) {
        for (let ox = -1; ox <= 1; ox++) {
          const d2 = ox * ox + oy * oy + oz * oz;
          const idx = (gz + oz) * strideZ + (gy + oy) * strideY + (gx + ox);
          grid[idx] = grid[idx]! + weight / (1 + d2 * 1.4);
        }
      }
    }
  };

  for (const att of attachments) {
    const p = att.pos;
    const isBeard = att.kind === 'beard';
    const isCrown = att.kind === 'headwear';
    const baseW = isCrown ? 0.34 : isBeard ? 0.24 : 0.25;
    for (let i = 0; i < p.length; i += 3) {
      const px = p[i]!;
      const py = p[i + 1]!;
      const pz = p[i + 2]!;
      const cy = isBeard ? -0.05 : 0.02;
      const cz = isBeard ? 0.02 : 0.0;
      const dx = -px;
      const dy = cy - py;
      const dz = cz - pz;
      const dl = Math.hypot(dx, dy, dz) || 1;
      const push = isCrown ? 0.011 : isBeard ? 0.005 : 0.0085;
      splat(
        px + (dx / dl) * push,
        py + (dy / dl) * push - (isBeard ? 0.003 : 0.009),
        pz + (dz / dl) * push,
        baseW * 0.55,
      );
      if (!isBeard) {
        splat(px - keyDirLocal.x * 0.008, py - keyDirLocal.y * 0.008, pz - keyDirLocal.z * 0.008, baseW * 0.45);
        splat(px - keyDirLocal.x * 0.018, py - keyDirLocal.y * 0.018, pz - keyDirLocal.z * 0.018, baseW * 0.35);
        splat(px - keyDirLocal.x * 0.028, py - keyDirLocal.y * 0.028, pz - keyDirLocal.z * 0.028, baseW * 0.25);
      }
    }
  }
}

/** Computes continuous vertex density [0..1] on hair-covered scalp (excluding ears & lower face) from root `bindVi` bindings. */
export function buildScalpFollicleDensity(
  bindVis: Uint16Array[],
  headPosM: Float32Array,
  basePosCm: Float32Array,
  grid: Float32Array,
  outDensity: Float32Array,
): void {
  outDensity.fill(0);
  if (bindVis.length === 0) return;
  grid.fill(0);
  const strideY = AO_NX;
  const strideZ = AO_NX * AO_NY;
  for (const vis of bindVis) {
    for (let i = 0; i < vis.length; i++) {
      const vi3 = vis[i]! * 3;
      const gx = Math.round((headPosM[vi3]! - AO_MIN_X) * AO_INV_CELL);
      const gy = Math.round((headPosM[vi3 + 1]! - AO_MIN_Y) * AO_INV_CELL);
      const gz = Math.round((headPosM[vi3 + 2]! - AO_MIN_Z) * AO_INV_CELL);
      if (gx < 1 || gx >= AO_NX - 1 || gy < 1 || gy >= AO_NY - 1 || gz < 1 || gz >= AO_NZ - 1) continue;
      for (let oz = -1; oz <= 1; oz++) {
        for (let oy = -1; oy <= 1; oy++) {
          for (let ox = -1; ox <= 1; ox++) {
            const d2 = ox * ox + oy * oy + oz * oz;
            if (d2 > 1) continue;
            const idx = (gz + oz) * strideZ + (gy + oy) * strideY + (gx + ox);
            grid[idx] = grid[idx]! + 1 / (1 + d2 * 2.2);
          }
        }
      }
    }
  }
  const nv = headPosM.length / 3;
  for (let i = 0; i < nv; i++) {
    const i3 = i * 3;
    const xCm = basePosCm[i3]!;
    const yCm = basePosCm[i3 + 1]!;
    const zCm = basePosCm[i3 + 2]!;
    if (Math.abs(xCm) > 5.82 && yCm > -3.1 && yCm < 4.7 && zCm > -2.1) continue;
    if (yCm < -8.0 && zCm > -1.0) continue;
    let fhGate = 1.0;
    if (zCm > 4.8) {
      const zBlend = Math.min(1, (zCm - 4.8) / 2.2);
      const yFloor = 9.38 - 0.32 * Math.min(1.4, (Math.abs(xCm) / 5.0) ** 2);
      const fhT = Math.min(1, Math.max(0, (yCm - yFloor) / 0.55));
      fhGate = 1 - zBlend + zBlend * (fhT * fhT * (3 - 2 * fhT));
    }
    if (fhGate <= 0) continue;
    const fx = (headPosM[i3]! - AO_MIN_X) * AO_INV_CELL;
    const fy = (headPosM[i3 + 1]! - AO_MIN_Y) * AO_INV_CELL;
    const fz = (headPosM[i3 + 2]! - AO_MIN_Z) * AO_INV_CELL;
    if (fx < 0 || fx >= AO_NX - 1.001 || fy < 0 || fy >= AO_NY - 1.001 || fz < 0 || fz >= AO_NZ - 1.001) continue;
    const x0 = Math.floor(fx);
    const y0 = Math.floor(fy);
    const z0 = Math.floor(fz);
    const tx = fx - x0;
    const ty = fy - y0;
    const tz = fz - z0;
    const base = z0 * strideZ + y0 * strideY + x0;
    const c00 = grid[base]! + (grid[base + 1]! - grid[base]!) * tx;
    const c10 = grid[base + strideY]! + (grid[base + strideY + 1]! - grid[base + strideY]!) * tx;
    const c01 = grid[base + strideZ]! + (grid[base + strideZ + 1]! - grid[base + strideZ]!) * tx;
    const c11 =
      grid[base + strideZ + strideY]! + (grid[base + strideZ + strideY + 1]! - grid[base + strideZ + strideY]!) * tx;
    const d = (c00 + (c10 - c00) * ty) * (1 - tz) + (c01 + (c11 - c01) * ty) * tz;
    const t = Math.min(1, Math.max(0, (d - 32) / 65));
    outDensity[i] = t * t * (3 - 2 * t) * fhGate;
  }
}
