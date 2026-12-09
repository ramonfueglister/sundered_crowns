# Packs generated 14th-century painterly medieval bokeh backdrops (`backdrop_royal.webp`, `backdrop_court.webp`,
# `backdrop_village.webp`, 640x800, 4:5 vertical aspect ratio) into `public/portrait/real/`.
# Crops gently into the upper architectural portion (removing floor clutter behind bust portraits), adds shallow-DOF
# optical bokeh softening, and tones down window highlights so foreground 3D portraits pop clearly like CK3.
# usage: python3 -I pack_backdrops.py <src_dir> <public_portrait_real_dir>
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

src_dir, real_dir = sys.argv[1:3]
W, H = 640, 800

SPECS = [
    ("backdrop_royal", "backdrop_royal_*.jpg", 0.90, 2.8, 0.02),
    ("backdrop_court", "backdrop_court_*.jpg", 0.84, 3.2, 0.04),
    ("backdrop_village", "backdrop_village_*.jpg", 0.82, 3.4, 0.02),
]

for name, pattern, gain, blur_r, top_bias in SPECS:
    matches = sorted(glob.glob(os.path.join(src_dir, pattern)))
    if not matches:
        raise FileNotFoundError(f"missing backdrop source for {pattern} in {src_dir}")
    im = Image.open(matches[-1]).convert("RGB")
    sw, sh = im.size
    # Crop 4:5 portrait framing focused on upper hall/arches/windows (not floor)
    crop_w = int(sw * 0.92)
    crop_h = int(crop_w * H / W)
    if crop_h > sh:
        crop_h = sh
        crop_w = int(crop_h * W / H)
    x0 = (sw - crop_w) // 2
    y0 = max(0, min(sh - crop_h, int((sh - crop_h) * top_bias)))
    im = im.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((W, H), Image.LANCZOS)
    # Optical shallow-DOF bokeh soften so architecture reads as deep background behind 3D bust
    im = im.filter(ImageFilter.GaussianBlur(blur_r))

    arr = np.asarray(im, dtype=np.float64) / 255.0
    # Gentle shadow lift so dark right-hand Gothic arches & tapestries stay subtly readable behind the portrait
    arr = np.power(np.clip(arr, 0.0, 1.0), 0.88)
    arr = arr / (1.0 + 0.58 * arr) * 1.42
    # Rich moody CK3 darkening + gentle warm umber edge vignette
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    nx = (xx / W - 0.45) * 1.15
    ny = (yy / H - 0.36) * 1.05
    r = np.hypot(nx, ny)
    vig = np.clip(1.0 - 0.34 * np.clip((r - 0.32) / 0.85, 0.0, 1.0) ** 1.5, 0.48, 1.0)
    # Slight warm medieval candlelight grade
    grade = np.array([1.03, 0.97, 0.89]) * gain
    out = np.clip(arr * grade[None, None, :] * vig[..., None], 0.0, 1.0)

    out_path = os.path.join(real_dir, f"{name}.webp")
    Image.fromarray((out * 255.0).round().astype(np.uint8), "RGB").save(out_path, "WEBP", quality=84, method=6)
    print(f"packed {name}.webp: mean={out.mean():.3f} max={out.max():.3f} size={os.path.getsize(out_path)//1024}KB")
