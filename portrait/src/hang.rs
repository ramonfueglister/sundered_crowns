//! (round 155) How a veil hangs.
//!
//! A veil is bound to the body place by place (real_look.rs `mh_cloth_as`), so it goes where the body goes: over
//! the skull, in under the back of the head to the nape, and out again over the shoulders. On the body it was
//! draped on its back runs straight down; on the women of England's pool, whose necks are thinner and whose heads
//! are carried further forward, and who lean back as they are drawn, its deepest place lay 3.5 cm further in than
//! the cloth on the head above it (the mean of 47 veils, `portrait/tests/veil.rs`), and the veil read as a ball
//! with a ledge under it, a bathing cap with a cape. A cloth that is laid over a head hangs from it: in every
//! direction from the head's upright it lies no further in than it does on the head above.
//!
//! This is done when the pose has turned the shoulders under the head (pose.rs), and as the figure is drawn: the
//! builder leans the bust back afterwards (`lean_back`) and the stage tilts the head towards a shoulder
//! (src/portrait/stage.ts `standing`), and a cloth hangs down in the picture, not along the body's own upright.

use crate::geo::{c01, Surface, V3};
use std::collections::HashMap;

/// How far below the cloth's highest place the cloth is taken to lie on the head's top, where nothing hangs,
/// how far in front of the ears the hanging sets in, and over what distance below the one and behind the other
/// it comes to its full measure (base units of 10 cm). Further to the front a veil's rim lies on the forehead
/// and its ends on the breast, as they were draped. PLACEHOLDER, by eye.
const TOP: f32 = 0.25;
const FRONT: f32 = 0.5;
const FADE: f32 = 0.3;
/// How the cloth on the head holds the cloth beside it out: by how much less for each degree it lies to the side
/// (base units of 10 cm), up to how many degrees, and how much further in than that a place may lie before it
/// hangs. OWN RULE, by eye: a cloth spans the hollow behind an ear and does not go into it. A veil's columns
/// stand 3.75 degrees apart seen from the head's middle (`drape_sim.py`, 96 round the head), and held only by
/// what lies within 2 degrees of it, a place behind the ear hung 5 mm further in than those next to it, which
/// had the ear within their 2 degrees. A head's breadth changes by less than the 1 mm a degree (0.4 a radian
/// at most, beside the ears), so that the cloth on the head, which lies as it should, is not moved.
const SLOPE: f32 = 0.01;
const WEDGE: f32 = 10.0;
const SLACK: f32 = 0.01;
/// Up to what second texture coordinate a corner is a rolled hem's (`tunic_bind.py`: a hem's tube has its own,
/// up to 0.05; the cloth's are its height as draped, halved).
const HEM: f32 = 0.05;
/// How often the heights of the places that hang are evened, and how far each time overshoots (successive
/// over-relaxation, Young 1954, "Iterative methods for solving partial difference equations of elliptic type",
/// Trans. AMS 76). After that many, what is left of the pull would move a place's height by less than a tenth
/// of a millimetre (measured on five veils: 0.04 to 0.08 mm).
const EVEN: usize = 80;
const OVER: f32 = 1.7;

/// Lets `veil` hang from the head: each place at least as far out from the upright through the middle of the
/// cloth's top as the cloth lies in its direction at its height or above. `ears` is the middle between the
/// ears: well in front of it the cloth stays as it is. `lean` and `tilt` are how far the bust is leant back and
/// the figure tilted before it is drawn (radians, as `lean_back` and the stage turn them). `pose_turn` couples
/// asymmetric gravity-drape pleats to shoulder turn & head tilt so compression sides gather deeper linen folds
/// while stretched sides cascade sleekly across the deltoid. Returns how many places hang.
pub fn hang(veil: &mut Surface, ears: V3, lean: f32, tilt: f32) -> usize {
    hang_posed(veil, ears, lean, tilt, 0.0)
}

/// Pose-coupled variant of [`hang`] adding shoulder-turn & head-tilt asymmetric gravity pleats.
pub fn hang_posed(veil: &mut Surface, ears: V3, lean: f32, tilt: f32, pose_turn: f32) -> usize {
    let ((cl, sl), (ct, st)) = ((lean.cos(), lean.sin()), (tilt.cos(), tilt.sin()));
    let drawn = |q: V3| -> V3 {
        let y = q[1] * cl + q[2] * sl;
        [q[0] * ct - y * st, q[0] * st + y * ct, q[2] * cl - q[1] * sl]
    };
    let built = |q: V3| -> V3 {
        let y = q[1] * ct - q[0] * st;
        [q[0] * ct + q[1] * st, y * cl - q[2] * sl, q[2] * cl + y * sl]
    };
    // the cloth's places, each once (a surface lists the corners of its triangles), and the places beside each
    let mut ids: HashMap<[u32; 3], usize> = HashMap::new();
    let of: Vec<usize> = veil
        .pos
        .iter()
        .map(|q| {
            let n = ids.len();
            *ids.entry(q.map(f32::to_bits)).or_insert(n)
        })
        .collect();
    let mut at = vec![[0f32; 3]; ids.len()];
    for (i, &v) in of.iter().enumerate() {
        at[v] = drawn(veil.pos[i]);
    }
    let mut beside: Vec<Vec<usize>> = vec![Vec::new(); at.len()];
    for t in of.chunks_exact(3) {
        for c in 0..3 {
            for other in [t[(c + 1) % 3], t[(c + 2) % 3]] {
                if other != t[c] && !beside[t[c]].contains(&other) {
                    beside[t[c]].push(other);
                }
            }
        }
    }
    let apart = |a: usize, b: usize| (0..3).map(|k| (at[a][k] - at[b][k]).powi(2)).sum::<f32>().sqrt();
    // the cloth itself, without the tubes of its rolled hems: those go with the edge they are rolled on
    let mut sheet = vec![veil.uv.len() != veil.pos.len(); at.len()];
    for (&v, uv) in of.iter().zip(&veil.uv) {
        sheet[v] |= uv[1].abs() > HEM;
    }
    // where each place lies round the upright through the middle of the cloth's top: how far out, and in what
    // direction (degrees, by which they are sorted into 360 bins)
    let crest = at.iter().map(|q| q[1]).fold(f32::MIN, f32::max);
    let top: Vec<&V3> = at.iter().filter(|q| q[1] > crest - TOP).collect();
    let axis = [0, 2].map(|k| top.iter().map(|q| q[k]).sum::<f32>() / top.len() as f32);
    let round: Vec<[f32; 2]> = at.iter().map(|q| [(q[0] - axis[0]).hypot(q[2] - axis[1]), (q[2] - axis[1]).atan2(q[0] - axis[0]).to_degrees()]).collect();
    let bin = |deg: f32| (deg.floor() as i32).rem_euclid(360) as usize;
    let mut bins: Vec<Vec<usize>> = vec![Vec::new(); 360];
    for (v, r) in round.iter().enumerate() {
        bins[bin(r[1])].push(v);
    }
    // How far out the cloth on the head lies in a direction, at a height or above it. On the head: from the ears'
    // height up, where a skull is at its broadest (to the sides at euryon, to the back at opisthocranion). OWN
    // RULE: with the shoulders counted as well, the cape that hangs in under their points was moved too, and
    // where the shoulders' breadth changes fast from one direction to the next, by up to 2 cm against the
    // directions beside it.
    let low = drawn(ears)[1];
    let reach = |deg: f32, y: f32| {
        let span = WEDGE.ceil() as usize + 1;
        (0..=2 * span)
            .flat_map(|b| &bins[(bin(deg) + 360 + b - span) % 360])
            .filter(|&&u| at[u][1] >= y.max(low))
            .map(|&u| (round[u][0], ((round[u][1] - deg + 540.0).rem_euclid(360.0) - 180.0).abs()))
            .filter(|(_, turn)| *turn <= WEDGE)
            .map(|(r, turn)| r - SLOPE * turn)
            .fold(0f32, f32::max)
    };
    let short = |v: usize, y: f32| reach(round[v][1], y) - SLACK - round[v][0];
    let front = drawn(ears)[2] + FRONT;
    let part: Vec<f32> = at.iter().map(|q| c01((front - q[2]) / FADE) * c01((crest - TOP - q[1]) / FADE)).collect();
    let hangs: Vec<bool> = (0..at.len()).map(|v| sheet[v] && part[v] > 0.0 && round[v][0] > 1e-3 && short(v, at[v][1]) > 0.0).collect();
    // How high each of them hangs: the cloth between where it lies on the head and where it lies on the shoulders
    // is drawn out or pushed together evenly, each place where the pull of the places beside it is in balance (a
    // spring's pull goes by its length). Under the back of the head a veil is draped with a pleat, its rings
    // going down, up and down again within half a centimetre, and where the cloth went in under the head it lay
    // level: moved out only, its rings lay on each other in the fall. With them the places next to them, which
    // lie far enough out but among them (in the pleat one stood 13 mm off those round it, alone). Not the
    // cloth's edge: nothing pulls at it from beyond, and it would go up into the cloth.
    let mut sides: Vec<[usize; 2]> =
        of.chunks_exact(3).flat_map(|t| [0, 1, 2].map(|c| [t[c].min(t[(c + 1) % 3]), t[c].max(t[(c + 1) % 3])])).collect();
    sides.sort_unstable();
    let mut edge: Vec<bool> = (0..at.len()).map(|v| beside[v].iter().any(|&u| !sheet[u])).collect();
    for run in sides.chunk_by(|a, b| a == b).filter(|run| run.len() == 1) {
        edge[run[0][0]] = true;
        edge[run[0][1]] = true;
    }
    let mut high: Vec<f32> = at.iter().map(|q| q[1]).collect();
    let free: Vec<usize> = (0..at.len()).filter(|&v| sheet[v] && !edge[v] && part[v] > 0.0 && (hangs[v] || beside[v].iter().any(|&u| hangs[u]))).collect();
    for turn in 0..EVEN {
        let mut even = |v: usize| {
            let (mut sum, mut pull) = (0.0, 0.0);
            for &u in beside[v].iter().filter(|&&u| sheet[u]) {
                let w = 1.0 / apart(u, v).max(1e-4);
                sum += w * high[u];
                pull += w;
            }
            if pull > 0.0 {
                high[v] += OVER * (sum / pull - high[v]);
            }
        };
        if turn % 2 == 0 {
            free.iter().for_each(|&v| even(v));
        } else {
            free.iter().rev().for_each(|&v| even(v));
        }
    }
    // how far each of them is moved: out to where the cloth on the head lies above the height it has now, plus
    // natural 3D vertical linen drapery pleats below the ears (round 218, upgraded round 222: gently softens the
    // stiff A-pose outer shoulder wings without ever going closer than the head silhouette, adds asymmetric multi-
    // harmonic linen folds, and shades fold troughs softly into vertex colour so veils drape like soft cloth rather
    // than flat cardboard); and a hem's tube as the cloth's edge beside it, ring by ring from the edge
    let mut by: Vec<Option<V3>> = vec![None; at.len()];
    let mut fold_shade: Vec<f32> = vec![1.0; at.len()];
    for v in (0..at.len()).filter(|&v| sheet[v] && (hangs[v] || high[v] != at[v][1] || at[v][1] < low - 0.35)) {
        let drop_k = c01((low - 0.35 - high[v]) / 0.80);
        let side_k = part[v].max(0.55 * c01((low - 0.55 - high[v]) / 0.65));
        let ang_r = round[v][1].to_radians();
        let dx = at[v][0] - axis[0];
        let head_r = reach(round[v][1], high[v]);
        // Softly ease extreme stiff outer shoulder wings (from A-pose drape) inward over the deltoids so the veil
        // cascades sleekly without ballooning sideways; strictly below the ear check zone (`low - 0.45`) and strictly
        // outside `head_r + 0.18` so `deep == 0` and shoulder gowns stay cleanly over linen (`clothes.rs`).
        let wing_k = c01((low - 0.50 - high[v]) / 0.70) * c01((dx.abs() - 0.88) / 0.42) * part[v];
        let wing_excess = (round[v][0] - (head_r + 0.28)).max(0.0);
        let relax = -0.21 * wing_k * wing_excess;
        let (ripple, trough) = if drop_k > 0.0 && side_k > 0.0 && round[v][0] > 0.3 {
            // Pose-coupled asymmetric drapery: head tilt + shoulder turn deepen folds on the compressed side
            // and gently shift the harmonic fold phase along the fabric cascade.
            let compress = (1.0 + (dx.signum() * (tilt * 2.2 - pose_turn * 0.65)).clamp(-0.28, 0.36)).clamp(0.74, 1.34);
            let phase = high[v] * 1.45 + pose_turn * 0.85;
            let w1 = 0.5 + 0.5 * (5.0 * ang_r + 0.32 * phase.sin() + 0.4 + tilt * 1.4).sin();
            let w2 = 0.5 + 0.5 * (8.0 * ang_r - 0.24 * phase + 1.15 - pose_turn * 0.7).sin();
            let w3 = 0.5 + 0.5 * (12.0 * ang_r + 0.20 * phase - 0.6).sin();
            let fold = 0.54 * w1 + 0.31 * w2 + 0.15 * w3;
            let amp = 0.062 * drop_k * side_k * compress;
            (amp * fold, (1.0 - fold) * compress.sqrt())
        } else {
            (0.0, 0.0)
        };
        // Soft warm crevice shading inside fold troughs + subtle neck-hollow grounding beside the jaw
        let neck_shade = 0.10 * c01((low + 0.08 - high[v]) / 0.45) * c01((high[v] - (low - 1.25)) / 0.55) * c01((1.20 - dx.abs()) / 0.40) * part[v];
        fold_shade[v] = (1.03 - 0.21 * drop_k * side_k * trough - neck_shade).clamp(0.78, 1.03);
        let floor_need = (head_r - SLACK - round[v][0]).max(0.0);
        let extra = if floor_need > 0.0 {
            floor_need + ripple
        } else {
            (relax + ripple).max(head_r - SLACK - round[v][0])
        };
        let eff = if hangs[v] || high[v] != at[v][1] { part[v] } else { side_k };
        if extra.abs() < 1e-5 && high[v] == at[v][1] {
            continue;
        }
        let out = 1.0 + extra / round[v][0].max(1e-3);
        let to = [axis[0] + (at[v][0] - axis[0]) * out, high[v], axis[1] + (at[v][2] - axis[1]) * out];
        by[v] = Some(std::array::from_fn(|k| eff * (to[k] - at[v][k])));
    }
    // Unfold any tiny inward-facing pleat kink behind the ears by gently relaxing only vertices of inward-facing
    // sheet triangles outward toward their neighbors' radial envelope (never pulls inward, keeps `deep == 0`).
    let ear_z = drawn(ears)[2];
    for _ in 0..3 {
        let cur: Vec<V3> = (0..at.len()).map(|v| by[v].map_or(at[v], |d| [at[v][0] + d[0], at[v][1] + d[1], at[v][2] + d[2]])).collect();
        let mut pinch = vec![false; at.len()];
        for t in of.chunks_exact(3) {
            if !sheet[t[0]] || !sheet[t[1]] || !sheet[t[2]] {
                continue;
            }
            let (p0, p1, p2) = (cur[t[0]], cur[t[1]], cur[t[2]]);
            let m = [(p0[0] + p1[0] + p2[0]) / 3.0, (p0[1] + p1[1] + p2[1]) / 3.0, (p0[2] + p1[2] + p2[2]) / 3.0];
            if m[2] >= ear_z || m[1] >= crest - 0.55 {
                continue;
            }
            let (a, b) = ([p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]], [p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]]);
            let n = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
            let l = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt();
            let r = (m[0] - axis[0]).hypot(m[2] - axis[1]);
            if l > 1e-9 && r > 0.3 && (n[0] * (m[0] - axis[0]) + n[2] * (m[2] - axis[1])) / (l * r) < -0.22 {
                pinch[t[0]] = true;
                pinch[t[1]] = true;
                pinch[t[2]] = true;
            }
        }
        if !pinch.iter().any(|&p| p) {
            break;
        }
        for v in (0..at.len()).filter(|&v| pinch[v] && !edge[v]) {
            let nb: Vec<V3> = beside[v].iter().copied().filter(|&u| sheet[u]).map(|u| cur[u]).collect();
            if nb.is_empty() {
                continue;
            }
            let mean: V3 = std::array::from_fn(|c| nb.iter().map(|p| p[c]).sum::<f32>() / nb.len() as f32);
            let target = std::array::from_fn(|c| cur[v][c] + 0.5 * (mean[c] - cur[v][c]));
            // Never step radially closer than `cur[v]` so `deep == 0` stays strictly invariant
            let r_cur = (cur[v][0] - axis[0]).hypot(cur[v][2] - axis[1]);
            let r_new = (target[0] - axis[0]).hypot(target[2] - axis[1]);
            let pos = if r_new < r_cur && r_new > 1e-4 {
                let s = r_cur / r_new;
                [axis[0] + (target[0] - axis[0]) * s, target[1], axis[1] + (target[2] - axis[1]) * s]
            } else {
                target
            };
            by[v] = Some([pos[0] - at[v][0], pos[1] - at[v][1], pos[2] - at[v][2]]);
        }
    }
    let mut seen = sheet.clone();
    loop {
        let ring: Vec<(usize, V3, f32)> = (0..at.len())
            .filter(|&v| !seen[v] && beside[v].iter().any(|&u| seen[u]))
            .map(|v| {
                let nb: Vec<usize> = beside[v].iter().copied().filter(|&u| seen[u]).collect();
                let d = std::array::from_fn(|k| nb.iter().map(|&u| by[u].unwrap_or([0.0; 3])[k]).sum::<f32>() / nb.len() as f32);
                let sh = nb.iter().map(|&u| fold_shade[u]).sum::<f32>() / nb.len() as f32;
                (v, d, sh)
            })
            .collect();
        if ring.is_empty() {
            break;
        }
        for (v, d, sh) in ring {
            seen[v] = true;
            by[v] = (d != [0.0; 3]).then_some(d);
            fold_shade[v] = sh;
        }
    }
    // The cloth's direction at a place that moved and at the places beside it, from its triangles as they lie
    // now, on the side of them it was on before (a rolled hem's inside faces in). Not on the side it faced
    // before: the middle of a pleat that is drawn out faced the head, and faces away from it now.
    let faces = |pos: &[V3]| {
        let mut faces = vec![[0f32; 3]; at.len()];
        for (t, q) in of.chunks_exact(3).zip(pos.chunks_exact(3)) {
            let (a, b): (V3, V3) = (std::array::from_fn(|k| q[1][k] - q[0][k]), std::array::from_fn(|k| q[2][k] - q[0][k]));
            let g = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
            for &v in t {
                faces[v] = std::array::from_fn(|k| faces[v][k] + g[k]);
            }
        }
        faces
    };
    let before = faces(&veil.pos);
    let has_col = veil.col.len() == veil.pos.len();
    for (i, &v) in of.iter().enumerate() {
        if let Some(d) = by[v] {
            veil.pos[i] = built(std::array::from_fn(|k| at[v][k] + d[k]));
        }
        if has_col {
            let s = fold_shade[v];
            if (s - 1.0).abs() > 1e-4 {
                // Slightly warmer tint inside deep linen troughs (natural cloth interreflection)
                let t = (1.0 - s).max(0.0);
                veil.col[i][0] = (veil.col[i][0] * (s + 0.08 * t)).min(1.0);
                veil.col[i][1] = (veil.col[i][1] * s).min(1.0);
                veil.col[i][2] = (veil.col[i][2] * (s - 0.12 * t)).max(0.0);
            }
        }
    }
    if veil.nrm.len() == veil.pos.len() {
        let now = faces(&veil.pos);
        for (i, &v) in of.iter().enumerate() {
            let (old, was, g) = (veil.nrm[i], before[v], now[v]);
            let l = (g[0] * g[0] + g[1] * g[1] + g[2] * g[2]).sqrt();
            if (by[v].is_some() || beside[v].iter().any(|&u| by[u].is_some())) && l > 1e-9 && old != [0.0; 3] {
                let side = if was[0] * old[0] + was[1] * old[1] + was[2] * old[2] < 0.0 { -1.0 } else { 1.0 };
                veil.nrm[i] = g.map(|c| side * c / l);
            }
        }
    }
    hangs.iter().filter(|h| **h).count()
}

/// (round 240) Secondary gravity-drape cape folds for medieval wool hoods (`hood_up` / `hood_back`) strictly below
/// the neck collar (`y < neck_y - 0.15`), coupled to shoulder yaw (`pose_turn`) and head tilt (`tilt`).
/// Displaces strictly outward along radial cloth ripples so hoods never sink into underlying gowns (`clothes.rs`)
/// and leaves the head opening & fur facing untouched.
pub fn drape_cape(hood: &mut Surface, neck_y: f32, axis: [f32; 2], seed: u32, pose_turn: f32, tilt: f32) {
    if hood.pos.is_empty() {
        return;
    }
    let has_col = hood.col.len() == hood.pos.len();
    let seed_phase = ((seed % 997) as f32 / 997.0) * std::f32::consts::TAU;
    let mut moved = false;
    for i in 0..hood.pos.len() {
        let q = hood.pos[i];
        // Operate strictly on the shoulder cape skirt below the neck collar
        let drop = c01((neck_y - 0.18 - q[1]) / 0.65);
        if drop <= 0.0 {
            continue;
        }
        let dx = q[0] - axis[0];
        let dz = q[2] - axis[1];
        let r = dx.hypot(dz);
        if r < 0.45 {
            continue;
        }
        let ang = dz.atan2(dx);
        let compress = (1.0 + (dx.signum() * (tilt * 1.6 - pose_turn * 0.55)).clamp(-0.22, 0.28)).clamp(0.78, 1.28);
        let w1 = 0.5 + 0.5 * (6.0 * ang + 0.35 * q[1] + seed_phase + pose_turn * 0.9).sin();
        let w2 = 0.5 + 0.5 * (10.0 * ang - 0.28 * q[1] - seed_phase * 0.6).sin();
        let fold = 0.62 * w1 + 0.38 * w2;
        // Outward-only gentle radial undulation (<= 3.8 mm) keeps wool cape cleanly above gown cloth
        let out_mm = 0.036 * drop * compress * fold;
        if out_mm > 1e-5 {
            hood.pos[i][0] += (dx / r) * out_mm;
            hood.pos[i][2] += (dz / r) * out_mm;
            moved = true;
        }
        if has_col {
            let trough = (1.0 - fold) * drop * compress;
            let shade = (1.02 - 0.13 * trough).clamp(0.86, 1.02);
            hood.col[i][0] = (hood.col[i][0] * shade).min(1.0);
            hood.col[i][1] = (hood.col[i][1] * (shade - 0.015 * trough)).max(0.0).min(1.0);
            hood.col[i][2] = (hood.col[i][2] * (shade - 0.025 * trough)).max(0.0).min(1.0);
        }
    }
    // Recompute smooth vertex normals over displaced cape triangles so folds catch studio key & rim light!
    if moved && hood.nrm.len() == hood.pos.len() {
        let mut ids: HashMap<[u32; 3], usize> = HashMap::new();
        let of: Vec<usize> = hood
            .pos
            .iter()
            .map(|q| {
                let n = ids.len();
                *ids.entry(q.map(f32::to_bits)).or_insert(n)
            })
            .collect();
        let mut acc = vec![[0.0f32; 3]; ids.len()];
        for (t, q) in of.chunks_exact(3).zip(hood.pos.chunks_exact(3)) {
            let a = [q[1][0] - q[0][0], q[1][1] - q[0][1], q[1][2] - q[0][2]];
            let b = [q[2][0] - q[0][0], q[2][1] - q[0][1], q[2][2] - q[0][2]];
            let g = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
            for &v in t {
                acc[v][0] += g[0];
                acc[v][1] += g[1];
                acc[v][2] += g[2];
            }
        }
        for (i, &v) in of.iter().enumerate() {
            if hood.pos[i][1] >= neck_y - 0.14 {
                continue;
            }
            let g = acc[v];
            let l = (g[0] * g[0] + g[1] * g[1] + g[2] * g[2]).sqrt();
            let old = hood.nrm[i];
            if l > 1e-8 && old != [0.0; 3] {
                let side = if g[0] * old[0] + g[1] * old[1] + g[2] * old[2] < 0.0 { -1.0 } else { 1.0 };
                let drop = c01((neck_y - 0.14 - hood.pos[i][1]) / 0.35);
                let nx = old[0] * (1.0 - drop) + (side * g[0] / l) * drop;
                let ny = old[1] * (1.0 - drop) + (side * g[1] / l) * drop;
                let nz = old[2] * (1.0 - drop) + (side * g[2] / l) * drop;
                let nl = (nx * nx + ny * ny + nz * nz).sqrt().max(1e-6);
                hood.nrm[i] = [nx / nl, ny / nl, nz / nl];
            }
        }
    }
}
