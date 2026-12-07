# Eyeball texture atlas: 4x4 cells, one iris colour each along the game's
# eye colour chain (look.rs eye_colour). Each cell maps the whole eyeball by
# azimuthal equidistant projection around the gaze axis: centre = pupil,
# cell edge = back of the eye (180 deg). Left in a cell = towards the nose.
# Iris 27.5 deg (the faceted eye 29), pupil 9.5 deg, limbal ring at the iris
# edge, crisp multi-scale radial stroma fibres, warm collarette, Fuchs crypts,
# contraction furrows, and warm sclera with delicate corner vessels.
# usage: python3 eye_tex.py out.webp [cell_px]
import sys

import numpy as np
from PIL import Image

out = sys.argv[1]
C = int(sys.argv[2]) if len(sys.argv) > 2 else 512
# Natural, grounded, unmistakably distinct human iris spectrum across all 16 atlas cells (NO neon/glow!):
# 0..2 Espresso -> Deep Mahogany, 3..5 Warm Chestnut -> Dark Honey Brown, 6..7 Natural Hazel,
# 8..10 Muted Moss -> Forest Green, 11..12 Slate Teal -> Deep Steel Blue, 13..15 Nordic Grey-Blue -> Clear Soft Blue
CHAIN = [
    "#231208",
    "#3a1f0e",
    "#543116",
    "#5d4d24",
    "#3b5636",
    "#355c63",
    "#3c618a",
    "#5882ad",
]


def hexc(h):
    return np.array([int(h[i : i + 2], 16) for i in (1, 3, 5)], np.float32) / 255.0


def chain(t):
    t = min(max(t, 0.0), 1.0) * (len(CHAIN) - 1)
    i = min(int(t), len(CHAIN) - 2)
    return hexc(CHAIN[i]) * (1 - (t - i)) + hexc(CHAIN[i + 1]) * (t - i)


rng = np.random.default_rng(11)
yy, xx = (np.mgrid[0:C, 0:C].astype(np.float32) + 0.5) / C - 0.5
r = np.hypot(xx, yy)
th = r * 360.0  # degrees from the gaze axis
ph = np.arctan2(-yy, xx)  # 0 = temporal side, x<0 = nasal


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def angnoise(freq, seed, rr=None, decay=0.65):
    """Periodic angular noise around the circle, optionally drifting with radius."""
    g = np.random.default_rng(seed)
    k = np.arange(1, freq + 1, dtype=np.float32)
    amp = g.normal(0.0, 1.0, freq).astype(np.float32) / (k**decay)
    pha = g.random(freq).astype(np.float32) * (2.0 * np.pi)
    v = np.zeros_like(ph)
    for a, f, p in zip(amp, k, pha):
        if rr is None:
            v += a * np.cos(f * ph + p)
        else:
            v += a * np.cos(f * ph + p + rr * (1.0 + (int(f) % 4) * 0.45))
    return v / (np.abs(v).max() + 1e-6)


atlas = np.zeros((4 * C, 4 * C, 3), np.float32)
for i in range(16):
    t = i / 15.0
    base = chain(t) ** 1.16
    light = float(base.mean())
    blue = base[2] > base[0] + 0.03
    green = base[1] > base[0] + 0.02 and not blue

    # Sclera: warm ivory-white, subtle pink-peach blush towards corners and behind
    corner = (np.abs(np.cos(ph)) ** 2) * ss(33.0, 72.0, th)
    scl = hexc("#e2d7ca") * (1.0 - 0.10 * ss(40.0, 110.0, th))[..., None]
    scl = scl * (1.0 - 0.32 * corner[..., None]) + hexc("#d9a396") * (0.32 * corner)[..., None]
    nasal = (ss(0.0, -0.12, xx) * ss(38.0, 68.0, th))[..., None]
    scl = scl * (1.0 - 0.16 * nasal) + hexc("#d68e84") * (0.16 * nasal)

    # Delicate branching scleral micro-vessels from inner/outer corners
    for side in (0.0, np.pi):
        for _ in range(7):
            a0 = side + rng.normal(0.0, 0.36)
            wig = 0.11 * np.sin(th / 8.5 + rng.random() * 6.28) + 0.04 * np.cos(th / 4.2 + rng.random() * 6.28)
            d = np.abs(np.angle(np.exp(1j * (ph - a0 - wig))))
            w = 0.0045 + 0.0035 * rng.random()
            vis = np.exp(-((d / w) ** 2)) * ss(33.0, 52.0, th) * (1.0 - ss(82.0, 108.0, th)) * 0.16
            scl = scl * (1.0 - vis[..., None]) + hexc("#b3554d") * vis[..., None]

    # Macro iris stroma: multi-frequency crisp radial trabeculae + twisting silky bundles
    twist = 0.08 * angnoise(18, 40 + i) * ss(10.0, 26.0, th)
    ph_w = ph + twist
    # Broad radial wedges + crisp medium bundles + ultra-fine silky filaments
    f_broad = angnoise(42, 100 + i, th / 14.0, decay=0.55)
    f_med = angnoise(110, 200 + i, th / 9.0, decay=0.45)
    f_fine = angnoise(240, 300 + i, th / 6.0, decay=0.35)
    # High-contrast radial threads (light ridges over darker stroma valley)
    fib = 0.40 * f_broad + 0.38 * f_med + 0.22 * f_fine
    ridges = np.clip(0.5 + 0.7 * fib, 0.0, 1.35) ** 1.15 - 0.5

    # Subtle radial color richness: restrained warm amber collarette, natural darker limbal zone,
    # and gentle lower-iris corneal caustic (subtle living depth, never glowing neon!)
    outer_zone = ss(16.0, 25.5, th)
    warm_shift = hexc("#8a6a32") if blue else (hexc("#826328") if green else np.clip(base * 1.38 + np.array([0.04, 0.02, 0.0], np.float32), 0.0, 1.0))
    deep_outer = base * np.array([0.74, 0.80, 0.90], np.float32) if blue else base * 0.78

    irr = base * (1.0 - 0.30 * outer_zone[..., None]) + deep_outer * (0.30 * outer_zone)[..., None]
    irr = irr * (1.0 + 0.36 * ridges)[..., None]

    # Gentle corneal refraction highlight in the lower iris half (yy > 0 is lower iris in image space)
    caustic = ss(-0.01, 0.055, yy) * ss(10.5, 14.5, th) * (1.0 - ss(20.0, 25.5, th))
    irr = irr * (1.0 + 0.22 * caustic)[..., None]

    # Irregular scalloped collarette ring (wavy boundary around 13..17 deg)
    col_wave = 14.5 + 1.8 * angnoise(14, 400 + i)
    col_band = ss(9.6, col_wave - 1.5, th) * (1.0 - ss(col_wave, col_wave + 3.2, th))
    col_edge = np.exp(-(((th - col_wave) / 1.15) ** 2))
    irr = irr * (1.0 - 0.42 * col_band[..., None]) + np.clip(warm_shift, 0.0, 1.0) * (0.42 * col_band)[..., None]
    irr = irr * (1.0 + 0.26 * col_edge * (0.6 + 0.4 * f_med))[..., None]

    # Fuchs' crypts (darker diamond pockets between stroma fibers)
    crypt_n = np.clip(angnoise(34, 500 + i, th / 4.2, decay=0.4), 0.42, 1.0) - 0.42
    crypt_mask = ss(11.5, 15.5, th) * (1.0 - ss(21.5, 25.5, th))
    irr = irr * (1.0 - 0.95 * crypt_n * crypt_mask)[..., None]

    # Subtle concentric contraction furrows near outer iris
    furrow = (0.5 + 0.5 * np.sin((th - 18.0) * 1.7 + 1.2 * angnoise(12, 600 + i))) ** 4
    furrow *= ss(17.5, 20.5, th) * (1.0 - ss(23.5, 26.0, th))
    irr = irr * (1.0 - 0.16 * furrow)[..., None]

    # Rich organic limbal ring at the iris rim (darkened smoothly into sclera)
    limb = ss(19.0, 26.8, th)
    irr = irr * (1.0 - (0.62 if light < 0.35 else 0.68) * limb)[..., None]

    # Ensure iris stays strictly below the sclera separation threshold in eyeLook (min linear < 0.20 -> sRGB < 0.43)
    irr = np.clip(irr, 0.0, 0.94)
    min_c = irr.min(axis=-1, keepdims=True)
    cap_scale = np.where(min_c > 0.42, 0.42 / np.maximum(min_c, 1e-5), 1.0)
    irr = irr * cap_scale

    # Soft organic limbal-to-sclera transition (exact 27.5 deg iris radius)
    edge = ss(25.8, 28.8, th)
    col = irr * (1.0 - edge[..., None]) + scl * edge[..., None]

    # Deep pupillary ruff + soft-edged pupil
    ruff = np.exp(-(((th - 10.2) / 0.8) ** 2))
    col = col * (1.0 - 0.32 * ruff)[..., None]
    pup = 1.0 - ss(8.5, 10.1, th)
    col = col * (1.0 - pup[..., None]) + hexc("#050302") * pup[..., None]

    cy, cx = divmod(i, 4)
    atlas[cy * C : (cy + 1) * C, cx * C : (cx + 1) * C] = np.clip(col, 0.0, 1.0)

img = Image.fromarray((atlas * 255.0).round().astype(np.uint8), "RGB")
if out.endswith(".webp"):
    img.save(out, "WEBP", quality=93, method=6)
else:
    img.save(out)
print(out, atlas.shape)
