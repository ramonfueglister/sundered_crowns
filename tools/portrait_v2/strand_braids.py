# (V2 Gate 7) High-Contrast 3D Helical Braid Plait Fiber Synthesizer & Facial Frame Helpers.
# Outputs analytical 3D Plait Tube Normals (`lock_nrms`) + deep `0.09` crossover crevices so braids read crisply at 1x & 2.5x!
import numpy as np
from strand_groom_core import SkullField


def tuck_temple_behind_eye_plane(p, sx, layer=0):
    """Smooth C^1 ellipsoidal orbital/brow-bone guide deflection (`ZERO` sharp kinks or diagonal temple flaps!)."""
    out = np.asarray(p, dtype=np.float64).copy()
    if out[1] < 6.8 and out[2] > 0.4:
        # Smoothly deflect any temple lock outside the orbital/zygomatic keep-out ellipsoid `(x/rx)^2 + ((y-2.2)/4.6)^2 + ((z-2.6)/7.2)^2 >= 1`
        rx = 6.95 + 0.24 * layer
        ry = 4.65
        rz = 7.25
        dx = out[0] / rx
        dy = (out[1] - 2.2) / ry
        dz = (out[2] - 2.6) / rz
        ell = np.sqrt(dx * dx + dy * dy + dz * dz)
        if ell < 1.0 and out[2] > 1.2:
            # Push laterally toward `sx` and backward (`-Z`) with smooth cubic ease so lock curves stay silk-smooth
            u = 1.0 - ell
            ease = u * u * (3.0 - 2.0 * u)
            target_ax = max(abs(out[0]), rx * np.sqrt(max(0.0, 1.0 - dy * dy * 0.72)))
            out[0] = sx * (abs(out[0]) + (target_ax - abs(out[0])) * min(1.0, ease * 2.4))
            out[2] = out[2] - max(0.0, out[2] - 1.55) * min(1.0, ease * 1.8)
    return out


def synthesize_3strand_braid_fibers(
    skull: SkullField,
    center_pts,
    n_fibers,
    tube_r=1.02,
    orbit_r=0.54,
    freq=8.0,
    k_pts=12,
    seed=151,
):
    """Spawns `n_fibers` parallel 3D silk fibers weaving through a 3-plait medieval braid with true 3D plait normals & deep crevices!"""
    rng = np.random.default_rng(seed)
    cp_in = np.asarray(center_pts, dtype=np.float64)
    n_dense = 108
    s_in = np.linspace(0.0, 1.0, len(cp_in))
    s_d = np.linspace(0.0, 1.0, n_dense)
    cp = np.column_stack([np.interp(s_d, s_in, cp_in[:, c]) for c in range(3)])

    tang = np.zeros_like(cp)
    tang[1:-1], tang[0], tang[-1] = cp[2:] - cp[:-2], cp[1] - cp[0], cp[-1] - cp[-2]
    tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-8
    out_n = cp - skull.center[None, :]
    out_n -= (out_n * tang).sum(axis=-1, keepdims=True) * tang
    out_n /= np.linalg.norm(out_n, axis=-1, keepdims=True) + 1e-8
    side_n = np.cross(tang, out_n)
    side_n /= np.linalg.norm(side_n, axis=-1, keepdims=True) + 1e-8

    span_u = min(0.36, 2.1 / max(freq, 2.0))
    u_start = rng.uniform(0.0, 1.0 - span_u * 0.45, n_fibers)
    u_end = np.minimum(1.0, u_start + span_u * rng.uniform(0.86, 1.14, n_fibers))
    plait_k = rng.integers(0, 3, size=n_fibers)
    is_fly = rng.random(n_fibers) < 0.025

    r_ang = rng.uniform(0.0, 2.0 * np.pi, n_fibers)[:, None]
    r_mag = (np.sqrt(rng.uniform(0.08, 1.0, n_fibers)) * tube_r * np.where(is_fly, 1.32, 0.94))[:, None]
    twist_rate = rng.uniform(1.6, 2.6, n_fibers)[:, None]

    s_loc = np.linspace(0.0, 1.0, k_pts)[None, :]
    u_grid = u_start[:, None] + (u_end - u_start)[:, None] * s_loc
    taper = 0.76 + 0.24 * (np.sin(np.pi * np.clip(u_grid, 0.02, 0.98)) ** 0.36)
    t_ang = u_grid * freq * np.pi + plait_k[:, None] * (2.0 * np.pi / 3.0)

    idx_f = np.clip(u_grid * (n_dense - 1), 0.0, n_dense - 1.001)
    i0 = idx_f.astype(np.int32)
    fr = (idx_f - i0)[..., None]
    c_pos = cp[i0] * (1.0 - fr) + cp[i0 + 1] * fr
    c_side = side_n[i0] * (1.0 - fr) + side_n[i0 + 1] * fr
    c_out = out_n[i0] * (1.0 - fr) + out_n[i0 + 1] * fr

    weave_side = orbit_r * np.sin(t_ang) * taper
    weave_out = orbit_r * 0.64 * np.cos(2.0 * t_ang) * taper
    ang_fib = r_ang + s_loc * twist_rate
    ca, sa = np.cos(ang_fib), np.sin(ang_fib)
    fib_side = ca * r_mag * taper * 1.08
    fib_out = sa * r_mag * taper * 0.82 + np.where(is_fly, 0.24, 0.0)[:, None] * (s_loc ** 1.2)

    curves = c_pos + c_side * (weave_side + fib_side)[..., None] + c_out * (weave_out + fib_out)[..., None]

    # True 3D Plait Tube Normal (`lock_nrms`): rounds boldly over each weaving plait bump!
    bump_tilt = -0.45 * np.sin(2.0 * t_ang)
    c_tan = tang[i0] * (1.0 - fr) + tang[i0 + 1] * fr
    lock_nrms = (
        c_out * (0.48 + 0.62 * np.maximum(0.0, sa))[..., None]
        + c_side * (ca * 0.82)[..., None]
        + c_tan * bump_tilt[..., None]
    )
    lock_nrms /= np.linalg.norm(lock_nrms, axis=-1, keepdims=True) + 1e-8

    # Rich natural plait crossover crevices (`0.22` where one plait dives under -> `1.0` on gleaming outer plait crest!)
    over_crest = (0.5 + 0.5 * np.cos(2.0 * t_ang)) ** 1.15
    tube_crest = 0.42 + 0.58 * np.clip(0.5 + 0.5 * sa, 0.0, 1.0)
    groove_ao = np.clip(0.22 + 0.78 * over_crest * tube_crest, 0.22, 1.0)

    strand_id = np.clip(0.50 * (plait_k / 2.0) + 0.50 * rng.random(n_fibers), 0.0, 1.0).astype(np.float32)
    rad_scale = (rng.uniform(0.94, 1.18, n_fibers) * np.where(is_fly, 0.60, 1.0)).astype(np.float32)
    return curves, lock_nrms, groove_ao, strand_id, rad_scale
