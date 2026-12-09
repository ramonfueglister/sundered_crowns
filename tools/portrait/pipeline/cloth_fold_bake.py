# (round 240) High-poly Blender 5.1.2 Cloth physics simulation baker generating real gravity-draped,
# curved diagonal & catenary mesoscale linen veil & wool hood fold normal maps and subtle crevice AO maps
# (`sim_linen_folds_{n,ao}.png`, `sim_wool_folds_{n,ao}.png`), Fourier-upsampled to C-infinity smoothness with
# zero seams and zero pinch points for `cloth_pbr_pack.py` to composite over CC0 Poly Haven fabric weave maps.
#
# Usage: blender --background --python tools/portrait/pipeline/cloth_fold_bake.py -- <out_dir>
import math
import os
import sys
import time

import bpy
import numpy as np


def parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1 :] if "--" in argv else argv[1:]
    if len(args) < 1:
        raise SystemExit("usage: blender -b -P cloth_fold_bake.py -- <out_dir>")
    return args[0]


def simulate_cloth_sheet(name, subdivisions, mass, tension, bending, gather, frames):
    """Creates a cloth panel pinned at gathered medieval fold points and runs real Blender Cloth physics."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=subdivisions, y_subdivisions=subdivisions, size=1.2, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    me = obj.data
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    # Rotate upright in XZ (Y = depth) with gentle asymmetric organic wave perturbation
    for v in me.vertices:
        x, y = v.co.x, v.co.y
        v.co.x = x
        v.co.z = y
        v.co.y = (
            0.015 * math.sin(x * math.pi * 5.0 + y * 2.6)
            + 0.009 * math.cos(x * math.pi * 8.0 - y * 4.1)
        )

    # Pin at 5 discrete top-edge gather points + 2 diagonal shoulder-drape anchor points (creates authentic curved folds!)
    vg = obj.vertex_groups.new(name="Pin")
    pin_pts = [(-0.56, 0.58), (-0.28, 0.58), (0.02, 0.58), (0.31, 0.58), (0.56, 0.58), (-0.56, 0.05), (0.56, -0.10)]
    pin_ids = []
    for v in me.vertices:
        if any(math.hypot(v.co.x - px, v.co.z - pz) < 0.045 for px, pz in pin_pts):
            pin_ids.append(v.index)
    vg.add(pin_ids, 1.0, "REPLACE")

    # Animate subtle inward gathering + diagonal drape pull via shape key
    obj.shape_key_add(name="Basis")
    sk = obj.shape_key_add(name="Gather")
    for v in me.vertices:
        if v.index in pin_ids:
            sk.data[v.index].co.x = v.co.x * (1.0 - gather)
            sk.data[v.index].co.z = v.co.z + (0.04 if v.co.x > 0 else -0.02)
            sk.data[v.index].co.y = v.co.y + 0.025 * math.sin(v.co.x * math.pi * 4.5)
    sk.value = 0.0
    sk.keyframe_insert("value", frame=1)
    sk.value = 1.0
    sk.keyframe_insert("value", frame=16)

    # Gentle diagonal turbulence wind so fabric flows in organic curved ripples
    bpy.ops.object.effector_add(type="TURBULENCE", location=(0.2, -0.4, 0.1))
    turb = bpy.context.active_object
    turb.name = f"{name}_turb"
    turb.field.strength = 0.85 if mass < 0.25 else 1.25
    turb.field.size = 0.45

    mod = obj.modifiers.new("Cloth", "CLOTH")
    cs = mod.settings
    cs.quality = 6
    cs.mass = mass
    cs.tension_stiffness = tension
    cs.compression_stiffness = tension * 0.65
    cs.shear_stiffness = tension * 0.45
    cs.bending_stiffness = bending
    cs.air_damping = 1.3
    cs.vertex_group_mass = "Pin"
    mod.collision_settings.use_self_collision = False

    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = frames
    for f in range(1, frames + 1):
        scene.frame_set(f)

    deps = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(deps)
    em = eo.to_mesh()
    nv = len(em.vertices)
    raw_co = np.empty(nv * 3, dtype=np.float32)
    em.vertices.foreach_get("co", raw_co)
    co = raw_co.reshape(nv, 3)
    eo.to_mesh_clear()

    g = subdivisions + 1
    grid_y = co[:, 1].reshape(g, g)
    m = int(g * 0.16)
    crop = grid_y[m : g - m, m : g - m].copy()
    bpy.data.objects.remove(turb, do_unlink=True)
    bpy.data.objects.remove(obj, do_unlink=True)
    return crop


def make_seamless_tile(height_2d, out_size=1024, normal_strength=24.0, ao_strength=0.45):
    """Separable seamless periodic blend + exact 2D FFT spectral upsampling (C-infinity smooth, zero seams/pinches!)."""
    h0, w0 = height_2d.shape
    yy = np.linspace(-1.0, 1.0, h0, dtype=np.float64)[:, None]
    xx = np.linspace(-1.0, 1.0, w0, dtype=np.float64)[None, :]
    z = height_2d.astype(np.float64) - height_2d.mean()
    z -= (z * xx).mean() / ((xx * xx).mean() + 1e-9) * xx
    z -= (z * yy).mean() / ((yy * yy).mean() + 1e-9) * yy

    # 1) Separable X then Y periodic half-shift blend (`w + (1 - w) == 1.0` everywhere -> ZERO singularities!)
    wx = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(w0) / w0))[None, :]
    zx = z * wx + np.roll(z, w0 // 2, axis=1) * (1.0 - wx)
    wy = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(h0) / h0))[:, None]
    z_tile = zx * wy + np.roll(zx, h0 // 2, axis=0) * (1.0 - wy)
    z_tile -= z_tile.mean()
    z_tile /= max(float(z_tile.std()), 1e-6)

    # 2) Exact periodic 2D FFT spectral upsampling to `out_size x out_size` with gentle raised-cosine rolloff
    F = np.fft.fftshift(np.fft.fft2(z_tile))
    # Smooth high-freq rolloff at Nyquist of the cloth grid eliminates any simulation mesh faceting
    ky = np.linspace(-1.0, 1.0, h0)[:, None]
    kx = np.linspace(-1.0, 1.0, w0)[None, :]
    kr = np.hypot(kx, ky)
    lpf = np.clip(0.5 * (1.0 + np.cos(np.pi * np.clip((kr - 0.35) / 0.55, 0.0, 1.0))), 0.0, 1.0)
    F *= lpf
    pad = np.zeros((out_size, out_size), dtype=np.complex128)
    y0 = (out_size - h0) // 2
    x0 = (out_size - w0) // 2
    pad[y0 : y0 + h0, x0 : x0 + w0] = F
    H = np.fft.ifft2(np.fft.ifftshift(pad)).real.astype(np.float32)
    H -= H.mean()
    H /= max(float(H.std()), 1e-6)

    # 3) Periodic central-difference gradient -> smooth OpenGL tangent-space normal map
    gx = (np.roll(H, -1, axis=1) - np.roll(H, 1, axis=1)) * normal_strength
    gy = (np.roll(H, -1, axis=0) - np.roll(H, 1, axis=0)) * normal_strength
    n = np.dstack([-gx, gy, np.ones_like(H)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    n_rgb = np.clip(n * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)

    ao = np.clip(1.0 + np.clip(H, -2.2, 2.0) * (0.042 * ao_strength), 0.88, 1.06).astype(np.float32)
    ao /= max(float(ao.mean()), 1e-4)
    return n_rgb, np.clip(ao, 0.0, 1.0)


def save_rgb(arr, out_path, is_rgb=True):
    h, w = arr.shape[:2]
    img = bpy.data.images.new(os.path.basename(out_path), width=w, height=h, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    if is_rgb:
        rgba = np.dstack([arr, np.ones((h, w), dtype=np.float32)]).ravel()
    else:
        rgba = np.dstack([arr, arr, arr, np.ones((h, w), dtype=np.float32)]).ravel()
    img.pixels.foreach_set(rgba)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB" if is_rgb else "BW"
    scene.render.image_settings.color_depth = "8"
    img.save_render(out_path)
    bpy.data.images.remove(img)


def main():
    out_dir = parse_args()
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"
    scene.view_settings.gamma = 1.0

    t0 = time.time()
    linen_h = simulate_cloth_sheet("LinenDrape", subdivisions=96, mass=0.18, tension=12.0, bending=0.28, gather=0.16, frames=34)
    lin_n, lin_ao = make_seamless_tile(linen_h, out_size=1024, normal_strength=26.0, ao_strength=1.0)
    save_rgb(lin_n, os.path.join(out_dir, "sim_linen_folds_n.png"), is_rgb=True)
    save_rgb(lin_ao, os.path.join(out_dir, "sim_linen_folds_ao.png"), is_rgb=False)
    print(f"Simulated & baked fine linen cloth folds in {time.time() - t0:.1f}s")

    t1 = time.time()
    wool_h = simulate_cloth_sheet("WoolDrape", subdivisions=80, mass=0.45, tension=20.0, bending=1.25, gather=0.13, frames=32)
    wool_n, wool_ao = make_seamless_tile(wool_h, out_size=1024, normal_strength=22.0, ao_strength=0.85)
    save_rgb(wool_n, os.path.join(out_dir, "sim_wool_folds_n.png"), is_rgb=True)
    save_rgb(wool_ao, os.path.join(out_dir, "sim_wool_folds_ao.png"), is_rgb=False)
    print(f"Simulated & baked heavy wool cloth folds in {time.time() - t1:.1f}s")
    print("BLENDER 5.1.2 CLOTH DRAPE NORMAL BAKE COMPLETE")


if __name__ == "__main__":
    main()
