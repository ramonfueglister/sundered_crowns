# (V2 SOTA 2026) Multi-Tier Cohesive CK3 Guide-Lock Authoring & Head/Shoulder Collider Prep for Blender 5.1.2 Geometry Nodes.
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cc0_body_drape import build_cape_carrier, load_posed_cc0_carrier, smoothstep
from cc0_mantles import build_standing_neck_collar
from ict_io import compute_ict_skin
from pack_hair_strands_v2 import _load_packed_ict_with_uv, _shoulder_collider
from strand_braids import tuck_temple_behind_eye_plane
from strand_groom_core import SkullField


def _female_hl(az):
    ax = np.abs(np.asarray(az, dtype=np.float64))
    return 0.568 - 0.020 * np.cos(ax * 2.0) - 0.30 * smoothstep(0.62, 1.24, ax) - smoothstep(1.28, 1.85, ax) * 0.55


def _male_hl(az, m_depth=0.052, sb_el=0.12):
    ax = np.abs(np.asarray(az, dtype=np.float64))
    bf = 0.560 + m_depth * np.exp(-(((ax - 0.46) / 0.21) ** 2))
    return bf - smoothstep(0.76, 1.26, ax) * (bf - sb_el) - smoothstep(1.30, 1.80, ax) * 0.52


def _open_forehead_clear(az, el_raw, floor_lift=0.0):
    ax = abs(float(az))
    if ax < 0.94:
        w = 1.0 - float(smoothstep(0.66, 0.96, ax))
        fl = (0.565 + floor_lift - 0.10 * float(smoothstep(0.12, 0.86, ax))) * w + (-1.2) * (1.0 - w)
        return max(float(el_raw), fl)
    return float(el_raw)


def _over_apex(skull: SkullField, p_start, t_arc, lateral_flare=0.35, lift_cm=0.75):
    rel = np.asarray(p_start, dtype=np.float64) - skull.center
    d0 = rel / (float(np.linalg.norm(rel)) + 1e-8)
    sx = 1.0 if d0[0] >= 0.0 else -1.0
    ang0 = float(np.arctan2(d0[1], d0[2]))
    if ang0 < -0.4:
        ang0 += 2.0 * np.pi
    ang_t = ang0 + (max(ang0 + 0.22, np.pi + 0.18) - ang0) * (t_arc**0.95)
    x_tgt = sx * min(0.95, abs(d0[0]) * (1.0 + lateral_flare) + 0.24 * smoothstep(0.06, 0.82, abs(d0[0])))
    dx = d0[0] * (1.0 - t_arc**1.05) + x_tgt * (t_arc**1.05)
    yz_r = np.sqrt(max(0.05, 1.0 - dx * dx))
    az = float(np.arctan2(dx, yz_r * np.cos(ang_t)))
    el = float(np.arcsin(np.clip(yz_r * np.sin(ang_t), -1.0, 1.0)))
    el_ear = el - 0.14 * float(smoothstep(0.55, 0.92, abs(d0[0]))) * float(smoothstep(0.15, 0.85, t_arc))
    loft = 0.28 + lift_cm * (1.0 + 0.22 * float(smoothstep(0.45, 0.90, abs(d0[0])))) * np.sin(t_arc * np.pi * 0.85)
    return skull.skull_pts(az, el_ear, loft)


def _push_ear_clear_pt(p, sx):
    out = tuck_temple_behind_eye_plane(p, sx, 1)
    # Keep entire ±20 deg camera sightline around the ear pinna completely open & exposed!
    if abs(out[0]) > 5.75 and -3.05 < out[1] < 4.70 and out[2] > -2.25:
        tw = float(smoothstep(5.20, 4.40, out[1]) * smoothstep(2.40, 1.65, out[2]))
        out[2] = out[2] * (1.0 - tw) + min(out[2], -2.25) * tw
    return out


def _short_hairline_wisps(skull: SkullField, hl_fn, part_az, sx_list=(-1.0, 1.0), floor_lift=0.0):
    """Smooth 36-guide upward-sweeping feathered hairline baby-hair transition (never hanging down onto bare forehead!)."""
    s = np.linspace(0.0, 1.0, 20)
    wisps = []
    for sx in sx_list:
        for az_d in np.linspace(0.05, 0.86, 18):
            az0 = part_az + sx * float(az_d)
            el0 = max(float(hl_fn(az0)) + 0.012, _open_forehead_clear(az0, 0.0, floor_lift + 0.012))
            pts = []
            for sv in s:
                u = sv * 0.15
                az_u = az0 + sx * 0.28 * u
                el_u = _open_forehead_clear(
                    az_u, el0 + 0.045 * np.sin(sv * np.pi * 0.70) + 0.035 * u, floor_lift + 0.010
                )
                p = skull.skull_pts(az_u, el_u, 0.07 + 0.14 * np.sin(sv * np.pi * 0.80))
                pts.append(_push_ear_clear_pt(p, sx))
            wisps.append(np.array(pts))
    return wisps


def _build_eleanor_tiers(skull: SkullField):
    s = np.linspace(0.0, 1.0, 20)
    t0, t1, t2 = [], [], []
    specs = [
        (t0, 11, 4, 0.14, 0.02, 0.0),
        (t1, 10, 6, 0.42, 0.16, 0.30),
        (t2, 8, 3, 0.72, 0.24, 0.65),
    ]
    for dst, n_az, n_el, lift_pk, wave_a, diag in specs:
        for sx in (-1.0, 1.0):
            for ia, d_az in enumerate(np.linspace(0.15 if dst is t0 else 0.02, 2.98, n_az)):
                for ie, f_el in enumerate(np.linspace(0.20 if dst is t0 else 0.06, 0.84, n_el)):
                    az0 = float(sx * (d_az - (0.012 if (ia == 0 and (ie + (1 if sx > 0 else 0)) % 2 == 0) else 0.0)))
                    hl0 = float(_female_hl(az0))
                    el0 = hl0 + f_el * (1.40 - hl0)
                    wp = d_az * 1.65 + ie * 1.15 + sx * 0.45 + diag
                    pts = []
                    for sv in s:
                        az_u = az0 + sx * (1.32 * max(0.0, 1.38 - 0.40 * d_az)) * (
                            sv ** (1.75 if d_az < 0.35 else 1.08)
                        )
                        az_u += sx * (0.03 + 0.04 * diag) * np.sin(sv * 5.0 + wp)
                        el_lift = (0.14 + 0.04 * diag) * max(0.0, 1.0 - d_az / 1.1) * np.sin(sv * np.pi * 0.72)
                        el_u = min(1.48, _open_forehead_clear(az_u, el0 + el_lift - (el0 + 0.22) * (sv**1.55), 0.01))
                        loft = (
                            0.14
                            + (lift_pk + 0.18 * (ia % 2)) * np.sin(sv * np.pi * 0.82)
                            + wave_a * np.sin(sv * 6.0 + wp) * smoothstep(0.12, 0.82, sv)
                        )
                        p = skull.skull_pts(az_u, el_u, max(0.09, loft))
                        bun_pull = float(smoothstep(0.48, 1.0, sv)) * 0.94
                        p = p * (1.0 - bun_pull) + np.array([sx * (1.40 - 0.45 * f_el), -2.80, -8.90]) * bun_pull
                        pts.append(_push_ear_clear_pt(p, sx))
                    dst.append(np.array(pts))
    t3 = _short_hairline_wisps(skull, _female_hl, 0.0, floor_lift=0.01)
    return {'t0': np.array(t0), 't1': np.array(t1), 't2': np.array(t2), 't3': np.array(t3)}


def _build_godfrey_tiers(skull: SkullField):
    s = np.linspace(0.0, 1.0, 20)
    rng = np.random.default_rng(202)
    part_az = 0.03

    def hl(az):
        return _male_hl(az, m_depth=0.015, sb_el=-0.02) - 0.016 * np.exp(
            -(((np.asarray(az, dtype=np.float64) - part_az) / 0.18) ** 2)
        )

    t0, t1, t2 = [], [], []
    specs = [
        (t0, 13, 5, 0.24, 0.62, -16.4, 0.0),
        (t1, 10, 6, 1.04, 1.04, -15.4, 0.48),
        (t2, 8, 3, 1.50, 1.26, -14.6, 1.0),
    ]
    for dst, n_az, n_el, arch_h, wave_s, y_base, stagger_w in specs:
        for sx in (-1.0, 1.0):
            for ia, d_az in enumerate(np.linspace(0.15 if dst is t0 else 0.02, 3.04, n_az)):
                for ie, f_el in enumerate(np.linspace(0.20 if dst is t0 else 0.05, 0.85, n_el)):
                    az0 = float(
                        part_az + sx * (d_az - (0.012 if (ia == 0 and (ie + (1 if sx > 0 else 0)) % 2 == 0) else 0.0))
                    )
                    hl0 = float(hl(az0))
                    el0 = hl0 + f_el * (1.40 - hl0)
                    p_root = skull.skull_pts(az0, el0, 0.04)
                    wp = d_az * 1.25 + 1.15 * ie + sx * 0.45 + stagger_w * 1.2
                    y_end = y_base - 1.2 * (ia / max(1, n_az - 1)) - rng.uniform(0.0, 3.4 if stagger_w > 0.2 else 1.0)
                    pts = []
                    for sv in s:
                        if ia <= n_az - 3:
                            az_mid = sx * (1.36 + 0.56 * (ia / max(1, n_az - 3)) + 0.06 * f_el)
                            if sv < 0.38:
                                ue = smoothstep(0.0, 0.38, sv)
                                az_u = az0 + ((az_mid - az0 + np.pi) % (2.0 * np.pi) - np.pi) * (
                                    ue ** (1.48 if ia <= 3 else 1.08)
                                )
                                az_u += sx * 0.04 * stagger_w * np.sin(sv * 8.4 + wp)
                                el_arch = el0 + (0.28 + 0.07 * stagger_w) * (1.0 - f_el * 0.42) * np.sin(
                                    sv / 0.38 * np.pi * 0.78
                                )
                                el_u = min(
                                    1.47,
                                    _open_forehead_clear(
                                        az_u, el_arch * (1.0 - ue**1.45) + (0.38 - 0.035 * ia) * (ue**1.45), 0.02
                                    ),
                                )
                                lift = 0.16 + (arch_h + 0.22 * (ia % 2) * stagger_w) * np.sin(sv / 0.38 * np.pi * 0.85)
                                p = skull.skull_pts(az_u, el_u, lift)
                            else:
                                u = (sv - 0.38) / 0.62
                                p_anc = pts[-1]
                                env = smoothstep(0.0, 0.18, u)
                                x_tgt = sx * min(
                                    10.8,
                                    5.95 + 0.28 * (ia * 7.0 / max(1, n_az)) + 0.18 * (1.0 - f_el) + 0.25 * stagger_w,
                                )
                                x = (
                                    p_anc[0] * (1.0 - u * 0.62)
                                    + x_tgt * (u * 0.62)
                                    + wave_s * np.sin(u * 8.2 + wp) * env
                                )
                                y = p_anc[1] * (1.0 - u) + y_end * u
                                z = (
                                    p_anc[2] * (1.0 - u * 0.64)
                                    + (-1.75 - 0.28 * ia + 0.25 * stagger_w) * (u * 0.64)
                                    + 0.44 * np.cos(u * 8.2 + wp) * env
                                )
                                p = np.array([np.clip(x, -11.4, 11.4), y, min(z, -2.25) if y > -2.6 else z])
                        else:
                            if sv < 0.52:
                                p = _over_apex(
                                    skull, p_root, sv / 0.52, lateral_flare=0.45, lift_cm=arch_h * 0.82 + 0.22
                                )
                            else:
                                u = (sv - 0.52) / 0.48
                                p_anc = pts[-1]
                                p = np.array(
                                    [
                                        np.clip(
                                            p_anc[0] * (1.0 + 0.08 * u)
                                            + sx * (0.55 * u)
                                            + 0.45 * wave_s * np.sin(u * 6.4 + wp),
                                            -11.4,
                                            11.4,
                                        ),
                                        p_anc[1] * (1.0 - u) + y_end * u,
                                        min(-2.5, p_anc[2] - 0.55 * u),
                                    ]
                                )
                        pts.append(_push_ear_clear_pt(p, sx))
                    dst.append(np.array(pts))
    t3 = _short_hairline_wisps(skull, hl, part_az, floor_lift=0.02)
    return {'t0': np.array(t0), 't1': np.array(t1), 't2': np.array(t2), 't3': np.array(t3)}


def _build_hugh_tiers(skull: SkullField):
    s = np.linspace(0.0, 1.0, 20)
    rng = np.random.default_rng(303)
    part_az = -0.16

    def hl(az):
        ax = np.abs(np.asarray(az, dtype=np.float64))
        bf = 0.555 + 0.040 * np.exp(-(((ax - 0.46) / 0.21) ** 2))
        return bf - smoothstep(0.66, 1.16, ax) * (bf - 0.03) - smoothstep(1.30, 1.80, ax) * 0.52

    t0, t1, t2 = [], [], []
    specs = [
        (t0, 13, 5, 0.24, 0.06, 0.0),
        (t1, 11, 6, 1.08, 0.42, 0.58),
        (t2, 8, 3, 1.52, 0.56, 1.0),
    ]
    for dst, n_az, n_el, arch_l, curl_a, hero_w in specs:
        for sx in (-1.0, 1.0):
            for ia, d_az in enumerate(np.linspace(0.15 if dst is t0 else 0.02, 3.04, n_az)):
                for ie, f_el in enumerate(np.linspace(0.20 if dst is t0 else 0.05, 0.85, n_el)):
                    az0 = float(
                        part_az + sx * (d_az - (0.012 if (ia == 0 and (ie + (1 if sx > 0 else 0)) % 2 == 0) else 0.0))
                    )
                    hl0 = float(hl(az0))
                    is_back = abs(((az0 + np.pi) % (2.0 * np.pi)) - np.pi) > 1.38
                    el0 = hl0 + f_el * (1.42 - hl0)
                    el_end = (
                        (-0.86 + 0.44 * f_el - rng.uniform(0.0, 0.20 * hero_w))
                        if is_back
                        else (-0.56 + 0.56 * f_el - 0.08 * (ia / n_az))
                    )
                    wp = d_az * 1.7 + 1.25 * ie + sx * 0.55 + hero_w * 1.4
                    peak_l = arch_l + 0.42 * hero_w * (0.5 + 0.5 * np.sin(ia * 1.5 + sx * 0.9))
                    pts = []
                    for sv in s:
                        env = smoothstep(0.08, 0.30, sv)
                        az_u = az0 + sx * (1.12 * max(0.32, 1.18 - 0.24 * d_az)) * (
                            sv ** (1.38 if d_az < 0.36 else 0.90)
                        )
                        az_u += curl_a * 0.42 * np.sin(sv * 10.5 + wp) * env
                        el_arch = el0 + (0.24 + 0.10 * hero_w) * max(0.0, 1.0 - d_az / 1.2) * np.sin(sv * np.pi * 0.68)
                        el_sm = (
                            el_arch
                            - (el0 - el_end) * (sv ** (1.46 if d_az < 0.55 else 1.24))
                            + curl_a * 0.22 * np.cos(sv * 10.5 + wp) * env
                        )
                        brow_fl = 0.550 - 0.18 * float(smoothstep(0.15, 0.78, abs(az_u)))
                        el_u = float(
                            np.clip(
                                el_sm + max(0.0, brow_fl - el_sm) * (1.0 - float(smoothstep(0.56, 0.82, abs(az_u)))),
                                -0.88,
                                1.48,
                            )
                        )
                        loft = (
                            0.16
                            + peak_l * np.sin(sv * np.pi * 0.84)
                            + curl_a * 0.82 * np.cos(sv * 10.5 + wp) * smoothstep(0.12, 0.90, sv)
                        )
                        p = skull.skull_pts(az_u, el_u, max(0.12, loft))
                        p[0] += (
                            sx * (0.42 + 0.28 * hero_w) * smoothstep(0.42, 0.94, sv) * (1.0 if not is_back else 0.35)
                        )
                        pts.append(_push_ear_clear_pt(p, sx))
                    dst.append(np.array(pts))
    t3 = _short_hairline_wisps(skull, hl, part_az, floor_lift=0.02)
    return {'t0': np.array(t0), 't1': np.array(t1), 't2': np.array(t2), 't3': np.array(t3)}


def _build_matilda_tiers(skull: SkullField):
    s = np.linspace(0.0, 1.0, 20)
    rng = np.random.default_rng(404)
    part_az = -0.05
    hl_mt = lambda az: _female_hl(az) + 0.060 * np.exp(-((np.asarray(az, dtype=np.float64) / 0.52) ** 2))  # noqa: E731
    t0, t1, t2 = [], [], []
    specs = [
        (t0, 13, 5, 0.18, 0.56, -19.8, 0.0),
        (t1, 10, 6, 0.68, 0.92, -18.6, 0.45),
        (t2, 8, 3, 1.02, 1.10, -17.4, 1.0),
    ]
    for dst, n_az, n_el, loft_pk, wave_s, y_base, hero_w in specs:
        for sx in (-1.0, 1.0):
            for ia, d_az in enumerate(np.linspace(0.15 if dst is t0 else 0.02, 3.04, n_az)):
                for ie, f_el in enumerate(np.linspace(0.20 if dst is t0 else 0.06, 0.84, n_el)):
                    az0 = float(
                        part_az + sx * (d_az - (0.012 if (ia == 0 and (ie + (1 if sx > 0 else 0)) % 2 == 0) else 0.0))
                    )
                    hl0 = float(hl_mt(az0))
                    el0 = hl0 + f_el * (1.28 - hl0)
                    wp = d_az * 1.65 + 1.1 * ie + sx * 0.42 + hero_w * 1.1
                    y_end = y_base - rng.uniform(0.0, 3.6 if hero_w > 0.2 else 1.2)
                    pts = []
                    for sv in s:
                        az_s = az0 + sx * (0.98 * max(0.14, 1.18 - 0.35 * d_az)) * (
                            sv ** (1.75 if d_az < 0.34 else 0.84)
                        )
                        az_s += sx * 0.05 * hero_w * np.sin(sv * 7.8 + wp)
                        if sv < 0.34:
                            u = sv / 0.34
                            el_arch = el0 + 0.14 * max(0.0, 1.0 - d_az / 1.0) * np.sin(u * np.pi * 0.72)
                            el_u = _open_forehead_clear(az_s, el_arch * (1.0 - u**1.8) + 0.20 * (u**1.8), 0.01)
                            lm = (
                                (0.14 + 0.26 * np.sin(u * np.pi * 0.80))
                                if abs(az_s) < 0.70
                                else (0.18 + loft_pk * 0.62 * np.sin(u * np.pi * 0.80))
                            )
                            p = skull.skull_pts(az_s, min(1.38, el_u), lm)
                        else:
                            u = (sv - 0.34) / 0.66
                            rad_s = 8.95 + (1.65 + 0.45 * hero_w) * (u**1.04)
                            env = smoothstep(0.0, 0.18, u)
                            x = rad_s * np.sin(az_s) + wave_s * np.sin(u * 7.8 + wp) * env
                            z = (
                                0.15
                                + rad_s * np.cos(az_s) * (0.94 if np.cos(az_s) < 0 else 0.30)
                                + (0.36 + 0.24 * hero_w) * np.cos(u * 7.8 + wp) * env
                            )
                            p = np.array([np.clip(x, -11.4, 11.4), 3.6 * (1.0 - u) + y_end * u, z])
                        pts.append(_push_ear_clear_pt(p, sx))
                    dst.append(np.array(pts))
    t3 = _short_hairline_wisps(skull, hl_mt, part_az, floor_lift=0.01)
    return {'t0': np.array(t0), 't1': np.array(t1), 't2': np.array(t2), 't3': np.array(t3)}


def _build_henry_tiers(skull: SkullField):
    s = np.linspace(0.0, 1.0, 20)
    rng = np.random.default_rng(606)
    part_az = -0.16

    def hl(az):
        return _male_hl(az, m_depth=0.030, sb_el=0.14) - 0.014 * np.exp(
            -(((np.asarray(az, dtype=np.float64) - part_az) / 0.18) ** 2)
        )

    t0, t1, t2 = [], [], []
    specs = [
        (t0, 13, 5, 0.36, 0.56, -15.6, 0.0),
        (t1, 10, 6, 1.08, 0.90, -14.6, 0.45),
        (t2, 8, 3, 1.48, 1.06, -13.8, 1.0),
    ]
    for dst, n_az, n_el, loft_pk, wave_s, y_base, hero_w in specs:
        for sx in (-1.0, 1.0):
            for ia, d_az in enumerate(np.linspace(0.15 if dst is t0 else 0.02, 3.04, n_az)):
                for ie, f_el in enumerate(np.linspace(0.20 if dst is t0 else 0.06, 0.85, n_el)):
                    az0 = float(
                        part_az + sx * (d_az - (0.012 if (ia == 0 and (ie + (1 if sx > 0 else 0)) % 2 == 0) else 0.0))
                    )
                    hl0 = float(hl(az0))
                    el0 = hl0 + f_el * (1.42 - hl0)
                    wp = d_az * 1.45 + 1.15 * ie + sx * 0.45 + hero_w * 1.1
                    y_end = y_base - rng.uniform(0.0, 3.0 if hero_w > 0.2 else 1.0)
                    pts = []
                    for sv in s:
                        # Sweep forehead waves strongly outward across temples above brows (like CK3 Row 6 Right!)
                        az_s = az0 + sx * (1.18 * max(0.22, 1.32 - 0.30 * d_az)) * (
                            sv ** (1.35 if d_az < 0.42 else 0.86)
                        )
                        az_s += sx * 0.04 * hero_w * np.sin(sv * 7.6 + wp)
                        if sv < 0.36:
                            u = sv / 0.36
                            el_arch = el0 + (0.34 + 0.08 * hero_w) * max(0.0, 1.0 - d_az / 1.05) * (
                                1.0 - f_el * 0.42
                            ) * np.sin(u * np.pi * 0.74)
                            el_u = min(
                                1.48, _open_forehead_clear(az_s, el_arch * (1.0 - u**1.8) + 0.20 * (u**1.8), 0.052)
                            )
                            lift = 0.20 + (loft_pk + 0.22 * (ia % 2) * hero_w) * np.sin(u * np.pi * 0.82)
                            p = skull.skull_pts(az_s, el_u, lift)
                        else:
                            u = (sv - 0.36) / 0.64
                            y = 3.8 * (1.0 - u) + y_end * u
                            rad_s = 9.15 + (1.45 + 0.40 * hero_w) * u + 1.62 * np.clip((-8.0 - y) / 4.2, 0.0, 1.0)
                            env = smoothstep(0.0, 0.18, u)
                            x = rad_s * np.sin(az_s) + wave_s * np.sin(u * 7.6 + wp) * env
                            z = (
                                min(1.4, 0.22 + rad_s * np.cos(az_s) * (0.94 if np.cos(az_s) < 0 else 0.30))
                                + (0.36 + 0.24 * hero_w) * np.cos(u * 7.6 + wp) * env
                            )
                            p = np.array(
                                [
                                    np.clip(x, -11.2, 11.2),
                                    y,
                                    min(z, -1.65) if (y < -8.0 and abs(x) < 7.8 and z > -1.48) else z,
                                ]
                            )
                        pts.append(_push_ear_clear_pt(p, sx))
                    dst.append(np.array(pts))
    t3 = _short_hairline_wisps(skull, hl, part_az, floor_lift=0.048)
    return {'t0': np.array(t0), 't1': np.array(t1), 't2': np.array(t2), 't3': np.array(t3)}


def _build_col_mesh(carrier=None, ict_pos=None, submeshes=None, collar=None):
    """Extracts coarse triangle mesh `(V_cm, F)` for fast Blender `BVHTree` head+collar+shoulder raycasting."""
    vs, fs = [], []
    off = 0
    if ict_pos is not None and submeshes is not None:
        tri = np.vstack([submeshes['face'].reshape(-1, 3), submeshes['back'].reshape(-1, 3)])
        vs.append(ict_pos.astype(np.float32))
        fs.append(tri.astype(np.int32) + off)
        off += len(ict_pos)
    if carrier is not None:
        cp = carrier['cloth_pos'].astype(np.float32)
        cf = carrier['tris'].astype(np.int32)
        keep_f = cp[cf, 1].max(axis=1) > -26.0
        vs.append(cp)
        fs.append(cf[keep_f] + off)
        off += len(cp)
    if collar is not None:
        cp = collar[0].astype(np.float32)
        cf = collar[4].reshape(-1, 3).astype(np.int32)
        vs.append(cp)
        fs.append(cf + off)
        off += len(cp)
    return np.vstack(vs), np.vstack(fs)


def main():
    if len(sys.argv) < 4:
        raise SystemExit('usage: python3 -I blender_ck3_prep.py <ict_head_v2.bin.gz> <cc0_sources_dir> <out_in.npz>')
    ict_bin, cc0_dir, out_npz = sys.argv[1:4]
    ict_pos, _, submeshes = _load_packed_ict_with_uv(ict_bin)
    _, skin_pts, _ = compute_ict_skin(ict_pos, submeshes)

    fem_obj = os.path.join(
        cc0_dir, 'makehuman/makehuman_system_assets/proxymeshes/female_muscle_13442/female_muscle_13442.obj'
    )
    mal_obj = os.path.join(
        cc0_dir, 'makehuman/makehuman_system_assets/proxymeshes/male_muscle_13290/male_muscle_13290.obj'
    )
    c_fem = load_posed_cc0_carrier(fem_obj, skin_pts, sex='female', x_scale=0.97, arm_drop_deg=26.0)
    c_mal = load_posed_cc0_carrier(mal_obj, skin_pts, sex='male', x_scale=0.94, arm_drop_deg=28.0)
    c_fem_m = build_cape_carrier(c_fem, extra_offset_cm=0.92)
    c_mal_c = build_cape_carrier(c_mal, extra_offset_cm=1.05)

    hn_col = build_standing_neck_collar(
        skin_pts, y_base_front=-14.65, y_base_back=-12.0, height_cm=2.18, clear_cm=0.34, thick_cm=0.22, split_rad=0.11
    )
    hg_col = build_standing_neck_collar(
        skin_pts, y_base_front=-14.2, y_base_back=-11.8, height_cm=1.90, clear_cm=0.34, thick_cm=0.22, split_rad=0.09
    )

    sk_head = SkullField(ict_pos, submeshes)
    sk_godfrey = SkullField(ict_pos, submeshes, *_shoulder_collider(c_mal_c, extra_pad_cm=0.72))
    sk_hugh = SkullField(ict_pos, submeshes, *_shoulder_collider(c_mal_c, extra_pad_cm=0.55, collar_mesh=hg_col))
    sk_matilda = SkullField(ict_pos, submeshes, *_shoulder_collider(c_fem_m, extra_pad_cm=0.72))
    sk_henry = SkullField(ict_pos, submeshes, *_shoulder_collider(c_mal, extra_pad_cm=0.65, collar_mesh=hn_col))

    styles = {
        'hair_ck3_braid_crown': (_build_eleanor_tiers(sk_head), None, None),
        'hair_ck3_warrior_swept': (_build_godfrey_tiers(sk_godfrey), c_mal_c, None),
        'hair_ck3_noble_short': (_build_hugh_tiers(sk_hugh), c_mal_c, hg_col),
        'hair_ck3_queen_waves': (_build_matilda_tiers(sk_matilda), c_fem_m, None),
        'hair_ck3_prince_waves': (_build_henry_tiers(sk_henry), c_mal, hn_col),
    }

    payload = {}
    for sid, (tiers, car, col) in styles.items():
        for k, arr in tiers.items():
            payload[f'{sid}__{k}'] = arr.astype(np.float32)
        cv, cf = _build_col_mesh(car, ict_pos, submeshes, col)
        payload[f'{sid}__col_v'] = cv
        payload[f'{sid}__col_f'] = cf
        cnts = {k: len(v) for k, v in tiers.items()}
        print(f'Prepared {sid}: guides={cnts}, col_tris={len(cf)}', flush=True)

    os.makedirs(os.path.dirname(out_npz), exist_ok=True)
    np.savez_compressed(out_npz, **payload)
    print(f'Wrote {out_npz} ({os.path.getsize(out_npz) / 1024:.1f} KB)', flush=True)


if __name__ == '__main__':
    main()
