# Procedural 2-layer physical eye, eyelash, and eyebrow texture builders for ICT-FaceKit.
import os

import numpy as np
from PIL import Image


def build_normal_from_height(height, strength=3.4):
    # Sobel tangent-space normal map (OpenGL +Y up: gy = -(h[y+1] - h[y-1]) -> green channel +Y up)
    h = height
    gx = (
        (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 2.0
        + (np.roll(np.roll(h, -1, 1), -1, 0) - np.roll(np.roll(h, 1, 1), -1, 0))
        + (np.roll(np.roll(h, -1, 1), 1, 0) - np.roll(np.roll(h, 1, 1), 1, 0))
    ) * (0.25 * strength)
    gy = (
        (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 2.0
        + (np.roll(np.roll(h, -1, 0), -1, 1) - np.roll(np.roll(h, 1, 0), -1, 1))
        + (np.roll(np.roll(h, -1, 0), 1, 1) - np.roll(np.roll(h, 1, 0), 1, 1))
    ) * (0.25 * strength)
    n = np.dstack([-gx, gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    return np.clip((n * 0.5 + 0.5) * 255.0, 0, 255).round().astype(np.uint8)


def build_eye_maps(out_dir):
    """Generates true 2-layer physical eye maps matched to ICT-FaceKit's exact Sclera & recessed Iris UV radii."""
    S = 1024
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float64)
    du = (xx + 0.5) / S - 0.5
    dv = (1.0 - (yy + 0.5) / S) - 0.5
    r = np.hypot(du, dv)
    ang = np.arctan2(dv, du)

    # --- 1) Inner recessed Iris stroma (`M_IrisLeft/Right`: pupil r < 0.091, iris r in [0.091..0.485]) ---
    rng = np.random.default_rng(7711)
    # Multi-frequency angular radial stroma fibers + wavy collarette + Fuchs crypt pits
    theta_bins = 720
    ang_idx = ((ang + np.pi) / (2.0 * np.pi) * theta_bins) % theta_bins

    def angular_noise(freq, sigma_a=1.0):
        raw = rng.normal(0.0, 1.0, (freq,))
        t_grid = np.linspace(0, freq, theta_bins, endpoint=False)
        i0 = np.floor(t_grid).astype(int) % freq
        i1 = (i0 + 1) % freq
        f = t_grid - np.floor(t_grid)
        f = f * f * (3.0 - 2.0 * f)
        arr = raw[i0] * (1 - f) + raw[i1] * f
        return arr[np.floor(ang_idx).astype(int) % theta_bins]

    # Normalized radial progress across iris ring (0 at pupil edge r=0.092 -> 1 at outer limbus r=0.475)
    t_r = np.clip((r - 0.092) / (0.475 - 0.092), 0.0, 1.0)
    # Wavy organic collarette ring around t_r ~ 0.34
    col_r = 0.34 + 0.045 * angular_noise(18) + 0.022 * angular_noise(42)
    collarette = np.exp(-(((t_r - col_r) / 0.065) ** 2))

    # Fine & medium radial stroma fibers (twisted slightly along radius for organic 3D depth)
    twist = 0.06 * np.sin(t_r * np.pi * 2.5 + angular_noise(12) * 2.0)
    ang_tw = ((ang + twist + np.pi) / (2.0 * np.pi) * theta_bins) % theta_bins
    f_fine = np.zeros_like(r)
    for freq, amp in [(96, 0.45), (192, 0.35), (360, 0.20)]:
        raw = rng.normal(0.0, 1.0, (freq,))
        g = np.linspace(0, freq, theta_bins, endpoint=False)
        i0 = np.floor(g).astype(int) % freq
        i1 = (i0 + 1) % freq
        fr = g - np.floor(g)
        fr = fr * fr * (3 - 2 * fr)
        arr = raw[i0] * (1 - fr) + raw[i1] * fr
        f_fine += amp * arr[np.floor(ang_tw).astype(int) % theta_bins]
    f_fine /= f_fine.std() + 1e-6

    # Concentric contraction furrows near outer iris + dark crypt pits near collarette
    furrows = 0.5 + 0.5 * np.sin(t_r * 38.0 + 1.5 * angular_noise(24))
    furrow_m = np.clip((t_r - 0.52) / 0.35, 0.0, 1.0) * (1.0 - np.clip((t_r - 0.88) / 0.12, 0.0, 1.0))
    crypts = np.clip(angular_noise(48) * np.exp(-(((t_r - (col_r + 0.08)) / 0.14) ** 2)), 0.0, 1.0)

    # Dark limbal outer ring + dark pupil interior
    limbus = np.clip((t_r - 0.78) / 0.22, 0.0, 1.0) ** 1.4
    pupil_edge = np.clip((r - 0.088) / 0.018, 0.0, 1.0)
    pupil_edge = pupil_edge * pupil_edge * (3.0 - 2.0 * pupil_edge)

    # Encode 3 clean semantic channels in `eye_iris.webp` for genetic tinting in WebGPU/TSL:
    #   R = Base iris fiber luminance (0 at pupil, rich bright stroma + bright collarette ridge -> dark limbus)
    #   G = Central heterochromia / warm amber-gold inner-ring mask (strongest inside & along collarette!)
    #   B = Fiber depth / specular height (for crisp concave normal + caustic catch)
    base_lum = np.clip(
        (0.56 + 0.18 * f_fine + 0.22 * collarette - 0.16 * crypts - 0.08 * furrows * furrow_m)
        * (1.0 - 0.76 * limbus)
        * pupil_edge,
        0.01,
        1.0,
    )
    hetero = np.clip(
        (np.clip(1.0 - t_r / 0.52, 0.0, 1.0) ** 1.2 + 0.45 * collarette) * (0.78 + 0.22 * f_fine) * pupil_edge,
        0.0,
        1.0,
    )
    iris_h = (
        np.clip(0.50 + 0.22 * f_fine + 0.24 * collarette - 0.22 * crypts - 0.12 * furrows * furrow_m, 0.0, 1.0)
        * pupil_edge
    )

    iris_u8 = np.clip(np.dstack([base_lum, hetero, iris_h]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(iris_u8, 'RGB').save(os.path.join(out_dir, 'eye_iris.webp'), 'WEBP', quality=94, method=6)
    iris_n = build_normal_from_height(iris_h, strength=4.8)
    Image.fromarray(iris_n, 'RGB').save(os.path.join(out_dir, 'eye_iris_n.webp'), 'WEBP', quality=90, method=6)

    # --- 2) Outer Cornea + Wet Sclera Shell (`M_ScleraLeft/Right`: clear cornea r < 0.115, limbus 0.115..0.132) ---
    scl_a = np.clip((r - 0.114) / (0.132 - 0.114), 0.0, 1.0)
    scl_a = scl_a * scl_a * (3.0 - 2.0 * scl_a)
    # Warm natural ivory sclera (never nuclear-white!) with delicate pink conjunctival blush & fine capillaries toward corners
    periph = np.clip((r - 0.145) / 0.22, 0.0, 1.0)
    # Subtle fine red capillaries along horizontal eye corners
    horiz = np.abs(np.cos(ang)) ** 2.2
    vein_n = np.clip(np.sin(ang * 26.0 + r * 42.0 + angular_noise(36) * 2.5), 0.0, 1.0) ** 8.0
    vein_m = vein_n * periph * (0.35 + 0.65 * horiz)
    # Subtle soft dark limbal ring shadow right at the sclera/cornea junction
    limbal_halo = np.exp(-(((r - 0.128) / 0.014) ** 2)) * 0.22

    sr = np.clip(0.86 - limbal_halo + 0.04 * periph - 0.02 * vein_m, 0.0, 1.0)
    sg = np.clip(0.83 - limbal_halo - 0.06 * periph * horiz - 0.18 * vein_m, 0.0, 1.0)
    sb = np.clip(0.80 - limbal_halo - 0.08 * periph * horiz - 0.22 * vein_m, 0.0, 1.0)
    scl_u8 = np.clip(np.dstack([sr, sg, sb, scl_a]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(scl_u8, 'RGBA').save(
        os.path.join(out_dir, 'eye_sclera.webp'), 'WEBP', quality=94, method=6, exact=True, alpha_quality=100
    )
    print('Packed 2-layer eye_iris, eye_iris_n, eye_sclera (1024px)', flush=True)


def build_eyelashes_map(out_dir, source_sheet=None):
    """Maps studio-grade curled eyelash hairs onto all 12 strips of ICT-FaceKit `M_EyeLashes`."""
    W, H = 1024, 1024
    strips = [
        (0.510, 0.988, 0.848, 0.988, True, True, 1.00),
        (0.510, 0.988, 0.682, 0.822, True, True, 0.90),
        (0.510, 0.988, 0.516, 0.656, True, True, 0.78),
        (0.510, 0.988, 0.346, 0.486, False, True, 0.52),
        (0.510, 0.988, 0.180, 0.320, False, True, 0.42),
        (0.510, 0.988, 0.014, 0.154, False, True, 0.34),
        (0.012, 0.490, 0.848, 0.988, True, False, 1.00),
        (0.012, 0.490, 0.682, 0.822, True, False, 0.90),
        (0.012, 0.490, 0.516, 0.656, True, False, 0.78),
        (0.012, 0.490, 0.346, 0.486, False, False, 0.52),
        (0.012, 0.490, 0.180, 0.320, False, False, 0.42),
        (0.012, 0.490, 0.014, 0.154, False, False, 0.34),
    ]
    alpha = np.zeros((H, W), dtype=np.float64)
    tone = np.full((H, W), 0.76, dtype=np.float64)
    if source_sheet and os.path.isfile(source_sheet):
        src = np.asarray(Image.open(source_sheet).convert('L'), dtype=np.float64) / 255.0
        # Bottom lash strip (y=442..717, x=48..1329), flipped vertically so roots sit at top (y_root) and tips curl down!
        lash_crop = np.clip((src[440:718, 46:1330][::-1, :] - 0.06) / 0.82, 0.0, 1.0) ** 0.78
        for u0, u1, v0, v1, is_up, is_left, strength in strips:
            x0, x1 = int(round(u0 * W)), int(round(u1 * W))
            y_root, y_tip = int(round((1.0 - v1) * H)), int(round((1.0 - v0) * H))
            sw, sh = max(16, x1 - x0), max(8, y_tip - y_root)
            patch = lash_crop if is_left else lash_crop[:, ::-1]
            im_p = Image.fromarray(np.clip(patch * 255.0, 0, 255).astype(np.uint8)).resize(
                (sw, sh), Image.Resampling.LANCZOS
            )
            arr_p = np.asarray(im_p, dtype=np.float64) / 255.0
            a_p = np.clip(arr_p * (1.25 if is_up else 0.72) * strength, 0.0, 1.0)
            alpha[y_root:y_tip, x0:x1] = np.maximum(alpha[y_root:y_tip, x0:x1], a_p)
            tone[y_root:y_tip, x0:x1] = 0.58 + 0.38 * arr_p
    else:
        rng = np.random.default_rng(4207)
        for u0, u1, v0, v1, is_up, is_left, strength in strips:
            x0, x1 = int(round(u0 * W)), int(round(u1 * W))
            y_root, y_tip = int(round((1.0 - v1) * H)), int(round((1.0 - v0) * H))
            sh, sw = max(8, y_tip - y_root), max(16, x1 - x0)
            for _ in range(int(90 * strength)):
                t_u = rng.uniform(0.04, 0.96)
                h_px = max(6, int(round(strength * np.sin(np.pi * t_u) ** 0.55 * sh)))
                ys = np.arange(h_px, dtype=np.float64)
                f = ys / max(h_px - 1.0, 1.0)
                cx = x0 + t_u * sw + (t_u - 0.5) * 0.035 * (1.0 if is_left else -1.0) * sw * (f**1.35)
                r_idx = y_root + ys.astype(int)
                ok = (r_idx >= 0) & (r_idx < H)
                for dx in range(-2, 3):
                    ci = np.clip(np.floor(cx[ok]).astype(int) + dx, x0, x1 - 1)
                    alpha[r_idx[ok], ci] = np.maximum(alpha[r_idx[ok], ci], (1.0 - f[ok]) * (0.9 if is_up else 0.6))

    rgb_u8 = np.clip(tone * 255.0, 0, 255).round().astype(np.uint8)
    a_u8 = np.clip(alpha * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(np.dstack([rgb_u8, rgb_u8, rgb_u8, a_u8]), 'RGBA').save(
        os.path.join(out_dir, 'eyelashes.webp'), 'WEBP', quality=94, method=6, exact=True, alpha_quality=100
    )
    print(f'Packed eyelashes.webp (1024px), mean_a={alpha.mean():.4f}', flush=True)


def build_eyebrows_map(out_dir, source_sheet=None):
    """Builds bold, crisp individual-hair CK3 eyebrows with a straightened centerline so the 3D ICT brow ridge
    and `sculpt_brow_slim` control masculine (straight/bold) vs feminine (softly arched) shape naturally!"""
    W, H = 1024, 512
    if source_sheet and os.path.isfile(source_sheet):
        from PIL import ImageFilter

        src = np.asarray(Image.open(source_sheet).convert('L'), dtype=np.float64) / 255.0
        # Top brow in source sheet: y=46..386, x=36..1348 (inner medial left -> tapered outer tail right!)
        brow_crop = src[46:386, 36:1348]
        bh, bw = brow_crop.shape
        # Un-warp the exaggerated upward arch in the source photo so hair fibers align cleanly along a natural horizontal brow bed!
        straight = np.zeros_like(brow_crop)
        y_idx = np.arange(bh, dtype=np.float64)
        for ix in range(bw):
            col = brow_crop[:, ix]
            w_c = np.clip(col - 0.12, 0.0, 1.0)
            if w_c.sum() > 2.0:
                cy = float((y_idx * w_c).sum() / w_c.sum())
                # Keep only a very subtle natural anatomical curve (15% of photo arch), centering around bh * 0.50!
                target_y = bh * (0.50 - 0.05 * np.sin(np.pi * ix / bw))
                shift = target_y - cy
                straight[:, ix] = np.interp(y_idx - shift, y_idx, col, left=0.0, right=0.0)

        im_b = Image.fromarray(np.clip(straight * 255.0, 0, 255).astype(np.uint8)).resize(
            (W - 32, int(H * 0.78)), Image.Resampling.LANCZOS
        )
        im_bold = im_b.filter(ImageFilter.MaxFilter(3))
        raw = np.zeros((H, W), dtype=np.float64)
        raw_bold = np.zeros((H, W), dtype=np.float64)
        y0 = (H - im_b.size[1]) // 2
        raw[y0 : y0 + im_b.size[1], 16 : W - 16] = np.asarray(im_b, dtype=np.float64) / 255.0
        raw_bold[y0 : y0 + im_b.size[1], 16 : W - 16] = np.asarray(im_bold, dtype=np.float64) / 255.0
        hairs = np.clip((0.48 * raw + 0.52 * raw_bold - 0.04) / 0.66, 0.0, 1.0) ** 0.62
        bed = (
            np.asarray(
                Image.fromarray(np.clip(hairs * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(11.0)),
                dtype=np.float64,
            )
            / 255.0
        )
        alpha = np.clip(hairs * 0.98 + np.clip(bed * 1.25, 0.0, 0.68) * (1.0 - hairs), 0.0, 0.98)
        tone = np.clip(0.30 + 0.64 * hairs, 0.24, 0.96)
    else:
        alpha = np.zeros((H, W), dtype=np.float64)
        tone = np.full((H, W), 0.72, dtype=np.float64)
    rgb_u8 = np.clip(tone * 255.0, 0, 255).round().astype(np.uint8)
    a_u8 = np.clip(alpha * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(np.dstack([rgb_u8, rgb_u8, rgb_u8, a_u8]), 'RGBA').save(
        os.path.join(out_dir, 'eyebrows.webp'), 'WEBP', quality=94, method=6, exact=True, alpha_quality=100
    )
    print(f'Packed eyebrows.webp (1024x512, straightened studio hairs), mean_a={alpha.mean():.4f}', flush=True)
