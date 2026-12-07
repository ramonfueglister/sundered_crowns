// (V2 Gate 1) December 2026 Three.js WebGPU / TSL Node Materials for ICT-FaceKit portraits:
//  - Dual-lobe skin PBR with 4K photogrammetry pores, Cycles Cavity AO, and raytraced thickness-driven SSS
//  - True 2-layer physical eyes: recessed concave-caustic iris bowl + clear glossy corneal dome & catchlight
//  - Wet lacrimal tear meniscus, MetaHuman-style soft eyelid occlusion shadow, and 3D eyelashes & eyebrows
import {
  clamp,
  color,
  dot,
  float,
  length,
  max,
  mix,
  normalMap,
  normalWorld,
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
  type Vector3,
  type Texture,
} from 'three/webgpu';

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
  /** 0 = pale/even complexion, 1 = lively medieval rosy cheek & nose warmth. */
  rosiness?: number;
  /** 0 = porcelain smooth, 1 = natural freckles, outdoor mottling & subtle elder sun spots. */
  imperfection?: number;
  /** Scales 3D eyebrow opacity (e.g. 0.85 for delicate feminine/silver brows, 1.0 for thick warrior brows). */
  browOpacity?: number;
  irisOuterHex: string;
  irisInnerHex: string;
  browHex: string;
  lashHex: string;
}

function loadTex(loader: TextureLoader, url: string, srgb: boolean): Promise<Texture> {
  return new Promise((resolve, reject) => {
    loader.load(
      url,
      tex => {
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
}

/** Builds reusable TSL node materials with live uniforms so rendering 6+ characters compiles shaders only ONCE! */
export function createV2MaterialRig(tex: V2TextureSet, keyDirWorld: Vector3, rimDirWorld: Vector3): V2MaterialRig {
  const uSkinTint = uniform(new Color('#d8a88c'));
  const uMelanin = uniform(0.15);
  const uAge = uniform(0.2);
  const uStubble = uniform(0.0);
  const uRosiness = uniform(0.42);
  const uImperfection = uniform(0.28);
  const uBrowOpacity = uniform(0.95);
  const uIrisOuter = uniform(new Color('#4d7288'));
  const uIrisInner = uniform(new Color('#a88848'));
  const uBrowCol = uniform(new Color('#3a2a1e'));
  const uLashCol = uniform(new Color('#16110e'));
  const uKeyDir = uniform(keyDirWorld.clone().normalize());
  const uRimDir = uniform(rimDirWorld.clone().normalize());

  function buildSkin(
    albTex: Texture,
    nrmTex: Texture,
    ormTex: Texture,
    normalStr: number,
    wrinkleTex?: Texture,
    detailTex?: Texture,
  ): MeshPhysicalNodeMaterial {
    const m = new MeshPhysicalNodeMaterial({
      ior: 1.38,
      clearcoat: 0.042,
      clearcoatRoughness: 0.45,
      sheen: 0.14,
      sheenRoughness: 0.74,
      sheenColor: new Color('#ffe6d8'),
    });
    const uvNode = uv();
    const albSample = texture(albTex, uvNode);
    const ormSample = texture(ormTex, uvNode);
    const ao = ormSample.r;
    const roughBase = ormSample.g;
    const thickness = ormSample.b;

    // On high-melanin skin, attenuate rosy lip/blush saturation difference cleanly so lips stay natural dark plum-brown
    const neutralAlb = mix(albSample.rgb, vec3(dot(albSample.rgb, vec3(0.299, 0.587, 0.114))), uMelanin.mul(0.55));
    let skinBase = neutralAlb.mul(uSkinTint).mul(mix(float(1.0), ao, float(0.72)));
    let roughOut = roughBase.add(uAge.mul(0.065));

    if (detailTex) {
      const det = texture(detailTex, uvNode);
      // 1) Living capillary blush on cheeks, nose & ears (scaled gently down on high melanin)
      const blushAmt = det.b.mul(uRosiness).mul(float(1.0).sub(uMelanin.mul(0.62)));
      const blushMul = vec3(float(1.0).add(blushAmt.mul(0.095)), float(1.0).sub(blushAmt.mul(0.055)), float(1.0).sub(blushAmt.mul(0.075)));
      skinBase = skinBase.mul(blushMul);

      // 2) Organic medieval freckles, sun mottling & elder age spots
      const freckAmt = clamp(det.g.mul(uImperfection.mul(0.52).add(uAge.mul(0.36))), float(0.0), float(0.55));
      const spotTint = mix(vec3(0.74, 0.56, 0.44), vec3(0.68, 0.54, 0.46), uAge);
      skinBase = mix(skinBase, skinBase.mul(spotTint), freckAmt.mul(float(1.0).sub(uMelanin.mul(0.45))));

      // 3) Subtle realistic elder skin desaturation + deep anatomical wrinkle cavity AO (det.a in [0.68..1.0])
      const ageLuma = vec3(dot(skinBase, vec3(0.299, 0.587, 0.114)));
      skinBase = mix(skinBase, ageLuma.mul(vec3(1.01, 0.99, 0.96)), uAge.mul(0.11));
      skinBase = skinBase.mul(mix(float(1.0), det.a, uAge));

      // 4) Natural 5-o'clock male beard shadow (follicle micro-stipple + slight cool-dark hair-root tint & higher roughness)
      const stubAmt = clamp(det.r.mul(uStubble), float(0.0), float(0.85));
      const stubTint = mix(vec3(0.54, 0.55, 0.58), vec3(0.64, 0.61, 0.59), uMelanin);
      skinBase = mix(skinBase, skinBase.mul(stubTint), stubAmt.mul(0.46));
      roughOut = roughOut.add(stubAmt.mul(0.12));
    }

    m.colorNode = skinBase;
    m.roughnessNode = clamp(roughOut, float(0.36), float(0.82));
    if (wrinkleTex) {
      const nrmBlend = mix(texture(nrmTex, uvNode), texture(wrinkleTex, uvNode), uAge);
      m.normalNode = normalMap(nrmBlend, vec2(normalStr, normalStr));
    } else {
      m.normalNode = normalMap(texture(nrmTex, uvNode), vec2(normalStr, normalStr));
    }

    // Dual-lobe physical Subsurface Scattering (TSL):
    // 1. Pre-integrated red-hemoglobin terminator wrap scatter (softens shadow edge across cheeks, nose & jaw!)
    // 2. Backlit rim translucency through thin raytraced geometry (ears, nostrils, lips, eyelids!)
    const nW = normalWorld;
    const ndlKey = dot(nW, uKeyDir);
    const wrap = float(0.46);
    const wrappedTerm = saturate(ndlKey.add(wrap).div(wrap.add(1.0))).sub(saturate(ndlKey));
    const sssTint = mix(vec3(1.0, 0.28, 0.14), vec3(0.75, 0.22, 0.09), uMelanin);
    const terminatorSss = skinBase.mul(sssTint).mul(wrappedTerm).mul(mix(float(0.42), float(0.88), thickness)).mul(0.62);

    // Subtle warm backlit translucency on rim-lit thin ears & nose wings
    const rimBack = pow(saturate(dot(nW.negate(), uRimDir).mul(0.55).add(0.45)), float(2.6));
    const backSss = skinBase.mul(sssTint).mul(rimBack).mul(pow(thickness, float(1.4))).mul(0.26);

    m.emissiveNode = terminatorSss.add(backSss);
    return m;
  }

  const face = buildSkin(tex.faceAlbedo, tex.faceNormal, tex.faceOrmSss, 0.96, tex.faceWrinkleNormal, tex.faceDetail);
  const back = buildSkin(tex.backAlbedo, tex.backNormal, tex.backOrmSss, 0.62);

  // --- 2-Layer Physical Eye: Inner Recessed Iris Bowl (`iris_l`, `iris_r`) ---
  const iris = new MeshStandardNodeMaterial({ roughness: 0.36, metalness: 0.0 });
  const irisUv = uv();
  const irisSample = texture(tex.eyeIris, irisUv);
  const stroma = irisSample.r;
  const hetero = irisSample.g;
  const irisBaseCol = mix(uIrisOuter, uIrisInner, hetero.mul(0.72)).mul(stroma.mul(1.22));
  iris.colorNode = irisBaseCol;
  iris.normalNode = normalMap(texture(tex.eyeIrisNormal, irisUv), vec2(0.85, 0.85));

  // Concave opposite-side iris refraction caustic: light refracts through convex corneal dome onto the opposite iris crescent!
  const irisLocal = irisUv.sub(vec2(0.5, 0.5));
  const irisRad = length(irisLocal);
  const irisDir2d = irisLocal.div(max(irisRad, float(0.001)));
  // Opposite side of key light (key comes from upper-left -> illuminates lower-right iris crescent!)
  const causticDir = vec2(uKeyDir.x.negate(), uKeyDir.y.negate());
  const causticDot = smoothstep(float(-0.15), float(0.85), dot(irisDir2d, causticDir));
  const irisRingMask = smoothstep(float(0.09), float(0.14), irisRad).mul(float(1.0).sub(smoothstep(float(0.38), float(0.48), irisRad)));
  iris.emissiveNode = irisBaseCol.mul(causticDot).mul(irisRingMask).mul(0.42);

  // --- 2-Layer Physical Eye: Outer Clear Corneal Dome + Glossy Wet Sclera (`sclera_l`, `sclera_r`) ---
  const sclera = new MeshPhysicalNodeMaterial({
    roughness: 0.045,
    ior: 1.376,
    clearcoat: 1.0,
    clearcoatRoughness: 0.014,
    transparent: true,
    depthWrite: false,
  });
  const sclUv = uv();
  const sclSample = texture(tex.eyeSclera, sclUv);
  // Crisp physical corneal window catchlight + Fresnel wet reflection over the transparent cornea!
  const vDir = positionViewDirection;
  const nEye = normalWorld;
  const halfKey = uKeyDir.add(vDir).normalize();
  const glintKey = pow(max(dot(nEye, halfKey), float(0.0)), float(480.0)).mul(3.4);
  const glintHalo = pow(max(dot(nEye, halfKey), float(0.0)), float(64.0)).mul(0.07);
  const fresnel = pow(float(1.0).sub(max(dot(nEye, vDir), float(0.0))), float(4.2)).mul(0.28);
  const glintSpec = vec3(1.0, 0.96, 0.90).mul(glintKey.add(glintHalo)).add(vec3(0.82, 0.88, 0.98).mul(fresnel));

  // Keep cornea clear (sclSample.a ~ 0) except where crisp specular catchlight or Fresnel sheen hits!
  const glintAlpha = clamp(glintKey.mul(0.85).add(fresnel.mul(0.45)), float(0.0), float(0.95));
  sclera.colorNode = sclSample.rgb;
  sclera.emissiveNode = glintSpec;
  sclera.opacityNode = max(sclSample.a, glintAlpha);

  // --- Built-in 3D Wet Lacrimal Fluid / Tear Meniscus (`lacrimal`) ---
  const lacrimal = new MeshPhysicalNodeMaterial({
    color: new Color('#e8b8b0'),
    roughness: 0.025,
    ior: 1.336,
    clearcoat: 1.0,
    clearcoatRoughness: 0.018,
    transparent: true,
    opacity: 0.32,
    depthWrite: false,
  });

  // --- MetaHuman-style Soft Eyelid Ambient Occlusion Shell (`eye_occ`) ---
  const eyeOcc = new MeshStandardNodeMaterial({
    roughness: 1.0,
    transparent: true,
    depthWrite: false,
  });
  // Softly darken upper edge of eyeball under the upper lid (eliminates doll-like staring sclera!)
  const occUv = uv();
  const upperShadow = smoothstep(float(0.35), float(0.96), occUv.y).mul(0.42);
  const cornerShadow = smoothstep(float(0.32), float(0.50), length(occUv.sub(vec2(0.5, 0.5)))).mul(0.24);
  eyeOcc.colorNode = color('#261510');
  eyeOcc.opacityNode = clamp(upperShadow.add(cornerShadow), float(0.0), float(0.52));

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
    roughness: 0.58,
    transparent: true,
    depthWrite: false,
    side: DoubleSide,
  });
  const browSample = texture(tex.eyebrows, uv());
  brows.colorNode = browSample.rgb.mul(uBrowCol);
  brows.opacityNode = clamp(browSample.a.mul(uBrowOpacity), float(0.0), float(0.95));

  const teeth = new MeshStandardNodeMaterial({ color: new Color('#c8beae'), roughness: 0.24 });
  const gums = new MeshStandardNodeMaterial({ color: new Color('#8c4944'), roughness: 0.34 });

  const applyLook = (look: V2CharacterLook): void => {
    uSkinTint.value.set(look.skinHex);
    uMelanin.value = look.melanin;
    uAge.value = look.ageFactor;
    uStubble.value = look.stubble ?? 0;
    uRosiness.value = look.rosiness ?? 0.4;
    uImperfection.value = look.imperfection ?? 0.25;
    uBrowOpacity.value = look.browOpacity ?? 0.95;
    uIrisOuter.value.set(look.irisOuterHex);
    uIrisInner.value.set(look.irisInnerHex);
    uBrowCol.value.set(look.browHex);
    uLashCol.value.set(look.lashHex);
  };

  return { face, back, iris, sclera, lacrimal, eyeOcc, lashes, brows, teeth, gums, applyLook };
}
