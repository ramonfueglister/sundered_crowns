# Generates a 14th-century medieval tablet-woven gold orfrey (aurifrisium) embroidered neckline trim texture
# (`cloth_orfrey_figured.webp` & `_n.webp`, 1024x256).
# Uses England 1356's `_orfrey` + `_figured` convention: alpha = 0 draws bright metallic 24K gold couched embroidery
# with PMREM IBL (via `figuredLook` in src/portrait/look_shaders.ts), while alpha = 1 shows a deep velvety piped ground
# that contrasts cleanly against both dark silk and bright gold brocade gowns.
# usage: python3 -I orfrey_tex.py <public_portrait_real_dir>
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

real_dir = sys.argv[1]
W, H = 1024, 256
# 8 repeating Gothic tablet-woven medallions along 1024px (128px each, seamless horizontally)
REPEATS = 8

yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
u = (xx / W) * REPEATS  # 0..8
uf = u - np.floor(u) - 0.5  # -0.5..0.5 within each motif cell
v = yy / H  # 0..1 across trim breadth (0 = neckline rim, 1 = gown-side border)
vc = (v - 0.5) * 2.0  # -1..1 across trim


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / np.maximum(e1 - e0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# 1) Deep fine silk-velvet backing ground (darker than gown silk so gold & border pop even on gold brocade)
twill = 0.5 + 0.5 * np.sin((xx * 0.9 + yy * 0.9) * 0.95)
weave_x = 0.5 + 0.5 * np.sin(xx * 1.5)
weave_y = 0.5 + 0.5 * np.sin(yy * 1.5)
silk_ground = 0.42 + 0.06 * twill + 0.03 * (weave_x * weave_y - 0.5)

# Crisp dark velvet piping margins along top (v < 0.09) and bottom (v > 0.91) edges to frame the trim cleanly
piping_dark = smoothstep(0.02, 0.09, v) * (1.0 - smoothstep(0.91, 0.98, v))

# 2) Bold twin twisted metallic-gold braid cords framing the embroidery band
braid_wave = 0.5 + 0.5 * np.sin((xx / W) * REPEATS * 24.0 * np.pi + yy * 0.45)
cord_top = smoothstep(0.08, 0.11, v) * (1.0 - smoothstep(0.19, 0.22, v))
cord_bot = smoothstep(0.78, 0.81, v) * (1.0 - smoothstep(0.89, 0.92, v))
cords = np.clip((cord_top + cord_bot) * (0.82 + 0.18 * braid_wave), 0.0, 1.0)

# 3) Repeating Gothic diamond-and-quatrefoil couched goldwork along the center band (v in 0.24..0.76)
mx = uf * 2.0  # -1..1
my = (v - 0.5) / 0.24  # -1..1 inside center band
in_band = smoothstep(0.22, 0.26, v) * (1.0 - smoothstep(0.74, 0.78, v))

# Bold Gothic diamond lozenge frame
d_loz = np.abs(mx) * 0.80 + np.abs(my) * 0.94
loz_ring = np.exp(-(((d_loz - 0.76) / 0.125) ** 2)) * in_band

# Crisp central quatrefoil rosette + raised central pearl/gold boss
r = np.hypot(mx * 0.95, my)
ang = np.arctan2(my, mx * 0.95)
petal_r = 0.34 + 0.14 * np.cos(4.0 * ang)
quatrefoil = (1.0 - smoothstep(petal_r - 0.08, petal_r + 0.06, r)) * smoothstep(0.10, 0.17, r) * in_band
center_boss = (1.0 - smoothstep(0.09, 0.14, r)) * in_band

# Interlocking spandrel studs between lozenges
mx_s = ((u + 0.5) - np.floor(u + 0.5) - 0.5) * 2.0
d_mid_top = np.hypot(mx_s * 1.10, (my - 0.56) * 1.10)
d_mid_bot = np.hypot(mx_s * 1.10, (my + 0.56) * 1.10)
d_mid_ctr = np.hypot(mx_s * 1.10, my * 1.10)
trefoils = (
    (1.0 - smoothstep(0.12, 0.19, d_mid_top))
    + (1.0 - smoothstep(0.12, 0.19, d_mid_bot))
    + (1.0 - smoothstep(0.14, 0.22, d_mid_ctr))
) * in_band

# Couched gold thread micro-stitch modulation
stitch = 0.86 + 0.14 * np.sin(xx * 1.2 + yy * 0.55) * np.cos(yy * 0.9 - xx * 0.35)
gold_raw = np.clip(cords + 1.0 * loz_ring + 0.98 * quatrefoil + 1.0 * center_boss + 0.92 * trefoils, 0.0, 1.0)
gold_mask = smoothstep(0.12, 0.65, gold_raw)

# Bright metallic reflectance on gold threads (`0.90..0.99`), deep contrasting velvet ground (`0.22..0.46`)
gray = silk_ground * (0.48 + 0.52 * piping_dark) * (1.0 - gold_mask) + (0.90 + 0.09 * stitch) * gold_mask
gray = np.clip(gray, 0.14, 0.99)

# Alpha = 1 - gold_mask (so figuredLook draws rich 24K metallic gold where alpha == 0, deep velvet ground where alpha == 1)
alpha = np.clip(1.0 - gold_mask, 0.0, 1.0)

# Raised embroidery relief normal map + rounded border bevel
gm_sm = np.asarray(
    Image.fromarray((gold_mask * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float64
) / 255.0
bevel = np.sqrt(np.clip(1.0 - (vc**6), 0.0, 1.0))
h_map = 0.95 * gm_sm + 0.30 * braid_wave * (cord_top + cord_bot) + 0.14 * stitch * gold_mask + 0.40 * bevel
gx = (np.roll(h_map, -1, 1) - np.roll(h_map, 1, 1)) * 1.75
gy = np.zeros_like(h_map)
gy[1:-1, :] = (h_map[2:, :] - h_map[:-2, :]) * 1.75
n = np.dstack([-gx, gy, np.ones_like(h_map)])
n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-6
nor = np.clip(n * 0.5 + 0.5, 0.0, 1.0)

im = Image.fromarray((np.dstack([gray, gray, gray, alpha]) * 255.0).round().astype(np.uint8), "RGBA")
im.save(os.path.join(real_dir, "cloth_orfrey_figured.webp"), "WEBP", quality=92, method=6, exact=True, alpha_quality=100)
im_n = Image.fromarray((nor * 255.0).round().astype(np.uint8), "RGB")
im_n.save(os.path.join(real_dir, "cloth_orfrey_figured_n.webp"), "WEBP", quality=86, method=6)
print(
    f"orfrey trim packed: mean_gray={gray.mean():.3f} gold_share={gold_mask.mean():.3f}"
)
