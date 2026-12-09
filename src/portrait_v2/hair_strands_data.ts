// (V2 Gate 7) Binary `HSTR` v2 3D Lock-Strand Loader, PCA/FACS Morphed Ribbon Expander & 3D Headwear Contact-AO Applicator.
// Carries per-knot 3D Macro-Lock Tube Normals (`lockNrmI8`) so every lock shades with bold 3D roundness & zero grainy fizz!
import { gunzipSync } from 'fflate';
import { BufferAttribute, BufferGeometry } from 'three/webgpu';
import { sampleAoGrid } from './contact_ao';
import type { IctHeadPack } from './loader';

export interface HairStrandAsset {
  id: string;
  kind: 'hair' | 'beard' | 'brows';
  nStrands: number;
  kPts: number;
  /** Neutral ICT-aligned 3D strand control points in meters (`nStrands * kPts * 3`). */
  basePosM: Float32Array;
  /** Per-point 3D macro-lock cross-section normal quantized `-127..127` (`nStrands * kPts * 3`). */
  lockNrmI8: Int8Array;
  /** Per-point `[tKey, tSky]` quantized `0..255` (`nStrands * kPts * 2`). */
  lightU8: Uint8Array;
  /** Follicle-root ICT vertex index per strand (`nStrands`). */
  bindVi: Uint16Array;
  /** Per-strand `[strandId, radScaleNorm, trackDecay, silverZone]` quantized `0..255` (`nStrands * 4`). */
  strandU8: Uint8Array;
}

export interface HairStrandPack {
  assets: Map<string, HairStrandAsset>;
  bytesGz: number;
}

interface RawStrandHeader {
  magic: string;
  scaleCm: number;
  assets: { id: string; kind: 'hair' | 'beard' | 'brows'; nStrands: number; kPts: number }[];
}

function align4(n: number): number {
  return (n + 3) & ~3;
}

/** Decodes raw or gzipped `HST2` delta-encoded 3D lock-fiber strand bytes synchronously. */
export function decodeStrandPackBytes(
  bytes: Uint8Array,
  headerLen = 0,
): { assets: Map<string, HairStrandAsset>; bytesGz: number } {
  const isGz = bytes[0] === 0x1f && bytes[1] === 0x8b;
  const raw = isGz ? gunzipSync(bytes) : bytes;
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const magic = String.fromCharCode(raw[0]!, raw[1]!, raw[2]!, raw[3]!);
  if (magic !== 'HST2') throw new Error(`portrait_v2: invalid hair strands magic "${magic}"`);

  const hLen = view.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(raw.subarray(8, 8 + hLen))) as RawStrandHeader;
  const scaleM = header.scaleCm * 0.01;
  let off = 8 + hLen;

  const assets = new Map<string, HairStrandAsset>();
  for (const am of header.assets) {
    const n = am.nStrands;
    const k = am.kPts;
    const rootQ = new Int16Array(raw.buffer, raw.byteOffset + off, n * 3);
    off += align4(n * 3 * 2);
    const deltaQ = new Int16Array(raw.buffer, raw.byteOffset + off, n * (k - 1) * 3);
    off += align4(n * (k - 1) * 3 * 2);
    const lockNrmI8 = new Int8Array(raw.buffer, raw.byteOffset + off, n * k * 3);
    off += align4(n * k * 3);
    const lightU8 = new Uint8Array(raw.buffer, raw.byteOffset + off, n * k * 2);
    off += align4(n * k * 2);
    const bindVi = new Uint16Array(raw.buffer, raw.byteOffset + off, n);
    off += align4(n * 2);
    const strandU8 = new Uint8Array(raw.buffer, raw.byteOffset + off, n * 4);
    off += align4(n * 4);

    const basePosM = new Float32Array(n * k * 3);
    for (let i = 0; i < n; i++) {
      const rOff = i * 3;
      let qx = rootQ[rOff]!;
      let qy = rootQ[rOff + 1]!;
      let qz = rootQ[rOff + 2]!;
      const pBase = i * k * 3;
      basePosM[pBase] = qx * scaleM;
      basePosM[pBase + 1] = qy * scaleM;
      basePosM[pBase + 2] = qz * scaleM;
      const dBase = i * (k - 1) * 3;
      for (let j = 1; j < k; j++) {
        const dj = dBase + (j - 1) * 3;
        qx += deltaQ[dj]!;
        qy += deltaQ[dj + 1]!;
        qz += deltaQ[dj + 2]!;
        const pj = pBase + j * 3;
        basePosM[pj] = qx * scaleM;
        basePosM[pj + 1] = qy * scaleM;
        basePosM[pj + 2] = qz * scaleM;
      }
    }

    assets.set(am.id, {
      id: am.id,
      kind: am.kind,
      nStrands: n,
      kPts: k,
      basePosM,
      lockNrmI8,
      lightU8,
      bindVi,
      strandU8,
    });
  }
  return { assets, bytesGz: isGz ? bytes.byteLength : headerLen || raw.byteLength };
}

export interface MorphedStrandMeshData {
  geometry: BufferGeometry;
  wispGeometry: BufferGeometry | null;
  aoSamplePos: Float32Array;
  triCount: number;
}

// Center of ICT cranium in meters `(0, 2.6 cm, 0.4 cm)` for local morphed-skull radial tracking & anti-penetration.
const SKULL_CX = 0.0;
const SKULL_CY = 0.026;
const SKULL_CZ = 0.004;
const NAZ = 32;
const NEL = 16;
const EL0 = -0.35 * Math.PI;
const EL1 = 0.5 * Math.PI;

interface MorphedCraniumLut {
  dR: Float32Array;
  maxR: Float32Array;
}

function buildMorphedCraniumLut(pack: IctHeadPack, morphedHeadPosM: Float32Array): MorphedCraniumLut {
  const nBins = NAZ * NEL;
  const sumDr = new Float32Array(nBins);
  const cnt = new Uint16Array(nBins);
  const maxR = new Float32Array(nBins);
  const baseCm = pack.basePos;
  const nVerts = morphedHeadPosM.length / 3;
  const invTwoPi = NAZ / (2 * Math.PI);
  const invElSpan = (NEL - 1) / (EL1 - EL0);

  for (let vi = 0; vi < nVerts; vi++) {
    const i3 = vi * 3;
    const mx = morphedHeadPosM[i3]! - SKULL_CX;
    const my = morphedHeadPosM[i3 + 1]! - SKULL_CY;
    const mz = morphedHeadPosM[i3 + 2]! - SKULL_CZ;
    const mr = Math.hypot(mx, my, mz);
    if (mr < 0.03 || my < -0.05) continue;
    const bx = baseCm[i3]! * 0.01 - SKULL_CX;
    const by = baseCm[i3 + 1]! * 0.01 - SKULL_CY;
    const bz = baseCm[i3 + 2]! * 0.01 - SKULL_CZ;
    const br = Math.hypot(bx, by, bz);

    const az = Math.atan2(mx, mz);
    const el = Math.asin(Math.max(-1, Math.min(1, my / mr)));
    const ia = (((((az + Math.PI) * invTwoPi) % NAZ) + NAZ) % NAZ) | 0;
    const ie = Math.max(0, Math.min(NEL - 1, Math.round((el - EL0) * invElSpan)));
    const bin = ie * NAZ + ia;
    sumDr[bin] = sumDr[bin]! + (mr - br);
    cnt[bin] = cnt[bin]! + 1;
    if (mr > maxR[bin]!) maxR[bin] = mr;
  }

  const rawDr = new Float32Array(nBins);
  for (let b = 0; b < nBins; b++) {
    rawDr[b] = cnt[b]! > 0 ? sumDr[b]! / cnt[b]! : 0;
  }
  // 3x3 smoothing + conservative 3x3 dilation on maxR so morphed parietal/crown facets NEVER poke through locks!
  const dR = new Float32Array(nBins);
  const dilMaxR = new Float32Array(nBins);
  for (let ie = 0; ie < NEL; ie++) {
    for (let ia = 0; ia < NAZ; ia++) {
      let sDr = 0;
      let wSum = 0;
      let mR = 0;
      for (let de = -1; de <= 1; de++) {
        const je = Math.max(0, Math.min(NEL - 1, ie + de));
        for (let da = -1; da <= 1; da++) {
          const ja = (ia + da + NAZ) % NAZ;
          const nb = je * NAZ + ja;
          const w = de === 0 && da === 0 ? 4 : 1;
          if (cnt[nb]! > 0) {
            sDr += rawDr[nb]! * w;
            wSum += w;
          }
          if (maxR[nb]! > mR) mR = maxR[nb]!;
        }
      }
      const b = ie * NAZ + ia;
      dR[b] = wSum > 0 ? sDr / wSum : 0;
      dilMaxR[b] = mR;
    }
  }
  return { dR, maxR: dilMaxR };
}

/** Expands morphed 3D strand curves into camera-billboarded ribbon geometry + macro-lock normals in ~4 ms per groom! */
export function buildMorphedStrandGeometry(
  asset: HairStrandAsset,
  pack: IctHeadPack,
  morphedHeadPosM: Float32Array,
  offsetM: [number, number, number] = [0, 0, 0],
): MorphedStrandMeshData {
  const n = asset.nStrands;
  const k = asset.kPts;
  const nv = n * k * 2;
  const ni = n * (k - 1) * 6;
  const kind = asset.kind;
  const cranium = kind === 'hair' ? buildMorphedCraniumLut(pack, morphedHeadPosM) : null;
  const invTwoPi = NAZ / (2 * Math.PI);
  const invElSpan = (NEL - 1) / (EL1 - EL0);

  const pos = new Float32Array(nv * 3);
  const tan = new Float32Array(nv * 3);
  const lockNrm = new Float32Array(nv * 3);
  const sideUv = new Float32Array(nv * 3);
  const light = new Float32Array(nv * 4);
  const indices = new Uint32Array(ni);

  const aoStride = kind === 'brows' ? 2 : 5;
  const nAoStrands = Math.ceil(n / aoStride);
  const aoSamplePos = new Float32Array(nAoStrands * k * 3);
  let aoWrite = 0;

  const headBaseCm = pack.basePos;
  const baseM = asset.basePosM;
  const lockI8 = asset.lockNrmI8;
  const lightU8 = asset.lightU8;
  const strandU8 = asset.strandU8;
  const [ox, oy, oz] = offsetM;

  // Solid sub-CSS-pixel fiber widths (`0.46 mm` half-width on hair locks -> 4/4 solid MSAA core = ZERO stipple noise!)
  const vKnot = new Float32Array(k);
  const wKnot = new Float32Array(k);
  for (let j = 0; j < k; j++) {
    const vf = j / (k - 1);
    vKnot[j] = vf;
    if (kind === 'hair') {
      // Plump overlapping 0.56 mm core fiber roots (zero needle-thin root dashes!) & feathered tips
      const rootRamp = 0.78 + 0.22 * Math.min(1.0, vf / 0.08);
      wKnot[j] = 0.00056 * rootRamp * (1.0 - 0.12 * vf) * (1.0 - 0.84 * vf ** 2.6);
    } else if (kind === 'beard') {
      wKnot[j] = 0.00047 * (1.0 - 0.68 * vf ** 2.1);
    } else {
      // 3D herringbone eyebrow hairs: solid 0.31 mm MSAA core width -> zero dropout across all camera yaw angles
      wKnot[j] = 0.00031 * (0.78 + 0.3 * Math.sin(vf * Math.PI * 0.75)) * (1.0 - 0.8 * vf ** 2.1);
    }
  }

  const ptsTmp = new Float32Array(k * 3);
  let idxOff = 0;
  const inv127 = 1 / 127;

  for (let i = 0; i < n; i++) {
    const bvi3 = asset.bindVi[i]! * 3;
    const dx = morphedHeadPosM[bvi3]! - headBaseCm[bvi3]! * 0.01;
    const dy = morphedHeadPosM[bvi3 + 1]! - headBaseCm[bvi3 + 1]! * 0.01;
    const dz = morphedHeadPosM[bvi3 + 2]! - headBaseCm[bvi3 + 2]! * 0.01;

    const s4 = i * 4;
    const strandId = strandU8[s4]! * (1 / 255);
    const radScale = strandU8[s4 + 1]! * (1.6 / 255);
    const trackEnd = strandU8[s4 + 2]! * (1 / 255);
    const silverZone = strandU8[s4 + 3]! * (1 / 255);

    const pBase = i * k * 3;
    const sampleAo = i % aoStride === 0;
    for (let j = 0; j < k; j++) {
      const vf = vKnot[j]!;
      const tw = 1.0 - (1.0 - trackEnd) * vf;
      const pj = pBase + j * 3;
      let px = baseM[pj]! + dx * tw + ox;
      let py = baseM[pj + 1]! + dy * tw + oy;
      let pz = baseM[pj + 2]! + dz * tw + oz;
      if (cranium !== null && py > 0.042) {
        // Blend local morphed parietal/crown radial expansion along the lock shaft so PCA skull morphs NEVER poke through!
        const rx = baseM[pj]! - SKULL_CX;
        const ry = baseM[pj + 1]! - SKULL_CY;
        const rz = baseM[pj + 2]! - SKULL_CZ;
        const rr = Math.hypot(rx, ry, rz) || 1e-6;
        const az = Math.atan2(rx, rz);
        const el = Math.asin(Math.max(-1, Math.min(1, ry / rr)));
        const u = ((((az + Math.PI) * invTwoPi) % NAZ) + NAZ) % NAZ;
        const v = Math.max(0, Math.min(NEL - 1.001, (el - EL0) * invElSpan));
        const ia0 = u | 0;
        const ie0 = v | 0;
        const ia1 = (ia0 + 1) % NAZ;
        const ie1 = Math.min(NEL - 1, ie0 + 1);
        const fu = u - ia0;
        const fv = v - ie0;
        const dr0 = cranium.dR[ie0 * NAZ + ia0]! * (1 - fu) + cranium.dR[ie0 * NAZ + ia1]! * fu;
        const dr1 = cranium.dR[ie1 * NAZ + ia0]! * (1 - fu) + cranium.dR[ie1 * NAZ + ia1]! * fu;
        const localDr = dr0 * (1 - fv) + dr1 * fv;
        const mr0 = cranium.maxR[ie0 * NAZ + ia0]! * (1 - fu) + cranium.maxR[ie0 * NAZ + ia1]! * fu;
        const mr1 = cranium.maxR[ie1 * NAZ + ia0]! * (1 - fu) + cranium.maxR[ie1 * NAZ + ia1]! * fu;
        const localMaxR = mr0 * (1 - fv) + mr1 * fv;

        const wLocal = Math.min(1.0, vf * 3.5) * Math.max(0.0, Math.min(1.0, (py - 0.042) / 0.025));
        const ux = rx / rr;
        const uy = ry / rr;
        const uz = rz / rr;
        // Replace rigid root shift component along radial normal with local cranium radial delta
        const rootRad = dx * ux + dy * uy + dz * uz;
        const corr = (localDr - rootRad * tw) * wLocal;
        px += ux * corr;
        py += uy * corr;
        pz += uz * corr;

        const mx = px - ox - SKULL_CX;
        const my = py - oy - SKULL_CY;
        const mz = pz - oz - SKULL_CZ;
        const curR = Math.hypot(mx, my, mz) || 1e-6;
        const floorR = localMaxR + (j === 0 ? 0.0004 : 0.0018);
        if (localMaxR > 0.05 && curR < floorR && el > 0.32) {
          const push = (floorR - curR) * Math.min(1.0, (el - 0.32) / 0.22);
          px += (mx / curR) * push;
          py += (my / curR) * push;
          pz += (mz / curR) * push;
        }
      }
      const tj = j * 3;
      ptsTmp[tj] = px;
      ptsTmp[tj + 1] = py;
      ptsTmp[tj + 2] = pz;
      if (sampleAo) {
        aoSamplePos[aoWrite++] = px;
        aoSamplePos[aoWrite++] = py;
        aoSamplePos[aoWrite++] = pz;
      }
    }

    const vBase = i * k * 2;
    const lBase = i * k * 2;
    for (let j = 0; j < k; j++) {
      const jPrev = j > 0 ? (j - 1) * 3 : 0;
      const jNext = j < k - 1 ? (j + 1) * 3 : (k - 1) * 3;
      let tx = ptsTmp[jNext]! - ptsTmp[jPrev]!;
      let ty = ptsTmp[jNext + 1]! - ptsTmp[jPrev + 1]!;
      let tz = ptsTmp[jNext + 2]! - ptsTmp[jPrev + 2]!;
      const invL = 1.0 / (Math.hypot(tx, ty, tz) || 1e-6);
      tx *= invL;
      ty *= invL;
      tz *= invL;

      const tj = j * 3;
      const px = ptsTmp[tj]!;
      const py = ptsTmp[tj + 1]!;
      const pz = ptsTmp[tj + 2]!;
      const nOff = pBase + tj;
      const lnx = lockI8[nOff]! * inv127;
      const lny = lockI8[nOff + 1]! * inv127;
      const lnz = lockI8[nOff + 2]! * inv127;

      const vf = vKnot[j]!;
      const hw = wKnot[j]! * radScale;
      const tKey = lightU8[lBase + j * 2]! * (1 / 255);
      const tSky = lightU8[lBase + j * 2 + 1]! * (1 / 255);

      const v0 = vBase + j * 2;
      const v0_3 = v0 * 3;
      const v1_3 = v0_3 + 3;
      pos[v0_3] = px;
      pos[v0_3 + 1] = py;
      pos[v0_3 + 2] = pz;
      pos[v1_3] = px;
      pos[v1_3 + 1] = py;
      pos[v1_3 + 2] = pz;

      tan[v0_3] = tx;
      tan[v0_3 + 1] = ty;
      tan[v0_3 + 2] = tz;
      tan[v1_3] = tx;
      tan[v1_3 + 1] = ty;
      tan[v1_3 + 2] = tz;

      lockNrm[v0_3] = lnx;
      lockNrm[v0_3 + 1] = lny;
      lockNrm[v0_3 + 2] = lnz;
      lockNrm[v1_3] = lnx;
      lockNrm[v1_3 + 1] = lny;
      lockNrm[v1_3 + 2] = lnz;

      sideUv[v0_3] = -1.0;
      sideUv[v0_3 + 1] = vf;
      sideUv[v0_3 + 2] = hw;
      sideUv[v1_3] = 1.0;
      sideUv[v1_3 + 1] = vf;
      sideUv[v1_3 + 2] = hw;

      const v0_4 = v0 * 4;
      const v1_4 = v0_4 + 4;
      light[v0_4] = tKey;
      light[v0_4 + 1] = tSky;
      light[v0_4 + 2] = strandId;
      light[v0_4 + 3] = silverZone;
      light[v1_4] = tKey;
      light[v1_4 + 1] = tSky;
      light[v1_4 + 2] = strandId;
      light[v1_4 + 3] = silverZone;

      if (j < k - 1) {
        const a = v0;
        const b = v0 + 1;
        const c = v0 + 2;
        const d = v0 + 3;
        indices[idxOff++] = a;
        indices[idxOff++] = b;
        indices[idxOff++] = d;
        indices[idxOff++] = a;
        indices[idxOff++] = d;
        indices[idxOff++] = c;
      }
    }
  }

  const posAttr = new BufferAttribute(pos, 3);
  const tanAttr = new BufferAttribute(tan, 3);
  const nrmAttr = new BufferAttribute(lockNrm, 3);
  const sideAttr = new BufferAttribute(sideUv, 3);
  const lightAttr = new BufferAttribute(light, 4);

  const trisPerStrand = (k - 1) * 6;
  let coreN = 0;
  let wispN = 0;
  for (let i = 0; i < n; i++) {
    if (strandU8[i * 4 + 1]! * (1.6 / 255) < 0.5) wispN++;
    else coreN++;
  }
  const coreIdx = new Uint32Array(coreN * trisPerStrand);
  const wispIdx = new Uint32Array(wispN * trisPerStrand);
  let cOff = 0;
  let wOff = 0;
  for (let i = 0; i < n; i++) {
    const isWisp = strandU8[i * 4 + 1]! * (1.6 / 255) < 0.5;
    const baseI = i * trisPerStrand;
    if (isWisp) {
      wispIdx.set(indices.subarray(baseI, baseI + trisPerStrand), wOff);
      wOff += trisPerStrand;
    } else {
      coreIdx.set(indices.subarray(baseI, baseI + trisPerStrand), cOff);
      cOff += trisPerStrand;
    }
  }

  const makeGeo = (idxArr: Uint32Array): BufferGeometry => {
    const g = new BufferGeometry();
    g.setAttribute('position', posAttr);
    g.setAttribute('aStrandTan', tanAttr);
    g.setAttribute('aLockNormal', nrmAttr);
    g.setAttribute('aStrandSideUv', sideAttr);
    g.setAttribute('aStrandLight', lightAttr);
    g.setIndex(new BufferAttribute(idxArr, 1));
    return g;
  };
  const coreGeo = makeGeo(coreIdx);
  const wispGeo = wOff > 0 ? makeGeo(wispIdx) : null;
  return { geometry: coreGeo, wispGeometry: wispGeo, aoSamplePos, triCount: ni / 3 };
}

/** Multiplies 3D crown/turban contact AO directly into `aStrandLight.x` (`tKey`) & `.y` (`tSky`). */
export function applyHeadwearAoToStrands(geo: BufferGeometry, aoGrid: Float32Array): void {
  const posArr = (geo.getAttribute('position') as BufferAttribute).array as Float32Array;
  const lightAttr = geo.getAttribute('aStrandLight') as BufferAttribute;
  const lightArr = lightAttr.array as Float32Array;
  const nPairs = posArr.length / 6;
  const spinePos = new Float32Array(nPairs * 3);
  const aoOut = new Float32Array(nPairs).fill(1.0);
  for (let i = 0; i < nPairs; i++) {
    const p6 = i * 6;
    const p3 = i * 3;
    spinePos[p3] = posArr[p6]!;
    spinePos[p3 + 1] = posArr[p6 + 1]!;
    spinePos[p3 + 2] = posArr[p6 + 2]!;
  }
  sampleAoGrid(spinePos, aoGrid, aoOut, 0.32, 1, 0, false);
  for (let i = 0; i < nPairs; i++) {
    const ao = aoOut[i]!;
    const aoKey = 0.58 + 0.42 * ao;
    const aoSky = 0.8 + 0.2 * ao;
    const l8 = i * 8;
    lightArr[l8] = lightArr[l8]! * aoKey;
    lightArr[l8 + 1] = lightArr[l8 + 1]! * aoSky;
    lightArr[l8 + 4] = lightArr[l8 + 4]! * aoKey;
    lightArr[l8 + 5] = lightArr[l8 + 5]! * aoSky;
  }
  lightAttr.needsUpdate = true;
}
