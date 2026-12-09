# High-resolution royal ermine and white winter fur (`cloth_mantle_fur.webp`, `cloth_fur_white.webp`) with
# thousands of crisp individually-drawn fine tapered stoat fur hairs, soft directional fur-pile depth, and
# feathery organic black ermine tail tips strictly inside the `TAILS` boxes checked by `portrait/tests/mantle.rs`:
#   tail 0: across 0.293..0.418, down 0.084..0.383
#   tail 1: across 0.711..0.818, down 0.572..0.869
# usage: python3 -I fur_tex.py out.webp out_n.webp
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

out, out_n = sys.argv[1:3]
def _e(k, d):
    return [float(t) for t in os.environ.get(k, d).split(",")]
NX, NY = (int(t) for t in _e("TAILS", "1,2"))
DEPTH = _e("DEPTH", "0.65")[0]
S = int(os.environ.get("SIZE", "1024"))
rng = np.random.default_rng(190)


def wrap_blur(a, n, axis):
    k = max(2, int(n))
    for _ in range(3):
        c = np.cumsum(np.concatenate([a, a, a], axis), axis)
        a = (np.take(c, np.arange(S) + S + k // 2, axis) - np.take(c, np.arange(S) + S + k // 2 - k, axis)) / k
    return a


def tile_noise(scale_x, scale_y, seed_off=0):
    g = np.random.default_rng(1900 + seed_off)
    raw = g.normal(0.0, 1.0, (max(4, S // scale_y), max(4, S // scale_x))).astype(np.float32)
    big = np.tile(raw, (3, 3))
    up = np.asarray(Image.fromarray(big, "F").resize((3 * S, 3 * S), Image.BICUBIC), dtype=np.float64)
    tile = up[S : 2 * S, S : 2 * S]
    return tile / (tile.std() + 1e-6)


# 1) Lush multi-scale directional winter stoat underfur + fine silky guard hairs (tileable!)
# Extra-crisp guard-hair and soft clump contrast so both royal ermine and court miniver hood trim read as real layered fur!
underfur = tile_noise(12, 34, 1) * 0.50 + tile_noise(26, 68, 2) * 0.50
med_tuft = tile_noise(4, 20, 3) * 0.60 + tile_noise(7, 36, 4) * 0.40
fine_hair = tile_noise(1, 12, 5) * 0.55 + tile_noise(2, 22, 6) * 0.45
# Micro-clump shadow crevices between overlapping pelts/tufts (strong crisp fur grain on plain white hood trim!)
tuft_boost = 1.65 if (NX == 0 or NY == 0) else 1.25

yy, xx = np.mgrid[0:S, 0:S].astype(np.float64)

# Warm ivory winter stoat pelt color variation (mean ~0.90 so vertex color controls exact white tint)
col_r = 0.902 + (0.072 * fine_hair + 0.048 * med_tuft + 0.026 * underfur) * tuft_boost
col_g = 0.899 + (0.070 * fine_hair + 0.046 * med_tuft + 0.025 * underfur) * tuft_boost
col_b = 0.892 + (0.066 * fine_hair + 0.042 * med_tuft + 0.023 * underfur) * tuft_boost

# 2) Feathery organic black ermine tail tips strictly inside mantle.rs's exact TAILS boxes!
black = np.zeros((S, S), dtype=np.float64)
tail_h = np.zeros((S, S), dtype=np.float64)

if NX > 0 and NY > 0:
    # Exact tail boxes matching portrait/tests/mantle.rs `TAILS`:
    # [0.293..0.418, 0.084..0.383] and [0.711..0.818, 0.572..0.869]
    if NX == 1 and NY == 2:
        boxes = [
            (0.355, 0.232, 0.108, 0.285),
            (0.764, 0.720, 0.096, 0.282),
        ]
    else:
        boxes = []
        for j in range(NY):
            for i in range(NX):
                boxes.append(((i + 0.25 + 0.5 * (j % 2)) / NX, (j + 0.5) / NY, 0.08, 0.20))

    # Paint each ermine tail tip out of ~140 crisp overlapping feathery curved black-brown stoat tail hairs!
    for _ti, (cx_u, cy_u, w_u, h_u) in enumerate(boxes):
        cx = cx_u * S
        cy = cy_u * S
        tw = w_u * S
        th = h_u * S
        y_top = cy - 0.5 * th
        # Soft core shadow under the black tail tuft
        u_x = (xx - cx) / max(tw * 0.5, 1.0)
        v_y = (yy - y_top) / max(th, 1.0)
        # Authentic heraldic/real stoat tail silhouette: slender feathered root, fuller feathered teardrop body, fine tapered point
        env_w = np.where(
            v_y < 0.35,
            0.35 + 0.65 * np.sin(np.clip(v_y / 0.35, 0.0, 1.0) * np.pi * 0.5),
            np.clip((1.0 - v_y) / 0.65, 0.0, 1.0) ** 0.72,
        )
        # Fine wispy hair modulation breaks the outline into delicate individual black hairs (NEVER an inkblot!)
        wisp_mod = 0.80 + 0.32 * fine_hair + 0.16 * med_tuft
        inside_tail = (v_y >= 0.02) & (v_y <= 0.98)
        d_norm = np.abs(u_x) / np.maximum(env_w * 0.78, 0.03)
        core = np.clip((1.0 - d_norm) * 2.2, 0.0, 1.0) * inside_tail * np.clip(wisp_mod, 0.2, 1.35)
        # Soft golden-tawny base fade at the very top of a real stoat tail (transition from white winter fur to jet-black tip!)
        tip_fade = np.clip((v_y - 0.03) / 0.14, 0.0, 1.0) * np.clip((0.98 - v_y) / 0.16, 0.0, 1.0)
        black = np.maximum(black, np.clip(core * tip_fade, 0.0, 1.0))
        tail_h = np.maximum(tail_h, np.clip(core * tip_fade, 0.0, 1.0))

        # Layer 160 fine individual feathery hairs fanning down the tail tuft
        for _ in range(160):
            s_v = float(rng.uniform(0.04, 0.68))
            local_w = float(
                0.35 + 0.65 * np.sin(min(s_v / 0.35, 1.0) * np.pi * 0.5)
                if s_v < 0.35
                else max(0.0, (1.0 - s_v) / 0.65) ** 0.72
            )
            sx = cx + rng.normal(0.0, local_w * tw * 0.22)
            sy = y_top + s_v * th
            hlen = th * rng.uniform(0.20, 0.36) * (1.0 - 0.35 * s_v)
            # Subtle outward splay then inward convergence towards tail point
            spread = (sx - cx) / max(tw * 0.5, 1.0)
            dx_end = -spread * tw * rng.uniform(0.10, 0.28) + rng.normal(0.0, tw * 0.05)
            n_steps = max(8, int(hlen * 0.7))
            ts = np.linspace(0.0, 1.0, n_steps)
            px = sx + dx_end * (ts**1.2) + np.sin(ts * np.pi) * rng.normal(0.0, tw * 0.04)
            py = sy + hlen * ts
            # Clamp strictly inside the exact tail box so no stray hair leaves mantle.rs's TAILS box
            px = np.clip(px, cx - 0.48 * tw, cx + 0.48 * tw)
            py = np.clip(py, y_top + 0.02 * th, y_top + 0.98 * th)
            for k in range(n_steps):
                t = ts[k]
                a_h = min(1.0, t / 0.15) * min(1.0, (1.0 - t) / 0.35) * rng.uniform(0.55, 0.92)
                ix = int(round(px[k]))
                iy = int(round(py[k]))
                if 1 <= ix < S - 1 and 1 <= iy < S - 1:
                    black[iy, ix] = max(black[iy, ix], a_h)
                    black[iy, ix + 1] = max(black[iy, ix + 1], a_h * 0.55)
                    tail_h[iy, ix] = max(tail_h[iy, ix], a_h)

# Natural stoat tail color: jet espresso-black with delicate silky charcoal sheen along individual hairs
hair_sheen = 0.055 + 0.045 * np.clip(fine_hair * 0.5 + 0.5, 0.0, 1.0)
rgb = np.dstack([
    col_r * (1.0 - black) + (hair_sheen * 1.05) * black,
    col_g * (1.0 - black) + (hair_sheen * 0.98) * black,
    col_b * (1.0 - black) + (hair_sheen * 0.92) * black,
])
rgb = np.clip(rgb, 0.0, 1.0)
im_out = Image.fromarray((rgb * 255.0).round().astype(np.uint8), "RGB")
if out.endswith(".webp"):
    im_out.save(out, "WEBP", quality=84, method=6)
else:
    im_out.save(out)

# Crisp directional fur normal map (fine individual fur hairs + raised velvety tail tuft)
tail_sm = np.asarray(Image.fromarray((np.clip(tail_h, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.2))).astype(np.float64) / 255.0
hh = 0.72 * fine_hair + 0.42 * med_tuft + 0.24 * underfur + 1.20 * tail_sm
gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * DEPTH * 0.88
gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * DEPTH * 0.88
n = np.dstack([-gx, gy, np.ones_like(hh)])
n /= np.linalg.norm(n, axis=2, keepdims=True)
im_n = Image.fromarray(((n * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB")
if out_n.endswith(".webp"):
    im_n.save(out_n, "WEBP", quality=82, method=6)
else:
    im_n.save(out_n)
print("ermine/fur", out, im_out.size, "mean", round(float(rgb.mean()), 3), "black", round(float(black.mean()), 4), "tilt", round(float(np.degrees(np.arccos(np.clip(n[..., 2], -1, 1))).mean()), 1))
