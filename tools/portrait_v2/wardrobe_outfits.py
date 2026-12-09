# Shared CC0 garment tailoring helpers and royal/court outfit builders (#4 Matilda, #5 Musa, #6 Henry, headwear).
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cc0_body_drape import (
    compute_garment_uvs,
    compute_normals,
    cut_tailored_garment,
    smoothstep,
)
from cc0_mantles import (
    bake_outfit_contact_ao,
    build_plush_fur_facing,
    build_standing_neck_collar,
    build_surface_projected_band,
    sample_3d_armscye_seam_curve,
    sample_3d_mantle_rim_curve,
)
from wardrobe_acc import (
    build_claw_set_royal_brooch,
    build_dome_boss,
    build_emir_turban_parts,
    build_royal_crown_parts,
)


def merge_parts(part_list):
    ps, ns, uvs, aos, idxs = [], [], [], [], []
    voff = 0
    for p, n, u, a, i in part_list:
        ps.append(p)
        ns.append(n)
        uvs.append(u)
        aos.append(a)
        idxs.append(i + voff)
        voff += len(p)
    return (
        np.vstack(ps).astype(np.float32),
        np.vstack(ns).astype(np.float32),
        np.vstack(uvs).astype(np.float32),
        np.concatenate(aos).astype(np.float32),
        np.concatenate(idxs).astype(np.uint32),
    )


def make_surface_sampler(meshes):
    pts = np.vstack([m[0] for m in meshes]).astype(np.float64)
    center_z = -1.4
    ths = np.arctan2(pts[:, 0], pts[:, 2] - center_z)
    rs = np.hypot(pts[:, 0], pts[:, 2] - center_z)
    c_coords = np.vstack(
        [
            np.column_stack([ths * 14.0, pts[:, 1]]),
            np.column_stack([(ths + 2.0 * np.pi) * 14.0, pts[:, 1]]),
            np.column_stack([(ths - 2.0 * np.pi) * 14.0, pts[:, 1]]),
        ]
    )
    tree = cKDTree(c_coords)
    n_base = len(pts)

    def sample_ring(theta_arr, y_val, offset_cm=0.0, **_kwargs):
        th_q = ((np.asarray(theta_arr, dtype=np.float64) + np.pi) % (2.0 * np.pi)) - np.pi
        yq = np.full_like(th_q, float(y_val))
        _, ii = tree.query(np.column_stack([th_q * 14.0, yq]), k=16)
        idx_m = ii % n_base
        r_max = np.percentile(rs[idx_m], 96, axis=1) + 0.16 + float(offset_cm)
        return np.column_stack([r_max * np.sin(th_q), yq, center_z + r_max * np.cos(th_q)])

    return sample_ring


def build_cc0_torso_skin(carrier):
    bp = carrier['body_pos'].copy()
    bn = carrier['body_nrm']
    keep = bp[:, 1] < -16.2
    tris = carrier['tris']
    kt = tris[(keep[tris]).all(axis=1)]
    used = np.unique(kt)
    rm = np.full(len(bp), -1, dtype=np.int32)
    rm[used] = np.arange(len(used), dtype=np.int32)
    p = bp[used]
    n = bn[used]
    tuck = -0.22 * smoothstep(-19.0, -16.2, p[:, 1])
    p = p + n * tuck[:, None]
    uv = compute_garment_uvs(p, carrier['w_arm'][used], carrier['w_arm_signed'][used], uv_scale=(1.0, 1.0))
    ao = np.clip(0.92 + 0.08 * smoothstep(-3.0, 4.0, p[:, 2]), 0.78, 1.0).astype(np.float32)
    idx = rm[kt].astype(np.uint32).ravel()
    return p.astype(np.float32), compute_normals(p, idx), uv, ao, idx


def _neckline_curve_pts(carrier, y_fn, angs):
    cp = carrier['cloth_pos']
    ths_c = np.arctan2(cp[:, 0], cp[:, 2] + 1.4)
    tree = cKDTree(
        np.vstack(
            [
                np.column_stack([ths_c * 14.0, cp[:, 1]]),
                np.column_stack([(ths_c + 2.0 * np.pi) * 14.0, cp[:, 1]]),
                np.column_stack([(ths_c - 2.0 * np.pi) * 14.0, cp[:, 1]]),
            ]
        )
    )
    aw = ((np.asarray(angs, dtype=np.float64) + np.pi) % (2.0 * np.pi)) - np.pi
    ys = np.array([float(y_fn(a)) for a in aw])
    dists, ii = tree.query(np.column_stack([aw * 14.0, ys]), k=8)
    w = 1.0 / (dists**2 + 0.12)
    w /= w.sum(axis=1, keepdims=True)
    return (cp[ii % len(cp)] * w[:, :, None]).sum(axis=1)


def _front_xy_curve_pts(mesh_pos, xs, ys):
    fp = mesh_pos[mesh_pos[:, 2] > 0.0]
    tree = cKDTree(fp[:, :2])
    dists, ii = tree.query(np.column_stack([xs, ys]), k=min(10, len(fp)))
    w = 1.0 / (dists**2 + 0.18)
    w /= w.sum(axis=1, keepdims=True)
    return (fp[ii] * w[:, :, None]).sum(axis=1)


def build_royal_and_court_outfits(c_fem, c_fem_cape, c_mal, c_mal_cloak, c_mal_over, skin_pts):
    assets = []

    # 4) DOWAGER MATILDA (60) — Emerald-Gold Damask Gown + Royal Ermine Mantle with Fluffy Guard-Hair Fringe & Ruby Clasp!
    def keep_mt_gown(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return (-12.5 - 4.5 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.48)) - p[:, 1]

    mt_gown = cut_tailored_garment(
        c_fem, keep_mt_gown, offset_cm=0.20, hem_thick_cm=0.16, fold_amp=0.24, fold_seed=41, uv_scale=(4.0, 2.1)
    )
    mt_b_pts = _neckline_curve_pts(
        c_fem,
        lambda a: -12.5 - 4.5 * (max(0.0, np.cos(a)) ** 1.48) - 0.28,
        np.linspace(-np.pi, np.pi, 64, endpoint=False),
    )
    mt_trim = build_surface_projected_band(
        mt_gown[0], mt_gown[1], mt_b_pts, half_width_cm=0.58, thick_cm=0.10, lift_cm=0.04, uv_v=8.0, closed=True
    )

    def mt_open(yv):
        return 2.5 + 6.4 * np.clip((-15.0 - yv) / 19.5, 0.0, 1.0)

    def keep_mt_cape(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        yn = -12.6 - 2.4 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.35)
        ox = 2.5 + 6.4 * np.clip((-15.0 - p[:, 1]) / 19.5, 0.0, 1.0)
        return np.minimum(yn - p[:, 1], np.where(p[:, 2] > -0.6, np.abs(p[:, 0]) - ox, 10.0))

    mt_cape = cut_tailored_garment(
        c_fem_cape, keep_mt_cape, offset_cm=0.16, hem_thick_cm=0.20, fold_amp=0.28, fold_seed=42, uv_scale=(3.8, 2.2)
    )
    mt_rim = sample_3d_mantle_rim_curve(
        c_fem_cape, lambda yv: -mt_open(yv) - 0.95, lambda yv: mt_open(yv) + 0.95, y_back_neck=-12.9, y_shoulder=-15.0
    )
    mt_erm_core, mt_erm_fringe = build_plush_fur_facing(
        c_fem_cape, mt_rim, half_width_cm=1.76, thick_cm=0.48, uv_v=7.8, seed=42
    )
    mt_sampler = make_surface_sampler([mt_gown, mt_trim, mt_cape, mt_erm_core])
    brooch_gold, brooch_gem = build_claw_set_royal_brooch(mt_sampler, 0.0, -18.0, 0.18, (0.0, 7.0, 0.0))
    assets.append(
        (
            'garment_matilda_royal',
            'garment',
            bake_outfit_contact_ao(
                [
                    ('brocade', '#2c5e3f', mt_gown),
                    ('brocade', '#7a1e28', mt_trim),
                    ('brocade', '#234c33', mt_cape),
                    ('ermine', '#f2ece2', mt_erm_core),
                    ('fur_ermine', '#f7f2ea', mt_erm_fringe),
                    ('gold', '#e2b54e', merge_parts(brooch_gold)),
                    ('gem_ruby', '#a80e1e', brooch_gem),
                ]
            ),
        )
    )

    # 5) SOVEREIGN MUSA (34) — Qamis + Open Crimson-Gold Kaftan + 2-Layer Asymmetric Pleated CK3 Tagelmust Scarf & Tail!
    def keep_ms_tunic(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return np.minimum((-11.4 - 2.6 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.4)) - p[:, 1], 0.16 - wa)

    def keep_ms_kaftan(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        yn = -11.8 - 2.4 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.3)
        v_open_w = 2.2 + 4.3 * np.clip((-13.8 - p[:, 1]) / 20.0, 0.0, 1.0)
        return np.minimum(yn - p[:, 1], np.where(p[:, 2] > 0.0, np.abs(p[:, 0]) - v_open_w, 10.0))

    def keep_ms_neck_wrap(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        front = np.clip(np.cos(th), 0.0, 1.0)
        y_top = -10.8 - 2.3 * (front**1.25)
        y_low = -16.2 - 3.6 * (np.clip(np.cos(th + 0.35), 0.0, 1.0) ** 1.4)
        return np.minimum(y_top - p[:, 1], p[:, 1] - y_low)

    def keep_ms_asym_throw(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        front = np.clip(np.cos(th), 0.0, 1.0)
        y_top = -13.2 - 2.8 * np.clip((p[:, 0] + 6.5) / 13.5, 0.0, 1.0)
        t_drop = np.clip((-14.0 - p[:, 1]) / 18.0, 0.0, 1.0)
        x_center = -3.6 + 2.8 * t_drop
        half_w = 5.4 - 1.6 * t_drop
        in_band = half_w - np.abs(p[:, 0] - x_center)
        y_bot_tail = -28.8 - 1.5 * np.cos(p[:, 0] * 0.4)
        front_only = np.where(p[:, 2] > -0.5, in_band, -5.0)
        return np.minimum(np.minimum(y_top - p[:, 1], p[:, 1] - y_bot_tail), np.where(front > 0.2, front_only, -5.0))

    ms_tunic = cut_tailored_garment(
        c_mal, keep_ms_tunic, offset_cm=0.18, hem_thick_cm=0.14, fold_amp=0.22, fold_seed=51, uv_scale=(4.6, 2.8)
    )
    ms_kaftan = cut_tailored_garment(
        c_mal, keep_ms_kaftan, offset_cm=0.42, hem_thick_cm=0.22, fold_amp=0.28, fold_seed=52, uv_scale=(4.0, 2.4)
    )
    kaf_lapels = []
    for sx in (-1.0, 1.0):
        ys_l = np.linspace(-14.2, -35.0, 24)
        xs_l = sx * (2.55 + 4.3 * np.clip((-13.8 - ys_l) / 20.0, 0.0, 1.0))
        c_pts = _front_xy_curve_pts(ms_kaftan[0], xs_l, ys_l)
        kaf_lapels.append(
            build_surface_projected_band(
                ms_kaftan[0], ms_kaftan[1], c_pts, half_width_cm=0.58, thick_cm=0.10, lift_cm=0.04, uv_v=5.5
            )
        )
    ms_cowl_neck = cut_tailored_garment(
        c_mal_cloak,
        keep_ms_neck_wrap,
        offset_cm=0.20,
        hem_thick_cm=0.26,
        fold_amp=0.24,
        fold_seed=53,
        uv_scale=(5.2, 3.2),
        horiz_pleat_amp=0.44,
    )
    ms_cowl_tail = cut_tailored_garment(
        c_mal_over,
        keep_ms_asym_throw,
        offset_cm=0.18,
        hem_thick_cm=0.28,
        fold_amp=0.46,
        fold_seed=54,
        uv_scale=(4.8, 3.0),
        horiz_pleat_amp=0.22,
    )
    assets.append(
        (
            'garment_musa_emir',
            'garment',
            bake_outfit_contact_ao(
                [
                    ('jacquard', '#1d4266', ms_tunic),
                    ('brocade', '#8a2224', ms_kaftan),
                    ('gold', '#d8aa4a', merge_parts(kaf_lapels)),
                    ('linen', '#dfd0b4', ms_cowl_neck),
                    ('linen', '#e6d8be', ms_cowl_tail),
                ]
            ),
        )
    )

    # 6) YOUNG LORD HENRY (19) — Standing Gold Collar + Set-In Brocade Sleeves + Continuous 3D Armscye Shoulder Seams!
    def keep_hn_vest(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return np.minimum((-11.2 - 2.35 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.38)) - p[:, 1], 0.052 - wa)

    def keep_hn_sleeves(p, wa):
        return np.minimum(-11.2 - p[:, 1], wa - 0.038)

    hn_doublet = cut_tailored_garment(
        c_mal, keep_hn_vest, offset_cm=0.20, hem_thick_cm=0.14, fold_amp=0.36, fold_seed=61, uv_scale=(5.2, 3.4)
    )
    hn_sleeves = cut_tailored_garment(
        c_mal, keep_hn_sleeves, offset_cm=0.20, hem_thick_cm=0.12, fold_amp=0.36, fold_seed=61, uv_scale=(4.2, 2.6)
    )
    hn_shirt_rim = build_standing_neck_collar(
        skin_pts, y_base_front=-13.35, y_base_back=-10.9, height_cm=1.35, clear_cm=0.22, thick_cm=0.10, split_rad=0.08
    )
    hn_collar = build_standing_neck_collar(
        skin_pts, y_base_front=-14.65, y_base_back=-12.0, height_cm=2.18, clear_cm=0.34, thick_cm=0.22, split_rad=0.11
    )
    pl_ys = np.linspace(-13.8, -35.2, 26)
    pl_pts = _front_xy_curve_pts(hn_doublet[0], np.zeros_like(pl_ys), pl_ys)
    hn_plack = build_surface_projected_band(
        hn_doublet[0], hn_doublet[1], pl_pts, half_width_cm=0.76, thick_cm=0.10, lift_cm=0.04, uv_v=4.2
    )
    hn_vtrim = []
    for sx in (-1.0, 1.0):
        vy = np.linspace(-15.0, -23.6, 20)
        vx = sx * np.linspace(9.4, 0.85, 20)
        vpts = _front_xy_curve_pts(hn_doublet[0], vx, vy)
        hn_vtrim.append(
            build_surface_projected_band(
                hn_doublet[0], hn_doublet[1], vpts, half_width_cm=0.40, thick_cm=0.09, lift_cm=0.035, uv_v=2.8
            )
        )
    hn_epaulettes = [
        build_surface_projected_band(
            hn_doublet[0],
            hn_doublet[1],
            sample_3d_armscye_seam_curve(c_mal, sx, 0.045, hn_doublet[0]),
            half_width_cm=0.40,
            thick_cm=0.14,
            lift_cm=0.16,
            uv_v=5.2,
        )
        for sx in (-1.0, 1.0)
    ]
    hn_sampler = make_surface_sampler([hn_doublet, hn_plack])
    hn_btns = [
        build_dome_boss(hn_sampler, 0.0, yb, 0.28, 0.28, 0.06, 0.20, nu=12, nv=5)
        for yb in (-16.2, -18.8, -21.4, -24.0, -26.6, -29.2)
    ]
    assets.append(
        (
            'garment_henry_doublet',
            'garment',
            bake_outfit_contact_ao(
                [
                    ('brocade', '#142748', hn_sleeves),
                    ('jacquard', '#16294a', hn_doublet),
                    ('linen', '#f0e8d8', hn_shirt_rim),
                    ('brocade', '#b88a34', merge_parts([hn_collar, hn_plack, *hn_vtrim, *hn_epaulettes])),
                    ('gold', '#e2b854', merge_parts(hn_btns)),
                ]
            ),
        )
    )

    # 7) Royal Chased-Gold Jeweled Crown (Dowager Matilda)
    crown_gold, crown_gems = build_royal_crown_parts()
    crown_parts = [('gold', '#e2b652', merge_parts(crown_gold))]
    gem_tints = {'gem_ruby': '#a81424', 'gem_emerald': '#14723e', 'gem_sapphire': '#184296'}
    for gk, glist in crown_gems.items():
        if glist:
            crown_parts.append((gk, gem_tints[gk], merge_parts(glist)))
    assets.append(('headwear_matilda_crown', 'headwear', crown_parts))

    # 8) Multi-Pleated Flat-Sheet Linen Emir Turban + Broad Tagelmust Veil Curtains (Sovereign Musa)
    turb_linen = build_emir_turban_parts()
    assets.append(('headwear_musa_turban', 'headwear', [('linen', '#e2d4b8', merge_parts(turb_linen))]))
    return assets
