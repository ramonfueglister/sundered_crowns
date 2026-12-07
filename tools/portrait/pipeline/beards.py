# Beards from the same pipeline as the hair (hairlib.py): a beard zone on the
# MakeHuman base head (cheek line, neckline, mouth and nose left free), a
# flow of growth (down on cheeks and chin, out and down on the upper lip,
# back towards the neck under the jaw), short beards lying on the skin, long
# beards hanging free below the chin (gravity, drawn together towards the
# middle, kept in front of neck and chest), cards bound to head.bin, and a
# painted layer of short hairs on the skin under them.
# usage: python3 -I beards.py base.obj outdir style name
#   style: region (control image) | stubble | short | full | phil | chin | trim (a full beard cut close, for 1350)
#          | crop (a full beard cut close as one painted layer that stands off the skin, without cards)
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
try:
    from PIL import Image, ImageDraw
except ImportError:      # (a Blender without PIL, as the one on Ramon's Mac: the locks alone need none)
    Image = ImageDraw = None
from hairlib import Head, dirs, ang, unit, tangent, golden, wisps, write_cards, paint_cap, write_head_obj

_argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
base, out, style, name = _argv[:4]
rng = np.random.default_rng(23)
HC = (0.0, 6.9, 0.35)          # the lower face's centre (base coordinates)
UVC = (0.0, -0.55, 0.83)        # texture centre of the painted layer: front and down
H = Head(base, ymin=5.65, hc=HC, xmax=1.3, elmin=-89, step=1.0,
         tkeep=lambda P: P[:, 1].max() < 7.9 and P[:, 2].min() > -0.35)
hc = H.hc

# --- the body seen from the front (max z per x, y), for hanging beards ---
def front_depth():
    vs, fs, g = [], [], None
    for l in open(base):
        if l.startswith('v '):
            vs.append([float(t) for t in l.split()[1:4]])
        elif l.startswith('g '):
            g = l.split()[1]
        elif l.startswith('f ') and g == 'body':
            fs.append([int(t.split('/')[0]) - 1 for t in l.split()[1:]])
    V = np.array(vs)
    X0, Y0, DX = -1.4, 3.6, 0.02
    Z = np.full((141, 181), -9.0)
    for f in fs:
        P = V[f]
        if P[:, 1].max() < 3.6 or P[:, 1].min() > 7.2 or P[:, 2].max() < -0.3:
            continue
        for k in range(1, len(f) - 1):
            tri = P[[0, k, k + 1]]
            i0 = int(np.floor((tri[:, 0].min() - X0) / DX)); i1 = int(np.ceil((tri[:, 0].max() - X0) / DX))
            j0 = int(np.floor((tri[:, 1].min() - Y0) / DX)); j1 = int(np.ceil((tri[:, 1].max() - Y0) / DX))
            ii, jj = np.meshgrid(np.arange(max(i0, 0), min(i1, 140) + 1), np.arange(max(j0, 0), min(j1, 180) + 1), indexing='ij')
            px, py = X0 + ii * DX, Y0 + jj * DX
            (x1, y1, z1), (x2, y2, z2), (x3, y3, z3) = tri
            den = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
            if abs(den) < 1e-9:
                continue
            l1 = ((y2 - y3) * (px - x3) + (x3 - x2) * (py - y3)) / den
            l2 = ((y3 - y1) * (px - x3) + (x1 - x3) * (py - y3)) / den
            l3 = 1 - l1 - l2
            ok = (l1 >= -1e-3) & (l2 >= -1e-3) & (l3 >= -1e-3)
            zz = l1 * z1 + l2 * z2 + l3 * z3
            Z[ii[ok], jj[ok]] = np.maximum(Z[ii[ok], jj[ok]], zz[ok])
    def zf(x, y):
        i = np.clip((x - X0) / DX, 0, 139.999); j = np.clip((y - Y0) / DX, 0, 179.999)
        i0, j0 = i.astype(int), j.astype(int); fi, fj = i - i0, j - j0
        return (Z[i0, j0] * (1 - fi) * (1 - fj) + Z[i0 + 1, j0] * fi * (1 - fj) + Z[i0, j0 + 1] * (1 - fi) * fj + Z[i0 + 1, j0 + 1] * fi * fj)
    return zf

# --- the beard zone: a signed distance (units, positive inside) ---
TOPS = {'stubble': 7.3, 'short': 7.45, 'full': 7.45, 'trim': 7.45, 'crop': 7.49, 'phil': 7.45, 'chin': 7.2}.get(style, 7.35)
RAISE = {'full': 0.04, 'trim': 0.04, 'crop': 0.04, 'phil': 0.07}.get(style, 0.0)
# the neckline: its height in front, how much higher it lies towards the neck, from which depth (z) and over which
# (Apoleia's reaches 0.15 below the chin and so down the front of the throat; `crop` ends under the jaw, a little
# behind the tip of the chin, whose underside lies at 6.155 to 6.2: a line at 6.2 cut a hole into the beard there)
NECK = tuple(float(t) for t in os.environ.get('CROP_NECK', '6.1,0.3,1.0,0.4').split(',')) if style == 'crop' else (6.05, 0.37, 0.8, 0.5)
# the zone's back edge (`crop`, round 91: CROP_BACK): the radius of the corner in which the neckline and the line
# in front of the ear meet (0: a corner), and how far back that line lies at the height of the neckline and of
# the jaw's angle (z at y 6.3 and 6.6). As it was (0, 0.25, 0.45) the line ran backwards on its way down: the
# beard covered the side of the neck behind the jaw, in profile a bib with two ruled edges and a corner
BACK = tuple(float(t) for t in os.environ.get('CROP_BACK', '0,0.25,0.45').split(',')) if style == 'crop' else (0.0, 0.25, 0.45)
# the mouth left free by where a direction passes the plane of the lips, and the moustache ending over it: `crop`
# always, any other style with LIPS=1 (without it they are written as Apoleia's were)
LIPS = style == 'crop' or os.environ.get('LIPS') == '1'

# the mouth left free: half its width, and its height above and below the line where the lips meet (6.6), on the
# plane of the lips. The base's lips are fuller than a man's of England: the beard's locks take a smaller one
# (`CROP_LOCK_MOUTH`, round 91)
MOUTH = (0.39, 0.12, 0.12)

def top_line(ax):
    """The zone's upper edge: its height at a distance from the face's middle (curved naturally under the nostrils,
    gently concave along the cheek, then sweeping smoothly up into the sideburn in front of the ear)."""
    if style == 'crop':
        return np.interp(
            ax,
            [0, 0.14, 0.28, 0.44, 0.56, 0.67, 0.77, 1.3],
            [6.765, 6.795, 6.745, 6.665, 6.695 + RAISE, 6.95 + RAISE, TOPS, TOPS],
        )
    return np.interp(ax, [0, 0.3, 0.45, 0.56, 0.67, 0.76, 1.3], [6.86, 6.85, 6.80, 6.76 + RAISE, 7.00 + RAISE, TOPS, TOPS])

def gfield(p):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    ax = np.abs(x)
    g = top_line(ax) - y
    gn = y - (NECK[0] + NECK[1] * np.clip((NECK[2] - z) / NECK[3], 0, 1))                    # neckline
    ge = z - np.interp(y, [6.3, 6.6, 6.85, 7.5], [BACK[1], BACK[2], 0.6, 0.66])            # in front of the ear
    if BACK[0] > 0:
        # the two lines meet in a corner behind the jaw: rounded, with this radius
        r = BACK[0]
        ge = np.where((gn < r) & (ge < r), r - np.hypot(np.clip(r - gn, 0, None), np.clip(r - ge, 0, None)), np.minimum(gn, ge))
    g = np.minimum(g, gn)
    g = np.minimum(g, ge)
    g = np.minimum(g, 0.86 - ax)
    em = (np.sqrt((x / 0.39) ** 2 + ((y - 6.6) / 0.12) ** 2) - 1) * 0.11          # the mouth
    if LIPS:
        # the skin point of a direction through the gap between the lips lies deep in the mouth's hollow, where
        # this test by depth does not reach: hairs rooted there showed as dark bars between the lips (Apoleia's own
        # beards were written so). Here the mouth is left free by where the direction passes the plane of the lips
        k = (1.5 - HC[2]) / np.maximum(z - HC[2], 1e-3)
        xm, ym = HC[0] + (x - HC[0]) * k, HC[1] + (y - HC[1]) * k
        em = (np.sqrt((xm / MOUTH[0]) ** 2 + ((ym - 6.6) / np.where(ym > 6.6, MOUTH[1], MOUTH[2])) ** 2) - 1) * 0.11
        g = np.minimum(g, np.where(z - HC[2] > 0.2, em, 1.0))
    else:
        g = np.minimum(g, np.where(z > 1.0, em, 1.0))
    if style == 'chin':
        # chin beard with moustache: the chin below the mouth, widening to the corners
        w = 0.32 + 0.14 * np.clip((y - 6.42) / 0.3, 0, 1)
        g = np.minimum(g, w - ax)
        g = np.minimum(g, z - 0.85)
    return g

def margin(th, el):
    d = dirs(th, el)
    return gfield(H.at(d, 0.0 * th)) / 0.015

def margin_with(mouth, th, el):
    """`margin` with another mouth left free."""
    global MOUTH
    keep, MOUTH = MOUTH, mouth
    try:
        return margin(th, el)
    finally:
        MOUTH = keep

# CROP_CHEEK (round 184): the full beard thins out towards the cheek. Its upper edge on the cheek was one dark line
# from the mouth's corner to the ear: the painted layer came to its full cover, and to its full distance off the
# skin, within `CROP_RAMP` and `CROP_EDGE` units of the zone's edge, and those units are measured straight down
# (`gfield`'s `top - y`), where the edge runs up the cheek steeply: across it they were 1 to 3 mm. And the strands
# began on that line in full number, breadth and length. The reference's beards grow thin there (looked at on
# `ck3_05` and `ck3_13`, not measured). Four numbers: over how far from that edge, measured over the skin (units,
# 0.1 = 1 cm), the beard comes to what it was, by a smooth step (the layer's distance off the skin; the share of
# its painted hairs that is left, each as it was, and, squared, the shade under them: `paint_cap(thin=)`); the
# share of the strands' bands that is there at the edge; a band's length there; its breadth there (each rising
# to 1 over the same distance, by where the band begins: `locks_from_wisps(shape=)`). `0.2,0,0.3,0.25` in the
# call. Tried: 1.2 cm with 0.15 kept and the layer's whole cover faded as one film (a fringe of single dark
# strands standing on bare skin); 1.4 cm (a narrower fringe, the edge still a line from three quarters); the
# strands' roots thinned in the place of the bands, and the strands grown over the form that comes down towards
# the cheek (either way every tuft and band of the beard falls anew: the lower outline was another than round
# 182's, and on one man of seven too even for that round's test, or all but). Every band that begins further
# in than that distance lies where it did in round 182. Not set: the beard of round 182, layer and strands byte
# for byte. PLACEHOLDER by eye.
CHEEK = [float(t) for t in os.environ['CROP_CHEEK'].split(',')] if style == 'crop' and os.environ.get('CROP_CHEEK') else None
_cheek_line = []
def cheek(p):
    """How far in from the zone's upper edge on the cheek skin points lie: 0 on it, 1 at `CHEEK[0]` and further."""
    if not _cheek_line:
        # the edge as points on the skin: where the upper line is the zone's edge, from beside the nose's wing on
        D = golden(1500000, np.random.default_rng(184), 0.0)
        sk = H.at(D, np.zeros(len(D)))
        ax = np.abs(sk[:, 0])
        on = (np.abs(top_line(ax) - sk[:, 1]) < 0.004) & (gfield(sk) > -0.008) & (ax > 0.36)
        _cheek_line.append(np.stack([ax[on], sk[on, 1], sk[on, 2]], -1))
    E = _cheek_line[0]
    q = np.stack([np.abs(p[..., 0]), p[..., 1], p[..., 2]], -1).reshape(-1, 3)
    near = (q[:, 0] > 0.3) & (q[:, 1] > 6.5)                # (elsewhere the edge is further than any reach)
    d = np.full(len(q), 9.0)
    idx = np.nonzero(near)[0]
    for i in range(0, len(idx), 4000):
        k = idx[i:i + 4000]
        d[k] = np.sqrt(((q[k][:, None, :] - E[None]) ** 2).sum(-1).min(1))
    g = np.clip(d / CHEEK[0], 0, 1)
    return (g * g * (3 - 2 * g)).reshape(p.shape[:-1])

def e_th(d):
    return tangent(np.stack([d[..., 2], np.zeros_like(d[..., 0]), -d[..., 0]], -1), d)

def const(v, d):
    return tangent(np.broadcast_to(np.array(v, float), d.shape).copy(), d)

def flow(d, th, el):
    p = H.at(d, 0.0 * th)
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    ax = np.abs(x)
    dn = const([0, -1, 0], d)
    fwd = const([0, 0, 1], d)
    out_ = np.sign(x + 1e-6)[..., None] * e_th(d)
    wm = (np.clip((y - 6.66) / 0.05, 0, 1) * np.clip((0.6 - ax) / 0.12, 0, 1) * np.clip((z - 1.1) / 0.2, 0, 1))[..., None]
    wc = np.clip((ax - 0.25) / 0.3, 0, 1)[..., None] * (1 - wm)
    wu = (np.clip((6.32 - y) / 0.12, 0, 1) * np.clip((1.25 - z) / 0.3, 0, 1))[..., None]
    t = dn + 0.25 * wc * fwd + wm * (1.1 * np.clip(ax / 0.12, 0, 1)[..., None] * out_ + 0.2 * dn) + wu * const([0, -0.4, -1.0], d)
    return unit(t)

def roots_b(n, at_least=0.5):
    P = golden(n * 24, rng, 0.003)
    P = P[margin(*ang(P)) > at_least]
    return P[rng.permutation(len(P))[:n]]

if style == 'region':
    # control image: vertices of the lower face, inside the zone brown, with flow arrows
    V = H.V
    used = np.unique(H.T)
    S = 700
    img = Image.new('RGB', (2 * S, S), (250, 250, 250))
    dr = ImageDraw.Draw(img)
    def px(a, b, off):
        return off + S / 2 + a * S / 2.4, S - (b - 5.6) * S / 2.2
    vd = unit(V[used] - hc)
    mv = margin(*ang(vd))
    sk = H.at(vd, 0 * mv)
    fl = flow(vd, *ang(vd))
    for view, off in ((0, 0), (1, S)):
        order = np.argsort(V[used, 2] if view == 0 else V[used, 0])
        for k in order:
            o = used[k]
            x, y, z = V[o]
            if not (5.7 < y < 7.6) or z < -0.6 or (view == 1 and x < -0.02):
                continue
            a = x if view == 0 else z - 0.5
            col = (205, 205, 205) if mv[k] <= 0 else (120, 70, 30)
            p = px(a, y, off)
            dr.ellipse([p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2], fill=col)
            if mv[k] > 0 and k % 3 == 0:
                q = sk[k] + fl[k] * 0.06
                p2 = px(q[0] if view == 0 else q[2] - 0.5, q[1], off)
                dr.line([p, p2], fill=(30, 120, 30))
    img.save(os.path.join(out, name + '.png'))
    print('zone vertices', int((mv > 0).sum()))
    sys.exit(0)

# --- per style ---
P_ = dict(
    # STUB_N: how many hairs are tried (those of them that fall into the zone are drawn: the call prints how many
    # and how many that is to the square centimetre); STUB_BASE: how dark the shade under the hairs is at most
    # (the layer's own, in the hair's colour); STUB_L: the hairs' length (0.01 = 1 mm). Without them Apoleia's
    stubble=dict(cards=False, Lc=float(os.environ.get('STUB_L', '0.013')), Lm=float(os.environ.get('STUB_L', '0.013')), base=float(os.environ.get('STUB_BASE', '0.3')), mean=0.5,
                 n=int(os.environ.get('STUB_N', '65000'))),
    shortcap=dict(cards=False, Lc=0.024, base=0.6, mean=0.55, n=95000),
    short=dict(cards=False, Lc=0.03, Lm=0.038, base=0.82, mean=0.55, n=115000),
    full=dict(cards=True, K=340, Nr=14000, L=(0.32, 0.62, 0.11), lift=(0.012, 0.09), hang=True, steps=18, w=(0.07, 0.16), taper=0.35, Lc=0.07, base=0.9, mean=0.55, n=110000, conv=0.55, wave=0.012, Lm=0.075),
    # a full beard cut close below the chin: fewer, broader cards that hardly taper, so that it reads as a mass
    # and not as single strands (TRIM_L, TRIM_W, TRIM_K to try others); TRIM_V: how much of the strands' image a
    # card shows from its root on (below 1 the thin tips are cut off, as scissors do)
    trim=dict(cards=True, K=int(os.environ.get('TRIM_K', '260')), Nr=14000, L=tuple(float(t) for t in os.environ.get('TRIM_L', '0.16,0.3,0.09').split(',')), lift=(0.012, 0.06), hang=True, steps=12,
              w=tuple(float(t) for t in os.environ.get('TRIM_W', '0.16,0.3').split(',')), taper=0.65, Lc=0.07, base=0.9, mean=0.55, n=110000, conv=0.5, wave=0.006, Lm=0.075),
    # the same beard without cards: its painted layer alone, standing off the skin by CROP_LIFT (at the jaw and
    # cheeks, under the chin) so that it has a thickness and an outline of its own. Cards of any width read as rows
    # of shingles on a beard this short, and lighter than the layer under them.
    crop=dict(cards=False, Lc=float(os.environ.get('CROP_LC', '0.08')), Lm=0.075, base=0.95, mean=0.55, n=int(os.environ.get('CROP_N', '130000'))),
    phil=dict(cards=True, K=380, Nr=16000, L=(0.5, 1.0, 0.13), lift=(0.012, 0.1), hang=True, steps=24, w=(0.08, 0.17), taper=0.35, Lc=0.07, base=0.9, mean=0.55, n=110000, conv=0.38, wave=0.022, Lm=0.085),
    chin=dict(cards=True, K=160, Nr=6000, L=(0.2, 0.42, 0.08), lift=(0.01, 0.05), hang=True, steps=14, w=(0.06, 0.13), taper=0.35, Lc=0.06, base=0.88, mean=0.55, n=80000, conv=0.6, wave=0.01, Lm=0.06),
)[style]

def lengths(P):
    """Root length: cheeks P['L'][0], chin P['L'][1], moustache P['L'][2]."""
    sk = H.at(P, np.zeros(len(P)))
    x, y, z = sk[:, 0], sk[:, 1], sk[:, 2]
    ax = np.abs(x)
    chin = np.clip(1 - ax / 0.55, 0, 1) ** 0.8 * np.clip((6.6 - y) / 0.25, 0, 1) ** 0.5
    under = np.clip((6.3 - y) / 0.15, 0, 1) * np.clip((1.2 - z) / 0.3, 0, 1)
    L0, L1, Lm = P_['L']
    L = L0 + (L1 - L0) * np.maximum(chin, 0.7 * under * np.clip(1 - ax / 0.7, 0, 1))
    must = (y > 6.66) & (ax < 0.55) & (z > 1.1)
    L = np.where(must, Lm, L)
    return L * (0.85 + 0.3 * rng.random(len(P))), must

if P_['cards']:
    zf = front_depth()
    P = roots_b(P_['Nr'])
    L, must = lengths(P)
    steps = P_['steps']
    l0, l1 = P_['lift']
    S = np.zeros((len(P), steps + 1, 3))
    d = P.copy()
    pos = H.at(d, np.full(len(P), l0))
    S[:, 0] = pos
    run = np.zeros(len(P))
    for s in range(1, steps + 1):
        f = s / steps
        t = flow(d, *ang(d))
        lift = l0 + (l1 - l0) * np.minimum(1, f * 1.6) * np.where(must, 0.35, 1.0)
        if P_['hang']:
            # gravity takes over along the strand, more for long strands
            wg = np.clip((run - 0.06) / 0.18, 0, 1) * np.where(must, 0.5, 1.0)
            hang = unit(np.stack([-P_['conv'] * pos[:, 0], -np.ones(len(P)), 0.12 * np.ones(len(P))], -1))
            t = unit((1 - wg)[:, None] * t + wg[:, None] * hang)
            pos = pos + t * (L / steps)[:, None]
            run += L / steps
            d = unit(pos - hc)
            # pushed out of the skin where the skin is known, never pulled onto it
            hgt = H.height(pos)
            on = pos[:, 1] > 5.85
            push = on & (hgt < lift)
            pos[push] = H.at(d[push], lift[push])
            # in front of neck and chest
            low = pos[:, 1] < 6.2
            zmin = zf(pos[:, 0], pos[:, 1]) + np.interp(pos[:, 1], [5.5, 6.2], [0.16, 0.05])
            pos[:, 2] = np.where(low, np.maximum(pos[:, 2], zmin), pos[:, 2])
            d = unit(pos - hc)
        else:
            pos = pos + t * (L / steps)[:, None]
            d = unit(pos - hc)
            pos = H.at(d, lift)
        S[:, s] = pos
    # moustache and beard as wisps of their own (no card across the mouth)
    # the moustache is painted (short cards look like teeth); cards only for the beard
    K = P_['K']
    Km = 0
    lab = np.full(len(S), -1)
    # chin beard: the cards start below the lower lip, the corners stay painted
    ok = ~must & ((S[:, 0, 1] < 6.47) if style == 'chin' else True)
    lab[ok] = wisps(S[ok], K, rng)
    # cards along each wisp's centre line, kept where it hangs; normal outward from
    # the beard's axis (the vertical line x = 0, z = 0.35 below the face's centre)
    cards, tiles, anchors, vstart = [], [], [], []
    for j in range(K):
        m = lab == j
        if m.sum() < 6:
            continue
        Sj = S[m]
        c = Sj.mean(0)
        mo = j >= K - Km
        cl = np.linspace(0.1, 0.5 if mo else 0.75, steps + 1)[None, :, None]
        Sj = Sj + (c[None] - Sj) * cl
        nrm = unit(np.stack([c[:, 0], np.maximum(c[:, 1] - HC[1], 0), c[:, 2] - HC[2]], -1))
        tang = unit(np.gradient(c, axis=0))
        b = unit(np.cross(tang, nrm))
        if P_['wave']:
            ph = rng.uniform(0, 6.3)
            run_c = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
            c = c + b * (P_['wave'] * np.clip(run_c / 0.1, 0, 1) * np.sin(2 * np.pi * run_c / 0.16 + ph))[:, None]
        lat = ((Sj - Sj.mean(0)[None]) * b[None]).sum(-1)
        wmin, wmax = P_['w']
        if mo:
            wmin, wmax = 0.05, 0.09
        w = np.clip(3.0 * np.sqrt((lat ** 2).mean(0)), wmin, wmax) * np.linspace(1.0, 0.7 if mo else P_['taper'], steps + 1)
        lift_c = np.where(np.arange(steps + 1) == 0, -0.004, 0.0)[:, None] * nrm
        cards.append((c - b * w[:, None] / 2 + lift_c, c + nrm * 0.006, c + b * w[:, None] / 2 + lift_c))
        # bind every column to the head at the wisp's root (the strand moves with the chin)
        root = Sj[:, 0].mean(0)
        hangs = c[:, 1] < 6.2
        anchors.append(np.where(hangs[:, None], root[None], c))
        tiles.append(int(rng.integers(0, 4)) if (not P_['hang'] or mo) else int(rng.integers(0, 8)))
        clen = float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum())
        vstart.append(0.0 if P_['hang'] else 1 - float(np.clip(clen / (4 * w[0]), 0.15, 1)))
    nv, nt = write_cards(H, out, name, cards, tiles, anchors=anchors, vstart=vstart,
                         vend=float(os.environ.get('TRIM_V', '1')) if style == 'trim' else 1.0)
    rl = unit(S[:, 0] - hc)
    wb = rng.uniform(0.62, 1.0, K)
    def shade(Q):
        near = np.empty(len(Q), int)
        for s0 in range(0, len(Q), 4000):
            near[s0:s0 + 4000] = (Q[s0:s0 + 4000] @ rl.T).argmax(1)
        return wb[lab[near]]
    np.save(os.path.join(out, name + '_strands.npy'), S)
    print(style, 'cards', len(cards), 'tris', nt, 'lowest y', round(float(S[:, :, 1].min()), 3))
else:
    with open(os.path.join(out, name + '.txt'), 'w') as f:
        f.write('0 0\n')
    shade = lambda Q: rng.uniform(0.7, 1.0, len(Q))

Lc, Lm = P_['Lc'], P_['Lm']
def Lfun(th, el):
    sk = H.at(dirs(th, el), 0.0 * th)
    x, y, z = sk[..., 0], sk[..., 1], sk[..., 2]
    wm = np.clip((y - 6.66) / 0.04, 0, 1) * np.clip((0.58 - np.abs(x)) / 0.1, 0, 1) * np.clip((z - 1.1) / 0.2, 0, 1)
    return Lc + (Lm - Lc) * wm
def crop_lift(V, m, tris, to_cheek=True):
    """How far the layer of a beard cut close stands off the skin (a vector per vertex): nothing at the zone's edge
    and on the upper lip, CROP_LIFT[0] on cheeks and jaw, CROP_LIFT[1] at the chin. Under the jaw the layer does
    not follow the skin into the hollow between jaw and neck: its vertices there (skin facing downwards) are
    drawn taut between the jaw's edge and the neckline, as a sheet over the skin (each moved along its normal
    towards the mean of its neighbours, CROP_TAUT times, never into the skin), which is the outline of a beard
    cut close seen from the side."""
    l0, l1 = (float(t) for t in os.environ.get('CROP_LIFT', '0.03,0.06').split(','))
    x, y, z = V[:, 0], V[:, 1], V[:, 2]
    ax = np.abs(x)
    # CROP_EDGE: over how far from the zone's edge the layer comes to its full distance (units of 1.5 mm) and the
    # exponent of that rise (4, 0.7 until round 90: full within 7 mm, steep at the edge, which under locks is a
    # slab with a straight side below the ear)
    e0, e1 = (float(t) for t in os.environ.get('CROP_EDGE', '4.0,0.7').split(','))
    inside = np.clip((m - 0.5) / e0, 0, 1) ** e1
    must = np.clip((y - 6.62) / 0.06, 0, 1) * np.clip((0.6 - ax) / 0.12, 0, 1) * np.clip((z - 1.05) / 0.2, 0, 1)
    chin = np.clip(1 - ax / 0.6, 0, 1) * np.clip((6.6 - y) / 0.3, 0, 1)
    amt = inside * (1 - 0.85 * must) * (l0 + (l1 - l0) * chin)
    if CHEEK and to_cheek:
        amt = amt * cheek(V)
    outw = unit(np.stack([x, np.zeros_like(x), np.maximum(z - HC[2], 0.2)], -1))
    off = amt[:, None] * (outw * (1 - 0.5 * chin)[:, None] + np.array([0, -1.0, 0.25])[None] * (0.9 * chin)[:, None])
    P = V + H.vn * 0.008 + off
    free = (m > 0.5) & (H.vn[:, 1] < float(os.environ.get('CROP_DOWN', '-0.25'))) & (y < 6.55)
    nb = {}
    for t in tris:
        for a in t:
            nb.setdefault(a, set()).update(b for b in t if b != a)
    ids = [i for i in np.nonzero(free)[0] if i in nb]
    nbl = [np.array(sorted(nb[i])) for i in ids]
    P0, vn = P[ids].copy(), H.vn[ids]
    for _ in range(int(os.environ.get('CROP_TAUT', '300'))):
        # along its own normal only, and never back into the skin: where chin and jaw bulge the layer stays on them
        d = ((np.array([P[n].mean(0) for n in nbl]) - P0) * vn).sum(1)
        P[ids] = P0 + vn * np.maximum(d, 0)[:, None]
    return P - V - H.vn * 0.008

def lips(d):
    """Where a direction passes the plane of the lips (as `gfield` takes the mouth for a beard cut close)."""
    p = H.at(d, 0.0 * d[..., 0])
    k = (1.5 - HC[2]) / np.maximum(p[..., 2] - HC[2], 1e-3)
    return HC[0] + (p[..., 0] - HC[0]) * k, HC[1] + (p[..., 1] - HC[1]) * k
# a moustache ends on the upper lip: over the mouth hairs that come from above end at an arch (MOUTH_CUT = half its
# width, its height over the line where the lips meet, 6.6, and the share of it over which the hairs fade out).
# Hairs that ran on over the line of the mouth lay on the lower lip, most of all on a mouth closed by raising
# it, and read as a row of teeth
MOUTH_CUT = tuple(float(t) for t in os.environ.get('MOUTH_CUT', '0.34,0.06,0.4').split(',')) if LIPS else None
def mouth_cut(root, d):
    (xr, yr), (x, y) = lips(root), lips(d)
    r = np.sqrt((x / MOUTH_CUT[0]) ** 2 + ((y - 6.6) / MOUTH_CUT[1]) ** 2)
    return np.where(yr > 6.6, np.clip((r - (1 - MOUTH_CUT[2])) / MOUTH_CUT[2], 0, 1), 1.0)

# --- a beard's locks (round 90): `CROP_LOCKS` in front of the call of `crop` writes `name_locks.txt` ---
# The painted layer is a shell: smooth, with one outline. A beard is a mass of short locks, each with a lit and a
# shaded flank, and its outline is their ends. The locks lie over the beard's form, which is the painted layer's
# (the skin lifted by `crop_lift`: off the cheeks and jaw, further at the chin, drawn taut under the jaw), not
# over the skin. Strands are grown on that form along the beard's flow (CROP_LOCK_L: their length on the cheeks,
# at the chin, on the upper lip), cut where they come to the lips and where they leave the beard's zone
# (CROP_LOCK_CUT: how far outside it, in units of 1.5 mm), and gathered into locks as a head's hair is
# (`hairlib.py` `write_locks`, switches `CROP_LOCK_...`).
# Round 176: the short beard has strands too (`short` with the same switches in front of it, which keep their
# names; `LIPS=1` with them, for the mouth). Its painted layer alone was a dark shell on the jaw with one outline,
# beside a full beard of strands (round 173). Its strands are grown over the skin of its own zone, lifted by
# `CROP_LIFT` as the full beard's form is (a millimetre or two, and not drawn taut under the jaw: `CROP_TAUT=0`).
if style in ('crop', 'short') and os.environ.get('CROP_LOCKS'):
    from hairlib import grow, write_locks, farthest
    def beard_form(to_cheek=True):
        V, T = H.V, H.T
        cm = margin(*ang(unit(V - hc)))
        # the layer's triangles as `paint_cap` takes them: near the zone, the skin's outer side alone
        ts = np.array([t for t in T if cm[t].max() > -7 and V[t][:, 1].min() > 5.7])
        cen = V[ts].mean(1)
        nrm = np.cross(V[ts[:, 1]] - V[ts[:, 0]], V[ts[:, 2]] - V[ts[:, 0]])
        ts = ts[(((cen - hc) * nrm).sum(1) > 0) & (np.linalg.norm(cen - hc, axis=1) > 0.85 * H.skin(unit(cen - hc)))]
        P = V + H.vn * 0.008 + crop_lift(V, cm, ts, to_cheek)
        D = dirs(*np.meshgrid(H.TH, H.EL, indexing='ij')).reshape(-1, 3)
        form = Head.__new__(Head)
        form.__dict__.update(H.__dict__)
        form.R = np.maximum(H.R, farthest(hc, P[ts[:, 0]], P[ts[:, 1]], P[ts[:, 2]], D).reshape(H.R.shape))
        return form, ('layer', P, ts)
    form, layer = beard_form()
    # (round 184) the strands are grown over the form as it was, so that each is round 182's strand and falls
    # into the same tuft and band; the beard's bands are then laid over the form that comes down to the skin
    # towards the cheek, and the moustache's over the old one
    grown = beard_form(False)[0] if CHEEK else form
    # CROP_LOCK_MOUTH (round 91): the mouth the locks leave free (half its width, its height above and below the
    # line where the lips meet). With the zone's own (0.39, 0.12, 0.12: the base's full lips with a margin) the
    # locks ended 5 to 8 mm above a man's upper lip and began as far below his lower one, a bare ring round the
    # mouth that the painted layer alone filled
    LM = tuple(float(t) for t in os.environ.get('CROP_LOCK_MOUTH', '0.39,0.12,0.12').split(','))
    margin_l = lambda th, el: margin_with(LM, th, el)
    def mouth_l(d):
        xm_, ym_ = lips(d)
        return np.sqrt((xm_ / LM[0]) ** 2 + ((ym_ - 6.6) / np.where(ym_ > 6.6, LM[1], LM[2])) ** 2), xm_, ym_
    rl_ = np.random.default_rng(90)
    NR = int(os.environ.get('CROP_LOCK_ROOTS', '9000'))
    Pl = golden(NR * 24, rl_, 0.003)
    Pl = Pl[margin_l(*ang(Pl)) > 0.5]
    Pl = Pl[rl_.permutation(len(Pl))[:NR]]
    skl = H.at(Pl, np.zeros(len(Pl)))
    axl, yl, zl = np.abs(skl[:, 0]), skl[:, 1], skl[:, 2]
    L0, L1, L2 = (float(t) for t in os.environ.get('CROP_LOCK_L', '0.32,0.45,0.14').split(','))
    chin_l = np.clip(1 - axl / 0.55, 0, 1) ** 0.8 * np.clip((6.6 - yl) / 0.25, 0, 1) ** 0.5
    must_l = (yl > 6.66) & (axl < 0.55) & (zl > 1.1)
    Ll = np.where(must_l, L2, L0 + (L1 - L0) * chin_l) * (0.85 + 0.3 * rl_.random(len(Pl)))
    # CROP_LOCK_CUT: how far outside the zone a strand is cut (units of 1.5 mm). Since round 91 up to five numbers:
    # so far in front, so far at the back, the depth (z) below which it is the back and above which the front, and
    # the share of it by which a strand is cut sooner by chance. With one number for all, the beard hung a
    # centimetre over its zone on the neck below the ear too, a bib with a ruled edge and a corner behind the jaw
    CUTS = [float(t) for t in os.environ.get('CROP_LOCK_CUT', '7').split(',')]
    def cut(Sl, less=None):
        # a strand ends where it comes to the mouth (a lock run on over it lies on the lips as a bar) and where it
        # leaves the zone (below the jaw the form goes on as the neck: a beard down to the collar)
        dl = unit(Sl - hc)
        far = CUTS[0]
        if len(CUTS) > 1:
            zs = H.at(dl, 0.0 * dl[..., 0])[..., 2]
            far = CUTS[1] + (CUTS[0] - CUTS[1]) * np.clip((zs - CUTS[2]) / (CUTS[3] - CUTS[2]), 0, 1)
            far = far * (1 - CUTS[4] * np.random.default_rng(92 + len(Sl)).random(len(Sl)))[:, None]
        if less is not None:
            # (round 182: a strand at its tuft's border is cut nearer the zone)
            far = far * less[:, None]
        gone = (mouth_l(dl)[0] < 1) | (margin_l(*ang(dl)) < -far)
        tt = np.arange(Sl.shape[1])
        whole = np.ones(len(Sl), bool)
        for i in np.where(gone.any(1))[0]:
            k = int(np.argmax(gone[i]))
            whole[i] = k > 3                                  # rooted at the very edge: no strand
            u = np.linspace(0, max(k - 1, 0), Sl.shape[1])
            for c in range(3):
                Sl[i, :, c] = np.interp(u, tt, Sl[i, :, c])
        return Sl[whole]
    # CROP_M_LOCKS (round 91): the moustache apart. On the upper lip the beard's flow runs out and down into the
    # mouth: strands of a moustache's length were cut at the lips after a few millimetres, and the locks made of
    # them, as broad as the beard's, stood on the lip as a row of chips. With this switch the roots on the upper
    # lip are the moustache's own: its strands sweep out along the lip (near the mouth along its outline, round
    # its corner and down into the beard: CROP_M_FLOW = from how far off the mouth's outline, as a share of the
    # mouth, the flow begins to turn and where it runs along it, and how much it is pushed off the lips),
    # CROP_M_L long, gathered into locks of their own number and measure (the switches of `write_locks` under
    # `CROP_M_LOCK_...`), and the beard's other locks are made without those roots
    MOUST = os.environ.get('CROP_M_LOCKS')
    extra = []
    if MOUST:
        rm_ = np.random.default_rng(91)
        Pm = golden(int(os.environ.get('CROP_M_TRIED', '1500000')), rm_, 0.0006)
        Pm = Pm[margin_l(*ang(Pm)) > 0.5]
        skm = H.at(Pm, np.zeros(len(Pm)))
        Pm = Pm[(skm[:, 1] > 6.66) & (np.abs(skm[:, 0]) < 0.55) & (skm[:, 2] > 1.1)]
        Pm = Pm[rm_.permutation(len(Pm))[:int(os.environ.get('CROP_M_ROOTS', '2400'))]]
        F0, F1, FP = (float(t) for t in os.environ.get('CROP_M_FLOW', '1.9,1.3,0.25').split(','))
        def flow_m(d, th, el):
            e, xm_, ym_ = mouth_l(d)
            sx = np.sign(xm_ + 1e-6)
            hy = np.where(ym_ > 6.6, LM[1], LM[2])
            # along the mouth's outline, away from the middle and round the corner; and straight off it
            along = np.stack([sx * (ym_ - 6.6) / hy ** 2, -np.abs(xm_) / LM[0] ** 2, 0 * xm_], -1)
            off = np.stack([xm_ / LM[0] ** 2, (ym_ - 6.6) / hy ** 2, 0 * xm_], -1)
            w = np.clip((F0 - e) / (F0 - F1), 0, 1)[..., None]
            return unit((1 - w) * flow(d, th, el) + w * (tangent(unit(along), d) + FP * tangent(unit(off), d)))
        Lms = float(os.environ.get('CROP_M_L', '0.2')) * (0.85 + 0.3 * rm_.random(len(Pm)))
        Sm = cut(grow(grown, Pm, Lms, 16, flow_m, lambda s_, d_, P0: 0.0 * d_[..., 0]))
        WM = tuple(float(t) for t in os.environ.get('CROP_M_WAVE', '0.003,0.002,0.15').split(','))
        extra = write_locks(H, H, out, name, Sm, 'CROP_M', wave=WM if len(WM) == 3 else None, form=grown, tip='0.45,0.12,0.6,0.5', root='0.2,0.03,0.8,0.3',
                            vary='0.4,0.25,0.04', jitter='0.004', ring='0.03', seed=91, label=style, write=False, first='0.9')
        print(style, 'moustache', len(Pm), 'roots', len(Sm), 'strands', len(extra), 'locks')
        Pl, Ll = Pl[~must_l], Ll[~must_l]
    Sl = grow(grown, Pl, Ll, 10, flow, lambda s_, d_, P0: 0.0 * d_[..., 0])
    # CROP_LOCK_TUFT (round 182): the full beard was a close mat with one closed outline (round 173 said so),
    # where the reference's ends in pointed tufts. The strands are gathered into so many tufts (by where they are
    # rooted and where they end, as `wisps` gathers them); over the last share of its way (the second number) a
    # strand goes towards its tuft's middle way by the third number; the strand that ends farthest from the
    # tuft's middle is shorter by the fourth number, by the power in the fifth of the way out: a tuft ends in a
    # point; a tuft as a whole is longer or shorter by the sixth, by chance; and the strand farthest out is cut
    # so much less far outside the beard's zone than `CROP_LOCK_CUT` says (the seventh, as a share; the tuft's
    # chance goes on it too, three times): the outline is the tufts' points. 0: the beard of round 173.
    # PLACEHOLDER by eye.
    TUFT = [float(t) for t in os.environ.get('CROP_LOCK_TUFT', '0').split(',')]
    far_l = None
    if TUFT[0] > 0:
        from hairlib import wisps
        rt_ = np.random.default_rng(182)
        of_t = wisps(Sl, int(TUFT[0]), rt_)
        n_s = Sl.shape[1]
        along = np.clip((np.arange(n_s) / (n_s - 1) - (1 - TUFT[1])) / TUFT[1], 0, 1) ** 1.5
        tt = np.arange(n_s)
        far_l = np.ones(len(Sl))
        for j in range(int(TUFT[0])):
            mem = np.where(of_t == j)[0]
            if len(mem) < 2:
                continue
            mid = Sl[mem].mean(0)
            out_ = np.linalg.norm(Sl[mem, -1] - mid[-1], axis=1)
            out_ = (out_ / max(out_.max(), 1e-9)) ** TUFT[4]
            Sl[mem] += TUFT[2] * along[None, :, None] * (mid[None] - Sl[mem])
            by = rt_.uniform(-1, 1)
            far_l[mem] = np.clip((1 - TUFT[6] * out_) * (1 + 3 * TUFT[5] * by), 0, 2)
            for i, k in zip(mem, np.clip((1 - TUFT[3] * out_) * (1 + TUFT[5] * by), 0.2, 1.0)):
                u = np.linspace(0, k * (n_s - 1), n_s)
                for c in range(3):
                    Sl[i, :, c] = np.interp(u, tt, Sl[i, :, c])
        print(style, 'tufts', int(TUFT[0]))
    Sl = cut(Sl, far_l)
    # CROP_LOCK_WAVE: a lock swings to the side and off the beard along its way (how far, how far, the length
    # of a wave; 0: straight)
    WAVE = tuple(float(t) for t in os.environ.get('CROP_LOCK_WAVE', '0.012,0.006,0.15').split(','))
    WAVE = WAVE if len(WAVE) == 3 else None
    rc_ = np.random.default_rng(184)
    def at_cheek(p):
        # (round 184) towards the cheek fewer bands, shorter and narrower ones: by where a band begins
        g = float(cheek(p[None])[0])
        return rc_.random() < CHEEK[1] + (1 - CHEEK[1]) * g, CHEEK[2] + (1 - CHEEK[2]) * g, CHEEK[3] + (1 - CHEEK[3]) * g
    # Round 173: the full beard is fine strands where it was 390 locks of 0.9 to 1.8 cm (beside the head's hair
    # of strands, rounds 171 and 172, the locks were fat noodles). The same strands are grown and gathered, into
    # 1800 wisps and 320 of the moustache's, each a flat band of 3 to 5 mm (the moustache's 1.8 to 3) with three
    # corners across; the image lies on them in true scale (`CROP_LOCK_ACROSS`, the old locks' mean breadth), each
    # is of a tone of its own (`CROP_LOCK_TONES`) and darker where it lies under the others (`CROP_LOCK_AO`:
    # baked in Blender with the head and the beard's painted layer standing in the scene). Run in the Blender on
    # Ramon's Mac and looked at there (docs/PORTRAITS.md, round 173; the call is in README.md). PLACEHOLDER by eye.
    write_locks(H, H, out, name, Sl, 'CROP', wave=WAVE, form=form, tip='0.45,0.18,0.75,0.5', root='0.3,0.1,0.25,0.3', vary='0.4,0.25,0.06',
                jitter='0.008', ring='0.04', seed=90, label=style, extra=extra, blockers=[('head', H.V, H.T), layer],
                shape=at_cheek if CHEEK else None)
    if os.environ.get('CROP_LOCKS_ONLY'):
        sys.exit(0)

cov = paint_cap(H, out, name, margin, flow, rng, Lfun, shade, n=P_['n'], steps=8, cut=mouth_cut if MOUTH_CUT else None,
                base=P_['base'], base_ramp=float(os.environ.get('CROP_RAMP', '1.5')) if style == 'crop' else 4.0, mean=P_['mean'], ymin=5.7, uvc=UVC,
                lift=crop_lift if style == 'crop' else None, thin=(lambda d: cheek(H.at(d, 0.0 * d[..., 0]))) if CHEEK else None)
print(style, 'cap coverage', round(cov, 3))
# the zone's area on the base head (triangles whose middle lies inside it), and the layer's hairs to the square centimetre
_tri = H.V[np.array(H.T)]; _cen = _tri.mean(1)
# (the skin's outer side alone: the walls of the mouth's hollow lie in the same directions)
_in = (margin(*ang(unit(_cen - hc))) > 0) & (_cen[:, 1] > 5.7) & (np.linalg.norm(_cen - hc, axis=1) > 0.85 * H.skin(unit(_cen - hc)))
_cm2 = 100 * 0.5 * np.linalg.norm(np.cross(_tri[:, 1] - _tri[:, 0], _tri[:, 2] - _tri[:, 0]), axis=1)[_in].sum()
print(style, 'zone', round(_cm2, 1), 'cm2,', H.cap_hairs, 'hairs,', round(H.cap_hairs / _cm2, 1), 'to the cm2')
write_head_obj(H, os.path.join(out, name + '_head.obj'))
