/**
 * GOMZI BOB PRO — Universal Parametric Flexible Packaging Engine
 * Authoritative shared Three.js mesh + independent UV island generator for:
 *   - Stand-Up Pouches (zipper, non-zipper, wide, tall)
 *   - Flat-Bottom / Box Pouches (5-panel)
 *   - Side-Gusset & Quad-Seal Pouches (5-panel + pleats/corner fins)
 *   - 4-Side Seal, 3-Side Seal, Pillow Sachets, and Stick Packs
 *
 * Zero cylindrical mapping, zero stretched edge texels, watertight edges,
 * smooth finite-difference normals, and independent per-panel UV islands [0..1].
 */
(function (global) {
  'use strict';

  const WORLD_SCALE = 0.005; // 1 mm = 0.005 world units

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function resolveStyle(catId, preset, styleOverride) {
    const raw = (styleOverride && styleOverride !== 'auto')
      ? styleOverride
      : (preset?.style || (catId === 'sachet' ? 'four_side_seal' : 'standup_zipper'));
    return String(raw).toLowerCase();
  }

  function resolveParams(catId, preset, styleOverride) {
    const style = resolveStyle(catId, preset, styleOverride);
    const isSachet = (catId === 'sachet') || style.includes('sachet') || style.includes('seal') && !style.includes('quad') || style === 'stick_pack';
    const wMm = Number(preset?.w) || (isSachet ? 80 : 165);
    const hMm = Number(preset?.h) || (isSachet ? 125 : 245);
    const dMm = Number(preset?.depth) || (isSachet ? 16 : 85);

    const topSealMm = Number(preset?.top_seal_mm) || (isSachet ? clamp(hMm * 0.08, 6, 14) : clamp(hMm * 0.065, 11, 24));
    const hasZipper = !isSachet
      && style !== 'standup_nozip'
      && style !== 'side_gusset'
      && style !== 'quad_seal'
      && (preset?.zipper !== false);
    const zipperMm = hasZipper ? (Number(preset?.zipper_mm) || clamp(hMm * 0.048, 9, 16)) : 0;
    const bottomSealMm = isSachet
      ? (Number(preset?.bottom_seal_mm) || clamp(hMm * 0.08, 6, 14))
      : clamp(hMm * 0.025, 4, 8);
    const rawSideSeal = preset?.side_seal_mm;
    const sideSealMm = (style === 'stick_pack' || style === 'pillow_sachet')
      ? 0
      : (rawSideSeal !== undefined && rawSideSeal !== null && Number.isFinite(Number(rawSideSeal))
        ? Number(rawSideSeal)
        : (isSachet ? clamp(wMm * 0.085, 5, 10) : clamp(wMm * 0.042, 4, 12)));
    const fillLevel = clamp(Number(preset?.fill_level ?? 0.82), 0.25, 1.0);

    return {
      catId,
      style,
      isSachet,
      wMm,
      hMm,
      dMm,
      w: wMm * WORLD_SCALE,
      h: hMm * WORLD_SCALE,
      d: dMm * WORLD_SCALE,
      topSealMm,
      zipperMm,
      bottomSealMm,
      sideSealMm,
      hasZipper,
      fillLevel,
      topSealFrac: clamp(topSealMm / hMm, 0.03, 0.18),
      zipperFrac: clamp(zipperMm / hMm, 0.0, 0.12),
      botSealFrac: clamp(bottomSealMm / hMm, 0.015, 0.18),
      sideSealFrac: clamp(sideSealMm / wMm, 0.0, 0.16),
    };
  }

  // Build an indexed BufferGeometry from a regular (segX+1) x (segY+1) grid of {x,y,z,u,v}
  function buildGridGeometry(THREE, grid, segX, segY, flipWinding) {
    const count = grid.length;
    const positions = new Float32Array(count * 3);
    const uvs = new Float32Array(count * 2);
    for (let i = 0; i < count; i++) {
      const p = grid[i];
      positions[i * 3] = p.x;
      positions[i * 3 + 1] = p.y;
      positions[i * 3 + 2] = p.z;
      uvs[i * 2] = p.u;
      uvs[i * 2 + 1] = p.v;
    }
    const indices = [];
    const stride = segX + 1;
    for (let iy = 0; iy < segY; iy++) {
      for (let ix = 0; ix < segX; ix++) {
        const c1 = iy * stride + ix;
        const c2 = c1 + 1;
        const n1 = (iy + 1) * stride + ix;
        const n2 = n1 + 1;
        if (!flipWinding) {
          indices.push(c1, c2, n1, c2, n2, n1);
        } else {
          indices.push(c1, n1, c2, c2, n1, n2);
        }
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    geo.computeVertexNormals();
    return geo;
  }

  function makeMesh(THREE, geo, name, slotKey, materialRole) {
    const mat = new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      roughness: materialRole === 'seal' ? 0.36 : 0.58,
      metalness: 0.0,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.name = name;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData = {
      slotKey,
      materialRole, // 'printable' | 'seal' | 'gusset'
      isFlexiblePackagingPart: true,
    };
    return mesh;
  }

  // Stand-up Doypack depth profile (normalized nx in [0..1], ny in [0..1])
  function evalDoypackHalfZ(nx, ny, p) {
    const seamHalfZ = 0.0018;
    const x0 = p.sideSealFrac;
    const x1 = 1.0 - p.sideSealFrac;
    const yZipBot = 1.0 - p.topSealFrac - p.zipperFrac;
    const yTopSeal = 1.0 - p.topSealFrac;

    let ux = 0.0;
    let xBell = 0.0;
    if (nx > x0 && nx < x1) {
      ux = (nx - x0) / Math.max(1e-4, x1 - x0);
      xBell = Math.pow(Math.max(0, Math.sin(ux * Math.PI)), p.style === 'wide_standup' ? 0.50 : 0.62);
    }

    let yBell = 0.0;
    if (ny >= yTopSeal) {
      yBell = 0.0;
    } else if (ny >= yZipBot && p.zipperFrac > 0.001) {
      const tZip = (ny - yZipBot) / Math.max(1e-4, yTopSeal - yZipBot);
      const baseTaper = (1.0 - tZip) * 0.14;
      const rib1 = Math.exp(-Math.pow((tZip - 0.36) / 0.11, 2)) * 0.022;
      const rib2 = Math.exp(-Math.pow((tZip - 0.68) / 0.10, 2)) * 0.016;
      yBell = baseTaper + (rib1 + rib2) / Math.max(0.08, p.d * 0.5);
    } else if (ny <= 0.15) {
      const tBot = ny / 0.15;
      yBell = 0.72 + 0.28 * Math.sin(tBot * Math.PI * 0.5);
      if (ny < 0.03) {
        yBell *= (0.88 + 0.12 * (ny / 0.03));
      }
    } else {
      const tMid = (ny - 0.15) / Math.max(1e-4, yZipBot - 0.15);
      yBell = 1.0 - 0.85 * Math.pow(Math.max(0, tMid), 1.22);
    }

    const zCore = (p.d * 0.52 * p.fillLevel) * xBell * yBell;

    // Subtle natural corner folds near gusset & zipper pinch (never exaggerated)
    let fold = 0.0;
    if (xBell > 0.04 && ny > 0.03 && ny < yZipBot) {
      const vRel = (ny - 0.03) / Math.max(1e-4, yZipBot - 0.03);
      const cL = Math.exp(-Math.pow((ux - 0.15 * (1.0 - vRel)) / 0.085, 2)) * Math.sin(vRel * Math.PI * 3.0);
      const cR = Math.exp(-Math.pow(((1.0 - ux) - 0.15 * (1.0 - vRel)) / 0.085, 2)) * Math.sin(vRel * Math.PI * 3.0);
      fold = 0.0038 * (cL + cR) * (1.0 - 0.65 * vRel) * Math.min(1.0, yBell * 1.4);
    }

    // Heat-seal vertical micro-crimp on top flange
    let topCrimp = 0.0;
    if (ny > yTopSeal) {
      const fade = (ny - yTopSeal) / Math.max(1e-4, 1.0 - yTopSeal);
      topCrimp = 0.0018 * fade * Math.sin(nx * Math.PI * 56.0);
    }

    return seamHalfZ + zCore + fold + topCrimp;
  }

  function evalDoypackPos(nx, ny, sign, p) {
    const hw = p.w * 0.5;
    const hh = p.h * 0.5;
    const yTopSeal = 1.0 - p.topSealFrac;
    const widthScale = ny < yTopSeal ? (1.0 - 0.022 * Math.sin(ny * Math.PI * 0.85)) : 0.985;
    const notchPos = 1.0 - p.topSealFrac * 0.55;
    const notch = Math.exp(-Math.pow((ny - notchPos) / 0.010, 2)) * (0.018 * p.w);
    const edgeTuck = notch * (Math.max(0.0, 1.0 - nx / 0.04) + Math.max(0.0, 1.0 - (1.0 - nx) / 0.04));
    const x = (-hw + nx * p.w) * widthScale + (nx < 0.5 ? edgeTuck : -edgeTuck);
    const y = -hh + ny * p.h;
    const z = sign * evalDoypackHalfZ(nx, ny, p);
    return { x, y, z };
  }

  function buildStandupPouchGroup(THREE, p) {
    const grp = new THREE.Group();
    const x0 = p.sideSealFrac;
    const x1 = 1.0 - p.sideSealFrac;
    const y0 = p.botSealFrac;
    const y1 = 1.0 - p.topSealFrac - p.zipperFrac;
    const yTopSeal = 1.0 - p.topSealFrac;

    const buildBand = (nxStart, nxEnd, nyStart, nyEnd, segX, segY, isFront, name, slotKey, role) => {
      const grid = [];
      const sign = isFront ? 1.0 : -1.0;
      for (let iy = 0; iy <= segY; iy++) {
        const ty = iy / segY;
        const ny = nyStart + (nyEnd - nyStart) * ty;
        for (let ix = 0; ix <= segX; ix++) {
          const tx = ix / segX;
          const nx = nxStart + (nxEnd - nxStart) * tx;
          const pos = evalDoypackPos(nx, ny, sign, p);
          const u = isFront ? tx : (1.0 - tx);
          const v = 1.0 - ty;
          grid.push({ x: pos.x, y: pos.y, z: pos.z, u, v });
        }
      }
      const geo = buildGridGeometry(THREE, grid, segX, segY, !isFront);
      return makeMesh(THREE, geo, name, slotKey, role);
    };

    // 1. Independent Printable Front & Back Panels (strictly inside seals & below zipper!)
    grp.add(buildBand(x0, x1, y0, y1, 44, 48, true, 'FrontPrintablePanel', 'front', 'printable'));
    grp.add(buildBand(x0, x1, y0, y1, 44, 48, false, 'BackPrintablePanel', 'back', 'printable'));

    // 2. Top Seal + Zipper Closure (independent seal material/UV, never stretches front label!)
    if (p.zipperFrac > 0.001) {
      grp.add(buildBand(x0, x1, y1, yTopSeal, 40, 8, true, 'FrontZipperBand', 'seal', 'seal'));
      grp.add(buildBand(x0, x1, y1, yTopSeal, 40, 8, false, 'BackZipperBand', 'seal', 'seal'));
    }
    grp.add(buildBand(0, 1, yTopSeal, 1.0, 48, 8, true, 'FrontTopSeal', 'seal', 'seal'));
    grp.add(buildBand(0, 1, yTopSeal, 1.0, 48, 8, false, 'BackTopSeal', 'seal', 'seal'));

    // 3. Bottom Lip Seal Bands (front & back)
    grp.add(buildBand(x0, x1, 0, y0, 44, 4, true, 'FrontBottomLip', 'seal', 'seal'));
    grp.add(buildBand(x0, x1, 0, y0, 44, 4, false, 'BackBottomLip', 'seal', 'seal'));

    // 4. Left & Right Side Seal Fins
    if (p.sideSealFrac > 0.001) {
      grp.add(buildBand(0, x0, 0, yTopSeal, 4, 52, true, 'FrontLeftSeal', 'seal', 'seal'));
      grp.add(buildBand(0, x0, 0, yTopSeal, 4, 52, false, 'BackLeftSeal', 'seal', 'seal'));
      grp.add(buildBand(x1, 1.0, 0, yTopSeal, 4, 52, true, 'FrontRightSeal', 'seal', 'seal'));
      grp.add(buildBand(x1, 1.0, 0, yTopSeal, 4, 52, false, 'BackRightSeal', 'seal', 'seal'));
    }

    // 5. Concave W-Fold Bottom Gusset (independent UV island)
    const gSegX = 44;
    const gSegZ = 12;
    const gGrid = [];
    const hh = p.h * 0.5;
    for (let ig = 0; ig <= gSegZ; ig++) {
      const tg = ig / gSegZ;
      const arch = Math.sin(tg * Math.PI);
      for (let ix = 0; ix <= gSegX; ix++) {
        const nx = ix / gSegX;
        const pf = evalDoypackPos(nx, 0, 1.0, p);
        const pb = evalDoypackPos(nx, 0, -1.0, p);
        const ux = clamp((nx - x0) / Math.max(1e-4, x1 - x0), 0, 1);
        const xBell = (nx > x0 && nx < x1) ? Math.sin(ux * Math.PI) : 0.0;
        const gz = pf.z + (pb.z - pf.z) * tg;
        const gy = -hh + (p.d * 0.26) * arch * xBell;
        gGrid.push({ x: pf.x, y: gy, z: gz, u: nx, v: tg });
      }
    }
    const gGeo = buildGridGeometry(THREE, gGrid, gSegX, gSegZ, true);
    grp.add(makeMesh(THREE, gGeo, 'BottomGusset', 'gusset', 'gusset'));

    // 6. Watertight Perimeter Edge Cap (left, top, right)
    const rimPts = [];
    const nEdge = 48;
    for (let iy = 0; iy < nEdge; iy++) {
      const ny = iy / nEdge;
      rimPts.push([evalDoypackPos(1, ny, 1, p), evalDoypackPos(1, ny, -1, p)]);
    }
    for (let ix = nEdge; ix > 0; ix--) {
      const nx = ix / nEdge;
      rimPts.push([evalDoypackPos(nx, 1, 1, p), evalDoypackPos(nx, 1, -1, p)]);
    }
    for (let iy = nEdge; iy >= 0; iy--) {
      const ny = iy / nEdge;
      rimPts.push([evalDoypackPos(0, ny, 1, p), evalDoypackPos(0, ny, -1, p)]);
    }
    const rGrid = [];
    for (let i = 0; i < rimPts.length; i++) {
      const u = i / Math.max(1, rimPts.length - 1);
      rGrid.push({ x: rimPts[i][0].x, y: rimPts[i][0].y, z: rimPts[i][0].z, u, v: 0 });
    }
    for (let i = 0; i < rimPts.length; i++) {
      const u = i / Math.max(1, rimPts.length - 1);
      rGrid.push({ x: rimPts[i][1].x, y: rimPts[i][1].y, z: rimPts[i][1].z, u, v: 1 });
    }
    const rGeo = buildGridGeometry(THREE, rGrid, rimPts.length - 1, 1, true);
    grp.add(makeMesh(THREE, rGeo, 'PouchSealRim', 'seal', 'seal'));

    return grp;
  }

  // 5-Panel Box / Flat-Bottom / Side-Gusset / Quad-Seal Pouch
  function buildFivePanelPouchGroup(THREE, p) {
    const grp = new THREE.Group();
    const hw = p.w * 0.5;
    const hh = p.h * 0.5;
    const hd = p.d * 0.5;
    const yTopSeal = 1.0 - p.topSealFrac;
    const yPrintTop = 1.0 - p.topSealFrac - p.zipperFrac;
    const yPrintBot = p.botSealFrac;
    const isSideGusset = (p.style === 'side_gusset');
    const isQuad = (p.style === 'quad_seal');

    const evalBoxPoint = (face, uNorm, vNorm) => {
      // Top converges cleanly into sealed flange above yPrintTop
      const y = -hh + vNorm * p.h;
      let zScale = 1.0;
      if (vNorm > yTopSeal) zScale = 0.04;
      else if (vNorm > yPrintTop) {
        const t = (vNorm - yPrintTop) / Math.max(1e-4, yTopSeal - yPrintTop);
        zScale = 1.0 - t * 0.96;
      }
      const swell = Math.sin(clamp(vNorm / Math.max(0.1, yPrintTop), 0, 1) * Math.PI) * 0.06 * p.fillLevel;
      const curHd = hd * zScale;

      if (face === 'front' || face === 'back') {
        const sign = face === 'front' ? 1 : -1;
        const x = -hw + uNorm * p.w;
        const faceBowel = Math.sin(uNorm * Math.PI) * (0.04 * p.d * p.fillLevel) * zScale;
        const z = sign * (curHd + faceBowel + swell * p.d * 0.25);
        return { x, y, z };
      }
      // Left or right side gusset
      const xSign = face === 'right' ? 1 : -1;
      const z = -curHd + uNorm * (2.0 * curHd);
      let pleat = 0.0;
      if (isSideGusset) {
        const centerDist = Math.abs(uNorm - 0.5) * 2.0; // 0 at center crease, 1 at corner
        pleat = -(1.0 - centerDist) * (p.w * 0.16) * (0.35 + 0.65 * vNorm);
      } else {
        pleat = Math.sin(uNorm * Math.PI) * (0.025 * p.w * p.fillLevel) * zScale;
      }
      const x = xSign * (hw + pleat);
      return { x, y, z };
    };

    const buildPanel = (face, v0, v1, segU, segV, flip, name, slotKey, role) => {
      const grid = [];
      for (let iy = 0; iy <= segV; iy++) {
        const tv = iy / segV;
        const vNorm = v0 + (v1 - v0) * tv;
        for (let ix = 0; ix <= segU; ix++) {
          const tu = ix / segU;
          const pt = evalBoxPoint(face, tu, vNorm);
          const u = (face === 'back' || face === 'left') ? (1.0 - tu) : tu;
          grid.push({ x: pt.x, y: pt.y, z: pt.z, u, v: 1.0 - tv });
        }
      }
      return makeMesh(THREE, buildGridGeometry(THREE, grid, segU, segV, flip), name, slotKey, role);
    };

    // Printable panels
    grp.add(buildPanel('front', yPrintBot, yPrintTop, 36, 40, false, 'FrontPrintablePanel', 'front', 'printable'));
    grp.add(buildPanel('back', yPrintBot, yPrintTop, 36, 40, true, 'BackPrintablePanel', 'back', 'printable'));
    grp.add(buildPanel('left', yPrintBot, yPrintTop, 20, 40, false, 'LeftSidePanel', 'left', 'printable'));
    grp.add(buildPanel('right', yPrintBot, yPrintTop, 20, 40, true, 'RightSidePanel', 'right', 'printable'));

    // Bottom lip + Zipper + Top seal bands
    grp.add(buildPanel('front', 0, yPrintBot, 36, 4, false, 'FrontBottomSeal', 'seal', 'seal'));
    grp.add(buildPanel('back', 0, yPrintBot, 36, 4, true, 'BackBottomSeal', 'seal', 'seal'));
    grp.add(buildPanel('left', 0, yPrintBot, 20, 4, false, 'LeftBottomSeal', 'seal', 'seal'));
    grp.add(buildPanel('right', 0, yPrintBot, 20, 4, true, 'RightBottomSeal', 'seal', 'seal'));

    if (p.zipperFrac > 0.001) {
      grp.add(buildPanel('front', yPrintTop, yTopSeal, 36, 6, false, 'FrontZipperBand', 'seal', 'seal'));
      grp.add(buildPanel('back', yPrintTop, yTopSeal, 36, 6, true, 'BackZipperBand', 'seal', 'seal'));
      grp.add(buildPanel('left', yPrintTop, yTopSeal, 16, 6, false, 'LeftZipperBand', 'seal', 'seal'));
      grp.add(buildPanel('right', yPrintTop, yTopSeal, 16, 6, true, 'RightZipperBand', 'seal', 'seal'));
    }

    grp.add(buildPanel('front', yTopSeal, 1.0, 36, 6, false, 'FrontTopSeal', 'seal', 'seal'));
    grp.add(buildPanel('back', yTopSeal, 1.0, 36, 6, true, 'BackTopSeal', 'seal', 'seal'));
    grp.add(buildPanel('left', yTopSeal, 1.0, 12, 6, false, 'LeftTopSeal', 'seal', 'seal'));
    grp.add(buildPanel('right', yTopSeal, 1.0, 12, 6, true, 'RightTopSeal', 'seal', 'seal'));

    // Flat Bottom Gusset
    const bGrid = [];
    for (let iz = 0; iz <= 16; iz++) {
      const tz = iz / 16;
      for (let ix = 0; ix <= 24; ix++) {
        const tx = ix / 24;
        const pf = evalBoxPoint('front', tx, 0);
        const pb = evalBoxPoint('back', tx, 0);
        bGrid.push({
          x: pf.x,
          y: -hh,
          z: pf.z + (pb.z - pf.z) * tz,
          u: tx,
          v: tz,
        });
      }
    }
    grp.add(makeMesh(THREE, buildGridGeometry(THREE, bGrid, 24, 16, true), 'BottomGusset', 'gusset', 'gusset'));

    // Quad-Seal corner fins
    if (isQuad) {
      const finW = p.sideSealFrac * p.w * 0.85 || 0.02;
      [[-hw, hd], [hw, hd], [-hw, -hd], [hw, -hd]].forEach(([cx, cz], idx) => {
        const finGeo = new THREE.BoxGeometry(finW * 0.45, p.h * (1.0 - p.topSealFrac), finW * 0.45);
        const fin = makeMesh(THREE, finGeo, `QuadSealFin_${idx}`, 'seal', 'seal');
        fin.position.set(cx, -p.h * p.topSealFrac * 0.5, cz);
        grp.add(fin);
      });
    }

    return grp;
  }

  // Sachets (4-Side Seal, 3-Side Seal, Pillow Sachet, Stick Pack) — NO zipper, NO stand-up gusset
  function buildSachetGroup(THREE, p) {
    const grp = new THREE.Group();
    const hw = p.w * 0.5;
    const hh = p.h * 0.5;
    const seamHalfZ = 0.0014;
    const isStickOrPillow = (p.style === 'stick_pack' || p.style === 'pillow_sachet');
    const x0 = isStickOrPillow ? 0.0 : p.sideSealFrac;
    const x1 = isStickOrPillow ? 1.0 : (1.0 - p.sideSealFrac);
    const y0 = p.botSealFrac;
    const y1 = 1.0 - p.topSealFrac;

    const evalSachetPos = (nx, ny, sign) => {
      const notchPos = 1.0 - p.topSealFrac * 0.65;
      const notch = (!isStickOrPillow) ? Math.exp(-Math.pow((ny - notchPos) / 0.011, 2)) * (0.02 * p.w) : 0;
      const edgeTuck = notch * (Math.max(0.0, 1.0 - nx / 0.04) + Math.max(0.0, 1.0 - (1.0 - nx) / 0.04));
      const x = -hw + nx * p.w + (nx < 0.5 ? edgeTuck : -edgeTuck);
      const y = -hh + ny * p.h;

      let yInf = 0.0;
      if (ny > y0 && ny < y1) {
        const vy = clamp((ny - y0) / Math.max(1e-4, y1 - y0), 0, 1);
        yInf = Math.pow(Math.max(0, Math.sin(vy * Math.PI)), isStickOrPillow ? 0.48 : 0.66);
      }
      let xInf = 0.0;
      if (isStickOrPillow) {
        xInf = Math.pow(Math.max(0, Math.sin(clamp(nx, 0, 1) * Math.PI)), 0.55);
      } else if (nx > x0 && nx < x1) {
        const ux = clamp((nx - x0) / Math.max(1e-4, x1 - x0), 0, 1);
        xInf = Math.pow(Math.max(0, Math.sin(ux * Math.PI)), 0.72);
      }

      const belly = (p.d * 0.62 * p.fillLevel) * xInf * yInf;
      const topMask = clamp((ny - y1) / Math.max(1e-4, 1.0 - y1), 0, 1);
      const botMask = clamp((y0 - ny) / Math.max(1e-4, y0), 0, 1);
      const crimpV = (topMask + botMask) * 0.0020 * Math.sin(nx * Math.PI * (isStickOrPillow ? 32 : 56));
      let crimpS = 0.0;
      if (!isStickOrPillow && p.sideSealFrac > 0.001) {
        const sideM = Math.max(clamp((x0 - nx) / x0, 0, 1), clamp((nx - x1) / x0, 0, 1));
        crimpS = sideM * (1.0 - Math.max(topMask, botMask)) * 0.0014 * Math.sin(ny * Math.PI * 52.0);
      }

      const z = sign * (seamHalfZ + belly + crimpV + crimpS);
      return { x, y, z };
    };

    const buildBand = (nxStart, nxEnd, nyStart, nyEnd, segX, segY, isFront, name, slotKey, role) => {
      const grid = [];
      const sign = isFront ? 1.0 : -1.0;
      for (let iy = 0; iy <= segY; iy++) {
        const ty = iy / segY;
        const ny = nyStart + (nyEnd - nyStart) * ty;
        for (let ix = 0; ix <= segX; ix++) {
          const tx = ix / segX;
          const nx = nxStart + (nxEnd - nxStart) * tx;
          const pos = evalSachetPos(nx, ny, sign);
          grid.push({ x: pos.x, y: pos.y, z: pos.z, u: isFront ? tx : (1.0 - tx), v: 1.0 - ty });
        }
      }
      return makeMesh(THREE, buildGridGeometry(THREE, grid, segX, segY, !isFront), name, slotKey, role);
    };

    // Printable Front & Back Panels
    grp.add(buildBand(x0, x1, y0, y1, 40, 44, true, 'FrontPrintablePanel', 'front', 'printable'));
    grp.add(buildBand(x0, x1, y0, y1, 40, 44, false, 'BackPrintablePanel', 'back', 'printable'));

    // Top & Bottom Crimp Seals
    grp.add(buildBand(0, 1, y1, 1.0, 44, 6, true, 'FrontTopSeal', 'seal', 'seal'));
    grp.add(buildBand(0, 1, y1, 1.0, 44, 6, false, 'BackTopSeal', 'seal', 'seal'));
    grp.add(buildBand(0, 1, 0, y0, 44, 6, true, 'FrontBottomSeal', 'seal', 'seal'));
    grp.add(buildBand(0, 1, 0, y0, 44, 6, false, 'BackBottomSeal', 'seal', 'seal'));

    // Side Seals (for 4-side & 3-side seal sachets)
    if (!isStickOrPillow && p.sideSealFrac > 0.001) {
      grp.add(buildBand(0, x0, y0, y1, 4, 44, true, 'FrontLeftSeal', 'seal', 'seal'));
      grp.add(buildBand(0, x0, y0, y1, 4, 44, false, 'BackLeftSeal', 'seal', 'seal'));
      if (p.style !== 'three_side_seal') {
        grp.add(buildBand(x1, 1.0, y0, y1, 4, 44, true, 'FrontRightSeal', 'seal', 'seal'));
        grp.add(buildBand(x1, 1.0, y0, y1, 4, 44, false, 'BackRightSeal', 'seal', 'seal'));
      }
    }

    // Back fin seam on Stick Pack / Pillow Sachet
    if (isStickOrPillow) {
      const finGeo = new THREE.BoxGeometry(0.004, p.h * 0.94, 0.016);
      const fin = makeMesh(THREE, finGeo, 'BackFinSeam', 'seal', 'seal');
      fin.position.set(0, 0, -p.d * 0.34 * p.fillLevel);
      grp.add(fin);
    }

    return grp;
  }

  function buildFlexiblePackagingGroup(THREE, catId, preset, styleOverride) {
    const p = resolveParams(catId, preset, styleOverride);
    let grp;
    if (p.isSachet) {
      grp = buildSachetGroup(THREE, p);
    } else if (p.style === 'flat_bottom' || p.style === 'side_gusset' || p.style === 'quad_seal') {
      grp = buildFivePanelPouchGroup(THREE, p);
    } else {
      grp = buildStandupPouchGroup(THREE, p);
    }
    grp.userData.flexibleParams = p;
    return grp;
  }

  // Diagnostic UV Checkerboard + Orientation Grid generator
  function buildUvDiagnosticCanvas(labelText, bgHex, w = 1024, h = 1024) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    const ctx = c.getContext('2d');
    ctx.fillStyle = bgHex || '#1e293b';
    ctx.fillRect(0, 0, w, h);

    const cells = 8;
    const cw = w / cells;
    const ch = h / cells;
    for (let r = 0; r < cells; r++) {
      for (let col = 0; col < cells; col++) {
        if ((r + col) % 2 === 0) {
          ctx.fillStyle = 'rgba(255,255,255,0.16)';
          ctx.fillRect(col * cw, r * ch, cw, ch);
        }
        ctx.strokeStyle = 'rgba(255,255,255,0.35)';
        ctx.lineWidth = 2;
        ctx.strokeRect(col * cw, r * ch, cw, ch);
      }
    }

    // Center circle to detect non-uniform UV stretch
    ctx.strokeStyle = '#a3e635';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.arc(w * 0.5, h * 0.5, Math.min(w, h) * 0.24, 0, Math.PI * 2);
    ctx.stroke();

    // Boundary border
    ctx.strokeStyle = '#facc15';
    ctx.lineWidth = 10;
    ctx.strokeRect(5, 5, w - 10, h - 10);

    // Orientation text & TOP arrow
    ctx.fillStyle = '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = `700 ${Math.round(Math.min(w, h) * 0.08)}px Inter, Arial, sans-serif`;
    ctx.fillText(labelText || 'PANEL', w * 0.5, h * 0.5);
    ctx.font = `700 ${Math.round(Math.min(w, h) * 0.055)}px Inter, Arial, sans-serif`;
    ctx.fillStyle = '#a3e635';
    ctx.fillText('▲ TOP', w * 0.5, h * 0.10);
    ctx.fillStyle = '#38bdf8';
    ctx.fillText('▼ BOTTOM', w * 0.5, h * 0.90);
    return c;
  }

  // Programmatic UV & Mesh Validator for automated regression tests
  function validatePackagingGroup(grp) {
    const report = { meshes: [], totalTriangles: 0, errors: [] };
    if (!grp) {
      report.errors.push('Group is null');
      return report;
    }
    grp.traverse((node) => {
      if (!node.isMesh || !node.geometry) return;
      const geo = node.geometry;
      const pos = geo.getAttribute('position');
      const uv = geo.getAttribute('uv');
      const idx = geo.getIndex();
      if (!pos || !uv) {
        report.errors.push(`${node.name}: missing position or uv attribute`);
        return;
      }
      let minU = Infinity, maxU = -Infinity, minV = Infinity, maxV = -Infinity;
      for (let i = 0; i < uv.count; i++) {
        const u = uv.getX(i), v = uv.getY(i);
        if (!Number.isFinite(u) || !Number.isFinite(v)) {
          report.errors.push(`${node.name}: non-finite UV at ${i}`);
          break;
        }
        if (u < -0.001 || u > 1.001 || v < -0.001 || v > 1.001) {
          report.errors.push(`${node.name}: out-of-range UV (${u}, ${v})`);
          break;
        }
        minU = Math.min(minU, u); maxU = Math.max(maxU, u);
        minV = Math.min(minV, v); maxV = Math.max(maxV, v);
      }
      const triCount = idx ? (idx.count / 3) : (pos.count / 3);
      report.totalTriangles += triCount;
      report.meshes.push({
        name: node.name,
        slotKey: node.userData?.slotKey || 'unknown',
        materialRole: node.userData?.materialRole || 'unknown',
        triangles: triCount,
        uvSpan: [Number((maxU - minU).toFixed(3)), Number((maxV - minV).toFixed(3))],
      });
    });
    return report;
  }

  global.GomziFlexiblePackaging = {
    WORLD_SCALE,
    resolveStyle,
    resolveParams,
    buildFlexiblePackagingGroup,
    buildUvDiagnosticCanvas,
    validatePackagingGroup,
  };
})(typeof window !== 'undefined' ? window : globalThis);
