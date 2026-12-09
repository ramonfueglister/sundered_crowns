// Automated verification suite for Portrait V2 (`src/portrait_v2`):
// - Sharded 3D strand binary manifest & `HST2` per-asset decoding
// - Removal of legacy hair-card & monolithic strand files
// - Deterministic `PortraitPerson` -> `V2PortraitSpec` adapter & compatibility invariants
// - Tight cranium `buildScalpFollicleDensity` isolation (zero forehead bleed)
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { gunzipSync } from 'fflate';
import { describe, expect, it } from 'vitest';
import type { PortraitPerson } from '../src/portrait/wire';
import { AO_NX, AO_NY, AO_NZ, buildScalpFollicleDensity } from '../src/portrait_v2/contact_ao';
import { personToV2Spec } from '../src/portrait_v2/from_person';
import type { HairStrandManifest } from '../src/portrait_v2/hair_strand_bank';
import { decodeStrandPackBytes } from '../src/portrait_v2/hair_strands_data';
import type { SemanticAxes } from '../src/portrait_v2/loader';

const PUB_V2 = join(process.cwd(), 'public', 'portrait_v2');
const TOOLS_V2 = join(process.cwd(), 'tools', 'portrait_v2');

function readIctSemanticAxes(): { axes: SemanticAxes; basePosCm: Float32Array; nv: number } {
  const gz = new Uint8Array(readFileSync(join(PUB_V2, 'ict_head_v2.bin.gz')));
  const raw = gz[0] === 0x1f && gz[1] === 0x8b ? gunzipSync(gz) : gz;
  const hLen = new DataView(raw.buffer, raw.byteOffset, raw.byteLength).getUint32(4, true);
  const hdr = JSON.parse(new TextDecoder().decode(raw.subarray(8, 8 + hLen))) as {
    magic: string;
    nv: number;
    semantic_axes: SemanticAxes;
  };
  expect(String.fromCharCode(...raw.subarray(0, 4))).toBe('ICV2');
  expect(hdr.magic).toBe('ICTV2');
  const basePosCm = new Float32Array(raw.buffer, raw.byteOffset + 8 + hLen, hdr.nv * 3).slice();
  return { axes: hdr.semantic_axes, basePosCm, nv: hdr.nv };
}

function makeDna(pid: number, len = 100, overrides: Partial<Record<number, number>> = {}): number[] {
  const dna = new Array<number>(len);
  let s = (pid * 1664525 + 1013904223) >>> 0;
  for (let i = 0; i < len; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    dna[i] = (s >>> 24) & 0xff;
  }
  for (const [kStr, v] of Object.entries(overrides)) {
    const k = Number(kStr);
    if (k < len) dna[k] = v!;
    if (len >= 100 && k + 50 < len) dna[k + 50] = v!;
  }
  return dna;
}

describe('Portrait V2 sharded assets & genetics integration', () => {
  it('removes legacy hair-card & monolithic strand files after sharding', () => {
    expect(existsSync(join(PUB_V2, 'hair_cards_v2.bin.gz'))).toBe(false);
    expect(existsSync(join(PUB_V2, 'hair_strands_v2.bin.gz'))).toBe(false);
    expect(existsSync(join(PUB_V2, 'hair_tex'))).toBe(false);
    expect(existsSync(join(process.cwd(), 'src', 'portrait_v2', 'hair_cards_tsl.ts'))).toBe(false);
    for (const dead of ['pack_artist_hair_v2.py', 'pack_ck3_hair_v2.py', 'ck3_hair_geo.py', 'strand_hairstyles.py']) {
      expect(existsSync(join(TOOLS_V2, dead))).toBe(false);
    }
  });

  it('decodes all 11 sharded HST2 strand files with valid bounds & sizes', () => {
    const man = JSON.parse(readFileSync(join(PUB_V2, 'strands', 'manifest.json'), 'utf-8')) as HairStrandManifest;
    expect(man.magic).toBe('HSM2');
    expect(man.assets).toHaveLength(11);
    for (const entry of man.assets) {
      const gzBytes = new Uint8Array(readFileSync(join(PUB_V2, 'strands', `${entry.id}.bin.gz`)));
      expect(gzBytes.byteLength).toBe(entry.bytesGz);
      const { assets } = decodeStrandPackBytes(gzBytes);
      expect(assets.size).toBe(1);
      const asset = assets.get(entry.id);
      expect(asset).toBeDefined();
      expect(asset!.nStrands).toBe(entry.nStrands);
      expect(asset!.kPts).toBe(entry.kPts);
      expect(asset!.basePosM.length).toBe(entry.nStrands * entry.kPts * 3);
      for (let i = 0; i < Math.min(300, asset!.basePosM.length); i++) {
        expect(Number.isFinite(asset!.basePosM[i]!)).toBe(true);
      }
    }
  });

  it('maps PortraitPerson records deterministically without crown/turban clipping', () => {
    const { axes } = readIctSemanticAxes();
    const cases: { person: PortraitPerson; culture?: string }[] = [];
    const origins = ['England', 'Italia', 'Arabia', 'Maghreb', 'Germania', 'Guinea', 'Syria', 'Gallia'];
    for (let i = 0; i < 40; i++) {
      const female = i % 2 === 0;
      const origin = origins[i % origins.length]!;
      const stand = i % 5;
      const age = 8 + ((i * 7) % 62);
      cases.push({
        person: {
          pid: 1000 + i * 37,
          dna: makeDna(1000 + i * 37, i === 0 ? 68 : 100, i === 5 ? { 26: 230, 23: 180 } : {}),
          female,
          age,
          stand,
          job: stand >= 3 ? 'Adel' : 'Bauern',
          origin,
          health: i % 9 === 0 ? 890 : 1000,
          fed: i % 11 === 0 ? 860 : 1000,
          loss_days: i % 13 === 0 ? 20 : undefined,
        },
        culture: origin === 'Maghreb' ? 'maghrebi' : undefined,
      });
    }

    for (const { person, culture } of cases) {
      const a = personToV2Spec(person, axes, culture);
      const b = personToV2Spec(person, axes, culture);
      expect(a).toEqual(b);
      expect(a.idWeights).toHaveLength(axes.n_modes);
      for (const w of a.idWeights) {
        expect(w).toBeGreaterThanOrEqual(-2.6);
        expect(w).toBeLessThanOrEqual(2.6);
      }
      const wSet = new Set(a.wardrobe ?? []);
      const aIds = (a.attachments ?? []).map((att) => att.assetId);
      if (wSet.has('headwear_musa_turban')) {
        expect(aIds.some((id) => id.startsWith('hair_'))).toBe(false);
      }
      if (wSet.has('headwear_matilda_crown')) {
        expect(aIds.includes('hair_ck3_queen_waves')).toBe(true);
      }
      if (person.age < 17) {
        expect(aIds.some((id) => id.startsWith('beard_'))).toBe(false);
      }
    }
  });

  it('keeps buildScalpFollicleDensity isolated from bare lower forehead', () => {
    const { basePosCm, nv } = readIctSemanticAxes();
    const posM = Float32Array.from(basePosCm, (v) => v * 0.01);
    const grid = new Float32Array(AO_NX * AO_NY * AO_NZ);
    const out = new Float32Array(nv);
    buildScalpFollicleDensity([], posM, basePosCm, grid, out);
    expect(out.every((v) => v === 0)).toBe(true);

    const crownVis: number[] = [];
    for (let i = 0; i < nv; i++) {
      if (basePosCm[i * 3 + 1]! > 9.5) crownVis.push(i);
    }
    buildScalpFollicleDensity([new Uint16Array(crownVis)], posM, basePosCm, grid, out);
    for (let i = 0; i < nv; i++) {
      const y = basePosCm[i * 3 + 1]!;
      const z = basePosCm[i * 3 + 2]!;
      if (y < 8.4 && z > 8.0) {
        expect(out[i]).toBe(0);
      }
    }
  });
});
