# (V2 SOTA 2026) Headless Blender 5.1.2 Parent-Indexed Cohesive Lock Baker & BVHTree Crevice-AO Baker.
# Stores `sub_id` BEFORE `Duplicate Hair Curves` so every strand clumps strictly onto its own lock (ZERO cross-parting explosion!),
# with true SI-meter `Tip Spread` (`0.0006..0.0024 m`) for sharp pointed CK3 V-tip hair locks!
import os
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blender_ck3_ao import K_PTS, compute_normals_and_bvhtree_ao

ASSET_BLEND = (
    '/Applications/Blender.app/Contents/Resources/5.1/datafiles/assets/nodes/procedural_hair_node_assets.blend'
)
NODE_NAMES = [
    'Duplicate Hair Curves',
    'Clump Hair Curves',
    'Hair Curves Noise',
    'Trim Hair Curves',
]


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(ASSET_BLEND, link=False) as (df, dt):
        avail = set(df.node_groups)
        dt.node_groups = [n for n in NODE_NAMES if n in avail]


def _make_curves_obj(name, curves_cm):
    n_c, k_p, _ = curves_cm.shape
    cd = bpy.data.hair_curves.new(name)
    cd.add_curves([k_p] * n_c)
    cd.points.foreach_set('position', (np.asarray(curves_cm, dtype=np.float32) * 0.01).ravel())
    obj = bpy.data.objects.new(name, cd)
    bpy.context.collection.objects.link(obj)
    return obj


def _set_in(node, name, val):
    if name in node.inputs:
        node.inputs[name].default_value = val


def _eval_curves_attrs(obj, k_expected=K_PTS):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg).data
    n_c, n_p = len(ev.curves), len(ev.points)
    pts = np.empty(n_p * 3, dtype=np.float32)
    ev.points.foreach_get('position', pts)
    curves_cm = (pts.reshape(n_c, k_expected, 3) * 100.0).astype(np.float64)
    sid = np.empty(n_c, dtype=np.int32)
    ev.attributes['sub_id'].data.foreach_get('value', sid)
    return curves_cm, sid


def _run_parent_clump_stage(name, curves_cm, cfg):
    """Exact Parent-Index Inheritance pipeline: `InputIndex -> sub_id -> Duplicate -> Clump(TipSpread in m) -> Noise -> Trim -> Resample(20)`."""
    obj = _make_curves_obj(name, curves_cm)
    ng = bpy.data.node_groups.new(f'GN_{name}', 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    n_in, n_out = ng.nodes.new('NodeGroupInput'), ng.nodes.new('NodeGroupOutput')
    lk = ng.links.new

    n_idx = ng.nodes.new('GeometryNodeInputIndex')
    n_st = ng.nodes.new('GeometryNodeStoreNamedAttribute')
    n_st.domain = 'CURVE'
    n_st.data_type = 'INT'
    n_st.inputs['Name'].default_value = 'sub_id'

    n_dup = ng.nodes.new('GeometryNodeGroup')
    n_dup.node_tree = bpy.data.node_groups['Duplicate Hair Curves']
    _set_in(n_dup, 'Amount', int(cfg['dup']))
    _set_in(n_dup, 'Viewport Amount', 1.0)
    _set_in(n_dup, 'Radius', float(cfg['dup_r']))
    _set_in(n_dup, 'Distribution Shape', float(cfg.get('dup_shape', 0.55)))
    _set_in(n_dup, 'Tip Roundness', 0.25)
    _set_in(n_dup, 'Even Thickness', True)
    _set_in(n_dup, 'Seed', int(cfg['seed']))

    n_rd = ng.nodes.new('GeometryNodeInputNamedAttribute')
    n_rd.data_type = 'INT'
    n_rd.inputs['Name'].default_value = 'sub_id'

    n_cl = ng.nodes.new('GeometryNodeGroup')
    n_cl.node_tree = bpy.data.node_groups['Clump Hair Curves']
    _set_in(n_cl, 'Factor', float(cfg['clump_f']))
    _set_in(n_cl, 'Shape', float(cfg.get('clump_s', 0.58)))
    _set_in(n_cl, 'Tip Spread', float(cfg['tip_spread_m']))
    _set_in(n_cl, 'Existing Guide Map', True)
    _set_in(n_cl, 'Preserve Length', False)
    _set_in(n_cl, 'Seed', int(cfg['seed'] + 3))

    n_ns = ng.nodes.new('GeometryNodeGroup')
    n_ns.node_tree = bpy.data.node_groups['Hair Curves Noise']
    _set_in(n_ns, 'Factor', 0.65)
    _set_in(n_ns, 'Distance', float(cfg['noise_m']))
    _set_in(n_ns, 'Shape', 0.45)
    _set_in(n_ns, 'Scale', 10.0)
    _set_in(n_ns, 'Preserve Length', False)
    _set_in(n_ns, 'Seed', int(cfg['seed'] + 5))

    n_tr = ng.nodes.new('GeometryNodeGroup')
    n_tr.node_tree = bpy.data.node_groups['Trim Hair Curves']
    _set_in(n_tr, 'Scale Uniform', True)
    _set_in(n_tr, 'Replace Length', False)
    _set_in(n_tr, 'Length Factor', float(cfg['trim_len']))
    _set_in(n_tr, 'Random Offset', float(cfg['trim_rand']))
    _set_in(n_tr, 'Seed', int(cfg['seed'] + 7))

    n_res = ng.nodes.new('GeometryNodeResampleCurve')
    n_res.inputs['Count'].default_value = K_PTS

    lk(n_in.outputs['Geometry'], n_st.inputs['Geometry'])
    lk(n_idx.outputs['Index'], n_st.inputs['Value'])
    lk(n_st.outputs['Geometry'], n_dup.inputs['Geometry'])
    lk(n_dup.outputs['Geometry'], n_cl.inputs['Geometry'])
    lk(n_rd.outputs['Attribute'], n_cl.inputs['Guide Index'])
    lk(n_cl.outputs['Geometry'], n_ns.inputs['Geometry'])
    lk(n_ns.outputs['Geometry'], n_tr.inputs['Geometry'])
    lk(n_tr.outputs['Geometry'], n_res.inputs['Curve'])
    lk(n_res.outputs['Curve'], n_out.inputs['Geometry'])

    obj.modifiers.new('GN', 'NODES').node_group = ng
    return _eval_curves_attrs(obj)


def _bake_tier(name, guides_cm, sub_cfg, fib_cfg, layer_ao, rad_rng, is_wisp=False):
    sub_cm, _ = _run_parent_clump_stage(f'{name}_sub', guides_cm, sub_cfg)
    fib_cm, sub_ids = _run_parent_clump_stage(f'{name}_fib', sub_cm, fib_cfg)
    return (fib_cm, sub_ids, layer_ao, rad_rng, is_wisp)


def _bake_style(sid, data):
    t0 = time.perf_counter()
    _clear_scene()
    is_eleanor = sid == 'hair_ck3_braid_crown'

    tiers_out = [
        # Tier 0: 100% opaque dark under-mass foundation
        _bake_tier(
            f'{sid}_t0',
            data[f'{sid}__t0'],
            {
                'dup': 2,
                'dup_r': 0.0065,
                'clump_f': 0.35,
                'tip_spread_m': 0.0040,
                'noise_m': 0.0004,
                'trim_len': 1.0,
                'trim_rand': 0.01,
                'seed': 11,
            },
            {
                'dup': 38,
                'dup_r': 0.0075,
                'clump_f': 0.68,
                'clump_s': 0.24,
                'tip_spread_m': 0.0024,
                'noise_m': 0.0004,
                'trim_len': 0.98,
                'trim_rand': 0.03,
                'seed': 21,
            },
            0.20,
            (1.18, 1.44),
        ),
        # Tier 1: Cohesive primary sculpted CK3 S-wave / curl lock bundles with pointed tips
        _bake_tier(
            f'{sid}_t1',
            data[f'{sid}__t1'],
            {
                'dup': 2,
                'dup_r': 0.0042,
                'clump_f': 0.55,
                'tip_spread_m': 0.0018,
                'noise_m': 0.0005,
                'trim_len': 1.0,
                'trim_rand': 0.02,
                'seed': 31,
            },
            {
                'dup': 56 if is_eleanor else 60,
                'dup_r': 0.0046,
                'clump_f': 0.92,
                'clump_s': 0.26,
                'tip_spread_m': 0.00085,
                'noise_m': 0.00042,
                'trim_len': 0.96,
                'trim_rand': 0.045,
                'seed': 41,
            },
            0.78,
            (0.88, 1.14),
        ),
        # Tier 2: Hero overlapping surface & face-framing locks
        _bake_tier(
            f'{sid}_t2',
            data[f'{sid}__t2'],
            {
                'dup': 2,
                'dup_r': 0.0034,
                'clump_f': 0.62,
                'tip_spread_m': 0.0014,
                'noise_m': 0.0004,
                'trim_len': 1.0,
                'trim_rand': 0.02,
                'seed': 51,
            },
            {
                'dup': 72 if is_eleanor else 78,
                'dup_r': 0.0038,
                'clump_f': 0.94,
                'clump_s': 0.30,
                'tip_spread_m': 0.00060,
                'noise_m': 0.00035,
                'trim_len': 0.95,
                'trim_rand': 0.05,
                'seed': 61,
            },
            1.0,
            (0.84, 1.08),
        ),
        # Tier 3: Short 10-16 mm Pass-2 translucent hairline vellus baby-hairs
        _bake_tier(
            f'{sid}_t3',
            data[f'{sid}__t3'],
            {
                'dup': 1,
                'dup_r': 0.0020,
                'clump_f': 0.05,
                'tip_spread_m': 0.0030,
                'noise_m': 0.0004,
                'trim_len': 1.0,
                'trim_rand': 0.08,
                'seed': 71,
            },
            {
                'dup': 16,
                'dup_r': 0.0055,
                'clump_f': 0.08,
                'clump_s': 0.25,
                'tip_spread_m': 0.0042,
                'noise_m': 0.0005,
                'trim_len': 0.90,
                'trim_rand': 0.18,
                'seed': 81,
            },
            1.0,
            (0.32, 0.44),
            is_wisp=True,
        ),
    ]

    curves, nrms, gao, bkey, bsky, s_id, rad = compute_normals_and_bvhtree_ao(
        tiers_out, data[f'{sid}__col_v'], data[f'{sid}__col_f'], seed=101
    )
    print(
        f'Blender baked {sid:24s}: {len(curves):6d} strands, BVH sky p10={np.percentile(bsky, 10):.2f} p90={np.percentile(bsky, 90):.2f} in {time.perf_counter() - t0:.1f}s',
        flush=True,
    )
    return {
        f'{sid}__curves': curves.astype(np.float32),
        f'{sid}__lock_nrms': nrms.astype(np.float32),
        f'{sid}__groove_ao': gao.astype(np.float32),
        f'{sid}__bvh_key': bkey.astype(np.float32),
        f'{sid}__bvh_sky': bsky.astype(np.float32),
        f'{sid}__strand_id': s_id.astype(np.float32),
        f'{sid}__rad_scale': rad.astype(np.float32),
    }


def main():
    args = sys.argv[sys.argv.index('--') + 1 :]
    in_npz, out_npz = args[0], args[1]
    data = np.load(in_npz)
    styles = [
        'hair_ck3_braid_crown',
        'hair_ck3_warrior_swept',
        'hair_ck3_noble_short',
        'hair_ck3_queen_waves',
        'hair_ck3_prince_waves',
    ]
    out_dict = {}
    for sid in styles:
        out_dict.update(_bake_style(sid, data))
    os.makedirs(os.path.dirname(out_npz), exist_ok=True)
    np.savez_compressed(out_npz, **out_dict)
    print(f'Wrote {out_npz} ({os.path.getsize(out_npz) / 1048576:.2f} MB)', flush=True)


if __name__ == '__main__':
    main()
