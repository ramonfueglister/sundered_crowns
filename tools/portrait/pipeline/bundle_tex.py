# High-resolution silky CK3 head-hair & plait texture (`hair1356_body.webp` / `plait01_rope.webp` & `_n.webp`):
# Smooth, coherent, phase-coupled multi-strand hair bundles (7 sculpted curved macro sub-locks + silky wider
# sub-strand ribbons with directional shaft polish -> zero 1-2px dry-hay aliasing at 320x400 portrait scale!),
# natural scalp-root darkening (on `hair1356_body`), and a smooth zero-cliff 6-pass wispy tip fade (rows 856..1016).
# Keeps solid body above v <= 0.83 at 100% alpha for under-shells and calibrates mean luminance to 0.715 / 0.780.
# usage: python3 -I bundle_tex.py out.webp [seed=1] [out_n.webp]
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

out = sys.argv[1]
rng = np.random.default_rng(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
out_n = sys.argv[3] if len(sys.argv) > 3 else ""
W, H = int(os.environ.get("W", "1024")), int(os.environ.get("H", "1024"))
HAIRS = int(os.environ.get("HAIRS", "2800"))
WIDE = float(os.environ.get("WIDE", "4.6"))
SWAY = float(os.environ.get("SWAY", "6.0"))
DEEP = float(os.environ.get("DEEP", "0.40"))
TONE = float(os.environ.get("TONE", "0.98"))
FLANK = float(os.environ.get("FLANK", "0.88"))
PARTS = int(os.environ.get("PARTS", "7"))
PART = float(os.environ.get("PART", "0.82"))
WAVES = int(os.environ.get("WAVES", "2"))
ENDS = [float(x) for x in os.environ["ENDS"].split(",")] if os.environ.get("ENDS") else None

rows = np.arange(H)
t = rows / float(H)
xs = np.arange(W, dtype=np.float64)[None, :]
u_w = np.arange(W, dtype=np.float64) / float(W)


def way(x0, sway, waves=WAVES):
    return x0 + sum(
        rng.normal(0.0, sway / k) * np.cos(2.0 * np.pi * (waves * k * t + rng.random()))
        for k in (1, 2)
    )


# 1) Sculpted, cohesive curved macro hair locks (each lock has a smooth 3D rounded cross-section & gentle S-flow)
n_locks = max(4, PARTS)
lock_step = W / float(n_locks)
lock_centers = (np.arange(n_locks) + rng.uniform(0.24, 0.76, n_locks)) * lock_step
lock_waves = [way(0.0, 1.15 * SWAY) for _ in range(n_locks)]
lock_paths = [c + w for c, w in zip(lock_centers, lock_waves)]

lock_arch = np.zeros((H, W), dtype=np.float64)
lock_tone = np.full((H, W), 0.66, dtype=np.float64)
for path in lock_paths:
    dx = ((xs - path[:, None] + 0.5 * W) % W) - 0.5 * W
    lw = lock_step * rng.uniform(0.60, 0.78) * (1.0 + 0.10 * np.cos(2.0 * np.pi * (t + rng.random())))[:, None]
    arch = np.clip(1.0 - (dx / lw) ** 2, 0.0, 1.0) ** 0.72
    l_tint = rng.uniform(0.88, 1.10)
    mask = arch > lock_arch
    lock_arch = np.maximum(lock_arch, arch)
    lock_tone = np.where(mask, l_tint * (0.64 + 0.36 * arch), lock_tone)

# 2) Phase-coupled silky coherent sub-strands (flow smoothly inside their parent lock -> zero grainy hay static!)
img = (TONE * (1.0 - 0.85 * DEEP)) * (0.72 + 0.28 * lock_tone)
height = 0.68 * lock_arch
depth = np.sort(rng.random(HAIRS))
streak = sum(
    a * np.cos(2.0 * np.pi * (k * u_w + rng.random()))
    for k, a in ((3, 0.032), (7, 0.024), (11, 0.016))
)

for d in depth:
    li = int(rng.integers(0, n_locks))
    # Distribute smoothly across the parent lock width with coherent flow matching its wave
    rel_x = rng.normal(0.0, 0.36 * lock_step)
    x0 = (lock_centers[li] + rel_x) % W
    # 78% parent lock wave + 22% gentle individual silk drift (no chaotic criss-crossing straw!)
    x = x0 + 0.82 * lock_waves[li] + way(0.0, SWAY * 0.28)
    depth_curve = 0.44 + 0.56 * (d ** 0.88)
    tone = (1.0 - DEEP * (1.0 - depth_curve)) * (TONE + streak[int(x0) % W]) * rng.lognormal(0.0, 0.048)
    half = 0.5 * WIDE * rng.uniform(0.68, 1.32) * (0.95 + 0.25 * (1.0 - d))
    span = int(np.ceil(half)) + 1
    for k in range(-span, span + 1):
        col = np.floor(x).astype(int) + k
        a = np.clip(1.0 - np.abs(col - x) / max(half, 0.5), 0.0, 1.0) ** 0.78
        c = col % W
        lit = tone * (0.80 + 0.20 * a)
        blend = a * (0.50 + 0.32 * d)
        img[rows, c] = img[rows, c] * (1.0 - blend) + lit * blend
        height[rows, c] = height[rows, c] * (1.0 - 0.32 * blend) + (0.28 + 0.72 * d) * (0.50 + 0.50 * a) * (0.32 * blend)

# 3) Deep, soft shadow valleys between the sculpted macro locks (creates bold CK3 lock definition at 320x400!)
for path in lock_paths:
    valley_x = (path + 0.5 * lock_step)[:, None]
    dx = ((xs - valley_x + 0.5 * W) % W) - 0.5 * W
    wide = (W / 512.0) * 7.8 * (1.0 + 0.16 * np.cos(2.0 * np.pi * (t + rng.random())))[:, None]
    groove = np.exp(-0.5 * (dx / wide) ** 2)
    img *= 1.0 - (1.0 - PART) * 0.78 * groove
    height *= 1.0 - 0.32 * groove

# 4) Vertical directional silk polish (eliminates 1px aliasing buzz while keeping crisp lock ribbons)
img = (
    0.16 * np.roll(img, -2, axis=0)
    + 0.22 * np.roll(img, -1, axis=0)
    + 0.24 * img
    + 0.22 * np.roll(img, 1, axis=0)
    + 0.16 * np.roll(img, 2, axis=0)
)
height = (
    0.20 * np.roll(height, -1, axis=0)
    + 0.60 * height
    + 0.20 * np.roll(height, 1, axis=0)
)

# Soft rounded cross-section across card width + natural scalp-root depth on head hair
u = (np.arange(W) + 0.5) / float(W)
cyl = np.sin(np.pi * u) ** 0.44
img *= (FLANK + (1.0 - FLANK) * cyl)[None, :]
height = height * 0.72 + 0.28 * cyl[None, :]

if ENDS:
    root_s = np.clip(t / 0.16, 0.0, 1.0)
    root_s = root_s * root_s * (3.0 - 2.0 * root_s)
    tip_lift = np.clip((t - 0.74) / 0.24, 0.0, 1.0)
    img *= (0.72 + 0.28 * root_s + 0.05 * tip_lift)[:, None]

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
    blend_rows = np.clip((np.arange(first, H) - first) / 26.0, 0.0, 1.0)[:, None]
    blend_rows = blend_rows * blend_rows * (3.0 - 2.0 * blend_rows)
    cover[first:] = np.clip(1.0 * (1.0 - blend_rows) + cover[first:] * blend_rows, 0.0, 1.0)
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
    # Lush smooth macro sub-lock curvature (68%) + silky coherent strand ridges (32%) -> glossy CK3 highlight ribbons!
    h_macro = np.asarray(
        Image.fromarray((np.clip(lock_arch, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(5.0)),
        dtype=np.float64,
    ) / 255.0
    h_fine = np.asarray(
        Image.fromarray((np.clip(height, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.8)),
        dtype=np.float64,
    ) / 255.0
    h_comb = 0.68 * h_macro + 0.32 * h_fine
    gx = (np.roll(h_comb, -1, 1) - np.roll(h_comb, 1, 1)) * 2.65
    gy = (np.roll(h_comb, -1, 0) - np.roll(h_comb, 1, 0)) * 0.10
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
    round(float(cover[int(H * 0.85) :].mean()), 3),
)
