# (V2 Gate 5) Pure 3D-Surface Medieval Collars, Embroidered Passementerie & Stitched Armscye Shoulder Seams,
# 3D Clumped Fur Shawl Collars + Fluffy Alpha Guard-Hair Tuft Cards (kills rubber-sausage fur edge!),
# and Multi-Layer 3D Outfit Contact Ambient Occlusion!
import numpy as np
from scipy.spatial import cKDTree
from wardrobe_geo import make_grid_surface


def build_standing_neck_collar(
    ict_skin_pts,
    y_base_front=-14.6,
    y_base_back=-11.9,
    height_cm=2.10,
    clear_cm=0.34,
    thick_cm=0.23,
    split_rad=0.10,
    uv_rep=7.5,
):
    nu = 76
    thetas = np.linspace(split_rad, 2.0 * np.pi - split_rad, nu)
    center_z = -1.35

    neck_pts = ict_skin_pts[
        (ict_skin_pts[:, 1] > -16.6) & (ict_skin_pts[:, 1] < -8.0) & (np.abs(ict_skin_pts[:, 0]) < 7.2)
    ]
    n_th = np.arctan2(neck_pts[:, 0], neck_pts[:, 2] - center_z) % (2.0 * np.pi)
    n_r = np.hypot(neck_pts[:, 0], neck_pts[:, 2] - center_z)

    prof = [
        (0.00, -0.32, 0.64),
        (0.14, thick_cm * 0.92, 0.92),
        (0.50, thick_cm * 1.04, 1.00),
        (0.86, thick_cm * 0.96, 0.98),
        (1.00, thick_cm * 0.46, 0.92),
        (0.88, -0.02, 0.62),
        (0.74, -0.08, 0.52),
    ]
    nv = len(prof)
    r_grid = np.zeros((nv, nu), dtype=np.float64)
    y_grid = np.zeros((nv, nu), dtype=np.float64)
    ao_g = np.ones((nv, nu), dtype=np.float64)

    for iu, th in enumerate(thetas):
        front_f = 0.5 + 0.5 * np.cos(th)
        yb = y_base_back * (1.0 - front_f) + y_base_front * (front_f**1.22)
        end_d = min(th - split_rad, (2.0 * np.pi - split_rad) - th)
        h_loc = height_cm * (0.62 + 0.38 * min(1.0, end_d / 0.14))
        d_ang = np.abs(((n_th - th + np.pi) % (2.0 * np.pi)) - np.pi)

        for iv, (hf, dr, ao_v) in enumerate(prof):
            y_cur = yb + hf * h_loc
            m = (d_ang < 0.28) & (np.abs(neck_pts[:, 1] - y_cur) < 1.10)
            r_ref = float(np.percentile(n_r[m], 88)) if m.sum() >= 3 else 5.85
            r_grid[iv, iu] = r_ref + clear_cm + dr
            y_grid[iv, iu] = y_cur
            ao_g[iv, iu] = ao_v * (0.82 + 0.18 * max(0.0, np.cos(th)))

    for _ in range(12):
        r_grid[:, 1:-1] = 0.25 * r_grid[:, :-2] + 0.50 * r_grid[:, 1:-1] + 0.25 * r_grid[:, 2:]
        r_grid[:, 0] = 0.65 * r_grid[:, 0] + 0.35 * r_grid[:, 1]
        r_grid[:, -1] = 0.65 * r_grid[:, -1] + 0.35 * r_grid[:, -2]

    pos_g = np.zeros((nv, nu, 3), dtype=np.float64)
    u_g = np.zeros((nv, nu), dtype=np.float64)
    v_g = np.zeros((nv, nu), dtype=np.float64)
    for iv in range(nv):
        for iu, th in enumerate(thetas):
            rt = r_grid[iv, iu]
            pos_g[iv, iu] = [rt * np.sin(th), y_grid[iv, iu], center_z + rt * np.cos(th)]
            u_g[iv, iu] = (iu / (nu - 1)) * uv_rep
            v_g[iv, iu] = (iv / (nv - 1)) * 0.65

    return make_grid_surface(pos_g, u_g, v_g, wrap_u=False, ao_grid=ao_g)


def _eval_smooth_tangent_surface(tree, target_pos, target_nrm, q_pts, k_nn=14):
    dists, ii = tree.query(q_pts, k=min(k_nn, len(target_pos)))
    w = 1.0 / (dists**2 + 0.16)
    w /= w.sum(axis=1, keepdims=True)
    p_avg = (target_pos[ii] * w[:, :, None]).sum(axis=1)
    n_avg = (target_nrm[ii] * w[:, :, None]).sum(axis=1)
    n_avg /= np.linalg.norm(n_avg, axis=-1, keepdims=True) + 1e-8
    dn = ((q_pts - p_avg) * n_avg).sum(axis=-1, keepdims=True)
    return q_pts - dn * n_avg, n_avg


def build_surface_projected_band(
    target_pos,
    target_nrm,
    centerline_pts,
    half_width_cm=0.58,
    thick_cm=0.11,
    lift_cm=0.05,
    uv_u=0.45,
    uv_v=6.0,
    closed=False,
    smooth_passes=5,
    seam_welt=False,
):
    """Projects a tailored embroidered border, stitched armscye shoulder welt, placket, or baldric onto the C1 cloth surface."""
    tree = cKDTree(target_pos)
    c_raw = np.asarray(centerline_pts, dtype=np.float64).copy()
    for _ in range(smooth_passes):
        if closed:
            c_raw = 0.25 * np.roll(c_raw, -1, axis=0) + 0.50 * c_raw + 0.25 * np.roll(c_raw, 1, axis=0)
        elif len(c_raw) > 3:
            c_raw[1:-1] = 0.25 * c_raw[:-2] + 0.50 * c_raw[1:-1] + 0.25 * c_raw[2:]

    c_surf, c_nrm = _eval_smooth_tangent_surface(tree, target_pos, target_nrm, c_raw)
    tang = np.roll(c_surf, -1, axis=0) - np.roll(c_surf, 1, axis=0) if closed else np.gradient(c_surf, axis=0)
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8
    side = np.cross(c_nrm, tang)
    side /= np.linalg.norm(side, axis=-1, keepdims=True) + 1e-8

    if seam_welt:
        # Stitched medieval set-in sleeve armscye seam: recessed dark stitch groove + folded fabric allowance ridge!
        prof = [
            (-1.00, -0.10, 0.76),
            (-0.55, 0.35, 0.88),
            (-0.16, -0.35, 0.34),
            (0.00, -0.45, 0.28),
            (0.22, 0.95, 0.96),
            (0.65, 0.60, 0.90),
            (1.00, -0.10, 0.74),
        ]
    else:
        prof = [
            (-1.00, -0.08, 0.42),
            (-0.84, 1.08, 0.96),
            (-0.60, 0.80, 0.66),
            (0.00, 1.00, 1.00),
            (0.60, 0.80, 0.66),
            (0.84, 1.08, 0.96),
            (1.00, -0.08, 0.42),
        ]
    ns, nw = len(c_surf), len(prof)
    q_all = np.zeros((ns, nw, 3), dtype=np.float64)
    for i in range(ns):
        for j, (sw, _, _) in enumerate(prof):
            q_all[i, j] = c_surf[i] + side[i] * (sw * half_width_cm)
    p_flat, n_flat = _eval_smooth_tangent_surface(tree, target_pos, target_nrm, q_all.reshape(-1, 3))
    p_grid = p_flat.reshape(ns, nw, 3)
    n_grid = n_flat.reshape(ns, nw, 3)

    pos_g = np.zeros((ns, nw, 3), dtype=np.float64)
    u_g, v_g, ao_g = np.zeros((ns, nw)), np.zeros((ns, nw)), np.ones((ns, nw))
    for i in range(ns):
        ti = i / max(ns - 1, 1)
        for j, (_, hf, aov) in enumerate(prof):
            pos_g[i, j] = p_grid[i, j] + n_grid[i, j] * (lift_cm + thick_cm * hf)
            u_g[i, j] = (j / (nw - 1)) * uv_u
            v_g[i, j] = ti * uv_v
            ao_g[i, j] = aov
    if closed:
        pos_g = np.vstack([pos_g, pos_g[:1]])
        u_g = np.vstack([u_g, u_g[:1]])
        v_g = np.vstack([v_g, np.full((1, nw), uv_v)])
        ao_g = np.vstack([ao_g, ao_g[:1]])
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=False, ao_grid=ao_g)


def sample_3d_armscye_seam_curve(carrier, side_sign=1.0, w_target=0.125, garment_pos=None):
    """Extracts the continuous 3D set-in sleeve shoulder armscye loop directly on `garment_pos` (`front armpit -> acromion -> rear armpit`)."""
    cp = garment_pos if garment_pos is not None else carrier['cloth_pos']
    base_cp = carrier['cloth_pos']
    if garment_pos is not None:
        _, nn = cKDTree(base_cp).query(cp)
        wa_s = carrier['w_arm'][nn] * np.sign(carrier['w_arm_signed'][nn] + 1e-6) * side_sign
    else:
        wa_s = carrier['w_arm'] * np.sign(carrier['w_arm_signed'] + 1e-6) * side_sign
    tol = min(0.045, max(0.018, w_target * 0.52))
    m = (wa_s > w_target - tol) & (wa_s < w_target + tol) & (cp[:, 1] > -24.5)
    ring_p = cp[m]
    cy = float(ring_p[:, 1].min()) + 0.6
    cz = 0.5 * float(ring_p[:, 2].min() + ring_p[:, 2].max())
    angs = np.arctan2(ring_p[:, 1] - cy, ring_p[:, 2] - cz)
    angs_u = np.where(angs < -1.1, angs + 2.0 * np.pi, angs)
    q_angs = np.linspace(-0.65, 3.30, 48)
    pts = []
    for qa in q_angs:
        d = np.abs(angs_u - qa)
        ii = np.argsort(d)[:8]
        w = 1.0 / (d[ii] ** 2 + 0.04)
        pts.append((ring_p[ii] * (w / w.sum())[:, None]).sum(axis=0))
    return np.array(pts, dtype=np.float64)


def sample_3d_mantle_rim_curve(cape_carrier, x_left_fn, x_right_fn, y_back_neck=-12.8, y_shoulder=-14.8, y_bot=-34.8):
    cp = cape_carrier['cloth_pos']
    front_m = cp[:, 2] > -0.8
    cp_f = cp[front_m]
    tree_f = cKDTree(cp_f[:, :2])

    ths = np.arctan2(cp[:, 0], cp[:, 2] + 1.4)
    tree_cyl = cKDTree(
        np.vstack(
            [
                np.column_stack([ths * 14.0, cp[:, 1]]),
                np.column_stack([(ths + 2.0 * np.pi) * 14.0, cp[:, 1]]),
                np.column_stack([(ths - 2.0 * np.pi) * 14.0, cp[:, 1]]),
            ]
        )
    )

    pts_3d = []
    for yq in np.linspace(y_bot, y_shoulder, 24):
        xq = float(x_left_fn(yq))
        dists, ii = tree_f.query([xq, yq], k=6)
        w = 1.0 / (dists**2 + 0.15)
        pts_3d.append((cp_f[ii] * (w / w.sum())[:, None]).sum(axis=0))

    th_l = float(np.arctan2(pts_3d[-1][0], pts_3d[-1][2] + 1.4))
    yq_r = float(y_shoulder)
    xq_r = float(x_right_fn(yq_r))
    dists_r, ii_r = tree_f.query([xq_r, yq_r], k=6)
    w_r = 1.0 / (dists_r**2 + 0.15)
    pt_r_top = (cp_f[ii_r] * (w_r / w_r.sum())[:, None]).sum(axis=0)
    th_r = float(np.arctan2(pt_r_top[0], pt_r_top[2] + 1.4))

    arc_l = th_l if th_l < 0 else -0.45
    arc_r = th_r if th_r > 0 else 0.45
    total_back = (arc_l + np.pi) + (np.pi - arc_r)
    n_back = 28
    for k in range(1, n_back):
        fb = k / n_back
        ang_raw = arc_l - fb * total_back
        aw = ((ang_raw + np.pi) % (2.0 * np.pi)) - np.pi
        back_f = 0.5 - 0.5 * np.cos(aw)
        yb = y_shoulder * (1.0 - back_f) + y_back_neck * back_f
        d_c, ii_c = tree_cyl.query([aw * 14.0, yb], k=8)
        wc = 1.0 / (d_c**2 + 0.15)
        pts_3d.append((cp[ii_c % len(cp)] * (wc / wc.sum())[:, None]).sum(axis=0))

    for yq in np.linspace(y_shoulder, y_bot, 24):
        xq = float(x_right_fn(yq))
        dists, ii = tree_f.query([xq, yq], k=6)
        w = 1.0 / (dists**2 + 0.15)
        pts_3d.append((cp_f[ii] * (w / w.sum())[:, None]).sum(axis=0))

    return np.array(pts_3d, dtype=np.float64)


def build_plush_fur_facing(
    cape_carrier,
    rim_3d_pts,
    half_width_cm=1.75,
    thick_cm=0.46,
    uv_v=7.8,
    seed=71,
):
    """Builds a clumped 3D fur shawl collar + ~380 layered alpha guard-hair tuft cards (eliminates rubber-sausage fur edges!)."""
    target_pos = cape_carrier['cloth_pos']
    target_nrm = cape_carrier['cloth_nrm']
    tree = cKDTree(target_pos)

    c_raw = np.asarray(rim_3d_pts, dtype=np.float64).copy()
    for _ in range(14):
        c_raw[1:-1] = 0.25 * c_raw[:-2] + 0.50 * c_raw[1:-1] + 0.25 * c_raw[2:]
        c_raw, _ = _eval_smooth_tangent_surface(tree, target_pos, target_nrm, c_raw, k_nn=16)

    c_surf, c_nrm = _eval_smooth_tangent_surface(tree, target_pos, target_nrm, c_raw, k_nn=18)
    tang = np.gradient(c_surf, axis=0)
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8
    side = np.cross(c_nrm, tang)
    side /= np.linalg.norm(side, axis=-1, keepdims=True) + 1e-8
    for _ in range(6):
        side[1:-1] = 0.25 * side[:-2] + 0.50 * side[1:-1] + 0.25 * side[2:]
        side /= np.linalg.norm(side, axis=-1, keepdims=True) + 1e-8

    prof = [
        (-1.00, -0.30, 0.44),
        (-0.86, 0.58, 0.80),
        (-0.54, 0.98, 0.95),
        (-0.16, 1.10, 1.00),
        (0.22, 1.04, 0.98),
        (0.58, 0.88, 0.90),
        (0.84, 0.54, 0.74),
        (0.96, 0.14, 0.56),
        (1.00, -0.18, 0.42),
    ]
    ns, nw = len(c_surf), len(prof)
    q_all = np.zeros((ns, nw, 3), dtype=np.float64)
    for i in range(ns):
        ti = i / max(ns - 1, 1)
        # Organic pelt-lock edge irregularity (breaks ruler-straight tube silhouette!)
        clump_w = 1.0 + 0.085 * np.sin(ti * 37.0 + 0.7) + 0.055 * np.cos(ti * 61.0 - 0.4)
        w_mod = half_width_cm * (0.94 + 0.08 * np.sin(ti * np.pi)) * clump_w
        for j, (sw, _, _) in enumerate(prof):
            q_all[i, j] = c_surf[i] + side[i] * (sw * w_mod)

    p_flat, n_flat = _eval_smooth_tangent_surface(tree, target_pos, target_nrm, q_all.reshape(-1, 3), k_nn=18)
    p_grid = p_flat.reshape(ns, nw, 3)
    n_grid = n_flat.reshape(ns, nw, 3)

    pos_g = np.zeros((ns, nw, 3), dtype=np.float64)
    u_g, v_g, ao_g = np.zeros((ns, nw)), np.zeros((ns, nw)), np.ones((ns, nw))
    for i in range(ns):
        ti = i / max(ns - 1, 1)
        clump_h = 1.0 + 0.14 * np.sin(ti * 43.0) + 0.09 * np.cos(ti * 71.0 + 1.1)
        for j, (sw, hf, aov) in enumerate(prof):
            tuft = clump_h * (1.0 + 0.07 * np.cos(ti * 29.0 + sw * 5.0)) if hf > 0 else 1.0
            pos_g[i, j] = p_grid[i, j] + n_grid[i, j] * (0.04 + thick_cm * hf * tuft)
            u_g[i, j] = ((sw + 1.0) * 0.5) * 1.15
            v_g[i, j] = ti * uv_v
            ao_g[i, j] = np.clip(aov * (0.82 + 0.18 * clump_h), 0.36, 1.0)

    core_mesh = make_grid_surface(pos_g, u_g, v_g, wrap_u=False, ao_grid=ao_g)

    # Dense, low-angle (`~12 deg` pelt-hugging) alpha guard-hair edge fringes ONLY along outer & inner collar rims (ZERO interior ticks!)
    rng = np.random.default_rng(seed)
    c_pos, c_nrm_l, c_uv, c_ao, c_idx = [], [], [], [], []
    v_off = 0
    rows_spec = [
        (1, -0.92, 0.16, 0.62, 1.25),  # Dense overlapping outer silhouette fur fringe!
        (7, 0.92, 0.16, 0.60, 1.25),  # Dense overlapping inner cloth-seam fur fringe!
    ]
    n_sub = (ns - 2) * 2
    for k_sub in range(n_sub):
        f_idx = 1.0 + (k_sub / max(1, n_sub - 1)) * (ns - 3.001)
        i0 = int(f_idx)
        fr = f_idx - i0
        t_dir = tang[i0] * (1.0 - fr) + tang[i0 + 1] * fr
        t_dir /= np.linalg.norm(t_dir) + 1e-8
        s_dir = side[i0] * (1.0 - fr) + side[i0 + 1] * fr
        s_dir /= np.linalg.norm(s_dir) + 1e-8
        for j_col, s_bias, n_bias, len_cm, wid_cm in rows_spec:
            p_interp = pos_g[i0, j_col] * (1.0 - fr) + pos_g[i0 + 1, j_col] * fr
            n_loc = n_grid[i0, j_col] * (1.0 - fr) + n_grid[i0 + 1, j_col] * fr
            n_loc /= np.linalg.norm(n_loc) + 1e-8
            root = p_interp - n_loc * 0.03
            grow = (
                s_dir * (s_bias + rng.uniform(-0.10, 0.10))
                + n_loc * (n_bias + rng.uniform(0.0, 0.10))
                + t_dir * rng.uniform(-0.22, 0.28)
            )
            grow /= np.linalg.norm(grow) + 1e-8
            w_vec = np.cross(grow, n_loc)
            if np.linalg.norm(w_vec) < 1e-4:
                w_vec = t_dir
            w_vec /= np.linalg.norm(w_vec) + 1e-8

            hl = len_cm * rng.uniform(0.82, 1.16)
            hw = wid_cm * 0.5 * rng.uniform(0.88, 1.15)
            mid = root + grow * (hl * 0.52) + n_loc * 0.03
            tip = root + grow * hl - n_loc * 0.03
            cn = np.cross(w_vec, grow)
            cn /= np.linalg.norm(cn) + 1e-8
            if np.dot(cn, n_loc) < 0:
                cn = -cn

            quad6 = np.array(
                [
                    root - w_vec * hw,
                    root + w_vec * hw,
                    mid - w_vec * (hw * 0.90),
                    mid + w_vec * (hw * 0.90),
                    tip - w_vec * (hw * 0.60),
                    tip + w_vec * (hw * 0.60),
                ],
                dtype=np.float32,
            )
            u_off = float(rng.uniform(0.0, 0.65))
            uv6 = np.array(
                [[0.0, 0.02], [1.0, 0.02], [0.04, 0.50], [0.96, 0.50], [0.14, 0.98], [0.86, 0.98]], dtype=np.float32
            )
            uv6[:, 0] = uv6[:, 0] * 0.35 + u_off
            ao6 = np.array([0.62, 0.62, 0.86, 0.86, 0.98, 0.98], dtype=np.float32)
            nrm6 = np.broadcast_to(cn.astype(np.float32), (6, 3)).copy()
            tris4 = np.array([0, 1, 3, 0, 3, 2, 2, 3, 5, 2, 5, 4], dtype=np.uint32) + v_off
            c_pos.append(quad6)
            c_nrm_l.append(nrm6)
            c_uv.append(uv6)
            c_ao.append(ao6)
            c_idx.append(tris4)
            v_off += 6

    fringe_mesh = (
        np.vstack(c_pos),
        np.vstack(c_nrm_l),
        np.vstack(c_uv),
        np.concatenate(c_ao),
        np.concatenate(c_idx),
    )
    return core_mesh, fringe_mesh


def bake_outfit_contact_ao(parts_list):
    out = []
    light_dir = np.array([-0.38, 0.72, 0.58], dtype=np.float64)
    light_dir /= np.linalg.norm(light_dir)

    for idx_p, (mat_id, tint, (pos, nrm, uv, ao, tri_idx)) in enumerate(parts_list):
        occluders = [
            p[2][0]
            for j, p in enumerate(parts_list)
            if j > idx_p and p[0] not in ('gem_ruby', 'gem_emerald', 'gem_sapphire', 'fur_sable', 'fur_ermine')
        ]
        ao_new = ao.copy()
        if occluders:
            occ_pts = np.vstack(occluders)
            tree = cKDTree(occ_pts)
            q1 = pos + nrm * 0.42
            q2 = pos + nrm * 0.25 + light_dir[None, :] * 0.85
            d1, _ = tree.query(q1)
            d2, _ = tree.query(q2)
            occ1 = np.clip((d1 - 0.12) / 0.85, 0.44, 1.0)
            occ2 = np.clip((d2 - 0.18) / 1.25, 0.56, 1.0)
            ao_new = np.clip(ao_new * np.minimum(occ1, occ2), 0.34, 1.0).astype(np.float32)
        out.append((mat_id, tint, (pos, nrm, uv, ao_new, tri_idx)))
    return out
