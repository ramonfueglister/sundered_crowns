# (V2 SOTA 2026) Hierarchical 3-Stage Surface-Voronoi Clumping, Bishop-Frame Helical Wave & 3D FBM Hair Engine.
import numpy as np
from scipy.spatial import cKDTree
from strand_groom_core import SkullField, smoothstep
from strand_lock_tube import assemble_lock_groom, resample_catmull_rom
from strand_scalp_flow import _build_scalp_backing_layer, _frame_along_curves


def eval_3d_fbm(pts, base_freq=0.36, octaves=3, seed=101):
    """Evaluates continuous multi-octave 3D spatial curl-wave FBM displacement across `(N, K, 3)` world coordinates."""
    rng = np.random.default_rng(seed)
    out = np.zeros_like(pts, dtype=np.float64)
    x, y, z = pts[..., 0], pts[..., 1], pts[..., 2]
    amp, freq = 1.0, float(base_freq)
    norm_sum = 0.0
    for _ in range(octaves):
        p0, p1, p2 = rng.uniform(0.0, 2.0 * np.pi, 3)
        dx = np.sin(y * freq + p0) * np.cos(z * freq * 0.87 + p1)
        dy = np.sin(z * freq + p2) * np.cos(x * freq * 0.87 + p0) * 0.65
        dz = np.sin(x * freq + p1) * np.cos(y * freq * 0.87 + p2)
        out[..., 0] += amp * dx
        out[..., 1] += amp * dy
        out[..., 2] += amp * dz
        norm_sum += amp
        amp *= 0.48
        freq *= 2.05
    return out / (norm_sum + 1e-8)


def bishop_frames(curves):
    """Computes torsion-free parallel-transport `(T, B1, B2)` frames along `(N, K, 3)` curves."""
    n_s, k_pts, _ = curves.shape
    tang = np.zeros_like(curves, dtype=np.float64)
    tang[:, 1:-1, :] = curves[:, 2:, :] - curves[:, :-2, :]
    tang[:, 0, :] = curves[:, 1, :] - curves[:, 0, :]
    tang[:, -1, :] = curves[:, -1, :] - curves[:, -2, :]
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8

    b1 = np.zeros_like(tang)
    up = np.broadcast_to(np.array([0.0, 1.0, 0.0]), (n_s, 3)).copy()
    par = np.abs(tang[:, 0, 1]) > 0.92
    up[par] = np.array([1.0, 0.0, 0.0])
    v0 = up - (up * tang[:, 0, :]).sum(axis=-1, keepdims=True) * tang[:, 0, :]
    v0 /= np.linalg.norm(v0, axis=-1, keepdims=True) + 1e-8
    b1[:, 0, :] = v0
    for j in range(1, k_pts):
        tk = tang[:, j, :]
        vj = b1[:, j - 1, :] - (b1[:, j - 1, :] * tk).sum(axis=-1, keepdims=True) * tk
        vj /= np.linalg.norm(vj, axis=-1, keepdims=True) + 1e-8
        b1[:, j, :] = vj
    b2 = np.cross(tang, b1)
    b2 /= np.linalg.norm(b2, axis=-1, keepdims=True) + 1e-8
    return tang, b1, b2


def _interp_guides_rbf(fol_pts, guide_list, side_mask, k_pts, k_nn=6):
    """Smooth k=6 geodesic Gaussian-RBF streamline interpolation strictly inside one parting hemisphere."""
    idx_side = np.where(side_mask)[0]
    if len(idx_side) == 0 or len(guide_list) == 0:
        return np.zeros((0, k_pts, 3), dtype=np.float64)
    g_arr = np.array([resample_catmull_rom(g, k_pts) for g in guide_list], dtype=np.float64)
    g_roots = g_arr[:, 0, :]
    k_use = min(k_nn, len(g_arr))
    dists, ii = cKDTree(g_roots).query(fol_pts[idx_side], k=k_use)
    if k_use == 1:
        dists, ii = dists[:, None], ii[:, None]
    sigma = max(1.5, float(np.median(dists[:, 0])) * 1.65)
    w = np.exp(-((dists / sigma) ** 2)) + 1e-4
    w /= w.sum(axis=1, keepdims=True)
    return (g_arr[ii] * w[:, :, None, None]).sum(axis=1)


def _voronoi_clump_level(curves, r_pts, side_sign, n_seeds, weight_s, s, rng, lock_mask):
    """Clusters movable scalp strands via surface Voronoi seeds per hemisphere and returns mean clump curve & IDs."""
    n_s = len(r_pts)
    clump_gid = np.arange(n_s, dtype=np.int32)
    valid = np.where(lock_mask)[0]
    if len(valid) < 8 or n_seeds <= 0:
        return curves, clump_gid

    seeds_all = []
    for sx in (-1.0, 1.0):
        cand = valid[side_sign[valid] == sx]
        if len(cand) == 0:
            continue
        k_s = min(max(4, n_seeds // 2), len(cand))
        seeds_all.append(rng.choice(cand, size=k_s, replace=False))
    if not seeds_all:
        return curves, clump_gid

    seed_idx = np.concatenate(seeds_all)
    n_c = len(seed_idx)
    c_curves = np.zeros((n_c, curves.shape[1], 3), dtype=np.float64)
    for sx in (-1.0, 1.0):
        m_s = side_sign[seed_idx] == sx
        m_r = lock_mask & (side_sign == sx)
        if not m_s.any() or not m_r.any():
            continue
        loc_seeds = np.where(m_s)[0]
        _, nn = cKDTree(r_pts[seed_idx[loc_seeds]]).query(r_pts[m_r])
        clump_gid[np.where(m_r)[0]] = loc_seeds[nn]

    # Average terminal strands into smooth macro/meso guide curves so clumps follow organic flow centers
    loc_v = np.where(lock_mask)[0]
    g_v = clump_gid[loc_v]
    cnt = np.bincount(g_v, minlength=n_c).astype(np.float64)
    for j in range(curves.shape[1]):
        for c in range(3):
            sums = np.bincount(g_v, weights=curves[loc_v, j, c], minlength=n_c)
            c_curves[:, j, c] = np.where(cnt > 0, sums / np.maximum(cnt, 1.0), curves[seed_idx, j, c])

    if weight_s.ndim == 2 and weight_s.shape[0] == 1:
        w_l = weight_s[0]
        curves[loc_v] = curves[loc_v] * (1.0 - w_l)[None, :, None] + c_curves[g_v] * w_l[None, :, None]
    else:
        w_loc = weight_s[loc_v] if weight_s.ndim == 2 else weight_s[None, :]
        curves[loc_v] = curves[loc_v] * (1.0 - w_loc)[..., None] + c_curves[g_v] * w_loc[..., None]
    return curves, clump_gid


def synthesize_sota_hierarchical_groom(
    skull: SkullField,
    foll,
    guides_l,
    guides_r,
    k_pts=16,
    part_az=0.0,
    partless=False,
    macro_clumps=72,
    meso_clumps=420,
    clump_str=(0.38, 0.56),
    curl_rad_cm=0.18,
    curl_turns=1.8,
    fbm_amp_cm=0.22,
    vellus_frac=0.075,
    flyaway_frac=0.065,
    ear_tuck=True,
    crown_clamp=False,
    min_clear_cm=0.18,
    part_shadow_strength=0.52,
    canopy_ao_max=0.82,
    root_lift_cm=0.40,
    extra_locks=None,
    seed=101,
):
    """Synthesizes a 2026 SOTA scalp-born hierarchical groom (3-stage Voronoi clumps + Bishop curl + 3D FBM + Pass-2 wisps)."""
    rng = np.random.default_rng(seed)
    r_pts, r_nrms = foll['pts'], foll['nrms']
    d_part, side_sign, hl_margin = foll['d_part'], foll['side_sign'], foll['hl_margin']
    n_s = len(r_pts)
    s = np.linspace(0.0, 1.0, k_pts)[None, :]

    base_curve = np.zeros((n_s, k_pts, 3), dtype=np.float64)
    left_m = side_sign < 0.0
    right_m = ~left_m
    base_curve[left_m] = _interp_guides_rbf(r_pts, guides_l, left_m, k_pts, k_nn=6)
    base_curve[right_m] = _interp_guides_rbf(r_pts, guides_r, right_m, k_pts, k_nn=6)

    # Shift interpolated streamline cleanly to exact follicle root with smooth decay
    anchor_decay = ((1.0 - smoothstep(0.0, 0.36, s)) ** 1.15)[..., None]
    base_curve = base_curve + (r_pts - base_curve[:, 0, :])[:, None, :] * anchor_decay

    if not partless:
        lat_dir = np.array([np.cos(part_az), 0.0, -np.sin(part_az)], dtype=np.float64)
        up_b = np.cross(r_nrms, lat_dir[None, :])
        up_b /= np.linalg.norm(up_b, axis=-1, keepdims=True) + 1e-8
        w_pf = ((1.0 - smoothstep(0.0, 0.22, np.abs(d_part))) * smoothstep(0.18, 0.65, hl_margin))[:, None]
        lat_off = ((base_curve - r_pts[:, None, :]) * lat_dir[None, None, :]).sum(axis=-1)
        base_curve -= lat_dir[None, None, :] * (lat_off * w_pf * (1.0 - smoothstep(0.08, 0.32, s)))[..., None]
        base_curve += up_b[:, None, :] * (w_pf * 0.45 * s * ((1.0 - smoothstep(0.08, 0.42, s)) ** 1.15))[..., None]

    root_loft = root_lift_cm * (0.35 + 0.65 * hl_margin)[:, None]
    base_curve = base_curve + r_nrms[:, None, :] * (root_loft * smoothstep(0.0, 0.24, s) * (1.0 - 0.5 * s))[..., None]
    base_curve[:, 0, :] = r_pts + r_nrms * 0.020

    # Vellus hairline baby-hairs (6-15 mm soft Pass-2 translucent fringe) vs terminal hairs + flyaways
    is_vellus = (hl_margin < 0.22) & (rng.random(n_s) < vellus_frac * 3.8)
    is_fly = (~is_vellus) & (rng.random(n_s) < flyaway_frac)
    term_mask = ~is_vellus

    # Trim length: vellus short baby-hairs (0.10..0.24); terminal modulated smoothly by hairline margin & rng
    term_len = np.clip((0.56 + 0.44 * (hl_margin**0.45)) * rng.uniform(0.84, 1.02, n_s), 0.42, 1.02)
    vel_len = rng.uniform(0.10, 0.23, n_s)
    len_mult = np.where(is_vellus, vel_len, term_len)
    s_ev = s * len_mult[:, None]
    i0 = np.clip(np.floor(s_ev * (k_pts - 1)).astype(np.int32), 0, k_pts - 2)
    fr = np.clip(s_ev * (k_pts - 1) - i0, 0.0, 1.0)[..., None]
    rows = np.arange(n_s)[:, None]
    curves = base_curve[rows, i0] * (1.0 - fr) + base_curve[rows, i0 + 1] * fr
    curves[:, 0, :] = r_pts + r_nrms * 0.020

    # 3-Stage Hierarchical Surface-Voronoi Clumping (Macro -> Meso -> Micro)
    w_macro = clump_str[0] * (smoothstep(0.16, 0.74, s) ** 0.90)
    curves, macro_id = _voronoi_clump_level(curves, r_pts, side_sign, macro_clumps, w_macro, s, rng, term_mask)
    w_meso = clump_str[1] * (smoothstep(0.07, 0.48, s) ** 0.85)
    curves, meso_id = _voronoi_clump_level(curves, r_pts, side_sign, meso_clumps, w_meso, s, rng, term_mask)
    w_micro = 0.26 * smoothstep(0.04, 0.35, s)
    curves, _ = _voronoi_clump_level(curves, r_pts, side_sign, meso_clumps * 4, w_micro, s, rng, term_mask)

    # Bishop Parallel-Transport Helical Curl + Continuous 3D Spatial FBM + Translucent Flyaway Halo
    _, b1, b2 = bishop_frames(curves)
    meso_ph = rng.uniform(0.0, 2.0 * np.pi, n_s)[meso_id]
    curl_env = np.where(is_vellus[:, None], 0.10, 1.0) * smoothstep(0.12, 0.46, s)
    ang_w = s * (2.0 * np.pi * curl_turns) + meso_ph[:, None]
    curves += curl_rad_cm * curl_env[..., None] * (np.sin(ang_w)[..., None] * b1 + np.cos(ang_w)[..., None] * b2)

    fbm = eval_3d_fbm(curves, base_freq=0.36, octaves=3, seed=seed + 19)
    fbm_w = np.where(is_vellus[:, None], 0.18, 1.0) * fbm_amp_cm * smoothstep(0.08, 0.55, s)
    curves += fbm * fbm_w[..., None]

    if is_fly.any():
        fly_out = np.where(is_fly[:, None], rng.uniform(0.22, 0.52, n_s)[:, None] * smoothstep(0.22, 0.88, s), 0.0)
        fly_lat = np.where(is_fly[:, None], rng.normal(0.0, 0.26, n_s)[:, None] * smoothstep(0.22, 0.88, s), 0.0)
        _, out_f, side_f = _frame_along_curves(curves, skull.center)
        curves += out_f * fly_out[..., None] + side_f * fly_lat[..., None]
    curves[:, 0, :] = r_pts + r_nrms * 0.020

    # Natural subtle sub-clump radial normal (NO flat 62% ribbon slabs!) + volumetric groove AO
    _, out_n, _ = _frame_along_curves(curves, skull.center)
    lock_nrms = out_n
    macro_ao = 0.78 + 0.22 * rng.random(n_s)[macro_id]
    meso_ao = 0.72 + 0.28 * rng.random(n_s)[meso_id]
    pw_s = 0.036 + 0.008 * np.sin(foll['el_root'][:, None] * 17.0 + 0.6)
    part_shadow = (
        1.0
        if partless
        else (
            1.0
            - (part_shadow_strength + 0.06 * np.cos(foll['el_root'][:, None] * 21.0))
            * np.exp(-((np.abs(d_part)[:, None] / pw_s) ** 2))
            * (1.0 - smoothstep(0.0, 0.22, s))
            * hl_margin[:, None]
        )
    )
    groove_ao = np.clip(
        (0.36 + 0.64 * smoothstep(0.0, 0.30, s)) * macro_ao[:, None] * meso_ao[:, None] * part_shadow,
        0.16,
        canopy_ao_max,
    )

    m_tone = rng.random(n_s)[meso_id]
    strand_id = np.clip(0.32 * rng.random(n_s)[macro_id] + 0.36 * m_tone + 0.32 * rng.random(n_s), 0.0, 1.0).astype(
        np.float32
    )
    rad_base = np.where(
        is_vellus,
        rng.uniform(0.32, 0.45, n_s),
        np.where(
            is_fly,
            rng.uniform(0.36, 0.47, n_s),
            np.clip((0.72 + 0.42 * (hl_margin**0.5)) * rng.uniform(0.84, 1.18, n_s), 0.58, 1.32),
        ),
    )
    rad_scale = rad_base.astype(np.float32)

    order = np.lexsort((strand_id, meso_id, macro_id))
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
