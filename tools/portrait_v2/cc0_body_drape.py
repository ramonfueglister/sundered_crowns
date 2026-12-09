# (V2 Gate 5) Real CC0 3D Human Upper-Body + Posed-Sleeve + 3D Cape-Draped Cloth Engine!
# Uses genuine CC0 anatomical topology (`female_muscle_13442` & `male_muscle_13290`, CC0 1.0),
# harmonic skeletal arm-lowering, cylindrical ICT neck welding, 3D cape-drape relaxation (zero polar shoulder singularity!),
# level-set garment cutting with boundary curve fairing, and split-normal turned-under 3D cloth hems.
import numpy as np
from scipy.spatial import cKDTree


def compute_normals(pos, idx):
    nrm = np.zeros_like(pos, dtype=np.float64)
    t = idx.reshape(-1, 3)
    if len(t) == 0:
        return nrm.astype(np.float32)
    fn = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
    for c in range(3):
        np.add.at(nrm, t[:, c], fn)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True) + 1e-8
    return nrm.astype(np.float32)


def smoothstep(e0, e1, x):
    if e1 < e0:
        t = np.clip((e0 - x) / max(e0 - e1, 1e-6), 0.0, 1.0)
    else:
        t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def subdivide_quads_once(v, quads, attrs_list):
    """1x bilinear quad subdivision for smooth tailored necklines, V-keyholes & armholes."""
    nv = len(v)
    edge_mid = {}
    v_list = [v]
    a_lists = [[a] for a in attrs_list]
    next_idx = nv

    edge_pairs_a, edge_pairs_b = [], []
    q_edge_ids = []
    for q in quads:
        eids = []
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            key = (a, b) if a < b else (b, a)
            eid = edge_mid.get(key)
            if eid is None:
                eid = next_idx
                edge_mid[key] = eid
                next_idx += 1
                edge_pairs_a.append(key[0])
                edge_pairs_b.append(key[1])
            eids.append(eid)
        q_edge_ids.append(eids)

    ea = np.array(edge_pairs_a, dtype=np.int32)
    eb = np.array(edge_pairs_b, dtype=np.int32)
    v_list.append(0.5 * (v[ea] + v[eb]))
    for idx_a, a in enumerate(attrs_list):
        a_lists[idx_a].append(0.5 * (a[ea] + a[eb]))

    q_arr = np.array(quads, dtype=np.int32)
    v_list.append(0.25 * (v[q_arr[:, 0]] + v[q_arr[:, 1]] + v[q_arr[:, 2]] + v[q_arr[:, 3]]))
    for idx_a, a in enumerate(attrs_list):
        a_lists[idx_a].append(0.25 * (a[q_arr[:, 0]] + a[q_arr[:, 1]] + a[q_arr[:, 2]] + a[q_arr[:, 3]]))

    center_start = next_idx
    new_quads = []
    for qi, q in enumerate(quads):
        e0, e1, e2, e3 = q_edge_ids[qi]
        c = center_start + qi
        new_quads.extend([[q[0], e0, c, e3], [e0, q[1], e1, c], [c, e1, q[2], e2], [e3, c, e2, q[3]]])

    v_out = np.vstack(v_list)
    a_out = [np.concatenate(al, axis=0) for al in a_lists]
    return v_out, new_quads, a_out


def load_posed_cc0_carrier(obj_path, ict_skin_pts, sex='male', x_scale=1.0, arm_drop_deg=None):
    """Loads CC0 human body, lowers A-pose arms into CK3 portrait pose, welds cylindrical neck to ICT, and drapes smooth cloth carrier."""
    is_f = sex == 'female'
    if arm_drop_deg is None:
        arm_drop_deg = 25.0 if is_f else 27.5

    vs, qs = [], []
    with open(obj_path) as f:
        for ln in f:
            if ln.startswith('v '):
                vs.append([float(t) * 10.0 for t in ln.split()[1:4]])
            elif ln.startswith('f '):
                idx = [int(t.split('/')[0]) - 1 for t in ln.split()[1:]]
                if len(idx) == 4:
                    qs.append(idx)
                elif len(idx) == 3:
                    qs.append([idx[0], idx[1], idx[2], idx[2]])
    v = np.array(vs, dtype=np.float64)
    top = float(v[:, 1].max())

    ny = top - 21.0
    nm = (v[:, 1] > ny - 0.8) & (v[:, 1] < ny + 0.8) & (v[:, 2] < (7.6 if is_f else 9.0))
    ict_nm = (ict_skin_pts[:, 1] > -11.4) & (ict_skin_pts[:, 1] < -9.8)
    sc = (0.98 if is_f else 0.94) * x_scale
    c_cc0 = v[nm].mean(0)
    c_ict = ict_skin_pts[ict_nm].mean(0)
    v[:, 0] = (v[:, 0] - c_cc0[0]) * sc
    v[:, 1] = (v[:, 1] - c_cc0[1]) * (0.98 if is_f else 0.95) + c_ict[1]
    v[:, 2] = (v[:, 2] - c_cc0[2]) * (0.98 if is_f else 0.95) + c_ict[2]
    # Align front lower-neck throat Z directly onto ICT's front throat Z (eliminates +3 cm submental/pelican chest shelf!)
    cc0_front = (np.abs(v[:, 0]) < 2.2) & (v[:, 1] > -14.2) & (v[:, 1] < -12.4) & (v[:, 2] > 0.0)
    ict_front = (
        (np.abs(ict_skin_pts[:, 0]) < 2.2)
        & (ict_skin_pts[:, 1] > -14.2)
        & (ict_skin_pts[:, 1] < -12.4)
        & (ict_skin_pts[:, 2] > 0.0)
    )
    if cc0_front.any() and ict_front.any():
        v[:, 2] += float(np.median(ict_skin_pts[ict_front, 2]) - np.median(v[cc0_front, 2])) + 0.15

    ea, eb = [], []
    for q in qs:
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            if a != b:
                ea.extend([a, b])
                eb.extend([b, a])
    ea = np.array(ea, dtype=np.int32)
    eb = np.array(eb, dtype=np.int32)
    deg = np.bincount(ea, minlength=len(v)).astype(np.float64) + 1e-8

    fix_torso = (
        (np.abs(v[:, 0]) < 10.6 * x_scale)
        | ((np.abs(v[:, 0]) < 12.2 * x_scale) & (v[:, 1] < -22.0))
        | (v[:, 1] > -12.8)
    )
    fix_l = (v[:, 0] < -27.5 * x_scale) & (v[:, 1] < -14.0)
    fix_r = (v[:, 0] > 27.5 * x_scale) & (v[:, 1] < -14.0)
    wl = np.where(fix_l, 1.0, 0.0)
    wr = np.where(fix_r, 1.0, 0.0)
    for _ in range(130):
        sl = np.bincount(ea, weights=wl[eb], minlength=len(v)) / deg
        sr = np.bincount(ea, weights=wr[eb], minlength=len(v)) / deg
        wl = np.where(fix_l, 1.0, np.where(fix_torso | fix_r, 0.0, sl))
        wr = np.where(fix_r, 1.0, np.where(fix_torso | fix_l, 0.0, sr))

    piv_x = (12.6 if is_f else 13.6) * x_scale
    piv_y = -17.0 if is_f else -17.3
    piv_z = -0.5 if is_f else -0.8
    w_arm = np.clip(wl + wr, 0.0, 1.0)
    rot_l = smoothstep(0.02, 0.52, wl)
    rot_r = smoothstep(0.02, 0.52, wr)
    for sx, wa in [(-1.0, rot_l), (1.0, rot_r)]:
        piv = np.array([sx * piv_x, piv_y, piv_z])
        ang_z = -sx * np.radians(arm_drop_deg) * wa
        ang_x = np.radians(7.0) * (wa**1.3)
        cz, sz = np.cos(ang_z), np.sin(ang_z)
        cx, sx_r = np.cos(ang_x), np.sin(ang_x)
        rel = v - piv
        nx = rel[:, 0] * cz - rel[:, 1] * sz
        ny_r = rel[:, 0] * sz + rel[:, 1] * cz
        ny2 = ny_r * cx - rel[:, 2] * sx_r
        nz2 = ny_r * sx_r + rel[:, 2] * cx
        v[:, 0] = piv[0] + nx
        v[:, 1] = piv[1] + ny2
        v[:, 2] = piv[2] + nz2

    # Exclude CC0 submental chin (z > 4.8) while keeping 100% of the throat cylinder (z <= 3.9) intact all the way up to y = -9.0!
    chin_excl = (v[:, 1] > -13.4) & (v[:, 2] > 4.8)
    keep_v = (v[:, 1] > -38.5) & (v[:, 1] < -8.8) & (~chin_excl)
    keep_q = [q for q in qs if all(keep_v[vi] for vi in q) and len(set(q)) == 4]
    used = sorted({vi for q in keep_q for vi in q})
    rm = {vi: i for i, vi in enumerate(used)}
    v_sub = v[used].copy()
    wa_sub = wl[used] - wr[used]
    warm_sub = w_arm[used]
    q_sub = [[rm[vi] for vi in q] for q in keep_q]

    r_neck_cyl = np.hypot(v_sub[:, 0], v_sub[:, 2] + 1.35)
    weld_w = smoothstep(-16.0, -11.6, v_sub[:, 1]) * smoothstep(8.5, 6.2, r_neck_cyl)
    weld_idx = np.where(weld_w > 1e-3)[0]
    ict_cyl = ict_skin_pts[
        (ict_skin_pts[:, 1] < -7.0) & (ict_skin_pts[:, 1] > -16.6) & (np.abs(ict_skin_pts[:, 0]) < 7.2)
    ]
    ict_cyl_tree = cKDTree(ict_cyl)
    if len(weld_idx) > 0:
        _, ii_w = ict_cyl_tree.query(v_sub[weld_idx])
        v_sub[weld_idx] = v_sub[weld_idx] * (1.0 - weld_w[weld_idx, None]) + ict_cyl[ii_w] * weld_w[weld_idx, None]

    v_hi, q_hi, (warm_hi, wasign_hi) = subdivide_quads_once(v_sub, q_sub, [warm_sub, wa_sub])

    ea2, eb2 = [], []
    for q in q_hi:
        for i in range(4):
            a, b = q[i], q[(i + 1) % 4]
            ea2.extend([a, b])
            eb2.extend([b, a])
    ea2 = np.array(ea2, dtype=np.int32)
    eb2 = np.array(eb2, dtype=np.int32)
    deg2 = np.bincount(ea2, minlength=len(v_hi)).astype(np.float64) + 1e-8

    tris = []
    for q in q_hi:
        tris.extend([(q[0], q[1], q[2]), (q[0], q[2], q[3])])
    tri_arr = np.array(tris, dtype=np.uint32).ravel()

    v_flesh = v_hi.copy()
    flesh_zone = smoothstep(-11.8, -14.8, v_hi[:, 1]) * smoothstep(-37.8, -34.5, v_hi[:, 1])
    n0 = compute_normals(v_flesh, tri_arr).astype(np.float64)
    for _ in range(8):
        avg = np.column_stack(
            [np.bincount(ea2, weights=v_flesh[:, c][eb2], minlength=len(v_hi)) / deg2 for c in range(3)]
        )
        v_flesh = v_flesh * (1.0 - 0.36 * flesh_zone[:, None]) + avg * (0.36 * flesh_zone[:, None])
    v_flesh += n0 * (0.08 * flesh_zone)[:, None]

    body_nrm = compute_normals(v_flesh, tri_arr).astype(np.float64)

    # Structured medieval cylindrical sleeve fullness (eliminates naked bicep/elbow gym-shirt pinch at y < -22 cm!)
    sleeve_pad = (0.58 if is_f else 0.96) * smoothstep(0.14, 0.38, warm_hi) * smoothstep(-18.5, -29.5, v_flesh[:, 1])
    min_cloth_off = 0.22 + sleeve_pad * 0.92
    v_cloth = v_flesh + body_nrm * (0.24 + sleeve_pad)[:, None]
    cloth_zone = smoothstep(-11.8, -14.6, v_flesh[:, 1]) * smoothstep(-37.6, -33.8, v_flesh[:, 1])
    for _ in range(28):
        avg = np.column_stack(
            [np.bincount(ea2, weights=v_cloth[:, c][eb2], minlength=len(v_flesh)) / deg2 for c in range(3)]
        )
        v_cloth = v_cloth * (1.0 - 0.52 * cloth_zone[:, None]) + avg * (0.52 * cloth_zone[:, None])
        pen = ((v_cloth - v_flesh) * body_nrm).sum(axis=-1)
        v_cloth += body_nrm * np.maximum(0.0, min_cloth_off - pen)[:, None]

    cloth_nrm = compute_normals(v_cloth, tri_arr).astype(np.float64)
    return {
        'sex': sex,
        'body_pos': v_flesh,
        'body_nrm': body_nrm,
        'cloth_pos': v_cloth,
        'cloth_nrm': cloth_nrm,
        'quads': q_hi,
        'tris': tri_arr.reshape(-1, 3),
        'w_arm': warm_hi,
        'w_arm_signed': wasign_hi,
        'ea': ea2,
        'eb': eb2,
        'deg': deg2,
    }


def build_cape_carrier(carrier, extra_offset_cm=0.52, bridge_iters=42):
    """Builds a true 3D draped mantle/cape/shawl mesh directly over `carrier` (eliminates 100% of polar shoulder singularities!)."""
    cp = carrier['cloth_pos']
    cn = carrier['cloth_nrm']
    wa = carrier['w_arm']
    ea, eb, deg = carrier['ea'], carrier['eb'], carrier['deg']
    tri_arr = carrier['tris'].ravel()

    # Bridge outward across armpit & bicep grooves so heavy royal mantles/houppelandes drape in smooth noble folds!
    armpit_fill = np.exp(-(((wa - 0.22) / 0.18) ** 2)) * smoothstep(-16.0, -25.0, cp[:, 1])
    v_cape = cp + cn * (extra_offset_cm + 0.65 * armpit_fill)[:, None]
    lower_flair = smoothstep(-17.5, -34.5, cp[:, 1]) * 0.56
    rad_xz = np.column_stack([cp[:, 0], np.zeros(len(cp)), cp[:, 2] + 1.4])
    rad_xz /= np.linalg.norm(rad_xz, axis=-1, keepdims=True) + 1e-8
    v_cape += rad_xz * lower_flair[:, None]

    zone = smoothstep(-11.8, -14.8, cp[:, 1]) * smoothstep(-37.8, -34.2, cp[:, 1])
    min_clear = extra_offset_cm * 0.90
    for _ in range(bridge_iters):
        avg = np.column_stack([np.bincount(ea, weights=v_cape[:, c][eb], minlength=len(cp)) / deg for c in range(3)])
        v_cape = v_cape * (1.0 - 0.56 * zone[:, None]) + avg * (0.56 * zone[:, None])
        pen = ((v_cape - cp) * cn).sum(axis=-1)
        v_cape += cn * np.maximum(0.0, min_clear - pen)[:, None]

    cape_nrm = compute_normals(v_cape, tri_arr).astype(np.float64)
    return {
        'sex': carrier['sex'],
        'body_pos': cp,
        'body_nrm': cn,
        'cloth_pos': v_cape,
        'cloth_nrm': cape_nrm,
        'quads': carrier['quads'],
        'tris': carrier['tris'],
        # Zero sleeve seam split: mantles & shawls wrap continuously across chest, shoulders & arms!
        'w_arm': np.zeros_like(wa),
        'w_arm_signed': carrier['w_arm_signed'],
        'ea': ea,
        'eb': eb,
        'deg': deg,
    }


def compute_garment_uvs(pos, _w_arm, _w_arm_signed, uv_scale=(3.2, 2.2)):
    """Branch-cut-free C-infinity 3D Tailor UVs with non-zero Jacobian across +-X sleeves, +Y shoulders & +-Z chest/back!"""
    u_3d = pos[:, 0] + 0.44 * np.tanh(pos[:, 0] / 4.8) * (2.6 - pos[:, 2])
    v_3d = (-10.0 - pos[:, 1]) - 0.32 * pos[:, 2]
    u = (0.5 + u_3d / 38.0) * uv_scale[0]
    v = (v_3d / 26.0) * uv_scale[1]
    return np.column_stack([u, v]).astype(np.float32)


def cut_tailored_garment(
    carrier,
    keep_fn,
    offset_cm=0.22,
    hem_thick_cm=0.22,
    fold_amp=0.16,
    fold_seed=1,
    uv_scale=(3.4, 2.2),
    y_bot=-35.8,
    horiz_pleat_amp=0.0,
):
    """Cuts a tailored 3D garment with boundary polyline fairing & SPLIT-VERTEX turned-under 3D hems (ZERO black normal inversion!)."""
    base_p = carrier['cloth_pos']
    base_n = carrier['cloth_nrm']
    w_arm = carrier['w_arm']
    tris = carrier['tris']

    rng = np.random.default_rng(fold_seed)
    ph1, ph2 = rng.uniform(0, 6.28, 2)
    th = np.arctan2(base_p[:, 0], base_p[:, 2] + 1.6)
    drop = smoothstep(-15.6, -24.0, base_p[:, 1])
    sil_keep = 1.0 - 0.55 * smoothstep(0.45, 0.82, np.abs(base_n[:, 0])) * smoothstep(-21.5, -15.0, base_p[:, 1])
    # Sculpted medieval cloth tension & gravity drape folds (kills smooth stretchy neoprene look!)
    raw_hang = 0.58 * np.sin(th * 7.0 + ph1 + 0.08 * base_p[:, 1]) + 0.42 * np.cos(
        th * 11.0 + ph2 - 0.06 * base_p[:, 1]
    )
    hang_f = (np.sign(raw_hang) * (np.abs(raw_hang) ** 0.78)) * drop * sil_keep
    # Diagonal pectoral-to-armpit pull creases radiating from front armscye (±11.5, -20.5) toward chest & down inner sleeves!
    front_chest = smoothstep(-1.5, 2.8, base_p[:, 2]) * smoothstep(-15.2, -19.5, base_p[:, 1])
    diag_coord = np.abs(base_p[:, 0]) * 0.62 + (base_p[:, 1] + 20.5) * 0.85
    armpit_zone = np.exp(-(((w_arm - 0.17) / 0.13) ** 2)) * front_chest
    arm_creases = 0.78 * armpit_zone * (0.5 + 0.5 * np.sin(diag_coord * 1.55 + ph1)) ** 1.25
    sleeve_gathers = (
        0.44
        * smoothstep(0.22, 0.48, w_arm)
        * smoothstep(-20.0, -27.0, base_p[:, 1])
        * np.sin(base_p[:, 1] * 1.25 + ph2)
    )
    h_wave = np.sin(base_p[:, 1] * 2.10 + 0.55 * np.sin(th * 2.0 + 0.4)) + 0.50 * np.cos(base_p[:, 1] * 3.6 - th * 1.0)
    h_pleats = horiz_pleat_amp * (0.52 + 0.48 * h_wave)

    f_wave = hang_f + arm_creases + sleeve_gathers
    disp = offset_cm + fold_amp * (0.52 + 0.48 * f_wave) + h_pleats
    p_out = base_p + base_n * disp[:, None]
    pen = ((p_out - carrier['body_pos']) * carrier['body_nrm']).sum(axis=-1)
    p_out += carrier['body_nrm'] * np.maximum(0.0, 0.15 - pen)[:, None]

    f_val = np.minimum(keep_fn(base_p, w_arm), base_p[:, 1] - y_bot)
    p_snap = p_out.copy()
    t_f = f_val[tris]
    keep_tri_mask = (t_f > 0.0).sum(axis=1) >= 2
    active_tris = tris[keep_tri_mask]

    neg_v = f_val < 0.0
    if neg_v.any() and len(active_tris) > 0:
        acc_p = np.zeros_like(p_snap)
        acc_w = np.zeros(len(p_snap))
        for c0, c1 in [(0, 1), (1, 2), (2, 0), (1, 0), (2, 1), (0, 2)]:
            va, vb = active_tris[:, c0], active_tris[:, c1]
            m = (f_val[va] < 0.0) & (f_val[vb] >= 0.0)
            if m.any():
                va_m, vb_m = va[m], vb[m]
                t_int = np.clip(-f_val[va_m] / (f_val[vb_m] - f_val[va_m] + 1e-8), 0.0, 1.0)
                pt = p_out[va_m] * (1.0 - t_int[:, None]) + p_out[vb_m] * t_int[:, None]
                for c in range(3):
                    np.add.at(acc_p[:, c], va_m, pt[:, c])
                np.add.at(acc_w, va_m, 1.0)
        snapped = acc_w > 0
        p_snap[snapped] = acc_p[snapped] / acc_w[snapped, None]

    # Filter out any collapsed/sliver snapped triangles so WebGPU dpdx/dpdy normalMap tangents NEVER produce 0/0 NaN black pixels!
    if len(active_tris) > 0:
        tri_area2 = np.linalg.norm(
            np.cross(
                p_snap[active_tris[:, 1]] - p_snap[active_tris[:, 0]],
                p_snap[active_tris[:, 2]] - p_snap[active_tris[:, 0]],
            ),
            axis=-1,
        )
        active_tris = active_tris[tri_area2 > 4e-3]

    used = np.unique(active_tris)
    rm = np.full(len(p_snap), -1, dtype=np.int32)
    rm[used] = np.arange(len(used), dtype=np.int32)
    g_pos = p_snap[used].copy()
    g_nrm_base = base_n[used]
    g_body_p = carrier['body_pos'][used]
    g_body_n = carrier['body_nrm'][used]
    g_warm = w_arm[used]
    g_wasign = carrier['w_arm_signed'][used]
    g_tris = rm[active_tris]

    edge_cnt = {}
    dir_edges = []
    for a, b, c in g_tris:
        for u_e, v_e in [(int(a), int(b)), (int(b), int(c)), (int(c), int(a))]:
            key = (u_e, v_e) if u_e < v_e else (v_e, u_e)
            edge_cnt[key] = edge_cnt.get(key, 0) + 1
            dir_edges.append((u_e, v_e, key))
    bnd = [
        (u_e, v_e)
        for u_e, v_e, k in dir_edges
        if edge_cnt[k] == 1 and 0.5 * (g_pos[u_e, 1] + g_pos[v_e, 1]) > y_bot + 0.7
    ]
    if bnd:
        bnd_adj = {}
        for u_e, v_e in bnd:
            bnd_adj.setdefault(u_e, []).append(v_e)
            bnd_adj.setdefault(v_e, []).append(u_e)
        for _ in range(4):
            new_p = g_pos.copy()
            for vi, nbrs in bnd_adj.items():
                if len(nbrs) >= 2:
                    cand = 0.45 * g_pos[vi] + 0.55 * g_pos[nbrs].mean(axis=0)
                    pen_b = ((cand - g_body_p[vi]) * g_body_n[vi]).sum()
                    if pen_b < offset_cm * 0.85:
                        cand += g_body_n[vi] * (offset_cm * 0.85 - pen_b)
                    new_p[vi] = cand
            g_pos = new_p

    g_uv = compute_garment_uvs(g_pos, g_warm, g_wasign, uv_scale=uv_scale)
    h_ao_wave = h_wave[used] * (0.38 if horiz_pleat_amp > 0.05 else 0.0)
    f_loc = f_wave[used] * (1.58 if fold_amp > 0.15 else 1.05) + h_ao_wave
    armpit_dark = 1.0 - 0.52 * np.exp(-(((g_warm - 0.18) / 0.085) ** 2)) * smoothstep(
        -16.4, -23.2, g_pos[:, 1]
    ) * smoothstep(3.8, -2.5, g_pos[:, 2])
    min_ao_y = 0.26 + 0.22 * smoothstep(-19.5, -15.2, g_pos[:, 1])
    g_ao = np.clip((0.81 + 0.34 * f_loc) * armpit_dark, min_ao_y, 1.0).astype(np.float32)

    # Compute 100% pure front-surface normals BEFORE adding split-vertex turned-under hem (ZERO black normal cancellation!)
    front_idx = g_tris.astype(np.uint32).ravel()
    front_nrm = compute_normals(g_pos, front_idx)

    if hem_thick_cm > 0.02 and bnd:
        b_verts = sorted({vi for e in bnd for vi in e})
        top_map, bot_map = {}, {}
        extra_p, extra_n, extra_uv, extra_ao = [], [], [], []
        n0 = len(g_pos)
        for vi in b_verts:
            top_map[vi] = n0 + len(extra_p)
            extra_p.append(g_pos[vi])
            extra_n.append(front_nrm[vi])
            extra_uv.append(g_uv[vi])
            extra_ao.append(float(g_ao[vi]) * 0.90)
            bot_map[vi] = n0 + len(extra_p)
            extra_p.append(g_pos[vi] - g_nrm_base[vi] * hem_thick_cm)
            extra_n.append(front_nrm[vi] * 0.35 + np.array([0.0, 0.55, 0.15], dtype=np.float32))
            extra_uv.append(g_uv[vi] + np.array([0.008, 0.038], dtype=np.float32))
            extra_ao.append(0.56)
        hem_tris = []
        all_p_tmp = np.vstack([g_pos, np.array(extra_p, dtype=np.float64)])
        for u_e, v_e in bnd:
            if np.linalg.norm(g_pos[v_e] - g_pos[u_e]) < 4e-2:
                continue
            ut, vt = top_map[u_e], top_map[v_e]
            ub, vb = bot_map[u_e], bot_map[v_e]
            hem_tris.extend([(vt, ut, ub), (vt, ub, vb)])
        if hem_tris:
            g_pos = all_p_tmp
            en = np.array(extra_n, dtype=np.float32)
            en /= np.linalg.norm(en, axis=-1, keepdims=True) + 1e-8
            front_nrm = np.vstack([front_nrm, en])
            g_uv = np.vstack([g_uv, np.array(extra_uv, dtype=np.float32)])
            g_ao = np.concatenate([g_ao, np.array(extra_ao, dtype=np.float32)])
            g_tris = np.vstack([g_tris, np.array(hem_tris, dtype=np.int32)])

    return g_pos.astype(np.float32), front_nrm.astype(np.float32), g_uv, g_ao, g_tris.astype(np.uint32).ravel()
