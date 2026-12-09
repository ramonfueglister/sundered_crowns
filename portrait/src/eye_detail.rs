//! (round 237) Anatomical 3D eye micro-details for England 1356 portraits:
//! 1. **Wet tear meniscus (`tear_line`):** A gossamer curved liquid film ribbon seated along the exact
//!    morphed lower-eyelid rim against the eyeball, catching a realistic glistening tear-line highlight.
//! 2. **Inner-canthus caruncle (`caruncle`):** A subtle rosy-flesh biological cushion tucked inside the
//!    medial canthus pocket, tint-matched to the person's own skin tone (fair through deep brown).
//! Built exclusively for England 1356 / real-look portraits so Apoleia's golden output stays byte-identical.

use crate::geo::{add, cross, len, linear, mat, mul, norm, sub, Surface, V3};

/// Exact symmetric lower-eyelid inner wet-rim vertices on MakeHuman's base head (inner -> outer canthus).
const LOWER_RIM: [[usize; 12]; 2] = [
    [3877, 3870, 4956, 3869, 3868, 3867, 3866, 3865, 3864, 3863, 4955, 3862],
    [1079, 1072, 2193, 1071, 1070, 1069, 1068, 1067, 1066, 1065, 2192, 1064],
];

/// Inner-canthus pocket anchor pairs: (medial corner skin vertex, inner lower-lid vertex).
const CANTHUS: [[usize; 2]; 2] = [[2958, 3876], [68, 1078]];

fn project_onto_ball(q: V3, c: V3, r: f32) -> V3 {
    let d = sub(q, c);
    let l = len(d).max(1e-6);
    add(c, mul(d, r / l))
}

/// Builds the translucent glistening lower-lid tear meniscus and soft biological caruncle surfaces.
pub fn build_eye_details(pp: &[V3], eyes: [(V3, f32); 2], skin_srgb: V3) -> Vec<Surface> {
    // Wire-clean untextured markers (`rough` > 0.70 stays strictly disjoint from crown gems `< 0.50`
    // and mantle clasp cord `0.50..0.70`, and casts zero headgear/jewelry contact AO onto eyelid skin).
    let mut tear = Surface::new(mat(0.73));
    let mut caruncle = Surface::new(mat(0.76));

    // Subtle biological tear film tint (near-clear warm specular sheen)
    let tear_col = [0.96, 0.94, 0.92];
    // Caruncle rosy flesh tone adapted to the person's skin melanin so dark skin stays natural (never neon pink)
    let sk_lin = linear(skin_srgb);
    let lum = (0.2126 * sk_lin[0] + 0.7152 * sk_lin[1] + 0.0722 * sk_lin[2]).clamp(0.02, 0.95);
    let car_col = [
        (sk_lin[0] * 0.72 + 0.14 * lum.sqrt()).clamp(0.03, 0.52),
        (sk_lin[1] * 0.44 + 0.055 * lum.sqrt()).clamp(0.015, 0.25),
        (sk_lin[2] * 0.44 + 0.055 * lum.sqrt()).clamp(0.015, 0.25),
    ];

    for (ei, &(center, radius)) in eyes.iter().enumerate() {
        // 1. Wet tear meniscus ribbon spanning the lower-lid margin against the eyeball
        let rim = &LOWER_RIM[ei];
        let n = rim.len();
        let mut pts: Vec<V3> = rim.iter().map(|&v| pp[v]).collect();
        // Gentle 1-pass Chaikin-like midpoint smoothing along the rim keeps the specular highlight silky continuous
        for _ in 0..2 {
            let prev = pts.clone();
            for i in 1..n - 1 {
                pts[i] = add(mul(prev[i], 0.5), mul(add(prev[i - 1], prev[i + 1]), 0.25));
            }
        }

        // Build 3-row curved meniscus cross-section: bottom (lid margin) -> mid (wet concave glint crest) -> top (eyeball)
        let mut rows: [Vec<(V3, V3)>; 3] = [Vec::with_capacity(n), Vec::with_capacity(n), Vec::with_capacity(n)];
        for (i, &p_rim) in pts.iter().enumerate() {
            let t = i as f32 / (n - 1) as f32;
            let env = (std::f32::consts::PI * t).sin().max(0.0).powf(0.65);
            let h = 0.0082 * env; // max 0.82 mm wet meniscus height at mid-lower-lid, tapering smoothly to 0 at corners
            let on_ball = project_onto_ball(p_rim, center, radius + 0.0014);
            let out_n = norm(sub(on_ball, center));
            let up = norm(sub([0.0, 1.0, 0.0], mul(out_n, out_n[1])));

            // Bottom tucked cleanly into lower-lid rim; mid forms curved concave tear fillet; top meets cornea smoothly
            let p_bot = add(p_rim, add(mul(out_n, 0.0012 * env), mul(up, -0.0015 * env)));
            let p_top = project_onto_ball(add(on_ball, mul(up, h)), center, radius + 0.0014);
            let p_mid = add(mul(add(p_bot, p_top), 0.5), mul(out_n, 0.0022 * env));

            // Meniscus normals curve upward (~+38 deg at mid crest) to catch the crisp overhead studio tear-line glint!
            let n_bot = norm(add(out_n, mul(up, 0.88)));
            let n_mid = norm(add(out_n, mul(up, 0.62)));
            let n_top = norm(add(out_n, mul(up, 0.20)));

            rows[0].push((p_bot, n_bot));
            rows[1].push((p_mid, n_mid));
            rows[2].push((p_top, n_top));
        }

        for r in 0..2 {
            for i in 0..n - 1 {
                let (a0, na0) = rows[r][i];
                let (b0, nb0) = rows[r][i + 1];
                let (a1, na1) = rows[r + 1][i];
                let (b1, nb1) = rows[r + 1][i + 1];
                // Keep outward front-facing winding for both left (+X) and right (-X) eyes
                let tri = |p0: V3, n0: V3, p1: V3, n1: V3, p2: V3, n2: V3, s: &mut Surface| {
                    let fnrm = cross(sub(p1, p0), sub(p2, p0));
                    let avg_n = add(add(n0, n1), n2);
                    let flip = fnrm[0] * avg_n[0] + fnrm[1] * avg_n[1] + fnrm[2] * avg_n[2] < 0.0;
                    let (q1, m1, q2, m2) = if flip { (p2, n2, p1, n1) } else { (p1, n1, p2, n2) };
                    for (pos, nrm) in [(p0, n0), (q1, m1), (q2, m2)] {
                        s.pos.push(pos);
                        s.nrm.push(nrm);
                        s.col.push(tear_col);
                    }
                };
                tri(a0, na0, b0, nb0, b1, nb1, &mut tear);
                tri(a0, na0, b1, nb1, a1, na1, &mut tear);
            }
        }

        // 2. Anatomical inner-canthus caruncle cushion tucked snugly in the medial eye corner
        let corner = pp[CANTHUS[ei][0]];
        let inner_lid = pp[CANTHUS[ei][1]];
        let to_temp = norm(sub(inner_lid, corner));
        let base_c = add(mul(corner, 0.62), mul(inner_lid, 0.38));
        // Seat cleanly on the eyeball/medial corner junction, slightly recessed behind the corner skin fold
        let car_c = add(project_onto_ball(base_c, center, radius + 0.0012), mul(to_temp, -0.004));
        let out_c = norm(sub(car_c, center));
        let right_c = norm(sub(to_temp, mul(out_c, to_temp[0] * out_c[0] + to_temp[1] * out_c[1] + to_temp[2] * out_c[2])));
        let up_c = norm(cross(out_c, right_c));
        let (rx, ry, rz) = (0.0155f32, 0.0115f32, 0.0090f32); // 1.55 x 1.15 x 0.90 mm organic tear-duct cushion

        let (nu, nv) = (8usize, 5usize);
        let grid = |iu: usize, iv: usize| -> (V3, V3) {
            let phi = (iu as f32 / nu as f32) * std::f32::consts::TAU;
            let th = (iv as f32 / nv as f32) * std::f32::consts::FRAC_PI_2; // front dome hemisphere
            let (cp, sp) = (phi.cos(), phi.sin());
            let (ct, st) = (th.cos(), th.sin());
            let lx = st * cp;
            let ly = st * sp;
            let lz = ct;
            let pos = add(car_c, add(mul(right_c, lx * rx), add(mul(up_c, ly * ry), mul(out_c, lz * rz))));
            let nrm = norm(add(mul(right_c, lx / rx), add(mul(up_c, ly / ry), mul(out_c, lz / rz))));
            (pos, nrm)
        };
        for iv in 0..nv {
            for iu in 0..nu {
                let (p00, n00) = grid(iu, iv);
                let (p10, n10) = grid(iu + 1, iv);
                let (p01, n01) = grid(iu, iv + 1);
                let (p11, n11) = grid(iu + 1, iv + 1);
                let push_tri = |a: (V3, V3), b: (V3, V3), c: (V3, V3), s: &mut Surface| {
                    let fnrm = cross(sub(b.0, a.0), sub(c.0, a.0));
                    let avg = add(add(a.1, b.1), c.1);
                    let flip = fnrm[0] * avg[0] + fnrm[1] * avg[1] + fnrm[2] * avg[2] < 0.0;
                    let (q1, q2) = if flip { (c, b) } else { (b, c) };
                    for (pos, nrm) in [a, q1, q2] {
                        s.pos.push(pos);
                        s.nrm.push(nrm);
                        s.col.push(car_col);
                    }
                };
                if iv > 0 {
                    push_tri((p00, n00), (p10, n10), (p11, n11), &mut caruncle);
                }
                push_tri((p00, n00), (p11, n11), (p01, n01), &mut caruncle);
            }
        }
    }

    vec![caruncle, tear]
}
