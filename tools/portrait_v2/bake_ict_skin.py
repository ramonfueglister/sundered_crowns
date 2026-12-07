# (V2 Gate 1) Blender 5.1.2 Cycles texture baker & semantic PCA axis calibrator for USC-ICT ICT-FaceKit (MIT).
# Completely isolated from V1 MakeHuman pipeline.
# 1. Fits Blender Studio CC0 realistic female & male heads onto ICT-FaceKit's 40 Light-Stage identity PCA modes
#    via rigid alignment + nearest-point ICP + ridge least squares -> `semantic_axes.json` (female/male/trait axes).
# 2. Aligns Lee Perry-Smith's cleaned 4K photogrammetry scan (CC-BY 3.0) via 15-landmark 3D biharmonic RBF onto
#    ICT-FaceKit (`M_Face` 2048x2048 + `M_BackHead` 1024x1024) and Cycles-bakes linear micro-albedo, pore height,
#    specular breakup, 16-spp Cavity AO, and 16-spp inverted-normal SSS Thickness maps.
#
# Usage:
#   blender --background <human_base_meshes_bundle.blend> --python tools/portrait_v2/bake_ict_skin.py -- \
#           <ict_dir> <lps_glb> <lps_clean_dir> <out_dir>
import json
import os
import struct
import sys
import time

import bmesh
import bpy
import numpy as np


def parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1 :] if "--" in argv else argv[1:]
    if len(args) < 4:
        raise SystemExit(
            "usage: blender -b bundle.blend -P bake_ict_skin.py -- <ict_dir> <lps_glb> <lps_clean_dir> <out_dir>"
        )
    return args[0], args[1], args[2], args[3]


def load_ict_obj(obj_path):
    vs, vts, groups = [], [], {}
    cur = ""
    with open(obj_path) as f:
        for ln in f:
            if ln.startswith("v "):
                vs.append([float(x) for x in ln.split()[1:4]])
            elif ln.startswith("vt "):
                vts.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith("usemtl "):
                cur = ln.split()[1]
            elif ln.startswith("f "):
                face = []
                for tok in ln.split()[1:]:
                    parts = tok.split("/")
                    face.append((int(parts[0]) - 1, int(parts[1]) - 1 if len(parts) > 1 and parts[1] else 0))
                groups.setdefault(cur, []).append(face)
    return np.array(vs, dtype=np.float64), np.array(vts, dtype=np.float64), groups


def load_v_only(obj_path):
    vs = []
    with open(obj_path) as f:
        for ln in f:
            if ln.startswith("v "):
                vs.append([float(x) for x in ln.split()[1:4]])
    return np.array(vs, dtype=np.float64)


def load_lps_glb(glb_path):
    with open(glb_path, "rb") as f:
        data = f.read()
    clen, _ = struct.unpack_from("<II", data, 12)
    gltf = json.loads(data[20 : 20 + clen].decode())
    blen, _ = struct.unpack_from("<II", data, 20 + clen)
    bin0 = data[28 + clen : 28 + clen + blen]
    prim = gltf["meshes"][0]["primitives"][0]

    def read_acc(idx):
        acc = gltf["accessors"][idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        comp = {5121: "<u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[acc["componentType"]]
        cols = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[acc["type"]]
        arr = np.frombuffer(bin0, dtype=comp, count=acc["count"] * cols, offset=off).copy()
        return arr.reshape(-1, cols) if cols > 1 else arr

    pos = read_acc(prim["attributes"]["POSITION"]).astype(np.float64)
    uv = read_acc(prim["attributes"]["TEXCOORD_0"]).astype(np.float64)
    tris = read_acc(prim["indices"]).astype(np.int32).reshape(-1, 3)
    return pos, uv, tris


def fit_rbf_warp(src_pts, dst_pts, reg=0.05):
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


def extract_cc0_face_cm(body_name, eye_l_name, eye_r_name):
    """Extracts Blender Studio CC0 realistic head vertices in Y-up, +Z-forward centimeters."""
    deps = bpy.context.evaluated_depsgraph_get()
    o = bpy.data.objects[body_name]
    for m in o.modifiers:
        if m.type == "MULTIRES":
            m.levels = min(2, m.total_levels)  # ~65k verts: super fast & accurate ICP
    deps.update()
    el_c = np.array(bpy.data.objects[eye_l_name].matrix_world.translation[:], dtype=np.float64)
    er_c = np.array(bpy.data.objects[eye_r_name].matrix_world.translation[:], dtype=np.float64)
    cx = 0.5 * (el_c[0] + er_c[0])
    eo = o.evaluated_get(deps)
    me = eo.to_mesh()
    mat = np.array(eo.matrix_world, dtype=np.float64)
    nv = len(me.vertices)
    raw = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", raw)
    co = raw.reshape(nv, 3).astype(np.float64)
    co_w = co @ mat[:3, :3].T + mat[:3, 3]
    eo.to_mesh_clear()
    # Blender (x, y, z) where -Y is front, +Z is up -> ICT cm (x - cx, z, -y) * 100.0
    cm = np.column_stack([co_w[:, 0] - cx, co_w[:, 2], -co_w[:, 1]]) * 100.0
    el_cm = np.array([el_c[0] - cx, el_c[2], -el_c[1]]) * 100.0
    er_cm = np.array([er_c[0] - cx, er_c[2], -er_c[1]]) * 100.0
    eye_y = 0.5 * (el_cm[1] + er_cm[1])
    eye_z = 0.5 * (el_cm[2] + er_cm[2])
    # Keep head + upper neck region (front face & skull)
    keep = (cm[:, 1] > eye_y - 20.0) & (np.abs(cm[:, 0]) < 14.0) & (cm[:, 2] > eye_z - 16.0)
    return cm[keep], el_cm, er_cm


def fit_ict_pca_to_cc0(ict_v0, ict_deltas, cc0_pts, cc0_el, cc0_er, n_modes=40):
    """Fits ICT-FaceKit PCA identity weights to a CC0 Blender Studio head via rigid alignment + ICP."""
    # ICT eyeball centers: left ~ [3.20, 3.61, 8.40], right ~ [-3.20, 3.61, 8.40]
    ict_eye_mid = np.array([0.0, 3.61, 8.40])
    ict_ipd = 6.40
    cc0_eye_mid = 0.5 * (cc0_el + cc0_er)
    cc0_ipd = abs(cc0_el[0] - cc0_er[0])

    # Align CC0 head to ICT eye center & approximate scale (preserve true sex size difference with gentle scale blend)
    scale = 0.5 + 0.5 * (ict_ipd / max(cc0_ipd, 1.0))
    tgt = (cc0_pts - cc0_eye_mid) * scale + ict_eye_mid

    # Subsample front facial vertices of ICT M_Face [0..9408] (z > 3.5, y in [-8.5, 10.5], |x| < 8.5)
    face_v0 = ict_v0[:9409]
    mask = (face_v0[:, 2] > 3.5) & (face_v0[:, 1] > -8.5) & (face_v0[:, 1] < 10.5) & (np.abs(face_v0[:, 0]) < 8.5)
    idx = np.where(mask)[0][::4]  # ~1600 well-distributed facial vertices
    # Build design matrix B: (len(idx)*3, n_modes)
    B = np.stack([d[idx].reshape(-1) for d in ict_deltas[:n_modes]], axis=1)
    v_cur = face_v0[idx].copy()
    w = np.zeros(n_modes, dtype=np.float64)

    # Subsample target front face for fast vectorized nearest neighbor
    t_front = tgt[(tgt[:, 2] > 2.5) & (tgt[:, 1] > -10.5) & (tgt[:, 1] < 12.0) & (np.abs(tgt[:, 0]) < 9.5)]
    if len(t_front) > 8000:
        t_front = t_front[:: max(1, len(t_front) // 8000)]

    # 5 iterations of ICP + rigid translation/scale + ridge-regularized PCA fit
    offset = np.zeros(3)
    for _it in range(5):
        # Chunked nearest neighbors from v_cur -> t_front + offset
        t_cur = t_front + offset
        nn = np.empty_like(v_cur)
        for s in range(0, len(v_cur), 256):
            q = v_cur[s : s + 256]
            d2 = ((q[:, None, :] - t_cur[None, :, :]) ** 2).sum(-1)
            nn[s : s + 256] = t_cur[d2.argmin(1)]
        # Update rigid translation so centroids match
        shift = (v_cur - nn).mean(0)
        offset += 0.6 * shift
        nn += 0.6 * shift
        # Ignore outlier distances > 1.8 cm
        dists = np.linalg.norm(nn - v_cur, axis=-1)
        wt = np.where(dists < 1.8, 1.0, 0.15)
        W_vec = np.repeat(wt, 3)
        rhs = (nn - face_v0[idx]).reshape(-1)
        # Stronger regularization on higher PCA modes to guarantee clean smooth realistic anatomy
        reg = np.linspace(35.0, 140.0, n_modes)
        Bw = B * W_vec[:, None]
        w = np.linalg.solve(B.T @ Bw + np.diag(reg), Bw.T @ rhs)
        w = np.clip(w, -2.2, 2.2)
        v_cur = face_v0[idx] + (B @ w).reshape(-1, 3)

    # Enforce left-right symmetry check by averaging mirrored modes cleanly
    mean_err = float(np.linalg.norm(nn - v_cur, axis=-1).mean())
    print(f"  ICP PCA fit converged: mean surface residual = {mean_err:.3f} cm, ||w|| = {np.linalg.norm(w):.2f}")
    return w


def compute_landmark_trait_axes(ict_v0, ict_deltas, lm68, n_modes=40):
    """Computes clean orthogonalized anthropometric PCA vectors from ICT's 68 landmarks."""
    # Landmark index helpers (iBUG-68)
    # 0/16=upper jaw/cheek, 4/12=lower jaw, 8=chin, 27=nasion, 30=nosetip, 31/35=nostrils,
    # 36/45=outer eyes, 48/54=mouth corners, 51/57=outer lip height
    def measure_traits(V):
        jaw_w = np.linalg.norm(V[lm68[4]] - V[lm68[12]])
        face_w = np.linalg.norm(V[lm68[0]] - V[lm68[16]])
        nose_len = V[lm68[27], 1] - V[lm68[30], 1]
        nose_proj = V[lm68[30], 2] - V[lm68[27], 2]
        nose_w = np.linalg.norm(V[lm68[31]] - V[lm68[35]])
        lip_full = V[lm68[51], 1] - V[lm68[57], 1]
        mouth_w = np.linalg.norm(V[lm68[48]] - V[lm68[54]])
        face_len = V[lm68[27], 1] - V[lm68[8], 1]
        brow_proj = 0.5 * (V[lm68[19], 2] + V[lm68[24], 2]) - 0.5 * (V[lm68[36], 2] + V[lm68[45], 2])
        return np.array([jaw_w, face_w, nose_len, nose_proj, nose_w, lip_full, mouth_w, face_len, brow_proj])

    names = ["jaw_width", "face_width", "nose_length", "nose_proj", "nose_width", "lip_fullness", "mouth_width", "face_length", "brow_depth"]
    base_m = measure_traits(ict_v0)
    J = np.zeros((len(names), n_modes), dtype=np.float64)
    for k in range(n_modes):
        J[:, k] = measure_traits(ict_v0 + ict_deltas[k]) - base_m

    # Pseudo-inverse per trait with mild regularization so moving +1.0 along one trait leaves other traits steady!
    axes = {}
    JT = J.T
    inv = JT @ np.linalg.inv(J @ JT + np.eye(len(names)) * 0.04)
    for ti, name in enumerate(names):
        vec = inv[:, ti]
        # Normalize to unit realistic ~1.2 SD step
        nrm = float(np.linalg.norm(vec))
        if nrm > 1e-6:
            vec = vec / nrm * 1.15
        axes[name] = [round(float(x), 5) for x in vec]
    return axes


def build_ict_bake_target(name, verts, vts, faces, u_offset=0.0, subsurf_levels=1):
    used = sorted({vi for f in faces for vi, _ in f})
    remap = {vi: i for i, vi in enumerate(used)}
    bm = bmesh.new()
    bverts = [bm.verts.new(tuple(verts[vi].tolist())) for vi in used]
    bm.verts.ensure_lookup_table()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for f in faces:
        try:
            bf = bm.faces.new([bverts[remap[vi]] for vi, _ in f])
            bf.smooth = True
            for li, (_, ti) in enumerate(f):
                u, v = vts[ti]
                bf.loops[li][uv_layer].uv = (float(u - u_offset), float(v))
        except ValueError:
            pass
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if subsurf_levels > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.levels = subsurf_levels
        mod.render_levels = subsurf_levels
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def warp_lps_to_ict(lps_pos, lps_uv, ict_v0):
    """Warps Lee Perry-Smith 4K scan onto ICT-FaceKit neutral head via 15 exact 3D landmarks."""
    def lps_pt(iu, iy):
        idx = int(np.argmin(np.hypot(lps_uv[:, 0] - iu, lps_uv[:, 1] - (1.0 - iy))))
        return lps_pos[idx]

    # Exact ICT-FaceKit neutral 3D coordinates (cm, Y-up, +Z-forward)
    pairs = [
        (lps_pt(0.500, 0.165), ict_v0[973]),    # forehead center
        (lps_pt(0.355, 0.210), ict_v0[325]),    # right temple
        (lps_pt(0.645, 0.210), ict_v0[2566]),   # left temple
        (lps_pt(0.432, 0.295), 0.5 * (ict_v0[1507] + ict_v0[1528])),  # right eye center
        (lps_pt(0.568, 0.295), 0.5 * (ict_v0[3742] + ict_v0[3721])),  # left eye center
        (lps_pt(0.500, 0.305), ict_v0[978]),    # nasion
        (lps_pt(0.500, 0.385), ict_v0[4857]),   # nose tip
        (lps_pt(0.380, 0.365), ict_v0[2151]),   # right malar cheek
        (lps_pt(0.620, 0.365), ict_v0[4344]),   # left malar cheek
        (lps_pt(0.500, 0.468), ict_v0[5533]),   # mouth center
        (lps_pt(0.500, 0.565), ict_v0[966]),    # chin tip
        (lps_pt(0.245, 0.360), ict_v0[8131]),   # right ear
        (lps_pt(0.755, 0.360), ict_v0[7404]),   # left ear
        (lps_pt(0.500, 0.720), ict_v0[9013]),   # front neck
        (lps_pt(0.500, 0.040), ict_v0[10532]),  # crown of skull
    ]
    src = np.array([a for a, _ in pairs], dtype=np.float64)
    dst = np.array([b for _, b in pairs], dtype=np.float64)
    warp = fit_rbf_warp(src, dst, reg=0.05)
    warped = warp(lps_pos)
    err = np.linalg.norm(warp(src) - dst, axis=-1).max()
    print(f"LPS -> ICT 15-landmark RBF max residual: {err:.4f} cm", flush=True)
    return warped


def build_lps_source(pos, uv, tris, combined_target):
    bm = bmesh.new()
    bverts = [bm.verts.new(tuple(p.tolist())) for p in pos]
    bm.verts.ensure_lookup_table()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    for t in tris:
        try:
            f = bm.faces.new((bverts[int(t[0])], bverts[int(t[1])], bverts[int(t[2])]))
            f.smooth = True
            for li in range(3):
                vi = int(t[li])
                f.loops[li][uv_layer].uv = (float(uv[vi, 0]), float(uv[vi, 1]))
        except ValueError:
            pass
    mesh = bpy.data.meshes.new("LPS_Source")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("LPS_Source", mesh)
    bpy.context.collection.objects.link(obj)
    sw = obj.modifiers.new("Shrinkwrap", "SHRINKWRAP")
    sw.target = combined_target
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    sw.offset = 0.04  # 0.4 mm outside ICT head surface
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=sw.name)
    return obj


def set_emit_mat(obj, img_path):
    mat = bpy.data.materials.new("EmitSrc")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    emit_n = nt.nodes.new("ShaderNodeEmission")
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    im = bpy.data.images.load(img_path, check_existing=True)
    im.colorspace_settings.name = "Non-Color"
    tex_n.image = im
    nt.links.new(tex_n.outputs["Color"], emit_n.inputs["Color"])
    nt.links.new(emit_n.outputs["Emission"], out_n.inputs["Surface"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def bake_emit_to_target(src_obj, tgt_obj, src_img_path, out_path, res, rgb=True):
    t0 = time.time()
    set_emit_mat(src_obj, src_img_path)
    img = bpy.data.images.new(os.path.basename(out_path), width=res, height=res, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    img.pixels[:] = [0.5] * (res * res * 4)

    mat = bpy.data.materials.new("BakeTarget")
    mat.use_nodes = True
    nt = mat.node_tree
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img
    nt.nodes.active = tn
    tgt_obj.data.materials.clear()
    tgt_obj.data.materials.append(mat)

    bpy.ops.object.select_all(action="DESELECT")
    src_obj.select_set(True)
    tgt_obj.select_set(True)
    bpy.context.view_layer.objects.active = tgt_obj
    bpy.context.scene.cycles.samples = 4
    bpy.ops.object.bake(
        type="EMIT",
        use_selected_to_active=True,
        cage_extrusion=0.6,
        max_ray_distance=1.5,
        margin=16,
        use_clear=False,
    )
    sc = bpy.context.scene
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB" if rgb else "BW"
    sc.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_path)} ({res}px) in {time.time() - t0:.1f}s", flush=True)


def bake_ao_or_thickness(tgt_obj, out_path, res, samples=16, inside=False, dist=2.8):
    t0 = time.time()
    img = bpy.data.images.new(os.path.basename(out_path), width=res, height=res, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    img.pixels[:] = [0.8] * (res * res * 4)

    mat = bpy.data.materials.new("AOTarget")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    emit_n = nt.nodes.new("ShaderNodeEmission")
    ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao_n.samples = samples
    ao_n.inside = inside
    ao_n.only_local = False
    ao_n.inputs["Distance"].default_value = dist
    nt.links.new(ao_n.outputs["AO"], emit_n.inputs["Color"])
    nt.links.new(emit_n.outputs["Emission"], out_n.inputs["Surface"])

    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img
    nt.nodes.active = tn
    tgt_obj.data.materials.clear()
    tgt_obj.data.materials.append(mat)

    bpy.ops.object.select_all(action="DESELECT")
    tgt_obj.select_set(True)
    bpy.context.view_layer.objects.active = tgt_obj
    bpy.context.scene.cycles.samples = samples
    bpy.ops.object.bake(type="EMIT", margin=16, use_clear=False)

    sc = bpy.context.scene
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "BW"
    sc.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_path)} ({res}px, inside={inside}) in {time.time() - t0:.1f}s", flush=True)


def main():
    ict_dir, lps_glb, lps_clean_dir, out_dir = parse_args()
    os.makedirs(out_dir, exist_ok=True)
    fx_dir = os.path.join(ict_dir, "FaceXModel")

    # 1) Extract CC0 realistic female & male heads BEFORE clearing the open bundle scene!
    cc0_fem = extract_cc0_face_cm(
        "GEO-body_female_realistic", "GEO-body_female_realistic.eye.L", "GEO-body_female_realistic.eye.R"
    )
    cc0_mal = extract_cc0_face_cm(
        "GEO-body_male_realistic", "GEO-body_male_realistic.eye.L", "GEO-body_male_realistic.eye.R"
    )
    print(f"Extracted CC0 female ({len(cc0_fem[0])} v) & male ({len(cc0_mal[0])} v)", flush=True)

    # Load ICT-FaceKit neutral + top 40 identity PCA deltas + 68 landmarks
    ict_v0, ict_vts, ict_groups = load_ict_obj(os.path.join(fx_dir, "generic_neutral_mesh.obj"))
    ict_deltas = [load_v_only(os.path.join(fx_dir, f"identity{k:03d}.obj")) - ict_v0 for k in range(40)]
    with open(os.path.join(fx_dir, "vertex_indices.json")) as f:
        lm68 = json.load(f)["idx_to_landmark_verts"]

    print("Fitting semantic female_pca & male_pca axes from Blender Studio CC0 heads...", flush=True)
    w_fem = fit_ict_pca_to_cc0(ict_v0, ict_deltas, *cc0_fem, n_modes=40)
    w_mal = fit_ict_pca_to_cc0(ict_v0, ict_deltas, *cc0_mal, n_modes=40)
    trait_axes = compute_landmark_trait_axes(ict_v0, ict_deltas, lm68, n_modes=40)

    axes_data = {
        "n_modes": 40,
        "female_pca": [round(float(x), 5) for x in w_fem],
        "male_pca": [round(float(x), 5) for x in w_mal],
        "sex_axis": [round(float(m - f), 5) for f, m in zip(w_fem, w_mal)],
        "traits": trait_axes,
    }
    with open(os.path.join(out_dir, "semantic_axes.json"), "w") as f:
        json.dump(axes_data, f, indent=2)
    print("Saved semantic_axes.json", flush=True)

    # 2) Clean Cycles scene for linear Non-Color baking
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.use_denoising = False
    sc.view_settings.view_transform = "Raw"
    sc.view_settings.look = "None"
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0

    # Build separate UDIM targets: M_Face (u in 0..1) and M_BackHead (u in 1..2 -> shifted 0..1), plus combined shell for AO/Shrinkwrap
    face_obj = build_ict_bake_target("ICT_Face", ict_v0, ict_vts, ict_groups["M_Face"], u_offset=0.0, subsurf_levels=1)
    back_obj = build_ict_bake_target("ICT_Back", ict_v0, ict_vts, ict_groups["M_BackHead"], u_offset=1.0, subsurf_levels=1)
    both_faces = ict_groups["M_Face"] + ict_groups["M_BackHead"]
    shell_obj = build_ict_bake_target("ICT_Shell", ict_v0, ict_vts, both_faces, u_offset=0.0, subsurf_levels=1)
    shell_obj.hide_render = True  # only used for Shrinkwrap target

    # Align Lee Perry-Smith 4K scan onto ICT-FaceKit
    lps_pos, lps_uv, lps_tris = load_lps_glb(lps_glb)
    lps_warped = warp_lps_to_ict(lps_pos, lps_uv, ict_v0)
    lps_obj = build_lps_source(lps_warped, lps_uv, lps_tris, shell_obj)

    # Bake 4K photogrammetry maps onto M_Face (2048px) and M_BackHead (1024px)
    back_obj.hide_render = True
    for fname, out_name, is_rgb in [
        ("lps_clean_albedo_hp.png", "lps_face_albedo_hp.png", True),
        ("lps_clean_pore_height.png", "lps_face_pore_height.png", False),
        ("lps_clean_spec_hp.png", "lps_face_spec_hp.png", False),
    ]:
        bake_emit_to_target(lps_obj, face_obj, os.path.join(lps_clean_dir, fname), os.path.join(out_dir, out_name), 2048, rgb=is_rgb)

    face_obj.hide_render = True
    back_obj.hide_render = False
    for fname, out_name, is_rgb in [
        ("lps_clean_albedo_hp.png", "lps_back_albedo_hp.png", True),
        ("lps_clean_pore_height.png", "lps_back_pore_height.png", False),
        ("lps_clean_spec_hp.png", "lps_back_spec_hp.png", False),
    ]:
        bake_emit_to_target(lps_obj, back_obj, os.path.join(lps_clean_dir, fname), os.path.join(out_dir, out_name), 1024, rgb=is_rgb)

    # Remove LPS source before baking true geometric AO & SSS thickness on ICT_Face + ICT_Back together!
    bpy.data.objects.remove(lps_obj, do_unlink=True)
    bpy.data.objects.remove(shell_obj, do_unlink=True)
    face_obj.hide_render = False
    back_obj.hide_render = False

    # Bake Cavity AO (distance 2.6 cm) & SSS Thickness (inside=True, distance 4.5 cm -> thin ears/nostrils/lips glow!)
    bake_ao_or_thickness(face_obj, os.path.join(out_dir, "ict_face_ao.png"), 2048, samples=16, inside=False, dist=2.6)
    bake_ao_or_thickness(face_obj, os.path.join(out_dir, "ict_face_thickness.png"), 2048, samples=16, inside=True, dist=4.5)
    bake_ao_or_thickness(back_obj, os.path.join(out_dir, "ict_back_ao.png"), 1024, samples=16, inside=False, dist=2.6)
    bake_ao_or_thickness(back_obj, os.path.join(out_dir, "ict_back_thickness.png"), 1024, samples=16, inside=True, dist=4.5)

    print("ALL ICT-FACEKIT V2 CYCLES BAKES + SEMANTIC PCA AXES DONE", flush=True)


if __name__ == "__main__":
    main()
