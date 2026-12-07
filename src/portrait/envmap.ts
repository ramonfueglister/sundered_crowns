// Procedural medieval great-hall HDR environment cubemap (PMREM) for portrait metallic gold, gemstones,
// figured silk gold thread and wet corneal reflections. Baked once per stage; zero external assets.
import { BackSide, BoxGeometry, Color, Mesh, MeshBasicMaterial, PMREMGenerator, PlaneGeometry, Scene, type Texture, type WebGLRenderer } from 'three';

/** Creates a warm candlelit medieval studio/hall PMREM environment texture aligned with ENGLAND_1356's key light. */
export function buildPortraitEnvMap(renderer: WebGLRenderer): Texture {
  const pmrem = new PMREMGenerator(renderer);
  pmrem.compileEquirectangularShader();
  const room = new Scene();
  room.background = new Color('#16120e');

  // Dark stone-hall enclosure with subtle warm umber bounce so gold never reflects pure dead black
  const shell = new Mesh(
    new BoxGeometry(16, 12, 16),
    new MeshBasicMaterial({ color: new Color(0.18, 0.14, 0.1), side: BackSide }),
  );
  room.add(shell);

  const panel = (
    pos: [number, number, number],
    size: [number, number],
    rgb: [number, number, number],
  ): void => {
    const m = new Mesh(new PlaneGeometry(size[0], size[1]), new MeshBasicMaterial({ color: new Color(...rgb) }));
    m.position.set(...pos);
    m.lookAt(0, 0, 0);
    room.add(m);
  };

  // Warm tall gothic window aligned with the key light direction (4.58, 4.0, 3.06)
  panel([4.6, 4.0, 3.1], [3.6, 4.8], [5.8, 4.7, 3.3]);
  // Crisp bright highlight core inside the key window for sparkling gold & gem catchlights
  panel([4.2, 4.3, 2.9], [1.4, 1.8], [10.5, 9.0, 6.8]);
  // Secondary cool-warm clerestory window on the shaded rim side so the dark half of crowns gleams richly
  panel([-4.2, 3.1, -3.6], [3.2, 4.2], [2.4, 2.7, 3.4]);
  // Warm candlelight/torch fill panels on the lower sides (gives gold bands antique amber warmth)
  panel([-4.5, -0.8, 3.4], [3.6, 2.6], [2.3, 1.35, 0.72]);
  panel([3.8, -1.6, 3.8], [3.4, 2.2], [1.9, 1.3, 0.75]);
  // Overhead vaulted stone ceiling soft skylight
  panel([0.0, 5.6, 0.4], [6.0, 6.0], [1.05, 0.96, 0.88]);
  // Warm tapestry floor bounce
  panel([0.0, -5.2, 1.5], [7.0, 7.0], [0.75, 0.52, 0.34]);

  const target = pmrem.fromScene(room, 0.035);
  pmrem.dispose();
  room.traverse((o) => {
    if (o instanceof Mesh) {
      o.geometry.dispose();
      (o.material as MeshBasicMaterial).dispose();
    }
  });
  return target.texture;
}
