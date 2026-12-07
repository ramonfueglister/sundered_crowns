// (V2 Gate 1) Isolated showcase rendering 6 semantically calibrated ICT-FaceKit (MIT) characters with
// 4K photogrammetry skin, 2-layer physical eyes, 3D eyelashes & skin-bound eyebrows, and FACS expressions.
import { loadIctHeadPack, type SemanticAxes } from './loader';
import { loadV2Textures } from './materials_tsl';
import { PortraitStageV2, type V2PortraitSpec } from './stage_v2';

declare global {
  interface Window {
    portraitsV2Done?: boolean;
    portraitsV2Error?: string;
    portraitsV2Stats?: {
      backend: string;
      loadMs: number;
      bytesGz: number;
      totalTris: number;
      portraits: { id: string; evalMs: number; drawMs: number }[];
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
  return new Promise(resolve => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

async function main(): Promise<void> {
  const wall = document.getElementById('wall')!;
  const meta = document.getElementById('meta')!;

  const [{ pack, loadMs, bytesGz, bytesRaw }, tex, backdrop] = await Promise.all([
    loadIctHeadPack('/portrait_v2/ict_head_v2.bin.gz'),
    loadV2Textures('/portrait_v2/tex'),
    loadBackdrop('/portrait/real/backdrop_court.webp'),
  ]);

  const stage = await PortraitStageV2.create(pack, tex, 360, 450);
  const ax = pack.semanticAxes;

  const cast: V2PortraitSpec[] = [
    {
      id: 'v2_eleanor',
      label: 'Lady Eleanor (24)',
      subtitle: 'Female Sculpt · Poised Warm Smile',
      idWeights: buildIdentity(ax, 'female', 1.25, { jaw_width: -0.45, lip_fullness: 0.45, nose_width: -0.35 }, 101),
      expWeights: {
        sculpt_feminine: 0.95,
        sculpt_brow_slim: 0.80,
        mouthSmile_L: 0.26,
        mouthSmile_R: 0.22,
        cheekRaiser_L: 0.16,
        cheekRaiser_R: 0.14,
        browOuterUp_L: 0.14,
        browOuterUp_R: 0.12,
        eyeBlink_L: 0.08,
        eyeBlink_R: 0.08,
      },
      yawDeg: 15,
      pitchDeg: -2,
      rollDeg: 2.5,
      look: {
        skinHex: '#d7a285',
        melanin: 0.11,
        ageFactor: 0.05,
        stubble: 0.0,
        rosiness: 0.62,
        imperfection: 0.28,
        browOpacity: 0.90,
        irisOuterHex: '#476956',
        irisInnerHex: '#b38b46',
        browHex: '#462e20',
        lashHex: '#19110c',
      },
    },
    {
      id: 'v2_godfrey',
      label: 'Duke Godfrey (38)',
      subtitle: 'Male PCA · Stern Warrior + Stubble',
      idWeights: buildIdentity(ax, 'male', 1.25, { jaw_width: 0.65, brow_depth: 0.55, nose_proj: 0.40 }, 202),
      expWeights: {
        sculpt_elder: 0.16,
        browDown_L: 0.36,
        browDown_R: 0.30,
        eyeSquint_L: 0.22,
        eyeSquint_R: 0.22,
        mouthPress_L: 0.20,
        mouthPress_R: 0.20,
        jawForward: 0.08,
        eyeBlink_L: 0.14,
        eyeBlink_R: 0.14,
      },
      yawDeg: -17,
      pitchDeg: 2.5,
      rollDeg: -1.5,
      look: {
        skinHex: '#c99072',
        melanin: 0.20,
        ageFactor: 0.45,
        stubble: 0.56,
        rosiness: 0.44,
        imperfection: 0.38,
        browOpacity: 1.0,
        irisOuterHex: '#426685',
        irisInnerHex: '#899ca8',
        browHex: '#35251a',
        lashHex: '#16100c',
      },
    },
    {
      id: 'v2_hugh',
      label: 'Chancellor Hugh (44)',
      subtitle: 'Male PCA · Skeptical Schemer',
      idWeights: buildIdentity(ax, 'male', 1.05, { face_width: -0.45, nose_length: 0.55, face_length: 0.45 }, 303),
      expWeights: {
        sculpt_elder: 0.32,
        browOuterUp_L: 0.44,
        browDown_R: 0.36,
        eyeSquint_R: 0.28,
        eyeSquint_L: 0.12,
        mouthSmile_L: 0.24,
        mouthDimple_L: 0.28,
        noseSneer_R: 0.14,
        eyeBlink_L: 0.10,
        eyeBlink_R: 0.16,
      },
      yawDeg: 18,
      pitchDeg: -3,
      rollDeg: -2.0,
      look: {
        skinHex: '#c29375',
        melanin: 0.26,
        ageFactor: 0.64,
        stubble: 0.38,
        rosiness: 0.30,
        imperfection: 0.44,
        browOpacity: 0.96,
        irisOuterHex: '#5a4126',
        irisInnerHex: '#b8843c',
        browHex: '#281e18',
        lashHex: '#120e0b',
      },
    },
    {
      id: 'v2_matilda',
      label: 'Dowager Matilda (60)',
      subtitle: 'Elder Sculpt · Wrinkles & Soft Jowls',
      idWeights: buildIdentity(ax, 'female', 1.05, { face_length: 0.30, lip_fullness: -0.35, nose_length: 0.25 }, 404),
      expWeights: {
        sculpt_feminine: 0.72,
        sculpt_elder: 0.98,
        sculpt_brow_slim: 0.65,
        browInnerUp_L: 0.24,
        browInnerUp_R: 0.22,
        mouthSmile_L: 0.12,
        mouthSmile_R: 0.12,
        eyeSquint_L: 0.16,
        eyeSquint_R: 0.16,
        eyeBlink_L: 0.18,
        eyeBlink_R: 0.18,
      },
      yawDeg: -14,
      pitchDeg: 1.5,
      rollDeg: 1.5,
      look: {
        skinHex: '#cca28c',
        melanin: 0.15,
        ageFactor: 1.0,
        stubble: 0.0,
        rosiness: 0.34,
        imperfection: 0.44,
        browOpacity: 0.86,
        irisOuterHex: '#566f80',
        irisInnerHex: '#9aa49e',
        browHex: '#736b63',
        lashHex: '#352f2a',
      },
    },
    {
      id: 'v2_sovereign',
      label: 'Sovereign Musa (34)',
      subtitle: 'Deep Melanin · Regal Composure',
      idWeights: buildIdentity(ax, 'male', 1.15, { nose_width: 0.60, lip_fullness: 0.55, jaw_width: 0.35 }, 505),
      expWeights: {
        browDown_L: 0.18,
        browDown_R: 0.18,
        cheekRaiser_L: 0.12,
        cheekRaiser_R: 0.12,
        mouthSmile_L: 0.10,
        mouthSmile_R: 0.10,
        eyeBlink_L: 0.14,
        eyeBlink_R: 0.14,
      },
      yawDeg: -16,
      pitchDeg: -1.5,
      rollDeg: 0.5,
      look: {
        skinHex: '#633e2b',
        melanin: 0.86,
        ageFactor: 0.32,
        stubble: 0.46,
        rosiness: 0.24,
        imperfection: 0.26,
        browOpacity: 0.98,
        irisOuterHex: '#2c1b11',
        irisInnerHex: '#593720',
        browHex: '#120e0c',
        lashHex: '#0b0908',
      },
    },
    {
      id: 'v2_henry',
      label: 'Young Lord Henry (19)',
      subtitle: 'Youthful Male · Natural Freckles',
      idWeights: buildIdentity(ax, 'male', 0.55, { jaw_width: -0.25, face_width: -0.20, lip_fullness: 0.25 }, 606),
      expWeights: {
        browOuterUp_L: 0.14,
        browOuterUp_R: 0.14,
        mouthSmile_L: 0.18,
        mouthSmile_R: 0.16,
        cheekRaiser_L: 0.12,
        cheekRaiser_R: 0.12,
        eyeBlink_L: 0.08,
        eyeBlink_R: 0.08,
      },
      yawDeg: 14,
      pitchDeg: 1.0,
      rollDeg: -1.5,
      look: {
        skinHex: '#d5a184',
        melanin: 0.12,
        ageFactor: 0.04,
        stubble: 0.04,
        rosiness: 0.56,
        imperfection: 0.44,
        browOpacity: 0.92,
        irisOuterHex: '#466c50',
        irisInnerHex: '#ad8d45',
        browHex: '#553a24',
        lashHex: '#20150e',
      },
    },
  ];

  const stats: { id: string; evalMs: number; drawMs: number }[] = [];
  for (const spec of cast) {
    const { canvas, evalMs, drawMs } = await stage.renderPortrait(spec, backdrop);
    stats.push({ id: spec.id, evalMs: Math.round(evalMs * 10) / 10, drawMs: Math.round(drawMs * 10) / 10 });

    const card = document.createElement('figure');
    card.className = 'card';
    card.append(canvas);
    const cap = document.createElement('figcaption');
    cap.innerHTML = `<strong>${spec.label}</strong><span>${spec.subtitle}</span>`;
    card.append(cap);
    wall.append(card);
  }

  const avgDraw = stats.reduce((a, b) => a + b.drawMs, 0) / stats.length;
  meta.textContent =
    `Portrait V2 Gate 1 · Backend: ${stage.backendName} (AgX + TSL) · Mesh: ICT-FaceKit (MIT, ${stage.totalTris.toLocaleString()} tris) · ` +
    `Load+Unpack: ${loadMs.toFixed(0)} ms (${(bytesGz / 1048576).toFixed(2)} MB gz / ${(bytesRaw / 1048576).toFixed(1)} MB raw) · Avg Draw: ${avgDraw.toFixed(1)} ms`;

  window.portraitsV2Stats = {
    backend: stage.backendName,
    loadMs: Math.round(loadMs),
    bytesGz,
    totalTris: stage.totalTris,
    portraits: stats,
  };
  window.portraitsV2Done = true;
}

main().catch(err => {
  window.portraitsV2Error = String(err?.stack ?? err);
  const meta = document.getElementById('meta');
  if (meta) meta.textContent = `ERROR: ${window.portraitsV2Error}`;
  console.error(err);
});
