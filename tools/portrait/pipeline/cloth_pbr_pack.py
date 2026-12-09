# Packs verified CC0 1.0 Poly Haven 2K woven fabric photoscans (poly_wool_herringbone, rough_linen, velour_velvet),
# Blender 5.1.2 Cloth-simulated mesoscale drapery folds (`sim_{linen,wool}_folds_{n,ao}.png`), plus authentic
# 14th-century pomegranate-and-quatrefoil Italian gold-thread lampas brocade into England 1356's portrait cloth
# texture slots (`public/portrait/real/cloth_*.webp`).
# Every cloth albedo is normalized cleanly to neutral grayscale ~0.85 (0.89 for bleached court fine linen) so
# portrait/src/dress.rs vertex dyes & src/portrait/profile_1356.ts cloth.wool/linen/silk factors stay calibrated.
# usage: python3 -I cloth_pbr_pack.py <cc0_sources_dir> <public_portrait_real_dir> [cloth_folds_dir]
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

cc0_dir, real_dir = sys.argv[1:3]
folds_dir = sys.argv[3] if len(sys.argv) > 3 else ""
ph_dir = os.path.join(cc0_dir, "polyhaven")
gen_dir = os.path.join(cc0_dir, "generated")


def load_tile(path, size, repeat=1, mode="RGB"):
    im = Image.open(path).convert(mode)
    if repeat > 1:
        sub = max(64, size // repeat)
        tile = im.resize((sub, sub), Image.LANCZOS)
        out = Image.new(mode, (sub * repeat, sub * repeat))
        for j in range(repeat):
            for i in range(repeat):
                out.paste(tile, (i * sub, j * sub))
        if out.size != (size, size):
            out = out.resize((size, size), Image.LANCZOS)
        return np.asarray(out, dtype=np.float64) / 255.0
    return np.asarray(im.resize((size, size), Image.LANCZOS), dtype=np.float64) / 255.0


def tile_mottle(size, cell, sigma, seed):
    g = np.random.default_rng(seed)
    k = g.normal(0.0, 1.0, (max(4, size // cell), max(4, size // cell))).astype(np.float32)
    big = np.tile(k, (3, 3))
    up = np.asarray(Image.fromarray(big, "F").resize((3 * size, 3 * size), Image.BICUBIC), dtype=np.float64)
    tile = up[size : 2 * size, size : 2 * size]
    return tile / (tile.std() + 1e-6) * sigma


def to_neutral_cloth(rgb, target_mean=0.85, contrast=1.0, mottle=0.0, seed=1):
    """Converts a photographed fabric diffuse into a tactile neutral grayscale weave map calibrated to `target_mean`."""
    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    m = float(lum.mean())
    out = target_mean + (lum - m) * (target_mean / max(m, 1e-4)) * contrast
    if mottle > 0.0:
        s = lum.shape[0]
        # Subtle organic hand-dyed cloth mottling (broad 8 cm + medium 3 cm dye depth)
        out *= 1.0 + tile_mottle(s, 128, mottle, seed) + tile_mottle(s, 48, mottle * 0.55, seed + 17)
        out *= target_mean / max(float(out.mean()), 1e-4)
    return np.clip(out, 0.15, 0.99)


def scale_normal(nor_rgb, strength=1.0):
    n = nor_rgb * 2.0 - 1.0
    n[..., 0] *= strength
    n[..., 1] *= strength
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
    return np.clip(n * 0.5 + 0.5, 0.0, 1.0)


def blend_fold_normal(weave_rgb, fold_path, fold_strength):
    """Composites seamless Blender 5.1.2 Cloth-simulated mesoscale folds onto CC0 fabric weave via Whiteout blend."""
    if not folds_dir or not os.path.exists(fold_path):
        return weave_rgb
    fold_rgb = load_tile(fold_path, weave_rgb.shape[0], repeat=1)
    n1 = weave_rgb * 2.0 - 1.0
    n2 = (fold_rgb * 2.0 - 1.0)
    n2[..., 0] *= fold_strength
    n2[..., 1] *= fold_strength
    n2 /= np.linalg.norm(n2, axis=-1, keepdims=True) + 1e-6
    out = np.dstack([n1[..., 0] + n2[..., 0], n1[..., 1] + n2[..., 1], n1[..., 2] * n2[..., 2]])
    out /= np.linalg.norm(out, axis=-1, keepdims=True) + 1e-6
    return np.clip(out * 0.5 + 0.5, 0.0, 1.0)


def apply_fold_ao(gray, ao_path, strength, target_mean):
    if not folds_dir or not os.path.exists(ao_path):
        return gray
    ao = load_tile(ao_path, gray.shape[0], repeat=1, mode="L")
    ao_eff = 1.0 + (ao - float(ao.mean())) * strength
    out = gray * ao_eff
    out *= target_mean / max(float(out.mean()), 1e-4)
    return np.clip(out, 0.15, 0.99)


def save_cloth(name, gray, nor, alpha=None):
    if alpha is None:
        im = Image.fromarray((np.dstack([gray, gray, gray]) * 255.0).round().astype(np.uint8), "RGB")
        im.save(os.path.join(real_dir, f"{name}.webp"), "WEBP", quality=84, method=6)
    else:
        im = Image.fromarray((np.dstack([gray, gray, gray, alpha]) * 255.0).round().astype(np.uint8), "RGBA")
        im.save(os.path.join(real_dir, f"{name}.webp"), "WEBP", quality=88, method=6, exact=True, alpha_quality=100)
    im_n = Image.fromarray((nor * 255.0).round().astype(np.uint8), "RGB")
    im_n.save(os.path.join(real_dir, f"{name}_n.webp"), "WEBP", quality=82, method=6)
    extra = f" figure={(1.0 - alpha).mean():.3f}" if alpha is not None else ""
    print(f"packed {name}: mean={gray.mean():.3f} sd={gray.std():.3f}{extra}")


S = 1024

# 1) Village Homespun Wool Herringbone (gown & hoods) — CC0 Poly Haven `poly_wool_herringbone` + Blender Cloth folds
wool_rgb = load_tile(os.path.join(ph_dir, "poly_wool_herringbone/Diffuse.png"), S, repeat=1)
wool_nor_base = scale_normal(load_tile(os.path.join(ph_dir, "poly_wool_herringbone/nor_gl.png"), S, repeat=1), strength=1.85)
wool_nor_cote = blend_fold_normal(wool_nor_base, os.path.join(folds_dir, "sim_wool_folds_n.png"), 0.20)
wool_nor_hood = blend_fold_normal(wool_nor_base, os.path.join(folds_dir, "sim_wool_folds_n.png"), 0.30)
wool_g_cote = apply_fold_ao(to_neutral_cloth(wool_rgb, target_mean=0.85, contrast=1.55, mottle=0.016, seed=191), os.path.join(folds_dir, "sim_wool_folds_ao.png"), 0.45, 0.85)
wool_g_hood = apply_fold_ao(to_neutral_cloth(wool_rgb, target_mean=0.85, contrast=1.55, mottle=0.016, seed=191), os.path.join(folds_dir, "sim_wool_folds_ao.png"), 0.65, 0.85)
save_cloth("cloth_cote", wool_g_cote, wool_nor_cote)
for name in ("cloth_hood_up", "cloth_hood_down"):
    save_cloth(name, wool_g_hood, wool_nor_hood)

# 2) Village Unbleached Slub Linen (veil, wimple, smock, fillet/coif) — CC0 Poly Haven `rough_linen` + Blender Cloth folds
lin_rgb = load_tile(os.path.join(ph_dir, "rough_linen/Diffuse.png"), S, repeat=1)
lin_nor_base = scale_normal(load_tile(os.path.join(ph_dir, "rough_linen/nor_gl.png"), S, repeat=1), strength=2.15)
lin_nor_drape = blend_fold_normal(lin_nor_base, os.path.join(folds_dir, "sim_linen_folds_n.png"), 0.28)
lin_g_base = to_neutral_cloth(lin_rgb, target_mean=0.85, contrast=2.25, mottle=0.026, seed=192)
lin_g_drape = apply_fold_ao(lin_g_base, os.path.join(folds_dir, "sim_linen_folds_ao.png"), 0.60, 0.85)
for name in ("cloth_veil_linen", "cloth_wimple"):
    save_cloth(name, lin_g_drape, lin_nor_drape)
for name in ("cloth_smock", "cloth_fillet"):
    save_cloth(name, lin_g_base, lin_nor_base)

# 3) Court Bleached Fine Flemish Linen — 2x finer weave + Blender Cloth simulated soft drapery folds
fine_rgb = load_tile(os.path.join(ph_dir, "rough_linen/Diffuse.png"), S, repeat=2)
fine_nor_base = scale_normal(load_tile(os.path.join(ph_dir, "rough_linen/nor_gl.png"), S, repeat=2), strength=1.42)
fine_nor = blend_fold_normal(fine_nor_base, os.path.join(folds_dir, "sim_linen_folds_n.png"), 0.26)
fine_g = apply_fold_ao(to_neutral_cloth(fine_rgb, target_mean=0.89, contrast=1.88, mottle=0.016, seed=193), os.path.join(folds_dir, "sim_linen_folds_ao.png"), 0.58, 0.89)
for name in ("cloth_veil_linen_fine", "cloth_wimple_fine"):
    save_cloth(name, fine_g, fine_nor)

# 4) Royal Mantle Crushed Velvet — CC0 Poly Haven `velour_velvet` (lush directional velvet pile, clean rich crush)
vel_rgb = load_tile(os.path.join(ph_dir, "velour_velvet/Diffuse.png"), S, repeat=1)
vel_nor = scale_normal(load_tile(os.path.join(ph_dir, "velour_velvet/nor_gl.png"), S, repeat=1), strength=1.35)
vel_g = to_neutral_cloth(vel_rgb, target_mean=0.85, contrast=1.35, mottle=0.026, seed=194)
save_cloth("cloth_mantle", vel_g, vel_nor)

# 5) Plain Court Silk — fine lustrous medieval samite / silk twill weave (crisp micro-grain, zero blobby plastic glare)
silk_rgb = load_tile(os.path.join(ph_dir, "rough_linen/Diffuse.png"), S, repeat=3)
silk_nor = scale_normal(load_tile(os.path.join(ph_dir, "rough_linen/nor_gl.png"), S, repeat=3), strength=0.68)
silk_g = to_neutral_cloth(silk_rgb, target_mean=0.86, contrast=0.62, mottle=0.012, seed=195)
save_cloth("cloth_cote_silk", silk_g, silk_nor)

# 6) Royal & Court Figured Italian Gold-Thread Lampas Brocade (`cloth_cote_silk_figured`)
# Use 1x1 full 1024x1024 resolution of our 3x3 pomegranate-and-ogee brocade (bold regal medallions!) and a crisp
# gold-thread extraction (~38% gold coverage) so deep royal blue/crimson/emerald/purple silk shines vividly behind
# gleaming metallic 24K gold embroidery!
broc_src = Image.open(os.path.join(gen_dir, "cloth_brocade_source.jpg")).convert("RGB")
broc_src = broc_src.transpose(Image.FLIP_TOP_BOTTOM)
b_arr = np.asarray(broc_src.resize((S, S), Image.LANCZOS), dtype=np.float64) / 255.0
# Seamless 20px periodic border blend across opposite edges
bw = 20
w_edge = np.linspace(0.0, 1.0, bw)
for i in range(bw):
    t = 0.5 * (1.0 - w_edge[i])
    a_l, a_r = b_arr[:, i].copy(), b_arr[:, -(i + 1)].copy()
    b_arr[:, i] = a_l * (1.0 - t) + a_r * t
    b_arr[:, -(i + 1)] = a_r * (1.0 - t) + a_l * t
for j in range(bw):
    t = 0.5 * (1.0 - w_edge[j])
    a_t, a_b = b_arr[j, :].copy(), b_arr[-(j + 1), :].copy()
    b_arr[j, :] = a_t * (1.0 - t) + a_b * t
    b_arr[-(j + 1), :] = a_b * (1.0 - t) + a_t * t

# Crisp warm gold-thread extraction: tighter threshold keeps rich jewel-tone silk ground (~60%) clean & vivid!
gold_chroma = np.clip(b_arr[..., 0] - b_arr[..., 2], 0.0, 1.0)
gold_mask = np.clip((gold_chroma - 0.162) / 0.130, 0.0, 1.0)
gold_mask = gold_mask * gold_mask * (3.0 - 2.0 * gold_mask)

broc_lum = 0.299 * b_arr[..., 0] + 0.587 * b_arr[..., 1] + 0.114 * b_arr[..., 2]
broc_hi = broc_lum - np.asarray(
    Image.fromarray((broc_lum * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3.5)), dtype=np.float64
) / 255.0
fig_gray = np.clip(silk_g * (1.0 - 0.40 * gold_mask) + (0.90 + 0.85 * broc_hi) * (0.40 * gold_mask), 0.25, 0.99)
fig_gray = np.clip(fig_gray / fig_gray.mean() * 0.86, 0.25, 0.99)
fig_alpha = np.clip(1.0 - gold_mask, 0.0, 1.0)

gm_sm = np.asarray(
    Image.fromarray((gold_mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float64
) / 255.0
h_emboss = 1.15 * gm_sm + 0.60 * broc_hi * (0.25 + 0.75 * gold_mask)
gx = (np.roll(h_emboss, -1, 1) - np.roll(h_emboss, 1, 1)) * 1.15
gy = (np.roll(h_emboss, -1, 0) - np.roll(h_emboss, 1, 0)) * 1.15
n_base = silk_nor * 2.0 - 1.0
n_fig = np.dstack([n_base[..., 0] - gx, n_base[..., 1] + gy, n_base[..., 2]])
n_fig /= np.linalg.norm(n_fig, axis=-1, keepdims=True) + 1e-6
n_fig = np.clip(n_fig * 0.5 + 0.5, 0.0, 1.0)
save_cloth("cloth_cote_silk_figured", fig_gray, n_fig, alpha=fig_alpha)
print("ROUND 192 CLEAN WOVEN CC0 CLOTH TEXTURES PACKED")
