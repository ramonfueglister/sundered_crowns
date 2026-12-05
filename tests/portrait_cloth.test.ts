// The portraits of England 1356: hems, throat closures, wool, linen and silk (split from tests/portrait.test.ts).
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { PORTRAIT_TEST_WASM } from '../tools/portrait/build_portrait';
import { loadPortraitBuilder } from '../tools/portrait/load';
import { DoubleSide, ShaderLib } from 'three';
import { surfaceKind, surfaceMaterials } from '../src/portrait/materials';
import { APOLEIA } from '../src/portrait/profile';
import { ENGLAND_1356 } from '../src/portrait/profile_1356';
import { toneCurve } from '../src/portrait/finish';
import type { PortraitPerson } from '../src/portrait/wire';

const here = (name: string) => resolve(__dirname, 'portrait', name);

describe('portrait cloth and garments', { timeout: 20_000 }, () => {
  it('the hems of the garments of England are wound outward', () => {
    // a hem is a thin tube along a garment's edge (tools/portrait/pipeline/tunic_bind.py). Wound inward its normals
    // point into it, the stage's shadow lookup starts inside the tube, and the hem lies in its own shadow: a black
    // cord round hood, veil and neckline (until round 61). On a tube with normals pointing outward, position and
    // normal change in the same direction from corner to corner of a triangle (nine in ten of the hems' triangles
    // or more as they are now, one in ten wound inward).
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const seen = new Map<string, number>();
    for (const p of sample) {
      for (const s of b.build(p).surfaces) {
        if (surfaceKind(s) !== 'cloth') continue;
        // (a man's coif, round 132, drawn with the fillet's image: its edge is the sheet itself turned in, no tube)
        if (s.tex.includes('/cloth_fillet.')) continue;
        let hem = 0,
          outward = 0;
        for (let t = 0; t + 2 < s.pos.length / 3; t += 3) {
          // the hem's texture coordinates run along it and a twentieth of the image round it
          if (![0, 1, 2].every((k) => Math.abs(s.uv[(t + k) * 2 + 1]!) <= 0.05)) continue;
          let along = 0;
          for (const [i, j] of [
            [0, 1],
            [1, 2],
            [2, 0],
          ] as const) {
            for (let a = 0; a < 3; a++)
              along +=
                (s.pos[(t + i) * 3 + a]! - s.pos[(t + j) * 3 + a]!) *
                (s.nrm[(t + i) * 3 + a]! - s.nrm[(t + j) * 3 + a]!);
          }
          hem++;
          if (along > 0) outward++;
        }
        if (hem) {
          expect(outward / hem, `person ${p.pid}: ${s.tex}`).toBeGreaterThan(0.8);
          seen.set(s.tex, hem);
        }
      }
    }
    // gown, hood on the head and thrown back, veil and wimple all have a hem
    expect([...seen.keys()].map((t) => t.replace(/^.*\/|\..*$/g, '')).sort()).toEqual([
      'cloth_cote',
      'cloth_hood_down',
      'cloth_hood_up',
      'cloth_veil_linen',
      'cloth_wimple',
    ]);
  });
  it('the hems of the garments of England are part of the cloth', () => {
    // a hem that is a mesh of its own, each of its points bound to its own nearest triangle of the body, leaves the
    // cloth's edge on a body other than the one the garment was draped on: under the chin of a hood it hung a
    // finger's breadth above the edge, with the throat between them (until round 63). Welded, one corner of the
    // tube's ring is the cloth's own edge vertex: a third of the tube's triangles have a corner on the cloth
    // (fewer on a child's gown, a fifth; none before)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const seen = new Set<string>();
    for (const p of sample) {
      for (const s of b.build(p).surfaces) {
        if (surfaceKind(s) !== 'cloth' || s.tex.includes('/cloth_fillet.')) continue;
        const at = (v: number) => `${s.pos[v * 3]},${s.pos[v * 3 + 1]},${s.pos[v * 3 + 2]}`;
        const hem = (t: number) => [0, 1, 2].every((k) => Math.abs(s.uv[(t + k) * 2 + 1]!) <= 0.05);
        const cloth = new Set<string>();
        for (let t = 0; t + 2 < s.pos.length / 3; t += 3) if (!hem(t)) for (const k of [0, 1, 2]) cloth.add(at(t + k));
        let tube = 0,
          welded = 0;
        for (let t = 0; t + 2 < s.pos.length / 3; t += 3) {
          if (!hem(t)) continue;
          tube++;
          if ([0, 1, 2].some((k) => cloth.has(at(t + k)))) welded++;
        }
        if (tube) {
          expect(welded / tube, `person ${p.pid}: ${s.tex}`).toBeGreaterThan(0.15);
          seen.add(s.tex.replace(/^.*\/|\..*$/g, ''));
        }
      }
    }
    expect([...seen].sort()).toEqual([
      'cloth_cote',
      'cloth_hood_down',
      'cloth_hood_up',
      'cloth_veil_linen',
      'cloth_wimple',
    ]);
  });
  it('the hood worn on the head and the wimple are closed under the chin', () => {
    // until round 63 the hood was open in front down to the chest, its front edges hanging beside the neck as cords,
    // and until round 64 the wimple stood round the neck as a ring: their hems in front were half a hand and more
    // in front of the skin, and what cloth they had under the chin lay inside the head (rays from the head's centre
    // end in the mouth's cavity). Closed, the hem of the opening for the face lies on the throat between the gown's
    // neckline and the face: no more than 3 cm in front of the skin at its height (the builder's units are 10 cm)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const worn = { cloth_hood_up: 0, cloth_wimple: 0 };
    for (const p of sample) {
      const surfaces = b.build(p).surfaces;
      const gown = surfaces.find((s) => s.tex.includes('/cloth_cote.')),
        skin = surfaces.find((s) => surfaceKind(s) === 'skin');
      for (const name of Object.keys(worn) as (keyof typeof worn)[]) {
        const cloth = surfaces.find((s) => s.tex.includes(`/${name}.`));
        if (!cloth || !gown || !skin) continue;
        worn[name]++;
        // (the neckline beside the middle: since round 110 a man's gown is opened in the middle in a V, which
        // ends 3 cm to either side)
        let neckline = -Infinity;
        for (let v = 0; v < gown.pos.length / 3; v++) {
          const x = Math.abs(gown.pos[v * 3]!);
          if (x > 0.3 && x < 0.45 && gown.pos[v * 3 + 2]! > 0.5) neckline = Math.max(neckline, gown.pos[v * 3 + 1]!);
        }
        let on = 0;
        for (let v = 0; v < cloth.pos.length / 3; v++) {
          const [x, y, z] = [cloth.pos[v * 3]!, cloth.pos[v * 3 + 1]!, cloth.pos[v * 3 + 2]!];
          if (
            Math.abs(cloth.uv[v * 2 + 1]!) > 0.05 ||
            Math.abs(x) > 0.15 ||
            z < 0.5 ||
            y < neckline + 0.1 ||
            y > neckline + 1.0
          )
            continue;
          let front = -Infinity;
          for (let k = 0; k < skin.pos.length / 3; k++) {
            if (Math.abs(skin.pos[k * 3]! - x) < 0.12 && Math.abs(skin.pos[k * 3 + 1]! - y) < 0.05)
              front = Math.max(front, skin.pos[k * 3 + 2]!);
          }
          if (z - front > -0.02 && z - front < 0.3) on++;
        }
        expect(on, `person ${p.pid}: points of the hem of ${name} on the throat`).toBeGreaterThan(20);
      }
    }
    expect(worn.cloth_hood_up).toBeGreaterThan(3);
    expect(worn.cloth_wimple).toBeGreaterThan(1);
  });
  it('silk is drawn smoother than wool and shines (round 150)', () => {
    // The court's gown is of silk (`DressSet::gown_image`, an image named `_silk`): the stage draws wool and
    // linen as matt cloth, silk with a glint along its folds. Until then a lord's gown was the villagers' wool
    // in a stronger dye.
    const of = (tex: string) => ({
      rough: 0.5,
      metal: 0,
      double: false,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const look = (tex: string) => {
      const m = surfaceMaterials(of(tex), null, null, ENGLAND_1356)[0]!;
      return { rough: m.roughness, ior: m.ior, tone: m.color.r, side: m.side };
    };
    const [wool, silk, linen] = [
      look('real/cloth_cote.webp'),
      look('real/cloth_cote_silk.webp'),
      look('real/cloth_smock.webp'),
    ];
    expect(surfaceKind(of('real/cloth_cote_silk.webp'))).toBe('cloth');
    const k = ENGLAND_1356.cloth!;
    expect([wool.rough, linen.rough, silk.rough]).toEqual([0.95, 0.95, k.silk.rough]);
    expect(silk.rough).toBeLessThan(0.7);
    expect(silk.ior).toBeGreaterThan(wool.ior);
    expect([wool.tone, linen.tone, silk.tone]).toEqual([k.wool, k.linen, k.silk.tone]);
    expect(silk.side).toBe(DoubleSide);
    // Apoleia's profile has no cloth of its own: an image named so is drawn as any cloth
    expect(surfaceMaterials(of('real/cloth_cote_silk.webp'), null, null, APOLEIA)[0]!.roughness).toBe(0.95);
  });
  it('a figured silk has its figure drawn in gold (round 156)', () => {
    // Half of the court's gowns are of a silk with a figure woven in in gold thread (`DressSet::gown_figured`, an
    // image named `_figured`): the figure is the image's covering, and where the covering is less than 1 the
    // stage draws the gold's colour in place of the dye's, with the gold's roughness and share of metal. The
    // rest of the cloth is the plain silk's.
    // (round 169) Not all of the figure is gold: `cover` of it, the rest the ground between the gold's threads.
    const of = (tex: string) => ({
      rough: 0.5,
      metal: 0,
      double: false,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const drawn = (tex: string, profile = ENGLAND_1356) => {
      const m = surfaceMaterials(of(tex), null, null, profile)[0]!;
      const shader = {
        uniforms: {},
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      m.onBeforeCompile(shader as never, null as never);
      return { m, code: shader.fragmentShader, key: m.customProgramCacheKey() };
    };
    const [plain, figured] = [drawn('real/cloth_cote_silk.webp'), drawn('real/cloth_cote_silk_figured.webp')];
    const k = ENGLAND_1356.cloth!;
    expect([figured.m.roughness, figured.m.color.r, figured.m.ior]).toEqual([
      plain.m.roughness,
      plain.m.color.r,
      plain.m.ior,
    ]);
    expect(plain.code).toBe(ShaderLib.physical.fragmentShader);
    expect(figured.code).toContain(`silkFigure = ( 1.0 - sampledDiffuseColor.a ) * ${k.figured.cover.toFixed(3)};`);
    expect(k.figured.cover).toBeGreaterThan(0.5);
    expect(k.figured.cover).toBeLessThan(1);
    expect(figured.code).toContain(`vec3( ${k.figured.gold.map((c) => c.toFixed(3)).join(', ')} )`);
    expect(figured.code).toContain(
      `roughnessFactor = mix( roughnessFactor, ${k.figured.rough.toFixed(3)}, silkFigure );`,
    );
    expect(figured.code).toContain(
      `metalnessFactor = mix( metalnessFactor, ${k.figured.metal.toFixed(3)}, silkFigure );`,
    );
    // the figure is declared before it is used, and both after the image is read
    const at = (piece: string) => figured.code.indexOf(piece);
    expect(at('#include <map_fragment>')).toBeLessThan(at('float silkFigure'));
    expect(at('float silkFigure')).toBeLessThan(at('roughnessFactor = mix'));
    expect(figured.key).not.toBe(plain.key);
    // gold is yellow and lighter than any dye is drawn
    const [r, g, b] = k.figured.gold;
    expect(r > g && g > 2 * b && r > 1).toBe(true);
    // Apoleia's profile has no cloth of its own: an image named so is drawn as any cloth
    expect(drawn('real/cloth_cote_silk_figured.webp', APOLEIA).code).toBe(ShaderLib.physical.fragmentShader);
  });
  it('the wool of England is drawn light enough to be a colour, its linen as it is', () => {
    // (round 108) Set beside the reference, England's gowns and hoods were black shapes under the heads: read on
    // the sheets, the chest of six people had L 10 and a chroma of 7 where the reference's clothes have 30 and
    // 17. The builder's wools are a cloth's own colour, a quarter as light as skin, and the picture's curve draws
    // the darks together. The stage draws wool `cloth.wool` times lighter, as `cap.light` does hair: L 25 and a
    // chroma of 17 with the wools of that round. Linen, light as it is, is left.
    const k = ENGLAND_1356.cloth!;
    expect(APOLEIA.cloth).toBeNull();
    expect(k.wool).toBeGreaterThan(2);
    expect(k.wool).toBeLessThan(3.5);
    expect(k.linen).toBe(1);
    const of = (tex: string) => ({
      rough: 0.9,
      metal: 0,
      double: true,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.2),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const light = (tex: string, p = ENGLAND_1356): number => surfaceMaterials(of(tex), null, null, p)[0]!.color.r;
    for (const wool of ['real/cloth_cote.webp', 'real/cloth_hood_up.webp', 'real/cloth_hood_down.webp'])
      expect(light(wool), wool).toBe(k.wool);
    for (const linen of [
      'real/cloth_veil_linen.webp',
      'real/cloth_wimple.webp',
      'real/cloth_smock.webp',
      'real/cloth_fillet.webp',
    ])
      expect(light(linen), linen).toBe(k.linen);
    expect(light('real/cloth_tunic.webp', APOLEIA)).toBe(1);
    // the garments England's sample wears are those: the stage tells wool from linen by an image's name
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const worn = new Set(
      sample.flatMap((p) =>
        b
          .build(p)
          .surfaces.filter((s) => surfaceKind(s) === 'cloth')
          .map((s) => s.tex),
      ),
    );
    // (since round 110 with the linen under the gown, a smock's and a shirt's, drawn with one image; the gown's
    // cuts are drawn with the gown's; since round 132 with a man's coif, drawn with the fillet's image: until
    // then the stage took that image for wool, and the fillet of round 128 was drawn `cloth.wool` times too light)
    expect([...worn].sort()).toEqual(
      [
        'cloth_cote',
        'cloth_fillet',
        'cloth_hood_down',
        'cloth_hood_up',
        'cloth_smock',
        'cloth_veil_linen',
        'cloth_wimple',
      ].map((n) => `real/${n}.webp`),
    );
    // what the factor is for: a wool of the builder under the light a chest gets lies deep in the curve's toe,
    // where a value is drawn darker than it is; lifted, it comes out at more than three times its lightness
    const y = (x: number): number => toneCurve(x, ENGLAND_1356.finish!.curve);
    const chest = 0.03;
    expect(y(chest)).toBeLessThan(chest * 0.5);
    expect(y(chest * k.wool) / y(chest)).toBeGreaterThan(3.5);
  });
});
