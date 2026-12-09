// Singleton serialized WebGPU Portrait V2 renderer for the in-game person panel (`src/people/panel.ts`).
// Streams only the strand shards needed by the active person via `HairStrandBank`.
import type { PortraitPerson } from '../portrait/wire';
import { loadMedievalBackdropBank, type V2BackdropBank } from './backdrops_v2';
import { personToV2Spec } from './from_person';
import { createHairStrandBank, type HairStrandBank } from './hair_strands_tsl';
import { loadIctHeadPack, type IctHeadPack } from './loader';
import { loadV2Textures } from './materials_tsl';
import { PortraitStageV2 } from './stage_v2';
import { loadWardrobePack } from './wardrobe_tsl';

interface V2PanelRuntime {
  pack: IctHeadPack;
  backdrops: V2BackdropBank;
  strandBank: HairStrandBank;
  stage: PortraitStageV2;
}

let runtimePromise: Promise<V2PanelRuntime> | null = null;
let renderChain: Promise<void> = Promise.resolve();

async function getRuntime(baseDir: string, width: number, height: number): Promise<V2PanelRuntime> {
  if (!runtimePromise) {
    runtimePromise = (async () => {
      const strandBank = createHairStrandBank(`${baseDir}/strands`);
      const [headRes, tex, wardrobePack, backdrops] = await Promise.all([
        loadIctHeadPack(`${baseDir}/ict_head_v2.bin.gz`),
        loadV2Textures(`${baseDir}/tex`),
        loadWardrobePack(`${baseDir}/wardrobe_v2.bin.gz`, `${baseDir}/wardrobe_tex`),
        loadMedievalBackdropBank(`${baseDir}/bg`),
        strandBank.loadManifest(),
      ]);
      const stage = await PortraitStageV2.create(headRes.pack, tex, strandBank.pack, wardrobePack, width, height);
      return { pack: headRes.pack, backdrops, strandBank, stage };
    })().catch((err) => {
      runtimePromise = null;
      throw err;
    });
  }
  return runtimePromise;
}

/** Renders a `PortraitPerson` onto `into` using sharded Portrait V2 streaming, safely serialized across clicks. */
export async function drawPersonPortraitV2(
  person: PortraitPerson,
  culture: string | undefined,
  into: HTMLCanvasElement,
  baseDir = '/portrait_v2',
  isStale?: () => boolean,
): Promise<void> {
  const rt = await getRuntime(baseDir, into.width || 448, into.height || 560);
  if (isStale?.()) return;
  const spec = personToV2Spec(person, rt.pack.semanticAxes, culture);
  const shardIds = (spec.attachments ?? []).map((a) => a.assetId);
  await rt.strandBank.ensureAssets(shardIds);
  if (isStale?.()) return;

  const task = renderChain.then(async () => {
    if (isStale?.()) return;
    const res = await rt.stage.renderPortrait(spec, rt.backdrops);
    if (isStale?.()) return;
    const ctx = into.getContext('2d');
    if (ctx) ctx.drawImage(res.canvas, 0, 0, into.width, into.height);
  });
  renderChain = task.catch(() => {});
  return task;
}
