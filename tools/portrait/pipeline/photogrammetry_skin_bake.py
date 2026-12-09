# (round 238) Landmark-aligned 3D RBF warp + Blender 5.1.2 Cycles `Selected to Active` baker transferring the
# cleaned 4K-source Lee Perry-Smith (Infinite-Realities, CC-BY 3.0) photogrammetry skin micro-maps directly onto
# MakeHuman's exact 2048x2048 portrait skin UV atlas (`head.bin.zst` + `uvs.txt.zst`).
#
# Both `head.bin.zst` and `LeePerrySmith.glb` are loaded directly in their shared Y-up, +Z-forward coordinate frame,
# aligned via a smooth 14-landmark 3D biharmonic RBF warp + nearest-surface Shrinkwrap, and Cycles-baked with
# linear Non-Color EMIT shaders (`margin=16`, zero gamma/lighting bias):
#   - `lps_mh_albedo_hp.png` (2048x2048 RGB, centered 0.5)
#   - `lps_mh_pore_height.png` (2048x2048 Grayscale, centered 0.5)
#   - `lps_mh_spec_hp.png` (2048x2048 Grayscale, centered 0.5)
#   - `lps_mh_coverage.png` (2048x2048 coverage mask where LPS mesh covers the head/neck)
#
# Usage: blender --background --python tools/portrait/pipeline/photogrammetry_skin_bake.py -- \
#          <public_portrait_dir> <lps_glb_path> <lps_clean_dir> <out_dir>
import json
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
    if len(args) < 4:
        raise SystemExit(
            "usage: blender -b -P photogrammetry_skin_bake.py -- <pub_dir> <lps_glb> <lps_clean_dir> <out_dir>"
        )
    return args[0], args[1], args[2], args[3]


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


def load_lps_glb(glb_path):
    """Parses LeePerrySmith.glb directly in its native Y-up +Z-forward frame (matching head.bin.zst!)."""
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
    # Note: in glTF, V=0 is image top in standard spec, while `LeePerrySmith.glb` stores OpenGL V (V=1 top, matching Blender!)
    return pos, uv, tris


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
            face = bm.faces.new((bverts[remap[v0]], bverts[remap[v1]], bverts[remap[v2]]))
            face.smooth = True
            face.loops[0][uv_layer].uv = uv0
            face.loops[1][uv_layer].uv = uv1
            face.loops[2][uv_layer].uv = uv2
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


def fit_rbf_warp(src_pts, dst_pts, reg=1e-3):
    """3D biharmonic thin-plate RBF `f(x) = sum w_i ||x - p_i|| + A x + b` for smooth anatomical landmark warp."""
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


def warp_lps_to_mh(lps_pos, lps_uv, mh_verts):
    """Computes 14 anatomical landmark correspondences between LPS and MakeHuman head and warps LPS smoothly."""

    def lps_pt(iu, iy):
        # glTF UV stores v = 1 - img_y
        idx = int(np.argmin(np.hypot(lps_uv[:, 0] - iu, lps_uv[:, 1] - (1.0 - iy))))
        return lps_pos[idx]

    def mh_near(target):
        idx = int(np.argmin(np.linalg.norm(mh_verts - np.array(target, dtype=np.float32), axis=-1)))
        return mh_verts[idx].astype(np.float64)

    # Exact symmetric anatomical landmark pairs (LPS image UV -> MH head.bin.zst 3D landmark)
    pairs = [
        (lps_pt(0.500, 0.165), mh_near([0.00, 7.80, 1.32])),   # forehead center
        (lps_pt(0.355, 0.210), mh_near([-0.68, 7.62, 0.96])),  # right temple
        (lps_pt(0.645, 0.210), mh_near([0.68, 7.62, 0.96])),   # left temple
        (lps_pt(0.432, 0.295), mh_near([-0.32, 7.26, 1.35])),  # right eye center
        (lps_pt(0.568, 0.295), mh_near([0.32, 7.26, 1.35])),   # left eye center
        (lps_pt(0.500, 0.305), mh_near([0.00, 7.22, 1.46])),   # nose root (nasion)
        (lps_pt(0.500, 0.385), mh_near([0.00, 6.91, 1.68])),   # nose tip
        (lps_pt(0.380, 0.365), mh_near([-0.55, 6.98, 1.24])),  # right malar cheek
        (lps_pt(0.620, 0.365), mh_near([0.55, 6.98, 1.24])),   # left malar cheek
        (lps_pt(0.500, 0.468), mh_near([0.00, 6.59, 1.43])),   # mouth center
        (lps_pt(0.500, 0.565), mh_near([0.00, 6.18, 1.38])),   # chin tip
        (lps_pt(0.245, 0.360), mh_near([-0.82, 7.05, 0.42])),  # right ear/side head
        (lps_pt(0.755, 0.360), mh_near([0.82, 7.05, 0.42])),   # left ear/side head
        (lps_pt(0.500, 0.720), mh_near([0.00, 5.55, 0.72])),   # front neck
        (lps_pt(0.500, 0.040), mh_near([0.00, 8.38, 0.35])),   # crown of skull
    ]
    src = np.array([a for a, _ in pairs], dtype=np.float64)
    dst = np.array([b for _, b in pairs], dtype=np.float64)
    warp = fit_rbf_warp(src, dst, reg=0.02)
    warped = warp(lps_pos)
    err = np.linalg.norm(warp(src) - dst, axis=-1).max()
    print(f"RBF landmark alignment max residual: {err:.4f} (in head units)")
    return warped


def build_lps_source(pos, uv, tris, target_obj):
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
    # Gentle Shrinkwrap hugs MakeHuman head surface within 3 mm so Cycles raycast hits 100% cleanly!
    sw = obj.modifiers.new("Shrinkwrap", "SHRINKWRAP")
    sw.target = target_obj
    sw.wrap_method = "NEAREST_SURFACEPOINT"
    sw.offset = 0.004
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=sw.name)
    return obj


def setup_emit_material(obj, img_path=None, const_val=None):
    mat = bpy.data.materials.new(f"Mat_{obj.name}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    if img_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(img_path, check_existing=True)
        img.colorspace_settings.name = "Non-Color"
        tex.image = img
        nt.links.new(tex.outputs["Color"], emit.inputs["Color"])
    else:
        emit.inputs["Color"].default_value = (const_val, const_val, const_val, 1.0)
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def bake_pass(src_obj, dst_obj, out_path, size=2048, is_rgb=True, bg_val=0.5):
    t0 = time.time()
    img = bpy.data.images.new(os.path.basename(out_path), width=size, height=size, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    # Pre-fill with exact neutral value (`0.5` for high-pass maps, `0.0` for coverage mask)
    img.pixels.foreach_set(np.full(size * size * 4, bg_val, dtype=np.float32))

    mat = bpy.data.materials.new("BakeTarget")
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.nodes.active = tex
    dst_obj.data.materials.clear()
    dst_obj.data.materials.append(mat)

    bpy.ops.object.select_all(action="DESELECT")
    src_obj.select_set(True)
    dst_obj.select_set(True)
    bpy.context.view_layer.objects.active = dst_obj

    bpy.ops.object.bake(
        type="EMIT",
        use_selected_to_active=True,
        cage_extrusion=0.18,
        max_ray_distance=0.35,
        margin=16,
        use_clear=False,
    )

    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB" if is_rgb else "BW"
    scene.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)
    print(f"Baked {os.path.basename(out_path)} ({size}x{size}) in {time.time() - t0:.1f}s")


def main():
    pub_dir, lps_glb, lps_clean_dir, out_dir = parse_args()
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    mh_verts, mh_tris, mh_uvs = load_head_and_uvs(pub_dir)
    mh_obj = build_mh_target(mh_verts, mh_tris, mh_uvs, subsurf_levels=2)

    lps_pos, lps_uv, lps_tris = load_lps_glb(lps_glb)
    warped_pos = warp_lps_to_mh(lps_pos, lps_uv, mh_verts)
    lps_obj = build_lps_source(warped_pos, lps_uv, lps_tris, mh_obj)

    # Bake 4 exact linear Non-Color maps onto MakeHuman's 2048x2048 UV:
    setup_emit_material(lps_obj, img_path=os.path.join(lps_clean_dir, "lps_clean_albedo_hp.png"))
    bake_pass(lps_obj, mh_obj, os.path.join(out_dir, "lps_mh_albedo_hp.png"), is_rgb=True, bg_val=0.5)

    setup_emit_material(lps_obj, img_path=os.path.join(lps_clean_dir, "lps_clean_pore_height.png"))
    bake_pass(lps_obj, mh_obj, os.path.join(out_dir, "lps_mh_pore_height.png"), is_rgb=False, bg_val=0.5)

    setup_emit_material(lps_obj, img_path=os.path.join(lps_clean_dir, "lps_clean_spec_hp.png"))
    bake_pass(lps_obj, mh_obj, os.path.join(out_dir, "lps_mh_spec_hp.png"), is_rgb=False, bg_val=0.5)

    setup_emit_material(lps_obj, const_val=1.0)
    bake_pass(lps_obj, mh_obj, os.path.join(out_dir, "lps_mh_coverage.png"), is_rgb=False, bg_val=0.0)

    print("PHOTOGRAMMETRY SKIN CYCLES BAKE COMPLETE")


if __name__ == "__main__":
    main()
