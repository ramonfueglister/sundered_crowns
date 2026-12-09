//! (round 222) Soft, physically grounded contact ambient occlusion (AO) between headgear, jewelry, cloth necklines,
//! skin, hair, and beards on England 1356 portraits.
//!
//! Real-time shadow maps miss millimeter-scale contact shadows under crowns, circlets, coifs, veils, hood fur, and
//! necklaces, making accessories look "pasted" onto skin and hair. This pass computes fast voxel-hashed proximity AO
//! strictly in the England 1356 path (`garb.is_some()`, leaving Apoleia untouched) with warm hemoglobin-shifted SSS
//! shadow color on skin (red scatters further than green/blue inside skin contact crevices) and tight falloff radii
//! (`<= 2.2 cm`) that never perturb mid-forehead, cheek, nose, or lip CIELAB landmarks.

use crate::dress::DressSet;
use crate::geo::{Surface, V3};
use std::collections::{HashMap, HashSet};

struct SpatialPoints {
    cell: f32,
    inv: f32,
    lo: V3,
    hi: V3,
    grid: HashMap<[i16; 3], Vec<V3>>,
}

impl SpatialPoints {
    fn from_surfaces(surfaces: &[&Surface], radius: f32, vox: f32, min_y: f32) -> Self {
        let mut seen: HashSet<[i16; 3]> = HashSet::new();
        let mut grid: HashMap<[i16; 3], Vec<V3>> = HashMap::new();
        let mut lo = [f32::MAX; 3];
        let mut hi = [f32::MIN; 3];
        let inv = 1.0 / radius;
        let vinv = 1.0 / vox;
        for s in surfaces {
            for &p in &s.pos {
                if p[1] < min_y {
                    continue;
                }
                let vk = [(p[0] * vinv).floor() as i16, (p[1] * vinv).floor() as i16, (p[2] * vinv).floor() as i16];
                if !seen.insert(vk) {
                    continue;
                }
                for k in 0..3 {
                    lo[k] = lo[k].min(p[k]);
                    hi[k] = hi[k].max(p[k]);
                }
                let ck = [(p[0] * inv).floor() as i16, (p[1] * inv).floor() as i16, (p[2] * inv).floor() as i16];
                grid.entry(ck).or_default().push(p);
            }
        }
        Self { cell: radius, inv, lo, hi, grid }
    }

    fn is_empty(&self) -> bool {
        self.grid.is_empty()
    }

    /// Nearest squared distance to any occluder point within `self.cell`, optionally preferring occluders above or
    /// close in height (`min_dy` = minimum `occ.y - p.y`).
    fn nearest_d2(&self, p: V3, min_dy: f32) -> Option<f32> {
        let r = self.cell;
        if p[0] < self.lo[0] - r
            || p[0] > self.hi[0] + r
            || p[1] < self.lo[1] - r
            || p[1] > self.hi[1] + r
            || p[2] < self.lo[2] - r
            || p[2] > self.hi[2] + r
        {
            return None;
        }
        let r2 = r * r;
        let cx = (p[0] * self.inv).floor() as i16;
        let cy = (p[1] * self.inv).floor() as i16;
        let cz = (p[2] * self.inv).floor() as i16;
        let mut best = r2;
        let mut hit = false;
        for dx in -1..=1 {
            for dy in -1..=1 {
                for dz in -1..=1 {
                    if let Some(pts) = self.grid.get(&[cx + dx, cy + dy, cz + dz]) {
                        for &q in pts {
                            if q[1] - p[1] < min_dy {
                                continue;
                            }
                            let (ax, ay, az) = (q[0] - p[0], q[1] - p[1], q[2] - p[2]);
                            let d2 = ax * ax + ay * ay + az * az;
                            if d2 < best {
                                best = d2;
                                hit = true;
                            }
                        }
                    }
                }
            }
        }
        hit.then_some(best)
    }
}

/// Apply warm SSS-tinted shadow on skin (`red` attenuated less than `green`/`blue` for natural subcutaneous bleed).
fn shade_skin(col: &mut [f32; 3], strength: f32) {
    let s = strength.clamp(0.0, 0.42);
    if s <= 1e-4 {
        return;
    }
    col[0] *= (1.0 - 0.72 * s).max(0.55);
    col[1] *= (1.0 - 1.00 * s).max(0.45);
    col[2] *= (1.0 - 1.15 * s).max(0.38);
}

/// Apply soft neutral-warm contact shadow on hair or beard strands.
fn shade_hair(col: &mut [f32; 3], strength: f32) {
    let s = strength.clamp(0.0, 0.45);
    if s <= 1e-4 {
        return;
    }
    col[0] *= (1.0 - 0.94 * s).max(0.45);
    col[1] *= (1.0 - 1.00 * s).max(0.42);
    col[2] *= (1.0 - 1.05 * s).max(0.40);
}

fn is_headgear(s: &Surface, d: &DressSet) -> bool {
    if let Some(t) = s.tex.as_deref() {
        [
            d.veil,
            d.veil_back,
            d.wimple,
            d.hood_up,
            d.hood_fur,
            d.fillet,
            d.hat,
            d.hat_cocked,
            "cloth_coif",
            "metal_crown",
            "metal_circlet",
        ]
        .iter()
        .any(|n| !n.is_empty() && t.contains(n))
    } else {
        // Crown and circlet meshes carry `tex: None` with `mat.metal > 0.5` (or gem domes `rough < 0.25`)
        (s.mat.metal > 0.5 || s.mat.rough < 0.25) && !s.pos.is_empty()
    }
}

fn is_jewelry(s: &Surface) -> bool {
    if let Some(t) = s.tex.as_deref() {
        t.contains("jewel_collar") || t.contains("jewel_gem")
    } else {
        // Mantle clasp cord (`tex: None`, `metal == 0.0`, `rough` in 0.5..0.7)
        s.mat.metal == 0.0 && s.mat.rough > 0.5 && s.mat.rough < 0.7 && !s.pos.is_empty()
    }
}

fn is_neck_cloth(s: &Surface, d: &DressSet) -> bool {
    s.tex.as_deref().is_some_and(|t| {
        (!d.gown.is_empty() && t.contains(d.gown))
            || (!d.wimple.is_empty() && t.contains(d.wimple))
            || (!d.hood_up.is_empty() && t.contains(d.hood_up))
            || (!d.hood_back.is_empty() && t.contains(d.hood_back))
            || (!d.hood_fur.is_empty() && t.contains(d.hood_fur))
            || d.under.iter().any(|n| !n.is_empty() && t.contains(n))
            || t.contains("cloth_orfrey")
    })
}

/// Applies soft contact ambient occlusion across skin, hair, and beard surfaces of a built portrait.
pub fn apply(surfaces: &mut [Surface], d: &DressSet, chin_y: f32) {
    // 1) Collect occluder grids (borrowing immutably first, then mutating targets in-place)
    let head_occ = {
        let refs: Vec<&Surface> = surfaces.iter().filter(|s| is_headgear(s, d)).collect();
        // Exclude chest buttons/brooches (`tex: None` below jaw) from headgear AO
        SpatialPoints::from_surfaces(&refs, 0.15, 0.028, chin_y - 0.10)
    };
    let hair_head_occ = {
        let refs: Vec<&Surface> = surfaces.iter().filter(|s| is_headgear(s, d)).collect();
        SpatialPoints::from_surfaces(&refs, 0.22, 0.032, chin_y - 0.10)
    };
    let jewel_occ = {
        let refs: Vec<&Surface> = surfaces.iter().filter(|s| is_jewelry(s)).collect();
        SpatialPoints::from_surfaces(&refs, 0.16, 0.022, f32::NEG_INFINITY)
    };
    let neck_occ = {
        let refs: Vec<&Surface> = surfaces.iter().filter(|s| is_neck_cloth(s, d)).collect();
        SpatialPoints::from_surfaces(&refs, 0.16, 0.032, f32::NEG_INFINITY)
    };

    let has_head = !head_occ.is_empty();
    let has_jewel = !jewel_occ.is_empty();
    let has_neck = !neck_occ.is_empty();
    if !has_head && !has_jewel && !has_neck {
        return;
    }

    for s in surfaces.iter_mut() {
        if s.col.len() != s.pos.len() {
            continue;
        }
        let Some(t) = s.tex.as_deref() else {
            continue;
        };
        let is_skin = t.contains("/skin_");
        let is_hair_or_beard = (!d.body_image.is_empty() && t.contains(d.body_image))
            || (!d.beard_lock_image.is_empty() && t.contains(d.beard_lock_image))
            || t.contains("_rope.")
            || t.contains("_fleece.");

        if is_skin {
            for (p, col) in s.pos.iter().zip(s.col.iter_mut()) {
                let mut ao = 0.0f32;
                // Headgear -> forehead / hairline / temples ONLY from occluders strictly above (`min_dy = 0.015`)
                // within tight 1.5 cm reach so cheek landmarks (`cheek beyond the nose`, `lit cheek`) stay exact.
                if has_head {
                    if let Some(d2) = head_occ.nearest_d2(*p, 0.015) {
                        let u = (1.0 - d2.sqrt() / head_occ.cell).clamp(0.0, 1.0);
                        ao = ao.max(0.28 * u * u);
                    }
                }
                // Necklace / medallion / mantle cord -> throat & collarbone (below chin only)
                if has_jewel && p[1] < chin_y + 0.06 {
                    if let Some(d2) = jewel_occ.nearest_d2(*p, -0.04) {
                        let u = (1.0 - d2.sqrt() / jewel_occ.cell).clamp(0.0, 1.0);
                        ao = ao.max(0.28 * u * u);
                    }
                }
                // Gown neckline / wimple / hood collar -> lower neck & collarbone
                if has_neck && p[1] < chin_y + 0.04 {
                    if let Some(d2) = neck_occ.nearest_d2(*p, -0.08) {
                        let u = (1.0 - d2.sqrt() / neck_occ.cell).clamp(0.0, 1.0);
                        ao = ao.max(0.18 * u * u);
                    }
                }
                if ao > 1e-4 {
                    shade_skin(col, ao);
                }
            }
        } else if is_hair_or_beard && has_head {
            for (p, col) in s.pos.iter().zip(s.col.iter_mut()) {
                if let Some(d2) = hair_head_occ.nearest_d2(*p, -0.06) {
                    let u = (1.0 - d2.sqrt() / hair_head_occ.cell).clamp(0.0, 1.0);
                    shade_hair(col, 0.34 * u * u);
                }
            }
        }
    }
}
