# (V2 Gate 10) Goldilocks 3-Tier `6:1` Shingled Flat-Ribbon, 5-deg Grazing Hairline & Kissing Parting Root-Arch Engine.
import numpy as np
from scipy.spatial import cKDTree
from strand_groom_core import (
    SkullField,
    sample_surface_follicles,
    smoothstep,
)
from strand_lock_tube import assemble_lock_groom, resample_catmull_rom


def _hairline_jitter(az):
    """Organic multi-frequency hairline micro-irregularity (`+-2.2 mm`) breaking ruler-straight root edges."""
    a = np.asarray(az, dtype=np.float64)
    return 0.014 * np.sin(a * 19.0 + 0.7) + 0.010 * np.sin(a * 37.0 + 1.9) + 0.006 * np.cos(a * 61.0)


def _part_curve_az(part_az, el, partless=False):
    """Smooth anatomical slight-S parting curve across scalp elevation."""
    return part_az + (0.0 if partless else 0.010 * np.sin(np.asarray(el, dtype=np.float64) * 5.2 + 0.4))


def sample_2d_scalp_follicles(
    skull: SkullField,
    hairline_el_fn,
    part_az=0.0,
    n_fibers=23500,
    max_el=1.48,
    min_back_el=-0.52,
    partless=False,
    seed=101,
):
    """Samples `n_fibers` R2 quasi-Monte-Carlo follicles across the 2D scalp with parting & hairline density focus."""

    def weight_fn(pts):
        rel = pts - skull.center[None, :]
        r = np.linalg.norm(rel, axis=-1) + 1e-8
        az = np.arctan2(rel[:, 0], rel[:, 2])
        el = np.arcsin(np.clip(rel[:, 1] / r, -1.0, 1.0))
        d_hl = el - (hairline_el_fn(az) + _hairline_jitter(az))
        d_p = (az - _part_curve_az(part_az, el, partless=partless) + np.pi) % (2.0 * np.pi) - np.pi
        hl_peak = np.exp(-(((d_hl - 0.018) / 0.032) ** 2))
        part_peak = (
            np.exp(-((az / 0.14) ** 2)) * smoothstep(0.46, 0.68, el) if partless else np.exp(-((d_p / 0.085) ** 2))
        )
        focus = 0.62 + 0.38 * np.maximum(hl_peak, part_peak)
        in_ear = (
            smoothstep(5.95, 6.30, np.abs(pts[:, 0]))
            * smoothstep(-2.8, -2.0, pts[:, 1])
            * smoothstep(4.45, 3.85, pts[:, 1])
            * smoothstep(-2.6, -1.8, pts[:, 2])
            * smoothstep(1.95, 1.55, pts[:, 2])
        )
        w = (
            smoothstep(-0.010, 0.074, d_hl)
            * smoothstep(0.0, 0.08, el - min_back_el)
            * smoothstep(max_el + 0.05, max_el - 0.02, el)
            * (1.0 - in_ear)
            * focus
        )
        return np.clip(w, 0.0, 1.0)

    r_pts, r_nrms, _, r_w = sample_surface_follicles(
        skull, skull.all_tris, weight_fn, n_target=n_fibers, seed=seed, front_bias=True
    )
    rel = r_pts - skull.center[None, :]
    r = np.linalg.norm(rel, axis=-1) + 1e-8
    az_root = np.arctan2(rel[:, 0], rel[:, 2])
    el_root = np.arcsin(np.clip(rel[:, 1] / r, -1.0, 1.0))
    d_hl = el_root - (hairline_el_fn(az_root) + _hairline_jitter(az_root))

    rng_f = np.random.default_rng(seed + 77)
    d_part_raw = (az_root - _part_curve_az(part_az, el_root, partless=partless) + np.pi) % (2.0 * np.pi) - np.pi
    d_part_jit = d_part_raw + rng_f.normal(0.0, 0.0045, len(d_part_raw))
    side_sign = np.where(d_part_jit >= 0.0, 1.0, -1.0)
    hl_margin = np.clip((d_hl + 0.010) / 0.048, 0.0, 1.0)

    return {
        'pts': r_pts,
        'nrms': r_nrms,
        'weights': r_w,
        'az_root': az_root,
        'el_root': el_root,
        'd_part': d_part_raw,
        'side_sign': side_sign,
        'hl_margin': hl_margin,
    }


def _evaluate_side_streamlines(fol_pts, guide_arr, side_mask, k_pts, rng):
    """Smooth k=4 Shepard streamline interpolation + macro guide root assignment per parting side."""
    n_sub_idx = np.where(side_mask)[0]
    m_pts = len(n_sub_idx)
    if m_pts == 0 or len(guide_arr) == 0:
        return (
            np.zeros((0, k_pts, 3)),
            np.zeros((0, k_pts, 3)),
            np.zeros(0, dtype=np.int32),
            np.zeros(0, dtype=np.int32),
        )

    g_roots = guide_arr[:, 0, :]
    tree = cKDTree(g_roots)
    k_nn = min(4, len(guide_arr))
    dists, ii = tree.query(fol_pts[n_sub_idx], k=k_nn)
    if k_nn == 1:
        dists = dists[:, None]
        ii = ii[:, None]

    w_s = 1.0 / ((dists + 0.65) ** 2.2)
    w_s /= w_s.sum(axis=1, keepdims=True)
    stream = (guide_arr[ii] * w_s[:, :, None, None]).sum(axis=1)

    g0 = ii[:, 0]
    g0_curve = guide_arr[g0]
    g_tan0 = g0_curve[:, 1, :] - g0_curve[:, 0, :]
    g_tan0 /= np.linalg.norm(g_tan0, axis=-1, keepdims=True) + 1e-8
    up_ref = g_roots[g0] - np.array([0.0, 2.6, 0.4])[None, :]
    g_side0 = np.cross(g_tan0, up_ref)
    g_side0 /= np.linalg.norm(g_side0, axis=-1, keepdims=True) + 1e-8
    g_out0 = np.cross(g_side0, g_tan0)
    g_out0 /= np.linalg.norm(g_out0, axis=-1, keepdims=True) + 1e-8
    rel_g = fol_pts[n_sub_idx] - g_roots[g0]
    ang = np.arctan2((rel_g * g_out0).sum(axis=-1), (rel_g * g_side0).sum(axis=-1))
    sub_slot = np.clip(((ang + np.pi) / (2.0 * np.pi) * 4.0).astype(np.int32), 0, 3)
    sub_id = g0 * 4 + sub_slot
    _ = rng.random(m_pts)
    return stream, g0_curve, g0, sub_id


def _build_scalp_backing_layer(skull: SkullField, foll, base_curves, part_az, partless, rng):
    """Recessed under-cranium canopy + 2,400 natural-luminance kissing parting root-arch strands (`ZERO` pink zipper!)."""
    r_pts, r_nrms = foll['pts'], foll['nrms']
    el_root, d_part, side_sign, hl_margin = foll['el_root'], foll['d_part'], foll['side_sign'], foll['hl_margin']

    cand = np.where((el_root > 0.48) & (hl_margin > 0.38))[0]
    if len(cand) == 0:
        cand = np.arange(len(r_pts))
    n_back = min(2200, len(cand))
    sel = rng.choice(cand, size=n_back, replace=False)

    k_pts = base_curves.shape[1]
    s = np.linspace(0.0, 1.0, k_pts)[None, :]
    s_eval = s * rng.uniform(0.24, 0.40, n_back)[:, None]
    idx0 = np.clip(np.floor(s_eval * (k_pts - 1)).astype(np.int32), 0, k_pts - 2)
    fr = np.clip(s_eval * (k_pts - 1) - idx0, 0.0, 1.0)[..., None]
    b_src = base_curves[sel]
    rows = np.arange(n_back)[:, None]
    c_back = b_src[rows, idx0] * (1.0 - fr) + b_src[rows, idx0 + 1] * fr
    c_back += r_nrms[sel, None, :] * (0.02 + 0.02 * np.sin(s * np.pi))[..., None]

    out_n = c_back - skull.center[None, None, :]
    out_n /= np.linalg.norm(out_n, axis=-1, keepdims=True) + 1e-8
    groove_ao = np.broadcast_to(np.clip(0.24 + 0.14 * s, 0.22, 0.42), (n_back, k_pts)).copy()
    strand_id = rng.uniform(0.12, 0.48, n_back).astype(np.float32)
    rad_scale = rng.uniform(1.24, 1.46, n_back).astype(np.float32)

    if partless:
        cand_c = np.where((np.abs(foll['az_root']) < 0.24) & (el_root > 0.48) & (el_root < 1.08) & (hl_margin > 0.10))[
            0
        ]
        if len(cand_c) < 16:
            return c_back, out_n, groove_ao, strand_id, rad_scale
        n_ctr = 1200
        ck = rng.choice(cand_c, size=n_ctr, replace=True)
        c_ctr = base_curves[ck] + r_nrms[ck, None, :] * (0.04 * np.sin(s * np.pi))[..., None]
        n_ctr_v = c_ctr - skull.center[None, None, :]
        n_ctr_v /= np.linalg.norm(n_ctr_v, axis=-1, keepdims=True) + 1e-8
        g_ctr = np.broadcast_to(np.clip(0.38 + 0.18 * s, 0.32, 0.56), (n_ctr, k_pts)).copy()
        id_ctr = rng.uniform(0.20, 0.80, n_ctr).astype(np.float32)
        rad_ctr = rng.uniform(0.90, 1.15, n_ctr).astype(np.float32)
        return (
            np.concatenate([c_back, c_ctr], axis=0),
            np.concatenate([out_n, n_ctr_v], axis=0),
            np.concatenate([groove_ao, g_ctr], axis=0),
            np.concatenate([strand_id, id_ctr], axis=0),
            np.concatenate([rad_scale, rad_ctr], axis=0),
        )

    cand_p = np.where((np.abs(d_part) < 0.16) & (el_root > 0.46) & (hl_margin > 0.08))[0]
    if len(cand_p) < 16:
        return c_back, out_n, groove_ao, strand_id, rad_scale

    n_kiss = 2600
    pk = rng.choice(cand_p, size=n_kiss, replace=True)
    sx_k = side_sign[pk]
    el_k0 = np.clip(el_root[pk] + rng.normal(0.0, 0.018, n_kiss), 0.48, 1.44)
    p_az_k = _part_curve_az(part_az, el_k0, partless=False)
    d_k0 = sx_k * rng.uniform(-0.004, 0.072, n_kiss)
    r_kiss_approx = skull.skull_pts(p_az_k + d_k0, el_k0, 0.0)
    _, nn_k = skull.head_tree.query(r_kiss_approx, workers=-1)
    sn_k = skull.skin_nrm[nn_k]
    sp_k = skull.skin_pts[nn_k]
    r_kiss0 = r_kiss_approx - ((r_kiss_approx - sp_k) * sn_k).sum(axis=-1, keepdims=True) * sn_k + sn_k * 0.018
    r_nrms_k = sn_k

    s_sub = s * rng.uniform(0.32, 0.50, n_kiss)[:, None]
    i0 = np.clip(np.floor(s_sub * (k_pts - 1)).astype(np.int32), 0, k_pts - 2)
    fr_k = np.clip(s_sub * (k_pts - 1) - i0, 0.0, 1.0)[..., None]
    b_src_k = base_curves[pk]
    rk = np.arange(n_kiss)[:, None]
    b_pk = b_src_k[rk, i0] * (1.0 - fr_k) + b_src_k[rk, i0 + 1] * fr_k

    # Follow pure shared-fan `base_curves[pk]` snapped flush to exact ICT scalp triangles (`ZERO` raised ridge or seam!)
    b_anchor = (r_kiss0 - b_pk[:, 0, :])[:, None, :] * ((1.0 - smoothstep(0.0, 0.80, s)) ** 1.15)[..., None]
    c_kiss = b_pk + b_anchor + r_nrms_k[:, None, :] * (0.025 * np.sin(s * np.pi))[..., None]
    c_kiss[:, 0, :] = r_kiss0

    out_k = c_kiss - skull.center[None, None, :]
    out_k /= np.linalg.norm(out_k, axis=-1, keepdims=True) + 1e-8
    norm_kiss = out_k

    w_cr = 0.018 + 0.006 * np.sin(el_k0[:, None] * 17.0 + 0.6)
    center_dip = 1.0 - (0.52 + 0.10 * np.cos(el_k0[:, None] * 23.0)) * np.exp(-((d_k0[:, None] / w_cr) ** 2)) * (
        1.0 - smoothstep(0.0, 0.28, s)
    )
    g_kiss = np.clip((0.36 + 0.18 * s) * center_dip, 0.16, 0.52)
    id_kiss = rng.uniform(0.22, 0.78, n_kiss).astype(np.float32)
    rad_kiss = rng.uniform(0.92, 1.18, n_kiss).astype(np.float32)

    return (
        np.concatenate([c_back, c_kiss], axis=0),
        np.concatenate([out_n, norm_kiss], axis=0),
        np.concatenate([groove_ao, g_kiss], axis=0),
        np.concatenate([strand_id, id_kiss], axis=0),
        np.concatenate([rad_scale, rad_kiss], axis=0),
    )


def _frame_along_curves(curves, center):
    """Builds stabilized orthonormal `(tang, out_n, side_n)` frame along `(N, K, 3)` polylines."""
    k_pts = curves.shape[1]
    tang = np.zeros_like(curves)
    tang[:, 1:-1, :] = curves[:, 2:, :] - curves[:, :-2, :]
    tang[:, 0, :] = curves[:, 1, :] - curves[:, 0, :]
    tang[:, -1, :] = curves[:, -1, :] - curves[:, -2, :]
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8
    out_n = curves - center[None, None, :]
    out_n -= (out_n * tang).sum(axis=-1, keepdims=True) * tang
    out_n /= np.linalg.norm(out_n, axis=-1, keepdims=True) + 1e-8
    side_n = np.cross(tang, out_n)
    side_n /= np.linalg.norm(side_n, axis=-1, keepdims=True) + 1e-8
    for j in range(1, k_pts):
        flip = (side_n[:, j, :] * side_n[:, j - 1, :]).sum(axis=-1) < 0.0
        if flip.any():
            side_n[flip, j, :] *= -1.0
            out_n[flip, j, :] *= -1.0
    return tang, out_n, side_n


def grow_progressive_clumped_groom(
    skull: SkullField,
    foll,
    guides_left,
    guides_right,
    k_pts=14,
    root_lift_cm=0.46,
    clump_start_s=0.18,
    crown_clump_s=0.26,
    clump_max=0.78,
    sub_clump_max=0.30,
    wave_amp_cm=0.10,
    groove_floor=0.20,
    partless=False,
    ear_tuck=True,
    crown_clamp=False,
    part_az=0.0,
    extra_locks=None,
    min_clear_cm=0.20,
    ribbon_width_cm=1.85,
    ribbon_thick_cm=0.28,
    lock_wave_cm=0.34,
    wave_freq=7.2,
    n_el_rows=3,
    part_shadow_strength=0.42,
    canopy_ao_max=1.0,
    fan_glide_cm=0.55,
    seed=101,
):
    """Synthesizes a 3-tier shingled `6:1` flat-ribbon hair groom (`HST2` dict) with kissing parting root bridge."""
    _ = sub_clump_max
    rng = np.random.default_rng(seed)
    r_pts, r_nrms = foll['pts'], foll['nrms']
    d_part, side_sign, hl_margin = foll['d_part'], foll['side_sign'], foll['hl_margin']
    n_s = len(r_pts)

    g_left = np.stack([resample_catmull_rom(g, k_pts) for g in guides_left], axis=0)
    g_right = np.stack([resample_catmull_rom(g, k_pts) for g in guides_right], axis=0)

    if partless:
        g_all = np.concatenate([g_left, g_right], axis=0)
        stream, g0_curve, clump_gid, sub_uid = _evaluate_side_streamlines(
            r_pts, g_all, np.ones(n_s, dtype=bool), k_pts, rng
        )
    else:
        mask_l = side_sign < 0.0
        mask_r = ~mask_l
        stream_l, g0c_l, g0_l, sub_l = _evaluate_side_streamlines(r_pts, g_left, mask_l, k_pts, rng)
        stream_r, g0c_r, g0_r, sub_r = _evaluate_side_streamlines(r_pts, g_right, mask_r, k_pts, rng)

        stream = np.zeros((n_s, k_pts, 3), dtype=np.float64)
        g0_curve = np.zeros((n_s, k_pts, 3), dtype=np.float64)
        clump_gid = np.zeros(n_s, dtype=np.int32)
        sub_uid = np.zeros(n_s, dtype=np.int32)
        n_gl = len(g_left)
        if mask_l.any():
            stream[mask_l], g0_curve[mask_l], clump_gid[mask_l], sub_uid[mask_l] = stream_l, g0c_l, g0_l, sub_l
        if mask_r.any():
            stream[mask_r], g0_curve[mask_r] = stream_r, g0c_r
            clump_gid[mask_r], sub_uid[mask_r] = n_gl + g0_r, n_gl * 4 + sub_r

    n_clumps = max(1, int(clump_gid.max()) + 1)
    n_subs = max(1, int(sub_uid.max()) + 1)
    s = np.linspace(0.0, 1.0, k_pts)[None, :]

    lift_env = (smoothstep(0.045, 0.38, s) ** 1.75) * (1.0 - 0.50 * smoothstep(0.56, 1.0, s))
    hl_lift_gate = 0.16 + 0.84 * smoothstep(0.0, 0.85, hl_margin)
    near_part_damp = 1.0 if partless else (0.34 + 0.66 * smoothstep(0.0, 0.18, np.abs(d_part)))
    root_carry = ((1.0 - smoothstep(0.0, 0.54, s)) ** 1.15)[..., None]
    base_curve = stream + (r_pts - stream[:, 0, :])[:, None, :] * root_carry
    emerge_lift = r_nrms[:, None, :] * ((root_lift_cm * near_part_damp * hl_lift_gate)[:, None] * lift_env)[..., None]
    base_curve = base_curve + emerge_lift

    if not partless:
        # Shared upward-backward parting root fan so `T_left(0) == T_right(0)` (`ZERO` 180-deg Marschner seam!)
        lat_dir = np.array([np.cos(part_az), 0.0, -np.sin(part_az)], dtype=np.float64)
        up_b = np.cross(r_nrms, lat_dir[None, :])
        up_b /= np.linalg.norm(up_b, axis=-1, keepdims=True) + 1e-8
        w_pf = ((1.0 - smoothstep(0.0, 0.22, np.abs(d_part))) * smoothstep(0.18, 0.65, hl_margin))[:, None]
        lat_off = ((base_curve - r_pts[:, None, :]) * lat_dir[None, None, :]).sum(axis=-1)
        damp_lat = w_pf * (1.0 - smoothstep(0.08, 0.32, s))
        fan_glide = w_pf * (fan_glide_cm * s * ((1.0 - smoothstep(0.08, 0.42, s)) ** 1.15))
        base_curve = (
            base_curve
            - lat_dir[None, None, :] * (lat_off * damp_lat)[..., None]
            + up_b[:, None, :] * fan_glide[..., None]
        )

    u_tier = rng.random(n_s)
    is_tier0 = (u_tier < 0.30) & (hl_margin > 0.32)
    is_tier2 = (~is_tier0) & (u_tier > 0.78) & (hl_margin > 0.24)
    tier_id = np.where(is_tier0, 0, np.where(is_tier2, 2, 1)).astype(np.int32)

    g0_shifted = g0_curve + emerge_lift * 0.42
    _, out_g, side_g = _frame_along_curves(g0_shifted, skull.center)
    delta_b = base_curve - g0_shifted
    du0 = (delta_b * side_g).sum(axis=-1)

    u_rib = np.clip(np.tanh(du0[:, min(3, k_pts - 1)] / 0.85) + rng.normal(0.0, 0.14, n_s), -1.0, 1.0)
    v_rib = np.clip(-0.75 + 1.55 * (rng.random(n_s) ** 0.78), -1.0, 1.0)
    cl_sub_off = rng.uniform(0.0, 2.0 * np.pi, n_clumps)[clump_gid, None]
    n_cols = max(1, (n_clumps + n_el_rows - 1) // n_el_rows)
    col_ph = np.arange(n_cols, dtype=np.float64) * 1.25 + rng.uniform(-0.22, 0.22, n_cols)
    cl_col = np.minimum(n_cols - 1, clump_gid // max(1, n_el_rows))
    cl_row = clump_gid % max(1, n_el_rows)
    cl_wave_ph = (col_ph[cl_col] + 0.08 * cl_row)[:, None]
    sub_ph_rib = 5.0 * np.pi * u_rib[:, None] + cl_sub_off

    eff_clump = np.where(is_tier2, 0.86, np.maximum(clump_max, 0.68))[:, None]
    part_gate = 1.0 if partless else (0.35 + 0.65 * smoothstep(0.0, 0.22, np.abs(d_part)))
    w_rib = (
        eff_clump
        * (smoothstep(max(crown_clump_s, clump_start_s), 0.58, s) ** 1.25)
        * ((0.48 + 0.52 * hl_margin) * part_gate)[:, None]
    )
    w_rib = np.where(is_tier0[:, None], 0.0, w_rib)

    hw_t = (0.5 * ribbon_width_cm * np.where(is_tier2, 0.72, 1.0))[:, None] * (
        1.0 - 0.52 * (smoothstep(0.62, 1.0, s) ** 1.2)
    )
    ht_t = (0.5 * ribbon_thick_cm) * (1.0 - 0.55 * smoothstep(0.65, 1.0, s))
    arch_out = -0.14 * (u_rib[:, None] ** 2) + 0.042 * np.cos(sub_ph_rib) * smoothstep(0.12, 0.36, s)

    tier2_ph = np.where(is_tier2, 0.85, 0.0)[:, None]
    w_amp = lock_wave_cm * np.where(is_tier2, 1.32, 1.0)[:, None] * smoothstep(0.18, 0.50, s)
    rib_wave_s = w_amp * np.sin(s * wave_freq + cl_wave_ph + tier2_ph)
    rib_wave_o = w_amp * 0.46 * np.cos(s * wave_freq + cl_wave_ph + tier2_ph)
    tier_lift = np.where(is_tier0, -0.28, np.where(is_tier2, 0.24, 0.05))[:, None] * smoothstep(0.14, 0.46, s)

    is_fly = rng.random(n_s) < 0.020
    fly_lift = np.where(is_fly, 1.0, 0.0)[:, None] * (0.24 * (s**1.15) + 0.08 * np.sin(s * 9.0 + u_rib[:, None] * 3.0))
    micro_w = wave_amp_cm * 0.35 * np.sin(s * 8.5 + sub_ph_rib) * smoothstep(0.16, 0.52, s)

    rib_target = (
        g0_shifted
        + side_g * (u_rib[:, None] * hw_t + rib_wave_s + micro_w)[..., None]
        + out_g * (v_rib[:, None] * ht_t + arch_out + rib_wave_o + tier_lift)[..., None]
    )
    tier0_recess = np.where(is_tier0, -0.28, 0.0)[:, None] * smoothstep(0.14, 0.46, s)
    base_recessed = base_curve + out_g * tier0_recess[..., None] + side_g * (micro_w * 0.65)[..., None]
    curves = base_recessed * (1.0 - w_rib[..., None]) + rib_target * w_rib[..., None] + out_g * fly_lift[..., None]
    curves[:, 0, :] = r_pts + r_nrms * 0.020

    sub_tip = rng.uniform(0.84, 1.04, n_subs)[sub_uid]
    len_mult = np.clip(
        (0.48 + 0.52 * (hl_margin**0.50)) * sub_tip * (0.98 - 0.06 * (u_rib**2)) * rng.uniform(0.90, 1.03, n_s),
        0.45,
        1.04,
    )
    s_eval = s * len_mult[:, None]
    idx0 = np.clip(np.floor(s_eval * (k_pts - 1)).astype(np.int32), 0, k_pts - 2)
    fr = np.clip(s_eval * (k_pts - 1) - idx0, 0.0, 1.0)[..., None]
    rows = np.arange(n_s)[:, None]
    curves = curves[rows, idx0] * (1.0 - fr) + curves[rows, idx0 + 1] * fr
    curves[:, 0, :] = r_pts + r_nrms * 0.020

    _, out_n, side_n = _frame_along_curves(curves, skull.center)
    part_dir = np.array([np.cos(part_az), 0.10, -np.sin(part_az)], dtype=np.float64)
    part_dir /= np.linalg.norm(part_dir) + 1e-8
    part_w = (0.0 if partless else 0.08) * side_sign * np.exp(-((np.abs(d_part) / 0.20) ** 2))
    n_canopy = out_n + part_dir[None, None, :] * (part_w[:, None] * (1.0 - smoothstep(0.0, 0.22, s)))[..., None]
    n_canopy /= np.linalg.norm(n_canopy, axis=-1, keepdims=True) + 1e-8

    v_top = np.clip((v_rib[:, None] + 0.75) / 1.55, 0.0, 1.0)
    n_rib = (
        out_n * (0.76 + 0.24 * v_top)[..., None]
        + side_n * (0.42 * u_rib[:, None] + 0.36 * (u_rib[:, None] ** 3) + 0.14 * np.sin(sub_ph_rib))[..., None]
    )
    n_rib /= np.linalg.norm(n_rib, axis=-1, keepdims=True) + 1e-8

    w_rel = smoothstep(0.18, 0.50, s) * (0.35 + 0.65 * hl_margin)[:, None]
    lock_nrms = (
        n_canopy * (1.0 - w_rel[..., None]) + np.where(is_tier0[:, None, None], n_canopy, n_rib) * w_rel[..., None]
    )
    lock_nrms /= np.linalg.norm(lock_nrms, axis=-1, keepdims=True) + 1e-8

    crown_ao = 0.86 + 0.14 * smoothstep(0.0, 0.30, s)
    sub_ao = 0.74 + 0.26 * (0.5 + 0.5 * np.cos(sub_ph_rib))
    wave_crest_ao = 0.78 + 0.22 * np.sin(s * wave_freq + cl_wave_ph + tier2_ph)
    t1_ao = groove_floor + (0.94 - groove_floor) * (
        (1.0 - 0.86 * (u_rib[:, None] ** 2)) ** 1.35
    ) * sub_ao * wave_crest_ao * (0.48 + 0.52 * v_top)
    t2_ao = (groove_floor + 0.08) + (0.92 - groove_floor) * (
        (1.0 - 0.82 * (u_rib[:, None] ** 2)) ** 1.25
    ) * sub_ao * wave_crest_ao * (0.55 + 0.45 * v_top) * 1.08
    t0_ao = (0.72 + 0.28 * crown_ao) * (1.0 - 0.74 * smoothstep(0.16, 0.48, s))
    tier_ao = np.where(is_tier0[:, None], t0_ao, np.where(is_tier2[:, None], t2_ao, t1_ao))

    el_r = foll['el_root'][:, None]
    pw_s = 0.036 + 0.008 * np.sin(el_r * 17.0 + 0.6)
    part_shadow = (
        1.0
        if partless
        else (
            1.0
            - (part_shadow_strength + 0.05 * np.cos(el_r * 23.0))
            * np.exp(-((np.abs(d_part)[:, None] / pw_s) ** 2))
            * (1.0 - smoothstep(0.0, 0.18, s))
            * hl_margin[:, None]
        )
    )
    cl_tone = rng.uniform(0.88, 1.06, n_clumps)[clump_gid, None]
    groove_ao = np.clip(((1.0 - w_rel) * crown_ao + w_rel * tier_ao) * cl_tone * part_shadow, 0.14, canopy_ao_max)

    sub_tone = rng.random(n_subs)[sub_uid]
    cl_tone_id = rng.random(n_clumps)[clump_gid]
    sub_stripe = 0.5 + 0.5 * np.cos(11.0 * np.pi * u_rib + cl_sub_off[:, 0])
    strand_id = np.clip(
        0.34 * cl_tone_id + 0.32 * sub_tone + 0.22 * sub_stripe + 0.12 * rng.random(n_s), 0.0, 1.0
    ).astype(np.float32)
    rad_scale = np.clip(
        (0.68 + 0.38 * (hl_margin**0.55))
        * rng.uniform(0.92, 1.16, n_s)
        * np.where(is_fly, 0.58, np.where(is_tier0, 1.24, 1.0)),
        0.52,
        1.44,
    ).astype(np.float32)

    order = np.lexsort((strand_id, clump_gid, tier_id))
    main_lock = (curves[order], lock_nrms[order], groove_ao[order], strand_id[order], rad_scale[order])
    back_lock = _build_scalp_backing_layer(skull, foll, base_curve, part_az, partless, rng)
    all_locks = [main_lock, back_lock]
    if extra_locks:
        all_locks.extend(extra_locks)

    return assemble_lock_groom(
        skull,
        all_locks,
        ear_tuck=ear_tuck,
        crown_clamp=crown_clamp,
        min_clear_cm=min_clear_cm,
        part_x=None,
        kind='hair',
    )
