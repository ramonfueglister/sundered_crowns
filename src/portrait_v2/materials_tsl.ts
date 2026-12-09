// (V2 Gate 1) December 2026 Three.js WebGPU / TSL Node Materials for ICT-FaceKit portraits:
//  - Dual-lobe skin PBR with 4K photogrammetry pores, Cycles Cavity AO, and raytraced thickness-driven SSS
//  - True 2-layer physical eyes: recessed concave-caustic iris bowl + clear glossy corneal dome & catchlight
//  - Wet lacrimal tear meniscus, MetaHuman-style soft eyelid occlusion shadow, and 3D eyelashes & eyebrows
import {
  abs,
  attribute,
  clamp,
  color,
  cross,
  dot,
  float,
  length,
  max,
  mix,
  normalGeometry,
  normalMap,
  normalWorld,
  normalize,
  positionViewDirection,
  pow,
  saturate,
  smoothstep,
  texture,
  uniform,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import {
  Color,
  DoubleSide,
  MeshPhysicalNodeMaterial,
  MeshStandardNodeMaterial,
  SRGBColorSpace,
  TextureLoader,
  type Texture,
  type Vector3,
} from 'three/webgpu';
import type { DeepHairShadowRig } from './deep_hair_shadow';

export interface V2TextureSet {
  faceAlbedo: Texture;
  faceNormal: Texture;
  faceWrinkleNormal: Texture;
  faceOrmSss: Texture;
  faceDetail: Texture;
  backAlbedo: Texture;
  backNormal: Texture;
  backOrmSss: Texture;
  eyeIris: Texture;
  eyeIrisNormal: Texture;
  eyeSclera: Texture;
  eyelashes: Texture;
  eyebrows: Texture;
}

export interface V2CharacterLook {
  skinHex: string;
  /** 0 = pale European (stronger warm-red SSS & pink lips), 1 = deep Sub-Saharan melanin (rich bronze-mahogany SSS). */
  melanin: number;
  /** 0 = smooth youth, 1 = mature/aged skin with wrinkles, cavity depth & slight desaturation. */
  ageFactor: number;
  /** 0 = clean-shaven / smooth, 1 = dense 5-o'clock beard shadow across jaw, cheeks & upper lip. */
  stubble?: number;
  /** Optional beard color hex so cheek stubble matches the character's beard/hair pigment seamlessly. */
  beardHex?: string;
  /** 0 = pale/even complexion, 1 = lively medieval rosy cheek & nose warmth. */
  rosiness?: number;
  /** 0 = porcelain smooth, 1 = natural freckles, outdoor mottling & subtle elder sun spots. */
  imperfection?: number;
  /** Scales 3D eyebrow opacity (e.g. 0.85 for delicate feminine/silver brows, 1.0 for thick warrior brows). */
  browOpacity?: number;
  /** 0 = serene brow, 1 = intense CK3 warrior/statesman glabella scowl & orbital furrow relief! */
  frown?: number;
  /** Multiplier on grazing-light pore & skin micro-relief normals (default 1.0; ~1.35 for rugged CK3 warriors/elders). */
  poreStrength?: number;
  irisOuterHex: string;
  irisInnerHex: string;
  browHex: string;
  lashHex: string;
}

function loadTex(loader: TextureLoader, url: string, srgb: boolean): Promise<Texture> {
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      (tex) => {
        tex.colorSpace = srgb ? SRGBColorSpace : '';
        tex.anisotropy = 8;
        resolve(tex);
      },
      undefined,
      reject,
    );
  });
}

export async function loadV2Textures(base = '/portrait_v2/tex'): Promise<V2TextureSet> {
  const loader = new TextureLoader();
  const [
    faceAlbedo,
    faceNormal,
    faceWrinkleNormal,
    faceOrmSss,
    faceDetail,
    backAlbedo,
    backNormal,
    backOrmSss,
    eyeIris,
    eyeIrisNormal,
    eyeSclera,
    eyelashes,
    eyebrows,
  ] = await Promise.all([
    loadTex(loader, `${base}/face_albedo.webp`, true),
    loadTex(loader, `${base}/face_normal.webp`, false),
    loadTex(loader, `${base}/face_wrinkle_normal.webp`, false),
    loadTex(loader, `${base}/face_orm_sss.webp`, false),
    loadTex(loader, `${base}/face_detail.webp`, false),
    loadTex(loader, `${base}/back_albedo.webp`, true),
    loadTex(loader, `${base}/back_normal.webp`, false),
    loadTex(loader, `${base}/back_orm_sss.webp`, false),
    loadTex(loader, `${base}/eye_iris.webp`, false),
    loadTex(loader, `${base}/eye_iris_n.webp`, false),
    loadTex(loader, `${base}/eye_sclera.webp`, true),
    loadTex(loader, `${base}/eyelashes.webp`, true),
    loadTex(loader, `${base}/eyebrows.webp`, true),
  ]);
  return {
    faceAlbedo,
    faceNormal,
    faceWrinkleNormal,
    faceOrmSss,
    faceDetail,
    backAlbedo,
    backNormal,
    backOrmSss,
    eyeIris,
    eyeIrisNormal,
    eyeSclera,
    eyelashes,
    eyebrows,
  };
}

export interface V2MaterialRig {
  face: MeshPhysicalNodeMaterial;
  back: MeshPhysicalNodeMaterial;
  iris: MeshStandardNodeMaterial;
  sclera: MeshPhysicalNodeMaterial;
  lacrimal: MeshPhysicalNodeMaterial;
  eyeOcc: MeshStandardNodeMaterial;
  lashes: MeshStandardNodeMaterial;
  brows: MeshStandardNodeMaterial;
  teeth: MeshStandardNodeMaterial;
  gums: MeshStandardNodeMaterial;
  applyLook: (look: V2CharacterLook) => void;
  setScalpHair: (hex: string, greyRatio: number, strength: number) => void;
}

/** Builds reusable TSL node materials with live uniforms so rendering 6+ characters compiles shaders only ONCE! */
export function createV2MaterialRig(
  tex: V2TextureSet,
  keyDirWorld: Vector3,
  fillDirWorld: Vector3,
  rimDirWorld: Vector3,
  domRig?: DeepHairShadowRig,
): V2MaterialRig {
  const uSkinTint = uniform(new Color('#d8a88c'));
  const uMelanin = uniform(0.15);
  const uAge = uniform(0.2);
  const uStubble = uniform(0.0);
  const uBeardCol = uniform(new Color('#261a12'));
  const uRosiness = uniform(0.42);
  const uImperfection = uniform(0.28);
  const uBrowOpacity = uniform(0.95);
  const uFrown = uniform(0.0);
  const uPoreStr = uniform(1.0);
  const uIrisOuter = uniform(new Color('#4d7288'));
  const uIrisInner = uniform(new Color('#a88848'));
  const uBrowCol = uniform(new Color('#3a2a1e'));
  const uLashCol = uniform(new Color('#16110e'));
  const uKeyDir = uniform(keyDirWorld.clone().normalize());
  const uFillDir = uniform(fillDirWorld.clone().normalize());
  const uRimDir = uniform(rimDirWorld.clone().normalize());
  const uScalpCol = uniform(new Color('#2a1810'));
  const uScalpStr = uniform(0.0);
  const tmpSilver = new Color('#8a8076');

  function buildSkin(
    albTex: Texture,
    nrmTex: Texture,
    ormTex: Texture,
    normalStr: number,
    wrinkleTex?: Texture,
    detailTex?: Texture,
  ): MeshPhysicalNodeMaterial {
    // Velvety living CK3 skin (ZERO sweaty Vaseline plastic clearcoat blobs!)
    const m = new MeshPhysicalNodeMaterial({
      ior: 1.36,
      clearcoat: 0.035,
      clearcoatRoughness: 0.44,
      sheen: 0.22,
      sheenRoughness: 0.78,
      sheenColor: new Color('#ffe2c8'),
    });
    const uvNode = uv();
    const attachAO = clamp(attribute('aAttachAO', 'float'), float(0.24), float(1.0));
    const scalpDens = clamp(attribute('aScalpDensity', 'float').mul(uScalpStr), float(0.0), float(0.76));
    const skinDom = domRig ? domRig.sampleShadow(1.75, 2.2, 0.26) : float(1.0);
    const skinHairOcc = attachAO.mul(mix(float(1.0), skinDom, float(0.85)));
    const albSample = texture(albTex, uvNode);
    const ormSample = texture(ormTex, uvNode);
    const ao = pow(clamp(ormSample.r, float(0.08), float(1.0)), float(1.54));
    const roughBase = ormSample.g;
    const thickness = ormSample.b;

    // Physically grounded saturated subsurface skin darkening (darkening skin warms into rich terracotta/mahogany, NEVER grey mud!)
    const warmOccTint = mix(vec3(1.58, 0.86, 0.64), vec3(1.46, 0.88, 0.7), uMelanin);
    const ssDarken = (base: typeof albSample.rgb, factor: typeof ao) =>
      mix(base.mul(base).mul(warmOccTint), base, factor);

    // On high-melanin skin, attenuate rosy lip/blush saturation difference cleanly so lips stay natural dark plum-brown
    const neutralAlb = mix(albSample.rgb, vec3(dot(albSample.rgb, vec3(0.299, 0.587, 0.114))), uMelanin.mul(0.5));
    let skinBase = ssDarken(neutralAlb.mul(uSkinTint), mix(float(1.0), ao, float(0.96)));
    let roughOut = roughBase.add(uAge.mul(0.065));
    // Localized glabella/brow-ridge expression mask in face UV space (concentrates uFrown strictly between & above brows!)
    const glabMask = smoothstep(float(0.18), float(0.02), length(uvNode.sub(vec2(0.5, 0.78)).mul(vec2(1.0, 1.8))));
    const expCreaseW = max(uAge, uFrown.mul(glabMask).mul(0.92));

    if (detailTex) {
      const det = texture(detailTex, uvNode);
      // 1) Living capillary warmth on cheeks, nose & ears (boosted slightly on weathered elders, scaled down on high melanin)
      const blushAmt = det.b.mul(uRosiness.add(uAge.mul(0.24))).mul(float(1.0).sub(uMelanin.mul(0.56)));
      const blushMul = vec3(
        float(1.0).add(blushAmt.mul(0.23)),
        float(1.0).sub(blushAmt.mul(0.075)),
        float(1.0).sub(blushAmt.mul(0.115)),
      );
      skinBase = skinBase.mul(blushMul);

      // 2) Organic medieval freckles, sun mottling & crisp elder lentigo sun spots
      const freckAmt = clamp(det.g.mul(uImperfection.mul(0.58).add(uAge.mul(0.56))), float(0.0), float(0.68));
      const spotTint = mix(vec3(0.74, 0.56, 0.42), vec3(0.62, 0.44, 0.34), uAge);
      skinBase = mix(skinBase, skinBase.mul(spotTint), freckAmt.mul(float(1.0).sub(uMelanin.mul(0.45))));

      // 3) Weathered CK3 mature aging (crow's feet, nasolabial & marionette creases) + glabella scowl shading
      const ageLuma = vec3(dot(skinBase, vec3(0.299, 0.587, 0.114)));
      skinBase = mix(skinBase, ageLuma.mul(vec3(1.03, 0.99, 0.94)), uAge.mul(0.09));
      const ageCrease = pow(clamp(det.a, float(0.22), float(1.0)), float(1.0).add(expCreaseW.mul(0.88)));
      skinBase = ssDarken(skinBase, mix(float(1.0), ageCrease, clamp(expCreaseW.mul(1.06), float(0.0), float(1.0))));

      // 4) Crisp follicle stubble (seamless cheek-to-beard transition under feathered CK3 beards!)
      const stubAmt = clamp(det.r.mul(uStubble), float(0.0), float(0.94));
      const stubCol = mix(skinBase.mul(vec3(0.5, 0.46, 0.44)), uBeardCol.mul(0.8), float(0.58));
      skinBase = mix(skinBase, stubCol, stubAmt.mul(0.74));
      roughOut = roughOut.add(stubAmt.mul(0.18));
    }

    // Blend scalp follicle hairbed pigment strictly under hair roots & attenuate salmon SSS glow across parting
    const scalpBed = mix(skinBase.mul(vec3(0.56, 0.51, 0.49)), uScalpCol.mul(0.6), float(0.58));
    skinBase = mix(skinBase, scalpBed, scalpDens);
    roughOut = roughOut.add(scalpDens.mul(0.22));
    const warmOcc = ssDarken(skinBase, mix(float(1.0), skinHairOcc, float(0.9)));
    const neutralOcc = skinBase.mul(mix(float(1.0), skinHairOcc, float(0.68)));
    skinBase = mix(warmOcc, neutralOcc, scalpDens);

    m.colorNode = skinBase;
    const finalRough = clamp(roughOut, float(0.46), float(0.84));
    m.roughnessNode = finalRough;
    // Ultra-subtle velvety sheen (0.02..0.07 -> kills Vaseline plastic spots on dark & light skin alike!)
    m.clearcoatRoughness = 0.36;
    m.clearcoatNode = clamp(float(1.0).sub(finalRough).mul(0.18), float(0.02), float(0.09))
      .mul(float(1.0).sub(uAge.mul(0.24)))
      .mul(skinHairOcc);

    // Smooth grainy micro-pores smoothly inside the Rembrandt shadow terminator (painterly CK3 skin look!)
    const geomNrmW = normalize(normalGeometry);
    const ndlGeom = dot(geomNrmW, uKeyDir);
    const poreLightGate = float(0.36).add(smoothstep(float(-0.05), float(0.52), ndlGeom).mul(0.64));
    const poreStr = float(normalStr).mul(uPoreStr).mul(poreLightGate).mul(0.72);
    if (wrinkleTex) {
      const wMix = clamp(expCreaseW.mul(0.88), float(0.0), float(1.0));
      const nrmBlend = mix(texture(nrmTex, uvNode), texture(wrinkleTex, uvNode), wMix);
      const wrinkBoost = float(1.0).add(expCreaseW.mul(0.42));
      const finalNStr = poreStr.mul(wrinkBoost).add(clamp(expCreaseW, float(0.0), float(1.0)).mul(0.16));
      m.normalNode = normalMap(nrmBlend, vec2(finalNStr, finalNStr));
    } else {
      m.normalNode = normalMap(texture(nrmTex, uvNode), vec2(poreStr, poreStr));
    }

    // Dual-lobe physical Subsurface Scattering (TSL):
    // 1. Pre-integrated warm hemoglobin terminator wrap scatter (glows golden-peach/terracotta across Rembrandt shadow edge!)
    // 2. Backlit rim translucency through thin raytraced geometry (ears, nostrils, lips!)
    const nW = normalWorld;
    const ndlKey = dot(nW, uKeyDir);
    const wrap = float(0.54);
    const wrappedTerm = saturate(ndlKey.add(wrap).div(wrap.add(1.0))).sub(saturate(ndlKey));
    const sssTint = mix(vec3(1.0, 0.36, 0.16), vec3(0.92, 0.34, 0.13), uMelanin);
    const cavGate = pow(ao, float(1.75));
    const terminatorSss = skinBase
      .mul(sssTint)
      .mul(wrappedTerm)
      .mul(mix(float(0.42), float(0.88), thickness))
      .mul(0.78)
      .mul(cavGate)
      .mul(skinHairOcc);

    const rimBack = pow(saturate(dot(nW.negate(), uRimDir).mul(0.55).add(0.45)), float(2.5));
    const backSss = skinBase
      .mul(sssTint)
      .mul(rimBack)
      .mul(pow(thickness, float(1.4)))
      .mul(0.28)
      .mul(cavGate)
      .mul(skinHairOcc);

    m.emissiveNode = terminatorSss.add(backSss);
    return m;
  }

  const face = buildSkin(tex.faceAlbedo, tex.faceNormal, tex.faceOrmSss, 0.8, tex.faceWrinkleNormal, tex.faceDetail);
  const back = buildSkin(tex.backAlbedo, tex.backNormal, tex.backOrmSss, 0.42);

  // --- 2-Layer Physical Eye: Inner Recessed Iris Bowl (`iris_l`, `iris_r`) ---
  const iris = new MeshStandardNodeMaterial({ roughness: 0.3, metalness: 0.0 });
  const irisUv = uv();
  const irisSample = texture(tex.eyeIris, irisUv);
  const stroma = irisSample.r;
  const hetero = irisSample.g;
  const irisLocal = irisUv.sub(vec2(0.5, 0.5));
  const irisRad = length(irisLocal);
  const irisDir2d = irisLocal.div(max(irisRad, float(0.001)));
  // Deep natural limbal ring + dark pupil core + marked upper-eyelid cast shadow across top third of iris!
  const limbal = float(1.0).sub(smoothstep(float(0.34), float(0.47), irisRad).mul(0.76));
  const pupilMask = smoothstep(float(0.115), float(0.148), irisRad);
  const irisLidShade = float(1.0).sub(smoothstep(float(0.48), float(0.78), irisUv.y).mul(0.68));
  const irisBaseCol = mix(uIrisOuter, uIrisInner, hetero.mul(0.84))
    .mul(stroma.mul(0.96))
    .mul(limbal)
    .mul(pupilMask)
    .mul(irisLidShade);
  iris.colorNode = irisBaseCol;
  iris.normalNode = normalMap(texture(tex.eyeIrisNormal, irisUv), vec2(1.05, 1.05));

  // Concave opposite-side iris refraction caustic (glowing amber/emerald jewel crescent in lower opposite iris!)
  const causticDir = vec2(uKeyDir.x.negate(), uKeyDir.y.negate());
  const causticDot = smoothstep(float(-0.08), float(0.8), dot(irisDir2d, causticDir));
  const irisRingMask = smoothstep(float(0.11), float(0.16), irisRad).mul(
    float(1.0).sub(smoothstep(float(0.36), float(0.46), irisRad)),
  );
  iris.emissiveNode = irisBaseCol.mul(causticDot).mul(irisRingMask).mul(irisLidShade).mul(1.02);

  // --- 2-Layer Physical Eye: Outer Clear Corneal Dome + Glossy Wet Sclera (`sclera_l`, `sclera_r`) ---
  const sclera = new MeshPhysicalNodeMaterial({
    roughness: 0.022,
    ior: 1.376,
    clearcoat: 1.0,
    clearcoatRoughness: 0.008,
    transparent: true,
    depthWrite: false,
  });
  const sclUv = uv();
  const sclSample = texture(tex.eyeSclera, sclUv);
  // Upper-lid cast shadow + soft lower-waterline & corner AO so eyeballs sit deeply inside wet lids (never bright doll white!)
  const sclUpperShade = smoothstep(float(0.47), float(0.8), sclUv.y).mul(0.6);
  const sclLowerShade = smoothstep(float(0.3), float(0.06), sclUv.y).mul(0.28);
  const sclCornerShade = smoothstep(float(0.32), float(0.5), abs(sclUv.x.sub(0.5))).mul(0.22);
  const sclLidShade = clamp(
    float(1.0).sub(sclUpperShade).sub(sclLowerShade).sub(sclCornerShade),
    float(0.24),
    float(1.0),
  );
  const sclTint = sclSample.rgb.mul(vec3(0.93, 0.89, 0.86)).mul(sclLidShade);

  // Authentic 4-pane medieval mullioned leaded-window corneal catchlight + cool north-sky secondary reflection!
  const vDir = positionViewDirection;
  const nEye = normalWorld;
  const halfKey = normalize(uKeyDir.add(vDir));
  const halfFill = normalize(uFillDir.add(vDir));
  const wRight = normalize(cross(vec3(0.0, 1.0, 0.0), halfKey));
  const wUp = normalize(cross(halfKey, wRight));
  const dEye = nEye.sub(halfKey);
  const wx = dot(dEye, wRight).add(dot(dEye, wUp).mul(0.14));
  const wy = dot(dEye, wUp);
  const paneBox = float(1.0)
    .sub(smoothstep(float(0.056), float(0.078), abs(wx)))
    .mul(float(1.0).sub(smoothstep(float(0.07), float(0.094), abs(wy))))
    .mul(smoothstep(float(0.94), float(0.985), dot(nEye, halfKey)));
  // Thin dark lead mullions dividing the reflection into 2x2 medieval window panes!
  const mullionV = smoothstep(float(0.004), float(0.013), abs(wx.sub(0.004)));
  const mullionH = smoothstep(float(0.004), float(0.013), abs(wy.sub(0.008)));
  const mullions = float(0.24).add(mullionV.mul(mullionH).mul(0.76));
  const glintWindow = paneBox.mul(mullions).mul(4.8);
  const glintKeyHalo = pow(max(dot(nEye, halfKey), float(0.0)), float(65.0)).mul(0.26);
  const glintFill = pow(max(dot(nEye, halfFill), float(0.0)), float(110.0)).mul(0.95);
  const fresnel = pow(float(1.0).sub(max(dot(nEye, vDir), float(0.0))), float(4.0)).mul(0.28);
  const glintSpec = vec3(1.0, 0.96, 0.9)
    .mul(glintWindow.add(glintKeyHalo))
    .add(vec3(0.74, 0.86, 1.0).mul(glintFill.add(fresnel)));

  const glintAlpha = clamp(
    paneBox.mul(0.92).add(glintKeyHalo.mul(0.8)).add(glintFill.mul(0.55)).add(fresnel.mul(0.42)),
    float(0.0),
    float(0.98),
  );
  sclera.colorNode = sclTint;
  sclera.emissiveNode = glintSpec;
  sclera.opacityNode = max(sclSample.a, glintAlpha);

  // --- Built-in 3D Wet Lacrimal Fluid / Tear Meniscus (`lacrimal`) ---
  const lacrimal = new MeshPhysicalNodeMaterial({
    color: new Color('#dfaca3'),
    roughness: 0.02,
    ior: 1.336,
    clearcoat: 1.0,
    clearcoatRoughness: 0.014,
    transparent: true,
    opacity: 0.38,
    depthWrite: false,
  });

  // --- MetaHuman-style Soft Eyelid Ambient Occlusion Shell (`eye_occ`) ---
  const eyeOcc = new MeshStandardNodeMaterial({
    roughness: 1.0,
    transparent: true,
    depthWrite: false,
  });
  const occUv = uv();
  const upperShadow = smoothstep(float(0.32), float(0.92), occUv.y).mul(0.58);
  const cornerShadow = smoothstep(float(0.3), float(0.5), length(occUv.sub(vec2(0.5, 0.5)))).mul(0.28);
  eyeOcc.colorNode = color('#1e100c');
  eyeOcc.opacityNode = clamp(upperShadow.add(cornerShadow), float(0.0), float(0.68));

  // --- Built-in 3D Eyelashes (`lashes`) & Skin-Bound 3D Eyebrows (`brows`) ---
  const lashes = new MeshStandardNodeMaterial({
    roughness: 0.42,
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
  });
  const lashSample = texture(tex.eyelashes, uv());
  lashes.colorNode = lashSample.rgb.mul(uLashCol);
  lashes.opacityNode = clamp(lashSample.a.mul(1.15), float(0.0), float(1.0));

  const brows = new MeshStandardNodeMaterial({
    roughness: 0.62,
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
  });
  const browSample = texture(tex.eyebrows, uv());
  brows.colorNode = browSample.rgb.mul(uBrowCol);
  brows.opacityNode = clamp(browSample.a.mul(uBrowOpacity).mul(1.28), float(0.0), float(0.97));

  const teeth = new MeshStandardNodeMaterial({ color: new Color('#6e6256'), roughness: 0.45 });
  const gums = new MeshStandardNodeMaterial({ color: new Color('#4d2422'), roughness: 0.48 });

  const applyLook = (look: V2CharacterLook): void => {
    uSkinTint.value.set(look.skinHex);
    uMelanin.value = look.melanin;
    uAge.value = look.ageFactor;
    uStubble.value = look.stubble ?? 0;
    uBeardCol.value.set(look.beardHex ?? look.browHex);
    uRosiness.value = look.rosiness ?? 0.4;
    uImperfection.value = look.imperfection ?? 0.25;
    uBrowOpacity.value = look.browOpacity ?? 0.95;
    uFrown.value = look.frown ?? 0;
    uPoreStr.value = look.poreStrength ?? 1.0;
    uIrisOuter.value.set(look.irisOuterHex);
    uIrisInner.value.set(look.irisInnerHex);
    uBrowCol.value.set(look.browHex);
    uLashCol.value.set(look.lashHex);
  };

  const setScalpHair = (hex: string, greyRatio: number, strength: number): void => {
    uScalpCol.value.set(hex).lerp(tmpSilver, Math.min(0.85, greyRatio * 0.78));
    uScalpStr.value = strength;
  };

  return { face, back, iris, sclera, lacrimal, eyeOcc, lashes, brows, teeth, gums, applyLook, setScalpHair };
}
