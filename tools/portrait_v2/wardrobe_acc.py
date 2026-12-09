# (V2 Gate 4) Detailed 3D Medieval Regalia, Buckles, Filigree Chains, Royal Crown & Low Straff Emir Turban:
#  - Open-frame 3D D-ring bronze belt buckles with central metal prong/tongue (ZERO Smartie ovals!)
#  - Pierced openwork Gothic gold collar medallions linked by jump-rings + jewelled Chancellor Seal (ZERO coffee beans!)
#  - Multi-claw bezel-set faceted royal ruby & seed-pearl brooch
#  - Low, wide, tightly-pulled flat-sheet raw linen CK3 Emir turban (ZERO tall meringue pile!)
import numpy as np
from wardrobe_geo import make_grid_surface, make_tube_along_curve


def build_dome_boss(sample_ring, theta_c, y_c, rx_cm, ry_cm, off_cm, bulge_cm, surf_fold=(0.0, 8.0, 0.8), nu=20, nv=7):
    """Sculpted cabochon gem, pearl boss, or button riding flush on any garment."""
    angs = np.linspace(0.0, 2.0 * np.pi, nu, endpoint=False)
    pos_g, u_g, v_g, ao_g = np.zeros((nv, nu, 3)), np.zeros((nv, nu)), np.zeros((nv, nu)), np.ones((nv, nu))
    sf_amp, sf_freq, sf_ph = surf_fold
    for iv in range(nv):
        tv = iv / (nv - 1)
        rad_f = np.sin(tv * 0.5 * np.pi)
        h_f = np.cos(tv * 0.5 * np.pi)
        for iu, a in enumerate(angs):
            th = theta_c + (rx_cm * rad_f * np.cos(a)) / 15.5
            y = y_c + ry_cm * rad_f * np.sin(a)
            pos_g[iv, iu] = sample_ring(
                np.array([th]),
                float(y),
                offset_cm=off_cm + bulge_cm * h_f,
                fold_amp=sf_amp,
                fold_freq=sf_freq,
                fold_phase=sf_ph,
            )[0]
            u_g[iv, iu], v_g[iv, iu] = 0.5 + 0.45 * rad_f * np.cos(a), 0.5 + 0.45 * rad_f * np.sin(a)
            ao_g[iv, iu] = 0.68 + 0.32 * h_f
    return make_grid_surface(pos_g, u_g, v_g, wrap_u=True, ao_grid=ao_g)


def build_open_ring_on_garment(
    sample_ring,
    theta_c,
    y_c,
    rx_cm,
    ry_cm,
    off_cm,
    tube_r=0.18,
    lobes=0,
    tilt_rad=0.0,
    surf_fold=(0.0, 7.0, 0.4),
    n_seg=28,
):
    """Builds a TRUE 3D HOLLOW OPEN-CENTER metal ring / D-buckle frame / quatrefoil filigree link on a garment surface!"""
    angs = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    sf_amp, sf_freq, sf_ph = surf_fold
    ct_r, st_r = np.cos(tilt_rad), np.sin(tilt_rad)
    pts = []
    for a in angs:
        mod = (1.0 + 0.16 * np.cos(a * lobes)) if lobes > 0 else (0.86 + 0.18 * np.abs(np.cos(a * 2.0)))
        dx = rx_cm * mod * np.cos(a)
        dy = ry_cm * mod * np.sin(a)
        rx_rot = dx * ct_r - dy * st_r
        ry_rot = dx * st_r + dy * ct_r
        th = theta_c + rx_rot / 15.5
        y = y_c + ry_rot
        pts.append(
            sample_ring(
                np.array([th]), float(y), offset_cm=off_cm, fold_amp=sf_amp, fold_freq=sf_freq, fold_phase=sf_ph
            )[0]
        )
    return make_tube_along_curve(pts, (tube_r, tube_r * 0.78), n_ring=10, uv_u_scale=1.0, uv_v_scale=3.0, closed=True)


def build_open_belt_buckle(sample_ring, theta_c, y_c, tilt_rad, base_off, surf_fold):
    """True 3D medieval cast-bronze open belt buckle frame + central metal tongue/prong + strap keeper bar!"""
    parts = [
        build_open_ring_on_garment(
            sample_ring,
            theta_c,
            y_c,
            1.38,
            1.08,
            base_off + 0.28,
            tube_r=0.25,
            lobes=0,
            tilt_rad=tilt_rad,
            surf_fold=surf_fold,
        )
    ]
    # Central buckle tongue / prong crossing from rear bar across the leather strap!
    sf_amp, sf_freq, sf_ph = surf_fold
    ct_r, st_r = np.cos(tilt_rad), np.sin(tilt_rad)
    p_pts = []
    for s in np.linspace(-0.95, 0.85, 8):
        dx = s * 1.15
        th = theta_c + (dx * ct_r) / 15.5
        y = y_c + (dx * st_r)
        p_pts.append(
            sample_ring(
                np.array([th]),
                float(y),
                offset_cm=base_off + 0.30,
                fold_amp=sf_amp,
                fold_freq=sf_freq,
                fold_phase=sf_ph,
            )[0]
        )
    parts.append(make_tube_along_curve(p_pts, 0.11, n_ring=8, uv_u_scale=0.5, uv_v_scale=1.2, closed=False))
    return parts


def build_claw_set_royal_brooch(sample_ring, theta_c, y_c, base_off, surf_fold):
    """Ornate Gothic gold filigree bezel + 4 gold claws + 4 flanking seed-pearl bosses + deep faceted crimson ruby!"""
    gold_parts = [
        # Outer chased-gold quatrefoil/scalloped openwork rim + inner recessed gold cup
        build_open_ring_on_garment(
            sample_ring, theta_c, y_c, 1.85, 1.55, base_off + 0.18, tube_r=0.22, lobes=8, surf_fold=surf_fold, n_seg=36
        ),
        build_dome_boss(sample_ring, theta_c, y_c, 1.55, 1.30, base_off + 0.04, 0.24, surf_fold=surf_fold),
    ]
    # 4 raised gold claws gripping the central ruby + 4 cardinal gold & pearl filigree bosses
    for k in range(4):
        ang = k * 0.5 * np.pi + 0.25 * np.pi
        th_c = theta_c + (1.05 * np.cos(ang)) / 15.5
        y_p = y_c + 0.88 * np.sin(ang)
        gold_parts.append(
            build_dome_boss(sample_ring, th_c, y_p, 0.26, 0.26, base_off + 0.32, 0.26, surf_fold=surf_fold, nu=10, nv=5)
        )
        ang_b = k * 0.5 * np.pi
        th_b = theta_c + (1.88 * np.cos(ang_b)) / 15.5
        y_b = y_c + 1.58 * np.sin(ang_b)
        gold_parts.append(
            build_dome_boss(sample_ring, th_b, y_b, 0.32, 0.32, base_off + 0.22, 0.24, surf_fold=surf_fold, nu=10, nv=5)
        )
    ruby_part = build_dome_boss(
        sample_ring, theta_c, y_c, 1.12, 0.94, base_off + 0.26, 0.50, surf_fold=surf_fold, nu=16, nv=7
    )
    return gold_parts, ruby_part


def build_openwork_chain_of_office(sample_ring, ch_th, ch_y, base_off=1.90, surf_fold=(0.52, 7.0, 0.6)):
    """Authentic CK3 Pierced Openwork Tudor/Medieval Gold Collar of Office + Jewelled Chancellor Seal Pendant!"""
    gold_parts = []
    n_links = 19
    for idx_l, t in enumerate(np.linspace(0.0, 1.0, n_links)):
        idx_f = t * (len(ch_th) - 1)
        i0 = min(len(ch_th) - 2, int(idx_f))
        f = idx_f - i0
        th_k = float(ch_th[i0] * (1.0 - f) + ch_th[i0 + 1] * f)
        y_k = float(ch_y[i0] * (1.0 - f) + ch_y[i0 + 1] * f)
        if idx_l % 2 == 0:
            # Pierced openwork quatrefoil Tudor gold link (you actually see the dark burgundy velvet THROUGH the open center!)
            gold_parts.append(
                build_open_ring_on_garment(
                    sample_ring,
                    th_k,
                    y_k,
                    1.08,
                    0.96,
                    base_off + 0.20,
                    tube_r=0.17,
                    lobes=4,
                    surf_fold=surf_fold,
                    n_seg=28,
                )
            )
            # Tiny central gold floret pin inside the quatrefoil
            gold_parts.append(
                build_dome_boss(
                    sample_ring, th_k, y_k, 0.34, 0.30, base_off + 0.16, 0.20, surf_fold=surf_fold, nu=10, nv=5
                )
            )
        else:
            # Interlocking double S-knot / horizontal figure-8 connecting gold ring!
            gold_parts.append(
                build_open_ring_on_garment(
                    sample_ring,
                    th_k,
                    y_k,
                    0.68,
                    0.44,
                    base_off + 0.24,
                    tube_r=0.14,
                    lobes=2,
                    surf_fold=surf_fold,
                    n_seg=20,
                )
            )

    # Ornate hanging Chancellor Great Seal Pendant (openwork starburst bezel + inner medallion + central cabochon ruby!)
    yc_p = float(ch_y[len(ch_y) // 2]) - 2.35
    gold_parts.append(
        build_open_ring_on_garment(
            sample_ring, 0.0, yc_p + 1.22, 0.38, 0.46, base_off + 0.22, tube_r=0.13, surf_fold=surf_fold, n_seg=16
        )
    )
    gold_parts.append(
        build_open_ring_on_garment(
            sample_ring, 0.0, yc_p, 1.75, 1.85, base_off + 0.24, tube_r=0.20, lobes=8, surf_fold=surf_fold, n_seg=36
        )
    )
    gold_parts.append(build_dome_boss(sample_ring, 0.0, yc_p, 1.25, 1.32, base_off + 0.10, 0.26, surf_fold=surf_fold))
    gem_part = build_dome_boss(
        sample_ring, 0.0, yc_p, 0.72, 0.78, base_off + 0.32, 0.36, surf_fold=surf_fold, nu=14, nv=6
    )
    return gold_parts, gem_part


def build_royal_crown_parts():
    """Museum-grade 3D chased-gold Gothic royal crown nested deep into Matilda's silver waves."""
    cx, cy, cz = 0.0, 8.02, 0.65
    rx, rz = 8.38, 9.68
    tilt = np.radians(-13.5)
    ct_t, st_t = np.cos(tilt), np.sin(tilt)

    def crown_pt(ang, h_cm, dr_cm=0.0):
        lx = (rx + dr_cm) * np.sin(ang)
        lz = (rz + dr_cm) * np.cos(ang)
        return np.array([lx + cx, h_cm * ct_t - lz * st_t + cy, h_cm * st_t + lz * ct_t + cz])

    nu, nv = 96, 18
    angs = np.linspace(-np.pi, np.pi, nu, endpoint=False)
    pos_g, u_g, v_g, ao_g = np.zeros((nv, nu, 3)), np.zeros((nv, nu)), np.zeros((nv, nu)), np.ones((nv, nu))

    for iu, ang in enumerate(angs):
        spire_wave = np.abs(np.cos(ang * 4.0))
        spire_h = (2.15 + 2.35 * (spire_wave**3.2)) * (1.0 + 0.28 * max(0.0, np.cos(ang)))
        for iv in range(nv):
            t = iv / (nv - 1)
            if t < 0.14:
                h, dr, ao = (t / 0.14) * 0.15, -0.35 + (t / 0.14) * 0.45, 0.58
            elif t < 0.88:
                u_b = (t - 0.14) / 0.74
                h = u_b * spire_h
                bead_bot = 0.24 * np.exp(-(((u_b - 0.08) / 0.05) ** 2))
                bead_mid = 0.22 * np.exp(-(((u_b - 0.46) / 0.05) ** 2))
                dr = 0.10 + bead_bot + bead_mid + 0.42 * (u_b**1.7)
                ao = 0.82 + 0.18 * np.sin(u_b * np.pi)
            else:
                u_in = (t - 0.88) / 0.12
                h, dr, ao = spire_h * (1.0 - 0.08 * u_in), 0.52 - u_in * 0.85, 0.68
            pos_g[iv, iu] = crown_pt(ang, h, dr)
            u_g[iv, iu], v_g[iv, iu], ao_g[iv, iu] = (iu / nu) * 4.0, t * 1.1, ao

    gold_parts = [make_grid_surface(pos_g, u_g, v_g, wrap_u=True, ao_grid=ao_g)]
    gem_meshes = {'gem_ruby': [], 'gem_emerald': [], 'gem_sapphire': []}
    gem_cycle = ['gem_ruby', 'gem_emerald', 'gem_sapphire']
    for k in range(8):
        ang = k * (0.25 * np.pi)
        gkey = gem_cycle[k % 3]
        c_pos = crown_pt(ang, 1.05, 0.36)
        rad_dir = crown_pt(ang, 1.05, 1.36) - c_pos
        rad_dir /= np.linalg.norm(rad_dir) + 1e-8
        up_dir = crown_pt(ang, 2.05, 0.36) - c_pos
        up_dir /= np.linalg.norm(up_dir) + 1e-8
        side_dir = np.cross(up_dir, rad_dir)
        side_dir /= np.linalg.norm(side_dir) + 1e-8

        gu, gv = 14, 9
        pg, ug, vg = np.zeros((gv, gu, 3)), np.zeros((gv, gu)), np.zeros((gv, gu))
        gr_s, gr_u, gr_o = (0.62, 0.74, 0.34) if k == 0 else (0.46, 0.56, 0.26)
        for iv in range(gv):
            phi = (iv / (gv - 1)) * (0.52 * np.pi)
            for iu in range(gu):
                th = (iu / gu) * 2.0 * np.pi
                pg[iv, iu] = (
                    c_pos
                    + side_dir * (gr_s * np.sin(phi) * np.cos(th))
                    + up_dir * (gr_u * np.sin(phi) * np.sin(th))
                    + rad_dir * (gr_o * np.cos(phi))
                )
                ug[iv, iu], vg[iv, iu] = iu / gu, iv / (gv - 1)
        gem_meshes[gkey].append(make_grid_surface(pg, ug, vg, wrap_u=True))
    return gold_parts, gem_meshes


def build_emir_turban_parts():
    """CK3 Row 5 Authentic LOW, WIDE, STRAFF-WRAPPED Linen Imama Turban — flat tensioned cloth bands (ZERO tall meringue pile!)."""
    linen_parts = []
    # Low flat-crowned inner linen skull wrap (max y ~ 13.6 cm, wide oval hugging skull!)
    nu, nv = 52, 16
    pos_g, u_g, v_g, ao_g = np.zeros((nv, nu, 3)), np.zeros((nv, nu)), np.zeros((nv, nu)), np.ones((nv, nu))
    for iv in range(nv):
        phi = 0.05 + (iv / (nv - 1)) * (0.44 * np.pi)
        for iu in range(nu):
            th = (iu / nu) * 2.0 * np.pi
            front_lift = 1.65 * (max(0.0, float(np.cos(th))) ** 0.95) * float(np.sin(phi))
            pos_g[iv, iu] = [
                9.2 * np.sin(phi) * np.sin(th),
                7.65 + 5.7 * np.cos(phi) + front_lift,
                0.4 + 10.2 * np.sin(phi) * np.cos(th),
            ]
            u_g[iv, iu], v_g[iv, iu] = (iu / nu) * 5.0, (iv / (nv - 1)) * 2.8
            ao_g[iv, iu] = 0.44 + 0.30 * np.cos(phi)
    linen_parts.append(make_grid_surface(pos_g, u_g, v_g, wrap_u=True, ao_grid=ao_g))

    # 8 WIDE, FLAT-CROWNED, TIGHTLY TENSIONED overlapping raw-linen cloth sheets (yb capped at 12.1 cm -> flat wide CK3 silhouette!)
    wrap_specs = [
        (6.8, 11.0, -7.0, 9.8, 10.7, 0.58, 2.35, 0.68, 0.4),
        (7.3, -13.0, -6.0, 10.3, 11.1, 0.62, 2.55, 0.60, 1.9),
        (8.1, 15.0, -9.0, 10.8, 11.4, 0.68, 2.75, 0.48, 3.1),
        (8.8, -16.0, -10.0, 11.0, 11.5, 0.70, 2.70, 0.34, 4.5),
        (9.6, 13.0, -12.0, 10.7, 11.2, 0.66, 2.60, 0.18, 5.7),
        (10.4, -12.0, -13.0, 10.0, 10.6, 0.64, 2.45, 0.02, 1.1),
        (11.3, 9.0, -13.0, 8.8, 9.4, 0.60, 2.20, -0.14, 2.6),
        (12.0, -7.0, -10.0, 6.8, 7.4, 0.54, 1.90, -0.28, 4.0),
    ]
    n_seg = 80
    angs = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    for wi, (yb, tz_d, tx_d, rx, rz, trh, trv, zoff, ph) in enumerate(wrap_specs):
        tz, tx = np.radians(tz_d), np.radians(tx_d)
        low_w = max(0.0, 1.0 - wi / 5.5)
        pts, r_a, r_b = [], [], []
        for a in angs:
            # Taut straight cloth-pull segments lifted at front brow arch so Musa's eyebrows sit clear beneath rim
            taut = -0.18 * np.cos(a * 4.0 + ph) + 0.14 * np.sin(a * 5.0 - ph * 1.4) + 0.08 * np.cos(a * 9.0 + ph)
            lx, lz = (rx + taut) * np.sin(a), (rz + taut) * np.cos(a)
            ly = 0.26 * np.sin(a * 2.0 + ph) + 0.10 * np.cos(a * 6.0 - ph)
            x1 = lx * np.cos(tz) - ly * np.sin(tz)
            y1 = lx * np.sin(tz) + ly * np.cos(tz)
            front_c = max(0.0, float(np.cos(a)))
            da = ((a + np.pi) % (2.0 * np.pi)) - np.pi
            front_lift = (0.70 + 2.85 * low_w) * (front_c**0.85) + 0.40 * low_w * float(np.exp(-((da / 0.35) ** 2)))
            ear_arch = 1.08 * low_w * (float(np.sin(a)) ** 4)
            y2 = y1 * np.cos(tx) - lz * np.sin(tx) + yb + front_lift + ear_arch
            z2 = y1 * np.sin(tx) + lz * np.cos(tx) + zoff
            pts.append([x1, y2, z2])
            front_f = 0.92 + 0.14 * max(0.0, np.cos(a - 0.3))
            slim_b = 1.0 - 0.30 * low_w * (front_c**0.9)
            r_a.append(trh * front_f * (0.90 + 0.12 * np.sin(a * 6.0 + ph)))
            r_b.append(trv * front_f * slim_b * (0.92 + 0.10 * np.cos(a * 3.0 - ph)))

        def wrap_ao(_ring, t_l, ring_ang):
            pw = np.sin(ring_ang * 4.0 + t_l * 5.0) + 0.55 * np.cos(ring_ang * 7.0 - t_l * 9.0)
            pleat_s = 1.0 - (np.abs(pw) / 1.55) ** 0.65
            hem_edge = 1.0 - 0.48 * (np.sin(ring_ang) ** 4)
            crease = 0.22 + 0.78 * (0.5 + 0.5 * np.cos(ring_ang)) ** 0.85
            return np.clip(crease * hem_edge * (0.48 + 0.54 * pleat_s), 0.16, 1.0)

        linen_parts.append(
            make_tube_along_curve(
                pts,
                (r_a, r_b),
                n_ring=36,
                uv_u_scale=3.8,
                uv_v_scale=13.5,
                twist=0.65,
                ao_fn=wrap_ao,
                closed=True,
                flat_sheet=True,
            )
        )

    # Broad multi-pleated CK3 Tagelmust side-curtain panels sweeping from under the turban behind jaw/ears forward onto collarbones!
    nu_d, nv_d = 54, 22
    pg_d, ug_d, vg_d, ao_d = (
        np.zeros((nv_d, nu_d, 3)),
        np.zeros((nv_d, nu_d)),
        np.zeros((nv_d, nu_d)),
        np.ones((nv_d, nu_d)),
    )
    for iv in range(nv_d):
        tv = iv / (nv_d - 1)
        y = 6.2 * (1.0 - tv) + (-14.2) * tv
        # Keep Tagelmust behind Musa's ear (`z <= -2.15 cm` at `y > -3.1 cm`), curving forward smoothly below earlobe
        th_start = 1.86 - 0.94 * (
            max(0.0, min(1.0, (tv - 0.45) / 0.41)) ** 2 * (3.0 - 2.0 * max(0.0, min(1.0, (tv - 0.45) / 0.41)))
        )
        th_row = np.linspace(th_start, 2.0 * np.pi - th_start, nu_d)
        neck_pinch = 1.0 - 0.14 * np.sin(tv * np.pi * 0.80)
        rx_d = 8.20 * neck_pinch + 1.35 * (tv**1.7)
        rz_d = 8.60 * neck_pinch + 0.85 * (tv**1.5)
        for iu, th in enumerate(th_row):
            edge_d = min(iu / 5.0, (nu_d - 1 - iu) / 5.0, 1.0)
            pleat_raw = 0.62 * np.sin(th * 8.0 + tv * 3.2) + 0.38 * np.cos(th * 14.0 - tv * 5.0)
            pleat = 0.56 * pleat_raw * (0.35 + 0.65 * np.sin(tv * np.pi * 0.88))
            r_roll = -0.42 * (1.0 - edge_d)
            pg_d[iv, iu] = [(rx_d + pleat + r_roll) * np.sin(th), y, (rz_d + pleat + r_roll) * np.cos(th) - 1.10]
            ug_d[iv, iu], vg_d[iv, iu] = (iu / (nu_d - 1)) * 5.6, tv * 4.2
            ao_d[iv, iu] = np.clip((0.46 + 0.48 * (0.5 + 0.5 * pleat_raw)) * (0.58 + 0.42 * edge_d), 0.26, 0.96)
    linen_parts.append(make_grid_surface(pg_d, ug_d, vg_d, wrap_u=False, ao_grid=ao_d))
    return linen_parts
