# 5-column CK3 alpha-feathered beard hair-card atlas (`beard1356_locks.webp` & `_n.webp`).
# Engineered specifically for screen-space readability at portrait scale (320x400 / 2x SSAA 640x800):
# bold, silky combed hair-strand ribbons (10-18 px in 1024 atlas = 1-2 px crisp readable locks on screen)
# separated by deep dark inter-strand crevices and real translucent alpha slits — zero mipmap wool/fuzz blur!
# Columns across u in [0, 1] (each with guaranteed alpha=0 side margins -> zero rectangular strip edges):
#   Col 0 [0.00, 0.24]: Dense primary combed beard lock (solid center core for Pass-1 depth/shadow, crisp ridges, pointed tips)
#   Col 1 [0.24, 0.48]: Wavy sculpted flowing beard lock (bold S-wave bundles, deep troughs, 3 separated pointed tips)
#   Col 2 [0.48, 0.72]: Airy outer-layer silky flyaway lock (dramatic separated wispy locks + translucent slits)
#   Col 3 [0.72, 0.86]: Delicate sparse cheek-fade whisker card (peak alpha <= 0.64 -> 100% soft Pass-2 skin blend!)
#   Col 4 [0.86, 1.00]: Sleek combed moustache lock (crisp aligned fine ribbons, ultra-soft arched root & lip tips)
# usage: python3 -I lock_tex.py out.webp [seed=1] [out_n.webp]
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

out = sys.argv[1]
seed0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
out_n = sys.argv[3] if len(sys.argv) > 3 else ""
W = int(os.environ.get("W", "1024"))
H = int(os.environ.get("H", "1024"))

# 5 discrete hair-card columns (Round 243: phase-coupled silky combed CK3 beard ribbons — zero mossy mipmap fuzz!):
# (u0, u1, n_ribbons, ribbon_w, n_fine, fine_w, sway_px, wave_amp, tip_start, core_boost, max_alpha, n_sub, is_moust)
COLUMNS = [
    # Col 0: Dense primary combed beard lock (bold silky ribbons + cohesive highlights, solid core for Pass-1 depth)
    (0.00, 0.24, 28, 16.5, 36, 6.2, 1.8, 4.5, 0.54, 0.60, 0.96, 3, False),
    # Col 1: Sculpted wavy flowing beard lock (smooth silky S-wave locks, clean pointed tufts)
    (0.24, 0.48, 26, 15.8, 34, 5.8, 2.2, 6.8, 0.50, 0.50, 0.95, 3, False),
    # Col 2: Airy outer-layer silky silhouette lock (clean separated lock tips for full-beard outer rim)
    (0.48, 0.72, 22, 13.5, 30, 5.0, 2.8, 7.6, 0.44, 0.18, 0.88, 3, False),
    # Col 3: Lush tapered upper-cheek beard lock (silky continuous cheek bridge without patchy bald holes!)
    (0.72, 0.86, 24, 9.2, 32, 4.2, 1.8, 3.6, 0.46, 0.22, 0.80, 2, False),
    # Col 4: Sleek groomed moustache lock (aligned silky ribbons, soft arched lip edge)
    (0.86, 1.00, 24, 10.6, 30, 4.4, 1.1, 2.2, 0.52, 0.52, 0.92, 2, True),
]

rows = np.arange(H, dtype=np.float64)
v = rows / float(H)  # 0 at root -> 1 at tip

rgb_acc = np.zeros((H, W), dtype=np.float64)
alpha_acc = np.zeros((H, W), dtype=np.float64)
height_acc = np.zeros((H, W), dtype=np.float64)
clump_h = np.zeros((H, W), dtype=np.float64)

for ci, (u0, u1, n_rib, rib_w, n_fine, fine_w, sway, wave_amp, tip_start, core_boost, max_a, n_sub, is_moust) in enumerate(COLUMNS):
    rng = np.random.default_rng(seed0 * 1009 + ci * 131 + 29)
    x_min = int(round(u0 * W))
    x_max = int(round(u1 * W))
    cw = x_max - x_min
    margin = max(8, int(round(cw * 0.065)))
    inner_w = cw - 2 * margin
    xs = np.arange(cw, dtype=np.float64)
    s_loc = (xs - 0.5 * cw) / max(0.5 * inner_w, 1.0)
    side_env = np.clip(1.0 - np.abs(s_loc), 0.0, 1.0)
    arch = np.sqrt(np.clip(1.0 - np.clip(s_loc, -1.0, 1.0) ** 2, 0.0, 1.0))

    col_rgb = np.full((H, cw), 0.42, dtype=np.float64)
    col_a = np.zeros((H, cw), dtype=np.float64)
    col_h = np.zeros((H, cw), dtype=np.float64)

    # Dark shaded grooved under-core ONLY deep inside dense lock center (creates real dark inter-lock shadow depth!)
    if core_boost > 0.0:
        side_core = np.clip((side_env - 0.22) / 0.42, 0.0, 1.0)
        side_core = side_core * side_core * (3.0 - 2.0 * side_core)
        root_core = np.clip((v - 0.05) / 0.16, 0.0, 1.0)
        root_core = root_core * root_core * (3.0 - 2.0 * root_core)
        tip_t = np.clip((v - (tip_start - 0.05)) / 0.26, 0.0, 1.0)
        tip_narrow = np.clip(1.0 - np.abs(s_loc) / np.maximum(1.0 - 0.62 * tip_t[:, None], 0.15), 0.0, 1.0)
        tip_core = (1.0 - tip_t[:, None] ** 1.25) * (tip_narrow ** 0.8)
        u_grid = np.linspace(0.0, 1.0, cw)
        grooves = 0.5 + 0.5 * np.cos(2.0 * np.pi * (n_sub * 2.0 * u_grid + rng.random()))
        base_a = core_boost * side_core[None, :] * root_core[:, None] * tip_core * (0.68 + 0.32 * grooves[None, :])
        col_a = np.clip(base_a, 0.0, 0.88)
        col_rgb[:] = 0.24 + 0.16 * grooves[None, :]  # rich dark crevice color under the outer sunlit strands!
        col_h = 0.25 * arch[None, :] * col_a

    # Sub-clump tip target centers for dramatic, separated pointed CK3 beard lock silhouettes
    if n_sub == 2:
        sub_cx = np.array([0.32, 0.68]) + rng.uniform(-0.04, 0.04, 2)
        sub_reach = np.array([0.968, 0.895]) if ci % 2 == 0 else np.array([0.895, 0.970])
    elif n_sub == 3:
        sub_cx = np.array([0.21, 0.51, 0.79]) + rng.uniform(-0.03, 0.03, 3)
        sub_reach = np.array([0.87, 0.975, 0.84]) if ci == 0 else np.array([0.91, 0.972, 0.86])
    else:
        sub_cx = np.array([0.18, 0.40, 0.62, 0.84]) + rng.uniform(-0.025, 0.025, 4)
        sub_reach = np.array([0.84, 0.970, 0.90, 0.82])
    sub_cx_px = margin + sub_cx * inner_w

    mac_ph = rng.uniform(0.0, 2.0 * np.pi)
    mac_freq = 1.05 if not is_moust else 0.70
    mac_wave = wave_amp * np.sin(2.0 * np.pi * mac_freq * v + mac_ph) * np.clip(v / 0.20, 0.0, 1.0)

    # First paint bold sculpted hair ribbons (screen-space readable locks!), then overlay fine silky sunlit top hairs
    for is_fine, count, base_w in ((False, n_rib, rib_w), (True, n_fine, fine_w)):
        depths = np.sort(rng.random(count))
        for d in depths:
            # Spread across width cleanly while naturally thinning at outer borders
            u_raw = np.clip(0.5 + rng.normal(0.0, 0.29), 0.04, 0.96)
            x0 = margin + u_raw * inner_w
            sub_i = int(np.argmin(np.abs(sub_cx_px - x0)))
            edge_dist = abs(u_raw - 0.5) * 2.0

            # Arched organic root start & deeply staggered pointed tips
            v_start = 0.014 + 0.14 * (rng.random() ** 1.2) + 0.11 * (edge_dist ** 1.35)
            max_end = min(0.980, sub_reach[sub_i] - 0.16 * (edge_dist ** 1.4))
            v_end = tip_start + (max_end - tip_start) * (0.22 + 0.78 * (rng.random() ** 0.72))
            v_end = max(v_start + 0.20, min(0.980, v_end))

            tip_pull = np.clip((v - 0.28) / 0.72, 0.0, 1.0) ** 1.35
            pull_k = (0.64 if not is_moust else 0.46) * (0.30 if (is_fine and rng.random() < 0.22) else 1.0)
            sway_k = sway * (1.25 if is_fine else 0.85)
            sway_curve = (
                rng.normal(0.0, sway_k) * np.sin(np.pi * (1.1 + 0.5 * rng.random()) * v + rng.uniform(0.0, 2.0 * np.pi))
                + rng.normal(0.0, sway_k * 0.35) * np.sin(np.pi * 2.4 * v + rng.uniform(0.0, 2.0 * np.pi))
            )
            x = x0 + mac_wave * (0.72 + 0.28 * d) + (sub_cx_px[sub_i] - x0) * pull_k * tip_pull + sway_curve * np.clip(v / 0.14, 0.0, 1.0)
            x = np.clip(x, margin * 0.55, cw - 1.0 - margin * 0.55)

            root_env = np.clip((v - v_start) / 0.09, 0.0, 1.0)
            root_env = root_env * root_env * (3.0 - 2.0 * root_env)
            tip_len = max(0.14, 0.32 * (v_end - v_start))
            tip_env = np.clip((v_end - v) / tip_len, 0.0, 1.0) ** 0.82
            along_env = root_env * tip_env

            # High-contrast silky CK3 strand lighting: cohesive lock depth + crisp sunlit crests (zero salt-and-pepper noise!)
            v_shade = 0.84 + 0.22 * np.sin(np.pi * np.clip((v - v_start) / max(v_end - v_start, 0.1), 0.0, 1.0))
            if is_fine:
                strand_tone = (0.58 + 0.40 * (d ** 0.78)) * rng.lognormal(0.0, 0.07)
            else:
                strand_tone = (0.30 + 0.66 * (d ** 0.88)) * rng.lognormal(0.0, 0.09)
            strand_tone *= 0.85 + 0.15 * (1.0 - edge_dist)
            tone_v = np.clip(strand_tone * v_shade, 0.20, 1.00)

            half_w = 0.5 * base_w * (0.28 + 0.72 * np.minimum(root_env, tip_env)) * rng.uniform(0.72, 1.28)
            span = int(np.ceil(base_w * 0.9)) + 1
            ok = along_env > 1e-3
            r_ok = rows[ok].astype(int)
            x_ok = x[ok]
            hw_ok = np.maximum(half_w[ok], 0.5)
            ae_ok = along_env[ok]
            tv_ok = tone_v[ok]
            h_base = (0.22 + 0.78 * d) * (0.35 + 0.65 * arch[np.clip(np.round(x_ok).astype(int), 0, cw - 1)])

            outer_a = (0.88 if ci < 3 else (0.74 if ci == 3 else 0.84)) * (0.84 if is_fine else 0.94)
            for k in range(-span, span + 1):
                c_idx = np.floor(x_ok).astype(int) + k
                inb = (c_idx >= 1) & (c_idx < cw - 1)
                if not inb.any():
                    continue
                ri = r_ok[inb]
                ci_x = c_idx[inb]
                dist = np.abs(ci_x - x_ok[inb]) / hw_ok[inb]
                prof = np.clip(1.0 - dist, 0.0, 1.0)
                # Cylindrical strand ridge: dark bevel at strand borders, bright specular core down strand center!
                ridge = 0.58 + 0.42 * (prof ** 0.65)
                a_hair = (prof ** 0.68) * ae_ok[inb] * outer_a
                lit = tv_ok[inb] * ridge
                prev_a = col_a[ri, ci_x]
                new_a = prev_a + (1.0 - prev_a) * a_hair
                blend_w = a_hair / np.maximum(new_a, 1e-4)
                col_rgb[ri, ci_x] = col_rgb[ri, ci_x] * (1.0 - blend_w) + lit * blend_w
                # Strong rounded strand height for crisp directional CK3 specular streaks!
                col_h[ri, ci_x] = col_h[ri, ci_x] * (1.0 - a_hair) + h_base[inb] * (0.30 + 0.70 * np.sqrt(prof)) * a_hair
                col_a[ri, ci_x] = new_a

    border_x = np.clip((np.minimum(xs, cw - 1.0 - xs) - 2.0) / max(margin - 2.0, 2.0), 0.0, 1.0)
    border_x = border_x * border_x * (3.0 - 2.0 * border_x)
    border_top = np.clip((v - 0.006) / 0.025, 0.0, 1.0)
    border_bot = np.clip((0.984 - v) / 0.022, 0.0, 1.0)
    col_a = np.clip(col_a * border_x[None, :] * border_top[:, None] * border_bot[:, None], 0.0, max_a)

    solid_m = col_a > 0.14
    col_mean = float(col_rgb[solid_m].mean()) if solid_m.any() else 0.62
    rgb_blur = np.asarray(
        Image.fromarray(np.round(np.clip(col_rgb, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(7.0)),
        dtype=np.float64,
    ) / 255.0
    rgb_clean = np.where(col_a > 0.08, col_rgb, np.clip(0.5 * rgb_blur + 0.5 * col_mean, 0.22, 0.85))

    rgb_acc[:, x_min:x_max] = rgb_clean
    alpha_acc[:, x_min:x_max] = col_a
    height_acc[:, x_min:x_max] = col_h
    clump_h[:, x_min:x_max] = arch[None, :] * np.clip(col_a / max(max_a, 0.1), 0.0, 1.0)

# Calibrate core mean brightness to 0.72 while keeping bold high-contrast strand readability (sd ~0.18-0.21!)
core_m = alpha_acc > 0.50
cur_mean = float(rgb_acc[core_m].mean()) if core_m.any() else 0.72
if cur_mean > 1e-4:
    rgb_acc = np.clip(rgb_acc * (0.72 / cur_mean), 0.12, 0.99)

rgb_u8 = np.round(rgb_acc * 255.0).astype(np.uint8)
a_u8 = np.round(np.clip(alpha_acc, 0.0, 1.0) * 255.0).astype(np.uint8)
im = Image.fromarray(np.dstack([rgb_u8, rgb_u8, rgb_u8, a_u8]), "RGBA")
if out.endswith(".webp"):
    im.save(out, "WEBP", quality=94, method=6, exact=True, alpha_quality=100)
else:
    im.save(out)

if out_n:
    # Crisp cylindrical strand normals + smooth column arch (strong gx for sunlit hair ridges, near-zero gy -> zero cork!)
    h_tot = 0.68 * height_acc + 0.32 * clump_h
    h_sm = np.asarray(
        Image.fromarray(np.round(np.clip(h_tot, 0.0, 1.0) * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.8)),
        dtype=np.float64,
    ) / 255.0
    gx = (np.roll(h_sm, -1, 1) - np.roll(h_sm, 1, 1)) * 2.65
    gy = (np.roll(h_sm, -1, 0) - np.roll(h_sm, 1, 0)) * 0.06
    n = np.dstack([-gx, gy, np.ones_like(h_sm)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    Image.fromarray(((n * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_n, "WEBP", quality=86, method=6)

for ci, (u0, u1, *_) in enumerate(COLUMNS):
    xm, xM = int(round(u0 * W)), int(round(u1 * W))
    sub_a = alpha_acc[:, xm:xM]
    print(f"  col {ci} [{u0:.2f}..{u1:.2f}]: mean_a={sub_a.mean():.3f} max_a={sub_a.max():.3f} core78={(sub_a >= 0.78).mean():.3f}")
print("lock atlas", out, im.size, "core_mean_rgb", round(float(rgb_acc[core_m].mean()), 3), "sd", round(float(rgb_acc[core_m].std()), 3))
