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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eye_brow_maps import build_eye_maps, build_eyebrows_map, build_eyelashes_map, build_normal_from_height
from hair_fit import dilate_rgb_into_transparent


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


def pack_skin_tile(bake_dir, out_dir, prefix, res, lm_uv=None):
    alb_hp = load_rgb(os.path.join(bake_dir, f"lps_{prefix}_albedo_hp.png"), res)
    pore = load_gray(os.path.join(bake_dir, f"lps_{prefix}_pore_height.png"), res)
    spec = load_gray(os.path.join(bake_dir, f"lps_{prefix}_spec_hp.png"), res)
    ao = load_gray(os.path.join(bake_dir, f"ict_{prefix}_ao.png"), res)
    thick = load_gray(os.path.join(bake_dir, f"ict_{prefix}_thickness.png"), res)

    # Dilate valid UV-island interior (ao > 0.05) 12 px into empty UV background to kill dark bilinear seam lines at M_Face/M_BackHead neck join!
    valid_uv = (ao > 0.05).astype(np.float64)
    alb_hp = dilate_rgb_into_transparent(alb_hp, valid_uv, iters=12)
    packed_ch = dilate_rgb_into_transparent(np.dstack([pore, spec, ao]), valid_uv, iters=12)
    pore, spec, ao = packed_ch[..., 0], packed_ch[..., 1], packed_ch[..., 2]
    thick = dilate_rgb_into_transparent(np.dstack([thick, thick, thick]), valid_uv, iters=12)[..., 0]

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
        # Crisp anatomical oral commissure (lip-parting shadow line + mouth-corner dimples) & Cupid's bow definition!
        seam_ids = [i for i in (48, 60, 61, 62, 63, 64, 54) if i in lm_uv]
        seam_im = Image.new("L", (res, res), 0)
        if len(seam_ids) >= 3:
            s_xy = [(lm_uv[i][0] * res, (1.0 - lm_uv[i][1]) * res) for i in seam_ids]
            ImageDraw.Draw(seam_im).line(s_xy, fill=255, width=max(2, int(res * 0.0026)))
        seam_sharp = np.asarray(seam_im.filter(ImageFilter.GaussianBlur(res * 0.0016)), dtype=np.float64) / 255.0
        seam_soft = np.asarray(seam_im.filter(ImageFilter.GaussianBlur(res * 0.0052)), dtype=np.float64) / 255.0
        corner_dimples = np.zeros((res, res), dtype=np.float64)
        for cid in (48, 54):
            if cid in lm_uv:
                cu, cv = lm_uv[cid]
                corner_dimples += np.exp(-(((u - cu) / 0.015) ** 2 + ((v - cv) / 0.011) ** 2))
        lip_seam = np.clip(0.75 * seam_sharp + 0.45 * seam_soft + 0.52 * corner_dimples, 0.0, 1.0)
        lip_in = np.clip(np.maximum(lip_in, lip_seam), 0.0, 1.0)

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

        # Crisp dark upper-eyelash root liner framing both eyes cleanly (instant CK3 eye beauty & intensity!)
        eye_r_pts = [lm_uv[i] for i in range(36, 42) if i in lm_uv]
        eye_l_pts = [lm_uv[i] for i in range(42, 48) if i in lm_uv]
        eye_rim = np.clip(
            poly_mask(res, eye_r_pts, blur_px=res * 0.0052, smooth_spline=True)
            + poly_mask(res, eye_l_pts, blur_px=res * 0.0052, smooth_spline=True),
            0.0,
            1.0,
        )
        # Upper lash margin gets deeper warm umber root definition than lower lid
        up_lid_m = smoothstep(0.708, 0.720, v)
        lash_dark = eye_rim * (0.14 + 0.28 * up_lid_m)
        alb[..., 0] *= 1.0 - 0.85 * lash_dark
        alb[..., 1] *= 1.0 - 1.00 * lash_dark
        alb[..., 2] *= 1.0 - 1.05 * lash_dark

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

        # High-frequency CK3 grazing-light micro-pore stipple across forehead, brow ridge, nose dorsum & malar cheeks!
        pore_hi = 0.58 * make_value_noise(res, 680, 7701) + 0.42 * make_value_noise(res, 340, 7702)
        pore_zone = np.clip(
            0.85 * np.exp(-(((u - 0.50) / 0.25) ** 2 + ((v - 0.85) / 0.11) ** 2))
            + 0.95 * np.exp(-(((u - 0.50) / 0.065) ** 2 + ((v - 0.63) / 0.095) ** 2))
            + 0.82 * np.exp(-(((u - 0.30) / 0.13) ** 2 + ((v - 0.59) / 0.10) ** 2))
            + 0.82 * np.exp(-(((u - 0.70) / 0.13) ** 2 + ((v - 0.59) / 0.10) ** 2))
            + 0.50 * np.exp(-(((u - 0.50) / 0.14) ** 2 + ((v - 0.28) / 0.07) ** 2)),
            0.0,
            1.0,
        ) * (1.0 - lip_m) * (1.0 - crevice_damp)
        h_map = np.clip(h_map + 0.052 * pore_hi * pore_zone, 0.0, 1.0)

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
        h_map = h_map * (1.0 - 0.65 * lip_m) + (0.5 + 0.10 * lip_lines) * (0.65 * lip_m) - 0.22 * seam_sharp

        # Boost SSS thickness cleanly on ears, nose tip, eyelids, lips so backlight glows naturally
        thick = np.clip(thick * 0.72 + 0.28 * np.clip(ear_l + ear_r + nose_tip * 0.8 + lip_m * 0.7, 0.0, 1.0), 0.12, 0.96)

        # CK3 Sculptural Orbital, Sub-Nasal, Mentolabial (Under-Lip) & Sub-Mental (Under-Chin) Portrait Depth!
        # Gives eyes deep dramatic brow-bone framing & carves out the lower lip and jawline like CK3 oil portraiture!
        orb_r = np.exp(-(((u - 0.355) / 0.076) ** 2 + ((v - 0.735) / 0.036) ** 2))
        orb_l = np.exp(-(((u - 0.645) / 0.076) ** 2 + ((v - 0.735) / 0.036) ** 2))
        canth_r = np.exp(-(((u - 0.422) / 0.030) ** 2 + ((v - 0.715) / 0.026) ** 2))
        canth_l = np.exp(-(((u - 0.578) / 0.030) ** 2 + ((v - 0.715) / 0.026) ** 2))
        sub_nose = np.exp(-(((u - 0.50) / 0.058) ** 2 + ((v - 0.534) / 0.022) ** 2))
        mentolab = np.exp(-(((u - 0.50) / 0.072) ** 2 + ((v - 0.358) / 0.022) ** 2)) * (1.0 - lip_m)
        sub_chin = np.exp(-(((u - 0.50) / 0.22) ** 2 + ((v - 0.185) / 0.055) ** 2))
        ck3_depth = np.clip(
            0.24 * (orb_r + orb_l) + 0.20 * (canth_r + canth_l) + 0.18 * sub_nose + 0.20 * mentolab + 0.18 * sub_chin + 0.34 * lip_seam,
            0.0,
            0.48,
        )
        ao = np.clip(ao * (1.0 - ck3_depth), 0.05, 1.0)

    # Calibrate Cavity AO: rich sculptural CK3 crevice depth [0.34 .. 1.0] (warmly shaded via ssDarken in TSL!)
    ao_clean = np.clip(0.38 + 0.62 * (ao ** 0.92), 0.34, 1.0)
    # Velvety living skin roughness (never wet plastic!): soft cheeks/jaw (~0.56-0.68), subtly smoother T-zone & moist lips (~0.40-0.48)
    rough_clean = np.clip(rough + 0.11, 0.40, 0.74)
    thick_clean = np.clip(thick, 0.12, 0.96)

    # Save packed WebP maps (fine velvety skin pores, NOT coarse stucco sandpaper!)
    alb_u8 = np.clip(alb * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(alb_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_albedo.webp"), "WEBP", quality=92, method=6)

    nrm_u8 = build_normal_from_height(h_map, strength=3.10 if prefix == "face" else 1.85)
    Image.fromarray(nrm_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_normal.webp"), "WEBP", quality=90, method=6)

    if prefix == "face" and lm_uv is not None:
        # Multi-scale CK3 age-wrinkle normal map (broad dermal folds + razor-crisp epidermal crow's feet & etched crease cores!)
        warp_u = make_value_noise(res, 24, 5501) * 0.0055 + make_value_noise(res, 72, 5504) * 0.0018
        warp_v = make_value_noise(res, 24, 5502) * 0.0050 + make_value_noise(res, 72, 5505) * 0.0016
        uw = u + warp_u
        vw = v + warp_v
        w_h = np.zeros((res, res), dtype=np.float64)
        w_fine_raw = np.zeros((res, res), dtype=np.float64)
        # 1) Organic broken transverse forehead furrows (broad fold + crisp subtle etched furrow line!)
        fh_mod = np.clip(0.32 + 0.68 * make_value_noise(res, 18, 5503), 0.0, 1.0) ** 1.3
        fh_env = np.exp(-(((uw - 0.50) / 0.21) ** 2)) * np.exp(-(((vw - 0.892) / 0.044) ** 2)) * fh_mod
        fh_wave = np.clip(np.sin((vw - 0.848 + 0.014 * np.cos((uw - 0.5) * 17.0)) * 2.0 * np.pi * 22.0), 0.0, 1.0)
        w_h -= (fh_wave ** 2.2) * fh_env * 0.26
        w_fine_raw -= (fh_wave ** 5.5) * fh_env * 0.26
        # 2) Subtle resting glabella lines (kept gentle in base age map so serene elders NEVER get red '11' slashes; scowls use uFrown!)
        glab_env = np.exp(-(((vw - 0.786) / 0.032) ** 2))
        w_h -= (
            np.exp(-(((uw - 0.483) / 0.0085) ** 2))
            + np.exp(-(((uw - 0.517) / 0.0085) ** 2))
        ) * glab_env * 0.24
        w_fine_raw -= (
            np.exp(-(((uw - 0.483) / 0.0042) ** 2))
            + np.exp(-(((uw - 0.517) / 0.0042) ** 2))
        ) * glab_env * 0.14
        # 3) Sharp CK3 Crow's Feet fanning organically from outer eye corners!
        for sign, cx in [(-1.0, 0.294), (1.0, 0.706)]:
            du = (uw - cx) * sign
            dv = vw - 0.714
            rad = np.hypot(du, dv)
            ang_c = np.arctan2(dv, np.maximum(du, 1e-4))
            cf_env = smoothstep(0.004, 0.018, du) * np.exp(-((rad - 0.044) / 0.036) ** 2) * np.exp(-((ang_c / 0.68) ** 2))
            cf_ray = np.clip(np.cos(ang_c * 10.5 + 0.35 * sign), 0.0, 1.0)
            w_h -= (cf_ray ** 2.1) * cf_env * 0.56
            w_fine_raw -= (cf_ray ** 5.2) * cf_env * 0.72
        # 4) Under-eye tear-trough arc & crisp crêpe lower-lid creases
        for cx in (0.355, 0.645):
            du = uw - cx
            dv = vw - (0.678 + 0.09 * du * du)
            ue_env = np.exp(-((du / 0.064) ** 2)) * np.exp(-((dv / 0.022) ** 2))
            ue_rib = np.clip(np.cos(dv * 290.0), 0.0, 1.0)
            w_h -= (0.65 + 0.35 * ue_rib) * ue_env * 0.56
            w_fine_raw -= (ue_rib ** 4.0) * ue_env * 0.44
        # 5) Deep nasolabial folds + razor-sharp inner crease valley!
        for sign in (-1.0, 1.0):
            t_nl = np.clip((0.558 - vw) / 0.175, 0.0, 1.0)
            u_fold = 0.50 + sign * (0.068 + 0.058 * (t_nl ** 0.85))
            nl_span = np.maximum(np.sin(np.pi * t_nl), 0.0) ** 0.70
            w_h -= np.exp(-(((uw - u_fold) / 0.015) ** 2)) * nl_span * 0.76
            w_fine_raw -= np.exp(-(((uw - u_fold) / 0.0046) ** 2)) * nl_span * 0.62
        # 6) Marionette folds below mouth corners + crisp etched crease + mature hollow cheek lines
        for sign in (-1.0, 1.0):
            t_m = np.clip((0.438 - vw) / 0.132, 0.0, 1.0)
            u_m = 0.50 + sign * (0.116 + 0.022 * t_m)
            m_span = np.maximum(np.sin(np.pi * t_m), 0.0) ** 0.75
            w_h -= np.exp(-(((uw - u_m) / 0.013) ** 2)) * m_span * 0.58
            w_fine_raw -= np.exp(-(((uw - u_m) / 0.0044) ** 2)) * m_span * 0.50
        # 7) Vertical mature perioral lip-margin creases & neck bands
        perioral = np.exp(-(((uw - 0.50) / 0.088) ** 2)) * np.exp(-(((vw - 0.492) / 0.018) ** 2)) * (1.0 - lip_m)
        peri_rib = np.clip(np.cos((uw - 0.50) * 330.0), 0.0, 1.0)
        w_h -= (peri_rib ** 2.2) * perioral * 0.28
        w_fine_raw -= (peri_rib ** 4.8) * perioral * 0.36
        neck_env = np.exp(-(((uw - 0.50) / 0.34) ** 2)) * np.exp(-(((vw - 0.14) / 0.064) ** 2))
        w_h -= (np.clip(np.sin((vw - 0.06) * 2.0 * np.pi * 16.0), 0.0, 1.0) ** 2.0) * neck_env * 0.34

        # Dual-scale dermal + epidermal smoothing: soft skin cushions + crisp CK3 etched crease lines!
        w_broad = np.asarray(
            Image.fromarray(np.clip((w_h * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3.0)),
            dtype=np.float64,
        ) / 255.0
        w_fine = np.asarray(
            Image.fromarray(np.clip((w_fine_raw * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.05)),
            dtype=np.float64,
        ) / 255.0
        wrinkle_n = build_normal_from_height(h_map * 0.52 + w_broad * 0.72 + w_fine * 0.62, strength=4.75)
        Image.fromarray(wrinkle_n, "RGB").save(os.path.join(out_dir, "face_wrinkle_normal.webp"), "WEBP", quality=92, method=6)

        # Build 1024px `face_detail.webp` (RGBA with A in [0.58..1.0] so RGB NEVER suffers zero-alpha compression loss!)
        D = 1024
        dy, dx = np.mgrid[0:D, 0:D].astype(np.float64)
        du_g = dx / D
        dv_g = 1.0 - dy / D

        # Channel R: Clean sculpted male follicle stubble (lower cheeks -> jaw -> chin -> mustache; zero muddy upper-cheek soot!)
        beard_poly = [
            (0.155, 0.595),
            (0.215, 0.490),
            (0.320, 0.448),
            (0.386, 0.442),
            (0.425, 0.525),
            (0.500, 0.530),
            (0.575, 0.525),
            (0.614, 0.442),
            (0.680, 0.448),
            (0.785, 0.490),
            (0.845, 0.595),
            (0.830, 0.315),
            (0.740, 0.210),
            (0.500, 0.190),
            (0.260, 0.210),
            (0.170, 0.315),
        ]
        beard_base = poly_mask(D, beard_poly, blur_px=D * 0.014, smooth_spline=True)
        lip_d = poly_mask(D, lip_pts, blur_px=D * 0.008, smooth_spline=True)
        soul_cut = (
            np.exp(-(((du_g - 0.435) / 0.028) ** 2 + ((dv_g - 0.355) / 0.022) ** 2))
            + np.exp(-(((du_g - 0.565) / 0.028) ** 2 + ((dv_g - 0.355) / 0.022) ** 2))
        )
        # Crisp high-frequency micro-follicle dots instead of flat grey smudge!
        foll_hi = make_value_noise(D, 460, 9101)
        foll_mid = make_value_noise(D, 180, 9102)
        foll_dots = np.clip(0.24 + 0.58 * np.clip(0.5 + 0.55 * foll_hi, 0.0, 1.0) ** 1.3 + 0.18 * np.clip(0.5 + 0.4 * foll_mid, 0.0, 1.0), 0.0, 1.0)
        stubble_r = np.clip(beard_base * (1.0 - 0.96 * lip_d) * (1.0 - 0.50 * np.clip(soul_cut, 0.0, 1.0)) * foll_dots, 0.0, 1.0)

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
        age_spots = np.clip((n_spots - 0.92) * 1.30, 0.0, 1.0) ** 1.3 * 0.65
        mottle_soft = np.clip(0.5 + 0.32 * n_mottle, 0.0, 1.0) * 0.38
        imperf_g = np.clip((freck_dots * 0.72 + age_spots + mottle_soft) * freck_zone, 0.0, 1.0)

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

        # Channel A: Dual-scale wrinkle cavity AO multiplier in [0.44..1.0] (crisp crow's feet & etched folds warmly shaded in TSL!)
        w_cav_b = Image.fromarray(np.clip(-w_h * 1.35 * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.8))
        w_cav_f = Image.fromarray(np.clip(-w_fine_raw * 1.50 * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))
        w_cav_norm = (
            0.55 * np.asarray(w_cav_b.resize((D, D), Image.BICUBIC), dtype=np.float64)
            + 0.65 * np.asarray(w_cav_f.resize((D, D), Image.BICUBIC), dtype=np.float64)
        ) / 255.0
        w_ao_a = np.clip(1.0 - 0.54 * np.clip(w_cav_norm, 0.0, 1.0), 0.44, 1.0)

        detail_u8 = np.clip(np.dstack([stubble_r, imperf_g, blush_b, w_ao_a]) * 255.0, 0, 255).round().astype(np.uint8)
        Image.fromarray(detail_u8, "RGBA").save(
            os.path.join(out_dir, "face_detail.webp"), "WEBP", quality=94, method=6, exact=True, alpha_quality=100
        )
        print("Packed face_wrinkle_normal.webp (2048px) + face_detail.webp (1024px RGBA, A in [0.68..1.0])", flush=True)

    orm_u8 = np.clip(np.dstack([ao_clean, rough_clean, thick_clean]) * 255.0, 0, 255).round().astype(np.uint8)
    Image.fromarray(orm_u8, "RGB").save(os.path.join(out_dir, f"{prefix}_orm_sss.webp"), "WEBP", quality=92, method=6)
    print(f"Packed {prefix} ({res}px): mean_alb={alb.mean():.3f} rough=[{rough_clean.min():.2f},{rough_clean.max():.2f}] ao_min={ao_clean.min():.2f}", flush=True)


def main():
    if len(sys.argv) < 4:
        raise SystemExit("usage: python3 -I pack_ict_textures.py <ict_dir> <bake_dir> <out_tex_dir>")
    ict_dir, bake_dir, out_dir = sys.argv[1:4]
    os.makedirs(out_dir, exist_ok=True)
    lm_uv = load_face_landmark_uvs(ict_dir)
    pack_skin_tile(bake_dir, out_dir, "face", 2048, lm_uv=lm_uv)
    pack_skin_tile(bake_dir, out_dir, "back", 1024, lm_uv=None)
    brow_sheet = os.path.join(os.path.dirname(os.path.abspath(bake_dir)), "cc0_sources", "generated", "brow_lash_source.jpg")
    build_eye_maps(out_dir)
    build_eyelashes_map(out_dir, source_sheet=brow_sheet)
    build_eyebrows_map(out_dir, source_sheet=brow_sheet)
    print("ALL ICT-FACEKIT V2 TEXTURES PACKED", flush=True)


if __name__ == "__main__":
    main()
