# (round 212) Seamless chased 24K goldsmith texture + normal map (`jewel_collar.webp`, `jewel_collar_n.webp`)
# and faceted medieval cabochon gemstone texture + normal map (`jewel_gem.webp`, `jewel_gem_n.webp`) for
# 14th-century royal and court Livery Collars (portrait/src/collar_chain.rs).
# usage: python3 -I collar_tex.py <out_dir>
import os
import sys

import numpy as np
from PIL import Image


def height_to_normal(h: np.ndarray, strength: float = 2.6) -> np.ndarray:
    gx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
    gy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5 * strength
    nx, ny, nz = -gx, -gy, np.ones_like(h)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    rgb = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=-1)
    return np.round(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def fbm_tile(n: int, seed: int, octaves: tuple[tuple[int, float], ...]) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros((n, n), dtype=np.float32)
    yy, xx = np.mgrid[0:n, 0:n]
    for freq, amp in octaves:
        grid = rng.random((freq, freq)).astype(np.float32)
        fx = xx * (freq / n)
        fy = yy * (freq / n)
        x0 = np.floor(fx).astype(np.int32) % freq
        y0 = np.floor(fy).astype(np.int32) % freq
        x1 = (x0 + 1) % freq
        y1 = (y0 + 1) % freq
        tx = fx - np.floor(fx)
        ty = fy - np.floor(fy)
        tx = tx * tx * (3.0 - 2.0 * tx)
        ty = ty * ty * (3.0 - 2.0 * ty)
        v00, v10 = grid[y0, x0], grid[y0, x1]
        v01, v11 = grid[y1, x0], grid[y1, x1]
        val = (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty
        out += amp * val
    out -= out.min()
    return out / max(float(out.max()), 1e-6)


def make_collar_gold(out_dir: str) -> None:
    n = 512
    yy, xx = np.mgrid[0:n, 0:n]
    u = xx / n
    v = yy / n

    # Hammered medieval goldsmith micro-planishing + fine burnish grain
    hammer = fbm_tile(n, 2121, ((16, 0.45), (32, 0.35), (64, 0.20)))
    fine = fbm_tile(n, 2122, ((96, 0.6), (192, 0.4)))

    # Fluted longitudinal ribs + subtle beaded milgrain edges along link perimeter
    flute = 0.5 + 0.5 * np.cos(2.0 * np.pi * v * 4.0)
    beads_u = 0.5 + 0.5 * np.cos(2.0 * np.pi * u * 24.0)
    bead_band = np.exp(-((np.abs(v - 0.16) / 0.055) ** 2)) + np.exp(-((np.abs(v - 0.84) / 0.055) ** 2))
    milgrain = bead_band * (0.35 + 0.65 * beads_u)

    # Subtle chased medieval S-scroll motif along the center ridge
    center_band = np.exp(-((v - 0.5) / 0.20) ** 2)
    scroll = np.cos(2.0 * np.pi * (u * 8.0 + 0.18 * np.sin(2.0 * np.pi * v * 2.0)))
    chased = center_band * (0.5 + 0.5 * scroll)

    height = 0.32 * hammer + 0.10 * fine + 0.22 * flute + 0.24 * milgrain + 0.18 * chased
    height = (height - height.min()) / max(float(height.max() - height.min()), 1e-6)

    # Warm chased 24K gold albedo multiplier (recesses slightly patinated, ridges gleaming bright)
    ao = 0.72 + 0.28 * np.clip(height * 1.15, 0.0, 1.0)
    r = np.clip(ao * 1.00, 0.0, 1.0)
    g = np.clip(ao * (0.94 + 0.05 * height), 0.0, 1.0)
    b = np.clip(ao * (0.86 + 0.10 * height), 0.0, 1.0)
    rgb = np.round(np.stack([r, g, b], axis=-1) * 255.0).astype(np.uint8)

    nrm = height_to_normal(height, strength=3.4)
    Image.fromarray(rgb, 'RGB').save(os.path.join(out_dir, 'jewel_collar.webp'), 'WEBP', quality=88, method=6)
    Image.fromarray(nrm, 'RGB').save(os.path.join(out_dir, 'jewel_collar_n.webp'), 'WEBP', quality=88, method=6)


def make_gem(out_dir: str) -> None:
    n = 256
    yy, xx = np.mgrid[0:n, 0:n]
    ux = (xx / (n - 1) - 0.5) * 2.0
    uy = (yy / (n - 1) - 0.5) * 2.0
    rr = np.hypot(ux, uy)
    ang = np.arctan2(uy, ux)

    # Medieval octagonal table-cut cabochon with subtle facet bevels & deep crystal glow
    oct_r = rr / np.maximum(np.cos(((ang + np.pi / 8.0) % (np.pi / 4.0)) - np.pi / 8.0), 0.85)
    table = np.clip(1.0 - np.maximum(oct_r - 0.44, 0.0) / 0.56, 0.0, 1.0)
    dome = np.sqrt(np.clip(1.0 - rr * rr * 0.82, 0.0, 1.0))
    facets = 0.04 * np.cos(8.0 * ang) * np.clip((rr - 0.38) / 0.45, 0.0, 1.0)
    height = np.clip(0.65 * table + 0.35 * dome + facets, 0.0, 1.0)

    # Rich jewel internal fire: brighter luminous heart, deep velvety saturated rim
    glow = 0.52 + 0.48 * np.clip(1.0 - 0.65 * rr * rr, 0.0, 1.0) + 0.14 * np.exp(-((rr - 0.32) / 0.18) ** 2)
    fire = np.clip(glow, 0.0, 1.0)
    rgb = np.round(np.stack([fire, fire * 0.96, fire * 0.98], axis=-1) * 255.0).astype(np.uint8)
    nrm = height_to_normal(height, strength=4.0)

    Image.fromarray(rgb, 'RGB').save(os.path.join(out_dir, 'jewel_gem.webp'), 'WEBP', quality=90, method=6)
    Image.fromarray(nrm, 'RGB').save(os.path.join(out_dir, 'jewel_gem_n.webp'), 'WEBP', quality=90, method=6)


def main() -> None:
    out_dir = sys.argv[1] if len(sys.argv) > 1 else 'public/portrait/real'
    os.makedirs(out_dir, exist_ok=True)
    make_collar_gold(out_dir)
    make_gem(out_dir)
    print('wrote jewel_collar & jewel_gem maps to', out_dir)


if __name__ == '__main__':
    main()
