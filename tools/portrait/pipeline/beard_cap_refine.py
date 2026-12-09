# Refines painted beard cap textures (`beard_crop_cap`, `beard_short1356_cap`, `beard_stubble1356_cap`) in-place
# while preserving 100% of their exact stereographic UV alignment on MakeHuman's face:
#  1. Softly feathers & scatters the harsh upper cheek / lip-margin edge into delicate organic stubble hairs
#     gradually fading into skin (eliminating glued-on dark wool edges).
#  2. Enhances crisp individual multi-tonal hair fibers & directional micro-strand detail inside the beard body
#     (replacing uniform muddy felt with real sunlit CK3 beard hair texture).
#  3. Writes a matching crisp tangent-space normal map (`*_n.webp`) so beard caps catch directional sheen.
# usage: python3 -I beard_cap_refine.py in.webp out.webp out_n.webp [crop|short|stubble]
import sys

import numpy as np
from PIL import Image, ImageFilter

src, out, out_n = sys.argv[1:4]
mode = sys.argv[4] if len(sys.argv) > 4 else "crop"

im = np.asarray(Image.open(src).convert("RGBA")).astype(np.float64) / 255.0
H, W = im.shape[:2]
rgb0 = im[..., :3].mean(axis=-1)
a0 = im[..., 3]
rng = np.random.default_rng({"crop": 1891, "short": 1892, "stubble": 1893}.get(mode, 1890))

# 1) Measure smooth inward density via multi-radius blurs of the original alpha mask
# This tells us cleanly how close each pixel is to the outer cheek/lip edge (0 at edge, 1 deep inside beard)
a_sm1 = np.asarray(Image.fromarray((a0 * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(8.0))).astype(np.float64) / 255.0
a_sm2 = np.asarray(Image.fromarray((a0 * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(24.0))).astype(np.float64) / 255.0
a_sm3 = np.asarray(Image.fromarray((a0 * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(46.0))).astype(np.float64) / 255.0

# Soft organic transition factor along borders (wide cheek feathering across y < 0.74*H & side cheekbones)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
upper_cheek = np.clip((0.74 * H - yy) / (0.20 * H), 0.0, 1.0)
side_cheek = np.clip((np.abs(xx - 0.5 * W) - 0.10 * W) / (0.14 * W), 0.0, 1.0) * np.clip((0.80 * H - yy) / (0.16 * H), 0.0, 1.0)
cheek_zone = np.maximum(upper_cheek, side_cheek)
# Mouth hole region sits near center (x ~ 0.5*W, y ~ 0.42*H): keep ONLY the inner lip opening crisp,
# while letting the UPPER moustache top edge (yy < 0.39*H) feather softly into skin below the nose!
mouth_d = np.hypot((xx - 0.5 * W) / (0.125 * W), (yy - 0.43 * H) / (0.056 * H))
near_mouth = np.clip((1.22 - mouth_d) / 0.36, 0.0, 1.0) * np.clip((yy - 0.385 * H) / (0.045 * H), 0.0, 1.0)
upper_moust_edge = np.clip((0.405 * H - yy) / (0.055 * H), 0.0, 1.0) * np.clip((0.16 * W - np.abs(xx - 0.5 * W)) / (0.06 * W), 0.0, 1.0)
cheek_zone = np.maximum(cheek_zone, upper_moust_edge * 0.92)

# Fine high-frequency hair-grain noise stretched slightly along downward growth (vertical/diagonal beard flow)
def fiber_noise(sx, sy, seed_off=0):
    g = np.random.default_rng(1899 + seed_off)
    raw = g.normal(0.0, 1.0, (max(4, H // sy), max(4, W // sx))).astype(np.float32)
    up = np.asarray(Image.fromarray(raw, "F").resize((W, H), Image.BICUBIC), dtype=np.float64)
    return up / (up.std() + 1e-6)

# Multi-scale anisotropic beard hair grain (fine individual hairs + medium whisker tufts)
g_fine = fiber_noise(1, 5, 1) * 0.55 + fiber_noise(2, 9, 2) * 0.45
g_tuft = fiber_noise(4, 16, 3) * 0.6 + fiber_noise(8, 28, 4) * 0.4
g_dot = fiber_noise(2, 3, 5)

# Smooth inward core ramp: 0 at outer boundary, 1 deep inside beard body (broad 52px organic cheek taper)
depth_in = np.clip((a_sm2 - 0.24) / 0.68, 0.0, 1.0)
depth_deep = np.clip((a_sm3 - 0.38) / 0.56, 0.0, 1.0)

if mode == "crop":
    # Full cropped beard under-layer: continuous soft-feathered cheek stubble bed so dark-bearded cheeks never show
    # patchy bare-skin holes between overlapping hair cards, while feathering organically at the outer cheek margin.
    soft_env = np.clip((a_sm2 ** 1.32) * (0.56 + 0.30 * g_fine + 0.14 * g_tuft), 0.0, 1.0)
    core_w = np.clip(depth_in * (1.0 - 0.36 * cheek_zone) + near_mouth * 0.58, 0.0, 1.0)
    core_w = core_w * core_w * (3.0 - 2.0 * core_w)
    a_core = a0 * np.clip(0.88 + 0.12 * g_fine + 0.06 * g_tuft, 0.64, 0.99)
    a_new = a_core * core_w + soft_env * (1.0 - core_w)
    a_new = np.clip(a_new * np.clip(a_sm1 * 1.36, 0.0, 1.0), 0.0, 0.96)
elif mode == "short":
    # Short groomed beard: clean directional hairs across cheeks & chin with smooth skin-to-stubble fade
    soft_env = np.clip((a_sm2 ** 1.50) * (0.46 + 0.38 * g_fine + 0.20 * g_dot), 0.0, 1.0)
    core_w = np.clip(depth_in * (1.0 - 0.68 * cheek_zone) + near_mouth * 0.55, 0.0, 1.0)
    core_w = core_w * core_w * (3.0 - 2.0 * core_w)
    a_core = a0 * np.clip(0.80 + 0.20 * g_fine + 0.10 * g_tuft, 0.42, 1.02)
    a_new = np.clip((a_core * core_w + soft_env * (1.0 - core_w)) * np.clip(a_sm1 * 1.36, 0.0, 1.0), 0.0, 1.0)
else:
    # Stubble: crisp delicate individual beard follicle dots & short fine hairs
    a_new = np.clip(a0 * np.clip(0.84 + 0.34 * g_dot + 0.20 * g_fine, 0.22, 1.25), 0.0, 1.0)

# 2) Gently enhance silky combed strand detail without introducing white salt-and-pepper static
mask = a0 > 0.15
orig_mean = float(rgb0[mask].mean()) if mask.any() else 0.55
rgb_blur = np.asarray(Image.fromarray((rgb0 * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.4))).astype(np.float64) / 255.0
hi = rgb0 - rgb_blur
boost = 0.75 if mode == "crop" else (1.05 if mode == "short" else 1.30)
rgb_new = rgb0 + hi * boost + (0.032 * g_fine + 0.025 * g_tuft) * (0.45 + 0.55 * a_new)
if mask.any():
    cur_m = float(rgb_new[mask].mean())
    if cur_m > 1e-4:
        rgb_new *= orig_mean / cur_m
rgb_new = np.clip(rgb_new, 0.06, 0.96)

# Save refined RGBA beard cap
out_img = Image.fromarray((np.dstack([rgb_new, rgb_new, rgb_new, a_new]) * 255.0).round().astype(np.uint8), "RGBA")
out_img.save(out, "WEBP", quality=92, method=6, exact=True, alpha_quality=100)

# 3) Generate crisp directional hair normal map so beard catches warm key & rim highlights
h = a_new * (0.55 + 0.45 * rgb_new) + 0.18 * g_fine * a_new
h_sm = np.asarray(Image.fromarray((np.clip(h, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))).astype(np.float64) / 255.0
gx = np.zeros_like(h_sm)
gy = np.zeros_like(h_sm)
gx[:, 1:-1] = (h_sm[:, 2:] - h_sm[:, :-2]) * 0.5
gy[1:-1, :] = (h_sm[2:, :] - h_sm[:-2, :]) * 0.5
k = 4.2 if mode == "short" else 3.6
n = np.dstack([-gx * k, gy * k, np.ones_like(h_sm)])
n /= np.linalg.norm(n, axis=-1, keepdims=True)
Image.fromarray(((n * 0.5 + 0.5) * 255.0).round().astype(np.uint8), "RGB").save(out_n, "WEBP", quality=90, method=6)

print(f"{mode}: {out} mean_a {a0.mean():.4f} -> {a_new.mean():.4f}, mean_rgb {orig_mean:.3f} -> {rgb_new[mask].mean():.3f}")
