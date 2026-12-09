# (V2 Gate 4) Packs calibrated CC0 PBR medieval fabric, 100% periodic 2*pi-tileable cloth-crease relief (ZERO tile seam!),
# diamond-quilted warrior gambeson, directional Russian sable fur, royal ermine, brocade, chased gold & riveted steel chainmail.
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eye_brow_maps import build_normal_from_height


def load_rgb(path, size):
    im = Image.open(path).convert('RGB')
    if im.size != (size, size):
        im = im.resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def neutralize_weave(rgb, target_mean=0.78, contrast=1.35):
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    m = float(lum.mean()) + 1e-6
    out = np.clip(target_mean + (lum - m) * contrast, 0.16, 0.98)
    return np.dstack([out, out, out])


def blend_normals(n_base, n_detail, weight=0.65):
    return np.clip(0.5 + (n_base - 0.5) + (n_detail - 0.5) * weight, 0.0, 1.0)


def periodic_cloth_creases(size, strength=0.35, sharp_linen=False):
    """100% exact 2*pi-periodic multi-directional woven cloth folds (ZERO border seam, ZERO vertical curtain stripes!)."""
    g = np.linspace(0.0, 2.0 * np.pi, size, endpoint=False)
    xx, yy = np.meshgrid(g, g)
    w1 = np.sin(2.0 * xx + 1.0 * yy + 0.55 * np.sin(1.0 * xx - 1.0 * yy))
    w2 = np.cos(1.0 * xx - 2.0 * yy + 0.45 * np.cos(2.0 * xx + 1.0 * yy))
    w3 = np.sin(3.0 * xx + 2.0 * yy - 0.35 * np.cos(1.0 * xx + 3.0 * yy))
    if sharp_linen:
        # Crisp ironed/wrapped desert-linen fold ridges for Musa's Imama turban & Tagelmust scarf!
        r1 = 1.0 - (np.abs(w1) ** 0.68)
        r2 = 1.0 - (np.abs(w2) ** 0.72)
        h = 0.48 * r1 + 0.36 * r2 + 0.16 * (0.5 + 0.5 * w3)
    else:
        h = 0.5 + 0.26 * w1 + 0.16 * w2 + 0.08 * w3
    h = (h - h.min()) / (h.max() - h.min() + 1e-8)
    nrm = build_normal_from_height(h, strength=3.4 * strength) / 255.0
    ao = np.clip(1.0 - strength * 0.38 * (1.0 - h), 0.48, 1.0)
    return nrm, ao


def pack_polyhaven_fabric(
    ph_dir,
    name,
    out_name,
    out_dir,
    size=512,
    neutralize=True,
    contrast=1.65,
    weave_boost=0.0,
    crease_str=0.0,
    sharp_linen=False,
):
    d = os.path.join(ph_dir, name)
    alb = load_rgb(os.path.join(d, 'Diffuse.png'), size)
    if neutralize:
        alb = neutralize_weave(alb, target_mean=0.78, contrast=contrast)
    nrm = load_rgb(os.path.join(d, 'nor_gl.png'), size)
    arm = load_rgb(os.path.join(d, 'arm.png'), size)

    if weave_boost > 0.0:
        g = np.linspace(0.0, 2.0 * np.pi, size, endpoint=False)
        xx, yy = np.meshgrid(g, g)
        warp = 0.5 + 0.5 * np.sin(xx * 64.0 + 0.7 * np.sin(yy * 6.0))
        weft = 0.5 + 0.5 * np.sin(yy * 64.0 + 0.7 * np.sin(xx * 6.0))
        twill = 0.5 + 0.5 * np.sin((xx + yy) * 48.0)
        slub = 0.5 + 0.25 * np.sin(xx * 10.0 + yy * 3.0) + 0.25 * np.cos(yy * 12.0 - xx * 2.0)
        pat = 0.34 * warp + 0.34 * weft + 0.18 * twill + 0.14 * slub
        alb = np.clip(alb * (1.0 - 0.30 * weave_boost + 0.56 * weave_boost * pat[..., None]), 0.16, 0.98)
        wn = build_normal_from_height(pat, strength=3.0 * weave_boost) / 255.0
        nrm = blend_normals(nrm, wn, 0.88)

    if crease_str > 0.0:
        cn, cao = periodic_cloth_creases(size, strength=crease_str, sharp_linen=sharp_linen)
        nrm = blend_normals(nrm, cn, 0.82)
        arm[..., 0] = np.clip(arm[..., 0] * cao, 0.22, 1.0)
        alb = np.clip(alb * (0.80 + 0.24 * cao[..., None]), 0.16, 0.99)

    Image.fromarray(np.clip(alb * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, f'{out_name}_a.webp'), 'WEBP', quality=90, method=6
    )
    Image.fromarray(np.clip(nrm * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, f'{out_name}_n.webp'), 'WEBP', quality=89, method=6
    )
    Image.fromarray(np.clip(arm * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, f'{out_name}_arm.webp'), 'WEBP', quality=88, method=6
    )
    print(f'Packed PolyHaven CC0 {out_name} ({size}px)', flush=True)


def pack_quilted_gambeson(ph_dir, out_dir, size=512):
    d = os.path.join(ph_dir, 'poly_wool_herringbone')
    alb = neutralize_weave(load_rgb(os.path.join(d, 'Diffuse.png'), size), target_mean=0.76, contrast=1.95)
    nrm = load_rgb(os.path.join(d, 'nor_gl.png'), size)
    arm = load_rgb(os.path.join(d, 'arm.png'), size)

    u = np.linspace(0.0, 1.0, size, endpoint=False)
    uu, vv = np.meshgrid(u, u)
    d1 = np.abs(np.sin((uu * 7.0 + vv * 7.0) * np.pi))
    d2 = np.abs(np.sin((uu * 7.0 - vv * 7.0) * np.pi))
    pillow = (d1**0.34) * (d2**0.34)
    stitch = (np.exp(-(((1.0 - d1) / 0.055) ** 2)) + np.exp(-(((1.0 - d2) / 0.055) ** 2))) * (
        0.5 + 0.5 * np.cos((uu + vv) * 220.0 * np.pi)
    )
    h_q = np.clip(0.22 + 0.75 * pillow + 0.15 * stitch, 0.0, 1.0)
    qn = build_normal_from_height(h_q, strength=5.0) / 255.0
    nrm = blend_normals(nrm, qn, 0.96)
    alb = np.clip(alb * (0.52 + 0.52 * pillow[..., None]), 0.12, 0.98)
    arm[..., 0] = np.clip(arm[..., 0] * (0.42 + 0.58 * pillow), 0.14, 1.0)
    arm[..., 1] = np.clip(arm[..., 1] + 0.12 * (1.0 - pillow), 0.35, 0.95)

    for suf, arr in [('a', alb), ('n', nrm), ('arm', arm)]:
        Image.fromarray(np.clip(arr * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
            os.path.join(out_dir, f'gambeson_{suf}.webp'), 'WEBP', quality=89, method=6
        )
    print(f'Packed diamond-quilted warrior gambeson ({size}px)', flush=True)


def pack_brocade(src_path, out_dir, size=512):
    rgb = load_rgb(src_path, size)
    chroma = np.clip((rgb[..., 0] - rgb[..., 2]) * 2.6, 0.0, 1.0)
    gold_mask = np.clip((chroma - 0.18) / 0.42, 0.0, 1.0) ** 0.9
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    cloth_l = np.clip(0.56 + (lum - lum.mean()) * 1.25, 0.20, 0.96)
    gold_l = np.clip(0.45 + lum * 0.65, 0.25, 0.98)
    packed = np.dstack([cloth_l, gold_l, np.clip(lum, 0.15, 0.98), gold_mask])
    Image.fromarray(np.clip(packed * 255.0, 0, 255).round().astype(np.uint8), 'RGBA').save(
        os.path.join(out_dir, 'brocade_a.webp'), 'WEBP', quality=92, method=6, exact=True, alpha_quality=100
    )
    h = np.clip(0.42 + 0.40 * gold_mask + 0.18 * (lum - 0.5), 0.0, 1.0)
    h_sm = (
        np.asarray(
            Image.fromarray(np.clip(h * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)),
            dtype=np.float64,
        )
        / 255.0
    )
    Image.fromarray(build_normal_from_height(h_sm, strength=3.8), 'RGB').save(
        os.path.join(out_dir, 'brocade_n.webp'), 'WEBP', quality=88, method=6
    )
    print(f'Packed brocade ({size}px, gold_cov={gold_mask.mean():.2f})', flush=True)


def pack_chased_gold(src_path, out_dir, size=512):
    rgb = load_rgb(src_path, size)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    Image.fromarray(np.clip(rgb * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, 'gold_a.webp'), 'WEBP', quality=92, method=6
    )
    Image.fromarray(build_normal_from_height(lum, strength=4.5), 'RGB').save(
        os.path.join(out_dir, 'gold_n.webp'), 'WEBP', quality=88, method=6
    )
    print(f'Packed chased gold ({size}px)', flush=True)


def pack_chainmail(src_path, out_dir, size=512):
    rgb = load_rgb(src_path, size)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    ring_m = np.clip((lum - 0.14) / 0.62, 0.0, 1.0)
    steel_rgb = np.dstack(
        [
            np.clip(0.10 + 0.72 * ring_m, 0.06, 0.90),
            np.clip(0.11 + 0.74 * ring_m, 0.06, 0.92),
            np.clip(0.12 + 0.77 * ring_m, 0.07, 0.95),
        ]
    )
    rgba = np.dstack([steel_rgb, np.clip(ring_m**0.75, 0.05, 1.0)])
    Image.fromarray(np.clip(rgba * 255.0, 0, 255).round().astype(np.uint8), 'RGBA').save(
        os.path.join(out_dir, 'chainmail_a.webp'), 'WEBP', quality=92, method=6, exact=True, alpha_quality=100
    )
    h_sm = (
        np.asarray(
            Image.fromarray(np.clip(lum * 255.0, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7)),
            dtype=np.float64,
        )
        / 255.0
    )
    Image.fromarray(build_normal_from_height(h_sm, strength=5.4), 'RGB').save(
        os.path.join(out_dir, 'chainmail_n.webp'), 'WEBP', quality=88, method=6
    )
    print(f'Packed riveted chainmail ({size}px)', flush=True)


def pack_ermine_and_sable(fur_src, fleece_dir, out_dir, size=512):
    rgb = load_rgb(fur_src, size)
    nrm_base = load_rgb(os.path.join(fleece_dir, 'nor_gl.png'), size)

    rng = np.random.default_rng(7701)
    strands_h = np.asarray(
        Image.fromarray(rng.normal(0.0, 1.0, (size // 8, size // 2)).astype(np.float32), 'F').resize(
            (size, size), Image.BICUBIC
        ),
        dtype=np.float64,
    )
    clumps_h = np.asarray(
        Image.fromarray(rng.normal(0.0, 1.0, (size // 24, size // 10)).astype(np.float32), 'F').resize(
            (size, size), Image.BICUBIC
        ),
        dtype=np.float64,
    )
    fur_h = np.clip(
        0.5 + 0.25 * (strands_h / (strands_h.std() + 1e-6)) + 0.20 * (clumps_h / (clumps_h.std() + 1e-6)), 0.0, 1.0
    )
    fur_n = blend_normals(nrm_base, build_normal_from_height(fur_h, strength=5.2) / 255.0, 0.94)

    Image.fromarray(np.clip(rgb * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, 'ermine_a.webp'), 'WEBP', quality=92, method=6
    )
    Image.fromarray(np.clip(fur_n * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, 'ermine_n.webp'), 'WEBP', quality=88, method=6
    )

    tips = np.clip((fur_h - 0.30) / 0.56, 0.0, 1.0) ** 1.15
    sable_rgb = np.dstack([0.11 + 0.58 * tips, 0.07 + 0.41 * tips, 0.04 + 0.26 * tips])
    Image.fromarray(np.clip(sable_rgb * 255.0, 0, 255).round().astype(np.uint8), 'RGB').save(
        os.path.join(out_dir, 'sable_a.webp'), 'WEBP', quality=90, method=6
    )
    print(f'Packed royal ermine & directional Russian sable fur ({size}px)', flush=True)


def pack_all_wardrobe_textures(cc0_dir, chainmail_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    ph = os.path.join(cc0_dir, 'polyhaven')
    gen = os.path.join(cc0_dir, 'generated')

    pack_polyhaven_fabric(
        ph,
        'poly_wool_herringbone',
        'wool',
        out_dir,
        size=512,
        neutralize=True,
        contrast=2.25,
        weave_boost=0.62,
        crease_str=0.44,
    )
    pack_quilted_gambeson(ph, out_dir, size=512)
    pack_polyhaven_fabric(
        ph,
        'velour_velvet',
        'velvet',
        out_dir,
        size=512,
        neutralize=True,
        contrast=1.75,
        weave_boost=0.22,
        crease_str=0.40,
    )
    pack_polyhaven_fabric(
        ph,
        'rough_linen',
        'linen',
        out_dir,
        size=512,
        neutralize=True,
        contrast=2.15,
        weave_boost=0.88,
        crease_str=0.72,
        sharp_linen=True,
    )
    pack_polyhaven_fabric(ph, 'brown_leather', 'leather', out_dir, size=512, neutralize=False)
    pack_polyhaven_fabric(
        ph,
        'quatrefoil_jacquard_fabric',
        'jacquard',
        out_dir,
        size=512,
        neutralize=True,
        contrast=2.35,
        weave_boost=0.28,
        crease_str=0.36,
    )
    pack_brocade(os.path.join(gen, 'cloth_brocade_source.jpg'), out_dir, size=512)
    pack_chased_gold(os.path.join(gen, 'metal_gold_source.jpg'), out_dir, size=512)
    pack_chainmail(chainmail_path, out_dir, size=512)
    pack_ermine_and_sable(
        os.path.join(gen, 'fur_ermine_source.jpg'), os.path.join(ph, 'polar_fleece'), out_dir, size=512
    )


if __name__ == '__main__':
    if len(sys.argv) < 4:
        raise SystemExit(
            'usage: python3 -I pack_wardrobe_tex.py <cc0_sources_dir> <chainmail_img> <out_wardrobe_tex_dir>'
        )
    pack_all_wardrobe_textures(sys.argv[1], sys.argv[2], sys.argv[3])
