# (round 239) Extracts the official Blender Studio "Human Base Meshes" (CC0 Public Domain) realistic female
# (`GEO-body_female_realistic`, Multires-3 = 255K head vertices) and male (`GEO-body_male_realistic`) high-poly
# hand-sculpted AAA heads, aligns each via 16-landmark 3D biharmonic RBF warp onto MakeHuman's `head.bin.zst`
# topology, and bakes 2048x2048 Mikktspace tangent-space sculpt normals + 24-spp Cycles raytraced cavity AO
# (`cc0_{female,male}_{normal,ao}.png` + `cc0_base_ao.png`) directly onto MakeHuman's portrait UV atlas.
#
# Usage: blender --background <human_base_meshes_bundle.blend> --python \
#          tools/portrait/pipeline/blender_cc0_head_bake.py -- <public_portrait_dir> <out_dir>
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
        raise SystemExit("usage: blender -b bundle.blend -P blender_cc0_head_bake.py -- <pub_dir> <out_dir>")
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


def build_mh_target(verts, tris, uvs, subsurf_levels=2):
    keep_tris = []
    keep_uvs = []
    for fi in range(len(tris)):
        v0, v1, v2 = int(tris[fi, 0]), int(tris[fi, 1]), int(tris[fi, 2])
        if verts[v0, 1] < 3.55 and verts[v1, 1] < 3.55 and verts[v2, 1] < 3.55:
            continue
        tu, max_e = pick_tri_uvs(uvs, v0, v1, v2)
        if max_e > 0.14:
            continue
        keep_tris.append((v0, v1, v2))
        keep_uvs.append(tu)
    arr = np.array(keep_tris, dtype=np.int32)
    used = np.unique(arr)
    remap = np.full(len(verts), -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)

    bm = bmesh.new()
    bverts = [bm.verts.new(tuple(verts[vi].tolist())) for vi in used]
    bm.verts.ensure_lookup_table()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for (v0, v1, v2), (uv0, uv1, uv2) in zip(keep_tris, keep_uvs):
        try:
            f = bm.faces.new((bverts[remap[v0]], bverts[remap[v1]], bverts[remap[v2]]))
            f.smooth = True
            f.loops[0][uv_layer].uv = uv0
            f.loops[1][uv_layer].uv = uv1
            f.loops[2][uv_layer].uv = uv2
        except ValueError:
            pass
    mesh = bpy.data.meshes.new("MH_Target")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("MH_Target", mesh)
    bpy.context.collection.objects.link(obj)
    if subsurf_levels > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.levels = subsurf_levels
        mod.render_levels = subsurf_levels
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def fit_rbf_warp(src_pts, dst_pts, reg=0.03):
    n = len(src_pts)
    diff = src_pts[:, None, :] - src_pts[None, :, :]
    K = np.linalg.norm(diff, axis=-1) + np.eye(n) * reg
    P = np.hstack([np.ones((n, 1)), src_pts])
    M = np.zeros((n + 4, n + 4), dtype=np.float64)
    M[:n, :n] = K
    M[:n, n:] = P
    M[n:, :n] = P.T
    rhs = np.zeros((n + 4, 3), dtype=np.float64)
    rhs[:n, :] = dst_pts
    sol = np.linalg.solve(M, rhs)
    W, A = sol[:n], sol[n:]

    def apply_warp(pts):
        d = np.linalg.norm(pts[:, None, :] - src_pts[None, :, :], axis=-1)
        return d @ W + np.hstack([np.ones((len(pts), 1)), pts]) @ A

    return apply_warp


def extract_cc0_head(body_name, eye_l_name, eye_r_name, extra_subsurf=0):
    """Extracts high-res evaluated CC0 head/neck/chest bust in MakeHuman's Y-up +Z-forward decimeter frame."""
    deps = bpy.context.evaluated_depsgraph_get()
    o = bpy.data.objects[body_name]
    for m in o.modifiers:
        if m.type == "MULTIRES":
            m.levels = m.total_levels
    deps.update()
    el_c = np.array(bpy.data.objects[eye_l_name].matrix_world.translation[:], dtype=np.float64)
    er_c = np.array(bpy.data.objects[eye_r_name].matrix_world.translation[:], dtype=np.float64)
    cx = 0.5 * (el_c[0] + er_c[0])

    eo = o.evaluated_get(deps)
    me = eo.to_mesh()
    mat = np.array(eo.matrix_world, dtype=np.float64)
    nv = len(me.vertices)
    raw_co = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", raw_co)
    co = raw_co.reshape(nv, 3).astype(np.float64)
    co_w = co @ mat[:3, :3].T + mat[:3, 3]
    # Convert Blender (x, y, z) where -Y is front, +Z is up -> MH decimeters (x - cx, z, -y) * 10.0
    mh = np.column_stack([co_w[:, 0] - cx, co_w[:, 2], -co_w[:, 1]]) * 10.0
    el_m = np.array([el_c[0] - cx, el_c[2], -el_c[1]]) * 10.0
    er_m = np.array([er_c[0] - cx, er_c[2], -er_c[1]]) * 10.0

    # Keep bust (head + neck + upper chest: within 3.6 dm below eye level and |x| < 2.2 dm)
    eye_y = 0.5 * (el_m[1] + er_m[1])
    keep_v = (mh[:, 1] > eye_y - 3.6) & (np.abs(mh[:, 0]) < 2.3)

    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    tri_idx = np.empty(nt * 3, dtype=np.int32)
    me.loop_triangles.foreach_get("vertices", tri_idx)
    tris = tri_idx.reshape(nt, 3)
    eo.to_mesh_clear()

    tri_keep = keep_v[tris[:, 0]] & keep_v[tris[:, 1]] & keep_v[tris[:, 2]]
    tris = tris[tri_keep]
    used = np.unique(tris)
    remap = np.full(nv, -1, dtype=np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    pos = mh[used]
    tris_r = remap[tris]
    print(f"[{body_name}] Extracted CC0 bust: {len(pos)} verts, {len(tris_r)} tris (eye_y={eye_y:.3f})")
    return pos, tris_r, el_m, er_m, extra_subsurf


def detect_cc0_landmarks(pos, el, er):
    """Detects 16 symmetric anatomical 3D landmarks on a CC0 Blender Studio realistic head."""
    eye_y = 0.5 * (el[1] + er[1])
    eye_z = 0.5 * (el[2] + er[2])
    ipd = float(abs(el[0] - er[0]))
    mid = pos[np.abs(pos[:, 0]) < 0.08]

    def pick_max_z(y0, y1, zmin=-10.0, arr=mid):
        sub = arr[(arr[:, 1] >= y0) & (arr[:, 1] <= y1) & (arr[:, 2] >= zmin)]
        return sub[np.argmax(sub[:, 2])]

    def pick_min_z(y0, y1, zmin=-10.0, arr=mid):
        sub = arr[(arr[:, 1] >= y0) & (arr[:, 1] <= y1) & (arr[:, 2] >= zmin)]
        return sub[np.argmin(sub[:, 2])]

    crown = pos[np.argmax(pos[:, 1])]
    fore = pick_max_z(eye_y + 0.42, eye_y + 0.62, eye_z - 0.1)
    nasion = pick_min_z(eye_y - 0.12, eye_y + 0.10, eye_z - 0.05)
    nose = pick_max_z(eye_y - 0.52, eye_y - 0.18, eye_z)
    # Upper/lower mouth peak between nose and chin
    mouth = pick_max_z(nose[1] - 0.42, nose[1] - 0.22, eye_z - 0.15)
    chin = pick_max_z(nose[1] - 0.82, nose[1] - 0.50, eye_z - 0.30)
    # Front neck & suprasternal notch
    neck = pick_max_z(chin[1] - 0.75, chin[1] - 0.45, eye_z - 0.90)
    chest = pick_max_z(chin[1] - 1.55, chin[1] - 1.15, eye_z - 1.00)

    def sym_pt(x_t, y_t, zmin):
        r = pos[(pos[:, 0] > x_t - 0.14) & (pos[:, 0] < x_t + 0.14) & (pos[:, 1] > y_t - 0.14) & (pos[:, 1] < y_t + 0.14) & (pos[:, 2] > zmin)]
        p = r[np.argmax(r[:, 2])]
        return p

    cheek_l = sym_pt(ipd * 0.86, eye_y - 0.26, eye_z - 0.30)
    cheek_r = np.array([-cheek_l[0], cheek_l[1], cheek_l[2]])
    temp_l = sym_pt(ipd * 0.95, eye_y + 0.34, eye_z - 0.60)
    temp_r = np.array([-temp_l[0], temp_l[1], temp_l[2]])
    jaw_l_sub = pos[(pos[:, 0] > ipd * 0.72) & (pos[:, 1] > chin[1] + 0.05) & (pos[:, 1] < chin[1] + 0.38) & (pos[:, 2] > eye_z - 0.75) & (pos[:, 2] < eye_z - 0.15)]
    jaw_l = jaw_l_sub[np.argmax(jaw_l_sub[:, 0])]
    jaw_r = np.array([-jaw_l[0], jaw_l[1], jaw_l[2]])

    ear_band = pos[(pos[:, 1] > eye_y - 0.28) & (pos[:, 1] < eye_y + 0.22) & (pos[:, 2] < eye_z - 0.40)]
    ear_l = ear_band[np.argmax(ear_band[:, 0])]
    ear_r = np.array([-ear_l[0], ear_l[1], ear_l[2]])

    # Eye centers shifted slightly forward onto eyelid surface (+0.11 dm)
    el_s = el + np.array([0.0, 0.0, 0.11])
    er_s = er + np.array([0.0, 0.0, 0.11])

    return np.array(
        [
            crown, fore, nasion, nose, mouth, chin, neck, chest,
            el_s, er_s, cheek_l, cheek_r, temp_l, temp_r, jaw_l, jaw_r, ear_l, ear_r,
        ],
        dtype=np.float64,
    )


def mh_landmarks(mh_verts):
    def near(t):
        i = int(np.argmin(np.linalg.norm(mh_verts - np.array(t, dtype=np.float32), axis=-1)))
        return mh_verts[i].astype(np.float64)

    return np.array(
        [
            near([0.00, 8.44, 0.30]),   # crown
            near([0.00, 7.80, 1.32]),   # forehead
            near([0.00, 7.22, 1.46]),   # nasion
            near([0.00, 6.91, 1.68]),   # nose tip
            near([0.00, 6.59, 1.44]),   # mouth
            near([0.00, 6.18, 1.38]),   # chin
            near([0.00, 5.58, 0.76]),   # front neck
            near([0.00, 4.92, 0.74]),   # chest/suprasternal
            near([0.32, 7.26, 1.36]),   # left eye
            near([-0.32, 7.26, 1.36]),  # right eye
            near([0.55, 6.98, 1.24]),   # left cheek
            near([-0.55, 6.98, 1.24]),  # right cheek
            near([0.64, 7.58, 0.96]),   # left temple
            near([-0.64, 7.58, 0.96]),  # right temple
            near([0.56, 6.38, 0.72]),   # left jaw
            near([-0.56, 6.38, 0.72]),  # right jaw
            near([0.84, 7.05, 0.42]),   # left ear
            near([-0.84, 7.05, 0.42]),  # right ear
        ],
        dtype=np.float64,
    )


def build_warped_cc0_obj(name, pos, tris, extra_subsurf=0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(pos.tolist(), [], tris.tolist())
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if extra_subsurf > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.levels = extra_subsurf
        mod.render_levels = extra_subsurf
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def set_ao_material(obj, dist=0.22):
    mat = bpy.data.materials.new(f"AO_{obj.name}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 16
    ao.only_local = True
    ao.inputs["Distance"].default_value = dist
    nt.links.new(ao.outputs["AO"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def bake_normal(src_obj, dst_obj, out_path, size=2048):
    t0 = time.time()
    img = bpy.data.images.new(os.path.basename(out_path), width=size, height=size, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    # Neutral OpenGL normal (0.5, 0.5, 1.0) background so any missed pixels stay flat
    bg = np.tile(np.array([0.5, 0.5, 1.0, 1.0], dtype=np.float32), size * size)
    img.pixels.foreach_set(bg)

    mat = bpy.data.materials.new("BakeNormalTarget")
    mat.use_nodes = True
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    mat.node_tree.nodes.active = tex
    dst_obj.data.materials.clear()
    dst_obj.data.materials.append(mat)

    bpy.ops.object.select_all(action="DESELECT")
    src_obj.select_set(True)
    dst_obj.select_set(True)
    bpy.context.view_layer.objects.active = dst_obj

    bpy.context.scene.cycles.samples = 4
    bpy.ops.object.bake(
        type="NORMAL",
        normal_space="TANGENT",
        normal_r="POS_X",
        normal_g="POS_Y",
        normal_b="POS_Z",
        use_selected_to_active=True,
        cage_extrusion=0.14,
        max_ray_distance=0.28,
        margin=16,
        use_clear=False,
    )
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_path)} in {time.time() - t0:.1f}s")


def bake_ao(src_obj, dst_obj, out_path, size=2048, self_bake=False):
    t0 = time.time()
    img = bpy.data.images.new(os.path.basename(out_path), width=size, height=size, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.ones(size * size * 4, dtype=np.float32))

    if self_bake:
        set_ao_material(dst_obj, dist=0.22)
        tex = dst_obj.data.materials[0].node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        dst_obj.data.materials[0].node_tree.nodes.active = tex
        bpy.ops.object.select_all(action="DESELECT")
        dst_obj.select_set(True)
        bpy.context.view_layer.objects.active = dst_obj
        bpy.context.scene.cycles.samples = 16
        bpy.ops.object.bake(type="EMIT", use_selected_to_active=False, margin=16, use_clear=False)
    else:
        set_ao_material(src_obj, dist=0.22)
        mat = bpy.data.materials.new("BakeAOTarget")
        mat.use_nodes = True
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        mat.node_tree.nodes.active = tex
        dst_obj.data.materials.clear()
        dst_obj.data.materials.append(mat)
        bpy.ops.object.select_all(action="DESELECT")
        src_obj.select_set(True)
        dst_obj.select_set(True)
        bpy.context.view_layer.objects.active = dst_obj
        bpy.context.scene.cycles.samples = 16
        bpy.ops.object.bake(
            type="EMIT",
            use_selected_to_active=True,
            cage_extrusion=0.14,
            max_ray_distance=0.28,
            margin=16,
            use_clear=False,
        )

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "BW"
    scene.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_path)} in {time.time() - t0:.1f}s")


def main():
    pub_dir, out_dir = parse_args()
    os.makedirs(out_dir, exist_ok=True)

    # First extract both CC0 realistic busts from the open Blender Studio bundle BEFORE clearing scene!
    cc0_data = {}
    for sex, body_name, el_n, er_n, sub in [
        ("female", "GEO-body_female_realistic", "GEO-body_female_realistic.eye.L", "GEO-body_female_realistic.eye.R", 0),
        ("male", "GEO-body_male_realistic", "GEO-body_male_realistic.eye.L", "GEO-body_male_realistic.eye.R", 1),
    ]:
        cc0_data[sex] = extract_cc0_head(body_name, el_n, er_n, extra_subsurf=sub)

    # Start a clean empty scene for fast, exact Cycles baking
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    mh_verts, mh_tris, mh_uvs = load_head_and_uvs(pub_dir)
    mh_lm = mh_landmarks(mh_verts)
    mh_obj = build_mh_target(mh_verts, mh_tris, mh_uvs, subsurf_levels=2)

    # Bake base MakeHuman AO once for clean pure-sculpt cavity ratio extraction
    bake_ao(None, mh_obj, os.path.join(out_dir, "cc0_base_ao.png"), self_bake=True)

    for sex, (pos, tris, el, er, extra_sub) in cc0_data.items():
        src_lm = detect_cc0_landmarks(pos, el, er)
        warp = fit_rbf_warp(src_lm, mh_lm, reg=0.04)
        warped = warp(pos)
        err = np.linalg.norm(warp(src_lm) - mh_lm, axis=-1).max()
        print(f"[CC0 {sex}] 18-landmark RBF max residual: {err:.4f} dm")
        cc0_obj = build_warped_cc0_obj(f"CC0_{sex}", warped, tris, extra_subsurf=extra_sub)

        bake_normal(cc0_obj, mh_obj, os.path.join(out_dir, f"cc0_{sex}_normal.png"))
        bake_ao(cc0_obj, mh_obj, os.path.join(out_dir, f"cc0_{sex}_ao.png"), self_bake=False)
        bpy.data.objects.remove(cc0_obj, do_unlink=True)

    print("BLENDER STUDIO CC0 AAA HEAD CYCLES BAKE COMPLETE")


if __name__ == "__main__":
    main()
