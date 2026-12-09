# (V2 Gate 6) Core 3D Strand-Based Hair & Follicle Grooming + Volumetric Beer-Lambert Self-Shadow Engine on ICT-FaceKit.
# Replaces 100% of flat 2.5 cm hair cards, 2D AI hair atlases, and painted skull-cap helmets with true 3D fiber curves!
import numpy as np
from scipy.spatial import cKDTree

# Golden-ratio 2D R2 low-discrepancy sequence constants (near-Poisson-disk triangle sampling with zero clumping!)
_R2_A1 = 0.7548776662466927
_R2_A2 = 0.5698402909980532


def smoothstep(e0, e1, x):
    e0_a = np.asarray(e0, dtype=np.float64)
    diff = np.asarray(e1, dtype=np.float64) - e0_a
    denom = np.where(np.abs(diff) > 1e-8, diff, np.where(diff < 0.0, -1e-8, 1e-8))
    t = np.clip((np.asarray(x, dtype=np.float64) - e0_a) / denom, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class SkullField:
    """Fast vectorized spherical skull surface & 3D KD-tree skin/ear/shoulder collision field in ICT cm coordinates."""

    def __init__(self, ict_pos, submeshes, extra_collider_pts=None, extra_collider_nrm=None):
        self.ict_pos = ict_pos.astype(np.float64)
        face_t = submeshes["face"].reshape(-1, 3)
        back_t = submeshes["back"].reshape(-1, 3)
        self.face_tris = face_t
        self.all_tris = np.vstack([face_t, back_t])

        # Compute seam-welded vertex normals across the entire ICT head
        nrm = np.zeros_like(self.ict_pos)
        p0 = self.ict_pos[self.all_tris[:, 0]]
        p1 = self.ict_pos[self.all_tris[:, 1]]
        p2 = self.ict_pos[self.all_tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        for c in range(3):
            np.add.at(nrm, self.all_tris[:, c], fn)
        skin_vi = np.unique(self.all_tris)
        buckets = {}
        for vi in skin_vi:
            p = self.ict_pos[vi]
            k = (int(round(float(p[0]) * 200)), int(round(float(p[1]) * 200)), int(round(float(p[2]) * 200)))
            buckets.setdefault(k, []).append(int(vi))
        for grp in buckets.values():
            if len(grp) > 1:
                nrm[grp] = nrm[grp].sum(axis=0)
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True) + 1e-8
        self.ict_nrm = nrm

        # Apply same rear/lateral ICT bust-pedestal tuck used in stage_v2.ts so neck/shoulder hair drapes onto real shoulders
        tucked_pts = self.ict_pos[skin_vi].copy()
        xb = tucked_pts[:, 0]
        yb = tucked_pts[:, 1]
        lat = smoothstep(5.2, 7.8, np.abs(xb)) * smoothstep(-9.6, -12.6, yb)
        bot = smoothstep(-15.8, -18.2, yb)
        tucked_pts[:, 0] *= 1.0 - 0.36 * lat
        tucked_pts[:, 1] -= lat * 4.8 + bot * 1.4
        tucked_pts[:, 2] = tucked_pts[:, 2] * (1.0 - 0.18 * lat) - bot * 1.2

        self.skin_vi = skin_vi
        self.skin_pts = tucked_pts
        self.skin_nrm = nrm[skin_vi]
        self.head_tree = cKDTree(self.skin_pts)

        if extra_collider_pts is not None and len(extra_collider_pts) > 0:
            col_pts = np.vstack([self.skin_pts, np.asarray(extra_collider_pts, dtype=np.float64)])
            col_nrm = np.vstack([self.skin_nrm, np.asarray(extra_collider_nrm, dtype=np.float64)])
        else:
            col_pts = self.skin_pts
            col_nrm = self.skin_nrm
        self.col_pts = col_pts
        self.col_nrm = col_nrm
        self.col_tree = cKDTree(col_pts)

        # Build smooth spherical radius LUT around skull center (0.0, 2.6, 0.4)
        self.center = np.array([0.0, 2.6, 0.4], dtype=np.float64)
        rel = self.skin_pts - self.center
        s_r = np.linalg.norm(rel, axis=-1) + 1e-6
        s_dir = rel / s_r[:, None]
        self.naz, self.nel = 96, 48
        az_g = np.linspace(-np.pi, np.pi, self.naz, endpoint=False)
        self.el0, self.el1 = -0.38 * np.pi, 0.50 * np.pi
        el_g = np.linspace(self.el0, self.el1, self.nel)
        ee, aa = np.meshgrid(el_g, az_g, indexing="ij")
        dirs = np.dstack([np.cos(ee) * np.sin(aa), np.sin(ee), np.cos(ee) * np.cos(aa)]).reshape(-1, 3)
        dots = dirs @ s_dir.T
        top_idx = np.argpartition(dots, -12, axis=1)[:, -12:]
        rows = np.arange(dots.shape[0])[:, None]
        w = np.clip(dots[rows, top_idx] - 0.88, 0.0, 1.0) ** 2 + 1e-5
        mean_r = (s_r[top_idx] * w).sum(axis=1) / w.sum(axis=1)
        max_r = (s_r[top_idx] * (dots[rows, top_idx] > 0.94)).max(axis=1)
        # Upper-envelope blend + chord-sagitta safety margin on cranium so scalp facets NEVER poke through lock chords!
        cran_w = smoothstep(0.25, 0.55, ee.ravel())
        self.r_lut = (np.where(max_r > 1.0, mean_r * (1.0 - 0.55 * cran_w) + max_r * (0.55 * cran_w), mean_r) + 0.08 * cran_w).reshape(
            self.nel, self.naz
        )

    def skull_pts(self, az, el, lift_cm=0.0):
        """Vectorized evaluation of 3D points on/above the smooth skull surface for arbitrary numpy arrays `az, el`."""
        az_a = np.asarray(az, dtype=np.float64)
        el_a = np.asarray(el, dtype=np.float64)
        lift_a = np.asarray(lift_cm, dtype=np.float64)
        u = ((az_a + np.pi) / (2.0 * np.pi) * self.naz) % self.naz
        v = np.clip((el_a - self.el0) / (self.el1 - self.el0) * (self.nel - 1), 0.0, self.nel - 1.001)
        iu0 = u.astype(np.int32)
        iv0 = v.astype(np.int32)
        iu1 = (iu0 + 1) % self.naz
        iv1 = np.minimum(self.nel - 1, iv0 + 1)
        fu = u - iu0
        fv = v - iv0
        r0 = self.r_lut[iv0, iu0] * (1.0 - fu) + self.r_lut[iv0, iu1] * fu
        r1 = self.r_lut[iv1, iu0] * (1.0 - fu) + self.r_lut[iv1, iu1] * fu
        r_surf = r0 * (1.0 - fv) + r1 * fv + lift_a
        ce = np.cos(el_a)
        dvec = np.stack([ce * np.sin(az_a), np.sin(el_a), ce * np.cos(az_a)], axis=-1)
        return self.center + dvec * r_surf[..., None]

    def collide_strands(self, curves, min_clear_cm=0.14, ear_tuck=False, crown_clamp=False):
        """Vectorized 3D collision pushing ALL strand vertices (k = 0..K-1) cleanly outside head, face, ears & shoulders."""
        n_s, k_pts, _ = curves.shape
        out = curves.copy()
        # Keep follicle roots (k = 0) slightly outside skin triangles (+0.035 cm), ramping immediately at k=1 for chord sagitta!
        s_vals = np.linspace(0.0, 1.0, k_pts)
        clear_k = np.maximum(0.022, min_clear_cm * (smoothstep(0.0, 0.16, s_vals) ** 1.35))

        if crown_clamp:
            # Compress crown hair inside Matilda's `-13.5 deg` tilted crown band while keeping sub-rim silver hair full!
            p_sub = out[:, 1:, :]
            dy_c, dz_c = p_sub[..., 1] - 8.02, p_sub[..., 2] - 0.65
            h_cr = dy_c * 0.97237 + dz_c * (-0.23345)
            lz_cr = -dy_c * (-0.23345) + dz_c * 0.97237
            in_band = smoothstep(-1.45, 0.25, h_cr) * smoothstep(5.2, 3.8, h_cr)
            ell = np.hypot(p_sub[..., 0] / 7.80, lz_cr / 8.68) + 1e-8
            over = (ell > 1.0) & (in_band > 0.01)
            if over.any():
                tx, tlz = p_sub[..., 0] / ell, lz_cr / ell
                ty = 8.02 + h_cr * 0.97237 - tlz * (-0.23345)
                tz = 0.65 + h_cr * (-0.23345) + tlz * 0.97237
                p_sub[..., 0] = np.where(over, p_sub[..., 0] * (1.0 - in_band) + tx * in_band, p_sub[..., 0])
                p_sub[..., 1] = np.where(over, p_sub[..., 1] * (1.0 - in_band) + ty * in_band, p_sub[..., 1])
                p_sub[..., 2] = np.where(over, p_sub[..., 2] * (1.0 - in_band) + tz * in_band, p_sub[..., 2])

        if ear_tuck:
            # Tuck strands cleanly behind ENTIRE ICT ear pinna/tragus/helix (`|x| in [5.88..9.60], y in [-2.85..+4.58]`)
            p_sub = out[:, 1:, :]
            ear_m = (
                (np.abs(p_sub[..., 0]) > 5.88)
                & (np.abs(p_sub[..., 0]) < 9.60)
                & (p_sub[..., 1] > -2.85)
                & (p_sub[..., 1] < 4.58)
                & (p_sub[..., 2] > -1.95)
                & (p_sub[..., 2] < 2.05)
            )
            if ear_m.any():
                tuck_w = smoothstep(5.10, 4.38, p_sub[..., 1]) * smoothstep(2.35, 1.72, p_sub[..., 2])
                z_pushed = np.minimum(p_sub[..., 2], -1.98)
                p_sub[..., 2] = np.where(ear_m, p_sub[..., 2] * (1.0 - tuck_w) + z_pushed * tuck_w, p_sub[..., 2])

        flat = out.reshape(-1, 3)
        req_clear = np.broadcast_to(clear_k[None, :], (n_s, k_pts)).ravel()
        _, nn = self.col_tree.query(flat, workers=-1)
        cp = self.col_pts[nn]
        cn = self.col_nrm[nn]
        sd = ((flat - cp) * cn).sum(axis=-1)
        pen = req_clear - sd
        mask = pen > 0.0
        if mask.any():
            flat[mask] += cn[mask] * pen[mask, None]
        out = flat.reshape(n_s, k_pts, 3)

        # Fair ONLY near collided interior points so free-hanging 3D S-wave locks keep 100% of their crisp wave amplitude!
        if k_pts >= 4 and mask.any():
            hit_k = mask.reshape(n_s, k_pts)[:, 1:-1]
            mid = 0.20 * out[:, :-2, :] + 0.60 * out[:, 1:-1, :] + 0.20 * out[:, 2:, :]
            out[:, 1:-1, :] = np.where(hit_k[..., None], mid, out[:, 1:-1, :])
            flat2 = out.reshape(-1, 3)
            _, nn2 = self.col_tree.query(flat2, workers=-1)
            cp2 = self.col_pts[nn2]
            cn2 = self.col_nrm[nn2]
            sd2 = ((flat2 - cp2) * cn2).sum(axis=-1)
            pen2 = req_clear * 0.96 - sd2
            m2 = pen2 > 0.0
            if m2.any():
                flat2[m2] += cn2[m2] * pen2[m2, None]
            out = flat2.reshape(n_s, k_pts, 3)

        if ear_tuck:
            # Final post-collision ear exclusion: tuck behind ear pinna & outside mastoid bone cleanly!
            p_sub2 = out[:, 1:, :]
            ear_m2 = (
                (np.abs(p_sub2[..., 0]) > 6.10)
                & (np.abs(p_sub2[..., 0]) < 9.50)
                & (p_sub2[..., 1] > -2.65)
                & (p_sub2[..., 1] < 4.45)
                & (p_sub2[..., 2] > -1.92)
                & (p_sub2[..., 2] < 1.85)
            )
            if ear_m2.any():
                p_sub2[..., 2] = np.where(ear_m2, -2.02, p_sub2[..., 2])
                p_sub2[..., 0] = np.where(ear_m2, np.sign(p_sub2[..., 0]) * np.maximum(np.abs(p_sub2[..., 0]), 8.15), p_sub2[..., 0])
        return out


def sample_surface_follicles(skull: SkullField, tri_subset, weight_fn, n_target, seed=101, front_bias=False):
    """Stratified quasi-Monte-Carlo R2 follicle sampling directly on 3D ICT triangles weighted by `weight_fn(pts)`."""
    v = skull.ict_pos
    vn = skull.ict_nrm
    p0, p1, p2 = v[tri_subset[:, 0]], v[tri_subset[:, 1]], v[tri_subset[:, 2]]
    centers = (p0 + p1 + p2) / 3.0
    areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=-1)
    w_c = np.clip(weight_fn(centers), 0.0, 1.0)
    if front_bias:
        # Concentrate ~72% of render strands on camera-visible front/crown/temple/side scalp so crowns are 100% lush!
        cam_vis = 0.42 + 0.58 * np.maximum(smoothstep(-5.5, 2.5, centers[:, 2]), smoothstep(4.5, 9.5, centers[:, 1]) * 0.85)
        tri_mass = areas * w_c * cam_vis
    else:
        tri_mass = areas * w_c
    keep = tri_mass > 1e-6
    tri_sub = tri_subset[keep]
    p0, p1, p2 = p0[keep], p1[keep], p2[keep]
    n0, n1, n2 = vn[tri_sub[:, 0]], vn[tri_sub[:, 1]], vn[tri_sub[:, 2]]
    probs = tri_mass[keep]
    probs /= probs.sum()

    rng = np.random.default_rng(seed)
    # Oversample slightly so rejection by exact per-point `weight_fn` yields exact smooth hairline/cheek falloff!
    n_draw = int(n_target * 1.32)
    expected = probs * n_draw
    counts = np.floor(expected).astype(np.int32)
    rem = n_draw - int(counts.sum())
    if rem > 0:
        frac = expected - counts
        extra = rng.choice(len(counts), size=rem, replace=False, p=frac / (frac.sum() + 1e-12))
        counts[extra] += 1

    tri_ids = np.repeat(np.arange(len(tri_sub), dtype=np.int32), counts)
    # Within each triangle, use R2 low-discrepancy sequence with random per-triangle offset for Poisson-like spacing!
    local_k = np.arange(len(tri_ids), dtype=np.float64)
    phi0 = rng.uniform(0.0, 1.0, len(tri_sub))[tri_ids]
    psi0 = rng.uniform(0.0, 1.0, len(tri_sub))[tri_ids]
    u1 = (phi0 + local_k * _R2_A1) % 1.0
    u2 = (psi0 + local_k * _R2_A2) % 1.0
    fold = (u1 + u2) > 1.0
    u1 = np.where(fold, 1.0 - u1, u1)
    u2 = np.where(fold, 1.0 - u2, u2)
    u0 = 1.0 - u1 - u2

    pts = u0[:, None] * p0[tri_ids] + u1[:, None] * p1[tri_ids] + u2[:, None] * p2[tri_ids]
    nrms = u0[:, None] * n0[tri_ids] + u1[:, None] * n1[tri_ids] + u2[:, None] * n2[tri_ids]
    nrms /= np.linalg.norm(nrms, axis=-1, keepdims=True) + 1e-8
    nearest_corner = np.where(u0 >= np.maximum(u1, u2), 0, np.where(u1 >= u2, 1, 2))
    bind_vi = tri_sub[tri_ids, nearest_corner].astype(np.uint16)

    w_exact = np.clip(weight_fn(pts), 0.0, 1.0)
    accept = rng.random(len(pts)) < (w_exact ** 0.72)
    pts, nrms, bind_vi, w_exact = pts[accept], nrms[accept], bind_vi[accept], w_exact[accept]
    if len(pts) > n_target:
        sel = rng.choice(len(pts), size=n_target, replace=False)
        pts, nrms, bind_vi, w_exact = pts[sel], nrms[sel], bind_vi[sel], w_exact[sel]
    return pts, nrms, bind_vi, w_exact


def synthesize_clumped_strands(
    skull: SkullField,
    root_pts,
    root_nrms,
    root_w,
    guide_curves,
    guide_sides=None,
    root_sides=None,
    clump_radius_cm=0.62,
    curl_amp_cm=0.09,
    curl_freq=2.6,
    flyaway_frac=0.055,
    ear_tuck=False,
    crown_clamp=False,
    min_clear_cm=0.15,
    seed=101,
):
    """Interpolates & clumps `N` biological follicle roots onto `G` sculpted 3D guide locks with 3-tier hierarchy:
    Follicle Root -> Sub-Clump Lock -> Macro Guide Lock + natural micro-wave, tip taper, groove AO & flyaways!"""
    rng = np.random.default_rng(seed)
    n_s = len(root_pts)
    n_g, k_pts, _ = guide_curves.shape
    g_roots = guide_curves[:, 0, :]

    # Match each follicle to its 2 nearest compatible macro guides (never crossing left/right hair parting!)
    curves = np.zeros((n_s, k_pts, 3), dtype=np.float64)
    primary_gid = np.zeros(n_s, dtype=np.int32)

    if guide_sides is not None and root_sides is not None:
        for side_val in (-1, 0, 1):
            rm = root_sides == side_val
            if not rm.any():
                continue
            gm = (guide_sides == side_val) | (guide_sides == 0) if side_val != 0 else np.ones(n_g, dtype=bool)
            g_idx_map = np.where(gm)[0]
            tree = cKDTree(g_roots[gm])
            k_nn = min(2, len(g_idx_map))
            dists, ii = tree.query(root_pts[rm], k=k_nn)
            if k_nn == 1:
                dists = dists[:, None]
                ii = ii[:, None]
            # Sharp primary-guide affinity preserves bold 3D S-wave lock sculpture without averaging neighbor waves flat!
            w_g = 1.0 / ((dists + 0.14) ** 3.2)
            w_g /= w_g.sum(axis=1, keepdims=True)
            mapped = g_idx_map[ii]
            primary_gid[rm] = mapped[:, 0]
            curves[rm] = (guide_curves[mapped] * w_g[:, :, None, None]).sum(axis=1)
    else:
        tree = cKDTree(g_roots)
        k_nn = min(2, n_g)
        dists, ii = tree.query(root_pts, k=k_nn)
        w_g = 1.0 / ((dists + 0.14) ** 3.2)
        w_g /= w_g.sum(axis=1, keepdims=True)
        primary_gid = ii[:, 0]
        curves = (guide_curves[ii] * w_g[:, :, None, None]).sum(axis=1)

    # Sub-clump assignment (5 sub-clumps per macro guide so locks split into crisp dimensional sub-locks!)
    n_sub_per_g = 5
    n_sub_tot = n_g * n_sub_per_g
    sub_ang = rng.uniform(0.0, 2.0 * np.pi, n_sub_tot)
    sub_rad = rng.uniform(0.18, 0.72, n_sub_tot) * clump_radius_cm
    sub_phase = rng.uniform(0.0, 2.0 * np.pi, n_sub_tot)
    sub_len_scale = rng.uniform(0.92, 1.07, n_sub_tot)

    # Assign follicle to sub-clump angularly around its primary macro guide root!
    g_tan0 = guide_curves[primary_gid, 1, :] - guide_curves[primary_gid, 0, :]
    g_tan0 /= np.linalg.norm(g_tan0, axis=-1, keepdims=True) + 1e-8
    g_side0 = np.cross(root_nrms, g_tan0)
    g_side0 /= np.linalg.norm(g_side0, axis=-1, keepdims=True) + 1e-8
    g_out0 = np.cross(g_tan0, g_side0)
    rel_r = root_pts - g_roots[primary_gid]
    ang_r = np.arctan2((rel_r * g_out0).sum(axis=-1), (rel_r * g_side0).sum(axis=-1))
    sub_slot = np.clip(((ang_r + np.pi) / (2.0 * np.pi) * n_sub_per_g).astype(np.int32), 0, n_sub_per_g - 1)
    sub_id = primary_gid * n_sub_per_g + sub_slot

    # Build orthonormal frame along interpolated guide curves
    tang = np.zeros_like(curves)
    tang[:, 1:-1, :] = curves[:, 2:, :] - curves[:, :-2, :]
    tang[:, 0, :] = curves[:, 1, :] - curves[:, 0, :]
    tang[:, -1, :] = curves[:, -1, :] - curves[:, -2, :]
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8
    out_n = curves - skull.center[None, None, :]
    out_n -= (out_n * tang).sum(axis=-1, keepdims=True) * tang
    out_n /= np.linalg.norm(out_n, axis=-1, keepdims=True) + 1e-8
    side_n = np.cross(tang, out_n)
    side_n /= np.linalg.norm(side_n, axis=-1, keepdims=True) + 1e-8

    s = np.linspace(0.0, 1.0, k_pts)[None, :]
    # Anchor exact follicle root at s=0, hugging scalp cleanly before converging into sculpted macro locks!
    root_delta = root_pts[:, None, :] - curves[:, 0:1, :]
    root_carry = ((1.0 - smoothstep(0.0, 0.48, s)) ** 1.25)[..., None]
    emerge_lift = root_nrms[:, None, :] * (0.18 * np.sin(np.minimum(1.0, s * 2.8) * np.pi)[..., None])

    # Sub-clump offset: keep s=0..0.22 broad & smooth over scalp (zero cord gaps!), then converge into sculpted 3D locks!
    is_fly = rng.random(n_s) < flyaway_frac
    sc_r = sub_rad[sub_id, None] * (0.14 + 0.86 * smoothstep(0.14, 0.52, s)) * (1.0 - 0.48 * smoothstep(0.65, 1.0, s))
    sc_x = np.cos(sub_ang[sub_id, None]) * sc_r
    sc_y = np.sin(sub_ang[sub_id, None]) * sc_r * 0.58

    fib_ang = rng.uniform(0.0, 2.0 * np.pi, n_s)[:, None]
    fib_rad = (rng.uniform(0.04, 0.32, n_s) * clump_radius_cm * np.where(is_fly, 2.0, 1.0))[:, None]
    fib_env = (0.45 + 0.55 * smoothstep(0.08, 0.38, s)) * (1.0 - 0.55 * smoothstep(0.68, 1.0, s) * (~is_fly)[:, None])
    hel_ph = sub_phase[sub_id, None] + rng.uniform(-0.35, 0.35, n_s)[:, None]
    curl_w = curl_amp_cm * np.where(is_fly, 1.65, 1.0)[:, None] * smoothstep(0.12, 0.48, s)
    dx_side = sc_x + np.cos(fib_ang) * fib_rad * fib_env + curl_w * np.sin(s * (curl_freq * 2.0 * np.pi) + hel_ph)
    dy_out = (
        sc_y
        + np.sin(fib_ang) * fib_rad * fib_env * 0.62
        + curl_w * 0.58 * np.cos(s * (curl_freq * 2.0 * np.pi) + hel_ph)
        + np.where(is_fly, 0.28, 0.0)[:, None] * (s ** 1.25)
    )

    # Outer hairline wisps shorten gently to 55..100% (NEVER stubby 4 mm forehead dots!)
    baby_len = 0.62 + 0.38 * smoothstep(0.02, 0.32, root_w)
    len_mult = np.clip(sub_len_scale[sub_id] * rng.uniform(0.92, 1.08, n_s) * baby_len, 0.56, 1.12)

    raw_curves = curves + root_delta * root_carry + emerge_lift + side_n * dx_side[..., None] + out_n * dy_out[..., None]
    raw_curves[:, 0, :] = root_pts + root_nrms * 0.015

    # Resample each strand to `len_mult` along its arc so hairline baby-hairs & layered tips end organically!
    s_grid = np.linspace(0.0, 1.0, k_pts)
    s_eval = s_grid[None, :] * len_mult[:, None]
    idx0 = np.clip(np.floor(s_eval * (k_pts - 1)).astype(np.int32), 0, k_pts - 2)
    frac = np.clip(s_eval * (k_pts - 1) - idx0, 0.0, 1.0)[..., None]
    rows = np.arange(n_s)[:, None]
    scaled_curves = raw_curves[rows, idx0] * (1.0 - frac) + raw_curves[rows, idx0 + 1] * frac
    scaled_curves[:, 0, :] = root_pts + root_nrms * 0.015

    final_curves = skull.collide_strands(scaled_curves, min_clear_cm=min_clear_cm, ear_tuck=ear_tuck, crown_clamp=crown_clamp)

    # Analytical lock-groove shading factor: outer crest of each sub-clump is bright (1.0), recessed side crevices darken (0.44)
    crest = np.clip(0.5 + 0.5 * np.sin(sub_ang[sub_id, None]) * 0.65 + 0.35 * np.sin(fib_ang), 0.0, 1.0)
    groove_ao = np.clip(0.46 + 0.54 * crest, 0.42, 1.0)
    # Coherent strand ID (58% individual fiber + 42% sub-clump lock streak for natural highlight & silver grouping)
    sub_rand = rng.random(n_sub_tot)[sub_id]
    strand_id = np.clip(0.58 * rng.random(n_s) + 0.42 * sub_rand, 0.0, 1.0).astype(np.float32)
    rad_scale = np.clip((0.58 + 0.46 * smoothstep(0.03, 0.36, root_w)) * rng.uniform(0.86, 1.18, n_s) * np.where(is_fly, 0.68, 1.0), 0.40, 1.38).astype(np.float32)

    # Order strands by `(primary_gid, sub_id)` so adjacent strands in `HSTR` compress tightly under gzip!
    order = np.lexsort((strand_id, sub_id, primary_gid))
    return final_curves[order], groove_ao[order], strand_id[order], rad_scale[order], order


def compute_root_silver_zone(root_pts, kind="hair"):
    """Computes biological follicle-root silvering propensity (`[0..1]`) at temples, sideburns & chin streaks!
    Stored once per strand so a silver hair stays silver continuously from its temple follicle all the way to its tip!"""
    x, y, z = root_pts[:, 0], root_pts[:, 1], root_pts[:, 2]
    ax = np.abs(x)
    if kind == "beard":
        # Classic CK3 statesman chin streaks (twin streaks flanking soul patch + outer jaw/sideburn temples)
        chin_streak = smoothstep(0.45, 1.35, ax) * (1.0 - smoothstep(1.65, 2.75, ax)) * smoothstep(-4.2, -5.8, y)
        sideburn = smoothstep(4.6, 6.8, ax) * smoothstep(-4.5, 0.8, y)
        return np.clip(np.maximum(chin_streak * 0.88, sideburn), 0.0, 1.0).astype(np.float32)
    temple = (
        smoothstep(3.8, 6.8, ax)
        * smoothstep(-4.0, 0.8, y)
        * smoothstep(9.2, 2.8, y)
        * smoothstep(-3.8, 1.2, z)
        * smoothstep(5.4, 2.8, z)
    )
    return np.clip(temple, 0.0, 1.0).astype(np.float32)


def bake_volumetric_strand_lighting(skull: SkullField, curves, groove_ao, rad_scale, kind="hair"):
    """Bakes true 3D Volumetric Beer-Lambert Key-Light & Sky/Rim Transmittance on a `96^3` hair-density voxel grid!"""
    n_s, k_pts, _ = curves.shape
    p_min = curves.min(axis=(0, 1)) - 1.2
    p_max = curves.max(axis=(0, 1)) + 1.2
    span = np.maximum(p_max - p_min, 2.0)
    ng = 88 if kind == "hair" else 72
    vox_size = span / (ng - 3)

    # Splat segment optical mass into 3D voxel grid
    grid = np.zeros((ng, ng, ng), dtype=np.float32)
    mids = 0.5 * (curves[:, :-1, :] + curves[:, 1:, :])
    seg_len = np.linalg.norm(curves[:, 1:, :] - curves[:, :-1, :], axis=-1)
    mass = (seg_len * rad_scale[:, None]).ravel().astype(np.float32)
    ijk = np.clip(((mids.reshape(-1, 3) - p_min) / vox_size).astype(np.int32), 0, ng - 1)
    flat_idx = ijk[:, 0] * (ng * ng) + ijk[:, 1] * ng + ijk[:, 2]
    np.add.at(grid.ravel(), flat_idx, mass)

    # Fast separable 3x3x3 box blur for smooth continuous volumetric hair density
    for ax in range(3):
        pad_w = [(1, 1) if a == ax else (0, 0) for a in range(3)]
        gp = np.pad(grid, pad_w, mode="edge")
        if ax == 0:
            grid = 0.25 * gp[:-2, :, :] + 0.50 * gp[1:-1, :, :] + 0.25 * gp[2:, :, :]
        elif ax == 1:
            grid = 0.25 * gp[:, :-2, :] + 0.50 * gp[:, 1:-1, :] + 0.25 * gp[:, 2:, :]
        else:
            grid = 0.25 * gp[:, :, :-2] + 0.50 * gp[:, :, 1:-1] + 0.25 * gp[:, :, 2:]

    # Normalize voxel optical density by 90th-percentile occupied lock density so Beer-Lambert tau is 100% scale- & count-invariant!
    occ = grid[grid > 1e-5]
    p90 = float(np.percentile(occ, 90)) if len(occ) > 16 else 1.0
    dens = grid / (p90 + 1e-6)

    pts_flat = curves.reshape(-1, 3)

    def march_dir(light_vec, max_dist_cm, n_steps, sigma):
        ldir = np.asarray(light_vec, dtype=np.float64)
        ldir /= np.linalg.norm(ldir) + 1e-8
        tau = np.zeros(len(pts_flat), dtype=np.float32)
        step_cm = max_dist_cm / n_steps
        for st in range(1, n_steps + 1):
            t_cm = st * step_cm * ((st / n_steps) ** 0.25)
            q = pts_flat + ldir[None, :] * t_cm
            qi = ((q - p_min) / vox_size).astype(np.int32)
            valid = (qi[:, 0] >= 0) & (qi[:, 0] < ng) & (qi[:, 1] >= 0) & (qi[:, 1] < ng) & (qi[:, 2] >= 0) & (qi[:, 2] < ng)
            if valid.any():
                qv = qi[valid]
                tau[valid] += dens[qv[:, 0], qv[:, 1], qv[:, 2]] * float(step_cm)
        return np.exp(-sigma * tau)

    # Head-body shadow occlusion along Key Light (hair behind head/neck sits in natural Rembrandt head shadow!)
    key_dir = np.array([-0.98, 0.88, 1.06], dtype=np.float64)
    key_dir /= np.linalg.norm(key_dir)
    probe_head = pts_flat + key_dir[None, :] * 1.65
    d_head, _ = skull.head_tree.query(probe_head, workers=-1)
    head_occ = smoothstep(0.15, 1.35, d_head)

    sigma_k = 0.34 if kind == "hair" else 0.72
    sigma_s = 0.22 if kind == "hair" else 0.48
    t_key_vol = march_dir([-0.98, 0.88, 1.06], 8.0 if kind == "hair" else 2.6, 14, sigma_k) * (0.24 + 0.76 * head_occ)
    t_sky_vol = 0.62 * march_dir([0.08, 0.92, 0.38], 6.5 if kind == "hair" else 2.2, 10, sigma_s) + 0.38 * march_dir(
        [0.82, 0.68, 0.45], 6.5 if kind == "hair" else 2.2, 10, sigma_s
    )

    # Root scalp/skin grounding AO (softly darkens very base 0..3 mm at scalp/parting crevices without black bands!)
    s_vals = np.linspace(0.0, 1.0, k_pts)[None, :]
    root_ao = (0.76 if kind == "hair" else 0.68) + (0.24 if kind == "hair" else 0.32) * smoothstep(0.0, 0.18, s_vals)
    g_ao = groove_ao if groove_ao.ndim == 2 else np.broadcast_to(groove_ao[:, None], (n_s, k_pts))

    t_key = np.clip(t_key_vol.reshape(n_s, k_pts) * (0.14 + 0.86 * g_ao) * root_ao, 0.04, 1.0).astype(np.float32)
    t_sky = np.clip(t_sky_vol.reshape(n_s, k_pts) * (0.16 + 0.84 * g_ao) * root_ao, 0.05, 1.0).astype(np.float32)
    return t_key, t_sky
