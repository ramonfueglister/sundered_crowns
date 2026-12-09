// (V2 Gate 1) Isolated December-2026 Three.js WebGPU/TSL + AgX Portrait Stage for USC-ICT ICT-FaceKit.
// Uses native WebGPU where available with transparent WebGL2 fallback inside Three.js WebGPURenderer.
import {
  AgXToneMapping,
  AmbientLight,
  BackSide,
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  Group,
  HemisphereLight,
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  PMREMGenerator,
  Quaternion,
  Scene,
  SphereGeometry,
  SRGBColorSpace,
  Vector3,
  WebGPURenderer,
  type Material,
} from 'three/webgpu';
import {
  AO_NX,
  AO_NY,
  AO_NZ,
  buildContactAoGrid,
  buildScalpFollicleDensity,
  sampleAoGrid,
  type AoOccluderSource,
} from './contact_ao';
import { drawMedievalBackdrop, type V2BackdropBank, type V2BackdropTheme } from './backdrops_v2';
import { createDeepHairShadowRig, type DeepHairShadowRig } from './deep_hair_shadow';
import type { V2HairCardLook, V2HairCardSpec } from './hair_strands_tsl';
import {
  applyHeadwearAoToStrands,
  buildMorphedStrandGeometry,
  createHairStrandRig,
  type HairStrandPack,
  type HairStrandRig,
} from './hair_strands_tsl';
import { evaluateHead, type IctHeadPack } from './loader';
import { createV2MaterialRig, type V2CharacterLook, type V2MaterialRig, type V2TextureSet } from './materials_tsl';
import {
  buildWardrobePartGeometry,
  createWardrobeMaterialBank,
  type WardrobeMaterialBank,
  type WardrobePack,
} from './wardrobe_tsl';

export interface V2PortraitSpec {
  id: string;
  label: string;
  subtitle: string;
  idWeights: number[];
  expWeights: Record<string, number>;
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
  /** Natural contrapposto asymmetric shoulder tilt in degrees (breaks rigid level-mannequin shoulder line!). */
  shoulderTiltDeg?: number;
  /** Eye gaze tracks slightly back toward the viewer for living eye contact. */
  gazeFollow?: number;
  /** Contextual out-of-focus medieval architectural/sky backdrop theme (breaks single muddy-cave monotony!). */
  backdropTheme?: V2BackdropTheme;
  look: V2CharacterLook;
  /** Optional list of hair/beard card attachments (e.g. hairstyle + connected beard). */
  attachments?: V2HairCardSpec[];
  /** Optional wardrobe asset IDs (anatomical torso + medieval garment + crown/turban). */
  wardrobe?: string[];
}

/** Builds a dramatic medieval Rembrandt studio environment map for crisp corneal window glints & skin IBL. */
function createStudioEnv(renderer: WebGPURenderer): ReturnType<PMREMGenerator['fromScene']> {
  const envScene = new Scene();
  const dome = new Mesh(
    new SphereGeometry(10, 24, 16),
    new MeshBasicMaterial({ color: new Color('#110d0b'), side: BackSide }),
  );
  envScene.add(dome);

  const addPanel = (hex: string, intensity: number, pos: [number, number, number], scale: [number, number, number]) => {
    const c = new Color(hex).multiplyScalar(intensity);
    const m = new Mesh(new SphereGeometry(1, 12, 8), new MeshBasicMaterial({ color: c }));
    m.position.set(...pos);
    m.scale.set(...scale);
    envScene.add(m);
  };
  // Warm medieval leaded-window sunlight + cool north-sky shadow fill + golden torch rim (true Rembrandt/CK3 color contrast!)
  addPanel('#ffebd0', 7.4, [-4.2, 3.6, 4.6], [1.8, 2.3, 0.4]);
  addPanel('#88add4', 2.45, [5.4, 2.2, 3.4], [3.2, 2.8, 0.6]);
  addPanel('#ffc880', 4.2, [3.8, 2.8, -4.8], [2.2, 2.0, 0.5]);
  addPanel('#9eb8d4', 1.6, [-3.8, 2.4, -4.6], [2.0, 1.8, 0.5]);
  addPanel('#563a26', 0.85, [0, -5.5, 2.0], [4.5, 0.7, 4.5]);

  const pmrem = new PMREMGenerator(renderer);
  const rt = pmrem.fromScene(envScene, 0.035);
  pmrem.dispose();
  return rt;
}

export class PortraitStageV2 {
  readonly renderer: WebGPURenderer;
  readonly backendName: 'WebGPU' | 'WebGL2';
  readonly scene: Scene;
  readonly camera: PerspectiveCamera;
  readonly headGroup: Group;
  readonly headInner: Group;
  readonly attachGroup: Group;
  readonly headwearGroup: Group;
  readonly torsoGroup: Group;
  readonly torsoInner: Group;
  readonly pack: IctHeadPack;
  readonly hairPack: HairStrandPack | null;
  readonly wardrobePack: WardrobePack | null;
  readonly wardrobeMats: WardrobeMaterialBank | null;
  readonly strandRigs: HairStrandRig[];
  readonly rig: V2MaterialRig;
  readonly domShadow: DeepHairShadowRig;
  readonly posBuf: Float32Array;
  readonly normBuf: Float32Array;
  readonly aoBuf: Float32Array;
  readonly scalpBuf: Float32Array;
  readonly posAttr: BufferAttribute;
  readonly normAttr: BufferAttribute;
  readonly aoAttr: BufferAttribute;
  readonly scalpAttr: BufferAttribute;
  private readonly aoGrid: Float32Array;
  private readonly keyDirWorld: Vector3;
  readonly width: number;
  readonly height: number;
  readonly totalTris: number;
  private readonly envRT: ReturnType<PMREMGenerator['fromScene']>;

  private constructor(
    renderer: WebGPURenderer,
    pack: IctHeadPack,
    tex: V2TextureSet,
    hairPack: HairStrandPack | null,
    wardrobePack: WardrobePack | null,
    width: number,
    height: number,
  ) {
    this.renderer = renderer;
    const isGpu = Boolean(
      (renderer as unknown as { backend?: { isWebGPUBackend?: boolean } }).backend?.isWebGPUBackend,
    );
    this.backendName = isGpu ? 'WebGPU' : 'WebGL2';
    this.pack = pack;
    this.hairPack = hairPack;
    this.wardrobePack = wardrobePack;
    this.wardrobeMats = wardrobePack ? createWardrobeMaterialBank(wardrobePack.tex) : null;
    this.width = width;
    this.height = height;

    this.scene = new Scene();
    this.envRT = createStudioEnv(renderer);
    this.scene.environment = this.envRT.texture;
    this.scene.environmentIntensity = 0.34;

    // 85mm telephoto CK3 portrait framing showing full head, crown/turban & compact heroic medieval shoulders!
    this.camera = new PerspectiveCamera(20.5, width / height, 0.05, 6.0);
    this.camera.position.set(0, -0.044, 1.44);
    this.camera.lookAt(0, -0.048, 0.02);

    // Rembrandt / CK3 complementary lighting: warm golden key + deep painterly shadow side + dual silhouette hair rims!
    const keyPos = new Vector3(-0.98, 0.88, 1.06);
    const fillPos = new Vector3(1.26, 0.28, 0.82);
    const rimPos = new Vector3(0.94, 0.7, -1.08);
    this.keyDirWorld = keyPos.clone().normalize();
    const key = new DirectionalLight('#ffd8a8', 4.18);
    key.position.copy(keyPos);
    key.castShadow = false;
    this.scene.add(key);

    const fill = new DirectionalLight('#7fa4cc', 0.21);
    fill.position.copy(fillPos);
    this.scene.add(fill);

    const rim = new DirectionalLight('#ffd294', 2.45);
    rim.position.copy(rimPos);
    this.scene.add(rim);

    const kicker = new DirectionalLight('#adc4dc', 0.68);
    kicker.position.set(-0.96, 0.64, -1.06);
    this.scene.add(kicker);

    this.scene.add(new HemisphereLight('#b8cce0', '#26150d', 0.1));
    this.scene.add(new AmbientLight('#1c130e', 0.018));

    this.domShadow = createDeepHairShadowRig(this.keyDirWorld);
    this.rig = createV2MaterialRig(tex, keyPos, fillPos, rimPos, this.domShadow);
    this.strandRigs = [
      createHairStrandRig(keyPos, fillPos, rimPos, this.domShadow),
      createHairStrandRig(keyPos, fillPos, rimPos, this.domShadow),
      createHairStrandRig(keyPos, fillPos, rimPos, this.domShadow),
      createHairStrandRig(keyPos, fillPos, rimPos, this.domShadow),
    ];
    this.posBuf = new Float32Array(pack.nv * 3);
    this.normBuf = new Float32Array(pack.nv * 3);
    this.aoBuf = new Float32Array(pack.nv).fill(1.0);
    this.scalpBuf = new Float32Array(pack.nv);
    this.aoGrid = new Float32Array(AO_NX * AO_NY * AO_NZ);
    this.posAttr = new BufferAttribute(this.posBuf, 3);
    this.normAttr = new BufferAttribute(this.normBuf, 3);
    this.aoAttr = new BufferAttribute(this.aoBuf, 1);
    this.scalpAttr = new BufferAttribute(this.scalpBuf, 1);
    const uvAttr = new BufferAttribute(pack.uv, 2);

    // Neck-anchored contrapposto pivot (y = -0.138 m, z = -0.012 m) so head turns naturally over planted shoulders!
    const pivotY = -0.138;
    const pivotZ = -0.012;
    this.headGroup = new Group();
    this.headGroup.position.set(0, pivotY, pivotZ);
    this.headInner = new Group();
    this.headInner.position.set(0, -pivotY, -pivotZ);
    this.attachGroup = new Group();
    this.headwearGroup = new Group();
    this.headInner.add(this.attachGroup);
    this.headInner.add(this.headwearGroup);
    this.headGroup.add(this.headInner);
    this.scene.add(this.headGroup);

    this.torsoGroup = new Group();
    this.torsoGroup.position.set(0, pivotY, pivotZ);
    this.torsoInner = new Group();
    this.torsoInner.position.set(0, -pivotY, -pivotZ);
    this.torsoGroup.add(this.torsoInner);
    this.scene.add(this.torsoGroup);

    const submeshPlan: [string, Material, number, boolean][] = [
      ['face', this.rig.face, 0, true],
      ['back', this.rig.back, 0, true],
      ['teeth', this.rig.teeth, 0, false],
      ['gums', this.rig.gums, 0, false],
      ['iris_l', this.rig.iris, 0, false],
      ['iris_r', this.rig.iris, 0, false],
      ['sclera_l', this.rig.sclera, 1, false],
      ['sclera_r', this.rig.sclera, 1, false],
      ['lacrimal', this.rig.lacrimal, 2, false],
      ['eye_occ', this.rig.eyeOcc, 3, false],
      ['brows', this.rig.brows, 4, false],
      ['lashes', this.rig.lashes, 5, false],
    ];

    let tris = 0;
    for (const [name, mat, order, cast] of submeshPlan) {
      const idx = pack.submeshes.get(name);
      if (!idx || idx.length === 0) continue;
      tris += idx.length / 3;
      const geo = new BufferGeometry();
      geo.setAttribute('position', this.posAttr);
      geo.setAttribute('normal', this.normAttr);
      geo.setAttribute('aAttachAO', this.aoAttr);
      geo.setAttribute('aScalpDensity', this.scalpAttr);
      geo.setAttribute('uv', uvAttr);
      geo.setIndex(new BufferAttribute(idx, 1));
      const mesh = new Mesh(geo, mat);
      mesh.renderOrder = order;
      mesh.castShadow = cast;
      mesh.receiveShadow = cast;
      mesh.frustumCulled = false;
      this.headInner.add(mesh);
    }
    this.totalTris = Math.round(tris);
  }

  static async create(
    pack: IctHeadPack,
    tex: V2TextureSet,
    hairPack: HairStrandPack | null = null,
    wardrobePack: WardrobePack | null = null,
    width = 360,
    height = 450,
  ): Promise<PortraitStageV2> {
    const renderer = new WebGPURenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(2);
    renderer.setSize(width, height, false);
    renderer.toneMapping = AgXToneMapping;
    renderer.toneMappingExposure = 1.04;
    renderer.outputColorSpace = SRGBColorSpace;
    renderer.shadowMap.enabled = false;
    await renderer.init();
    return new PortraitStageV2(renderer, pack, tex, hairPack, wardrobePack, width, height);
  }

  private clearGroup(grp: Group): void {
    const disposed = new Set<BufferGeometry>();
    for (const child of [...grp.children]) {
      grp.remove(child);
      if (child instanceof Mesh && !disposed.has(child.geometry)) {
        disposed.add(child.geometry);
        child.geometry.dispose();
      }
    }
  }

  /** Evaluates PCA identity + FACS expression + artist two-pass Marschner hair/beard cards and renders onto 2D canvas. */
  async renderPortrait(
    spec: V2PortraitSpec,
    backdrop: HTMLImageElement | V2BackdropBank | null,
  ): Promise<{ canvas: HTMLCanvasElement; evalMs: number; drawMs: number; hairTris: number }> {
    const t0 = performance.now();
    const yawRad = (spec.yawDeg * Math.PI) / 180;
    const pitchRad = (spec.pitchDeg * Math.PI) / 180;
    const rollRad = (spec.rollDeg * Math.PI) / 180;
    const follow = spec.gazeFollow ?? 0.72;
    evaluateHead(
      this.pack,
      spec.idWeights,
      spec.expWeights,
      -yawRad * follow,
      -pitchRad * follow * 0.65,
      this.posBuf,
      this.normBuf,
    );
    this.posAttr.needsUpdate = true;
    this.normAttr.needsUpdate = true;
    this.rig.applyLook(spec.look);
    this.headGroup.rotation.set(pitchRad, yawRad, rollRad);
    // Natural contrapposto shoulder twist + asymmetric skeletal shoulder drop!
    const shoulderTiltRad = ((spec.shoulderTiltDeg ?? 0) * Math.PI) / 180;
    this.torsoGroup.rotation.set(pitchRad * 0.14, yawRad * 0.32, rollRad * 0.15 + shoulderTiltRad);

    this.clearGroup(this.attachGroup);
    this.clearGroup(this.headwearGroup);
    this.clearGroup(this.torsoInner);
    let hairTris = 0;
    const aoSources: AoOccluderSource[] = [];
    const headwearSources: AoOccluderSource[] = [];
    const hairGeos: BufferGeometry[] = [];
    const hairBindVis: Uint16Array[] = [];
    let primaryHairLook: V2HairCardLook | null = null;
    const headwearGeos: BufferGeometry[] = [];
    const strandCoreGeos: BufferGeometry[] = [];
    const garmentGeos: BufferGeometry[] = [];
    this.headGroup.updateMatrixWorld(true);
    const camLocal = this.headInner.worldToLocal(this.camera.position.clone());
    if (this.hairPack && spec.attachments) {
      let slotIdx = 0;
      for (const att of spec.attachments) {
        const asset = this.hairPack.assets.get(att.assetId);
        const rig = this.strandRigs[slotIdx];
        if (!asset || !rig) continue;
        rig.applyLook(att.look, camLocal);
        const built = buildMorphedStrandGeometry(asset, this.pack, this.posBuf, att.offsetM ?? [0, 0, 0]);
        if (asset.kind === 'hair' || asset.kind === 'beard') {
          aoSources.push({ pos: built.aoSamplePos, kind: asset.kind });
          strandCoreGeos.push(built.geometry);
        }
        if (asset.kind === 'hair') {
          hairGeos.push(built.geometry);
          hairBindVis.push(asset.bindVi);
          if (primaryHairLook === null) primaryHairLook = att.look;
        }
        const strandMesh = new Mesh(built.geometry, rig.coreMaterial);
        strandMesh.renderOrder = 8 + slotIdx * 2;
        strandMesh.frustumCulled = false;
        this.attachGroup.add(strandMesh);
        if (built.wispGeometry) {
          const wispMesh = new Mesh(built.wispGeometry, rig.wispMaterial);
          wispMesh.renderOrder = 9 + slotIdx * 2;
          wispMesh.frustumCulled = false;
          this.attachGroup.add(wispMesh);
        }
        hairTris += built.triCount;
        slotIdx++;
      }
    }
    if (this.wardrobePack && this.wardrobeMats && spec.wardrobe) {
      for (const wid of spec.wardrobe) {
        const wa = this.wardrobePack.assets.get(wid);
        if (!wa) continue;
        const target = wa.kind === 'headwear' ? this.headwearGroup : this.torsoInner;
        for (const part of wa.parts) {
          const geo = buildWardrobePartGeometry(part, this.pack, this.posBuf);
          if (wa.kind === 'headwear') {
            const hPos = geo.getAttribute('position').array as Float32Array;
            aoSources.push({ pos: hPos, kind: 'headwear' });
            headwearSources.push({ pos: hPos, kind: 'headwear' });
            headwearGeos.push(geo);
          } else if (wa.kind === 'garment') {
            garmentGeos.push(geo);
          }
          const mat = this.wardrobeMats.getMaterial(part.mat, part.tint, this.rig.back);
          const mesh = new Mesh(geo, mat);
          mesh.renderOrder = wa.kind === 'torso' ? 0 : wa.kind === 'garment' ? 2 : 16;
          mesh.frustumCulled = false;
          target.add(mesh);
          hairTris += Math.round(part.ni / 3);
        }
      }
    }
    this.headGroup.updateMatrixWorld(true);
    this.torsoGroup.updateMatrixWorld(true);
    // Smooth cervical-spine contrapposto twist on ICT lower neck/clavicle (y < -10.8 cm) so chest aligns 100% with torsoGroup!
    const isMaleTorso = Boolean(spec.wardrobe?.includes('torso_male'));
    const qRel = this.headGroup.quaternion.clone().invert().multiply(this.torsoGroup.quaternion);
    const qId = new Quaternion();
    const qTmp = new Quaternion();
    const vTmp = new Vector3();
    for (let i = 0; i < this.pack.nv; i++) {
      const i3 = i * 3;
      const xBaseCm = this.pack.basePos[i3]!;
      const yBaseCm = this.pack.basePos[i3 + 1]!;
      if (yBaseCm >= -9.5) continue;
      const tRaw = Math.min(1, Math.max(0, (-10.8 - yBaseCm) / 4.4));
      const w = tRaw * tRaw * (3 - 2 * tRaw);
      qTmp.copy(qId).slerp(qRel, w);
      // Tuck ICT's flared rear/lateral bust-pedestal wings (`back` submesh |x| > 5.2 cm, y < -9.6 cm) cleanly beneath CC0 shoulders!
      const latRaw = Math.min(1, Math.max(0, (Math.abs(xBaseCm) - 5.2) / 2.6));
      const yLatRaw = Math.min(1, Math.max(0, (-9.6 - yBaseCm) / 3.0));
      const latTuck = latRaw * latRaw * (3 - 2 * latRaw) * (yLatRaw * yLatRaw * (3 - 2 * yLatRaw));
      const botRaw = Math.min(1, Math.max(0, (-15.8 - yBaseCm) / 2.4));
      const botTuck = botRaw * botRaw * (3 - 2 * botRaw);
      // On covered-chest male characters, tuck ICT's +5.78 cm front bust-pedestal tongue (y < -12.6 cm) cleanly behind flat male sternum!
      const mfRaw = isMaleTorso ? Math.min(1, Math.max(0, (-12.6 - yBaseCm) / 1.6)) : 0;
      const mfTuck = mfRaw * mfRaw * (3 - 2 * mfRaw);
      const px = this.posBuf[i3]! * (1 - 0.36 * latTuck);
      const py = this.posBuf[i3 + 1]! - latTuck * 0.048 - botTuck * 0.014 - mfTuck * 0.018;
      const pz = this.posBuf[i3 + 2]! * (1 - 0.18 * latTuck) - botTuck * 0.012 - mfTuck * 0.038;
      vTmp.set(px, py + 0.138, pz + 0.012).applyQuaternion(qTmp);
      this.posBuf[i3] = vTmp.x;
      this.posBuf[i3 + 1] = vTmp.y - 0.138;
      this.posBuf[i3 + 2] = vTmp.z - 0.012;
      vTmp.set(this.normBuf[i3]!, this.normBuf[i3 + 1]!, this.normBuf[i3 + 2]!).applyQuaternion(qTmp);
      this.normBuf[i3] = vTmp.x;
      this.normBuf[i3 + 1] = vTmp.y;
      this.normBuf[i3 + 2] = vTmp.z;
    }
    this.posAttr.needsUpdate = true;
    this.normAttr.needsUpdate = true;

    const keyDirLocal = this.keyDirWorld
      .clone()
      .applyQuaternion(this.headGroup.quaternion.clone().invert())
      .normalize();
    buildScalpFollicleDensity(hairBindVis, this.posBuf, this.pack.basePos, this.aoGrid, this.scalpBuf);
    this.scalpAttr.needsUpdate = true;
    if (primaryHairLook !== null) {
      this.rig.setScalpHair(primaryHairLook.baseHex, primaryHairLook.greyRatio, 0.5);
    } else {
      this.rig.setScalpHair('#2a1810', 0, 0);
    }
    // 1) Crown/Turban -> Hair 3D contact shadow (eliminates floating crown over Matilda's white silver waves!)
    if (headwearSources.length > 0 && hairGeos.length > 0) {
      buildContactAoGrid(headwearSources, keyDirLocal, this.aoGrid);
      for (const hGeo of hairGeos) {
        applyHeadwearAoToStrands(hGeo, this.aoGrid);
      }
    }
    // 2) All Hair + Beard + Headwear -> Head Skin & Garment Collar 3D contact AO!
    this.aoBuf.fill(1.0);
    if (aoSources.length > 0) {
      buildContactAoGrid(aoSources, keyDirLocal, this.aoGrid);
      sampleAoGrid(this.posBuf, this.aoGrid, this.aoBuf, 0.34, 1, 0, false);
      for (const gGeo of garmentGeos) {
        const wAttr = gGeo.getAttribute('aWardAO') as BufferAttribute;
        const wCopy = new Float32Array(wAttr.array as Float32Array);
        sampleAoGrid(gGeo.getAttribute('position').array as Float32Array, this.aoGrid, wCopy, 0.72, 1, 0, true);
        gGeo.setAttribute('aWardAO', new BufferAttribute(wCopy, 1));
      }
    }
    this.aoAttr.needsUpdate = true;
    this.domShadow.syncFrame(this.headGroup, this.headInner, keyDirLocal, headwearGeos, strandCoreGeos);
    const t1 = performance.now();

    await this.domShadow.render(this.renderer, this.camera);
    await this.renderer.renderAsync(this.scene, this.camera);
    const t2 = performance.now();

    const out = document.createElement('canvas');
    out.width = this.width;
    out.height = this.height;
    out.id = spec.id;
    const ctx = out.getContext('2d')!;
    const theme = spec.backdropTheme ?? 'palace_lattice';
    const bgImg = backdrop && !(backdrop instanceof HTMLImageElement) ? (backdrop[theme] ?? null) : (backdrop ?? null);
    drawMedievalBackdrop(ctx, this.width, this.height, theme, bgImg);
    ctx.drawImage(this.renderer.domElement, 0, 0, this.width, this.height);
    return { canvas: out, evalMs: t1 - t0, drawMs: t2 - t1, hairTris };
  }
}
