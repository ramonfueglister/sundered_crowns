// (V2 Gate 3) December-2026 Three.js WebGPU / TSL PBR Wardrobe Renderer for CC0 Anatomical Shoulders,
// Medieval Garments (wool, velvet, brocade, linen, leather, ermine, riveted chainmail), Chased-Gold Crowns & Turbans.
import { gunzipSync } from 'fflate';
import {
  abs,
  attribute,
  cameraPosition,
  clamp,
  dot,
  float,
  mix,
  normalMap,
  normalWorld,
  normalize,
  positionWorld,
  pow,
  saturate,
  sin,
  smoothstep,
  texture,
  uniform,
  uv,
  vec2,
  vec3,
} from 'three/tsl';
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  MeshPhysicalNodeMaterial,
  RepeatWrapping,
  SRGBColorSpace,
  TextureLoader,
  type Material,
  type Texture,
} from 'three/webgpu';
import type { IctHeadPack } from './loader';

export interface WardrobePart {
  mat: string;
  tint: string;
  nv: number;
  ni: number;
  pos: Float32Array;
  norm: Float32Array;
  uv: Float32Array;
  ao: Float32Array;
  bindVi: Uint16Array;
  trackW: Float32Array;
  indices: Uint32Array;
}

export interface WardrobeAsset {
  id: string;
  kind: 'torso' | 'garment' | 'headwear';
  parts: WardrobePart[];
}

export interface WardrobeTexSet {
  woolA: Texture;
  woolN: Texture;
  woolArm: Texture;
  gambesonA: Texture;
  gambesonN: Texture;
  gambesonArm: Texture;
  velvetA: Texture;
  velvetN: Texture;
  velvetArm: Texture;
  linenA: Texture;
  linenN: Texture;
  linenArm: Texture;
  leatherA: Texture;
  leatherN: Texture;
  leatherArm: Texture;
  jacquardA: Texture;
  jacquardN: Texture;
  jacquardArm: Texture;
  brocadeA: Texture;
  brocadeN: Texture;
  goldA: Texture;
  goldN: Texture;
  chainmailA: Texture;
  chainmailN: Texture;
  ermineA: Texture;
  ermineN: Texture;
  sableA: Texture;
}

export interface WardrobePack {
  assets: Map<string, WardrobeAsset>;
  tex: WardrobeTexSet;
  bytesGz: number;
}

interface RawWardrobeHeader {
  magic: string;
  assets: {
    id: string;
    kind: 'torso' | 'garment' | 'headwear';
    parts: { mat: string; tint: string; nv: number; ni: number }[];
  }[];
}

function align4(n: number): number {
  return (n + 3) & ~3;
}

function loadTileTex(loader: TextureLoader, url: string, srgb: boolean): Promise<Texture> {
  const bust = typeof window !== 'undefined' ? window.location.search : '';
  return new Promise((resolve, reject) => {
    loader.load(
      `${url}${bust}`,
      (tex) => {
        tex.colorSpace = srgb ? SRGBColorSpace : '';
        tex.wrapS = RepeatWrapping;
        tex.wrapT = RepeatWrapping;
        tex.anisotropy = 8;
        resolve(tex);
      },
      undefined,
      reject,
    );
  });
}

/** Fetches `wardrobe_v2.bin.gz` + all calibrated CC0 PBR fabric/metal/chainmail/fur maps in parallel. */
export async function loadWardrobePack(
  binUrl = '/portrait_v2/wardrobe_v2.bin.gz',
  texBase = '/portrait_v2/wardrobe_tex',
): Promise<WardrobePack> {
  const bust = (typeof window !== 'undefined' && window.location.search) || '?v=88';
  const res = await fetch(`${binUrl}${bust}`);
  if (!res.ok) throw new Error(`portrait_v2: failed to fetch ${binUrl} (${res.status})`);
  const headerLen = Number(res.headers.get('content-length')) || 0;
  const bytes = new Uint8Array(await res.arrayBuffer());
  const isGz = bytes[0] === 0x1f && bytes[1] === 0x8b;
  const raw = isGz ? gunzipSync(bytes) : bytes;
  const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
  const magic = String.fromCharCode(raw[0]!, raw[1]!, raw[2]!, raw[3]!);
  if (magic !== 'WDR2') throw new Error(`portrait_v2: invalid wardrobe magic "${magic}"`);

  const hLen = view.getUint32(4, true);
  const header = JSON.parse(new TextDecoder().decode(raw.subarray(8, 8 + hLen))) as RawWardrobeHeader;
  let off = 8 + hLen;

  const assets = new Map<string, WardrobeAsset>();
  for (const am of header.assets) {
    const parts: WardrobePart[] = [];
    for (const pm of am.parts) {
      const nv = pm.nv;
      const ni = pm.ni;
      const pos = new Float32Array(raw.buffer, raw.byteOffset + off, nv * 3);
      off += align4(nv * 3 * 4);
      const norm = new Float32Array(raw.buffer, raw.byteOffset + off, nv * 3);
      off += align4(nv * 3 * 4);
      const uvArr = new Float32Array(raw.buffer, raw.byteOffset + off, nv * 2);
      off += align4(nv * 2 * 4);
      const ao = new Float32Array(raw.buffer, raw.byteOffset + off, nv);
      off += align4(nv * 4);
      const bindVi = new Uint16Array(raw.buffer, raw.byteOffset + off, nv);
      off += align4(nv * 2);
      const trackW = new Float32Array(raw.buffer, raw.byteOffset + off, nv);
      off += align4(nv * 4);
      const indices = new Uint32Array(raw.buffer, raw.byteOffset + off, ni);
      off += align4(ni * 4);
      parts.push({ mat: pm.mat, tint: pm.tint, nv, ni, pos, norm, uv: uvArr, ao, bindVi, trackW, indices });
    }
    assets.set(am.id, { id: am.id, kind: am.kind, parts });
  }

  const loader = new TextureLoader();
  const [
    woolA,
    woolN,
    woolArm,
    gambesonA,
    gambesonN,
    gambesonArm,
    velvetA,
    velvetN,
    velvetArm,
    linenA,
    linenN,
    linenArm,
    leatherA,
    leatherN,
    leatherArm,
    jacquardA,
    jacquardN,
    jacquardArm,
    brocadeA,
    brocadeN,
    goldA,
    goldN,
    chainmailA,
    chainmailN,
    ermineA,
    ermineN,
    sableA,
  ] = await Promise.all([
    loadTileTex(loader, `${texBase}/wool_a.webp`, true),
    loadTileTex(loader, `${texBase}/wool_n.webp`, false),
    loadTileTex(loader, `${texBase}/wool_arm.webp`, false),
    loadTileTex(loader, `${texBase}/gambeson_a.webp`, true),
    loadTileTex(loader, `${texBase}/gambeson_n.webp`, false),
    loadTileTex(loader, `${texBase}/gambeson_arm.webp`, false),
    loadTileTex(loader, `${texBase}/velvet_a.webp`, true),
    loadTileTex(loader, `${texBase}/velvet_n.webp`, false),
    loadTileTex(loader, `${texBase}/velvet_arm.webp`, false),
    loadTileTex(loader, `${texBase}/linen_a.webp`, true),
    loadTileTex(loader, `${texBase}/linen_n.webp`, false),
    loadTileTex(loader, `${texBase}/linen_arm.webp`, false),
    loadTileTex(loader, `${texBase}/leather_a.webp`, true),
    loadTileTex(loader, `${texBase}/leather_n.webp`, false),
    loadTileTex(loader, `${texBase}/leather_arm.webp`, false),
    loadTileTex(loader, `${texBase}/jacquard_a.webp`, true),
    loadTileTex(loader, `${texBase}/jacquard_n.webp`, false),
    loadTileTex(loader, `${texBase}/jacquard_arm.webp`, false),
    loadTileTex(loader, `${texBase}/brocade_a.webp`, false),
    loadTileTex(loader, `${texBase}/brocade_n.webp`, false),
    loadTileTex(loader, `${texBase}/gold_a.webp`, true),
    loadTileTex(loader, `${texBase}/gold_n.webp`, false),
    loadTileTex(loader, `${texBase}/chainmail_a.webp`, false),
    loadTileTex(loader, `${texBase}/chainmail_n.webp`, false),
    loadTileTex(loader, `${texBase}/ermine_a.webp`, true),
    loadTileTex(loader, `${texBase}/ermine_n.webp`, false),
    loadTileTex(loader, `${texBase}/sable_a.webp`, true),
  ]);

  return {
    assets,
    tex: {
      woolA,
      woolN,
      woolArm,
      gambesonA,
      gambesonN,
      gambesonArm,
      velvetA,
      velvetN,
      velvetArm,
      linenA,
      linenN,
      linenArm,
      leatherA,
      leatherN,
      leatherArm,
      jacquardA,
      jacquardN,
      jacquardArm,
      brocadeA,
      brocadeN,
      goldA,
      goldN,
      chainmailA,
      chainmailN,
      ermineA,
      ermineN,
      sableA,
    },
    bytesGz: isGz ? bytes.byteLength : headerLen || raw.byteLength,
  };
}

/** Builds a morphed BufferGeometry (in meters) for one wardrobe part, tracking head morphs smoothly for crowns/turbans! */
export function buildWardrobePartGeometry(
  part: WardrobePart,
  pack: IctHeadPack,
  morphedHeadPosM: Float32Array,
): BufferGeometry {
  const nv = part.nv;
  const pos = new Float32Array(nv * 3);
  const headBaseCm = pack.basePos;
  for (let i = 0; i < nv; i++) {
    const p3 = i * 3;
    const tw = part.trackW[i]!;
    if (tw > 0) {
      const vi = part.bindVi[i]! * 3;
      const dx = morphedHeadPosM[vi]! - headBaseCm[vi]! * 0.01;
      const dy = morphedHeadPosM[vi + 1]! - headBaseCm[vi + 1]! * 0.01;
      const dz = morphedHeadPosM[vi + 2]! - headBaseCm[vi + 2]! * 0.01;
      pos[p3] = part.pos[p3]! * 0.01 + dx * tw;
      pos[p3 + 1] = part.pos[p3 + 1]! * 0.01 + dy * tw;
      pos[p3 + 2] = part.pos[p3 + 2]! * 0.01 + dz * tw;
    } else {
      pos[p3] = part.pos[p3]! * 0.01;
      pos[p3 + 1] = part.pos[p3 + 1]! * 0.01;
      pos[p3 + 2] = part.pos[p3 + 2]! * 0.01;
    }
  }
  const geo = new BufferGeometry();
  geo.setAttribute('position', new BufferAttribute(pos, 3));
  geo.setAttribute('normal', new BufferAttribute(part.norm, 3));
  geo.setAttribute('uv', new BufferAttribute(part.uv, 2));
  geo.setAttribute('aWardAO', new BufferAttribute(part.ao, 1));
  geo.setAttribute('aAttachAO', new BufferAttribute(part.ao, 1));
  geo.setIndex(new BufferAttribute(part.indices, 1));
  return geo;
}

export interface WardrobeMaterialBank {
  getMaterial: (matId: string, tintHex: string, skinFallback: Material) => Material;
}

/** Caches reusable WebGPU/TSL PBR materials for medieval fabrics, brocade, chainmail, chased gold & gemstones! */
export function createWardrobeMaterialBank(tex: WardrobeTexSet): WardrobeMaterialBank {
  const cache = new Map<string, Material>();

  function buildFabric(
    alb: Texture,
    nrm: Texture,
    arm: Texture,
    tintHex: string,
    sheen: number,
    sheenRough: number,
    roughAdd: number,
    nrmStr: number,
  ): MeshPhysicalNodeMaterial {
    const c = new Color(tintHex);
    const m = new MeshPhysicalNodeMaterial({
      side: DoubleSide,
      metalness: 0.0,
      sheen,
      sheenRoughness: sheenRough,
      sheenColor: c.clone().lerp(new Color('#fff0dc'), 0.45),
    });
    const u = uv();
    const wardAO = pow(clamp(attribute('aWardAO', 'float'), float(0.24), float(1.0)), float(1.24));
    const aSample = texture(alb, u);
    const armSample = texture(arm, u);
    const uTint = uniform(c);
    m.colorNode = aSample.rgb
      .mul(uTint)
      .mul(mix(float(1.0), armSample.r, float(0.76)))
      .mul(wardAO);
    m.roughnessNode = clamp(armSample.g.add(roughAdd), float(0.38), float(0.95));
    m.normalNode = normalMap(texture(nrm, u), vec2(nrmStr, nrmStr));
    return m;
  }

  function buildMaterial(matId: string, tintHex: string): Material {
    if (matId === 'wool') return buildFabric(tex.woolA, tex.woolN, tex.woolArm, tintHex, 0.56, 0.68, 0.1, 1.75);
    if (matId === 'gambeson')
      return buildFabric(tex.gambesonA, tex.gambesonN, tex.gambesonArm, tintHex, 0.34, 0.78, 0.14, 1.85);
    if (matId === 'velvet')
      return buildFabric(tex.velvetA, tex.velvetN, tex.velvetArm, tintHex, 0.66, 0.52, 0.08, 1.48);
    if (matId === 'linen') return buildFabric(tex.linenA, tex.linenN, tex.linenArm, tintHex, 0.3, 0.76, 0.12, 1.82);
    if (matId === 'jacquard')
      return buildFabric(tex.jacquardA, tex.jacquardN, tex.jacquardArm, tintHex, 0.62, 0.48, 0.04, 1.65);
    if (matId === 'leather')
      return buildFabric(tex.leatherA, tex.leatherN, tex.leatherArm, tintHex, 0.14, 0.72, -0.06, 1.35);

    if (matId === 'brocade') {
      const c = new Color(tintHex);
      const m = new MeshPhysicalNodeMaterial({
        side: DoubleSide,
        sheen: 0.48,
        sheenRoughness: 0.44,
        sheenColor: new Color('#ffe6b0'),
      });
      const u = uv();
      const wardAO = pow(clamp(attribute('aWardAO', 'float'), float(0.32), float(1.0)), float(1.22));
      const b = texture(tex.brocadeA, u);
      const goldM = b.a;
      const clothCol = uniform(c).mul(b.r.mul(1.2));
      const goldCol = vec3(0.92, 0.7, 0.26).mul(b.g.mul(1.3));
      m.colorNode = mix(clothCol, goldCol, goldM).mul(wardAO);
      m.metalnessNode = goldM.mul(0.9);
      m.roughnessNode = mix(float(0.72), float(0.22), goldM);
      m.normalNode = normalMap(texture(tex.brocadeN, u), vec2(1.42, 1.42));
      return m;
    }

    if (matId === 'chainmail') {
      const m = new MeshPhysicalNodeMaterial({ side: DoubleSide });
      const u = uv();
      const wardAO = clamp(attribute('aWardAO', 'float'), float(0.4), float(1.0));
      const cm = texture(tex.chainmailA, u);
      const ringM = cm.a;
      m.colorNode = cm.rgb.mul(uniform(new Color(tintHex))).mul(wardAO);
      m.metalnessNode = ringM.mul(0.88);
      m.roughnessNode = mix(float(0.86), float(0.32), ringM);
      m.normalNode = normalMap(texture(tex.chainmailN, u), vec2(1.35, 1.35));
      return m;
    }

    if (matId === 'gold') {
      // Chased medieval goldsmithing with antique niello crevice darkening & mirror-burnished high reliefs!
      const m = new MeshPhysicalNodeMaterial({ side: DoubleSide, metalness: 0.95 });
      const u = uv();
      const wardAO = clamp(attribute('aWardAO', 'float'), float(0.35), float(1.0));
      const gTex = texture(tex.goldA, u);
      const cav = clamp(gTex.r.mul(1.28), float(0.22), float(1.0));
      const niello = pow(cav, float(1.65)).mul(wardAO);
      m.colorNode = gTex.rgb.mul(uniform(new Color(tintHex))).mul(float(0.24).add(niello.mul(0.92)));
      m.roughnessNode = mix(float(0.58), float(0.16), niello);
      m.normalNode = normalMap(texture(tex.goldN, u), vec2(1.25, 1.25));
      return m;
    }

    if (matId === 'fur_sable' || matId === 'fur_ermine') {
      // Fluffy alpha-cutout guard-hair tuft cards breaking up fur collar silhouettes into individual pelt hairs!
      const isSable = matId === 'fur_sable';
      const m = new MeshPhysicalNodeMaterial({
        side: DoubleSide,
        metalness: 0.0,
        roughness: isSable ? 0.7 : 0.8,
        sheen: 1.0,
        sheenRoughness: 0.42,
        sheenColor: new Color(isSable ? '#e8bc8e' : '#fff8ee'),
        alphaTest: 0.28,
      });
      const u = uv();
      const wardAO = clamp(attribute('aWardAO', 'float'), float(0.32), float(1.0));
      // Multi-frequency tapered guard-hair clump alpha: dense at root (u.y=0), splitting into fine individual hairs at tip (u.y=1)!
      const s1 = sin(u.x.mul(135.0)).mul(0.5).add(0.5);
      const s2 = sin(u.x.mul(290.0).add(1.7)).mul(0.5).add(0.5);
      const s3 = sin(u.x.mul(72.0).sub(0.8)).mul(0.5).add(0.5);
      const hairComb = s1.mul(0.46).add(s2.mul(0.34)).add(s3.mul(0.2));
      const sideMask = smoothstep(float(0.0), float(0.24), abs(u.x.mul(2.85).mod(1.0).sub(0.5)).negate().add(0.5));
      const tipFade = float(1.0).sub(pow(clamp(u.y, float(0.0), float(1.0)), float(1.35)).mul(0.86));
      m.opacityNode = hairComb
        .mul(tipFade)
        .mul(float(0.55).add(sideMask.mul(0.85)))
        .mul(1.55);

      const peltCol = texture(isSable ? tex.sableA : tex.ermineA, vec2(u.x.mul(1.8), u.y.mul(0.9))).rgb;
      const rootToTip = mix(float(0.68), float(1.02), smoothstep(float(0.05), float(0.88), u.y));
      m.colorNode = peltCol
        .mul(uniform(new Color(tintHex)))
        .mul(rootToTip)
        .mul(wardAO);
      return m;
    }

    if (matId === 'ermine' || matId === 'sable') {
      const isSable = matId === 'sable';
      const m = new MeshPhysicalNodeMaterial({
        side: DoubleSide,
        metalness: 0.0,
        roughness: isSable ? 0.76 : 0.86,
        sheen: 0.94,
        sheenRoughness: isSable ? 0.48 : 0.6,
        sheenColor: new Color(isSable ? '#d8a87c' : '#fff6ea'),
      });
      const u = uv();
      const wardAO = clamp(attribute('aWardAO', 'float'), float(0.38), float(1.0));
      m.colorNode = texture(isSable ? tex.sableA : tex.ermineA, u)
        .rgb.mul(uniform(new Color(tintHex)))
        .mul(wardAO);
      m.normalNode = normalMap(texture(tex.ermineN, u), vec2(1.55, 1.55));
      return m;
    }

    // Translucent internally-glowing cabochon gemstones (Ruby / Emerald / Sapphire) with opposite-side refraction caustic!
    const gemCol = new Color(tintHex);
    const m = new MeshPhysicalNodeMaterial({
      metalness: 0.04,
      roughness: 0.025,
      ior: 1.77,
      clearcoat: 1.0,
      clearcoatRoughness: 0.012,
      side: DoubleSide,
    });
    const V = normalize(cameraPosition.sub(positionWorld));
    const N = normalize(normalWorld);
    const ndv = saturate(dot(N, V));
    const uGem = uniform(gemCol);
    // Deep velvet jewel rim + rich translucent heart
    m.colorNode = uGem.mul(float(0.22).add(pow(ndv, float(1.3)).mul(0.85)));
    // Internal cabochon caustic crescent on the lower/opposite hemisphere opposite the key light!
    const caustic = pow(saturate(dot(N, vec3(0.42, -0.58, 0.69))), float(2.4)).mul(ndv);
    const glowTint = vec3(gemCol.r * 1.55, gemCol.g * 1.25, gemCol.b * 1.2);
    m.emissiveNode = glowTint.mul(caustic).mul(1.15);
    return m;
  }

  return {
    getMaterial(matId: string, tintHex: string, skinFallback: Material): Material {
      if (matId === 'skin') return skinFallback;
      const key = `${matId}|${tintHex}`;
      let mat = cache.get(key);
      if (!mat) {
        mat = buildMaterial(matId, tintHex);
        cache.set(key, mat);
      }
      return mat;
    },
  };
}
