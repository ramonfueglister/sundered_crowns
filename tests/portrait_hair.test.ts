// The portraits of England 1356: hair, plaits, locks, sheen and beards (split from tests/portrait.test.ts).
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { PORTRAIT_TEST_WASM } from '../tools/portrait/build_portrait';
import { loadPortraitBuilder } from '../tools/portrait/load';
import { DoubleSide, FrontSide, LessDepth, ShaderLib } from 'three';
import { CARD_CORE_OPAQUE, LOCK_OPAQUE, drawOrder, surfaceKind, surfaceMaterials } from '../src/portrait/materials';
import { APOLEIA } from '../src/portrait/profile';
import { ENGLAND_1356 } from '../src/portrait/profile_1356';
import type { PortraitPerson } from '../src/portrait/wire';

const here = (name: string) => resolve(__dirname, 'portrait', name);
const people: PortraitPerson[] = JSON.parse(readFileSync(here('people.json'), 'utf8'));

describe('portrait hair and beards', { timeout: 20_000 }, () => {
  it("the grown women of England's sample do not all wear their hair one way", () => {
    // Until round 120 every woman from 20 wore the veil on forehead and cheeks: eight grown women of the sample,
    // eight ovals of grey linen, and no hair on any of them. Now (portrait/src/dress.rs `veils`) five wear the
    // veil set back over parted hair, two as before, and one of the three under 30 a girl's plaits
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const ways = { plaits: 0, back: 0, closed: 0 };
    for (const p of sample.filter((p) => p.female && p.age >= 20)) {
      const worn = b.build(p).surfaces.map((s) => s.tex);
      const veil = worn.some((t) => t.includes('/cloth_veil_linen.')),
        plaits = worn.some((t) => t.includes('/plait01_rope.'));
      expect(veil, `person ${p.pid}: the veil or plaits`).toBe(!plaits);
      if (plaits) expect(p.age, `person ${p.pid}: plaits until 30`).toBeLessThan(30);
      // hair under the veil: a body of bundles on a girl's painted layer, and no plaits
      const hair = worn.some((t) => t.includes('/hair1356_body.'));
      expect(hair, `person ${p.pid}: bundles on the painted layer`).toBe(worn.some((t) => t.includes('/plait01_cap.')));
      ways[plaits ? 'plaits' : hair ? 'back' : 'closed']++;
    }
    expect(ways).toEqual({ plaits: 1, back: 5, closed: 2 });
  });
  it('a short beard and stubble in England are the ones written for 1356', () => {
    // Apoleia's short beard and its stubble have hairs rooted in the gap between the lips that run on over the line
    // of the mouth; on a mouth closed by raising the lower lip they lie on that lip as dark bars, a row of teeth
    // (the short beard until round 62, stubble until round 67)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const worn = sample.flatMap((p) => b.build(p).surfaces.map((s) => s.tex));
    for (const beard of ['short', 'stubble']) {
      expect(
        worn.some((t) => t.includes(`/beard_${beard}1356_cap.`)),
        `${beard} of 1356 is worn`,
      ).toBe(true);
      expect(
        worn.some((t) => t.includes(`/beard_${beard}_cap.`)),
        `Apoleia's ${beard} is not`,
      ).toBe(false);
      // and everyone else's is Apoleia's
      expect(people.some((p) => b.build(p).surfaces.some((s) => s.tex.includes(`/beard_${beard}1356_cap.`)))).toBe(
        false,
      );
    }
    expect(
      people.some((p) => b.build(p).surfaces.some((s) => s.tex.includes('/beard_stubble_cap.'))),
      "a Roman wears Apoleia's stubble",
    ).toBe(true);
  });
  it('a beard of England is a layer of its own to the stage, not the shade under a head of hair', () => {
    // England's beards are a painted layer with no hair cards over it (since round 53; a full beard wears locks
    // over it since round 90, the next test). Until round 80
    // the stage drew that layer with the values of the layer under the hair of the head, which is the shade
    // between the cards there: dark, and lit all the way round. A brown beard was 13 L darker than the same man's
    // hair and as dark on the lit side of the face as on the far one, a black shape (docs/PORTRAITS.md, round 80)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const beards = sample.flatMap((p) => b.build(p).surfaces.filter((s) => s.tex.includes('/beard_')));
    const names = [...new Set(beards.map((s) => s.tex.slice(s.tex.lastIndexOf('/') + 1)))].sort();
    expect(names).toEqual(['beard_crop_cap.webp', 'beard_short1356_cap.webp', 'beard_stubble1356_cap.webp']);
    for (const s of beards) expect(surfaceKind(s), s.tex).toBe('cap');
    const cap = ENGLAND_1356.cap!;
    const drawn = (tex: string) => {
      const m = surfaceMaterials(
        {
          rough: 0.5,
          metal: 0,
          double: false,
          tex,
          nmap: '',
          pos: new Float32Array(9),
          col: new Float32Array(9).fill(0.5),
          uv: new Float32Array(6),
          nrm: new Float32Array(9),
        },
        null,
        null,
        ENGLAND_1356,
      )[0]!;
      const shader = {
        uniforms: {},
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      m.onBeforeCompile(shader as never, null as never);
      return { code: shader.fragmentShader, key: m.customProgramCacheKey() };
    };
    const look = (v: { tone: number; light: number; colour: number; wrap: number }) => [
      `diffuseColor.rgb *= mix( ${v.tone.toFixed(3)}, ${v.light.toFixed(3)}, smoothstep(`,
      `diffuseColor.rgb, ${v.colour.toFixed(3)} );`,
      `vec3 wrapBy = vec3( ${v.wrap.toFixed(3)} );`,
    ];
    const [hair, full, short, stubble] = [
      'real/bob01_cap.webp',
      'real/beard_crop_cap.webp',
      'real/beard_short1356_cap.webp',
      'real/beard_stubble1356_cap.webp',
    ].map(drawn) as [
      ReturnType<typeof drawn>,
      ReturnType<typeof drawn>,
      ReturnType<typeof drawn>,
      ReturnType<typeof drawn>,
    ];
    for (const piece of look(cap)) expect(hair.code).toContain(piece);
    for (const piece of look(cap.beard)) {
      expect(full.code).toContain(piece);
      expect(short.code).toContain(piece);
    }
    // stubble is hairs on skin that shows between them: neither lightened nor darkened (round 67)
    expect(cap.stubble).toBe(0);
    for (const piece of look({ ...cap, tone: 1, light: 1 })) expect(stubble.code).toContain(piece);
    // three programs: with one key three.js would draw all three with whichever it compiled first
    expect(new Set([hair.key, full.key, stubble.key]).size).toBe(3);
    expect(short.key).toBe(full.key);
    // a beard is lighter than the shade under hair, a dark one most of all (`tone` is the factor for dark hair,
    // `light` for hair as light as white), and it has a shaded side: light reaches less than half way round it
    expect(cap.beard.tone).toBeGreaterThan(2 * cap.tone);
    expect(cap.beard.light).toBeGreaterThan(cap.light);
    expect(cap.beard.wrap).toBeLessThan(0.5);
    expect(cap.wrap).toBe(1);
    // Round 159: a short beard was lit as if nothing stood before it (no shadow fell on a painted layer since
    // round 53, when shadows had hard edges; they are soft since round 81) and from a third of the way round its
    // shaded side: in the shade of a hood, on a jaw that is turned away, a light beard was a bright flat patch
    // (the layer of three hooded men with light brown hair L 41.1 over skin that reads 32.5 without it; 33.3 now).
    // Shadows fall on the painted layers, and a beard's layer is lit as far round as its surface faces the light
    expect(cap.shadow).toBe(true);
    expect(cap.beard.wrap).toBe(0);
  });
  it('a full beard of England is locks over its painted layer, and light hair keeps its strands', () => {
    // Until round 90 a full beard was its painted layer alone: a smooth shell with hairs drawn on it, lit as one
    // form, its outline the layer's own edge (relief round the lit jaw 5 to 9 L between the darkest and the
    // lightest tenth; with locks 10 to 17). Now 300 short locks lie over the layer, solid hair as a head's
    // locks: open bands seen from both sides, cut out by their image, in the stage's shadows. Stubble stays
    // painted. The short beard stayed painted until round 176 (a short beard of round 90's locks read as a dark
    // full beard on a boy of 17): it has short strands of its own over its layer now (5 to 10 mm long, modelled
    // in Blender, docs/PORTRAITS.md; portrait/tests/locks.rs), drawn with the same image and as the full beard's
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    let full = 0,
      short = 0;
    for (const p of sample) {
      const surfaces = b.build(p).surfaces,
        worn = surfaces.map((s) => s.tex);
      const locks = surfaces.filter((s) => s.tex.includes('/beard1356_locks.'));
      const wears = worn.some((t) => t.includes('/beard_crop_cap.')),
        strands = worn.some((t) => t.includes('/beard_short1356_cap.'));
      expect(locks.length, `person ${p.pid}: a beard's locks with the full and the short beard alone`).toBe(
        wears || strands ? 1 : 0,
      );
      if (!wears && !strands) continue;
      full += Number(wears);
      short += Number(strands);
      const lock = locks[0]!;
      expect([surfaceKind(lock), lock.double, drawOrder(lock)], `person ${p.pid}`).toEqual(['rope', true, 0]);
      const [core, fringe, ...more] = surfaceMaterials(lock, null, null, ENGLAND_1356);
      expect(more.length).toBe(0);
      expect([core!.transparent, core!.depthWrite, core!.side, core!.alphaTest]).toEqual([
        false,
        true,
        DoubleSide,
        CARD_CORE_OPAQUE,
      ]);
      expect([fringe!.transparent, fringe!.depthWrite, fringe!.side, fringe!.depthFunc]).toEqual([
        true,
        false,
        DoubleSide,
        LessDepth,
      ]);
      // the beard's locks are not the head's hair: an image of their own (coarser hairs that sway more, frayed
      // ends), and a surface of their own beside the head's bundles where the man has hair
      expect(lock.tex.includes('/hair1356_body.')).toBe(false);
      expect(lock.pos.length / 9).toBeGreaterThan(8000);
    }
    // four of the sample's men wear the full beard (940011, 940013, 940021, 940027), one the short (940019)
    expect([full, short]).toEqual([4, 1]);
    expect(
      people.some((p) => b.build(p).surfaces.some((s) => s.tex.includes('/beard1356_locks.'))),
      "no Roman wears England's beard",
    ).toBe(false);
    // The image of locks has dark strands between light ones. The stage darkens them further on light hair
    // (`sheen.light`, an exponent that grows with the hair's brightness), which cards needed: blended sheets
    // of white hair showed no strands at all. On solid locks, each lit by its own form, 1.5 turned white hair
    // and white beards into grey wool (round 90: 1.5 grey wool, 0 plastic, 0.5 white hair with strands)
    const sheen = ENGLAND_1356.sheen!;
    expect(sheen.light).toBeGreaterThan(0);
    expect(sheen.light).toBeLessThan(1);
    const shader = {
      uniforms: {},
      vertexShader: ShaderLib.physical.vertexShader,
      fragmentShader: ShaderLib.physical.fragmentShader,
    };
    surfaceMaterials(
      {
        rough: 0.6,
        metal: 0,
        double: true,
        tex: 'real/beard1356_locks.webp',
        nmap: '',
        pos: new Float32Array(9),
        col: new Float32Array(9).fill(0.5),
        uv: new Float32Array(6),
        nrm: new Float32Array(9),
      },
      null,
      null,
      ENGLAND_1356,
    )[0]!.onBeforeCompile(shader as never, null as never);
    expect(shader.fragmentShader).toContain(
      `pow( min( hairStrand / 0.8, 1.0 ), ${sheen.light.toFixed(3)} * smoothstep(`,
    );
    expect(shader.fragmentShader).toContain('directLight.color * hairLit * hairStrand');
  });
  it("a plait is solid hair: drawn with the solid surfaces, in the stage's shadows", () => {
    // Until round 86 a plait was hair cards: blended over what is behind them, throwing no shadow, and with a
    // sheen that every light gave them whether it reached them or not (a card knows of no shadow but its own
    // direction's). The far plait hangs in the head's shadow and shone as the near one. Now a plait's strands
    // are solid: one material, not blended, writing depth, one-sided; the stage lets what is not blended throw
    // shadows; and the sheen is part of each light's own share, which three.js darkens by the light's shadow
    const of = (tex: string, double: boolean) => ({
      rough: 0.6,
      metal: 0,
      double,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const compiled = (s: ReturnType<typeof of>): string[] =>
      surfaceMaterials(s, null, null, ENGLAND_1356).map((m) => {
        const shader = {
          uniforms: {},
          vertexShader: ShaderLib.physical.vertexShader,
          fragmentShader: ShaderLib.physical.fragmentShader,
        };
        m.onBeforeCompile(shader as never, null as never);
        return shader.fragmentShader;
      });
    const rope = of('real/plait01_rope.webp', false),
      cards = of('real/roman01.webp', true);
    expect([surfaceKind(rope), surfaceKind(cards)]).toEqual(['rope', 'cards']);
    expect([drawOrder(rope), drawOrder(cards)]).toEqual([0, 2]);
    const solid = surfaceMaterials(rope, null, null, ENGLAND_1356);
    expect(solid.length).toBe(1);
    expect([solid[0]!.transparent, solid[0]!.depthWrite, solid[0]!.colorWrite, solid[0]!.side]).toEqual([
      false,
      true,
      true,
      FrontSide,
    ]);
    expect(surfaceMaterials(cards, null, null, ENGLAND_1356).map((m) => m.transparent)).toEqual([false, true]);
    // the same hair: roughness and glint as the cards have them
    expect([solid[0]!.roughness, solid[0]!.anisotropy]).toEqual([
      ENGLAND_1356.cards.rough,
      ENGLAND_1356.cards.anisotropy,
    ]);
    // the sheen's two bands: on a strand from the light as it arrives (`directLight`, shadowed), inside three.js'
    // own function for one light; on cards from every light as it was sent, after all lights are done
    const [strand] = compiled(rope),
      card = compiled(cards)[1]!;
    expect(strand).toContain('directLight.color * hairLit * hairStrand');
    expect(strand).not.toContain('directionalLights[ i ].color * hairLit');
    expect(strand.indexOf('directLight.color * hairLit')).toBeLessThan(strand.indexOf('void main()'));
    expect(card).toContain('directionalLights[ i ].color * hairLit * hairStrand');
    expect(card).not.toContain('directLight.color * hairLit');
    // a profile without a sheen of strands (Apoleia's) draws a plait's strands as plain solid hair
    expect(surfaceMaterials(rope, null, null, APOLEIA)[0]!.transparent).toBe(false);
  });
  it('dark hair of England is drawn lighter and hair keeps most of its colour', () => {
    // Round 122: the strands' image and the shade baked between the bundles take half of a hair's colour away
    // before any light falls on it, and the stage left 0.7 of its colour (set in round 47 for cards, which were
    // lighter): brown hair at the crown read L 14 to 27 and a chroma of 9 to 15, where the reference's brown and
    // red heads read L 25 to 42 and 21 to 30. Hair is drawn lighter where it is dark (`sheen.tone`), as it was
    // where it is as light as white (`sheen.toneLight`: blond and white hair were as light as the reference's),
    // and keeps more of its colour
    const sheen = ENGLAND_1356.sheen!,
      cap = ENGLAND_1356.cap!;
    expect(sheen.tone).toBeGreaterThan(1.3);
    expect(sheen.tone).toBeLessThan(2);
    expect(sheen.toneLight).toBe(1);
    expect(sheen.colour).toBeGreaterThan(0.75);
    expect(sheen.colour).toBeLessThan(1);
    const of = (tex: string) => ({
      rough: 0.6,
      metal: 0,
      double: false,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    for (const tex of ['real/hair1356_body.webp', 'real/plait01_rope.webp', 'real/beard1356_locks.webp']) {
      const shader = {
        uniforms: {},
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      surfaceMaterials(of(tex), null, null, ENGLAND_1356)[0]!.onBeforeCompile(shader as never, null as never);
      expect(shader.fragmentShader, tex).toContain(
        `diffuseColor.rgb, ${sheen.colour.toFixed(3)} ) * mix( ${sheen.tone.toFixed(3)}, ${sheen.toneLight.toFixed(3)}, smoothstep( 0.08, 0.45, dot( vColor.rgb`,
      );
    }
    // the painted layers go with it: the shade under the hair keeps as much colour as the hair over it, and a short
    // beard, which is its layer alone, stays lighter than the man's hair as it was (5.5 times before the hair's 1)
    expect(cap.colour).toBe(sheen.colour);
    expect(cap.beard.tone / sheen.tone).toBeCloseTo(5.5, 5);
  });
  it('black hair has a white sheen to show its form by (round 158)', () => {
    // Black hair was a dark shape: drawn lighter it is still next to black (round 122), and the white band of its
    // sheen was set for brown hair, on which the band in the hair's own colour does the work (L 5.2 at the crown
    // of four heads for the reference's 17.9). The white band is surface reflection and does not darken with the
    // hair (Marschner et al. 2003, section 2.1): it is drawn stronger on black hair (`sheen.white`) and as it was
    // from a middle brown on (`sheen.whiteLight`, the 0.3 it was), as sharp as it was
    const sheen = ENGLAND_1356.sheen!;
    expect(sheen.whiteLight).toBe(0.3);
    expect(sheen.whiteSharp).toBe(120);
    expect(sheen.white).toBeGreaterThan(1);
    expect(sheen.white).toBeLessThan(3);
    // bundles, a plait's strands, a beard's locks, and hair cards (drawn from both sides; their second material)
    const of = (tex: string) => ({
      rough: 0.6,
      metal: 0,
      double: tex.includes('roman'),
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    for (const tex of [
      'real/hair1356_body.webp',
      'real/plait01_rope.webp',
      'real/beard1356_locks.webp',
      'real/roman01.webp',
    ]) {
      const shader = {
        uniforms: {},
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      const all = surfaceMaterials(of(tex), null, null, ENGLAND_1356);
      all[all.length - 1]!.onBeforeCompile(shader as never, null as never);
      expect(shader.fragmentShader, tex).toContain(
        `hairWhite = mix( ${sheen.white.toFixed(3)}, ${sheen.whiteLight.toFixed(3)}, smoothstep( 0.0, 0.08, dot( vColor.rgb`,
      );
      expect(shader.fragmentShader, tex).toContain('hairStrand * ( hairWhite * hairS1 * 0.08 +');
      // the strength is set where the hair's colour is read, before the lights use it
      expect(shader.fragmentShader.indexOf('hairWhite = mix(')).toBeLessThan(
        shader.fragmentShader.lastIndexOf('#include <lights_fragment_end>'),
      );
    }
  });
  it('a lock of hair is solid, open below, and frayed where its image is empty', () => {
    // Until round 87 the hair of a man's head was cards: thin sheets blended over each other, lit as one smooth
    // dome (a card's direction was the one from the head's centre), throwing no shadow on the forehead. Then it
    // was locks, as a full beard still is: arched bands, each lit by its own form, in the stage's shadows as a
    // plait's strands are. A band
    // is open below, so it is drawn from both sides; its hairs end one after the other, so the image is empty
    // between them there, and where the image is empty nothing is drawn and nothing throws a shadow
    const of = (tex: string, double: boolean) => ({
      rough: 0.6,
      metal: 0,
      double,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const locks = of('real/beard1356_locks.webp', true),
      plait = of('real/plait01_rope.webp', false);
    expect(surfaceKind(locks)).toBe('rope');
    // Round 235: England 1356 head-hair bundles also use 2 shadowed passes (opaque core + soft alpha-blended fringe)
    // so forehead fringes and wispy tips feather softly over skin and backdrop; Apoleia keeps single-pass cutout.
    const bundles = of('real/hair1356_body.webp', true);
    expect([surfaceKind(bundles), drawOrder(bundles)]).toEqual(['rope', 0]);
    expect(
      surfaceMaterials(bundles, null, null, ENGLAND_1356).map((m) => [m.transparent, m.side, m.alphaTest]),
    ).toEqual([
      [false, DoubleSide, CARD_CORE_OPAQUE],
      [true, DoubleSide, 0.01],
    ]);
    expect(surfaceMaterials(bundles, null, null, APOLEIA).length).toBe(1);
    expect(drawOrder(locks)).toBe(0);
    // Round 234: England 1356 beard hair cards render in 2 shadowed passes (opaque core + soft alpha-blended fringe)
    // so cheek transitions and lower beard wisps feather smoothly into skin and backdrop without binary cork aliasing.
    const [lock, fringe, ...more] = surfaceMaterials(locks, null, null, ENGLAND_1356);
    expect(more.length).toBe(0);
    expect([lock!.transparent, lock!.depthWrite, lock!.colorWrite, lock!.side]).toEqual([
      false,
      true,
      true,
      DoubleSide,
    ]);
    expect(lock!.alphaTest).toBe(CARD_CORE_OPAQUE);
    expect([fringe!.transparent, fringe!.depthWrite, fringe!.colorWrite, fringe!.side, fringe!.depthFunc]).toEqual([
      true,
      false,
      true,
      DoubleSide,
      LessDepth,
    ]);
    // Apoleia keeps legacy single-pass cutout behaviour untouched
    expect(surfaceMaterials(locks, null, null, APOLEIA).length).toBe(1);
    expect(lock!.alphaToCoverage).toBe(false);
    expect(LOCK_OPAQUE).toBeGreaterThan(0.25);
    expect(LOCK_OPAQUE).toBeLessThan(0.75);
    expect(CARD_CORE_OPAQUE).toBeGreaterThan(0.6);
    expect(CARD_CORE_OPAQUE).toBeLessThan(0.95);
    // a plait's strands are cut out by the same rule (their image covers everywhere) and stay one-sided
    const strand = surfaceMaterials(plait, null, null, ENGLAND_1356)[0]!;
    expect([strand.alphaTest, strand.side]).toEqual([LOCK_OPAQUE, FrontSide]);
    // the same hair as the cards were: roughness, glint, and the sheen from each light as it arrives (both passes!)
    expect([lock!.roughness, lock!.anisotropy]).toEqual([ENGLAND_1356.cards.rough, ENGLAND_1356.cards.anisotropy]);
    for (const mat of [lock!, fringe!]) {
      const shader = {
        uniforms: {},
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      mat.onBeforeCompile(shader as never, null as never);
      expect(shader.fragmentShader).toContain('directLight.color * hairLit * hairStrand');
      expect(shader.fragmentShader).not.toContain('directionalLights[ i ].color * hairLit');
    }
  });
});
