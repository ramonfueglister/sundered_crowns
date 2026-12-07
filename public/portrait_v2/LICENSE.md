# Portrait V2 Assets — Third-Party Licenses & Attribution

All assets in `public/portrait_v2/` are strictly open-source and commercial-safe.

## 1. ICT-FaceKit (MIT License)
- **Source:** USC Institute for Creative Technologies — Vision & Graphics Lab (`https://github.com/USC-ICT/ICT-FaceKit`)
- **License:** MIT License
- **Used for:** Base head topology (`26,719` vertices / `26,384` quads across `M_Face`, `M_BackHead`, `M_Sclera`, `M_Iris`, `M_LacrimalFluid`, `M_EyeOcclusion`, `M_EyeLashes`, `M_Teeth`, `M_GumsTongue`), top 40 Light-Stage identity PCA basis modes, 39 FACS facial action blendshapes, and 68 iBUG landmark indices packed into `ict_head_v2.bin.gz`.

## 2. Infinite, 3D Head Scan by Lee Perry-Smith (CC-BY 3.0)
- **Source:** Lee Perry-Smith / Ten24 (`Infinite, 3D Head Scan`, sourced via Three.js examples `LeePerrySmith.glb`)
- **License:** Creative Commons Attribution 3.0 Unported (CC BY 3.0) — https://creativecommons.org/licenses/by/3.0/
- **Attribution:** *"Infinite, 3D Head Scan" by Lee Perry-Smith (Infinite-Realities), licensed under CC BY 3.0. Surface detail and skin albedo/normal maps were RBF-aligned and re-baked onto the ICT-FaceKit UV layout.*
- **Used for:** High-frequency skin pore normal detail and photogrammetry skin texture base (`tex/face_albedo.webp`, `tex/face_normal.webp`, `tex/back_albedo.webp`, `tex/back_normal.webp`).

## 3. Blender Studio Human Base Meshes v1.0.0 (CC0 1.0)
- **Source:** Blender Studio (`human_base_meshes_bundle_v1.0.0`, `GEO-body_female_realistic` and `GEO-body_male_realistic`)
- **License:** CC0 1.0 Universal (Public Domain Dedication) — https://creativecommons.org/publicdomain/zero/1.0/
- **Used for:** Landmark-fitted semantic gender and anthropometric PCA calibration axes (`semantic_axes.json`).
