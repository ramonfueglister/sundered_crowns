// Browser-side CIELAB face and brow landmark reader matching tools/portrait/face_colour.mjs so the portrait
// gauntlet can run on live WebGL2 canvases without Playwright.
import type { PortraitPerson } from './wire';

export const FACE_MARKS: readonly (readonly [string, number, number])[] = [
  ['sellion', 0.835, 0.5168],
  ['subnasale', 0.8843, 0.5168],
  ['pronasale', 0.8732, 0.5168],
  ['menton', 0.963, 0.5168],
  ["upper lip's edge", 0.9031, 0.5168],
  ["lower lip's edge", 0.915, 0.5168],
  ["lips' top, inside", 0.8961, 0.5168],
  ["lips' top, outside", 0.8978, 0.5168],
  ["lips' foot, inside", 0.9214, 0.5168],
  ["lips' foot, outside", 0.9242, 0.5168],
  ["mouth's corner, left", 0.9062, 0.4977],
  ["mouth's corner, right", 0.9062, 0.536],
  ["eye's inner corner, left", 0.8396, 0.4961],
  ["eye's outer corner, left", 0.8381, 0.4738],
  ["eye's inner corner, right", 0.8396, 0.5376],
  ["eye's outer corner, right", 0.8381, 0.5598],
  ['upper lid, left', 0.8345, 0.4846],
  ['lower lid, left', 0.8437, 0.4835],
  ['upper lid, right', 0.8345, 0.5491],
  ['lower lid, right', 0.8437, 0.5502],
  ["nose's wing, left", 0.8765, 0.4985],
  ["nose's wing, right", 0.8765, 0.5352],
  ['cheekbone, left', 0.8447, 0.405],
  ['cheekbone, right', 0.8447, 0.6286],
];

const STEPS = Array.from({ length: 81 }, (_, k) => (k - 20) * 0.005);
const ACROSS = Array.from({ length: 13 }, (_, k) => k * 0.022);
type Pt = [number, number];
type Rgb = [number, number, number];

function lab(rgb: Rgb): Rgb {
  const m = [
    [0.4124, 0.3576, 0.1805],
    [0.2126, 0.7152, 0.0722],
    [0.0193, 0.1192, 0.9505],
  ];
  const white = [0.9505, 1, 1.089];
  const f = m.map((row, k) => {
    const t = (row[0]! * rgb[0] + row[1]! * rgb[1] + row[2]! * rgb[2]) / white[k]!;
    return t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116;
  });
  return [116 * f[1]! - 16, 500 * (f[0]! - f[1]!), 200 * (f[1]! - f[2]!)];
}

function readCanvas(canvas: HTMLCanvasElement): { faceRow: Record<string, number>; browRow: Record<string, number>; beard: boolean } {
  const raw = (canvas.dataset.at ?? '').split(',');
  const m: Record<string, Pt> = {};
  FACE_MARKS.forEach(([name], k) => {
    const [x, y] = (raw[k] ?? '0:0').split(':').map(Number);
    m[name] = [x ?? 0, y ?? 0];
  });
  const mid = (a: Pt, b: Pt, t = 0.5): Pt => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  const mean = (...pts: Pt[]): Pt => [pts.reduce((s, q) => s + q[0], 0) / pts.length, pts.reduce((s, q) => s + q[1], 0) / pts.length];
  const face = Math.hypot(m.sellion![0] - m.menton![0], m.sellion![1] - m.menton![1]);
  const side = (s: 'left' | 'right'): Record<string, Pt> => ({
    [`cheek, ${s}`]: mean(m[`eye's outer corner, ${s}`]!, m[`mouth's corner, ${s}`]!, m[`nose's wing, ${s}`]!),
    [`under the eye, ${s}`]: mid(m[`upper lid, ${s}`]!, m[`lower lid, ${s}`]!, 2.2),
    [`eye, ${s}`]: mid(m[`upper lid, ${s}`]!, m[`lower lid, ${s}`]!),
  });
  const places: Record<string, Pt> = {
    forehead: mid(m.subnasale!, m.sellion!, 1.45),
    "nose's back": mid(m.sellion!, m.pronasale!, 0.6),
    'above the lip': mid(m.subnasale!, m["lips' top, outside"]!, 0.6),
    'upper lip': mid(m["lips' top, inside"]!, m["upper lip's edge"]!, 0.55),
    'lower lip': mid(m["lower lip's edge"]!, m["lips' foot, inside"]!, 0.5),
    chin: mid(m["lips' foot, outside"]!, m.menton!, 0.55),
    ...side('left'),
    ...side('right'),
  };
  const px = canvas.getContext('2d', { willReadFrequently: true })!.getImageData(0, 0, canvas.width, canvas.height);
  const lin = (c: number) => {
    const v = c / 255;
    return v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92;
  };
  const colour = ([cx, cy]: Pt, r: number): Rgb => {
    const sum: Rgb = [0, 0, 0];
    let n = 0;
    for (let y = Math.floor(cy - r); y <= cy + r; y++) {
      for (let x = Math.floor(cx - r); x <= cx + r; x++) {
        if ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 > r * r || x < 0 || y < 0 || x >= px.width || y >= px.height) continue;
        const i = 4 * (y * px.width + x);
        const a = px.data[i + 3]! / 255;
        sum[0] += lin(px.data[i]!) * a;
        sum[1] += lin(px.data[i + 1]!) * a;
        sum[2] += lin(px.data[i + 2]!) * a;
        n++;
      }
    }
    const d = Math.max(1, n);
    return [sum[0] / d, sum[1] / d, sum[2] / d];
  };
  const lipsH = Math.hypot(
    m["lips' top, outside"]![0] - m["lips' foot, outside"]![0],
    m["lips' top, outside"]![1] - m["lips' foot, outside"]![1],
  );
  const up: Pt = [(m.sellion![0] - m.menton![0]) / face, (m.sellion![1] - m.menton![1]) / face];
  const c: Record<string, Rgb> = {};
  for (const [k, p] of Object.entries(places)) {
    const rad = k.includes('lip') && !k.startsWith('above') ? Math.max(1.5, 0.12 * lipsH) : 0.022 * face;
    c[k] = lab(colour(p, rad));
  }
  const [lit, shaded] = c['cheek, left']![0] >= c['cheek, right']![0] ? (['left', 'right'] as const) : (['right', 'left'] as const);
  const cheek = c[`cheek, ${lit}`]!;
  const shCheek = c[`cheek, ${shaded}`]!;
  const beside = [0.5, 0.65].map((t) => {
    const from = mid(m.sellion!, m.pronasale!, t);
    const ch = places[`cheek, ${shaded}`]!;
    const s = Math.sign((ch[0] - from[0]) * -up[1] + (ch[1] - from[1]) * up[0]) || 1;
    const ls = ACROSS.map((d) => lab(colour([from[0] - s * up[1] * d * face, from[1] + s * up[0] * d * face], Math.max(1, 0.011 * face)))[0]);
    const dark = ls.reduce((a, v, k) => (k >= 1 && k <= 6 && v < ls[a]! ? k : a), 1);
    return { dark: ls[dark]!, beyond: Math.max(...ls.slice(dark + 1)) };
  });
  const line = STEPS.map((d) => {
    const lid = m[`upper lid, ${lit}`]!;
    return lab(colour([lid[0] + up[0] * d * face, lid[1] + up[1] * d * face], Math.max(1, 0.008 * face)))[0] - c.forehead![0];
  });
  const within = STEPS.map((_, k) => k).filter((k) => STEPS[k]! >= 0.04 && STEPS[k]! <= 0.26);
  const dark = within.reduce((a, k) => (line[k]! < line[a]! ? k : a));
  let under = dark;
  let over = dark;
  for (let k = dark; k >= 0 && STEPS[k]! >= 0; k--) if (line[k]! > line[under]!) under = k;
  for (let k = dark; k < STEPS.length; k++) if (line[k]! > line[over]!) over = k;
  const half = (line[dark]! + Math.min(line[under]!, line[over]!)) / 2;
  let a = dark;
  let b = dark;
  while (a > 0 && line[a - 1]! < half) a--;
  while (b < STEPS.length - 1 && line[b + 1]! < half) b++;
  const rim = STEPS.map((_, k) => k).filter((k) => STEPS[k]! >= 0 && STEPS[k]! <= 0.035).reduce((acc, k) => (line[k]! < line[acc]! ? k : acc));
  return {
    beard: canvas.dataset.beard === '1',
    faceRow: {
      'lit cheek L': cheek[0], 'lit cheek a*': cheek[1], 'lit cheek b*': cheek[2],
      'lit cheek chroma': Math.hypot(cheek[1], cheek[2]), 'lit cheek hue': (Math.atan2(cheek[2], cheek[1]) * 180) / Math.PI,
      'shaded cheek L': shCheek[0], 'shaded cheek a*': shCheek[1], 'shaded cheek b*': shCheek[2],
      'forehead L': c.forehead![0], 'forehead a*': c.forehead![1], 'forehead b*': c.forehead![2],
      'cheek redder than forehead (a*)': cheek[1] - c.forehead![1],
      "nose's back L": c["nose's back"]![0], "nose's back a*": c["nose's back"]![1],
      'chin L': c.chin![0], 'chin a*': c.chin![1],
      'lower lip L': c['lower lip']![0], 'lower lip a*': c['lower lip']![1], 'lower lip b*': c['lower lip']![2],
      'lower lip darker than cheek (L)': cheek[0] - c['lower lip']![0],
      'lower lip redder than cheek (a*)': c['lower lip']![1] - cheek[1],
      'lower lip yellower than cheek (b*)': c['lower lip']![2] - cheek[2],
      'upper lip L': c['upper lip']![0], 'upper lip a*': c['upper lip']![1], 'upper lip b*': c['upper lip']![2],
      'above the lip L': c['above the lip']![0],
      'eye darker than cheek (L)': cheek[0] - c[`eye, ${lit}`]![0],
      'under the eye darker than cheek (L)': cheek[0] - c[`under the eye, ${lit}`]![0],
      'beside the nose darker than cheek (L)': cheek[0] - beside.reduce((s, v) => s + v.dark, 0) / beside.length,
      'cheek beyond the nose darker than cheek (L)': cheek[0] - beside.reduce((s, v) => s + v.beyond, 0) / beside.length,
    },
    browRow: {
      'face, pixels': face,
      'brow above the upper lid (faces)': STEPS[dark]!,
      'brow darker than forehead (L)': -line[dark]!,
      'brow darker than the skin above it (L)': line[over]! - line[dark]!,
      'brow broad at half its darkness (faces)': STEPS[b]! - STEPS[a]! + 0.005,
      'lightest between lid and brow, against the skin above the brow (L)': line[under]! - line[over]!,
      "lid's rim, against the skin above the brow (L)": line[rim]! - line[over]!,
    },
  };
}

export function formatGauntletReport(list: readonly PortraitPerson[], wall: HTMLElement): string {
  const entries = list.flatMap((p) => {
    const el = wall.querySelector(`canvas#p${p.pid}`);
    return el instanceof HTMLCanvasElement ? [{ p, ...readCanvas(el) }] : [];
  });
  const format = (brow: boolean) => {
    const rows = entries.map((e) => ({ p: e.p, beard: e.beard, r: brow ? e.browRow : e.faceRow }));
    const keys = Object.keys(rows[0]?.r ?? {});
    const lines: string[] = [];
    const show = (name: string, sub: typeof rows) => {
      if (!sub.length) return;
      lines.push(`\n${name} (${sub.length})`);
      for (const k of keys) {
        const val = (sub.reduce((s, x) => s + (x.r[k] ?? 0), 0) / sub.length).toFixed(k.includes('(faces)') ? 3 : 1).padStart(7);
        lines.push(`  ${k.padEnd(brow ? 68 : 38)}${val}`);
      }
    };
    show('grown women (20 and older)', rows.filter((x) => x.p.female && x.p.age >= 20));
    show('grown men (20 and older; a beard lies over lips and chin)', rows.filter((x) => !x.p.female && x.p.age >= 20));
    show('shaven men (20 and older; no beard, or stubble alone)', rows.filter((x) => !x.p.female && x.p.age >= 20 && !x.beard));
    show('girls of 8 to 17', rows.filter((x) => x.p.female && x.p.age >= 8 && x.p.age < 20));
    show('boys of 8 to 17', rows.filter((x) => !x.p.female && x.p.age >= 8 && x.p.age < 20));
    return lines.join('\n');
  };
  return `${format(false)}\n\n=== BROW ===\n${format(true)}\n`;
}
