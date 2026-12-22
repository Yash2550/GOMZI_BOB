/**
 * GOMZI BOB PRO V13.0 — Parametric 6-Panel Carton Engine
 * Builds folding cartons and display boxes with:
 *   - 6 independent face materials/UVs (Right, Left, Top, Bottom, Front, Back)
 *   - Crisp edge crease lines for folding-carton realism
 *   - Zero cylindrical label wrapping
 */
(function (global) {
  'use strict';

  const WORLD_SCALE = 0.011;

  function resolveCartonParams(preset) {
    const wMm = Number(preset?.w_mm || preset?.w || preset?.dia_mm) || 110;
    const hMm = Number(preset?.h_mm || preset?.h) || 170;
    const dMm = Number(preset?.depth_mm || preset?.depth) || 75;
    return {
      wMm,
      hMm,
      dMm,
      w: wMm * WORLD_SCALE,
      h: hMm * WORLD_SCALE,
      d: dMm * WORLD_SCALE,
      style: String(preset?.style || 'carton_box').toLowerCase(),
    };
  }

  function buildParametricCartonGroup(THREE, preset, materials) {
    const p = resolveCartonParams(preset);
    const grp = new THREE.Group();
    grp.name = 'ParametricCartonRoot';
    grp.userData.packagingCategory = 'box';
    grp.userData.cartonParams = p;

    const boardMat = materials?.bodyMat || new THREE.MeshStandardMaterial({
      color: 0xf8fafc,
      roughness: 0.62,
      metalness: 0.02,
    });
    const frontMat = materials?.frontMat || materials?.labelMat || boardMat;
    const backMat = materials?.backMat || frontMat;
    const sideMat = materials?.sideMat || boardMat;
    const topMat = materials?.topMat || boardMat;
    const bottomMat = materials?.bottomMat || boardMat;

    // Three.js BoxGeometry face material order: [+X Right, -X Left, +Y Top, -Y Bottom, +Z Front, -Z Back]
    const boxGeo = new THREE.BoxGeometry(p.w, p.h, p.d, 1, 1, 1);
    const faceMaterials = [sideMat, sideMat, topMat, bottomMat, frontMat, backMat];
    const cartonMesh = new THREE.Mesh(boxGeo, faceMaterials);
    cartonMesh.name = 'CartonSixPanelBody';
    cartonMesh.castShadow = true;
    cartonMesh.receiveShadow = true;
    grp.add(cartonMesh);

    // Subtle folding-carton crease lines along box edges
    const edgesGeo = new THREE.EdgesGeometry(boxGeo, 25);
    const edgesMat = new THREE.LineBasicMaterial({
      color: 0x000000,
      transparent: true,
      opacity: 0.14,
    });
    const creases = new THREE.LineSegments(edgesGeo, edgesMat);
    creases.name = 'CartonFoldCreases';
    grp.add(creases);

    return grp;
  }

  global.GomziParametricCartons = {
    WORLD_SCALE,
    resolveCartonParams,
    buildParametricCartonGroup,
  };
})(typeof window !== 'undefined' ? window : globalThis);
