//! (round 196, refined round 198) An embroidered medieval tablet-woven 24K gold neckline trim (orfrey / aurifrisium)
//! along the neckline opening of Court and Royal gowns. Locates welded neckline hem chains (`|uv.v| <= 0.05`),
//! builds a twist-free surface-normal frame, conformally projects a sleek 1.8 cm ribbon strictly onto hit gown cloth
//! triangles (with AABB pre-filtering, self-intersection/corner culling, and minimum visible run length), and omits
//! spans covered by mantles, hoods, veils, or wimples.

use crate::facing::corners;
use crate::geo::{add, cross, dot, len, lerp, madd, mix, mul, norm, sub, Rgb, Surface, V3};
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};

/// Width of the embroidered border inward from the neckline rim (base units: 0.1 = 1 cm).
const BREADTH: f32 = 0.18;
const LIFT_RIM: f32 = 0.036;
const LIFT_BODY: f32 = 0.030;
const EDGE_DROP: f32 = 0.006;
const EVEN: usize = 3;
const ACROSS: usize = 5;
/// Texture repeats per 10 cm along the neckline.
const U_PER_UNIT: f32 = 1.25;
/// Minimum contiguous visible columns along a chain so tiny stray fragments under hoods/veils never appear.
const MIN_RUN: usize = 5;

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

fn ray_hits_box(o: V3, d: V3, t_max: f32, bx: &Box3) -> bool {
    let e = madd(o, d, t_max);
    let rb = seg_box(o, e, 0.02);
    boxes_overlap(&rb, bx)
}

/// Finds welded neckline seam chains on `gown` and averages outward cloth normals at each welded vertex.
fn neckline_chains(gown: &Surface, of: &[usize], at: &[V3]) -> (Vec<(Vec<usize>, bool)>, Vec<V3>, Vec<bool>) {
    let n_v = at.len();
    let mut on_hem = vec![false; n_v];
    let mut on_cloth = vec![false; n_v];
    let mut vnrm = vec![[0f32; 3]; n_v];
    let mut cloth_edges: Vec<(usize, usize)> = Vec::new();
    let has_uv = gown.uv.len() == gown.pos.len();
    let has_nrm = gown.nrm.len() == gown.pos.len();
    let mut tri_is_hem = vec![false; of.len() / 3];
    for t in 0..of.len() / 3 {
        let base = 3 * t;
        let is_hem = has_uv && (0..3).all(|k| gown.uv[base + k][1].abs() <= 0.05);
        tri_is_hem[t] = is_hem;
        for k in 0..3 {
            let v = of[base + k];
            if is_hem {
                on_hem[v] = true;
            } else {
                on_cloth[v] = true;
                if has_nrm {
                    vnrm[v] = add(vnrm[v], gown.nrm[base + k]);
                }
            }
        }
        if !is_hem {
            for k in 0..3 {
                let (a, b) = (of[base + k], of[base + (k + 1) % 3]);
                cloth_edges.push((a.min(b), a.max(b)));
            }
        }
    }
    let seam: Vec<bool> = (0..n_v).map(|v| on_hem[v] && on_cloth[v]).collect();
    let mut seen_e: HashMap<(usize, usize), bool> = HashMap::new();
    let mut next: Vec<Vec<usize>> = vec![Vec::new(); n_v];
    for &(a, b) in &cloth_edges {
        if seam[a] && seam[b] && seen_e.insert((a, b), true).is_none() {
            next[a].push(b);
            next[b].push(a);
        }
    }
    let mut seen = vec![false; n_v];
    let mut chains: Vec<(Vec<usize>, bool)> = Vec::new();
    let ends: Vec<usize> = (0..n_v).filter(|&v| next[v].len() == 1).collect();
    let rest: Vec<usize> = (0..n_v).filter(|&v| next[v].len() > 1).collect();
    for s in ends.into_iter().chain(rest) {
        if seen[s] {
            continue;
        }
        let mut walk = vec![s];
        seen[s] = true;
        while let Some(&v) = next[walk[walk.len() - 1]].iter().find(|&&v| !seen[v]) {
            seen[v] = true;
            walk.push(v);
        }
        if walk.len() < 6 {
            continue;
        }
        let closed = next[walk[walk.len() - 1]].contains(&s);
        chains.push((walk, closed));
    }
    let vnormals: Vec<V3> = vnrm.into_iter().map(|n| safe_norm(n, [0.0, 0.0, 1.0])).collect();
    let chains = if chains.iter().any(|c| !c.1) {
        stitch_shoulder_gaps(chains, &cloth_edges, at, &vnormals)
    } else {
        chains
    };
    (chains, vnormals, tri_is_hem)
}

#[derive(Copy, Clone)]
struct HeapStep {
    cost: f32,
    v: usize,
}
impl PartialEq for HeapStep {
    fn eq(&self, other: &Self) -> bool {
        self.cost == other.cost && self.v == other.v
    }
}
impl Eq for HeapStep {}
impl Ord for HeapStep {
    fn cmp(&self, other: &Self) -> Ordering {
        other.cost.total_cmp(&self.cost).then_with(|| self.v.cmp(&other.v))
    }
}
impl PartialOrd for HeapStep {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// Finds a ridge-hugging path along cloth edges strictly inside the local shoulder-gap box between `start` and `goal`
/// (such as the wide boat-neck shoulder corners on `cloth_kirtle_court` where `HEMX=1.6` skipped the hem roll).
fn bridge_rim_path(start: usize, goal: usize, cloth_edges: &[(usize, usize)], at: &[V3], vnormals: &[V3]) -> Option<Vec<usize>> {
    let pa = at[start];
    let pb = at[goal];
    let chord = sub(pb, pa);
    let chord_len = len(chord);
    if chord_len < 1e-4 || chord_len > 0.80 {
        return None;
    }
    let pad = 0.24;
    let lo = [pa[0].min(pb[0]) - pad, pa[1].min(pb[1]) - 0.14, pa[2].min(pb[2]) - pad];
    let hi = [pa[0].max(pb[0]) + pad, pa[1].max(pb[1]) + 0.18, pa[2].max(pb[2]) + pad];
    let in_box = |q: V3| q[0] >= lo[0] && q[0] <= hi[0] && q[1] >= lo[1] && q[1] <= hi[1] && q[2] >= lo[2] && q[2] <= hi[2];
    let mut local_adj: HashMap<usize, Vec<usize>> = HashMap::new();
    for &(a, b) in cloth_edges {
        if in_box(at[a]) && in_box(at[b]) {
            local_adj.entry(a).or_default().push(b);
            local_adj.entry(b).or_default().push(a);
        }
    }
    let y_crest = pa[1].max(pb[1]) + 0.04;
    let mut dist_map: HashMap<usize, f32> = HashMap::new();
    let mut prev_map: HashMap<usize, usize> = HashMap::new();
    let mut heap = BinaryHeap::new();
    dist_map.insert(start, 0.0);
    heap.push(HeapStep { cost: 0.0, v: start });
    while let Some(HeapStep { cost, v }) = heap.pop() {
        if v == goal {
            let mut path = Vec::new();
            let mut cur = goal;
            while cur != start {
                path.push(cur);
                cur = *prev_map.get(&cur)?;
            }
            path.reverse();
            // Return strictly interior vertices (excluding `start` and `goal`)
            path.pop();
            return Some(path);
        }
        if cost > dist_map.get(&v).copied().unwrap_or(f32::MAX) + 1e-6 {
            continue;
        }
        let Some(nbs) = local_adj.get(&v) else { continue };
        for &nb in nbs {
            let q = at[nb];
            let step_l = len(sub(q, at[v]));
            if step_l < 1e-6 {
                continue;
            }
            let off_chord = seg_dist(q, pa, pb);
            // Strongly prefer vertices right on the top shoulder neckline lip (`y` near `y_crest`, upward/outward normal)
            let drop = (y_crest - q[1]).max(0.0);
            let inward = if vnormals[nb][1] < -0.25 { 1.6 } else { 0.0 };
            let w = step_l * (1.0 + 18.0 * drop + 2.5 * off_chord + inward);
            let nc = cost + w;
            if nc < dist_map.get(&nb).copied().unwrap_or(f32::MAX) {
                dist_map.insert(nb, nc);
                prev_map.insert(nb, v);
                heap.push(HeapStep { cost: nc, v: nb });
            }
        }
    }
    None
}

/// Stitches open neckline chains across unhemmed boat-neck shoulder gaps so the embroidered orfrey runs
/// continuously all the way around both shoulders without abrupt cutoffs or open-end kinks.
fn stitch_shoulder_gaps(
    mut chains: Vec<(Vec<usize>, bool)>,
    cloth_edges: &[(usize, usize)],
    at: &[V3],
    vnormals: &[V3],
) -> Vec<(Vec<usize>, bool)> {
    // 1. Merge pairs of open chains whose endpoints face each other across a shoulder hem gap
    loop {
        let mut best: Option<(usize, usize, bool, bool, f32)> = None;
        for i in 0..chains.len() {
            if chains[i].1 {
                continue;
            }
            for j in (i + 1)..chains.len() {
                if chains[j].1 {
                    continue;
                }
                let a_ends = [(false, chains[i].0[0]), (true, *chains[i].0.last().unwrap())];
                let b_ends = [(false, chains[j].0[0]), (true, *chains[j].0.last().unwrap())];
                for &(a_back, av) in &a_ends {
                    for &(b_back, bv) in &b_ends {
                        let d = len(sub(at[av], at[bv]));
                        let dy = (at[av][1] - at[bv][1]).abs();
                        if d < 0.72 && dy < 0.24 && best.is_none_or(|b| d < b.4) {
                            best = Some((i, j, a_back, b_back, d));
                        }
                    }
                }
            }
        }
        let Some((i, j, a_back, b_back, _)) = best else { break };
        let av = if a_back { *chains[i].0.last().unwrap() } else { chains[i].0[0] };
        let bv = if b_back { *chains[j].0.last().unwrap() } else { chains[j].0[0] };
        let Some(bridge) = bridge_rim_path(av, bv, cloth_edges, at, vnormals) else { break };
        let (mut cj, _) = chains.remove(j);
        let ci = &mut chains[i].0;
        if !a_back {
            ci.reverse();
        }
        if b_back {
            cj.reverse();
        }
        ci.extend(bridge);
        ci.extend(cj);
    }
    // 2. Close any remaining open chain whose two ends face each other across the second shoulder gap
    for (chain, closed) in &mut chains {
        if *closed || chain.len() < 8 {
            continue;
        }
        let a = *chain.last().unwrap();
        let b = chain[0];
        let d = len(sub(at[a], at[b]));
        let dy = (at[a][1] - at[b][1]).abs();
        if d < 0.72 && dy < 0.24 {
            if let Some(bridge) = bridge_rim_path(a, b, cloth_edges, at, vnormals) {
                chain.extend(bridge);
                *closed = true;
            }
        }
    }
    chains
}

/// Builds a conformally fitted 24K embroidered gold neckline border strip on `gown`, drawn with `image`
/// (`cloth_orfrey_figured`) over a deep rich ground that contrasts against both dark silk and gold brocade.
pub fn trim(gown: &Surface, over: &[&Surface], image: &str, dye: Rgb) -> Option<Surface> {
    let (of, at) = corners(gown);
    if at.len() < 12 {
        return None;
    }
    let middle = mul(at.iter().fold([0f32; 3], |a, q| add(a, *q)), 1.0 / at.len() as f32);
    let (chains, vnormals, tri_is_hem) = neckline_chains(gown, &of, &at);
    if chains.is_empty() {
        return None;
    }

    // Global neckline AABB to prune blocker triangles up front (10-30x faster in WASM & tests)
    let (mut n_lo, mut n_hi) = ([f32::MAX; 3], [f32::MIN; 3]);
    for (edge, _) in &chains {
        for &v in edge {
            for a in 0..3 {
                n_lo[a] = n_lo[a].min(at[v][a]);
                n_hi[a] = n_hi[a].max(at[v][a]);
            }
        }
    }
    let pad = BREADTH + 1.25;
    let neck_box: Box3 = ([n_lo[0] - pad, n_lo[1] - pad, n_lo[2] - pad], [n_hi[0] + pad, n_hi[1] + pad, n_hi[2] + pad]);
    let blockers: Vec<([V3; 3], Box3)> = over
        .iter()
        .flat_map(|s| {
            s.pos.chunks_exact(3).filter_map(|t| {
                let tri = [t[0], t[1], t[2]];
                let bx = tri_box(&tri);
                boxes_overlap(&bx, &neck_box).then_some((tri, bx))
            })
        })
        .collect();
    let covered = |q: V3, nrm: V3| -> bool {
        let up_ray = safe_norm(add(nrm, [0.0, 0.35, 0.0]), nrm);
        let hit_ray = |dir: V3, reach: f32| -> bool {
            blockers.iter().any(|(t, bx)| {
                ray_hits_box(q, dir, reach, bx)
                    && crate::layers::meets(q, dir, t[0], t[1], t[2]).is_some_and(|d| d > -0.02 && d < reach)
            })
        };
        hit_ray(nrm, 1.15) || hit_ray(up_ray, 0.85)
    };

    // Deep, saturated contrasting trim ground so the gold orfrey stands out even on bright gold brocade
    let lum = 0.2126 * dye[0] + 0.7152 * dye[1] + 0.0722 * dye[2];
    let ground_col = if lum > 0.22 {
        // On pale/bright silk or brocade, deepen strongly into rich medieval wine/umber velvet
        [0.24_f32.min(dye[0] * 0.42), 0.10_f32.min(dye[1] * 0.26), 0.10_f32.min(dye[2] * 0.28)]
    } else {
        // On deep jewel silk (navy, plum, crimson, forest), preserve saturated deep dye
        [dye[0] * 0.62 + 0.02, dye[1] * 0.56 + 0.015, dye[2] * 0.56 + 0.015]
    };

    let mut s = Surface::new(gown.mat);
    s.tex = Some(image.to_string());

    for (edge, closed) in chains {
        let n = edge.len();
        let step = |i: usize, by: isize| -> usize {
            if closed {
                (i as isize + by).rem_euclid(n as isize) as usize
            } else {
                (i as isize + by).clamp(0, n as isize - 1) as usize
            }
        };
        let mut way: Vec<V3> = edge.iter().map(|&v| at[v]).collect();
        let mut out_v: Vec<V3> = edge
            .iter()
            .map(|&v| {
                let vn = vnormals[v];
                if dot(vn, sub(at[v], middle)) < 0.0 { mul(vn, -1.0) } else { vn }
            })
            .collect();
        let (mut c_lo, mut c_hi) = ([f32::MAX; 3], [f32::MIN; 3]);
        for p in &way {
            for a in 0..3 {
                c_lo[a] = c_lo[a].min(p[a]);
                c_hi[a] = c_hi[a].max(p[a]);
            }
        }
        let c_pad = 2.4 * BREADTH;
        let chain_box: Box3 = ([c_lo[0] - c_pad, c_lo[1] - c_pad, c_lo[2] - c_pad], [c_hi[0] + c_pad, c_hi[1] + c_pad, c_hi[2] + c_pad]);

        let pieces: Vec<(V3, V3)> = (0..if closed { n } else { n - 1 }).map(|i| (way[i], way[step(i, 1)])).collect();
        let in_box = |q: V3| -> bool {
            q[0] >= chain_box.0[0] && q[0] <= chain_box.1[0] && q[1] >= chain_box.0[1] && q[1] <= chain_box.1[1] && q[2] >= chain_box.0[2] && q[2] <= chain_box.1[2]
        };
        let far: Vec<f32> = at
            .iter()
            .map(|q| {
                if !in_box(*q) {
                    f32::MAX
                } else {
                    pieces.iter().map(|&(a, b)| seg_dist(*q, a, b)).fold(f32::MAX, f32::min)
                }
            })
            .collect();
        let rim: Vec<usize> = (0..at.len()).filter(|&v| (0.35 * BREADTH..2.1 * BREADTH).contains(&far[v])).collect();
        let mut lie: Vec<V3> = way
            .iter()
            .map(|&p| {
                let near: Vec<V3> = rim.iter().map(|&v| sub(at[v], p)).filter(|d| len(*d) < 2.4 * BREADTH).collect();
                if near.is_empty() {
                    [0.0, -1.0, 0.0]
                } else {
                    mul(near.iter().fold([0f32; 3], |a, d| add(a, *d)), 1.0 / near.len() as f32)
                }
            })
            .collect();
        let even = |of: &[V3]| -> Vec<V3> {
            (0..n).map(|i| mul(add(add(of[step(i, -1)], mul(of[i], 2.0)), of[step(i, 1)]), 0.25)).collect()
        };
        for _ in 0..EVEN {
            way = even(&way);
            lie = even(&lie);
            out_v = even(&out_v).into_iter().map(|v| safe_norm(v, [0.0, 0.0, 1.0])).collect();
        }

        // Build smooth gown-anchored frames directly from `ahead` + smoothed `lie` (continuous across button plackets!)
        let mut frames: Vec<[V3; 3]> = Vec::with_capacity(n);
        let mut sharp = vec![false; n];
        for i in 0..n {
            let s_prev = safe_norm(sub(way[i], way[step(i, -1)]), [1.0, 0.0, 0.0]);
            let s_next = safe_norm(sub(way[step(i, 1)], way[i]), s_prev);
            if dot(s_prev, s_next) < 0.68 {
                sharp[i] = true;
            }
            let ahead = safe_norm(sub(way[step(i, 1)], way[step(i, -1)]), s_next);
            let into = safe_norm(sub(lie[i], mul(ahead, dot(lie[i], ahead))), [0.0, -1.0, 0.0]);
            let up = safe_norm(cross(ahead, into), out_v[i]);
            let mut out = if dot(up, sub(way[i], middle)) < 0.0 { mul(up, -1.0) } else { up };
            if dot(out, out_v[i]) < -0.25 {
                out = out_v[i];
            }
            frames.push([ahead, into, out]);
        }

        // Collect ONLY non-hem gown cloth triangles near the neckline, with per-triangle AABBs
        let gown_tris: Vec<([V3; 3], V3, Box3)> = (0..gown.pos.len() / 3)
            .filter_map(|t| {
                if tri_is_hem[t] {
                    return None;
                }
                let (i0, i1, i2) = (3 * t, 3 * t + 1, 3 * t + 2);
                if far[of[i0]] > 1.8 * BREADTH && far[of[i1]] > 1.8 * BREADTH && far[of[i2]] > 1.8 * BREADTH {
                    return None;
                }
                let tri = [gown.pos[i0], gown.pos[i1], gown.pos[i2]];
                let nrm = if gown.nrm.len() == gown.pos.len() {
                    safe_norm(add(add(gown.nrm[i0], gown.nrm[i1]), gown.nrm[i2]), [0.0, 0.0, 1.0])
                } else {
                    safe_norm(cross(sub(tri[1], tri[0]), sub(tri[2], tri[0])), [0.0, 0.0, 1.0])
                };
                Some((tri, nrm, tri_box(&tri)))
            })
            .collect();

        let places = 2 * if closed { n } else { n - 1 };
        let mut beds: Vec<(V3, V3, V3, f32, bool)> = Vec::with_capacity(places + 1);
        for k in 0..=places {
            let (i, t) = ((k / 2) % n, (k % 2) as f32 * 0.5);
            let j = step(i, 1);
            let p = mix(way[i], way[j], t);
            let along = beds.last().map_or(0.0, |b| b.3 + len(sub(p, b.0)));
            let is_sharp = sharp[i] || (t > 0.0 && sharp[j]);
            beds.push((
                p,
                safe_norm(mix(frames[i][1], frames[j][1], t), frames[i][1]),
                safe_norm(mix(frames[i][2], frames[j][2], t), frames[i][2]),
                along,
                is_sharp,
            ));
        }

        let mut grid: Vec<Vec<(V3, V3, [f32; 2], bool)>> = Vec::with_capacity(places + 1);
        for &(p, into, out, along, is_sharp) in &beds {
            // Taper breadth gently near sharp V-neck tips so left and right arms never fold over each other
            let local_breadth = if is_sharp { BREADTH * 0.52 } else { BREADTH };
            let mut row: Vec<(V3, V3, [f32; 2], bool, bool)> = Vec::with_capacity(ACROSS + 1);
            let mut hits = 0usize;
            for j in 0..=ACROSS {
                let v = j as f32 / ACROSS as f32;
                let s_off = (0.10 + 0.90 * v) * local_breadth;
                let probe = madd(p, into, s_off);
                let ray_o = madd(probe, out, 0.28);
                let ray_d = mul(out, -1.0);
                let mut best_d = f32::MAX;
                let mut surf_p = probe;
                let mut surf_n = out;
                for (tri, tn, bx) in &gown_tris {
                    if !ray_hits_box(ray_o, ray_d, 0.56, bx) {
                        continue;
                    }
                    if let Some(d) = meets_wt(ray_o, ray_d, tri[0], tri[1], tri[2]) {
                        if d > 0.0 && d < 0.56 && d < best_d {
                            best_d = d;
                            surf_p = madd(ray_o, ray_d, d);
                            surf_n = if dot(*tn, out) < 0.0 { mul(*tn, -1.0) } else { *tn };
                        }
                    }
                }
                let hit_gown = best_d < f32::MAX;
                if hit_gown {
                    hits += 1;
                }
                let base_lift = lerp(LIFT_RIM, LIFT_BODY, (v / 0.35).min(1.0));
                let arch = (v * std::f32::consts::PI).sin().max(0.0).powf(0.45);
                let h = base_lift - EDGE_DROP * (1.0 - arch);
                let q = madd(surf_p, surf_n, h);
                let edge_tilt = (0.5 - v) * 0.28 * (1.0 - arch * 0.6);
                let nrm = safe_norm(madd(surf_n, into, -edge_tilt), surf_n);
                let cov = !q.iter().all(|c| c.is_finite()) || covered(q, surf_n);
                row.push((q, nrm, [along * U_PER_UNIT, v], cov, hit_gown));
            }
            // A row solidly on the gown (>= 3 of 6 probes hit cloth) fills any missed shoulder-curve probe smoothly
            // from its neighboring hit probes so wide boat-necklines never develop rectangular breaks; rows floating
            // across an open V-slit (< 3 hits) stay cleanly hidden.
            let row_on_gown = hits >= 3;
            if row_on_gown && hits < ACROSS + 1 {
                for j in 0..=ACROSS {
                    if row[j].4 {
                        continue;
                    }
                    let prev = (0..j).rev().find(|&k| row[k].4);
                    let next = (j + 1..=ACROSS).find(|&k| row[k].4);
                    match (prev, next) {
                        (Some(a), Some(b)) => {
                            let f = (j - a) as f32 / (b - a) as f32;
                            row[j].0 = mix(row[a].0, row[b].0, f);
                            row[j].1 = safe_norm(mix(row[a].1, row[b].1, f), row[a].1);
                        }
                        (Some(a), None) if a > 0 && row[a - 1].4 => {
                            let step = sub(row[a].0, row[a - 1].0);
                            row[j].0 = madd(row[a].0, step, (j - a) as f32);
                            row[j].1 = row[a].1;
                        }
                        (None, Some(b)) if b + 1 <= ACROSS && row[b + 1].4 => {
                            let step = sub(row[b].0, row[b + 1].0);
                            row[j].0 = madd(row[b].0, step, (b - j) as f32);
                            row[j].1 = row[b].1;
                        }
                        _ => {}
                    }
                }
            }
            grid.push(row.into_iter().map(|(q, nrm, uv, cov, _)| (q, nrm, uv, cov || !row_on_gown)).collect());
        }

        // Determine which columns are completely valid (no missed hits, no cover, no self-folding/crossing quads)
        let mut col_ok = vec![true; places];
        for k in 0..places {
            let base_dir = sub(grid[k + 1][0].0, grid[k][0].0);
            let base_len = len(base_dir);
            if base_len < 1e-5 {
                col_ok[k] = false;
                continue;
            }
            for j in 0..ACROSS {
                let quad = [grid[k][j], grid[k + 1][j], grid[k + 1][j + 1], grid[k][j + 1]];
                if quad.iter().any(|c| c.3) {
                    col_ok[k] = false;
                    break;
                }
                // Reject folded/self-intersecting inner edge (e.g. tight V-neck apex)
                let inner_dir = sub(quad[2].0, quad[3].0);
                if dot(inner_dir, base_dir) < -0.002 * base_len {
                    col_ok[k] = false;
                    break;
                }
                // Reject extreme normal inversions while keeping curved shoulder sweeps continuous
                if dot(quad[0].1, quad[1].1) < -0.15 || dot(quad[0].1, quad[3].1) < -0.15 {
                    col_ok[k] = false;
                    break;
                }
            }
        }

        // Bridge isolated 1-2 column shoulder-curve dropouts when both sides are cleanly visible and unobstructed
        if places >= 4 {
            for gap_len in 1..=2usize {
                for start in 1..places.saturating_sub(gap_len) {
                    if !col_ok[start - 1] || !col_ok[start + gap_len] {
                        continue;
                    }
                    if !(start..start + gap_len).all(|k| !col_ok[k]) {
                        continue;
                    }
                    let a = start - 1;
                    let b = start + gap_len + 1;
                    if b > places {
                        continue;
                    }
                    if (0..=ACROSS).any(|j| grid[a][j].3 || grid[b][j].3) {
                        continue;
                    }
                    // Only bridge when endpoints are close (no bridging across open V-neck slits or wide blockers!)
                    if len(sub(grid[b][0].0, grid[a][0].0)) > 0.32 {
                        continue;
                    }
                    for k in start..start + gap_len {
                        let f = (k - a) as f32 / (b - a) as f32;
                        for j in 0..=ACROSS {
                            let p = mix(grid[a][j].0, grid[b][j].0, f);
                            let n = safe_norm(mix(grid[a][j].1, grid[b][j].1, f), grid[a][j].1);
                            let u = lerp(grid[a][j].2[0], grid[b][j].2[0], f);
                            grid[k][j] = (p, n, [u, grid[a][j].2[1]], false);
                        }
                        col_ok[k] = true;
                    }
                }
            }
        }

        // Suppress short isolated islands (< MIN_RUN columns) so no stray fragments ever peek out under hoods/veils
        let mut k = 0;
        while k < places {
            if !col_ok[k] {
                k += 1;
                continue;
            }
            let start = k;
            while k < places && col_ok[k] {
                k += 1;
            }
            if k - start < MIN_RUN {
                for c in &mut col_ok[start..k] {
                    *c = false;
                }
            }
        }

        for k in 0..places {
            if !col_ok[k] {
                continue;
            }
            for j in 0..ACROSS {
                let quad = [grid[k][j], grid[k + 1][j], grid[k + 1][j + 1], grid[k][j + 1]];
                let turned = dot(cross(sub(quad[1].0, quad[0].0), sub(quad[2].0, quad[0].0)), add(quad[0].1, quad[2].1)) < 0.0;
                for c in if turned { [0, 2, 1, 0, 3, 2] } else { [0, 1, 2, 0, 2, 3] } {
                    s.pos.push(quad[c].0);
                    s.nrm.push(norm(quad[c].1));
                    s.uv.push(quad[c].2);
                    s.col.push(ground_col);
                }
            }
        }
    }
    if s.pos.is_empty() { None } else { Some(s) }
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

fn seg_dist(q: V3, a: V3, b: V3) -> f32 {
    let way = sub(b, a);
    let t = (dot(sub(q, a), way) / dot(way, way).max(1e-12)).clamp(0.0, 1.0);
    len(sub(q, madd(a, way, t)))
}
