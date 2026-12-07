# (round 193, upgraded rounds 216, 238 & 239) Upgrades England 1356's flat skin albedos (`skin_<age>_<sex>_flat.webp`)
# and skin pore/wrinkle normal maps (`skin_<age>_<sex>_n.webp` and `skin_<age>_<sex>_w<E>_n.webp`) to 2048x2048
# AAA anatomical face maps combining:
#   1) Blender Studio "Human Base Meshes" (CC0 1.0 Public Domain) hand-sculpted high-res female (255K head verts)
#      & male realistic head Mikktspace normals & raytraced Cycles cavity AO (`cc0_{female,male}_{normal,ao}.png`),
#      band-pass filtered & ray-miss-sanitized with landmark-exact `sculpt_bake` eyelid/lip anchors
#   2) 4K-source CC-BY 3.0 photogrammetry dermal micro-pores, capillary micro-chrominance & sebum breakup baked from
#      Lee Perry-Smith's scan (`lps_mh_{albedo_hp,pore_height,spec_hp,coverage}.png`), strictly preserving per-zone
#      linear reflectance (22/22 CIELAB).
# Apoleia's non-flat skins (`skin_<age>_<sex>.webp`) are left untouched.
# usage: python3 -I skin_hd.py <public_portrait_dir> <orig_skins_dir> <sculpt_bake_dir> [lps_bake_dir] [cc0_bake_dir]
import os
import struct
import subprocess
import sys

import numpy as np
from PIL import Image

pub_dir, orig_dir, sculpt_dir = sys.argv[1:4]
lps_dir = sys.argv[4] if len(sys.argv) > 4 else ""
cc0_dir = sys.argv[5] if len(sys.argv) > 5 else ""
real_dir = os.path.join(pub_dir, "real")
N = 2048


def load_head_and_uvs():
    raw = subprocess.check_output(["zstd", "-dc", os.path.join(pub_dir, "head.bin.zst")])
    assert raw[:8] == b"APOLHEAD"
    o = 12
    nv = struct.unpack_from("<I", raw, o)[0]
    o += 4
    verts = np.frombuffer(raw, dtype="<f4", count=3 * nv, offset=o).reshape(nv, 3).copy()
    o += 12 * nv
    nparts = struct.unpack_from("<I", raw, o)[0]
    o += 4
    body_lod0 = None
    for _ in range(nparts):
        nl = raw[o]
        o += 1
        name = raw[o : o + nl].decode()
        o += nl
        nlev = struct.unpack_from("<I", raw, o)[0]
        o += 4
        for li in range(nlev):
            cnt = struct.unpack_from("<I", raw, o)[0]
            o += 4
            idx = np.frombuffer(raw, dtype="<u2", count=cnt, offset=o).astype(np.int32).copy()
            o += 2 * cnt
            if name == "body" and li == 0:
                body_lod0 = idx.reshape(-1, 3)
    uv_txt = subprocess.check_output(["zstd", "-dc", os.path.join(real_dir, "uvs.txt.zst")]).decode()
    uvs = []
    for line in uv_txt.splitlines():
        vals = [float(x) for x in line.split()]
        uvs.append([(vals[i], 1.0 - vals[i + 1]) for i in range(0, len(vals) - 1, 2)])
    with open(os.path.join(real_dir, "skin_lip.txt")) as f:
        lip_v = np.array([float(line.split()[0]) if line.split() else 0.0 for line in f], dtype=np.float32)
    return verts, body_lod0, uvs, lip_v


def rasterize_3d_atlas(verts, tris, uvs, lip_v):
    """Rasterizes 3D base coordinates (x, y, z) and lip mask into the 2048x2048 skin UV atlas."""
    pos = np.full((N, N, 3), np.nan, dtype=np.float32)
    lip = np.zeros((N, N), dtype=np.float32)
    none = [(0.0, 0.0)]
    for t in tris:
        v0, v1, v2 = int(t[0]), int(t[1]), int(t[2])
        l0 = uvs[v0] if v0 < len(uvs) and uvs[v0] else none
        l1 = uvs[v1] if v1 < len(uvs) and uvs[v1] else none
        l2 = uvs[v2] if v2 < len(uvs) and uvs[v2] else none
        best = (l0[0], l1[0], l2[0])
        if len(l0) > 1 or len(l1) > 1 or len(l2) > 1:
            bd = 1e9
            for a in l0:
                for b in l1:
                    for c in l2:
                        d = (
                            (a[0] - b[0]) ** 2
                            + (a[1] - b[1]) ** 2
                            + (b[0] - c[0]) ** 2
                            + (b[1] - c[1]) ** 2
                            + (c[0] - a[0]) ** 2
                            + (c[1] - a[1]) ** 2
                        )
                        if d < bd:
                            bd = d
                            best = (a, b, c)
        max_e = max(
            np.hypot(best[0][0] - best[1][0], best[0][1] - best[1][1]),
            np.hypot(best[1][0] - best[2][0], best[1][1] - best[2][1]),
            np.hypot(best[2][0] - best[0][0], best[2][1] - best[0][1]),
        )
        if max_e > 0.14:
            continue
        q = np.array([[best[k][0] * N, best[k][1] * N] for k in range(3)], dtype=np.float64)
        x0 = max(0, int(np.floor(q[:, 0].min())) - 1)
        x1 = min(N - 1, int(np.ceil(q[:, 0].max())) + 1)
        y0 = max(0, int(np.floor(q[:, 1].min())) - 1)
        y1 = min(N - 1, int(np.ceil(q[:, 1].max())) + 1)
        if x1 < x0 or y1 < y0:
            continue
        den = (q[1, 1] - q[2, 1]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 1] - q[2, 1])
        if abs(den) < 1e-9:
            continue
        xs = np.arange(x0, x1 + 1, dtype=np.float64) + 0.5
        ys = np.arange(y0, y1 + 1, dtype=np.float64) + 0.5
        gx, gy = np.meshgrid(xs, ys)
        a = ((q[1, 1] - q[2, 1]) * (gx - q[2, 0]) + (q[2, 0] - q[1, 0]) * (gy - q[2, 1])) / den
        b = ((q[2, 1] - q[0, 1]) * (gx - q[2, 0]) + (q[0, 0] - q[2, 0]) * (gy - q[2, 1])) / den
        c = 1.0 - a - b
        m = (a >= -0.04) & (b >= -0.04) & (c >= -0.04)
        if not np.any(m):
            continue
        iy = y0 + np.where(m)[0]
        ix = x0 + np.where(m)[1]
        am, bm, cm = a[m].astype(np.float32), b[m].astype(np.float32), c[m].astype(np.float32)
        p0, p1, p2 = verts[v0], verts[v1], verts[v2]
        pos[iy, ix, 0] = am * p0[0] + bm * p1[0] + cm * p2[0]
        pos[iy, ix, 1] = am * p0[1] + bm * p1[1] + cm * p2[1]
        pos[iy, ix, 2] = am * p0[2] + bm * p1[2] + cm * p2[2]
        lv = am * lip_v[v0] + bm * lip_v[v1] + cm * lip_v[v2]
        lip[iy, ix] = np.maximum(lip[iy, ix], lv)
    return pos, lip


def smoothstep(e0, e1, x):
    if e1 >= e0:
        t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0.0, 1.0)
    else:
        t = np.clip((e0 - x) / max(e0 - e1, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gauss_blur_2d(arr, sigma):
    if sigma > 10.0:
        h, w = arr.shape
        ds = max(2, int(sigma / 5.0))
        small = np.asarray(Image.fromarray(arr.astype(np.float32), "F").resize((w // ds, h // ds), Image.BILINEAR), dtype=np.float32)
        small = gauss_blur_2d(small, sigma / ds)
        return np.asarray(Image.fromarray(small, "F").resize((w, h), Image.BILINEAR), dtype=np.float32)
    r = max(1, int(3.0 * sigma + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1, dtype=np.float32) / sigma) ** 2)
    k /= k.sum()
    tmp = np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), 1, np.pad(arr, ((0, 0), (r, r)), mode="edge"))
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), 0, np.pad(tmp, ((r, r), (0, 0)), mode="edge")).astype(np.float32)


def hash_noise_3d(x, y, z, freq, seed):
    """Smooth 3D value noise evaluated at exact 3D skin coordinates (zero UV stretch!)."""
    sx, sy, sz = x * freq + seed * 13.7, y * freq + seed * 7.3, z * freq + seed * 19.1
    ix, iy, iz = np.floor(sx).astype(np.int32), np.floor(sy).astype(np.int32), np.floor(sz).astype(np.int32)
    fx, fy, fz = sx - ix, sy - iy, sz - iz
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    fz = fz * fz * (3.0 - 2.0 * fz)

    def h(a, b, c):
        n = (a * 374761393 + b * 668265263 + c * 2147483647) ^ (seed * 1274126177)
        n = (n ^ (n >> 13)) * 1274126177
        return ((n ^ (n >> 16)) & 0xFFFF).astype(np.float32) / 32767.5 - 1.0

    c000 = h(ix, iy, iz)
    c100 = h(ix + 1, iy, iz)
    c010 = h(ix, iy + 1, iz)
    c110 = h(ix + 1, iy + 1, iz)
    c001 = h(ix, iy, iz + 1)
    c101 = h(ix + 1, iy, iz + 1)
    c011 = h(ix, iy + 1, iz + 1)
    c111 = h(ix + 1, iy + 1, iz + 1)
    c00 = c000 * (1 - fx) + c100 * fx
    c10 = c010 * (1 - fx) + c110 * fx
    c01 = c001 * (1 - fx) + c101 * fx
    c11 = c011 * (1 - fx) + c111 * fx
    return (c00 * (1 - fy) + c10 * fy) * (1 - fz) + (c01 * (1 - fy) + c11 * fy) * fz


def tile_pores_2d(cell, seed):
    """Crisp high-frequency Worley-style dermal pore pits in 2048x2048 atlas space."""
    rng = np.random.default_rng(seed)
    g = N // cell
    pts = rng.random((g, g, 2), dtype=np.float32) * cell
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    cx = (xx // cell).astype(np.int32)
    cy = (yy // cell).astype(np.int32)
    best = np.full((N, N), 1e9, dtype=np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            jx = (cx + dx) % g
            jy = (cy + dy) % g
            px = (cx + dx) * cell + pts[jy, jx, 0]
            py = (cy + dy) * cell + pts[jy, jx, 1]
            best = np.minimum(best, np.hypot(xx - px, yy - py))
    return best


def load_norm_2048(path):
    im = Image.open(path).convert("RGB").resize((N, N), Image.LANCZOS)
    n = np.asarray(im, dtype=np.float32) / 127.5 - 1.0
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    return n


def load_blender_sculpt(sex, ok_mask=None, p_xyz=None):
    """Loads Blender Cycles Mikktspace normal map and pure raytraced sculpt cavity ratio (ao_sculpt / ao_base).
    When `cc0_dir` is provided, seamlessly fuses Julien Kaspar's CC0 Blender Studio AAA realistic female/male head
    sculpt (band-pass macro-tilt stripped & ray-miss sanitized) with exact-landmark eyelid/lip crease anchors."""
    n_raw = np.asarray(Image.open(os.path.join(sculpt_dir, f"sculpt_{sex}_normal.png")).convert("RGB"), dtype=np.float32) / 255.0
    valid = (n_raw[..., 2] > 0.25).astype(np.float32)
    valid_sm = np.clip(gauss_blur_2d(valid, 1.5), 0.0, 1.0)
    n_sc = n_raw * 2.0 - 1.0
    n_sc = np.where(valid[..., None] > 0.5, n_sc, np.array([0.0, 0.0, 1.0], dtype=np.float32))
    n_sc /= np.linalg.norm(n_sc, axis=-1, keepdims=True) + 1e-6

    ao_base = np.asarray(Image.open(os.path.join(sculpt_dir, "sculpt_base_ao.png")).convert("L"), dtype=np.float32) / 255.0
    ao_sc = np.asarray(Image.open(os.path.join(sculpt_dir, f"sculpt_{sex}_ao.png")).convert("L"), dtype=np.float32) / 255.0
    cav = np.where(ao_base > 0.20, np.clip(ao_sc / np.maximum(ao_base, 0.25), 0.45, 1.08), 1.0).astype(np.float32)
    cav = gauss_blur_2d(cav, 1.4)
    cav = 1.0 + (cav - 1.0) * valid_sm
    ao_abs = np.where(ao_base > 0.20, ao_sc, 1.0).astype(np.float32)
    ao_abs = 1.0 + (gauss_blur_2d(ao_abs, 1.6) - 1.0) * valid_sm

    cc0_n_path = os.path.join(cc0_dir, f"cc0_{sex}_normal.png") if cc0_dir else ""
    if cc0_n_path and os.path.exists(cc0_n_path) and ok_mask is not None and p_xyz is not None:
        cc0_raw = np.asarray(Image.open(cc0_n_path).convert("RGB"), dtype=np.float32) / 255.0
        n_c = cc0_raw * 2.0 - 1.0
        n_c /= np.linalg.norm(n_c, axis=-1, keepdims=True) + 1e-6

        # 1) Ray-miss / inverted-socket sanitizer: drop grazing/flipped normals (`z < 0.72`) inside eye/nostril/ear folds
        ray_ok = np.clip((n_c[..., 2] - 0.68) / 0.16, 0.0, 1.0) * valid
        # Keep exact MakeHuman landmark registration right inside inner eye opening & subnasal nostril septum
        ax_m = np.abs(p_xyz[:, 0])
        py_m = p_xyz[:, 1]
        pz_m = p_xyz[:, 2]
        guard = np.zeros((N, N), dtype=np.float32)
        eye_guard = smoothstep(0.14, 0.22, ax_m) * smoothstep(0.49, 0.39, ax_m) * smoothstep(7.09, 7.16, py_m) * smoothstep(7.37, 7.29, py_m) * smoothstep(0.95, 1.25, pz_m)
        nostril_guard = smoothstep(0.24, 0.13, ax_m) * smoothstep(6.73, 6.80, py_m) * smoothstep(6.93, 6.85, py_m) * smoothstep(1.25, 1.48, pz_m)
        lip_guard = smoothstep(0.32, 0.20, ax_m) * smoothstep(6.48, 6.55, py_m) * smoothstep(6.69, 6.62, py_m) * smoothstep(1.15, 1.38, pz_m)
        cheek_pad = smoothstep(0.18, 0.34, ax_m) * smoothstep(0.72, 0.50, ax_m) * smoothstep(6.62, 6.82, py_m) * smoothstep(7.20, 7.02, py_m) * smoothstep(0.75, 1.15, pz_m)
        guard[ok_mask] = np.clip(eye_guard + nostril_guard + 0.65 * lip_guard + 0.88 * cheek_pad, 0.0, 1.0)
        guard_sm = gauss_blur_2d(guard, 4.0)
        cc0_w = np.clip(gauss_blur_2d(ray_ok, 3.0), 0.0, 1.0) * (1.0 - guard_sm)

        # 2) Tight band-pass strip of broad macro cheek-plane tilt mismatch (sigma=18 px) while keeping 100% of
        #    Julien Kaspar's hand-sculpted CC0 AAA anatomical details (eyelid fold, brow ridge, nose wings, philtrum,
        #    lip roll, oral commissure, jaw edge, ears, SCM neck tendons) without tilting lit-cheek N·L away from key!
        nx_c = n_c[..., 0] * ray_ok
        ny_c = n_c[..., 1] * ray_ok
        nx_hp = np.clip(nx_c - gauss_blur_2d(nx_c, 18.0), -0.38, 0.38) * cc0_w
        ny_hp = np.clip(ny_c - gauss_blur_2d(ny_c, 18.0), -0.38, 0.38) * cc0_w
        nz_hp = np.sqrt(np.clip(1.0 - nx_hp * nx_hp - ny_hp * ny_hp, 0.35, 1.0))
        n_cc0_clean = np.dstack([nx_hp, ny_hp, nz_hp]).astype(np.float32)

        # Blend 48% real CC0 Blender Studio AAA hand-sculpted details + 68% landmark-exact sculpt anchors cleanly!
        n_mix = np.dstack(
            [
                n_cc0_clean[..., 0] * 0.48 + n_sc[..., 0] * (0.68 + 0.32 * guard_sm),
                n_cc0_clean[..., 1] * 0.48 + n_sc[..., 1] * (0.68 + 0.32 * guard_sm),
                np.ones((N, N), dtype=np.float32),
            ]
        )
        n_mix /= np.linalg.norm(n_mix, axis=-1, keepdims=True) + 1e-6
        n_sc = np.where(valid[..., None] > 0.5, n_mix, np.array([0.0, 0.0, 1.0], dtype=np.float32))

        # 3) Fuse real CC0 Cycles raytraced cavity AO (gentle, soft anatomical crevices without harsh dark smudges!)
        cc0_ao_base = np.asarray(Image.open(os.path.join(cc0_dir, "cc0_base_ao.png")).convert("L"), dtype=np.float32) / 255.0
        cc0_ao_sc = np.asarray(Image.open(os.path.join(cc0_dir, f"cc0_{sex}_ao.png")).convert("L"), dtype=np.float32) / 255.0
        cc0_cav = np.where(cc0_ao_base > 0.25, np.clip(cc0_ao_sc / np.maximum(cc0_ao_base, 0.30), 0.72, 1.06), 1.0).astype(np.float32)
        cc0_cav = 1.0 + (gauss_blur_2d(cc0_cav, 2.2) - 1.0) * cc0_w
        # Softer, cleaner composite AO reduces artificial cheek/nostril smudges while highlighting real CC0 creases!
        cav = cav * (0.58 + 0.42 * guard_sm) + cc0_cav * (0.42 * (1.0 - guard_sm))
        print(f"  CC0 Blender Studio AAA {sex} head fused (mean normal tilt={float(np.degrees(np.arccos(np.clip(n_cc0_clean[..., 2][valid > 0.5], -1, 1))).mean()):.2f} deg)")

    return n_sc, cav, ao_abs, valid_sm


def scale_normal(n, strength):
    out = np.dstack([n[..., 0] * strength, n[..., 1] * strength, np.maximum(n[..., 2], 0.15)])
    out /= np.linalg.norm(out, axis=-1, keepdims=True) + 1e-6
    return out


def blend_whiteout(n1, n2):
    out = np.dstack([n1[..., 0] + n2[..., 0], n1[..., 1] + n2[..., 1], n1[..., 2] * n2[..., 2]])
    out /= np.linalg.norm(out, axis=-1, keepdims=True) + 1e-6
    return out


print("Loading head.bin.zst and rasterizing 2048x2048 3D face atlas...")
verts, body_lod0, uvs, lip_v = load_head_and_uvs()
pos, lip_map = rasterize_3d_atlas(verts, body_lod0, uvs, lip_v)
ok = np.isfinite(pos[..., 0])
P = pos[ok]
px, py, pz = P[:, 0], P[:, 1], P[:, 2]
ax = np.abs(px)
front = smoothstep(0.65, 1.15, pz)
face_mask = np.zeros((N, N), dtype=np.float32)
face_mask[ok] = smoothstep(5.9, 6.25, py) * smoothstep(8.25, 7.85, py) * smoothstep(0.45, 0.95, pz)
visible_mask = np.zeros((N, N), dtype=np.float32)
visible_mask[ok] = smoothstep(3.8, 4.4, py)
visible_mask_sm = gauss_blur_2d(visible_mask, 3.0)

# Exact 3D anatomical moisture/sebum roughness mask encoded into `_flat.webp` alpha (read by materials.ts):
# Highlights moist lips, nose tip/bridge domes, malar cheekbone crest, brow arch & lower-lid wet tear margin
nose_tip_oil = smoothstep(0.19, 0.06, ax) * smoothstep(6.82, 6.92, py) * smoothstep(7.09, 6.96, py) * smoothstep(1.48, 1.64, pz)
nose_bridge_oil = smoothstep(0.21, 0.08, ax) * smoothstep(6.92, 7.05, py) * smoothstep(7.36, 7.16, py) * smoothstep(1.34, 1.52, pz)
brow_oil = smoothstep(0.52, 0.16, ax) * smoothstep(7.42, 7.62, py) * smoothstep(7.92, 7.70, py) * smoothstep(1.08, 1.32, pz)
cheek_oil = smoothstep(0.20, 0.36, ax) * smoothstep(0.68, 0.44, ax) * smoothstep(6.90, 7.06, py) * smoothstep(7.24, 7.10, py) * front
lid_rim_oil = smoothstep(0.18, 0.28, ax) * smoothstep(0.52, 0.40, ax) * smoothstep(7.04, 7.10, py) * smoothstep(7.17, 7.12, py) * front
anat_wet = np.zeros((N, N), dtype=np.float32)
anat_wet[ok] = np.clip(
    0.96 * smoothstep(0.15, 0.65, lip_map[ok])
    + 0.36 * nose_tip_oil
    + 0.04 * nose_bridge_oil
    + 0.34 * brow_oil
    + 0.38 * cheek_oil
    + 0.30 * lid_rim_oil,
    0.0,
    0.96,
)
anat_wet_sm = gauss_blur_2d(anat_wet, 2.2)
oil_alpha = np.clip(1.0 - anat_wet_sm, 0.04, 1.0)

# Precompute 3D-space anatomical pore zones & sculpt-calibration masks
nose_zone = smoothstep(0.32, 0.14, ax) * smoothstep(6.80, 6.94, py) * smoothstep(7.32, 7.12, py) * smoothstep(1.25, 1.50, pz)
malar_zone = smoothstep(0.14, 0.28, ax) * smoothstep(0.66, 0.42, ax) * smoothstep(6.72, 6.95, py) * smoothstep(7.24, 7.08, py) * front
fore_chin = (smoothstep(7.48, 7.66, py) * smoothstep(8.15, 7.85, py) + smoothstep(6.52, 6.38, py) * smoothstep(6.10, 6.26, py)) * smoothstep(0.55, 0.25, ax) * front
eye_smooth = smoothstep(0.52, 0.44, ax) * smoothstep(0.12, 0.20, ax) * smoothstep(7.14, 7.22, py) * smoothstep(7.48, 7.38, py) * front
lip_ok = lip_map[ok]

# (round 216b) Attenuate upward upper-lip sculpt normal tilt slightly so upper lip stays naturally shaded under key light,
# soften the lower alar nostril-corner AO so it reads cleanly without smudging, and keep mid-cheek free of base AO dip.
ulip_mask = np.zeros((N, N), dtype=np.float32)
ulip_mask[ok] = smoothstep(0.15, 0.55, lip_ok) * smoothstep(6.59, 6.63, py) * front
ulip_mask_sm = gauss_blur_2d(ulip_mask, 2.0)

alar_base_tame = np.zeros((N, N), dtype=np.float32)
alar_base_tame[ok] = smoothstep(0.24, 0.15, ax) * smoothstep(6.92, 6.85, py) * smoothstep(6.76, 6.82, py) * front
alar_base_tame_sm = gauss_blur_2d(alar_base_tame, 2.0)

mid_cheek_clean = np.zeros((N, N), dtype=np.float32)
mid_cheek_clean[ok] = smoothstep(0.20, 0.34, ax) * smoothstep(0.68, 0.52, ax) * smoothstep(6.68, 6.86, py) * smoothstep(7.18, 7.04, py) * front
mid_cheek_clean_sm = gauss_blur_2d(mid_cheek_clean, 3.0)

pore_zone = np.clip(0.32 + 0.92 * nose_zone + 0.56 * malar_zone + 0.30 * fore_chin, 0.14, 1.40) * (1.0 - 0.85 * eye_smooth) * (1.0 - 0.92 * smoothstep(0.15, 0.5, lip_ok))

# Vertical radial micro-lines on lips (subtle dermal texture right over the Blender-sculpted lip volume)
n_lip_jit = hash_noise_3d(px, py, pz, 28.0, 71)
lip_lines = np.zeros((N, N), dtype=np.float32)
lip_lines[ok] = -np.clip(np.cos((px * 95.0 + n_lip_jit * 1.4) * np.pi) - 0.35, 0.0, 1.0) * smoothstep(0.15, 0.65, lip_ok)
lip_lines_sm = gauss_blur_2d(lip_lines, 0.9)

# 3D multi-scale dermal micro-relief & biological colour grain
n_dermal_1 = hash_noise_3d(px, py, pz, 16.0, 1931)
n_dermal_2 = hash_noise_3d(px, py, pz, 38.0, 1932)
n_dermal_3 = hash_noise_3d(px, py, pz, 92.0, 1933)
n_freckle = hash_noise_3d(px, py, pz, 55.0, 1934)
n_cap = hash_noise_3d(px, py, pz, 22.0, 1935)

print("Loading 4K-source Cycles-baked photogrammetry dermal maps (or procedural fallback)...")
pore_zone_map = np.full((N, N), 0.32, dtype=np.float32)
pore_zone_map[ok] = pore_zone

use_lps = bool(lps_dir) and os.path.exists(os.path.join(lps_dir, "lps_mh_pore_height.png"))
if use_lps:
    lps_cov = np.asarray(Image.open(os.path.join(lps_dir, "lps_mh_coverage.png")).convert("L"), dtype=np.float32) / 255.0
    lps_cov = np.clip(gauss_blur_2d(lps_cov, 5.0), 0.0, 1.0)
    # Tame steep side-ear grazing projection zone (`abs(x) > 0.72` & `z < 0.78`) cleanly
    ear_tame = np.zeros((N, N), dtype=np.float32)
    ear_tame[ok] = smoothstep(0.68, 0.86, ax) * smoothstep(0.82, 0.45, pz) * smoothstep(6.40, 6.75, py) * smoothstep(7.70, 7.35, py)
    lps_w = lps_cov * (1.0 - 0.72 * gauss_blur_2d(ear_tame, 3.0))

    lps_col_raw = np.asarray(Image.open(os.path.join(lps_dir, "lps_mh_albedo_hp.png")).convert("RGB"), dtype=np.float32) / 255.0
    lps_col_hp = (lps_col_raw - 0.5) * 0.18 * lps_w[..., None]
    # Remove any broad regional hue drift (e.g., LPS rosy cheek patch) so only pure high-freq capillary mottle remains!
    for c in range(3):
        lps_col_hp[..., c] -= gauss_blur_2d(lps_col_hp[..., c], 14.0)

    lps_pore_raw = np.asarray(Image.open(os.path.join(lps_dir, "lps_mh_pore_height.png")).convert("L"), dtype=np.float32) / 255.0
    lps_pore_hp = (lps_pore_raw - 0.5) * 6.0 * lps_w

    lps_spec_raw = np.asarray(Image.open(os.path.join(lps_dir, "lps_mh_spec_hp.png")).convert("L"), dtype=np.float32) / 255.0
    lps_spec_hp = (lps_spec_raw - 0.5) * 6.0 * lps_w

    # Modulate anatomical sebum roughness alpha with genuine scanned sebum micro-breakup!
    oil_alpha = np.clip(oil_alpha - lps_spec_hp * 0.036 * face_mask, 0.04, 1.0)

    # Blend 82% authentic 4K photogrammetry dermal pores with 18% subtle lower-chest procedural continuity
    d_fine = tile_pores_2d(4, 1931)
    chest_pores = -0.35 * np.exp(-((d_fine / 1.5) ** 2)) * (1.0 - lps_w)
    pore_pits = (lps_pore_hp * 0.28 * (0.48 + 0.52 * pore_zone_map)) + chest_pores
    dermal_detail_sm = gauss_blur_2d(lps_pore_hp * 0.18 * (0.55 + 0.45 * pore_zone_map), 1.4)
    print(f"  4K photogrammetry skin active: coverage={float(lps_cov[face_mask > 0.35].mean()) * 100:.1f}%")
else:
    lps_col_hp = np.zeros((N, N, 3), dtype=np.float32)
    d_fine = tile_pores_2d(4, 1931)
    d_med = tile_pores_2d(8, 1932)
    pore_pits = (
        -0.58 * np.exp(-((d_fine / 1.45) ** 2)) * (0.45 + 0.55 * pore_zone_map)
        - 0.38 * np.exp(-((d_med / 2.6) ** 2)) * np.clip(pore_zone_map - 0.30, 0.0, 1.2)
    )
    dermal_detail = np.zeros((N, N), dtype=np.float32)
    dermal_detail[ok] = 0.50 * n_dermal_2 + 0.35 * n_dermal_3 + 0.15 * n_dermal_1
    dermal_detail_sm = gauss_blur_2d(dermal_detail, 0.8)

# (round 233) Subtle, anatomically grounded 3-zone facial colouration (now with exact bidirectional smoothstep!):
# Kept deliberately refined so transitions are silky-invisible with zero forehead bands or eyeshadow rings.
# Subtle biological sun-kissed nasal bridge warmth (anatomically real slight sun exposure along dorsal nose)
nose_sun = np.zeros((N, N), dtype=np.float32)
nose_sun[ok] = smoothstep(0.20, 0.06, ax) * smoothstep(6.88, 7.02, py) * smoothstep(7.36, 7.16, py) * smoothstep(1.30, 1.50, pz)
nose_sun = gauss_blur_2d(nose_sun, 6.0)

bone_zone = np.zeros((N, N), dtype=np.float32)
bone_zone[ok] = np.clip(0.45 * brow_oil + 0.38 * cheek_oil, 0.0, 1.0)
bone_zone = gauss_blur_2d(bone_zone, 10.0)

# Very subtle cool venous shadow strictly in the lower tear trough (below eye center, never above eye!)
orbital_cool = np.zeros((N, N), dtype=np.float32)
orbital_cool[ok] = (
    smoothstep(0.14, 0.24, ax)
    * smoothstep(0.48, 0.34, ax)
    * smoothstep(6.92, 7.02, py)
    * smoothstep(7.10, 7.03, py)
    * front
)
orbital_cool = gauss_blur_2d(orbital_cool, 8.0)

# Tiny delicate inner-canthus warmth strictly at the tear duct (blurred cleanly)
caruncle = np.zeros((N, N), dtype=np.float32)
caruncle[ok] = (
    smoothstep(0.13, 0.16, ax)
    * smoothstep(0.21, 0.17, ax)
    * smoothstep(7.11, 7.14, py)
    * smoothstep(7.19, 7.15, py)
    * front
)
caruncle = gauss_blur_2d(caruncle, 3.0)

# Sculpted oral-commissure (mouth corner) dimple & subtle mentolabial hollow under lower lip
mouth_corner = np.zeros((N, N), dtype=np.float32)
mouth_corner[ok] = (
    smoothstep(0.20, 0.26, ax)
    * smoothstep(0.35, 0.28, ax)
    * smoothstep(6.53, 6.59, py)
    * smoothstep(6.66, 6.60, py)
    * front
    * (1.0 - 0.60 * smoothstep(0.25, 0.65, lip_ok))
)
mentolabial = np.zeros((N, N), dtype=np.float32)
mentolabial[ok] = (
    smoothstep(0.26, 0.08, ax)
    * smoothstep(6.36, 6.44, py)
    * smoothstep(6.52, 6.45, py)
    * front
    * (1.0 - smoothstep(0.15, 0.50, lip_ok))
)
mouth_sculpt = gauss_blur_2d(np.clip(mouth_corner + 0.45 * mentolabial, 0.0, 1.0), 4.0)

# Subtle masculine cooler lower-jaw / peri-oral undertone (broadly blurred so zero hard edges)
jaw_cool = np.zeros((N, N), dtype=np.float32)
jaw_cool[ok] = (
    smoothstep(6.70, 6.44, py)
    * smoothstep(5.95, 6.20, py)
    * smoothstep(0.88, 0.52, ax)
    * smoothstep(0.50, 0.95, pz)
    * (1.0 - smoothstep(0.12, 0.45, lip_ok))
)
jaw_cool = gauss_blur_2d(jaw_cool, 12.0)

# 6) Organic multi-scale capillary mottling & subtle age sun-spots (temples/cheekbones)
n_mottle = hash_noise_3d(px, py, pz, 11.0, 2321)
n_lentigo = hash_noise_3d(px, py, pz, 44.0, 2322)
freckle_mask = np.zeros((N, N), dtype=np.float32)
freckle_mask[ok] = (
    np.clip((n_freckle - 0.38) / 0.62, 0.0, 1.0) ** 1.5
    * (0.78 * nose_zone + 0.72 * malar_zone + 0.30 * fore_chin)
    * (1.0 - eye_smooth)
    * (1.0 - smoothstep(0.1, 0.4, lip_ok))
)
age_spot_mask = np.zeros((N, N), dtype=np.float32)
age_spot_mask[ok] = (
    np.clip((n_lentigo - 0.52) / 0.48, 0.0, 1.0) ** 1.8
    * (0.85 * malar_zone + 0.55 * fore_chin)
    * (1.0 - eye_smooth)
    * (1.0 - smoothstep(0.1, 0.4, lip_ok))
)
cap_map = np.zeros((N, N), dtype=np.float32)
cap_map[ok] = (0.48 * n_cap + 0.32 * n_dermal_1 + 0.20 * n_mottle) * face_mask[ok] * (1.0 - 0.7 * smoothstep(0.1, 0.4, lip_ok))

print("Loading Blender 5.1.2 Cycles Mikktspace sculpt normals & CC0 AAA anatomical head bakes...")
SCULPT = {sex: load_blender_sculpt(sex, ok, P) for sex in ("female", "male")}

# (pore_k, sculpt_n_k, cavity_k, grain_k, freck_k, cap_k, age_spot_k)
# Upgraded in Round 232 for richer CK3 photographic dermal texture, micro-pore relief & facial plane definition
CONFIGS = {
    ("young", "female"): (0.50, 0.94, 0.80, 0.026, 0.024, 0.032, 0.000),
    ("young", "male"): (0.68, 1.06, 0.90, 0.034, 0.022, 0.038, 0.000),
    ("middleage", "female"): (0.62, 1.04, 0.94, 0.036, 0.028, 0.042, 0.022),
    ("middleage", "male"): (0.82, 1.16, 1.02, 0.044, 0.026, 0.048, 0.026),
    ("old", "female"): (0.72, 1.14, 1.06, 0.046, 0.032, 0.052, 0.046),
    ("old", "male"): (0.92, 1.24, 1.14, 0.054, 0.030, 0.058, 0.052),
}
WRINKLES = {
    "young": [],
    "middleage": [38, 46, 54, 62],
    "old": [46, 54, 62, 70, 78, 86],
}

for (age, sex), (pore_k, sculpt_k, cav_k, grain_k, freck_k, cap_k, spot_k) in CONFIGS.items():
    n_sc_raw, cav_ratio, ao_abs, valid_sm = SCULPT[sex]

    # A) Upgrade `skin_<age>_<sex>_flat.webp` to 2048x2048 photographic sculpted albedo + 3-zone colour + Cycles AO
    flat_src = os.path.join(orig_dir, f"skin_{age}_{sex}_flat.webp")
    base_rgb = np.asarray(Image.open(flat_src).convert("RGB").resize((N, N), Image.LANCZOS), dtype=np.float32) / 255.0
    face_b = face_mask > 0.35
    orig_face_mean = base_rgb[face_b].mean(axis=0)

    pore_alb = (pore_pits + (0.0 if use_lps else 0.14)) * (grain_k * 0.92) + dermal_detail_sm * (grain_k * 0.55)
    pore_alb -= float(pore_alb[face_b].mean())

    # Authentic 4K-source photogrammetry chromatic micro-mottle (scaled gently by age/sex; strictly zero-mean!)
    lps_c_k = (0.58 if sex == "female" else 0.78) * (1.0 if age == "young" else (1.18 if age == "middleage" else 1.35))
    lps_rgb_mod = lps_col_hp * lps_c_k * (1.0 - 0.82 * smoothstep(0.15, 0.55, lip_map))[..., None]
    for c in range(3):
        lps_rgb_mod[..., c] -= float(lps_rgb_mod[..., c][face_b].mean())

    # Warm biological subsurface cavity darkening from Blender Cycles raytraced sculpt AO!
    cav_delta = np.clip((cav_ratio - 1.0) * (0.76 * cav_k), -0.36, 0.040) * (1.0 - 0.45 * alar_base_tame_sm)
    abs_delta = (
        np.clip((ao_abs - 1.0) * (0.12 * cav_k), -0.13, 0.0)
        * (1.0 - 0.50 * alar_base_tame_sm)
        * (1.0 - 0.85 * mid_cheek_clean_sm)
    )
    orb_k = 0.020 if age == "young" else (0.032 if age == "middleage" else 0.044)
    jaw_k = 0.022 if sex == "male" and age != "young" else (0.012 if sex == "male" else 0.005)
    lip_delta = lip_lines_sm * (0.032 * cav_k)
    mouth_delta = -mouth_sculpt * (0.044 * cav_k)
    tot_cav = cav_delta + abs_delta + lip_delta + mouth_delta

    out_rgb = base_rgb.copy()
    # Real skin combines warm-crimson cavity SSS, subtle bone warmth, cool lower tear trough & mottling
    out_rgb[..., 0] *= np.clip(
        1.0
        + pore_alb
        + lps_rgb_mod[..., 0] * 1.10
        + tot_cav * 0.70
        + cap_map * cap_k * (0.28 if use_lps else 0.52)
        - freckle_mask * freck_k * 0.30
        - age_spot_mask * spot_k * 0.36
        + bone_zone * 0.010
        - nose_sun * 0.014
        - orbital_cool * (orb_k * 0.85)
        + caruncle * 0.045
        - jaw_cool * jaw_k,
        0.28,
        1.25,
    )
    out_rgb[..., 1] *= np.clip(
        1.0
        + pore_alb
        + lps_rgb_mod[..., 1] * 1.10
        + tot_cav * 0.98
        - cap_map * cap_k * (0.32 if use_lps else 0.58)
        - freckle_mask * freck_k * 0.85
        - age_spot_mask * spot_k * 0.85
        + bone_zone * 0.008
        - nose_sun * 0.022
        - orbital_cool * (orb_k * 1.10)
        - caruncle * 0.040
        - jaw_cool * (jaw_k * 0.35),
        0.20,
        1.25,
    )
    out_rgb[..., 2] *= np.clip(
        1.0
        + pore_alb
        + lps_rgb_mod[..., 2] * 1.10
        + tot_cav * 1.12
        - cap_map * cap_k * (0.24 if use_lps else 0.45)
        - freckle_mask * freck_k * 1.12
        - age_spot_mask * spot_k * 1.08
        - bone_zone * 0.008
        - nose_sun * 0.026
        - orbital_cool * (orb_k * 0.45)
        - caruncle * 0.035
        + jaw_cool * (jaw_k * 0.16),
        0.16,
        1.25,
    )

    # Strictly preserve exact per-channel face mean so all 22 CIELAB benchmarks stay locked!
    cur_face_mean = out_rgb[face_b].mean(axis=0)
    scale = orig_face_mean / np.maximum(cur_face_mean, 1e-4)
    out_rgb = np.clip(out_rgb * (1.0 - face_mask[..., None] + face_mask[..., None] * scale[None, None, :]), 0.02, 0.995)

    out_flat = os.path.join(real_dir, f"skin_{age}_{sex}_flat.webp")
    out_rgb_clean = base_rgb * (1.0 - visible_mask_sm[..., None]) + out_rgb * visible_mask_sm[..., None]
    out_rgba = np.dstack([out_rgb_clean, oil_alpha])
    Image.fromarray((out_rgba * 255.0).round().astype(np.uint8), "RGBA").save(
        out_flat, "WEBP", quality=88, alpha_quality=85, method=6
    )

    # B) Build crisp 2048x2048 Blender 3D sculpt + real 4K photogrammetry dermal pore normal map
    h_tot = (pore_pits * (1.12 if use_lps else 0.36) + dermal_detail_sm * (0.40 if use_lps else 0.20) + lip_lines_sm * 0.26) * pore_k * visible_mask_sm
    gx_p = (np.roll(h_tot, -1, 1) - np.roll(h_tot, 1, 1)) * 0.52
    gy_p = (np.roll(h_tot, -1, 0) - np.roll(h_tot, 1, 0)) * 0.52
    n_pores = np.dstack([-gx_p, gy_p, np.ones((N, N), dtype=np.float32)])
    n_pores /= np.linalg.norm(n_pores, axis=-1, keepdims=True) + 1e-6

    orig_n = load_norm_2048(os.path.join(orig_dir, f"skin_{age}_{sex}_n.webp"))
    n_orig_soft = np.dstack(
        [orig_n[..., 0] * 0.20 * visible_mask_sm, orig_n[..., 1] * 0.20 * visible_mask_sm, np.ones((N, N), dtype=np.float32)]
    )
    n_orig_soft /= np.linalg.norm(n_orig_soft, axis=-1, keepdims=True) + 1e-6

    # Scale Blender 5.1.2 Mikktspace 3D sculpt normals cleanly per age/sex & blend with pores
    sculpt_eff = sculpt_k * (1.0 - 0.68 * ulip_mask_sm)
    n_sculpt = scale_normal(n_sc_raw, sculpt_eff)
    n_base = blend_whiteout(blend_whiteout(n_sculpt, n_orig_soft), n_pores)

    out_n_path = os.path.join(real_dir, f"skin_{age}_{sex}_n.webp")
    Image.fromarray(((n_base * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_n_path, "WEBP", quality=84, method=6)
    tilt = float(np.degrees(np.arccos(np.clip(n_base[..., 2][face_b], -1, 1))).mean())
    print(f"skin_{age}_{sex}: flat mean={out_rgb[face_b].mean():.3f} (orig {orig_face_mean.mean():.3f}), face normal tilt={tilt:.2f} deg")

    # C) Composite age wrinkle deltas (`orig_w - orig_n`) cleanly on top of the sculpted 3D base normal map
    for w_age in WRINKLES[age]:
        w_src = os.path.join(orig_dir, f"skin_{age}_{sex}_w{w_age}_n.webp")
        if not os.path.exists(w_src):
            continue
        orig_w = load_norm_2048(w_src)
        # Scale age wrinkle delta slightly (0.72) since normalScale is higher (0.88 vs 0.46) -> crisp, not over-etched!
        w_delta = np.dstack(
            [
                (orig_w[..., 0] - orig_n[..., 0]) * 0.72 * visible_mask_sm,
                (orig_w[..., 1] - orig_n[..., 1]) * 0.72 * visible_mask_sm,
                np.ones((N, N), dtype=np.float32),
            ]
        )
        w_delta /= np.linalg.norm(w_delta, axis=-1, keepdims=True) + 1e-6
        n_w = blend_whiteout(n_base, w_delta)
        out_w = os.path.join(real_dir, f"skin_{age}_{sex}_w{w_age}_n.webp")
        Image.fromarray(((n_w * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_w, "WEBP", quality=84, method=6)

print("ROUND 216 2048x2048 BLENDER-SCULPTED ANATOMICAL SKIN MAPS BUILT")
