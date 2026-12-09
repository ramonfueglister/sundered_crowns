# Landmark-anchored anatomical character sculpt morphs for ICT-FaceKit:
#  - sculpt_feminine (graceful heart-shaped cheeks, refined nose/jaw, expressive almond eye frame)
#  - sculpt_elder (gender-preserving 60yo maturity, nasolabial folds, tear troughs, soft jowls)
#  - sculpt_warrior (heavy supraorbital brow bossing, 3D glabella frown furrow, square cleft jaw/chin, aquiline bridge)
#  - sculpt_aristocrat (lean high cheekbones, hollow gaunt sub-malar cheeks, narrow hooked statesman nose)
#  - sculpt_emir (regal high cheekbones, noble straight bridge, sculpted lips & strong jawline)
import numpy as np


def smoothstep(edge0, edge1, x):
    denom = float(edge1 - edge0)
    if abs(denom) < 1e-6:
        return np.zeros_like(x, dtype=np.float32)
    t = np.clip((x - edge0) / denom, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def build_anatomical_sculpts(v0, lm68, groups):
    """Builds 5 landmark-anchored character sculpt deltas directly on ICT-FaceKit (in cm)."""
    x, y, z = v0[:, 0], v0[:, 1], v0[:, 2]
    ax = np.abs(x)

    eye_vi = set()
    for mtl in (
        'M_ScleraLeft',
        'M_ScleraRight',
        'M_IrisLeft',
        'M_IrisRight',
        'M_LacrimalFluid',
        'M_EyeOcclusion',
        'M_EyeLashes',
    ):
        for f in groups.get(mtl, []):
            for vi, _ in f:
                eye_vi.add(vi)
    non_eye = np.ones(len(v0), dtype=np.float32)
    if eye_vi:
        non_eye[list(eye_vi)] = 0.0

    eye_l_c = v0[[lm68[i] for i in range(42, 48)]].mean(0)
    eye_r_c = v0[[lm68[i] for i in range(36, 42)]].mean(0)
    d_eye_min = np.minimum(np.linalg.norm(v0 - eye_l_c, axis=-1), np.linalg.norm(v0 - eye_r_c, axis=-1))
    away_from_eyes = smoothstep(1.75, 2.65, d_eye_min)

    p_brow_y = float(v0[[lm68[i] for i in range(17, 27)], 1].mean())
    p_eye_y = float(v0[[lm68[i] for i in range(36, 48)], 1].mean())
    p_nose_y = float(v0[lm68[33], 1])
    p_mouth_y = float(v0[[lm68[i] for i in range(48, 60)], 1].mean())
    p_chin_y = float(v0[lm68[8], 1])

    lip_env = np.exp(-((ax / 2.4) ** 2)) * np.exp(-(((y - p_mouth_y) / 1.05) ** 2)) * smoothstep(8.8, 10.6, z)
    lip_sign = np.tanh((y - p_mouth_y) * 2.5)

    # 1) sculpt_feminine — graceful CK3 noblewoman bone structure + tucked lower chest flange so contrapposto yaw NEVER pokes through!
    d_fem = np.zeros_like(v0)
    upper_neck = smoothstep(-7.4, -10.8, y) * smoothstep(-14.2, -11.4, y)
    bottom_flange = smoothstep(-14.6, -18.2, y)
    d_fem[:, 0] -= x * (0.085 * upper_neck)
    d_fem[:, 2] -= (z + 1.5) * (0.035 * upper_neck) + 0.55 * bottom_flange * smoothstep(1.0, 5.5, z)

    brow_zone = (
        np.exp(-(((y - (p_brow_y + 0.35)) / 1.50) ** 2))
        * smoothstep(6.0, 9.2, z)
        * smoothstep(7.5, 4.2, ax)
        * away_from_eyes
    )
    d_fem[:, 2] -= 0.24 * brow_zone
    outer_brow = (
        np.exp(-(((ax - 4.4) / 1.75) ** 2))
        * np.exp(-(((y - (p_brow_y - 0.15)) / 1.15) ** 2))
        * smoothstep(6.5, 9.0, z)
        * smoothstep(1.50, 2.25, d_eye_min)
    )
    d_fem[:, 1] += 0.04 * outer_brow

    jaw_m = np.exp(-(((y - (p_chin_y + 2.3)) / 3.1) ** 2)) * smoothstep(2.0, 5.4, ax) * smoothstep(-1.5, 4.5, z)
    d_fem[:, 0] -= np.sign(x) * (0.46 * jaw_m)
    d_fem[:, 1] += 0.16 * jaw_m
    chin_m = np.exp(-(((y - p_chin_y) / 2.0) ** 2)) * np.exp(-((ax / 3.0) ** 2)) * smoothstep(5.5, 9.5, z)
    d_fem[:, 0] -= x * (0.12 * chin_m)
    d_fem[:, 2] -= 0.10 * chin_m
    d_fem[:, 1] += 0.18 * chin_m

    cheek_m = (
        np.exp(-(((ax - 4.8) / 1.85) ** 2))
        * np.exp(-(((y - (p_eye_y - 1.9)) / 1.75) ** 2))
        * smoothstep(5.0, 8.5, z)
        * away_from_eyes
    )
    d_fem[:, 2] += 0.26 * cheek_m
    d_fem[:, 1] += 0.14 * cheek_m

    nose_m = (
        np.exp(-((ax / 1.85) ** 2))
        * np.exp(-(((y - (p_nose_y + 1.0)) / 2.2) ** 2))
        * smoothstep(9.2, 11.4, z)
        * away_from_eyes
    )
    d_fem[:, 0] -= x * (0.105 * nose_m)
    d_fem[:, 2] -= 0.14 * nose_m
    d_fem[:, 1] += 0.10 * nose_m

    # Refined natural medieval lip contour + tucked oral commissure dimples (eliminates forward "duck-lip" protrusion!)
    commissure_tuck = (
        np.exp(-(((ax - 2.35) / 0.62) ** 2)) * np.exp(-(((y - p_mouth_y) / 0.65) ** 2)) * smoothstep(8.2, 10.2, z)
    )
    d_fem[:, 2] += 0.075 * lip_env - 0.11 * commissure_tuck
    d_fem[:, 1] += 0.075 * lip_sign * lip_env
    d_fem *= non_eye[:, None]

    # 2) sculpt_elder — dignified gender-preserving 60yo aging
    d_old = np.zeros_like(v0)
    hood_m = (
        np.exp(-(((ax - 3.85) / 1.85) ** 2))
        * np.exp(-(((y - (p_eye_y + 1.15)) / 0.74) ** 2))
        * smoothstep(p_eye_y + 0.52, p_eye_y + 0.96, y)
        * smoothstep(6.8, 9.2, z)
    )
    d_old[:, 1] -= 0.20 * hood_m
    d_old[:, 2] += 0.12 * hood_m

    below_eye = smoothstep(p_eye_y - 0.52, p_eye_y - 1.08, y)
    trough_m = (
        np.exp(-(((ax - 3.15) / 1.80) ** 2))
        * np.exp(-(((y - (p_eye_y - 1.75)) / 0.76) ** 2))
        * below_eye
        * smoothstep(7.0, 9.5, z)
    )
    d_old[:, 2] -= 0.23 * trough_m
    d_old[:, 1] -= 0.08 * trough_m
    bag_m = (
        np.exp(-(((ax - 3.30) / 1.60) ** 2))
        * np.exp(-(((y - (p_eye_y - 1.10)) / 0.50) ** 2))
        * below_eye
        * smoothstep(7.4, 9.6, z)
    )
    d_old[:, 2] += 0.14 * bag_m

    temple_m = (
        np.exp(-(((ax - 6.6) / 1.50) ** 2))
        * np.exp(-(((y - (p_eye_y + 2.2)) / 2.2) ** 2))
        * smoothstep(1.5, 5.5, z)
        * away_from_eyes
    )
    d_old[:, 0] -= np.sign(x) * (0.24 * temple_m)
    buccal_m = (
        np.exp(-(((ax - 5.1) / 1.80) ** 2)) * np.exp(-(((y - (p_mouth_y + 0.85)) / 2.0) ** 2)) * smoothstep(4.2, 8.2, z)
    )
    d_old[:, 0] -= np.sign(x) * (0.26 * buccal_m)
    d_old[:, 2] -= 0.16 * buccal_m

    t_nl = np.clip(((p_nose_y + 0.42) - y) / 3.9, 0.0, 1.0)
    x_nl = 1.84 + 1.55 * (t_nl**0.85)
    nl_span = np.maximum(np.sin(np.pi * t_nl), 0.0) ** 0.65 * smoothstep(7.0, 9.3, z)
    nl_crease = np.exp(-(((ax - x_nl) / 0.56) ** 2)) * nl_span
    nl_pad = np.exp(-(((ax - (x_nl + 0.88)) / 0.82) ** 2)) * nl_span
    d_old[:, 2] -= 0.24 * nl_crease
    d_old[:, 2] += 0.21 * nl_pad
    d_old[:, 1] -= 0.16 * nl_pad

    jowl_m = (
        np.exp(-(((ax - 3.75) / 1.75) ** 2))
        * np.exp(-(((y - (p_chin_y + 1.15)) / 1.65) ** 2))
        * smoothstep(3.4, 7.8, z)
    )
    d_old[:, 1] -= 0.24 * jowl_m
    d_old[:, 0] += np.sign(x) * (0.10 * jowl_m)
    d_old[:, 2] += 0.11 * jowl_m

    mario_m = (
        np.exp(-(((ax - 2.65) / 0.64) ** 2))
        * np.exp(-(((y - (p_mouth_y - 1.50)) / 1.35) ** 2))
        * smoothstep(7.2, 9.8, z)
    )
    d_old[:, 2] -= 0.16 * mario_m
    d_old[:, 1] -= 0.11 * lip_sign * lip_env
    d_old[:, 2] -= 0.09 * lip_env
    ntip_m = np.exp(-((ax / 1.50) ** 2)) * np.exp(-(((y - (p_nose_y + 0.3)) / 1.30) ** 2)) * smoothstep(10.6, 12.6, z)
    d_old[:, 1] -= 0.13 * ntip_m
    subm_m = np.exp(-((ax / 4.0) ** 2)) * np.exp(-(((y - (p_chin_y - 1.65)) / 1.9) ** 2)) * smoothstep(1.6, 6.5, z)
    d_old[:, 1] -= 0.22 * subm_m
    d_old[:, 2] += 0.18 * subm_m
    d_old *= non_eye[:, None]

    # 3) sculpt_warrior — fierce CK3 Row 2 battle-hardened duke: heavy brow overhang, 3D glabella furrow, square jaw & muscular neck!
    d_war = np.zeros_like(v0)
    sup_brow = (
        np.exp(-(((y - (p_brow_y - 0.15)) / 1.05) ** 2))
        * np.exp(-(((ax - 2.5) / 2.6) ** 2))
        * smoothstep(6.8, 9.6, z)
        * away_from_eyes
    )
    d_war[:, 2] += 0.36 * sup_brow
    d_war[:, 1] -= 0.18 * sup_brow * np.exp(-((ax / 3.4) ** 2))
    # Carved 3D glabella scowl furrow between eyebrows
    glab_3d = (
        np.exp(-(((ax - 0.55) / 0.34) ** 2))
        * np.exp(-(((y - (p_brow_y + 0.05)) / 1.25) ** 2))
        * smoothstep(7.5, 10.2, z)
    )
    d_war[:, 2] -= 0.24 * glab_3d
    # Strong dorsal nasal bridge + wider square gonion jaw + prominent cleft chin + thick muscular bull neck!
    bridge_w = (
        np.exp(-((ax / 1.15) ** 2))
        * np.exp(-(((y - (p_eye_y - 0.55)) / 1.35) ** 2))
        * smoothstep(9.5, 11.8, z)
        * away_from_eyes
    )
    d_war[:, 2] += 0.22 * bridge_w
    gonion_w = (
        np.exp(-(((y - (p_chin_y + 2.1)) / 2.3) ** 2)) * np.exp(-(((ax - 5.4) / 1.8) ** 2)) * smoothstep(0.5, 6.5, z)
    )
    d_war[:, 0] += np.sign(x) * (0.44 * gonion_w)
    d_war[:, 1] -= 0.14 * gonion_w
    chin_w = np.exp(-(((y - p_chin_y) / 1.6) ** 2)) * np.exp(-((ax / 2.4) ** 2)) * smoothstep(6.5, 10.2, z)
    cleft = np.exp(-((ax / 0.38) ** 2)) * np.exp(-(((y - (p_chin_y + 0.2)) / 0.9) ** 2)) * smoothstep(8.0, 10.5, z)
    d_war[:, 2] += 0.26 * chin_w - 0.16 * cleft
    bull_neck = smoothstep(-7.5, -13.5, y)
    d_war[:, 0] += np.sign(x) * (0.36 * bull_neck * smoothstep(1.5, 6.5, ax))
    d_war *= non_eye[:, None]

    # 4) sculpt_aristocrat — lean shrewd medieval chancellor: hollow gaunt cheeks, high zygoma, aquiline hook nose!
    d_ari = np.zeros_like(v0)
    zyg_a = (
        np.exp(-(((ax - 5.6) / 1.45) ** 2))
        * np.exp(-(((y - (p_eye_y - 1.45)) / 1.35) ** 2))
        * smoothstep(4.2, 8.2, z)
        * away_from_eyes
    )
    d_ari[:, 0] += np.sign(x) * (0.24 * zyg_a)
    d_ari[:, 2] += 0.22 * zyg_a
    hollow_a = (
        np.exp(-(((ax - 4.5) / 1.55) ** 2))
        * np.exp(-(((y - (p_mouth_y + 0.95)) / 1.85) ** 2))
        * smoothstep(4.5, 8.5, z)
    )
    d_ari[:, 0] -= np.sign(x) * (0.36 * hollow_a)
    d_ari[:, 2] -= 0.24 * hollow_a
    hook_bridge = (
        np.exp(-((ax / 0.95) ** 2))
        * np.exp(-(((y - (p_eye_y - 0.8)) / 1.4) ** 2))
        * smoothstep(9.6, 12.0, z)
        * away_from_eyes
    )
    hook_tip = np.exp(-((ax / 1.25) ** 2)) * np.exp(-(((y - p_nose_y) / 1.1) ** 2)) * smoothstep(10.5, 12.8, z)
    d_ari[:, 2] += 0.26 * hook_bridge
    d_ari[:, 1] -= 0.22 * hook_tip
    d_ari[:, 0] -= x * (0.14 * hook_tip)
    d_ari *= non_eye[:, None]

    # 5) sculpt_emir — noble sovereign cheekbones, defined brow arch, sculpted full lips & strong regal jaw
    d_emr = np.zeros_like(v0)
    zyg_e = (
        np.exp(-(((ax - 5.2) / 1.7) ** 2))
        * np.exp(-(((y - (p_eye_y - 1.6)) / 1.5) ** 2))
        * smoothstep(4.8, 8.6, z)
        * away_from_eyes
    )
    d_emr[:, 2] += 0.24 * zyg_e
    d_emr[:, 0] += np.sign(x) * (0.16 * zyg_e)
    d_emr[:, 2] += 0.20 * lip_env
    d_emr[:, 1] += 0.08 * lip_sign * lip_env
    jaw_e = (
        np.exp(-(((y - (p_chin_y + 1.8)) / 2.4) ** 2)) * np.exp(-(((ax - 4.8) / 1.8) ** 2)) * smoothstep(1.5, 7.2, z)
    )
    d_emr[:, 0] += np.sign(x) * (0.22 * jaw_e)
    d_emr[:, 2] += 0.16 * chin_w
    d_emr *= non_eye[:, None]

    return [
        ('sculpt_feminine', d_fem),
        ('sculpt_elder', d_old),
        ('sculpt_warrior', d_war),
        ('sculpt_aristocrat', d_ari),
        ('sculpt_emir', d_emr),
    ]


def build_brow_fierce_delta(brow_pos, brow_uvs):
    """CK3 Row 2 Warrior V-Scowl (`\\  /`): drives inner brow heads sharply down/inward & lifts outer peaks aggressively!"""
    nu, nv = 18, 5
    d = np.zeros_like(brow_pos)
    for side in range(2):
        base = side * nu * nv
        sx = 1.0 if side == 1 else -1.0
        for iu in range(nu):
            u = brow_uvs[base + iu * nv, 0]  # 0 = medial inner head, 1 = lateral outer tail
            down_inner = -0.28 * np.exp(-((u / 0.38) ** 2))
            peak_outer = 0.08 * np.exp(-(((u - 0.68) / 0.24) ** 2))
            pinch_x = -sx * 0.22 * np.exp(-((u / 0.42) ** 2))
            push_z = 0.09 * np.exp(-((u / 0.60) ** 2)) + 0.03
            for iv in range(nv):
                idx = base + iu * nv + iv
                d[idx, 0] += pinch_x
                d[idx, 1] += down_inner + peak_outer
                d[idx, 2] += push_z
    return d


def build_brow_slim_delta(brow_pos, brow_uvs):
    """Refines & gently arches the 3D eyebrow ribbons for feminine/delicate faces without changing skin vertices."""
    nu, nv = 18, 5
    d = np.zeros_like(brow_pos)
    for side in range(2):
        base = side * nu * nv
        for iu in range(nu):
            u = brow_uvs[base + iu * nv, 0]
            center = brow_pos[base + iu * nv + 2]
            arch_y = 0.02 * np.exp(-(((u - 0.64) / 0.25) ** 2))
            shrink = 0.18 + 0.10 * u
            for iv in range(nv):
                idx = base + iu * nv + iv
                d[idx] = (center - brow_pos[idx]) * shrink
                d[idx, 1] += arch_y
    return d
