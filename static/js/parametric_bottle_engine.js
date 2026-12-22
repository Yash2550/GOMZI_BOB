/**
 * GOMZI BOB PRO V13.0 — Parametric Bottle & Dropper Engine
 * Builds realistic pharmaceutical & supplement bottles:
 *   - packer_bottle (Capsule / Tablet HDPE & PET bottles)
 *   - liquid_bottle (Narrow-neck liquid supplement bottles)
 *   - dropper_bottle (Glass/PET dropper bottle with collar + ribbed pipette cap + rubber bulb)
 */
(function (global) {
  'use strict';

  const WORLD_SCALE = 1 / 160.0;

  function resolveBottleParams(preset, styleOverride) {
    const diaMm = Number(preset?.dia || preset?.dia_mm || preset?.w_mm) || 54;
    const hMm = Number(preset?.h || preset?.h_mm) || 102;
    const style = (styleOverride && styleOverride !== 'auto')
      ? String(styleOverride).toLowerCase()
      : String(preset?.style || 'packer_bottle').toLowerCase();

    const isDropper = style.includes('dropper');
    const isLiquid = style.includes('liquid');

    const shoulderMm = Number(preset?.shoulder_h || preset?.shoulder_h_mm) || Math.round(hMm * (isLiquid ? 0.16 : 0.15));
    const capMm = Number(preset?.cap_h || preset?.cap_h_mm) || Math.round(hMm * (isDropper ? 0.25 : 0.16));
    const neckDiaMm = Number(preset?.neck_dia || preset?.neck_dia_mm) || Math.round(diaMm * (isDropper ? 0.45 : (isLiquid ? 0.42 : 0.68)));
    const capDiaMm = Number(preset?.cap_dia || preset?.cap_dia_mm) || Math.round(neckDiaMm + 4);

    const bodyR = (diaMm * 0.5) * WORLD_SCALE;
    const totalH = hMm * WORLD_SCALE;
    const capH = capMm * WORLD_SCALE;
    const shoulderH = shoulderMm * WORLD_SCALE;
    const neckR = (neckDiaMm * 0.5) * WORLD_SCALE;
    const capR = (capDiaMm * 0.5) * WORLD_SCALE;

    const bodyTopY = Math.max(capH * 1.3, totalH - capH);
    const heelH = Math.max(0.018, totalH * 0.045);
    const labelBotY = heelH + 0.008;
    const labelTopY = Math.max(labelBotY + 0.06, bodyTopY - shoulderH);

    return {
      style,
      isDropper,
      isLiquid,
      diaMm,
      hMm,
      bodyR,
      totalH,
      capH,
      shoulderH,
      neckR,
      capR,
      bodyTopY,
      heelH,
      labelBotY,
      labelTopY,
      labelH: labelTopY - labelBotY,
    };
  }

  function buildBottleBodyGeo(THREE, p) {
    const pts = [];
    pts.push(new THREE.Vector2(0.0, p.totalH * 0.008));
    pts.push(new THREE.Vector2(p.bodyR * 0.78, p.totalH * 0.008));
    pts.push(new THREE.Vector2(p.bodyR * 0.88, 0.0));

    // Rounded heel
    const heelSteps = 6;
    for (let i = 1; i <= heelSteps; i++) {
      const t = i / heelSteps;
      const r = p.bodyR * (0.88 + 0.12 * Math.sin(t * Math.PI * 0.5));
      pts.push(new THREE.Vector2(r, p.heelH * t));
    }

    // Printable cylindrical wall
    pts.push(new THREE.Vector2(p.bodyR, p.labelBotY));
    pts.push(new THREE.Vector2(p.bodyR, p.labelTopY));

    // Smooth pharmaceutical/liquid shoulder
    const shSteps = 12;
    const shPow = p.isLiquid ? 0.78 : (p.isDropper ? 0.70 : 0.85);
    for (let i = 1; i <= shSteps; i++) {
      const t = i / shSteps;
      const blend = 0.5 - 0.5 * Math.cos(Math.pow(t, shPow) * Math.PI);
      const r = p.bodyR + (p.neckR - p.bodyR) * blend;
      pts.push(new THREE.Vector2(r, p.labelTopY + p.shoulderH * t));
    }

    // Neck ring & finish
    const yNeckTop = p.bodyTopY + p.capH * 0.28;
    pts.push(new THREE.Vector2(p.neckR * 1.07, p.bodyTopY));
    pts.push(new THREE.Vector2(p.neckR * 1.07, p.bodyTopY + p.capH * 0.06));
    pts.push(new THREE.Vector2(p.neckR, p.bodyTopY + p.capH * 0.08));
    pts.push(new THREE.Vector2(p.neckR, yNeckTop));
    pts.push(new THREE.Vector2(p.neckR * 0.76, yNeckTop));
    pts.push(new THREE.Vector2(p.neckR * 0.76, p.heelH));
    pts.push(new THREE.Vector2(0.0, p.heelH));

    const geo = new THREE.LatheGeometry(pts, 72, Math.PI, Math.PI * 2);
    geo.computeVertexNormals();
    return geo;
  }

  function buildBottleClosure(THREE, p, capMat, bulbMat) {
    const grp = new THREE.Group();
    grp.name = 'BottleClosure';
    const yBase = p.bodyTopY + 0.001;

    if (p.isDropper) {
      // Threaded collar
      const collarH = p.capH * 0.42;
      const collarGeo = new THREE.CylinderGeometry(p.capR, p.capR * 1.03, collarH, 64);
      const collar = new THREE.Mesh(collarGeo, capMat);
      collar.position.y = yBase + collarH * 0.5;
      collar.name = 'DropperCollar';
      grp.add(collar);

      // Rubber pipette bulb (lathe profile)
      const bulbR = p.capR * 0.62;
      const bulbH = p.capH * 0.58;
      const bPts = [
        new THREE.Vector2(bulbR * 0.92, 0),
        new THREE.Vector2(bulbR * 0.96, bulbH * 0.15),
        new THREE.Vector2(bulbR * 0.88, bulbH * 0.45),
        new THREE.Vector2(bulbR * 0.76, bulbH * 0.76),
        new THREE.Vector2(bulbR * 0.45, bulbH * 0.94),
        new THREE.Vector2(0.0, bulbH),
      ];
      const bulbGeo = new THREE.LatheGeometry(bPts, 48);
      bulbGeo.computeVertexNormals();
      const bulb = new THREE.Mesh(bulbGeo, bulbMat || capMat);
      bulb.position.y = yBase + collarH * 0.96;
      bulb.name = 'DropperBulb';
      grp.add(bulb);
    } else {
      // Packer / Liquid ribbed screw cap
      const capGeo = new THREE.CylinderGeometry(p.capR * 0.97, p.capR * 1.02, p.capH, 64);
      const capMesh = new THREE.Mesh(capGeo, capMat);
      capMesh.position.y = yBase + p.capH * 0.5;
      capMesh.name = 'BottleCap';
      grp.add(capMesh);

      const topDisc = new THREE.Mesh(
        new THREE.CylinderGeometry(p.capR * 0.90, p.capR * 0.97, p.capH * 0.08, 48),
        capMat
      );
      topDisc.position.y = yBase + p.capH * 1.03;
      topDisc.name = 'BottleCapCrown';
      grp.add(topDisc);
    }
    return grp;
  }

  function buildBottleLabelGeo(THREE, p) {
    const segTheta = 72;
    const segY = 12;
    const labelR = p.bodyR + 0.0022;
    const geo = new THREE.CylinderGeometry(labelR, labelR, p.labelH, segTheta, segY, true, Math.PI, Math.PI * 2);
    const uv = geo.getAttribute('uv');
    if (uv) {
      for (let i = 0; i < uv.count; i++) {
        uv.setY(i, 1.0 - uv.getY(i));
      }
      uv.needsUpdate = true;
    }
    geo.computeVertexNormals();
    return geo;
  }

  function buildParametricBottleGroup(THREE, preset, styleOverride, materials) {
    const p = resolveBottleParams(preset, styleOverride);
    const grp = new THREE.Group();
    grp.name = 'ParametricBottleRoot';
    grp.userData.packagingCategory = 'bottle';
    grp.userData.bottleParams = p;

    const bodyMat = materials?.bodyMat || new THREE.MeshPhysicalMaterial({
      color: p.isDropper ? 0x3b2314 : 0x1e293b,
      roughness: p.isDropper ? 0.14 : 0.34,
      metalness: 0.04,
      clearcoat: p.isDropper ? 0.6 : 0.2,
    });
    const capMat = materials?.lidMat || new THREE.MeshPhysicalMaterial({
      color: 0x111827,
      roughness: 0.38,
      metalness: 0.08,
    });
    const bulbMat = new THREE.MeshPhysicalMaterial({
      color: 0x18181b,
      roughness: 0.72,
      metalness: 0.0,
    });
    const labelMat = materials?.labelMat || bodyMat;

    const bodyMesh = new THREE.Mesh(buildBottleBodyGeo(THREE, p), bodyMat);
    bodyMesh.name = 'BottleBody';
    bodyMesh.castShadow = true;
    bodyMesh.receiveShadow = true;
    grp.add(bodyMesh);

    const closure = buildBottleClosure(THREE, p, capMat, bulbMat);
    grp.add(closure);

    const labelMesh = new THREE.Mesh(buildBottleLabelGeo(THREE, p), labelMat);
    labelMesh.name = 'BottleLabelBand';
    labelMesh.position.y = p.labelBotY + p.labelH * 0.5;
    labelMesh.rotation.y = Math.PI * 0.5;
    grp.add(labelMesh);

    return grp;
  }

  global.GomziParametricBottles = {
    WORLD_SCALE,
    resolveBottleParams,
    buildParametricBottleGroup,
  };
})(typeof window !== 'undefined' ? window : globalThis);
