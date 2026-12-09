// (V2 CK3 Reference Pass) Bespoke painted Crusader Kings 3-style medieval architectural & sky portrait backdrops!
// Renders recognizable shallow-DoF painted architecture (lattice & tapestry, castle battlements, throne colonnade,
// emerald stained-glass gallery, Maghrebi terracotta arch, royal charter solar) + Rembrandt behind-head separation halo.
export type V2BackdropTheme =
  | 'palace_lattice'
  | 'battlement_sky'
  | 'throne_crimson'
  | 'royal_stained'
  | 'sandstone_alcove'
  | 'illuminated_hall';

export type V2BackdropBank = Partial<Record<V2BackdropTheme, HTMLImageElement>>;

interface ThemePalette {
  topHex: string;
  midHex: string;
  botHex: string;
  haloRgba: string;
  imgTintRgba: string;
  imgAlpha: number;
  blurPx: number;
  panX: number;
  panY: number;
}

const ALL_THEMES: readonly V2BackdropTheme[] = [
  'palace_lattice',
  'battlement_sky',
  'throne_crimson',
  'royal_stained',
  'sandstone_alcove',
  'illuminated_hall',
];

const THEMES: Record<V2BackdropTheme, ThemePalette> = {
  // 1) Lady Eleanor: Warm sunlit wooden lattice window & crimson-gold brocade tapestry (CK3 Row 1!)
  palace_lattice: {
    topHex: '#2f2115',
    midHex: '#5c4128',
    botHex: '#1c120b',
    haloRgba: 'rgba(226, 174, 108, 0.24)',
    imgTintRgba: 'rgba(64, 40, 18, 0.14)',
    imgAlpha: 0.9,
    blurPx: 2.2,
    panX: 0,
    panY: -8,
  },
  // 2) Duke Godfrey: Overcast slate-blue castle battlements, northern sky & pavilion rope (CK3 Row 2!)
  battlement_sky: {
    topHex: '#435869',
    midHex: '#5a7082',
    botHex: '#202830',
    haloRgba: 'rgba(186, 210, 232, 0.22)',
    imgTintRgba: 'rgba(42, 62, 82, 0.16)',
    imgAlpha: 0.9,
    blurPx: 2.0,
    panX: 0,
    panY: 4,
  },
  // 3) Chancellor Hugh: Candlelit Romanesque throne colonnade, crimson banners & torch glow (CK3 Row 3!)
  throne_crimson: {
    topHex: '#2a1713',
    midHex: '#563222',
    botHex: '#180d0b',
    haloRgba: 'rgba(220, 156, 94, 0.26)',
    imgTintRgba: 'rgba(92, 38, 24, 0.16)',
    imgAlpha: 0.92,
    blurPx: 1.6,
    panX: 6,
    panY: -10,
  },
  // 4) Dowager Matilda: Gothic limestone gallery with emerald-and-gold diamond stained glass (CK3 Row 4!)
  royal_stained: {
    topHex: '#2d352d',
    midHex: '#525b4a',
    botHex: '#1a1e18',
    haloRgba: 'rgba(212, 216, 182, 0.20)',
    imgTintRgba: 'rgba(48, 56, 42, 0.20)',
    imgAlpha: 0.86,
    blurPx: 2.3,
    panX: 0,
    panY: -14,
  },
  // 5) Sovereign Musa: Sunlit Maghrebi/Mamluk terracotta horseshoe arch & zellij tilework (CK3 Row 5!)
  sandstone_alcove: {
    topHex: '#583824',
    midHex: '#7d5236',
    botHex: '#2b1a10',
    haloRgba: 'rgba(236, 182, 126, 0.22)',
    imgTintRgba: 'rgba(104, 58, 28, 0.18)',
    imgAlpha: 0.88,
    blurPx: 2.3,
    panX: 0,
    panY: -12,
  },
  // 6) Young Lord Henry: Bright parchment-toned medieval royal map & charter solar chamber (CK3 Row 6!)
  illuminated_hall: {
    topHex: '#464137',
    midHex: '#726958',
    botHex: '#24201b',
    haloRgba: 'rgba(232, 218, 188, 0.22)',
    imgTintRgba: 'rgba(72, 64, 50, 0.16)',
    imgAlpha: 0.88,
    blurPx: 2.1,
    panX: 0,
    panY: -8,
  },
};

function loadOneImg(url: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

/** Loads all 6 painted CK3 medieval backdrop WebP plates in parallel. */
export async function loadMedievalBackdropBank(baseDir = '/portrait_v2/bg'): Promise<V2BackdropBank> {
  const bust = typeof window !== 'undefined' ? window.location.search : '';
  const entries = await Promise.all(
    ALL_THEMES.map(async (t) => [t, await loadOneImg(`${baseDir}/${t}.webp${bust}`)] as const),
  );
  const bank: V2BackdropBank = {};
  for (const [t, im] of entries) {
    if (im) bank[t] = im;
  }
  return bank;
}

export function drawMedievalBackdrop(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  theme: V2BackdropTheme = 'palace_lattice',
  baseImg: HTMLImageElement | null = null,
): void {
  const pal = THEMES[theme];

  // 1) Base tonal foundation
  const bg = ctx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0.0, pal.topHex);
  bg.addColorStop(0.48, pal.midHex);
  bg.addColorStop(1.0, pal.botHex);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  // 2) Crisp 85mm optical depth-of-field painted CK3 architectural plate (recognizable medieval architecture & motifs!)
  if (baseImg && pal.imgAlpha > 0) {
    ctx.save();
    ctx.globalAlpha = pal.imgAlpha;
    ctx.filter = `blur(${pal.blurPx}px) contrast(1.05) saturate(1.04)`;
    const scale = Math.max(w / baseImg.width, h / baseImg.height) * 1.08;
    const bw = baseImg.width * scale;
    const bh = baseImg.height * scale;
    ctx.drawImage(baseImg, (w - bw) * 0.5 + pal.panX, (h - bh) * 0.44 + pal.panY, bw, bh);
    ctx.restore();

    ctx.fillStyle = pal.imgTintRgba;
    ctx.fillRect(0, 0, w, h);
  }

  // 3) Subtle Rembrandt behind-head separation halo so dark hair & fur collars read cleanly against shadowed stone
  const halo = ctx.createRadialGradient(w * 0.5, h * 0.34, w * 0.05, w * 0.5, h * 0.36, w * 0.46);
  halo.addColorStop(0.0, pal.haloRgba);
  halo.addColorStop(1.0, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, w, h);

  // 4) Painterly portrait framing vignette (grounds lower torso edge & corners like Paradox CK3 portrait cards)
  const vig = ctx.createRadialGradient(w * 0.5, h * 0.38, w * 0.28, w * 0.5, h * 0.5, h * 0.78);
  vig.addColorStop(0.0, 'rgba(0, 0, 0, 0)');
  vig.addColorStop(1.0, 'rgba(8, 7, 6, 0.54)');
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, w, h);
}
