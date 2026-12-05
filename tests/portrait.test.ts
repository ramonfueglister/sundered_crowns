// The portraits: Apoleia's generator, carried over unchanged (portrait/, docs/PORTRAITS.md). The test people and
// their portraits as numbers (tests/portrait/golden.json) were written by Apoleia's own crate at commit c30a107;
// the builder of the game has to give the same, as WebAssembly.
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { PORTRAIT_PUBLIC, PORTRAIT_TEST_WASM, portraitManifest } from '../tools/portrait/build_portrait';
import { loadPortraitBuilder } from '../tools/portrait/load';
import { FrontSide } from 'three';
import { drawOrder, portraitSkinTone, surfaceKind, surfaceMaterials } from '../src/portrait/materials';
import { APOLEIA, profileOf } from '../src/portrait/profile';
import { ENGLAND_1356 } from '../src/portrait/profile_1356';
import { decodePortrait, encodePerson, rankOfHistory, type Portrait, type PortraitPerson } from '../src/portrait/wire';

interface GoldenSurface { rough: number; metal: number; double: boolean; tex: string; nmap: string; verts: number; pos: number; col: number; uv: number; nrm: number }
interface Golden { pid: number; top: number; chin: number; cx: number; cz: number; fill: number; tris: number; surfaces: GoldenSurface[] }

const here = (name: string) => resolve(__dirname, 'portrait', name);
const people: PortraitPerson[] = JSON.parse(readFileSync(here('people.json'), 'utf8'));
const golden: Golden[] = JSON.parse(readFileSync(here('golden.json'), 'utf8'));
const goldenSimple: Golden[] = JSON.parse(readFileSync(here('golden_simple.json'), 'utf8'));
const sum = (v: Float32Array) => v.reduce((a, x) => a + x, 0);

/** Sums of thousands of single-precision numbers: equal up to the rounding of the functions sin, cos and pow,
 *  which differ a little between the machines' libraries and WebAssembly. */
function near(got: number, want: number, what: string): void {
  expect(Math.abs(got - want), what).toBeLessThanOrEqual(0.05 + 2e-5 * Math.abs(want));
}

function expectSame(p: Portrait, g: Golden): void {
  for (const k of ['top', 'chin', 'cx', 'cz', 'fill'] as const) expect(p[k], k).toBeCloseTo(g[k], 3);
  expect(p.tris).toBe(g.tris);
  expect(p.surfaces.length).toBe(g.surfaces.length);
  p.surfaces.forEach((s, i) => {
    const w = g.surfaces[i], at = `person ${g.pid} surface ${i}`;
    expect([s.rough, s.metal, s.double, s.tex, s.nmap, s.pos.length / 3], at).toEqual([expect.closeTo(w.rough, 5), expect.closeTo(w.metal, 5), w.double, w.tex, w.nmap, w.verts]);
    near(sum(s.pos), w.pos, `${at} positions`);
    near(sum(s.col), w.col, `${at} colours`);
    near(sum(s.uv), w.uv, `${at} texture coordinates`);
    near(sum(s.nrm), w.nrm, `${at} normals`);
  });
}

// several of these build England's whole sample (36 people) and take 4 to 5 seconds on a busy machine: the
// default limit of 5 seconds failed one run in six
describe('portraits', { timeout: 20_000 }, () => {
  it('the test people are the ones the numbers were written for', () => {
    expect(people.map(p => p.pid)).toEqual(golden.map(g => g.pid));
    const lines = readFileSync(here('people.txt'), 'utf8').trim().split('\n');
    expect(lines.map(l => l.split(' ').pop())).toEqual(people.map(p => Buffer.from(Uint8Array.from(p.dna)).toString('hex')));
  });

  it('a fresh build gives the portraits of Apoleia', () => {
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    people.forEach((p, i) => { expectSame(b.build(p), golden[i]); });
  });

  it('the build in the repository gives the portraits of Apoleia', () => {
    const b = loadPortraitBuilder(resolve(PORTRAIT_PUBLIC, 'sc_portrait.wasm'));
    people.forEach((p, i) => { expectSame(b.build(p), golden[i]); });
  });

  it('the same person gives the same portrait, a different person a different one', () => {
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const [a, again, other] = [b.build(people[0]), b.build(people[0]), b.build(people[1])];
    expect(again.surfaces[0].pos).toEqual(a.surfaces[0].pos);
    expect(sum(other.surfaces[0].pos)).not.toBe(sum(a.surfaces[0].pos));
  });

  it('without the real look the portrait is the simple, faceted one of Apoleia', () => {
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM, false);
    people.forEach((p, i) => { expectSame(b.build(p), goldenSimple[i]); });
    expect(b.build(people[0]).surfaces.every(s => s.tex === '' && s.uv.length === 0)).toBe(true);
  });

  it('the list of files in the repository is the list of files there', () => {
    expect(JSON.parse(readFileSync(resolve(PORTRAIT_PUBLIC, 'manifest.json'), 'utf8'))).toEqual(portraitManifest());
  });

  it('a person goes through the bytes unharmed, and a broken portrait is refused', () => {
    expect(encodePerson(people[0], 1).length).toBe(32 + 100 + 4 + Buffer.byteLength(people[0].job) + Buffer.byteLength(people[0].origin));
    expect(() => encodePerson({ ...people[0], dna: [1, 2, 3] }, 1)).toThrow(/100 bytes/);
    expect(() => decodePortrait(new Uint8Array(40))).toThrow();
  });

  it('people of England wear the dress of 1356, Apoleia\'s own people Apoleia\'s', () => {
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const list = portraitManifest(), images = new Set(list.images.map(n => `${list.folder}/${n}`));
    const ways = new Set<string>();
    for (const p of people) {
      const roman = b.build(p), english = b.build({ ...p, origin: 'England' });
      expect(roman.look.includes('/'), `person ${p.pid}`).toBe(false);
      expect(profileOf(roman.look)).toBe(APOLEIA);
      expect(english.look.startsWith('england1356/'), `person ${p.pid}`).toBe(true);
      expect(profileOf(english.look)).toBe(ENGLAND_1356);
      const worn = english.surfaces.map(s => s.tex);
      // (a person of rank wears it in silk since round 150, plain or figured since round 156)
      expect(worn.some(t => /\/cloth_cote(_silk(_figured)?)?\./.test(t)), `person ${p.pid} wears the gown`).toBe(true);
      expect(worn.some(t => t.includes('/cloth_tunic.') || t.includes('/cloth_veil.')), `person ${p.pid} wears nothing Roman`).toBe(false);
      for (const t of worn) if (t) expect(images.has(t), `${t} is in the repository`).toBe(true);
      // no man and no girl wears the veil. A woman from the age of the veil wears it one of two ways (round
      // 121): set back over parted hair, which lies on a girl's painted layer, or on forehead and cheeks with
      // no hair under it; or, until 30, she goes in a girl's plaits. From 30 every woman wears it; a lady of rank
      // from 50 (round 146: at court the hair is shown in plaits)
      const veil = worn.some(t => t.includes('/cloth_veil_linen.')), cap = worn.some(t => t.includes('/plait01_cap.'));
      // the plaits themselves are round strands, a surface of their own (round 86)
      const plaits = worn.some(t => t.includes('/plait01_rope.'));
      const woman = p.female && p.age >= 20;
      expect(veil, `person ${p.pid}: the veil`).toBe(woman && !plaits);
      if (woman && p.age >= (p.stand >= 2 ? 50 : 30)) expect(veil, `person ${p.pid}: the veil from 30`).toBe(true);
      if (!woman) expect(plaits, `person ${p.pid}: plaits before the veil`).toBe(p.female && p.age >= 7);
      if (plaits) expect(cap, `person ${p.pid}: the painted layer under the plaits`).toBe(true);
      if (cap) expect(plaits || veil, `person ${p.pid}: a girl's hair on a girl or under a veil`).toBe(true);
      if (woman) ways.add(plaits ? 'plaits' : cap ? 'back' : 'closed');
      // hair is a body (round 109; locks from round 87, cards before): one surface of thick bundles, arched
      // bands seen from both sides, drawn with the one image of England's bundles, over the painted layer of
      // the cut. No cards and no locks of England's head hair are left
      const body = english.surfaces.filter(s => s.tex.includes('/hair1356_body.'));
      expect(body.length, `person ${p.pid}: a body where there is hair`).toBe(worn.some(t => /\/(bob0\d|plait01)_cap\./.test(t)) ? 1 : 0);
      expect(body.every(s => s.double && surfaceKind(s) === 'rope'), `person ${p.pid}: bundles are open bands of solid hair`).toBe(true);
      expect(worn.some(t => t.includes('/hair1356_locks.')), `person ${p.pid}: no locks of England's head hair`).toBe(false);
      expect(worn.some(t => /\/bob0\d_cap\./.test(t)) && p.female, `person ${p.pid}: a woman wears no man's cut`).toBe(false);
      expect(worn.some(t => /\/(bob0\d|plait01|part01)\./.test(t)), `person ${p.pid}: no cards of England's hair`).toBe(false);
      // everyone wears the brows that sit level on these heads (the finer ones tried for women sit slanted: a
      // frown): MakeHuman's `eyebrow001`, whose cards a Roman wears with Apoleia's image of them, a closed band,
      // and a person of England with England's own, the hairs as soft as MakeHuman drew them (round 76). So with
      // the lashes: England's are a soft fringe. The stage tells brows and lashes from hair cards by the image's
      // name, and how densely it draws each (`lashes1356.webp` was drawn as a hair card, with its own depth pass)
      const [brow, lashes] = ['/eyebrow1356.', '/Eyelashes1356.'].map(n => english.surfaces.filter(s => s.tex.includes(n)));
      expect([brow.length, lashes.length], `person ${p.pid}: brows and lashes of England`).toEqual([1, 1]);
      expect([surfaceKind(brow[0]), surfaceKind(lashes[0])]).toEqual(['brow', 'brow']);
      expect(surfaceMaterials(brow[0], null, null, ENGLAND_1356)[0].opacity).toBe(ENGLAND_1356.brow!.brows);
      expect(surfaceMaterials(lashes[0], null, null, ENGLAND_1356)[0].opacity).toBe(ENGLAND_1356.brow!.lashes);
      expect(worn.some(t => /\/eyebrow0(01|02|05|11)\.|\/Eyelashes01\./.test(t)), `person ${p.pid}: no brows or lashes but England's`).toBe(false);
      const romans = roman.surfaces.map(s => s.tex);
      expect([romans.filter(t => t.includes('/eyebrow001.')).length, romans.filter(t => t.includes('/Eyelashes01.')).length], `person ${p.pid}: a Roman's`).toEqual([1, 1]);
      expect(romans.some(t => t.includes('1356')), `person ${p.pid}: nothing of England's on a Roman`).toBe(false);
      // the cards are the same, the image alone differs
      const cards = (list: typeof english.surfaces, n: string) => list.find(s => s.tex.includes(n))!;
      expect(Array.from(cards(english.surfaces, '/eyebrow1356.').uv)).toEqual(Array.from(cards(roman.surfaces, '/eyebrow001.').uv));
      expect(Array.from(cards(english.surfaces, '/Eyelashes1356.').uv)).toEqual(Array.from(cards(roman.surfaces, '/Eyelashes01.').uv));
      // a head that loses its hair wears the dress's own hair for it, and no beard the dress leaves out
      // (nor Apoleia's short beard or stubble, whose hairs run on over the line of the mouth: on a mouth closed by
      // raising the lower lip they lie on it as a row of teeth)
      for (const not of ['/receding01.', '/curly01.', '/beard_chin.', '/beard_phil.', '/beard_full.', '/beard_short_cap.', '/beard_stubble_cap.']) {
        expect(worn.some(t => t.includes(not)), `person ${p.pid} wears no ${not}`).toBe(false);
      }
    }
    expect(ways.has('back'), 'a veil set back over hair').toBe(true);
  });
  it('the people of the world wear the plain dress of 1356 under England\'s light', () => {
    // (round 111) founders of every pool of genes the game's cultures draw from (tests/portrait/sample_world.json,
    // portrait/examples/sample.rs), given to the builder under their culture's name as the game gives them: a
    // culture without a dress of its own wears the plain one, England's table without hood, veil and wimple, and
    // stands under England's light. Until then all of them stood in Apoleia's Roman dress on Apoleia's stage
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const world: PortraitPerson[] = JSON.parse(readFileSync(here('sample_world.json'), 'utf8'));
    expect(world.length).toBe(22 * 8);
    const list = portraitManifest(), images = new Set(list.images.map(n => `${list.folder}/${n}`));
    const plain = profileOf('plain1356/x');
    expect(plain.key).toBe('plain1356');
    expect([plain.skin, plain.lights, plain.finish, plain.sheen]).toEqual([ENGLAND_1356.skin, ENGLAND_1356.lights, ENGLAND_1356.finish, ENGLAND_1356.sheen]);
    let fleece = 0, flat = 0, darkest = 1;
    for (const p of world) {
      const out = b.build(p), worn = out.surfaces.map(s => s.tex);
      expect(out.look.startsWith('plain1356/'), `person ${p.pid}`).toBe(true);
      for (const t of worn) if (t) expect(images.has(t), `${t} is in the repository`).toBe(true);
      expect(worn.some(t => /\/cloth_(hood|veil|wimple)/.test(t)), `person ${p.pid}: a bare head`).toBe(false);
      expect(worn.some(t => /\/cloth_(cote|kirtle)/.test(t)), `person ${p.pid}: a gown`).toBe(true);
      // tightly curled hair is one matte mass: solid, no bundles beside it and none of the strands' sheen
      const coils = out.surfaces.filter(s => s.tex.includes('/hair1356_fleece.'));
      if (coils.length) {
        fleece++;
        expect(worn.some(t => t.includes('/hair1356_body.') || t.includes('_rope.')), `person ${p.pid}: no bundles and no plaits beside it`).toBe(false);
        expect([surfaceKind(coils[0]!), drawOrder(coils[0]!)]).toEqual(['fleece', 0]);
        const m = surfaceMaterials(coils[0]!, null, null, plain);
        expect(m.length).toBe(1);
        expect([m[0]!.transparent, m[0]!.depthWrite, m[0]!.roughness, m[0]!.anisotropy]).toEqual([false, true, 1, 0]);
      }
      if (worn.some(t => t.includes('_flat.'))) flat++;
      darkest = Math.min(darkest, portraitSkinTone(out.surfaces)!);
    }
    // the 16 founders of the two pools south of the Sahara and some of the Horn's; every head drawn with the
    // skin's image that has no light painted into it (round 113; round 111 only the heads with a flat nose
    // root); and skins far darker than any of England's
    expect(fleece).toBeGreaterThanOrEqual(16); expect(fleece).toBeLessThan(40);
    expect(flat).toBe(world.length);
    expect(darkest).toBeLessThan(0.12);
  }, 120_000);
  it('a person of history is dressed as people of rank are, and who holds a kingdom wears a crown of gold', () => {
    // (round 144) Until then the game handed over every person as one of the common people, and England's table knew
    // one estate: Edward III stood in a villager's russet gown. A person of history is of a ruler's house; with a
    // kingdom or an empire among the realms held on the day the portrait wears a crown (src/people/panel.ts).
    expect(rankOfHistory([])).toEqual({ stand: 3, job: 'Adel' });
    expect(rankOfHistory([{ rank: 'duchy' }, { rank: 'prince_bishopric' }])).toEqual({ stand: 3, job: 'Adel' });
    expect(rankOfHistory([{ rank: 'county' }, { rank: 'kingdom' }])).toEqual({ stand: 4, job: 'Adel' });
    expect(rankOfHistory([{ rank: 'empire' }]).stand).toBe(4);
    // (a world server older than this round names no rank: no crown then)
    expect(rankOfHistory([{}]).stand).toBe(3);
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    for (const given of sample.filter(p => p.age >= 24).slice(0, 4)) {
      // (each stand built once: the test asks for them some twenty times, and took 17 of its 20 seconds)
      const known = new Map<number, ReturnType<typeof b.build>>();
      const built = (stand: number) => known.get(stand) ?? known.set(stand, b.build({ ...given, ...(stand > 1 ? { stand, job: 'Adel' } : {}) })).get(stand)!;
      const metal = (stand: number) => built(stand).surfaces.filter(s => !s.tex && s.metal === 1);
      const at = `person ${given.pid}`;
      expect(metal(1), `${at}: the common people wear no metal`).toEqual([]);
      // the look's name is England's whatever the estate: the stage lights by it
      for (const stand of [1, 3, 4]) expect(profileOf(built(stand).look), `${at}, stand ${stand}`).toBe(ENGLAND_1356);
      // the crown: gold (the larger piece of metal: the gown's buttons are the other), stones and pearls, drawn as
      // the builder says: metal that shines, without an image and seen from outside only
      const king = built(4), gold = metal(4).sort((x, y) => y.pos.length - x.pos.length)[0]!;
      expect(gold.pos.length / 9, `${at}: the crown's gold`).toBeGreaterThan(2500);
      expect(surfaceKind(gold)).toBe('plain');
      const m = surfaceMaterials(gold, null, null, ENGLAND_1356)[0]!;
      expect([m.metalness, m.side, m.map], at).toEqual([1, FrontSide, null]);
      expect(m.roughness).toBeGreaterThan(0.2);
      expect(m.roughness).toBeLessThan(0.45);
      // (round 145: and the stones of the mantle's two brooches, each the upper part of a ball, 48 triangles)
      const stones = king.surfaces.filter(s => !s.tex && s.metal === 0 && s.rough < 0.5);
      expect(stones.map(s => s.pos.length / 9).sort((x, y) => y - x), `${at}: stones and pearls`).toEqual([24 * 64, 18 * 64, 2 * 48]);
      // (round 145) a mantle on the crowned head alone: its cloth and its fur, each cloth to the stage with an image
      // of its own, the fur's the lighter
      const mantle = (stand: number) => built(stand).surfaces.filter(s => /cloth_mantle/.test(s.tex)).sort((x, y) => x.tex.length - y.tex.length);
      expect(mantle(4).map(s => s.tex.replace(/^.*\/|\..*$/g, '')), `${at}: the mantle`).toEqual(['cloth_mantle', 'cloth_mantle_fur']);
      for (const s of mantle(4)) expect([surfaceKind(s), s.uv.length / 2, s.nrm.length / 3], `${at}: ${s.tex}`).toEqual(['cloth', s.pos.length / 3, s.pos.length / 3]);
      const light = (s: (typeof king.surfaces)[number]) => s.col.reduce((a, x) => a + x, 0) / s.col.length;
      expect(light(mantle(4)[1]!), `${at}: the fur against the cloth`).toBeGreaterThan(3 * light(mantle(4)[0]!));
      expect(mantle(3), `${at}: no mantle without a kingdom`).toEqual([]);
      // and nothing else on a crowned head
      expect(king.surfaces.filter(s => /cloth_(hood|veil|wimple|fillet|coif|hat)/.test(s.tex)), at).toEqual([]);
      // a person of rank without a crown: none, and a gown of another cloth than the common people's
      expect(metal(3).every(s => s.pos.length / 9 < 2500), `${at}: no crown without a kingdom`).toBe(true);
      // (round 150: the common people's gown is drawn with the wool's image, the court's with the silk's)
      // (round 156: at court the silk is plain or figured by the person's seed, a crowned head's always figured)
      const gown = (stand: number) => built(stand).surfaces.find(s => /cloth_cote(_silk(_figured)?)?\./.test(s.tex))!;
      const cloth = [1, 3, 4].map(stand => gown(stand).tex.replace(/^.*\/|\..*$/g, ''));
      expect([cloth[0], cloth[2]], `${at}: the gown's cloth`).toEqual(['cloth_cote', 'cloth_cote_silk_figured']);
      expect(['cloth_cote_silk', 'cloth_cote_silk_figured'], `${at}: the court's cloth`).toContain(cloth[1]);
      const red = (stand: number) => { const c = gown(stand).col; let r = 0, g = 0; for (let i = 0; i < c.length; i += 3) { r += c[i]!; g += c[i + 1]!; } return r / g; };
      expect(Math.abs(Math.log(red(3) / red(1))), `${at}: the court's cloth`).toBeGreaterThan(0.15);
    }
  });
});
