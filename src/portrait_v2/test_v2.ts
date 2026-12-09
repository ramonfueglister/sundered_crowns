// (V2 Gate 2) Isolated showcase rendering 6 calibrated ICT-FaceKit (MIT) medieval characters with
// artist-authored CC0/CC-BY multi-layer hair & beard cards and Two-Pass Marschner R/TT/TRT WebGPU/TSL + AgX shading.
import { loadMedievalBackdropBank } from './backdrops_v2';
import { loadHairStrandPack } from './hair_strands_tsl';
import { loadIctHeadPack, type SemanticAxes } from './loader';
import { loadV2Textures } from './materials_tsl';
import { PortraitStageV2, type V2PortraitSpec } from './stage_v2';
import { loadWardrobePack } from './wardrobe_tsl';

declare global {
  interface Window {
    portraitsV2Done?: boolean;
    portraitsV2Error?: string;
    portraitsV2Stats?: {
      backend: string;
      loadMs: number;
      bytesGz: number;
      hairGz: number;
      totalTris: number;
      portraits: { id: string; evalMs: number; drawMs: number; hairTris: number }[];
    };
  }
}

function addVec(dst: number[], src: readonly number[] | undefined, scale: number): void {
  if (!src) return;
  for (let i = 0; i < Math.min(dst.length, src.length); i++) {
    dst[i] = dst[i]! + src[i]! * scale;
  }
}

function buildIdentity(
  axes: SemanticAxes,
  sex: 'female' | 'male',
  sexStrength: number,
  traits: Record<string, number>,
  seed: number,
): number[] {
  const w = new Array<number>(axes.n_modes).fill(0);
  // Base calibrated CC0 female / male Light-Stage identity vector
  addVec(w, sex === 'female' ? axes.female_pca : axes.male_pca, sexStrength);
  // Emphasize true sex contrast smoothly along the calibrated sex axis
  addVec(w, axes.sex_axis, sex === 'female' ? -0.45 * sexStrength : 0.45 * sexStrength);
  // Apply orthogonal anthropometric trait sliders
  for (const [k, v] of Object.entries(traits)) {
    addVec(w, axes.traits[k], v);
  }
  // Subtle deterministic individual micro-variation across mid PCA modes (modes 4..24) so every face is unique
  let s = seed * 1664525 + 1013904223;
  for (let k = 4; k < 24; k++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const u1 = ((s >>> 8) + 1) / 16777217;
    s = (s * 1664525 + 1013904223) >>> 0;
    const u2 = ((s >>> 8) + 1) / 16777217;
    const z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
    w[k] = w[k]! + z * 0.24 * (1 - k / 32);
  }
  return w;
}

function loadBackdrop(url: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

async function main(): Promise<void> {
  const wall = document.getElementById('wall')!;
  const meta = document.getElementById('meta')!;

  const [{ pack, loadMs, bytesGz }, tex, hairPack, wardrobePack, backdropBank, fallbackBg] = await Promise.all([
    loadIctHeadPack('/portrait_v2/ict_head_v2.bin.gz'),
    loadV2Textures('/portrait_v2/tex'),
    loadHairStrandPack('/portrait_v2/strands'),
    loadWardrobePack('/portrait_v2/wardrobe_v2.bin.gz', '/portrait_v2/wardrobe_tex'),
    loadMedievalBackdropBank('/portrait_v2/bg'),
    loadBackdrop('/portrait/real/backdrop_court.webp'),
  ]);
  const backdrop = Object.keys(backdropBank).length > 0 ? backdropBank : fallbackBg;

  const stage = await PortraitStageV2.create(pack, tex, hairPack, wardrobePack, 360, 450);
  const ax = pack.semanticAxes;

  const cast: V2PortraitSpec[] = [
    {
      id: 'v2_eleanor',
      label: 'Lady Eleanor (24)',
      subtitle: 'Braided Medieval Crown Updo · Teal Brocade Gown',
      idWeights: buildIdentity(ax, 'female', 1.32, { jaw_width: -0.58, lip_fullness: 0.24, nose_width: -0.42 }, 101),
      expWeights: {
        sculpt_feminine: 1.05,
        sculpt_brow_slim: 0.85,
        mouthSmile_L: 0.32,
        mouthSmile_R: 0.26,
        cheekRaiser_L: 0.22,
        cheekRaiser_R: 0.18,
        browOuterUp_L: 0.08,
        browOuterUp_R: 0.06,
        eyeSquint_L: 0.14,
        eyeSquint_R: 0.12,
        eyeBlink_L: 0.06,
        eyeBlink_R: 0.06,
      },
      yawDeg: 20,
      pitchDeg: -2.5,
      rollDeg: 2.8,
      shoulderTiltDeg: -3.2,
      gazeFollow: 0.86,
      backdropTheme: 'palace_lattice',
      look: {
        skinHex: '#e8b38f',
        melanin: 0.1,
        ageFactor: 0.05,
        poreStrength: 1.24,
        stubble: 0.0,
        rosiness: 0.78,
        imperfection: 0.24,
        browOpacity: 0.36,
        irisOuterHex: '#2c5140',
        irisInnerHex: '#a8823c',
        browHex: '#2e1b11',
        lashHex: '#100a07',
      },
      attachments: [
        {
          assetId: 'hair_ck3_braid_crown',
          look: { baseHex: '#2a160b', greyRatio: 0.0, roughR: 0.145, sheen: 0.98 },
        },
        {
          assetId: 'brows_3d_female',
          look: { baseHex: '#2e1b11', greyRatio: 0.0, roughR: 0.3, sheen: 0.12 },
        },
      ],
      wardrobe: ['torso_female', 'garment_eleanor_gown'],
    },
    {
      id: 'v2_godfrey',
      label: 'Duke Godfrey (38)',
      subtitle: 'Swept Warrior Hair · Connected Beard · Chainmail',
      idWeights: buildIdentity(ax, 'male', 1.42, { jaw_width: 0.86, brow_depth: 0.85, nose_proj: 0.58 }, 202),
      expWeights: {
        sculpt_warrior: 1.0,
        sculpt_brow_fierce: 1.05,
        sculpt_elder: 0.24,
        browDown_L: 0.88,
        browDown_R: 0.82,
        eyeSquint_L: 0.44,
        eyeSquint_R: 0.4,
        noseSneer_L: 0.15,
        noseSneer_R: 0.12,
        mouthPress_L: 0.34,
        mouthPress_R: 0.34,
        jawForward: 0.16,
        eyeBlink_L: 0.12,
        eyeBlink_R: 0.12,
      },
      yawDeg: -20,
      pitchDeg: 3.5,
      rollDeg: -2.0,
      shoulderTiltDeg: 2.6,
      gazeFollow: 0.9,
      backdropTheme: 'battlement_sky',
      look: {
        skinHex: '#cf926e',
        melanin: 0.22,
        ageFactor: 0.46,
        frown: 0.95,
        poreStrength: 1.38,
        stubble: 0.84,
        beardHex: '#342014',
        rosiness: 0.64,
        imperfection: 0.44,
        browOpacity: 0.4,
        irisOuterHex: '#3b2a19',
        irisInnerHex: '#9c7232',
        browHex: '#2b1b11',
        lashHex: '#120c08',
      },
      attachments: [
        {
          assetId: 'hair_ck3_warrior_swept',
          look: { baseHex: '#29150b', greyRatio: 0.0, templeSilver: 0.03, roughR: 0.152, sheen: 0.96 },
        },
        {
          assetId: 'beard_ck3_connected',
          look: { baseHex: '#25150c', greyRatio: 0.02, roughR: 0.3, sheen: 0.32 },
        },
        {
          assetId: 'brows_3d_warrior',
          look: { baseHex: '#28170e', greyRatio: 0.0, roughR: 0.32, sheen: 0.12 },
        },
      ],
      wardrobe: ['torso_male', 'garment_godfrey_armor'],
    },
    {
      id: 'v2_hugh',
      label: 'Chancellor Hugh (44)',
      subtitle: 'Short Court Cut · Goatee · Velvet Houppelande',
      idWeights: buildIdentity(ax, 'male', 1.15, { face_width: -0.62, nose_length: 0.72, face_length: 0.58 }, 303),
      expWeights: {
        sculpt_aristocrat: 0.95,
        sculpt_elder: 0.42,
        browOuterUp_L: 0.24,
        browDown_R: 0.28,
        eyeSquint_R: 0.4,
        eyeSquint_L: 0.14,
        mouthSmile_L: 0.42,
        mouthDimple_L: 0.48,
        noseSneer_R: 0.2,
        eyeBlink_L: 0.08,
        eyeBlink_R: 0.18,
      },
      yawDeg: 22,
      pitchDeg: -3.0,
      rollDeg: -2.5,
      shoulderTiltDeg: -2.8,
      gazeFollow: 0.88,
      backdropTheme: 'throne_crimson',
      look: {
        skinHex: '#cfa07e',
        melanin: 0.24,
        ageFactor: 0.66,
        frown: 0.58,
        poreStrength: 1.32,
        stubble: 0.64,
        beardHex: '#34261d',
        rosiness: 0.42,
        imperfection: 0.48,
        browOpacity: 0.39,
        irisOuterHex: '#4a341e',
        irisInnerHex: '#a87632',
        browHex: '#281d16',
        lashHex: '#100b08',
      },
      attachments: [
        {
          assetId: 'hair_ck3_noble_short',
          look: { baseHex: '#1f110a', greyRatio: 0.02, templeSilver: 0.04, roughR: 0.148, sheen: 0.98 },
        },
        {
          assetId: 'beard_ck3_chancellor',
          look: { baseHex: '#24160f', greyRatio: 0.05, templeSilver: 0.12, roughR: 0.3, sheen: 0.3 },
        },
        {
          assetId: 'brows_3d_male',
          look: { baseHex: '#261a12', greyRatio: 0.04, roughR: 0.32, sheen: 0.12 },
        },
      ],
      wardrobe: ['torso_male', 'garment_hugh_chancellor'],
    },
    {
      id: 'v2_matilda',
      label: 'Dowager Matilda (60)',
      subtitle: 'Silver Waves · Jeweled Gold Crown & Ermine Mantle',
      idWeights: buildIdentity(
        ax,
        'female',
        1.24,
        { face_length: 0.22, lip_fullness: -0.1, nose_width: -0.28, jaw_width: -0.46 },
        404,
      ),
      expWeights: {
        sculpt_feminine: 1.0,
        sculpt_elder: 1.18,
        sculpt_brow_slim: 0.88,
        browInnerUp_L: 0.18,
        browInnerUp_R: 0.18,
        mouthSmile_L: 0.16,
        mouthSmile_R: 0.14,
        cheekRaiser_L: 0.18,
        cheekRaiser_R: 0.18,
        eyeSquint_L: 0.2,
        eyeSquint_R: 0.2,
        eyeBlink_L: 0.14,
        eyeBlink_R: 0.14,
      },
      yawDeg: -20,
      pitchDeg: 1.0,
      rollDeg: 1.8,
      shoulderTiltDeg: 2.4,
      gazeFollow: 0.88,
      backdropTheme: 'royal_stained',
      look: {
        skinHex: '#dfae90',
        melanin: 0.13,
        ageFactor: 1.0,
        poreStrength: 1.24,
        stubble: 0.0,
        rosiness: 0.64,
        imperfection: 0.46,
        browOpacity: 0.4,
        irisOuterHex: '#2c4454',
        irisInnerHex: '#8fa09a',
        browHex: '#595048',
        lashHex: '#221c18',
      },
      attachments: [
        {
          assetId: 'hair_ck3_queen_waves',
          look: { baseHex: '#947852', greyRatio: 0.38, templeSilver: 0.28, roughR: 0.155, sheen: 0.94 },
        },
        {
          assetId: 'brows_3d_female',
          look: { baseHex: '#3b332d', greyRatio: 0.38, roughR: 0.32, sheen: 0.12 },
        },
      ],
      wardrobe: ['torso_female', 'garment_matilda_royal', 'headwear_matilda_crown'],
    },
    {
      id: 'v2_sovereign',
      label: 'Sovereign Musa (34)',
      subtitle: 'Folded Linen Turban · Connected Beard · Silk Robe',
      idWeights: buildIdentity(ax, 'male', 1.25, { nose_width: 0.72, lip_fullness: 0.62, jaw_width: 0.48 }, 505),
      expWeights: {
        sculpt_emir: 0.95,
        browInnerUp_L: 0.48,
        browInnerUp_R: 0.48,
        browDown_L: 0.18,
        browDown_R: 0.18,
        eyeWide_L: 0.2,
        eyeWide_R: 0.2,
        cheekRaiser_L: 0.18,
        cheekRaiser_R: 0.18,
        jawOpen: 0.06,
      },
      yawDeg: -18,
      pitchDeg: -3.5,
      rollDeg: 1.0,
      shoulderTiltDeg: 3.0,
      gazeFollow: 0.9,
      backdropTheme: 'sandstone_alcove',
      look: {
        skinHex: '#7a4c34',
        melanin: 0.84,
        ageFactor: 0.36,
        frown: 0.52,
        poreStrength: 1.24,
        stubble: 0.82,
        beardHex: '#221a15',
        rosiness: 0.24,
        imperfection: 0.24,
        browOpacity: 0.42,
        irisOuterHex: '#24150c',
        irisInnerHex: '#633c20',
        browHex: '#14100d',
        lashHex: '#0a0806',
      },
      attachments: [
        {
          assetId: 'beard_ck3_emir',
          look: { baseHex: '#18110d', greyRatio: 0.0, roughR: 0.28, sheen: 0.35 },
        },
        {
          assetId: 'brows_3d_warrior',
          look: { baseHex: '#16110e', greyRatio: 0.0, roughR: 0.32, sheen: 0.14 },
        },
      ],
      wardrobe: ['torso_male', 'garment_musa_emir', 'headwear_musa_turban'],
    },
    {
      id: 'v2_henry',
      label: 'Young Lord Henry (19)',
      subtitle: 'Medieval Prince Waves · Royal Navy Brocade Doublet',
      idWeights: buildIdentity(ax, 'male', 0.58, { jaw_width: -0.32, face_width: -0.26, lip_fullness: 0.3 }, 606),
      expWeights: {
        browOuterUp_L: 0.22,
        browOuterUp_R: 0.14,
        mouthSmile_L: 0.24,
        mouthSmile_R: 0.16,
        cheekRaiser_L: 0.16,
        cheekRaiser_R: 0.12,
        eyeBlink_L: 0.07,
        eyeBlink_R: 0.09,
      },
      yawDeg: 18,
      pitchDeg: 1.5,
      rollDeg: -2.0,
      shoulderTiltDeg: -2.5,
      gazeFollow: 0.85,
      backdropTheme: 'illuminated_hall',
      look: {
        skinHex: '#e0ae8e',
        melanin: 0.11,
        ageFactor: 0.05,
        poreStrength: 1.22,
        stubble: 0.0,
        rosiness: 0.62,
        imperfection: 0.36,
        browOpacity: 0.38,
        irisOuterHex: '#34583e',
        irisInnerHex: '#9d7e38',
        browHex: '#5a3d20',
        lashHex: '#20150d',
      },
      attachments: [
        {
          assetId: 'hair_ck3_prince_waves',
          look: { baseHex: '#6e4618', greyRatio: 0.0, roughR: 0.146, sheen: 1.0 },
        },
        {
          assetId: 'brows_3d_male',
          look: { baseHex: '#442c16', greyRatio: 0.0, roughR: 0.32, sheen: 0.12 },
        },
      ],
      wardrobe: ['torso_male', 'garment_henry_doublet'],
    },
  ];

  const stats: { id: string; evalMs: number; drawMs: number; hairTris: number }[] = [];
  for (const spec of cast) {
    const { canvas, evalMs, drawMs, hairTris } = await stage.renderPortrait(spec, backdrop);
    stats.push({
      id: spec.id,
      evalMs: Math.round(evalMs * 10) / 10,
      drawMs: Math.round(drawMs * 10) / 10,
      hairTris,
    });

    const card = document.createElement('figure');
    card.className = 'card';
    card.append(canvas);
    const cap = document.createElement('figcaption');
    cap.innerHTML = `<strong>${spec.label}</strong><span>${spec.subtitle}</span>`;
    card.append(cap);
    wall.append(card);
  }

  const avgDraw = stats.reduce((a, b) => a + b.drawMs, 0) / stats.length;
  const avgEval = stats.reduce((a, b) => a + b.evalMs, 0) / stats.length;
  const maxHairTris = Math.max(...stats.map((s) => s.hairTris));
  meta.textContent =
    `Portrait V2 CK3 · ${stage.backendName} (AgX + 3D Strand Groom Marschner + PBR Wardrobe) · Head ${stage.totalTris.toLocaleString()} + up to ${maxHairTris.toLocaleString()} strand/wardrobe tris · ` +
    `${((bytesGz + hairPack.bytesGz + wardrobePack.bytesGz) / 1048576).toFixed(2)} MB gz (${loadMs.toFixed(0)} ms) · Eval ${avgEval.toFixed(1)} ms · Draw ${avgDraw.toFixed(1)} ms`;

  window.portraitsV2Stats = {
    backend: stage.backendName,
    loadMs: Math.round(loadMs),
    bytesGz,
    hairGz: hairPack.bytesGz,
    totalTris: stage.totalTris,
    portraits: stats,
  };
  window.portraitsV2Done = true;
}

main().catch((err) => {
  window.portraitsV2Error = String(err?.stack ?? err);
  const meta = document.getElementById('meta');
  if (meta) meta.textContent = `ERROR: ${window.portraitsV2Error}`;
  console.error(err);
});
