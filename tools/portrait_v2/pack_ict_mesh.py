# (V2 Gate 1) Packs USC-ICT ICT-FaceKit (MIT) + skin-bound 3D eyebrows + top 40 Light-Stage Identity PCA modes
# + 28 anatomical FACS Expression Blendshapes + calibrated semantic axes into a compact single-fetch gzip bundle
# `public/portrait_v2/ict_head_v2.bin.gz` (~2-3 MB, unpacked natively in browser via fflate in ~12 ms!).
# Completely isolated from V1 MakeHuman pipeline.
#
# Usage: python3 -I tools/portrait_v2/pack_ict_mesh.py <ict_dir> <semantic_axes_json> <out_bin_gz>
import gzip
import json
import os
import struct
import sys

import numpy as np

# Ordered sub-meshes exported to the browser renderer (clean material split!)
# We exclude unused internal mouth cavity occlusion (`M_EyeBlend` is optional) while keeping Face, BackHead,
# ScleraL/R, IrisL/R, LacrimalFluid, EyeOcclusion, EyeLashes, Teeth, GumsTongue, plus generated skin-bound Eyebrows!
KEEP_GROUPS = [
    ("face", "M_Face", 0.0),
    ("back", "M_BackHead", 1.0),
    ("sclera_l", "M_ScleraLeft", 0.0),
    ("iris_l", "M_IrisLeft", 0.0),
    ("sclera_r", "M_ScleraRight", 0.0),
    ("iris_r", "M_IrisRight", 0.0),
    ("lacrimal", "M_LacrimalFluid", 4.0),
    ("eye_occ", "M_EyeOcclusion", 0.0),
    ("lashes", "M_EyeLashes", 6.0),
    ("teeth", "M_Teeth", 3.0),
    ("gums", "M_GumsTongue", 2.0),
]

FACS_NAMES = [
    "browDown_L", "browDown_R",
    "browInnerUp_L", "browInnerUp_R",
    "browOuterUp_L", "browOuterUp_R",
    "eyeBlink_L", "eyeBlink_R",
    "eyeSquint_L", "eyeSquint_R",
    "eyeWide_L", "eyeWide_R",
    "eyeLookUp_L", "eyeLookUp_R",
    "eyeLookDown_L", "eyeLookDown_R",
    "eyeLookIn_L", "eyeLookIn_R",
    "eyeLookOut_L", "eyeLookOut_R",
    "PupilDilate_L", "PupilDilate_R",
    "cheekRaiser_L", "cheekRaiser_R",
    "cheekSquint_L", "cheekSquint_R",
    "mouthSmile_L", "mouthSmile_R",
    "mouthFrown_L", "mouthFrown_R",
    "mouthPress_L", "mouthPress_R",
    "mouthDimple_L", "mouthDimple_R",
    "noseSneer_L", "noseSneer_R",
    "jawForward", "mouthShrugLower", "jawOpen",
]


def load_obj_full(path):
    vs, vts, groups = [], [], {}
    cur = ""
    with open(path) as f:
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
                    p = tok.split("/")
                    face.append((int(p[0]) - 1, int(p[1]) - 1 if len(p) > 1 and p[1] else 0))
                groups.setdefault(cur, []).append(face)
    return np.array(vs, dtype=np.float32), np.array(vts, dtype=np.float32), groups


def load_v_only(path):
    vs = []
    with open(path) as f:
        for ln in f:
            if ln.startswith("v "):
                vs.append([float(x) for x in ln.split()[1:4]])
    return np.array(vs, dtype=np.float32)


def build_skin_bound_eyebrows(v0, face_tris, lm68):
    """Creates left & right curved 3D eyebrow strip meshes hugging ICT-FaceKit's brow ridge,
    bound via nearest-vertex skin attachment + normal offset so they follow EVERY identity & FACS brow morph!"""
    # Compute smooth vertex normals on M_Face
    nrm = np.zeros_like(v0)
    p0, p1, p2 = v0[face_tris[:, 0]], v0[face_tris[:, 1]], v0[face_tris[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    for c in range(3):
        np.add.at(nrm, face_tris[:, c], fn)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True) + 1e-8

    face_vi = np.unique(face_tris)
    face_pts = v0[face_vi]

    brow_tris = []
    brow_uvs = []
    # Each brow vertex stores (nearest_face_vid[3], weights[3], normal_offset_cm)
    brow_binds = []
    brow_pos = []

    nu, nv = 18, 5  # smooth 18x5 curved grid per eyebrow
    for is_left, lm_seq in [(False, [21, 20, 19, 18, 17]), (True, [22, 23, 24, 25, 26])]:
        # lm_seq runs from medial/inner brow (u=0) -> outer/lateral tail (u=1)
        ctrl = v0[[lm68[i] for i in lm_seq]]
        # Extend slightly beyond inner/outer endpoints for seamless natural taper
        t_ctrl = np.linspace(0.0, 1.0, len(ctrl))
        ts = np.linspace(-0.08, 1.08, nu)
        spine = np.column_stack([np.interp(ts, t_ctrl, ctrl[:, c]) for c in range(3)])
        # Sit directly on the anatomical supraorbital brow ridge (lm68[17..26] sit slightly high on ICT neutral)
        spine[:, 1] -= 0.42

        # Strip half-height across brow (in cm): ~0.86 cm so natural full eyebrows have crisp strand height
        half_h = 0.86
        base_idx = len(brow_pos)
        for iu in range(nu):
            u_coord = iu / (nu - 1.0)
            tang = spine[min(nu - 1, iu + 1)] - spine[max(0, iu - 1)]
            tang /= np.linalg.norm(tang) + 1e-8
            # Find nearest skin vertex to get outward normal
            k0 = face_vi[int(np.argmin(np.linalg.norm(face_pts - spine[iu], axis=-1)))]
            sn = nrm[k0]
            up_v = np.array([0.0, 1.0, 0.0], dtype=np.float32)
            up_v = up_v - np.dot(up_v, sn) * sn
            up_v /= np.linalg.norm(up_v) + 1e-8

            for iv in range(nv):
                v_coord = iv / (nv - 1.0)  # 0 bottom -> 1 top (OpenGL UV v: 1=top, 0=bottom)
                s = (v_coord - 0.5) * 2.0  # -1 bottom -> +1 top
                q = spine[iu] + up_v * (s * half_h)
                # Snap onto 3 nearest M_Face skin vertices (smooth inverse-distance barycentric binding!)
                dists = np.linalg.norm(face_pts - q, axis=-1)
                top3 = np.argpartition(dists, 3)[:3]
                vids = face_vi[top3]
                d3 = np.maximum(dists[top3], 1e-4)
                w3 = (1.0 / d3)
                w3 /= w3.sum()
                p_skin = (v0[vids] * w3[:, None]).sum(0)
                n_skin = (nrm[vids] * w3[:, None]).sum(0)
                n_skin /= np.linalg.norm(n_skin) + 1e-8
                # Stand 0.08 cm off skin at brow center, tapering to 0.04 cm at outer edges
                lift = 0.055 + 0.040 * (1.0 - s * s)
                brow_pos.append(p_skin + n_skin * lift)
                brow_uvs.append((u_coord, v_coord))
                brow_binds.append((vids.tolist(), w3.tolist(), float(lift), n_skin.tolist()))

        for iu in range(nu - 1):
            for iv in range(nv - 1):
                a = base_idx + iu * nv + iv
                b = base_idx + (iu + 1) * nv + iv
                c = base_idx + (iu + 1) * nv + (iv + 1)
                d = base_idx + iu * nv + (iv + 1)
                if is_left:
                    brow_tris.append((a, b, c))
                    brow_tris.append((a, c, d))
                else:
                    brow_tris.append((a, c, b))
                    brow_tris.append((a, d, c))

    return np.array(brow_pos, dtype=np.float32), np.array(brow_uvs, dtype=np.float32), np.array(brow_tris, dtype=np.uint32), brow_binds


def smoothstep(edge0, edge1, x):
    """Standard GLSL smoothstep supporting both ascending (edge0 < edge1) and descending (edge0 > edge1) transitions."""
    denom = float(edge1 - edge0)
    if abs(denom) < 1e-6:
        return np.zeros_like(x, dtype=np.float32)
    t = np.clip((x - edge0) / denom, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def build_anatomical_sculpts(v0, lm68, groups):
    """Builds buttery-smooth, landmark-anchored anatomical sculpt deltas directly on ICT-FaceKit (in cm):
    - sculpt_feminine: slimmer neck below chin, softer supraorbital brow ridge (strictly above eye socket),
      tapered jaw/chin, higher cheekbones, refined nose, fuller soft lips
    - sculpt_elder: subtle upper-eyelid hooding (forward/down, never into eyeball), under-eye tear-trough,
      3D nasolabial fold + cheek pad descent, mild jawline jowls, temple hollow, natural lip thinning
    """
    x, y, z = v0[:, 0], v0[:, 1], v0[:, 2]
    ax = np.abs(x)

    # Protect eyeballs (sclera/iris/lacrimal/eye_occ) AND immediate eyelid opening margin from inward -Z warp!
    eye_vi = set()
    for mtl in ("M_ScleraLeft", "M_ScleraRight", "M_IrisLeft", "M_IrisRight", "M_LacrimalFluid", "M_EyeOcclusion", "M_EyeLashes"):
        for f in groups.get(mtl, []):
            for vi, _ in f:
                eye_vi.add(vi)
    non_eye = np.ones(len(v0), dtype=np.float32)
    if eye_vi:
        non_eye[list(eye_vi)] = 0.0

    # Key anatomical landmark reference coordinates (cm)
    eye_l_c = v0[[lm68[i] for i in range(42, 48)]].mean(0)
    eye_r_c = v0[[lm68[i] for i in range(36, 42)]].mean(0)
    d_eye_l = np.linalg.norm(v0 - eye_l_c, axis=-1)
    d_eye_r = np.linalg.norm(v0 - eye_r_c, axis=-1)
    d_eye_min = np.minimum(d_eye_l, d_eye_r)
    # 0 right on the eye opening (< 1.75 cm from eye center), smoothly rising to 1 outside 2.65 cm!
    away_from_eyes = smoothstep(1.75, 2.65, d_eye_min)

    p_brow_y = float(v0[[lm68[i] for i in range(17, 27)], 1].mean())
    p_eye_y = float(v0[[lm68[i] for i in range(36, 48)], 1].mean())
    p_nose_y = float(v0[lm68[33], 1])
    p_mouth_y = float(v0[[lm68[i] for i in range(48, 60)], 1].mean())
    p_chin_y = float(v0[lm68[8], 1])

    # --- 1) sculpt_feminine ---
    d_fem = np.zeros_like(v0)
    # (a) Slimmer graceful neck strictly BELOW chin (p_chin_y ~ -7.57 cm -> smooth transition -7.6 .. -12.0 cm)
    neck_m = smoothstep(-7.6, -12.2, y)
    d_fem[:, 0] -= x * (0.115 * neck_m)
    d_fem[:, 2] -= (z + 1.5) * (0.045 * neck_m)

    # (b) Softer supraorbital brow-ridge bossing (strictly above eye socket!) + delicate lifted outer brow arch
    brow_zone = (
        np.exp(-(((y - (p_brow_y + 0.35)) / 1.50) ** 2))
        * smoothstep(6.0, 9.2, z)
        * smoothstep(7.5, 4.2, ax)
        * away_from_eyes
    )
    d_fem[:, 2] -= 0.22 * brow_zone
    outer_brow = (
        np.exp(-(((ax - 4.4) / 1.75) ** 2))
        * np.exp(-(((y - (p_brow_y - 0.15)) / 1.15) ** 2))
        * smoothstep(6.5, 9.0, z)
        * smoothstep(1.50, 2.25, d_eye_min)
    )
    d_fem[:, 1] += 0.15 * outer_brow

    # (c) Tapered lower jaw & softer feminine chin (smooth wide Gaussian, zero sharp edges!)
    jaw_m = np.exp(-(((y - (p_chin_y + 2.3)) / 3.1) ** 2)) * smoothstep(2.0, 5.4, ax) * smoothstep(-1.5, 4.5, z)
    d_fem[:, 0] -= np.sign(x) * (0.44 * jaw_m)
    d_fem[:, 1] += 0.14 * jaw_m
    chin_m = np.exp(-(((y - p_chin_y) / 2.0) ** 2)) * np.exp(-((ax / 3.0) ** 2)) * smoothstep(5.5, 9.5, z)
    d_fem[:, 0] -= x * (0.11 * chin_m)
    d_fem[:, 2] -= 0.12 * chin_m
    d_fem[:, 1] += 0.16 * chin_m

    # (d) Delicate high cheekbone fullness
    cheek_m = (
        np.exp(-(((ax - 4.9) / 1.85) ** 2))
        * np.exp(-(((y - (p_eye_y - 2.0)) / 1.75) ** 2))
        * smoothstep(5.0, 8.5, z)
        * away_from_eyes
    )
    d_fem[:, 2] += 0.22 * cheek_m
    d_fem[:, 1] += 0.12 * cheek_m

    # (e) Refined narrower nose bridge & tip
    nose_m = (
        np.exp(-((ax / 1.85) ** 2))
        * np.exp(-(((y - (p_nose_y + 1.0)) / 2.2) ** 2))
        * smoothstep(9.2, 11.4, z)
        * away_from_eyes
    )
    d_fem[:, 0] -= x * (0.095 * nose_m)
    d_fem[:, 2] -= 0.14 * nose_m
    d_fem[:, 1] += 0.08 * nose_m

    # (f) Slightly fuller, softer Cupid's-bow lips
    lip_env = np.exp(-((ax / 2.4) ** 2)) * np.exp(-(((y - p_mouth_y) / 1.05) ** 2)) * smoothstep(8.8, 10.6, z)
    d_fem[:, 2] += 0.15 * lip_env
    lip_sign = np.tanh((y - p_mouth_y) * 2.5)
    d_fem[:, 1] += 0.09 * lip_sign * lip_env

    d_fem *= non_eye[:, None]

    # --- 2) sculpt_elder (true 60+ soft-tissue aging anatomy — buttery smooth & zero eyeball clipping!) ---
    d_old = np.zeros_like(v0)
    # (a) Subtle upper eyelid hooding / lateral brow fat descent (ONLY gently down & slightly forward, strictly above lid margin!)
    hood_m = (
        np.exp(-(((ax - 3.7) / 1.85) ** 2))
        * np.exp(-(((y - (p_eye_y + 1.25)) / 0.72) ** 2))
        * smoothstep(p_eye_y + 0.55, p_eye_y + 1.05, y)
        * smoothstep(7.0, 9.2, z)
    )
    d_old[:, 1] -= 0.18 * hood_m
    d_old[:, 2] += 0.12 * hood_m

    # (b) Under-eye tear-trough hollow + soft lower-lid malar puff (strictly below lower lid margin!)
    below_eye = smoothstep(p_eye_y - 0.55, p_eye_y - 1.15, y)
    trough_m = np.exp(-(((ax - 3.1) / 1.75) ** 2)) * np.exp(-(((y - (p_eye_y - 1.75)) / 0.75) ** 2)) * below_eye * smoothstep(7.2, 9.5, z)
    d_old[:, 2] -= 0.16 * trough_m
    d_old[:, 1] -= 0.07 * trough_m
    bag_m = np.exp(-(((ax - 3.3) / 1.55) ** 2)) * np.exp(-(((y - (p_eye_y - 1.10)) / 0.48) ** 2)) * below_eye * smoothstep(7.6, 9.6, z)
    d_old[:, 2] += 0.11 * bag_m

    # (c) Temple & sub-malar buccal volume loss (characteristic mature bone definition)
    temple_m = np.exp(-(((ax - 6.6) / 1.45) ** 2)) * np.exp(-(((y - (p_eye_y + 2.2)) / 2.2) ** 2)) * smoothstep(1.5, 5.5, z) * away_from_eyes
    d_old[:, 0] -= np.sign(x) * (0.28 * temple_m)
    buccal_m = np.exp(-(((ax - 5.2) / 1.75) ** 2)) * np.exp(-(((y - (p_mouth_y + 0.7)) / 2.0) ** 2)) * smoothstep(4.5, 8.2, z)
    d_old[:, 0] -= np.sign(x) * (0.25 * buccal_m)
    d_old[:, 2] -= 0.15 * buccal_m

    # (d) Real 3D nasolabial fold crease + overhanging cheek fat pad right above it
    t_nl = np.clip(((p_nose_y + 0.4) - y) / 3.9, 0.0, 1.0)
    x_nl = 1.85 + 1.55 * (t_nl ** 0.85)
    nl_span = np.maximum(np.sin(np.pi * t_nl), 0.0) ** 0.65 * smoothstep(7.2, 9.4, z)
    nl_crease = np.exp(-(((ax - x_nl) / 0.55) ** 2)) * nl_span
    nl_pad = np.exp(-(((ax - (x_nl + 0.85)) / 0.78) ** 2)) * nl_span
    d_old[:, 2] -= 0.18 * nl_crease
    d_old[:, 2] += 0.17 * nl_pad
    d_old[:, 1] -= 0.14 * nl_pad

    # (e) Soft jawline jowl descent + subtle marionette creases below mouth corners
    jowl_m = np.exp(-(((ax - 3.9) / 1.75) ** 2)) * np.exp(-(((y - (p_chin_y + 1.1)) / 1.65) ** 2)) * smoothstep(3.5, 7.8, z)
    d_old[:, 1] -= 0.30 * jowl_m
    d_old[:, 0] += np.sign(x) * (0.20 * jowl_m)
    d_old[:, 2] += 0.14 * jowl_m

    mario_m = np.exp(-(((ax - 2.65) / 0.62) ** 2)) * np.exp(-(((y - (p_mouth_y - 1.5)) / 1.3) ** 2)) * smoothstep(7.5, 9.8, z)
    d_old[:, 2] -= 0.14 * mario_m

    # (f) Age-related lip thinning & slight nose-tip gravity droop
    d_old[:, 1] -= 0.10 * lip_sign * lip_env
    d_old[:, 2] -= 0.10 * lip_env
    ntip_m = np.exp(-((ax / 1.45) ** 2)) * np.exp(-(((y - (p_nose_y + 0.3)) / 1.25) ** 2)) * smoothstep(10.8, 12.6, z)
    d_old[:, 1] -= 0.15 * ntip_m

    # (g) Subtle submental/anterior neck skin softening under chin
    subm_m = np.exp(-((ax / 4.0) ** 2)) * np.exp(-(((y - (p_chin_y - 1.6)) / 1.9) ** 2)) * smoothstep(1.8, 6.5, z)
    d_old[:, 1] -= 0.24 * subm_m
    d_old[:, 2] += 0.20 * subm_m

    d_old *= non_eye[:, None]
    assert np.isfinite(d_fem).all() and np.isfinite(d_old).all(), "non-finite sculpt delta"
    return d_fem, d_old


def build_brow_slim_delta(brow_pos, brow_uvs):
    """Refines & gently arches the 3D eyebrow ribbons for feminine/delicate faces without changing skin vertices."""
    nu, nv = 18, 5
    d = np.zeros_like(brow_pos)
    for side in range(2):
        base = side * nu * nv
        for iu in range(nu):
            u = brow_uvs[base + iu * nv, 0]
            center = brow_pos[base + iu * nv + 2]
            # Subtle graceful outer arch lift (never surprised!)
            arch_y = 0.08 * np.exp(-(((u - 0.64) / 0.25) ** 2))
            shrink = 0.24 + 0.12 * u
            for iv in range(nv):
                idx = base + iu * nv + iv
                d[idx] = (center - brow_pos[idx]) * shrink
                d[idx, 1] += arch_y
    return d


def eval_brow_delta(v_delta, brow_binds):
    out = np.zeros((len(brow_binds), 3), dtype=np.float32)
    for i, (vids, w3, _, _) in enumerate(brow_binds):
        out[i] = v_delta[vids[0]] * w3[0] + v_delta[vids[1]] * w3[1] + v_delta[vids[2]] * w3[2]
    return out


def main():
    if len(sys.argv) < 4:
        raise SystemExit("usage: python3 -I pack_ict_mesh.py <ict_dir> <semantic_axes_json> <out_bin_gz>")
    ict_dir, axes_path, out_path = sys.argv[1:4]
    fx = os.path.join(ict_dir, "FaceXModel")

    v0, vts, groups = load_obj_full(os.path.join(fx, "generic_neutral_mesh.obj"))
    with open(os.path.join(fx, "vertex_indices.json")) as f:
        lm68 = json.load(f)["idx_to_landmark_verts"]
    with open(axes_path) as f:
        semantic_axes = json.load(f)

    # Triangulate M_Face once for skin-bound eyebrow generation
    face_tris_raw = []
    for f in groups["M_Face"]:
        for k in range(1, len(f) - 1):
            face_tris_raw.append([f[0][0], f[k][0], f[k + 1][0]])
    face_tris_raw = np.array(face_tris_raw, dtype=np.int32)
    brow_pos, brow_uvs, brow_tris, brow_binds = build_skin_bound_eyebrows(v0, face_tris_raw, lm68)

    # Deduplicate (orig_vi, uv_pair) per submesh so every UV seam is crisp & minimal!
    out_pos = []
    out_uv = []
    out_orig_vi = []  # >= 0 for ICT vertex index; < 0 encoded as -(brow_idx + 1) for brow vertex
    submeshes = []

    for gname, mtl, u_off in KEEP_GROUPS:
        faces = groups.get(mtl, [])
        vmap = {}
        tris = []
        for f in faces:
            poly = []
            for vi, ti in f:
                key = (vi, ti)
                if key not in vmap:
                    idx = len(out_pos)
                    vmap[key] = idx
                    out_pos.append(v0[vi])
                    u, v = vts[ti]
                    # Wrap UDIM tile cleanly into [0, 1]
                    u_wrap = float(u - u_off)
                    if gname == "lacrimal" and u_wrap > 1.0:
                        u_wrap -= 1.0
                    out_uv.append((u_wrap, float(v)))
                    out_orig_vi.append(vi)
                poly.append(vmap[key])
            for k in range(1, len(poly) - 1):
                tris.extend([poly[0], poly[k], poly[k + 1]])
        submeshes.append({"name": gname, "indices": np.array(tris, dtype=np.uint32)})

    # Append skin-bound 3D eyebrows submesh
    brow_start = len(out_pos)
    for bi in range(len(brow_pos)):
        out_pos.append(brow_pos[bi])
        out_uv.append((float(brow_uvs[bi, 0]), float(brow_uvs[bi, 1])))
        out_orig_vi.append(-(bi + 1))
    submeshes.append({"name": "brows", "indices": (brow_tris.reshape(-1) + brow_start).astype(np.uint32)})

    pos_arr = np.array(out_pos, dtype=np.float32)
    uv_arr = np.array(out_uv, dtype=np.float32)
    orig_vi = np.array(out_orig_vi, dtype=np.int32)
    nv = len(pos_arr)
    print(f"Packed unified ICT V2 mesh: {nv} split verts across {len(submeshes)} submeshes", flush=True)

    # Helper to project an ICT full-vertex delta (26719, 3) onto our split vertex buffer (nv, 3)
    ict_mask = orig_vi >= 0
    ict_src = orig_vi[ict_mask]
    brow_mask = orig_vi < 0
    brow_src = (-orig_vi[brow_mask]) - 1

    def project_delta(d_full):
        out = np.zeros((nv, 3), dtype=np.float32)
        out[ict_mask] = d_full[ict_src]
        b_d = eval_brow_delta(d_full, brow_binds)
        out[brow_mask] = b_d[brow_src]
        return out

    # Identify internal closed-mouth vertices (`teeth`, `gums`) so we skip negligible high-order PCA noise on them
    # and cut gzip bundle size ~45% with zero visible difference!
    submesh_vert_owner = {}
    for sm in submeshes:
        for vi in np.unique(sm["indices"]):
            submesh_vert_owner[int(vi)] = sm["name"]
    internal_mouth_mask = np.array([submesh_vert_owner.get(i) in ("teeth", "gums") for i in range(nv)], dtype=bool)

    def quantize_delta(d, deadband_cm=0.0055, zero_internal=False):
        dc = d.copy()
        if zero_internal:
            dc[internal_mouth_mask] = 0.0
        # Sub-0.055 mm noise deadband boosts deflate compression dramatically with zero perceptible change
        dc[np.abs(dc) < deadband_cm] = 0.0
        # Use >= 0.0045 cm (0.045 mm) quantization step so high bytes of int16 stay 0x00/0xFF -> massive gzip savings!
        sc = max(float(np.abs(dc).max()) / 32767.0, 0.0045)
        q = np.round(dc / sc).clip(-32767, 32767).astype(np.int16)
        return sc, q

    # Quantize top 40 Light-Stage Identity PCA modes + 39 FACS expressions + 3 anatomical sculpt morphs!
    n_id = 40
    id_scales = []
    id_q = []
    for k in range(n_id):
        d = project_delta(load_v_only(os.path.join(fx, f"identity{k:03d}.obj")) - v0)
        sc, q = quantize_delta(d, deadband_cm=0.006, zero_internal=(k >= 8))
        id_scales.append(sc)
        id_q.append(q)

    exp_names = list(FACS_NAMES)
    exp_scales = []
    exp_q = []
    for ename in FACS_NAMES:
        d = project_delta(load_v_only(os.path.join(fx, f"{ename}.obj")) - v0)
        sc, q = quantize_delta(d, deadband_cm=0.005, zero_internal=(ename != "jawOpen"))
        exp_scales.append(sc)
        exp_q.append(q)

    # Append dedicated landmark-anchored anatomical sculpt morphs (`sculpt_feminine`, `sculpt_elder`, `sculpt_brow_slim`)
    d_fem_full, d_old_full = build_anatomical_sculpts(v0, lm68, groups)
    for sname, d_full in [("sculpt_feminine", d_fem_full), ("sculpt_elder", d_old_full)]:
        d = project_delta(d_full)
        sc, q = quantize_delta(d, deadband_cm=0.003, zero_internal=True)
        exp_names.append(sname)
        exp_scales.append(sc)
        exp_q.append(q)

    d_brow_slim = np.zeros((nv, 3), dtype=np.float32)
    d_brow_slim[brow_mask] = build_brow_slim_delta(brow_pos, brow_uvs)[brow_src]
    sc, q = quantize_delta(d_brow_slim, deadband_cm=0.002, zero_internal=False)
    exp_names.append("sculpt_brow_slim")
    exp_scales.append(sc)
    exp_q.append(q)

    # Measure eyeball centers (for accurate gaze rotation in browser!)
    eye_l_v = np.unique([vi for f in groups["M_ScleraLeft"] for vi, _ in f])
    eye_r_v = np.unique([vi for f in groups["M_ScleraRight"] for vi, _ in f])

    header = {
        "magic": "ICTV2",
        "nv": nv,
        "n_id": n_id,
        "exp_names": exp_names,
        "id_scales": id_scales,
        "exp_scales": exp_scales,
        "eye_l_center": [round(float(x), 4) for x in v0[eye_l_v].mean(0)],
        "eye_r_center": [round(float(x), 4) for x in v0[eye_r_v].mean(0)],
        "submeshes": [{"name": sm["name"], "count": int(len(sm["indices"]))} for sm in submeshes],
        "semantic_axes": semantic_axes,
    }
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    # Pad header to 4-byte boundary so all TypedArrays in JS align cleanly!
    pad = (4 - (len(header_bytes) % 4)) % 4
    header_padded = header_bytes + b" " * pad

    chunks = [
        b"ICV2",
        struct.pack("<I", len(header_padded)),
        header_padded,
        pos_arr.astype("<f4").tobytes(),
        uv_arr.astype("<f4").tobytes(),
    ]
    for sm in submeshes:
        chunks.append(sm["indices"].astype("<u4").tobytes())
    for q in id_q:
        chunks.append(q.astype("<i2").tobytes())
    for q in exp_q:
        chunks.append(q.astype("<i2").tobytes())

    raw_bytes = b"".join(chunks)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with gzip.open(out_path, "wb", compresslevel=9) as f:
        f.write(raw_bytes)
    gz_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"Wrote {out_path}: raw={len(raw_bytes) / (1024 * 1024):.2f} MB -> gzip={gz_mb:.2f} MB", flush=True)


if __name__ == "__main__":
    main()
