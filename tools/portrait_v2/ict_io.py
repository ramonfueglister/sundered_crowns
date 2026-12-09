# Shared mesh/GLB/RBF I/O helpers for V2 ICT-FaceKit offline baking tools.
import gzip
import json
import os
import struct

import numpy as np


def load_ict_obj(obj_path):
    vs, vts, groups = [], [], {}
    cur = ''
    with open(obj_path) as f:
        for ln in f:
            if ln.startswith('v '):
                vs.append([float(x) for x in ln.split()[1:4]])
            elif ln.startswith('vt '):
                vts.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith('usemtl '):
                cur = ln.split()[1]
            elif ln.startswith('f '):
                face = []
                for tok in ln.split()[1:]:
                    parts = tok.split('/')
                    face.append((int(parts[0]) - 1, int(parts[1]) - 1 if len(parts) > 1 and parts[1] else 0))
                groups.setdefault(cur, []).append(face)
    return np.array(vs, dtype=np.float64), np.array(vts, dtype=np.float64), groups


def load_v_only(obj_path):
    vs = []
    with open(obj_path) as f:
        for ln in f:
            if ln.startswith('v '):
                vs.append([float(x) for x in ln.split()[1:4]])
    return np.array(vs, dtype=np.float64)


def load_lps_glb(glb_path):
    with open(glb_path, 'rb') as f:
        data = f.read()
    clen, _ = struct.unpack_from('<II', data, 12)
    gltf = json.loads(data[20 : 20 + clen].decode())
    blen, _ = struct.unpack_from('<II', data, 20 + clen)
    bin0 = data[28 + clen : 28 + clen + blen]
    prim = gltf['meshes'][0]['primitives'][0]

    def read_acc(idx):
        acc = gltf['accessors'][idx]
        bv = gltf['bufferViews'][acc['bufferView']]
        off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
        comp = {5121: '<u1', 5123: '<u2', 5125: '<u4', 5126: '<f4'}[acc['componentType']]
        cols = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3}[acc['type']]
        arr = np.frombuffer(bin0, dtype=comp, count=acc['count'] * cols, offset=off).copy()
        return arr.reshape(-1, cols) if cols > 1 else arr

    pos = read_acc(prim['attributes']['POSITION']).astype(np.float64)
    uv = read_acc(prim['attributes']['TEXCOORD_0']).astype(np.float64)
    tris = read_acc(prim['indices']).astype(np.int32).reshape(-1, 3)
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


def load_packed_ict(path):
    with gzip.open(path, 'rb') as f:
        raw = f.read()
    assert raw[:4] == b'ICV2'
    h_len = struct.unpack('<I', raw[4:8])[0]
    header = json.loads(raw[8 : 8 + h_len].decode('utf-8'))
    off = 8 + h_len
    nv = header['nv']
    pos = np.frombuffer(raw, dtype='<f4', count=nv * 3, offset=off).reshape(nv, 3).copy()
    off += nv * 12
    off += nv * 8  # uv
    submeshes = {}
    for sm in header['submeshes']:
        c = sm['count']
        submeshes[sm['name']] = np.frombuffer(raw, dtype='<u4', count=c, offset=off).copy()
        off += c * 4
    return pos, submeshes


def compute_ict_skin(ict_pos, submeshes):
    face_t = submeshes['face'].reshape(-1, 3)
    back_t = submeshes['back'].reshape(-1, 3)
    all_t = np.vstack([face_t, back_t])
    nrm = np.zeros_like(ict_pos)
    p0, p1, p2 = ict_pos[all_t[:, 0]], ict_pos[all_t[:, 1]], ict_pos[all_t[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    for c in range(3):
        np.add.at(nrm, all_t[:, c], fn)
    skin_vi = np.unique(all_t)
    # Weld normals across UV seams
    buckets = {}
    for vi in skin_vi:
        p = ict_pos[vi]
        k = (int(round(float(p[0]) * 200)), int(round(float(p[1]) * 200)), int(round(float(p[2]) * 200)))
        buckets.setdefault(k, []).append(int(vi))
    for grp in buckets.values():
        if len(grp) > 1:
            nrm[grp] = nrm[grp].sum(axis=0)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True) + 1e-8
    return skin_vi, ict_pos[skin_vi].astype(np.float64), nrm[skin_vi].astype(np.float64)


def load_face_landmark_uvs(ict_dir):
    fx = os.path.join(ict_dir, 'FaceXModel')
    vts = []
    v_to_uv = {}
    cur = ''
    with open(os.path.join(fx, 'generic_neutral_mesh.obj')) as f:
        for ln in f:
            if ln.startswith('vt '):
                vts.append([float(x) for x in ln.split()[1:3]])
            elif ln.startswith('usemtl '):
                cur = ln.split()[1]
            elif ln.startswith('f ') and cur == 'M_Face':
                for tok in ln.split()[1:]:
                    p = tok.split('/')
                    v_to_uv[int(p[0]) - 1] = vts[int(p[1]) - 1]
    with open(os.path.join(fx, 'vertex_indices.json')) as f:
        lm = json.load(f)['idx_to_landmark_verts']
    return {i: v_to_uv[lm[i]] for i in range(len(lm)) if lm[i] in v_to_uv}
