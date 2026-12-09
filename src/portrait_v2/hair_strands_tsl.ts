// (V2 SOTA 2026) Chiang-2016 Physical Melanin BCSDF + Zinke Dual-Scattering + Two-Tier IGN / Wisp Renderer!
//  - True 1D cylindrical dielectric fiber optics (IOR 1.55, Bravais Fresnel, physical sigma_a = (ln(C)/(-4.55))^2, ZERO plastic ribbon normal!)
//  - Pass 1 (coreMaterial): depth-writing 4x MSAA alphaToCoverage jittered with Screen-Space Interleaved Gradient Noise
//  - Pass 2 (wispMaterial): depth-tested alpha-blended translucent vellus baby-hairs, cheek fades & halo wisps
import {
  abs,
  attribute,
  cameraPosition,
  clamp,
  cross,
  dot,
  exp,
  float,
  fract,
  interleavedGradientNoise,
  length,
  log,
  max,
  mix,
  modelWorldMatrix,
  normalize,
  positionLocal,
  positionWorld,
  pow,
  saturate,
  smoothstep,
  sqrt,
  uniform,
  varying,
  vec3,
  vec4,
  viewportCoordinate,
} from 'three/tsl';
import { Color, DoubleSide, MeshBasicNodeMaterial, type Node, Vector3 } from 'three/webgpu';
import type { DeepHairShadowRig } from './deep_hair_shadow';

export interface V2HairCardLook {
  baseHex: string;
  greyRatio: number;
  templeSilver?: number;
  roughR?: number;
  sheen?: number;
}

export interface V2HairCardSpec {
  assetId: string;
  look: V2HairCardLook;
  offsetM?: [number, number, number];
}

export {
  createHairStrandBank,
  loadHairStrandPack,
  type HairStrandBank,
  type HairStrandManifest,
  type HairStrandManifestEntry,
} from './hair_strand_bank';
export {
  applyHeadwearAoToStrands,
  buildMorphedStrandGeometry,
  decodeStrandPackBytes,
  type HairStrandAsset,
  type HairStrandPack,
  type MorphedStrandMeshData,
} from './hair_strands_data';

export interface HairStrandRig {
  material: MeshBasicNodeMaterial;
  coreMaterial: MeshBasicNodeMaterial;
  wispMaterial: MeshBasicNodeMaterial;
  applyLook: (look: V2HairCardLook, camLocalPos: Vector3) => void;
}

export function createHairStrandRig(
  keyDirWorld: Vector3,
  fillDirWorld: Vector3,
  rimDirWorld: Vector3,
  domRig?: DeepHairShadowRig,
): HairStrandRig {
  const uBaseCol = uniform(new Color('#5a301b'));
  const uGreyRatio = uniform(0.0);
  const uTempleSilver = uniform(0.0);
  const uRoughR = uniform(0.15);
  const uSheen = uniform(1.0);
  const uLockNrmMix = uniform(0.34);
  const uDomWeight = uniform(1.0);
  const uCamLocal = uniform(new Vector3(0, 0, 1.44));
  const uKeyDir = uniform(keyDirWorld.clone().normalize());
  const uFillDir = uniform(fillDirWorld.clone().normalize());
  const uRimDir = uniform(rimDirWorld.clone().normalize());
  const uKickerDir = uniform(new Vector3(-0.96, 0.64, -1.06).normalize());

  const coreMaterial = new MeshBasicNodeMaterial({
    side: DoubleSide,
    transparent: false,
    depthWrite: true,
    depthTest: true,
  });
  coreMaterial.alphaToCoverage = true;

  const wispMaterial = new MeshBasicNodeMaterial({
    side: DoubleSide,
    transparent: true,
    depthWrite: false,
    depthTest: true,
  });

  const aTan = attribute('aStrandTan', 'vec3');
  const aLockNrm = attribute('aLockNormal', 'vec3');
  const aSideUv = attribute('aStrandSideUv', 'vec3'); // (side, vFrac, physHalfWidthM)
  const aLight = attribute('aStrandLight', 'vec4'); // (tKey, tSky, strandId, silverZone)

  // --- VERTEX STAGE: Camera-Facing Fiber Billboard Expansion + Sub-Pixel Width Clamping ---
  const toCamLocal = uCamLocal.sub(positionLocal);
  const distM = max(length(toCamLocal), float(0.15));
  const vDirLocal = toCamLocal.div(distM);
  const rLocal = normalize(cross(aTan, vDirLocal).add(vec3(0.00001, 0.00002, 0.00001)));

  const pxSizeM = distM.mul(0.000402);
  const minHalfW = pxSizeM.mul(0.45);
  const physHalfW = aSideUv.z;
  const clampedHalfW = max(physHalfW, minHalfW);
  const subCov = clamp(physHalfW.div(clampedHalfW), float(0.0), float(1.0));
  const posNode = positionLocal.add(rLocal.mul(aSideUv.x.mul(clampedHalfW)));

  coreMaterial.positionNode = posNode;
  wispMaterial.positionNode = posNode;

  const vTanW = varying(normalize(modelWorldMatrix.mul(vec4(aTan, float(0.0))).xyz), 'vStrTanW');
  const vLockNrmW = varying(normalize(modelWorldMatrix.mul(vec4(aLockNrm, float(0.0))).xyz), 'vStrLockNW');
  const vRightW = varying(normalize(modelWorldMatrix.mul(vec4(rLocal, float(0.0))).xyz), 'vStrRightW');
  const vSide = varying(aSideUv.x, 'vStrSide');
  const vSubCov = varying(subCov, 'vStrCov');
  const vLight = varying(aLight, 'vStrLight');

  // --- FRAGMENT STAGE: 1D Cylindrical Dielectric Fiber + Chiang-2016 Physical Absorption ---
  const s = clamp(vSide, float(-1.0), float(1.0));
  const zCyl = sqrt(max(float(0.05), float(1.0).sub(s.mul(s))));
  const V = normalize(cameraPosition.sub(positionWorld));
  const T_base = normalize(vTanW);
  const R_base = normalize(vRightW);
  const nFrontRaw = normalize(cross(R_base, T_base).add(vec3(0.00001, 0.00001, 0.00002)));
  const nFront = mix(nFrontRaw.negate(), nFrontRaw, smoothstep(float(-0.02), float(0.02), dot(nFrontRaw, V)));
  const nCyl = normalize(nFront.mul(zCyl).add(R_base.mul(s)));

  // Sculptural 34% plump sub-clump cross-section normal (deep lock ridges/valleys, zero flat plastic straps!)
  const nLockW = normalize(vLockNrmW);
  const N = normalize(mix(nCyl, nLockW, uLockNrmMix));

  const domShadow = domRig ? domRig.sampleShadow(2.2, 1.15, 0.06) : float(1.0);
  const tKey = max(float(0.025), vLight.x.mul(mix(float(1.0), domShadow, uDomWeight)));
  const tSky = max(float(0.04), vLight.y);
  const strandId = vLight.z;
  const rootSilverZone = vLight.w;

  const T = normalize(T_base.add(nLockW.mul(strandId.sub(0.5).mul(0.068))));
  const fiberLum = float(0.68).add(strandId.mul(0.54));
  const warmShift = vec3(
    float(1.0).add(strandId.sub(0.5).mul(0.1)),
    float(1.0).add(strandId.sub(0.5).mul(0.04)),
    float(1.0).sub(strandId.sub(0.5).mul(0.09)),
  );
  const pigCol = uBaseCol.mul(fiberLum).mul(warmShift);

  const effGrey = clamp(uGreyRatio.add(uTempleSilver.mul(rootSilverZone)), float(0.0), float(0.95));
  const greyThresh = float(1.0).sub(effGrey);
  const isSilver = smoothstep(greyThresh.sub(0.1), greyThresh.add(0.1), strandId).mul(
    smoothstep(float(0.0), float(0.025), effGrey),
  );
  const silverCol = vec3(0.41, 0.365, 0.295).mul(float(0.62).add(strandId.mul(0.48)));
  const hairCol = mix(pigCol, silverCol, isSilver);

  // Chiang-2016 "Direct Coloring" physical melanin absorption sigma_a = (ln(C) / -4.55)^2
  const logC = log(clamp(hairCol, vec3(0.008), vec3(0.95)));
  const sigmaA = pow(logC.div(float(-4.55)), vec3(2.0));
  const transTT = exp(sigmaA.mul(float(-1.55)));
  const transTRT = exp(sigmaA.mul(float(-2.65)));

  const creviceAO = pow(smoothstep(float(0.06), float(0.78), tSky), float(1.65));
  const lumPig = dot(hairCol, vec3(0.299, 0.587, 0.114));
  const lightHair = smoothstep(float(0.05), float(0.3), lumPig);
  const multiTint = pow(max(hairCol, vec3(0.004)), vec3(1.16)).mul(float(0.52).add(lightHair.mul(0.36)));
  const deepCrevice = hairCol.mul(mix(vec3(0.06, 0.045, 0.04), vec3(0.12, 0.105, 0.09), lightHair));
  const bodyScatterCol = mix(deepCrevice, hairCol, creviceAO);

  const evalChiang = (
    L: typeof uKeyDir,
    lRgb: [number, number, number],
    lInt: number,
    trans: Node<'float'>,
    ttBoost: number,
  ) => {
    const lCol = vec3(lRgb[0], lRgb[1], lRgb[2]);
    const lockForm = pow(saturate(dot(N, L).mul(0.54).add(0.46)), float(1.38));

    const tl = dot(T, L);
    const tv = dot(T, V);
    const cosThetaL = sqrt(max(float(1.0).sub(tl.mul(tl)), float(0.002)));
    const sinThetaH = tl.add(tv).mul(0.5);

    const lp = normalize(L.sub(T.mul(tl)).add(vec3(0.0001, 0.0002, 0.0001)));
    const vp = normalize(V.sub(T.mul(tv)).add(vec3(0.0001, -0.0001, 0.0002)));
    const cosPhi = dot(lp, vp);
    const azFront = saturate(cosPhi.mul(0.5).add(0.5));

    // Zinke Dual-Scattering diffuse direct + crevice-gated multi-scatter body
    const normTrans = smoothstep(float(0.04), float(0.8), trans);
    const singleVis = pow(normTrans, mix(float(1.12), float(0.72), lightHair));
    const multiBand = pow(normTrans, mix(float(0.6), float(0.44), lightHair))
      .mul(float(1.0).sub(normTrans.mul(0.45)))
      .mul(pow(creviceAO, float(1.45)));
    const diffDirect = bodyScatterCol.mul(mix(cosThetaL, lockForm, float(0.38))).mul(singleVis);
    const diffMulti = multiTint.mul(cosThetaL.mul(0.62).add(0.38)).mul(multiBand).mul(creviceAO).mul(0.58);

    // Dielectric Bravais Fresnel (IOR 1.55 -> f0 = 0.0465) on uncolored primary cuticle R lobe
    const roughR = clamp(uRoughR.mul(0.72), float(0.095), float(0.22));
    const dR = sinThetaH.add(0.04).div(roughR);
    const mR = exp(dR.mul(dR).negate());
    const cosHalf = sqrt(saturate(float(0.5).add(dot(L, V).mul(0.5))));
    const fresnelR = float(0.0465).add(
      pow(float(1.0).sub(cosHalf), float(5.0))
        .mul(0.9535)
        .mul(clamp(uSheen.mul(1.8), float(0.18), float(1.0))),
    );
    const specR = lCol
      .mul(mR)
      .mul(pow(azFront, float(1.45)))
      .mul(fresnelR)
      .mul(uSheen)
      .mul(1.05)
      .mul(float(0.66).add(strandId.mul(0.62)))
      .mul(pow(lockForm, float(1.15)))
      .mul(pow(trans, float(0.88)));

    // Chiang TRT internal cortical bounce with dual azimuthal caustic glint
    const dTRT = sinThetaH.sub(0.075).div(roughR.mul(1.9));
    const mTRT = exp(dTRT.mul(dTRT).negate());
    const glint = float(0.34).add(pow(azFront, float(2.2)).mul(0.66));
    const specTRT = transTRT
      .mul(lCol)
      .mul(mTRT)
      .mul(glint)
      .mul(uSheen)
      .mul(0.82)
      .mul(float(0.68).add(strandId.mul(0.58)))
      .mul(lockForm)
      .mul(pow(trans, float(0.92)));

    // Chiang TT physical Beer-Lambert forward transmission
    const dTT = sinThetaH.sub(0.02).div(roughR.mul(1.25));
    const mTT = exp(dTT.mul(dTT).negate());
    const azTT = pow(saturate(cosPhi.negate()), float(2.4));
    const specTT = transTT
      .mul(lCol)
      .mul(mTT)
      .mul(azTT)
      .mul(ttBoost)
      .mul(clamp(uSheen, float(0.0), float(1.15)))
      .mul(float(0.3).add(trans.mul(0.7)));

    return diffDirect.add(diffMulti).add(specR).add(specTRT).add(specTT).mul(lInt);
  };

  const rimCrevGate = pow(creviceAO, float(1.45));
  const rimGate = smoothstep(float(-0.12), float(0.45), dot(nLockW, uRimDir)).mul(rimCrevGate);
  const kickerGate = smoothstep(float(-0.12), float(0.45), dot(nLockW, uKickerDir)).mul(rimCrevGate);
  const litKey = evalChiang(uKeyDir, [1.0, 0.91, 0.8], 2.22, tKey, 0.14);
  const litFill = evalChiang(uFillDir, [0.66, 0.79, 0.96], 0.44, tSky, 0.04);
  const litRim = evalChiang(uRimDir, [1.0, 0.85, 0.66], 1.48, mix(tSky, float(1.0), float(0.06)), 0.65).mul(rimGate);
  const litKicker = evalChiang(uKickerDir, [0.74, 0.84, 0.96], 0.74, mix(tSky, float(1.0), float(0.05)), 0.42).mul(
    kickerGate,
  );
  const ambient = bodyScatterCol
    .mul(vec3(0.78, 0.82, 0.9))
    .mul(float(0.015).add(creviceAO.mul(mix(float(0.09), float(0.16), lightHair))));

  const colorOut = litKey.add(litFill).add(litRim).add(litKicker).add(ambient);
  coreMaterial.colorNode = colorOut;
  wispMaterial.colorNode = colorOut;

  // Pass 1 Core Opacity: Screen-Space Interleaved Gradient Noise breaks 4x MSAA quantization edges!
  const edgeAA = smoothstep(float(1.0), float(0.32), abs(s));
  const rawCov = clamp(vSubCov.mul(edgeAA).mul(1.42), float(0.0), float(1.0));
  const ign = fract(interleavedGradientNoise(viewportCoordinate.xy).add(strandId.mul(1.37)));
  const ignJitter = rawCov.mul(float(1.0).sub(rawCov)).mul(ign.sub(0.5)).mul(0.72);
  coreMaterial.opacityNode = clamp(rawCov.add(ignJitter), float(0.0), float(1.0));

  // Pass 2 Wisp Opacity: Depth-tested smooth Gaussian vellus/baby-hair/cheek-fade transparency
  wispMaterial.opacityNode = clamp(exp(s.mul(s).mul(-3.0)).mul(vSubCov).mul(0.36), float(0.0), float(0.58));

  const applyLook = (look: V2HairCardLook, camLocalPos: Vector3): void => {
    const sh = look.sheen ?? 1.0;
    uBaseCol.value.set(look.baseHex);
    uGreyRatio.value = look.greyRatio;
    uTempleSilver.value = look.templeSilver ?? 0.0;
    uRoughR.value = look.roughR ?? 0.15;
    uSheen.value = sh;
    uLockNrmMix.value = sh < 0.2 ? 0.1 : sh < 0.5 ? 0.28 : 0.34;
    uDomWeight.value = sh < 0.2 ? 0.35 : sh < 0.5 ? 0.95 : 1.0;
    uCamLocal.value.copy(camLocalPos);
  };

  return { material: coreMaterial, coreMaterial, wispMaterial, applyLook };
}
