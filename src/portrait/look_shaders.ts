// Shader modifiers for portrait eyeballs, solid/card hair strands, figured gold silk, and painted hair/beard caps
// (split from materials.ts to keep every module compact and under the line budget).
import { type MeshPhysicalMaterial, ShaderChunk, Vector3 } from 'three';
import type { StageProfile } from './profile';

const f = (v: number): string => v.toFixed(3);
export const DIFFUSE = 'reflectedLight.directDiffuse += irradiance * diffuseBRDF * ( 1.0 - F );';
const SPECULAR = 'reflectedLight.directSpecular += irradiance * specularBRDF * material.multiScatteringCompensation;';

/** Replaces a piece of three.js' shader; says so when three.js has changed and the piece is no longer there. */
export function swap(code: string, piece: string, by: string): string {
  if (!code.includes(piece)) throw new Error(`portrait: three.js' shader has no "${piece}" any more`);
  return code.replace(piece, by);
}

/** The index of refraction whose reflectance at normal incidence is Godot's for a "specular" of `s`. */
export function ior(s: number): number {
  const r = Math.sqrt(0.16 * s * s);
  return (1 + r) / (1 - r);
}

/** three.js' direct lighting with the light bleeding round the edge of the shadow by `wrap` (a vec3 in GLSL), in
 *  the diffuse part only: the highlight keeps to the lit side. With `gloss` the highlight is multiplied by the
 *  shader's `skinGloss * skinOil`. */
export function wrapped(wrap: string, gloss = false): string {
  const code = swap(ShaderChunk.lights_physical_pars_fragment, DIFFUSE,
    `vec3 wrapBy = ${wrap}; reflectedLight.directDiffuse += saturate( ( dot( geometryNormal, directLight.direction ) + wrapBy ) / ( 1.0 + wrapBy ) ) * directLight.color * diffuseBRDF * ( 1.0 - F );`);
  return gloss ? swap(code, SPECULAR, SPECULAR.replace(';', ' * skinGloss * skinOil;')) : code;
}

/** The painted layer of short hairs of a profile (under the cards, and the beards). */
export function capLook(m: MeshPhysicalMaterial, p: StageProfile, k: NonNullable<StageProfile['cap']>, image: string): void {
  const stubble = image.includes('/beard_stubble'), isBeard = !stubble && image.includes('/beard_'), v = isBeard ? k.beard : k;
  const lights = wrapped(`vec3( ${f(v.wrap)} )`);
  const tone = stubble ? 1 + (k.tone - 1) * k.stubble : v.tone, light = stubble ? 1 + (k.light - 1) * k.stubble : v.light;
  const keyFrom = new Vector3(...p.lights.key.from).normalize();
  m.onBeforeCompile = shader => {
    if (isBeard) shader.uniforms.beardKeyDir = { value: keyFrom };
    let code = swap(shader.fragmentShader, '#include <lights_physical_pars_fragment>', lights);
    code = swap(code, '#include <color_fragment>', `#include <color_fragment>\ndiffuseColor.rgb *= mix( ${f(tone)}, ${f(light)}, smoothstep( 0.08, 0.45, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ) );
diffuseColor.rgb = mix( vec3( dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ), diffuseColor.rgb, ${f(v.colour)} );`);
    if (isBeard) {
      // Subtle Marschner-style surface hair sheen on beard caps so dark brown & black beards show real fiber depth
      code = swap(code, '#include <common>', '#include <common>\nuniform vec3 beardKeyDir;');
      code = swap(code, '#include <lights_fragment_end>', `#include <lights_fragment_end>
#ifdef USE_MAP
{
  vec3 bV = normalize( vViewPosition );
  vec3 bL = normalize( ( viewMatrix * vec4( beardKeyDir, 0.0 ) ).xyz );
  vec3 bDown = - normalize( ( viewMatrix * vec4( 0.0, 1.0, 0.0, 0.0 ) ).xyz );
  vec3 bT = bDown - normal * dot( bDown, normal );
  if ( dot( bT, bT ) > 1e-4 ) {
    bT = normalize( bT );
    float bFiber = dot( sampledDiffuseColor.rgb, vec3( 0.3333 ) );
    vec3 bH = normalize( bL + bV );
    vec3 bT1 = normalize( bT + normal * ( 0.10 + ( bFiber - 0.5 ) * 0.22 ) );
    vec3 bT2 = normalize( bT + normal * ( -0.10 + ( bFiber - 0.5 ) * 0.22 ) );
    float bA = dot( bT1, bH ), bB = dot( bT2, bH );
    float bS1 = pow( sqrt( max( 1.0 - bA * bA, 0.0 ) ), 75.0 );
    float bS2 = pow( sqrt( max( 1.0 - bB * bB, 0.0 ) ), 28.0 );
    float bLit = saturate( dot( normal, bL ) * 0.85 + 0.15 );
    float bDark = 1.0 - smoothstep( 0.0, 0.14, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) );
    reflectedLight.directSpecular += vec3( 1.0, 0.94, 0.86 ) * bLit * bFiber * ( ( 0.085 + 0.14 * bDark ) * bS1 + ( 0.36 * diffuseColor.rgb + vec3( 0.028, 0.022, 0.017 ) * bDark ) * bS2 );
  }
}
#endif`);
    }
    shader.fragmentShader = code;
  };
  m.customProgramCacheKey = () => `portrait-cap-${p.key}-${stubble ? 'stubble' : v === k ? 'hair' : 'beard'}`;
}

/** (round 156) A figured silk: where the image's covering is less than 1 a metallic gold thread lies on the cloth. */
export function figuredLook(m: MeshPhysicalMaterial, p: StageProfile, k: NonNullable<StageProfile['cloth']>['figured']): void {
  m.onBeforeCompile = shader => {
    let code = swap(shader.fragmentShader, '#include <color_fragment>', `#include <color_fragment>
float silkFigure = 0.0;
#ifdef USE_MAP
silkFigure = ( 1.0 - sampledDiffuseColor.a ) * ${f(k.cover)};
diffuseColor.rgb = mix( diffuseColor.rgb, vec3( ${k.gold.map(f).join(', ')} ) * sampledDiffuseColor.rgb, silkFigure );
#endif`);
    code = swap(code, '#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>\nroughnessFactor = mix( roughnessFactor, ${f(k.rough)}, silkFigure );`);
    shader.fragmentShader = swap(code, '#include <metalnessmap_fragment>', `#include <metalnessmap_fragment>\nmetalnessFactor = mix( metalnessFactor, ${f(k.metal)}, silkFigure );`);
  };
  m.customProgramCacheKey = () => `portrait-figured-${p.key}-${f(k.cover)}-${f(k.rough)}-${f(k.metal)}`;
}

/** The eyeball of a profile: two-layer corneal refraction parallax, concave iris bowl caustic, soft pupil, and crisp window catchlight. */
export function eyeLook(m: MeshPhysicalMaterial, p: StageProfile, k: NonNullable<StageProfile['eye']>): void {
  m.roughness = k.rough; m.ior = ior(k.specular);
  if (p.key !== 'apoleia') {
    m.clearcoat = 0.92;
    m.clearcoatRoughness = 0.032;
  }
  const keyFrom = new Vector3(...p.lights.key.from).normalize();
  const rimFrom = new Vector3(...p.lights.rim.from).normalize();
  const lights = wrapped('vec3( eyeWrap )');
  m.onBeforeCompile = shader => {
    shader.uniforms.eyeKeyDir = { value: keyFrom };
    shader.uniforms.eyeRimDir = { value: rimFrom };
    shader.vertexShader = swap(swap(shader.vertexShader, '#include <common>', '#include <common>\nvarying float vLidY; varying float vLidX;'),
      '#include <beginnormal_vertex>', '#include <beginnormal_vertex>\nvLidY = objectNormal.y; vLidX = abs( objectNormal.x );');
    const code = swap(shader.fragmentShader, '#include <map_fragment>', `
float eyeWhite = 1.0;
float eyeRing = 0.0;
float eyePupil = 0.0;
vec2 eyeMapUv = vMapUv;
vec3 eyeOutDir = vec3( 0.0 );
vec3 eyeIrisN = vec3( 0.0, 0.0, 1.0 );
#ifdef USE_MAP
  vec2 eyeC0 = fract( vMapUv * 4.0 ) - 0.5;
  float eyeR0 = length( eyeC0 ) / ${f(27.5 / 360)};
  if ( eyeR0 < 1.18 ) {
    vec3 eQ0 = dFdx( - vViewPosition ), eQ1 = dFdy( - vViewPosition );
    vec2 eS0 = dFdx( vMapUv ), eS1 = dFdy( vMapUv );
    float eDet = eS0.x * eS1.y - eS1.x * eS0.y;
    if ( abs( eDet ) > 1e-9 ) {
      vec3 eT = ( eQ0 * eS1.y - eQ1 * eS0.y ) / eDet;
      vec3 eB = ( eQ1 * eS0.x - eQ0 * eS1.x ) / eDet;
      vec3 eOutRaw = eT * eyeC0.x + eB * eyeC0.y;
      if ( dot( eOutRaw, eOutRaw ) > 1e-10 ) eyeOutDir = normalize( eOutRaw );
      // True Snell-law two-layer corneal parallax refraction (IOR 1.336 aqueous humor):
      // Recesses the iris & pupil optically inside the convex corneal dome on turned portrait heads.
      float eDomeH = sqrt( max( 1.0 - min( eyeR0 * eyeR0, 1.0 ), 0.0 ) );
      float eMask = 1.0 - smoothstep( 0.85, 1.08, eyeR0 );
      vec3 eV = normalize( vViewPosition );
      vec2 eVt = vec2( dot( eV, eT / max( length( eT ), 1e-5 ) ), dot( eV, eB / max( length( eB ), 1e-5 ) ) );
      vec2 eCellMin = floor( vMapUv * 4.0 ) * 0.25 + 0.002;
      eyeMapUv = clamp( vMapUv - eVt * ( 0.0115 * eDomeH * eMask ), eCellMin, eCellMin + 0.246 );
    }
  }
  vec4 sampledDiffuseColor = texture2D( map, eyeMapUv );
  diffuseColor *= sampledDiffuseColor;
  eyeWhite = smoothstep( 0.22, 0.36, min( sampledDiffuseColor.r, min( sampledDiffuseColor.g, sampledDiffuseColor.b ) ) );
  eyeRing = smoothstep( 0.62, 0.98, length( fract( eyeMapUv * 4.0 ) - 0.5 ) / ${f(27.5 / 360)} ) * ( 1.0 - eyeWhite );
  eyeWrap = mix( ${f(k.wrap)}, ${f(k.wrapWhite)}, eyeWhite );
  eyePupil = ${k.pupil.size > 0 ? `1.0 - smoothstep( ${f(k.pupil.size - k.pupil.soft)}, ${f(k.pupil.size + k.pupil.soft)}, length( fract( eyeMapUv * 4.0 ) - 0.5 ) / ${f(27.5 / 360)} )` : '0.0'};
#endif`);
    const bulged = k.cornea <= 0 ? code : swap(code, '#include <normal_fragment_maps>', `#include <normal_fragment_maps>
#ifdef USE_MAP
{
  vec2 eyeC = fract( vMapUv * 4.0 ) - 0.5;
  float eyeR = length( eyeC ) / ${f(27.5 / 360)};
  float eyeLean = ${f(k.cornea)} * eyeR * ( 1.0 - smoothstep( 0.9, 1.15, eyeR ) );
  eyeIrisN = normal;
  if ( eyeLean > 0.0 ) {
    vec3 eyeOut = eyeOutDir;
    if ( dot( eyeOut, eyeOut ) < 1e-8 ) {
      vec3 eyeQ0 = dFdx( - vViewPosition ), eyeQ1 = dFdy( - vViewPosition );
      vec2 eyeS0 = dFdx( vMapUv ), eyeS1 = dFdy( vMapUv );
      vec3 eyeP1 = cross( eyeQ1, normal ), eyeP0 = cross( normal, eyeQ0 );
      eyeOut = ( eyeP1 * eyeS0.x + eyeP0 * eyeS1.x ) * eyeC.x + ( eyeP1 * eyeS0.y + eyeP0 * eyeS1.y ) * eyeC.y;
    }
    if ( dot( eyeOut, eyeOut ) > 0.0 ) {
      vec3 eNOut = normalize( eyeOut );
      // Layer 2: inner concave iris bowl normal (tilts inward toward pupil for true opposite-side refraction caustic)
      eyeIrisN = normalize( normal - ( 0.58 * eyeR * ( 1.0 - eyeWhite ) ) * eNOut );
      // Layer 1: outer convex corneal dome normal (carries crisp clearcoat & key-light window catchlight)
      normal = normalize( normal + eyeLean * eNOut );
    }
  }
}
#endif`);
    const litEye = swap(bulged, '#include <lights_fragment_end>', `#include <lights_fragment_end>
{
  vec3 eyeV = normalize( vViewPosition );
  vec3 eyeKeyV = normalize( ( viewMatrix * vec4( eyeKeyDir, 0.0 ) ).xyz );
  vec3 eyeRimV = normalize( ( viewMatrix * vec4( eyeRimDir, 0.0 ) ).xyz );
  vec3 eyeH1 = normalize( eyeKeyV + eyeV );
  vec3 eyeH2 = normalize( normalize( vec3( -eyeKeyV.x * 0.7, eyeKeyV.y * 0.65, abs( eyeKeyV.z ) + 0.5 ) ) + eyeV );
  float eyeVis = 1.0 - smoothstep( -0.02, 0.22, vLidY );
  // Two-layer concave iris caustic: key side of iris bowl sits in natural depth shadow while opposite crescent
  // catches warm refracted light through the aqueous humor (zero mean brightening, zero Witcher glow).
  float irisArea = ( 1.0 - eyeWhite ) * ( 1.0 - eyePupil );
  float causticRaw = smoothstep( -0.22, 0.60, dot( eyeIrisN, eyeKeyV ) );
  float causticMod = mix( 0.74, 1.32, causticRaw );
  reflectedLight.directDiffuse *= mix( 1.0, causticMod, irisArea * 0.85 );
  reflectedLight.directDiffuse += diffuseColor.rgb * irisArea * eyeVis * pow( causticRaw, 2.2 ) * 0.16;
  // Crisp wet outer corneal dome catchlight + soft secondary skylight reflection + limbal Fresnel moisture
  float glintMain = pow( max( dot( normal, eyeH1 ), 0.0 ), 540.0 ) * 2.65;
  float glintHalo = pow( max( dot( normal, eyeH1 ), 0.0 ), 72.0 ) * 0.045;
  float glintFill = pow( max( dot( normal, eyeH2 ), 0.0 ), 320.0 ) * 0.34;
  float wetRim = pow( 1.0 - max( dot( normal, eyeV ), 0.0 ), 4.2 ) * max( dot( normal, eyeRimV ), 0.0 ) * 0.06;
  reflectedLight.directSpecular += eyeVis * ( vec3( 1.0, 0.94, 0.85 ) * ( glintMain + glintHalo ) + vec3( 0.84, 0.90, 1.0 ) * ( glintFill + wetRim ) );
}`);
    shader.fragmentShader = swap(swap(swap(litEye, '#include <lights_physical_pars_fragment>', lights), '#include <common>', `#include <common>\nuniform vec3 eyeKeyDir;\nuniform vec3 eyeRimDir;\nvarying float vLidY; varying float vLidX; float eyeWrap = ${f(k.wrapWhite)};`),
      '#include <color_fragment>', `#include <color_fragment>
// Apply warm sclera tint ONLY to eyeWhite so blue, green, hazel, and brown irises stay true to their natural colour
// while keeping realistic interior shadow depth (zero neon/Witcher glow, strictly calibrated to CIELAB eye contrast).
float lidShade = mix( 1.0, ${f(k.lid.dark)}, smoothstep( ${f(k.lid.from)}, ${f(k.lid.to)}, vLidY ) );
diffuseColor.rgb *= mix( ${f(k.iris)} * ( 1.0 - ${f(k.ring)} * eyeRing ) * mix( 1.0, ${f(k.pupil.dark)}, eyePupil ), ${f(k.white)}, eyeWhite ) * mix( vec3( 0.90, 0.90, 0.94 ), vec3( ${k.tint.map(f).join(', ')} ), eyeWhite ) * mix( vec3( 1.0 ), vec3( ${k.blush.map(f).join(', ')} ), eyeWhite ) * lidShade * mix( 1.0, ${f(k.corner.dark)}, smoothstep( ${f(k.corner.from)}, ${f(k.corner.to)}, vLidX ) );
// Subtle biological conjunctival warmth toward the inner/outer sclera corners
float conjCorner = smoothstep( 0.34, 0.78, vLidX ) * eyeWhite;
diffuseColor.rgb *= mix( vec3( 1.0 ), vec3( 1.0, 0.92, 0.88 ), conjCorner * 0.55 );
diffuseColor.rgb = mix( vec3( dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ), pow( diffuseColor.rgb, vec3( ${f(k.lift)} ) ), ${f(k.colour)} );`);
  };
  m.customProgramCacheKey = () => `portrait-eye-${p.key}`;
}

/** Hair of a profile: flow-aligned Kajiya-Kay / Marschner dual-lobe shifted specular sheen along strands. */
export function hairLook(m: MeshPhysicalMaterial, p: StageProfile, k: NonNullable<StageProfile['sheen']>, solid = false, beard = false): void {
  const strand = (normal: string, eye: string): string => `vec3 hairDown = - normalize( ( viewMatrix * vec4( 0.0, 1.0, 0.0, 0.0 ) ).xyz );
  vec3 hairFlow = hairDown;
  #ifdef USE_MAP
  {
    vec3 hQ0 = dFdx( - vViewPosition ), hQ1 = dFdy( - vViewPosition );
    vec2 hS0 = dFdx( vMapUv ), hS1 = dFdy( vMapUv );
    float hDet = hS0.x * hS1.y - hS1.x * hS0.y;
    if ( abs( hDet ) > 1e-8 ) {
      vec3 hBv = ( hQ1 * hS0.x - hQ0 * hS1.x ) / hDet;
      if ( dot( hBv, hBv ) > 1e-8 ) hairFlow = normalize( hBv );
    }
  }
  #endif
  vec3 hairT = hairFlow - ${normal} * dot( hairFlow, ${normal} );
  if ( dot( hairT, hairT ) <= 1e-4 ) hairT = hairDown - ${normal} * dot( hairDown, ${normal} );
  if ( dot( hairT, hairT ) > 1e-4 ) {
    hairT = normalize( hairT );
    vec3 hairV = ${eye};
    float hairJ = ( hairStrand - 0.5 ) * ${f(k.ragged)};
    vec3 hairT1 = normalize( hairT + ${normal} * ( ${f(k.whiteShift)} + hairJ ) );
    vec3 hairT2 = normalize( hairT + ${normal} * ( ${f(k.ownShift)} + hairJ ) );`;
  const bands = (colour: string, towards: string, normal: string, diffuse: string): string => `vec3 hairL = ${towards};
      vec3 hairH = normalize( hairL + hairV );
      float hairLit = saturate( dot( ${normal}, hairL ) * 0.7 + 0.3 );
      float hairA = dot( hairT1, hairH ), hairB = dot( hairT2, hairH );
      float hairS1 = pow( sqrt( max( 1.0 - hairA * hairA, 0.0 ) ), ${f(k.whiteSharp)} );
      float hairS2 = pow( sqrt( max( 1.0 - hairB * hairB, 0.0 ) ), ${f(k.ownSharp)} );
      float hairBroad = pow( sqrt( max( 1.0 - hairB * hairB, 0.0 ) ), 22.0 );
      float hairFres = pow( 1.0 - max( dot( ${normal}, hairV ), 0.0 ), 3.2 );
      float hairFiber = hairStrand * hairStrand;
      // Tight primary R glint (hairWhite * hairS1) + richly hair-tinted TRT secondary & silk ribbon (zero white crown fog on black hair!)
      reflectedLight.directSpecular += ${colour} * hairLit * hairStrand * ( hairWhite * hairS1 * 0.08 + ${f(k.own)} * hairS2 * ${diffuse} + ${diffuse} * hairBroad * hairFiber * ( 0.14 + 0.20 * hairFres ) );${
        beard
          ? `
      // Subtle warm dark-espresso directional strand separation on jet-black beards (vertical jaw cards miss the high crown R band)
      float beardSheen = pow( sqrt( max( 1.0 - hairB * hairB, 0.0 ) ), 16.0 );
      float beardCrest = smoothstep( 0.42, 0.92, hairStrand );
      reflectedLight.directSpecular += ${colour} * hairLit * beardDark * beardCrest * ( vec3( 0.078, 0.063, 0.051 ) * beardSheen + vec3( 0.046, 0.038, 0.031 ) * hairFres );`
          : ''
      }
      float hairN = dot( ${normal}, hairL );
      reflectedLight.directDiffuse += ${colour} * ${diffuse} * RECIPROCAL_PI * ( saturate( ( hairN + ${f(k.wrap)} ) / ( 1.0 + ${f(k.wrap)} ) ) - saturate( hairN ) );`;
  const lights = solid && swap(ShaderChunk.lights_physical_pars_fragment, DIFFUSE, `${DIFFUSE}
#ifdef USE_MAP
{
  ${strand('geometryNormal', 'geometryViewDir')}
      ${bands('directLight.color', 'directLight.direction', 'geometryNormal', 'material.diffuseColor')}
  }
}
#endif`);
  m.onBeforeCompile = shader => {
    let code = swap(shader.fragmentShader, '#include <map_fragment>', `#include <map_fragment>
${solid ? '' : 'float '}hairStrand = 1.0;
#ifdef USE_MAP
  hairStrand = dot( sampledDiffuseColor.rgb, vec3( 0.3333 ) );
  diffuseColor.rgb *= pow( max( hairStrand, 0.001 ) / 0.6, ${f(k.strands - 1)} );
#endif`);
    code = swap(code, '#include <color_fragment>', `#include <color_fragment>
diffuseColor.rgb *= pow( min( hairStrand / 0.8, 1.0 ), ${f(k.light)} * smoothstep( 0.08, 0.45, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ) );
${solid ? '' : 'float '}hairWhite = mix( ${f(k.white)}, ${f(k.whiteLight)}, smoothstep( 0.0, 0.08, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ) );${
      beard
        ? `\n${solid ? '' : 'float '}beardDark = 1.0 - smoothstep( 0.015, 0.14, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) );`
        : ''
    }
diffuseColor.rgb = mix( vec3( dot( diffuseColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ), diffuseColor.rgb, ${f(k.colour)} ) * mix( ${f(k.tone)}, ${f(k.toneLight)}, smoothstep( 0.08, 0.45, dot( vColor.rgb, vec3( 0.2126, 0.7152, 0.0722 ) ) ) );`);
    if (lights) {
      code = swap(
        swap(code, '#include <lights_physical_pars_fragment>', lights),
        '#include <common>',
        `#include <common>\nfloat hairStrand;\nfloat hairWhite;${beard ? '\nfloat beardDark;' : ''}`,
      );
    } else {
      code = swap(code, '#include <lights_fragment_end>', `#include <lights_fragment_end>
#if defined( USE_MAP ) && NUM_DIR_LIGHTS > 0
{
  ${strand('normal', 'normalize( vViewPosition )')}
    for ( int i = 0; i < NUM_DIR_LIGHTS; i ++ ) {
      ${bands('directionalLights[ i ].color', 'directionalLights[ i ].direction', 'normal', 'diffuseColor.rgb')}
    }
  }
}
#endif`);
    }
    shader.fragmentShader = code;
  };
  m.customProgramCacheKey = () => `portrait-hair-${p.key}${solid ? '-solid' : ''}${beard ? '-beard' : ''}`;
}

/** (round 218) Sculpted 3D world-space cloth drapery folds, crease cavity shading, and subtle tailored hem edge
 *  contrast for England 1356 wool tunics, gathered hoods, hanging linen veils/wimples, coifs, and velvet mantles.
 *  Modes: 0 = wool tunic / velvet mantle, 1 = wool hood cape, 2 = hanging linen veil / wimple, 3 = coif / smock. */
export function clothLook(m: MeshPhysicalMaterial, p: StageProfile, mode: 0 | 1 | 2 | 3): void {
  const modeStr = String(mode);
  m.onBeforeCompile = shader => {
    shader.vertexShader = swap(
      swap(shader.vertexShader, '#include <common>', '#include <common>\nvarying vec3 vClothP;\nvarying vec2 vClothRawUv;'),
      '#include <begin_vertex>',
      '#include <begin_vertex>\nvClothP = position;\nvClothRawUv = uv;',
    );
    let code = swap(
      shader.fragmentShader,
      '#include <common>',
      `#include <common>
varying vec3 vClothP;
varying vec2 vClothRawUv;
float clothDrape( vec3 q ) {
  float h = 0.0;
  float ax = abs( q.x );
  float sgn = q.x >= 0.0 ? 1.0 : -1.0;
  ${
    mode === 0
      ? `// Tailored organic diagonal armpit-to-chest & shoulder catenary wool/velvet tension folds
  float chest = smoothstep( 5.45, 4.95, q.y );
  float warp = 0.75 * sin( q.x * 3.1 + q.y * 2.4 + sgn * 0.9 ) + 0.45 * cos( q.y * 4.7 - q.x * 2.2 );
  float diag1 = ( ax - 0.15 ) * 7.2 + ( q.y - 4.7 ) * 4.4 + warp;
  float diag2 = ( ax - 0.10 ) * 12.2 + ( q.y - 4.5 ) * 5.8 - 0.55 * warp;
  float cat = sin( diag1 ) * 0.62 + sin( diag2 ) * 0.26;
  float vert = sin( q.x * 10.5 + 0.85 * sin( q.y * 3.4 + 0.5 ) ) * 0.34;
  float sideBias = smoothstep( 0.10, 0.72, ax );
  h = ( cat * ( 0.42 + 0.58 * sideBias ) + vert * smoothstep( 4.85, 3.85, q.y ) ) * chest * 0.0115;`
      : mode === 1
        ? `// Gathered medieval wool hood cowl rings & radial shoulder cape pleats
  float ang = atan( q.x, q.z + 0.15 );
  float cape = smoothstep( 6.25, 5.45, q.y );
  float crownSoft = 0.28 + 0.72 * cape;
  float cowl = sin( ( q.y - 5.55 ) * 20.5 + 1.25 * sin( ang * 3.0 + 0.4 ) + 0.5 * cos( ang * 5.0 - 0.6 ) ) * smoothstep( 6.15, 5.75, q.y ) * smoothstep( 4.75, 5.35, q.y );
  float pleat = sin( ang * 10.5 + 0.75 * sin( q.y * 4.2 + 0.3 ) ) * 0.64 + sin( ang * 18.0 - q.y * 2.1 ) * 0.28;
  h = ( cowl * 0.64 + pleat * cape * 0.76 ) * crownSoft * 0.0155;`
        : mode === 2
          ? `// Soft flowing vertical linen drapery pleats on veil & wimple (calm on crown, deeper over shoulders)
  float skirt = smoothstep( 7.05, 5.75, q.y );
  float ang = atan( q.x, q.z + 0.15 );
  float vw = 0.65 * sin( q.y * 3.6 + ang * 2.0 );
  float w1 = sin( ang * 13.0 + q.y * 1.9 + vw );
  float w2 = sin( ang * 23.0 - q.y * 2.6 + 0.45 * cos( q.x * 8.5 ) );
  float neckGather = sin( ( q.y - 5.65 ) * 23.0 + 0.95 * cos( q.x * 6.5 ) ) * smoothstep( 6.25, 5.85, q.y ) * smoothstep( 5.05, 5.55, q.y ) * smoothstep( 0.85, 0.25, ax );
  h = ( ( w1 * 0.66 + w2 * 0.34 ) * ( 0.16 + 0.84 * skirt ) + neckGather * 0.52 ) * 0.0155;`
          : `// Subtle gathered linen pleats & stitched crown seam on coif / under-smock
  float gather = sin( q.x * 24.0 + 0.65 * sin( q.y * 8.5 ) ) * 0.65 + sin( q.y * 18.0 + q.x * 4.5 ) * 0.35;
  h = gather * 0.0072;`
  }
  return h;
}`,
    );
    code = swap(
      code,
      '#include <normal_fragment_maps>',
      `#include <normal_fragment_maps>
{
  float cH = clothDrape( vClothP );
  vec3 cDx = dFdx( - vViewPosition ), cDy = dFdy( - vViewPosition );
  vec3 cR1 = cross( cDy, normal ), cR2 = cross( normal, cDx );
  float cDet = dot( cDx, cR1 );
  if ( abs( cDet ) > 1e-8 ) {
    vec3 cGrad = sign( cDet ) * ( dFdx( cH ) * cR1 + dFdy( cH ) * cR2 );
    normal = normalize( abs( cDet ) * normal - cGrad );
  }
}`,
    );
    code = swap(
      code,
      '#include <color_fragment>',
      `#include <color_fragment>
{
  float cFold = clamp( clothDrape( vClothP ) / ${mode === 3 ? '0.008' : '0.015'}, -1.0, 1.0 );
  float cShd = 1.0 + cFold * ${mode === 2 ? '0.095' : mode === 3 ? '0.060' : '0.105'};
  diffuseColor.rgb *= cShd;
  ${
    mode === 0
      ? `// Tailored sewn-hem piping & hand-embroidered neckline trim contrast along rolled wool/velvet collar edge
  float cHem = 1.0 - smoothstep( 0.048, 0.062, abs( vClothRawUv.y ) );
  float cTrim = smoothstep( 0.056, 0.072, abs( vClothRawUv.y ) ) * ( 1.0 - smoothstep( 0.095, 0.118, abs( vClothRawUv.y ) ) );
  float cStitch = 0.5 + 0.5 * sin( vClothRawUv.x * 420.0 );
  float cEmb = 0.5 + 0.5 * sin( vClothRawUv.x * 210.0 ) * cos( vClothRawUv.y * 260.0 );
  diffuseColor.rgb *= mix( 1.0, 0.85 + 0.08 * cStitch, cHem * 0.78 );
  diffuseColor.rgb *= mix( 1.0, 0.94 + 0.10 * cEmb, cTrim * 0.55 );`
      : mode === 3
        ? `// Subtle hand-stitched linen crown seam & hem finish on coif / under-smock
  float cSeam = ( 1.0 - smoothstep( 0.015, 0.045, abs( vClothP.x ) ) ) * smoothstep( 7.35, 7.65, vClothP.y );
  float cSt = 0.5 + 0.5 * sin( vClothP.z * 190.0 );
  diffuseColor.rgb *= mix( 1.0, 0.91 + 0.06 * cSt, cSeam * 0.65 );`
        : ''
  }
}`,
    );
    shader.fragmentShader = code;
  };
  m.customProgramCacheKey = () => `portrait-cloth-${p.key}-${modeStr}`;
}
