# (V2 SOTA 2026) Packs Blender 5.1.2 Geometry-Nodes Multi-Tier 3D Hair Grooms + 3D Beard Locks + 3D Brows into
# `public/portrait_v2/hair_strands_v2.bin.gz` (`HST2` format with BVHTree + volumetric Beer-Lambert AO).
import gzip
import json
import os
import struct
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cc0_body_drape import build_cape_carrier, compute_normals, load_posed_cc0_carrier, smoothstep
from cc0_mantles import build_standing_neck_collar
from ict_io import compute_ict_skin
from strand_beards import build_strand_beard
from strand_braids import synthesize_3strand_braid_fibers
from strand_groom_core import (
    SkullField,
    bake_volumetric_strand_lighting,
    compute_root_silver_zone,
)
from strand_lock_tube import build_3d_eyebrow_strands

SCALE_CM = 0.011
DEFAULT_BLENDER_NPZ = '/Users/ramonfuglister/.gemini/antigravity/brain/8c015dff-4365-4298-9dbc-0038fed71992/scratch/blender_ck3_groom_out.npz'


def _load_packed_ict_with_uv(path):
    with gzip.open(path, 'rb') as f:
        raw = f.read()
    assert raw[:4] == b'ICV2'
    h_len = struct.unpack('<I', raw[4:8])[0]
    header = json.loads(raw[8 : 8 + h_len].decode('utf-8'))
    off = 8 + h_len
    nv = header['nv']
    pos = np.frombuffer(raw, dtype='<f4', count=nv * 3, offset=off).reshape(nv, 3).copy()
    off += nv * 12
    uv = np.frombuffer(raw, dtype='<f4', count=nv * 2, offset=off).reshape(nv, 2).copy()
    off += nv * 8
    submeshes = {}
    for sm in header['submeshes']:
        c = sm['count']
        submeshes[sm['name']] = np.frombuffer(raw, dtype='<u4', count=c, offset=off).copy()
        off += c * 4
    return pos, uv, submeshes


def _shoulder_collider(carrier, extra_pad_cm=0.65, collar_mesh=None):
    """Builds contrapposto-safe upper-shoulder & collar collision cloud (`y > -24 cm`) so long hair drapes over garments cleanly!"""
    cp = carrier['cloth_pos'].copy()
    cn = carrier['cloth_nrm'].copy()
    keep = cp[:, 1] > -24.5
    cp, cn = cp[keep], cn[keep]
    pad = extra_pad_cm * smoothstep(-10.5, -14.8, cp[:, 1])
    cp = cp + cn * pad[:, None]
    if collar_mesh is not None:
        col_p = collar_mesh[0].astype(np.float64)
        col_n = compute_normals(col_p, collar_mesh[4]).astype(np.float64)
        cp = np.vstack([cp, col_p + col_n * 0.25])
        cn = np.vstack([cn, col_n])
    return cp, cn


def _build_eleanor_braids(skull: SkullField):
    """Synthesizes Eleanor's sculpted 3-plait side crown braids, top coronet braid & low occipital bun ring at k_pts=20."""
    braid_specs = []
    for idx_sx, sx in enumerate((-1.0, 1.0)):
        t = np.linspace(0.0, 1.0, 28)
        az_b = sx * (0.28 + t * (np.pi - 0.44))
        el_b = 0.86 * ((1.0 - t) ** 1.06) - 0.38 * (t**1.15) + 0.10 * np.sin(t * np.pi)
        b_pts = skull.skull_pts(az_b, el_b, 1.24 + 0.24 * np.sin(t * np.pi))
        braid_specs.append(
            synthesize_3strand_braid_fibers(
                skull, b_pts, 3400, tube_r=1.08, orbit_r=0.56, freq=8.0, k_pts=20, seed=1510 + idx_sx
            )
        )
    a_top = np.linspace(-1.55, 1.55, 28)
    top_pts = skull.skull_pts(a_top, 1.08 - 0.38 * (np.abs(a_top) / 1.55) ** 1.35, 1.22)
    braid_specs.append(
        synthesize_3strand_braid_fibers(skull, top_pts, 2400, tube_r=0.98, orbit_r=0.50, freq=8.5, k_pts=20, seed=1515)
    )
    a_bun = np.linspace(0.0, 2.0 * np.pi, 26)
    bun_pts = np.column_stack([4.25 * np.cos(a_bun), -2.9 + 2.45 * np.sin(a_bun), -8.8 - 0.6 * np.cos(a_bun * 2.0)])
    braid_specs.append(
        synthesize_3strand_braid_fibers(skull, bun_pts, 1800, tube_r=0.96, orbit_r=0.48, freq=7.5, k_pts=20, seed=1518)
    )
    bc = np.concatenate([b[0] for b in braid_specs], axis=0).astype(np.float64)
    bn = np.concatenate([b[1] for b in braid_specs], axis=0).astype(np.float64)
    bg = np.clip((np.concatenate([b[2] for b in braid_specs], axis=0).astype(np.float64) - 0.14) / 0.86, 0.08, 1.0)
    bs = np.concatenate([b[3] for b in braid_specs], axis=0).astype(np.float32)
    br = np.concatenate([b[4] for b in braid_specs], axis=0).astype(np.float32)
    return bc, bn, bg, bs, br


def _build_parting_canopy(skull: SkullField, part_az: float, crown_clamp: bool, seed: int):
    """Build 76 sculpted 50-fiber upward-arching parting micro-locks (3,800 strands) from hl0+0.008 over the crown."""
    rng = np.random.default_rng(seed)
    n_locks, n_per = 76, 50
    n_tot = n_locks * n_per
    s = np.linspace(0.0, 1.0, 20, dtype=np.float64)[None, :]
    sx_l = np.where(np.arange(n_locks) % 2 == 0, -1.0, 1.0)
    d_az_l = rng.uniform(0.004, 0.28, size=n_locks)
    az0_l = part_az + sx_l * d_az_l
    ax_l = np.abs(az0_l)
    hl0_l = (0.542 if crown_clamp else 0.568) - 0.020 * np.cos(ax_l * 2.0) - 0.25 * smoothstep(0.62, 1.24, ax_l)
    el_min_l = hl0_l + 0.008
    # Concentrate 45% of micro-locks in the front parting V-window (u^1.65 biasing toward el_min_l)
    u_el = rng.uniform(0.0, 1.0, size=n_locks) ** 1.65
    el0_l = el_min_l + u_el * np.maximum(0.14, 1.36 - el_min_l)
    sweep_l = rng.uniform(0.30, 0.66, size=n_locks)
    peak_l = rng.uniform(0.18, 0.38, size=n_locks)

    lock_idx = np.repeat(np.arange(n_locks), n_per)
    sx = sx_l[lock_idx]
    jit_az = rng.normal(0.0, 0.010, size=n_tot)
    jit_el = rng.uniform(0.0, 0.024, size=n_tot)
    jit_lf = rng.normal(0.0, 0.045, size=n_tot)[:, None] * smoothstep(0.04, 0.35, s)
    az0 = az0_l[lock_idx] + jit_az
    el0 = np.maximum(hl0_l[lock_idx] + 0.006, el0_l[lock_idx] + jit_el)
    az_u = az0[:, None] + sx[:, None] * sweep_l[lock_idx, None] * (0.16 * s + 0.84 * (s**1.48))
    el_u = np.clip(el0[:, None] + 0.15 * np.sin(s * np.pi * 0.75) + 0.11 * (s**1.18), el0[:, None], 1.48)
    loft = np.maximum(
        0.045, 0.042 + peak_l[lock_idx, None] * np.sin(s * np.pi * 0.74) * (1.0 - 0.52 * (s**1.5)) + jit_lf
    )
    pts = skull.skull_pts(az_u.ravel(), el_u.ravel(), loft.ravel()).reshape(n_tot, 20, 3)

    # Plump sub-lock cylindrical normals & deepened parting-crease root lighting (zero pale highlight peak!)
    c_lock = pts.reshape(n_locks, n_per, 20, 3).mean(axis=1)[lock_idx]
    v_rad = pts - c_lock
    rad_d = np.linalg.norm(v_rad, axis=-1, keepdims=True) + 1e-6
    u_cyl = v_rad / rad_d
    rel = pts - skull.center[None, None, :]
    out_cran = rel / np.maximum(1e-6, np.linalg.norm(rel, axis=-1, keepdims=True))
    cyl_w = 0.58 * smoothstep(0.05, 0.28, s)[..., None]
    nrm = out_cran * (1.0 - cyl_w) + u_cyl * cyl_w
    nrm /= np.maximum(1e-6, np.linalg.norm(nrm, axis=-1, keepdims=True))
    shell_f = np.clip(rad_d[..., 0] / 0.22, 0.0, 1.0)
    root_ramp = 0.42 + 0.58 * smoothstep(0.0, 0.48, s)
    ao = np.clip((0.40 + 0.42 * shell_f) * root_ramp, 0.16, 0.88)
    lit = (0.38 + 0.34 * shell_f) * root_ramp * np.clip(0.56 + 0.44 * nrm[..., 1], 0.30, 1.0)
    sid = np.clip(0.55 * rng.random(n_locks)[lock_idx] + 0.45 * rng.random(n_tot), 0.0, 1.0).astype(np.float32)
    rads = rng.uniform(0.84, 1.06, size=n_tot).astype(np.float32)
    return pts, nrm, ao, lit.copy(), lit.copy(), sid, rads


def _finalize_blender_hair(sid, bdata, skull: SkullField, part_az=0.0, crown_clamp=False):
    curves = bdata[f'{sid}__curves'].astype(np.float64)
    lock_nrms = bdata[f'{sid}__lock_nrms'].astype(np.float64)
    groove_ao = bdata[f'{sid}__groove_ao'].astype(np.float64)
    bvh_key = bdata[f'{sid}__bvh_key'].astype(np.float64)
    bvh_sky = bdata[f'{sid}__bvh_sky'].astype(np.float64)
    strand_id = bdata[f'{sid}__strand_id'].astype(np.float32)
    rad_scale = bdata[f'{sid}__rad_scale'].astype(np.float32)
    is_braid = np.zeros(len(curves), dtype=bool)

    cc, cn, cg, ck, cs, csid, cr = _build_parting_canopy(skull, part_az, crown_clamp, seed=901 + (abs(hash(sid)) % 997))
    curves = np.concatenate([curves, cc], axis=0)
    lock_nrms = np.concatenate([lock_nrms, cn], axis=0)
    groove_ao = np.concatenate([groove_ao, cg], axis=0)
    bvh_key = np.concatenate([bvh_key, ck], axis=0)
    bvh_sky = np.concatenate([bvh_sky, cs], axis=0)
    strand_id = np.concatenate([strand_id, csid], axis=0)
    rad_scale = np.concatenate([rad_scale, cr], axis=0)
    is_braid = np.concatenate([is_braid, np.zeros(len(cc), dtype=bool)], axis=0)

    if sid == 'hair_ck3_braid_crown':
        bc, bn, bg, bs, br = _build_eleanor_braids(skull)
        curves = np.concatenate([curves, bc], axis=0)
        lock_nrms = np.concatenate([lock_nrms, bn], axis=0)
        groove_ao = np.concatenate([groove_ao, bg], axis=0)
        bvh_key = np.concatenate([bvh_key, bg], axis=0)
        bvh_sky = np.concatenate([bvh_sky, bg], axis=0)
        strand_id = np.concatenate([strand_id, bs], axis=0)
        rad_scale = np.concatenate([rad_scale, br], axis=0)
        is_braid = np.concatenate([is_braid, np.ones(len(bc), dtype=bool)], axis=0)

    # Filter stray roots below hairline (zero forehead fence!) & recessed dark t0 core drifting to hairline/parting
    y_hl_min = (
        (7.38 if crown_clamp else 7.82)
        + 0.30 * (np.abs(curves[:, 0, 0]) / 5.2) ** 2
        - np.where(rad_scale < 0.48, 0.28, 0.0)
    )
    bad_root = (np.abs(curves[:, 0, 0]) < 5.3) & (curves[:, 0, 2] > 7.6) & (curves[:, 0, 1] < y_hl_min)
    n_part = np.array([np.cos(part_az), 0.0, -np.sin(part_az)], dtype=np.float64)
    d0_pre = (curves[:, 0, :] - skull.center) @ n_part
    bad_t0 = (rad_scale > 1.16) & (
        ((curves[:, 0, 2] > 6.8) & (curves[:, 0, 1] < (8.75 if crown_clamp else 9.05)))
        | ((curves[:, 0, 1] > 5.0) & (np.abs(d0_pre) < 0.35))
    )
    keep = (
        (~bad_root)
        & (~bad_t0)
        & (curves[..., 1].max(axis=1) <= 16.4)
        & (curves[..., 1].min(axis=1) >= -24.2)
        & (np.abs(curves[..., 0]).max(axis=1) <= 15.8)
    )
    curves, lock_nrms, groove_ao, bvh_key, bvh_sky, strand_id, rad_scale, is_braid = (
        curves[keep],
        lock_nrms[keep],
        groove_ao[keep],
        bvh_key[keep],
        bvh_sky[keep],
        strand_id[keep],
        rad_scale[keep],
        is_braid[keep],
    )

    # Soft anti-rung clamp: pull only >0.25mm cross-parting outliers to a feathered [-0.18..+0.24mm] seam
    rng_cl = np.random.default_rng(707 + (abs(hash(sid)) % 997))
    d0 = (curves[:, 0, :] - skull.center) @ n_part
    d5 = (curves[:, 5, :] - skull.center) @ n_part
    cross = (~is_braid) & (np.abs(d5) < 1.35) & (d0 * np.where(d5 >= 0.0, 1.0, -1.0) < -0.025)
    if cross.any():
        sgn = np.where(d5[cross] >= 0.0, 1.0, -1.0)[:, None]
        jit = rng_cl.uniform(-0.018, 0.024, size=(int(cross.sum()), 1))
        dk = (curves[cross] - skull.center[None, None, :]) @ n_part
        dk_fix = np.where(dk * sgn < jit, jit * sgn, dk)
        w_root = 1.0 - smoothstep(0.0, 0.42, np.linspace(0.0, 1.0, curves.shape[1]))[None, :]
        curves[cross] += ((dk_fix - dk) * w_root)[..., None] * n_part[None, None, :]

    # 1) Snap roots flush onto ICT scalp skin & collide cleanly
    _, nn0 = skull.head_tree.query(curves[:, 0, :], workers=-1)
    sp0, sn0 = skull.skin_pts[nn0], skull.skin_nrm[nn0]
    r_snap = sp0 + sn0 * 0.022
    s_vals = np.linspace(0.0, 1.0, curves.shape[1])[None, :, None]
    curves = curves + (r_snap - curves[:, 0, :])[:, None, :] * ((1.0 - smoothstep(0.0, 0.24, s_vals)) ** 1.25)
    curves = skull.collide_strands(curves, min_clear_cm=0.16, ear_tuck=True, crown_clamp=crown_clamp)

    # 2) Camera-sightline ear clearance (+-20 deg yaw): expose 100% of all 6 ears!
    p_sub = curves[:, 1:, :]
    sight_ear = (
        (np.abs(p_sub[..., 0]) > 5.82) & (p_sub[..., 1] > -2.90) & (p_sub[..., 1] < 4.55) & (p_sub[..., 2] > -2.18)
    )
    if sight_ear.any():
        p_sub[..., 2] = np.where(sight_ear, np.minimum(p_sub[..., 2], -2.20), p_sub[..., 2])

    # 3) Whole-strand smooth forehead lift (eliminates dark flat horizontal bang-fence above brows!)
    in_brow = (
        (np.abs(curves[..., 0]) < 4.90) & (curves[..., 1] > 3.5) & (curves[..., 1] < 7.25) & (curves[..., 2] > 8.60)
    )
    if in_brow.any():
        has_brow = in_brow.any(axis=1)
        min_by = np.where(in_brow, curves[..., 1], 99.0).min(axis=1)
        lift_needed = np.clip(7.30 - min_by, 0.0, 1.50) * has_brow
        curves[..., 1] += lift_needed[:, None] * smoothstep(0.0, 0.20, np.linspace(0.0, 1.0, curves.shape[1]))[None, :]

    # 4) Post-collision dark Tier-0 tuck: keep thick dark interior core strictly above front/temple lit locks!
    t0_m = rad_scale > 1.16
    if t0_m.any():
        c_t0 = curves[t0_m]
        y_t0_floor = (8.78 if crown_clamp else 9.24) - 0.14 * (np.abs(c_t0[..., 0]) / 5.2) ** 2
        dip = (np.abs(c_t0[..., 0]) < 5.35) & (c_t0[..., 2] > 7.10) & (c_t0[..., 1] < y_t0_floor)
        if dip.any():
            c_t0[..., 1] = np.where(dip, y_t0_floor, c_t0[..., 1])
            curves[t0_m] = c_t0

    # Re-verify zero ear hits, zero brow hits & bounded coordinates
    ear_hit = (
        (np.abs(p_sub[..., 0]) > 6.15)
        & (np.abs(p_sub[..., 0]) < 9.45)
        & (p_sub[..., 1] > -2.60)
        & (p_sub[..., 1] < 4.40)
        & (p_sub[..., 2] > -1.90)
        & (p_sub[..., 2] < 1.80)
    )
    assert int(ear_hit.sum()) == 0, f'{sid}: {int(ear_hit.sum())} ear pinna hits remain!'
    core_m = rad_scale >= 0.48
    brow_hit = (
        (np.abs(curves[core_m, :, 0]) < 4.75)
        & (curves[core_m, :, 1] > 3.80)
        & (curves[core_m, :, 1] < 6.72)
        & (curves[core_m, :, 2] > 9.35)
    ).sum()
    assert int(brow_hit) == 0, f'{sid}: {int(brow_hit)} core brow hits remain!'
    y_min, y_max = float(curves[..., 1].min()), float(curves[..., 1].max())
    assert y_min >= -25.0 and y_max <= 16.8, f'{sid}: curve bounds out of range y=[{y_min:.1f},{y_max:.1f}]'

    vol_key, vol_sky = bake_volumetric_strand_lighting(skull, curves, np.ones_like(groove_ao), rad_scale, kind='hair')
    raw_key = (0.38 * vol_key + 0.62 * bvh_key) * (0.24 + 0.76 * groove_ao)
    raw_sky = (0.34 * vol_sky + 0.66 * bvh_sky) * (0.20 + 0.80 * groove_ao)
    t_key = np.clip(raw_key / max(0.16, float(np.percentile(raw_key, 93))), 0.03, 1.0).astype(np.float32)
    t_sky = np.clip(raw_sky / max(0.16, float(np.percentile(raw_sky, 92))), 0.04, 1.0).astype(np.float32)
    p10, p90 = float(np.percentile(t_sky, 10)), float(np.percentile(t_sky, 90))
    assert p10 <= 0.16 and p90 >= 0.75, f'{sid}: weak crevice dynamic range p10={p10:.2f}, p90={p90:.2f}'
    wisp_m = rad_scale < 0.48
    if wisp_m.any():
        t_key[wisp_m] = np.maximum(t_key[wisp_m], np.float32(0.52))
        t_sky[wisp_m] = np.maximum(t_sky[wisp_m], np.float32(0.58))
    front_ext = (curves[..., 2] > 7.8) & (np.abs(curves[..., 0]) < 5.2) & (curves[..., 1] < 9.25) & (groove_ao > 0.45)
    if front_ext.any():
        t_key = np.where(front_ext, np.maximum(t_key, np.float32(0.36)), t_key)
        t_sky = np.where(front_ext, np.maximum(t_sky, np.float32(0.42)), t_sky)

    _, nn_root = skull.head_tree.query(curves[:, 0, :], workers=-1)
    bind_vi = skull.skin_vi[nn_root].astype(np.uint16)
    silver_zone = compute_root_silver_zone(curves[:, 0, :], kind='hair')
    _, nn_tip = skull.head_tree.query(curves[:, -1, :], workers=-1)
    d_tip = np.linalg.norm(curves[:, -1, :] - skull.skin_pts[nn_tip], axis=-1)
    track_decay = np.clip(1.0 - np.maximum(0.0, d_tip - 2.2) * 0.07, 0.38, 1.0).astype(np.float32)
    return {
        'kind': 'hair',
        'curves': curves.astype(np.float32),
        'lock_nrms': lock_nrms.astype(np.float32),
        't_key': t_key,
        't_sky': t_sky,
        'bind_vi': bind_vi,
        'strand_id': strand_id,
        'rad_scale': rad_scale,
        'track_decay': track_decay,
        'silver_zone': silver_zone,
    }


def main():
    if len(sys.argv) < 4:
        raise SystemExit(
            'usage: python3 -I pack_hair_strands_v2.py <ict_head_v2.bin.gz> <cc0_sources_dir> <out_public_v2> [blender_out.npz]'
        )
    t0 = time.perf_counter()
    ict_bin, cc0_dir, out_pub = sys.argv[1:4]
    blender_npz = sys.argv[4] if len(sys.argv) > 4 else DEFAULT_BLENDER_NPZ
    os.makedirs(out_pub, exist_ok=True)
    strands_dir = os.path.join(out_pub, 'strands')
    os.makedirs(strands_dir, exist_ok=True)
    legacy_mono = os.path.join(out_pub, 'hair_strands_v2.bin.gz')
    if os.path.exists(legacy_mono):
        os.remove(legacy_mono)

    ict_pos, ict_uv, submeshes = _load_packed_ict_with_uv(ict_bin)
    _, skin_pts, _ = compute_ict_skin(ict_pos, submeshes)
    brow_alpha = (
        np.asarray(Image.open(os.path.join(out_pub, 'tex', 'eyebrows.webp')).convert('RGBA'), dtype=np.float64)[..., 3]
        / 255.0
    )

    fem_obj = os.path.join(
        cc0_dir, 'makehuman/makehuman_system_assets/proxymeshes/female_muscle_13442/female_muscle_13442.obj'
    )
    mal_obj = os.path.join(
        cc0_dir, 'makehuman/makehuman_system_assets/proxymeshes/male_muscle_13290/male_muscle_13290.obj'
    )
    c_fem = load_posed_cc0_carrier(fem_obj, skin_pts, sex='female', x_scale=0.97, arm_drop_deg=26.0)
    c_mal = load_posed_cc0_carrier(mal_obj, skin_pts, sex='male', x_scale=0.94, arm_drop_deg=28.0)
    c_fem_mantle = build_cape_carrier(c_fem, extra_offset_cm=0.92)
    c_mal_cloak = build_cape_carrier(c_mal, extra_offset_cm=1.05)

    hn_collar = build_standing_neck_collar(
        skin_pts, y_base_front=-14.65, y_base_back=-12.0, height_cm=2.18, clear_cm=0.34, thick_cm=0.22, split_rad=0.11
    )
    hg_collar = build_standing_neck_collar(
        skin_pts, y_base_front=-14.2, y_base_back=-11.8, height_cm=1.90, clear_cm=0.34, thick_cm=0.22, split_rad=0.09
    )

    skull_head = SkullField(ict_pos, submeshes)
    skull_fem_queen = SkullField(ict_pos, submeshes, *_shoulder_collider(c_fem_mantle, extra_pad_cm=0.72))
    skull_mal_cloak = SkullField(ict_pos, submeshes, *_shoulder_collider(c_mal_cloak, extra_pad_cm=0.72))
    skull_mal_prince = SkullField(
        ict_pos, submeshes, *_shoulder_collider(c_mal, extra_pad_cm=0.65, collar_mesh=hn_collar)
    )
    skull_mal_court = SkullField(
        ict_pos, submeshes, *_shoulder_collider(c_mal_cloak, extra_pad_cm=0.55, collar_mesh=hg_collar)
    )

    bdata = np.load(blender_npz)
    beards = {
        'beard_ck3_connected': build_strand_beard(skull_head, ict_uv, style='warrior'),
        'beard_ck3_chancellor': build_strand_beard(skull_head, ict_uv, style='chancellor'),
        'beard_ck3_emir': build_strand_beard(skull_head, ict_uv, style='emir'),
    }
    for bid, bg in beards.items():
        bc = bg['curves']
        b_ear = int(((np.abs(bc[..., 0]) > 6.32) & (bc[..., 1] > -2.80) & (bc[..., 2] < 1.32)).sum())
        assert b_ear == 0, f'{bid}: {b_ear} ear beard verts!'

    grooms = [
        (
            'hair_ck3_braid_crown',
            _finalize_blender_hair('hair_ck3_braid_crown', bdata, skull_head, part_az=0.0, crown_clamp=False),
        ),
        (
            'hair_ck3_warrior_swept',
            _finalize_blender_hair('hair_ck3_warrior_swept', bdata, skull_mal_cloak, part_az=0.03, crown_clamp=False),
        ),
        (
            'hair_ck3_noble_short',
            _finalize_blender_hair('hair_ck3_noble_short', bdata, skull_mal_court, part_az=-0.16, crown_clamp=False),
        ),
        (
            'hair_ck3_queen_waves',
            _finalize_blender_hair('hair_ck3_queen_waves', bdata, skull_fem_queen, part_az=-0.05, crown_clamp=True),
        ),
        (
            'hair_ck3_prince_waves',
            _finalize_blender_hair('hair_ck3_prince_waves', bdata, skull_mal_prince, part_az=-0.16, crown_clamp=False),
        ),
        ('beard_ck3_connected', beards['beard_ck3_connected']),
        ('beard_ck3_chancellor', beards['beard_ck3_chancellor']),
        ('beard_ck3_emir', beards['beard_ck3_emir']),
        (
            'brows_3d_female',
            build_3d_eyebrow_strands(skull_head, submeshes['brows'], ict_uv, brow_alpha, style='female'),
        ),
        (
            'brows_3d_warrior',
            build_3d_eyebrow_strands(skull_head, submeshes['brows'], ict_uv, brow_alpha, style='warrior'),
        ),
        ('brows_3d_male', build_3d_eyebrow_strands(skull_head, submeshes['brows'], ict_uv, brow_alpha, style='male')),
    ]

    manifest_assets = []
    tot_strands, tot_raw, tot_gz = 0, 0, 0
    for asset_id, g in grooms:
        curves = g['curves']
        n_s, k_pts, _ = curves.shape
        tot_strands += n_s
        pos_q = np.clip(np.round(curves / SCALE_CM), -32760, 32760).astype(np.int16)
        root_q = pos_q[:, 0, :]
        delta_q = (
            (pos_q[:, 1:, :].astype(np.int32) - pos_q[:, :-1, :].astype(np.int32)).clip(-32760, 32760).astype(np.int16)
        )
        lock_nrm_i8 = np.clip(np.round(g['lock_nrms'] * 127.0), -127, 127).astype(np.int8)
        light_u8 = np.clip(np.round(np.stack([g['t_key'], g['t_sky']], axis=-1) * 255.0), 0, 255).astype(np.uint8)
        strand_u8 = np.clip(
            np.round(
                np.column_stack(
                    [
                        g['strand_id'] * 255.0,
                        np.clip(g['rad_scale'] / 1.6, 0.0, 1.0) * 255.0,
                        g['track_decay'] * 255.0,
                        g['silver_zone'] * 255.0,
                    ]
                )
            ),
            0,
            255,
        ).astype(np.uint8)
        meta = {'id': asset_id, 'kind': g['kind'], 'nStrands': int(n_s), 'kPts': int(k_pts)}
        asset_chunks = []
        for arr, dtype in (
            (root_q, '<i2'),
            (delta_q, '<i2'),
            (lock_nrm_i8, 'i1'),
            (light_u8, 'u1'),
            (g['bind_vi'], '<u2'),
            (strand_u8, 'u1'),
        ):
            b = np.ascontiguousarray(arr, dtype=dtype).tobytes()
            asset_chunks.append(b + b'\x00' * ((4 - (len(b) % 4)) % 4))
        hb = json.dumps({'magic': 'HST2', 'scaleCm': SCALE_CM, 'assets': [meta]}, separators=(',', ':')).encode('utf-8')
        hb_pad = hb + b' ' * ((4 - (len(hb) % 4)) % 4)
        raw_one = b''.join([b'HST2', struct.pack('<I', len(hb_pad)), hb_pad, *asset_chunks])
        shard_path = os.path.join(strands_dir, f'{asset_id}.bin.gz')
        with gzip.open(shard_path, 'wb', compresslevel=9) as f:
            f.write(raw_one)
        gz_len = os.path.getsize(shard_path)
        tot_gz += gz_len
        tot_raw += len(raw_one)
        manifest_assets.append({**meta, 'bytesGz': int(gz_len), 'bytesRaw': int(len(raw_one))})
        print(
            f'Packed shard {asset_id:24s} ({g["kind"]:5s}): {n_s:6d} strands x {k_pts:2d} pts ({n_s * (k_pts - 1) * 2:7d} tris, {gz_len / 1048576:.2f} MB gz)',
            flush=True,
        )

    man_path = os.path.join(strands_dir, 'manifest.json')
    with open(man_path, 'w', encoding='utf-8') as mf:
        json.dump({'magic': 'HSM2', 'scaleCm': SCALE_CM, 'assets': manifest_assets}, mf, separators=(',', ':'))
    print(
        f'Wrote {len(manifest_assets)} shards -> {strands_dir} ({tot_strands:,} total strands): raw={tot_raw / 1048576:.2f} MB -> gzip={tot_gz / 1048576:.2f} MB in {time.perf_counter() - t0:.1f}s',
        flush=True,
    )


if __name__ == '__main__':
    main()
