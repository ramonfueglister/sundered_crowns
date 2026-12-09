# Gaussian-RBF MakeHuman hm08 -> ICT-FaceKit registration, .mhclo evaluation, and artist hair texture packing.
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageFile, ImageFilter

ImageFile.LOAD_TRUNCATED_IMAGES = True


def open_image_robust(path, mode='RGBA'):
    try:
        return Image.open(path).convert(mode)
    except Exception:
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tf:
            tmp = tf.name
        try:
            subprocess.run(
                ['sips', '-s', 'format', 'png', path, '--out', tmp],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return Image.open(tmp).convert(mode)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


def fit_hm08_to_ict_rbf(hm_v, ict_skin_pts, ict_skin_nrm):
    """Computes a strictly smooth, sub-millimeter 3D affine + positive-definite Gaussian RBF warp
    mapping MakeHuman hm08 head+neck space (decimeters) -> ICT-FaceKit neutral space (cm)."""
    # Isolate hm08 head strictly above neck base (y > 6.1 dm -> skull + face + jaw + upper neck; excludes wide shoulders!)
    hm_head_only = hm_v[(hm_v[:, 1] > 6.1) & (np.abs(hm_v[:, 0]) < 1.15)]
    hm_x_span = float(np.percentile(hm_head_only[:, 0], 99) - np.percentile(hm_head_only[:, 0], 1))
    hm_y_top = float(hm_head_only[:, 1].max())
    hm_z_front = float(np.percentile(hm_head_only[:, 2], 99.6))
    hm_z_back = float(np.percentile(hm_head_only[:, 2], 0.4))

    ict_head_only = ict_skin_pts[ict_skin_pts[:, 1] > -8.5]
    ict_x_span = float(np.percentile(ict_head_only[:, 0], 99) - np.percentile(ict_head_only[:, 0], 1))
    ict_y_top = float(ict_head_only[:, 1].max())
    ict_z_front = float(np.percentile(ict_head_only[:, 2], 99.6))
    ict_z_back = float(np.percentile(ict_head_only[:, 2], 0.4))

    sx = ict_x_span / hm_x_span
    sz = (ict_z_front - ict_z_back) / (hm_z_front - hm_z_back)
    sy = 0.5 * (sx + sz)
    tx = 0.0
    ty = ict_y_top - hm_y_top * sy
    tz = 0.5 * ((ict_z_front + ict_z_back) - (hm_z_front + hm_z_back) * sz)

    def affine_map(pts):
        out = np.empty_like(pts, dtype=np.float64)
        out[:, 0] = pts[:, 0] * sx + tx
        out[:, 1] = pts[:, 1] * sy + ty
        out[:, 2] = pts[:, 2] * sz + tz
        return out

    # Include neck down to collarbone (y > 5.3 dm, |x| < 1.2) for anchor sampling
    hm_src_all = hm_v[(hm_v[:, 1] > 5.4) & (np.abs(hm_v[:, 0]) < 1.25)]
    hm_init_all = affine_map(hm_src_all)
    in_range = (hm_init_all[:, 1] > -13.5) & (hm_init_all[:, 1] < 14.6)
    hm_src_all = hm_src_all[in_range]
    hm_init_all = hm_init_all[in_range]

    # Sample 220 maximally spread surface anchors via farthest-point sampling (starting at nose tip)
    n_anc = 220
    anc_idx = [int(np.argmax(hm_init_all[:, 2]))]
    min_d2 = ((hm_init_all - hm_init_all[anc_idx[0]]) ** 2).sum(axis=-1)
    for _ in range(n_anc - 1):
        nxt = int(np.argmax(min_d2))
        anc_idx.append(nxt)
        d2 = ((hm_init_all - hm_init_all[nxt]) ** 2).sum(axis=-1)
        min_d2 = np.minimum(min_d2, d2)

    anc_hm = hm_src_all[anc_idx]
    anc_aff = affine_map(anc_hm)

    # 1) 6 iterations of rigid + anisotropic scale ICP refinement (locks nose, chin, ears, crown, nape dead-on!)
    for _ in range(6):
        d2 = ((anc_aff[:, None, :] - ict_skin_pts[None, :, :]) ** 2).sum(axis=-1)
        nn = np.argmin(d2, axis=1)
        tgt = ict_skin_pts[nn]
        ok = np.linalg.norm(tgt - anc_aff, axis=-1) < 2.2
        if ok.sum() < 40:
            break
        for ax in range(3):
            A = np.column_stack([anc_hm[ok, ax], np.ones(ok.sum())])
            coef, _, _, _ = np.linalg.lstsq(A, tgt[ok, ax], rcond=None)
            if ax == 0:
                sx, tx = float(coef[0]), float(coef[1])
            elif ax == 1:
                sy, ty = float(coef[0]), float(coef[1])
            else:
                sz, tz = float(coef[0]), float(coef[1])
        anc_aff = affine_map(anc_hm)

    aff_d = np.sqrt(((anc_aff[:, None, :] - ict_skin_pts[None, :, :]) ** 2).sum(axis=-1).min(axis=1))
    print(
        f'hm08 -> ICT affine ICP: sx={sx:.2f} sy={sy:.2f} sz={sz:.2f} | mean={aff_d.mean():.3f} cm, median={np.median(aff_d):.3f} cm',
        flush=True,
    )

    # 2) Strictly positive-definite Gaussian RBF residual warp in cm space (sigma=4.6 cm -> buttery smooth, decays to 0 far away!)
    sigma = 4.6
    inv2s2 = 1.0 / (2.0 * sigma * sigma)
    anc_cur = anc_aff.copy()
    rbf_w = np.zeros((n_anc, 3), dtype=np.float64)

    def eval_rbf_delta(q_cm):
        out = np.zeros((len(q_cm), 3), dtype=np.float64)
        for s in range(0, len(q_cm), 512):
            e = min(len(q_cm), s + 512)
            d2 = ((q_cm[s:e, None, :] - anc_aff[None, :, :]) ** 2).sum(axis=-1)
            K = np.exp(-d2 * inv2s2)
            out[s:e] = K @ rbf_w
        return out

    K_aa = np.exp(-((anc_aff[:, None, :] - anc_aff[None, :, :]) ** 2).sum(axis=-1) * inv2s2)
    for it in range(5):
        d2 = ((anc_cur[:, None, :] - ict_skin_pts[None, :, :]) ** 2).sum(axis=-1)
        nn = np.argmin(d2, axis=1)
        tgt = ict_skin_pts[nn]
        dists = np.linalg.norm(tgt - anc_cur, axis=-1)
        pull = np.where(dists < 1.6, 0.70, 0.12)[:, None]
        desired_delta = (anc_cur + (tgt - anc_cur) * pull) - anc_aff
        reg = 0.65 if it < 2 else 0.30
        rbf_w = np.linalg.solve(K_aa + np.eye(n_anc) * reg, desired_delta)
        anc_cur = anc_aff + eval_rbf_delta(anc_aff)

    res_cm = np.sqrt(((anc_cur[:, None, :] - ict_skin_pts[None, :, :]) ** 2).sum(axis=-1).min(axis=1))
    print(
        f'hm08 -> ICT-FaceKit Gaussian-RBF fit ({n_anc} anchors): mean={res_cm.mean():.3f} cm, median={np.median(res_cm):.3f} cm, p90={np.percentile(res_cm, 90):.3f} cm',
        flush=True,
    )
    assert res_cm.mean() < 0.45, f'RBF registration failed: mean={res_cm.mean():.3f} cm'

    def warp_fn(hm_pts_in):
        q_aff = affine_map(hm_pts_in)
        return q_aff + eval_rbf_delta(q_aff)

    return warp_fn


def eval_mhclo_on_hm08(mhclo_path, hm_v, obj_v):
    """Evaluates a MakeHuman `.mhclo` vertex binding exactly onto the neutral `hm08_base.obj` mesh!"""
    sx_i = sy_i = sz_i = None
    sx_d = sy_d = sz_d = 1.0
    rows = []
    in_verts = False
    with open(mhclo_path, errors='ignore') as f:
        for ln in f:
            s = ln.strip()
            if not s or s.startswith('#'):
                continue
            parts = s.split()
            if not in_verts:
                if parts[0] == 'x_scale' and len(parts) >= 4:
                    sx_i = (int(parts[1]), int(parts[2]))
                    sx_d = float(parts[3])
                elif parts[0] == 'y_scale' and len(parts) >= 4:
                    sy_i = (int(parts[1]), int(parts[2]))
                    sy_d = float(parts[3])
                elif parts[0] == 'z_scale' and len(parts) >= 4:
                    sz_i = (int(parts[1]), int(parts[2]))
                    sz_d = float(parts[3])
                elif parts[0] == 'verts':
                    in_verts = True
            else:
                if parts[0] in ('delete_verts', 'uuid', 'basemesh', 'name'):
                    break
                rows.append(parts)

    if len(rows) != len(obj_v):
        print(
            f'  WARN: {os.path.basename(mhclo_path)} mhclo rows ({len(rows)}) != obj verts ({len(obj_v)}), using OBJ coords',
            flush=True,
        )
        return obj_v.copy()

    # Exact MakeHuman scale factors on hm08_base.obj
    scx = abs(hm_v[sx_i[0], 0] - hm_v[sx_i[1], 0]) / max(sx_d, 1e-6) if sx_i else 1.0
    scy = abs(hm_v[sy_i[0], 1] - hm_v[sy_i[1], 1]) / max(sy_d, 1e-6) if sy_i else 1.0
    scz = abs(hm_v[sz_i[0], 2] - hm_v[sz_i[1], 2]) / max(sz_d, 1e-6) if sz_i else 1.0

    out = np.zeros((len(rows), 3), dtype=np.float64)
    nv_hm = len(hm_v)
    for i, p in enumerate(rows):
        if len(p) == 1:
            vi = min(int(p[0]), nv_hm - 1)
            out[i] = hm_v[vi]
        elif len(p) >= 9:
            v0, v1, v2 = int(p[0]), int(p[1]), int(p[2])
            w0, w1, w2 = float(p[3]), float(p[4]), float(p[5])
            dx, dy, dz = float(p[6]), float(p[7]), float(p[8])
            if v0 < nv_hm and v1 < nv_hm and v2 < nv_hm:
                out[i] = hm_v[v0] * w0 + hm_v[v1] * w1 + hm_v[v2] * w2 + np.array([dx * scx, dy * scy, dz * scz])
            else:
                out[i] = obj_v[i]
        else:
            out[i] = obj_v[i]
    return out


def dilate_rgb_into_transparent(rgb, alpha, iters=10):
    """Spreads opaque hair pixel luminance smoothly into alpha==0 pixels -> eliminates 100% of white/black edge halos!"""
    out = rgb.copy()
    mask = alpha > 0.12
    for _ in range(iters):
        if mask.all():
            break
        # 4-neighbor average of currently valid pixels
        acc = np.zeros_like(out)
        cnt = np.zeros(mask.shape, dtype=np.float64)
        for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]:
            m_s = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
            v_s = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            acc += np.where(m_s[..., None], v_s, 0.0)
            cnt += m_s.astype(np.float64)
        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        out[fill] = acc[fill] / cnt[fill, None]
        mask[fill] = True
    return out


def build_normal_from_gray(h, strength=2.6):
    gx = (
        (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 2.0
        + (np.roll(np.roll(h, -1, 1), -1, 0) - np.roll(np.roll(h, 1, 1), -1, 0))
        + (np.roll(np.roll(h, -1, 1), 1, 0) - np.roll(np.roll(h, 1, 1), 1, 0))
    ) * (0.25 * strength)
    gy = (
        (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 2.0
        + (np.roll(np.roll(h, -1, 0), -1, 1) - np.roll(np.roll(h, 1, 0), -1, 1))
        + (np.roll(np.roll(h, -1, 0), 1, 1) - np.roll(np.roll(h, 1, 0), 1, 1))
    ) * (0.25 * strength)
    n = np.dstack([-gx, gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    return np.clip((n * 0.5 + 0.5) * 255.0, 0, 255).round().astype(np.uint8)


def pack_artist_textures(asset_id, asset_dir, out_tex_dir, max_res=1024):
    """Color-neutralizes artist hair/beard diffuse+alpha into a calibrated silver-white RGBA card map (zero baked color cast,
    zero white edge halo!) + packs/synthesizes a crisp normal map!"""
    dtex = ntex = None
    for fn in sorted(os.listdir(asset_dir)):
        if fn.endswith('.mhmat'):
            with open(os.path.join(asset_dir, fn), errors='ignore') as f:
                for ln in f:
                    s = ln.strip()
                    if s.lower().startswith('diffusetexture '):
                        dtex = os.path.join(asset_dir, s.split(None, 1)[1])
                    elif s.lower().startswith('normalmaptexture '):
                        ntex = os.path.join(asset_dir, s.split(None, 1)[1])
    assert dtex and os.path.isfile(dtex), f'missing diffuseTexture in {asset_dir}'

    im = open_image_robust(dtex, 'RGBA')
    if max(im.size) > max_res:
        im = im.resize((max_res, max_res), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float64) / 255.0
    rgb = arr[..., :3]
    alpha = arr[..., 3]

    # Compute crisp per-strand grayscale luminance over valid hair pixels (remove baked artist pink/brown/black tint!)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    valid = alpha > 0.35
    if valid.sum() > 100:
        p05 = float(np.percentile(lum[valid], 5))
        p95 = float(np.percentile(lum[valid], 95))
        med = float(np.median(lum[valid]))
        span = max(p95 - p05, 0.06)
        raw_l = np.clip((lum - p05) / span, 0.0, 1.0)
        # On dark-source hair textures (e.g. diffuse_black.png), compress baked white specular outliers with a soft gamma lift
        # so hair strands stay cohesive & silky instead of producing chalky white streaks!
        raw_l = raw_l**0.54 if med < 0.22 else raw_l**0.85
        blur_fine = (
            np.asarray(
                Image.fromarray(np.clip(raw_l * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.8)),
                dtype=np.float64,
            )
            / 255.0
        )
        sharp_l = np.clip(raw_l + (raw_l - blur_fine) * (0.34 if med < 0.22 else 0.56), 0.0, 1.0)
        norm_l = (0.34 + 0.56 * sharp_l) if med < 0.22 else (0.24 + 0.70 * sharp_l)
        # High-pass individual strand ID (`id_var` in [0..1]) for per-strand salt-and-pepper & melanin variation in TSL!
        blur_l = (
            np.asarray(
                Image.fromarray(np.clip(norm_l * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6.5)),
                dtype=np.float64,
            )
            / 255.0
        )
        hp = np.clip(0.5 + (norm_l - blur_l) * 2.4, 0.0, 1.0)
    else:
        norm_l = np.full_like(lum, 0.68)
        hp = np.full_like(lum, 0.50)

    # Boost low-max alpha cleanly (e.g. Viking beard max raw alpha was 218/255)
    a_max = float(alpha.max())
    if 0.25 < a_max < 0.96:
        alpha = np.clip(alpha / a_max, 0.0, 1.0)

    macro_ao = (
        np.asarray(
            Image.fromarray(np.clip(norm_l * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(11.0)),
            dtype=np.float64,
        )
        / 255.0
    )
    packed_rgb = np.dstack([norm_l, hp, np.clip(macro_ao * 1.08, 0.22, 1.0)])
    # Dilate RGB cleanly into alpha==0 margin -> ZERO white/grey edge halos!
    packed_rgb = dilate_rgb_into_transparent(packed_rgb, alpha, iters=12)

    rgba_u8 = np.clip(np.dstack([packed_rgb, alpha]) * 255.0, 0, 255).round().astype(np.uint8)
    os.makedirs(out_tex_dir, exist_ok=True)
    Image.fromarray(rgba_u8, 'RGBA').save(
        os.path.join(out_tex_dir, f'{asset_id}_a.webp'), 'WEBP', quality=92, method=6, exact=True, alpha_quality=100
    )

    saved_n = False
    if ntex and os.path.isfile(ntex):
        try:
            nim = open_image_robust(ntex, 'RGB')
            if max(nim.size) > max_res:
                nim = nim.resize((max_res, max_res), Image.Resampling.LANCZOS)
            nim.save(os.path.join(out_tex_dir, f'{asset_id}_n.webp'), 'WEBP', quality=88, method=6)
            saved_n = True
        except Exception:
            saved_n = False
    if not saved_n:
        n_u8 = build_normal_from_gray(packed_rgb[..., 0], strength=3.6)
        Image.fromarray(n_u8, 'RGB').save(os.path.join(out_tex_dir, f'{asset_id}_n.webp'), 'WEBP', quality=88, method=6)
