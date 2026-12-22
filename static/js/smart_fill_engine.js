/**
 * GOMZI BOB PRO — Three.js Smart Product Filling, Scoop, Seal, Inspection & Animation Engine
 * Renders conforming internal product (powder / capsules / tablets / gummies / liquid),
 * serving-sized scoop, induction foil seal, open/exploded cap modes, X-ray & cross-section,
 * and lightweight particle filling animation without touching exterior jar geometry or labels.
 */
(function (global) {
  'use strict';

  const WORLD_SCALE = 1 / 160.0; // matches parametric_jar_engine.js
  const _powderTexCache = {};

  function _seededRand(seed) {
    let s = (seed >>> 0) || 1337;
    return () => {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }

  function getPowderAlbedoTexture(THREE, colorHex, textureType, repeatCount = 5) {
    const key = `alb_${colorHex}_${String(textureType || 'fine_powder').toLowerCase()}_${repeatCount}`;
    if (_powderTexCache[key]) return _powderTexCache[key];

    const size = 512;
    const cvs = document.createElement('canvas');
    cvs.width = size;
    cvs.height = size;
    const ctx = cvs.getContext('2d');
    const base = new THREE.Color(colorHex || '#ECE8DF');
    const br = Math.round(base.r * 255);
    const bg = Math.round(base.g * 255);
    const bb = Math.round(base.b * 255);

    const img = ctx.createImageData(size, size);
    const d = img.data;
    const rng = _seededRand(String(textureType || '').length * 577 + br + bg + bb);
    const amp = textureType === 'crystalline' ? 22 : (textureType === 'granular' ? 18 : 13);

    for (let i = 0; i < size * size; i++) {
      let delta = (rng() - 0.5) * amp;
      if (textureType === 'crystalline' && rng() > 0.91) delta += 12;
      // Subtle radial-free soft variation so white powder never clips flat
      const scale = 0.90;
      const p = i * 4;
      d[p] = Math.max(0, Math.min(255, Math.round(br * scale + delta)));
      d[p + 1] = Math.max(0, Math.min(255, Math.round(bg * scale + delta)));
      d[p + 2] = Math.max(0, Math.min(255, Math.round(bb * scale + delta)));
      d[p + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);

    const tex = new THREE.CanvasTexture(cvs);
    tex.encoding = THREE.sRGBEncoding;
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatCount, repeatCount);
    _powderTexCache[key] = tex;
    return tex;
  }

  function getPowderBumpTexture(THREE, textureType, repeatCount = 5) {
    const key = `${String(textureType || 'fine_powder').toLowerCase()}_${repeatCount}`;
    if (_powderTexCache[key]) return _powderTexCache[key];

    const size = 512;
    const cvs = document.createElement('canvas');
    cvs.width = size;
    cvs.height = size;
    const ctx = cvs.getContext('2d');
    const img = ctx.createImageData(size, size);
    const d = img.data;
    const rng = _seededRand(String(textureType || '').length * 919 + 42);

    const contrast = textureType === 'crystalline' ? 88 : (textureType === 'granular' ? 76 : (textureType === 'protein_fluffy' ? 52 : 60));
    for (let i = 0; i < size * size; i++) {
      let n = (rng() - 0.5) * contrast;
      if (textureType === 'crystalline' && rng() > 0.90) n += 55;
      if (textureType === 'protein_fluffy') n *= 0.90;
      const v = Math.max(0, Math.min(255, Math.round(128 + n)));
      const p = i * 4;
      d[p] = v;
      d[p + 1] = v;
      d[p + 2] = v;
      d[p + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);

    const tex = new THREE.CanvasTexture(cvs);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatCount, repeatCount);
    _powderTexCache[key] = tex;
    return tex;
  }

  function _surfaceOffset(nx, nz, surfaceShape, maxH, hasScoop = false) {
    const r = Math.min(1.0, Math.hypot(nx, nz));
    const clump = (Math.sin(nx * 7.5 + 0.4) * Math.cos(nz * 6.8 - 0.3) + 0.5 * Math.sin(nx * 14.0 - nz * 11.0)) * maxH * 0.015;
    const scoopDip = hasScoop ? Math.exp(-((nx + 0.16) ** 2 + (nz - 0.02) ** 2) * 7.0) * maxH * 0.07 : 0.0;
    if (surfaceShape === 'flat_settled') {
      return clump * 0.55 - scoopDip;
    }
    if (surfaceShape === 'scoop_depression') {
      const dip = Math.exp(-((nx - 0.18) ** 2 + (nz - 0.05) ** 2) * 5.0) * maxH * 0.10;
      const ridge = Math.exp(-((nx + 0.25) ** 2 + (nz + 0.1) ** 2) * 3.5) * maxH * 0.045;
      return ridge - dip + clump * 0.7 - scoopDip * 0.5;
    }
    // natural_mound
    const mound = (1.0 - r * r) * maxH * 0.075;
    return mound + clump - scoopDip;
  }

  function buildPowderMesh(THREE, jarParams, fillCfg, fillFracOverride = null, hasScoop = false) {
    const wallT = (fillCfg?.cavity?.wall_mm || 2.2) * WORLD_SCALE;
    const internalR = Math.max(0.05, jarParams.bodyR - wallT - 0.002);
    const baseY = jarParams.heelH + 0.004;
    const maxWallH = Math.max(0.05, (jarParams.labelTopY - baseY));
    const frac = fillFracOverride !== null ? fillFracOverride : Math.max(0.0, Math.min(0.98, (fillCfg?.fill_pct ?? 78) / 100.0));
    if (frac <= 0.005) return null;

    const fillH = Math.max(0.015, maxWallH * frac);
    const shape = fillCfg?.visual?.surface_shape || 'natural_mound';
    const texType = fillCfg?.visual?.texture_type || 'fine_powder';
    const colorHex = fillCfg?.visual?.powder_color || '#F5F3EE';
    const roughness = Math.max(0.86, Math.min(0.97, Number(fillCfg?.visual?.roughness ?? 0.92)));

    const repeatCount = Math.max(3, Math.round(internalR * 18));
    const bump = getPowderBumpTexture(THREE, texType, repeatCount);
    const albedo = getPowderAlbedoTexture(THREE, colorHex, texType, repeatCount);
    const mat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: albedo,
      roughness,
      metalness: 0.0,
      envMapIntensity: 0.10,
      bumpMap: bump,
      bumpScale: texType === 'crystalline' ? 0.014 : (texType === 'granular' ? 0.011 : 0.008),
    });

    const grp = new THREE.Group();
    grp.name = 'SmartFillPowder';
    grp.renderOrder = 0;

    // Conforming side cylinder (slightly inset to avoid z-fighting with transparent walls)
    const sideGeo = new THREE.CylinderGeometry(internalR, internalR * 0.98, fillH, 64, 1, true);
    const sideMesh = new THREE.Mesh(sideGeo, mat);
    sideMesh.position.y = baseY + fillH * 0.5;
    sideMesh.castShadow = true;
    sideMesh.receiveShadow = true;
    grp.add(sideMesh);

    // Bottom disc
    const botGeo = new THREE.CircleGeometry(internalR * 0.98, 48);
    botGeo.rotateX(Math.PI * 0.5);
    const botMesh = new THREE.Mesh(botGeo, mat);
    botMesh.position.y = baseY;
    grp.add(botMesh);

    // Sculpted polar top surface mesh (+Y upward winding + subtle inner-wall AO vertex shading)
    const radSegs = 24;
    const angSegs = 64;
    const pos = [];
    const uvs = [];
    const cols = [];
    const idx = [];
    for (let ir = 0; ir <= radSegs; ir++) {
      const rf = ir / radSegs;
      const ao = rf > 0.78 ? 1.0 - (rf - 0.78) * 0.45 : (0.98 + 0.02 * (1.0 - rf));
      for (let ia = 0; ia <= angSegs; ia++) {
        const th = (ia / angSegs) * Math.PI * 2;
        const nx = Math.cos(th) * rf;
        const nz = Math.sin(th) * rf;
        const dy = _surfaceOffset(nx, nz, shape, maxWallH, hasScoop) * Math.min(1.0, frac * 2.5);
        pos.push(nx * internalR, baseY + fillH + dy, nz * internalR);
        uvs.push(0.5 + nx * 0.5, 0.5 + nz * 0.5);
        const micro = 0.96 + 0.04 * Math.sin(nx * 19.0 + nz * 23.0);
        cols.push(ao * micro, ao * micro, ao * micro);
      }
    }
    const stride = angSegs + 1;
    for (let ir = 0; ir < radSegs; ir++) {
      for (let ia = 0; ia < angSegs; ia++) {
        const a = ir * stride + ia;
        const b = a + 1;
        const c = (ir + 1) * stride + ia;
        const d = c + 1;
        // Counter-clockwise from above (+Y normal)
        idx.push(a, b, c, b, d, c);
      }
    }
    const topGeo = new THREE.BufferGeometry();
    topGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    topGeo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    topGeo.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3));
    topGeo.setIndex(idx);
    topGeo.computeVertexNormals();
    const topMesh = new THREE.Mesh(topGeo, mat);
    topMesh.receiveShadow = true;
    topMesh.castShadow = true;
    grp.add(topMesh);

    grp.userData.fillTopY = baseY + fillH;
    grp.userData.internalR = internalR;
    grp.userData.powderMat = mat;
    return grp;
  }

  function buildSolidUnitsMesh(THREE, jarParams, fillCfg, fillFracOverride = null) {
    const form = fillCfg?.form || 'capsules';
    const wallT = (fillCfg?.cavity?.wall_mm || 2.2) * WORLD_SCALE;
    const internalR = Math.max(0.05, jarParams.bodyR - wallT - 0.004);
    const baseY = jarParams.heelH + 0.008;
    const maxWallH = Math.max(0.05, jarParams.labelTopY - baseY);
    const frac = fillFracOverride !== null ? fillFracOverride : Math.max(0.0, Math.min(0.96, (fillCfg?.fill_pct ?? 70) / 100.0));
    if (frac <= 0.02) return null;

    const fillH = maxWallH * frac;
    const count = Math.max(12, Math.min(160, Math.round(140 * frac)));
    const color1 = new THREE.Color(fillCfg?.visual?.powder_color || '#EAE6DD').convertSRGBToLinear();

    let geo;
    if (form === 'tablets') {
      geo = new THREE.CylinderGeometry(0.028, 0.028, 0.014, 14);
    } else if (form === 'gummies') {
      geo = new THREE.BoxGeometry(0.036, 0.026, 0.036);
    } else {
      // Capsule pill shape using Sphere + Cylinder approximation via LatheGeometry
      const cPts = [
        new THREE.Vector2(0.0, -0.032),
        new THREE.Vector2(0.015, -0.028),
        new THREE.Vector2(0.016, -0.015),
        new THREE.Vector2(0.016, 0.015),
        new THREE.Vector2(0.015, 0.028),
        new THREE.Vector2(0.0, 0.032),
      ];
      geo = new THREE.LatheGeometry(cPts, 12);
    }

    const mat = new THREE.MeshPhysicalMaterial({
      color: color1,
      roughness: form === 'gummies' ? 0.42 : 0.25,
      metalness: 0.0,
      clearcoat: form === 'gummies' ? 0.3 : 0.65,
      clearcoatRoughness: 0.18,
    });

    const inst = new THREE.InstancedMesh(geo, mat, count);
    inst.name = `SmartFill_${form}`;
    inst.castShadow = true;
    inst.receiveShadow = true;

    const rng = _seededRand(count * 31 + 7);
    const dummy = new THREE.Object3D();
    const safeR = Math.max(0.02, internalR - 0.032);

    for (let i = 0; i < count; i++) {
      const rad = Math.sqrt(rng()) * safeR;
      const ang = rng() * Math.PI * 2;
      const py = baseY + 0.016 + (i / count) * Math.max(0.01, fillH - 0.028);
      dummy.position.set(Math.cos(ang) * rad, py, Math.sin(ang) * rad);
      dummy.rotation.set(rng() * Math.PI, rng() * Math.PI, rng() * Math.PI);
      dummy.updateMatrix();
      inst.setMatrixAt(i, dummy.matrix);
    }
    inst.instanceMatrix.needsUpdate = true;

    const grp = new THREE.Group();
    grp.name = 'SmartFillUnits';
    grp.add(inst);
    grp.userData.fillTopY = baseY + fillH;
    grp.userData.internalR = internalR;
    return grp;
  }

  function buildLiquidMesh(THREE, jarParams, fillCfg, fillFracOverride = null) {
    const wallT = (fillCfg?.cavity?.wall_mm || 2.2) * WORLD_SCALE;
    const internalR = Math.max(0.05, jarParams.bodyR - wallT - 0.002);
    const baseY = jarParams.heelH + 0.004;
    const maxWallH = Math.max(0.05, jarParams.labelTopY - baseY);
    const frac = fillFracOverride !== null ? fillFracOverride : Math.max(0.0, Math.min(0.96, (fillCfg?.fill_pct ?? 85) / 100.0));
    if (frac <= 0.01) return null;

    const fillH = maxWallH * frac;
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(fillCfg?.visual?.powder_color || '#EE8A2E').convertSRGBToLinear(),
      roughness: 0.08,
      metalness: 0.0,
      transmission: 0.72,
      transparent: true,
      opacity: 0.88,
      ior: 1.34,
    });
    const geo = new THREE.CylinderGeometry(internalR, internalR * 0.98, fillH, 48);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.name = 'SmartFillLiquid';
    mesh.position.y = baseY + fillH * 0.5;
    const grp = new THREE.Group();
    grp.add(mesh);
    grp.userData.fillTopY = baseY + fillH;
    grp.userData.internalR = internalR;
    return grp;
  }

  function buildScoopGroup(THREE, jarParams, fillCfg, options) {
    const sc = fillCfg?.scoop;
    if (!sc?.enabled || options?.scoopVisible === false) return null;

    const bowlR = Math.max(0.04, (sc.bowl_r_mm || 14) * WORLD_SCALE);
    const bowlH = Math.max(0.05, (sc.bowl_h_mm || 18) * WORLD_SCALE);
    const handleLen = Math.max(0.08, (sc.handle_len_mm || 30) * WORLD_SCALE);

    const scoopColor = options?.scoopColor || '#D7DFDA';
    const isClear = (options?.scoopStyle === 'transparent');
    const mat = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color(scoopColor).convertSRGBToLinear(),
      roughness: isClear ? 0.16 : 0.44,
      metalness: 0.0,
      transparent: isClear,
      opacity: isClear ? 0.62 : 1.0,
      clearcoat: isClear ? 0.35 : 0.08,
      envMapIntensity: 0.45,
    });

    const grp = new THREE.Group();
    grp.name = 'SmartScoop';
    grp.renderOrder = 1;

    // True hollow LatheGeometry cup (outer wall, rounded lip, inner cavity, curved bottom)
    const wallT = Math.max(0.006, bowlR * 0.11);
    const inR = Math.max(0.015, bowlR - wallT);
    const halfH = bowlH * 0.5;
    const cupPts = [
      new THREE.Vector2(0.0, -halfH),
      new THREE.Vector2(bowlR * 0.72, -halfH),
      new THREE.Vector2(bowlR * 0.90, -halfH + wallT * 0.9),
      new THREE.Vector2(bowlR, halfH - wallT * 0.4),
      new THREE.Vector2(bowlR - wallT * 0.25, halfH),
      new THREE.Vector2(inR + wallT * 0.25, halfH),
      new THREE.Vector2(inR, halfH - wallT * 0.4),
      new THREE.Vector2(inR * 0.85, -halfH + wallT * 1.1),
      new THREE.Vector2(0.0, -halfH + wallT * 1.0),
    ];
    const cupGeo = new THREE.LatheGeometry(cupPts, 32);
    cupGeo.computeVertexNormals();
    const cup = new THREE.Mesh(cupGeo, mat);
    cup.castShadow = true;
    grp.add(cup);

    // Ergonomic tapered handle + rounded thumb grip tip
    const hShape = new THREE.Shape();
    const hw = bowlR * 0.16;
    hShape.moveTo(0, -hw * 0.85);
    hShape.lineTo(handleLen * 0.82, -hw * 0.65);
    hShape.quadraticCurveTo(handleLen, 0, handleLen * 0.82, hw * 0.65);
    hShape.lineTo(0, hw * 0.85);
    hShape.closePath();
    const handleGeo = new THREE.ExtrudeGeometry(hShape, {
      depth: Math.max(0.008, bowlH * 0.13),
      bevelEnabled: true,
      bevelThickness: 0.003,
      bevelSize: 0.003,
      bevelSegments: 2,
    });
    handleGeo.rotateX(Math.PI * 0.5);
    const handle = new THREE.Mesh(handleGeo, mat);
    handle.position.set(bowlR * 0.92, halfH - wallT * 0.3, 0);
    handle.castShadow = true;
    grp.add(handle);

    if (options?.scoopFillState && options.scoopFillState !== 'empty') {
      const inR = Math.max(0.014, bowlR - Math.max(0.006, bowlR * 0.11) - 0.001);
      const moundH = options.scoopFillState === 'heaped' ? bowlH * 0.28 : bowlH * 0.07;
      // Share the exact same authoritative powder material as the jar powder
      const pMat = options?.powderMat || new THREE.MeshStandardMaterial({
        color: new THREE.Color(fillCfg?.visual?.powder_color || '#F5F3EE').convertSRGBToLinear(),
        roughness: 0.92,
        metalness: 0.0,
      });
      const mound = new THREE.Mesh(new THREE.SphereGeometry(inR, 24, 14, 0, Math.PI * 2, 0, Math.PI * 0.5), pMat);
      mound.scale.set(1.0, moundH / Math.max(0.01, inR), 1.0);
      mound.position.y = bowlH * 0.28;
      mound.receiveShadow = true;
      grp.add(mound);
    }

    const placement = options?.scoopPlacement || 'inside_powder';
    if (placement === 'beside_jar') {
      grp.position.set(jarParams.bodyR + bowlR * 2.2 + 0.08, bowlH * 0.5, 0.06);
      grp.rotation.set(0, -0.35, 0);
    } else {
      // Nestled naturally onto the powder surface with slight tilt & zero floating gap
      const fillTopY = options?.fillTopY ?? (jarParams.heelH + jarParams.labelH * 0.72);
      const internalR = Math.max(0.06, jarParams.bodyR - 0.025);
      const maxX = Math.max(0.0, internalR - bowlR - 0.02);
      grp.position.set(-maxX * 0.28, Math.min(jarParams.labelTopY - bowlH * 0.2, fillTopY + bowlH * 0.02), 0.02);
      grp.rotation.set(0.14, 0.35, -0.34);
      // Clamp scale slightly if jar is ultra-mini
      if (bowlR * 2.4 > internalR * 1.8) {
        const s = (internalR * 1.5) / (bowlR * 2.4);
        grp.scale.setScalar(Math.max(0.55, s));
      }
    }
    return grp;
  }

  function buildInductionSealMesh(THREE, jarParams, sealState) {
    if (!sealState || sealState === 'none' || sealState === 'removed') return null;
    const sealR = Math.max(0.04, jarParams.neckR * 0.98);
    const mat = new THREE.MeshStandardMaterial({
      color: 0xd8dce0,
      roughness: 0.28,
      metalness: 0.76,
      side: THREE.DoubleSide,
    });
    const grp = new THREE.Group();
    grp.name = 'InductionFoilSeal';
    const y = jarParams.bodyTopY + jarParams.capH * 0.365;

    if (sealState === 'peeled') {
      const halfGeo = new THREE.CircleGeometry(sealR, 40, 0, Math.PI * 1.15);
      halfGeo.rotateX(-Math.PI * 0.5);
      const baseHalf = new THREE.Mesh(halfGeo, mat);
      baseHalf.position.y = y;
      grp.add(baseHalf);

      const flapGeo = new THREE.PlaneGeometry(sealR * 1.5, sealR * 0.95);
      const flap = new THREE.Mesh(flapGeo, mat);
      flap.position.set(0, y + sealR * 0.32, -sealR * 0.35);
      flap.rotation.x = -0.75;
      grp.add(flap);
    } else {
      const discGeo = new THREE.CircleGeometry(sealR, 48);
      discGeo.rotateX(-Math.PI * 0.5);
      const disc = new THREE.Mesh(discGeo, mat);
      disc.position.y = y;
      grp.add(disc);
    }
    return grp;
  }

  function applyCapAndInspectionState(THREE, jarGroup, bodyMeshes, lidMeshes, labelMeshes, jarParams, options) {
    const capState = options?.capState || 'closed';
    const inspMode = options?.inspectionMode || 'normal';
    const explodedOffset = capState === 'exploded' ? jarParams.capH * 2.2 : 0.0;

    // Position only the lid meshes (never move the jar container)
    lidMeshes.forEach((m) => {
      m.position.set(0, 0, 0);
      m.rotation.set(0, 0, 0);
      if (capState === 'open_lifted') {
        m.position.set(jarParams.capR * 0.45, jarParams.capH * 1.65, 0);
        m.rotation.set(0.18, 0.25, -0.32);
      } else if (capState === 'open_beside') {
        m.position.set(-(jarParams.bodyR + jarParams.capR + 0.14), -jarParams.bodyTopY, 0.08);
      } else if (capState === 'exploded') {
        m.position.set(0, explodedOffset, 0);
      }
    });

    const applyMatInsp = (m, isLabel) => {
      if (!m.material) return;
      if (!m.userData._origMatState) {
        m.userData._origMatState = {
          transparent: !!m.material.transparent,
          opacity: m.material.opacity ?? 1.0,
          wireframe: !!m.material.wireframe,
          depthWrite: m.material.depthWrite !== false,
          envMapIntensity: m.material.envMapIntensity ?? 0.78,
        };
      }
      const orig = m.userData._origMatState;
      m.material.clippingPlanes = null;
      m.renderOrder = (inspMode === 'transparent' || inspMode === 'xray') ? 2 : 0;
      if (inspMode === 'transparent') {
        m.material.transparent = true;
        m.material.opacity = isLabel ? 0.16 : 0.14;
        m.material.wireframe = false;
        m.material.depthWrite = false;
        m.material.envMapIntensity = 0.20;
      } else if (inspMode === 'xray') {
        m.material.transparent = true;
        m.material.opacity = isLabel ? 0.12 : 0.16;
        m.material.wireframe = !isLabel;
        m.material.depthWrite = false;
        m.material.envMapIntensity = 0.20;
      } else if (inspMode === 'cross_section') {
        m.material.transparent = orig.transparent;
        m.material.opacity = orig.opacity;
        m.material.wireframe = false;
        m.material.depthWrite = true;
        m.material.envMapIntensity = orig.envMapIntensity;
        m.material.clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, 0, -1), 0.0)];
      } else {
        m.material.transparent = orig.transparent;
        m.material.opacity = orig.opacity;
        m.material.wireframe = orig.wireframe;
        m.material.depthWrite = orig.depthWrite;
        m.material.envMapIntensity = orig.envMapIntensity;
      }
      m.material.needsUpdate = true;
    };

    bodyMeshes.forEach((m) => applyMatInsp(m, false));
    (labelMeshes || []).forEach((m) => applyMatInsp(m, true));
  }

  function buildSmartFillAttachment(THREE, jarGroup, jarParams, fillCfg, options, fillFracOverride = null) {
    if (!jarGroup || !jarParams || !fillCfg) return null;

    // Remove previous SmartFillAttachment if present
    const existing = jarGroup.getObjectByName('SmartFillAttachment');
    if (existing) jarGroup.remove(existing);

    const container = new THREE.Group();
    container.name = 'SmartFillAttachment';

    const hasScoop = (options?.scoopVisible !== false) && (options?.scoopPlacement !== 'beside_jar') && !!fillCfg?.scoop?.enabled;
    let contentGrp = null;
    const form = fillCfg.form || 'powder';
    if (form === 'capsules' || form === 'tablets' || form === 'gummies') {
      contentGrp = buildSolidUnitsMesh(THREE, jarParams, fillCfg, fillFracOverride);
    } else if (form === 'liquid') {
      contentGrp = buildLiquidMesh(THREE, jarParams, fillCfg, fillFracOverride);
    } else {
      contentGrp = buildPowderMesh(THREE, jarParams, fillCfg, fillFracOverride, hasScoop);
    }
    if (contentGrp) {
      container.add(contentGrp);
    }

    const scoopGrp = buildScoopGroup(THREE, jarParams, fillCfg, {
      ...options,
      fillTopY: contentGrp?.userData?.fillTopY,
      powderMat: contentGrp?.userData?.powderMat,
    });
    if (scoopGrp) {
      if (options?.capState === 'exploded') {
        scoopGrp.position.y = jarParams.bodyTopY + jarParams.capH * 0.85;
      }
      container.add(scoopGrp);
    }

    const sealMesh = buildInductionSealMesh(THREE, jarParams, options?.sealState || 'none');
    if (sealMesh) {
      if (options?.capState === 'exploded') {
        sealMesh.position.y += jarParams.capH * 1.15;
      }
      container.add(sealMesh);
    }

    jarGroup.add(container);
    return container;
  }

  function buildPowderStreamParticles(THREE, jarParams, fillCfg, progress) {
    if (progress <= 0.02 || progress >= 0.92) return null;
    const count = 140;
    const positions = new Float32Array(count * 3);
    const rng = _seededRand(Math.round(progress * 1000) + 71);
    const topStart = jarParams.bodyTopY + jarParams.capH * 1.45;
    const targetY = jarParams.heelH + jarParams.labelH * Math.max(0.05, progress * 0.8);
    const streamR = Math.max(0.025, jarParams.neckR * 0.22);

    for (let i = 0; i < count; i++) {
      const t = (i / count + progress * 2.5) % 1.0;
      const y = topStart - (topStart - targetY) * t;
      const spread = streamR * (0.35 + t * 0.85);
      const ang = rng() * Math.PI * 2;
      const rad = Math.sqrt(rng()) * spread;
      positions[i * 3] = Math.cos(ang) * rad;
      positions[i * 3 + 1] = y;
      positions[i * 3 + 2] = Math.sin(ang) * rad;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color: new THREE.Color(fillCfg?.visual?.powder_color || '#F5F3EE').convertSRGBToLinear(),
      size: Math.max(0.014, jarParams.bodyR * 0.035),
      transparent: true,
      opacity: 0.85,
      sizeAttenuation: true,
    });
    const pts = new THREE.Points(geo, mat);
    pts.name = 'SmartFillStreamParticles';
    return pts;
  }

  function applyFlexibleFillBulge(flexGroup, fillPct) {
    if (!flexGroup) return;
    const frac = Math.max(0.0, Math.min(1.0, Number(fillPct ?? 78) / 100.0));
    // Scale Z-depth smoothly between empty (0.45x) and high-fill (1.18x) without touching UVs
    const zScale = 0.45 + 0.73 * frac;
    flexGroup.scale.z = zScale;
  }

  global.GomziSmartFill = {
    getPowderBumpTexture,
    buildPowderMesh,
    buildSolidUnitsMesh,
    buildLiquidMesh,
    buildScoopGroup,
    buildInductionSealMesh,
    applyCapAndInspectionState,
    buildSmartFillAttachment,
    buildPowderStreamParticles,
    applyFlexibleFillBulge,
  };
})(typeof window !== 'undefined' ? window : globalThis);
