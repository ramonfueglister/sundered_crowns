# (V2 Gate 1) Packs Blender Cycles 4K-source photogrammetry skin bakes + true 2-layer physical eye maps +
# 3D eyelash & eyebrow alpha sheets into `public/portrait_v2/tex/` for ICT-FaceKit (MIT).
# Completely isolated from V1 MakeHuman assets.
#
# Usage: python3 -I tools/portrait_v2/pack_ict_textures.py <ict_dir> <bake_dir> <out_tex_dir>
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def load_gray(path, size):
    im = Image.open(path).convert("L")
    if im.size != (size, size):
        im = im.resize((size, size), Image.BICUBIC)
    return np.asarray(im, dtype=np.float64) / 255.0


def load_rgb(path, size):
    im = Image.open(path).convert("RGB")
    if im.size != (size, size):
        im = im.resize((size, size), Image.BICUBIC)
    return np.asarray(im, dtype=np.float64) / 255.0


def load_face_landmark_uvs(ict_dir):
    fx = os.path.join(ict_dir, "FaceXModel")
    vts = []
    v_to_uv = {}
    cur = ""
    with open(os.path.join(fx, "generic_neutral_mesh.obj")) as f:
        for ln in f:
            if ln.startswith("vt "):
                vts.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith("usemtl "):
                cur = ln.split()[1]
            elif ln.startswith("f ") and cur == "M_Face":
                for tok in ln.split()[1:]:
                    p = tok.split("/")
                    v_to_uv[int(p[0]) - 1] = vts[int(p[1]) - 1]
    with open(os.path.join(fx, "vertex_indices.json")) as f:
        lm = json.load(f)["idx_to_landmark_verts"]
    return {i: v_to_uv[lm[i]] for i in range(len(lm)) if lm[i] in v_to_uv}


def catmull_rom_closed(pts, samples_per_seg=12):
    """Smooth closed periodic Catmull-Rom spline through landmark UV points (eliminates polygonal corners!)."""
    p = np.asarray(pts, dtype=np.float64)
    n = len(p)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = p[(i - 1) % n], p[i], p[(i + 1) % n], p[(i + 2) % n]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            q = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append((float(q[0]), float(q[1])))
    return out


def poly_mask(res, uv_pts, blur_px=12.0, smooth_spline=False):
    im = Image.new("L", (res, res), 0)
    dr = ImageDraw.Draw(im)
    seq = catmull_rom_closed(uv_pts, 12) if smooth_spline and len(uv_pts) >= 4 else uv_pts
    pts = [(u * res, (1.0 - v) * res) for u, v in seq]
    dr.polygon(pts, fill=255)
    if blur_px > 0:
        im = im.filter(ImageFilter.GaussianBlur(blur_px))
    return np.asarray(im, dtype=np.float64) / 255.0


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def make_value_noise(res, grid, seed):
    rng = np.random.default_rng(seed)
    raw = rng.normal(0.0, 1.0, (grid, grid)).astype(np.float32)
    im = Image.fromarray(raw, "F").resize((res, res), Image.BICUBIC)
    arr = np.asarray(im, dtype=np.float64)
    return arr / (arr.std() + 1e-6)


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


def pack_skin_tile(bake_dir, out_dir, prefix, res, lm_uv=None):
    alb_hp = load_rgb(os.path.join(bake_dir, f"lps_{prefix}_albedo_hp.png"), res)
    pore = load_gray(os.path.join(bake_dir, f"lps_{prefix}_pore_height.png"), res)
    spec = load_gray(os.path.join(bake_dir, f"lps_{prefix}_spec_hp.png"), res)
    ao = load_gray(os.path.join(bake_dir, f"ict_{prefix}_ao.png"), res)
    thick = load_gray(os.path.join(bake_dir, f"ict_{prefix}_thickness.png"), res)

    # 1) Neutral-calibrated micro-albedo + subtle anatomical color zoning (face only!)
    # Base neutral gray = 0.86 so tinting with skin melanin/hemoglobin in TSL works cleanly across ALL skin tones!
    alb = np.full((res, res, 3), 0.86, dtype=np.float64)
    # Mix real 4K Lee Perry-Smith capillary micro-chrominance (centered at 0.5)
    alb *= np.clip(1.0 + (alb_hp - 0.5) * 0.42, 0.72, 1.24)

    rough = np.full((res, res), 0.48, dtype=np.float64)
    # Modulate roughness by real 4K Lee Perry-Smith sebum breakup
    rough -= (spec - 0.5) * 0.24

    # Real pore height + fine vertical lip lines on M_Face; gently clamp single-pixel bake spikes on steep UV seams
    h_blur = np.asarray(
        Image.fromarray(np.clip(pore * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.4)),
        dtype=np.float64,
    ) / 255.0
    h_map = h_blur + np.clip(pore - h_blur, -0.14, 0.14)

    if prefix == "face" and lm_uv is not None:
        yy, xx = np.mgrid[0:res, 0:res].astype(np.float64)
        u = xx / res
        v = 1.0 - yy / res

        # Smooth periodic Catmull-Rom vermilion lip mask from ICT iBUG-68 [48..59]: crisp Cupid's bow, zero blurry halo!
        lip_pts = [lm_uv[i] for i in range(48, 60) if i in lm_uv]
        lip_m = poly_mask(res, lip_pts, blur_px=res * 0.0042, smooth_spline=True)
        lip_inner_pts = [lm_uv[i] for i in range(60, 68) if i in lm_uv]
        lip_in = poly_mask(res, lip_inner_pts, blur_px=res * 0.0050, smooth_spline=True)

        # Regional anatomical color zones (3-zone painterly human complexion: golden forehead, rosy cheeks/nose, cooler lower jaw):
        cheek_r = np.exp(-(((u - 0.27) / 0.13) ** 2 + ((v - 0.56) / 0.11) ** 2))
        cheek_l = np.exp(-(((u - 0.73) / 0.13) ** 2 + ((v - 0.56) / 0.11) ** 2))
        nose_tip = np.exp(-(((u - 0.50) / 0.070) ** 2 + ((v - 0.58) / 0.055) ** 2))
        ear_l = np.exp(-(((u - 0.94) / 0.07) ** 2 + ((v - 0.62) / 0.12) ** 2))
        ear_r = np.exp(-(((u - 0.06) / 0.07) ** 2 + ((v - 0.62) / 0.12) ** 2))
        warm_zone = np.clip(0.55 * (cheek_r + cheek_l) + 0.45 * nose_tip + 0.40 * (ear_l + ear_r), 0.0, 1.0)
        alb[..., 0] *= 1.0 + 0.045 * warm_zone
        alb[..., 1] *= 1.0 - 0.028 * warm_zone
        alb[..., 2] *= 1.0 - 0.046 * warm_zone

        # Slightly warmer golden-ochre forehead
        fhead = np.exp(-(((u - 0.50) / 0.26) ** 2 + ((v - 0.89) / 0.09) ** 2))
        alb[..., 0] *= 1.0 + 0.018 * fhead
        alb[..., 1] *= 1.0 + 0.014 * fhead
        alb[..., 2] *= 1.0 - 0.018 * fhead

        # Subtle cool olive/blue undertone along lower chin/jaw (classic 3-zone human skin realism)
        jaw_cool = np.exp(-(((u - 0.50) / 0.28) ** 2 + ((v - 0.30) / 0.11) ** 2)) * (1.0 - lip_m)
        alb[..., 0] *= 1.0 - 0.018 * jaw_cool
        alb[..., 1] *= 1.0 - 0.006 * jaw_cool
        alb[..., 2] *= 1.0 + 0.010 * jaw_cool

        # Subtle biological thin-skin violet/cool shadow in lower eye socket & inner canthus
        ue_r = np.exp(-(((u - 0.36) / 0.062) ** 2 + ((v - 0.684) / 0.026) ** 2))
        ue_l = np.exp(-(((u - 0.64) / 0.062) ** 2 + ((v - 0.684) / 0.026) ** 2))
        ue = np.clip(ue_r + ue_l, 0.0, 1.0)
        alb[..., 0] *= 1.0 - 0.052 * ue
        alb[..., 1] *= 1.0 - 0.065 * ue
        alb[..., 2] *= 1.0 - 0.038 * ue

        # Subtle eyelid lash-line shadow framing both eyes cleanly
        eye_r_pts = [lm_uv[i] for i in range(36, 42) if i in lm_uv]
        eye_l_pts = [lm_uv[i] for i in range(42, 48) if i in lm_uv]
        eye_rim = np.clip(
            poly_mask(res, eye_r_pts, blur_px=res * 0.0065, smooth_spline=True)
            + poly_mask(res, eye_l_pts, blur_px=res * 0.0065, smooth_spline=True),
            0.0,
            1.0,
        )
        alb *= 1.0 - 0.13 * eye_rim[..., None]

        # True geometry-driven nostril interior darkening (ONLY inside Cycles AO cavity, zero smudge on outer nostril wings!)
        nose_box = np.exp(-(((u - 0.50) / 0.085) ** 2 + ((v - 0.558) / 0.024) ** 2))
        nostril_cav = nose_box * (1.0 - smoothstep(0.14, 0.42, ao))
        alb *= 1.0 - 0.32 * nostril_cav[..., None]
        # Damp steep UV-pinch pore normal spikes inside deep nostril cavities and ear creases -> eliminates shiny nostril rim!
        crevice_damp = np.clip(nostril_cav * 0.92 + (1.0 - smoothstep(0.10, 0.34, ao)) * 0.65, 0.0, 0.95)
        h_map = h_map * (1.0 - crevice_damp) + 0.5 * crevice_damp
        # Also gently soften pore amplitude right around the alar wings so grazing light stays velvety smooth
        alar_wings = (
            np.exp(-(((u - 0.435) / 0.032) ** 2 + ((v - 0.555) / 0.025) ** 2))
            + np.exp(-(((u - 0.565) / 0.032) ** 2 + ((v - 0.555) / 0.025) ** 2))
        )
        h_map = h_map * (1.0 - 0.45 * np.clip(alar_wings, 0.0, 1.0)) + h_blur * (0.45 * np.clip(alar_wings, 0.0, 1.0))

        # Natural vermilion lip coloring (stored cleanly so dark-skin melanin attenuation can scale it in TSL!)
        lip_u_mask = lip_m * np.clip((v - 0.436) / 0.018, 0.0, 1.0)
        lip_tint = np.stack([
            1.0 - 0.08 * lip_m - 0.06 * lip_u_mask - 0.16 * lip_in,
            1.0 - 0.31 * lip_m - 0.08 * lip_u_mask - 0.20 * lip_in,
            1.0 - 0.35 * lip_m - 0.08 * lip_u_mask - 0.20 * lip_in,
        ], axis=-1)
        alb *= lip_tint

        # Natural glossy T-zone & moist lower lip roughness variation (matte inside nostril cavities!)
        tzone = np.clip(
            0.60 * np.exp(-(((u - 0.50) / 0.12) ** 2 + ((v - 0.86) / 0.08) ** 2))
            + 0.72 * np.exp(-(((u - 0.50) / 0.055) ** 2 + ((v - 0.62) / 0.09) ** 2))
            + 0.40 * np.exp(-(((u - 0.50) / 0.09) ** 2 + ((v - 0.27) / 0.06) ** 2)),
            0.0,
            1.0,
        )
        rough -= 0.085 * tzone
        rough = rough * (1.0 - lip_m) + 0.32 * lip_m
        rough = rough * (1.0 - nostril_cav) + 0.84 * nostril_cav

        # Crisp vertical fine lip creases blended into pore height map on lip area
        rng_l = np.random.default_rng(2026)
        raw_v = rng_l.normal(0.0, 1.0, (res // 32, res // 2)).astype(np.float32)
        lip_lines = np.asarray(Image.fromarray(raw_v, "F").resize((res, res), Image.BICUBIC), dtype=np.float64)
        lip_lines /= lip_lines.std() + 1e-6
        h_map = h_map * (1.0 - 0.65 * lip_m) + (0.5 + 0.10 * lip_lines) * (0.65 * lip_m)

        # Boost SSS thickness cleanly on ears, nose tip, eyelids, lips so backlight glows naturally
        thick = np.clip(thick * 0.72 + 0.28 * np.clip(ear_l + ear_r + nose_tip * 0.8 + lip_m * 0.7, 0.0, 1.0), 0.12, 0.96)

    # Calibrate Cavity AO: gentle natural crevice depth [0.58 .. 1.0] (never muddy/black!)
    ao_clean = np.clip(0.54 + 0.46 * (ao ** 0.85), 0.45, 1.0)
    # Velvety living skin roughness: matte cheeks/jaw (~0.56-0.66), subtly oilier T-zone & moist lips (~0.36-0.44)
    rough_clean = np.clip(rough + 0.08, 0.34, 0.72)
    thick_clean = np.clip(thick, 0.12, 0.96)

    # Save packed WebP maps
    alb_u8 = np.clip(alb * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(alb_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_albedo.webp"), "WEBP", quality=92, method=6)

    nrm_u8 = build_normal_from_height(h_map, strength=3.8 if prefix == "face" else 2.4)
    Image.fromarray(nrm_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_normal.webp"), "WEBP", quality=90, method=6)

    if prefix == "face" and lm_uv is not None:
        # Generate rich anatomical age-wrinkle normal map + aligned 1024px `face_detail.webp` (RGBA):
        #   R = follicle-stippled male beard/stubble zone mask
        #   G = organic freckles, capillary mottling & elder sun-spot mask
        #   B = living vascular blush mask (cheeks, nose bridge, ears, chin)
        #   A = deep wrinkle cavity shadow aligned 1:1 with `face_wrinkle_normal.webp`
        # Organic low-frequency coordinate warp so NO wrinkle ever looks like a straight ruler or geometric starburst!
        warp_u = make_value_noise(res, 24, 5501) * 0.0055
        warp_v = make_value_noise(res, 24, 5502) * 0.0050
        uw = u + warp_u
        vw = v + warp_v
        w_h = np.zeros((res, res), dtype=np.float64)
        # 1) Organic curved horizontal forehead creases (irregular depth & soft natural wave)
        fh_mod = 0.65 + 0.35 * np.clip(0.5 + 0.4 * make_value_noise(res, 18, 5503), 0.0, 1.0)
        fh_env = np.exp(-(((uw - 0.50) / 0.21) ** 2)) * np.exp(-(((vw - 0.885) / 0.048) ** 2)) * fh_mod
        fh_wave = np.sin((vw - 0.84 + 0.011 * np.cos((uw - 0.5) * 13.0)) * 2.0 * np.pi * 20.0)
        w_h -= (np.clip(fh_wave, 0.0, 1.0) ** 2.2) * fh_env * 0.28
        # 2) Subtle glabella vertical frown creases between brows
        glab = (np.exp(-(((uw - 0.486) / 0.0068) ** 2)) + np.exp(-(((uw - 0.514) / 0.0068) ** 2))) * np.exp(-(((vw - 0.794) / 0.028) ** 2))
        w_h -= glab * 0.34
        # 3) Soft organic crow's feet fanning gently from outer eye corners (warped + softly tapered, never spiky!)
        for sign, cx in [(-1.0, 0.295), (1.0, 0.705)]:
            du = (uw - cx) * sign
            dv = vw - 0.714
            rad = np.hypot(du, dv)
            ang_c = np.arctan2(dv, np.maximum(du, 1e-4))
            cf_env = smoothstep(0.006, 0.022, du) * np.exp(-((rad - 0.036) / 0.028) ** 2) * np.exp(-((ang_c / 0.58) ** 2))
            cf_lines = np.clip(np.cos(ang_c * 9.5 + 0.4 * sign), 0.0, 1.0) ** 2.6
            w_h -= cf_lines * cf_env * 0.30
        # 4) Under-eye tear-trough arc & delicate lower-lid creases
        for cx in (0.355, 0.645):
            du = uw - cx
            dv = vw - (0.680 + 0.09 * du * du)
            ue_env = np.exp(-((du / 0.058) ** 2)) * np.exp(-((dv / 0.019) ** 2))
            w_h -= (0.65 + 0.35 * np.clip(np.cos(dv * 260.0), 0.0, 1.0)) * ue_env * 0.32
        # 5) Natural soft nasolabial folds sweeping smoothly from nostril wings down beside mouth corners
        for sign in (-1.0, 1.0):
            t_nl = np.clip((0.555 - vw) / 0.165, 0.0, 1.0)
            u_fold = 0.50 + sign * (0.068 + 0.058 * (t_nl ** 0.85))
            nl_env = np.exp(-(((uw - u_fold) / 0.0135) ** 2)) * (np.maximum(np.sin(np.pi * t_nl), 0.0) ** 0.75)
            w_h -= nl_env * 0.46
        # 6) Subtle marionette folds below mouth corners
        for sign in (-1.0, 1.0):
            t_m = np.clip((0.435 - vw) / 0.120, 0.0, 1.0)
            u_m = 0.50 + sign * (0.116 + 0.020 * t_m)
            m_env = np.exp(-(((uw - u_m) / 0.0115) ** 2)) * (np.maximum(np.sin(np.pi * t_m), 0.0) ** 0.8)
            w_h -= m_env * 0.32
        # 7) Gentle warped neck skin creases (subtle & organic, never ruler-straight!)
        neck_env = np.exp(-(((uw - 0.50) / 0.32) ** 2)) * np.exp(-(((vw - 0.13) / 0.055) ** 2))
        w_h -= (np.clip(np.sin((vw - 0.06) * 2.0 * np.pi * 16.0), 0.0, 1.0) ** 2.2) * neck_env * 0.16

        # Smooth gently so wrinkles read like living folded skin, never sharp scratches
        w_sm = np.asarray(
            Image.fromarray(np.clip((w_h * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3.2)),
            dtype=np.float64,
        ) / 255.0
        wrinkle_n = build_normal_from_height(h_map * 0.60 + w_sm * 0.88, strength=4.6)
        Image.fromarray(wrinkle_n, "RGB").save(os.path.join(out_dir, "face_wrinkle_normal.webp"), "WEBP", quality=90, method=6)

        # Build 1024px `face_detail.webp` (RGBA with A in [0.65..1.0] so RGB NEVER suffers zero-alpha compression loss!)
        D = 1024
        dy, dx = np.mgrid[0:D, 0:D].astype(np.float64)
        du_g = dx / D
        dv_g = 1.0 - dy / D

        # Channel R: Male 5-o'clock beard/stubble zone (sideburns -> lower cheeks -> jaw -> chin -> mustache)
        beard_poly = [
            (0.145, 0.640),
            (0.200, 0.515),
            (0.310, 0.460),
            (0.382, 0.448),
            (0.422, 0.528),
            (0.500, 0.533),
            (0.578, 0.528),
            (0.618, 0.448),
            (0.690, 0.460),
            (0.800, 0.515),
            (0.855, 0.640),
            (0.835, 0.330),
            (0.745, 0.215),
            (0.500, 0.185),
            (0.255, 0.215),
            (0.165, 0.330),
        ]
        beard_base = poly_mask(D, beard_poly, blur_px=D * 0.022, smooth_spline=True)
        lip_d = poly_mask(D, lip_pts, blur_px=D * 0.008, smooth_spline=True)
        soul_cut = (
            np.exp(-(((du_g - 0.435) / 0.030) ** 2 + ((dv_g - 0.355) / 0.024) ** 2))
            + np.exp(-(((du_g - 0.565) / 0.030) ** 2 + ((dv_g - 0.355) / 0.024) ** 2))
        )
        foll_hi = make_value_noise(D, 360, 9101)
        foll_mid = make_value_noise(D, 140, 9102)
        foll_dots = np.clip(0.52 + 0.34 * foll_hi + 0.16 * foll_mid, 0.0, 1.0)
        stubble_r = np.clip(beard_base * (1.0 - 0.96 * lip_d) * (1.0 - 0.58 * np.clip(soul_cut, 0.0, 1.0)) * foll_dots, 0.0, 1.0)

        # Channel G: Organic medieval skin mottling, freckles & age spots
        n_freck = make_value_noise(D, 240, 3301)
        n_mottle = make_value_noise(D, 64, 3302)
        n_spots = make_value_noise(D, 120, 3303)
        freck_zone = np.clip(
            np.exp(-(((du_g - 0.50) / 0.24) ** 2 + ((dv_g - 0.60) / 0.13) ** 2))
            + 0.72 * np.exp(-(((du_g - 0.50) / 0.28) ** 2 + ((dv_g - 0.87) / 0.09) ** 2))
            + 0.65 * np.exp(-(((du_g - 0.24) / 0.11) ** 2 + ((dv_g - 0.68) / 0.14) ** 2))
            + 0.65 * np.exp(-(((du_g - 0.76) / 0.11) ** 2 + ((dv_g - 0.68) / 0.14) ** 2)),
            0.0,
            1.0,
        ) * (1.0 - lip_d)
        freck_dots = np.clip((n_freck - 0.75) * 1.15, 0.0, 1.0) ** 1.4
        age_spots = np.clip((n_spots - 0.95) * 1.25, 0.0, 1.0) ** 1.3 * 0.65
        mottle_soft = np.clip(0.5 + 0.28 * n_mottle, 0.0, 1.0) * 0.35
        imperf_g = np.clip((freck_dots * 0.75 + age_spots + mottle_soft) * freck_zone, 0.0, 1.0)

        # Channel B: Living vascular cheek/nose/ear/chin rosiness
        blush_b = np.clip(
            0.85 * np.exp(-(((du_g - 0.28) / 0.12) ** 2 + ((dv_g - 0.57) / 0.095) ** 2))
            + 0.85 * np.exp(-(((du_g - 0.72) / 0.12) ** 2 + ((dv_g - 0.57) / 0.095) ** 2))
            + 0.62 * np.exp(-(((du_g - 0.50) / 0.068) ** 2 + ((dv_g - 0.585) / 0.055) ** 2))
            + 0.35 * np.exp(-(((du_g - 0.50) / 0.09) ** 2 + ((dv_g - 0.285) / 0.045) ** 2))
            + 0.55 * np.exp(-(((du_g - 0.06) / 0.06) ** 2 + ((dv_g - 0.62) / 0.10) ** 2))
            + 0.55 * np.exp(-(((du_g - 0.94) / 0.06) ** 2 + ((dv_g - 0.62) / 0.10) ** 2)),
            0.0,
            1.0,
        ) * (1.0 - lip_d)

        # Channel A: Wrinkle cavity AO multiplier in [0.68..1.0] (1.0 = smooth skin, 0.68 = deep crease shadow; never zero!)
        w_cav_full = np.clip(-w_h * 1.65, 0.0, 1.0)
        w_cav_im = Image.fromarray(np.clip(w_cav_full * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3.4))
        w_cav_norm = np.asarray(w_cav_im.resize((D, D), Image.BICUBIC), dtype=np.float64) / 255.0
        w_ao_a = np.clip(1.0 - 0.32 * w_cav_norm, 0.68, 1.0)

        detail_u8 = np.clip(np.dstack([stubble_r, imperf_g, blush_b, w_ao_a]) * 255.0, 0, 255).round().astype(np.uint8)
        Image.fromarray(detail_u8, "RGBA").save(
            os.path.join(out_dir, "face_detail.webp"), "WEBP", quality=94, method=6, exact=True, alpha_quality=100
        )
        print("Packed face_wrinkle_normal.webp (2048px) + face_detail.webp (1024px RGBA, A in [0.68..1.0])", flush=True)

    orm_u8 = np.clip(np.dstack([ao_clean, rough_clean, thick_clean]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(orm_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_orm_sss.webp"), "WEBP", quality=92, method=6)
    print(f"Packed {prefix} ({res}px): mean_alb={alb.mean():.3f} rough=[{rough_clean.min():.2f},{rough_clean.max():.2f}] ao_min={ao_clean.min():.2f}", flush=True)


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
    collarette = np.exp(-((t_r - col_r) / 0.065) ** 2)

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
    crypts = np.clip(angular_noise(48) * np.exp(-((t_r - (col_r + 0.08)) / 0.14) ** 2), 0.0, 1.0)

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
    iris_h = np.clip(0.50 + 0.22 * f_fine + 0.24 * collarette - 0.22 * crypts - 0.12 * furrows * furrow_m, 0.0, 1.0) * pupil_edge

    iris_u8 = np.clip(np.dstack([base_lum, hetero, iris_h]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(iris_u8, "RGB").save(os.path.join(out_dir, "eye_iris.webp"), "WEBP", quality=94, method=6)
    iris_n = build_normal_from_height(iris_h, strength=4.8)
    Image.fromarray(iris_n, "RGB").save(os.path.join(out_dir, "eye_iris_n.webp"), "WEBP", quality=90, method=6)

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
    limbal_halo = np.exp(-((r - 0.128) / 0.014) ** 2) * 0.22

    sr = np.clip(0.86 - limbal_halo + 0.04 * periph - 0.02 * vein_m, 0.0, 1.0)
    sg = np.clip(0.83 - limbal_halo - 0.06 * periph * horiz - 0.18 * vein_m, 0.0, 1.0)
    sb = np.clip(0.80 - limbal_halo - 0.08 * periph * horiz - 0.22 * vein_m, 0.0, 1.0)
    scl_u8 = np.clip(np.dstack([sr, sg, sb, scl_a]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(scl_u8, "RGBA").save(os.path.join(out_dir, "eye_sclera.webp"), "WEBP", quality=94, method=6, exact=True, alpha_quality=100)
    print("Packed 2-layer eye_iris, eye_iris_n, eye_sclera (1024px)", flush=True)


def build_eyelashes_map(out_dir):
    """Paints delicate, curled, varied-length 3D eyelash hairs onto all 12 strips of ICT-FaceKit `M_EyeLashes`."""
    W, H = 1024, 1024
    # Verified 12 strip bounds (u_loc = u - 6.0, v in OpenGL bottom-up -> img_y = 1 - v):
    # Top of each strip (v_max) = eyelid root; bottom (v_min) = curled tip!
    strips = [
        # (u0, u1, v0, v1, is_upper, is_left_eye, density, length_scale)
        # Left eye (u in 0.510..0.988): upper 3 layers, lower 3 layers
        (0.510, 0.988, 0.848, 0.988, True, True, 85, 0.92),
        (0.510, 0.988, 0.682, 0.822, True, True, 75, 0.82),
        (0.510, 0.988, 0.516, 0.656, True, True, 65, 0.72),
        (0.510, 0.988, 0.346, 0.486, False, True, 44, 0.52),
        (0.510, 0.988, 0.180, 0.320, False, True, 36, 0.44),
        (0.510, 0.988, 0.014, 0.154, False, True, 30, 0.38),
        # Right eye (u in 0.012..0.490): upper 3 layers, lower 3 layers
        (0.012, 0.490, 0.848, 0.988, True, False, 85, 0.92),
        (0.012, 0.490, 0.682, 0.822, True, False, 75, 0.82),
        (0.012, 0.490, 0.516, 0.656, True, False, 65, 0.72),
        (0.012, 0.490, 0.346, 0.486, False, False, 44, 0.52),
        (0.012, 0.490, 0.180, 0.320, False, False, 36, 0.44),
        (0.012, 0.490, 0.014, 0.154, False, False, 30, 0.38),
    ]
    alpha = np.zeros((H, W), dtype=np.float64)
    tone = np.full((H, W), 0.72, dtype=np.float64)
    rng = np.random.default_rng(4207)

    for u0, u1, v0, v1, is_up, is_left, count, lscale in strips:
        x0, x1 = int(round(u0 * W)), int(round(u1 * W))
        # Image row 0 = v=1.0 (top); strip root is at v1 (top row y_root), tip is toward v0 (bottom row y_tip)
        y_root = int(round((1.0 - v1) * H))
        y_tip = int(round((1.0 - v0) * H))
        sh = max(8, y_tip - y_root)
        sw = max(16, x1 - x0)

        # Clump centers for natural grouped lash tips
        n_clumps = max(10, count // 5)
        clump_u = np.linspace(0.06, 0.94, n_clumps) + rng.uniform(-0.02, 0.02, n_clumps)

        for _ in range(count):
            t_u = rng.uniform(0.04, 0.96)
            # Shorter lashes near inner/outer corners, lush full lashes toward mid-outer lid
            corner_env = np.sin(np.pi * t_u) ** 0.55
            len_f = lscale * corner_env * rng.uniform(0.55, 1.05)
            h_px = max(6, int(round(len_f * sh)))

            # Pull tips slightly toward nearest clump center + outward fan sweep
            near_c = clump_u[int(np.argmin(np.abs(clump_u - t_u)))]
            fan = (t_u - 0.5) * 0.035 * (1.0 if is_left else -1.0)
            xs_base = x0 + t_u * sw
            x_tip_off = (near_c - t_u) * sw * 0.42 + fan * sw + rng.normal(0.0, 2.2)

            base_w = (2.2 if is_up else 1.55) * rng.uniform(0.72, 1.25)
            h_tone = rng.uniform(0.55, 0.95)
            h_alpha = (0.88 if is_up else 0.62) * rng.uniform(0.75, 1.0)

            ys = np.arange(h_px, dtype=np.float64)
            f = ys / max(h_px - 1.0, 1.0)
            curve_x = xs_base + x_tip_off * (f ** 1.35)
            half_w = base_w * (1.0 - 0.88 * (f ** 0.85))
            root_fade = np.clip(f / 0.12, 0.0, 1.0)
            tip_fade = np.clip((1.0 - f) / 0.28, 0.0, 1.0) ** 0.8
            a_along = h_alpha * root_fade * tip_fade

            r_idx = y_root + ys.astype(int)
            ok = (r_idx >= 0) & (r_idx < H)
            for dx in range(-4, 5):
                c_idx = np.floor(curve_x[ok]).astype(int) + dx
                inb = (c_idx >= x0) & (c_idx < x1)
                if not inb.any():
                    continue
                ri = r_idx[ok][inb]
                ci = c_idx[inb]
                d = np.abs(ci - curve_x[ok][inb]) / np.maximum(half_w[ok][inb], 0.45)
                prof = np.clip(1.0 - d, 0.0, 1.0)
                a_add = (prof ** 0.85) * a_along[ok][inb]
                prev = alpha[ri, ci]
                nxt = prev + (1.0 - prev) * a_add
                w = a_add / np.maximum(nxt, 1e-4)
                tone[ri, ci] = tone[ri, ci] * (1.0 - w) + h_tone * w
                alpha[ri, ci] = nxt

    rgb_u8 = np.clip(tone * 255.0, 0, 255).round().astype(np.uint8)
    a_u8 = np.clip(alpha * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(np.dstack([rgb_u8, rgb_u8, rgb_u8, a_u8]), "RGBA").save(
        os.path.join(out_dir, "eyelashes.webp"), "WEBP", quality=92, method=6, exact=True, alpha_quality=100
    )
    print(f"Packed eyelashes.webp (1024px), mean_a={alpha.mean():.4f}", flush=True)


def build_eyebrows_map(out_dir):
    """Paints full, natural, individually directed multi-layer medieval eyebrows (never thin pencil lines!)."""
    W, H = 1024, 512
    alpha = np.zeros((H, W), dtype=np.float64)
    tone = np.full((H, W), 0.72, dtype=np.float64)
    rng = np.random.default_rng(8831)

    # Soft realistic follicle shadow bed underneath brow body
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    u = xx / W
    v = yy / H  # 0 top -> 1 bottom
    # Natural low-slung anatomical brow curve: u=0 inner/medial end -> u=1 outer tail
    mid_v = 0.56 - 0.085 * np.sin(np.pi * np.clip((u - 0.06) / 0.86, 0.0, 1.0)) + 0.065 * np.clip((u - 0.66) / 0.34, 0.0, 1.0)
    half_h = 0.34 * np.clip((u - 0.02) / 0.12, 0.0, 1.0) * np.clip((0.98 - u) / 0.36, 0.0, 1.0) ** 0.72 + 0.055
    bed = np.exp(-((v - mid_v) / np.maximum(half_h * 0.72, 0.04)) ** 2) * np.clip((u - 0.04) / 0.16, 0.0, 1.0) * np.clip((0.96 - u) / 0.24, 0.0, 1.0)
    alpha = np.clip(bed * 0.36, 0.0, 0.38)
    tone[:] = 0.52

    # Paint 1,650 plush overlapping curved brow hairs following real human follicle flow!
    for _ in range(1650):
        u_start = rng.uniform(0.03, 0.91)
        env_u = np.clip((u_start - 0.02) / 0.12, 0.0, 1.0) * np.clip((0.95 - u_start) / 0.20, 0.0, 1.0)
        if rng.random() > 0.32 + 0.68 * env_u:
            continue
        mv = 0.56 - 0.085 * np.sin(np.pi * np.clip((u_start - 0.06) / 0.86, 0.0, 1.0)) + 0.065 * np.clip((u_start - 0.66) / 0.34, 0.0, 1.0)
        hh = 0.32 * np.clip((u_start - 0.02) / 0.12, 0.0, 1.0) * np.clip((0.98 - u_start) / 0.36, 0.0, 1.0) ** 0.72 + 0.05
        v_off = rng.normal(0.0, 0.50) * hh
        v_start = np.clip(mv + v_off, 0.06, 0.94)

        if u_start < 0.20:
            ang_rad = np.radians(rng.uniform(-62, -22))
        else:
            pull = -v_off / max(hh, 0.05) * 24.0
            tail_drop = 18.0 * np.clip((u_start - 0.58) / 0.36, 0.0, 1.0)
            ang_rad = np.radians(pull + tail_drop + rng.normal(0.0, 7.5))

        length = W * rng.uniform(0.060, 0.115) * (0.72 + 0.28 * env_u)
        bend = rng.normal(0.0, 4.5)
        steps = int(max(18, length))
        t = np.linspace(0.0, 1.0, steps)
        xs = u_start * W + np.cos(ang_rad) * length * t
        ys = v_start * H + np.sin(ang_rad) * length * t + bend * (t * (1.0 - t)) * 4.0
        hw = rng.uniform(2.0, 3.6) * (0.35 + 0.65 * np.sin(np.pi * t) ** 0.55)
        h_tone = rng.uniform(0.42, 0.94)
        h_a = rng.uniform(0.60, 0.94) * (0.50 + 0.50 * env_u)
        along_a = np.clip(t / 0.15, 0.0, 1.0) * np.clip((1.0 - t) / 0.28, 0.0, 1.0) * h_a

        for dx in range(-4, 5):
            for dy in range(-2, 3):
                ci = np.floor(xs).astype(int) + dx
                ri = np.floor(ys).astype(int) + dy
                inb = (ci >= 2) & (ci < W - 2) & (ri >= 2) & (ri < H - 2)
                if not inb.any():
                    continue
                d = np.hypot(ci[inb] - xs[inb], ri[inb] - ys[inb]) / np.maximum(hw[inb], 0.5)
                prof = np.clip(1.0 - d, 0.0, 1.0)
                a_add = (prof ** 0.9) * along_a[inb]
                if not (a_add > 1e-3).any():
                    continue
                rr, cc = ri[inb], ci[inb]
                prev = alpha[rr, cc]
                nxt = prev + (1.0 - prev) * a_add
                w = a_add / np.maximum(nxt, 1e-4)
                tone[rr, cc] = tone[rr, cc] * (1.0 - w) + h_tone * w
                alpha[rr, cc] = nxt

    rgb_u8 = np.clip(tone * 255.0, 0, 255).round().astype(np.uint8)
    a_u8 = np.clip(alpha * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(np.dstack([rgb_u8, rgb_u8, rgb_u8, a_u8]), "RGBA").save(
        os.path.join(out_dir, "eyebrows.webp"), "WEBP", quality=92, method=6, exact=True, alpha_quality=100
    )
    print(f"Packed eyebrows.webp (1024x512), mean_a={alpha.mean():.4f}", flush=True)


def main():
    if len(sys.argv) < 4:
        raise SystemExit("usage: python3 -I pack_ict_textures.py <ict_dir> <bake_dir> <out_tex_dir>")
    ict_dir, bake_dir, out_dir = sys.argv[1:4]
    os.makedirs(out_dir, exist_ok=True)
    lm_uv = load_face_landmark_uvs(ict_dir)
    pack_skin_tile(bake_dir, out_dir, "face", 2048, lm_uv=lm_uv)
    pack_skin_tile(bake_dir, out_dir, "back", 1024, lm_uv=None)
    build_eye_maps(out_dir)
    build_eyelashes_map(out_dir)
    build_eyebrows_map(out_dir)
    print("ALL ICT-FACEKIT V2 TEXTURES PACKED", flush=True)


if __name__ == "__main__":
    main()
