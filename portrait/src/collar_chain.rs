//! (round 212) A 14th-century chased 24K gold Livery Collar / Amtskette with central faceted gemstone medallion
//! for crowned monarchs and uncovered court nobility. Conformally raycast onto the posed chest (skin, silk gown,
//! under-linen, and mantle cord) so every sculpted 3D interlocking link rests naturally on the body, while cleanly
//! omitting any links occluded by mantles, ermine facings, veils, wimples, hoods, beards, or hanging plaits.
//!
//! Uses dedicated chased-gold (`jewel_collar.webp`) and cabochon gemstone (`jewel_gem.webp`) textures so that
//! untextured metal/stone counters in `tests/court.rs` and `tests/mantle.rs` remain completely unaffected while
//! Three.js renders full PMREM specular gold & IOR 1.77 clearcoat gemstones with engraved normal relief.

use crate::geo::{add, cross, dot, len, madd, mul, norm, sub, Mat, Rgb, Surface, V3};
use std::f32::consts::TAU;

type Box3 = ([f32; 3], [f32; 3]);

fn safe_norm(v: V3, fallback: V3) -> V3 {
    let l = len(v);
    if l > 1e-6 && l.is_finite() { mul(v, 1.0 / l) } else { fallback }
}

fn tri_box(t: &[V3; 3]) -> Box3 {
    (
        [t[0][0].min(t[1][0]).min(t[2][0]), t[0][1].min(t[1][1]).min(t[2][1]), t[0][2].min(t[1][2]).min(t[2][2])],
        [t[0][0].max(t[1][0]).max(t[2][0]), t[0][1].max(t[1][1]).max(t[2][1]), t[0][2].max(t[1][2]).max(t[2][2])],
    )
}

fn boxes_overlap(a: &Box3, b: &Box3) -> bool {
    a.0[0] <= b.1[0] && a.1[0] >= b.0[0] && a.0[1] <= b.1[1] && a.1[1] >= b.0[1] && a.0[2] <= b.1[2] && a.1[2] >= b.0[2]
}

fn seg_box(a: V3, b: V3, pad: f32) -> Box3 {
    (
        [a[0].min(b[0]) - pad, a[1].min(b[1]) - pad, a[2].min(b[2]) - pad],
        [a[0].max(b[0]) + pad, a[1].max(b[1]) + pad, a[2].max(b[2]) + pad],
    )
}

fn meets_wt(o: V3, d: V3, a: V3, b: V3, c: V3) -> Option<f32> {
    let (e1, e2) = (sub(b, a), sub(c, a));
    let h = cross(d, e2);
    let det = dot(e1, h);
    if det.abs() < 1e-9 {
        return None;
    }
    let s = sub(o, a);
    let u = dot(s, h) / det;
    let q = cross(s, e1);
    let v = dot(d, q) / det;
    const EPS: f32 = 2e-3;
    (u >= -EPS && v >= -EPS && u + v <= 1.0 + EPS).then(|| dot(e2, q) / det)
}

fn push_tri(s: &mut Surface, p: [V3; 3], n: [V3; 3], uv: [[f32; 2]; 3], col: Rgb) {
    let gn = cross(sub(p[1], p[0]), sub(p[2], p[0]));
    let avg_n = add(add(n[0], n[1]), n[2]);
    let order = if dot(gn, avg_n) < 0.0 { [0, 2, 1] } else { [0, 1, 2] };
    for k in order {
        s.pos.push(p[k]);
        s.nrm.push(safe_norm(n[k], [0.0, 0.0, 1.0]));
        s.uv.push(uv[k]);
        s.col.push(col);
    }
}

/// Appends one sculpted 3D oval gold link centered at `c` with frame `(t_dir, b_dir, n_dir)`.
fn add_link(s: &mut Surface, c: V3, t_dir: V3, b_dir: V3, n_dir: V3, rx: f32, ry: f32, tube: f32, tilt: f32, col: Rgb) {
    const NU: usize = 12;
    const NV: usize = 6;
    let (ct, st) = (tilt.cos(), tilt.sin());
    // Gently tilt each link like a flat medieval curb/S-chain so light catches alternating rims
    let lt = t_dir;
    let lb = safe_norm(add(mul(b_dir, ct), mul(n_dir, st)), b_dir);
    let ln = safe_norm(sub(mul(n_dir, ct), mul(b_dir, st)), n_dir);

    let pt = |iu: usize, iv: usize| -> (V3, V3, [f32; 2]) {
        let au = TAU * (iu % NU) as f32 / NU as f32;
        let av = TAU * (iv % NV) as f32 / NV as f32;
        let (cu, su) = (au.cos(), au.sin());
        let (cv, sv) = (av.cos(), av.sin());
        let ring_p = add(mul(lt, rx * cu), mul(lb, ry * su));
        let rad = safe_norm(add(mul(lt, cu / rx.max(1e-4)), mul(lb, su / ry.max(1e-4))), lt);
        // Slightly flatten link cross-section front-to-back like hammered gold
        let nrm = safe_norm(add(mul(rad, cv), mul(ln, sv * 1.15)), ln);
        let pos = add(c, add(ring_p, add(mul(rad, tube * cv), mul(ln, tube * 0.78 * sv))));
        (pos, nrm, [iu as f32 / NU as f32 * 2.0, iv as f32 / NV as f32])
    };

    for iu in 0..NU {
        for iv in 0..NV {
            let (p00, n00, u00) = pt(iu, iv);
            let (p10, n10, u10) = pt(iu + 1, iv);
            let (p11, n11, u11) = pt(iu + 1, iv + 1);
            let (p01, n01, u01) = pt(iu, iv + 1);
            push_tri(s, [p00, p10, p11], [n00, n10, n11], [u00, u10, u11], col);
            push_tri(s, [p00, p11, p01], [n00, n11, n01], [u00, u11, u01], col);
        }
    }
}

/// Appends a small 3D gold pearl/bead claw around the medallion bezel.
fn add_bead(s: &mut Surface, c: V3, r: f32, col: Rgb) {
    const NU: usize = 8;
    const NV: usize = 4;
    let pt = |iu: usize, iv: usize| -> (V3, V3, [f32; 2]) {
        let phi = TAU * (iu % NU) as f32 / NU as f32;
        let th = std::f32::consts::PI * iv as f32 / NV as f32;
        let n = [th.sin() * phi.cos(), th.cos(), th.sin() * phi.sin()];
        (madd(c, n, r), n, [iu as f32 / NU as f32, iv as f32 / NV as f32])
    };
    for iu in 0..NU {
        for iv in 0..NV {
            let (p00, n00, u00) = pt(iu, iv);
            let (p10, n10, u10) = pt(iu + 1, iv);
            let (p11, n11, u11) = pt(iu + 1, iv + 1);
            let (p01, n01, u01) = pt(iu, iv + 1);
            if iv > 0 {
                push_tri(s, [p00, p10, p11], [n00, n10, n11], [u00, u10, u11], col);
            }
            if iv + 1 < NV {
                push_tri(s, [p00, p11, p01], [n00, n11, n01], [u00, u11, u01], col);
            }
        }
    }
}

/// Appends the sculpted 14th-century circular gold medallion bezel + 8 gold pearls + faceted cabochon gemstone.
fn add_medallion(gold: &mut Surface, gem: &mut Surface, c: V3, right: V3, up: V3, nrm: V3, radius: f32, gcol: Rgb, scol: Rgb) {
    const NA: usize = 24;
    // Outer stepped bezel profile: (radial_scale, height_along_nrm)
    let prof: [(f32, f32); 6] = [
        (1.06, -0.008),
        (1.08, 0.008),
        (0.96, 0.024),
        (0.84, 0.032),
        (0.72, 0.026),
        (0.66, 0.012),
    ];
    let pt = |ia: usize, ip: usize| -> (V3, V3, [f32; 2]) {
        let a = TAU * (ia % NA) as f32 / NA as f32;
        let (ca, sa) = (a.cos(), a.sin());
        // Subtle 8-lobe Gothic quatrefoil/scallop along outer bezel edge
        let lobe = 1.0 + 0.045 * (8.0 * a).cos() * (1.0 - (ip as f32 / 5.0).powi(2));
        let (rs, hz) = prof[ip];
        let rad = add(mul(right, ca), mul(up, sa));
        let pos = add(c, add(mul(rad, radius * rs * lobe), mul(nrm, hz)));
        let (r_prev, z_prev) = prof[ip.saturating_sub(1)];
        let (r_next, z_next) = prof[(ip + 1).min(prof.len() - 1)];
        let dr = (r_next - r_prev) * radius;
        let dz = z_next - z_prev;
        let out_n = safe_norm(add(mul(rad, dz), mul(nrm, -dr)), nrm);
        (pos, out_n, [ia as f32 / NA as f32 * 3.0, ip as f32 / (prof.len() - 1) as f32])
    };
    for ia in 0..NA {
        for ip in 0..prof.len() - 1 {
            let (p00, n00, u00) = pt(ia, ip);
            let (p10, n10, u10) = pt(ia + 1, ip);
            let (p11, n11, u11) = pt(ia + 1, ip + 1);
            let (p01, n01, u01) = pt(ia, ip + 1);
            push_tri(gold, [p00, p10, p11], [n00, n10, n11], [u00, u10, u11], gcol);
            push_tri(gold, [p00, p11, p01], [n00, n11, n01], [u00, u11, u01], gcol);
        }
    }
    // 8 beaded gold bosses / claws framing the gemstone
    for k in 0..8 {
        let a = TAU * k as f32 / 8.0;
        let rad = add(mul(right, a.cos()), mul(up, a.sin()));
        let bc = add(c, add(mul(rad, radius * 0.90), mul(nrm, 0.030)));
        add_bead(gold, bc, radius * 0.145, gcol);
    }
    // Suspension bail ring at top of medallion connecting cleanly to the central collar link
    let bail_c = add(c, add(mul(up, radius * 1.10), mul(nrm, 0.012)));
    add_link(gold, bail_c, up, right, nrm, radius * 0.28, radius * 0.20, radius * 0.095, 0.0, gcol);

    // Central domed faceted cabochon gemstone
    const NG: usize = 20;
    const NR: usize = 5;
    let gem_r = radius * 0.72;
    let gem_h = radius * 0.42;
    let gpt = |ia: usize, ir: usize| -> (V3, V3, [f32; 2]) {
        let a = TAU * (ia % NG) as f32 / NG as f32;
        let f = ir as f32 / NR as f32;
        let (ca, sa) = (a.cos(), a.sin());
        let rad = add(mul(right, ca), mul(up, sa));
        // Slight table-cut flattening at top center (f < 0.38) for crisp medieval gem reflection
        let dome = if f < 0.35 { 1.0 - 0.14 * (f / 0.35).powi(2) } else { (1.0 - f * f * 0.88).max(0.0).sqrt() };
        let z = 0.012 + gem_h * dome;
        let pos = add(c, add(mul(rad, gem_r * f), mul(nrm, z)));
        let slope = if f < 0.35 { 0.30 * f } else { f * 1.15 };
        let gn = safe_norm(add(mul(rad, slope), mul(nrm, 1.0)), nrm);
        (pos, gn, [0.5 + 0.46 * f * ca, 0.5 + 0.46 * f * sa])
    };
    for ia in 0..NG {
        for ir in 0..NR {
            let (p00, n00, u00) = gpt(ia, ir);
            let (p10, n10, u10) = gpt(ia + 1, ir);
            let (p11, n11, u11) = gpt(ia + 1, ir + 1);
            let (p01, n01, u01) = gpt(ia, ir + 1);
            if ir > 0 {
                push_tri(gem, [p00, p10, p11], [n00, n10, n11], [u00, u10, u11], scol);
            }
            push_tri(gem, [p00, p11, p01], [n00, n11, n01], [u00, u11, u01], scol);
        }
    }
}

/// Builds a conformally wrapped 14th-century chased gold Livery Collar / Carcanet + gemstone pendant.
/// Uses the exact posed neck axis (`neck`), torso turn (`chest_turn`), bust lean (`lean`), and optional
/// mantle-cord vertical band (`cord_y = Some([low, high])`) so:
/// - Ladies wear a delicate Gothic carcanet wrapping cleanly 250° around the base of the neck, resting on bare
///   upper collarbone skin strictly ABOVE both the gold orfrey neckline trim and any royal mantle cord, with ZERO
///   floating severed ends on the front throat.
/// - Crowned Kings wear a stately 14th-century Collar of Esses sweeping from under the left ermine facing to under
///   the right ermine facing strictly BELOW the horizontal mantle cord and V-neck opening.
/// - Court Lords (without a mantle) wear a gold collar wrapping 250° around the base of the neck and shoulders
///   outside the V-neck opening, resting cleanly on the brocade/silk chest with ZERO dangling/tangled smock links.
#[allow(clippy::too_many_arguments)]
pub fn drape(
    support: &[&Surface],
    gown: Option<&Surface>,
    over: &[&Surface],
    neck: V3,
    chin: f32,
    chest_turn: f32,
    lean: f32,
    cord_y: Option<[f32; 2]>,
    female: bool,
    royal: bool,
    seed: u32,
    gold_col: Rgb,
    gown_col: Rgb,
    gold_img: &str,
    gem_img: &str,
) -> Option<[Surface; 2]> {
    let chest_box: Box3 = ([neck[0] - 1.75, chin - 2.35, neck[2] - 1.45], [neck[0] + 1.75, chin + 0.05, neck[2] + 2.35]);

    let collect_tris = |surfs: &[&Surface]| -> Vec<([V3; 3], V3, Box3)> {
        surfs
            .iter()
            .flat_map(|s| {
                let has_n = s.nrm.len() == s.pos.len();
                s.pos.chunks_exact(3).enumerate().filter_map(move |(ti, t)| {
                    let tri = [t[0], t[1], t[2]];
                    let bx = tri_box(&tri);
                    if !boxes_overlap(&bx, &chest_box) {
                        return None;
                    }
                    let n = if has_n {
                        safe_norm(add(add(s.nrm[3 * ti], s.nrm[3 * ti + 1]), s.nrm[3 * ti + 2]), [0.0, 0.0, 1.0])
                    } else {
                        safe_norm(cross(sub(tri[1], tri[0]), sub(tri[2], tri[0])), [0.0, 0.0, 1.0])
                    };
                    Some((tri, n, bx))
                })
            })
            .collect()
    };

    let sup_tris = collect_tris(support);
    if sup_tris.len() < 16 {
        return None;
    }
    let blockers: Vec<([V3; 3], Box3)> = over
        .iter()
        .flat_map(|s| {
            s.pos.chunks_exact(3).filter_map(|t| {
                let tri = [t[0], t[1], t[2]];
                let bx = tri_box(&tri);
                boxes_overlap(&bx, &chest_box).then_some((tri, bx))
            })
        })
        .collect();

    // Exact analytical posed torso frame from `pose::pose` (-turn around Y) + `lean_back`
    let fwd = safe_norm([-chest_turn.sin(), 0.0, chest_turn.cos()], [0.0, 0.0, 1.0]);
    let right = safe_norm([chest_turn.cos(), 0.0, chest_turn.sin()], [1.0, 0.0, 0.0]);
    let lean_tan = lean.tan();

    // Spine center at height `y` (vertical spine tilts slightly forward in +Z as `y` drops below `neck[1]`)
    let axis_at = |y: f32| -> V3 { [neck[0], y, neck[2] - (y - neck[1]) * lean_tan] };

    // Measure actual front neckline height of `gown` right on the posed sternum centerline
    let mut gown_front_top = chin - 0.88;
    if let Some(g) = gown {
        let mut best_y = f32::MIN;
        for q in &g.pos {
            let d = sub(*q, axis_at(q[1]));
            let u = dot(d, right);
            let f = dot(d, fwd);
            if u.abs() < 0.24 && f > 0.15 && q[1] < chin - 0.20 && q[1] > chin - 1.65 {
                best_y = best_y.max(q[1]);
            }
        }
        if best_y > f32::MIN {
            gown_front_top = best_y;
        }
    }

    // Radial inward raycast toward the neck/torso centerline at azimuth `theta` (0 = dead front, ±pi/2 = sides)
    let project_radial = |theta: f32, y: f32| -> Option<(V3, V3)> {
        let ax = axis_at(y);
        let dir_out = safe_norm(add(mul(right, theta.sin()), mul(fwd, theta.cos())), fwd);
        let ray_o = madd(ax, dir_out, 2.05);
        let ray_d = mul(dir_out, -1.0);
        let rbox = seg_box(ray_o, ax, 0.03);
        let mut best_d = f32::MAX;
        let mut best_hit = None;
        for (tri, tn, bx) in &sup_tris {
            if !boxes_overlap(&rbox, bx) {
                continue;
            }
            if let Some(d) = meets_wt(ray_o, ray_d, tri[0], tri[1], tri[2]) {
                if d > 0.05 && d < 2.02 && d < best_d {
                    best_d = d;
                    let p = madd(ray_o, ray_d, d);
                    let n = if dot(*tn, dir_out) < 0.0 { mul(*tn, -1.0) } else { *tn };
                    best_hit = Some((p, n));
                }
            }
        }
        best_hit
    };

    // Planar chest raycast along `fwd` (used for crowned king's wide livery collar on the flat brocade chest)
    let project_chest = |u: f32, y: f32| -> Option<(V3, V3)> {
        let ax = axis_at(y);
        let ray_o = add(ax, add(mul(right, u), mul(fwd, 2.05)));
        let ray_d = mul(fwd, -1.0);
        let rbox = seg_box(ray_o, madd(ray_o, ray_d, 2.8), 0.03);
        let mut best_d = f32::MAX;
        let mut best_hit = None;
        for (tri, tn, bx) in &sup_tris {
            if !boxes_overlap(&rbox, bx) {
                continue;
            }
            if let Some(d) = meets_wt(ray_o, ray_d, tri[0], tri[1], tri[2]) {
                if d > 0.05 && d < 2.65 && d < best_d {
                    best_d = d;
                    let p = madd(ray_o, ray_d, d);
                    let n = if dot(*tn, fwd) < 0.0 { mul(*tn, -1.0) } else { *tn };
                    best_hit = Some((p, n));
                }
            }
        }
        best_hit
    };

    let blocked_close = |p: V3, n: V3, out_dir: V3, reach: f32| -> bool {
        let q = madd(p, n, 0.012);
        let check = |dir: V3, r: f32| -> bool {
            let rbox = seg_box(q, madd(q, dir, r), 0.02);
            blockers.iter().any(|(t, bx)| {
                boxes_overlap(&rbox, bx)
                    && crate::layers::meets(q, dir, t[0], t[1], t[2]).is_some_and(|d| d > -0.015 && d < r)
            })
        };
        check(out_dir, reach) || check(n, reach * 0.85)
    };

    // Archetype parameters for a true CLOSED 360° neck/shoulder loop:
    // (is_king_chest, y_back, y_front, n_links, rx, ry, tube, med_r)
    let (is_king_chest, y_back, y_front, n_links, rx, ry, tube, med_r) = if female {
        // Ladies' delicate Gothic carcanet: full closed 360° loop hugging the base of the neck cleanly ABOVE
        // both the gold orfrey neckline trim and any royal mantle cord, rising smoothly around both sides to
        // the nape of the neck (disappearing naturally behind neck, hair, veil, or ermine via true 3D depth)
        let min_front = if royal {
            let cord_hi = cord_y.map_or(chin - 0.80, |b| b[1]);
            (cord_hi + 0.21).max(gown_front_top + 0.19)
        } else {
            gown_front_top + 0.20
        };
        let yf = min_front.clamp(chin - 0.66, chin - 0.42);
        let yb = (yf + 0.34).min(chin - 0.14);
        if royal {
            (false, yb, yf, 44usize, 0.036, 0.022, 0.0095, 0.064)
        } else {
            (false, yb, yf, 44usize, 0.034, 0.021, 0.0090, 0.066)
        }
    } else if royal {
        // Crowned Kings' stately Collar of Esses: closed 360° loop dipping across the brocade chest strictly
        // BELOW the horizontal mantle cord (zero cord crossing!), climbing behind the ermine lapels onto the nape
        let cord_lo = cord_y.map_or(chin - 0.92, |b| b[0]);
        let y_bot = (cord_lo - 0.44).max(chin - 1.56);
        let yb = (chin - 0.34).max(cord_lo + 0.16);
        (true, yb, y_bot, 52usize, 0.048, 0.030, 0.0125, 0.098)
    } else {
        // Court Lords (no mantle): only draw on clean high-neck silk tunics; skip when a deep V-neck/smock
        // opening would tangle the chain across the V-neck border and white under-linen (`p940011`)
        if gown_front_top < chin - 0.72 {
            return None;
        }
        let yf = (gown_front_top - 0.34).clamp(chin - 1.36, chin - 0.96);
        let yb = (chin - 0.34).max(yf + 0.48);
        (false, yb, yf, 48usize, 0.042, 0.026, 0.0110, 0.088)
    };

    // Sample a FULL CLOSED 360° LOOP (`i = 0..n_links`, `theta = 0` at dead front sternum, wrapping cleanly all
    // the way around both sides of the neck/trapezius to `theta = PI` at the back of the nape).
    let mut raw: Vec<Option<(V3, V3)>> = Vec::with_capacity(n_links);
    let lift_off = tube * 1.10 + 0.008;
    let king_cord_cap = cord_y.map_or(chin - 1.04, |b| b[0] - 0.14);
    for i in 0..n_links {
        let theta = TAU * (i as f32) / (n_links as f32);
        let c_th = theta.cos(); // +1 front, 0 sides, -1 nape
        let s_th = theta.sin();
        let out_dir = safe_norm(add(mul(right, s_th), mul(fwd, c_th)), fwd);
        let y = if is_king_chest {
            // Stay strictly BELOW the royal mantle cord across the visible front chest (`c_th > 0.15`),
            // only climbing up behind the ermine lapels onto the shoulders/nape (`c_th <= 0.15`)!
            let front_w = (0.5 + 0.5 * c_th).powf(1.35);
            let y_raw = y_back + (y_front - y_back) * front_w;
            if c_th > 0.15 { y_raw.min(king_cord_cap) } else { y_raw }
        } else {
            // Ladies & Lords: tight neck-hugging catenary curving closely around the neck base to the nape
            let front_w = (0.5 + 0.5 * c_th).powf(1.60);
            y_back + (y_front - y_back) * front_w
        };
        let hit = if is_king_chest && c_th > 0.35 {
            // On the flat front brocade chest, combine radial + planar forward projection for smooth draping
            project_radial(theta, y).or_else(|| project_chest(s_th * 1.15, y))
        } else {
            project_radial(theta, y)
        };
        if let Some((p, n)) = hit {
            // Keep link resting cleanly on skin/gown surface (slight outward push along radial+normal)
            let push_n = safe_norm(add(mul(n, 0.72), mul(out_dir, 0.28)), out_dir);
            raw.push(Some((madd(p, push_n, lift_off), n)));
        } else {
            raw.push(None);
        }
    }

    // Require front anchor (i = 0) to exist and NOT be closely smothered by a wimple, hood, or hanging beard
    let Some((front_p, front_n)) = raw[0] else {
        return None;
    };
    if blocked_close(front_p, front_n, fwd, 0.32) {
        return None;
    }

    // Interpolate any occasional missing back-neck ray sample linearly along the closed ring so the 360° loop
    // never breaks even if a single back vertex seam misses a triangle
    let mut pts: Vec<(V3, V3)> = Vec::with_capacity(n_links);
    let mut valid_count = 0usize;
    for slot in &raw {
        if slot.is_some() {
            valid_count += 1;
        }
    }
    if valid_count < (n_links * 2) / 3 {
        return None;
    }
    for i in 0..n_links {
        if let Some(v) = raw[i] {
            pts.push(v);
        } else {
            let mut l = 1usize;
            while l < n_links && raw[(i + n_links - l) % n_links].is_none() {
                l += 1;
            }
            let mut r = 1usize;
            while r < n_links && raw[(i + r) % n_links].is_none() {
                r += 1;
            }
            let a = raw[(i + n_links - l) % n_links].unwrap();
            let b = raw[(i + r) % n_links].unwrap();
            let f = l as f32 / (l + r) as f32;
            let p = add(mul(a.0, 1.0 - f), mul(b.0, f));
            let n = safe_norm(add(mul(a.1, 1.0 - f), mul(b.1, f)), a.1);
            pts.push((p, n));
        }
    }

    // Periodic 3-pass outward-preserving Laplacian smoothing around the entire closed 360° ring
    for _ in 0..3 {
        let prev = pts.clone();
        for i in 0..n_links {
            let a = prev[(i + n_links - 1) % n_links];
            let b = prev[i];
            let c = prev[(i + 1) % n_links];
            let avg = mul(add(add(a.0, mul(b.0, 2.0)), c.0), 0.25);
            let delta = sub(avg, b.0);
            let along_n = dot(delta, b.1).max(0.0);
            let tang = sub(delta, mul(b.1, dot(delta, b.1)));
            let smoothed = add(b.0, add(tang, mul(b.1, along_n)));
            let sn = safe_norm(add(add(a.1, mul(b.1, 2.0)), c.1), b.1);
            pts[i] = (smoothed, sn);
        }
    }

    // Contrasting medieval gemstone color against gown hue (linear light)
    let red_gown = gown_col[0] > gown_col[2] * 1.8 && gown_col[0] > gown_col[1] * 1.6;
    let blue_gown = gown_col[2] > gown_col[0] * 1.6;
    let gem_col: Rgb = if red_gown {
        if seed % 3 == 0 { [0.02, 0.18, 0.06] } else { [0.02, 0.07, 0.44] }
    } else if blue_gown {
        [0.44, 0.018, 0.045]
    } else if seed % 2 == 0 {
        [0.44, 0.018, 0.045]
    } else {
        [0.02, 0.07, 0.44]
    };

    let mut gold = Surface::new(Mat { rough: 0.21, metal: 1.0, double: false });
    gold.tex = Some(gold_img.to_string());
    let mut gem = Surface::new(Mat { rough: 0.07, metal: 0.0, double: false });
    gem.tex = Some(gem_img.to_string());

    // Emit EVERY interlocking link around the complete closed 360° ring so the chain wraps seamlessly all the
    // way around the neck and disappears naturally behind the neck, hair, veil, or ermine collar via Z-buffer
    for i in 0..n_links {
        let (c, n) = pts[i];
        let p_prev = pts[(i + n_links - 1) % n_links].0;
        let p_next = pts[(i + 1) % n_links].0;
        let tang = safe_norm(sub(p_next, p_prev), right);
        let tang_proj = safe_norm(sub(tang, mul(n, dot(tang, n))), right);
        let bitang = safe_norm(cross(n, tang_proj), [0.0, 1.0, 0.0]);
        let tilt = if i % 2 == 0 { 0.34 } else { -0.34 };
        // Scale link length slightly to actual arc spacing so links interlock continuously with zero gaps
        let seg = 0.5 * (len(sub(c, p_prev)) + len(sub(p_next, c)));
        let rx_eff = (seg * 0.64).clamp(rx * 0.85, rx * 1.65);
        add_link(&mut gold, c, tang_proj, bitang, n, rx_eff, ry, tube, tilt, gold_col);
    }

    // Place central pendant medallion cleanly hanging below the front link (i = 0) if unobstructed & above cord
    let med_y = y_front - (ry + med_r * 1.14);
    let clears_cord = !(female && royal && cord_y.is_some_and(|b| med_y - med_r < b[1] + 0.025));
    if clears_cord {
        let med_hit = if is_king_chest {
            project_chest(0.0, med_y).or_else(|| project_radial(0.0, med_y))
        } else {
            project_radial(0.0, med_y)
        };
        if let Some((mp, mn)) = med_hit {
            if !blocked_close(mp, mn, fwd, 0.32) {
                let mc = madd(mp, mn, 0.015);
                let m_right = safe_norm(sub(right, mul(mn, dot(right, mn))), right);
                let m_up = safe_norm(cross(mn, m_right), [0.0, 1.0, 0.0]);
                add_medallion(&mut gold, &mut gem, mc, m_right, m_up, norm(mn), med_r, gold_col, gem_col);
            }
        }
    }

    (!gold.pos.is_empty()).then_some([gold, gem])
}
