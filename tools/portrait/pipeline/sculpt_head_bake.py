# (round 216) High-poly 3D anatomical facial & neck sculpting + Blender 5.1.2 Cycles Mikktspace normal & cavity AO baker.
# Builds the exact MakeHuman body mesh from `head.bin.zst` + `uvs.txt.zst` (filtering degenerate cross-island seam
# triangles), subdivides the portrait-visible head/neck/chest region via Catmull-Clark level 3 (~220K smooth faces),
# computes exact Mikktspace per-loop tangent frames on the unsculpted smooth base, sculpts real 3D CK3-grade anatomy
# (supratarsal upper-eyelid fold & hood, lower-lid orbicularis roll & tear trough, cartilaginous alar nose wings &
# bridge planes, philtrum columns, crisp vermilion lip rims & oral commissure pockets, mentolabial sulcus, zygomatic &
# jaw planes, ear helix/concha, sternocleidomastoid neck tendons, suprasternal hollow & clavicles) anchored to exact
# `head.bin.zst` landmarks, and bakes:
#   1) 100% artefact-free 2048x2048 OpenGL tangent-space sculpt normal maps (exact Mikktspace projection -> zero cage
#      ray misses, zero cross-hits inside mouth/nostrils, zero low-poly faceting, exact alignment on the 90°-rotated UV)
#   2) 2048x2048 Cycles raytraced `ShaderNodeAmbientOcclusion` maps (2.2 cm local anatomical cavity reach) on both
#      unsculpted base and sculpted head so `skin_hd.py` extracts pure sculpt micro-cavity occlusion cleanly.
#
# Usage: blender --background --python tools/portrait/pipeline/sculpt_head_bake.py -- <public_portrait_dir> <out_dir>
import os
import struct
import subprocess
import sys
import time

import bmesh
import bpy
import numpy as np


def parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1 :] if "--" in argv else argv[1:]
    if len(args) < 2:
        raise SystemExit("usage: blender -b -P sculpt_head_bake.py -- <public_portrait_dir> <out_dir>")
    return args[0], args[1]


def load_head_and_uvs(pub_dir):
    real_dir = os.path.join(pub_dir, "real")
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
    assert body_lod0 is not None
    uv_txt = subprocess.check_output(["zstd", "-dc", os.path.join(real_dir, "uvs.txt.zst")]).decode()
    uvs = []
    for line in uv_txt.splitlines():
        vals = [float(x) for x in line.split()]
        # OpenGL / Blender UV space (v=0 bottom, v=1 top), matching uvpos.py & Three.js
        uvs.append([(vals[i], vals[i + 1]) for i in range(0, len(vals) - 1, 2)])
    return verts, body_lod0, uvs


def pick_tri_uvs(uvs, v0, v1, v2):
    none = [(0.0, 0.0)]
    l0 = uvs[v0] if v0 < len(uvs) and uvs[v0] else none
    l1 = uvs[v1] if v1 < len(uvs) and uvs[v1] else none
    l2 = uvs[v2] if v2 < len(uvs) and uvs[v2] else none
    best = (l0[0], l1[0], l2[0])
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
    max_edge = max(
        np.hypot(best[0][0] - best[1][0], best[0][1] - best[1][1]),
        np.hypot(best[1][0] - best[2][0], best[1][1] - best[2][1]),
        np.hypot(best[2][0] - best[0][0], best[2][1] - best[0][1]),
    )
    return best, max_edge


def build_base_subdiv_mesh(name, verts, tris, uvs, subsurf_levels=3):
    """Builds exact portrait-visible MakeHuman mesh with clean UV seam handling and Catmull-Clark subdivision."""
    # Keep portrait-visible head + neck + upper chest (y > 3.55) AND drop the handful of hidden inner-mouth /
    # inner-socket triangles that jump across distant UV islands (UV edge > 0.14).
    keep_tris = []
    keep_uvs = []
    skipped_seam = 0
    for fi in range(len(tris)):
        v0, v1, v2 = int(tris[fi, 0]), int(tris[fi, 1]), int(tris[fi, 2])
        if verts[v0, 1] < 3.55 and verts[v1, 1] < 3.55 and verts[v2, 1] < 3.55:
            continue
        tu, max_e = pick_tri_uvs(uvs, v0, v1, v2)
        if max_e > 0.14:
            skipped_seam += 1
            continue
        keep_tris.append((v0, v1, v2))
        keep_uvs.append(tu)
    print(f"[{name}] Kept {len(keep_tris)} low-poly portrait tris (filtered {skipped_seam} cross-island seam tris)")

    keep_tris_arr = np.array(keep_tris, dtype=np.int32)
    used = np.unique(keep_tris_arr)
    remap = np.full(len(verts), -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    local_v = verts[used]
    local_f = remap[keep_tris_arr]

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(local_v.tolist(), [], local_f.tolist())
    mesh.update()

    uv_layer = mesh.uv_layers.new(name="UVMap")
    uv_data = uv_layer.data
    for fi, poly in enumerate(mesh.polygons):
        # Match exact loop vertex indices so UV assignment never depends on polygon winding order
        v_map = {int(local_f[fi, k]): keep_uvs[fi][k] for k in range(3)}
        for li in poly.loop_indices:
            uv_data[li].uv = v_map[mesh.loops[li].vertex_index]
        poly.use_smooth = True
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    # Apply Catmull-Clark subdivision so we sculpt & bake directly on a silky ~200K-face mesh
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    sub = obj.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = subsurf_levels
    sub.render_levels = subsurf_levels
    sub.uv_smooth = "PRESERVE_CORNERS"
    bpy.ops.object.modifier_apply(modifier=sub.name)

    # Triangulate cleanly so `calc_tangents()` runs without n-gons and every face has exact Mikktspace tangents
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.update()
    print(f"[{name}] High-poly smooth base: {len(obj.data.vertices)} verts, {len(obj.data.polygons)} tris")
    return obj


def smoothstep(e0, e1, x):
    if e1 >= e0:
        t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0.0, 1.0)
    else:
        t = np.clip((e0 - x) / max(e0 - e1, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def seg_dist_2d(ax, y, polyline):
    best = np.full_like(ax, 1e9)
    along = np.zeros_like(ax)
    side = np.zeros_like(ax)
    segs = [(polyline[i], polyline[i + 1]) for i in range(len(polyline) - 1)]
    lens = [float(np.hypot(b[0] - a[0], b[1] - a[1])) for a, b in segs]
    tot = sum(lens) + 1e-9
    acc = 0.0
    for (a, b), sl in zip(segs, lens):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((ax - a[0]) * dx + (y - a[1]) * dy) / l2, 0.0, 1.0)
        rx = ax - (a[0] + t * dx)
        ry = y - (a[1] + t * dy)
        d = np.hypot(rx, ry)
        m = d < best
        best[m] = d[m]
        along[m] = (acc + t[m] * sl) / tot
        side[m] = np.sign(-dy * rx[m] + dx * ry[m])
        acc += sl
    env = smoothstep(0.0, 0.16, along) * smoothstep(0.0, 0.16, 1.0 - along)
    return best, env, side, along


def seg_dist_3d(ax, y, z, polyline3):
    best = np.full_like(ax, 1e9)
    along = np.zeros_like(ax)
    segs = [(polyline3[i], polyline3[i + 1]) for i in range(len(polyline3) - 1)]
    lens = [float(np.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)) for a, b in segs]
    tot = sum(lens) + 1e-9
    acc = 0.0
    for (a, b), sl in zip(segs, lens):
        dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        l2 = dx * dx + dy * dy + dz * dz + 1e-12
        t = np.clip(((ax - a[0]) * dx + (y - a[1]) * dy + (z - a[2]) * dz) / l2, 0.0, 1.0)
        rx = ax - (a[0] + t * dx)
        ry = y - (a[1] + t * dy)
        rz = z - (a[2] + t * dz)
        d = np.sqrt(rx * rx + ry * ry + rz * rz)
        m = d < best
        best[m] = d[m]
        along[m] = (acc + t[m] * sl) / tot
        acc += sl
    env = smoothstep(0.0, 0.15, along) * smoothstep(0.0, 0.15, 1.0 - along)
    return best, env, along


def extract_mikktspace_frames(base_obj):
    """Computes exact Mikktspace (T, B, N) per loop on the unsculpted smooth high-poly mesh."""
    mesh = base_obj.data
    mesh.calc_tangents(uvmap="UVMap")
    nl = len(mesh.loops)
    T = np.empty(nl * 3, dtype=np.float32)
    B = np.empty(nl * 3, dtype=np.float32)
    N = np.empty(nl * 3, dtype=np.float32)
    mesh.loops.foreach_get("tangent", T)
    mesh.loops.foreach_get("bitangent", B)
    mesh.loops.foreach_get("normal", N)
    T = T.reshape(nl, 3)
    B = B.reshape(nl, 3)
    N = N.reshape(nl, 3)
    T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-8
    B /= np.linalg.norm(B, axis=1, keepdims=True) + 1e-8
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-8
    mesh.free_tangents()
    return T, B, N


def compute_sculpt_displacement(P, male: bool):
    """Computes true 3D CK3 anatomical displacement (base units: 0.01 = 1 mm) anchored to head.bin.zst landmarks."""
    px, py, pz = P[:, 0], P[:, 1], P[:, 2]
    ax = np.abs(px)
    face_front = smoothstep(1.02, 1.32, pz)
    disp = np.zeros(len(P), dtype=np.float32)
    m_k = 1.0 if male else 0.0

    # -------------------------------------------------------------------------
    # 1. PERIORBITAL, EYELID & CRANIAL BROW/TEMPLE SCULPTURE (Round 236)
    #    Inner corner: (0.161, 7.276, 1.400), upper lid mid: (0.311, 7.331, 1.411)
    #    Lower lid mid: (0.311, 7.240, 1.405), outer corner: (0.439, 7.287, 1.358)
    # -------------------------------------------------------------------------
    eye_z = smoothstep(1.18, 1.34, pz)
    # 1a) Supratarsal upper-eyelid fold crease (tapered cleanly past medial canthus so zero UV-fold pinch!)
    up_crease_pts = [
        (0.180, 7.316),
        (0.224, 7.354),
        (0.296, 7.376),
        (0.376, 7.368),
        (0.436, 7.334),
        (0.468, 7.298),
    ]
    d_uc, e_uc, s_uc, _ = seg_dist_2d(ax, py, up_crease_pts)
    inner_lid_safe = smoothstep(0.172, 0.214, ax)
    disp -= (0.024 + 0.003 * m_k) * np.exp(-((d_uc / 0.0145) ** 2)) * e_uc * inner_lid_safe * eye_z
    above_uc = d_uc * s_uc
    # Plump pre-septal overhanging upper-lid hood cushion curving organically up into the orbital rim
    disp += (
        (0.020 + 0.004 * m_k)
        * np.exp(-(((above_uc - 0.026) / 0.027) ** 2))
        * e_uc
        * (above_uc > 0.0)
        * eye_z
    )
    # Soft pretarsal lid cushion just below the crease wrapping the eyeball
    disp += 0.0085 * np.exp(-(((above_uc + 0.017) / 0.015) ** 2)) * e_uc * inner_lid_safe * (above_uc < 0.0) * eye_z

    # 1b) Lower-lid orbicularis roll & smooth infraorbital tear-trough contour (broad, organic, non-ringed)
    lo_roll_pts = [
        (0.178, 7.234),
        (0.240, 7.212),
        (0.312, 7.206),
        (0.388, 7.220),
        (0.436, 7.258),
    ]
    d_lr, e_lr, _, _ = seg_dist_2d(ax, py, lo_roll_pts)
    disp += (0.0125 - 0.001 * m_k) * np.exp(-((d_lr / 0.020) ** 2)) * e_lr * eye_z

    tear_pts = [
        (0.162, 7.216),
        (0.226, 7.176),
        (0.314, 7.164),
        (0.402, 7.184),
        (0.464, 7.235),
    ]
    d_tt, e_tt, _, _ = seg_dist_2d(ax, py, tear_pts)
    disp -= (0.0125 + 0.003 * m_k) * np.exp(-((d_tt / 0.025) ** 2)) * e_tt * eye_z

    # 1c) Medial canthus recess, supraorbital brow arch, glabellar dip, frontal eminence & temporal fossa
    disp -= 0.011 * np.exp(-(((ax - 0.162) / 0.022) ** 2 + ((py - 7.274) / 0.020) ** 2)) * eye_z
    brow_pts = [
        (0.105, 7.455),
        (0.225, 7.495),
        (0.365, 7.500),
        (0.485, 7.460),
        (0.555, 7.390),
    ]
    d_br, e_br, _, _ = seg_dist_2d(ax, py, brow_pts)
    disp += (0.013 + 0.015 * m_k) * np.exp(-((d_br / 0.052) ** 2)) * e_br * smoothstep(1.06, 1.32, pz)
    disp -= (0.009 + 0.005 * m_k) * np.exp(-((ax / 0.062) ** 2 + ((py - 7.415) / 0.058) ** 2)) * face_front
    # Subtle frontal bone eminence & lateral temporal fossa break the smooth MakeHuman egg cranium
    disp += (0.0065 + 0.002 * m_k) * np.exp(
        -(((ax - 0.23) / 0.15) ** 2 + ((py - 7.72) / 0.14) ** 2 + ((pz - 1.24) / 0.22) ** 2)
    )
    disp -= (0.009 + 0.004 * m_k) * np.exp(
        -(((ax - 0.60) / 0.11) ** 2 + ((py - 7.44) / 0.13) ** 2 + ((pz - 0.96) / 0.16) ** 2)
    )

    # -------------------------------------------------------------------------
    # 2. ORGANIC CARTILAGINOUS NOSE SCULPTURE (zero stiff parallel sidewall grooves)
    # -------------------------------------------------------------------------
    ala_groove_pts = [
        (0.130, 6.976, 1.505),
        (0.178, 6.942, 1.472),
        (0.186, 6.888, 1.470),
        (0.150, 6.840, 1.498),
        (0.108, 6.820, 1.530),
    ]
    d_ag, e_ag, _ = seg_dist_3d(ax, py, pz, ala_groove_pts)
    disp -= (0.021 + 0.003 * m_k) * np.exp(-((d_ag / 0.0175) ** 2)) * e_ag

    # Plump alar wing cartilage dome just inside the groove
    disp += (
        (0.0155 + 0.003 * m_k)
        * np.exp(-(((ax - 0.140) / 0.034) ** 2 + ((py - 6.895) / 0.036) ** 2 + ((pz - 1.535) / 0.068) ** 2))
    )
    # Smooth anatomical nasal dorsum + organically flaring nasojugal slope + soft twin tip cartilage domes
    bridge_pts = [(0.0, 7.285), (0.0, 7.120), (0.0, 6.945)]
    d_nb, e_nb, _, _ = seg_dist_2d(ax, py, bridge_pts)
    disp += (0.0062 + 0.007 * m_k) * np.exp(-((d_nb / 0.040) ** 2)) * e_nb * smoothstep(1.36, 1.52, pz)
    side_pts = [(0.106, 7.220), (0.128, 7.080), (0.158, 6.970)]
    d_ns, e_ns, _, _ = seg_dist_2d(ax, py, side_pts)
    disp -= (0.0065 + 0.003 * m_k) * np.exp(-((d_ns / 0.042) ** 2)) * e_ns * smoothstep(1.30, 1.46, pz)
    disp += 0.0085 * np.exp(-(((ax - 0.040) / 0.034) ** 2 + ((py - 6.912) / 0.032) ** 2)) * smoothstep(1.55, 1.65, pz)

    # -------------------------------------------------------------------------
    # 3. NATURAL MOUTH PLANES, PHILTRUM & CHIN SCULPTURE
    # -------------------------------------------------------------------------
    mouth_z = smoothstep(1.32, 1.48, pz)
    ph_pts = [(0.046, 6.790), (0.054, 6.742), (0.062, 6.698)]
    d_ph, e_ph, _, _ = seg_dist_2d(ax, py, ph_pts)
    disp += 0.011 * np.exp(-((d_ph / 0.018) ** 2)) * e_ph * smoothstep(1.42, 1.54, pz)
    disp -= 0.010 * np.exp(-((ax / 0.034) ** 2 + ((py - 6.742) / 0.046) ** 2)) * smoothstep(1.42, 1.54, pz)

    # Soft anatomical white-roll vermilion rim (natural light catch, never a harsh stenciled ring)
    ulip_rim = [(0.0, 6.682), (0.060, 6.698), (0.142, 6.666), (0.226, 6.612)]
    d_ur, e_ur, _, _ = seg_dist_2d(ax, py, ulip_rim)
    disp += 0.009 * np.exp(-((d_ur / 0.013) ** 2)) * (0.35 + 0.65 * e_ur) * mouth_z

    llip_rim = [(0.0, 6.498), (0.095, 6.506), (0.175, 6.544), (0.228, 6.598)]
    d_lr2, e_lr2, _, _ = seg_dist_2d(ax, py, llip_rim)
    disp += 0.0085 * np.exp(-((d_lr2 / 0.014) ** 2)) * (0.35 + 0.65 * e_lr2) * mouth_z

    # Central upper-lip tubercle & twin fleshy lower-lip pillows
    disp += 0.011 * np.exp(-((ax / 0.048) ** 2 + ((py - 6.638) / 0.027) ** 2)) * smoothstep(1.46, 1.56, pz)
    disp += 0.012 * np.exp(-(((ax - 0.075) / 0.064) ** 2 + ((py - 6.548) / 0.033) ** 2)) * smoothstep(1.42, 1.54, pz)

    # Soft organic oral commissure dimple + subtle broad modiolus cushion (no harsh sideways corner spikes)
    disp -= 0.013 * np.exp(-(((ax - 0.244) / 0.030) ** 2 + ((py - 6.602) / 0.026) ** 2)) * smoothstep(1.24, 1.38, pz)
    disp += 0.007 * np.exp(-(((ax - 0.290) / 0.042) ** 2 + ((py - 6.598) / 0.040) ** 2)) * smoothstep(1.20, 1.35, pz)

    # Smooth mentolabial chin sulcus & mentalis chin pad
    chin_sulc = [(0.0, 6.425), (0.095, 6.435), (0.185, 6.468)]
    d_cs, e_cs, _, _ = seg_dist_2d(ax, py, chin_sulc)
    disp -= (0.013 + 0.003 * m_k) * np.exp(-((d_cs / 0.027) ** 2)) * (0.45 + 0.55 * e_cs) * smoothstep(1.30, 1.46, pz)
    disp += (0.009 + 0.004 * m_k) * np.exp(-((ax / 0.145) ** 2 + ((py - 6.275) / 0.082) ** 2)) * smoothstep(1.28, 1.42, pz)

    # -------------------------------------------------------------------------
    # 4. BROAD CHEEKBONE, SUB-MALAR, JAWLINE & EAR CARTILAGE PLANES
    # -------------------------------------------------------------------------
    zygo_pts = [(0.34, 7.05, 1.26), (0.52, 7.12, 1.06), (0.68, 7.19, 0.80)]
    d_zy, e_zy, _ = seg_dist_3d(ax, py, pz, zygo_pts)
    disp += (0.0145 + 0.009 * m_k) * np.exp(-((d_zy / 0.095) ** 2)) * e_zy

    # Subtle buccal / sub-malar plane break right below cheekbone gives real sculpted 3D cheek planes
    disp -= (0.0060 + 0.007 * m_k) * np.exp(
        -(((ax - 0.48) / 0.115) ** 2 + ((py - 6.76) / 0.130) ** 2 + ((pz - 1.04) / 0.165) ** 2)
    )
    # Broad masseter / mandibular jaw angle plane
    disp += (0.006 + 0.012 * m_k) * np.exp(
        -(((ax - 0.55) / 0.098) ** 2 + ((py - 6.64) / 0.125) ** 2 + ((pz - 0.86) / 0.155) ** 2)
    )
    naso_pts = [(0.184, 6.91), (0.234, 6.81), (0.280, 6.69)]
    d_na, e_na, _, _ = seg_dist_2d(ax, py, naso_pts)
    disp -= (0.006 + 0.0025 * m_k) * np.exp(-((d_na / 0.026) ** 2)) * e_na * smoothstep(1.20, 1.38, pz)

    # Ear helix & concha cavity relief
    ear_helix = [(0.74, 7.16, 0.62), (0.81, 7.31, 0.48), (0.83, 7.18, 0.34), (0.80, 6.96, 0.36), (0.74, 6.82, 0.48)]
    d_eh, e_eh, _ = seg_dist_3d(ax, py, pz, ear_helix)
    disp += 0.016 * np.exp(-((d_eh / 0.027) ** 2)) * e_eh * smoothstep(0.66, 0.72, ax)
    disp -= 0.020 * np.exp(-(((ax - 0.75) / 0.048) ** 2 + ((py - 7.05) / 0.090) ** 2 + ((pz - 0.50) / 0.065) ** 2)) * smoothstep(0.66, 0.72, ax)

    # -------------------------------------------------------------------------
    # 5. ANATOMICAL BROAD SCM NECK BELLIES, POSTERIOR TRIANGLE & CLAVICLES
    # -------------------------------------------------------------------------
    neck_front = smoothstep(0.30, 0.66, pz)
    scm_pts = [(0.50, 6.18, 0.46), (0.37, 5.76, 0.62), (0.23, 5.44, 0.80), (0.11, 5.24, 0.94)]
    d_scm, e_scm, a_scm = seg_dist_3d(ax, py, pz, scm_pts)
    # Tapered organic muscle belly (broad 8.6 mm upper belly narrowing gracefully to 6.0 mm sternal tendon)
    scm_w = 0.086 - 0.026 * a_scm
    disp += (0.023 + 0.010 * m_k) * np.exp(-((d_scm / scm_w) ** 2)) * e_scm * neck_front

    # Broad lateral posterior-triangle neck hollow behind SCM & gentle anterior tracheal-side plane
    post_tri = [(0.54, 5.68, 0.60), (0.64, 5.48, 0.66), (0.80, 5.42, 0.66)]
    d_pt, e_pt, _ = seg_dist_3d(ax, py, pz, post_tri)
    disp -= (0.016 + 0.004 * m_k) * np.exp(-((d_pt / 0.105) ** 2)) * e_pt * smoothstep(0.32, 0.68, pz)

    ant_hol = [(0.24, 5.82, 0.74), (0.16, 5.56, 0.84)]
    d_ah, e_ah, _ = seg_dist_3d(ax, py, pz, ant_hol)
    disp -= (0.0085 + 0.003 * m_k) * np.exp(-((d_ah / 0.075) ** 2)) * e_ah * smoothstep(0.55, 0.82, pz)

    # Subtle male laryngeal prominence (Adam's apple) — zero on women/children
    if male:
        disp += 0.011 * np.exp(-((ax / 0.056) ** 2 + ((py - 5.76) / 0.058) ** 2)) * smoothstep(0.72, 0.90, pz)

    # Broad graceful suprasternal (jugular) notch
    disp -= (0.028 + 0.005 * m_k) * np.exp(-((ax / 0.105) ** 2 + ((py - 5.255) / 0.085) ** 2)) * smoothstep(0.68, 0.90, pz)

    # Broad smooth clavicles with soft supraclavicular fossa above & infraclavicular recess below
    clav_pts = [(0.14, 5.23, 0.95), (0.48, 5.28, 0.92), (0.86, 5.33, 0.80), (1.18, 5.36, 0.64)]
    d_cl, e_cl, _ = seg_dist_3d(ax, py, pz, clav_pts)
    disp += (0.026 + 0.005 * m_k) * np.exp(-((d_cl / 0.066) ** 2)) * e_cl * smoothstep(0.42, 0.74, pz)

    clav_sup = [(0.28, 5.35, 0.88), (0.58, 5.39, 0.82), (0.90, 5.43, 0.72)]
    d_csp, e_csp, _ = seg_dist_3d(ax, py, pz, clav_sup)
    disp -= (0.014 + 0.003 * m_k) * np.exp(-((d_csp / 0.074) ** 2)) * e_csp * smoothstep(0.45, 0.76, pz)

    clav_sub = [(0.24, 5.12, 0.98), (0.56, 5.16, 0.96), (0.92, 5.21, 0.85)]
    d_csb, e_csb, _ = seg_dist_3d(ax, py, pz, clav_sub)
    disp -= (0.015 + 0.003 * m_k) * np.exp(-((d_csb / 0.078) ** 2)) * e_csb * smoothstep(0.52, 0.82, pz)
    return disp


def setup_cycles():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.bake.margin = 12
    scene.render.bake.margin_type = "EXTEND"
    scene.render.bake.use_clear = True
    scene.render.bake.use_selected_to_active = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("BakeWorld")
    scene.view_settings.view_transform = "Raw"


def bake_emit_shader(obj, out_path, build_tree_fn, size=2048, samples=16):
    """Bakes a custom Cycles Emission shader directly on `obj` to a raw Non-Color PNG (zero cage artefacts!)."""
    t0 = time.time()
    bpy.context.scene.cycles.samples = samples
    img = bpy.data.images.new(name=os.path.basename(out_path), width=size, height=size, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"

    mat = bpy.data.materials.new(name=f"Bake_{img.name}")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    build_tree_fn(nt, emit)
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    nt.nodes.active = tex
    obj.data.materials.clear()
    obj.data.materials.append(mat)

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type="EMIT")

    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    print(f"Baked -> {out_path} ({samples} spp) in {time.time() - t0:.1f}s")
    bpy.data.images.remove(img)
    bpy.data.materials.remove(mat)


def bake_ao_map(obj, out_path, distance=0.22, samples=32):
    def build_ao(nt, emit):
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.samples = 16
        ao.only_local = True
        ao.inputs["Distance"].default_value = distance
        nt.links.new(ao.outputs["AO"], emit.inputs["Color"])

    bake_emit_shader(obj, out_path, build_ao, size=2048, samples=samples)


def bake_mikktspace_normal(sculpt_obj, T_base, B_base, N_base, out_path):
    """Projects sculpted smooth loop normals into exact Mikktspace base (T, B, N) and bakes cleanly via EMIT."""
    mesh = sculpt_obj.data
    nl = len(mesh.loops)
    v_idx = np.empty(nl, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", v_idx)
    nv = len(mesh.vertices)
    vn = np.empty(nv * 3, dtype=np.float32)
    mesh.vertices.foreach_get("normal", vn)
    VN = vn.reshape(nv, 3)
    VN /= np.linalg.norm(VN, axis=1, keepdims=True) + 1e-8
    N_sc = VN[v_idx]

    # Exact tangent-space projection relative to the smooth unsculpted base surface!
    tx = np.einsum("ij,ij->i", N_sc, T_base)
    ty = np.einsum("ij,ij->i", N_sc, B_base)
    tz = np.clip(np.einsum("ij,ij->i", N_sc, N_base), 0.05, 1.0)
    norm_l = np.sqrt(tx * tx + ty * ty + tz * tz) + 1e-8
    tx, ty, tz = tx / norm_l, ty / norm_l, tz / norm_l

    tilt = np.degrees(np.arccos(np.clip(tz, -1.0, 1.0)))
    print(f"[Mikktspace] Normal tilt: mean={tilt.mean():.2f} deg, p95={np.percentile(tilt, 95):.1f} deg, max={tilt.max():.1f} deg")

    rgba = np.empty((nl, 4), dtype=np.float32)
    rgba[:, 0] = np.clip(tx * 0.5 + 0.5, 0.0, 1.0)
    rgba[:, 1] = np.clip(ty * 0.5 + 0.5, 0.0, 1.0)
    rgba[:, 2] = np.clip(tz * 0.5 + 0.5, 0.0, 1.0)
    rgba[:, 3] = 1.0

    attr = mesh.color_attributes.get("SculptNormal")
    if attr is None:
        attr = mesh.color_attributes.new(name="SculptNormal", type="FLOAT_COLOR", domain="CORNER")
    attr.data.foreach_set("color", rgba.ravel())

    def build_norm(nt, emit):
        col = nt.nodes.new("ShaderNodeAttribute")
        col.attribute_name = "SculptNormal"
        nt.links.new(col.outputs["Color"], emit.inputs["Color"])

    bake_emit_shader(sculpt_obj, out_path, build_norm, size=2048, samples=4)


def run_sculpt_variant(base_obj, P_base, VN_base, T_base, B_base, N_base, male: bool, out_dir: str):
    tag = "male" if male else "female"
    sc_mesh = base_obj.data.copy()
    sc_mesh.name = f"Sculpt_{tag}"
    sc_obj = bpy.data.objects.new(sc_mesh.name, sc_mesh)
    bpy.context.collection.objects.link(sc_obj)

    disp = compute_sculpt_displacement(P_base, male=male)
    P_new = P_base + VN_base * disp[:, None]
    sc_mesh.vertices.foreach_set("co", P_new.ravel())
    sc_mesh.update()

    # 1 light smoothing pass removes any sub-pixel triangle ridges while keeping deep crisp folds
    bpy.ops.object.select_all(action="DESELECT")
    sc_obj.select_set(True)
    bpy.context.view_layer.objects.active = sc_obj
    sm = sc_obj.modifiers.new(name="MicroSmooth", type="SMOOTH")
    sm.factor = 0.22
    sm.iterations = 1
    bpy.ops.object.modifier_apply(modifier=sm.name)
    sc_mesh.update()
    print(f"[{tag}] Sculpt range: {disp.min()*100:.2f} mm .. {disp.max()*100:.2f} mm")

    bake_mikktspace_normal(sc_obj, T_base, B_base, N_base, os.path.join(out_dir, f"sculpt_{tag}_normal.png"))
    bake_ao_map(sc_obj, os.path.join(out_dir, f"sculpt_{tag}_ao.png"), distance=0.22, samples=24)

    bpy.data.objects.remove(sc_obj, do_unlink=True)
    bpy.data.meshes.remove(sc_mesh, do_unlink=True)


def main():
    pub_dir, out_dir = parse_args()
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    setup_cycles()

    verts, tris, uvs = load_head_and_uvs(pub_dir)
    base_obj = build_base_subdiv_mesh("HeadBaseSubdiv", verts, tris, uvs, subsurf_levels=3)

    # Extract unsculpted coordinates, vertex normals, and exact Mikktspace per-loop tangent frames
    nv = len(base_obj.data.vertices)
    co = np.empty(nv * 3, dtype=np.float32)
    vn = np.empty(nv * 3, dtype=np.float32)
    base_obj.data.vertices.foreach_get("co", co)
    base_obj.data.vertices.foreach_get("normal", vn)
    P_base = co.reshape(nv, 3).copy()
    VN_base = vn.reshape(nv, 3).copy()
    VN_base /= np.linalg.norm(VN_base, axis=1, keepdims=True) + 1e-8
    T_base, B_base, N_base = extract_mikktspace_frames(base_obj)

    # 1. Bake baseline unsculpted AO (distance = 2.2 cm local anatomical reach)
    bake_ao_map(base_obj, os.path.join(out_dir, "sculpt_base_ao.png"), distance=0.22, samples=24)

    # 2. Bake female/youth and male sculpted Mikktspace normal + raytraced cavity AO maps
    run_sculpt_variant(base_obj, P_base, VN_base, T_base, B_base, N_base, male=False, out_dir=out_dir)
    run_sculpt_variant(base_obj, P_base, VN_base, T_base, B_base, N_base, male=True, out_dir=out_dir)

    print("ROUND 216 BLENDER 5.1.2 MIKKTSPACE SCULPT & CAVITY AO BAKE COMPLETE")


if __name__ == "__main__":
    main()
