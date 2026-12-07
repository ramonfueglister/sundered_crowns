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
  Scene,
  SphereGeometry,
  SRGBColorSpace,
  Vector3,
  WebGPURenderer,
  type Material,
} from 'three/webgpu';
import { evaluateHead, type IctHeadPack } from './loader';
import { createV2MaterialRig, type V2CharacterLook, type V2MaterialRig, type V2TextureSet } from './materials_tsl';

export interface V2PortraitSpec {
  id: string;
  label: string;
  subtitle: string;
  idWeights: number[];
  expWeights: Record<string, number>;
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
  /** Eye gaze tracks slightly back toward the viewer for living eye contact. */
  gazeFollow?: number;
  look: V2CharacterLook;
}

/** Builds a procedural medieval candlelit + northern-window studio environment map for lifelike corneal & skin IBL. */
function createStudioEnv(renderer: WebGPURenderer): ReturnType<PMREMGenerator['fromScene']> {
  const envScene = new Scene();
  const dome = new Mesh(
    new SphereGeometry(10, 24, 16),
    new MeshBasicMaterial({ color: new Color('#1c1713'), side: BackSide }),
  );
  envScene.add(dome);

  const addPanel = (hex: string, intensity: number, pos: [number, number, number], scale: [number, number, number]) => {
    const c = new Color(hex).multiplyScalar(intensity);
    const m = new Mesh(new SphereGeometry(1, 12, 8), new MeshBasicMaterial({ color: c }));
    m.position.set(...pos);
    m.scale.set(...scale);
    envScene.add(m);
  };
  // Warm Rembrandt studio softbox (key upper-left -> crisp corneal window catchlight!)
  addPanel('#fff1df', 5.2, [-4.2, 3.6, 5.2], [1.9, 2.3, 0.4]);
  // Cool northern skylight fill (soft right fill)
  addPanel('#9eb8df', 1.45, [5.4, 2.2, 3.5], [3.2, 2.8, 0.6]);
  // Warm candlelit hall rim (back right -> glowing ear/cheek edge)
  addPanel('#ffcf96', 3.4, [3.6, 2.8, -5.0], [2.4, 2.0, 0.6]);
  // Subtle warm stone floor bounce
  addPanel('#543d2c', 0.9, [0, -5.5, 2.0], [5.0, 0.8, 5.0]);

  const pmrem = new PMREMGenerator(renderer);
  const rt = pmrem.fromScene(envScene, 0.04);
  pmrem.dispose();
  return rt;
}

export class PortraitStageV2 {
  readonly renderer: WebGPURenderer;
  readonly backendName: 'WebGPU' | 'WebGL2';
  readonly scene: Scene;
  readonly camera: PerspectiveCamera;
  readonly headGroup: Group;
  readonly pack: IctHeadPack;
  readonly rig: V2MaterialRig;
  readonly posBuf: Float32Array;
  readonly normBuf: Float32Array;
  readonly posAttr: BufferAttribute;
  readonly normAttr: BufferAttribute;
  readonly width: number;
  readonly height: number;
  readonly totalTris: number;
  private readonly envRT: ReturnType<PMREMGenerator['fromScene']>;

  private constructor(
    renderer: WebGPURenderer,
    pack: IctHeadPack,
    tex: V2TextureSet,
    width: number,
    height: number,
  ) {
    this.renderer = renderer;
    const isGpu = Boolean((renderer as unknown as { backend?: { isWebGPUBackend?: boolean } }).backend?.isWebGPUBackend);
    this.backendName = isGpu ? 'WebGPU' : 'WebGL2';
    this.pack = pack;
    this.width = width;
    this.height = height;

    this.scene = new Scene();
    this.envRT = createStudioEnv(renderer);
    this.scene.environment = this.envRT.texture;
    this.scene.environmentIntensity = 0.72;

    // 85mm equivalent telephoto portrait camera (zero wide-angle nose distortion!)
    this.camera = new PerspectiveCamera(17.5, width / height, 0.05, 6.0);
    this.camera.position.set(0, -0.006, 1.30);
    this.camera.lookAt(0, -0.012, 0.02);

    // Classic 3-point CK3 / Rembrandt studio lighting (soft wide studio softbox -> zero hard nose silhouette cutout!)
    const keyPos = new Vector3(-0.62, 0.88, 1.38);
    const rimPos = new Vector3(0.84, 0.65, -1.05);
    const key = new DirectionalLight('#ffebd4', 2.65);
    key.position.copy(keyPos);
    key.castShadow = false;
    this.scene.add(key);

    const fill = new DirectionalLight('#a2bee2', 0.64);
    fill.position.set(1.15, 0.18, 0.90);
    this.scene.add(fill);

    const rim = new DirectionalLight('#ffd29e', 1.38);
    rim.position.copy(rimPos);
    this.scene.add(rim);

    this.scene.add(new HemisphereLight('#e8d8c8', '#33241c', 0.34));
    this.scene.add(new AmbientLight('#2b211b', 0.12));

    this.rig = createV2MaterialRig(tex, keyPos, rimPos);
    this.posBuf = new Float32Array(pack.nv * 3);
    this.normBuf = new Float32Array(pack.nv * 3);
    this.posAttr = new BufferAttribute(this.posBuf, 3);
    this.normAttr = new BufferAttribute(this.normBuf, 3);
    const uvAttr = new BufferAttribute(pack.uv, 2);

    this.headGroup = new Group();
    this.scene.add(this.headGroup);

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
      geo.setAttribute('uv', uvAttr);
      geo.setIndex(new BufferAttribute(idx, 1));
      const mesh = new Mesh(geo, mat);
      mesh.renderOrder = order;
      mesh.castShadow = cast;
      mesh.receiveShadow = cast;
      mesh.frustumCulled = false;
      this.headGroup.add(mesh);
    }
    this.totalTris = Math.round(tris);
  }

  static async create(pack: IctHeadPack, tex: V2TextureSet, width = 360, height = 450): Promise<PortraitStageV2> {
    const renderer = new WebGPURenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(2);
    renderer.setSize(width, height, false);
    renderer.toneMapping = AgXToneMapping;
    renderer.toneMappingExposure = 1.02;
    renderer.outputColorSpace = SRGBColorSpace;
    renderer.shadowMap.enabled = false;
    await renderer.init();
    return new PortraitStageV2(renderer, pack, tex, width, height);
  }

  /** Evaluates the character's PCA identity + FACS expression + eye gaze and renders it onto a 2D target canvas. */
  async renderPortrait(spec: V2PortraitSpec, backdrop: HTMLImageElement | null): Promise<{ canvas: HTMLCanvasElement; evalMs: number; drawMs: number }> {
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
    const t1 = performance.now();

    await this.renderer.renderAsync(this.scene, this.camera);
    const t2 = performance.now();

    const out = document.createElement('canvas');
    out.width = this.width;
    out.height = this.height;
    out.id = spec.id;
    const ctx = out.getContext('2d')!;

    // Rich dark medieval court backdrop + soft depth-of-field studio vignette
    if (backdrop) {
      ctx.save();
      ctx.filter = 'blur(5px) brightness(0.76) contrast(1.06)';
      const scale = Math.max(this.width / backdrop.width, this.height / backdrop.height) * 1.12;
      const bw = backdrop.width * scale;
      const bh = backdrop.height * scale;
      ctx.drawImage(backdrop, (this.width - bw) * 0.5, (this.height - bh) * 0.45, bw, bh);
      ctx.restore();
    } else {
      ctx.fillStyle = '#14100d';
      ctx.fillRect(0, 0, this.width, this.height);
    }
    const vig = ctx.createRadialGradient(
      this.width * 0.48,
      this.height * 0.40,
      this.width * 0.14,
      this.width * 0.50,
      this.height * 0.50,
      this.height * 0.72,
    );
    vig.addColorStop(0, 'rgba(30, 22, 16, 0.05)');
    vig.addColorStop(1, 'rgba(8, 6, 5, 0.78)');
    ctx.fillStyle = vig;
    ctx.fillRect(0, 0, this.width, this.height);

    ctx.drawImage(this.renderer.domElement, 0, 0, this.width, this.height);
    return { canvas: out, evalMs: t1 - t0, drawMs: t2 - t1 };
  }
}
