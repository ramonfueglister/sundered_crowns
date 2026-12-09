// Deterministic bridge from game `PortraitPerson` (100-byte DNA, age, stand 0..4, origin/culture, health, fed)
// to calibrated Portrait V2 `V2PortraitSpec` with safe crown/turban/groom compatibility and zero ear/brow clipping.
import type { PortraitPerson } from '../portrait/wire';
import type { V2BackdropTheme } from './backdrops_v2';
import type { V2HairCardSpec } from './hair_strands_tsl';
import type { SemanticAxes } from './loader';
import type { V2PortraitSpec } from './stage_v2';

const MENA_ORIGIN_RE =
  /Arabia|Syria|Aegyptus|Maghreb|Africa|Horn|Guinea|Iran|arab|maghrebi|egyptian|levantine|andalusi|berber|turk|persian|somali|nubian|fulani|mali|swahili/i;

const SKIN_STOPS = ['#ecc7b0', '#dfa883', '#c78a62', '#8b5638', '#5e3620'] as const;
const HAIR_STOPS = ['#1c110b', '#331c0f', '#5e351a', '#8c5a27', '#b58742'] as const;
const EYE_OUTER = ['#402514', '#4d5d2b', '#4d7288', '#526e8e', '#5a6d7b'] as const;
const EYE_INNER = ['#8f5a2c', '#987c32', '#a88848', '#8a9560', '#8fa2aa'] as const;

function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function mixHex(aHex: string, bHex: string, t: number): string {
  const k = clamp01(t);
  const a = Number.parseInt(aHex.slice(1), 16);
  const b = Number.parseInt(bHex.slice(1), 16);
  const r = Math.round(((a >> 16) & 255) * (1 - k) + ((b >> 16) & 255) * k);
  const g = Math.round(((a >> 8) & 255) * (1 - k) + ((b >> 8) & 255) * k);
  const bl = Math.round((a & 255) * (1 - k) + (b & 255) * k);
  return `#${((1 << 24) | (r << 16) | (g << 8) | bl).toString(16).slice(1)}`;
}

function sampleRamp(stops: readonly string[], t: number): string {
  const scaled = clamp01(t) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(scaled));
  return mixHex(stops[i]!, stops[i + 1]!, scaled - i);
}

function hash01(pid: number, salt: number): number {
  let x = ((pid | 0) ^ Math.imul(salt | 0, 0x9e3779b1)) >>> 0;
  x = Math.imul(x ^ (x >>> 16), 0x85ebca6b) >>> 0;
  x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35) >>> 0;
  return ((x ^ (x >>> 16)) >>> 0) / 4294967296;
}

function addVec(dst: number[], src: readonly number[] | undefined, scale: number): void {
  if (!src) return;
  for (let i = 0; i < Math.min(dst.length, src.length); i++) {
    dst[i] = dst[i]! + src[i]! * scale;
  }
}

function chooseBackdrop(p: PortraitPerson, isMena: boolean): V2BackdropTheme {
  if (p.stand >= 4) return isMena ? 'sandstone_alcove' : hash01(p.pid, 41) > 0.5 ? 'throne_crimson' : 'royal_stained';
  if (p.stand === 3) return isMena ? 'sandstone_alcove' : 'illuminated_hall';
  if (p.stand === 2) return isMena ? 'sandstone_alcove' : p.female ? 'palace_lattice' : 'battlement_sky';
  return isMena ? 'sandstone_alcove' : hash01(p.pid, 43) > 0.5 ? 'battlement_sky' : 'palace_lattice';
}

/** Converts an in-game `PortraitPerson` into a calibrated Portrait V2 render spec with matching strand IDs. */
export function personToV2Spec(p: PortraitPerson, axes: SemanticAxes, culture?: string): V2PortraitSpec {
  const g01 = (g: number): number => {
    if (p.dna.length >= 100) return ((p.dna[g] ?? 128) + (p.dna[50 + g] ?? 128)) / 510;
    if (p.dna.length >= 68 && g < 34) return ((p.dna[g] ?? 128) + (p.dna[34 + g] ?? 128)) / 510;
    return 0.5;
  };
  const gSgn = (g: number): number => (g01(g) - 0.5) * 2;
  const age = Math.max(4, p.age);
  const isMena = MENA_ORIGIN_RE.test(culture ? `${p.origin} ${culture}` : p.origin);
  const illBias = (p.health ?? 1000) < 935 ? 0.14 : 0;
  const hungryBias = (p.fed ?? 1000) < 900 ? 0.16 : 0;
  const griefBias = (p.loss_days ?? 999) < 180 ? 0.18 : 0;
  const ageFactor = clamp01((age - 20) / 50 + illBias);

  // 1) Calibrated ICT-FaceKit PCA identity + anthropometric gene sliders + deterministic pid micro-seed
  const idWeights = new Array<number>(axes.n_modes).fill(0);
  const sexScale = age < 14 ? 0.52 + 0.03 * age : 0.94 + Math.min(0.16, (age - 14) * 0.004);
  addVec(idWeights, p.female ? axes.female_pca : axes.male_pca, sexScale);
  addVec(idWeights, axes.sex_axis, (p.female ? -0.45 : 0.45) * sexScale);
  const traitMap: [string, number][] = [
    ['jaw_width', gSgn(4) * 0.72 + gSgn(35) * 0.25],
    ['face_width', gSgn(0) * 0.68 + gSgn(21) * 0.32],
    ['nose_length', gSgn(8) * 0.78],
    ['nose_proj', gSgn(10) * 0.45 + gSgn(11) * 0.45],
    ['nose_width', gSgn(9) * 0.72 + gSgn(23) * 0.25],
    ['lip_fullness', gSgn(19) * 0.65 + gSgn(42) * 0.35],
    ['mouth_width', gSgn(18) * 0.75],
    ['face_length', gSgn(1) * 0.58 + gSgn(6) * 0.40],
    ['brow_depth', gSgn(14) * 0.65 + gSgn(22) * 0.28],
  ];
  for (const [key, scale] of traitMap) addVec(idWeights, axes.traits[key], scale);
  for (let k = 4; k < Math.min(24, axes.n_modes); k++) {
    const u1 = Math.max(1e-6, hash01(p.pid, k * 2 + 11));
    const u2 = hash01(p.pid, k * 2 + 12);
    const z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
    idWeights[k] = idWeights[k]! + z * 0.16;
  }
  for (let k = 0; k < idWeights.length; k++) idWeights[k] = clamp(idWeights[k]!, -2.6, 2.6);

  // 2) Anatomical character sculpts & restrained CK3 expression
  const happy = clamp01(0.18 + gSgn(41) * 0.12 - hungryBias - griefBias);
  const frown = clamp01(0.14 + (p.female ? 0 : 0.22 * g01(22)) + hungryBias * 0.6 + griefBias * 0.6);
  const expWeights: Record<string, number> = {
    sculpt_feminine: p.female ? clamp01(0.55 + age * 0.014) : 0,
    sculpt_elder: clamp01((age - 38) / 34 + illBias),
    sculpt_emir: clamp01(0.45 * g01(23) + (isMena ? 0.55 : 0)),
    sculpt_warrior: !p.female && !isMena ? clamp01(0.28 + g01(22) * 0.56 + (p.stand === 2 ? 0.14 : 0)) : 0,
    sculpt_aristocrat: p.stand >= 3 ? 0.52 : p.stand === 2 ? 0.30 : 0.12,
    sculpt_brow_slim: p.female ? clamp01(0.42 + 0.30 * (1 - g01(48))) : 0,
    sculpt_brow_fierce: !p.female ? clamp01(0.18 + g01(48) * 0.45 + (p.stand === 2 ? 0.12 : 0)) : 0,
    mouthSmile_L: happy * 0.14,
    mouthSmile_R: happy * 0.11,
    mouthFrown_L: (hungryBias + griefBias) * 0.22,
    mouthFrown_R: (hungryBias + griefBias) * 0.22,
    browDown_L: frown * 0.24,
    browDown_R: frown * 0.20,
    browInnerUp_L: griefBias * 0.28,
    browInnerUp_R: griefBias * 0.28,
    eyeSquint_L: ageFactor * 0.08 + frown * 0.10,
    eyeSquint_R: ageFactor * 0.08 + frown * 0.10,
  };

  // 3) Melanin, age & hair/eye pigments
  const skinT = clamp01(g01(26) * 0.90 + g01(23) * 0.12);
  const skinHex = sampleRamp(SKIN_STOPS, skinT);
  const hairBase = sampleRamp(HAIR_STOPS, g01(27));
  const hairHex = g01(28) > 0.54 && g01(27) > 0.22 ? mixHex(hairBase, '#7e3616', (g01(28) - 0.54) * 1.4) : hairBase;
  const greyRatio = age >= 35 ? clamp01(((age - 35) / 36) * (0.45 + 0.55 * g01(32))) : 0;
  const templeSilver = clamp01(greyRatio * 0.85);
  const eyeIdx = Math.min(EYE_OUTER.length - 1, Math.floor(g01(29) * EYE_OUTER.length));

  // 4) Strand hair, beard, brows & wardrobe with strict crown/turban compatibility (zero clipping!)
  const attachments: V2HairCardSpec[] = [];
  const wearsTurban = !p.female && age >= 15 && isMena && (p.stand >= 2 || hash01(p.pid, 3) > 0.35);
  const wearsQueenCrown = p.female && p.stand >= 4;

  if (p.female) {
    const femaleHair =
      wearsQueenCrown || age >= 40 || hash01(p.pid, 17) > 0.52 ? 'hair_ck3_queen_waves' : 'hair_ck3_braid_crown';
    attachments.push({
      assetId: femaleHair,
      look: { baseHex: hairHex, greyRatio, templeSilver, roughR: 0.148, sheen: 0.96 },
    });
    attachments.push({
      assetId: 'brows_3d_female',
      look: { baseHex: mixHex(hairHex, '#2a1a12', 0.45), greyRatio: greyRatio * 0.35, roughR: 0.22, sheen: 0.08 },
    });
  } else {
    if (!wearsTurban) {
      const curl = g01(30);
      const maleHair =
        age < 24 || hash01(p.pid, 5) > 0.68
          ? 'hair_ck3_prince_waves'
          : curl > 0.52 || p.stand >= 3
            ? 'hair_ck3_noble_short'
            : 'hair_ck3_warrior_swept';
      attachments.push({
        assetId: maleHair,
        look: { baseHex: hairHex, greyRatio, templeSilver, roughR: 0.148, sheen: 0.98 },
      });
    }
    const browAsset = !wearsTurban && p.stand <= 2 && g01(22) > 0.48 ? 'brows_3d_warrior' : 'brows_3d_male';
    attachments.push({
      assetId: browAsset,
      look: { baseHex: mixHex(hairHex, '#18100c', 0.55), greyRatio: greyRatio * 0.25, roughR: 0.22, sheen: 0.08 },
    });
  }

  let stubble = 0;
  if (!p.female && age >= 17) {
    const beardG = g01(33);
    const rB = hash01(p.pid, 9);
    if (!isMena && beardG < 0.24 && age < 28) {
      stubble = 0.18 + beardG;
    } else {
      const beardId =
        isMena || beardG > 0.68
          ? rB > 0.5
            ? 'beard_ck3_emir'
            : 'beard_ck3_connected'
          : beardG > 0.38 && p.stand >= 3
            ? 'beard_ck3_chancellor'
            : 'beard_ck3_connected';
      stubble = 0.28 + 0.24 * beardG;
      attachments.push({
        assetId: beardId,
        look: {
          baseHex: mixHex(hairHex, '#1b110b', 0.42),
          greyRatio: greyRatio * 0.55,
          templeSilver: 0,
          roughR: 0.21,
          sheen: 0.26,
        },
      });
    }
  }

  const wardrobe: string[] = [p.female ? 'torso_female' : 'torso_male'];
  if (p.female) {
    wardrobe.push(p.stand >= 3 ? 'garment_matilda_royal' : 'garment_eleanor_gown');
    if (wearsQueenCrown) wardrobe.push('headwear_matilda_crown');
  } else {
    if (isMena && (p.stand >= 2 || wearsTurban)) {
      wardrobe.push('garment_musa_emir');
    } else if (p.stand >= 4 || (p.stand === 3 && hash01(p.pid, 11) > 0.42)) {
      wardrobe.push('garment_hugh_chancellor');
    } else if (p.stand >= 2) {
      wardrobe.push('garment_henry_doublet');
    } else {
      wardrobe.push('garment_godfrey_armor');
    }
    if (wearsTurban) wardrobe.push('headwear_musa_turban');
  }

  const yawSign = hash01(p.pid, 21) > 0.5 ? 1 : -1;
  return {
    id: `p_${p.pid}`,
    label: p.job || (p.female ? 'Frau' : 'Mann'),
    subtitle: `${Math.floor(age)} Jahre · ${p.origin}`,
    idWeights,
    expWeights,
    yawDeg: yawSign * (7 + hash01(p.pid, 22) * 9),
    pitchDeg: (hash01(p.pid, 23) - 0.5) * 6,
    rollDeg: -yawSign * (0.6 + hash01(p.pid, 24) * 1.4),
    shoulderTiltDeg: yawSign * (0.8 + hash01(p.pid, 25) * 1.8),
    gazeFollow: 0.72,
    backdropTheme: chooseBackdrop(p, isMena),
    look: {
      skinHex,
      melanin: skinT,
      ageFactor,
      stubble,
      beardHex: mixHex(hairHex, '#18100c', 0.5),
      rosiness: clamp01((0.30 + g01(49) * 0.40) * (1 - skinT * 0.52)),
      imperfection: clamp01(0.14 + ageFactor * 0.42 + hash01(p.pid, 27) * 0.18),
      browOpacity: p.female ? 0.88 : 0.98,
      frown,
      poreStrength: clamp01(0.85 + ageFactor * 0.45),
      irisOuterHex: EYE_OUTER[eyeIdx]!,
      irisInnerHex: EYE_INNER[eyeIdx]!,
      browHex: mixHex(hairHex, '#18100c', 0.5),
      lashHex: '#15100d',
    },
    attachments,
    wardrobe,
  };
}
