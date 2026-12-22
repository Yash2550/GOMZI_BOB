/**
 * GOMZI BOB PRO — Universal Parametric 3D Jar & Closure Engine
 * Builds manufacturer-proportioned supplement jars (50g - 6kg) with:
 *   - Smooth multi-step rounded heel & shoulder transitions
 *   - Tamper-evident neck collar
 *   - Ribbed or smooth screw closures matched to neck diameter
 *   - Ergonomic side handles for 4kg/5kg/6kg bulk tubs
 *   - Explicit flipY=false cylindrical label UV mapping strictly inside printable wall
 *   - Same-scale multi-capacity comparison lineup
 */
(function (global) {
  'use strict';

  const WORLD_SCALE = 1 / 160.0; // 160mm = 1.0 scene unit

  function resolveJarParams(preset, styleOverride) {
    const diaMm = Number(preset?.dia) || 138;
    const hMm = Number(preset?.h) || 208;
    const shoulderMm = Number(preset?.shoulder_h) || Math.round(hMm * 0.125);
    const capMm = Number(preset?.cap_h) || Math.round(hMm * 0.14);
    const capDiaMm = Number(preset?.cap_dia) || Math.round(diaMm * 0.85);
    const neckDiaMm = Number(preset?.neck_dia) || Math.round(capDiaMm * 0.92);
    const seamGapMm = Number(preset?.seam_gap_mm) || 6.0;
    const style = (styleOverride && styleOverride !== 'auto')
      ? String(styleOverride).toLowerCase()
      : String(preset?.style || 'broad_shoulder').toLowerCase();
    const capStyle = String(preset?.cap_style || 'ribbed_screw').toLowerCase();

    const bodyR = (diaMm * 0.5) * WORLD_SCALE;
    const totalH = hMm * WORLD_SCALE;
    const capH = capMm * WORLD_SCALE;
    const capR = (capDiaMm * 0.5) * WORLD_SCALE;
    const neckR = (neckDiaMm * 0.5) * WORLD_SCALE;
    const shoulderH = shoulderMm * WORLD_SCALE;
    const bodyTopY = Math.max(capH * 1.4, totalH - capH);
    const heelH = Math.max(0.025, totalH * 0.045);
    const labelBotY = heelH;
    const labelTopY = Math.max(labelBotY + 0.08, bodyTopY - shoulderH);
    const labelH = labelTopY - labelBotY;

    return {
      diaMm,
      hMm,
      shoulderMm,
      capMm,
      capDiaMm,
      neckDiaMm,
      seamGapMm,
      style,
      capStyle,
      bodyR,
      totalH,
      capH,
      capR,
      neckR,
      shoulderH,
      bodyTopY,
      heelH,
      labelBotY,
      labelTopY,
      labelH,
    };
  }

  function buildBodyLatheGeometry(THREE, p) {
    const pts = [];
    // Recessed ground-contact foot
    pts.push(new THREE.Vector2(0.0, p.totalH * 0.008));
    pts.push(new THREE.Vector2(p.bodyR * 0.80, p.totalH * 0.008));
    pts.push(new THREE.Vector2(p.bodyR * 0.90, 0.0));

    // Smooth 6-step rounded heel transition into printable wall
    const heelSteps = 6;
    for (let i = 1; i <= heelSteps; i++) {
      const t = i / heelSteps;
      const ease = Math.sin(t * Math.PI * 0.5);
      const r = p.bodyR * (0.90 + 0.10 * ease);
      const y = p.heelH * t;
      pts.push(new THREE.Vector2(r, y));
    }

    // Molded lower & upper grip rings for short-wide / compact_preworkout / original_gomzi_tub / handle tubs
    const hasWallBead = (
      p.style === 'short_wide_tub' ||
      p.style === 'short_wide_jar' ||
      p.style === 'compact_preworkout' ||
      p.style === 'original_gomzi_tub' ||
      p.style === 'handle_jar'
    );
    if (hasWallBead) {
      pts.push(new THREE.Vector2(p.bodyR * 1.006, p.labelBotY - 0.002));
    }
    pts.push(new THREE.Vector2(p.bodyR, p.labelBotY));

    // Printable cylindrical body wall
    pts.push(new THREE.Vector2(p.bodyR, p.labelTopY));
    if (hasWallBead) {
      pts.push(new THREE.Vector2(p.bodyR * 1.006, p.labelTopY + 0.003));
    }

    // Variant-specific rounded shoulder transition
    const shSteps = 10;
    const shPow = p.style === 'short_wide_jar'
      ? 0.65
      : (p.style === 'compact_preworkout'
        ? 0.72
        : (p.style === 'original_gomzi_tub'
          ? 0.82
          : ((p.style === 'tall_cylindrical' || p.style === 'straight_body' || p.style === 'medium_tall_jar') ? 1.25 : 0.90)));
    for (let i = 1; i <= shSteps; i++) {
      const t = i / shSteps;
      const blend = 0.5 - 0.5 * Math.cos(Math.pow(t, shPow) * Math.PI);
      const r = p.bodyR + (p.neckR - p.bodyR) * blend;
      const y = p.labelTopY + p.shoulderH * t;
      pts.push(new THREE.Vector2(r, y));
    }

    // Tamper-evident collar ring & neck finish
    const yNeckTop = p.bodyTopY + p.capH * 0.36;
    const wallT = Math.max(0.014, Math.min(0.032, p.bodyR * 0.052));
    const innerNeckR = Math.max(0.03, p.neckR - wallT);
    const innerBodyR = Math.max(0.04, p.bodyR - wallT);
    const innerBaseY = Math.max(p.totalH * 0.025, p.heelH * 0.72);

    pts.push(new THREE.Vector2(p.neckR * 1.045, p.bodyTopY));
    pts.push(new THREE.Vector2(p.neckR * 1.045, p.bodyTopY + p.capH * 0.08));
    pts.push(new THREE.Vector2(p.neckR, p.bodyTopY + p.capH * 0.10));
    pts.push(new THREE.Vector2(p.neckR, yNeckTop));

    // Rounded top mouth lip -> true hollow interior wall & base
    pts.push(new THREE.Vector2(p.neckR - wallT * 0.25, yNeckTop + wallT * 0.22));
    pts.push(new THREE.Vector2(innerNeckR + wallT * 0.25, yNeckTop + wallT * 0.22));
    pts.push(new THREE.Vector2(innerNeckR, yNeckTop));
    pts.push(new THREE.Vector2(innerNeckR, p.bodyTopY));
    pts.push(new THREE.Vector2(innerBodyR, p.labelTopY));
    pts.push(new THREE.Vector2(innerBodyR, innerBaseY + wallT * 0.8));
    pts.push(new THREE.Vector2(innerBodyR - wallT * 0.7, innerBaseY));
    pts.push(new THREE.Vector2(0.0, innerBaseY));

    // Place lathe seam at -Z (back, phiStart = Math.PI) so +Z front is 100% seamless!
    const geo = new THREE.LatheGeometry(pts, 96, Math.PI, Math.PI * 2);
    geo.computeVertexNormals();
    return geo;
  }

  function buildClosureGeometry(THREE, p) {
    const segTheta = 128;
    const cs = String(p.capStyle || 'ribbed_screw').toLowerCase();
    const hasRibs = (cs !== 'smooth_cap');
    const isTamper = (cs === 'tamper_evident');
    const isWide = (cs === 'wide_mouth');
    const ribCount = Math.max(44, Math.min(92, Math.round(p.capDiaMm * (isWide ? 0.68 : 0.62))));
    const ribDepth = hasRibs ? Math.min(isWide ? 0.0045 : 0.0052, p.capR * 0.010) : 0.0;

    const yBase = p.bodyTopY + 0.001;
    const yTe = yBase + p.capH * 0.09;
    const ySkirt = yBase + p.capH * (isTamper ? 0.16 : 0.12);
    const yRibBot = yBase + p.capH * (isTamper ? 0.22 : 0.16);
    const yRibTop = yBase + p.capH * (cs === 'short_ribbed' ? 0.78 : 0.84);
    const yCrown = yBase + p.capH * 0.97;
    const yTop = yBase + p.capH;

    const rows = [
      { r: 0.0, y: yBase, rib: 0 },
      { r: isTamper ? p.capR * 1.015 : p.capR * 0.95, y: yBase, rib: 0 },
      ...(isTamper ? [{ r: p.capR * 1.015, y: yTe, rib: 0 }, { r: p.capR * 0.97, y: yTe + 0.001, rib: 0 }] : []),
      { r: p.capR, y: ySkirt, rib: 0.25 },
      { r: p.capR, y: yRibBot, rib: 1.0 },
      { r: p.capR, y: yRibTop, rib: 1.0 },
      { r: p.capR * (isWide ? 0.955 : 0.97), y: yCrown, rib: 0.18 },
      { r: p.capR * (isWide ? 0.86 : 0.88), y: yTop, rib: 0 },
      { r: 0.0, y: yTop, rib: 0 },
    ];

    const positions = [];
    const uvs = [];
    const indices = [];
    const stride = segTheta + 1;

    for (let iy = 0; iy < rows.length; iy++) {
      const row = rows[iy];
      const v = iy / (rows.length - 1);
      for (let ix = 0; ix <= segTheta; ix++) {
        const u = ix / segTheta;
        // Start seam at -Z (Math.PI) and wrap full 2*PI so +Z front has zero seam!
        const theta = Math.PI + u * Math.PI * 2;
        const ribWave = (row.rib > 0 && hasRibs)
          ? Math.pow(Math.max(0, Math.cos(theta * ribCount)), 2) * ribDepth * row.rib
          : 0.0;
        const rad = row.r + ribWave;
        positions.push(Math.sin(theta) * rad, row.y, Math.cos(theta) * rad);
        uvs.push(u, v);
      }
    }

    for (let iy = 0; iy < rows.length - 1; iy++) {
      for (let ix = 0; ix < segTheta; ix++) {
        const c1 = iy * stride + ix;
        const c2 = c1 + 1;
        const n1 = (iy + 1) * stride + ix;
        const n2 = n1 + 1;
        indices.push(c1, c2, n1, c2, n2, n1);
      }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    geo.computeVertexNormals();

    // Weld seam normals across ix=0 and ix=segTheta
    const normAttr = geo.getAttribute('normal');
    for (let iy = 0; iy < rows.length; iy++) {
      const i0 = iy * stride;
      const i1 = iy * stride + segTheta;
      const nx = (normAttr.getX(i0) + normAttr.getX(i1)) * 0.5;
      const ny = (normAttr.getY(i0) + normAttr.getY(i1)) * 0.5;
      const nz = (normAttr.getZ(i0) + normAttr.getZ(i1)) * 0.5;
      const ln = Math.hypot(nx, ny, nz) || 1.0;
      normAttr.setXYZ(i0, nx / ln, ny / ln, nz / ln);
      normAttr.setXYZ(i1, nx / ln, ny / ln, nz / ln);
    }
    normAttr.needsUpdate = true;
    return geo;
  }

  // Explicit cylindrical label wrap arc with flipY=false UV alignment (v=0 top, v=1 bottom)
  function buildLabelWrapGeometry(THREE, p) {
    const segU = 128;
    const segV = 8;
    const circumMm = Math.PI * Math.max(20, p.diaMm);
    const gapFrac = Math.max(0.015, Math.min(0.12, p.seamGapMm / circumMm));
    const arcSpan = Math.PI * 2 * (1.0 - gapFrac);
    const r = p.bodyR + 0.0025;

    const positions = [];
    const uvs = [];
    const indices = [];
    const stride = segU + 1;

    for (let iy = 0; iy <= segV; iy++) {
      const ty = iy / segV; // 0 = bottom (labelBotY), 1 = top (labelTopY)
      const y = p.labelBotY + p.labelH * ty;
      const v = 1.0 - ty; // flipY = false: v=0 at TOP, v=1 at BOTTOM
      for (let ix = 0; ix <= segU; ix++) {
        const u = ix / segU; // 0 = left edge (-X via -Z), 0.5 = front (+Z), 1 = right edge
        const theta = (u - 0.5) * arcSpan;
        positions.push(Math.sin(theta) * r, y, Math.cos(theta) * r);
        uvs.push(u, v);
      }
    }

    for (let iy = 0; iy < segV; iy++) {
      for (let ix = 0; ix < segU; ix++) {
        const c1 = iy * stride + ix;
        const c2 = c1 + 1;
        const n1 = (iy + 1) * stride + ix;
        const n2 = n1 + 1;
        indices.push(c1, c2, n1, c2, n2, n1);
      }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    geo.computeVertexNormals();
    return geo;
  }

  function buildParametricJarGroup(THREE, preset, styleOverride, materials) {
    const p = resolveJarParams(preset, styleOverride);
    const bodyMat = materials?.bodyMat || new THREE.MeshPhysicalMaterial({ color: 0x181a1c, roughness: 0.48 });
    const lidMat = materials?.lidMat || new THREE.MeshPhysicalMaterial({ color: 0x141618, roughness: 0.32 });
    const labelMat = materials?.labelMat || new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.42 });

    const root = new THREE.Group();
    root.userData.jarParams = p;

    const bodyMesh = new THREE.Mesh(buildBodyLatheGeometry(THREE, p), bodyMat);
    bodyMesh.name = 'ParametricBody';
    bodyMesh.castShadow = true;
    bodyMesh.receiveShadow = true;
    bodyMesh.userData.jarRole = 'body';
    root.add(bodyMesh);

    const capMesh = new THREE.Mesh(buildClosureGeometry(THREE, p), lidMat);
    capMesh.name = 'ParametricCap';
    capMesh.castShadow = true;
    capMesh.receiveShadow = true;
    capMesh.userData.jarRole = 'lid';
    root.add(capMesh);

    if (p.style === 'handle_jar') {
      const hOff = Math.max(0.12, p.bodyR * 0.26);
      const topAttachY = p.labelTopY + p.shoulderH * 0.18;
      const botAttachY = p.labelBotY + p.labelH * 0.22;
      const handleCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(p.bodyR * 0.88, topAttachY, 0),
        new THREE.Vector3(p.bodyR + hOff, topAttachY - 0.03, 0),
        new THREE.Vector3(p.bodyR + hOff * 1.04, (topAttachY + botAttachY) * 0.5, 0),
        new THREE.Vector3(p.bodyR + hOff * 0.94, botAttachY + 0.03, 0),
        new THREE.Vector3(p.bodyR * 0.90, botAttachY, 0),
      ]);
      const tubeR = Math.max(0.034, p.bodyR * 0.072);
      const handleMesh = new THREE.Mesh(new THREE.TubeGeometry(handleCurve, 32, tubeR, 18, false), bodyMat);
      handleMesh.name = 'ParametricHandle';
      handleMesh.castShadow = true;
      handleMesh.userData.jarRole = 'body';
      root.add(handleMesh);

      // Molded attachment bosses blending handle cleanly into body wall
      [[p.bodyR * 0.94, topAttachY], [p.bodyR * 0.95, botAttachY]].forEach(([bx, by], idx) => {
        const bossGeo = new THREE.SphereGeometry(tubeR * 1.35, 16, 12);
        const buv = bossGeo.getAttribute('uv');
        if (buv) {
          for (let i = 0; i < buv.count; i++) {
            buv.setXY(i, Math.min(1.0, Math.max(0.0, buv.getX(i))), Math.min(1.0, Math.max(0.0, buv.getY(i))));
          }
          buv.needsUpdate = true;
        }
        const boss = new THREE.Mesh(bossGeo, bodyMat);
        boss.name = `ParametricHandleBoss_${idx}`;
        boss.position.set(bx, by, 0);
        boss.userData.jarRole = 'body';
        root.add(boss);
      });
    }

    const labelMesh = new THREE.Mesh(buildLabelWrapGeometry(THREE, p), labelMat);
    labelMesh.name = 'ParametricLabel';
    labelMesh.receiveShadow = true;
    labelMesh.userData = { surfaceSlot: 'cylinder', jarRole: 'label' };
    root.add(labelMesh);

    // Center vertically for orbit target
    root.position.y = -p.totalH * 0.5;
    return root;
  }

  // Same-scale capacity comparison lineup on a shared ground plane (y = 0)
  function buildComparisonLineup(THREE, presets, materialsFactory) {
    const lineup = new THREE.Group();
    lineup.name = 'JarComparisonLineup';
    const items = [];
    let totalW = 0;
    const gap = 0.22;

    presets.forEach((pr, idx) => {
      const mats = materialsFactory ? materialsFactory(pr, idx) : null;
      const g = buildParametricJarGroup(THREE, pr, pr.style, mats);
      const p = g.userData.jarParams;
      // Place base at y = 0 for shared ground comparison
      g.position.y = 0;
      items.push({ group: g, params: p, preset: pr });
      totalW += p.bodyR * 2 + (idx > 0 ? gap : 0);
    });

    let curX = -totalW * 0.5;
    items.forEach((it) => {
      curX += it.params.bodyR;
      it.group.position.x = curX;
      curX += it.params.bodyR + gap;
      lineup.add(it.group);
    });
    return lineup;
  }

  function validateJarGroup(grp) {
    const report = { meshes: [], totalTriangles: 0, errors: [] };
    if (!grp) {
      report.errors.push('Group is null');
      return report;
    }
    const p = grp.userData?.jarParams;
    if (p) {
      if (p.labelBotY < p.heelH - 1e-4) report.errors.push('Label enters base heel');
      if (p.labelTopY > p.bodyTopY - p.shoulderH + 1e-4) report.errors.push('Label enters shoulder/cap');
    }
    grp.traverse((node) => {
      if (!node.isMesh || !node.geometry) return;
      const geo = node.geometry;
      const pos = geo.getAttribute('position');
      const uv = geo.getAttribute('uv');
      const idx = geo.getIndex();
      if (!pos || !uv) {
        report.errors.push(`${node.name}: missing position or uv`);
        return;
      }
      for (let i = 0; i < uv.count; i++) {
        const u = uv.getX(i), v = uv.getY(i);
        if (!Number.isFinite(u) || !Number.isFinite(v) || u < -0.001 || u > 1.001 || v < -0.001 || v > 1.001) {
          report.errors.push(`${node.name}: invalid UV (${u}, ${v})`);
          break;
        }
      }
      const triCount = idx ? idx.count / 3 : pos.count / 3;
      report.totalTriangles += triCount;
      report.meshes.push({ name: node.name, triangles: triCount });
    });
    return report;
  }

  global.GomziParametricJars = {
    WORLD_SCALE,
    resolveJarParams,
    buildParametricJarGroup,
    buildComparisonLineup,
    validateJarGroup,
  };
})(typeof window !== 'undefined' ? window : globalThis);
