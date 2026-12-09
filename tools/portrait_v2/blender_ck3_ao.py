# (V2 SOTA 2026) Plump Sub-Clump Cylindrical Normal & Blender BVHTree 6-Sector Proxy-Tube Raytraced Occlusion Baker.
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree

K_PTS = 20


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def compute_normals_and_bvhtree_ao(all_tiers, col_v_cm, col_f, seed=101):
    """Computes plump 4-6 mm sub-clump cylindrical normals and raytraces 3D BVHTree lock-tube + collider occlusion."""
    skull_c = np.array([0.0, 2.6, 0.4], dtype=np.float64)
    rng = np.random.default_rng(seed)
    n_sec = 6
    sec_ang = np.linspace(0.0, 2.0 * np.pi, n_sec, endpoint=False)

    curves_l, nrms_l, gao_l, sid_l, rad_l = [], [], [], [], []
    proxy_centers, proxy_radii, proxy_on, proxy_sn = [], [], [], []
    tier_sub_inv, tier_theta, tier_shell, tier_offset = [], [], [], []

    sub_offset = 0
    for curves_cm, sub_raw, layer_ao, rad_rng, is_wisp in all_tiers:
        n_c = len(curves_cm)
        _, inv = np.unique(sub_raw, return_inverse=True)
        m_sub = int(inv.max()) + 1
        cnt = np.bincount(inv, minlength=m_sub).astype(np.float64) + 1e-8
        c_sub = np.zeros((m_sub, K_PTS, 3), dtype=np.float64)
        for k in range(K_PTS):
            for c in range(3):
                c_sub[:, k, c] = np.bincount(inv, weights=curves_cm[:, k, c], minlength=m_sub) / cnt

        tang = np.zeros_like(curves_cm)
        tang[:, 1:-1] = curves_cm[:, 2:] - curves_cm[:, :-2]
        tang[:, 0] = curves_cm[:, 1] - curves_cm[:, 0]
        tang[:, -1] = curves_cm[:, -1] - curves_cm[:, -2]
        tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8

        v_rad = curves_cm - c_sub[inv]
        v_rad -= (v_rad * tang).sum(axis=-1, keepdims=True) * tang
        rad_d = np.linalg.norm(v_rad, axis=-1) + 1e-6
        sub_r90 = np.maximum(np.bincount(inv, weights=rad_d.mean(axis=1), minlength=m_sub) / cnt * 1.15, 0.14)
        u_cyl = v_rad / rad_d[..., None]

        # Build canonical orthonormal frame `(on_s, sn_s)` on each sub-clump for continuous 6-sector BVH lookup
        tg_s = np.zeros_like(c_sub)
        tg_s[:, 1:-1], tg_s[:, 0], tg_s[:, -1] = (
            c_sub[:, 2:] - c_sub[:, :-2],
            c_sub[:, 1] - c_sub[:, 0],
            c_sub[:, -1] - c_sub[:, -2],
        )
        tg_s /= np.linalg.norm(tg_s, axis=-1, keepdims=True) + 1e-8
        on_s = c_sub - skull_c[None, None, :]
        on_s -= (on_s * tg_s).sum(axis=-1, keepdims=True) * tg_s
        on_s /= np.linalg.norm(on_s, axis=-1, keepdims=True) + 1e-8
        sn_s = np.cross(tg_s, on_s)
        sn_s /= np.linalg.norm(sn_s, axis=-1, keepdims=True) + 1e-8

        th_fib = np.arctan2((u_cyl * on_s[inv]).sum(axis=-1), (u_cyl * sn_s[inv]).sum(axis=-1)) % (2.0 * np.pi)

        out_cran = curves_cm - skull_c[None, None, :]
        out_cran -= (out_cran * tang).sum(axis=-1, keepdims=True) * tang
        out_cran /= np.linalg.norm(out_cran, axis=-1, keepdims=True) + 1e-8

        s = np.linspace(0.0, 1.0, K_PTS)[None, :]
        cyl_w = (0.72 if not is_wisp else 0.18) * _smoothstep(0.05, 0.28, s)
        lnrm = out_cran * (1.0 - cyl_w[..., None]) + u_cyl * cyl_w[..., None]
        lnrm /= np.linalg.norm(lnrm, axis=-1, keepdims=True) + 1e-8

        shell_f = np.clip(rad_d / sub_r90[inv][:, None], 0.0, 1.0)
        g_ao = np.clip(layer_ao * (0.24 + 0.76 * shell_f) * (0.62 + 0.38 * _smoothstep(0.0, 0.18, s)), 0.04, 1.0)

        sub_tone = rng.random(m_sub)[inv]
        s_id = np.clip(0.54 * sub_tone + 0.46 * rng.random(n_c), 0.0, 1.0).astype(np.float32)
        r_sc = rng.uniform(rad_rng[0], rad_rng[1], n_c).astype(np.float32)

        curves_l.append(curves_cm)
        nrms_l.append(lnrm)
        gao_l.append(g_ao)
        sid_l.append(s_id)
        rad_l.append(r_sc)
        tier_sub_inv.append(inv + sub_offset)
        tier_theta.append(th_fib)
        tier_shell.append(shell_f)
        tier_offset.append(sub_offset)

        proxy_centers.append(c_sub)
        proxy_radii.append(sub_r90 * (0.72 if not is_wisp else 0.30))
        proxy_on.append(on_s)
        proxy_sn.append(sn_s)
        sub_offset += m_sub

    c_all_p = np.concatenate(proxy_centers, axis=0)
    r_all_p = np.concatenate(proxy_radii, axis=0)
    on_all_p = np.concatenate(proxy_on, axis=0)
    sn_all_p = np.concatenate(proxy_sn, axis=0)
    m_tot = len(c_all_p)

    # Build BVHTree in meters from collider + 6-sided sub-clump proxy tubes
    verts_m = [col_v_cm.astype(np.float64) * 0.01]
    polys = [tuple(int(x) for x in f) for f in col_f]
    v_off = len(col_v_cm)

    taper = 1.0 - 0.55 * (np.linspace(0.0, 1.0, K_PTS) ** 2)
    cos_a = np.cos(sec_ang)[None, :, None]
    sin_a = np.sin(sec_ang)[None, :, None]
    ring_dir = sn_all_p[:, :, None, :] * cos_a[None, ...] + on_all_p[:, :, None, :] * sin_a[None, ...]

    for m_i in range(m_tot):
        pr = max(float(r_all_p[m_i]) * 0.01, 0.0012)
        ring = c_all_p[m_i, :, None, :] * 0.01 + ring_dir[m_i] * (pr * taper[:, None, None])
        verts_m.append(ring.reshape(-1, 3))
        for k in range(K_PTS - 1):
            b0, b1 = v_off + k * n_sec, v_off + (k + 1) * n_sec
            for q in range(n_sec):
                qn = (q + 1) % n_sec
                polys.append((b0 + q, b0 + qn, b1 + qn, b1 + q))
        v_off += K_PTS * n_sec

    bvh = BVHTree.FromPolygons([mathutils.Vector(p) for p in np.vstack(verts_m)], polys, all_triangles=False)

    # 28-direction full sphere so each probe casts ~12 rays across its exposed outward tangent hemisphere!
    sphere_dirs = []
    ga = np.pi * (3.0 - np.sqrt(5.0))
    for r_i in range(28):
        yy = 1.0 - 2.0 * ((r_i + 0.5) / 28.0)
        rr = np.sqrt(max(0.0, 1.0 - yy * yy))
        th = ga * r_i
        sphere_dirs.append(mathutils.Vector((np.cos(th) * rr, yy, np.sin(th) * rr)).normalized())
    k_base = mathutils.Vector((-0.98, 0.88, 1.06)).normalized()
    k_dirs = [k_base] + [
        (k_base + mathutils.Vector((dx, dy, 0.0))).normalized()
        for dx, dy in ((0.16, 0.0), (-0.16, 0.0), (0.0, 0.16), (0.0, -0.16))
    ]

    # Raytrace `(M_tot, K_PTS, 6)` sub-clump surface ring probes cleanly along outward hemisphere
    probe_r = np.maximum(r_all_p * 0.01 * 1.24, 0.0022)[:, None, None, None] * taper[None, :, None, None]
    probe_pos = c_all_p[:, :, None, :] * 0.01 + ring_dir * probe_r
    sec_sky = np.zeros((m_tot, K_PTS, n_sec), dtype=np.float32)
    sec_key = np.zeros((m_tot, K_PTS, n_sec), dtype=np.float32)

    for m_i in range(m_tot):
        for k in range(K_PTS):
            for q in range(n_sec):
                d_out = mathutils.Vector(ring_dir[m_i, k, q].tolist())
                orig = mathutils.Vector(probe_pos[m_i, k, q].tolist()) + d_out * 0.0014
                hs, ns_cast = 0, 0
                for d in sphere_dirs:
                    if d.dot(d_out) > 0.15 and d.y > -0.45:
                        ns_cast += 1
                        if bvh.ray_cast(orig, d, 0.085)[0] is not None:
                            hs += 1
                hk = 0
                for d in k_dirs:
                    if bvh.ray_cast(orig, d, 0.105)[0] is not None:
                        hk += 1
                sec_sky[m_i, k, q] = 1.0 - (hs / ns_cast if ns_cast > 0 else 0.0)
                sec_key[m_i, k, q] = 1.0 - hk / len(k_dirs)

    # Bilinearly interpolate 6-sector BVH occlusion back onto every individual fiber `(i, k)`
    bvh_sky_l, bvh_key_l = [], []
    k_idx = np.arange(K_PTS, dtype=np.int32)[None, :]
    for t_i in range(len(curves_l)):
        s_inv = tier_sub_inv[t_i][:, None]
        ang_bin = tier_theta[t_i] / (2.0 * np.pi) * n_sec
        q0 = (np.floor(ang_bin).astype(np.int32)) % n_sec
        q1 = (q0 + 1) % n_sec
        qf = ang_bin - np.floor(ang_bin)
        sh = 0.56 + 0.44 * tier_shell[t_i]
        v_s = (sec_sky[s_inv, k_idx, q0] * (1.0 - qf) + sec_sky[s_inv, k_idx, q1] * qf) * sh
        v_k = (sec_key[s_inv, k_idx, q0] * (1.0 - qf) + sec_key[s_inv, k_idx, q1] * qf) * sh
        bvh_sky_l.append(np.clip(v_s, 0.04, 1.0))
        bvh_key_l.append(np.clip(v_k, 0.04, 1.0))

    curves = np.concatenate(curves_l, axis=0)
    nrms = np.concatenate(nrms_l, axis=0)
    gao = np.concatenate(gao_l, axis=0)
    b_sky = np.concatenate(bvh_sky_l, axis=0)
    b_key = np.concatenate(bvh_key_l, axis=0)
    sid = np.concatenate(sid_l, axis=0)
    rad = np.concatenate(rad_l, axis=0)

    return curves, nrms, np.clip(gao, 0.04, 1.0), b_key, b_sky, sid, rad
