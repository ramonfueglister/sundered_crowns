// The portraits of England 1356: skin tone, stage lighting, shadows and tone curve (split from tests/portrait.test.ts).
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { PORTRAIT_TEST_WASM } from '../tools/portrait/build_portrait';
import { loadPortraitBuilder } from '../tools/portrait/load';
import { ShaderLib } from 'three';
import { portraitSkinTone, skinTone, surfaceKind, surfaceMaterials } from '../src/portrait/materials';
import { APOLEIA } from '../src/portrait/profile';
import { ENGLAND_1356 } from '../src/portrait/profile_1356';
import { CURVE, toneCurve } from '../src/portrait/finish';
import type { PortraitPerson } from '../src/portrait/wire';
import { keyPlaces } from '../src/portrait/stage';

const here = (name: string) => resolve(__dirname, 'portrait', name);
const people: PortraitPerson[] = JSON.parse(readFileSync(here('people.json'), 'utf8'));

describe('portrait skin and lighting', { timeout: 20_000 }, () => {
  it('the skin of a person of England is light enough to take the whole tint, whatever is painted darker on it', () => {
    // the tint goes by the person's skin as a whole (the median of its colours), not point by point: a point
    // painted darker (the shadow of a beard, a fold) took less of the red and turned olive
    expect(skinTone(new Float32Array([0.9, 0.9, 0.9, 0.1, 0.1, 0.1, 0.5, 0.5, 0.5]))).toBeCloseTo(0.5, 5);
    expect(skinTone(new Float32Array(0))).toBe(0);
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    expect(sample.length).toBe(36);
    const tones = sample.map((p) => skinTone(b.build(p).surfaces.find((s) => surfaceKind(s) === 'skin')!.col));
    // 0.44 to 0.63: from 0.45 on a skin takes all of the tint (materials.ts skinLook)
    for (const t of tones) expect(t).toBeGreaterThan(0.4);
  });
  it("a dark skin has a warm, weaker highlight and little of the down's sheen; a skin of England's is drawn as it was", () => {
    // (round 111) the white gleam that is lost in the light of a pale cheek lies as a grey film on a dark one, and
    // the pale sheen of the down as ash. Both go by the person's tone, in full from 0.30 on: England's sample
    // lies at 0.46 to 0.66, the world's goes down to 0.07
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
    const skin = of('real/skin_young_female.webp');
    expect(surfaceKind(skin)).toBe('skin');
    const look = (tone: number) => {
      const m = surfaceMaterials(skin, null, null, ENGLAND_1356, tone)[0]!;
      return [m.specularIntensity, m.specularColor.r, m.specularColor.g, m.specularColor.b, m.sheen];
    };
    for (const tone of [0.3, 0.46, 0.66]) expect(look(tone)).toEqual([1, 1, 1, 1, ENGLAND_1356.skin!.fuzz]);
    const dark = look(0.07);
    expect(dark[0]).toBeLessThan(0.55);
    expect(dark[0]).toBeGreaterThanOrEqual(0.5);
    expect(dark[1]).toBe(1);
    expect(dark[2]).toBeLessThan(0.8);
    expect(dark[3]).toBeLessThan(0.62);
    expect(dark[4]).toBeLessThan(0.3 * ENGLAND_1356.skin!.fuzz);
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    for (const p of sample) {
      const out = b.build(p);
      expect(portraitSkinTone(out.surfaces)!, `person ${p.pid}`).toBeGreaterThan(0.3);
      // and none of England's sample wears tightly curled hair. Every head is drawn with the skin's image that has
      // no light painted into it (round 113: the stage lights the face, and the light of the photographs the
      // images are made from stood under it as a pale band from the nose's root under the eyes; round 111 drew
      // only a head with a flat nose root with it)
      expect(
        out.surfaces.some((s) => s.tex.includes('_fleece.')),
        `person ${p.pid}`,
      ).toBe(false);
      expect(
        out.surfaces.some((s) => s.tex.includes('_flat.')),
        `person ${p.pid}`,
      ).toBe(true);
    }
    // one program for the skin of a stage, whichever of its images a head is drawn with
    const key = (tex: string) => surfaceMaterials(of(tex), null, null, ENGLAND_1356, 0.5)[0]!.customProgramCacheKey();
    expect(key('real/skin_young_female.webp')).toBe(key('real/skin_old_male_flat.webp'));
  });
  it('a scar takes the tone of the skin it lies in', () => {
    // a scar of the real look is a small surface of skin of its own, lighter than the skin as a whole: with a
    // tone of its own it would take more of the profile's tint than the skin round it and show as a patch
    const tint = (s: object, tone?: number): number[] => {
      const shader = {
        uniforms: {} as Record<string, { value: { toArray(): number[] } }>,
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      surfaceMaterials(s as never, null, null, ENGLAND_1356, tone)[0]!.onBeforeCompile(shader as never, null as never);
      return shader.uniforms.skinTint!.value.toArray();
    };
    const of = (corners: number, light: number) => ({
      rough: 0.5,
      metal: 0,
      double: false,
      tex: 'real/skin_young_female.webp',
      nmap: '',
      pos: new Float32Array(3 * corners),
      col: new Float32Array(3 * corners).fill(light),
      uv: new Float32Array(2 * corners),
      nrm: new Float32Array(3 * corners),
    });
    const [skin, scar] = [of(300, 0.25), of(30, 0.6)];
    const tone = portraitSkinTone([scar, skin] as never);
    expect(tone).toBeCloseTo(0.25);
    expect(portraitSkinTone([{ ...skin, tex: '' }] as never)).toBeUndefined();
    expect(tint(scar, tone)).toEqual(tint(skin, tone));
    expect(tint(scar)).not.toEqual(tint(skin));
  });
  it("a child of England has a child's skin: less of the pores, the relief and the blotches of the grown", () => {
    // (round 105) the skin's images and the stage's noise are a grown person's: on a child of two they drew a
    // small adult's leathery skin. The builder says how much of a child the person still is, the stage takes that
    // share of the way from the grown's fine structure to `skin.child` of it.
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const young = (age: number, female: boolean) => b.build({ ...sample.find((q) => q.female === female)!, age }).young;
    for (const female of [true, false]) {
      for (const age of [2, 5, 8, 11]) expect(young(age, female), `${age}`).toBe(1);
      expect(young(13, female)).toBeGreaterThan(0);
      expect(young(13, female)).toBeLessThan(1);
      for (const age of [17, 24, 68]) expect(young(age, female), `${age}`).toBe(0);
    }
    // a look without a dress table has none of it
    expect(b.build(people[0]!).young).toBe(0);
    const k = ENGLAND_1356.skin!;
    expect(k.child).toBeGreaterThan(0.1);
    expect(k.child).toBeLessThan(0.6);
    const skin = {
      rough: 0.5,
      metal: 0,
      double: false,
      tex: 'real/skin_young_female.webp',
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.3),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    };
    const fine = (share?: number): [number, number] => {
      const m = surfaceMaterials(skin, null, null, ENGLAND_1356, 0.3, share)[0]!;
      const shader = {
        uniforms: {} as Record<string, { value: number }>,
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      m.onBeforeCompile(shader as never, null as never);
      // relief, blotches and speckle are drawn by the share
      expect(shader.fragmentShader).toContain('* skinFine * ( skinNoise');
      expect(shader.fragmentShader).toContain('* skinFine * skinA');
      expect(shader.fragmentShader).toContain('* skinFine * skinB');
      return [m.normalScale.x, shader.uniforms.skinFine!.value];
    };
    expect(fine()).toEqual([k.pores, 1]);
    expect(fine(0)).toEqual([k.pores, 1]);
    expect(fine(1)[0]).toBeCloseTo(k.pores * k.child);
    expect(fine(1)[1]).toBeCloseTo(k.child);
    expect(fine(0.5)[1]).toBeCloseTo((1 + k.child) / 2);
  });
  it("the light a shadow on England's skin lets through comes out of the skin red", () => {
    // (round 113) The key light's shadow is drawn at 0.7 and the rim light's at 0.5 (`shadow.strength`,
    // `rimShadow`): what a shadow lets through stands for light that went through the nose or came off the cheek.
    // In the lamp's own colour it lay on the shaded half of a face as a grey film (the rim light is blue): the
    // shaded cheek of the sample's women had a chroma 9.6 under the lit cheek's, the men's 15.3, where four faces
    // of the reference keep it within 2. It takes the colour `skin.bleed` now, and the highlight none of it.
    // The stronger gloss in a stripe down the nose's back (`skin.zone`, rounds 106 to 112) is gone: it was held
    // to one face's reading and lay on every nose as a pale patch
    const k = ENGLAND_1356.skin!;
    expect(k.bleed[0]).toBe(1);
    expect(k.bleed[1]).toBeLessThan(0.7);
    expect(k.bleed[1]).toBeGreaterThan(k.bleed[2]);
    expect(k.bleed[2]).toBeGreaterThan(0.1);
    expect('zone' in k).toBe(false);
    const skin = {
      rough: 0.5,
      metal: 0,
      double: false,
      tex: 'real/skin_young_female_flat.webp',
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.3),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    };
    const drawn = (profile: typeof ENGLAND_1356) => {
      const m = surfaceMaterials(skin, null, null, profile, 0.3)[0]!;
      const shader = {
        uniforms: {} as Record<string, { value: number }>,
        vertexShader: ShaderLib.physical.vertexShader,
        fragmentShader: ShaderLib.physical.fragmentShader,
      };
      m.onBeforeCompile(shader as never, null as never);
      return shader;
    };
    const through = (c: readonly number[]) =>
      `mix( vec3( ${c.map((v) => v.toFixed(3)).join(', ')} ), vec3( 1.0 ), skinSeen )`;
    const shader = drawn(ENGLAND_1356);
    expect(shader.fragmentShader).toContain(through(k.bleed));
    // where the lamp is seen in full the light is the lamp's, and the highlight is the lamp's share alone
    expect(shader.fragmentShader).toContain('directLight.color *= skinShare;');
    expect(shader.fragmentShader).toContain('skinGloss = skinSeen / max( skinShare, vec3( 1e-4 ) );');
    expect(shader.fragmentShader).not.toContain('vSkinUv');
    expect(shader.vertexShader).not.toContain('vSkinUv');
    // a profile with a white bleed lets the lamp's own colour through, as until round 112
    expect(drawn({ ...ENGLAND_1356, skin: { ...k, bleed: [1, 1, 1] } }).fragmentShader).toContain(through([1, 1, 1]));
  });
  it("England's stage lights a face from above and from the side it is turned away from", () => {
    // a face lit level and from the side it is turned to has no shaded half and no shade under brow, nose and
    // lip (rounds 60 to 72: flat, pale, the eyes wide in full light). The key light stands on the other side of
    // the camera, far enough round that the far cheek lies in shade and near enough that the face's front is
    // lit, and high enough to shade the eye's socket without being a light from the ceiling
    const { key, rim, fill, bounce } = ENGLAND_1356.lights;
    const degrees = (r: number): number => (r * 180) / Math.PI;
    const round = degrees(Math.atan2(key.from[0], key.from[2]) - ENGLAND_1356.turn);
    const above = degrees(Math.atan2(key.from[1], Math.hypot(key.from[0], key.from[2])));
    expect(key.from[0] * Math.sin(ENGLAND_1356.turn)).toBeLessThan(0);
    expect(round).toBeGreaterThan(45);
    expect(round).toBeLessThan(75);
    expect(above).toBeGreaterThan(30);
    expect(above).toBeLessThan(45);
    // the rim light stands behind the head on the shaded side: it draws the far cheek's edge and does not light
    // the cheek beside the nose (which faces half a radian round from the face's front)
    expect(rim.from[2]).toBeLessThan(0);
    expect(rim.from[0] * key.from[0]).toBeLessThan(0);
    const facing = (l: { from: readonly [number, number, number] }, turned: number): number => {
      const a = ENGLAND_1356.turn - turned * Math.sign(key.from[0]);
      return (l.from[0] * Math.sin(a) + l.from[2] * Math.cos(a)) / Math.hypot(...l.from);
    };
    // it stands behind the plane of that cheek, not in it (round 85): until then it stood 2 degrees in front of
    // the plane, and skin that a light skims shines pale towards whoever looks at it from the other side: a grey
    // patch between the nose and the far eye, on a child's flat face the whole field (16.4 % of it grey on the
    // children, 6.2 % on the reference's woman; then 8.3 %, and 1.0 % since round 94, when the highlight of the
    // hidden rim went)
    expect(facing(rim, 0.5)).toBeLessThan(-0.05);
    // and it stays above the head: hair that hangs straight down shines most under a level light (a girl's far
    // plait 11.5 L lighter with the rim level, a pale lilac, while a plait was cards), and level it lays more
    // grey beside the nose on everyone but small children (round 86: the young 10.7 %, women 9.1 %, men 11.1 %,
    // with the rim as it is 6.5, 6.2, 7.9)
    const over = degrees(Math.atan2(rim.from[1], Math.hypot(rim.from[0], rim.from[2])));
    expect(over).toBeGreaterThan(15);
    expect(over).toBeLessThan(35);
    // the far side of the nose faces a quarter turn round from the face's front, where neither the key nor a
    // light from below reaches it: with the head's whole shadow in the rim light it was a black wedge between
    // nose and far eye (55 L darker than the nose's back on the women, the reference's woman 35, on whom a pale
    // bluish streak lies along the nose's far side). The rim light shines on that side from 43 degrees off its
    // normal (36 until round 85), and half of the head's shadow is taken off it (round 83; as light, and since
    // round 94 without the highlight of a lamp that is hidden there)
    expect(facing(rim, Math.PI / 2)).toBeGreaterThan(0.6);
    // (round 123) under a key twice as large again the key itself reaches further round the nose, and the shade
    // beside it was lighter than five faces of the reference have it: a tenth of the rim passes the head now,
    // not half. Not none: the stage still has no light that goes through a nose or comes back off a cheek
    expect(ENGLAND_1356.rimShadow).toBeGreaterThan(0.5);
    expect(ENGLAND_1356.rimShadow).toBeLessThan(1);
    // two weak lights lighten the shade. What chest and ground throw back (round 78) comes from below and in
    // front, from the middle, and reaches what faces down: the jaw's underside and the neck under it, the upper
    // lip, the skin under the brow. Until then the one fill stood level on the far side (10 degrees below, 0.07
    // of the key): the neck under the chin was 53 L darker than the lit cheek where the reference's is 42, and
    // the upper lip had to be painted half as light again
    const below = (l: { from: readonly [number, number, number] }): number =>
      degrees(Math.atan2(-l.from[1], Math.hypot(l.from[0], l.from[2])));
    expect(below(bounce)).toBeGreaterThan(20);
    expect(below(bounce)).toBeLessThan(45);
    expect(bounce.from[2]).toBeGreaterThan(0);
    expect(Math.abs(bounce.from[0])).toBeLessThan(0.2 * bounce.from[2]);
    // the fill is the photographer's (round 83): in front on the side away from the key and about level, so that
    // it reaches the far eye's socket and the far side of the nose (from round 78 to 82 the light from below did
    // both, from the key's side: a man's eye was 60 L darker than his lit cheek, the reference's emperor's 41)
    expect(fill.from[0] * key.from[0]).toBeLessThan(0);
    expect(fill.from[2]).toBeGreaterThan(0);
    expect(Math.abs(below(fill))).toBeLessThan(20);
    expect(facing(fill, 0)).toBeGreaterThan(0.4);
    expect(facing(fill, Math.PI / 2)).toBeGreaterThan(0.4);
    // it is the light of the face's far side, in the skin's own colour: until round 85 much of the light there
    // was the rim's grey gloss, and with the rim behind the cheek's plane and the fill as it was (a tenth of the
    // key) the shade beside a woman's nose was 6 L darker and a man's far cheek 6 (with the fill at 0.16 of the
    // key 2 L darker each; the reference's woman 9 L lighter there than ours)
    // That was under ACES, which darkens what is dark. Since round 103 the picture is finished through a curve of
    // its own, and round 106 held the stage against the reference's numbers line by line (tools/portrait/
    // gauntlet.mjs): with the fill above 0.13 of the key a woman's far cheek was 22.1 L under the lit one and the
    // shade beside her nose 30.6 (the reference's 27.7 and 34 to 35), a face without a shaded half; at 0.078 of
    // the key they are 24.4 and 33.6. The fill is still a light, and the stronger of the two.
    // (Round 113) The fill has the colour of light that comes off skin and cloth (a red: its green 0.32 and its
    // blue 0.14 of its red), so that the shaded half of a face keeps the skin's colour; a light of that colour is
    // 0.45 as light as a white one of its energy. The lights are held by how light they are: until then the
    // fill, nearly white, was 0.069 of the key by that (0.078 by energy; the limits 0.06 and 0.11 by energy
    // are 0.053 and 0.097 by lightness), now 0.057
    const channel = (hex: string, k: number): number => {
      const v = parseInt(hex.slice(1 + 2 * k, 3 + 2 * k), 16) / 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    const light = (l: { colour: string; energy: number }): number =>
      l.energy * (0.2126 * channel(l.colour, 0) + 0.7152 * channel(l.colour, 1) + 0.0722 * channel(l.colour, 2));
    expect(light(fill)).toBeGreaterThan(0.053 * light(key));
    expect(light(fill)).toBeLessThan(0.097 * light(key));
    expect(light(fill)).toBeGreaterThan(light(bounce));
    expect(channel(fill.colour, 1)).toBeLessThan(0.5 * channel(fill.colour, 0));
    expect(channel(fill.colour, 2)).toBeLessThan(channel(fill.colour, 1));
    // each of the two is a light, and both together far weaker than the key: the face keeps its shaded half
    for (const l of [fill, bounce]) expect(light(l)).toBeGreaterThan(0.044 * light(key));
    expect(light(fill) + light(bounce)).toBeGreaterThan(0.097 * light(key));
    expect(light(fill) + light(bounce)).toBeLessThan(0.159 * light(key));
    expect(ENGLAND_1356.sky.energy).toBeLessThan(0.15 * key.energy);
    // Apoleia's stage is as it was
    expect(APOLEIA.lights.key.from).toEqual([-3.5, 4.5, 5.0]);
    expect(APOLEIA.lights.fill).toEqual({ from: [3.0, -1.0, 5.0], colour: '#ffe2c8', energy: 0.35 });
    expect(APOLEIA.lights.bounce.energy).toBe(0);
    expect(APOLEIA.rimShadow).toBe(0);
    expect(APOLEIA.exposure).toBe(0.92);
  });
  it("England's picture is finished through a curve that keeps a colour's hue", () => {
    // Until round 103 the picture went onto the canvas through three.js' ACES curve, which bends red, green and
    // blue each on its own: lit skin turned yellow and pale, whatever the skin's colour, and the rounds mended
    // that through the skin's tint. The profile now finishes its picture itself (finish.ts): drawn in linear
    // light, finer than the canvas, through a curve on the strongest of the three colours
    const f = ENGLAND_1356.finish!;
    expect(APOLEIA.finish).toBeNull();
    expect(f.fine).toBeGreaterThanOrEqual(2);
    expect(f.hue).toBeGreaterThan(0.8);
    // the curve: nothing in, nothing out; it rises all the way; its straight part begins at `start`, which it
    // leaves where it is, with the slope `contrast`; it comes to rest at white and never passes it
    const y = (x: number): number => toneCurve(x, f.curve);
    expect(y(0)).toBe(0);
    for (let x = 0.01; x < 8; x += 0.01) expect(y(x), `at ${x.toFixed(2)}`).toBeGreaterThan(y(x - 0.01));
    expect(y(f.curve.start)).toBeCloseTo(f.curve.start, 6);
    expect((y(f.curve.start + 0.02) - y(f.curve.start + 0.01)) / 0.01).toBeCloseTo(f.curve.contrast, 3);
    expect(y(8)).toBeLessThanOrEqual(1);
    expect(y(8)).toBeGreaterThan(0.99);
    // darks are drawn together, not lifted: under the straight part the curve lies under the straight line
    expect(y(f.curve.start / 4)).toBeLessThan(f.curve.start / 4);
    // the shader has the same curve, and takes it on the strongest colour
    expect(CURVE).toContain('float toneCurve( float x, float a, float m, float l, float c )');
    // the backdrop is part of the picture: nothing of the page shows through it
    expect(f.backdrop).not.toBeNull();
  });
  it('the skin of England shows no highlight of a lamp that is hidden', () => {
    // A shadow that is not full lets a share of its light through (the key's 0.3, the rim's half): that share
    // stands for light that comes by other ways, off a wall, off the cheek, through the nose. three.js lets the
    // same share of the lamp's highlight through, which nothing stands for: from a place in a lamp's shadow the
    // lamp is not seen, and a highlight is the lamp seen in the skin. Until round 94 the rim light's highlight
    // came through the head at half strength, strongest where the lamp would skim the skin: a pale grey patch
    // between the nose and the far eye of every face (of that field grey on children 8.3 %, the young 7.0,
    // women 6.3, men 7.8; now 1.0, 4.4, 3.5, 6.3: what is left lies where the rim light itself falls)
    const of = (tex: string, double: boolean) => ({
      rough: 0.5,
      metal: 0,
      double,
      tex,
      nmap: '',
      pos: new Float32Array(9),
      col: new Float32Array(9).fill(0.5),
      uv: new Float32Array(6),
      nrm: new Float32Array(9),
    });
    const compiled = (s: ReturnType<typeof of>, p = ENGLAND_1356): string =>
      surfaceMaterials(s, null, null, p)
        .map((m) => {
          const shader = {
            uniforms: {},
            vertexShader: ShaderLib.physical.vertexShader,
            fragmentShader: ShaderLib.physical.fragmentShader,
          };
          m.onBeforeCompile(shader as never, null as never);
          return shader.fragmentShader;
        })
        .join('\n');
    const skin = compiled(of('real/skin_young_female.webp', false));
    // the loop over the lights is the skin's own, every light begins as a lamp that is seen, and each light's
    // highlight is taken by what the loop found
    expect(skin).not.toContain('#include <lights_fragment_begin>');
    expect(skin).toContain('getDirectionalLightInfo( directionalLight, directLight ); skinGloss = vec3( 1.0 );');
    expect(skin).toContain('directLight.color *= skinShare;');
    expect(skin).toContain(
      'reflectedLight.directSpecular += irradiance * specularBRDF * material.multiScatteringCompensation * skinGloss * skinOil;',
    );
    expect(skin.indexOf('* skinGloss * skinOil;')).toBeLessThan(skin.indexOf('void main()'));
    // the shader's own arithmetic, run here for one colour at a time: of a lamp of which the share `seen` is seen
    // through a shadow of some strength, the light keeps what the shadow lets through, in the colour of light
    // that has been in skin (`skin.bleed`, round 113), and the highlight only the share seen, in the lamp's own
    const seenLine = /float skinSeen = (saturate\(.*\));/.exec(skin)![1]!,
      shareLine = /vec3 skinShare = (.*);/.exec(skin)![1]!;
    expect(skin).toContain('skinGloss = skinSeen / max( skinShare, vec3( 1e-4 ) );');
    const bleed = ENGLAND_1356.skin!.bleed;
    expect(shareLine).toContain(`vec3( ${bleed.map((v) => v.toFixed(3)).join(', ')} )`);
    const saturate = (x: number): number => Math.min(1, Math.max(0, x));
    const mix = (a: number, b: number, t: number): number => a + (b - a) * t;
    const shown = (seen: number, strength: number, c: number): [number, number] => {
      const lit = 1 - strength * (1 - seen);
      const share = shareLine
        .replace(/vec3\( [\d.]+, [\d.]+, [\d.]+ \)/, String(bleed[c]))
        .replace(/vec3\( 1\.0 \)/g, '1.0');
      const run = new Function(
        'saturate',
        'max',
        'mix',
        'skinLit',
        'directionalLightShadow',
        `const skinSeen = ${seenLine}; const skinShare = ${share}; return [skinShare, skinShare * ( skinSeen / max( skinShare, 1e-4 ) )];`,
      ) as (
        saturate: (x: number) => number,
        max: (a: number, b: number) => number,
        mix: (a: number, b: number, t: number) => number,
        lit: number,
        shadow: { shadowIntensity: number },
      ) => [number, number];
      return run(saturate, Math.max, mix, lit, { shadowIntensity: strength });
    };
    for (const strength of [ENGLAND_1356.rimShadow, ENGLAND_1356.shadow.strength, 1, 0.05]) {
      for (const seen of [0, 0.25, 0.5, 1]) {
        for (const c of [0, 1, 2]) {
          const [light, highlight] = shown(seen, strength, c);
          expect(light, `light, ${seen} seen through ${strength}`).toBeCloseTo(
            strength * seen + (1 - strength) * (bleed[c]! + (1 - bleed[c]!) * seen),
            6,
          );
          expect(highlight, `highlight, ${seen} seen through ${strength}`).toBeCloseTo(seen, 3);
        }
      }
    }
    // some of the rim light's red still comes through the head as light (half of it from round 83, a tenth
    // since round 123, under a larger key), less of its green and blue, and none of it as a highlight
    expect(shown(0, ENGLAND_1356.rimShadow, 0)[0]).toBeGreaterThan(0.05);
    expect(shown(0, ENGLAND_1356.rimShadow, 0)[0]).toBeLessThan(0.5);
    expect(shown(0, ENGLAND_1356.rimShadow, 2)[0]).toBeLessThan(0.6 * shown(0, ENGLAND_1356.rimShadow, 0)[0]);
    expect(shown(0, ENGLAND_1356.rimShadow, 0)[1]).toBe(0);
    // a light that throws no shadow (the fill, what chest and ground throw back) keeps its colour and its highlight
    for (const c of [0, 1, 2]) expect(shown(1, 0, c)).toEqual([1, 1]);
    // hair, beards and cloth are lit as they were, and so is Apoleia's skin (three.js' own loop)
    expect(compiled(of('real/bob01_cap.webp', true))).not.toContain('skinGloss');
    expect(compiled(of('real/plait01_rope.webp', false))).not.toContain('skinGloss');
    expect(compiled(of('real/skin_young_female.webp', false), APOLEIA)).toContain('#include <lights_fragment_begin>');
  });
  it("England's key light has a size, so that the shadows it throws have soft edges", () => {
    // a light without size throws shadows with hard edges, whatever throws them: the nose's shadow on the far
    // cheek was a dark wedge with a straight edge, a hood's a line across the forehead (until round 80; the
    // reference's shades all run out softly). A light with a size is seen from the head under an angle, and the
    // edge of a shadow is as broad as that angle times how far the thing that throws it stands off the skin.
    // The stage draws such a light as several lights spread over its disc, which share its energy
    const { shadow, lights } = ENGLAND_1356,
      from = lights.key.from;
    // a window or a lamp with a shade, not the sun (a quarter of a degree) and not the whole sky: at most a
    // window a metre and a half wide a metre from the head (round 123: 35 degrees; until then at most 20, under
    // which the shadow of a man's nose lay on his far cheek 9 L darker than on the reference's men)
    expect(shadow.spread).toBeGreaterThanOrEqual(6);
    expect(shadow.spread).toBeLessThanOrEqual(37);
    expect(shadow.lights).toBeGreaterThanOrEqual(6);
    // WebGL 2 promises 16 images to a material: the key's shadows, the rim's, the surface's image and its normals
    expect(shadow.lights + 1 + 2).toBeLessThanOrEqual(16);
    const places = keyPlaces(from, shadow.spread, shadow.lights);
    expect(places.length).toBe(shadow.lights);
    const unit = (v: readonly number[]) => {
      const l = Math.hypot(...v);
      return v.map((x) => x / l);
    };
    const angle = (a: readonly number[], b: readonly number[]) => {
      const [p, q] = [unit(a), unit(b)];
      return (Math.acos(Math.min(1, p[0]! * q[0]! + p[1]! * q[1]! + p[2]! * q[2]!)) * 180) / Math.PI;
    };
    const off = places.map((p) => angle(p, from));
    // every light on the disc, as far from the head as the key; the disc filled to its rim, not a ring or a clump
    for (const [k, p] of places.entries()) {
      expect(Math.hypot(...p)).toBeCloseTo(Math.hypot(...from), 5);
      expect(off[k]!, `light ${k}`).toBeLessThanOrEqual(shadow.spread * 1.05);
    }
    expect(Math.max(...off)).toBeGreaterThan(0.85 * shadow.spread);
    expect(Math.min(...off)).toBeLessThan(0.4 * shadow.spread);
    // no two at one place (two shadows on each other are one hard edge again)
    for (let i = 0; i < places.length; i++)
      for (let j = 0; j < i; j++)
        expect(angle(places[i]!, places[j]!), `lights ${j} and ${i}`).toBeGreaterThan(0.25 * shadow.spread);
    // together they shine from where the key stands: the light's place, and with it the far cheek's shade, is
    // the profile's, whatever the number of lights
    const mean = [0, 1, 2].map((k) => places.reduce((t, p) => t + p[k]!, 0));
    expect(angle(mean, from)).toBeLessThan(0.2);
    // a light without size, or drawn as one light, is the key itself; Apoleia's is such a light
    expect(keyPlaces(from, 0, 8)).toEqual([[...from]]);
    expect(keyPlaces(from, 10, 1)).toEqual([[...from]]);
    expect(APOLEIA.shadow).toEqual({ map: 512, strength: 0.7, radius: 1, spread: 0, lights: 1, reach: 0.9 });
    expect(keyPlaces(APOLEIA.lights.key.from, APOLEIA.shadow.spread, APOLEIA.shadow.lights)).toEqual([
      [-3.5, 4.5, 5.0],
    ]);
  });
});
