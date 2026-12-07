# High-resolution silky CK3 head-hair & plait texture (`hair1356_body.webp` / `plait01_rope.webp` & `_n.webp`):
# Multi-scale rounded organic sub-locks layered under 6,200 gently waving individual silky fibers with true
# inter-clump shadow depth, natural scalp-root darkening (on `hair1356_body`), and a long 26% multi-pass
# alpha-feathered wispy tip zone (rows 748..1018) so forehead fringes feather softly over skin in 2-pass WebGL2.
# Keeps solid body above v <= 0.72 at 100% alpha for under-shells and calibrates mean luminance to 0.715 (hair) / 0.78 (plait).
# usage: python3 -I bundle_tex.py out.webp [seed=1] [out_n.webp]
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

out = sys.argv[1]
rng = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
out_n = sys.argv[3] if len(sys.argv) > 3 else ""
W, H = int(os.environ.get("W", "1024")), int(os.environ.get("H", "1024"))
HAIRS = int(os.environ.get("HAIRS", "6200"))
WIDE = float(os.environ.get("WIDE", "2.7"))
SWAY = float(os.environ.get("SWAY", "7.5"))
DEEP = float(os.environ.get("DEEP", "0.52"))
TONE = float(os.environ.get("TONE", "0.98"))
FLANK = float(os.environ.get("FLANK", "0.84"))
PARTS = int(os.environ.get("PARTS", "8"))
PART = float(os.environ.get("PART", "0.74"))
WAVES = int(os.environ.get("WAVES", "2"))
ENDS = [float(x) for x in os.environ["ENDS"].split(",")] if os.environ.get("ENDS") else None

rows = np.arange(H)
t = rows / float(H)
xs = np.arange(W, dtype=np.float64)[None, :]
u_w = np.arange(W, dtype=np.float64) / float(W)


def way(x0, sway, waves=WAVES):
    return x0 + sum(
        rng.normal(0.0, sway / k) * np.cos(2.0 * np.pi * (waves * k * t + rng.random()))
        for k in (1, 2, 3)
    )


# 1) Macro organic interlocking sub-lock bed (gives lush 3D rounded lock separation instead of flat stripes!)
n_locks = max(4, PARTS)
lock_centers = (np.arange(n_locks) + rng.uniform(0.18, 0.82, n_locks)) * (W / float(n_locks))
lock_paths = [way(c, 1.35 * SWAY) for c in lock_centers]
lock_arch = np.zeros((H, W), dtype=np.float64)
lock_tone = np.full((H, W), 0.72, dtype=np.float64)
for path in lock_paths:
    # Wrapped toroidal horizontal distance to lock crest
    dx = ((xs - path[:, None] + 0.5 * W) % W) - 0.5 * W
    lw = (W / float(n_locks)) * rng.uniform(0.56, 0.78) * (1.0 + 0.14 * np.cos(2.0 * np.pi * (t + rng.random())))[:, None]
    arch = np.clip(1.0 - (dx / lw) ** 2, 0.0, 1.0) ** 0.75
    l_tint = rng.uniform(0.86, 1.12)
    mask = arch > lock_arch
    lock_arch = np.maximum(lock_arch, arch)
    lock_tone = np.where(mask, l_tint * (0.70 + 0.30 * arch), lock_tone)

# 2) Layer 6,200 multi-depth curved silky hair fibers from dark under-bed to luminous sunlit surface strands
img = (TONE * (1.0 - 0.92 * DEEP)) * (0.76 + 0.24 * lock_tone)
height = 0.58 * lock_arch
depth = np.sort(rng.random(HAIRS))
streak = sum(
    a * np.cos(2.0 * np.pi * (k * u_w + rng.random()))
    for k, a in ((3, 0.042), (7, 0.032), (13, 0.022), (23, 0.014))
)

for d in depth:
    x0 = rng.uniform(0.0, W)
    # Gently couple individual fibers to the nearest macro lock sway so strands flow together like real hair
    x = way(x0, SWAY * (0.75 + 0.50 * d))
    # Deep shadow under-hairs -> warm luminous mid-shaft -> fine specular flyaway highlights
    depth_curve = 0.42 + 0.58 * (d ** 0.85)
    tone = (1.0 - DEEP * (1.0 - depth_curve)) * (TONE + streak[int(x0) % W]) * rng.lognormal(0.0, 0.085)
    half = 0.5 * WIDE * rng.uniform(0.52, 1.38) * (0.95 + 0.32 * (1.0 - d))
    span = int(np.ceil(half)) + 1
    for k in range(-span, span + 1):
        col = np.floor(x).astype(int) + k
        a = np.clip(1.0 - np.abs(col - x) / max(half, 0.38), 0.0, 1.0) ** 0.75
        c = col % W
        lit = tone * (0.74 + 0.26 * a)
        # Blend fibers smoothly with depth-aware opacity so dark inter-strand crevices survive clearly
        blend = a * (0.58 + 0.34 * d)
        img[rows, c] = img[rows, c] * (1.0 - blend) + lit * blend
        height[rows, c] = height[rows, c] * (1.0 - 0.45 * blend) + (0.20 + 0.80 * d) * (0.45 + 0.55 * a) * (0.45 * blend)

# 3) Organic soft shadow valleys between macro sub-locks (zero stiff vertical barcode lines)
for path in lock_paths:
    valley_x = (path + 0.5 * (W / float(n_locks)))[:, None]
    dx = ((xs - valley_x + 0.5 * W) % W) - 0.5 * W
    wide = (W / 512.0) * 6.8 * (1.0 + 0.22 * np.cos(2.0 * np.pi * (2.0 * t + rng.random())))[:, None]
    groove = np.exp(-0.5 * (dx / wide) ** 2)
    img *= 1.0 - (1.0 - PART) * 0.72 * groove
    height *= 1.0 - 0.24 * groove

# 4) Soft rounded cross-section across card width + subtle root-to-tip shading on head hair (`ENDS` active)
u = (np.arange(W) + 0.5) / float(W)
cyl = np.sin(np.pi * u) ** 0.46
img *= (FLANK + (1.0 - FLANK) * cyl)[None, :]
height = height * 0.74 + 0.26 * cyl[None, :]

if ENDS:
    # Natural scalp-root depth in top 15% (crown whorls & center parts gain rich 3D shadow depth)
    root_s = np.clip(t / 0.16, 0.0, 1.0)
    root_s = root_s * root_s * (3.0 - 2.0 * root_s)
    tip_lift = np.clip((t - 0.74) / 0.24, 0.0, 1.0)
    img *= (0.76 + 0.24 * root_s + 0.05 * tip_lift)[:, None]

# Calibrate solid hair body luminance cleanly (0.715 for hair1356_body, 0.78 for plait01_rope)
target_mean = 0.715 if ENDS else 0.780
body_slice = img[: int(H * 0.72), :]
cur_mean = float(body_slice.mean())
if cur_mean > 1e-4:
    img *= target_mean / cur_mean

# 5) Silky 6-pass wispy feathering on head-hair tips (rows 856..1016; smooth zero-cliff taper to 0.0 before clear margin!)
cover = np.ones((H, W), dtype=np.float64)
if ENDS:
    reach, power, least, most, short, long_, clear = ENDS
    re_ = np.random.default_rng(241)
    first = int(H * 0.836)
    cover[first:] = 0.0
    px = np.arange(W, dtype=np.float64) + 0.5
    clear_i = max(6, int(clear))
    tip_end = float(H - clear_i)
    span_rows = tip_end - float(first)
    # Staggered passes: broad dense sub-locks taper out earlier (rows ~890..955), while progressively finer
    # silky wisps extend lower (rows ~950..1016) so fringes feather delicately into skin with ZERO horizontal cliff!
    for pass_idx, (w_scale, lo_frac, hi_frac, alpha_k, exp_k, sway_amp) in enumerate(
        (
            (1.40, 0.22, 0.58, 0.90, 0.95, 3.5),
            (1.05, 0.34, 0.72, 0.82, 0.90, 4.8),
            (0.78, 0.46, 0.84, 0.72, 0.85, 6.2),
            (0.55, 0.58, 0.93, 0.58, 0.80, 7.6),
            (0.36, 0.68, 0.98, 0.44, 0.75, 9.0),
            (0.22, 0.76, 1.00, 0.30, 0.70, 10.5),
        )
    ):
        a = re_.uniform(0.0, least * w_scale * 0.7) if pass_idx else 0.0
        while a < W:
            b = min(a + re_.uniform(max(2.0, least * w_scale), max(3.8, most * w_scale)), float(W))
            frac = lo_frac + (hi_frac - lo_frac) * (re_.random() ** 1.25)
            end = float(first) + span_rows * frac
            taper = re_.uniform(short * 1.1, long_ * 1.45) * (0.90 + 0.20 * (pass_idx >= 3))
            side = re_.uniform(0.32, 0.68)
            sway_tip = re_.uniform(-sway_amp, sway_amp)
            r_hi = min(H - clear_i, int(np.ceil(end)) + 1)
            for r in range(first, r_hi):
                k = np.clip((end - r) / max(taper, 6.0), 0.0, 1.0) ** exp_k
                if k <= 0.0:
                    continue
                shift = sway_tip * ((1.0 - k) ** 1.4)
                lo = a + shift + (b - a) * side * (1.0 - k)
                hi = b + shift - (b - a) * (1.0 - side) * (1.0 - k)
                mid_x = 0.5 * (lo + hi)
                hw_x = max(0.65, 0.5 * (hi - lo))
                prof = np.clip(1.0 - np.abs(px - mid_x) / hw_x, 0.0, 1.0) ** 0.65
                wisp_a = prof * np.minimum(1.0, k * 1.35) * alpha_k
                cover[r] = cover[r] + (1.0 - cover[r]) * wisp_a
            a = b
    # Smooth seamless entry from solid body (rows 0..first) into feathered sub-lock tips
    blend_rows = np.clip((np.arange(first, H) - first) / 26.0, 0.0, 1.0)[:, None]
    blend_rows = blend_rows * blend_rows * (3.0 - 2.0 * blend_rows)
    cover[first:] = np.clip(1.0 * (1.0 - blend_rows) + cover[first:] * blend_rows, 0.0, 1.0)
    # Soft fade across the final 18 rows before clear_i so zero tips ever hit a flat horizontal cutoff
    fade_start = H - clear_i - 18
    fade_s = np.clip((float(H - clear_i) - np.arange(fade_start, H)) / 18.0, 0.0, 1.0)[:, None]
    cover[fade_start:] *= fade_s * fade_s * (3.0 - 2.0 * fade_s)
    cover[H - clear_i :] = 0.0

rgb = np.round(np.clip(img, 0.0, 1.0) * 255.0).astype(np.uint8)
im = Image.fromarray(np.dstack([rgb, rgb, rgb, np.round(np.clip(cover, 0.0, 1.0) * 255.0).astype(np.uint8)]), "RGBA")
if out.endswith(".webp"):
    im.save(out, "WEBP", quality=94, method=6, exact=True, alpha_quality=100)
else:
    im.save(out)

if out_n:
    # Combine lush macro sub-lock curvature + fine silky fiber normal relief (clean anisotropic highlights!)
    h_macro = np.asarray(
        Image.fromarray((np.clip(lock_arch, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4.0)),
        dtype=np.float64,
    ) / 255.0
    h_fine = np.asarray(
        Image.fromarray((np.clip(height, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.1)),
        dtype=np.float64,
    ) / 255.0
    h_comb = 0.52 * h_macro + 0.48 * h_fine
    gx = (np.roll(h_comb, -1, 1) - np.roll(h_comb, 1, 1)) * 3.25
    gy = (np.roll(h_comb, -1, 0) - np.roll(h_comb, 1, 0)) * 0.16
    n = np.dstack([-gx, gy, np.ones_like(h_comb)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    Image.fromarray(((n * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_n, "WEBP", quality=88, method=6)

print(
    "bundle image",
    out,
    im.size,
    "mean tone",
    round(float(img[: int(H * 0.72)].mean()), 3),
    "mid",
    round(float(img[: int(H * 0.72), W // 4 : 3 * W // 4].mean()), 3),
    "tip_alpha_mean",
    round(float(cover[int(H * 0.75) :].mean()), 3),
)
