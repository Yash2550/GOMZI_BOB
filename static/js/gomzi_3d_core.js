/* GOMZI BOB PRO V11.0 — Centralized Shared 3D Core Engine */
(function (global) {
  'use strict';

  function mmToPixels(mm, dpi) {
    return Math.round((Number(mm) * Number(dpi)) / 25.4);
  }

  function calculateArtwork(widthMm, heightMm, dpi) {
    const w = Number(widthMm);
    const h = Number(heightMm);
    const d = Number(dpi);
    if (!Number.isFinite(w) || !Number.isFinite(h) || !Number.isFinite(d) || w <= 0 || h <= 0 || d <= 0) {
      throw new Error('Invalid artwork dimensions');
    }
    return {
      widthMm: w,
      heightMm: h,
      dpi: d,
      aspectRatio: w / h,
      widthPx: mmToPixels(w, d),
      heightPx: mmToPixels(h, d),
    };
  }

  function disposeObject3D(root) {
    if (!root) return;
    const seenGeos = new Set();
    const seenMats = new Set();
    const seenTex = new Set();
    const texKeys = [
      'map', 'normalMap', 'roughnessMap', 'metalnessMap',
      'alphaMap', 'emissiveMap', 'aoMap', 'bumpMap', 'clearcoatNormalMap',
    ];
    root.traverse((node) => {
      if (node.geometry && !seenGeos.has(node.geometry) && typeof node.geometry.dispose === 'function') {
        seenGeos.add(node.geometry);
        node.geometry.dispose();
      }
      const mats = Array.isArray(node.material) ? node.material : [node.material];
      mats.forEach((m) => {
        if (!m || seenMats.has(m)) return;
        seenMats.add(m);
        texKeys.forEach((k) => {
          const tex = m[k];
          if (!tex || seenTex.has(tex)) return;
          seenTex.add(tex);
          try {
            if (typeof ImageBitmap !== 'undefined' && tex.image instanceof ImageBitmap && typeof tex.image.close === 'function') {
              tex.image.close();
            }
          } catch (_) {
            // ImageBitmap may already be detached or closed
          }
          if (typeof tex.dispose === 'function') tex.dispose();
        });
        if (typeof m.dispose === 'function') m.dispose();
      });
    });
  }

  function fitObjectToCamera(object3d, camera, controls, padding) {
    if (!object3d || !camera || !global.THREE) return null;
    const THREE = global.THREE;
    const pad = Number.isFinite(padding) ? padding : 1.18;
    object3d.updateWorldMatrix(true, true);
    const box = new THREE.Box3().setFromObject(object3d);
    if (box.isEmpty()) return null;
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const radius = sphere.radius;
    if (!Number.isFinite(radius) || radius <= 0) return null;

    const vFov = THREE.MathUtils.degToRad(camera.fov);
    const aspect = Math.max(0.2, camera.aspect || 1);
    const tanHalfV = Math.max(0.05, Math.tan(vFov / 2));
    const tanHalfH = Math.max(0.05, tanHalfV * aspect);

    // Project Box3 dimensions onto the camera frustum so the model fills ~78-84% of the limiting viewport axis
    const distV = (size.y * 0.5 * pad) / tanHalfV;
    const distH = (size.x * 0.5 * pad) / tanHalfH;
    const distance = Math.max(distV, distH) + size.z * 0.52;
    const dir = new THREE.Vector3(0, 0.08, 1).normalize();

    camera.position.copy(center).addScaledVector(dir, distance);
    camera.near = Math.max(radius / 1000, 0.005);
    camera.far = distance + radius * 50;
    camera.updateProjectionMatrix();

    if (controls) {
      controls.target.copy(center);
      controls.minDistance = Math.max(0.15, radius * 0.55);
      controls.maxDistance = Math.max(distance * 4.5, radius * 12);
      controls.update();
      if (typeof controls.saveState === 'function') controls.saveState();
    } else {
      camera.lookAt(center);
    }
    return { center, size, radius, distance };
  }

  function zoomCameraBy(camera, controls, factor) {
    if (!camera || !controls || !global.THREE) return false;
    const THREE = global.THREE;
    const offset = camera.position.clone().sub(controls.target);
    const currentDist = offset.length();
    if (currentDist <= 0) return false;
    const nextDist = THREE.MathUtils.clamp(
      currentDist * factor,
      controls.minDistance || 0.15,
      controls.maxDistance || 50
    );
    offset.setLength(nextDist);
    camera.position.copy(controls.target).add(offset);
    controls.update();
    return true;
  }

  function setCameraPreset(camera, controls, preset, fallbackDist) {
    if (!camera || !controls || !global.THREE) return false;
    const THREE = global.THREE;
    const dist = camera.position.distanceTo(controls.target) || fallbackDist || 4.0;
    let dir = new THREE.Vector3(0, 0.1, 1);
    if (preset === 'back') dir = new THREE.Vector3(0, 0.1, -1);
    else if (preset === 'left') dir = new THREE.Vector3(-1, 0.1, 0);
    else if (preset === 'right' || preset === 'side') dir = new THREE.Vector3(1, 0.1, 0);
    else if (preset === 'threeQuarter') dir = new THREE.Vector3(0.55, 0.18, 0.82);
    else if (preset === 'top') dir = new THREE.Vector3(0, 0.99, 0.12);
    else if (preset === 'bottom') dir = new THREE.Vector3(0, -0.99, 0.12);
    dir.normalize();
    camera.position.copy(controls.target).addScaledVector(dir, dist);
    controls.update();
    return true;
  }

  function getDiagnostics(renderer, scene, camera, controls, productGroup) {
    const info = (renderer && renderer.info) || { render: {}, memory: {} };
    const dom = renderer && renderer.domElement;
    const rect = dom ? dom.getBoundingClientRect() : { width: 0, height: 0 };
    const dist = camera && controls ? camera.position.distanceTo(controls.target) : null;
    return {
      canvasWidth: Math.round(rect.width),
      canvasHeight: Math.round(rect.height),
      bufferWidth: dom ? dom.width : 0,
      bufferHeight: dom ? dom.height : 0,
      cameraDistance: dist !== null ? Number(dist.toFixed(4)) : null,
      cameraPos: camera ? camera.position.toArray().map((n) => Number(n.toFixed(4))) : null,
      targetPos: controls ? controls.target.toArray().map((n) => Number(n.toFixed(4))) : null,
      productChildren: productGroup ? productGroup.children.length : 0,
      drawCalls: info.render.calls || 0,
      triangles: info.render.triangles || 0,
      geometries: info.memory.geometries || 0,
      textures: info.memory.textures || 0,
    };
  }

  function validateGeometry(geometry) {
    const errors = [];
    if (!geometry || typeof geometry.getAttribute !== 'function') {
      return ['Invalid BufferGeometry instance'];
    }
    const p = geometry.getAttribute('position');
    const index = geometry.getIndex();
    if (!p || p.itemSize !== 3 || p.count < 3) {
      return ['Missing or invalid position attribute'];
    }
    for (let i = 0; i < p.count; i++) {
      if (!Number.isFinite(p.getX(i)) || !Number.isFinite(p.getY(i)) || !Number.isFinite(p.getZ(i))) {
        errors.push(`Non-finite vertex at ${i}`);
        break;
      }
    }
    const count = index ? index.count : p.count;
    if (count % 3 !== 0) errors.push('Index/vertex count not divisible by 3');
    if (index) {
      for (let i = 0; i < index.count; i++) {
        const v = index.getX(i);
        if (!Number.isInteger(v) || v < 0 || v >= p.count) {
          errors.push(`Out-of-range index at ${i}`);
          break;
        }
      }
    }
    if (errors.length === 0) {
      geometry.computeBoundingBox();
      geometry.computeBoundingSphere();
    }
    return errors;
  }

  function validateGroup(group) {
    const errors = [];
    if (!group || typeof group.traverse !== 'function') {
      return ['Invalid Object3D group'];
    }
    let meshCount = 0;
    group.traverse((node) => {
      if (node.isMesh && node.geometry) {
        meshCount += 1;
        const gErrs = validateGeometry(node.geometry);
        gErrs.forEach((e) => errors.push(`${node.name || 'mesh'}: ${e}`));
      }
    });
    if (meshCount === 0) errors.push('Group contains zero meshes');
    return errors;
  }

  /**
   * Aspect-ratio-preserving texture mapper (Fit or Fill) for arbitrary packaging targets.
   * Prevents wide 3:1 labels from being horizontally squashed on narrow bottles, pouches, sachets, stick packs, or cartons.
   */
  function createFittedLabelTexture(THREE, sourceTex, targetWmm, targetHmm, bgHex, fitMode) {
    const img = sourceTex && sourceTex.image;
    const sw = img ? (img.naturalWidth || img.videoWidth || img.width || 0) : 0;
    const sh = img ? (img.naturalHeight || img.videoHeight || img.height || 0) : 0;
    const twMm = Math.max(1, Number(targetWmm) || 100);
    const thMm = Math.max(1, Number(targetHmm) || 100);
    const targetRatio = twMm / thMm;

    if (!img || sw <= 0 || sh <= 0) {
      return { texture: sourceTex || null, compatible: true, warning: '', sourceRatio: targetRatio, targetRatio };
    }

    const srcRatio = sw / sh;
    const ratioMismatch = Math.max(srcRatio / targetRatio, targetRatio / srcRatio);
    const isMismatch = ratioMismatch > 1.35;

    // If aspect ratios already match closely (< 12% delta), return original texture directly
    if (ratioMismatch <= 1.12) {
      return { texture: sourceTex, compatible: true, warning: '', sourceRatio: srcRatio, targetRatio };
    }

    const maxDim = 1536;
    const canvasW = targetRatio >= 1 ? maxDim : Math.max(384, Math.round(maxDim * targetRatio));
    const canvasH = targetRatio >= 1 ? Math.max(384, Math.round(maxDim / targetRatio)) : maxDim;

    const canvas = document.createElement('canvas');
    canvas.width = canvasW;
    canvas.height = canvasH;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = bgHex || '#18181b';
    ctx.fillRect(0, 0, canvasW, canvasH);

    const mode = (fitMode === 'fill') ? 'fill' : 'fit';
    const scale = mode === 'fill'
      ? Math.max(canvasW / sw, canvasH / sh)
      : Math.min(canvasW / sw, canvasH / sh);
    const drawW = sw * scale;
    const drawH = sh * scale;
    const dx = (canvasW - drawW) * 0.5;
    const dy = (canvasH - drawH) * 0.5;
    ctx.drawImage(img, dx, dy, drawW, drawH);

    const fittedTex = new THREE.CanvasTexture(canvas);
    fittedTex.colorSpace = THREE.SRGBColorSpace;
    fittedTex.anisotropy = sourceTex.anisotropy || 4;
    fittedTex.needsUpdate = true;

    const warning = isMismatch
      ? `Artwork ratio ${srcRatio.toFixed(2)}:1 fitted nondestructively to ${targetRatio.toFixed(2)}:1 printable area`
      : '';
    return { texture: fittedTex, compatible: !isMismatch, warning, sourceRatio: srcRatio, targetRatio };
  }

  function createStudioEnvironment(THREE, renderer) {
    if (!THREE || !renderer || typeof THREE.PMREMGenerator !== 'function') return null;
    try {
      const pmrem = new THREE.PMREMGenerator(renderer);
      if (typeof pmrem.compileEquirectangularShader === 'function') pmrem.compileEquirectangularShader();
      const envScene = new THREE.Scene();
      envScene.background = new THREE.Color(0x1f241f);

      const panelGeo = new THREE.PlaneGeometry(8, 8);
      const makePanel = (color, intensity, pos, lookAt) => {
        const mat = new THREE.MeshBasicMaterial({
          color: new THREE.Color(color).multiplyScalar(intensity),
          side: THREE.DoubleSide,
        });
        const m = new THREE.Mesh(panelGeo, mat);
        m.position.set(pos[0], pos[1], pos[2]);
        m.lookAt(lookAt[0], lookAt[1], lookAt[2]);
        envScene.add(m);
      };

      // High-contrast studio softboxes: rich dark blacks + crisp metallic foil reflections
      makePanel(0xffffff, 1.8, [0, 7, 1], [0, 0, 0]);
      makePanel(0xfff1cc, 2.4, [6, 3, 6], [0, 0, 0]);
      makePanel(0xdbeafe, 1.1, [-6, 2, 4], [0, 0, 0]);
      makePanel(0xffffff, 1.4, [0, 2, -7], [0, 0, 0]);

      const rt = pmrem.fromScene(envScene, 0.04);
      pmrem.dispose();
      panelGeo.dispose();
      return rt && rt.texture ? rt.texture : null;
    } catch (_) {
      return null;
    }
  }

  // V16.0 Automatic runtime error & unhandledrejection collector (dev diagnostics only)
  const runtimeErrors = [];
  if (typeof window !== 'undefined' && !window.__gomziV16ErrorTrapInstalled) {
    window.__gomziV16ErrorTrapInstalled = true;
    window.addEventListener('error', (ev) => {
      runtimeErrors.push({ type: 'error', message: String(ev.message || ''), source: String(ev.filename || ''), line: ev.lineno || 0 });
      if (runtimeErrors.length > 50) runtimeErrors.shift();
    });
    window.addEventListener('unhandledrejection', (ev) => {
      runtimeErrors.push({ type: 'unhandledrejection', message: String(ev.reason || '') });
      if (runtimeErrors.length > 50) runtimeErrors.shift();
    });
  }

  function getRuntimeErrors() {
    return runtimeErrors.slice();
  }

  global.Gomzi3DCore = {
    version: '16.0.0',
    BUILD_ID: 'v16.0',
    mmToPixels,
    calculateArtwork,
    disposeObject3D,
    fitObjectToCamera,
    zoomCameraBy,
    setCameraPreset,
    getDiagnostics,
    validateGeometry,
    validateGroup,
    createFittedLabelTexture,
    createStudioEnvironment,
    getRuntimeErrors,
  };
})(window);
