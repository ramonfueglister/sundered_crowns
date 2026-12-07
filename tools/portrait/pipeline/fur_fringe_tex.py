# Alpha-feathered miniver fur tuft card texture (`fur_fringe_white.webp` & `_n.webp`) for noble hood fur trim:
# breaks the hard solid tube silhouette with soft tapered overlapping white fur bristles, darker warm root occlusion,
# and smooth silky normal relief.
# usage: python3 -I fur_fringe_tex.py out.webp [out_n.webp]
import sys

import numpy as np
from PIL import Image, ImageFilter

out = sys.argv[1]
out_n = sys.argv[2] if len(sys.argv) > 2 else ""
rng = np.random.default_rng(231)

W, H = 512, 512
img = np.full((H, W), 0.78, dtype=np.float64)
height = np.zeros((H, W), dtype=np.float64)
cov = np.zeros((H, W), dtype=np.float64)

# Row coordinate v: 0.0 = root anchored inside fur roll (solid), 1.0 = feathery tapered bristle tips (alpha -> 0)
rows = np.arange(H)
v = rows / float(H - 1)
u_w = np.arange(W) / float(W)

# Organic multi-tuft silhouette envelope across U so cards break into natural plush fur locks
tuft_env = (
    0.58
    + 0.22 * np.cos(2.0 * np.pi * 4.0 * u_w + 0.4)
    + 0.14 * np.cos(2.0 * np.pi * 9.0 * u_w - 1.1)
    + 0.08 * np.cos(2.0 * np.pi * 17.0 * u_w + 2.3)
)
tuft_env = np.clip(tuft_env, 0.36, 0.96)

# Soft opaque under-fleece base near the anchored root (v < 0.28) fading gently into pure individual fur bristles
base_alpha = np.clip((0.34 + 0.16 * tuft_env[None, :] - v[:, None]) / 0.28, 0.0, 1.0)
cov[:] = base_alpha * 0.85
img[:] = 0.66 + 0.22 * v[:, None]  # slightly darker warm shadow right at the buried root

# 2,600 fine silky tapered fur hairs sweeping organically outward into feathered tips
N_HAIRS = 2600
depths = np.sort(rng.random(N_HAIRS))
for d in depths:
    x0 = rng.uniform(0.0, W)
    # Slight radial splay + gentle organic bend typical of real miniver/ermine guard hairs
    splay = rng.normal(0.0, 14.0) * (v ** 1.35)
    bend = rng.normal(0.0, 5.5) * np.sin(np.pi * v * rng.uniform(0.7, 1.3))
    x = x0 + splay + bend
    env = tuft_env[int(x0) % W]
    tip_v = np.clip(env * rng.uniform(0.68, 1.06), 0.25, 0.99)
    along = np.clip((tip_v - v) / np.maximum(tip_v, 0.15), 0.0, 1.0)
    ok = v <= tip_v
    if not np.any(ok):
        continue
    # Fine plush guard-hair width tapering smoothly to needle point at tip
    half_w = rng.uniform(1.1, 2.3) * (0.28 + 0.72 * np.power(along, 0.65))
    # Bright silky outer guard hairs, softer shadowed undercoat hairs near the root
    shade = (0.72 + 0.26 * d) * (0.78 + 0.22 * np.clip(v / 0.45, 0.0, 1.0)) * rng.uniform(0.94, 1.04)
    span = int(np.ceil(half_w.max())) + 1
    r = rows[ok]
    xv = x[ok]
    hw = half_w[ok]
    al = along[ok]
    sh = shade[ok]
    tip_fade = np.clip(al / 0.18, 0.0, 1.0)
    for k in range(-span, span + 1):
        c = (np.floor(xv).astype(int) + k) % W
        w_a = np.clip(1.0 - np.abs((np.floor(xv) + k) - xv) / np.maximum(hw, 0.45), 0.0, 1.0)
        a = (w_a ** 0.85) * tip_fade * (0.62 + 0.38 * d)
        img[r, c] = img[r, c] * (1.0 - a) + sh * a
        height[r, c] = height[r, c] * (1.0 - a) + (0.30 + 0.70 * d) * (0.45 + 0.55 * w_a) * a
        cov[r, c] = cov[r, c] + (1.0 - cov[r, c]) * a

# Soft outer edge feathering along left/right tile seam is periodic (no hard border), and fade very top row to 0
cov[-4:, :] *= np.linspace(0.75, 0.0, 4)[:, None]
# Slightly warm creamy-white miniver hue (normalized to ~0.90 mean brightness on solid area)
solid = cov > 0.4
if np.any(solid):
    cur = float(img[solid].mean())
    if cur > 1e-4:
        img = np.clip(img * (0.90 / cur), 0.35, 0.99)

r_ch = np.round(np.clip(img * 1.00, 0.0, 1.0) * 255.0).astype(np.uint8)
g_ch = np.round(np.clip(img * 0.985, 0.0, 1.0) * 255.0).astype(np.uint8)
b_ch = np.round(np.clip(img * 0.960, 0.0, 1.0) * 255.0).astype(np.uint8)
a_ch = np.round(np.clip(cov, 0.0, 1.0) * 255.0).astype(np.uint8)

im = Image.fromarray(np.dstack([r_ch, g_ch, b_ch, a_ch]), "RGBA")
im.save(out, "WEBP", quality=92, method=6, exact=True, alpha_quality=100)

if out_n:
    h_sm = np.asarray(
        Image.fromarray((np.clip(height, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)),
        dtype=np.float64,
    ) / 255.0
    gx = (np.roll(h_sm, -1, 1) - np.roll(h_sm, 1, 1)) * 2.2
    gy = (np.roll(h_sm, -1, 0) - np.roll(h_sm, 1, 0)) * 0.45
    n = np.dstack([-gx, gy, np.ones_like(h_sm)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    Image.fromarray(((n * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_n, "WEBP", quality=86, method=6)

print("fur fringe", out, im.size, "mean", round(float(img[solid].mean()), 3), "cov", round(float(cov.mean()), 3))
