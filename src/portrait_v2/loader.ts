// (V2 Gate 1) Fast zero-dependency loader & morph evaluator for the USC-ICT ICT-FaceKit (MIT) binary bundle.
// Completely isolated from V1 MakeHuman/WASM code.
import { gunzipSync } from 'fflate';

export interface SemanticAxes {
  n_modes: number;
  female_pca: number[];
  male_pca: number[];
  sex_axis: number[];
  traits: Record<string, number[]>;
}

export interface SubmeshSpec {
  name: string;
  indices: Uint32Array;
}

export interface IctHeadPack {
  nv: number;
  nId: number;
  expNames: string[];
  expIndex: Map<string, number>;
  idScales: number[];
  expScales: number[];
  eyeLCenter: [number, number, number];
  eyeRCenter: [number, number, number];
  basePos: Float32Array;
  uv: Float32Array;
  submeshes: Map<string, Uint32Array>;
  idDeltas: Int16Array[];
  expDeltas: Int16Array[];
  semanticAxes: SemanticAxes;
  /** Weld map linking split UV-seam vertices with identical neutral 3D coordinates for seamless normals. */
  weldGroups: Int32Array[];
  /** Vertex sets belonging to left & right eyeball shells (sclera + iris) for camera-tracking gaze rotation. */
  eyeLVerts: Int32Array;
  eyeRVerts: Int32Array;
}

interface RawHeader {
  magic: string;
  nv: number;
  n_id: number;
  exp_names: string[];
  id_scales: number[];
  exp_scales: number[];
  eye_l_center: [number, number, number];
  eye_r_center: [number, number, number];
  submeshes: { name: string; count: number }[];
  semantic_axes: SemanticAxes;
}

function buildWeldGroups(basePos: Float32Array, submeshes: Map<string, Uint32Array>): Int32Array[] {
  const skinSet = new Set<number>();
  for (const name of ['face', 'back']) {
    const idx = submeshes.get(name);
    if (!idx) continue;
    for (let i = 0; i < idx.length; i++) skinSet.add(idx[i]!);
  }
  const buckets = new Map<string, number[]>();
  for (const vi of skinSet) {
    const k = `${Math.round(basePos[3 * vi]! * 500)}_${Math.round(basePos[3 * vi + 1]! * 500)}_${Math.round(basePos[3 * vi + 2]! * 500)}`;
    const arr = buckets.get(k);
    if (arr) arr.push(vi);
    else buckets.set(k, [vi]);
  }
  const groups: Int32Array[] = [];
  for (const arr of buckets.values()) {
    if (arr.length > 1) groups.push(new Int32Array(arr));
  }
  return groups;
}

function collectVerts(submeshes: Map<string, Uint32Array>, names: string[]): Int32Array {
  const s = new Set<number>();
  for (const n of names) {
    const idx = submeshes.get(n);
    if (!idx) continue;
    for (let i = 0; i < idx.length; i++) s.add(idx[i]!);
  }
  return new Int32Array(s);
}

/** Fetches and unpacks `public/portrait_v2/ict_head_v2.bin.gz` into typed arrays ready for real-time morphing. */
export async function loadIctHeadPack(
  url = '/portrait_v2/ict_head_v2.bin.gz',
): Promise<{ pack: IctHeadPack; loadMs: number; bytesGz: number; bytesRaw: number }> {
  const t0 = performance.now();
  const bust = (typeof window !== 'undefined' && window.location.search) || '?v=88';
  const res = await fetch(`${url}${bust}`);
  if (!res.ok) throw new Error(`portrait_v2: failed to fetch ${url} (${res.status})`);
  const headerLen = Number(res.headers.get('content-length')) || 0;
  const bytes = new Uint8Array(await res.arrayBuffer());
  // Vite dev server may transparently decode `.gz` via Content-Encoding: gzip; handle both raw and gzipped responses.
  const isGz = bytes[0] === 0x1f && bytes[1] === 0x8b;
  const raw = isGz ? gunzipSync(bytes) : bytes;
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const magic = String.fromCharCode(raw[0]!, raw[1]!, raw[2]!, raw[3]!);
  if (magic !== 'ICV2') throw new Error(`portrait_v2: invalid binary magic "${magic}"`);

  const hLen = view.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(raw.subarray(8, 8 + hLen))) as RawHeader;
  let off = 8 + hLen;

  const nv = header.nv;
  const basePos = new Float32Array(raw.buffer, raw.byteOffset + off, nv * 3);
  off += nv * 12;
  const uv = new Float32Array(raw.buffer, raw.byteOffset + off, nv * 2);
  off += nv * 8;

  const submeshes = new Map<string, Uint32Array>();
  for (const sm of header.submeshes) {
    submeshes.set(sm.name, new Uint32Array(raw.buffer, raw.byteOffset + off, sm.count));
    off += sm.count * 4;
  }

  const idDeltas: Int16Array[] = [];
  for (let k = 0; k < header.n_id; k++) {
    idDeltas.push(new Int16Array(raw.buffer, raw.byteOffset + off, nv * 3));
    off += nv * 6;
  }
  const expDeltas: Int16Array[] = [];
  const expIndex = new Map<string, number>();
  for (let k = 0; k < header.exp_names.length; k++) {
    expIndex.set(header.exp_names[k]!, k);
    expDeltas.push(new Int16Array(raw.buffer, raw.byteOffset + off, nv * 3));
    off += nv * 6;
  }

  const pack: IctHeadPack = {
    nv,
    nId: header.n_id,
    expNames: header.exp_names,
    expIndex,
    idScales: header.id_scales,
    expScales: header.exp_scales,
    eyeLCenter: header.eye_l_center,
    eyeRCenter: header.eye_r_center,
    basePos,
    uv,
    submeshes,
    idDeltas,
    expDeltas,
    semanticAxes: header.semantic_axes,
    weldGroups: buildWeldGroups(basePos, submeshes),
    eyeLVerts: collectVerts(submeshes, ['sclera_l', 'iris_l']),
    eyeRVerts: collectVerts(submeshes, ['sclera_r', 'iris_r']),
  };
  return {
    pack,
    loadMs: performance.now() - t0,
    bytesGz: isGz ? bytes.byteLength : headerLen || raw.byteLength,
    bytesRaw: raw.byteLength,
  };
}

function rotateEyeGroup(pos: Float32Array, verts: Int32Array, yawRad: number, pitchRad: number): void {
  if (Math.abs(yawRad) < 1e-4 && Math.abs(pitchRad) < 1e-4) return;
  let cx = 0;
  let cy = 0;
  let cz = 0;
  for (let i = 0; i < verts.length; i++) {
    const vi = verts[i]! * 3;
    cx += pos[vi]!;
    cy += pos[vi + 1]!;
    cz += pos[vi + 2]!;
  }
  const inv = 1 / Math.max(verts.length, 1);
  cx *= inv;
  cy *= inv;
  cz *= inv;
  const cyaw = Math.cos(yawRad);
  const syaw = Math.sin(yawRad);
  const cp = Math.cos(pitchRad);
  const sp = Math.sin(pitchRad);
  for (let i = 0; i < verts.length; i++) {
    const vi = verts[i]! * 3;
    const dx = pos[vi]! - cx;
    const dy = pos[vi + 1]! - cy;
    const dz = pos[vi + 2]! - cz;
    // Pitch around X, then yaw around Y
    const y1 = dy * cp - dz * sp;
    const z1 = dy * sp + dz * cp;
    const x2 = dx * cyaw + z1 * syaw;
    const z2 = -dx * syaw + z1 * cyaw;
    pos[vi] = cx + x2;
    pos[vi + 1] = cy + y1;
    pos[vi + 2] = cz + z2;
  }
}

/** Evaluates identity PCA + FACS expressions + subtle eye-gaze tracking into `outPos` (in meters, scaled * 0.01). */
export function evaluateHead(
  pack: IctHeadPack,
  idWeights: readonly number[],
  expWeights: Record<string, number>,
  gazeYawRad: number,
  gazePitchRad: number,
  outPos: Float32Array,
  outNorm: Float32Array,
): void {
  const n3 = pack.nv * 3;
  outPos.set(pack.basePos);

  for (let k = 0; k < Math.min(idWeights.length, pack.nId); k++) {
    const w = idWeights[k] ?? 0;
    if (Math.abs(w) < 1e-4) continue;
    const s = w * pack.idScales[k]!;
    const d = pack.idDeltas[k]!;
    for (let i = 0; i < n3; i++) outPos[i] = outPos[i]! + d[i]! * s;
  }

  for (const [name, w] of Object.entries(expWeights)) {
    if (Math.abs(w) < 1e-4) continue;
    const idx = pack.expIndex.get(name);
    if (idx === undefined) continue;
    const s = w * pack.expScales[idx]!;
    const d = pack.expDeltas[idx]!;
    for (let i = 0; i < n3; i++) outPos[i] = outPos[i]! + d[i]! * s;
  }

  // Living camera-tracking eye gaze (keeps both eyeballs focused naturally on the viewer!)
  rotateEyeGroup(outPos, pack.eyeLVerts, gazeYawRad, gazePitchRad);
  rotateEyeGroup(outPos, pack.eyeRVerts, gazeYawRad, gazePitchRad);

  // Convert centimeters -> meters (Three.js physical scale: head height ~0.24 m)
  for (let i = 0; i < n3; i++) outPos[i] = outPos[i]! * 0.01;

  // Area-weighted smooth vertex normals across every submesh + seamless face/back seam welding
  outNorm.fill(0);
  for (const indices of pack.submeshes.values()) {
    for (let i = 0; i < indices.length; i += 3) {
      const a = indices[i]! * 3;
      const b = indices[i + 1]! * 3;
      const c = indices[i + 2]! * 3;
      const e1x = outPos[b]! - outPos[a]!;
      const e1y = outPos[b + 1]! - outPos[a + 1]!;
      const e1z = outPos[b + 2]! - outPos[a + 2]!;
      const e2x = outPos[c]! - outPos[a]!;
      const e2y = outPos[c + 1]! - outPos[a + 1]!;
      const e2z = outPos[c + 2]! - outPos[a + 2]!;
      const nx = e1y * e2z - e1z * e2y;
      const ny = e1z * e2x - e1x * e2z;
      const nz = e1x * e2y - e1y * e2x;
      outNorm[a] = outNorm[a]! + nx;
      outNorm[a + 1] = outNorm[a + 1]! + ny;
      outNorm[a + 2] = outNorm[a + 2]! + nz;
      outNorm[b] = outNorm[b]! + nx;
      outNorm[b + 1] = outNorm[b + 1]! + ny;
      outNorm[b + 2] = outNorm[b + 2]! + nz;
      outNorm[c] = outNorm[c]! + nx;
      outNorm[c + 1] = outNorm[c + 1]! + ny;
      outNorm[c + 2] = outNorm[c + 2]! + nz;
    }
  }
  for (const grp of pack.weldGroups) {
    let sx = 0;
    let sy = 0;
    let sz = 0;
    for (let i = 0; i < grp.length; i++) {
      const vi = grp[i]! * 3;
      sx += outNorm[vi]!;
      sy += outNorm[vi + 1]!;
      sz += outNorm[vi + 2]!;
    }
    for (let i = 0; i < grp.length; i++) {
      const vi = grp[i]! * 3;
      outNorm[vi] = sx;
      outNorm[vi + 1] = sy;
      outNorm[vi + 2] = sz;
    }
  }
  for (let i = 0; i < n3; i += 3) {
    const l = Math.hypot(outNorm[i]!, outNorm[i + 1]!, outNorm[i + 2]!) || 1;
    outNorm[i] = outNorm[i]! / l;
    outNorm[i + 1] = outNorm[i + 1]! / l;
    outNorm[i + 2] = outNorm[i + 2]! / l;
  }
}
