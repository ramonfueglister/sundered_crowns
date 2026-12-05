// The portraits of England 1356: face, eyes, lids, lips and framing (split from tests/portrait.test.ts).
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { PORTRAIT_TEST_WASM } from '../tools/portrait/build_portrait';
import { loadPortraitBuilder } from '../tools/portrait/load';
import { ShaderLib } from 'three';
import { surfaceKind, surfaceMaterials } from '../src/portrait/materials';
import { APOLEIA } from '../src/portrait/profile';
import { ENGLAND_1356 } from '../src/portrait/profile_1356';
import type { Portrait, PortraitPerson } from '../src/portrait/wire';
import { framing, standing } from '../src/portrait/stage';

const here = (name: string) => resolve(__dirname, 'portrait', name);
const people: PortraitPerson[] = JSON.parse(readFileSync(here('people.json'), 'utf8'));

/** The solution of a small set of linear equations, each row its coefficients and then its right-hand side. */
function solve(m: number[][]): number[] {
  const n = m.length;
  for (let c = 0; c < n; c++) {
    let best = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(m[r]![c]!) > Math.abs(m[best]![c]!)) best = r;
    [m[c], m[best]] = [m[best]!, m[c]!];
    for (let r = 0; r < n; r++) {
      if (r === c) continue;
      const f = m[r]![c]! / m[c]![c]!;
      for (let k = c; k <= n; k++) m[r]![k]! -= f * m[c]![k]!;
    }
  }
  return m.map((row, r) => row[n]! / row[r]!);
}

describe('portrait face, eyes and framing', { timeout: 20_000 }, () => {
  it('the iris of a person of England is as large as a real one', () => {
    // MakeHuman's eyeball is 30 mm across (a real one 24) and England's resting face scales the eyes up: with the
    // iris as the ball's image has it, it was 14 to 16 mm across and took 0.59 of the opening between the lids, a
    // doll's eyes (until round 68). A real iris is 11.71 mm (SD 0.42) across (Rüfer, Schröder & Erb 2005, Cornea
    // 24: 259-261) in an opening of 25.6 mm (Rana et al. 2023, Int Ophthalmol 43: 2695-2701): 0.46 of it.
    // Measured on the built head: the image of the ball is laid round the gaze by the angle to it, the edge of the
    // iris lies at 0.0765 of a cell (public/portrait/real/eyeball.webp)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const irises = (p: PortraitPerson): number[] => {
      const ball = b.build(p).surfaces.find((s) => surfaceKind(s) === 'eyeball')!;
      const n = ball.pos.length / 3;
      const all = Array.from({ length: n }, (_, i) => i);
      const mid = all.reduce((a, i) => a + ball.pos[3 * i]!, 0) / n;
      return [all.filter((i) => ball.pos[3 * i]! < mid), all.filter((i) => ball.pos[3 * i]! >= mid)].map((eye) => {
        const c = [0, 1, 2].map((k) => eye.reduce((a, i) => a + ball.pos[3 * i + k]!, 0) / eye.length);
        const dir = (i: number) => {
          const q = [0, 1, 2].map((k) => ball.pos[3 * i + k]! - c[k]!);
          const l = Math.hypot(...q);
          return { q: q.map((x) => x / l), l };
        };
        const radius = eye.reduce((a, i) => a + dir(i).l, 0) / eye.length;
        const cell = [0, 1].map(
          (k) => Math.floor(eye.map((i) => ball.uv[2 * i + k]! * 4).sort((x, y) => x - y)[eye.length >> 1]!) + 0.5,
        );
        const rr = (i: number) => Math.hypot(ball.uv[2 * i]! * 4 - cell[0]!, ball.uv[2 * i + 1]! * 4 - cell[1]!);
        const pole = dir(eye.reduce((a, i) => (rr(i) < rr(a) ? i : a))).q;
        // radians of the ball per cell of the image, from the vertices between the iris and the ball's back
        const per = eye
          .filter((i) => rr(i) > 0.1 && rr(i) < 0.4)
          .map(
            (i) =>
              Math.acos(
                Math.min(
                  1,
                  dir(i).q.reduce((a, x, k) => a + x * pole[k]!, 0),
                ),
              ) / rr(i),
          )
          .sort((x, y) => x - y);
        return 2 * radius * Math.sin(0.0765 * per[per.length >> 1]!) * 100;
      });
    };
    // Since round 107 that is a child's, whose head is as it is measured. The grown are drawn as the reference
    // draws its people, with larger eyes (portrait/src/dress.rs `Style`): the opening between the lids is 35 to
    // 36 mm long where it was 30 to 32, and the iris grows with it to 14.5 mm, 0.41 of a woman's opening (0.40
    // before; a real one's 0.46, dress.rs `iris_mm`). Between eleven and its adult form (15 and 17) a head grows into the drawing.
    for (const p of sample) {
      for (const mm of irises(p)) {
        if (p.age <= 11) {
          // one standard deviation round the mean of real ones (a child's iris is nearly grown)
          expect(mm, `person ${p.pid}`).toBeGreaterThan(11.71 - 0.42);
          expect(mm, `person ${p.pid}`).toBeLessThan(11.71 + 0.42);
        } else if (p.age >= 17) {
          expect(mm, `person ${p.pid}`).toBeGreaterThan(14.5 - 0.42);
          expect(mm, `person ${p.pid}`).toBeLessThan(14.5 + 0.42);
        } else {
          expect(mm, `person ${p.pid}`).toBeGreaterThan(11.71 + 0.42);
          expect(mm, `person ${p.pid}`).toBeLessThan(14.5 - 0.42);
        }
      }
      // Apoleia's, on the same head: 14 to 17 mm
      for (const mm of irises({ ...p, origin: 'Italia' }))
        expect(mm, `person ${p.pid} as a Roman`).toBeGreaterThan(13.5);
    }
  });
  it('the eyes of a person of England look at whoever looks at the picture', () => {
    // The stage turns the person away from the camera (profile.ts `turn`); the dress table turns the eyes back
    // (portrait/src/dress.rs `gaze`, `converge`). From round 50 to round 74 the table's angle had the turn's own
    // sign: the eyes were turned further away, 19 degrees past the viewer (people who look at nobody). Measured on
    // the built head as the stage frames it: the middle of the iris (the mean of the directions of the ball's
    // points that lie in the iris of its image, 0.0765 of a cell round the cell's middle) against the line from
    // the ball's middle to the camera.
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    // (each person is built once: until round 145 the heads below were read off a second build of everybody, and on
    // GitHub's machine the test ran into its 20 seconds twice in a day)
    const offs = (p: PortraitPerson, profile = ENGLAND_1356, built = b.build(p)): [number, number][] => {
      const ball = built.surfaces.find((s) => surfaceKind(s) === 'eyeball')!;
      const f = framing(built, profile),
        stands = standing(built, profile);
      // a point or a direction of the portrait as the stage stands it: turned about the upright axis through the
      // head by the profile's turn and the person's own, tilted about the neck's foot (round 127)
      const turned = (q: number[], point: boolean): number[] => stands.place(q, point);
      const n = ball.pos.length / 3,
        all = Array.from({ length: n }, (_, i) => i);
      const mid = all.reduce((a, i) => a + ball.pos[3 * i]!, 0) / n;
      return [all.filter((i) => ball.pos[3 * i]! < mid), all.filter((i) => ball.pos[3 * i]! >= mid)].map((eye) => {
        const c = [0, 1, 2].map((k) => eye.reduce((a, i) => a + ball.pos[3 * i + k]!, 0) / eye.length);
        const cell = [0, 1].map(
          (k) => Math.floor(eye.map((i) => ball.uv[2 * i + k]! * 4).sort((x, y) => x - y)[eye.length >> 1]!) + 0.5,
        );
        // the ball's image is laid round the line of sight by the angle to it: for a point at the angle t from that
        // line and the unit direction d, d . sight = cos t, and t is its distance from the cell's middle times a
        // factor. Near the line cos t = 1 - t t / 2: least squares for the line of sight and that factor's square
        const near = eye
          .map((i) => ({ i, rr: Math.hypot(ball.uv[2 * i]! * 4 - cell[0]!, ball.uv[2 * i + 1]! * 4 - cell[1]!) }))
          .filter((v) => v.rr < 0.1);
        expect(near.length, `person ${p.pid}: points of the ball in and round its iris`).toBeGreaterThan(8);
        const rows = near.map(({ i, rr }) => {
          const q = [0, 1, 2].map((k) => ball.pos[3 * i + k]! - c[k]!),
            l = Math.hypot(...q);
          return [...q.map((x) => x / l), (rr * rr) / 2];
        });
        const sight = turned(
          solve(
            rows.reduce(
              (m, r) => m.map((row, a) => row.map((x, k) => x + r[a]! * (k < 4 ? r[k]! : 1))),
              Array.from({ length: 4 }, () => [0, 0, 0, 0, 0]),
            ),
          ).slice(0, 3),
          false,
        );
        const to = turned(c, true).map((x, k) => f.camera[k]! - x);
        // how far the eye looks beside the camera and above it, in degrees
        const [yaw, pitch] = [
          (q: number[]) => Math.atan2(q[0]!, q[2]!),
          (q: number[]) => Math.atan2(q[1]!, Math.hypot(q[0]!, q[2]!)),
        ];
        return [((yaw(sight) - yaw(to)) * 180) / Math.PI, ((pitch(sight) - pitch(to)) * 180) / Math.PI] as [
          number,
          number,
        ];
      });
    };
    const heads: number[][] = [];
    for (const p of sample) {
      const built = b.build(p);
      heads.push([...built.head]);
      for (const [beside, above] of offs(p, ENGLAND_1356, built)) {
        expect(Math.abs(beside), `person ${p.pid}: beside the camera`).toBeLessThan(1.5);
        expect(Math.abs(above), `person ${p.pid}: above the camera`).toBeLessThan(1.5);
      }
    }
    // (round 127) and the heads are carried each its own way: turned further than the stage turns them and tilted,
    // by no more than the dress table says, and not all alike
    for (const [yaw, tilt] of heads) {
      expect(Math.abs(yaw)).toBeLessThanOrEqual(0.1001);
      expect(Math.abs(tilt)).toBeLessThanOrEqual(0.0701);
    }
    for (const k of [0, 1])
      expect(Math.max(...heads.map((h) => h[k]!)) - Math.min(...heads.map((h) => h[k]!))).toBeGreaterThan(
        k ? 0.07 : 0.1,
      );
    // on a stage that turns the person the other way the same eyes look past the camera by twice the turn
    const other = offs(sample[6]!, { ...ENGLAND_1356, turn: -ENGLAND_1356.turn });
    for (const [beside] of other) expect(Math.abs(beside)).toBeGreaterThan(20);
    // and a Roman looks straight ahead of the head, past the viewer by the turn of Apoleia's stage
    for (const [beside] of offs({ ...sample[6]!, origin: 'Italia' }, APOLEIA))
      expect(Math.abs(Math.abs(beside) - (Math.abs(APOLEIA.turn) * 180) / Math.PI)).toBeLessThan(3);
  });
  it('a picture of England is a bust that ends on cloth', () => {
    // Until round 124 the figure ended in ragged sleeves at the upper arm and the picture stood so close that its
    // foot lay over them (`close` 1.12: the head on 0.59 of the height). The body's data reaches to under the
    // waist now (portrait/tests/bust.rs) and the picture shows the bust: the head from the chin to over the crown
    // on 0.45 of the height (more for a small child, whose short body would end inside the picture), the picture's
    // foot on the gown, with the gown hanging on below it.
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    for (const p of sample) {
      const built = b.build(p),
        f = framing(built, ENGLAND_1356);
      const head = Math.max(0.8, built.top - built.chin) / f.height;
      expect(head, `person ${p.pid}: the head's share of the height`).toBeGreaterThan(0.44);
      expect(head, `person ${p.pid}: the head's share of the height`).toBeLessThan(p.age < 12 ? 0.75 : 0.46);
      // (the picture's middle lies 0.36 of its height under the top: its foot 0.86 under it)
      const foot = built.top - 0.86 * f.height,
        gown = built.surfaces.find((s) => s.tex.includes('/cloth_cote.'))!;
      let lowest = Infinity;
      for (let i = 0; i < gown.pos.length; i += 3)
        if (Math.abs(gown.pos[i]! - built.cx) < 1) lowest = Math.min(lowest, gown.pos[i + 1]!);
      expect(lowest, `person ${p.pid}: the gown ends under the picture's foot`).toBeLessThan(foot - 0.3);
    }
    // the box in which the key's shadows are thrown is as large on the figure as it was at `close` 1.12 (0.9 of
    // the picture's height either way), so that the shadows on the face are drawn with the same pixels: what the
    // gauntlet reads on the face is read under the same shadows
    expect(Math.abs(ENGLAND_1356.shadow.reach / ENGLAND_1356.close / (0.9 / 1.12) - 1)).toBeLessThan(0.02);
    expect(APOLEIA.shadow.reach / APOLEIA.close).toBe(0.9);
  });
  it("the lid's edge of a person of England is dark where the lashes grow", () => {
    // MakeHuman's lashes are long single hairs that point at the viewer where they grow: the eye lay in the face
    // without an outline (until round 65). The skin within reach of the eyeball against the lid further out:
    // 0.36 to 0.59 with the lash line, 0.73 to 0.83 without (the shade of the fold alone). Since round 118 the
    // line is the upper lid's (the lower lid's rim keeps a share of it, `lid_under`): on England's people the
    // upper lid alone is read, 0.29 to 0.59; all round the eye they have 0.52 to 0.75
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const edgeToLid = (p: Portrait, upper: boolean): number => {
      const eye = p.surfaces.find((s) => surfaceKind(s) === 'eyeball')!,
        skin = p.surfaces.find((s) => surfaceKind(s) === 'skin')!;
      const sums = { edge: 0, edges: 0, lid: 0, lids: 0 };
      for (const side of [1, -1]) {
        const own: number[] = [];
        for (let i = 0; i < eye.pos.length; i += 3) if ((eye.pos[i]! - p.cx) * side > 0) own.push(i);
        const c = [0, 1, 2].map((k) => own.reduce((a, i) => a + eye.pos[i + k]!, 0) / own.length);
        const r =
          own.reduce(
            (a, i) => a + Math.hypot(eye.pos[i]! - c[0]!, eye.pos[i + 1]! - c[1]!, eye.pos[i + 2]! - c[2]!),
            0,
          ) / own.length;
        for (let i = 0; i < skin.pos.length; i += 3) {
          if (skin.pos[i + 2]! < c[2]! + 0.3 * r) continue;
          const d = Math.hypot(skin.pos[i]! - c[0]!, skin.pos[i + 1]! - c[1]!, skin.pos[i + 2]! - c[2]!) / r;
          const light = 0.2126 * skin.col[i]! + 0.7152 * skin.col[i + 1]! + 0.0722 * skin.col[i + 2]!;
          if (upper && skin.pos[i + 1]! < c[1]!) continue;
          if (d < 1.15) {
            sums.edge += light;
            sums.edges++;
          } else if (d > 1.45 && d < 1.9) {
            sums.lid += light;
            sums.lids++;
          }
        }
      }
      expect(sums.edges).toBeGreaterThan(upper ? 150 : 300);
      expect(sums.lids).toBeGreaterThan(upper ? 150 : 300);
      return sums.edge / sums.edges / (sums.lid / sums.lids);
    };
    for (const p of sample) expect(edgeToLid(b.build(p), true), `person ${p.pid}`).toBeLessThan(0.65);
    // and everyone else's lids are Apoleia's
    for (const p of people) expect(edgeToLid(b.build(p), false), `person ${p.pid}`).toBeGreaterThan(0.7);
  });
  it("the lower lid's rim of a person of England is not drawn round with a dark line", () => {
    // (round 118) the stare. The shade of the eye's socket (skin_ao.txt) is darkest where a lid lies against the
    // ball, and it and the lash line lay on the lower lid's rim as on the upper's: a dark line all round the eye,
    // as drawn with a pen. Lashes are thick on the upper lid, and the lower lid's rim faces the light: England
    // keeps a share of both there (portrait/src/dress.rs `lid_under`). The skin within reach of the eyeball,
    // below the eye's middle against above it: 1.02 to 1.67 with the tables as they are (1.25 over all), 1.35 to
    // 2.40 since (1.76)
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const underToOver = (p: Portrait): number => {
      const eye = p.surfaces.find((s) => surfaceKind(s) === 'eyeball')!,
        skin = p.surfaces.find((s) => surfaceKind(s) === 'skin')!;
      const sums = { under: 0, unders: 0, over: 0, overs: 0 };
      for (const side of [1, -1]) {
        const own: number[] = [];
        for (let i = 0; i < eye.pos.length; i += 3) if ((eye.pos[i]! - p.cx) * side > 0) own.push(i);
        const c = [0, 1, 2].map((k) => own.reduce((a, i) => a + eye.pos[i + k]!, 0) / own.length);
        const r =
          own.reduce(
            (a, i) => a + Math.hypot(eye.pos[i]! - c[0]!, eye.pos[i + 1]! - c[1]!, eye.pos[i + 2]! - c[2]!),
            0,
          ) / own.length;
        for (let i = 0; i < skin.pos.length; i += 3) {
          if (skin.pos[i + 2]! < c[2]! + 0.3 * r) continue;
          if (Math.hypot(skin.pos[i]! - c[0]!, skin.pos[i + 1]! - c[1]!, skin.pos[i + 2]! - c[2]!) / r >= 1.15)
            continue;
          const light = 0.2126 * skin.col[i]! + 0.7152 * skin.col[i + 1]! + 0.0722 * skin.col[i + 2]!;
          if (skin.pos[i + 1]! < c[1]!) {
            sums.under += light;
            sums.unders++;
          } else {
            sums.over += light;
            sums.overs++;
          }
        }
      }
      expect(sums.unders).toBeGreaterThan(100);
      expect(sums.overs).toBeGreaterThan(100);
      return sums.under / sums.unders / (sums.over / sums.overs);
    };
    const all = sample.map((p) => underToOver(b.build(p)));
    // every one of them, and all of them together
    for (const [k, v] of all.entries()) expect(v, `person ${sample[k]!.pid}`).toBeGreaterThan(1.3);
    expect(all.reduce((a, x) => a + x, 0) / all.length).toBeGreaterThan(1.6);
  });
  it('the lips of a person of England close over the mouth, in a colour that goes with the skin', () => {
    // MakeHuman's closed mouth is a slit of a millimetre between the edges where the lips turn inward: one looked
    // through it into the black inside of the mouth (until round 66). A strip from edge to edge closes it: the last
    // triangles of the skin, two sides of 11 and 8 vertices each, which Apoleia's skin does not have
    const b = loadPortraitBuilder(PORTRAIT_TEST_WASM);
    const sample: PortraitPerson[] = JSON.parse(readFileSync(here('sample_england.json'), 'utf8'));
    const STRIP = 2 * (11 + 8 - 2) * 3;
    const tones: [number, number][] = [];
    for (const p of sample) {
      const skin = b.build(p).surfaces.find((s) => surfaceKind(s) === 'skin')!;
      const bare = b.build({ ...p, origin: 'Italia' }).surfaces.find((s) => surfaceKind(s) === 'skin')!;
      expect(skin.pos.length / 3 - bare.pos.length / 3, `person ${p.pid}`).toBe(STRIP);
      const first = skin.pos.length - 3 * STRIP;
      const at = (i: number) => `${skin.pos[i]},${skin.pos[i + 1]},${skin.pos[i + 2]}`;
      // welded to the lips: every corner of the strip is a corner of the skin itself
      const own = new Set<string>();
      for (let i = 0; i < first; i += 3) own.add(at(i));
      const box = [
        [Infinity, -Infinity],
        [Infinity, -Infinity],
      ];
      const mean = (from: number, to: number) =>
        [0, 1, 2].map((k) => {
          let a = 0;
          for (let i = from; i < to; i += 3) a += skin.col[i + k]!;
          return a / ((to - from) / 3);
        });
      for (let i = first; i < skin.pos.length; i += 3) {
        expect(own.has(at(i)), `person ${p.pid}: corner ${i / 3} of the strip lies on the lips`).toBe(true);
        for (const k of [0, 1])
          box[k] = [Math.min(box[k]![0]!, skin.pos[i + k]!), Math.max(box[k]![1]!, skin.pos[i + k]!)];
      }
      // from one corner of the mouth to the other (3.4 to 5.3 cm, a small child's to a man's), and flat
      const [wide, high] = box.map((r) => r[1]! - r[0]!) as [number, number];
      expect(wide, `person ${p.pid}`).toBeGreaterThan(0.25);
      expect(wide, `person ${p.pid}`).toBeLessThan(0.6);
      expect(high, `person ${p.pid}`).toBeLessThan(0.15 * wide);
      const [lip, all] = [mean(first, skin.pos.length), mean(0, first)] as [number[], number[]];
      // a flesh colour as the skin's own, not a painted red (green to red 0.81 to 0.99 of the skin's as a whole;
      // until round 71 0.87 to 1.03, until round 81 0.72 to 1.03: the lips' blood alone would be 0.55 to 0.8);
      // and no darker than the skin (0.95 to 1.28 of its red, the grown 0.95 to 1.19): the strip stands in the
      // lips' shade, where the stage has no light that comes through flesh, and is as dark as the line of a
      // mouth only so. Until round 77 1.12 to 1.41: the upper lip was painted half as light again and the strip
      // with it; since round 78 a light of the stage lights both from below (`Lips::upper` 1.15). Since round 82
      // the lips themselves are lighter and the strip's factor smaller by as much (`Lips::seam` 1.3, before
      // 1.6): the line between the lips reads 50 L under the lit cheek (before 54, the reference's 41 to 47).
      // Since round 103 the lips' red is in their paint (the picture's curve keeps a colour's hue and no longer
      // reddens what is dark, `Lips::blood`): the strip has the lips' red with it, green to red 0.46 to 0.82 of
      // the skin's, and is about as light as it was (1.08 to 1.34 of the skin's red; `Lips::seam` 1.43 and 1.0)
      expect(lip[1]! / lip[0]! / (all[1]! / all[0]!), `person ${p.pid}`).toBeGreaterThan(0.4);
      expect(lip[1]! / lip[0]! / (all[1]! / all[0]!), `person ${p.pid}`).toBeLessThan(1.1);
      expect(lip[0]! / all[0]!, `person ${p.pid}`).toBeGreaterThan(0.9);
      expect(lip[0]! / all[0]!, `person ${p.pid}`).toBeLessThan(1.45);
      tones.push([all[0]!, lip[0]!]);
    }
    // the lips go with the skin: fairer skin, fairer lips, not one red for everyone (0.75 over the sample)
    const m = [0, 1].map((k) => tones.reduce((a, t) => a + t[k]!, 0) / tones.length);
    const cov = (j: number, k: number) => tones.reduce((a, t) => a + (t[j]! - m[j]!) * (t[k]! - m[k]!), 0);
    expect(cov(0, 1) / Math.sqrt(cov(0, 0) * cov(1, 1))).toBeGreaterThan(0.6);
  });
  it("the eye of England's profile tells its white from its iris, and every material finds its place in three.js", () => {
    // the profile's materials are written into three.js' own shaders (materials.ts `swap`): a piece that a new
    // three.js no longer has must be noticed here, not as a grey face in the game
    const compiled = (tex: string, double: boolean): string => {
      const s = {
        rough: 0.5,
        metal: 0,
        double,
        tex,
        nmap: '',
        pos: new Float32Array(9),
        col: new Float32Array(9).fill(0.5),
        uv: new Float32Array(6),
        nrm: new Float32Array(9),
      };
      return surfaceMaterials(s, null, null, ENGLAND_1356)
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
    };
    const eye = compiled('real/eyeball.webp', false);
    expect(surfaceKind({ tex: 'real/eyeball.webp', double: false } as never)).toBe('eyeball');
    expect(eye).toContain('eyeWhite = smoothstep(');
    expect(eye).toContain(
      `mix( ${ENGLAND_1356.eye!.iris.toFixed(3)} * ( 1.0 - ${ENGLAND_1356.eye!.ring.toFixed(3)} * eyeRing ) * mix( 1.0, ${ENGLAND_1356.eye!.pupil.dark.toFixed(3)}, eyePupil ), ${ENGLAND_1356.eye!.white.toFixed(3)}, eyeWhite )`,
    );
    // (round 118) the stare. The image's pupil is 0.29 of the iris with a hard edge, a pinpoint as of an eye in
    // glaring light: the stage draws its own, larger and soft-edged, as an eye has it indoors. The white of the
    // eye was grey beside warm skin (a 6.6, b 9.2 in CIELAB where the skin under the eye has 14.0 and 20.9) and
    // stood out of the face by its colour: it is drawn warmer, and as light as it was. The key's glint: rough enough
    // that the stage's eight key lights (`shadow.lights`) are one glint and not a cluster of dots
    expect(eye).toContain('eyePupil = 1.0 - smoothstep(');
    expect(ENGLAND_1356.eye!.pupil.size).toBeGreaterThan(0.35);
    expect(ENGLAND_1356.eye!.pupil.size).toBeLessThan(0.5);
    expect(ENGLAND_1356.eye!.pupil.soft).toBeGreaterThan(0.05);
    const [br, bg, bb] = ENGLAND_1356.eye!.blush;
    expect(br).toBeGreaterThan(bg);
    expect(bg).toBeGreaterThan(bb);
    expect(Math.abs(0.2126 * br + 0.7152 * bg + 0.0722 * bb - 1)).toBeLessThan(0.03);
    expect(ENGLAND_1356.eye!.rough).toBeGreaterThan(0.2);
    expect(ENGLAND_1356.eye!.rough).toBeLessThan(0.3);
    // round 119: light reaches less far round the white of the eye than round the iris, so that the white goes into the
    // shade with the skin beside it (on the face's shaded half it was lighter than the cheek under it; the reference's is darker)
    expect(eye).toContain(
      `eyeWrap = mix( ${ENGLAND_1356.eye!.wrap.toFixed(3)}, ${ENGLAND_1356.eye!.wrapWhite.toFixed(3)}, eyeWhite );`,
    );
    expect(eye).toContain('vec3 wrapBy = vec3( eyeWrap );');
    expect(ENGLAND_1356.eye!.wrapWhite).toBeGreaterThan(0.03);
    expect(ENGLAND_1356.eye!.wrapWhite).toBeLessThan(0.2);
    expect(ENGLAND_1356.eye!.wrap).toBeGreaterThan(0.4);
    // the white of the eye lighter than the image gives it. The iris too, since round 103, and its darks lifted:
    // from round 65 to 102 it was drawn darker (0.7), by one brown-eyed face of the reference, and a blue or a
    // green iris was as black as a brown one, a hole in the face. It is darkest in a ring at its rim
    expect(ENGLAND_1356.eye!.white).toBeGreaterThan(1);
    expect(ENGLAND_1356.eye!.iris).toBeGreaterThan(1);
    expect(ENGLAND_1356.eye!.lift).toBeLessThan(0.7);
    expect(ENGLAND_1356.eye!.ring).toBeGreaterThan(0.3);
    expect(ENGLAND_1356.eye!.ring).toBeLessThan(0.8);
    expect(eye).toContain('eyeRing = smoothstep(');
    // the cornea: over the iris the normal leans outward (until round 72 the eye was a plain ball and the key
    // light's glint lay on the white beside the iris)
    expect(ENGLAND_1356.eye!.cornea).toBeGreaterThan(0);
    expect(eye).toContain('eyeLean');
    expect(compiled('real/skin_young_female.webp', false)).toContain('skinTint');
    expect(compiled('real/roman01.webp', true)).toContain('hairStrand');
    expect(compiled('real/bob01_cap.webp', true)).toContain('wrapBy');
    // Apoleia's eye is left as it is
    expect(APOLEIA.eye).toBeNull();
  });
});
