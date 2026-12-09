# (V2 SOTA 2026) MetaHuman 3-Zone Geodesic Facial Groom + Exact M_Face UV Ear-Seam Mapping (`|u - 0.5| < 0.392`).
import numpy as np
from scipy.spatial import cKDTree
from sota_groom_ops import bishop_frames, eval_3d_fbm
from strand_groom_core import (
    _R2_A1,
    _R2_A2,
    SkullField,
    bake_volumetric_strand_lighting,
    compute_root_silver_zone,
    smoothstep,
)


def _oral_and_nose_keepout(pts):
    """Strictly excludes inner oral pouch, upper/lower vermilion lips, and nostrils."""
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    ax = np.abs(x)
    y_up = -2.40 - 0.145 * (np.minimum(ax, 2.7) ** 2)
    y_lo = -4.46 + 0.155 * (np.minimum(ax, 2.7) ** 2)
    in_lips = (
        smoothstep(2.58, 2.34, ax)
        * smoothstep(y_lo - 0.06, y_lo + 0.10, y)
        * smoothstep(y_up + 0.06, y_up - 0.08, y)
        * smoothstep(9.2, 10.2, z)
    )
    in_pouch = (
        smoothstep(2.75, 2.40, ax)
        * smoothstep(-4.35, -3.95, y)
        * smoothstep(-2.45, -2.75, y)
        * smoothstep(11.28, 10.95, z)
    )
    in_nose = smoothstep(-1.54, -1.36, y) * smoothstep(2.2, 1.5, ax) * smoothstep(9.5, 10.4, z)
    return (1.0 - in_lips) * (1.0 - in_pouch) * (1.0 - in_nose)


def _beard_follicle_density(pts, style='warrior'):
    is_emir, is_trim = style == 'emir', style == 'chancellor'
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    ax = np.abs(x)
    keep = _oral_and_nose_keepout(pts)

    y_st_top = -1.52 - 0.10 * (ax**1.8)
    y_st_bot = -2.40 - 0.145 * (np.minimum(ax, 2.75) ** 2)
    stache_w = 2.94 if is_trim else (2.88 if not is_emir else 3.04)
    stache = (
        smoothstep(stache_w + 0.25, stache_w - 0.35, ax)
        * smoothstep(y_st_top + 0.14, y_st_top - 0.16, y)
        * smoothstep(y_st_bot - 0.06, y_st_bot + 0.10, y)
        * smoothstep(9.3, 10.3, z)
    )
    phil_dip = 1.0 - (0.24 if is_emir else 0.36) * np.exp(-((ax / 0.22) ** 2)) * smoothstep(-1.95, -1.55, y)
    stache *= phil_dip

    in_c = np.clip((-3.3 - y) / 1.5, 0.0, 1.0)
    join_x = (2.82 - 0.32 * in_c) if is_trim else (2.86 - 0.16 * in_c)
    join_hw = 0.56 if is_trim else (0.64 if not is_emir else 0.82)
    connector = (
        np.exp(-(((ax - join_x) / join_hw) ** 2))
        * smoothstep(-2.50, -3.05, y)
        * smoothstep(-5.45, -4.60, y)
        * smoothstep(8.5, 9.8, z)
    )

    soul = (
        np.exp(-((ax / (0.56 if is_trim else 0.62)) ** 2.2))
        * smoothstep(-4.40, -4.58, y)
        * smoothstep(-5.90, -5.20, y)
        * smoothstep(9.7, 10.6, z)
    )

    if is_trim:
        taper_w = 2.85 - 0.65 * np.clip((-6.0 - y) / 2.8, 0.0, 1.0)
        jaw = (
            smoothstep(taper_w + 0.28, taper_w - 0.42, ax)
            * smoothstep(-4.50, -5.15, y)
            * smoothstep(-9.35, -8.15, y)
            * smoothstep(7.4, 9.0, z)
        )
        sideburn = np.zeros_like(jaw)
    else:
        cheek_y = (-3.72 if is_emir else -4.68) + (0.095 if is_emir else 0.098) * (ax**2) - 0.0028 * (ax**3)
        below_cheek = smoothstep(cheek_y + 0.35, cheek_y - 0.65, y)
        above_throat = smoothstep(-10.2 if is_emir else -9.4, -8.4 if is_emir else -7.9, y)
        # UV seam handles ear pinna cleanly, so front_jaw & sideburn can hug right up to pre-auricular tragus crease!
        front_jaw = smoothstep(0.65, 1.45, z + 0.35 * np.maximum(0.0, -3.0 - y))
        jaw = below_cheek * above_throat * front_jaw * smoothstep(8.20, 7.10, ax)
        sb_top = 2.65 if is_emir else 2.25
        sideburn = (
            smoothstep(5.70, 6.22, ax)
            * smoothstep(-3.2, -1.4, y)
            * smoothstep(sb_top + 0.4, sb_top - 0.5, y)
            * smoothstep(0.85, 1.45, z)
            * smoothstep(4.20, 3.25, z)
        )

    hol_x, hol_sx = (1.30, 0.52) if not is_emir and not is_trim else ((1.22, 0.48) if is_trim else (1.26, 0.40))
    hollow = np.exp(-(((ax - hol_x) / hol_sx) ** 2 + ((y - (-4.82)) / 0.44) ** 2)) * (0.68 if is_emir else 0.88)
    body = np.maximum(np.maximum(jaw, sideburn) * (1.0 - hollow), np.maximum(connector, soul))
    return np.clip(np.maximum(stache, body) * keep, 0.0, 1.0)


def _sample_face_beard_follicles(skull: SkullField, ict_uv, weight_fn, n_target, seed):
    """Samples beard follicles on M_Face enforcing sub-millimeter pre-auricular UV ear seam (`|u - 0.5| < 0.392`)."""
    v, vn, tri = skull.ict_pos, skull.ict_nrm, skull.face_tris
    u_vert = ict_uv[:, 0]
    p0, p1, p2 = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    u0_v, u1_v, u2_v = u_vert[tri[:, 0]], u_vert[tri[:, 1]], u_vert[tri[:, 2]]
    centers = (p0 + p1 + p2) / 3.0
    uc = (u0_v + u1_v + u2_v) / 3.0
    areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=-1)
    tri_mass = areas * np.clip(weight_fn(centers), 0.0, 1.0) * smoothstep(0.394, 0.386, np.abs(uc - 0.5))

    keep = tri_mass > 1e-6
    tri_sub = tri[keep]
    p0, p1, p2 = p0[keep], p1[keep], p2[keep]
    n0, n1, n2 = vn[tri_sub[:, 0]], vn[tri_sub[:, 1]], vn[tri_sub[:, 2]]
    u0_v, u1_v, u2_v = u0_v[keep], u1_v[keep], u2_v[keep]
    probs = tri_mass[keep] / tri_mass[keep].sum()

    rng = np.random.default_rng(seed)
    n_draw = int(n_target * 1.45)
    expected = probs * n_draw
    counts = np.floor(expected).astype(np.int32)
    rem = n_draw - int(counts.sum())
    if rem > 0:
        frac = expected - counts
        counts[rng.choice(len(counts), size=rem, replace=False, p=frac / (frac.sum() + 1e-12))] += 1

    tri_ids = np.repeat(np.arange(len(tri_sub), dtype=np.int32), counts)
    k_seq = np.arange(len(tri_ids), dtype=np.float64)
    a1 = (rng.uniform(0.0, 1.0, len(tri_sub))[tri_ids] + k_seq * _R2_A1) % 1.0
    a2 = (rng.uniform(0.0, 1.0, len(tri_sub))[tri_ids] + k_seq * _R2_A2) % 1.0
    fold = (a1 + a2) > 1.0
    a1, a2 = np.where(fold, 1.0 - a1, a1), np.where(fold, 1.0 - a2, a2)
    a0 = 1.0 - a1 - a2

    pts = a0[:, None] * p0[tri_ids] + a1[:, None] * p1[tri_ids] + a2[:, None] * p2[tri_ids]
    nrms = a0[:, None] * n0[tri_ids] + a1[:, None] * n1[tri_ids] + a2[:, None] * n2[tri_ids]
    nrms /= np.linalg.norm(nrms, axis=-1, keepdims=True) + 1e-8
    u_pts = a0 * u0_v[tri_ids] + a1 * u1_v[tri_ids] + a2 * u2_v[tri_ids]
    nearest_corner = np.where(a0 >= np.maximum(a1, a2), 0, np.where(a1 >= a2, 1, 2))
    bind_vi = tri_sub[tri_ids, nearest_corner].astype(np.uint16)

    w_ex = np.clip(weight_fn(pts), 0.0, 1.0) * smoothstep(0.392, 0.386, np.abs(u_pts - 0.5))
    acc = (np.abs(u_pts - 0.5) < 0.392) & (rng.random(len(pts)) < (w_ex**0.72))
    pts, nrms, bind_vi, w_ex = pts[acc], nrms[acc], bind_vi[acc], w_ex[acc]
    if len(pts) > n_target:
        sel = rng.choice(len(pts), size=n_target, replace=False)
        pts, nrms, bind_vi, w_ex = pts[sel], nrms[sel], bind_vi[sel], w_ex[sel]
    return pts, nrms, bind_vi, w_ex


def build_strand_beard(skull: SkullField, ict_uv: np.ndarray, style='warrior'):
    """Synthesizes 3-Zone MetaHuman Facial Groom (10% vellus fade + 32% opaque fleece + 58% sculpted CK3 tuft locks)."""
    is_emir, is_trim = style == 'emir', style == 'chancellor'
    is_war = not is_emir and not is_trim
    n_target = 38000 if is_emir else (25000 if is_trim else 34000)
    k_pts = 10
    seed = 505 if is_emir else (303 if is_trim else 202)
    rng = np.random.default_rng(seed)

    r_pts, r_nrm, b_vi, r_w = _sample_face_beard_follicles(
        skull, ict_uv, lambda p: _beard_follicle_density(p, style=style), n_target, seed
    )
    n_s = len(r_pts)
    x, y, z = r_pts[:, 0], r_pts[:, 1], r_pts[:, 2]
    ax = np.abs(x)
    sx = np.where(x >= 0.0, 1.0, -1.0)

    # 3-Zone partition: Pass-2 vellus cheek fade (10%) | Dense under-fleece (32%) | Voronoi-clumped pointed locks (58%)
    is_vellus = ((r_w < 0.40) & (rng.random(n_s) < 0.38)) | (rng.random(n_s) < 0.05)
    is_under = (~is_vellus) & (rng.random(n_s) < 0.36)
    is_lock = (~is_vellus) & (~is_under)

    # Macro (~80) & Meso (~380) geodesic Voronoi tuft seeds via cKDTree
    lock_idx = np.where(is_lock)[0]
    m_seeds = rng.choice(lock_idx, size=min(80, len(lock_idx)), replace=False)
    s_seeds = rng.choice(lock_idx, size=min(380, len(lock_idx)), replace=False)
    _, macro_id = cKDTree(r_pts[m_seeds]).query(r_pts)
    _, meso_id = cKDTree(r_pts[s_seeds]).query(r_pts)
    meso_jit = rng.normal(0.0, 0.055, (len(s_seeds), 3))[meso_id]
    meso_ph = rng.uniform(0.0, 2.0 * np.pi, len(s_seeds))[meso_id]
    meso_len_jit = rng.uniform(0.84, 1.16, len(s_seeds))[meso_id]
    meso_rand = rng.random(len(s_seeds))[meso_id]

    is_stache = (y > (-2.55 - 0.14 * np.minimum(ax, 2.8) ** 2)) & (ax < 3.05) & (z > 9.3)
    under_tuck = smoothstep(-6.3, -8.3, y)
    chin_center = np.exp(-((ax / 2.2) ** 2)) * smoothstep(-5.2, -7.4, y)

    flow_stache = np.column_stack(
        [
            sx * (0.34 + 0.40 * smoothstep(0.22, 2.2, ax)),
            -(0.90 - 0.16 * smoothstep(0.4, 2.4, ax)),
            -0.06 - 0.18 * smoothstep(1.2, 2.6, ax),
        ]
    )
    flow_beard = np.column_stack(
        [
            -x * (0.065 * under_tuck + (0.085 if is_trim else 0.025) * chin_center),
            -(1.0 - 0.56 * under_tuck),
            -0.12
            - (0.76 if is_war else (0.72 if is_trim else 0.58)) * under_tuck
            + (0.10 if is_emir else 0.0) * chin_center,
        ]
    )
    flow = np.where(is_stache[:, None], flow_stache, flow_beard) + np.where(
        is_lock[:, None], meso_jit, rng.normal(0.0, 0.04, (n_s, 3))
    )
    n_dot = (flow * r_nrm).sum(axis=-1, keepdims=True)
    flow -= np.minimum(0.0, n_dot) * r_nrm * 0.84
    flow /= np.linalg.norm(flow, axis=-1, keepdims=True) + 1e-8

    lock_base = 1.88 if is_emir else (1.58 if is_trim else 1.40)
    chin_boost = 1.0 + (0.32 if is_emir else (0.34 if is_trim else 0.24)) * chin_center
    stache_len = (1.02 if is_emir else (0.90 if is_trim else 0.88)) * (0.72 + 0.34 * smoothstep(0.0, 1.8, ax))
    len_lock = (
        np.where(
            is_stache,
            stache_len,
            lock_base * chin_boost * (0.62 + 0.38 * smoothstep(0.08, 0.50, r_w)) * (1.0 - 0.15 * under_tuck),
        )
        * meso_len_jit
        * rng.uniform(0.92, 1.08, n_s)
    )
    len_under = np.where(is_stache, stache_len * 0.62, rng.uniform(0.46, 0.74, n_s) * (0.72 + 0.28 * chin_center))
    len_vel = rng.uniform(0.25, 0.54, n_s)
    w_len = np.where(is_vellus, len_vel, np.where(is_under, len_under, len_lock))

    s = np.linspace(0.0, 1.0, k_pts)[None, :]
    arch_amp = np.where(is_vellus, 0.04, np.where(is_under, 0.06, 0.17 if is_emir else 0.13))
    arch_lift = 0.012 + w_len[:, None] * arch_amp[:, None] * np.sin(s * np.pi * 0.84) - w_len[:, None] * 0.06 * (s**2)
    curves = (
        r_pts[:, None, :]
        + flow[:, None, :] * (w_len[:, None] * (s**1.03))[..., None]
        + r_nrm[:, None, :] * arch_lift[..., None]
    )
    curves[:, 0, :] = r_pts + r_nrm * 0.012

    # Converge Layer-2 terminal locks cleanly into sculpted pointed CK3 tufts
    n_meso = len(s_seeds)
    c_meso_final = None
    for lv_id, n_lv, w_str in (
        (macro_id, len(m_seeds), 0.38 * smoothstep(0.14, 0.88, s)),
        (meso_id, n_meso, 0.66 * smoothstep(0.08, 0.78, s)),
    ):
        lv_v = lv_id[lock_idx]
        c_lv = np.zeros((n_lv, k_pts, 3), dtype=np.float64)
        cnt = np.bincount(lv_v, minlength=n_lv).astype(np.float64) + 1e-8
        for j in range(k_pts):
            for c in range(3):
                c_lv[:, j, c] = np.bincount(lv_v, weights=curves[lock_idx, j, c], minlength=n_lv) / cnt
        curves[lock_idx] = curves[lock_idx] * (1.0 - w_str)[..., None] + c_lv[lv_v] * w_str[..., None]
        if n_lv == n_meso:
            c_meso_final = c_lv

    tang_b, b1, b2 = bishop_frames(curves)
    curl_amp = np.where(is_lock[:, None], (0.068 if is_emir else 0.044) * smoothstep(0.18, 0.92, s), 0.0)
    curves += curl_amp[..., None] * (
        np.sin(s * 5.6 + meso_ph[:, None])[..., None] * b1 + np.cos(s * 5.6 + meso_ph[:, None])[..., None] * b2
    )
    curves += (
        eval_3d_fbm(curves, base_freq=0.55, octaves=2, seed=seed + 13)
        * np.where(is_lock[:, None, None], 0.085 if is_emir else 0.055, 0.015)
        * smoothstep(0.15, 0.85, s)[..., None]
    )

    curves[:, 0, :] = r_pts + r_nrm * 0.012
    curves = skull.collide_strands(curves, min_clear_cm=0.045, ear_tuck=False, crown_clamp=False)
    in_ear_v = (np.abs(curves[..., 0]) > 6.30) & (curves[..., 1] > -2.85) & (curves[..., 2] < 1.35)
    if in_ear_v.any():
        curves[..., 2] = np.where(in_ear_v, 1.40, curves[..., 2])

    if is_stache.any():
        st_sub = curves[is_stache]
        ax_st = np.abs(st_sub[..., 0])
        y_floor = (-3.15 if is_emir else -3.08) - 0.09 * (np.minimum(ax_st, 2.6) ** 2)
        st_sub[..., 1] = np.maximum(st_sub[..., 1], y_floor)
        curves[is_stache] = st_sub

    # Local meso-tuft cylindrical relief normal + deep inter-tuft crevices
    tuft_off = curves - c_meso_final[meso_id]
    tuft_off -= (tuft_off * tang_b).sum(axis=-1, keepdims=True) * tang_b
    tuft_dist = np.linalg.norm(tuft_off, axis=-1, keepdims=True) + 1e-6
    tuft_rad = tuft_off / tuft_dist
    tuft_w = np.where(is_lock[:, None], 0.44 * smoothstep(0.12, 0.55, s), 0.14)[..., None]
    lock_nrms = r_nrm[:, None, :] * (1.0 - tuft_w) + tuft_rad * tuft_w
    lock_nrms /= np.linalg.norm(lock_nrms, axis=-1, keepdims=True) + 1e-8

    outer_crest = np.clip((tuft_rad * r_nrm[:, None, :]).sum(axis=-1) * 0.5 + 0.5, 0.0, 1.0)
    ao_base = np.where(
        is_under[:, None], 0.12 + 0.18 * s, (0.22 + 0.78 * outer_crest) * (0.38 + 0.62 * smoothstep(0.0, 0.42, s))
    )
    groove_ao = np.clip(ao_base * (0.72 + 0.28 * meso_rand[:, None]), 0.08, 1.0)
    strand_id = np.clip(
        0.42 * rng.random(n_s) + 0.38 * meso_rand + 0.20 * rng.random(len(m_seeds))[macro_id], 0.0, 1.0
    ).astype(np.float32)

    is_rim_wisp = is_lock & (rng.random(n_s) < 0.08)
    rad_scale = np.where(
        is_vellus,
        rng.uniform(0.33, 0.46, n_s),
        np.where(
            is_rim_wisp,
            rng.uniform(0.36, 0.47, n_s),
            np.where(is_under, rng.uniform(1.16, 1.42, n_s), rng.uniform(0.76, 1.18, n_s)),
        ),
    ).astype(np.float32)

    order = np.lexsort((strand_id, meso_id, macro_id))
    curves, lock_nrms, groove_ao, b_vi, strand_id, rad_scale = (
        curves[order],
        lock_nrms[order],
        groove_ao[order],
        b_vi[order],
        strand_id[order],
        rad_scale[order],
    )
    t_key, t_sky = bake_volumetric_strand_lighting(skull, curves, groove_ao, rad_scale, kind='beard')
    return {
        'kind': 'beard',
        'curves': curves.astype(np.float32),
        'lock_nrms': lock_nrms.astype(np.float32),
        't_key': t_key,
        't_sky': t_sky.astype(np.float32),
        'bind_vi': b_vi.astype(np.uint16),
        'strand_id': strand_id,
        'rad_scale': rad_scale,
        'track_decay': np.full(n_s, 0.96, dtype=np.float32),
        'silver_zone': compute_root_silver_zone(curves[:, 0, :], kind='beard'),
    }
