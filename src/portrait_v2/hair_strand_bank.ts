// (V2 Streaming) On-demand sharded 3D strand loader (`public/portrait_v2/strands/<id>.bin.gz`),
// cutting per-character in-game download from ~46 MB to ~2-10 MB while caching loaded assets across clicks.
import { decodeStrandPackBytes, type HairStrandAsset, type HairStrandPack } from './hair_strands_data';

const DEFAULT_BUST = '?v=88';

export interface HairStrandManifestEntry {
  id: string;
  kind: 'hair' | 'beard' | 'brows';
  nStrands: number;
  kPts: number;
  bytesGz: number;
  bytesRaw: number;
}

export interface HairStrandManifest {
  magic: string;
  scaleCm: number;
  assets: HairStrandManifestEntry[];
}

export interface HairStrandBank {
  readonly pack: HairStrandPack;
  loadManifest: () => Promise<HairStrandManifest>;
  ensureAssets: (ids: readonly string[]) => Promise<HairStrandPack>;
}

function bustOf(): string {
  return (typeof window !== 'undefined' && window.location.search) || DEFAULT_BUST;
}

/** Creates an incremental in-memory cache + manifest-driven shard fetcher for `strands/*.bin.gz`. */
export function createHairStrandBank(baseDir = '/portrait_v2/strands'): HairStrandBank {
  const dir = baseDir.endsWith('.bin.gz')
    ? baseDir.replace(/\/[^/]+\.bin\.gz$/, '/strands')
    : baseDir.replace(/\/+$/, '');
  const assets = new Map<string, HairStrandAsset>();
  const pack: HairStrandPack = { assets, bytesGz: 0 };
  let manifestPromise: Promise<HairStrandManifest> | null = null;
  const inFlight = new Map<string, Promise<void>>();

  const loadManifest = (): Promise<HairStrandManifest> => {
    manifestPromise ??= fetch(`${dir}/manifest.json${bustOf()}`).then(async (res) => {
      if (!res.ok) throw new Error(`portrait_v2: failed to fetch ${dir}/manifest.json (${res.status})`);
      return (await res.json()) as HairStrandManifest;
    });
    return manifestPromise;
  };

  const fetchShard = (id: string): Promise<void> => {
    if (assets.has(id)) return Promise.resolve();
    const pending = inFlight.get(id);
    if (pending) return pending;
    const p = fetch(`${dir}/${id}.bin.gz${bustOf()}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`portrait_v2: failed to fetch ${dir}/${id}.bin.gz (${res.status})`);
        const headerLen = Number(res.headers.get('content-length')) || 0;
        const decoded = decodeStrandPackBytes(new Uint8Array(await res.arrayBuffer()), headerLen);
        for (const [k, v] of decoded.assets) assets.set(k, v);
        pack.bytesGz += decoded.bytesGz;
      })
      .finally(() => {
        inFlight.delete(id);
      });
    inFlight.set(id, p);
    return p;
  };

  const ensureAssets = async (ids: readonly string[]): Promise<HairStrandPack> => {
    const uniq = [...new Set(ids)];
    await Promise.all(uniq.map((id) => fetchShard(id)));
    return pack;
  };

  return { pack, loadManifest, ensureAssets };
}

/** Drop-in loader for showcase/tests: loads the manifest and fetches `onlyIds` (or all 11 shards). */
export async function loadHairStrandPack(
  baseDir = '/portrait_v2/strands',
  onlyIds?: readonly string[],
): Promise<HairStrandPack> {
  const bank = createHairStrandBank(baseDir);
  if (onlyIds && onlyIds.length > 0) {
    return bank.ensureAssets(onlyIds);
  }
  const man = await bank.loadManifest();
  return bank.ensureAssets(man.assets.map((a) => a.id));
}
