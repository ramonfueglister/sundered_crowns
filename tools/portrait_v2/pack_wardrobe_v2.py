# (V2 Gate 5) Packs Real CC0 3D Human-Body-Tailored Medieval Garments & 3D-Draped Mantles into `wardrobe_v2.bin.gz`:
#  - Structured cylindrical medieval sleeves, stitched 3D armscye shoulder seams & physical diagonal armpit-to-chest folds
#  - Fluffy alpha guard-hair fur fringes (`fur_sable`, `fur_ermine`) breaking up pelt collar silhouettes
#  - 2-layer asymmetric CK3 Tagelmust desert-linen wrap + crisp 3D multi-pleated Imama turban!
import gzip
import json
import os
import struct
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cc0_body_drape import (
    build_cape_carrier,
    compute_garment_uvs,
    compute_normals,
    cut_tailored_garment,
    load_posed_cc0_carrier,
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
from ict_io import compute_ict_skin, load_packed_ict
from pack_wardrobe_tex import pack_all_wardrobe_textures
from wardrobe_acc import (
    build_claw_set_royal_brooch,
    build_dome_boss,
    build_emir_turban_parts,
    build_open_belt_buckle,
    build_openwork_chain_of_office,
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
    bp = carrier["body_pos"].copy()
    bn = carrier["body_nrm"]
    keep = bp[:, 1] < -16.2
    tris = carrier["tris"]
    kt = tris[(keep[tris]).all(axis=1)]
    used = np.unique(kt)
    rm = np.full(len(bp), -1, dtype=np.int32)
    rm[used] = np.arange(len(used), dtype=np.int32)
    p = bp[used]
    n = bn[used]
    tuck = -0.22 * smoothstep(-19.0, -16.2, p[:, 1])
    p = p + n * tuck[:, None]
    uv = compute_garment_uvs(p, carrier["w_arm"][used], carrier["w_arm_signed"][used], uv_scale=(1.0, 1.0))
    ao = np.clip(0.92 + 0.08 * smoothstep(-3.0, 4.0, p[:, 2]), 0.78, 1.0).astype(np.float32)
    idx = rm[kt].astype(np.uint32).ravel()
    return p.astype(np.float32), compute_normals(p, idx), uv, ao, idx


def _neckline_curve_pts(carrier, y_fn, angs):
    cp = carrier["cloth_pos"]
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
    w = 1.0 / (dists ** 2 + 0.12)
    w /= w.sum(axis=1, keepdims=True)
    return (cp[ii % len(cp)] * w[:, :, None]).sum(axis=1)


def _front_xy_curve_pts(mesh_pos, xs, ys):
    fp = mesh_pos[mesh_pos[:, 2] > 0.0]
    tree = cKDTree(fp[:, :2])
    dists, ii = tree.query(np.column_stack([xs, ys]), k=min(10, len(fp)))
    w = 1.0 / (dists ** 2 + 0.18)
    w /= w.sum(axis=1, keepdims=True)
    return (fp[ii] * w[:, :, None]).sum(axis=1)


def build_all_wardrobe_assets(skin_pts, cc0_dir):
    fem_obj = os.path.join(cc0_dir, "makehuman/makehuman_system_assets/proxymeshes/female_muscle_13442/female_muscle_13442.obj")
    mal_obj = os.path.join(cc0_dir, "makehuman/makehuman_system_assets/proxymeshes/male_muscle_13290/male_muscle_13290.obj")

    c_fem = load_posed_cc0_carrier(fem_obj, skin_pts, sex="female", x_scale=0.97, arm_drop_deg=26.0)
    c_mal = load_posed_cc0_carrier(mal_obj, skin_pts, sex="male", x_scale=0.94, arm_drop_deg=28.0)
    c_fem_cape = build_cape_carrier(c_fem, extra_offset_cm=0.48)
    c_mal_cape = build_cape_carrier(c_mal, extra_offset_cm=0.56)
    c_mal_cloak = build_cape_carrier(c_mal, extra_offset_cm=0.74)
    c_mal_over = build_cape_carrier(c_mal, extra_offset_cm=1.08)

    assets = [
        ("torso_female", "torso", [("skin", "#ffffff", build_cc0_torso_skin(c_fem))]),
        ("torso_male", "torso", [("skin", "#ffffff", build_cc0_torso_skin(c_mal))]),
    ]

    # 1) LADY ELEANOR (24) — Sewn Armscye Shoulder Seams + Rich Folded Prussian-Teal Cotehardie + Double-Piped V-Keyhole!
    def y_neck_el(th_val):
        th_w = ((th_val + np.pi) % (2.0 * np.pi)) - np.pi
        front = max(0.0, np.cos(th_w))
        return -12.6 - 5.1 * (front ** 1.30) - 4.4 * (max(0.0, 1.0 - abs(th_w) / 0.24) ** 1.25)

    def keep_el_gown(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        front = np.clip(np.cos(th), 0.0, 1.0)
        yn = -12.6 - 5.1 * (front ** 1.30) - 4.4 * (np.clip(1.0 - np.abs(th) / 0.24, 0.0, 1.0) ** 1.25)
        return yn - p[:, 1]

    def keep_el_chem(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        front = np.clip(np.cos(th), 0.0, 1.0)
        yn = -12.35 - 4.85 * (front ** 1.30) - 9.5 * np.exp(-((th / 0.36) ** 2))
        return np.minimum(yn - p[:, 1], np.minimum(p[:, 1] - (-19.6), 0.14 - wa))

    el_chem = cut_tailored_garment(c_fem, keep_el_chem, offset_cm=0.08, hem_thick_cm=0.10, fold_amp=0.04, fold_seed=11)
    el_gown = cut_tailored_garment(c_fem, keep_el_gown, offset_cm=0.18, hem_thick_cm=0.16, fold_amp=0.40, fold_seed=12, uv_scale=(5.2, 3.4))
    # Real sewn set-in sleeve shoulder seams (`Schulternähte`, CK3 Row 1 signature!)
    el_seams = [
        build_surface_projected_band(el_gown[0], el_gown[1], sample_3d_armscye_seam_curve(c_fem, sx, 0.045, el_gown[0]), half_width_cm=0.40, thick_cm=0.12, lift_cm=0.03, uv_v=4.5, seam_welt=True)
        for sx in (-1.0, 1.0)
    ]
    # Wide dark-crimson border + fine inner gold passementerie piping cord (matches CK3 Row 1 Right!)
    el_b_pts = _neckline_curve_pts(c_fem, lambda a: y_neck_el(a) - 0.22, np.linspace(0.23, 2.0 * np.pi - 0.23, 64))
    el_trim_scoop = build_surface_projected_band(el_gown[0], el_gown[1], el_b_pts, half_width_cm=0.72, thick_cm=0.10, lift_cm=0.04, uv_v=9.0)
    el_vl_pts = _neckline_curve_pts(c_fem, lambda a: y_neck_el(a) - 0.14, np.linspace(-0.245, -0.005, 16))
    el_vr_pts = _neckline_curve_pts(c_fem, lambda a: y_neck_el(a) - 0.14, np.linspace(0.005, 0.245, 16))
    el_vl = build_surface_projected_band(el_gown[0], el_gown[1], el_vl_pts, half_width_cm=0.54, thick_cm=0.10, lift_cm=0.045, uv_v=2.0, smooth_passes=2)
    el_vr = build_surface_projected_band(el_gown[0], el_gown[1], el_vr_pts, half_width_cm=0.54, thick_cm=0.10, lift_cm=0.045, uv_v=2.0, smooth_passes=2)
    el_pipe_pts = _neckline_curve_pts(c_fem, lambda a: y_neck_el(a) - 0.84, np.linspace(0.25, 2.0 * np.pi - 0.25, 58))
    el_pipe = build_surface_projected_band(el_gown[0], el_gown[1], el_pipe_pts, half_width_cm=0.18, thick_cm=0.08, lift_cm=0.06, uv_v=8.0)
    assets.append((
        "garment_eleanor_gown",
        "garment",
        bake_outfit_contact_ao([
            ("linen", "#eee3d0", el_chem),
            ("wool", "#10404f", el_gown),
            ("wool", "#0a2a35", merge_parts(el_seams)),
            ("velvet", "#6e131c", merge_parts([el_trim_scoop, el_vl, el_vr])),
            ("gold", "#dfb052", el_pipe),
        ]),
    ))

    # 2) DUKE GODFREY (38) — Chainmail Hauberk + Quilted Surcoat + Folded Warrior Cloak & Fluffy Guard-Hair Wolf/Sable Fur!
    def keep_gf_mail(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return (-11.0 - 1.5 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.3)) - p[:, 1]

    def keep_gf_surcoat(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return np.minimum((-12.6 - 4.9 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.6)) - p[:, 1], 0.14 - wa)

    gf_mail = cut_tailored_garment(c_mal, keep_gf_mail, offset_cm=0.20, hem_thick_cm=0.16, fold_amp=0.18, fold_seed=21, uv_scale=(5.6, 3.6))
    gf_coat = cut_tailored_garment(c_mal, keep_gf_surcoat, offset_cm=0.44, hem_thick_cm=0.22, fold_amp=0.24, fold_seed=22, uv_scale=(4.4, 2.6))
    gf_neck_pts = _neckline_curve_pts(c_mal, lambda a: -12.6 - 4.9 * (max(0.0, np.cos(a)) ** 1.6) - 0.30, np.linspace(-np.pi, np.pi, 64, endpoint=False))
    gf_collar_bind = build_surface_projected_band(gf_coat[0], gf_coat[1], gf_neck_pts, half_width_cm=0.52, thick_cm=0.12, lift_cm=0.04, uv_v=8.0, closed=True)
    bald_ths = np.linspace(0.74, -0.66, 28)
    bald_ys = np.linspace(-15.2, -34.0, 28)
    bald_c = _neckline_curve_pts(c_mal, lambda a: float(np.interp(a, bald_ths[::-1], bald_ys[::-1])), bald_ths)
    gf_baldric = build_surface_projected_band(gf_coat[0], gf_coat[1], bald_c, half_width_cm=1.10, thick_cm=0.18, lift_cm=0.05, uv_v=4.5)
    gf_sampler = make_surface_sampler([gf_coat, gf_baldric])
    gf_buckle = build_open_belt_buckle(gf_sampler, 0.14, -23.0, -0.62, 0.08, (0.0, 7.0, 0.0))

    def gf_xl(yv):
        return -4.6 - 6.0 * np.clip((-14.6 - yv) / 20.0, 0.0, 1.0)

    def gf_xr(yv):
        return 2.6 + 4.8 * np.clip((-14.6 - yv) / 20.0, 0.0, 1.0)

    def keep_gf_cape(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        yn = -12.2 - 2.3 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.3)
        t = np.clip((-14.6 - p[:, 1]) / 20.0, 0.0, 1.0)
        open_cut = np.where(p[:, 2] > -0.6, np.maximum((-4.6 - 6.0 * t) - p[:, 0], p[:, 0] - (2.6 + 4.8 * t)), 10.0)
        return np.minimum(yn - p[:, 1], open_cut)

    gf_cape = cut_tailored_garment(c_mal_cloak, keep_gf_cape, offset_cm=0.16, hem_thick_cm=0.22, fold_amp=0.50, fold_seed=24, uv_scale=(5.0, 3.2))
    gf_rim = sample_3d_mantle_rim_curve(c_mal_cloak, lambda yv: gf_xl(yv) - 0.85, lambda yv: gf_xr(yv) + 0.85, y_back_neck=-12.5, y_shoulder=-14.6)
    gf_fur_core, gf_fur_fringe = build_plush_fur_facing(c_mal_cloak, gf_rim, half_width_cm=1.58, thick_cm=0.46, uv_v=7.2, seed=24)
    assets.append((
        "garment_godfrey_armor",
        "garment",
        bake_outfit_contact_ao([
            ("chainmail", "#c6cfd8", gf_mail),
            ("gambeson", "#3d3728", gf_coat),
            ("leather", "#3f2213", merge_parts([gf_collar_bind, gf_baldric])),
            ("gold", "#bd924e", merge_parts(gf_buckle)),
            ("wool", "#28221c", gf_cape),
            ("sable", "#584231", gf_fur_core),
            ("fur_sable", "#584231", gf_fur_fringe),
        ]),
    ))

    # 3) CHANCELLOR HUGH (44) — Standing Collar + Sculpted Velvet Houppelande + Fluffy Sable Guard-Hair Lapels & Gold Chain!
    def keep_hg_robe(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return np.minimum((-11.3 - 2.3 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.4)) - p[:, 1], 0.14 - wa)

    hg_robe = cut_tailored_garment(c_mal, keep_hg_robe, offset_cm=0.18, hem_thick_cm=0.14, fold_amp=0.20, fold_seed=31, uv_scale=(4.6, 3.0))
    hg_st_collar = build_standing_neck_collar(
        skin_pts, y_base_front=-14.2, y_base_back=-11.8, height_cm=1.90, clear_cm=0.34, thick_cm=0.22, split_rad=0.09
    )

    def hg_open(yv):
        return 2.4 + 6.0 * np.clip((-14.8 - yv) / 20.0, 0.0, 1.0)

    def keep_hg_cape(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        yn = -12.3 - 2.4 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.35)
        ox = 2.4 + 6.0 * np.clip((-14.8 - p[:, 1]) / 20.0, 0.0, 1.0)
        return np.minimum(yn - p[:, 1], np.where(p[:, 2] > -0.6, np.abs(p[:, 0]) - ox, 10.0))

    hg_cape = cut_tailored_garment(c_mal_cape, keep_hg_cape, offset_cm=0.18, hem_thick_cm=0.20, fold_amp=0.48, fold_seed=32, uv_scale=(4.8, 3.0))
    hg_rim = sample_3d_mantle_rim_curve(c_mal_cape, lambda yv: -hg_open(yv) - 1.0, lambda yv: hg_open(yv) + 1.0, y_back_neck=-12.6, y_shoulder=-14.8)
    hg_sable_core, hg_sable_fringe = build_plush_fur_facing(c_mal_cape, hg_rim, half_width_cm=1.82, thick_cm=0.48, uv_v=7.8, seed=32)
    hg_sampler = make_surface_sampler([hg_robe, hg_cape, hg_sable_core])
    ch_th = np.linspace(-0.80, 0.80, 31)
    ch_y = -16.4 - 6.6 * (np.cos(ch_th * 1.25) ** 1.35)
    hg_chain_gold, hg_chain_gem = build_openwork_chain_of_office(hg_sampler, ch_th, ch_y, base_off=0.20, surf_fold=(0.0, 7.0, 0.0))
    assets.append((
        "garment_hugh_chancellor",
        "garment",
        bake_outfit_contact_ao([
            ("velvet", "#420f18", hg_robe),
            ("jacquard", "#221b19", hg_st_collar),
            ("velvet", "#5a1521", hg_cape),
            ("sable", "#967256", hg_sable_core),
            ("fur_sable", "#967256", hg_sable_fringe),
            ("gold", "#e2b856", merge_parts(hg_chain_gold)),
            ("gem_ruby", "#9c1020", hg_chain_gem),
        ]),
    ))

    # 4) DOWAGER MATILDA (60) — Emerald-Gold Damask Gown + Royal Ermine Mantle with Fluffy Guard-Hair Fringe & Ruby Clasp!
    def keep_mt_gown(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return (-12.5 - 4.5 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.48)) - p[:, 1]

    mt_gown = cut_tailored_garment(c_fem, keep_mt_gown, offset_cm=0.20, hem_thick_cm=0.16, fold_amp=0.24, fold_seed=41, uv_scale=(4.0, 2.1))
    mt_b_pts = _neckline_curve_pts(c_fem, lambda a: -12.5 - 4.5 * (max(0.0, np.cos(a)) ** 1.48) - 0.28, np.linspace(-np.pi, np.pi, 64, endpoint=False))
    mt_trim = build_surface_projected_band(mt_gown[0], mt_gown[1], mt_b_pts, half_width_cm=0.58, thick_cm=0.10, lift_cm=0.04, uv_v=8.0, closed=True)

    def mt_open(yv):
        return 2.5 + 6.4 * np.clip((-15.0 - yv) / 19.5, 0.0, 1.0)

    def keep_mt_cape(p, _wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        yn = -12.6 - 2.4 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.35)
        ox = 2.5 + 6.4 * np.clip((-15.0 - p[:, 1]) / 19.5, 0.0, 1.0)
        return np.minimum(yn - p[:, 1], np.where(p[:, 2] > -0.6, np.abs(p[:, 0]) - ox, 10.0))

    mt_cape = cut_tailored_garment(c_fem_cape, keep_mt_cape, offset_cm=0.16, hem_thick_cm=0.20, fold_amp=0.28, fold_seed=42, uv_scale=(3.8, 2.2))
    mt_rim = sample_3d_mantle_rim_curve(c_fem_cape, lambda yv: -mt_open(yv) - 0.95, lambda yv: mt_open(yv) + 0.95, y_back_neck=-12.9, y_shoulder=-15.0)
    mt_erm_core, mt_erm_fringe = build_plush_fur_facing(c_fem_cape, mt_rim, half_width_cm=1.76, thick_cm=0.48, uv_v=7.8, seed=42)
    mt_sampler = make_surface_sampler([mt_gown, mt_trim, mt_cape, mt_erm_core])
    brooch_gold, brooch_gem = build_claw_set_royal_brooch(mt_sampler, 0.0, -18.0, 0.18, (0.0, 7.0, 0.0))
    assets.append((
        "garment_matilda_royal",
        "garment",
        bake_outfit_contact_ao([
            ("brocade", "#2c5e3f", mt_gown),
            ("brocade", "#7a1e28", mt_trim),
            ("brocade", "#234c33", mt_cape),
            ("ermine", "#f2ece2", mt_erm_core),
            ("fur_ermine", "#f7f2ea", mt_erm_fringe),
            ("gold", "#e2b54e", merge_parts(brooch_gold)),
            ("gem_ruby", "#a80e1e", brooch_gem),
        ]),
    ))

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
        y_top = -10.8 - 2.3 * (front ** 1.25)
        y_low = -16.2 - 3.6 * (np.clip(np.cos(th + 0.35), 0.0, 1.0) ** 1.4)
        return np.minimum(y_top - p[:, 1], p[:, 1] - y_low)

    def keep_ms_asym_throw(p, _wa):
        # Asymmetric diagonal CK3 Row 5 Tagelmust scarf tail sweeping from viewer-left neck diagonally down chest!
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        front = np.clip(np.cos(th), 0.0, 1.0)
        y_top = -13.2 - 2.8 * np.clip((p[:, 0] + 6.5) / 13.5, 0.0, 1.0)
        # Diagonal scarf band centered along `x_c(y) = -3.8 + 0.18 * (-15 - y)`, half-width ~ 5.2 cm!
        t_drop = np.clip((-14.0 - p[:, 1]) / 18.0, 0.0, 1.0)
        x_center = -3.6 + 2.8 * t_drop
        half_w = 5.4 - 1.6 * t_drop
        in_band = half_w - np.abs(p[:, 0] - x_center)
        y_bot_tail = -28.8 - 1.5 * np.cos(p[:, 0] * 0.4)
        front_only = np.where(p[:, 2] > -0.5, in_band, -5.0)
        return np.minimum(np.minimum(y_top - p[:, 1], p[:, 1] - y_bot_tail), np.where(front > 0.2, front_only, -5.0))

    ms_tunic = cut_tailored_garment(c_mal, keep_ms_tunic, offset_cm=0.18, hem_thick_cm=0.14, fold_amp=0.22, fold_seed=51, uv_scale=(4.6, 2.8))
    ms_kaftan = cut_tailored_garment(c_mal, keep_ms_kaftan, offset_cm=0.42, hem_thick_cm=0.22, fold_amp=0.28, fold_seed=52, uv_scale=(4.0, 2.4))
    kaf_lapels = []
    for sx in (-1.0, 1.0):
        ys_l = np.linspace(-14.2, -35.0, 24)
        xs_l = sx * (2.55 + 4.3 * np.clip((-13.8 - ys_l) / 20.0, 0.0, 1.0))
        c_pts = _front_xy_curve_pts(ms_kaftan[0], xs_l, ys_l)
        kaf_lapels.append(build_surface_projected_band(ms_kaftan[0], ms_kaftan[1], c_pts, half_width_cm=0.58, thick_cm=0.10, lift_cm=0.04, uv_v=5.5))
    ms_cowl_neck = cut_tailored_garment(
        c_mal_cloak, keep_ms_neck_wrap, offset_cm=0.20, hem_thick_cm=0.26, fold_amp=0.24, fold_seed=53, uv_scale=(5.2, 3.2), horiz_pleat_amp=0.44
    )
    ms_cowl_tail = cut_tailored_garment(
        c_mal_over, keep_ms_asym_throw, offset_cm=0.18, hem_thick_cm=0.28, fold_amp=0.46, fold_seed=54, uv_scale=(4.8, 3.0), horiz_pleat_amp=0.22
    )
    assets.append((
        "garment_musa_emir",
        "garment",
        bake_outfit_contact_ao([
            ("jacquard", "#1d4266", ms_tunic),
            ("brocade", "#8a2224", ms_kaftan),
            ("gold", "#d8aa4a", merge_parts(kaf_lapels)),
            ("linen", "#dfd0b4", ms_cowl_neck),
            ("linen", "#e6d8be", ms_cowl_tail),
        ]),
    ))

    # 6) YOUNG LORD HENRY (19) — Standing Gold Collar + Set-In Brocade Sleeves + Continuous 3D Armscye Shoulder Seams!
    def keep_hn_vest(p, wa):
        th = np.arctan2(p[:, 0], p[:, 2] + 1.4)
        return np.minimum((-11.2 - 2.35 * (np.clip(np.cos(th), 0.0, 1.0) ** 1.38)) - p[:, 1], 0.052 - wa)

    def keep_hn_sleeves(p, wa):
        return np.minimum(-11.2 - p[:, 1], wa - 0.038)

    hn_doublet = cut_tailored_garment(c_mal, keep_hn_vest, offset_cm=0.20, hem_thick_cm=0.14, fold_amp=0.36, fold_seed=61, uv_scale=(5.2, 3.4))
    hn_sleeves = cut_tailored_garment(c_mal, keep_hn_sleeves, offset_cm=0.20, hem_thick_cm=0.12, fold_amp=0.36, fold_seed=61, uv_scale=(4.2, 2.6))
    hn_shirt_rim = build_standing_neck_collar(
        skin_pts, y_base_front=-13.35, y_base_back=-10.9, height_cm=1.35, clear_cm=0.22, thick_cm=0.10, split_rad=0.08
    )
    hn_collar = build_standing_neck_collar(
        skin_pts, y_base_front=-14.65, y_base_back=-12.0, height_cm=2.18, clear_cm=0.34, thick_cm=0.22, split_rad=0.11
    )
    pl_ys = np.linspace(-13.8, -35.2, 26)
    pl_pts = _front_xy_curve_pts(hn_doublet[0], np.zeros_like(pl_ys), pl_ys)
    hn_plack = build_surface_projected_band(hn_doublet[0], hn_doublet[1], pl_pts, half_width_cm=0.76, thick_cm=0.10, lift_cm=0.04, uv_v=4.2)
    hn_vtrim = []
    for sx in (-1.0, 1.0):
        vy = np.linspace(-15.0, -23.6, 20)
        vx = sx * np.linspace(9.4, 0.85, 20)
        vpts = _front_xy_curve_pts(hn_doublet[0], vx, vy)
        hn_vtrim.append(build_surface_projected_band(hn_doublet[0], hn_doublet[1], vpts, half_width_cm=0.40, thick_cm=0.09, lift_cm=0.035, uv_v=2.8))
    hn_epaulettes = [
        build_surface_projected_band(hn_doublet[0], hn_doublet[1], sample_3d_armscye_seam_curve(c_mal, sx, 0.045, hn_doublet[0]), half_width_cm=0.40, thick_cm=0.14, lift_cm=0.16, uv_v=5.2)
        for sx in (-1.0, 1.0)
    ]
    hn_sampler = make_surface_sampler([hn_doublet, hn_plack])
    hn_btns = [build_dome_boss(hn_sampler, 0.0, yb, 0.28, 0.28, 0.06, 0.20, nu=12, nv=5) for yb in (-16.2, -18.8, -21.4, -24.0, -26.6, -29.2)]
    assets.append((
        "garment_henry_doublet",
        "garment",
        bake_outfit_contact_ao([
            ("brocade", "#142748", hn_sleeves),
            ("jacquard", "#16294a", hn_doublet),
            ("linen", "#f0e8d8", hn_shirt_rim),
            ("brocade", "#b88a34", merge_parts([hn_collar, hn_plack, *hn_vtrim, *hn_epaulettes])),
            ("gold", "#e2b854", merge_parts(hn_btns)),
        ]),
    ))

    # 7) Royal Chased-Gold Jeweled Crown (Dowager Matilda)
    crown_gold, crown_gems = build_royal_crown_parts()
    crown_parts = [("gold", "#e2b652", merge_parts(crown_gold))]
    gem_tints = {"gem_ruby": "#a81424", "gem_emerald": "#14723e", "gem_sapphire": "#184296"}
    for gk, glist in crown_gems.items():
        if glist:
            crown_parts.append((gk, gem_tints[gk], merge_parts(glist)))
    assets.append(("headwear_matilda_crown", "headwear", crown_parts))

    # 8) Multi-Pleated Flat-Sheet Linen Emir Turban + Broad Tagelmust Veil Curtains (Sovereign Musa)
    turb_linen = build_emir_turban_parts()
    assets.append(("headwear_musa_turban", "headwear", [("linen", "#e2d4b8", merge_parts(turb_linen))]))
    return assets


def main():
    if len(sys.argv) < 5:
        raise SystemExit("usage: python3 -I pack_wardrobe_v2.py <ict_head_v2.bin.gz> <cc0_sources> <chainmail_img> <out_public_v2>")
    ict_bin, cc0_dir, chainmail_img, out_pub = sys.argv[1:5]
    out_tex = os.path.join(out_pub, "wardrobe_tex")
    out_bin = os.path.join(out_pub, "wardrobe_v2.bin.gz")

    if not os.path.exists(os.path.join(out_tex, "sable_a.webp")) or "--repack-tex" in sys.argv:
        pack_all_wardrobe_textures(cc0_dir, chainmail_img, out_tex)
    ict_pos, submeshes = load_packed_ict(ict_bin)
    skin_vi, skin_pts, _ = compute_ict_skin(ict_pos, submeshes)
    head_tree = cKDTree(skin_pts)
    ring_mask = (skin_pts[:, 1] > -13.4) & (skin_pts[:, 1] < -11.2)
    ring_vi = skin_vi[ring_mask]
    ring_pts = skin_pts[ring_mask]
    ring_th = np.arctan2(ring_pts[:, 0], ring_pts[:, 2] + 1.35)
    ring_tree = cKDTree(np.column_stack([np.cos(ring_th), np.sin(ring_th)]))

    assets = build_all_wardrobe_assets(skin_pts, cc0_dir)
    header_assets, chunks = [], []

    def add_chunk(arr, dtype):
        b = np.ascontiguousarray(arr, dtype=dtype).tobytes()
        chunks.append(b + b"\x00" * ((4 - (len(b) % 4)) % 4))

    for aid, kind, parts in assets:
        p_meta, tot_tris = [], 0
        for mat_id, tint_hex, (pos, nrm, uv, ao, idx) in parts:
            nv = len(pos)
            if kind == "headwear":
                _, nn_i = head_tree.query(pos)
                bvi = skin_vi[nn_i].astype(np.uint16)
                tw = np.full(nv, 0.72, dtype=np.float32)
            else:
                p_th = np.arctan2(pos[:, 0], pos[:, 2] + 1.35)
                _, nn_i = ring_tree.query(np.column_stack([np.cos(p_th), np.sin(p_th)]))
                bvi = ring_vi[nn_i].astype(np.uint16)
                r_cyl = np.hypot(pos[:, 0], pos[:, 2] + 1.35)
                neck_w = smoothstep(-21.5, -13.2, pos[:, 1]) * smoothstep(14.5, 6.8, r_cyl)
                tw = (0.90 * neck_w).astype(np.float32)
            p_meta.append({"mat": mat_id, "tint": tint_hex, "nv": int(nv), "ni": int(len(idx))})
            for arr, dt in [(pos, "<f4"), (nrm, "<f4"), (uv, "<f4"), (ao, "<f4"), (bvi, "<u2"), (tw, "<f4"), (idx, "<u4")]:
                add_chunk(arr, dt)
            tot_tris += len(idx) // 3
        header_assets.append({"id": aid, "kind": kind, "parts": p_meta})
        print(f"Packed wardrobe {aid:26s} ({kind:8s}): {len(p_meta)} parts / {tot_tris:5d} tris", flush=True)

    hb = json.dumps({"magic": "WDR2", "assets": header_assets}, separators=(",", ":")).encode("utf-8")
    hb_pad = hb + b" " * ((4 - (len(hb) % 4)) % 4)
    raw = b"".join([b"WDR2", struct.pack("<I", len(hb_pad)), hb_pad, *chunks])
    with gzip.open(out_bin, "wb", compresslevel=9) as f:
        f.write(raw)
    print(f"Wrote {out_bin}: raw={len(raw) / 1048576:.2f} MB -> gzip={os.path.getsize(out_bin) / 1048576:.2f} MB", flush=True)


if __name__ == "__main__":
    main()
