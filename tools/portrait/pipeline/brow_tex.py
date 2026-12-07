# Lush, natural, individually hair-stroked eyebrows aligned pixel-for-pixel to MakeHuman's eyebrow001 UV layout.
# Extracts the exact upper/lower eyebrow spine curve and thickness envelope from eyebrow001.webp so UV alignment
# on every morphed head is guaranteed, then renders hundreds of fine tapered curved eyebrow hairs plus a subtle
# soft under-hair dermal shadow veil so brows read cohesive and sculpted like CK3 (broad ~0.044 of face height)
# while revealing realistic micro-hairs up close.
# usage: python3 -I brow_tex.py eyebrow001.webp eyebrow1356.webp [size=1024]
import sys

import numpy as np
from PIL import Image, ImageFilter

src, out = sys.argv[1], sys.argv[2]
S = int(sys.argv[3]) if len(sys.argv) > 3 else 1024

ref = np.asarray(Image.open(src).convert("RGBA")).astype(np.float64) / 255.0
ref_a = ref[..., 3]
H0, W0 = ref_a.shape
scale = S / float(W0)
rng = np.random.default_rng(187)

cov = np.zeros((S, S), np.float64)
lum = np.full((S, S), 0.78, np.float64)


def draw_curve(pts_x, pts_y, w0, w1, alpha_peak, shade):
    """Anti-aliased tapered curved single eyebrow hair."""
    n = len(pts_x)
    for k in range(n - 1):
        t0 = k / max(1, n - 1)
        t1 = (k + 1) / max(1, n - 1)
        x0, y0 = pts_x[k], pts_y[k]
        x1, y1 = pts_x[k + 1], pts_y[k + 1]
        seg_len = max(1, int(np.hypot(x1 - x0, y1 - y0) * 2.5))
        for j in range(seg_len + 1):
            u = j / seg_len
            t = t0 + (t1 - t0) * u
            px = x0 + (x1 - x0) * u
            py = y0 + (y1 - y0) * u
            # Taper softly at root (first 15%) and sharply to fine tip (last 35%)
            taper = min(1.0, t / 0.14) * min(1.0, (1.0 - t) / 0.35) ** 0.75
            rad = (w0 * (1.0 - t) + w1 * t) * (0.45 + 0.55 * taper)
            a_here = alpha_peak * taper
            if a_here <= 0.005 or rad <= 0.2:
                continue
            ix0 = max(0, int(np.floor(px - rad - 1)))
            ix1 = min(S - 1, int(np.ceil(px + rad + 1)))
            iy0 = max(0, int(np.floor(py - rad - 1)))
            iy1 = min(S - 1, int(np.ceil(py + rad + 1)))
            xs = np.arange(ix0, ix1 + 1, dtype=np.float64)
            ys = np.arange(iy0, iy1 + 1, dtype=np.float64)
            dx = xs[None, :] - px
            dy = ys[:, None] - py
            dist = np.hypot(dx, dy)
            w = np.clip(1.0 - dist / (rad + 0.65), 0.0, 1.0)
            w = w * w * (3.0 - 2.0 * w) * a_here
            # Blend hair tone over existing strokes
            cur_c = cov[iy0 : iy1 + 1, ix0 : ix1 + 1]
            cur_l = lum[iy0 : iy1 + 1, ix0 : ix1 + 1]
            new_c = cur_c + (1.0 - cur_c) * w
            blend = np.where(new_c > 1e-6, w / np.maximum(new_c, 1e-6), 0.0)
            lum[iy0 : iy1 + 1, ix0 : ix1 + 1] = cur_l * (1.0 - blend) + shade * blend
            cov[iy0 : iy1 + 1, ix0 : ix1 + 1] = new_c


def extract_brow_spline(sub_a, y_offset):
    """Extracts smooth spine y(x) and natural thickness profile from MakeHuman's brow UV island."""
    cols = np.where((sub_a > 0.12).any(axis=0))[0]
    x0, x1 = int(cols.min()), int(cols.max())
    # Determine which end is the thicker inner head vs outer tail
    left_mass = sub_a[:, x0 : x0 + 60].sum()
    right_mass = sub_a[:, x1 - 60 : x1 + 1].sum()
    inner_left = left_mass >= right_mass
    xs_raw, yc_raw, hw_raw = [], [], []
    for x in range(x0, x1 + 1):
        col = sub_a[:, x]
        w = np.maximum(col - 0.05, 0.0)
        s = w.sum()
        if s > 0.3:
            ys = np.arange(sub_a.shape[0], dtype=np.float64)
            mean_y = (ys * w).sum() / s
            std_y = np.sqrt(((ys - mean_y) ** 2 * w).sum() / s)
            xs_raw.append(float(x))
            yc_raw.append(mean_y + y_offset)
            hw_raw.append(max(std_y * 1.6, 5.0))
    xs_arr = np.array(xs_raw)
    yc_arr = np.array(yc_raw)
    hw_arr = np.array(hw_raw)
    # Smooth spine with cubic polynomial fit for natural sculpted arch
    poly_y = np.poly1d(np.polyfit(xs_arr, yc_arr, 3))
    return x0, x1, inner_left, poly_y, float(np.percentile(hw_arr, 75))


# Paint top brow and mirror cleanly for exact anatomical symmetry on bottom brow
top_a = ref_a[: H0 // 2, :]
bot_a = ref_a[H0 // 2 :, :]
x0_t, x1_t, inner_left_t, poly_t, base_hw_t = extract_brow_spline(top_a, 0.0)
x0_b, x1_b, inner_left_b, poly_b, base_hw_b = extract_brow_spline(bot_a, H0 // 2)

for _idx, (x0, x1, inner_left, poly_y, base_hw) in enumerate(
    [(x0_t, x1_t, inner_left_t, poly_t, base_hw_t), (x0_b, x1_b, inner_left_b, poly_b, base_hw_b)]
):
    span = float(x1 - x0)
    # Trim the extreme thin MakeHuman tail streak by 8% so brow finishes cleanly without temple line
    eff_x0 = x0 if inner_left else x0 + 0.08 * span
    eff_x1 = x1 - 0.08 * span if inner_left else x1
    eff_span = eff_x1 - eff_x0
    dir_x = 1.0 if inner_left else -1.0

    # 1) Soft dermal under-veil along the sculpted brow core (keeps brow cohesive at game panel scale!)
    yy_g, xx_g = np.mgrid[0:S, 0:S].astype(np.float64)
    u_x = xx_g / scale
    s_pos = (u_x - eff_x0) / eff_span if inner_left else (eff_x1 - u_x) / eff_span
    in_x = (s_pos >= -0.02) & (s_pos <= 1.02)
    yc_map = poly_y(np.clip(u_x, x0, x1)) * scale
    # Natural CK3 brow width profile: full at head/body (s=0.05..0.62), smooth elegant taper into tail (s=0.62..1.0)
    s_c = np.clip(s_pos, 0.0, 1.0)
    width_env = np.where(
        s_c < 0.12,
        0.78 + 0.22 * (s_c / 0.12),
        np.where(s_c < 0.62, 1.0 - 0.10 * ((s_c - 0.12) / 0.50), 0.90 * ((1.0 - s_c) / 0.38) ** 0.72),
    )
    hw_px = base_hw * 1.00 * scale * np.maximum(width_env, 0.04)
    # Soft feather at inner head and outer tail
    end_fade = np.clip(s_pos / 0.10, 0.0, 1.0) * np.clip((1.0 - s_pos) / 0.16, 0.0, 1.0)
    dy_norm = (yy_g - yc_map) / np.maximum(hw_px, 1.0)
    veil = np.exp(-0.5 * (dy_norm / 0.54) ** 2) * end_fade * in_x * 0.30
    # Lightly modulate veil with directional micro-grain so it never looks airbrushed
    veil *= 0.85 + 0.30 * rng.random((S, S))
    veil_img = Image.fromarray((np.clip(veil, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.5))
    veil_s = np.asarray(veil_img).astype(np.float64) / 255.0
    cov = cov + (1.0 - cov) * veil_s

    # 2) Paint 1150 lush layered organic eyebrow hairs along natural anatomical growth flow
    n_hairs = 1150
    # Sort hairs from deep (darker under-layer) to top (brighter catch-light hairs)
    depths = np.sort(rng.random(n_hairs))
    for d in depths:
        # Concentrate hairs densely through inner head & body, tapering naturally to tail
        s = float(rng.beta(1.15, 1.35))
        s = np.clip(s, 0.01, 0.97)
        bx = eff_x0 + s * eff_span if inner_left else eff_x1 - s * eff_span
        by = float(poly_y(bx))
        # Local slope of brow arch
        dy_dx = float((poly_y(bx + 2.0 * dir_x) - poly_y(bx - 2.0 * dir_x)) / 4.0)
        # Local brow half-height in S pixels
        if s < 0.12:
            w_env = 0.78 + 0.22 * (s / 0.12)
        elif s < 0.62:
            w_env = 1.0 - 0.10 * ((s - 0.12) / 0.50)
        else:
            w_env = 0.90 * ((1.0 - s) / 0.38) ** 0.72
        hw_here = base_hw * 1.04 * scale * max(w_env, 0.08)

        # Vertical placement across brow height (-1 bottom edge .. +1 top edge)
        v_off = float(rng.normal(0.0, 0.44))
        v_off = np.clip(v_off, -1.05, 1.05)
        sx = bx * scale + rng.normal(0.0, 2.0)
        sy = by * scale + v_off * hw_here

        # Anatomical growth direction:
        # - Inner head (s < 0.18): hairs sweep steeply upward & slightly outward
        # - Body (0.18..0.65): lower hairs sweep up-out, upper hairs sweep down-out, converging along spine!
        # - Tail (s > 0.65): sleek outward & downward along arch tangent
        tangent_ang = np.arctan2(dy_dx, dir_x)
        if s < 0.18:
            # Steep upward-outward fan at the inner head
            fan = (1.0 - s / 0.18) * 0.95
            ang = tangent_ang - dir_x * fan + rng.normal(0.0, 0.12)
            hair_len = hw_here * rng.uniform(1.15, 1.85)
        else:
            # Convergent herringbone brow flow (lower hairs angle up, upper hairs angle down)
            converge = -v_off * 0.28 * (1.0 - 0.5 * s)
            ang = tangent_ang + dir_x * converge + rng.normal(0.0, 0.08)
            hair_len = hw_here * rng.uniform(1.45, 2.35) * (1.0 - 0.25 * s)

        # Gentle organic hair curvature
        curve = dir_x * rng.uniform(-0.18, 0.28) * (0.4 + 0.6 * s)
        ts = np.linspace(0.0, 1.0, 9)
        angs = ang + curve * (ts**1.4)
        step = hair_len / 8.0
        px = np.concatenate([[sx], sx + np.cumsum(np.cos(angs[:-1]) * step)])
        py = np.concatenate([[sy], sy + np.cumsum(np.sin(angs[:-1]) * step)])

        # Hair thickness, opacity and subtle depth shading
        w_root = rng.uniform(1.35, 2.35) * (1.0 - 0.20 * s)
        w_tip = w_root * 0.26
        head_fade = np.clip(s / 0.08, 0.42, 1.0)
        tail_fade = np.clip((1.0 - s) / 0.14, 0.32, 1.0)
        alpha_peak = rng.uniform(0.58, 0.92) * head_fade * tail_fade * (0.70 + 0.30 * d)
        shade = 0.58 + 0.34 * d + rng.normal(0.0, 0.03)
        draw_curve(px, py, w_root, w_tip, alpha_peak, float(np.clip(shade, 0.48, 0.95)))

# Soft premultiplication-safe RGB (keep neutral bright hair tone even outside alpha so mipmaps never get dark halos!)
rgb = np.clip(lum, 0.58, 0.94)
rgba = np.dstack([rgb, rgb, rgb, np.clip(cov, 0.0, 1.0)])
img = Image.fromarray((rgba * 255.0).round().astype(np.uint8), "RGBA")
img.save(out, "WEBP", quality=93, method=6, exact=True, alpha_quality=100)
print(out, img.size, "mean_a=", round(float(cov.mean()), 4), "max_a=", round(float(cov.max()), 3))
