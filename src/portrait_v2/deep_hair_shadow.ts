// (V2 SOTA 2026) Real-Time WebGPU 1024x1024 4-Slab Deep Opacity Hair Shadow Map (Yuksel & Keyser 2008 DOM).
// Captures sub-millimeter (~0.37 mm/texel) real-time hair-on-hair, crown-on-hair, mustache-on-beard & hair-on-skin shadows!
import {
  attribute,
  clamp,
  cross,
  dot,
  exp,
  float,
  max,
  mix,
  modelWorldMatrix,
  normalize,
  positionLocal,
  positionWorld,
  smoothstep,
  sqrt,
  texture,
  uniform,
  varying,
  vec2,
  vec3,
  vec4,
} from 'three/tsl';
import {
  AddEquation,
  type BufferGeometry,
  Color,
  CustomBlending,
  DoubleSide,
  Group,
  HalfFloatType,
  LinearFilter,
  Mesh,
  MeshBasicNodeMaterial,
  NoBlending,
  type Node,
  OneFactor,
  OrthographicCamera,
  type PerspectiveCamera,
  RenderTarget,
  RGBAFormat,
  Scene,
  Vector3,
  type WebGPURenderer,
} from 'three/webgpu';

const DOM_RES = 1024;
const HALF_W = 0.19;
const HALF_H = 0.23;
const NEAR = 0.05;
const FAR = 0.85;
const SPAN = FAR - NEAR;
const TARGET_CENTER = new Vector3(0, -0.035, 0.01);

export interface DeepHairShadowRig {
  rtFront: RenderTarget;
  rtTau: RenderTarget;
  sampleShadow: (
    sigma: number,
    softTexels: number,
    minTrans: number,
  ) => Node<'float'>;
  syncFrame: (
    headGroup: Group,
    headInner: Group,
    keyDirLocal: Vector3,
    headwearGeos: BufferGeometry[],
    strandCoreGeos: BufferGeometry[],
  ) => void;
  render: (renderer: WebGPURenderer, mainCamera: PerspectiveCamera) => Promise<void>;
}

/** Creates the 1024x1024 WebGPU Deep Opacity Map pipeline shared across hair, beard, skin & wardrobe materials. */
export function createDeepHairShadowRig(keyDirWorld: Vector3): DeepHairShadowRig {
  const keyDirNorm = keyDirWorld.clone().normalize();
  const rtFront = new RenderTarget(DOM_RES, DOM_RES, {
    type: HalfFloatType,
    format: RGBAFormat,
    minFilter: LinearFilter,
    magFilter: LinearFilter,
    depthBuffer: true,
  });
  const rtTau = new RenderTarget(DOM_RES, DOM_RES, {
    type: HalfFloatType,
    format: RGBAFormat,
    minFilter: LinearFilter,
    magFilter: LinearFilter,
    depthBuffer: false,
  });

  const orthoCam = new OrthographicCamera(-HALF_W, HALF_W, HALF_H, -HALF_H, NEAR, FAR);
  orthoCam.position.copy(TARGET_CENTER).addScaledVector(keyDirNorm, 0.42);
  orthoCam.lookAt(TARGET_CENTER);
  orthoCam.updateMatrixWorld(true);

  const uDomCamPos = uniform(orthoCam.position.clone());
  const uDomRight = uniform(new Vector3(1, 0, 0));
  const uDomUp = uniform(new Vector3(0, 1, 0));
  const uDomForward = uniform(keyDirNorm.clone().negate());
  const uKeyDirLocal = uniform(keyDirNorm.clone());

  const projectUvZ = (posWNode: typeof positionWorld) => {
    const rel = posWNode.sub(uDomCamPos);
    const ndcX = dot(rel, uDomRight).div(HALF_W);
    const ndcY = dot(rel, uDomUp).div(HALF_H);
    const z01 = clamp(dot(rel, uDomForward).sub(NEAR).div(SPAN), float(0.0), float(1.0));
    const uvNode = vec2(ndcX.mul(0.5).add(0.5), float(0.5).sub(ndcY.mul(0.5)));
    return { uvNode, z01 };
  };

  // --- Pass A & B Materials for Solid Meshes (Head, Crown/Turban, Garment Collar) ---
  const solidWorldV = varying(positionWorld, 'vDomSolidW');
  const solidFrontMat = new MeshBasicNodeMaterial({
    side: DoubleSide,
    depthTest: true,
    depthWrite: true,
    transparent: false,
    blending: NoBlending,
  });
  const sFrontProj = projectUvZ(solidWorldV);
  solidFrontMat.colorNode = vec3(sFrontProj.z01, sFrontProj.z01, sFrontProj.z01);
  solidFrontMat.opacityNode = float(1.0);

  const solidTauMat = new MeshBasicNodeMaterial({
    side: DoubleSide,
    depthTest: false,
    depthWrite: false,
    transparent: true,
    blending: CustomBlending,
    blendEquation: AddEquation,
    blendSrc: OneFactor,
    blendDst: OneFactor,
    blendEquationAlpha: AddEquation,
    blendSrcAlpha: OneFactor,
    blendDstAlpha: OneFactor,
  });
  const sTauProj = projectUvZ(solidWorldV);
  const sZFront = texture(rtFront.texture, clamp(sTauProj.uvNode, vec2(0.001), vec2(0.999))).r;
  const sDz = sTauProj.z01.sub(sZFront);
  const sSlabs = vec4(
    float(1.0).sub(smoothstep(float(0.0030), float(0.0050), sDz)),
    float(1.0).sub(smoothstep(float(0.0090), float(0.0130), sDz)),
    float(1.0).sub(smoothstep(float(0.0220), float(0.0290), sDz)),
    float(1.0).sub(smoothstep(float(0.0550), float(0.0680), sDz)),
  ).mul(2.4);
  solidTauMat.colorNode = sSlabs.xyz;
  solidTauMat.opacityNode = sSlabs.w;

  // --- Pass A & B Materials for Strand Core Ribbons (billboarded perpendicular to Key Light) ---
  const aTan = attribute('aStrandTan', 'vec3');
  const aSideUv = attribute('aStrandSideUv', 'vec3');
  const rLightL = normalize(cross(aTan, uKeyDirLocal).add(vec3(0.00001, 0.00002, 0.00001)));
  const strandExpPos = positionLocal.add(rLightL.mul(aSideUv.x.mul(max(aSideUv.z, float(0.00048)))));
  const strandWorldV = varying(modelWorldMatrix.mul(vec4(strandExpPos, float(1.0))).xyz, 'vDomStrW');
  const strandSideV = varying(aSideUv.x, 'vDomStrS');

  const strandFrontMat = new MeshBasicNodeMaterial({
    side: DoubleSide,
    depthTest: true,
    depthWrite: true,
    transparent: false,
    blending: NoBlending,
  });
  strandFrontMat.positionNode = strandExpPos;
  const stFrontProj = projectUvZ(strandWorldV);
  strandFrontMat.colorNode = vec3(stFrontProj.z01, stFrontProj.z01, stFrontProj.z01);
  strandFrontMat.opacityNode = float(1.0);

  const strandTauMat = new MeshBasicNodeMaterial({
    side: DoubleSide,
    depthTest: false,
    depthWrite: false,
    transparent: true,
    blending: CustomBlending,
    blendEquation: AddEquation,
    blendSrc: OneFactor,
    blendDst: OneFactor,
    blendEquationAlpha: AddEquation,
    blendSrcAlpha: OneFactor,
    blendDstAlpha: OneFactor,
  });
  strandTauMat.positionNode = strandExpPos;
  const stTauProj = projectUvZ(strandWorldV);
  const stZFront = texture(rtFront.texture, clamp(stTauProj.uvNode, vec2(0.001), vec2(0.999))).r;
  const stDz = stTauProj.z01.sub(stZFront);
  const stCyl = sqrt(max(float(0.05), float(1.0).sub(strandSideV.mul(strandSideV)))).mul(0.32);
  const stSlabs = vec4(
    float(1.0).sub(smoothstep(float(0.0030), float(0.0050), stDz)),
    float(1.0).sub(smoothstep(float(0.0090), float(0.0130), stDz)),
    float(1.0).sub(smoothstep(float(0.0220), float(0.0290), stDz)),
    float(1.0).sub(smoothstep(float(0.0550), float(0.0680), stDz)),
  ).mul(stCyl);
  strandTauMat.colorNode = stSlabs.xyz;
  strandTauMat.opacityNode = stSlabs.w;

  // --- Dedicated Light-Pass DOM Scene (Headwear + Strand Core Occluders ONLY -> zero bare-skin self-shadow acne!) ---
  const domScene = new Scene();
  const domHeadG = new Group();
  const domHeadIn = new Group();
  domHeadG.add(domHeadIn);
  domScene.add(domHeadG);

  type ProxyItem = { mesh: Mesh; frontMat: MeshBasicNodeMaterial; tauMat: MeshBasicNodeMaterial };
  let items: ProxyItem[] = [];
  const tmpCol = new Color();

  const syncFrame: DeepHairShadowRig['syncFrame'] = (
    headGroup,
    headInner,
    keyDirLocal,
    headwearGeos,
    strandCoreGeos,
  ) => {
    uKeyDirLocal.value.copy(keyDirLocal).normalize();
    domHeadG.position.copy(headGroup.position);
    domHeadG.quaternion.copy(headGroup.quaternion);
    domHeadIn.position.copy(headInner.position);
    domHeadIn.clear();
    items = [];

    const addGroup = (geos: BufferGeometry[], isStrand: boolean) => {
      const fMat = isStrand ? strandFrontMat : solidFrontMat;
      const tMat = isStrand ? strandTauMat : solidTauMat;
      for (const g of geos) {
        const m = new Mesh(g, fMat);
        m.frustumCulled = false;
        domHeadIn.add(m);
        items.push({ mesh: m, frontMat: fMat, tauMat: tMat });
      }
    };
    addGroup(headwearGeos, false);
    addGroup(strandCoreGeos, true);
  };

  const render: DeepHairShadowRig['render'] = async (renderer, mainCamera) => {
    orthoCam.position.copy(TARGET_CENTER).addScaledVector(keyDirNorm, 0.42);
    orthoCam.lookAt(TARGET_CENTER);
    orthoCam.coordinateSystem = mainCamera.coordinateSystem;
    orthoCam.updateMatrixWorld(true);
    orthoCam.updateProjectionMatrix();

    const m = orthoCam.matrixWorld.elements;
    uDomCamPos.value.copy(orthoCam.position);
    uDomRight.value.set(m[0]!, m[1]!, m[2]!).normalize();
    uDomUp.value.set(m[4]!, m[5]!, m[6]!).normalize();
    uDomForward.value.set(-m[8]!, -m[9]!, -m[10]!).normalize();

    const prevTarget = renderer.getRenderTarget();
    renderer.getClearColor(tmpCol);
    const prevAlpha = renderer.getClearAlpha();

    for (const it of items) it.mesh.material = it.frontMat;
    renderer.setRenderTarget(rtFront);
    renderer.setClearColor(0xffffff, 1.0);
    await renderer.renderAsync(domScene, orthoCam);

    for (const it of items) it.mesh.material = it.tauMat;
    renderer.setRenderTarget(rtTau);
    renderer.setClearColor(0x000000, 0.0);
    await renderer.renderAsync(domScene, orthoCam);

    renderer.setRenderTarget(prevTarget);
    renderer.setClearColor(tmpCol, prevAlpha);
  };

  const sampleShadow: DeepHairShadowRig['sampleShadow'] = (sigma, softTexels, minTrans) => {
    const { uvNode, z01 } = projectUvZ(positionWorld);
    const eps = softTexels / DOM_RES;
    const tapTau = (dx: number, dy: number) => {
      const uvT = clamp(uvNode.add(vec2(dx, dy)), vec2(0.002), vec2(0.998));
      const zF = texture(rtFront.texture, uvT).r;
      const slab = texture(rtTau.texture, uvT);
      const dz = max(float(0.0), z01.sub(zF));
      // Piecewise-linear Yuksel & Keyser transmittance slab interpolation across `[0, 0.0052, 0.012, 0.028, 0.065]` with 1.3 mm crest bias
      const t01 = mix(float(0.0), slab.x, smoothstep(float(0.0016), float(0.0052), dz));
      const t12 = mix(slab.x, slab.y, smoothstep(float(0.0052), float(0.0120), dz));
      const t23 = mix(slab.y, slab.z, smoothstep(float(0.0120), float(0.0280), dz));
      const t34 = mix(slab.z, slab.w, smoothstep(float(0.0280), float(0.0650), dz));
      const d1 = smoothstep(float(0.0046), float(0.0058), dz);
      const d2 = smoothstep(float(0.0110), float(0.0130), dz);
      const d3 = smoothstep(float(0.0260), float(0.0300), dz);
      return mix(mix(t01, t12, d1), mix(t23, t34, d3), d2);
    };
    const tauAvg = tapTau(0, 0)
      .add(tapTau(eps, 0))
      .add(tapTau(-eps, 0))
      .add(tapTau(0, eps))
      .add(tapTau(0, -eps))
      .mul(0.2);
    const trans = max(exp(tauAvg.mul(-sigma)), float(minTrans));
    const inBox = smoothstep(float(0.01), float(0.04), uvNode.x)
      .mul(smoothstep(float(0.99), float(0.96), uvNode.x))
      .mul(smoothstep(float(0.01), float(0.04), uvNode.y))
      .mul(smoothstep(float(0.99), float(0.96), uvNode.y));
    return mix(float(1.0), trans, inBox);
  };

  return { rtFront, rtTau, sampleShadow, syncFrame, render };
}
