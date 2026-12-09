// Separable Screen-Space Subsurface Scattering (Jimenez et al. 2015) for living dermal translucency:
// 2-pass bilateral depth- and skin-mask-gated HDR blur in linear light (horizontal -> vertical) before tone-mapping.
// Red scatters further across cheeks, nose wings, lids, and ears while green/blue remain crisp for dermal pores;
// eyes, lashes, hair, beards, metal, and cloth stay 100% untouched (mask == 0) with zero edge bleeding.
import {
  HalfFloatType, LinearFilter, Mesh, OrthographicCamera, PlaneGeometry, Scene, ShaderMaterial, type Texture,
  UnsignedByteType, Vector2, type WebGLRenderer, WebGLRenderTarget,
} from 'three';

const VERTEX = `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4( position.xy, 0.0, 1.0 ); }`;

const FRAGMENT = `
uniform sampler2D colorTex;
uniform sampler2D depthTex;
uniform sampler2D maskTex;
uniform vec2 dir;
uniform float camNear, camFar, fovScale, sssWidth;
varying vec2 vUv;

float viewZ( float d ) {
  float z = d * 2.0 - 1.0;
  return ( 2.0 * camNear * camFar ) / max( camFar + camNear - z * ( camFar - camNear ), 1e-4 );
}

void main() {
  vec4 center = texture2D( colorTex, vUv );
  float maskC = texture2D( maskTex, vUv ).r;
  if ( maskC < 0.5 ) {
    gl_FragColor = center;
    return;
  }
  float dC = texture2D( depthTex, vUv ).r;
  if ( dC >= 0.9999 ) {
    gl_FragColor = center;
    return;
  }
  float zC = viewZ( dC );
  // Perspective-correct world-space scatter kernel radius (~2.6 mm in face space, scaled by camera distance)
  float stepScale = sssWidth * fovScale / max( zC, 0.5 );

  // 9-tap Separable Jimenez hemoglobin diffusion kernel (offsets in [-2.0..+2.0], wide R, crisp G/B)
  float offs[8];
  offs[0] = -2.0; offs[1] = -1.25; offs[2] = -0.7; offs[3] = -0.3;
  offs[4] =  0.3; offs[5] =  0.7;  offs[6] =  1.25; offs[7] =  2.0;

  vec3 w[8];
  w[0] = vec3( 0.055, 0.008, 0.004 );
  w[1] = vec3( 0.115, 0.036, 0.018 );
  w[2] = vec3( 0.175, 0.088, 0.048 );
  w[3] = vec3( 0.215, 0.165, 0.110 );
  w[4] = vec3( 0.215, 0.165, 0.110 );
  w[5] = vec3( 0.175, 0.088, 0.048 );
  w[6] = vec3( 0.115, 0.036, 0.018 );
  w[7] = vec3( 0.055, 0.008, 0.004 );

  vec3 centerW = vec3( 0.36, 0.56, 0.72 );
  vec3 acc = center.rgb * centerW;
  vec3 wSum = centerW;
  float lC = dot( center.rgb, vec3( 0.2126, 0.7152, 0.0722 ) );
  float lSig = 0.0020 + 0.055 * lC * lC;

  for ( int i = 0; i < 8; i ++ ) {
    vec2 suv = vUv + dir * ( offs[i] * stepScale );
    float mS = texture2D( maskTex, suv ).r;
    if ( mS < 0.5 ) continue;
    float dS = texture2D( depthTex, suv ).r;
    if ( dS >= 0.9999 ) continue;
    float zS = viewZ( dS );
    // Strict bilateral depth + luminance edge gate prevents scattering across nose bridge, lids, or vermilion lip edges
    float dz = abs( zS - zC );
    float zGate = exp( - ( dz * dz ) / 0.0011 );
    if ( zGate < 0.02 ) continue;
    vec3 colS = texture2D( colorTex, suv ).rgb;
    float dL = dot( colS, vec3( 0.2126, 0.7152, 0.0722 ) ) - lC;
    float lGate = exp( - ( dL * dL ) / lSig );
    vec3 wt = w[i] * zGate * lGate * mS;
    acc += colS * wt;
    wSum += wt;
  }

  vec3 scattered = acc / max( wSum, vec3( 1e-4 ) );
  // Subtle blend preserves razor-sharp 2048px pores & lip borders while softening dermal shading transitions
  vec3 outRgb = mix( center.rgb, scattered, 0.46 );
  gl_FragColor = vec4( outRgb, center.a );
}`;

export class SeparableSSS {
  private readonly scene = new Scene();
  private readonly camera = new OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private readonly material = new ShaderMaterial({
    vertexShader: VERTEX,
    fragmentShader: FRAGMENT,
    depthTest: false,
    depthWrite: false,
    toneMapped: false,
    uniforms: {
      colorTex: { value: null },
      depthTex: { value: null },
      maskTex: { value: null },
      dir: { value: new Vector2(1, 0) },
      camNear: { value: 0.1 },
      camFar: { value: 100 },
      fovScale: { value: 1 },
      sssWidth: { value: 0.011 },
    },
  });
  private readonly quad = new Mesh(new PlaneGeometry(2, 2), this.material);
  private maskTarget: WebGLRenderTarget | null = null;
  private tempTarget: WebGLRenderTarget | null = null;
  private outTarget: WebGLRenderTarget | null = null;

  constructor() {
    this.quad.frustumCulled = false;
    this.scene.add(this.quad);
  }

  /** Ensures mask, horizontal, and vertical targets match the `w x h` linear HDR render target. */
  ensure(w: number, h: number): { mask: WebGLRenderTarget; temp: WebGLRenderTarget; out: WebGLRenderTarget } {
    if (!this.maskTarget || this.maskTarget.width !== w || this.maskTarget.height !== h) {
      this.maskTarget?.dispose();
      this.tempTarget?.dispose();
      this.outTarget?.dispose();
      this.maskTarget = new WebGLRenderTarget(w, h, {
        type: UnsignedByteType, samples: 0, minFilter: LinearFilter, magFilter: LinearFilter, depthBuffer: true,
      });
      const hdr = { type: HalfFloatType, samples: 0, minFilter: LinearFilter, magFilter: LinearFilter, depthBuffer: false };
      this.tempTarget = new WebGLRenderTarget(w, h, hdr);
      this.outTarget = new WebGLRenderTarget(w, h, hdr);
    }
    return { mask: this.maskTarget, temp: this.tempTarget!, out: this.outTarget! };
  }

  /** Runs horizontal + vertical bilateral Separable SSS and returns the scattered linear HDR texture. */
  run(
    renderer: WebGLRenderer,
    colorTex: Texture,
    depthTex: Texture,
    maskTex: Texture,
    w: number,
    h: number,
    camNear: number,
    camFar: number,
    fovDeg: number,
  ): Texture {
    const { temp, out } = this.ensure(w, h);
    const u = this.material.uniforms;
    const aspect = w / Math.max(h, 1);
    u.depthTex!.value = depthTex;
    u.maskTex!.value = maskTex;
    u.camNear!.value = camNear;
    u.camFar!.value = camFar;
    u.fovScale!.value = 1.0 / Math.tan(((fovDeg * 0.5) * Math.PI) / 180);

    // Pass 1: Horizontal
    u.colorTex!.value = colorTex;
    (u.dir!.value as Vector2).set(1.0 / aspect, 0.0);
    renderer.setRenderTarget(temp);
    renderer.render(this.scene, this.camera);

    // Pass 2: Vertical
    u.colorTex!.value = temp.texture;
    (u.dir!.value as Vector2).set(0.0, 1.0);
    renderer.setRenderTarget(out);
    renderer.render(this.scene, this.camera);

    renderer.setRenderTarget(null);
    return out.texture;
  }

  dispose(): void {
    this.maskTarget?.dispose();
    this.tempTarget?.dispose();
    this.outTarget?.dispose();
    this.material.dispose();
    this.quad.geometry.dispose();
  }
}
