# (round 238) Cleans the 4K Lee Perry-Smith (Infinite-Realities, CC-BY 3.0) photogrammetry skin scan into
# identity-free, stubble-free, blemish-free, non-repeating high-pass micro-maps in LPS UV space ready for
# 3D landmark-warped Blender 5.1.2 Cycles projection onto MakeHuman's 2048x2048 portrait skin atlas:
#   1) `lps_clean_albedo_hp.png`: 4K-derived zero-mean dermal capillary & melanin micro-chrominance variation
#   2) `lps_clean_pore_height.png`: 4K blue-channel polarized dermal pore height + scanned micro-crease bump
#   3) `lps_clean_spec_hp.png`: cleaned scanned sebum/specular micro-variation (from `Map-SPEC.jpg`)
# Usage: python3 -I photogrammetry_skin_prep.py <lps_raw_dir> <out_dir>
import os
import sys

import numpy as np
from PIL import Image

src_dir, out_dir = sys.argv[1:3]
os.makedirs(out_dir, exist_ok=True)
N = 2048


def blur_arr(arr, radius):
    if arr.ndim == 3:
        return np.stack([blur_arr(arr[..., c], radius) for c in range(arr.shape[-1])], axis=-1)
    if radius > 12.0:
        h, w = arr.shape
        ds = max(2, int(radius / 6.0))
        small = np.asarray(Image.fromarray(arr.astype(np.float32), "F").resize((w // ds, h // ds), Image.BILINEAR), dtype=np.float32)
        small = blur_arr(small, radius / ds)
        return np.asarray(Image.fromarray(small, "F").resize((w, h), Image.BILINEAR), dtype=np.float32)
    r = max(1, int(3.0 * radius + 0.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1, dtype=np.float32) / max(radius, 1e-4)) ** 2)
    k /= k.sum()
    pad_x = np.pad(arr.astype(np.float32), ((0, 0), (r, r)), mode="edge")
    tmp = np.zeros_like(arr, dtype=np.float32)
    for j, w in enumerate(k):
        tmp += w * pad_x[:, j : j + arr.shape[1]]
    pad_y = np.pad(tmp, ((r, r), (0, 0)), mode="edge")
    out = np.zeros_like(arr, dtype=np.float32)
    for j, w in enumerate(k):
        out += w * pad_y[j : j + arr.shape[0], :]
    return out


def soft_ellipse(yy, xx, cy, cx, ry, rx, feather=0.35):
    d = np.hypot((yy - cy) / ry, (xx - cx) / rx)
    t = np.clip((1.0 + feather - d) / max(feather, 1e-4), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def soft_box(yy, xx, y0, y1, x0, x1, fy=0.03, fx=0.03):
    def s(a, b, v):
        t = np.clip((v - a) / max(b - a, 1e-6), 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    return s(y0 - fy, y0 + fy, yy) * (1.0 - s(y1 - fy, y1 + fy, yy)) * s(x0 - fx, x0 + fx, xx) * (1.0 - s(x1 - fx, x1 + fx, xx))


def stochastic_synth(patches, h, w, seed):
    """Non-repeating variance-preserving stochastic photogrammetry patch synthesis (zero kaleidoscope/tiling!).
    Uses randomly shifted, rotated, and cosine-windowed real scan patches with exact variance normalization."""
    rng = np.random.default_rng(seed)
    nch = patches[0].shape[2] if patches[0].ndim == 3 else 1
    acc = np.zeros((h, w, nch), dtype=np.float32)
    w_sum = np.zeros((h, w), dtype=np.float32)
    w_sq = np.zeros((h, w), dtype=np.float32)

    # Pre-normalize each real scan patch to strict zero mean so zero luminance steps ever appear
    clean_p = []
    for p in patches:
        q = p.astype(np.float32)
        if q.ndim == 2:
            q = q[..., None]
        q = q - q.mean(axis=(0, 1), keepdims=True)
        clean_p.append(q)

    # Smooth raised-cosine window (80x80 fits cleanly inside spotless upper-cheek boxes with random jitter!)
    ps = 80
    u = (np.arange(ps, dtype=np.float32) + 0.5) / ps
    win1d = 0.5 - 0.5 * np.cos(2.0 * np.pi * u)
    win = (win1d[:, None] * win1d[None, :]).astype(np.float32)

    step = 32
    for gy in range(-ps // 2, h + step, step):
        for gx in range(-ps // 2, w + step, step):
            jy = gy + int(rng.integers(-10, 11))
            jx = gx + int(rng.integers(-10, 11))
            src = clean_p[int(rng.integers(0, len(clean_p)))]
            sh, sw = src.shape[:2]
            sy0 = int(rng.integers(0, max(1, sh - ps + 1)))
            sx0 = int(rng.integers(0, max(1, sw - ps + 1)))
            sub = src[sy0 : sy0 + ps, sx0 : sx0 + ps]
            if sub.shape[0] < ps or sub.shape[1] < ps:
                continue
            rot = int(rng.integers(0, 4))
            sub = np.rot90(sub, rot, axes=(0, 1))
            if rng.random() < 0.5:
                sub = sub[:, ::-1, :]

            y0 = max(0, jy)
            x0 = max(0, jx)
            y1 = min(h, jy + ps)
            x1 = min(w, jx + ps)
            if y1 <= y0 or x1 <= x0:
                continue
            wy = slice(y0 - jy, y1 - jy)
            wx = slice(x0 - jx, x1 - jx)
            wloc = win[wy, wx]
            acc[y0:y1, x0:x1] += sub[wy, wx] * wloc[..., None]
            w_sum[y0:y1, x0:x1] += wloc
            w_sq[y0:y1, x0:x1] += wloc * wloc

    # Variance-preserving normalization (`sum(w * x) / sqrt(sum(w^2))` keeps exact real-scan pore contrast!)
    out = acc / np.sqrt(np.maximum(w_sq, 1e-4))[..., None]
    out -= out.mean(axis=(0, 1), keepdims=True)
    return out[..., 0] if nch == 1 else out


print("Loading 4K Lee Perry-Smith (CC-BY 3.0) photogrammetry assets...")
col_4k = np.asarray(Image.open(os.path.join(src_dir, "lambertian_4k.jpg")).convert("RGB"), dtype=np.float32) / 255.0
spec_raw = np.asarray(Image.open(os.path.join(src_dir, "Map-SPEC.jpg")).convert("L").resize((N, N), Image.LANCZOS), dtype=np.float32) / 255.0
bump_raw = np.asarray(Image.open(os.path.join(src_dir, "bump_lowres.png")).convert("L").resize((N, N), Image.LANCZOS), dtype=np.float32) / 255.0
assert col_4k.shape[:2] == (4096, 4096), f"Expected 4096x4096 scan, got {col_4k.shape}"

# 1) Tight-band 4K high-pass extraction: removes ALL macro lighting/specular ridges (like Lee's nose highlight &
#    ear creases) while preserving 100% of genuine sub-mm dermal pores and living capillary micro-mottle!
col_low_4k = blur_arr(col_4k, 16.0)
col_hp_4k = col_4k - col_low_4k

pore_src_4k = 0.68 * col_4k[..., 2] + 0.32 * col_4k[..., 1]
pore_hp_fine_4k = pore_src_4k - blur_arr(pore_src_4k, 3.0)
pore_hp_med_4k = blur_arr(pore_src_4k, 1.8) - blur_arr(pore_src_4k, 8.0)
pore_4k = 0.65 * pore_hp_fine_4k + 0.35 * pore_hp_med_4k

# Robust outlier clamp in 4K (removes sharp blackheads & pinpoint moles cleanly while keeping dermal pores crisp)
ref_pore = pore_4k[1350:1620, 1450:1740]
p_std = float(np.std(ref_pore))
pore_4k = np.clip(pore_4k, -2.5 * p_std, 2.5 * p_std)

ref_col = col_hp_4k[1350:1620, 1450:1740]
c_std = np.std(ref_col.reshape(-1, 3), axis=0)
for c in range(3):
    col_hp_4k[..., c] = np.clip(col_hp_4k[..., c], -2.6 * c_std[c], 2.6 * c_std[c])

# Resample 4K high-pass details down to 2048x2048 via Lanczos
col_hp = np.stack(
    [np.asarray(Image.fromarray(col_hp_4k[..., c], "F").resize((N, N), Image.LANCZOS), dtype=np.float32) for c in range(3)],
    axis=-1,
)
pore_hp = np.asarray(Image.fromarray(pore_4k, "F").resize((N, N), Image.LANCZOS), dtype=np.float32)

# Mid-frequency scanned skin relief from `bump_lowres.png` (tighter r=7 -> purely micro-creases, zero macro shadow)
bump_hp = bump_raw - blur_arr(bump_raw, 7.5)
b_std = float(np.std(bump_hp[675:810, 725:870]))
bump_hp = np.clip(bump_hp, -2.6 * b_std, 2.6 * b_std)
pore_comb = 0.78 * (pore_hp / max(p_std, 1e-5)) + 0.22 * (bump_hp / max(b_std, 1e-5))

# Tight-band high-pass scanned sebum/specular micro-breakup from `Map-SPEC.jpg` (r=8 -> pure pore-scale oil breakup!)
spec_hp = spec_raw - blur_arr(spec_raw, 8.0)
s_std = float(np.std(spec_hp[675:810, 725:870]))
spec_hp = np.clip(spec_hp / max(s_std, 1e-5), -2.4, 2.4)

# 2) Harvest visually verified 100% hair-free, mole-free real photogrammetry skin patches from Lee Perry-Smith:
cheek_boxes = [
    (668, 768, 765, 912),   # spotless left upper malar cheek (verified hair-free!)
    (678, 764, 1135, 1255), # spotless right upper malar cheek (verified hair-free!)
    (250, 435, 830, 1220),  # spotless central forehead (fine pores!)
]
fore_boxes = [
    (245, 435, 825, 1225),  # spotless central forehead
    (260, 420, 740, 920),   # spotless upper-left forehead
    (260, 420, 1130, 1310), # spotless upper-right forehead
]

print("Synthesizing seamless non-repeating real-scan fill textures for beard/brow/lid/mole healing...")
cheek_col = stochastic_synth([col_hp[y0:y1, x0:x1] for y0, y1, x0, x1 in cheek_boxes], N, N, 2381)
cheek_pore = stochastic_synth([pore_comb[y0:y1, x0:x1] for y0, y1, x0, x1 in cheek_boxes], N, N, 2381)
cheek_spec = stochastic_synth([spec_hp[y0:y1, x0:x1] for y0, y1, x0, x1 in cheek_boxes], N, N, 2381)

fore_col = stochastic_synth([col_hp[y0:y1, x0:x1] for y0, y1, x0, x1 in fore_boxes], N, N, 2382)
fore_pore = stochastic_synth([pore_comb[y0:y1, x0:x1] for y0, y1, x0, x1 in fore_boxes], N, N, 2382)
fore_spec = stochastic_synth([spec_hp[y0:y1, x0:x1] for y0, y1, x0, x1 in fore_boxes], N, N, 2382)

# 3) Surgical anatomical cleanup masks in normalized LPS UV space (y=0 top, y=1 bottom)
yy, xx = np.mgrid[0:N, 0:N].astype(np.float32) / float(N)

m_brow = np.clip(
    soft_ellipse(yy, xx, 0.256, 0.432, 0.028, 0.072, 0.35)
    + soft_ellipse(yy, xx, 0.256, 0.568, 0.028, 0.072, 0.35)
    + soft_ellipse(yy, xx, 0.256, 0.500, 0.024, 0.040, 0.40),
    0.0,
    1.0,
)
m_eye = np.clip(
    soft_ellipse(yy, xx, 0.298, 0.432, 0.036, 0.060, 0.35)
    + soft_ellipse(yy, xx, 0.298, 0.568, 0.036, 0.060, 0.35),
    0.0,
    1.0,
)
# Nose bridge specular streak + nostril paint spots -> replace with clean cheek/forehead real pore grain
m_nose_clean = np.clip(
    soft_ellipse(yy, xx, 0.400, 0.500, 0.038, 0.052, 0.40)
    + soft_ellipse(yy, xx, 0.340, 0.500, 0.052, 0.024, 0.45),
    0.0,
    1.0,
)
# Male beard/stubble region (upper lip, chin, jaw, lower cheeks, throat down to collarbone!)
m_beard = np.clip(
    soft_ellipse(yy, xx, 0.535, 0.500, 0.175, 0.195, 0.28)
    + soft_ellipse(yy, xx, 0.445, 0.355, 0.095, 0.080, 0.35)
    + soft_ellipse(yy, xx, 0.445, 0.645, 0.095, 0.080, 0.35)
    + soft_ellipse(yy, xx, 0.715, 0.500, 0.115, 0.145, 0.35),
    0.0,
    1.0,
)
m_lip = soft_ellipse(yy, xx, 0.468, 0.500, 0.032, 0.072, 0.35)

# Heal dark moles & UV border artifacts cleanly
lum_hp = 0.299 * col_hp[..., 0] + 0.587 * col_hp[..., 1] + 0.114 * col_hp[..., 2]
m_mole = np.clip(blur_arr((lum_hp < -0.028).astype(np.float32), 5.0) * 4.0, 0.0, 1.0)
m_border = np.clip(
    soft_ellipse(yy, xx, 0.035, 0.035, 0.065, 0.065, 0.3)
    + soft_ellipse(yy, xx, 0.035, 0.965, 0.065, 0.065, 0.3)
    + soft_box(yy, xx, 0.82, 1.0, 0.0, 1.0, 0.03, 0.01),
    0.0,
    1.0,
)

m_to_cheek = np.clip(np.maximum.reduce([m_beard, m_nose_clean, m_mole, m_border]), 0.0, 1.0)
m_to_fore = np.clip(np.maximum(m_brow, m_eye), 0.0, 1.0)

clean_col = col_hp * (1.0 - m_to_cheek[..., None]) + cheek_col * m_to_cheek[..., None]
clean_col = clean_col * (1.0 - m_to_fore[..., None]) + fore_col * m_to_fore[..., None]
clean_col *= (1.0 - 0.50 * m_eye[..., None]) * (1.0 - 0.60 * m_lip[..., None])

clean_pore = pore_comb * (1.0 - m_to_cheek) + cheek_pore * m_to_cheek
clean_pore = clean_pore * (1.0 - m_to_fore) + fore_pore * m_to_fore
clean_pore *= (1.0 - 0.55 * m_eye) * (1.0 - 0.65 * m_lip)

clean_spec = spec_hp * (1.0 - m_to_cheek) + cheek_spec * m_to_cheek
clean_spec = clean_spec * (1.0 - m_to_fore) + fore_spec * m_to_fore
clean_spec *= (1.0 - 0.50 * m_eye) * (1.0 - 0.75 * m_lip)

# Guarantee exact zero mean across the main face region so CIELAB landmarks stay rock-solid!
face_roi = (yy > 0.14) & (yy < 0.65) & (xx > 0.30) & (xx < 0.70)
for c in range(3):
    clean_col[..., c] -= float(clean_col[..., c][face_roi].mean())
clean_pore -= float(clean_pore[face_roi].mean())
clean_spec -= float(clean_spec[face_roi].mean())

# Encode cleanly into lossless 8-bit PNG centered at 128 (`0.5`):
# - Albedo high-pass: +-0.09 linear range -> 0..1 via `0.5 + clean_col / 0.18`
# - Pore height: +-3.0 std -> 0..1 via `0.5 + clean_pore / 6.0`
# - Specular breakup: +-3.0 std -> 0..1 via `0.5 + clean_spec / 6.0`
enc_col = np.clip((0.5 + clean_col / 0.18) * 255.0, 0, 255).round().astype(np.uint8)
enc_pore = np.clip((0.5 + clean_pore / 6.0) * 255.0, 0, 255).round().astype(np.uint8)
enc_spec = np.clip((0.5 + clean_spec / 6.0) * 255.0, 0, 255).round().astype(np.uint8)

Image.fromarray(enc_col, "RGB").save(os.path.join(out_dir, "lps_clean_albedo_hp.png"))
Image.fromarray(enc_pore, "L").save(os.path.join(out_dir, "lps_clean_pore_height.png"))
Image.fromarray(enc_spec, "L").save(os.path.join(out_dir, "lps_clean_spec_hp.png"))

prev = Image.new("RGB", (1536, 512))
prev.paste(Image.fromarray(enc_col, "RGB").resize((512, 512), Image.LANCZOS), (0, 0))
prev.paste(Image.fromarray(enc_pore, "L").convert("RGB").resize((512, 512), Image.LANCZOS), (512, 0))
prev.paste(Image.fromarray(enc_spec, "L").convert("RGB").resize((512, 512), Image.LANCZOS), (1024, 0))
prev.save(os.path.join(out_dir, "lps_clean_preview.png"))

zoom = Image.new("RGB", (1024, 512))
zoom.paste(Image.fromarray(enc_col[460:972, 768:1280], "RGB"), (0, 0))
zoom.paste(Image.fromarray(enc_pore[460:972, 768:1280], "L").convert("RGB"), (512, 0))
zoom.save(os.path.join(out_dir, "lps_clean_zoom.png"))

print(
    f"Saved clean non-repeating 4K-source LPS maps -> {out_dir}\n"
    f"  albedo_hp std={clean_col[face_roi].std():.4f}, pore std={clean_pore[face_roi].std():.3f}, spec std={clean_spec[face_roi].std():.3f}"
)
