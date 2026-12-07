// The materials of a portrait, as Apoleia's bridge set them in Godot (sim/godot/src/portrait.rs): which surface is
// skin, eye, hair card, painted cap, brow or cloth is read from the name of its image, as there.
import {
  CustomBlending, DoubleSide, FrontSide, LessDepth, LessEqualDepth, MeshPhysicalMaterial, OneFactor, OneMinusSrcAlphaFactor,
  ShaderChunk, SrcAlphaFactor, type Texture, Vector2, Vector3,
} from 'three';
import { capLook, clothLook, eyeLook, figuredLook, hairLook, ior, swap, wrapped } from './look_shaders';
import { APOLEIA, type StageProfile } from './profile';
import type { PortraitSurface } from './wire';

/** What kind of surface an image belongs to, in the order Apoleia's bridge asks. */
export type SurfaceKind = 'plain' | 'cloth' | 'cap' | 'eyeball' | 'brow' | 'cards' | 'rope' | 'fleece' | 'skin';

export function surfaceKind(s: PortraitSurface): SurfaceKind {
  const path = s.tex;
  if (!path || path.includes('/jewel_')) return 'plain';
  if (path.includes('/cloth_')) return 'cloth';
  if (path.includes('_cap.')) return 'cap';
  if (path.includes('_rope.') || path.includes('_locks.') || path.includes('_body.')) return 'rope';
  if (path.includes('_fleece.')) return 'fleece';
  if (path.includes('/eyeball')) return 'eyeball';
  if ((s.double && path.includes('/eye')) || path.includes('/Eye')) return 'brow';
  if (s.double) return 'cards';
  return 'skin';
}

/** The order in which the blended surfaces are drawn over the solid ones. */
export function drawOrder(s: PortraitSurface): number {
  return { plain: 0, skin: 0, eyeball: 0, cloth: 0, rope: 0, fleece: 0, cap: 1, cards: 2, brow: 3 }[surfaceKind(s)];
}

/** The normal map of a surface: the one it names (skin with age wrinkles), else the one beside its image (name_n). */
export function normalMapOf(s: PortraitSurface, images: Set<string>): string {
  if (!s.tex) return '';
  if (s.nmap) return s.nmap;
  const dot = s.tex.lastIndexOf('.');
  const beside = `${s.tex.slice(0, dot)}_n${s.tex.slice(dot)}`;
  return images.has(beside) ? beside : '';
}

/** Blended over what is behind it while keeping output alpha monotonic. */
function blended(m: MeshPhysicalMaterial): void {
  m.transparent = true; m.depthWrite = false;
  m.blending = CustomBlending;
  m.blendSrc = SrcAlphaFactor; m.blendDst = OneMinusSrcAlphaFactor;
  m.blendSrcAlpha = OneFactor; m.blendDstAlpha = OneMinusSrcAlphaFactor;
}

const CARD_OPAQUE = 0.99;
export const LOCK_OPAQUE = 0.5;
export const CARD_CORE_OPAQUE = 0.78;
const f = (v: number): string => v.toFixed(3);
const DIR_LIGHT = 'getDirectionalLightInfo( directionalLight, directLight );';
const DIR_SHADOW = 'directLight.color *= ( directLight.visible && receiveShadow ) ? getShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity, directionalLightShadow.shadowBias, directionalLightShadow.shadowRadius, vDirectionalShadowCoord[ i ] ) : 1.0;';

/** Shadow-excluded highlight with crimson subsurface scatter bleed on skin, tracking true key-disc shadow visibility. */
function hidden(bleed: readonly [number, number, number]): string {
  return swap(swap(ShaderChunk.lights_fragment_begin, DIR_LIGHT, `${DIR_LIGHT} skinGloss = vec3( 1.0 );`),
    DIR_SHADOW, `skinLit = ${DIR_SHADOW.slice('directLight.color *= '.length)}
		{
			float skinSeen = saturate( 1.0 - ( 1.0 - skinLit ) / max( directionalLightShadow.shadowIntensity, 1e-4 ) );
			skinKeySeenSum += skinSeen;
			skinKeyCount += 1.0;
			vec3 skinShare = directionalLightShadow.shadowIntensity * skinSeen + ( 1.0 - directionalLightShadow.shadowIntensity ) * mix( vec3( ${bleed.map(f).join(', ')} ), vec3( 1.0 ), skinSeen );
			directLight.color *= skinShare;
			skinGloss = skinSeen / max( skinShare, vec3( 1e-4 ) );
		}`);
}

const NOISE = `
varying vec3 vSkinP;
float skinHash( vec3 p ) { p = fract( p * 0.3183099 + 0.1 ); p *= 17.0; return fract( p.x * p.y * p.z * ( p.x + p.y + p.z ) ); }
float skinNoise( vec3 x ) { vec3 i = floor( x ); vec3 f = fract( x ); f = f * f * ( 3.0 - 2.0 * f );
  return mix( mix( mix( skinHash( i ), skinHash( i + vec3( 1, 0, 0 ) ), f.x ), mix( skinHash( i + vec3( 0, 1, 0 ) ), skinHash( i + vec3( 1, 1, 0 ) ), f.x ), f.y ),
    mix( mix( skinHash( i + vec3( 0, 0, 1 ) ), skinHash( i + vec3( 1, 0, 1 ) ), f.x ), mix( skinHash( i + vec3( 0, 1, 1 ) ), skinHash( i + vec3( 1, 1, 1 ) ), f.x ), f.y ), f.z ); }`;

/** Skin of a profile: wrap diffuse, crimson bleed, 3-scale dermal relief, anatomical lip/nose micro-roughness,
 *  per-person seed-driven freckles/moles/age micro-wrinkles (1356 only), blotch & fuzz. */
function skinLook(m: MeshPhysicalMaterial, p: StageProfile, k: NonNullable<StageProfile['skin']>, tone: number, young = 0, seed = 0, ageTier = 0): void {
  const fine = 1 + (k.child - 1) * Math.min(1, Math.max(0, young));
  m.roughness = k.rough; m.ior = ior(k.specular); m.normalScale.set(k.pores * fine, k.pores * fine);
  const fu = Math.min(1, Math.max(0, (tone - 0.05) / (0.30 - 0.05))), down = 0.2 + 0.8 * fu * fu * (3 - 2 * fu);
  if (k.fuzz > 0) { m.sheen = k.fuzz * down; m.sheenRoughness = 0.6; m.sheenColor.setRGB(1, 0.86, 0.78); }
  const gleam = fu * fu * (3 - 2 * fu);
  m.specularIntensity = 0.5 + 0.5 * gleam;
  m.specularColor.setRGB(1, 0.72 + 0.28 * gleam, 0.55 + 0.45 * gleam);
  const lights = wrapped(`vec3( ${k.wrap.map(f).join(', ')} )`, true), loop = hidden(k.bleed);
  const t = Math.min(1, Math.max(0, (tone - 0.12) / (0.45 - 0.12))), share = t * t * (3 - 2 * t);
  const tint = new Vector3(...k.tint.map(c => 1 + (c - 1) * share));
  const keyDir = new Vector3(...p.lights.key.from).normalize();
  m.onBeforeCompile = shader => {
    shader.uniforms.skinTint = { value: tint };
    shader.uniforms.skinFine = { value: fine };
    shader.uniforms.skinKeyDir = { value: keyDir };
    shader.uniforms.skinToneU = { value: tone };
    shader.uniforms.skinSeed = { value: seed };
    shader.uniforms.skinAge = { value: ageTier };
    shader.uniforms.skinYoung = { value: Math.min(1, Math.max(0, young)) };
    shader.vertexShader = swap(swap(shader.vertexShader, '#include <common>', '#include <common>\nvarying vec3 vSkinP;'),
      '#include <begin_vertex>', '#include <begin_vertex>\nvSkinP = position;');
    let code = swap(shader.fragmentShader, '#include <lights_physical_pars_fragment>', lights);
    code = swap(code, '#include <lights_fragment_begin>', loop);
    code = swap(code, '#include <common>', `#include <common>${NOISE}\nuniform vec3 skinTint;\nuniform float skinFine;\nuniform vec3 skinKeyDir;\nuniform float skinToneU;\nuniform float skinSeed;\nuniform float skinAge;\nuniform float skinYoung;\nvec3 skinGloss = vec3( 1.0 );\nfloat skinLit = 1.0;\nfloat skinKeySeenSum = 0.0;\nfloat skinKeyCount = 0.0;\nfloat skinOil = 1.0;\nfloat skinAnatWet = 0.0;`);
    code = swap(code, '#include <map_fragment>', `#include <map_fragment>
#ifdef USE_MAP
  skinAnatWet = clamp( 1.0 - sampledDiffuseColor.a, 0.0, 1.0 );
  diffuseColor.a = 1.0;
#endif`);
    if (k.relief > 0 || k.oil > 0) code = swap(code, '#include <normal_fragment_maps>', `#include <normal_fragment_maps>
{
  float skinH = ${f(k.relief)} * skinFine * ( skinNoise( vSkinP * 24.0 ) * 0.52 + skinNoise( vSkinP * 51.0 ) * 0.32 + skinNoise( vSkinP * 115.0 ) * 0.16 );
  // Subtle vertical vermilion lip micro-creases on lips only (skinAnatWet > 0.55)
  float lipCrease = smoothstep( 0.55, 0.88, skinAnatWet ) * sin( vSkinP.x * 165.0 + skinNoise( vSkinP * 40.0 ) * 4.5 ) * 0.00055;
  // Per-person age micro-wrinkles: gentle forehead lines & outer-eye crow's feet scaled by skinAge & skinSeed
  float ageW = skinAge * ( 0.65 + 0.70 * fract( skinSeed * 19.37 ) );
  float browW = smoothstep( 7.28, 7.45, vSkinP.y ) * smoothstep( 7.92, 7.65, vSkinP.y ) * smoothstep( 0.65, 0.12, abs( vSkinP.x ) ) * smoothstep( 0.7, 1.2, vSkinP.z );
  float crowW = smoothstep( 0.40, 0.58, abs( vSkinP.x ) ) * smoothstep( 0.82, 0.62, abs( vSkinP.x ) ) * smoothstep( 0.22, 0.03, abs( vSkinP.y - 7.12 ) ) * smoothstep( 0.55, 1.05, vSkinP.z );
  float wrk = ageW * ( browW * sin( vSkinP.y * 58.0 + skinSeed * 12.0 + sin( vSkinP.x * 7.0 ) * 0.8 ) * 0.0011 + crowW * sin( ( vSkinP.y - 7.12 ) * 72.0 - abs( vSkinP.x ) * 22.0 ) * 0.00095 );
  skinH += lipCrease + wrk;
  vec3 skinDx = dFdx( - vViewPosition ), skinDy = dFdy( - vViewPosition );
  vec3 skinR1 = cross( skinDy, normal ), skinR2 = cross( normal, skinDx );
  float skinDet = dot( skinDx, skinR1 );
  vec3 skinGrad = sign( skinDet ) * ( dFdx( skinH ) * skinR1 + dFdy( skinH ) * skinR2 );
  normal = normalize( abs( skinDet ) * normal - skinGrad );
  skinOil = 1.0 + ${f(k.oil)} * ( skinNoise( vSkinP * 9.0 ) * 0.5 + skinNoise( vSkinP * 33.0 ) * 0.5 - 0.5 ) * 2.0;
}`);
    code = swap(code, '#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
// Living anatomical sebum roughness variation: sleeker on nose ridge, cheekbone apex, brow arch & moist lips;
// slightly drier on temples and lower jaw so faces catch natural CK3 micro-pore sheen instead of chalky clay.
float skinLipWet = smoothstep( 0.55, 0.90, skinAnatWet );
float skinZoneOil = smoothstep( 0.08, 0.52, skinAnatWet );
roughnessFactor *= mix( 1.02, 0.88, skinZoneOil ) * mix( 1.0, 0.84, skinLipWet );`);
    code = swap(code, '#include <lights_fragment_end>', `#include <lights_fragment_end>
{
  float skVis = skinKeyCount > 0.5 ? skinKeySeenSum / skinKeyCount : 1.0;
  vec3 skL = normalize( ( viewMatrix * vec4( skinKeyDir, 0.0 ) ).xyz );
  vec3 skV = normalize( vViewPosition );
  float skNdl = dot( normal, skL );
  float skTerm = smoothstep( -0.20, 0.08, skNdl ) * ( 1.0 - smoothstep( 0.06, 0.40, skNdl ) );
  float skCurv = clamp( length( fwidth( normal ) ) / max( length( fwidth( vViewPosition ) ), 1e-4 ) * 0.035, 0.35, 1.55 );
  float skMel = smoothstep( 0.06, 0.32, skinToneU );
  reflectedLight.directDiffuse += diffuseColor.rgb * vec3( 0.20, 0.044, 0.014 ) * skTerm * skCurv * skMel * ( 1.0 - 0.85 * skinAnatWet ) * ( 0.22 + 0.78 * skVis );
  float skLipLit = smoothstep( 0.65, 0.92, skinAnatWet ) * smoothstep( 0.12, 0.45, skNdl ) * skVis;
  reflectedLight.directDiffuse += diffuseColor.rgb * vec3( 0.14, 0.10, 0.09 ) * skLipLit;
  vec3 skH = normalize( skL + skV );
  float skNdh = max( dot( normal, skH ), 0.0 );
  float skFre = pow( 1.0 - max( dot( normal, skV ), 0.0 ), 4.0 );
  float skSebum = 0.78 + 0.44 * smoothstep( 0.14, 0.56, skinAnatWet );
  float skTight = pow( skNdh, 118.0 ) * ( 0.072 + 0.064 * skFre ) * saturate( skNdl * 2.5 ) * skVis * skSebum;
  float skBroad = pow( skNdh, 32.0 ) * ( 0.008 + 0.012 * skFre ) * saturate( skNdl * 2.0 ) * skVis * skSebum;
  reflectedLight.directSpecular += vec3( 1.0, 0.94, 0.88 ) * ( skTight + skBroad ) * skinOil * ( 1.0 + 0.30 * smoothstep( 0.55, 0.90, skinAnatWet ) ) * ( 0.35 + 0.65 * skMel );
}`);
    shader.fragmentShader = swap(code, '#include <color_fragment>', `#include <color_fragment>
float skinA = skinNoise( vSkinP * 7.0 ) * 0.6 + skinNoise( vSkinP * 15.0 ) * 0.4 - 0.5;
float skinB = skinNoise( vSkinP * 60.0 ) * 0.5 + skinNoise( vSkinP * 130.0 ) * 0.5 - 0.5;
diffuseColor.rgb *= vec3( 1.0, 1.0 - ${f(k.blotch * 0.9)} * skinFine * skinA, 1.0 - ${f(k.blotch * 1.1)} * skinFine * skinA ) * ( 1.0 + ${f(k.speckle)} * skinFine * skinB );
// Per-person subtle freckles across nose bridge & upper cheekbones (~42% of fair/warm northern complexions)
float freckOn = step( 0.58, fract( skinSeed * 13.71 ) ) * smoothstep( 0.16, 0.34, skinToneU ) * ( 1.0 - 0.55 * skinAge );
if ( freckOn > 0.01 ) {
  float fZone = smoothstep( 0.34, 0.06, abs( vSkinP.y - 6.96 ) ) * smoothstep( 0.68, 0.22, abs( vSkinP.x ) ) * smoothstep( 0.95, 1.32, vSkinP.z ) * ( 1.0 - skinAnatWet );
  float fDot = smoothstep( 0.72, 0.88, skinNoise( vSkinP * 74.0 + vec3( skinSeed * 31.0 ) ) ) * smoothstep( 0.58, 0.82, skinNoise( vSkinP * 38.0 - vec3( skinSeed * 17.0 ) ) );
  float fStr = fDot * fZone * freckOn * 0.22;
  diffuseColor.rgb *= vec3( 1.0 - 0.35 * fStr, 1.0 - 0.62 * fStr, 1.0 - 0.80 * fStr );
}
// Rare deterministic pinpoint beauty mark / mole (~35% of adults, zero mean CIELAB shift)
float moleOn = step( 0.65, fract( skinSeed * 29.13 ) ) * ( 1.0 - step( 0.5, 1.0 - skinFine ) );
if ( moleOn > 0.01 ) {
  float mx = ( fract( skinSeed * 53.7 ) - 0.5 ) * 0.92;
  float my = 6.66 + fract( skinSeed * 71.3 ) * 0.68;
  float md = length( vec2( vSkinP.x - mx, vSkinP.y - my ) );
  float mSpot = ( 1.0 - smoothstep( 0.010, 0.022, md ) ) * smoothstep( 0.85, 1.15, vSkinP.z ) * ( 1.0 - skinAnatWet );
  diffuseColor.rgb *= mix( vec3( 1.0 ), vec3( 0.52, 0.38, 0.30 ), mSpot * 0.82 );
}
// Youth/child soft-sculpt refinement (only active when skinYoung > 0; zero effect on adults!):
// Gently lifts adult buccal cheek-hollow & sub-nasal cavity shadow darkening baked into young_male/female atlases
// so children and young teens read supple, smooth, and naturally rounded instead of gaunt or pinched.
if ( skinYoung > 0.01 ) {
  float yBuccal = smoothstep( 0.16, 0.34, abs( vSkinP.x ) ) * smoothstep( 0.72, 0.44, abs( vSkinP.x ) ) * smoothstep( 6.45, 6.72, vSkinP.y ) * smoothstep( 7.05, 6.84, vSkinP.y ) * smoothstep( 0.80, 1.20, vSkinP.z );
  float ySubNas = smoothstep( 0.24, 0.06, abs( vSkinP.x ) ) * smoothstep( 6.66, 6.78, vSkinP.y ) * smoothstep( 6.96, 6.84, vSkinP.y ) * smoothstep( 1.15, 1.48, vSkinP.z );
  float yLift = skinYoung * ( 0.11 * yBuccal + 0.14 * ySubNas ) * ( 1.0 - skinAnatWet );
  diffuseColor.rgb *= vec3( 1.0 + yLift * 1.05, 1.0 + yLift * 0.94, 1.0 + yLift * 0.88 );
}
float skinGrey = dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
diffuseColor.rgb = mix( vec3( skinGrey ), diffuseColor.rgb, ${f(k.colour)} ) * skinTint;`);
  };
  m.customProgramCacheKey = () => `portrait-skin-${p.key}`;
}

/** How light a person's skin is: the median brightness of the skin's colours (linear light). */
export function skinTone(col: Float32Array): number {
  const grey: number[] = [];
  for (let i = 0; i + 2 < col.length; i += 3) grey.push(0.2126 * col[i]! + 0.7152 * col[i + 1]! + 0.0722 * col[i + 2]!);
  if (!grey.length) return 0;
  grey.sort((a, b) => a - b);
  return grey[grey.length >> 1]!;
}

/** How light the skin of a portrait is as a whole: the tone of its largest surface of skin. */
export function portraitSkinTone(surfaces: readonly PortraitSurface[]): number | undefined {
  let skin: PortraitSurface | undefined;
  for (const s of surfaces) if (surfaceKind(s) === 'skin' && (!skin || s.pos.length > skin.pos.length)) skin = s;
  return skin && skinTone(skin.col);
}

/** The materials of a surface, drawn in this order (hair cards have two, everything else one). */
export function surfaceMaterials(s: PortraitSurface, map: Texture | null, normalMap: Texture | null, p: StageProfile = APOLEIA, tone?: number, young = 0, envMap: Texture | null = null, seed = 0): MeshPhysicalMaterial[] {
  const kind = surfaceKind(s);
  const m = new MeshPhysicalMaterial({
    vertexColors: true, roughness: s.rough, metalness: s.metal, ior: ior(0.5),
    side: s.double ? DoubleSide : FrontSide, map,
    normalMap, normalScale: new Vector2(1, 1),
  });
  switch (kind) {
    case 'plain':
      if (p.key !== 'apoleia') {
        if (s.metal > 0.1) {
          m.roughness = Math.min(s.rough, 0.24);
          m.envMap = envMap;
          m.envMapIntensity = 1.7;
          m.clearcoat = 0.25;
          m.clearcoatRoughness = 0.16;
        } else if (!s.tex && Math.abs(s.rough - 0.73) < 0.005) {
          // (round 237) Gossamer wet lower-eyelid tear meniscus (IOR 1.336 liquid tear film with crisp studio catchlight)
          blended(m);
          m.opacity = 0.26;
          m.roughness = 0.025;
          m.ior = 1.336;
          m.specularIntensity = 1.0;
          m.clearcoat = 1.0;
          m.clearcoatRoughness = 0.02;
          m.envMap = envMap;
          m.envMapIntensity = 2.1;
        } else if (!s.tex && Math.abs(s.rough - 0.76) < 0.005) {
          // (round 237) Moist anatomical inner-canthus caruncle tissue
          m.roughness = 0.22;
          m.ior = 1.38;
          m.clearcoat = 0.75;
          m.clearcoatRoughness = 0.10;
          m.envMap = envMap;
          m.envMapIntensity = 0.65;
        } else if (s.rough <= 0.35) {
          m.envMap = envMap;
          m.envMapIntensity = 1.85;
          m.clearcoat = 1.0;
          m.clearcoatRoughness = 0.05;
          m.ior = s.rough < 0.2 ? 1.77 : 1.53;
        }
      }
      break;
    case 'skin': {
      if (p.skin) {
        const wMatch = /_w(\d+)_/.exec(s.nmap);
        const ageTier = p.key === 'apoleia' ? 0 : wMatch ? Math.min(1, Math.max(0, (Number(wMatch[1]) - 34) / 48)) : s.tex.includes('old_') ? 0.85 : s.tex.includes('middleage_') ? 0.35 : 0;
        skinLook(m, p, p.skin, tone ?? skinTone(s.col), young, seed, ageTier);
      }
      break;
    }
    case 'cloth':
      m.side = DoubleSide; m.roughness = 0.95; m.ior = ior(0.15);
      if (p.cloth) {
        m.color.setScalar(/_veil|_wimple|_smock|_fillet/.test(s.tex) ? p.cloth.linen : p.cloth.wool);
        if (s.tex.includes('_mantle.')) {
          m.sheen = 0.72; m.sheenRoughness = 0.48; m.sheenColor.setRGB(1.0, 0.85, 0.8);
          m.envMap = envMap; m.envMapIntensity = 0.1;
          clothLook(m, p, 0);
        } else if (s.tex.includes('_fur')) {
          m.sheen = 0.88; m.sheenRoughness = 0.52; m.sheenColor.setRGB(1.0, 0.98, 0.94);
          m.envMap = envMap; m.envMapIntensity = 0.14;
        } else if (s.tex.includes('_silk') || s.tex.includes('_orfrey')) {
          const isOrfrey = s.tex.includes('_orfrey');
          m.color.setScalar(isOrfrey ? 1.0 : p.cloth.silk.tone); m.roughness = isOrfrey ? 0.44 : p.cloth.silk.rough; m.ior = ior(p.cloth.silk.specular);
          m.sheen = isOrfrey ? 0.28 : 0.44; m.sheenRoughness = 0.58; m.sheenColor.setRGB(1.0, 0.95, 0.88);
          m.envMap = envMap;
          m.envMapIntensity = isOrfrey ? 1.15 : s.tex.includes('_figured') ? 0.48 : 0.11;
          if (isOrfrey) figuredLook(m, p, { ...p.cloth.figured, cover: 1.0, rough: 0.22, metal: 0.94 });
          else if (s.tex.includes('_figured')) figuredLook(m, p, p.cloth.figured);
        } else if (/_veil|_wimple/.test(s.tex)) {
          m.sheen = 0.48; m.sheenRoughness = 0.56; m.sheenColor.setRGB(1.0, 0.97, 0.92);
          clothLook(m, p, 2);
        } else if (/_hood_/.test(s.tex)) {
          m.sheen = 0.34; m.sheenRoughness = 0.78; m.sheenColor.setRGB(0.96, 0.92, 0.86);
          clothLook(m, p, 1);
        } else if (/_fillet|_smock/.test(s.tex)) {
          m.sheen = 0.32; m.sheenRoughness = 0.68; m.sheenColor.setRGB(0.99, 0.96, 0.91);
          clothLook(m, p, 3);
        } else {
          m.sheen = 0.30; m.sheenRoughness = 0.82; m.sheenColor.setRGB(0.96, 0.91, 0.85);
          clothLook(m, p, 0);
        }
      }
      break;
    case 'cap': blended(m); m.roughness = 0.85; m.ior = ior(0.15); m.side = DoubleSide; if (p.cap) capLook(m, p, p.cap, s.tex); break;
    case 'eyeball':
      m.roughness = 0.08; m.ior = ior(0.6);
      if (p.eye) eyeLook(m, p, p.eye);
      break;
    case 'brow':
      blended(m); m.side = DoubleSide;
      if (p.brow) {
        m.roughness = p.brow.rough; m.ior = ior(p.brow.specular);
        m.opacity = s.tex.includes('/Eyelashes') ? p.brow.lashes : p.brow.brows;
      }
      break;
    case 'rope':
      m.roughness = p.cards.rough; m.ior = ior(p.cards.specular); m.anisotropy = p.cards.anisotropy;
      if (p.key !== 'apoleia') m.specularIntensity = 0.24;
      if (p.key !== 'apoleia' && (s.tex.includes('beard1356_locks') || s.tex.includes('hair1356_body'))) {
        // True CK3 2-pass shadowed soft alpha-blended hair & beard cards:
        // Pass 1 (`m`): dense opaque core writes depth, casts shadows & masks SSSSS;
        // Pass 2 (`fringe`): silky alpha-feathered roots, sides, inter-hair slits & wispy tips (`LessDepth` skips Pass 1).
        const isBeardLocks = s.tex.includes('beard1356_locks');
        m.alphaTest = CARD_CORE_OPAQUE;
        if (p.sheen) hairLook(m, p, p.sheen, true, isBeardLocks);
        const fringe = new MeshPhysicalMaterial({
          vertexColors: true, roughness: p.cards.rough, metalness: s.metal, ior: ior(p.cards.specular),
          specularIntensity: 0.24, anisotropy: p.cards.anisotropy, side: DoubleSide, map, normalMap, normalScale: new Vector2(1, 1),
        });
        fringe.alphaTest = 0.01;
        blended(fringe);
        fringe.depthFunc = LessDepth;
        if (p.sheen) hairLook(fringe, p, p.sheen, true, isBeardLocks);
        return [m, fringe];
      }
      m.alphaTest = LOCK_OPAQUE;
      if (p.sheen) hairLook(m, p, p.sheen, true);
      break;
    case 'fleece':
      m.side = DoubleSide; m.roughness = 1; m.ior = ior(0.28); m.normalScale.set(2.4, 2.4);
      m.sheen = 0.28; m.sheenRoughness = 0.68; m.sheenColor.setRGB(0.36, 0.32, 0.29);
      break;
    case 'cards': {
      if (s.tex.includes('fur_fringe')) {
        m.side = DoubleSide; m.roughness = 0.88; m.ior = ior(0.15);
        m.sheen = 0.94; m.sheenRoughness = 0.48; m.sheenColor.setRGB(1.0, 0.98, 0.94);
        m.color.setScalar(p.cloth ? p.cloth.wool : 1.0);
        m.envMap = envMap; m.envMapIntensity = 0.14;
        blended(m);
        return [m];
      }
      m.side = DoubleSide; m.roughness = p.cards.rough; m.ior = ior(p.cards.specular); m.anisotropy = p.cards.anisotropy;
      if (p.sheen) hairLook(m, p, p.sheen);
      const depth = m.clone();
      depth.alphaTest = CARD_OPAQUE; depth.colorWrite = false;
      blended(m); m.depthFunc = LessEqualDepth;
      return [depth, m];
    }
  }
  return [m];
}
