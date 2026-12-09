# (V2 Gate 4) Tailored Multi-Panel Medieval Garment Geometry on ICT-FaceKit:
#  - Elevated posterior/lateral trapezius slope (eliminates skinny columnar necks!)
#  - Set-in armscye shoulder seams & sleeve creases, open V-slit/keyhole necklines, and irregular gravity cloth folds!
import numpy as np


def compute_normals(pos, idx):
    nrm = np.zeros_like(pos, dtype=np.float64)
    t = idx.reshape(-1, 3)
    fn = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
    for c in range(3):
        np.add.at(nrm, t[:, c], fn)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True) + 1e-8
    return nrm.astype(np.float32)


def make_grid_surface(pos_grid, u_grid, v_grid, wrap_u=True, ao_grid=None):
    nv, nu = pos_grid.shape[:2]
    pos = pos_grid.reshape(-1, 3).astype(np.float32)
    uv = np.column_stack([u_grid.ravel(), v_grid.ravel()]).astype(np.float32)
    ao = np.ones(nv * nu, dtype=np.float32) if ao_grid is None else ao_grid.ravel().astype(np.float32)
    tris = []
    u_lim = nu if wrap_u else nu - 1
    for iv in range(nv - 1):
        for iu in range(u_lim):
            iu2 = (iu + 1) % nu
            a, b = iv * nu + iu, iv * nu + iu2
            c, d = (iv + 1) * nu + iu2, (iv + 1) * nu + iu
            tris.extend([(a, b, c), (a, c, d)])
    idx = np.array(tris, dtype=np.uint32).ravel()
    return pos, compute_normals(pos, idx), uv, ao, idx


def make_tube_along_curve(
    pts, radii, n_ring=14, uv_u_scale=1.0, uv_v_scale=1.0, twist=0.0, ao_fn=None, closed=False, flat_sheet=False
):
    pts = np.asarray(pts, dtype=np.float64)
    n_p = len(pts)
    if np.ndim(radii) == 0:
        rx = ry = np.full(n_p, float(radii))
    elif isinstance(radii, tuple) and len(radii) == 2:
        rx = np.full(n_p, float(radii[0])) if np.ndim(radii[0]) == 0 else np.asarray(radii[0], dtype=np.float64)
        ry = np.full(n_p, float(radii[1])) if np.ndim(radii[1]) == 0 else np.asarray(radii[1], dtype=np.float64)
    else:
        rx = ry = np.asarray(radii, dtype=np.float64)

    tang = np.zeros_like(pts)
    if closed:
        tang = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
    else:
        tang[1:-1] = pts[2:] - pts[:-2]
        tang[0] = pts[1] - pts[0]
        tang[-1] = pts[-1] - pts[-2]
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8

    up = np.array([0.0, 1.0, 0.0]) if abs(float(tang[0, 1])) < 0.9 else np.array([0.0, 0.0, 1.0])
    nb = np.cross(tang[0], up)
    nb /= np.linalg.norm(nb) + 1e-8
    nn = np.cross(nb, tang[0])

    s_len = np.zeros(n_p)
    s_len[1:] = np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=-1))
    s_tot = max(float(s_len[-1]), 1e-4)

    pos_g = np.zeros((n_p, n_ring, 3), dtype=np.float64)
    u_g = np.zeros((n_p, n_ring), dtype=np.float64)
    v_g = np.zeros((n_p, n_ring), dtype=np.float64)
    ao_g = np.ones((n_p, n_ring), dtype=np.float64)

    ang = np.linspace(0.0, 2.0 * np.pi, n_ring, endpoint=False)
    for i in range(n_p):
        if i > 0:
            t_cur = tang[i]
            nb = nb - np.dot(nb, t_cur) * t_cur
            nb /= np.linalg.norm(nb) + 1e-8
            nn = np.cross(nb, t_cur)
        frac = s_len[i] / s_tot
        tw = twist * frac
        ca, sa = np.cos(ang + tw), np.sin(ang + tw)
        if flat_sheet:
            # Crisp 3D multi-pleated folded desert-linen band profile (sharp V-troughs + rounded cloth ridges -> kills smooth clay look!)
            pleat_w = np.sin(ang * 4.0 + frac * 5.0) + 0.55 * np.cos(ang * 7.0 - frac * 9.0)
            pleat_ridge = 1.0 + 0.34 * (1.0 - (np.abs(pleat_w) / 1.55) ** 0.65) - 0.24
            pinch = (1.0 - 0.52 * (sa**4)) * pleat_ridge
            ca_m = np.sign(ca) * (np.abs(ca) ** 0.72) * pinch
            ring = pts[i][None, :] + (ca_m * rx[i])[:, None] * nb[None, :] + (sa * ry[i])[:, None] * nn[None, :]
        else:
            ring = pts[i][None, :] + (ca * rx[i])[:, None] * nb[None, :] + (sa * ry[i])[:, None] * nn[None, :]
        pos_g[i] = ring
        u_g[i] = (ang / (2.0 * np.pi)) * uv_u_scale
        v_g[i] = frac * uv_v_scale
        if ao_fn is not None:
            ao_g[i] = ao_fn(ring, i / max(n_p - 1, 1), ang)

    if closed:
        pos_g = np.vstack([pos_g, pos_g[:1]])
        u_g = np.vstack([u_g, u_g[:1]])
        v_g = np.vstack([v_g, np.full((1, n_ring), uv_v_scale)])
        ao_g = np.vstack([ao_g, ao_g[:1]])
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=True, ao_grid=ao_g)


def build_anatomical_torso_surface(sex='male'):
    """Sculpted medieval bust with high trapezius slope, distinct deltoid caps & armscye sleeve indentation!"""
    is_f = sex == 'female'
    # Compact heroic shoulder elevation + distinct chest/shoulder/sleeve curvature (kills smooth cone look!)
    y_knots = np.array([-36.0, -26.0, -19.4, -15.8, -12.8, -11.0, -9.4])
    rx_knots = np.array(
        [20.4, 21.8, 21.4, 18.2, 13.4, 10.4, 7.3] if is_f else [24.4, 26.0, 25.8, 21.6, 14.2, 11.0, 8.0]
    )
    zf_knots = np.array([10.8, 10.6, 8.9, 7.2, 5.3, 5.0, 5.2] if is_f else [12.0, 11.8, 10.2, 8.0, 5.6, 5.2, 5.4])
    zb_knots = np.array([11.0, 11.0, 10.6, 10.0, 9.5, 8.5, 7.6] if is_f else [12.0, 12.0, 11.4, 10.6, 9.8, 8.8, 7.8])

    def sample_ring(theta, y_cm, offset_cm=0.0, fold_amp=0.0, fold_freq=7.0, fold_phase=0.0):
        yc = float(np.clip(y_cm, -36.0, -9.4))
        rx = float(np.interp(yc, y_knots, rx_knots))
        rz_f = float(np.interp(yc, y_knots, zf_knots))
        rz_b = float(np.interp(yc, y_knots, zb_knots))
        zc = -0.5 - 0.8 * np.clip((-14.5 - yc) / 10.0, 0.0, 1.0)

        st = np.sin(theta)
        ct = np.cos(theta)
        ast = np.abs(st)
        x = rx * np.sign(st) * (ast**0.84)
        rz = np.where(ct >= 0, rz_f, rz_b)
        z = zc + rz * ct * (0.94 + 0.06 * (ct * ct))

        # Sculpted armscye / armpit-to-shoulder indentation separating torso bodice from set-in upper-arm sleeves!
        arm_band = np.exp(-(((ast - 0.76) / 0.11) ** 2)) * np.clip((-16.2 - yc) / 9.5, 0.0, 1.0)
        z -= (0.85 if is_f else 1.05) * arm_band * np.sign(ct + 0.15)
        x -= np.sign(st) * (0.45 * arm_band)

        # Clavicle & sternal notch anatomy
        clav_y = -17.2 if is_f else -17.8
        clav_m = np.exp(-(((yc - clav_y) / 1.4) ** 2)) * np.clip(ct, 0.0, 1.0) ** 1.4 * np.sin(ast * np.pi)
        stern = np.exp(-(((yc - (clav_y + 0.3)) / 1.2) ** 2)) * np.exp(-((x / 2.2) ** 2)) * np.clip(ct, 0.0, 1.0)
        z += 0.28 * clav_m - 0.36 * stern

        if fold_amp > 0.0:
            f_int1 = max(2, int(round(fold_freq)))
            f_int2 = f_int1 + 3
            f_int3 = f_int1 + 7
            drop_t = np.clip((-13.8 - yc) / 13.5, 0.0, 1.0)
            # Irregular multi-harmonic asymmetric gravity drape + sharp armpit tension gathers (ZERO uniform sin wave!)
            f1 = np.sin(theta * f_int1 + fold_phase + 0.16 * yc) * 0.48
            f2 = np.cos(theta * f_int2 - fold_phase * 1.3 - 0.11 * yc) * 0.32
            f3 = np.sin(theta * f_int3 + fold_phase * 0.6 + 0.22 * yc) * 0.20
            arm_gather = 0.42 * arm_band * np.sin(yc * 1.35 + theta * 4.0)
            rad_d = offset_cm + fold_amp * drop_t * (f1 + f2 + f3) + fold_amp * arm_gather
        else:
            rad_d = np.full_like(theta, offset_cm)

        nx = st / max(rx, 1.0)
        nz = ct / max(rz_f, 1.0)
        nl = np.hypot(nx, nz) + 1e-8
        x = x + (nx / nl) * rad_d
        z = z + (nz / nl) * rad_d
        # Subtle trapezius lift behind neck/shoulders so neck sits deep inside garment collar like CK3!
        trap_lift = (0.75 if is_f else 0.95) * np.clip(-ct, 0.0, 1.0) * np.exp(-(((yc - (-13.5)) / 4.5) ** 2))
        y = np.full_like(theta, yc) + trap_lift
        return np.column_stack([x, y, z])

    return sample_ring


def build_garment_shell(
    sample_ring,
    neckline_fn,
    y_bot=-35.5,
    offset_cm=0.65,
    fold_amp=0.56,
    fold_freq=7.0,
    fold_phase=0.4,
    nu=84,
    nv=32,
    uv_scale=(3.8, 1.6),
    ao_top=0.76,
):
    """Builds a tailored medieval garment shell with armhole seam valleys, asymmetric folds & rich fold AO."""
    thetas = np.linspace(-np.pi, np.pi, nu, endpoint=False)
    pos_g = np.zeros((nv, nu, 3), dtype=np.float64)
    u_g = np.zeros((nv, nu), dtype=np.float64)
    v_g = np.zeros((nv, nu), dtype=np.float64)
    ao_g = np.ones((nv, nu), dtype=np.float64)

    y_tops = neckline_fn(thetas)
    f_int1 = max(2, int(round(fold_freq)))
    f_int2 = f_int1 + 3
    for iv in range(nv):
        tv = iv / (nv - 1)
        tv_e = tv**1.10
        ys = y_tops * (1.0 - tv_e) + y_bot * tv_e
        for iu in range(nu):
            th = thetas[iu]
            p = sample_ring(
                np.array([th]),
                float(ys[iu]),
                offset_cm=offset_cm,
                fold_amp=fold_amp * min(1.0, tv * 2.8),
                fold_freq=fold_freq,
                fold_phase=fold_phase,
            )[0]
            pos_g[iv, iu] = p
            u_g[iv, iu] = (iu / nu) * uv_scale[0]
            v_g[iv, iu] = tv * uv_scale[1]
            drop_t = min(1.0, tv * 2.6)
            fold_val = (
                np.sin(th * f_int1 + fold_phase + 0.16 * ys[iu]) * 0.50
                + np.cos(th * f_int2 - fold_phase * 1.3 - 0.11 * ys[iu]) * 0.34
            )
            arm_seam_ao = 1.0 - 0.28 * np.exp(-(((abs(np.sin(th)) - 0.76) / 0.055) ** 2)) * drop_t
            valley_ao = 1.0 - 0.42 * drop_t * max(0.0, -fold_val)
            collar_ao = ao_top + (1.0 - ao_top) * min(1.0, tv * 4.2)
            side_ao = 0.74 + 0.26 * max(0.0, np.cos(th))
            ao_g[iv, iu] = np.clip(valley_ao * arm_seam_ao * collar_ao * side_ao, 0.32, 1.0)
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=True, ao_grid=ao_g)


def build_collar_trim(
    sample_ring, neckline_fn, width_cm=2.0, offset_cm=0.92, thickness_cm=0.26, nu=84, uv_repeat=8.0, split_front_rad=0.0
):
    """Builds a stitched collar border with optional open front V-slit / split standing collar gap!"""
    if split_front_rad > 0.0:
        thetas = np.linspace(split_front_rad, 2.0 * np.pi - split_front_rad, nu)
        wrap = False
    else:
        thetas = np.linspace(-np.pi, np.pi, nu, endpoint=False)
        wrap = True
    y_tops = neckline_fn(thetas)
    # 9-point sculpted medieval tailor profile: raised 3D outer/inner corded piping welts + recessed stitch grooves + deep seam AO!
    prof = [
        (0.00, -0.08, 0.42),
        (0.07, offset_cm + thickness_cm * 1.32, 0.98),
        (0.17, offset_cm + thickness_cm * 0.76, 0.54),
        (0.34, offset_cm + thickness_cm * 1.04, 0.96),
        (0.50, offset_cm + thickness_cm * 1.12, 1.00),
        (0.66, offset_cm + thickness_cm * 1.04, 0.96),
        (0.83, offset_cm + thickness_cm * 0.74, 0.52),
        (0.92, offset_cm + thickness_cm * 1.28, 0.96),
        (1.00, offset_cm - 0.24, 0.38),
    ]
    nv = len(prof)
    pos_g = np.zeros((nv, nu, 3), dtype=np.float64)
    u_g = np.zeros((nv, nu), dtype=np.float64)
    v_g = np.zeros((nv, nu), dtype=np.float64)
    ao_g = np.ones((nv, nu), dtype=np.float64)
    for iv, (tf, off, ao_v) in enumerate(prof):
        for iu in range(nu):
            th_w = ((thetas[iu] + np.pi) % (2.0 * np.pi)) - np.pi
            p = sample_ring(np.array([th_w]), float(y_tops[iu] - tf * width_cm), offset_cm=off)[0]
            pos_g[iv, iu] = p
            u_g[iv, iu] = (iu / max(nu - 1, 1)) * uv_repeat
            v_g[iv, iu] = tf * 0.45
            ao_g[iv, iu] = ao_v * (0.82 + 0.18 * max(0.0, np.cos(th_w)))
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=wrap, ao_grid=ao_g)


def build_surface_strap(
    sample_ring,
    theta_pts,
    y_pts,
    half_w_rad=0.075,
    base_off=1.35,
    thick_cm=0.45,
    uv_u=0.6,
    uv_v=3.5,
    fold_amp=0.0,
    surf_fold=(0.0, 7.0, 0.4),
    profile_mode='flat',
):
    """Builds a 3D raised strap, irregular linen fold, seam welt, or fluffy fur tuft riding cleanly above cloth folds."""
    n_s = len(theta_pts)
    if profile_mode == 'linen_drape':
        # Asymmetric non-periodic sharp cloth folds (kills machine-lathed sin() turtleneck look!)
        xs = np.linspace(-1.0, 1.0, 15)
        u_prof = []
        for x in xs:
            asym = 0.24 * np.sin(x * 4.3 + 0.6) + 0.18 * np.cos(x * 8.7 - 0.9) + 0.10 * np.sin(x * 13.1)
            h = -0.06 if abs(x) > 0.95 else (0.72 + asym * (1.0 - 0.6 * x * x))
            a = 0.54 if abs(x) > 0.95 else float(np.clip(0.74 + 0.42 * asym, 0.40, 1.0))
            u_prof.append((float(x), float(h), a))
    elif profile_mode == 'fur_tuft':
        xs = np.linspace(-1.0, 1.0, 13)
        u_prof = [
            (
                float(x),
                float(-0.08 if abs(x) > 0.94 else (0.80 + 0.28 * np.cos(x * 9.0) * np.sqrt(max(0.0, 1.0 - x * x)))),
                float(0.55 if abs(x) > 0.94 else np.clip(0.74 + 0.24 * np.cos(x * 9.0), 0.48, 1.0)),
            )
            for x in xs
        ]
    else:
        # 9-point corded/stitched border welt profile (eliminates smooth Play-Doh extruded strip look on trims & straps!)
        u_prof = [
            (-1.00, -0.08, 0.42),
            (-0.86, 1.14, 0.96),
            (-0.68, 0.72, 0.54),
            (-0.36, 0.96, 0.96),
            (0.00, 1.06, 1.00),
            (0.36, 0.96, 0.96),
            (0.68, 0.72, 0.54),
            (0.86, 1.14, 0.96),
            (1.00, -0.08, 0.42),
        ]
    nw = len(u_prof)
    pos_g = np.zeros((n_s, nw, 3), dtype=np.float64)
    u_g = np.zeros((n_s, nw), dtype=np.float64)
    v_g = np.zeros((n_s, nw), dtype=np.float64)
    ao_g = np.ones((n_s, nw), dtype=np.float64)

    th_arr = np.asarray(theta_pts, dtype=np.float64)
    y_arr = np.asarray(y_pts, dtype=np.float64)
    dth = np.gradient(th_arr)
    dy = np.gradient(y_arr)
    l_p = np.hypot(dth * 16.0, dy) + 1e-6
    n_th = -dy / l_p / 16.0
    n_y = (dth * 16.0) / l_p

    sf_amp, sf_freq, sf_ph = surf_fold
    hw_cm = half_w_rad * 16.0
    for i in range(n_s):
        ti = i / max(n_s - 1, 1)
        # Irregular organic width/height modulation for fur tufts & draped scarves!
        w_jit = (
            1.0 + 0.14 * np.sin(ti * 19.0) + 0.08 * np.cos(ti * 31.0)
            if profile_mode in ('fur_tuft', 'linen_drape')
            else 1.0
        )
        for j, (s_w, h_f, ao_v) in enumerate(u_prof):
            th_ij = th_arr[i] + n_th[i] * (s_w * hw_cm * w_jit)
            y_ij = y_arr[i] + n_y[i] * (s_w * hw_cm * w_jit)
            irreg_f = (0.62 * np.sin(ti * 13.0 + s_w * 2.5) + 0.38 * np.cos(ti * 23.0 - s_w * 3.0)) if fold_amp else 0.0
            off = base_off + thick_cm * h_f + fold_amp * irreg_f
            pos_g[i, j] = sample_ring(
                np.array([th_ij]), float(y_ij), offset_cm=off, fold_amp=sf_amp, fold_freq=sf_freq, fold_phase=sf_ph
            )[0]
            u_g[i, j] = (j / (nw - 1)) * uv_u
            v_g[i, j] = ti * uv_v
            ao_g[i, j] = np.clip(ao_v * (0.82 + 0.18 * max(0.0, np.cos(th_ij))) * (1.0 + 0.18 * irreg_f), 0.34, 1.0)
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=False, ao_grid=ao_g)


def build_armhole_seams(sample_ring, y_top=-15.2, y_bot=-35.2, base_off=0.76, surf_fold=(0.56, 7.0, 0.4), welt_w=0.026):
    """Builds left & right set-in medieval shoulder/armscye stitched seam welts curving over the deltoid junction!"""
    seams = []
    for sx in (-1.0, 1.0):
        t = np.linspace(0.0, 1.0, 18)
        th_s = sx * (0.98 - 0.16 * np.sin(t * np.pi * 0.85))
        y_s = y_top * (1.0 - t) + y_bot * t
        seams.append(
            build_surface_strap(
                sample_ring,
                th_s,
                y_s,
                half_w_rad=welt_w,
                base_off=base_off,
                thick_cm=0.18,
                uv_u=0.35,
                uv_v=3.4,
                surf_fold=surf_fold,
            )
        )
    return seams
