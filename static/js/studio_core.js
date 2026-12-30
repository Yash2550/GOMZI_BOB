/* ============================================================================
   studio_core.js - GOMZI BOB 2D Studio, Fabric.js Workspace, Rulers, Layers,
   Import/Export, Full Label Replacement & Undo/Redo History
   ============================================================================ */

let canvaCanvas = null;
let brandLogoObject = null;
let activeProjectId = null;
let hasUnsavedChanges = false;
let lastSavedTimestamp = null;
let canvasHistory = [];
let historyIndex = -1;
let isHistoryLocked = false;
let isBleedGuideVisible = false;
let isSnapEnabled = true;
let isHandPanMode = false;
let isPanDragging = false;
let panLastPos = { x: 0, y: 0 };

// Multi-artboard storage
let studioArtboards = [
  { id: 'artboard_1', name: 'Artboard 1', width: 1536, height: 512, ratio: '3:1 (Wrap Label)', json: null }
];
let activeArtboardIdx = 0;

function initStudioTheme(){
  // Admin template starts directly in Design Studio, before any navigation
  // event. Initialize the same lifecycle flags that switchMainView sets.
  if(!document.body.dataset.activeView&&document.getElementById('viewDesignStudio')?.classList.contains('active')){
    if(window.GomziWorkspaceManager?.activate)window.GomziWorkspaceManager.activate('studio');
    else{document.body.dataset.activeView='studio';document.body.dataset.studioActive='true';}
  }
  const button=document.getElementById('studioThemeToggle');
  const apply=theme=>{
    document.body.dataset.studioTheme=theme;
    if(button){button.setAttribute('aria-pressed',String(theme==='dark'));button.title=theme==='dark'?'Switch to light workspace':'Switch to charcoal workspace';button.querySelector('span').textContent=theme==='dark'?'Light':'Dark';}
    if(canvaCanvas){canvaCanvas.requestRenderAll();drawRulers();}
  };
  let theme='dark';try{theme=localStorage.getItem('gomzi-studio-theme')==='light'?'light':'dark';}catch(_){}
  apply(theme);
  if(button)button.onclick=()=>{theme=theme==='dark'?'light':'dark';try{localStorage.setItem('gomzi-studio-theme',theme);}catch(_){}apply(theme);};
}
function refreshLucideIcons() {
  if (window.lucide && typeof window.lucide.createIcons === 'function') {
    window.lucide.createIcons();
  }
}

function showToast(msg, icon = 'info', duration = 2800) {
  const toast = document.getElementById('canvaStudioToast');
  const msgEl = document.getElementById('canvaToastMsg');
  const iconEl = document.getElementById('canvaToastIcon');
  if (!toast) return;
  msgEl.textContent = msg;
  if (iconEl) {
    const emojiOrIcon = {
      info: '<i data-lucide="info" style="width:14px;height:14px;color:#74883D"></i>',
      success: '<i data-lucide="check-circle-2" style="width:14px;height:14px;color:#459568"></i>',
      warn: '<i data-lucide="alert-triangle" style="width:14px;height:14px;color:#D4A14A"></i>',
      error: '<i data-lucide="x-circle" style="width:14px;height:14px;color:#D65D5D"></i>',
    };
    iconEl.innerHTML = emojiOrIcon[icon] || iconEl.innerHTML;
    refreshLucideIcons();
  }
  toast.style.display = 'flex';
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => { toast.style.display = 'none'; }, duration);
}

function setSaveStatus(state, timeLabel = '') {
  const pill = document.getElementById('topSaveStatusPill');
  const txt = document.getElementById('topSaveStatusText');
  const botTxt = document.getElementById('bottomSaveStatusLabel');
  if (!pill || !txt) return;
  pill.classList.remove('saved', 'unsaved');
  if (state === 'saving') {
    txt.textContent = 'Saving...';
    if (botTxt) botTxt.textContent = 'Saving...';
  } else if (state === 'saved') {
    pill.classList.add('saved');
    const lbl = timeLabel ? `Saved at ${timeLabel}` : 'Saved';
    txt.textContent = lbl;
    if (botTxt) botTxt.textContent = lbl;
    hasUnsavedChanges = false;
  } else {
    pill.classList.add('unsaved');
    txt.textContent = 'Unsaved edits';
    if (botTxt) botTxt.textContent = 'Unsaved edits';
    hasUnsavedChanges = true;
  }
}

/* ============================================================================
   SIDEBAR NAVIGATION SWITCHER (All 13 Pages)
   ============================================================================ */
function switchMainView(viewName) {
  if (viewName === 'photo' || viewName === 'photoStudio') viewName = 'photo-studio';
  if (window.WORKSPACE_MODE === 'customer' && viewName !== 'studio' && viewName !== 'ai-generator' && viewName !== '3d-studio' && viewName !== 'photo-studio') {
    const custMap = {
      'dashboard': '/customer/home',
      'my-designs': '/customer/designs',
      'templates': '/customer/templates',
      'brand-kit': '/customer/brand-kit',
      'settings': '/customer/settings',
    };
    if (Object.prototype.hasOwnProperty.call(custMap, viewName)) {
      window.location.href = custMap[viewName];
    }
    return;
  }
  const viewMap = {
    'photo-studio': 'viewPhotoStudio',
    'dashboard': 'viewDashboard',
    'my-designs': 'viewMyDesigns',
    'templates': 'viewTemplates',
    'brand-kit': 'viewBrandKit',
    'asset-library': 'viewAssetLibrary',
    'prompt-library': 'viewPromptLibrary',
    'nutrition-facts': 'viewNutritionFacts',
    'api-management': 'viewApiManagement',
    'settings': 'viewSettings',
    'help': 'viewHelp',
  };

  // Resolve the next workspace before hiding the current view.
  if (!['studio', 'ai-generator', '3d-studio'].includes(viewName) &&
      (!Object.prototype.hasOwnProperty.call(viewMap, viewName) || !document.getElementById(viewMap[viewName]))) {
    showToast('This workspace could not load. Reload Studio to try again.', 'error');
    return;
  }
  clearTimeout(window.__toastTimer);
  const previousToast=document.getElementById('canvaStudioToast');if(previousToast)previousToast.style.display='none';
  const isStudioView = (viewName === 'studio' || viewName === 'ai-generator' || viewName === '3d-studio');
  if (window.GomziWorkspaceManager && typeof window.GomziWorkspaceManager.activate === 'function') {
    window.GomziWorkspaceManager.activate(viewName);
  } else {
    document.body.setAttribute('data-active-view', viewName);
    document.body.setAttribute('data-studio-active', isStudioView ? 'true' : 'false');
  }
  window.__gomziStudioActive = isStudioView;
  if (!window.INITIAL_PROJECT_ID && (viewName === 'photo-studio' || location.hash === '#photo-studio')) {
    const hash = viewName === 'photo-studio' ? '#photo-studio' : '';
    history.replaceState(history.state, '', location.pathname + location.search + hash);
  }

  // V22.1: Isolate CorelDRAW menus, command bar, property bar & doc header controls
  // strictly to Design Studio so Dashboard and other pages show only the clean global header.
  const studioOnlyTargets = new Set(document.querySelectorAll('[data-studio-only="true"]'));
  [
    'proMenuBar', 'proStdToolbar', 'proPropBar',
    'canvaDocTitleInput', 'topSaveStatusPill',
    'studio3dToggleBtn', 'topShareBtn', 'canvaApplyBtn',
  ].forEach((id) => {
    const el = document.getElementById(id);
    if (el) studioOnlyTargets.add(el);
  });
  document.querySelectorAll('.topbar-center').forEach((el) => studioOnlyTargets.add(el));
  const exportBtnEl = document.getElementById('canvaExportMenuBtn');
  if (exportBtnEl && exportBtnEl.parentElement) studioOnlyTargets.add(exportBtnEl.parentElement);

  studioOnlyTargets.forEach((el) => {
    el.hidden = !isStudioView;
    el.style.display = isStudioView ? '' : 'none';
    if (isStudioView) {
      el.removeAttribute('aria-hidden');
      el.removeAttribute('inert');
    } else {
      el.setAttribute('aria-hidden', 'true');
      el.setAttribute('inert', '');
    }
  });
  const exportDd = document.getElementById('canvaExportDropdown');
  if (!isStudioView && exportDd) exportDd.style.display = 'none';

  document.querySelectorAll('.app-view').forEach(v => v.classList.remove('active'));
  document.querySelectorAll('.sidebar-item').forEach(el => el.classList.remove('active'));

  const navMatch = document.querySelector(`.sidebar-item[data-view="${viewName}"]`);
  if (navMatch) navMatch.classList.add('active');

  if (isStudioView) {
    document.getElementById('viewDesignStudio')?.classList.add('active');
    if (viewName === 'studio') {
      closeStudioDrawer();
      switchVectorDock('objects');
    } else if (viewName === 'ai-generator') {
      switchStudioDrawer('aitools');
      switchVectorDock('objects');
    } else if (viewName === '3d-studio') {
      closeStudioDrawer();
      switchVectorDock('preview');
    }
    setTimeout(() => {
      fitCanvasToStage();
      if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
      if (typeof resizeThreeViewport === 'function') resizeThreeViewport();
    }, 80);
    return;
  }

  const elId = viewMap[viewName];
  if (elId && document.getElementById(elId)) {
    document.getElementById(elId).classList.add('active');
    if (viewName === 'photo-studio') {
      if (window.openPhotoWorkspace) window.openPhotoWorkspace();
      else {
        const status=document.getElementById('photoNativeStatus');
        if(status){status.textContent='Photo controller unavailable. Open the standalone editor or refresh the verified release.';status.dataset.error='true';}
        const frame=document.getElementById('photoNativeFrame');
        if(frame&&!frame.getAttribute('src'))frame.src=frame.dataset.src;
        document.getElementById('photoStandaloneLink')?.removeAttribute('hidden');
      }
    }
  }

  // Trigger real data loaders
  if (viewName === 'dashboard' && typeof loadDashboardStats === 'function') loadDashboardStats();
  if (viewName === 'my-designs' && typeof loadMyDesigns === 'function') loadMyDesigns();
  if (viewName === 'templates' && typeof loadTemplatesPage === 'function') loadTemplatesPage();
  if (viewName === 'brand-kit' && typeof loadBrandKitPage === 'function') loadBrandKitPage();
  if (viewName === 'asset-library' && typeof loadAssetLibraryPage === 'function') loadAssetLibraryPage();
  if (viewName === 'prompt-library' && typeof loadPromptLibraryPage === 'function') loadPromptLibraryPage();
  if (viewName === 'nutrition-facts' && typeof loadNutritionPage === 'function') loadNutritionPage();
  if (viewName === 'api-management' && typeof loadApiManagementPage === 'function') loadApiManagementPage();
  if (viewName === 'settings' && typeof loadSettingsPage === 'function') loadSettingsPage();
}

/* ============================================================================
   VERTICAL EDITING TOOL RAIL & CONTEXTUAL DRAWERS
   ============================================================================ */
function closeStudioDrawer() {
  document.getElementById('studioLeftPanel')?.classList.add('collapsed');
  document.querySelectorAll('#studioToolRail [data-drawer]').forEach(b => {
    b.classList.remove('active');b.setAttribute('aria-expanded','false');
  });
  setTimeout(fitCanvasToStage, 220);
}
function switchVectorDock(mode) {
  if(mode==='preview')window.setVectorFocusMode?.(false);
  const objects = document.getElementById('vectorObjectsDock');
  const preview = document.getElementById('canvaLiveJarPanel');
  if(!objects||!preview)return;
  const isPreview=mode==='preview';
  objects.hidden=isPreview;preview.hidden=!isPreview;
  document.getElementById('vectorObjectsDockBtn')?.setAttribute('aria-selected',String(!isPreview));
  document.getElementById('vectorPreviewDockBtn')?.setAttribute('aria-selected',String(isPreview));
  const toggle=document.getElementById('studio3dToggleBtn');
  toggle?.classList.toggle('active',isPreview);toggle?.setAttribute('aria-pressed',String(isPreview));
  if(isPreview)requestAnimationFrame(()=>{
    if(typeof resizeThreeViewport==='function')resizeThreeViewport();
    if(typeof updateThreeLabelTextureFromCanvas==='function')updateThreeLabelTextureFromCanvas(true);
  });
}
function switchStudioDrawer(drawerKey) {
  window.setVectorFocusMode?.(false);
  const leftCol = document.getElementById('studioLeftPanel');
  if (leftCol && leftCol.classList.contains('collapsed')) {
    leftCol.classList.remove('collapsed');
  }

  document.querySelectorAll('.rail-btn').forEach(b => {
    const active=b.getAttribute('data-drawer')===drawerKey;
    b.classList.toggle('active',active);b.setAttribute('aria-expanded',String(active));
  });
  document.querySelectorAll('.drawer-view').forEach(v => {
    v.classList.remove('active');
    if (v.id.toLowerCase() === `drawer${drawerKey.toLowerCase()}`) {
      v.classList.add('active');
    }
  });
  setTimeout(fitCanvasToStage, 120);
}

/* ============================================================================
   HORIZONTAL & VERTICAL PIXEL RULERS
   ============================================================================ */
function drawRulers() {
  if (!canvaCanvas) return;
  const zoom = canvaCanvas.getZoom() || 1;
  const wPx = canvaCanvas._logicalWidth || 1536;
  const hPx = canvaCanvas._logicalHeight || 512;

  const rTop = document.getElementById('rulerTopCanvas');
  const rLeft = document.getElementById('rulerLeftCanvas');
  const stage = document.getElementById('canvaStageWrapper');
  const art = document.getElementById('canvaArtboardContainer');
  if (!rTop || !rLeft || !stage || !art) return;

  const artRect = art.getBoundingClientRect();
  const stageRect = stage.getBoundingClientRect();
  const vpt = canvaCanvas.viewportTransform || [1, 0, 0, 1, 0, 0];
  const offsetX = Math.round(artRect.left - stageRect.left + vpt[4]);
  const offsetY = Math.round(artRect.top - stageRect.top + vpt[5]);

  // Top Ruler
  rTop.width = Math.max(300, stage.clientWidth);
  rTop.height = 22;
  const ctxX = rTop.getContext('2d');
  ctxX.clearRect(0, 0, rTop.width, 22);
  ctxX.fillStyle = document.body.dataset.studioTheme==='dark'?'#c2c7ce':'#68736D';
  ctxX.font = '600 9.5px Inter, sans-serif';
  ctxX.strokeStyle = document.body.dataset.studioTheme==='dark'?'#666970':'#CBD3D6';
  ctxX.lineWidth = 1;

  const step = zoom >= 4 ? 10 : zoom >= 1.8 ? 25 : zoom < 0.2 ? 500 : zoom < 0.45 ? 250 : zoom < 0.9 ? 100 : 50;
  for (let val = 0; val <= wPx; val += step) {
    const x = Math.round(offsetX + val * zoom) + 0.5;
    if (x < 0 || x > rTop.width) continue;
    ctxX.beginPath();
    ctxX.moveTo(x, 14);
    ctxX.lineTo(x, 22);
    ctxX.stroke();
    ctxX.fillText(String(val), x + 3, 11);
  }

  // Left Ruler
  rLeft.width = 22;
  rLeft.height = Math.max(200, stage.clientHeight);
  const ctxY = rLeft.getContext('2d');
  ctxY.clearRect(0, 0, 22, rLeft.height);
  ctxY.fillStyle = document.body.dataset.studioTheme==='dark'?'#c2c7ce':'#68736D';
  ctxY.font = '600 9.5px Inter, sans-serif';
  ctxY.strokeStyle = document.body.dataset.studioTheme==='dark'?'#666970':'#CBD3D6';
  ctxY.lineWidth = 1;

  for (let val = 0; val <= hPx; val += step) {
    const y = Math.round(offsetY + val * zoom) + 0.5;
    if (y < 0 || y > rLeft.height) continue;
    ctxY.beginPath();
    ctxY.moveTo(14, y);
    ctxY.lineTo(22, y);
    ctxY.stroke();
    ctxY.save();
    ctxY.translate(10, y + 14);
    ctxY.rotate(-Math.PI / 2);
    ctxY.fillText(String(val), 0, 0);
    ctxY.restore();
  }
}

/* ============================================================================
   FIT ARTWORK & ARTBOARD READOUTS
   ============================================================================ */
function fitCanvasToStage() {
  const stageWrapper = document.getElementById('canvaStageWrapper');
  const container = document.getElementById('canvaArtboardContainer');
  if (!stageWrapper || !container || !canvaCanvas) return;

  const logicalW = canvaCanvas._logicalWidth || 1536;
  const logicalH = canvaCanvas._logicalHeight || 512;
  const vpW = Math.max(320, stageWrapper.clientWidth);
  const vpH = Math.max(220, stageWrapper.clientHeight);
  const availableW = Math.max(200, vpW - 48);
  const availableH = Math.max(150, vpH - 48);
  const scale = Math.min(32.0, Math.max(0.05, Math.min(availableW / logicalW, availableH / logicalH)));

  container.style.width = `${vpW}px`;
  container.style.height = `${vpH}px`;
  canvaCanvas.setDimensions({ width: vpW, height: vpH });

  const offsetX = Math.round((vpW - logicalW * scale) / 2);
  const offsetY = Math.round((vpH - logicalH * scale) / 2);
  canvaCanvas.setViewportTransform([scale, 0, 0, scale, offsetX, offsetY]);
  canvaCanvas.calcOffset();
  applyAdaptiveVectorRendering(canvaCanvas, scale);
  canvaCanvas.requestRenderAll();
  updateZoomReadout(scale);
  drawRulers();
}

function _maybeUpgradeVisibleRasterPyramid(imgObj, currentZoom) {
  const qMode = window._canvaPreviewQuality || 'high';
  const minZoomForUpgrade = qMode === 'original' ? 0.05 : (qMode === 'high' ? 1.4 : 2.0);
  if (!imgObj || currentZoom < minZoomForUpgrade || imgObj._pyramidUpgraded || imgObj._pyramidUpgrading) return;
  const el = typeof imgObj.getElement === 'function' ? imgObj.getElement() : imgObj._element;
  const curSrc = (el && (el.currentSrc || el.src)) || (typeof imgObj.getSrc === 'function' ? imgObj.getSrc() : '');
  if (!curSrc || !curSrc.includes('/raster/') || curSrc.includes('level=orig')) return;
  // Check if object is visible in current viewport before upgrading
  if (canvaCanvas && typeof imgObj.isOnScreen === 'function' && !imgObj.isOnScreen()) return;
  const origSrc = curSrc.replace(/([?&])level=(thumb|base|hd)/i, '$1level=orig');
  if (origSrc === curSrc) return;

  imgObj._pyramidUpgrading = true;
  const hiImg = new Image();
  hiImg.crossOrigin = 'anonymous';
  hiImg.onload = () => {
    imgObj._pyramidUpgrading = false;
    imgObj._pyramidUpgraded = true;
    try {
      const prevW = imgObj.width || hiImg.naturalWidth;
      const prevH = imgObj.height || hiImg.naturalHeight;
      const prevScaleX = imgObj.scaleX || 1;
      const prevScaleY = imgObj.scaleY || 1;
      imgObj.setElement(hiImg, { crossOrigin: 'anonymous' });
      // Preserve exact visual size on canvas when swapping from base pyramid to orig resolution
      if (hiImg.naturalWidth && hiImg.naturalHeight && prevW && prevH) {
        imgObj.set({
          scaleX: prevScaleX * (prevW / hiImg.naturalWidth),
          scaleY: prevScaleY * (prevH / hiImg.naturalHeight),
          dirty: true,
        });
      }
      if (canvaCanvas) canvaCanvas.requestRenderAll();
    } catch (_) { }
  };
  hiImg.onerror = () => {
    imgObj._pyramidUpgrading = false;
  };
  hiImg.src = origSrc;
}

function applyAdaptiveVectorRendering(target, currentZoom = 1) {
  if (!target) return;
  const qMode = window._canvaPreviewQuality || 'high';
  const useCachePerf = (qMode === 'performance');
  const walk = (obj) => {
    if (!obj) return;
    const t = (obj.type || '').toLowerCase();
    const isVectorLeaf = ['path', 'polygon', 'polyline', 'rect', 'circle', 'ellipse', 'triangle', 'line', 'text', 'i-text', 'textbox'].includes(t);
    if (isVectorLeaf) {
      // Direct mathematical vector/glyph rendering: never pixelated at 10%..1600%+ zoom
      obj.set({ objectCaching: useCachePerf && currentZoom <= 1.25, noScaleCache: false });
    } else if (t === 'image') {
      // Render directly from source image element at viewport resolution without blurry 1x bitmap cache
      obj.set({
        objectCaching: useCachePerf,
        noScaleCache: false,
        imageSmoothing: qMode !== 'performance',
      });
      _maybeUpgradeVisibleRasterPyramid(obj, currentZoom);
    } else if (t === 'group') {
      const children = typeof obj.getObjects === 'function' ? obj.getObjects() : (obj._objects || []);
      const hasClip = Boolean(obj.clipPath);
      const useDirect = !useCachePerf && (!hasClip || currentZoom >= 1.0 || children.length <= 1500);
      obj.set({
        objectCaching: !useDirect,
        noScaleCache: false,
        dirty: true,
      });
      children.forEach(walk);
    }
  };
  if (typeof target.getObjects === 'function' && target === canvaCanvas) {
    try {
      const ctx = canvaCanvas.getContext();
      if (ctx) {
        ctx.imageSmoothingEnabled = (qMode !== 'performance');
        if ('imageSmoothingQuality' in ctx) {
          ctx.imageSmoothingQuality = (qMode === 'high' || qMode === 'original') ? 'high' : 'medium';
        }
      }
    } catch (_) { }
    target.getObjects().forEach(walk);
  } else {
    walk(target);
  }
}
window.applyAdaptiveVectorRendering = applyAdaptiveVectorRendering;

window.setPreviewQualityMode = function (mode) {
  const norm = ['performance', 'balanced', 'high', 'original'].includes(mode) ? mode : 'high';
  window._canvaPreviewQuality = norm;
  const sel = document.getElementById('canvaPreviewQualitySelect');
  if (sel && sel.value !== norm) sel.value = norm;
  if (!canvaCanvas) return;
  canvaCanvas.enableRetinaScaling = (norm !== 'performance');
  const stageWrapper = document.getElementById('canvaStageWrapper');
  if (stageWrapper) {
    const vpW = Math.max(320, stageWrapper.clientWidth);
    const vpH = Math.max(220, stageWrapper.clientHeight);
    canvaCanvas.setDimensions({ width: vpW, height: vpH });
  }
  applyAdaptiveVectorRendering(canvaCanvas, canvaCanvas.getZoom() || 1);
  canvaCanvas.requestRenderAll();
};

function applyViewportZoomAtPoint(targetZoom, screenPt) {
  if (!canvaCanvas) return;
  const zoom = Math.min(64.0, Math.max(0.05, targetZoom));
  const pt = screenPt || { x: canvaCanvas.getWidth() / 2, y: canvaCanvas.getHeight() / 2 };
  canvaCanvas.zoomToPoint(new fabric.Point(pt.x, pt.y), zoom);

  // Prevent artboard from drifting off-center when zoomed out at/below stage fit scale
  const lw = canvaCanvas._logicalWidth || 1536;
  const lh = canvaCanvas._logicalHeight || 512;
  const vpW = canvaCanvas.getWidth();
  const vpH = canvaCanvas.getHeight();
  if (!screenPt && lw * zoom <= vpW - 24 && lh * zoom <= vpH - 24) {
    const vpt = canvaCanvas.viewportTransform.slice();
    vpt[4] = Math.round((vpW - lw * zoom) / 2);
    vpt[5] = Math.round((vpH - lh * zoom) / 2);
    canvaCanvas.setViewportTransform(vpt);
  }

  applyAdaptiveVectorRendering(canvaCanvas, zoom);
  if (canvaCanvas.contextTop) {
    try { canvaCanvas.clearContext(canvaCanvas.contextTop); } catch (_) { }
  }
  canvaCanvas.requestRenderAll();
  updateZoomReadout(zoom);
  drawRulers();
  if (typeof window._repositionQuickEditOnViewportChange === 'function') {
    window._repositionQuickEditOnViewportChange();
  }
}
window.applyViewportZoomAtPoint = applyViewportZoomAtPoint;
function refreshVectorViewport() {
  if (!canvaCanvas) return;
  applyAdaptiveVectorRendering(canvaCanvas, canvaCanvas.getZoom());
  canvaCanvas.requestRenderAll();
  updateZoomReadout(canvaCanvas.getZoom());
  drawRulers();
  window._repositionQuickEditOnViewportChange?.();
}
window.fitVectorSelection = function () {
  const active=canvaCanvas?.getActiveObject();
  if (!active) return fitCanvasToStage();
  const bounds=active.getBoundingRect(true,true);
  const vpt=window.GomziVectorWorkspace.fitBounds(bounds,canvaCanvas.getWidth(),canvaCanvas.getHeight());
  canvaCanvas.setViewportTransform(vpt);
  refreshVectorViewport();
};
window.panVectorViewport = function (dx,dy) {
  if (!canvaCanvas || !Number.isFinite(dx) || !Number.isFinite(dy)) return;
  const vpt=canvaCanvas.viewportTransform.slice();
  vpt[4]+=dx;vpt[5]+=dy;
  canvaCanvas.setViewportTransform(vpt);
  canvaCanvas.requestRenderAll();
  drawRulers();
  window._repositionQuickEditOnViewportChange?.();
};
window.setVectorSnap = function (enabled=!isSnapEnabled) {
  isSnapEnabled=Boolean(enabled);
  for(const id of ['ctxSnapToggleBtn','proSnapToggleBtn']) {
    const b=document.getElementById(id);
    b?.classList.toggle('active',isSnapEnabled);
    b?.setAttribute('aria-pressed',String(isSnapEnabled));
  }
  return isSnapEnabled;
};


function updateZoomReadout(scale) {
  const pct = `${Math.round(scale * 100)}%`;
  const el = document.getElementById('canvaZoomVal');
  if (el) el.textContent = pct;
}

function updateCanvasDimensionReadout() {
  if (!canvaCanvas) return;
  const w = canvaCanvas._logicalWidth || 1536;
  const h = canvaCanvas._logicalHeight || 512;
  const ratio = (w / h);
  let ratioText = `${ratio.toFixed(2)}:1`;
  if (Math.abs(ratio - 3.0) < 0.15) ratioText = '3:1 (Wrap Label)';
  else if (Math.abs(ratio - 1.0) < 0.08) ratioText = '1:1 (Square)';
  else if (Math.abs(ratio - 4.0) < 0.15) ratioText = '4:1 (Wide Tub)';
  else if (Math.abs(ratio - 16 / 9) < 0.1) ratioText = '16:9';
  else if (Math.abs(ratio - 2 / 3) < 0.08) ratioText = '2:3 (Pouch)';
  else if (Math.abs(ratio - 7 / 11) < 0.08) ratioText = '7:11 (Sachet)';

  const botDims = document.getElementById('bottomCanvasDimsLabel');
  if (botDims) botDims.textContent = `${w} × ${h} px  |  ${ratioText}`;
}

function resizeLogicalArtboard(newW, newH, ratioLabel = '') {
  if (!canvaCanvas) return;
  canvaCanvas._logicalWidth = Math.max(100, Math.round(newW));
  canvaCanvas._logicalHeight = Math.max(100, Math.round(newH));
  if (studioArtboards[activeArtboardIdx]) {
    studioArtboards[activeArtboardIdx].width = canvaCanvas._logicalWidth;
    studioArtboards[activeArtboardIdx].height = canvaCanvas._logicalHeight;
    if (ratioLabel) studioArtboards[activeArtboardIdx].ratio = ratioLabel;
  }
  fitCanvasToStage();
  updateCanvasDimensionReadout();
  if (window.gomziProV2 && typeof window.gomziProV2.refreshAll === 'function') {
    window.gomziProV2.refreshAll();
  }
}

/* ============================================================================
   MAIN STUDIO INITIALIZER
   ============================================================================ */
function initGomziStudio() {
  refreshLucideIcons();

  // Sidebar clicks
  document.querySelectorAll('.sidebar-item[data-view]').forEach(item => {
    item.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      switchMainView(item.dataset.view);
      if (window.innerWidth <= 1024 && (item.dataset.view === 'photo-studio' || item.dataset.view === 'studio')) {
        applySidebarState(true, false);
      }
    });
  });

  // Top sidebar collapse toggle with localStorage persistence + responsive backdrop
  const sidebarEl = document.getElementById('mainAppSidebar');
  const sidebarBtn = document.getElementById('topSidebarToggleBtn');
  const backdropEl = document.getElementById('sidebarBackdrop');
  const SIDEBAR_STORAGE_KEY = 'gomzi_sidebar_hidden';

  const applySidebarState = (isHidden, skipResize = false) => {
    if (!sidebarEl) return;
    sidebarEl.classList.toggle('collapsed', isHidden);
    if (sidebarBtn) {
      const label = isHidden ? 'Show Sidebar' : 'Hide Sidebar';
      sidebarBtn.setAttribute('title', label);
      sidebarBtn.setAttribute('aria-label', label);
      sidebarBtn.setAttribute('aria-expanded', isHidden ? 'false' : 'true');
    }
    if (backdropEl) {
      const isSmallScreen = window.innerWidth <= 1024;
      backdropEl.classList.toggle('active', !isHidden && isSmallScreen);
    }
    try { localStorage.setItem(SIDEBAR_STORAGE_KEY, isHidden ? 'true' : 'false'); } catch (_) { }

    if (!skipResize) {
      setTimeout(() => {
        if (canvaCanvas) {
          canvaCanvas.calcOffset();
          canvaCanvas.requestRenderAll();
        }
        if (typeof resizeThreeViewport === 'function') resizeThreeViewport();
        if (window.gomziProV2 && typeof window.gomziProV2.refreshAll === 'function') {
          window.gomziProV2.refreshAll();
        }
      }, 240);
    }
  };

  let initialHidden = false;
  try {
    const saved = localStorage.getItem(SIDEBAR_STORAGE_KEY);
    initialHidden = saved !== null ? saved === 'true' : window.innerWidth <= 1024;
  } catch (_) { }
  applySidebarState(initialHidden, true);

  sidebarBtn?.addEventListener('click', () => {
    const currentlyHidden = sidebarEl?.classList.contains('collapsed');
    applySidebarState(!currentlyHidden, false);
  });

  backdropEl?.addEventListener('click', () => applySidebarState(true, false));
  window.addEventListener('resize', () => {
    if (backdropEl && sidebarEl) {
      const isHidden = sidebarEl.classList.contains('collapsed');
      backdropEl.classList.toggle('active', !isHidden && window.innerWidth <= 1024);
    }
  });

  // Rail clicks
  document.querySelectorAll('.rail-btn[data-drawer]').forEach(btn => {
    btn.addEventListener('click', () => {
      const panel=document.getElementById('studioLeftPanel');
      if(btn.classList.contains('active')&&!panel?.classList.contains('collapsed'))closeStudioDrawer();
      else switchStudioDrawer(btn.getAttribute('data-drawer'));
    });
  });

  closeStudioDrawer();
  // Drawer collapse buttons
  document.querySelectorAll('.drawer-collapse-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      closeStudioDrawer();
    });
  });

  const canvasEl = document.getElementById('canvaMainCanvas');
  if (!canvasEl) return;

  if (typeof fabric !== 'undefined') {
    fabric.Object.prototype.noScaleCache = false;
    fabric.perfLimitSizeTotal = 16777216;
    fabric.maxCacheSideLimit = 4096;
  }

  canvaCanvas = new fabric.Canvas('canvaMainCanvas', {
    width: 1536,
    height: 512,
    backgroundColor: '#FAF8F1',
    preserveObjectStacking: true,
    enableRetinaScaling: true,
    skipOffscreen: true,
    selection: true,
    fireMiddleClick: true,
  });
  canvaCanvas._logicalWidth = 1536;
  canvaCanvas._logicalHeight = 512;
  const renderBaseBackground=canvaCanvas._renderBackground;
  canvaCanvas._renderBackground=function(ctx){
    renderBaseBackground.call(this,ctx);
    if(this._suppressOcrOverlays||document.body.dataset.studioTheme!=='dark')return;
    const v=this.viewportTransform,w=this._logicalWidth||1536,h=this._logicalHeight||512;
    ctx.save();ctx.beginPath();ctx.rect(0,0,this.width,this.height);ctx.rect(v[4],v[5],w*v[0],h*v[3]);ctx.clip('evenodd');ctx.fillStyle='#27292d';ctx.fillRect(0,0,this.width,this.height);ctx.restore();
  };
  initStudioTheme();

  // CorelDRAW-style Cursor-Centered Mouse Wheel Zoom (5% to 6400%)
  canvaCanvas.on('mouse:wheel', (opt) => {
    opt.e.preventDefault();
    opt.e.stopPropagation();
    const delta = opt.e.deltaY;
    let zoom = canvaCanvas.getZoom() * Math.pow(0.9985, delta);
    zoom = Math.min(64.0, Math.max(0.05, zoom));
    const ptr = canvaCanvas.getPointer(opt.e, true);
    applyViewportZoomAtPoint(zoom, ptr);
  });

  // Artboard boundary outline inside viewport
  canvaCanvas.on('after:render', () => {
    if (canvaCanvas._suppressOcrOverlays) return;
    const ctx = canvaCanvas.getContext();
    if (!ctx) return;
    const vpt = canvaCanvas.viewportTransform || [1, 0, 0, 1, 0, 0];
    const lw = canvaCanvas._logicalWidth || 1536;
    const lh = canvaCanvas._logicalHeight || 512;
    ctx.save();
    ctx.transform(vpt[0], vpt[1], vpt[2], vpt[3], vpt[4], vpt[5]);
    ctx.strokeStyle = 'rgba(155, 165, 152, 0.75)';
    ctx.lineWidth = 1 / (canvaCanvas.getZoom() || 1);
    ctx.strokeRect(0, 0, lw, lh);
    ctx.restore();
  });

  // Middle-Mouse Drag & Spacebar + Drag Canvas Panning + Ctrl+0 Fit to Screen
  let isSpaceHeld = false;
  let isViewportPanning = false;
  let panLastX = 0;
  let panLastY = 0;
  let panPreviousSelection = true;
  let previousCursor='default';

  window.addEventListener('keydown', (e) => {
    if (document.body.dataset.activeView && document.body.dataset.activeView !== 'studio') return;
    const tag = (document.activeElement?.tagName || '').toLowerCase();
    const inText = ['input', 'textarea', 'select', 'button'].includes(tag) || document.activeElement?.isContentEditable || canvaCanvas?.getActiveObject()?.isEditing;
    if (inText) return;
    if (e.code === 'Space' && !isSpaceHeld) {
      e.preventDefault();
      isSpaceHeld = true;
      if (canvaCanvas) {
        previousCursor=canvaCanvas.defaultCursor;
        canvaCanvas.__gomziSpacePan=true;
        canvaCanvas.defaultCursor = 'grab';
        canvaCanvas.setCursor('grab');
      }
    }
    if ((e.ctrlKey || e.metaKey) && e.key === '0') {
      e.preventDefault();
      fitCanvasToStage();
    }
  });
  window.addEventListener('keyup', (e) => {
    if (e.code === 'Space' && isSpaceHeld) {
      isSpaceHeld = false;
      if(canvaCanvas){canvaCanvas.__gomziSpacePan=false;canvaCanvas.defaultCursor=previousCursor;if(!isViewportPanning)canvaCanvas.setCursor(previousCursor);}
    }
  });

  const upperEl = canvaCanvas.upperCanvasEl;
  upperEl?.addEventListener('mousedown', (e) => {
    if (e.button === 1 || (isSpaceHeld && e.button === 0)) {
      e.preventDefault();
      e.stopImmediatePropagation();
      isViewportPanning = true;
      panPreviousSelection=canvaCanvas.selection;
      panLastX = e.clientX;
      panLastY = e.clientY;
      canvaCanvas.selection = false;
      canvaCanvas.setCursor('grabbing');
    }
  },true);
  window.addEventListener('mousemove', (e) => {
    if (!isViewportPanning || !canvaCanvas) return;
    window.panVectorViewport(e.clientX-panLastX,e.clientY-panLastY);
    panLastX=e.clientX;panLastY=e.clientY;
  });
  window.addEventListener('mouseup', () => {
    if (!isViewportPanning) return;
    isViewportPanning = false;
    if (canvaCanvas) {
      canvaCanvas.selection=panPreviousSelection;
      canvaCanvas.setCursor(isSpaceHeld?'grab':canvaCanvas.defaultCursor);
    }
  });

  window.addEventListener('blur',()=>{
    if(isViewportPanning)canvaCanvas.selection=panPreviousSelection;
    if(isSpaceHeld)canvaCanvas.defaultCursor=previousCursor;
    isSpaceHeld=false;isViewportPanning=false;canvaCanvas.__gomziSpacePan=false;
  });

  window.addEventListener('resize', () => {
    fitCanvasToStage();
    if (typeof resizeThreeViewport === 'function') resizeThreeViewport();
  });
  document.getElementById('canvaStageWrapper')?.addEventListener('scroll', drawRulers);

  // Load default GOMZI Whey template only when starting a blank studio session (not when opening a project/template)
  if (!window.INITIAL_PROJECT_ID) {
    loadGomziWheyTemplate();
  }
  fitCanvasToStage();
  updateCanvasDimensionReadout();
  setSaveStatus('unsaved');

  // Canvas event hooks
  let textureDebounce = null;
  function onCanvasMutated() {
    if (isHistoryLocked) return;
    pushCanvasHistory();
    refreshLayersList();
    setSaveStatus('unsaved');
    clearTimeout(textureDebounce);
    textureDebounce = setTimeout(() => {
      if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
    }, 90);
  }

  canvaCanvas.on('object:added', onCanvasMutated);
  canvaCanvas.on('object:modified', onCanvasMutated);
  canvaCanvas.on('object:removed', onCanvasMutated);
  canvaCanvas.on('text:changed', onCanvasMutated);

  // Page and object edge/center snapping uses screen-pixel tolerance at every zoom.
  let snapGuide=null;
  canvaCanvas.on('object:moving', (e) => {
    const obj=e.target;
    snapGuide=null;
    if(!isSnapEnabled||!obj||e.e?.altKey||obj.lockMovementX||obj.lockMovementY||!window.GomziVectorWorkspace)return;
    const selected=new Set(obj.type==='activeSelection'?obj.getObjects():[obj]);
    const targets=[{left:0,top:0,width:canvaCanvas._logicalWidth,height:canvaCanvas._logicalHeight}];
    for(const other of canvaCanvas.getObjects()){
      if(selected.has(other)||other.visible===false||other.isOcrHotspot||other.excludeFromExport||other.isGuideLine||other.isTempOcrBox)continue;
      targets.push(other.getBoundingRect(true,true));
    }
    const snap=window.GomziVectorWorkspace.nearestSnap(obj.getBoundingRect(true,true),targets,canvaCanvas.getZoom());
    obj.set({left:obj.left+snap.dx,top:obj.top+snap.dy});obj.setCoords();
    snapGuide=snap;
  });
  canvaCanvas.on('after:render',()=>{
    if(!snapGuide||canvaCanvas._suppressOcrOverlays)return;
    const ctx=canvaCanvas.getContext(),v=canvaCanvas.viewportTransform;
    ctx.save();ctx.strokeStyle='#799c2b';ctx.lineWidth=1;ctx.setLineDash([5,3]);ctx.beginPath();
    if(snapGuide.x!==null){const x=snapGuide.x*v[0]+v[4];ctx.moveTo(x,0);ctx.lineTo(x,canvaCanvas.getHeight());}
    if(snapGuide.y!==null){const y=snapGuide.y*v[3]+v[5];ctx.moveTo(0,y);ctx.lineTo(canvaCanvas.getWidth(),y);}
    ctx.stroke();ctx.restore();
  });
  canvaCanvas.on('mouse:up',()=>{snapGuide=null;canvaCanvas.requestRenderAll();});

  // Hand / Pan drag events
  canvaCanvas.on('mouse:down', (opt) => {
    if (!isHandPanMode) return;
    isPanDragging = true;
    panLastPos = { x: opt.e.clientX, y: opt.e.clientY };
  });
  canvaCanvas.on('mouse:move', (opt) => {
    if (!isHandPanMode || !isPanDragging) return;
    window.panVectorViewport(opt.e.clientX-panLastPos.x,opt.e.clientY-panLastPos.y);
    panLastPos = { x: opt.e.clientX, y: opt.e.clientY };
  });
  canvaCanvas.on('mouse:up', () => { isPanDragging = false; });

  canvaCanvas.on('selection:created', onCanvasSelectionChange);
  canvaCanvas.on('selection:updated', onCanvasSelectionChange);
  canvaCanvas.on('selection:cleared', onCanvasSelectionCleared);

  // Initialize subsystems
  initToolbarAndContextControls();
  initFullLabelUploadEngine();
  initUniversalImportEngine();
  initBrandKitDrawerControls();
  initDrawerToolBindings();
  initExportControls();
  if (typeof initOcrTextBoxesAndQuickEdit === 'function') initOcrTextBoxesAndQuickEdit();
  initArtboardBar();

  try { if (typeof initThreePackagingEngine === 'function') initThreePackagingEngine(); }
  catch (e) { console.warn('3D initialization failed; vector workspace remains available', e); }
  try { if (typeof initAiStudioEngine === 'function') Promise.resolve(initAiStudioEngine()).catch(e => console.warn('AI initialization failed',e)); }
  catch (e) { console.warn('AI initialization failed',e); }
  if (window.WORKSPACE_MODE !== 'customer' && typeof loadDashboardStats === 'function') loadDashboardStats();
}

/* ============================================================================
   DEFAULT REFERENCE TEMPLATE: GOMZI NUTRITION WHEY PROTEIN 1KG
   Soft Cream & Forest Green theme matching reference screenshot cleanly.
   ============================================================================ */
function loadGomziWheyTemplate() {
  if (!canvaCanvas) return;
  isHistoryLocked = true;
  canvaCanvas.clear();
  canvaCanvas._logicalWidth = 1536;
  canvaCanvas._logicalHeight = 512;
  canvaCanvas.backgroundColor = '#FAF8F1';

  // Soft decorative sage wave ribbons matching reference
  const waveTopLeft = new fabric.Polygon(
    [{ x: 0, y: 0 }, { x: 520, y: 0 }, { x: 240, y: 120 }, { x: 0, y: 160 }],
    { fill: '#889C4E', opacity: 0.22, selectable: true, assetType: 'decorative_graphic', name: 'Sage Ribbon Top-Left' }
  );
  const waveTopRight = new fabric.Polygon(
    [{ x: 1020, y: 0 }, { x: 1536, y: 0 }, { x: 1536, y: 210 }, { x: 1240, y: 90 }],
    { fill: '#74883D', opacity: 0.72, selectable: true, assetType: 'decorative_graphic', name: 'Olive Curve Right' }
  );
  const waveBottomRight = new fabric.Polygon(
    [{ x: 1120, y: 512 }, { x: 1536, y: 290 }, { x: 1536, y: 512 }],
    { fill: '#5F7130', opacity: 0.90, selectable: true, assetType: 'decorative_graphic', name: 'Olive Corner Bottom' }
  );
  canvaCanvas.add(waveTopLeft, waveTopRight, waveBottomRight);

  // Left Nutrition Panel Card
  const nutHeaderBar = new fabric.Rect({
    left: 42, top: 86, width: 390, height: 42, rx: 4, ry: 4,
    fill: '#5F7130', selectable: true, assetType: 'table_box', name: 'Nutrition Header Bar'
  });
  const nutCard = new fabric.Rect({
    left: 42, top: 128, width: 390, height: 280, rx: 4, ry: 4,
    fill: '#FFFFFF', stroke: '#D6DCD0', strokeWidth: 1.5, selectable: true, assetType: 'table_box', name: 'Nutrition Card'
  });
  const nutTitle = new fabric.Textbox('NUTRITIONAL INFORMATION\nServing Size: 1 Scoop (33g) | Servings: 30', {
    left: 54, top: 93, width: 368, fontSize: 13.5, fontFamily: 'Montserrat', fontWeight: '800',
    fill: '#FFFFFF', textAlign: 'left', selectable: true, assetType: 'editable_text', name: 'Nutrition Header'
  });
  const nutRows = new fabric.Textbox(
    'Energy                                     130 kcal\nProtein                                         24.0 g\nCarbohydrate                               3.2 g\n  Total Sugars                                 1.2 g\n  Added Sugars                               0.0 g\nTotal Fat                                        1.5 g\nBCAA (Leucine, Isoleucine, Valine)  5.5 g\nGlutamic Acid                               4.2 g',
    {
      left: 56, top: 142, width: 364, fontSize: 13.5, fontFamily: 'Inter', fontWeight: '600',
      fill: '#202820', lineHeight: 1.75, selectable: true, assetType: 'editable_text', name: 'Nutrition Rows'
    }
  );
  const netWtLeft = new fabric.Textbox('Net Wt. 1 kg (2.2 lbs)', {
    left: 220, top: 432, width: 220, fontSize: 15, fontFamily: 'Montserrat', fontWeight: '800',
    fill: '#202820', textAlign: 'center', selectable: true, assetType: 'editable_text', name: 'Net Weight Left'
  });
  canvaCanvas.add(nutCard, nutHeaderBar, nutTitle, nutRows, netWtLeft);

  // Center Hero Panel: Official GOMZI Logo + WHEY PROTEIN + Flavour Banner
  fabric.loadSVGFromURL('/static/assets/gomzi_logo.svg', (objects, options) => {
    let logo;
    if (objects && objects.length) {
      logo = fabric.util.groupSVGElements(objects, options);
      logo.set({ left: 668, top: 36, scaleX: 0.62, scaleY: 0.62 });
    } else {
      logo = new fabric.Textbox('GOMZI\nNUTRITION', {
        left: 668, top: 36, width: 240, fontSize: 32, fontFamily: 'Montserrat',
        fontWeight: '900', fontStyle: 'italic', fill: '#74883D', textAlign: 'center', lineHeight: 0.92
      });
    }
    logo.set({ selectable: true, assetType: 'brand_logo', isBrandLogo: true, name: 'GOMZI NUTRITION Logo' });
    brandLogoObject = logo;
    canvaCanvas.add(logo);
    canvaCanvas.renderAll();
    if (typeof syncBrandSliders === 'function') syncBrandSliders(logo);
    if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
  });

  const mainTitle = new fabric.Textbox('WHEY\nPROTEIN', {
    left: 530, top: 122, width: 510, fontSize: 78, fontFamily: 'Bebas Neue', fontWeight: '900',
    fill: '#181E1A', textAlign: 'center', lineHeight: 0.88, letterSpacing: 2, selectable: true,
    assetType: 'editable_text', name: 'Main Product Title'
  });
  const subTag = new fabric.Textbox('PREMIUM ULTRA-FILTERED WHEY', {
    left: 530, top: 274, width: 510, fontSize: 15, fontFamily: 'Montserrat', fontWeight: '800',
    fill: '#25372A', textAlign: 'center', letterSpacing: 1.8, selectable: true,
    assetType: 'editable_text', name: 'Product Tagline'
  });
  const statsRow = new fabric.Textbox('24g PROTEIN   |   5.5g BCAAs   |   4.2g GLUTAMIC ACID   |   0g ADDED SUGAR', {
    left: 500, top: 318, width: 570, fontSize: 13.5, fontFamily: 'Montserrat', fontWeight: '800',
    fill: '#202820', textAlign: 'center', selectable: true, assetType: 'editable_text', name: 'Macro Strip'
  });
  const flavourPill = new fabric.Rect({
    left: 615, top: 374, width: 340, height: 52, rx: 10, ry: 10,
    fill: '#6E4427', selectable: true, assetType: 'decorative_graphic', name: 'Flavour Pill'
  });
  const flavourText = new fabric.Textbox('BELGIAN CHOCOLATE\nFLAVOUR', {
    left: 615, top: 382, width: 340, fontSize: 15.5, fontFamily: 'Montserrat', fontWeight: '800',
    fill: '#FFFFFF', textAlign: 'center', lineHeight: 1.15, selectable: true,
    assetType: 'editable_text', name: 'Flavour Text'
  });
  canvaCanvas.add(mainTitle, subTag, statsRow, flavourPill, flavourText);

  // Right Highlights & Weight Panel
  const highlights = new fabric.Textbox(
    '✓  Premium Whey Protein\n\n✓  Fast Absorption\n\n✓  Muscle Recovery\n\n✓  Supports Lean Muscle',
    {
      left: 1130, top: 106, width: 320, fontSize: 17, fontFamily: 'Inter', fontWeight: '700',
      fill: '#202820', lineHeight: 1.35, selectable: true, assetType: 'editable_text', name: 'Key Benefits'
    }
  );
  const vegBorder = new fabric.Rect({
    left: 1338, top: 365, width: 30, height: 30, rx: 4, ry: 4,
    fill: '#FFFFFF', stroke: '#459568', strokeWidth: 2.5, selectable: true, assetType: 'seal_graphic', name: 'Veg Mark Border'
  });
  const vegDot = new fabric.Circle({
    left: 1346, top: 373, radius: 7, fill: '#459568', selectable: true, assetType: 'seal_graphic', name: 'Veg Mark Dot'
  });
  const weightRight = new fabric.Textbox('1 kg\nNET WEIGHT', {
    left: 1280, top: 410, width: 150, fontSize: 22, fontFamily: 'Montserrat', fontWeight: '900',
    fill: '#FFFFFF', textAlign: 'center', lineHeight: 1.0, selectable: true,
    assetType: 'editable_text', name: 'Spec Subtitle'
  });
  canvaCanvas.add(highlights, vegBorder, vegDot, weightRight);

  canvaCanvas.renderAll();
  isHistoryLocked = false;
  canvasHistory = [];
  historyIndex = -1;
  pushCanvasHistory();
  refreshLayersList();
  fitCanvasToStage();
  updateCanvasDimensionReadout();
}

/* ============================================================================
   SELECTION & CONTEXTUAL ARTWORK TOOLBAR
   ============================================================================ */
function onCanvasSelectionChange(e) {
  const act = e?.selected ? e.selected[0] : canvaCanvas?.getActiveObject();
  if (!act) return;
  const textStrip = document.getElementById('textFormatStrip');
  const isText = act.type === 'textbox' || act.type === 'i-text' || act.type === 'text';

  document.querySelectorAll('#textFormatStrip button, #textFormatStrip select, #textFormatStrip input').forEach(el => {
    el.disabled = !isText;
  });
  if (textStrip) textStrip.style.opacity = isText ? '1' : '0.45';

  if (isText) {
    const ff = document.getElementById('canvaFontFamily');
    const fs = document.getElementById('canvaFontSize');
    const tc = document.getElementById('canvaTextColor');
    if (ff && act.fontFamily) ff.value = act.fontFamily;
    if (fs && act.fontSize) fs.value = Math.round(act.fontSize);
    if (tc && typeof act.fill === 'string' && act.fill.startsWith('#')) tc.value = act.fill;
  }
  if ((act.assetType === 'brand_logo' || act.isBrandLogo) && typeof syncBrandSliders === 'function') {
    syncBrandSliders(act);
  }
  refreshLayersList();
}

function onCanvasSelectionCleared() {
  const textStrip = document.getElementById('textFormatStrip');
  document.querySelectorAll('#textFormatStrip button, #textFormatStrip select, #textFormatStrip input').forEach(el => {
    el.disabled = true;
  });
  if (textStrip) textStrip.style.opacity = '0.45';
  refreshLayersList();
}

// Movement locks are independent of the original artwork's deletion policy.
// Older saved documents have the asset type but no isLockedArtwork flag.
function isProtectedStudioArtwork(obj) {
  if (!obj) return false;
  if (obj.isLockedArtwork || ['full_label_artwork', 'original_artwork_base',
    'original_reference', 'clean_plate_base'].includes(obj.assetType)) return true;
  return obj.type === 'group' && obj.getObjects().some(isProtectedStudioArtwork);
}

function initToolbarAndContextControls() {
  // Pointer vs Hand Pan tool
  const selBtn = document.getElementById('ctxSelectToolBtn');
  const panBtn = document.getElementById('ctxHandToolBtn');
  if (selBtn && panBtn) {
    selBtn.onclick = () => {
      if(window.gomziProV2){window.gomziProV2.setActiveTool('pick');return;}
      isHandPanMode = false;
      canvaCanvas.selection = true;
      canvaCanvas.defaultCursor = 'default';
      selBtn.classList.add('active');
      panBtn.classList.remove('active');
    };
    panBtn.onclick = () => {
      if(window.gomziProV2){window.gomziProV2.setActiveTool('hand');return;}
      isHandPanMode = true;
      canvaCanvas.selection = false;
      canvaCanvas.discardActiveObject().renderAll();
      canvaCanvas.defaultCursor = 'grab';
      panBtn.classList.add('active');
      selBtn.classList.remove('active');
    };
  }

  // Fit Artwork & Guides
  document.getElementById('ctxFitArtworkBtn')?.addEventListener('click', () => {
    fitCanvasToStage();
    showToast('Centered and fitted artwork to stage', 'success');
  });
  document.getElementById('canvaPrintGuidesBtn')?.addEventListener('click', () => {
    isBleedGuideVisible = !isBleedGuideVisible;
    document.getElementById('canvaPrintGuidesBtn')?.classList.toggle('active', isBleedGuideVisible);
    togglePrintBleedGuides(isBleedGuideVisible);
  });
  document.getElementById('ctxSnapToggleBtn')?.addEventListener('click', () => {
    window.setVectorSnap();
    showToast(isSnapEnabled ? 'Object & Page Snapping enabled' : 'Snapping disabled', 'info');
  });

  // Rotate / Flip
  document.getElementById('ctxRotate90Btn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (!act) return showToast('Select an object to rotate', 'warn');
    act.rotate((act.angle || 0) + 90);
    canvaCanvas.renderAll();
    canvaCanvas.fire('object:modified', { target: act });
  });
  document.getElementById('ctxFlipHBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (!act) return showToast('Select an object to flip', 'warn');
    act.set('flipX', !act.flipX);
    canvaCanvas.renderAll();
    canvaCanvas.fire('object:modified', { target: act });
  });

  // Object Alignment relative to artboard
  function alignActive(pos) {
    if(window.gomziProV2?.alignSelection)return window.gomziProV2.alignSelection(pos);
    const act = canvaCanvas?.getActiveObject();
    if (!act) return showToast('Select an object first', 'warn');
    const cw = canvaCanvas._logicalWidth || 1536;
    const ch = canvaCanvas._logicalHeight || 512;
    const br = act.getBoundingRect(true, true);
    if (pos === 'left') act.set('left', act.left - br.left);
    if (pos === 'center') act.set('left', act.left + (cw / 2 - (br.left + br.width / 2)));
    if (pos === 'right') act.set('left', act.left + (cw - (br.left + br.width)));
    if (pos === 'top') act.set('top', act.top - br.top);
    if (pos === 'middle') act.set('top', act.top + (ch / 2 - (br.top + br.height / 2)));
    if (pos === 'bottom') act.set('top', act.top + (ch - (br.top + br.height)));
    act.setCoords();
    canvaCanvas.renderAll();
    canvaCanvas.fire('object:modified', { target: act });
  }
  document.getElementById('ctxAlignLeftBtn')?.addEventListener('click', () => alignActive('left'));
  document.getElementById('ctxAlignCenterBtn')?.addEventListener('click', () => alignActive('center'));
  document.getElementById('ctxAlignRightBtn')?.addEventListener('click', () => alignActive('right'));
  document.getElementById('ctxAlignMiddleBtn')?.addEventListener('click', () => alignActive('middle'));

  // Group / Ungroup / Duplicate / Lock / Delete
  document.getElementById('ctxGroupBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (act && act.type === 'activeSelection') {
      act.toGroup();
      canvaCanvas.requestRenderAll();
      refreshLayersList();
      showToast('Grouped selected objects', 'success');
    } else if (act && act.type === 'group') {
      act.toActiveSelection();
      canvaCanvas.requestRenderAll();
      refreshLayersList();
      showToast('Ungrouped objects', 'success');
    } else {
      showToast('Select 2+ objects to group, or a group to ungroup', 'info');
    }
  });
  document.getElementById('canvaDuplicateBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (!act) return;
    act.clone((cl) => {
      cl.set({ left: act.left + 24, top: act.top + 24, name: (act.name || 'Layer') + ' Copy' });
      canvaCanvas.add(cl);
      canvaCanvas.setActiveObject(cl);
      canvaCanvas.renderAll();
    });
  });
  document.getElementById('ctxLockBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (!act) return;
    const locked = !act.lockMovementX;
    act.set({ lockMovementX: locked, lockMovementY: locked, lockScalingX: locked, lockScalingY: locked, lockRotation: locked });
    canvaCanvas.renderAll();
    refreshLayersList();
    showToast(locked ? 'Layer locked' : 'Layer unlocked', 'info');
  });
  function _isTextObj(obj) {
    return Boolean(obj && ['text', 'i-text', 'textbox'].includes((obj.type || '').toLowerCase()));
  }

  // The layer panel and eraser supply a target, which can differ from selection.
  // Keep this separate from the click listener so it cannot receive a MouseEvent.
  function deleteStudioTarget(target) {
    if (!target || !canvaCanvas || isHistoryLocked) return false;
    const targets = target.type === 'activeSelection' ? target.getObjects() : [target];
    const removable = targets.filter(o => !isProtectedStudioArtwork(o) && canvaCanvas.contains(o));
    if (!removable.length) {
      showToast('Original artwork is protected. Use Open as full label to replace it.', 'info');
      return false;
    }
    // A bulk delete must never run a series of raster repairs on the source.
    if (targets.length === 1 && target.isOcrHotspot && target.ocrRegionMeta) {
      canvaCanvas.discardActiveObject();
      return deleteOcrTextRegion(target);
    }
    const objects = removable.filter(o => !o.isOcrHotspot);
    if (!objects.length) return false;

    // Dismantle any ActiveSelection before removal to restore canvas coordinates.
    canvaCanvas.discardActiveObject();
    isHistoryLocked = true;
    try {
      canvaCanvas.remove(...objects);
    } finally {
      isHistoryLocked = false;
    }
    pushCanvasHistory();
    canvaCanvas.requestRenderAll();
    refreshLayersList();
    setSaveStatus('unsaved');
    if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
    showToast(objects.length > 1 ? `Deleted ${objects.length} objects` : 'Deleted selected object', 'info');
    return true;
  }

  function deleteSelectedCanvasObjects() {
    return deleteStudioTarget(canvaCanvas?.getActiveObject());
  }
  window.deleteSelectedCanvasObjects = deleteSelectedCanvasObjects;
  window.deleteStudioTarget = deleteStudioTarget;

  document.getElementById('canvaDeleteBtn')?.addEventListener('click', deleteSelectedCanvasObjects);

  // Text formatting controls (strictly isolated to text objects — never mutate background shapes)
  document.getElementById('canvaFontFamily')?.addEventListener('change', (e) => {
    const act = canvaCanvas?.getActiveObject();
    if (_isTextObj(act)) { act.set('fontFamily', e.target.value); canvaCanvas.renderAll(); canvaCanvas.fire('text:changed', { target: act }); }
  });
  document.getElementById('canvaFontSize')?.addEventListener('change', (e) => {
    const act = canvaCanvas?.getActiveObject();
    const val = parseInt(e.target.value, 10);
    if (_isTextObj(act) && val > 5) { act.set('fontSize', val); canvaCanvas.renderAll(); canvaCanvas.fire('text:changed', { target: act }); }
  });
  document.getElementById('canvaTextColor')?.addEventListener('input', (e) => {
    const act = canvaCanvas?.getActiveObject();
    if (_isTextObj(act)) { act.set('fill', e.target.value); canvaCanvas.renderAll(); canvaCanvas.fire('text:changed', { target: act }); }
  });
  document.getElementById('canvaBoldBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (_isTextObj(act)) {
      act.set('fontWeight', (act.fontWeight === 'bold' || act.fontWeight === '800' || act.fontWeight === '900') ? 'normal' : '800');
      canvaCanvas.renderAll();
      canvaCanvas.fire('text:changed', { target: act });
    }
  });
  document.getElementById('canvaItalicBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (_isTextObj(act)) {
      act.set('fontStyle', act.fontStyle === 'italic' ? 'normal' : 'italic');
      canvaCanvas.renderAll();
      canvaCanvas.fire('text:changed', { target: act });
    }
  });
  document.getElementById('canvaUnderlineBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (_isTextObj(act)) {
      act.set('underline', !act.underline);
      canvaCanvas.renderAll();
      canvaCanvas.fire('text:changed', { target: act });
    }
  });

  // Topbar Undo / Redo / Zoom / Fullscreen / Save / Share
  document.getElementById('canvaUndoBtn')?.addEventListener('click', undoCanvas);
  document.getElementById('canvaRedoBtn')?.addEventListener('click', redoCanvas);
  document.getElementById('canvaZoomInBtn')?.addEventListener('click', () => {
    if (!canvaCanvas) return;
    applyViewportZoomAtPoint(canvaCanvas.getZoom() * 1.2);
  });
  document.getElementById('canvaZoomOutBtn')?.addEventListener('click', () => {
    if (!canvaCanvas) return;
    applyViewportZoomAtPoint(canvaCanvas.getZoom() / 1.2);
  });
  document.getElementById('canvaZoomFitBtn')?.addEventListener('click', () => {
    fitCanvasToStage();
  });
  document.getElementById('canvaPreviewQualitySelect')?.addEventListener('change', (e) => {
    window.setPreviewQualityMode(e.target.value);
  });
  document.getElementById('topFullscreenBtn')?.addEventListener('click', toggleStudioFullscreen);
  document.getElementById('bottomFullscreenBtn')?.addEventListener('click', toggleStudioFullscreen);
  document.getElementById('studio3dToggleBtn')?.addEventListener('click', () => {
    const p = document.getElementById('canvaLiveJarPanel');
    if (p) switchVectorDock(p.hidden ? 'preview' : 'objects');
  });
  document.getElementById('vectorObjectsDockBtn')?.addEventListener('click',()=>switchVectorDock('objects'));
  document.getElementById('vectorPreviewDockBtn')?.addEventListener('click',()=>switchVectorDock('preview'));
  document.getElementById('canvaApplyBtn')?.addEventListener('click', saveCurrentProject);
  document.getElementById('topShareBtn')?.addEventListener('click', () => {
    if (!activeProjectId) {
      saveCurrentProject().then(() => {
        if (activeProjectId) {
          navigator.clipboard?.writeText(window.location.href);
          showToast(`Project saved & link copied (${activeProjectId})`, 'success');
        }
      });
    } else {
      navigator.clipboard?.writeText(window.location.href);
      showToast(`Project reference copied (${activeProjectId})`, 'success');
    }
  });

  // Single owner for shortcuts shared with the Pro menu.
  window.addEventListener('keydown', (e) => {
    if (document.body.dataset.activeView && document.body.dataset.activeView !== 'studio') return;
    if (e.defaultPrevented || e.isComposing || !canvaCanvas) return;
    const key = e.key.toLowerCase();
    const mod = e.ctrlKey || e.metaKey;
    if (mod && key === 's') {
      e.preventDefault();
      if (!e.repeat) saveCurrentProject();
      return;
    }
    const typing = el => el?.isContentEditable || el?.matches?.('input,textarea,select');
    if (typing(e.target) || typing(document.activeElement) || canvaCanvas.getActiveObject()?.isEditing) return;
    if (mod && !e.altKey && (key === 'z' || key === 'y')) {
      e.preventDefault();
      if (e.repeat) return;
      if (key === 'y' || e.shiftKey) redoCanvas();
      else undoCanvas();
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      if (!e.repeat) deleteSelectedCanvasObjects();
    }
  });
}

function toggleStudioFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => { });
  } else {
    document.exitFullscreen?.().catch(() => { });
  }
}

function togglePrintBleedGuides(show) {
  if (!canvaCanvas) return;
  canvaCanvas.getObjects().filter(o => o.isGuideLine).forEach(o => canvaCanvas.remove(o));
  if (show) {
    const w = canvaCanvas._logicalWidth || 1536;
    const h = canvaCanvas._logicalHeight || 512;
    const safeRect = new fabric.Rect({
      left: 20, top: 20, width: w - 40, height: h - 40, fill: 'transparent',
      stroke: '#D65D5D', strokeWidth: 1.5, strokeDashArray: [6, 4],
      selectable: false, evented: false, isGuideLine: true, excludeFromExport: true, name: '3mm Safe Bleed'
    });
    isHistoryLocked = true;
    canvaCanvas.add(safeRect);
    canvaCanvas.bringToFront(safeRect);
    isHistoryLocked = false;
    showToast('Safe margins & 3mm bleed guide visible', 'info');
  }
  canvaCanvas.renderAll();
}

/* ============================================================================
   UNDO / REDO STACK
   ============================================================================ */
const CANONICAL_CANVAS_PROPS = [
  'id', 'layerId', 'groupId',
  'assetType', 'isBrandLogo', 'isGuideLine', 'isTempOcrBox', 'excludeFromExport', 'isTempSelectionRect', 'name',
  'lockMovementX', 'lockMovementY', 'selectable', 'evented', 'visible', 'locked', 'isLockedArtwork', 'opacity',
  'semanticRole', 'layerCategory', 'ocrConfidence', 'ocrSource', 'needsReview',
  'isImportedText', 'editable', 'isOcrHotspot', 'ocrRegionMeta', 'ocrRegionId',
  'isProtectedBrandLogo', 'fontFaceId', 'fontFileId', 'fontFileUrl', '_wasEdited', 'isNativeVectorText',
  'pdfSourceText', 'originalText', 'originalReferenceUrl', 'textRuns', 'charStyles', 'baselineOffset',
  'repairPatchId', 'sourceRegionId', 'clipPathId', 'isLockedArtwork',
];
if (typeof window !== 'undefined') {
  window.CANONICAL_CANVAS_PROPS = CANONICAL_CANVAS_PROPS;
  window.serializeCanvasCanonical = function (targetCanvas, opts = {}) {
    if (!targetCanvas) return { objects: [] };
    const raw = typeof targetCanvas.toDatalessJSON === 'function'
      ? targetCanvas.toDatalessJSON(CANONICAL_CANVAS_PROPS)
      : targetCanvas.toJSON(CANONICAL_CANVAS_PROPS);
    if (opts.stripOverlays && Array.isArray(raw.objects)) {
      raw.objects = raw.objects.filter(o => o && !o.isGuideLine && !o.isTempOcrBox && !o.excludeFromExport && !o.isTempSelectionRect);
    }
    return raw;
  };
}

function pushCanvasHistory() {
  if (isHistoryLocked || !canvaCanvas) return;
  const jsonStr = JSON.stringify({
    ...canvaCanvas.toDatalessJSON(CANONICAL_CANVAS_PROPS),
    _documentGeometry: { width: canvaCanvas._logicalWidth, height: canvaCanvas._logicalHeight,
      physicalWidthMm: canvaCanvas._physicalWidthMm, physicalHeightMm: canvaCanvas._physicalHeightMm,
      artifactId: canvaCanvas._artifactId || null, referenceUrl: canvaCanvas._originalReferenceUrl || null,
      vectorSource: canvaCanvas._vectorSource || null }
  });
  if (canvasHistory[historyIndex] === jsonStr) return;
  if (historyIndex < canvasHistory.length - 1) {
    canvasHistory = canvasHistory.slice(0, historyIndex + 1);
  }
  canvasHistory.push(jsonStr);
  if (canvasHistory.length > 40) { canvasHistory.shift(); }
  historyIndex = canvasHistory.length - 1;
  updateUndoRedoBtnState();
}

function undoCanvas() {
  if (!canvaCanvas || isHistoryLocked) return;
  if (historyIndex <= 0) return showToast('Nothing earlier to undo', 'info');
  historyIndex--;
  loadHistoryIndex(historyIndex);
}

function redoCanvas() {
  if (!canvaCanvas || isHistoryLocked) return;
  if (historyIndex >= canvasHistory.length - 1) return showToast('Already at latest edit', 'info');
  historyIndex++;
  loadHistoryIndex(historyIndex);
}

async function loadHistoryIndex(idx) {
  if (!canvaCanvas || !canvasHistory[idx]) return;
  isHistoryLocked = true;
  const snapshot = JSON.parse(canvasHistory[idx]);
  const geometry = snapshot._documentGeometry;
  delete snapshot._documentGeometry;
  await loadPdfSourceFonts(geometry?.vectorSource);
  canvaCanvas.loadFromJSON(snapshot, () => {
    if (geometry && geometry.width && geometry.height) {
      canvaCanvas._physicalWidthMm = geometry.physicalWidthMm;
      canvaCanvas._physicalHeightMm = geometry.physicalHeightMm;
      canvaCanvas._artifactId = geometry.artifactId;
      canvaCanvas._originalReferenceUrl = geometry.referenceUrl;
      canvaCanvas._vectorSource = geometry.vectorSource;
      resizeLogicalArtboard(geometry.width, geometry.height);
    }
    // Strip any transient draft objects if captured
    canvaCanvas.getObjects().filter(o => o.isTempInlineEdit || o.isTempInlineMask).forEach(o => canvaCanvas.remove(o));
    isHistoryLocked = false;
    window._activeLabelDocRev = (window._activeLabelDocRev || 0) + 1;
    canvaCanvas.renderAll();
    refreshLayersList();
    updateUndoRedoBtnState();
    if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
    if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
    if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
  });
}

function updateUndoRedoBtnState() {
  const u = document.getElementById('canvaUndoBtn');
  const r = document.getElementById('canvaRedoBtn');
  if (u) u.disabled = historyIndex <= 0;
  if (r) r.disabled = historyIndex >= canvasHistory.length - 1;
}

/* ============================================================================
   MULTI-ARTBOARD BAR
   ============================================================================ */
function initArtboardBar() {
  const sel=document.getElementById('artboardSelector'),add=document.getElementById('btnAddArtboard');
  if(add)add.onclick=()=>window.gomziProV2?.addPage(false);
  if(sel)sel.onchange=()=>window.gomziProV2?.switchToPage(Number(sel.value));
}

/* ============================================================================
   LAYERS PANEL (Search, Visibility, Lock, Reorder, Delete)
   ============================================================================ */
function refreshLayersList() {
  const container = document.getElementById('canvaLayersListContainer');
  const badge = document.getElementById('canvaLayerCountBadge');
  const filterVal = (document.getElementById('layersSearchInput')?.value || '').trim().toLowerCase();
  if (!container || !canvaCanvas) return;

  const objects = canvaCanvas.getObjects().filter(o => !o.isGuideLine && !o.isTempOcrBox);
  if (badge) badge.textContent = objects.length;
  container.innerHTML = '';

  for (let i = objects.length - 1; i >= 0; i--) {
    const obj = objects[i];
    const nameText = String(obj.name || obj.text || `Layer ${i + 1}`);
    if (filterVal && !nameText.toLowerCase().includes(filterVal)) continue;

    const isSelected = canvaCanvas.getActiveObject() === obj;
    const row = document.createElement('div');
    row.style.cssText = `display:flex;align-items:center;justify-content:space-between;padding:7px 9px;background:${isSelected ? '#EDF1DF' : '#F8FAFC'};border:1px solid ${isSelected ? '#C4D29F' : '#E0E5E7'};border-radius:7px;cursor:pointer;font-size:11.5px;font-weight:600;`;
    const typeLabel = obj.layerCategory
      || (obj.assetType === 'brand_logo' ? 'Logo' : (obj.type === 'textbox' ? 'Text' : (obj.type === 'image' ? 'Image' : 'Vector')));
    row.innerHTML = `
      <div style="display:flex;flex-direction:column;overflow:hidden;max-width:155px;">
        <span style="color:#202820;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></span>
        <span style="font-size:9.5px;color:#68736D;font-weight:500;"></span>
      </div>
      <div style="display:flex;align-items:center;gap:5px;">
        <button type="button" class="layer-eye icon-btn" style="width:24px;height:24px;" title="Toggle Visibility">${obj.visible ? '<i data-lucide="eye"></i>' : '<i data-lucide="eye-off"></i>'}</button>
        <button type="button" class="layer-del icon-btn" style="width:24px;height:24px;color:#D65D5D;" title="Delete Layer"><i data-lucide="trash-2"></i></button>
      </div>
    `;
    const [nameNode, typeNode] = row.querySelectorAll('span');
    nameNode.textContent = nameText.slice(0, 26);
    typeNode.textContent = typeLabel + (obj.lockMovementX ? ' · Locked' : '');
    row.onclick = (e) => {
      if (e.target.closest('.layer-eye')) {
        obj.visible = !obj.visible;
        canvaCanvas.renderAll();
        refreshLayersList();
        if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
        return;
      }
      if (e.target.closest('.layer-del')) {
        window.deleteStudioTarget(obj);
        return;
      }
      canvaCanvas.setActiveObject(obj);
      canvaCanvas.renderAll();
      refreshLayersList();
    };
    container.appendChild(row);
  }
  refreshLucideIcons();
}

/* ============================================================================
   FULL LABEL UPLOAD VS STICKER SEPARATION
   ============================================================================ */
let studioUploadId = 0;

async function readStudioRaster(file) {
  if (!file.size) throw new Error('This file is empty.');
  async function read(blob) {
    const url = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reader.onabort = () => reject(new Error('Image read failed.'));
      reader.readAsDataURL(blob);
    });
    const image = new Image();
    image.src = url;
    await image.decode();
    return { url, file: blob };
  }
  if (!/\.(tiff?|heif|heic)$/i.test(file.name)) {
    try { return await read(file); } catch (_) { /* Try the server decoder. */ }
  }
  const body = new FormData();
  body.append('file', file);
  const res = await fetch('/api/canva/decode-raster', { method: 'POST', body });
  if (!res.ok) {
    const reason = await res.json().catch(() => ({}));
    throw new Error(reason.error || 'Image conversion failed. Try PNG or JPEG.');
  }
  const png = new File([await res.blob()], file.name.replace(/\.[^.]+$/, '') + '.png', { type: 'image/png' });
  showToast('Using the first image frame as a PNG preview.', 'info');
  return read(png);
}

async function uploadStudioFile(file, sticker = false) {
  if (!file) return;
  if (!canvaCanvas) return showToast('Editor unavailable. Reload the studio.', 'error');
  if (!sticker && /\.(svg|pdf|cdr|ai|eps|json)$/i.test(file.name)) {
    ++studioUploadId;
    return processUniversalDesignFile(file);
  }
  if (!sticker && canvaCanvas.getObjects().length &&
      !confirm('Replace current label with "' + file.name + '"?')) return;
  const id = sticker ? studioUploadId : ++studioUploadId;
  const canvas = canvaCanvas, doc = canvas._activeDocId;
  try {
    const raster = await readStudioRaster(file);
    if (id !== studioUploadId || canvas !== canvaCanvas || doc !== canvas._activeDocId) return;
    if (sticker) return addStickerToCanvas(raster.url, file.name);
    openImageAsFullLabel(raster.url, file.name, {
      skipConfirm: true, uploadId: id,
      onLoaded: () => runDetectionOnlyOcr(raster.file, raster.file.name)
        .catch(() => showToast('Image loaded. Text detection unavailable.', 'warning'))
    });
  } catch (err) {
    if (id === studioUploadId) showToast(err.message || 'Unable to open image.', 'error');
  }
}

function initFullLabelUploadEngine() {
  for (const [button, input, sticker] of [
    ['btnUploadFullLabel', 'inputUploadFullLabel', false],
    ['btnAddSticker', 'canvaDrawerUploadInput', true]
  ]) {
    const btn = document.getElementById(button), picker = document.getElementById(input);
    if (!btn || !picker) continue;
    btn.onclick = () => picker.click();
    picker.onchange = () => {
      const file = picker.files?.[0];
      picker.value = '';
      uploadStudioFile(file, sticker);
    };
  }
  const zone = document.getElementById('studioCenterCol');
  if (!zone || zone._gomziDropBound) return;
  zone._gomziDropBound = true;
  zone.addEventListener('dragover', e => {
    if (e.dataTransfer?.types?.includes('Files')) e.preventDefault();
  });
  zone.addEventListener('drop', e => {
    const file = e.dataTransfer?.files?.[0];
    if (!file) return;
    e.preventDefault();
    uploadStudioFile(file);
  });
}

async function _computeUrlSha256Hex(urlOrDataUrl) {
  try {
    if (!urlOrDataUrl || !window.crypto?.subtle) return null;
    let buf;
    if (urlOrDataUrl.startsWith('data:') && urlOrDataUrl.includes(';base64,')) {
      const b64 = urlOrDataUrl.split(',')[1];
      const bin = atob(b64);
      const u8 = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
      buf = u8.buffer;
    } else {
      const resp = await fetch(urlOrDataUrl);
      buf = await resp.arrayBuffer();
    }
    const hashBuf = await window.crypto.subtle.digest('SHA-256', buf);
    return Array.from(new Uint8Array(hashBuf)).map(b => b.toString(16).padStart(2, '0')).join('');
  } catch (_) {
    return null;
  }
}

async function _verifyOriginalSourceIntegrity() {
  if (!canvaCanvas || !canvaCanvas._originalSourceUrl || !canvaCanvas._originalSourceSha256) return true;
  const curSha = await _computeUrlSha256Hex(canvaCanvas._originalSourceUrl);
  if (curSha && curSha !== canvaCanvas._originalSourceSha256) {
    showToast('Security error: original source artwork checksum mismatch!', 'error', 6000);
    return false;
  }
  return true;
}

function openImageAsFullLabel(dataUrl, fileName = 'Uploaded Product Label', opts = {}) {
  if (!canvaCanvas) return;
  if (!opts.skipConfirm && canvaCanvas.getObjects().length > 0 && !fileName.startsWith('AI Generated')) {
    if (!confirm(`Replace existing artwork with "${fileName}" as full label artwork?`)) return;
  }
  const sourceCanvas = canvaCanvas, sourceDoc = sourceCanvas._activeDocId;
  const requestId = opts.uploadId ?? ++studioUploadId;
  const img = new Image();
  img.crossOrigin = 'anonymous';
  img.onerror = () => {
    isHistoryLocked = false;
    showToast(`Failed to load artwork "${fileName}" — source image is missing or unreadable.`, 'error');
  };
  img.onload = () => {
    if (requestId !== studioUploadId || sourceCanvas !== canvaCanvas || sourceDoc !== sourceCanvas._activeDocId) return;
    const fabImg = new fabric.Image(img);
  window._activeLabelDocRev = (window._activeLabelDocRev || 0) + 1;
  _smartReconGen += 1;
  if (typeof _activeOcrAbortCtrl !== 'undefined' && _activeOcrAbortCtrl) {
    try { _activeOcrAbortCtrl.abort(); } catch (_) { }
  }
  window._externalLabelDataUrl = null;
  window._externalLabelSvgUrl = null;
  window._threeBackArtworkUrl = null;
  if (typeof window.clearThreeSurfaceTextures === 'function') window.clearThreeSurfaceTextures();
  canvaCanvas._originalReferenceUrl = dataUrl;

    const natW = img.naturalWidth || 1536;
    const natH = img.naturalHeight || 512;
    const aspect = natW / natH;
    const qMode = window._canvaPreviewQuality || 'high';
    const preferredW = qMode === 'original' ? Math.max(1536, natW) : Math.min(4096, Math.max(1536, natW));
    const sourceRender = opts.sourceRender;
    const exactSource = sourceRender && sourceRender.width === natW && sourceRender.height === natH &&
      Number.isFinite(sourceRender.dpi) && sourceRender.dpi > 0 && natW >= 100 && natH >= 100;
    const exactPhoto = opts.preservePhotoPixels && natW >= 100 && natH >= 100 &&
      natW <= 8192 && natH <= 8192 && natW * natH <= 16000000;
    const targetW = exactSource || exactPhoto || (opts.newPhotoDocument && natW<=8192 && natH<=8192 && natW*natH<=16000000) ? natW : Math.max(1, Math.min(preferredW, Math.floor(8192 * aspect)));
    const targetH = Math.max(1, Math.round(targetW / aspect));
    if (!opts.preserveOriginalSource) {
      canvaCanvas._originalSourceUrl = dataUrl;
      canvaCanvas._originalSourceSize = { width: natW, height: natH };
      canvaCanvas._originalSourceSha256 = null;
      _computeUrlSha256Hex(dataUrl).then(sha => {
        if (canvaCanvas && canvaCanvas._originalSourceUrl === dataUrl && sha) {
          canvaCanvas._originalSourceSha256 = sha;
        }
      });
    }

    isHistoryLocked = true;
    window._activeDocSeq = (window._activeDocSeq || 0) + 1;
    canvaCanvas._activeDocId = `doc_${window._activeDocSeq}_${Date.now()}`;
    if (_activeOcrAbortController) {
      try { _activeOcrAbortController.abort(); } catch (_) { }
    }
    if (_activeOcrJobId) {
      const prevOcrId = _activeOcrJobId;
      _activeOcrJobId = null;
      fetch(`/api/canva/ocr-jobs/${encodeURIComponent(prevOcrId)}/cancel`, { method: 'POST' }).catch(() => { });
    }
    canvaCanvas._ocrRegions = [];
    canvaCanvas._ocrLogInfo = null;
    canvaCanvas._activeDocSha256 = null;
    canvaCanvas._vectorSource = null;
    if (opts.newPhotoDocument) {
      activeProjectId = window.activeProjectId = window.INITIAL_PROJECT_ID = null;
      canvasHistory = [];
      historyIndex = -1;
      canvaCanvas._artifactId = null;
      const url = new URL(location.href);
      url.searchParams.delete('project_id');
      history.replaceState(history.state, '', url);
    }
    canvaCanvas._originalFilename = fileName;
    canvaCanvas.clear();
    if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
    if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    canvaCanvas.backgroundColor = '#FFFFFF';
    resizeLogicalArtboard(targetW, targetH);
    if (exactSource) {
      fabImg.sourcePdfResolution = {width: natW, height: natH, dpi: sourceRender.dpi};
      const mm = opts.dimensions;
      if (mm && Number.isFinite(mm.width) && Number.isFinite(mm.height) && mm.width > 0 && mm.height > 0) {
        canvaCanvas._physicalWidthMm = mm.width;
        canvaCanvas._physicalHeightMm = mm.height;
      }
    }

    fabImg.set({
        left: 0, top: 0,
        scaleX: targetW / natW,
        scaleY: targetH / natH,
        objectCaching: (window._canvaPreviewQuality === 'performance'),
        noScaleCache: false,
        imageSmoothing: (window._canvaPreviewQuality !== 'performance'),
        selectable: true, evented: true,
        assetType: 'full_label_artwork',
        isLockedArtwork: true,
        name: `Full Label: ${fileName}`,
      });
      canvaCanvas.add(fabImg);
      canvaCanvas.sendToBack(fabImg);
      canvaCanvas.discardActiveObject();
      canvaCanvas.renderAll();

      brandLogoObject = null;
      window.gomziProV2?.resetPages();
      const cleanTitle = fileName.replace(/\.[^/.]+$/, '').replace(/_/g, ' ');
      const titleInput = document.getElementById('canvaDocTitleInput');
      if (titleInput) titleInput.value = cleanTitle;

      isHistoryLocked = false;
      pushCanvasHistory();
      refreshLayersList();
      fitCanvasToStage();
      updateCanvasDimensionReadout();
      setSaveStatus('unsaved');
      if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
      if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
      if (typeof window.updateProStatusBar === 'function') window.updateProStatusBar();

      if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
      if (aspect < 1.65 && typeof select3DCategory === 'function') {
        select3DCategory(aspect < 0.85 ? 'sachet' : 'bottle');
      }
      addAssetToGallery(dataUrl, fileName);
      showToast(`Loaded "${cleanTitle}" as full label artwork`, 'success');
      if (typeof opts.onLoaded === 'function') opts.onLoaded();

  };
  img.src = dataUrl;
}

function addStickerToCanvas(dataUrl, fileName = 'Graphic Layer', isRelevant = () => true) {
  if(!canvaCanvas)return;
  const canvas=canvaCanvas,doc=canvas._activeDocId;
  let parsed;
  try{parsed=new URL(dataUrl,location.href);if(!['http:','https:','blob:','data:'].includes(parsed.protocol)||parsed.protocol==='data:'&&!/^data:image\/(png|jpeg|webp|gif|bmp);base64,/i.test(dataUrl))throw Error('Unsupported image URL.');}
  catch(e){showToast(e.message,'error');return;}
  fabric.Image.fromURL(parsed.href,(img,isError)=>{
    if(canvas!==canvaCanvas||doc!==canvas._activeDocId||!isRelevant())return showToast('Source page changed; image was not added.','info');
    if(isError||!img||!img.width||!img.height)return showToast('Image could not be loaded. Original artwork is unchanged.','error');
    const w=canvas._logicalWidth||1536,h=canvas._logicalHeight||512;
    const scale=Math.min(1,w*.7/img.width,h*.7/img.height);
    img.set({left:w/2,top:h/2,originX:'center',originY:'center',scaleX:scale,scaleY:scale,assetType:'sticker',name:fileName});
    canvas.add(img);canvas.setActiveObject(img);canvas.requestRenderAll();addAssetToGallery(parsed.href,fileName);showToast('Added "'+fileName+'" as layer','success');
  },{crossOrigin:'anonymous'});
}

function addAssetToGallery(dataUrl, name) {
  const grid = document.getElementById('uploadsGalleryGrid');
  if (!grid) return;
  const card = document.createElement('div');
  card.style.cssText = 'border:1px solid #E0E5E7;border-radius:8px;padding:8px;background:#fff;display:flex;flex-direction:column;gap:6px;';
  card.innerHTML = `
    <div style="display:flex;align-items:center;gap:8px;">
      <img style="width:52px;height:40px;object-fit:contain;background:#F5F6F8;border-radius:4px;border:1px solid #E0E5E7;" />
      <div style="flex:1;overflow:hidden;">
        <div style="font-size:11px;font-weight:700;color:#202820;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></div>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px;">
      <button type="button" class="table-action-btn full-btn">Full Label</button>
      <button type="button" class="btn-outline-clean sticker-btn" style="padding:4px 6px;font-size:10.5px;">Add Layer</button>
    </div>
  `;
  card.querySelector('img').src = dataUrl;
  card.querySelector('img + div > div').textContent = name;
  card.querySelector('.full-btn').onclick = () => openImageAsFullLabel(dataUrl, name);
  card.querySelector('.sticker-btn').onclick = () => addStickerToCanvas(dataUrl, name);
  grid.prepend(card);
}

/* ============================================================================
   UNIVERSAL DESIGN IMPORT ENGINE (CDR, SVG, PDF, AI, EPS)
   ============================================================================ */
let pendingImportData = null;

function initUniversalImportEngine() {
  const fileInput = document.getElementById('universalDesignFileInput');
  document.getElementById('btnDrawerImportVector')?.addEventListener('click', () => fileInput?.click());
  document.getElementById('studioImportDesignBtn')?.addEventListener('click', () => fileInput?.click());

  let _pendingCdrFile = null;
  const cdrModal = document.getElementById('cdrImportModeModal');
  const cdrNativeBtn = document.getElementById('cdrModeNativeBtn');
  const cdrVectorBtn = document.getElementById('cdrModeVectorBtn');
  const cdrProtectedBtn = document.getElementById('cdrModeProtectedBtn');
  const cdrNativeSub = document.getElementById('cdrModeNativeSubtext');
  const cdrVectorSub = document.getElementById('cdrModeVectorSubtext');

  async function _openCdrModeDialog(file) {
    _pendingCdrFile = file;
    const lbl = document.getElementById('cdrModeFilenameLabel');
    if (lbl) lbl.textContent = `File: ${file.name} — Choose how to open your CDR artwork:`;
    if (cdrNativeBtn) {
      cdrNativeBtn.disabled = true;
      cdrNativeBtn.style.opacity = '0.55';
    }
    try {
      const st = await fetch('/api/coreldraw/status').then(r => r.json());
      const avail = Boolean(st && st.native_cdr_available);
      const vecAvail = Boolean(st && st.vector_cdr_available);
      if (cdrNativeBtn) {
        cdrNativeBtn.disabled = !avail;
        cdrNativeBtn.style.opacity = avail ? '1' : '0.55';
      }
      if (cdrNativeSub) {
        cdrNativeSub.textContent = avail
          ? `CorelDRAW ${st.coreldraw_version || ''} connected — full native VGCore hierarchy & saving`
          : (st?.message || 'Requires licensed Windows CorelDRAW + Desktop Bridge');
      }
      if (cdrVectorBtn) {
        cdrVectorBtn.disabled = false; // embedded SVG may work even without a host converter
        cdrVectorBtn.style.opacity = vecAvail ? '1' : '0.55';
      }
      if (cdrVectorSub) {
        cdrVectorSub.textContent = vecAvail
          ? `Ready (${st.inkscape_installed ? 'Inkscape/libcdr' : 'LibreOffice'}) — extracts editable vectors without CorelDRAW`
          : 'No host converter detected; embedded vector SVG can still be attempted';
      }
    } catch (_) { }
    if (cdrModal) cdrModal.style.display = 'flex';
  }

  document.getElementById('closeCdrModeModalBtn')?.addEventListener('click', () => {
    if (cdrModal) cdrModal.style.display = 'none';
    _pendingCdrFile = null;
  });

  async function _runCdrModeImport(mode) {
    if (!_pendingCdrFile) return;
    const f = _pendingCdrFile;
    const sourceCanvas = canvaCanvas, sourceDoc = canvaCanvas?._activeDocId, sourceHistory = historyIndex;
    if (cdrModal) cdrModal.style.display = 'none';
    const labelMap = { native: 'Native CDR', vector: 'Advanced Vector (libcdr)', protected: 'Protected Mode' };
    showToast(`Importing ${f.name} (${labelMap[mode] || mode})...`, 'info', 8000);
    const fd = new FormData();
    fd.append('file', f);
    fd.append('mode', mode);
    try {
      const res = await fetch('/api/documents/import', { method: 'POST', body: fd });
      const data = await _safeJsonResponse(res);
      if (!data.success) {
        return showToast(`CDR Import: ${data.error || 'Failed'}`, 'error', 6000);
      }
      if (data.optimized_svg_url && window.GomziVectorStudio) {
        if (!/^\/static\/cdr_assets\/[a-zA-Z0-9_-]+\/optimized\.svg$/.test(data.optimized_svg_url)) throw Error('Invalid converted SVG location.');
        const svgResponse = await fetch(data.optimized_svg_url, {credentials:'same-origin'});
        if (!svgResponse.ok) throw Error('Converted vector could not be retrieved.');
        const staged = await window.GomziVectorStudio.stageSvg(await svgResponse.text(), f.name);
        if (canvaCanvas !== sourceCanvas || sourceCanvas._activeDocId !== sourceDoc || historyIndex!==sourceHistory) throw Error('Document changed while importing; try again.');
        if(canvaCanvas.getObjects().some(o=>!o.excludeFromExport)&&!confirm('Open CDR as a new vector document? Save current work first.'))return;
        commitNativeVectorDocument(staged, 'CDR vector conversion', data);
        return;
      }
      if (mode === 'native' && !data.raw_objects?.length && !data.fabric_json?.objects?.length) {
        throw Error('Native inventory is available but no editable scene was returned. Use Advanced Vector mode to open the converted SVG.');
      }
      await hydrateReconstructedScene(data, () => {
        if (data.doc_id) canvaCanvas._activeCdrDocId = data.doc_id;
        showToast(`Loaded ${f.name} (${data.rendering_mode || mode})`, 'success', 4000);
      });
    } catch (e) {
      showToast(`CDR Import error: ${e.message}`, 'error', 5000);
    }
  }

  cdrNativeBtn?.addEventListener('click', () => _runCdrModeImport('native'));
  cdrVectorBtn?.addEventListener('click', () => _runCdrModeImport('vector'));
  cdrProtectedBtn?.addEventListener('click', () => _runCdrModeImport('protected'));

  window.openCdrImportMode=_openCdrModeDialog;
  if (fileInput) {
    fileInput.onchange = (e) => {
      const file = e.target.files?.[0];
      if (file) {
        processUniversalDesignFile(file);
      }
      fileInput.value = '';
    };
  }

  document.getElementById('closeImportModalBtn')?.addEventListener('click', () => {
    document.getElementById('designImportPreviewModal').style.display = 'none';
  });
  document.getElementById('cancelImportModalBtn')?.addEventListener('click', () => {
    document.getElementById('designImportPreviewModal').style.display = 'none';
  });
  document.getElementById('applyImportEditableBtn')?.addEventListener('click', () => {
    if (!pendingImportData?._relevant?.()) return showToast('Import is no longer current. Please reopen the file.','warn');
    if(!confirm('Reconstructed layers are approximate and may change source artwork, fonts or paths. Open a new unsaved design?'))return;
    hydrateReconstructedScene(pendingImportData, () => {
      document.getElementById('designImportPreviewModal').style.display = 'none';
      const st = pendingImportData.stats || {};
      showToast(
        `Reconstructed ${st.text_objects || 0} text & ${st.vector_objects || 0} vector layers`,
        'success',
        3800
      );
    },{strict:true});
  });
  document.getElementById('applyImportImageBtn')?.addEventListener('click', () => {
    if (pendingImportData?.preview_url && pendingImportData?._relevant?.()) {
      document.getElementById('designImportPreviewModal').style.display = 'none';
      const {source_render: sourceRender, dimensions_mm: dimensions} = pendingImportData;
      openImageAsFullLabel(pendingImportData.preview_url, pendingImportData.filename || 'Imported Design',
        sourceRender ? {sourceRender, dimensions} : {});
    }
  });
}

function _buildFabricFill(rawFill, w, h) {
  if (rawFill && typeof rawFill === 'object' && Array.isArray(rawFill.colorStops)) {
    const coords = rawFill.coords || { x1: 0, y1: 0, x2: 1, y2: 0 };
    return new fabric.Gradient({
      type: rawFill.type || 'linear',
      coords: {
        x1: (coords.x1 || 0) * (w || 100),
        y1: (coords.y1 || 0) * (h || 100),
        x2: (coords.x2 !== undefined ? coords.x2 : 1) * (w || 100),
        y2: (coords.y2 || 0) * (h || 100),
      },
      colorStops: rawFill.colorStops,
    });
  }
  return rawFill === undefined ? '#000000' : rawFill;
}

function _hydrateSingleObjectAsync(spec) {
  return new Promise((resolve) => {
    const t = (spec.type || '').toLowerCase();
    const commonProps = {
      left: spec.left ?? 0,
      top: spec.top ?? 0,
      opacity: spec.opacity ?? 1.0,
      visible: spec.visible !== false,
      selectable: spec.selectable !== false,
      evented: spec.evented !== false,
      excludeFromExport: Boolean(spec.excludeFromExport) || spec.assetType === 'original_reference',
      assetType: spec.assetType || 'reconstructed_vector',
      layerCategory: spec.layerCategory || 'Artwork',
      semanticRole: spec.semanticRole || '',
      ocrConfidence: spec.ocrConfidence ?? null,
      needsReview: Boolean(spec.needsReview),
      name: spec.name || 'Layer',
    };

    if (t === 'svg_group_raw' && spec.svg_snippet) {
      fabric.loadSVGFromString(spec.svg_snippet, (objs, opts) => {
        if (!objs || !objs.length) return resolve(null);
        const grp = fabric.util.groupSVGElements(objs, opts);
        if (spec.targetWidth && grp.width > 0) grp.scaleX = spec.targetWidth / grp.width;
        if (spec.targetHeight && grp.height > 0) grp.scaleY = spec.targetHeight / grp.height;
        grp.set(commonProps);
        resolve(grp);
      });
      return;
    }

    if (t === 'svg_path_raw' && spec.svg_d) {
      if (!spec.fill && !spec.stroke) return resolve(null);
      const f = typeof spec.fill === 'string' ? spec.fill : 'none';
      const s = typeof spec.stroke === 'string' ? spec.stroke : 'none';
      const sw = spec.strokeWidth || 0;
      const miniSvg = `<svg xmlns="http://www.w3.org/2000/svg"><path d="${spec.svg_d.replace(/"/g, '&quot;')}" fill="${f}" stroke="${s}" stroke-width="${sw}" /></svg>`;
      fabric.loadSVGFromString(miniSvg, (objs) => {
        if (!objs || !objs.length) return resolve(null);
        const pObj = objs[0];
        if (typeof spec.fill === 'object' && spec.fill) {
          pObj.set('fill', _buildFabricFill(spec.fill, pObj.width, pObj.height));
        }
        pObj.set({
          ...commonProps,
          left: (spec.offsetX || 0) + (pObj.left || 0) * (spec.scaleX || 1),
          top: (spec.offsetY || 0) + (pObj.top || 0) * (spec.scaleY || 1),
          scaleX: spec.scaleX || 1,
          scaleY: spec.scaleY || 1,
        });
        resolve(pObj);
      });
      return;
    }

    if (t === 'path' && Array.isArray(spec.path)) {
      return resolve(new fabric.Path(spec.path, {
        ...commonProps, ...(spec.left == null ? {left:undefined} : {}), ...(spec.top == null ? {top:undefined} : {}),
        fill: _buildFabricFill(spec.fill, spec.width, spec.height), stroke: spec.stroke || null,
        strokeWidth: spec.strokeWidth ?? 1, angle: spec.angle || 0, scaleX: spec.scaleX ?? 1, scaleY: spec.scaleY ?? 1,
      }));
    }
    if (t === 'rect') {
      return resolve(new fabric.Rect({
        ...commonProps,
        width: spec.width || 100,
        height: spec.height || 40,
        rx: spec.rx || 0,
        ry: spec.ry || 0,
        fill: _buildFabricFill(spec.fill, spec.width || 100, spec.height || 40),
        stroke: spec.stroke || null,
        strokeWidth: spec.strokeWidth || 0,
      }));
    }

    if (t === 'ellipse') {
      return resolve(new fabric.Ellipse({
        ...commonProps,
        rx: spec.rx || 20,
        ry: spec.ry || 20,
        fill: _buildFabricFill(spec.fill, (spec.rx || 20) * 2, (spec.ry || 20) * 2),
        stroke: spec.stroke || null,
        strokeWidth: spec.strokeWidth || 0,
      }));
    }

    if (t === 'circle') {
      return resolve(new fabric.Circle({
        ...commonProps,
        radius: spec.radius || 20,
        fill: _buildFabricFill(spec.fill, (spec.radius || 20) * 2, (spec.radius || 20) * 2),
        stroke: spec.stroke || null,
        strokeWidth: spec.strokeWidth || 0,
      }));
    }

    if (t === 'textbox' || t === 'i-text' || t === 'text') {
      return resolve(new fabric.Textbox(spec.text || '', {
        ...commonProps,
        width: spec.width || 120,
        fontSize: spec.fontSize || 16,
        fontFamily: spec.fontFamily || 'Montserrat',
        fontWeight: spec.fontWeight || '700',
        fontStyle: spec.fontStyle || 'normal',
        fill: spec.fill || '#111827',
        textAlign: spec.textAlign || 'left',
        lineHeight: spec.lineHeight || 1.14,
        charSpacing: spec.charSpacing || 0,
        editable: true,
        isImportedText: true,
        assetType: 'editable_text',
      }));
    }

    if (t === 'image' && spec.src) {
      fabric.Image.fromURL(spec.src, (img) => {
        if (!img) return resolve(null);
        const sx = spec.scaleX != null ? spec.scaleX : (spec.width ? spec.width / (img.width || spec.width) : 1);
        const sy = spec.scaleY != null ? spec.scaleY : (spec.height ? spec.height / (img.height || spec.height) : 1);
        img.set({
          ...commonProps,
          scaleX: sx,
          scaleY: sy,
        });
        resolve(img);
      }, { crossOrigin: 'anonymous' });
      return;
    }

    resolve(null);
  });
}

function commitNativeVectorDocument(staged, kind, data = {}) {
  if (!canvaCanvas || !staged.objects.length) throw Error('No editable artwork.');
  pushCanvasHistory();
  const oldLock = isHistoryLocked;
  isHistoryLocked = true;
  try {
    canvaCanvas.discardActiveObject();
    canvaCanvas.clear();
    canvaCanvas.backgroundColor = staged.background || '#ffffff';
    canvaCanvas._physicalWidthMm = staged.dimensions.width;
    canvaCanvas._physicalHeightMm = staged.dimensions.height;
    canvaCanvas._artifactId = data.artifact_id || null;
    canvaCanvas._activeCdrDocId = data.doc_id || null;
    canvaCanvas._originalReferenceUrl = data.original_url || null;
    canvaCanvas._vectorSource = {filename:staged.filename,kind,...(staged.pdfFonts?{pdfFonts:staged.pdfFonts}:{}),warnings:[...staged.warnings,...(data.warnings||[])]};
    canvaCanvas._ocrRegions=[];canvaCanvas._ocrLogInfo=null;canvaCanvas._lastFidelity=null;
    canvaCanvas._lastHydrationStats = {requested:staged.objects.length,hydrated:staged.objects.length,skipped:0,aborted:false};
    canvaCanvas._activeDocId = 'vector_'+Date.now();
    window._activeLabelDocRev=(window._activeLabelDocRev||0)+1;
    // Opening a source creates an unsaved new document; don't overwrite a loaded project.
    activeProjectId=null;window.activeProjectId=null;window.INITIAL_PROJECT_ID=null;
    if(typeof _showOcrBoxOverlays!=='undefined')_showOcrBoxOverlays=false;
    resizeLogicalArtboard(staged.width,staged.height,'Imported');
    staged.objects.forEach(obj=>canvaCanvas.add(obj));
    brandLogoObject=null;
    if(typeof updateOcrStatusStrip==='function')updateOcrStatusStrip();
    const title=document.getElementById('canvaDocTitleInput');
    if(title)title.value=staged.filename.replace(/\.[^.]+$/,'');
  } finally { isHistoryLocked=oldLock; }
  canvaCanvas.requestRenderAll();pushCanvasHistory();refreshLayersList();
  window.gomziProV2?.resetPages();
  fitCanvasToStage();setSaveStatus('unsaved');
  window.gomziProV2?.refreshAll();
  if(typeof updateThreeLabelTextureFromCanvas==='function')updateThreeLabelTextureFromCanvas(true);
  const warnings=canvaCanvas._vectorSource.warnings;
  const protectedArtwork=staged.objects.some(o=>o.assetType==='protected_svg');
  showToast(kind+': '+staged.objects.length+(protectedArtwork?' protected artwork layer(s)':' top-level objects')+(warnings.length?' · '+warnings.join(' · '):''),warnings.length?'info':'success',6500);
}
async function openNativeVectorFile(file) {
  if (!canvaCanvas) return;
  const sourceCanvas=canvaCanvas, sourceDoc=sourceCanvas._activeDocId, revision=historyIndex,generation=universalImportGeneration;
  const relevant=()=>sourceCanvas===canvaCanvas&&sourceDoc===canvaCanvas._activeDocId&&revision===historyIndex&&generation===universalImportGeneration;
  try {
    if (file.size > 12*1024*1024) throw Error('SVG exceeds 12 MiB.');
    showToast('Reading original SVG geometry and checking source appearance…','info',10000);
    const raw=await file.text();
    let staged,fidelity,sourceOnly=false;
    try{staged=await window.GomziVectorStudio.stageSvg(raw,file.name,{preserveGroups:true});}
    catch(e){
      staged={...window.GomziVectorStudio.prepareSvg(raw,{sourceMode:true}),filename:file.name,objects:[],warnings:['Editable Canvas conversion unavailable: '+e.message]};
      sourceOnly=true;
    }
    try{fidelity=await window.GomziVectorStudio.compareAppearance(staged);}catch(e){staged.warnings.push('Appearance check unavailable: '+e.message);fidelity={passed:false};}
    if(!relevant())throw Error('Document changed during import; try again.');
    const modality=document.getElementById('nativeSvgReviewDialog');
    const accept=async(protectedMode=false)=>{
      if(!relevant())return showToast('Document changed. Reopen the SVG.','warn');
      const result=protectedMode?await window.GomziVectorStudio.protectedSource(staged):staged;
      if(!relevant())return showToast('Document changed. Original kept.','warn');
      if(canvaCanvas.getObjects().some(o=>!o.excludeFromExport)&&!confirm('Open as a new unsaved document? Save current work first.'))return;
      modality?.close();
      commitNativeVectorDocument(result,protectedMode?'SVG protected appearance':fidelity.passed?'Native SVG — checked':'Native SVG — review required');
    };
    if(!sourceOnly&&fidelity.passed&&!staged.unresolvedFonts?.length)return await accept();
    if(!modality)throw Error('SVG needs visual review. Current design unchanged.');
    document.getElementById('nativeSvgOriginalPreview').src=fidelity.originalPreview||'';
    document.getElementById('nativeSvgEditablePreview').src=fidelity.editablePreview||'';
    document.getElementById('nativeSvgReviewInfo').textContent=(fidelity.passed?'Appearance sample passed, but fonts need review.':'The editable rendering differs from the original or could not be verified.')+' '+staged.warnings.join(' · ');
    document.getElementById('nativeSvgAcceptEditable').disabled=sourceOnly;
    document.getElementById('nativeSvgAcceptEditable').onclick=()=>accept().catch(e=>showToast(e.message,'error'));
    document.getElementById('nativeSvgAcceptProtected').onclick=()=>accept(true).catch(e=>showToast(e.message,'error'));
    document.getElementById('nativeSvgCancel').onclick=()=>modality.close();
    if(!modality.open)modality.showModal();
  }catch(e){showToast('SVG import: '+e.message,'error',8000);}
}
function getSourceSvgLayer(){
  const objects=canvaCanvas?.getObjects().filter(o=>o.assetType==='protected_svg')||[];
  return objects.length===1?objects[0]:null;
}
function readSourceSvgImage(obj){
  const src=obj?.getSrc?.()||'';
  if(!/^data:image\/svg\+xml;charset=utf-8,/i.test(src))throw Error('Original SVG source is unavailable.');
  return decodeURIComponent(src.slice(src.indexOf(',')+1));
}
function openSourceSvgInspector(){
  const engine=window.GomziVectorStudio,canvas=canvaCanvas,source=getSourceSvgLayer();
  if(!source)return showToast('Open an SVG in original appearance mode to edit its source elements.','info');
  try{
    let svg=readSourceSvgImage(source),doc=canvas._activeDocId,rev=historyIndex,activeSource=source;
    const dialog=document.getElementById('sourceSvgEditor'),select=document.getElementById('sourceSvgElement'),text=document.getElementById('sourceSvgText'),fill=document.getElementById('sourceSvgFill'),stroke=document.getElementById('sourceSvgStroke'),status=document.getElementById('sourceSvgStatus');
    const elements=()=>engine.sourceElementList(svg).elements;
    const prop=document.getElementById('sourceSvgProperty'),value=document.getElementById('sourceSvgPropertyValue');
    function loadProperty(){const el=elements()[Number(select.value)];value.value=el?.style?.getPropertyValue(prop.value)||el?.getAttribute(prop.value)||'';value.dataset.initial=value.value;}
    prop.onchange=loadProperty;
    const rebuild=()=>{select.replaceChildren();elements().forEach((el,i)=>{const op=document.createElement('option');op.value=i;op.textContent=el.localName+' · '+(el.getAttribute('id')||el.textContent?.trim().slice(0,45)||'Element '+(i+1));select.append(op);});};
    const load=()=>{const el=elements()[Number(select.value)];text.disabled=!el||!['text','tspan','textPath'].includes(el.localName)||el.children.length>0;text.value=text.disabled?'':el.textContent;fill.value='';stroke.value='';prop.replaceChildren();for(const key of engine.sourceProperties(el)){const op=document.createElement('option');op.value=key;op.textContent=key;prop.append(op);}loadProperty();status.textContent=el?'Current fill: '+(el.getAttribute('fill')||'inherited')+' · stroke: '+(el.getAttribute('stroke')||'inherited'):'No editable source nodes';};
    rebuild();load();select.onchange=load;
    document.getElementById('sourceSvgClose').onclick=()=>dialog.close();
    document.getElementById('sourceSvgDownload').onclick=()=>downloadOriginalSourceSvg(activeSource);
    document.getElementById('sourceSvgApply').onclick=async()=>{
      const btn=document.getElementById('sourceSvgApply');btn.disabled=true;
      try{
        if(canvas!==canvaCanvas||doc!==canvas._activeDocId||rev!==historyIndex||!canvas.getObjects().includes(activeSource))throw Error('Document changed. Reopen source editor.');
        const changes={};if(!text.disabled)changes.text=text.value;if(fill.value.trim())changes.fill=fill.value;if(stroke.value.trim())changes.stroke=stroke.value;if(prop.value&&value.value!==value.dataset.initial)changes.property={key:prop.value,value:value.value};
        const updated=engine.updateSourceElement(svg,Number(select.value),changes);
        const page=engine.prepareSvg(updated,{sourceMode:true}),staged=await engine.protectedSource({...page,filename:'Edited SVG source'});
        const replacement=staged.objects[0];
        if(canvas!==canvaCanvas||doc!==canvas._activeDocId||rev!==historyIndex||!canvas.getObjects().includes(activeSource))throw Error('Document changed during source render.');
        pushCanvasHistory();const prev=isHistoryLocked;isHistoryLocked=true;
        try{const layerIndex=canvas.getObjects().indexOf(activeSource);canvas.remove(activeSource);canvas.insertAt(replacement,layerIndex,false);}
        finally{isHistoryLocked=prev;}
        canvas.requestRenderAll();pushCanvasHistory();rev=historyIndex;activeSource=replacement;svg=page.svg;loadProperty();
        refreshLayersList();window.gomziProV2?.refreshAll();setSaveStatus('unsaved');
        status.textContent='Source updated. Other SVG elements and their styles were retained.';
      }catch(e){status.textContent=e.message;}finally{btn.disabled=false;}
    };
    if(!dialog.open)dialog.showModal();
  }catch(e){showToast(e.message,'error');}
}
function downloadOriginalSourceSvg(obj=getSourceSvgLayer()){
  try{
    const raw=readSourceSvgImage(obj),doc=new DOMParser().parseFromString(raw,'image/svg+xml');
    doc.documentElement.setAttribute('width',canvaCanvas._physicalWidthMm+'mm');
    doc.documentElement.setAttribute('height',canvaCanvas._physicalHeightMm+'mm');
    const blob=new Blob([new XMLSerializer().serializeToString(doc)],{type:'image/svg+xml'}),url=URL.createObjectURL(blob),anchor=document.createElement('a');
    anchor.href=url;anchor.download=(canvaCanvas._vectorSource?.filename||'source.svg').replace(/\.[^.]+$/,'')+'-original-source.svg';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){showToast(e.message,'error');}
}
async function hydrateReconstructedScene(data, onComplete, options = {}) {
  if (!canvaCanvas || !data) return;
  const sourceCanvas=canvaCanvas,sourceDoc=sourceCanvas._activeDocId,sourceRevision=historyIndex;
  const relevant=()=>canvaCanvas===sourceCanvas&&sourceCanvas._activeDocId===sourceDoc&&historyIndex===sourceRevision;
  const rawObjs = data.raw_objects || data.fabric_json?.objects || [];
  if (!rawObjs.length) {
    showToast('No editable objects were returned. Current artwork was preserved.', 'error');
    return;
  }
  const logW = data.canvas_width || data.fabric_json?.width || 1536;
  const logH = data.canvas_height || data.fabric_json?.height || 512;
  const dimsMm = data.dimensions_mm || { width: 160.0, height: Math.round(160.0 * (logH / logW)) };

  // V21 STUDIO-01/STUDIO-02: Stage hydration off-canvas before clearing existing artwork
  // so partial/failed imports never wipe the user's document, and skipped null objects are reported.
  const stagedObjects = [];
  let skippedObjectCount = 0;
  const BATCH = 120;
  let locked=false,previousLock=isHistoryLocked;
  try {
    for (let i = 0; i < rawObjs.length; i += BATCH) {
      const chunk = rawObjs.slice(i, i + BATCH);
      const hydrated = await Promise.all(chunk.map(o => _hydrateSingleObjectAsync(o)));
      hydrated.forEach((fObj) => {
        if (fObj) stagedObjects.push(fObj);
        else skippedObjectCount += 1;
      });
      if (i + BATCH < rawObjs.length) {
        await new Promise(r => setTimeout(r, 0));
      }
    }

    if (!relevant()) {showToast("Page changed while hydrating; artwork unchanged.","error");return false;}
    if(options.strict && skippedObjectCount){showToast("Some reconstruction objects failed; original kept.","error");return false;}
    if (rawObjs.length > 0 && stagedObjects.length === 0) {
      const abortMsg = `Import aborted: all ${rawObjs.length} objects failed to hydrate; existing canvas preserved.`;
      console.warn('[STUDIO-01]', abortMsg);
      if (typeof showToast === 'function') showToast(abortMsg, 'error');
      canvaCanvas._lastHydrationStats = {
        requested: rawObjs.length,
        hydrated: 0,
        skipped: skippedObjectCount,
        aborted: true,
      };
      return;
    }

    const warnings = Array.isArray(data.warnings) ? data.warnings.slice() : [];
    if (skippedObjectCount > 0) {
      warnings.push(`Skipped ${skippedObjectCount} of ${rawObjs.length} objects during hydration.`);
    }

    if(options.strict){
      if(!(logW>0&&logH>0&&logW<=8192&&logH<=8192&&logW*logH<=16000000)){showToast('Reconstructed page exceeds safe bounds.','error');return false;}
      const staged={objects:stagedObjects,width:logW,height:logH,dimensions:dimsMm,background:data.background_color||'#fff',
        filename:data.filename||'Reconstructed artwork',warnings:['Approximate reconstruction; inspect before print.',...warnings]};
      if(!data.preview_url||!window.GomziVectorStudio){showToast('No original preview or visual verification engine. Current artwork kept.','error');return false;}
      try {
        staged.referenceImage=await new Promise((resolve,reject)=>{const im=new Image(),timer=setTimeout(()=>reject(Error('Original preview timed out')),12000);im.onload=()=>{clearTimeout(timer);resolve(im);};im.onerror=()=>{clearTimeout(timer);reject(Error('Original preview unavailable'));};im.src=data.preview_url;});
        const check=await GomziVectorStudio.compareAppearance(staged);
        if(!relevant())return false;
        const dialog=document.getElementById('reconstructionFidelityDialog');
        const choice=await new Promise(resolve=>{
          document.getElementById('reconstructionReference').src=check.originalPreview;
          document.getElementById('reconstructionCandidate').src=check.editablePreview;
          document.getElementById('reconstructionFidelityText').textContent=check.passed?'Sampled appearance check passed; inspect fonts and small details.':'Visual mismatch detected. Keep original artwork unless you explicitly accept the changed preview.';
          const finish=value=>{dialog.onclose=null;dialog.close();resolve(value);};
          document.getElementById('reconstructionKeep').onclick=()=>finish(false);
          document.getElementById('reconstructionAccept').onclick=()=>finish(true);
          dialog.onclose=()=>resolve(false);dialog.showModal();
        });
        if(!choice||!relevant()){showToast('Reconstruction not applied. Current artwork kept.','info');return false;}
      }catch(e){showToast('Cannot verify reconstruction: '+e.message,'error');return false;}
      commitNativeVectorDocument(staged,'Reconstructed vectors — review required',data);
      if(typeof onComplete==='function')onComplete();
      return true;
    }
    previousLock=isHistoryLocked;isHistoryLocked=true;locked=true;
    canvaCanvas.clear();
    canvaCanvas.backgroundColor = data.background_color || '#FFFFFF';
    canvaCanvas._physicalWidthMm = dimsMm.width;
    canvaCanvas._physicalHeightMm = dimsMm.height;
    canvaCanvas._artifactId = data.artifact_id || null;
    canvaCanvas._lastReconstructionStats = data.stats || {};
    canvaCanvas._lastHydrationStats = {
      requested: rawObjs.length,
      hydrated: stagedObjects.length,
      skipped: skippedObjectCount,
      aborted: false,
    };
    canvaCanvas._ocrLogInfo = {
      engines: data.ocr_engines_used && data.ocr_engines_used.length ? data.ocr_engines_used : ['easyocr_tiled'],
      duration_s: data._ocrDurationS || '—',
      regions: (data.text_elements || rawObjs.filter(o => o.assetType === 'editable_text')).length,
      warnings,
      status: skippedObjectCount > 0 ? 'completed_with_warnings' : 'completed',
    };
    if (data.original_url) canvaCanvas._originalReferenceUrl = data.original_url;
    resizeLogicalArtboard(logW, logH);

    stagedObjects.forEach((fObj) => canvaCanvas.add(fObj));
  } finally {
    if(locked)isHistoryLocked=previousLock;
  }

  // Preserve non-destructive hidden & locked Original Reference layer
  if (data.original_url && !canvaCanvas.getObjects().some(o => o.assetType === 'original_reference')) {
    await new Promise((resRef) => {
      fabric.Image.fromURL(data.original_url, (refImg) => {
        if (refImg && canvaCanvas===sourceCanvas && sourceCanvas._activeDocId===sourceDoc) {
          refImg.set({
            left: 0, top: 0,
            scaleX: logW / (refImg.width || logW),
            scaleY: logH / (refImg.height || logH),
            visible: false,
            selectable: false,
            evented: false,
            excludeFromExport: true,
            assetType: 'original_reference',
            layerCategory: 'Reference',
            name: 'Original Reference (Locked)',
          });
          canvaCanvas.add(refImg);
          canvaCanvas.sendToBack(refImg);
        }
        resRef();
      }, { crossOrigin: 'anonymous' });
    });
  }

  if(canvaCanvas!==sourceCanvas||sourceCanvas._activeDocId!==sourceDoc)return false;
  brandLogoObject = canvaCanvas.getObjects().find(o => o.isBrandLogo || o.assetType === 'brand_logo') || null;
  const cleanTitle = (data.filename || 'Reconstructed Label').replace(/\.[^/.]+$/, '').replace(/_/g, ' ');
  const titleInput = document.getElementById('canvaDocTitleInput');
  if (titleInput) titleInput.value = cleanTitle;

  isHistoryLocked = false;
  canvaCanvas.renderAll();
  pushCanvasHistory();
  refreshLayersList();
  fitCanvasToStage();
  updateCanvasDimensionReadout();
  setSaveStatus('unsaved');
  if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
  if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
  if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
  if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();

  // Optional non-blocking fidelity SSIM evaluation for raster imports
  if (data.artifact_id) {
    try {
      const renderedUrl = getCleanCanvasDataURL(1);
      fetch('/api/canva/evaluate-fidelity', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ artifact_id: data.artifact_id, rendered_data_url: renderedUrl, stats: data.stats }),
      }).then(r => r.json()).then(fid => {
        if (fid?.fidelity && canvaCanvas===sourceCanvas && sourceCanvas._activeDocId===sourceDoc) canvaCanvas._lastFidelity = fid.fidelity;
      }).catch(() => { });
    } catch (_) { }
  }
  if (typeof onComplete === 'function') onComplete();
}

let _activeSmartReconJobId = null;
let _smartReconGen = 0;

async function _safeJsonResponse(res) {
  const ct = (res.headers.get('content-type') || '').toLowerCase();
  const text = await res.text();
  if (!ct.includes('application/json') && text.trim().startsWith('<')) {
    throw new Error(`Server returned HTTP ${res.status} HTML instead of JSON`);
  }
  try {
    return JSON.parse(text);
  } catch (err) {
    throw new Error(`Invalid JSON (HTTP ${res.status}): ${err.message}`);
  }
}

let _activeOcrAbortController = null;
let _activeOcrJobId = null;

async function _diagnoseFetchFailure(err) {
  if (err && err.name === 'AbortError') {
    return 'Request cancelled';
  }
  try {
    const h = await fetch('/health', { method: 'GET', cache: 'no-store' });
    if (h && h.ok) {
      return `Network connection interrupted (${err?.message || 'Failed to fetch'})`;
    }
    return `Backend returned HTTP ${h?.status || 'error'}`;
  } catch (_) {
    return 'Python backend server unavailable (not reachable on this host/port)';
  }
}

async function runDetectionOnlyOcr(fileOrBlob, fileName = 'label.png') {
  if (!canvaCanvas) return;
  const myGen = ++_smartReconGen;
  const reqDocId = canvaCanvas._activeDocId || (`doc_${Date.now()}`);
  canvaCanvas._activeDocId = reqDocId;
  if (_activeOcrAbortController) {
    try { _activeOcrAbortController.abort(); } catch (_) { }
  }
  if (_activeOcrJobId) {
    const prevId = _activeOcrJobId;
    _activeOcrJobId = null;
    fetch(`/api/canva/ocr-jobs/${encodeURIComponent(prevId)}/cancel`, { method: 'POST' }).catch(() => { });
  }
  const abortCtrl = new AbortController();
  _activeOcrAbortController = abortCtrl;

  const tStart = performance.now();
  const pill = document.getElementById('smartReconProgressPill');
  const pctEl = document.getElementById('smartReconPct');
  const stageEl = document.getElementById('smartReconStage');
  const cancelBtn = document.getElementById('smartReconCancelBtn');

  const setProg = (pct, msg) => {
    if (pill) pill.style.display = 'flex';
    if (pctEl) pctEl.textContent = `${Math.round(pct)}%`;
    if (stageEl) stageEl.textContent = msg;
  };
  const hideProg = () => { if (pill) pill.style.display = 'none'; };

  setProg(12, `Submitting ${fileName} to Python OCR worker...`);
  if (cancelBtn) {
    cancelBtn.onclick = () => {
      _smartReconGen++;
      try { abortCtrl.abort(); } catch (_) { }
      if (_activeOcrJobId) {
        const jid = _activeOcrJobId;
        _activeOcrJobId = null;
        fetch(`/api/canva/ocr-jobs/${encodeURIComponent(jid)}/cancel`, { method: 'POST' }).catch(() => { });
      }
      hideProg();
      showToast('OCR detection cancelled; original artwork unchanged.', 'info');
    };
  }

  const fd = new FormData();
  fd.append('file', fileOrBlob, fileName);
  fd.append('use_vision', 'false');
  const ocrModeSel = document.getElementById('ocrDetectionModeSelect');
  fd.append('ocr_mode', (ocrModeSel && ocrModeSel.value) ? ocrModeSel.value : 'professional');

  try {
    const submitRes = await fetch('/api/canva/ocr-jobs', {
      method: 'POST',
      body: fd,
      signal: abortCtrl.signal,
    });
    if (submitRes.status === 401) {
      hideProg();
      return showToast('Session expired; please sign in again. Original artwork preserved.', 'error', 6000);
    }
    const submitData = await _safeJsonResponse(submitRes);
    if (myGen !== _smartReconGen) return;
    if (!submitRes.ok || !submitData.success || !submitData.job_id) {
      hideProg();
      return showToast(`OCR detection failed (${submitData.error || `HTTP ${submitRes.status}`}); original artwork preserved.`, 'error', 5000);
    }

    const jobId = submitData.job_id;
    _activeOcrJobId = jobId;
    let data = null;
    const maxPolls = 220; // ~120s max
    for (let i = 0; i < maxPolls; i++) {
      if (myGen !== _smartReconGen) return;
      await new Promise((r) => setTimeout(r, 550));
      if (myGen !== _smartReconGen) return;
      const pollRes = await fetch(`/api/canva/ocr-jobs/${encodeURIComponent(jobId)}`, {
        method: 'GET',
        signal: abortCtrl.signal,
      });
      if (pollRes.status === 401) {
        hideProg();
        return showToast('Session expired; please sign in again. Original artwork preserved.', 'error', 6000);
      }
      const pollData = await _safeJsonResponse(pollRes);
      if (pollData.status === 'completed' && pollData.result) {
        data = pollData.result;
        break;
      }
      if (pollData.status === 'failed') {
        hideProg();
        return showToast(`OCR worker error (${pollData.error || pollData.error_code || 'Error'}); original artwork preserved.`, 'error', 5000);
      }
      if (pollData.status === 'cancelled') {
        hideProg();
        return;
      }
      setProg(pollData.progress || 40, pollData.stage || 'Detecting text regions...');
    }

    if (_activeOcrJobId === jobId) _activeOcrJobId = null;
    if (myGen !== _smartReconGen || (reqDocId && canvaCanvas._activeDocId !== reqDocId)) return;
    hideProg();
    if (!data || !data.success) {
      return showToast('OCR detection timed out; original artwork preserved.', 'error', 5000);
    }

    const regions = data.regions || [];
    const srcW = data.image_width || canvaCanvas._logicalWidth || 1536;
    const srcH = data.image_height || canvaCanvas._logicalHeight || 512;
    const logW = canvaCanvas._logicalWidth || 1536;
    const logH = canvaCanvas._logicalHeight || 512;
    const scX = logW / srcW;
    const scY = logH / srcH;

    // Remove previous hotspots without touching the original artwork
    isHistoryLocked = true;
    canvaCanvas.getObjects().filter(o => o.isOcrHotspot).forEach(o => canvaCanvas.remove(o));

    regions.forEach((reg, idx) => {
      const effW = reg.oriented_width || reg.width || 40;
      const effH = reg.oriented_height || reg.height || 16;
      const rw = Math.max(8, effW * scX);
      const rh = Math.max(8, effH * scY);
      const rawFs = reg.fontSize || Math.max(8, Math.round(effH * 0.72));
      const safeSrcFs = Math.min(Math.max(8, Math.round(effH * 0.88)), Math.max(8, Math.round(srcH * 0.40)), rawFs);
      const cx = (reg.centerX ?? ((reg.left || 0) + (reg.width || 40) / 2)) * scX;
      const cy = (reg.centerY ?? ((reg.top || 0) + (reg.height || 16) / 2)) * scY;
      const safeMeta = { ...reg, regionId: reg.region_id || `reg_${idx + 1}`, docId: reqDocId, fontSize: safeSrcFs, srcW, srcH, scX, scY };
      const hot = new fabric.Rect({
        left: cx,
        top: cy,
        originX: 'center',
        originY: 'center',
        width: rw,
        height: rh,
        angle: reg.angle || reg.rotation || 0,
        fill: 'rgba(0,0,0,0)',
        stroke: 'transparent',
        strokeWidth: 1.5,
        selectable: true,
        evented: true,
        hasControls: false,
        lockMovementX: true,
        lockMovementY: true,
        excludeFromExport: true,
        isOcrHotspot: true,
        isProtectedBrandLogo: Boolean(reg.isProtectedBrandLogo || reg.role === 'brand_logo' || /^(?:gomzi|tm|™|®|©)$/i.test((reg.text || '').trim())),
        assetType: 'ocr_hotspot',
        layerCategory: 'Detected Text Region',
        ocrConfidence: reg.conf ?? 0.85,
        ocrRegionMeta: safeMeta,
        name: `OCR Region: ${(reg.text || '').split('\n')[0].slice(0, 24) || idx + 1}`,
      });
      canvaCanvas.add(hot);
    });
    isHistoryLocked = false;
    canvaCanvas.renderAll();

    // Auto-sync 3D Smart Fill product category & flavour from detected label text
    if (regions.length && typeof window.applySmartFillToActiveJar === 'function' && !window._smartFillUserLocked) {
      const allTxt = regions.map(r => r.text || '').join(' ').toLowerCase();
      let detProd = null;
      if (allTxt.includes('isolate')) detProd = 'whey_isolate';
      else if (allTxt.includes('pre-workout') || allTxt.includes('pre workout') || allTxt.includes('ignite')) detProd = 'pre_workout';
      else if (allTxt.includes('creatine')) detProd = 'creatine';
      else if (allTxt.includes('bcaa')) detProd = 'bcaa';
      else if (allTxt.includes('eaa')) detProd = 'eaa';
      else if (allTxt.includes('mass gainer') || allTxt.includes('gainer')) detProd = 'mass_gainer';
      else if (allTxt.includes('whey')) detProd = 'whey_concentrate';

      let detFlav = null;
      let customPowderHex = null;
      if (allTxt.includes('peach')) { detFlav = 'mango'; customPowderHex = '#F4B886'; }
      else if (allTxt.includes('chocolate')) detFlav = 'chocolate';
      else if (allTxt.includes('vanilla')) detFlav = 'vanilla';
      else if (allTxt.includes('mango')) detFlav = 'mango';
      else if (allTxt.includes('watermelon')) detFlav = 'watermelon';
      else if (allTxt.includes('blue raspberry')) detFlav = 'blue_raspberry';
      else if (allTxt.includes('orange')) detFlav = 'orange';
      else if (allTxt.includes('fruit punch')) detFlav = 'fruit_punch';
      else if (allTxt.includes('unflavoured') || allTxt.includes('unflavored')) detFlav = 'unflavoured';

      if (detProd || detFlav) {
        const pSel = document.getElementById('smartFillProduct');
        const fSel = document.getElementById('smartFillFlavour');
        if (detProd && pSel) pSel.value = detProd;
        if (detFlav && fSel) fSel.value = detFlav;
        window.applySmartFillToActiveJar({
          enabled: true,
          auto_fill: true,
          ...(detProd ? { product_type: detProd } : {}),
          ...(detFlav ? { flavour: detFlav } : {}),
          ...(customPowderHex ? { powder_color: customPowderHex } : {}),
        });
      }
      // Sync 3D jar capacity if net weight is explicitly detected on a wide label (e.g. 1 KG -> jar_1kg)
      if (typeof window.select3DCategory === 'function' && (logW / Math.max(1, logH)) >= 2.0) {
        if (/\b(1\s*kg|1000\s*g)\b/i.test(allTxt)) window.select3DCategory('jar', 'jar_1kg');
        else if (/\b2\s*kg\b/i.test(allTxt)) window.select3DCategory('jar', 'jar_2kg');
        else if (/\b500\s*g\b/i.test(allTxt)) window.select3DCategory('jar', 'jar_500g');
      }
    }

    const durS = ((performance.now() - tStart) / 1000).toFixed(2);
    canvaCanvas._activeDocSha256 = data.original_sha256 || null;
    canvaCanvas._ocrRegions = regions;
    canvaCanvas._ocrLogInfo = {
      engines: data.ocr_engines_used && data.ocr_engines_used.length ? data.ocr_engines_used : ['easyocr_tiled'],
      duration_s: durS,
      regions: regions.length,
      warnings: data.warnings || [],
      status: 'completed (detection-only)',
    };
    if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
    if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
    if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    if (typeof window.updateProStatusBar === 'function') window.updateProStatusBar();
    showToast(`Detected ${regions.length} text regions (original artwork pixel-locked)`, 'success', 4000);
  } catch (e) {
    hideProg();
    if (e && e.name === 'AbortError') return;
    const diag = await _diagnoseFetchFailure(e);
    showToast(`OCR detection error (${diag}); original artwork preserved.`, 'error', 5500);
  }
}

async function runDetectionOnlyOcrFromUrl(imgUrl, fileName = 'ai_generated_label.png') {
  try {
    const resp = await fetch(imgUrl);
    const blob = await resp.blob();
    await runDetectionOnlyOcr(blob, fileName);
  } catch (e) {
    showToast(`Could not run OCR on AI artwork: ${e.message}`, 'error', 4500);
  }
}

window.splitOcrTextRegion = function (targetObj) {
  if (!targetObj || !targetObj.isOcrHotspot || !targetObj.ocrRegionMeta || !canvaCanvas) return [];
  const meta = targetObj.ocrRegionMeta;
  const txt = String(meta.text || '').trim();
  const lines = txt.split('\n').map(s => s.trim()).filter(Boolean);
  const parts = lines.length >= 2 ? lines : txt.split(/\s{2,}|\s+(?=[A-Z0-9]{2,})/).filter(Boolean);
  if (parts.length < 2) {
    const words = txt.split(/\s+/).filter(Boolean);
    if (words.length < 2) return [targetObj];
    const mid = Math.ceil(words.length / 2);
    parts.splice(0, parts.length, words.slice(0, mid).join(' '), words.slice(mid).join(' '));
  }
  const verticalSplit = lines.length >= 2;
  const created = [];
  isHistoryLocked = true;
  canvaCanvas.remove(targetObj);
  parts.forEach((partTxt, i) => {
    const frac = 1.0 / parts.length;
    const nLeft = verticalSplit ? meta.left : (meta.left + Math.round(meta.width * i * frac));
    const nTop = verticalSplit ? (meta.top + Math.round(meta.height * i * frac)) : meta.top;
    const nW = verticalSplit ? meta.width : Math.max(8, Math.round(meta.width * frac));
    const nH = verticalSplit ? Math.max(8, Math.round(meta.height * frac)) : meta.height;
    const scX = meta.scX || 1;
    const scY = meta.scY || 1;
    const subMeta = {
      ...meta,
      regionId: `${meta.regionId || 'reg'}_s${i + 1}`,
      text: partTxt,
      left: nLeft,
      top: nTop,
      width: nW,
      height: nH,
      oriented_width: nW,
      oriented_height: nH,
      centerX: nLeft + nW * 0.5,
      centerY: nTop + nH * 0.5,
      polygon: null,
    };
    const subHot = new fabric.Rect({
      left: subMeta.centerX * scX,
      top: subMeta.centerY * scY,
      originX: 'center',
      originY: 'center',
      width: Math.max(8, nW * scX),
      height: Math.max(8, nH * scY),
      angle: subMeta.angle || 0,
      fill: 'rgba(0,0,0,0)',
      stroke: 'transparent',
      strokeWidth: 1.5,
      selectable: true,
      evented: true,
      hasControls: false,
      lockMovementX: true,
      lockMovementY: true,
      excludeFromExport: true,
      isOcrHotspot: true,
      assetType: 'ocr_hotspot',
      layerCategory: 'Detected Text Region',
      ocrConfidence: targetObj.ocrConfidence ?? 0.85,
      ocrRegionMeta: subMeta,
      name: `OCR Region: ${partTxt.slice(0, 24)}`,
    });
    canvaCanvas.add(subHot);
    created.push(subHot);
  });
  isHistoryLocked = false;
  if (created[0]) canvaCanvas.setActiveObject(created[0]);
  canvaCanvas.requestRenderAll();
  if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
  if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
  return created;
};

const _LOADED_STUDIO_FONTS = new Set();

function _ensureFontOptionInSelects(family) {
  if (!family) return;
  ['quickEditFontSelect', 'inlinePopFont', 'rightEditFont', 'canvaFontFamily'].forEach((id) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    const exists = Array.from(sel.options).some((o) => o.value === family || o.textContent === family);
    if (!exists) {
      const opt = document.createElement('option');
      opt.value = family;
      opt.textContent = family;
      sel.appendChild(opt);
    }
  });
}
window._ensureFontOptionInSelects = _ensureFontOptionInSelects;

async function _ensureStudioFontLoaded(fontFamily, fontWeight = '400', fontStyle = 'normal', fontFileUrl = '') {
  if (!fontFamily || typeof document === 'undefined' || !document.fonts) return;
  _ensureFontOptionInSelects(fontFamily);
  const wStr = String(fontWeight || '400');
  const sStr = String(fontStyle || 'normal').toLowerCase() === 'italic' ? 'italic' : 'normal';
  const key = `${fontFamily}|${wStr}|${sStr}|${fontFileUrl || ''}`;
  if (_LOADED_STUDIO_FONTS.has(key)) return;

  try {
    let url = fontFileUrl;
    if (!url) {
      const res = await fetch(`/api/fonts/registry?q=${encodeURIComponent(fontFamily)}&style=${encodeURIComponent(sStr)}&limit=1`);
      if (res.ok) {
        const data = await res.json();
        const match = (data.fonts || []).find((f) => f.family.toLowerCase() === fontFamily.toLowerCase()) || data.fonts?.[0];
        if (match?.url) url = match.url;
      }
    }
    if (url && typeof FontFace !== 'undefined') {
      const ff = new FontFace(fontFamily, `url("${url}")`, { weight: wStr, style: sStr });
      await ff.load();
      document.fonts.add(ff);
    }
    await document.fonts.load(`${sStr} ${wStr} 24px "${fontFamily}"`);
    if (typeof fabric !== 'undefined' && fabric.util && typeof fabric.util.clearFabricFontCache === 'function') {
      fabric.util.clearFabricFontCache(fontFamily);
    }
    _LOADED_STUDIO_FONTS.add(key);
  } catch (_) { }
}
window._ensureStudioFontLoaded = _ensureStudioFontLoaded;

async function deleteOcrTextRegion(targetObj) {
  if (!targetObj || !targetObj.isOcrHotspot || !targetObj.ocrRegionMeta || !canvaCanvas) return false;
  if (targetObj.isProtectedBrandLogo && !targetObj._logoUnlocked) return false;
  if (!confirm('Remove this printed text region from the working copy?')) return false;
  const origin = canvaCanvas, doc = origin._activeDocId;
  const relevant = () => origin === canvaCanvas && origin._activeDocId === doc && origin.contains(targetObj);
  const meta = targetObj.ocrRegionMeta;
  const origUrl = canvaCanvas._originalReferenceUrl;
  if (!origUrl) {
    showToast('Original artwork reference missing.', 'error');
    return false;
  }
  let imgDataUrl = origUrl;
  if (!imgDataUrl.startsWith('data:')) {
    const resp = await fetch(origUrl);
    const blob = await resp.blob();
    imgDataUrl = await new Promise((resolve) => {
      const rd = new FileReader();
      rd.onload = () => resolve(rd.result);
      rd.readAsDataURL(blob);
    });
  }
  const repRes = await fetch('/api/canva/repair-text-region', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image_data: imgDataUrl,
      left: meta.left,
      top: meta.top,
      width: meta.width,
      height: meta.height,
      polygon: meta.polygon || null,
      pad_px: 4,
    }),
  });
  const rep = await _safeJsonResponse(repRes);
  if (!rep.success || !rep.patch_data_url) {
    showToast(`Delete text failed: ${rep.error || 'Repair error'}`, 'error', 4500);
    return false;
  }
  const scX = meta.scX || 1;
  const scY = meta.scY || 1;
  const applied = await new Promise((resolve) => {
    fabric.Image.fromURL(rep.patch_data_url, (patchImg) => {
      if (!relevant() || !patchImg || isHistoryLocked) return resolve(false);
      isHistoryLocked = true;
      if (patchImg) {
        patchImg.set({
          left: rep.patch_left * scX,
          top: rep.patch_top * scY,
          scaleX: scX,
          scaleY: scY,
          selectable: false,
          evented: false,
          assetType: 'local_repair_patch',
          layerCategory: 'Repair Patches',
          name: `Removed Text: ${(meta.text || '').slice(0, 18)}`,
        });
        canvaCanvas.add(patchImg);
      }
      canvaCanvas.remove(targetObj);
      isHistoryLocked = false;
      resolve(true);
    });
  });
  if (!applied) return false;
  canvaCanvas.requestRenderAll();
  pushCanvasHistory();
  refreshLayersList();
  setSaveStatus('unsaved');
  if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
  showToast('Removed raster text region cleanly', 'info');
  return true;
}

function _resolveOriginalReferenceUrl() {
  if (!canvaCanvas) return null;
  if (canvaCanvas._originalReferenceUrl) return canvaCanvas._originalReferenceUrl;
  const objs = canvaCanvas.getObjects() || [];
  const refObj = objs.find(o => o.assetType === 'original_reference' || o.assetType === 'full_label_artwork');
  if (refObj && typeof refObj.getSrc === 'function' && refObj.getSrc()) {
    canvaCanvas._originalReferenceUrl = refObj.getSrc();
    return canvaCanvas._originalReferenceUrl;
  }
  const anyImg = objs.find(o => o.type === 'image' && !o.isTempInlineMask && o.assetType !== 'local_repair_patch');
  if (anyImg && typeof anyImg.getSrc === 'function' && anyImg.getSrc()) {
    canvaCanvas._originalReferenceUrl = anyImg.getSrc();
    return canvaCanvas._originalReferenceUrl;
  }
  return null;
}

function fitsOcrRegion(obj, width, height) {
  // Use the object's local axes. A rotated screen rectangle includes neighbouring artwork.
  const w = obj.getScaledWidth(), h = obj.getScaledHeight();
  return width > 0 && height > 0 && w <= width + 1 && h <= height + 1;
}

async function applyLocalTextRegionEdit(targetObj, nextProps) {
  if (!targetObj || !canvaCanvas) return;
  if (targetObj.isProtectedBrandLogo && !targetObj._logoUnlocked && !nextProps?._allowLogoReplace) {
    return showToast('Brand wordmark is protected. Unlock logo explicitly before editing.', 'info', 3500);
  }
  if (targetObj.isOcrHotspot && targetObj.ocrRegionMeta) {
    const editCanvas = canvaCanvas;
    const editRevision = window._activeLabelDocRev;
    const meta = targetObj.ocrRegionMeta;
    const origText = (meta.text || '').trim();
    const newText = (nextProps.text ?? origText).trim();
    const origAngle = meta.angle || meta.rotation || 0;
    const nextAngle = nextProps.angle ?? origAngle;
    const targetFamily = (nextProps.fontFamily || meta.fontFamily || 'Inter').trim();
    const targetWeight = String(nextProps.fontWeight || meta.fontWeight || '400');
    const targetStyle = String(nextProps.fontStyle || meta.fontStyle || 'normal');
    const _normC = (c) => String(c || '').trim().toLowerCase().replace(/^#([0-9a-f]{3})$/, (_, x) => `#${x[0]}${x[0]}${x[1]}${x[1]}${x[2]}${x[2]}`);
    const origFill = _normC(meta.color || nextProps.fill || '');
    const nextFill = _normC(nextProps.fill || meta.color || '');
    const styleUnchanged =
      Boolean(nextProps._unchanged) ||
      (
        newText === origText &&
        Math.abs((nextProps.fontSize ?? meta.fontSize ?? 20) - (meta.fontSize ?? 20)) < 1.2 &&
        targetFamily.toLowerCase() === String(meta.fontFamily || targetFamily).trim().toLowerCase() &&
        targetWeight === String(meta.fontWeight || targetWeight) &&
        targetStyle === String(meta.fontStyle || targetStyle) &&
        nextFill === origFill &&
        Math.abs(nextAngle - origAngle) < 0.75 &&
        (nextProps.charSpacing ?? meta.charSpacing ?? 0) === (meta.charSpacing ?? 0) &&
        Math.abs((nextProps.lineHeight ?? meta.lineHeight ?? 1.12) - (meta.lineHeight ?? 1.12)) < 0.02 &&
        Boolean(nextProps.underline) === Boolean(meta.underline) &&
        String(nextProps.textAlign || meta.align || 'left') === String(meta.align || 'left') &&
        (nextProps._preserveOriginalStyle === undefined || Boolean(nextProps._preserveOriginalStyle))
      );
    if (styleUnchanged) {
      return showToast('No changes detected; original artwork preserved pixel-for-pixel.', 'info');
    }
    const origUrl = _resolveOriginalReferenceUrl();
    if (!origUrl) return showToast('Original artwork reference missing.', 'error');
    const srcOk = await _verifyOriginalSourceIntegrity();
    if (!srcOk) return;

    // Convert original image URL (if relative) to data URL if needed, or send canvas clean snapshot of original
    let imgDataUrl = origUrl;
    if (!imgDataUrl.startsWith('data:')) {
      const resp = await fetch(origUrl);
      const blob = await resp.blob();
      imgDataUrl = await new Promise((resolve) => {
        const rd = new FileReader();
        rd.onload = () => resolve(rd.result);
        rd.readAsDataURL(blob);
      });
    }

    const repRes = await fetch('/api/canva/repair-text-region', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_data: imgDataUrl,
        left: meta.left,
        top: meta.top,
        width: meta.width,
        height: meta.height,
        polygon: meta.polygon || null,
        pad_px: Math.max(2, Math.min(5, Math.round((meta.height || 16) * 0.18))),
      }),
    });
    const rep = await _safeJsonResponse(repRes);
    if (!rep.success || !rep.patch_data_url) {
      return showToast(`Local repair failed: ${rep.error || 'Error'}`, 'error', 5000);
    }

    const scX = meta.scX || 1;
    const scY = meta.scY || 1;
    const cx = (meta.centerX ?? ((meta.left || 0) + (meta.width || 40) / 2)) * scX;
    const cy = (meta.centerY ?? ((meta.top || 0) + (meta.height || 16) / 2)) * scY;

    await _ensureStudioFontLoaded(targetFamily, targetWeight, targetStyle, meta.fontFileUrl || '');

    let createdPatch = null;
    try {
      await new Promise((resolve) => {
        fabric.Image.fromURL(rep.patch_data_url, (patchImg) => {
          if (patchImg && (patchImg.width || patchImg.getScaledWidth?.())) {
            patchImg.set({
              left: rep.patch_left * scX,
              top: rep.patch_top * scY,
              scaleX: scX,
              scaleY: scY,
              selectable: false,
              evented: false,
              assetType: 'local_repair_patch',
              layerCategory: 'Repair Patches',
              name: `Repair Patch: ${origText.slice(0, 18)}`,
            });
            createdPatch = patchImg;
          }
          resolve();
        }, { crossOrigin: 'anonymous' });
      });
    } catch (_) {
      createdPatch = null;
    }

    if (canvaCanvas !== editCanvas || window._activeLabelDocRev !== editRevision || !editCanvas.getObjects().includes(targetObj)) return;
    if (!createdPatch) {
      return showToast('Background repair image failed to load; original artwork preserved.', 'error', 5000);
    }

    // Capture deterministic synchronous pixel snapshot immediately before mutating canvas
    let _beforeEditBuf = null;
    let _snapW = 0, _snapH = 0;
    try {
      const lowEl = canvaCanvas.lowerCanvasEl;
      if (lowEl && lowEl.width > 0 && lowEl.height > 0) {
        const prevSup = canvaCanvas._suppressOcrOverlays;
        canvaCanvas._suppressOcrOverlays = true;
        canvaCanvas.discardActiveObject();
        canvaCanvas.renderAll();
        canvaCanvas._suppressOcrOverlays = prevSup;
        _snapW = lowEl.width;
        _snapH = lowEl.height;
        _beforeEditBuf = new Uint8ClampedArray(lowEl.getContext('2d').getImageData(0, 0, _snapW, _snapH).data);
      }
    } catch (_) { _beforeEditBuf = null; }



    const origBoxW = Math.max(24, (meta.oriented_width || meta.width || 40) * scX);
    const origBoxH = Math.max(12, (meta.oriented_height || meta.height || 16) * scY);
    const reqDocFs = Math.max(7, Math.round((nextProps.fontSize || meta.fontSize || 20) * scY));
    const maxSafeFs = Math.max(10, Math.round(origBoxH * 1.12));
    const tb = new fabric.Textbox(newText, {
      left: cx,
      top: cy,
      originX: 'center',
      originY: 'center',
      width: Math.min(canvaCanvas._logicalWidth || 1600, origBoxW),
      fontSize: Math.min(reqDocFs, maxSafeFs),
      fontFamily: targetFamily,
      fontWeight: targetWeight,
      fontStyle: targetStyle,
      fontFaceId: meta.fontFaceId || '',
      fontFileUrl: meta.fontFileUrl || '',
      underline: Boolean(nextProps.underline),
      fill: nextProps.fill || meta.color || '#20251F',
      textAlign: nextProps.textAlign || meta.align || 'left',
      charSpacing: nextProps.charSpacing ?? meta.charSpacing ?? 0,
      lineHeight: nextProps.lineHeight || meta.lineHeight || 1.12,
      angle: nextAngle,
      editable: true,
      assetType: 'editable_text',
      layerCategory: meta.isTableCell ? 'Nutrition Table Cell' : 'Editable Text',
      ocrRegionMeta: meta,
      ocrRegionId: meta.region_id || targetObj.ocrRegionId || '',
      ocrConfidence: meta.conf ?? 0.85,
      _wasEdited: true,
      _repairPatchObj: createdPatch,
      name: `Edited Text: ${newText.slice(0, 22)}`,
    });

    // Reconstruct multicolor runs when user preserved original base color
    const keepOrigStyle = nextProps._preserveOriginalStyle !== undefined ? Boolean(nextProps._preserveOriginalStyle) : (nextFill === origFill);
    if (Array.isArray(meta.colorRuns) && meta.colorRuns.length >= 2 && keepOrigStyle && typeof tb.setSelectionStyles === 'function') {
      meta.colorRuns.forEach((run, rIdx) => {
        if (!run || !run.color) return;
        if (run.start < newText.length) {
          const endIdx = (rIdx === meta.colorRuns.length - 1) ? newText.length : Math.min(newText.length, run.end);
          tb.setSelectionStyles({ fill: run.color }, run.start, endIdx);
        }
      });
    }

    // Reconstruct metallic/gradient/shadow text effects when Preserve Original Style is active
    const gradColors = (Array.isArray(meta.textEffects?.gradientColors) && meta.textEffects.gradientColors.length >= 3)
      ? meta.textEffects.gradientColors
      : (Array.isArray(nextProps._gradientColors) && nextProps._gradientColors.length >= 3 ? nextProps._gradientColors : null);
    if (keepOrigStyle && gradColors && typeof fabric.Gradient === 'function') {
      const gh = Math.max(16, tb.height || tb.fontSize || 24);
      tb.set('fill', new fabric.Gradient({
        type: 'linear',
        gradientUnits: 'pixels',
        coords: { x1: 0, y1: -gh * 0.5, x2: 0, y2: gh * 0.5 },
        colorStops: [
          { offset: 0, color: gradColors[0] },
          { offset: 0.5, color: gradColors[1] },
          { offset: 1, color: gradColors[2] },
        ],
      }));
    }
    if (keepOrigStyle && meta.textEffects?.shadow && typeof fabric.Shadow === 'function') {
      tb.set('shadow', new fabric.Shadow(meta.textEffects.shadow));
    }

    if (nextProps._inlineStyles && Object.keys(nextProps._inlineStyles).length) {
      tb.set('styles', nextProps._inlineStyles);
    }
    tb.initDimensions();
    const initialFs = tb.fontSize || 12;
    // Preserve original font size by default; adjust letter spacing first, only shrink on explicit autoFit
    if (!nextProps.allowOverflow) {
      if (tb.getScaledWidth() > origBoxW * 1.06 && (tb.charSpacing || 0) >= -15) {
        tb.set('charSpacing', -25);
        if (typeof tb.initDimensions === 'function') tb.initDimensions();
      }
      if (nextProps.autoFit) {
        let curFs = initialFs;
        const minSafeFs = Math.max(9, Math.round(initialFs * 0.78));
        while ((tb.getScaledWidth() > origBoxW * 1.06 || tb.height > origBoxH * 1.20) && curFs > minSafeFs) {
          curFs -= 1;
          tb.set({ fontSize: curFs, width: origBoxW });
          if (typeof tb.initDimensions === 'function') tb.initDimensions();
        }
      }
    }
    if (!fitsOcrRegion(tb, origBoxW, origBoxH)) {
      return showToast('Text exceeds the original area. Reduce font size or shorten text.', 'warning');
    }
    if (canvaCanvas !== editCanvas || window._activeLabelDocRev !== editRevision ||
      !editCanvas.getObjects().includes(targetObj)) return;
    isHistoryLocked = true;
    try {
      // Layer 1 protection: keep original artwork visible and never replace it with a repair patch.
      const baseObjs = canvaCanvas.getObjects().filter(o => o && (o.isBaseLabel || o.assetType === 'full_label_artwork' || o.assetType === 'original_artwork' || o.layerCategory === 'Original Artwork'));
      baseObjs.forEach(o => { if (!o.visible) o.set('visible', true); });
      createdPatch.set({ selectable: false, evented: false, excludeFromExport: false });
      canvaCanvas.add(createdPatch);
      canvaCanvas.remove(targetObj);
      canvaCanvas.add(tb);
      // Keep base artwork strictly behind repair patches and editable text.
      baseObjs.forEach(o => canvaCanvas.sendToBack(o));
    } finally {
      isHistoryLocked = false;
    }
    const prevSupAfter = canvaCanvas._suppressOcrOverlays;
    canvaCanvas._suppressOcrOverlays = true;
    canvaCanvas.renderAll();
    canvaCanvas._suppressOcrOverlays = prevSupAfter;

    // Real pixel-protection verification outside authorized edit region (before UI selection overlay)
    let pixelVerified = true;
    try {
      const lowEl = canvaCanvas.lowerCanvasEl;
      if (_beforeEditBuf && lowEl && lowEl.width === _snapW && lowEl.height === _snapH) {
        const afterBuf = lowEl.getContext('2d').getImageData(0, 0, _snapW, _snapH).data;
        const dpr = (_snapW / Math.max(1, canvaCanvas.width || _snapW));
        if (createdPatch) createdPatch.setCoords();
        tb.setCoords();
        const pRect = createdPatch ? createdPatch.getBoundingRect(false, true) : null;
        const tRect = tb.getBoundingRect(false, true);
        const minL = Math.min(pRect ? pRect.left : tRect.left, tRect.left);
        const minT = Math.min(pRect ? pRect.top : tRect.top, tRect.top);
        const maxR = Math.max(pRect ? (pRect.left + pRect.width) : (tRect.left + tRect.width), tRect.left + tRect.width);
        const maxB = Math.max(pRect ? (pRect.top + pRect.height) : (tRect.top + tRect.height), tRect.top + tRect.height);
        const shPad = tb.shadow ? Math.ceil((tb.shadow.blur || 0) + Math.max(Math.abs(tb.shadow.offsetX || 0), Math.abs(tb.shadow.offsetY || 0))) : 0;
        const padMargin = 6 + Math.min(20, shPad);
        const authRects = [];
        const addRect = (r, pad) => {
          if (!r) return;
          authRects.push([
            Math.floor(r.left * dpr) - pad,
            Math.floor(r.top * dpr) - pad,
            Math.ceil((r.left + r.width) * dpr) + pad,
            Math.ceil((r.top + r.height) * dpr) + pad,
          ]);
        };
        addRect(pRect, 6);
        addRect(tRect, padMargin);
        canvaCanvas.getObjects().forEach(o => {
          if (o !== tb && o.assetType === 'editable_text') {
            o.setCoords();
            addRect(o.getBoundingRect(false, true), 6);
          }
        });
        let outsideChanged = 0, maxDiff = 0, chMinX = 99999, chMinY = 99999, chMaxX = -1, chMaxY = -1;
        for (let y = 0; y < _snapH; y += 2) {
          for (let x = 0; x < _snapW; x += 2) {
            let inAuth = false;
            for (let k = 0; k < authRects.length; k++) {
              const ar = authRects[k];
              if (x >= ar[0] && x <= ar[2] && y >= ar[1] && y <= ar[3]) { inAuth = true; break; }
            }
            if (inAuth) continue;
            const i = (y * _snapW + x) * 4;
            const d = Math.max(Math.abs(afterBuf[i] - _beforeEditBuf[i]), Math.abs(afterBuf[i + 1] - _beforeEditBuf[i + 1]), Math.abs(afterBuf[i + 2] - _beforeEditBuf[i + 2]));
            if (d > 38) {
              outsideChanged++;
              if (d > maxDiff) maxDiff = d;
              if (x < chMinX) chMinX = x;
              if (y < chMinY) chMinY = y;
              if (x > chMaxX) chMaxX = x;
              if (y > chMaxY) chMaxY = y;
            }
          }
        }
        pixelVerified = (outsideChanged === 0);
        window._lastPixelVerifyDebug = { outsideChanged, maxDiff, authRects, chMinX, chMinY, chMaxX, chMaxY, greenText: meta.text, pRect, tRect, _snapW, _snapH, dpr };
      }
    } catch (_) { pixelVerified = false; }

    isHistoryLocked = true;
    canvaCanvas.setActiveObject(tb);
    isHistoryLocked = false;
    canvaCanvas.renderAll();

    window._lastEditPixelVerified = pixelVerified;
    if (!pixelVerified && !nextProps.allowUnauthorizedPixels) {
      isHistoryLocked = true;
      canvaCanvas.remove(tb);
      if (createdPatch) canvaCanvas.remove(createdPatch);
      canvaCanvas.add(targetObj);
      isHistoryLocked = false;
      canvaCanvas.renderAll();
      window._editTxState = 'REJECTED';
      return showToast('Edit rejected: unauthorized pixels outside edit region changed.', 'error', 4500);
    }
    window._activeLabelDocRev = (window._activeLabelDocRev || 0) + 1;
    window._smartEditHistory = window._smartEditHistory || [];
    window._smartEditHistory.push({
      orig: origText,
      replacement: newText,
      regionName: tb.name,
      timestamp: new Date().toLocaleTimeString(),
      targetObj: tb,
    });
    pushCanvasHistory();
    refreshLayersList();
    if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
    if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
    if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
    showToast('Updated selected text region (surrounding pixels verified)', 'success');
    return;
  }

  // Already an editable_text object (update in-place without duplicating patches or objects)
  const prevText = targetObj.text || '';
  const nextText = nextProps.text ?? prevText;
  if (nextProps.fontFamily) {
    await _ensureStudioFontLoaded(nextProps.fontFamily, nextProps.fontWeight || targetObj.fontWeight, nextProps.fontStyle || targetObj.fontStyle);
  }
  const cleanSet = {
    text: nextText,
    fontFamily: nextProps.fontFamily || targetObj.fontFamily,
    fontSize: nextProps.fontSize || targetObj.fontSize,
    fontWeight: nextProps.fontWeight || targetObj.fontWeight,
    fontStyle: nextProps.fontStyle || targetObj.fontStyle,
    underline: nextProps.underline !== undefined ? Boolean(nextProps.underline) : Boolean(targetObj.underline),
    textAlign: nextProps.textAlign || targetObj.textAlign,
    charSpacing: nextProps.charSpacing !== undefined ? nextProps.charSpacing : targetObj.charSpacing,
    lineHeight: nextProps.lineHeight || targetObj.lineHeight,
  };
  const meta2 = targetObj.ocrRegionMeta;
  const gradColors2 = (Array.isArray(meta2?.textEffects?.gradientColors) && meta2.textEffects.gradientColors.length >= 3)
    ? meta2.textEffects.gradientColors
    : (Array.isArray(nextProps._gradientColors) && nextProps._gradientColors.length >= 3 ? nextProps._gradientColors : null);
  if (nextProps._preserveOriginalStyle && gradColors2 && typeof fabric.Gradient === 'function') {
    const gh2 = Math.max(16, targetObj.height || cleanSet.fontSize || 24);
    cleanSet.fill = new fabric.Gradient({
      type: 'linear',
      gradientUnits: 'pixels',
      coords: { x1: 0, y1: -gh2 * 0.5, x2: 0, y2: gh2 * 0.5 },
      colorStops: [
        { offset: 0, color: gradColors2[0] },
        { offset: 0.5, color: gradColors2[1] },
        { offset: 1, color: gradColors2[2] },
      ],
    });
    if (meta2?.textEffects?.shadow && typeof fabric.Shadow === 'function') {
      cleanSet.shadow = new fabric.Shadow(meta2.textEffects.shadow);
    }
  } else {
    cleanSet.fill = nextProps.fill || targetObj.fill;
    if (nextProps._preserveOriginalStyle === false) {
      cleanSet.shadow = null;
    }
  }
  if (meta2?.width && meta2?.height) {
    const options = { ...targetObj.toObject(), ...cleanSet };
    delete options.text;
    const probe = new fabric.Textbox(cleanSet.text ?? targetObj.text, options);
    if (!fitsOcrRegion(probe, (meta2.oriented_width || meta2.width) * (meta2.scX || 1),
      (meta2.oriented_height || meta2.height) * (meta2.scY || 1))) {
      return showToast('Text exceeds the original area. Reduce font size or shorten text.', 'warning');
    }
  }
  isHistoryLocked = true;
  targetObj.set(cleanSet);
  targetObj._wasEdited = true;
  targetObj.name = `Edited Text: ${nextText.slice(0, 22)}`;
  targetObj.setCoords();
  isHistoryLocked = false;
  window._activeLabelDocRev = (window._activeLabelDocRev || 0) + 1;
  canvaCanvas.renderAll();
  window._smartEditHistory = window._smartEditHistory || [];
  window._smartEditHistory.push({
    orig: prevText,
    replacement: nextText,
    regionName: targetObj.name || 'Text Region',
    timestamp: new Date().toLocaleTimeString(),
    targetObj,
  });
  pushCanvasHistory();
  refreshLayersList();
  if (typeof updateSmartLayerViewCounts === 'function') updateSmartLayerViewCounts();
  if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
  if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
  showToast('Applied text edit cleanly', 'success');
}

async function runAutoSmartReconstruct(fileOrBlob, fileName = 'label.png') {
  const myGen = ++_smartReconGen;
  const tStart = performance.now();
  const pill = document.getElementById('smartReconProgressPill');
  const pctEl = document.getElementById('smartReconPct');
  const stageEl = document.getElementById('smartReconStage');
  const cancelBtn = document.getElementById('smartReconCancelBtn');

  const setProgress = (pct, msg) => {
    if (pill) pill.style.display = 'flex';
    if (pctEl) pctEl.textContent = `${Math.round(pct)}%`;
    if (stageEl) stageEl.textContent = msg;
  };
  const hideProgress = () => {
    if (pill) pill.style.display = 'none';
    _activeSmartReconJobId = null;
  };

  setProgress(5, `Uploading ${fileName}...`);
  const formData = new FormData();
  formData.append('file', fileOrBlob, fileName);

  try {
    const jobRes = await fetch('/api/canva/import-design/async', { method: 'POST', body: formData });
    const jobInit = await _safeJsonResponse(jobRes);
    let data = null;

    if (jobInit.success && jobInit.job_id) {
      _activeSmartReconJobId = jobInit.job_id;
      if (cancelBtn) {
        cancelBtn.onclick = async () => {
          const jid = _activeSmartReconJobId;
          hideProgress();
          if (jid) {
            await fetch(`/api/canva/import-design/cancel/${jid}`, { method: 'POST' }).catch(() => { });
          }
          showToast('Smart reconstruction cancelled; original artwork preserved.', 'info');
        };
      }
      for (let attempt = 0; attempt < 360; attempt++) {
        if (_activeSmartReconJobId !== jobInit.job_id || myGen !== _smartReconGen) return;
        await new Promise(r => setTimeout(r, 500));
        if (myGen !== _smartReconGen) return;
        const stRes = await fetch(`/api/canva/import-design/status/${jobInit.job_id}`);
        const stJson = await _safeJsonResponse(stRes);
        setProgress(stJson.progress || 15, stJson.stage || 'Analyzing layout & detecting text...');
        if (stJson.status === 'completed' && stJson.result) {
          data = stJson.result;
          break;
        }
        if (stJson.status === 'failed' || stJson.status === 'cancelled') {
          hideProgress();
          showToast(`Smart reconstruction failed (${stJson.error || stJson.status}); original artwork preserved.`, 'error', 5500);
          return;
        }
      }
    } else {
      const syncForm = new FormData();
      syncForm.append('file', fileOrBlob, fileName);
      setProgress(45, 'Detecting text & reconstructing editable layers...');
      const res = await fetch('/api/canva/import-design', { method: 'POST', body: syncForm });
      data = await _safeJsonResponse(res);
    }

    if (!data?.success) {
      hideProgress();
      showToast(`Smart reconstruction unavailable (${data?.error || 'Error'}); original artwork preserved.`, 'error', 5500);
      return;
    }

    if (myGen !== _smartReconGen) return;
    setProgress(95, 'Building editable layers & synchronizing 3D preview...');
    const durS = ((performance.now() - tStart) / 1000).toFixed(2);
    data._ocrDurationS = durS;
    await hydrateReconstructedScene(data, () => {
      hideProgress();
      const st = data.stats || {};
      showToast(
        `Smart Import ready: ${st.text_objects || 0} editable text & ${st.vector_objects || 0} vector layers`,
        'success',
        4500
      );
    });
  } catch (e) {
    hideProgress();
    showToast(`Smart reconstruction error (${e.message}); original artwork preserved.`, 'error', 5500);
  }
}

async function runAutoSmartReconstructFromUrl(imgUrl, fileName = 'ai_generated_label.png') {
  try {
    const resp = await fetch(imgUrl);
    const blob = await resp.blob();
    await runAutoSmartReconstruct(blob, fileName);
  } catch (e) {
    showToast(`Could not auto-reconstruct AI artwork: ${e.message}`, 'error', 4500);
  }
}

function restoreOriginalArtwork() {
  if (!canvaCanvas) return;
  const refObj = canvaCanvas.getObjects().find(o => o.assetType === 'original_reference');
  const refUrl = canvaCanvas._originalReferenceUrl || refObj?.getSrc?.();
  if (!refUrl) {
    return showToast('No original reference artwork available for this canvas.', 'info');
  }
  // Remove any legacy clean plate, repair patches, replacement texts, and hotspots
  canvaCanvas.getObjects().filter(o =>
    o.assetType === 'clean_plate_base' ||
    o.assetType === 'repair_patch' ||
    o.assetType === 'editable_text' ||
    o.isOcrHotspot ||
    (o.name && o.name.startsWith('Grab Text:'))
  ).forEach(o => canvaCanvas.remove(o));

  const pop = document.getElementById('quickEditTextPopover');
  if (pop) pop.style.display = 'none';
  const strip = document.getElementById('ocrStatusStrip');
  if (strip) strip.style.display = 'none';
  openImageAsFullLabel(refUrl, canvaCanvas._originalFilename || 'Restored Original Artwork', { skipConfirm: true });
  if (window.gomziProV2 && typeof window.gomziProV2.refreshAll === 'function') {
    setTimeout(() => window.gomziProV2.refreshAll(), 150);
  }
  showToast('Restored original uploaded artwork cleanly.', 'success');
}

let _showOcrBoxOverlays = false;

function updateOcrStatusStrip() {
  if (!canvaCanvas) return;
  const strip = document.getElementById('ocrStatusStrip');
  const lbl = document.getElementById('ocrRegionCountLabel');
  const textObjs = canvaCanvas.getObjects().filter(o => (o.isOcrHotspot || o.assetType === 'editable_text') && o.visible !== false);
  if (strip && lbl) {
    if (textObjs.length > 0) {
      strip.style.display = 'flex';
      lbl.textContent = `✓ ${textObjs.length} text regions detected · Click any text to edit`;
    } else {
      strip.style.display = 'none';
    }
  }
}

function initOcrTextBoxesAndQuickEdit() {
  const toggleBtn = document.getElementById('ocrTextBoxesToggleBtn');
  if (toggleBtn) {
    toggleBtn.style.background = '#FFFFFF';
    toggleBtn.style.borderColor = '#D5DCE0';
    toggleBtn.setAttribute('aria-pressed','false');
    toggleBtn.onclick = () => {
      _showOcrBoxOverlays = !_showOcrBoxOverlays;
      toggleBtn.style.background = _showOcrBoxOverlays ? '#EDF1DF' : '#FFFFFF';
      toggleBtn.style.borderColor = _showOcrBoxOverlays ? '#74883D' : '#D5DCE0';
      toggleBtn.setAttribute('aria-pressed',String(_showOcrBoxOverlays));
      if (canvaCanvas) canvaCanvas.requestRenderAll();
    };
  }

  const editLabelBtn = document.getElementById('btnEditThisLabel');
  if (editLabelBtn) {
    editLabelBtn.onclick = () => {
      activateSmartTextEditMode(true);
      if (canvaCanvas) {
        const firstText = canvaCanvas.getObjects().find(o => (o.pdfSourceText || o.isOcrHotspot || ['i-text','textbox','text'].includes(o.type)) && o.visible !== false && !o.isProtectedBrandLogo);
        if (firstText) {
          editStudioTextTarget(firstText);
        } else {
          showToast('Upload a label or click Detect Text (OCR) to detect editable text regions.', 'info');
        }
      }
    };
  }

  // Dedicated Smart Text Editing Mode helpers (Left Smart Edit Tools + Right Edit Selected Text + Bottom Tabs)
  window._smartEditHistory = window._smartEditHistory || [];

  window.updateSmartLayerViewCounts = function () {
    if (!canvaCanvas) return;
    const objs = canvaCanvas.getObjects();
    const hotspots = objs.filter(o => o.isOcrHotspot && o.visible !== false);
    const texts = objs.filter(o => o.assetType === 'editable_text' && o.visible !== false);
    const patches = objs.filter(o => o.assetType === 'local_repair_patch');
    const detEl = document.getElementById('layerCountDetectedRegions');
    const edEl = document.getElementById('layerCountEditableTexts');
    const patEl = document.getElementById('layerCountRepairPatches');
    if (detEl) detEl.textContent = String((canvaCanvas._ocrLogInfo?.regions) || (hotspots.length + texts.length));
    if (edEl) edEl.textContent = String(texts.length);
    if (patEl) patEl.textContent = String(patches.length);
  };

  window.renderSmartBottomTabs = function () {
    if (!canvaCanvas) return;
    const tbody = document.getElementById('smartDetectedRegionsTbody');
    const texts = canvaCanvas.getObjects().filter(o => (o.isOcrHotspot || o.assetType === 'editable_text') && o.visible !== false);
    const active = canvaCanvas.getActiveObject();
    if (tbody) {
      tbody.innerHTML = '';
      texts.forEach((obj, idx) => {
        const tr = document.createElement('tr');
        const isSel = active === obj;
        const conf = obj.ocrConfidence != null ? Math.round(obj.ocrConfidence * 100) : 85;
        const lowConf = conf < 65;
        const txtVal = obj.isOcrHotspot ? (obj.ocrRegionMeta?.text || '') : (obj.text || '');
        tr.style.cursor = 'pointer';
        tr.style.borderBottom = '1px solid #EEF1EC';
        tr.style.background = isSel ? '#E7EFCF' : (lowConf ? '#FEF7E6' : '#FFFFFF');
        const esc = (s) => String(s || '').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        tr.innerHTML = `
          <td style="padding:4px 6px;"><input type="checkbox" ${isSel ? 'checked' : ''} /></td>
          <td style="padding:4px 6px;">${idx + 1}</td>
          <td style="padding:4px 6px;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(txtVal.replace(/\n/g, ' '))}</td>
          <td style="padding:4px 6px;color:${lowConf ? '#B45309' : '#3E4D1C'};font-weight:600;">${conf}%${lowConf ? ' ⚠' : ''}</td>
          <td style="padding:4px 6px;color:#687168;">${Math.round(obj.left || 0)}, ${Math.round(obj.top || 0)}, ${Math.round((obj.width || 0) * (obj.scaleX || 1))}, ${Math.round((obj.height || 0) * (obj.scaleY || 1))}</td>
          <td style="padding:4px 6px;">${obj._wasEdited ? '<span style="color:#3E4D1C;font-weight:600;">Edited</span>' : 'Detected'}</td>
        `;
        tr.onclick = () => {
          canvaCanvas.setActiveObject(obj);
          canvaCanvas.renderAll();
        };
        tbody.appendChild(tr);
      });
    }

    const logEl = document.getElementById('smartOcrLogContent');
    if (logEl) {
      const info = canvaCanvas._ocrLogInfo || {};
      const engines = (info.engines || ['easyocr_tiled']).join(', ');
      const warns = (info.warnings || []).length ? info.warnings.join(' · ') : 'None';
      logEl.innerHTML = `
        <div><strong>Engines:</strong> ${engines} &nbsp;|&nbsp; <strong>Status:</strong> ${info.status || 'ready'} &nbsp;|&nbsp; <strong>Regions:</strong> ${texts.length} &nbsp;|&nbsp; <strong>Duration:</strong> ${info.duration_s || '—'}s</div>
        <div style="color:#687168;margin-top:3px;"><strong>Warnings:</strong> ${warns}</div>
      `;
    }

    const histEl = document.getElementById('smartEditHistoryList');
    if (histEl) {
      const hist = window._smartEditHistory || [];
      if (!hist.length) {
        histEl.textContent = 'No committed text edits yet.';
      } else {
        histEl.innerHTML = hist.slice().reverse().map((h, i) => `
          <div style="display:flex;justify-content:space-between;align-items:center;padding:4px 0;border-bottom:1px solid #EEF1EC;">
            <span><strong>${h.regionName}</strong>: "${(h.orig || '').slice(0, 48)}" &rarr; "${(h.replacement || '').slice(0, 48)}" <em style="color:#687168;">(${h.timestamp})</em></span>
            <button type="button" class="btn-outline-clean smart-hist-restore-btn" data-hidx="${hist.length - 1 - i}" style="padding:2px 7px;font-size:10px;">Restore</button>
          </div>
        `).join('');
        histEl.querySelectorAll('.smart-hist-restore-btn').forEach(btn => {
          btn.onclick = () => {
            const item = hist[parseInt(btn.dataset.hidx, 10)];
            if (item?.targetObj && canvaCanvas) {
              item.targetObj.set('text', item.orig);
              item.targetObj.setCoords();
              canvaCanvas.renderAll();
              pushCanvasHistory();
              if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
              renderSmartBottomTabs();
            }
          };
        });
      }
    }
  };

  window.activateSmartTextEditMode = function (active = true) {
    _showOcrBoxOverlays = Boolean(active);
    if (toggleBtn) {
      toggleBtn.style.background = _showOcrBoxOverlays ? '#EDF1DF' : '#FFFFFF';
      toggleBtn.style.borderColor = _showOcrBoxOverlays ? '#74883D' : '#D5DCE0';
      toggleBtn.setAttribute('aria-pressed',String(_showOcrBoxOverlays));
    }
    const rightPanel = document.getElementById('rightEditSelectedTextPanel');
    const bottomPanel = document.getElementById('smartBottomInspectionPanel');
    if (rightPanel) rightPanel.style.display = active ? 'flex' : 'none';
    if (bottomPanel) bottomPanel.style.display = active ? 'flex' : 'none';

    const targetDrawer = active ? 'smartedit' : 'aitools';
    document.querySelectorAll('#studioToolRail .rail-btn').forEach(b => b.classList.toggle('active', b.dataset.drawer === targetDrawer));
    document.querySelectorAll('.studio-left-col .drawer-view').forEach(d => d.classList.remove('active'));
    const dEl = document.getElementById(active ? 'drawerSmartEdit' : 'drawerAiTools');
    if (dEl) dEl.classList.add('active');

    if (typeof updateOcrStatusStrip === 'function') updateOcrStatusStrip();
    updateSmartLayerViewCounts();
    renderSmartBottomTabs();
    if (canvaCanvas) canvaCanvas.requestRenderAll();
  };

  // Wire left Smart Edit Tools buttons
  document.getElementById('smartToolEditTextBtn')?.addEventListener('click', () => activateSmartTextEditMode(true));
  document.getElementById('smartToolFindReplaceBtn')?.addEventListener('click', () => document.getElementById('btnSmartFindReplace')?.click());
  document.getElementById('smartToolToggleRegionsBtn')?.addEventListener('click', () => toggleBtn?.click());
  document.getElementById('smartToolDetectOcrBtn')?.addEventListener('click', () => {
    if (typeof runGrabTextOcr === 'function') runGrabTextOcr();
  });
  const ocrExpModal = document.getElementById('ocrExportManagerModal');
  const _collectOcrExportRegions = () => {
    if (!canvaCanvas) return [];
    const objs = canvaCanvas.getObjects() || [];
    const regs = [];
    objs.forEach((o, idx) => {
      if (o.isOcrHotspot && o.ocrRegionMeta && o.visible !== false) {
        const m = o.ocrRegionMeta;
        const scX = m.scX || 1, scY = m.scY || 1;
        regs.push({
          id: m.region_id || o.ocrRegionId || `reg_${idx + 1}`,
          original_text: m.text || '',
          current_text: m.text || '',
          left: (m.left || 0) * scX,
          top: (m.top || 0) * scY,
          width: (m.oriented_width || m.width || 40) * scX,
          height: (m.oriented_height || m.height || 16) * scY,
          font_size_px: (m.fontSize || 18) * scY,
          font_family: m.fontFamily || 'Montserrat',
          font_weight: m.fontWeight || '400',
          font_style: m.fontStyle || 'normal',
          fill: m.color || '#202820',
          alignment: m.align || 'left',
          rotation: m.angle || m.rotation || 0,
          tracking: m.charSpacing || 0,
          role: m.role || 'other',
          ocr_confidence: m.conf || 0.88,
          font_confidence: m.fontConfidence || 0.80,
          polygon: m.polygon || null,
        });
      } else if ((o.assetType === 'editable_text' || o.isNativeVectorText) && o.visible !== false) {
        const b = o.getBoundingRect(true, true);
        const m = o.ocrRegionMeta || {};
        regs.push({
          id: o.ocrRegionId || m.region_id || `ed_${idx + 1}`,
          original_text: m.text || o.text || '',
          current_text: o.text || '',
          left: b.left,
          top: b.top,
          width: Math.max(8, b.width),
          height: Math.max(8, b.height),
          font_size_px: o.fontSize || 18,
          font_family: o.fontFamily || 'Montserrat',
          font_weight: String(o.fontWeight || '400'),
          font_style: o.fontStyle || 'normal',
          fill: (typeof o.fill === 'string' ? o.fill : (m.color || '#202820')),
          alignment: o.textAlign || 'left',
          rotation: o.angle || 0,
          tracking: o.charSpacing || 0,
          role: m.role || o.semanticRole || 'other',
          isNativeVectorText: Boolean(o.isNativeVectorText),
          ocr_confidence: o.ocrConfidence || m.conf || 0.92,
          font_confidence: m.fontConfidence || 0.85,
        });
      }
    });
    return regs;
  };
  window.openOcrExportManager = () => {
    if (!ocrExpModal) return;
    const regs = _collectOcrExportRegions();
    const sumEl = document.getElementById('ocrExportRegionSummary');
    if (sumEl) {
      sumEl.textContent = regs.length
        ? `${regs.length} editable text region(s) ready · Artboard ${canvaCanvas?._logicalWidth || 1536} × ${canvaCanvas?._logicalHeight || 512} px (${canvaCanvas?._physicalWidthMm || 160} × ${canvaCanvas?._physicalHeightMm || 65} mm)`
        : 'No text regions detected yet. Run "Detect Text (OCR)" first or select a label with text.';
    }
    ocrExpModal.style.display = 'flex';
  };
  document.getElementById('smartToolDownloadOcrBtn')?.addEventListener('click', window.openOcrExportManager);
  document.getElementById('ocrExportCloseBtn')?.addEventListener('click', () => { if (ocrExpModal) ocrExpModal.style.display = 'none'; });
  document.getElementById('ocrExportCancelBtn')?.addEventListener('click', () => { if (ocrExpModal) ocrExpModal.style.display = 'none'; });
  document.querySelectorAll('.ocr-exp-fmt-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const fmt = btn.dataset.fmt || 'zip';
      const mode = document.getElementById('ocrExportModeSelect')?.value || 'ocr_only';
      const scope = document.getElementById('ocrExportScopeSelect')?.value || 'all';
      const regs = _collectOcrExportRegions();
      if (!regs.length) return showToast('No text regions available to export. Run Detect Text first.', 'warn');
      const act = canvaCanvas?.getActiveObject();
      const selectedId = act ? (act.ocrRegionId || act.ocrRegionMeta?.region_id || null) : null;
      const bgUrl = (mode === 'full_editable' && typeof getCleanCanvasDataURL === 'function') ? getCleanCanvasDataURL(1) : null;
      const origRefUrl = (mode === 'full_editable' && typeof _resolveOriginalReferenceUrl === 'function') ? _resolveOriginalReferenceUrl() : null;
      const title = document.getElementById('canvaDocTitleInput')?.value || 'GOMZI_Label';
      showToast(`Preparing ${fmt.toUpperCase()} (${mode === 'ocr_only' ? 'OCR Text Only' : 'Full Editable'})...`, 'info', 3000);
      try {
        const res = await fetch('/api/canva/export-ocr-package', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mode,
            format: fmt,
            scope,
            selected_id: selectedId,
            regions: regs,
            width_px: canvaCanvas?._logicalWidth || 1536,
            height_px: canvaCanvas?._logicalHeight || 512,
            width_mm: canvaCanvas?._physicalWidthMm || 160,
            height_mm: canvaCanvas?._physicalHeightMm || 65,
            dpi: 300,
            background_data_url: bgUrl,
            original_reference_data_url: origRefUrl,
            title,
          }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.error || `HTTP ${res.status}`);
        }
        const blob = await res.blob();
        const cd = res.headers.get('Content-Disposition') || '';
        const m = cd.match(/filename="?([^"]+)"?/i);
        const fname = m ? m[1] : `${title}_ocr.${fmt}`;
        const u = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = u;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(u);
        showToast(`Downloaded ${fname}`, 'success');
      } catch (e) {
        showToast(`OCR export failed: ${e.message}`, 'error', 5000);
      }
    });
  });
  document.getElementById('smartToolRestoreSelectedBtn')?.addEventListener('click', () => {
    if (!canvaCanvas) return;
    const act = canvaCanvas.getActiveObject();
    if (!act || act.assetType !== 'editable_text' || !act.ocrRegionMeta) {
      return showToast('Select an edited text region to restore.', 'info');
    }
    const meta = act.ocrRegionMeta;
    const patch = act._repairPatchObj;
    isHistoryLocked = true;
    if (patch) canvaCanvas.remove(patch);
    canvaCanvas.remove(act);
    const scX = meta.scX || 1, scY = meta.scY || 1;
    const restoredHot = new fabric.Rect({
      left: (meta.centerX ?? ((meta.left || 0) + (meta.width || 40) / 2)) * scX,
      top: (meta.centerY ?? ((meta.top || 0) + (meta.height || 16) / 2)) * scY,
      originX: 'center', originY: 'center',
      width: Math.max(12, (meta.oriented_width || meta.width || 40) * scX),
      height: Math.max(10, (meta.oriented_height || meta.height || 16) * scY),
      angle: meta.angle || meta.rotation || 0,
      fill: 'rgba(0,0,0,0.001)', stroke: 'transparent',
      selectable: true, evented: true, isOcrHotspot: true,
      ocrRegionMeta: meta, ocrRegionId: meta.region_id || act.ocrRegionId || '',
      excludeFromExport: true, name: `Text Region: ${(meta.text || '').slice(0, 22)}`,
    });
    canvaCanvas.add(restoredHot);
    canvaCanvas.setActiveObject(restoredHot);
    isHistoryLocked = false;
    window._activeLabelDocRev = (window._activeLabelDocRev || 0) + 1;
    canvaCanvas.renderAll();
    pushCanvasHistory();
    refreshLayersList();
    if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas(true);
    showToast('Restored selected text region cleanly.', 'success');
  });
  document.getElementById('smartToolRestoreOriginalBtn')?.addEventListener('click', () => restoreOriginalArtwork());
  window._smartSelectionScope = window._smartSelectionScope || 'line';
  document.querySelectorAll('#smartSelectionScopeGroup button[data-scope]').forEach(btn => {
    btn.addEventListener('click', () => {
      window._smartSelectionScope = btn.dataset.scope || 'line';
      document.querySelectorAll('#smartSelectionScopeGroup button[data-scope]').forEach(b => {
        b.className = b === btn ? 'btn-olive-primary' : 'btn-outline-clean';
      });
      showToast(`Selection scope: ${window._smartSelectionScope.toUpperCase()}`, 'info', 1800);
    });
  });
  document.getElementById('smartToolDoneBtn')?.addEventListener('click', () => activateSmartTextEditMode(false));

  // Wire bottom inspection tabs & collapse
  const tabPairs = [
    ['tabBtnDetectedRegions', 'tabPaneDetectedRegions'],
    ['tabBtnOcrLog', 'tabPaneOcrLog'],
    ['tabBtnEditHistory', 'tabPaneEditHistory'],
  ];
  tabPairs.forEach(([btnId, paneId]) => {
    document.getElementById(btnId)?.addEventListener('click', () => {
      tabPairs.forEach(([b, p]) => {
        const bel = document.getElementById(b);
        const pel = document.getElementById(p);
        if (bel) bel.className = b === btnId ? 'btn-olive-primary' : 'btn-outline-clean';
        if (pel) pel.style.display = p === paneId ? 'block' : 'none';
      });
    });
  });
  const collapseBtn = document.getElementById('smartBottomCollapseBtn');
  const tabsBody = document.getElementById('smartBottomTabsBody');
  if (collapseBtn && tabsBody) {
    collapseBtn.onclick = () => {
      const hidden = tabsBody.style.display === 'none';
      tabsBody.style.display = hidden ? 'block' : 'none';
      collapseBtn.textContent = hidden ? 'Collapse' : 'Expand';
    };
  }

  // Wire right-side Edit Selected Text panel
  const rTxt = document.getElementById('rightEditTextInput');
  const rFont = document.getElementById('rightEditFontSelect');
  const rSize = document.getElementById('rightEditFontSize');
  const rBold = document.getElementById('rightEditBoldBtn');
  const rItal = document.getElementById('rightEditItalicBtn');
  const rUnd = document.getElementById('rightEditUnderlineBtn');
  const rCol = document.getElementById('rightEditColorPicker');
  const rHex = document.getElementById('rightEditHexInput');
  const rSpace = document.getElementById('rightEditCharSpacing');
  const rLH = document.getElementById('rightEditLineHeight');
  const rAng = document.getElementById('rightEditAngle');
  const rApply = document.getElementById('rightEditApplyBtn');
  const rCancel = document.getElementById('rightEditCancelBtn');
  const rBadge = document.getElementById('rightEditSelectionBadge');
  let rightActiveObj = null;
  let rightAlignVal = 'left';

  [rBold, rItal, rUnd].forEach(b => { if (b) b.onclick = () => b.classList.toggle('active'); });
  if (rCol && rHex) {
    rCol.oninput = () => { rHex.value = rCol.value; };
    rHex.onchange = () => { if (/^#[0-9a-f]{6}$/i.test(rHex.value.trim())) rCol.value = rHex.value.trim(); };
  }
  [['rightEditAlignLeft', 'left'], ['rightEditAlignCenter', 'center'], ['rightEditAlignRight', 'right']].forEach(([id, al]) => {
    document.getElementById(id)?.addEventListener('click', () => { rightAlignVal = al; });
  });

  window.syncRightEditPanel = function (obj) {
    const isHot = Boolean(obj && obj.isOcrHotspot && obj.ocrRegionMeta);
    const isText = Boolean(isHot || (obj && (obj.type === 'textbox' || obj.type === 'i-text' || obj.type === 'text')));
    rightActiveObj = isText ? obj : null;
    [rTxt, rFont, rSize, rBold, rItal, rUnd, rCol, rHex, rSpace, rLH, rAng, rApply, rCancel].forEach(el => {
      if (el) el.disabled = !isText;
    });
    if (!isText) {
      if (rTxt) rTxt.value = '';
      if (rBadge) rBadge.textContent = 'No text selected';
      return;
    }
    const src = isHot ? obj.ocrRegionMeta : obj;
    if (rBadge) rBadge.textContent = obj.name || 'Selected Text';
    if (rTxt) rTxt.value = src.text || '';
    _ensureFontOptionInSelects(src.fontFamily);
    if (rFont) rFont.value = src.fontFamily || 'Montserrat';
    if (rSize) rSize.value = Math.round(src.fontSize || 24);
    const fillStr = typeof (isHot ? src.color : src.fill) === 'string' ? (isHot ? src.color : src.fill) : '#20251F';
    if (rCol && /^#[0-9a-f]{6}$/i.test(fillStr)) rCol.value = fillStr;
    if (rHex) rHex.value = fillStr;
    if (rBold) rBold.classList.toggle('active', String(src.fontWeight) === 'bold' || parseInt(src.fontWeight, 10) >= 700);
    if (rItal) rItal.classList.toggle('active', src.fontStyle === 'italic');
    if (rUnd) rUnd.classList.toggle('active', Boolean(src.underline));
    if (rSpace) rSpace.value = src.charSpacing || 0;
    if (rLH) rLH.value = src.lineHeight || 1.12;
    if (rAng) {
      rAng.dataset.exactAngle = String(src.angle || 0);
      rAng.value = Math.round(src.angle || 0);
    }
    rightAlignVal = src.textAlign || src.align || 'left';
  };

  if (rApply) {
    rApply.onclick = () => {
      if (!rightActiveObj || !canvaCanvas) return;
      const exactAng = parseFloat(rAng?.dataset?.exactAngle || '0');
      const uiAng = parseFloat(rAng?.value || '0');
      const finalAng = (Math.round(exactAng) === Math.round(uiAng)) ? exactAng : uiAng;
      const meta = rightActiveObj.ocrRegionMeta;
      const rText = rTxt?.value ?? '';
      const rFontVal = rFont?.value || meta?.fontFamily || '';
      const rSizeVal = Math.max(6, parseInt(rSize?.value || meta?.fontSize || 20, 10));
      const rWeightVal = rBold?.classList.contains('active') ? '700' : '400';
      const rStyleVal = rItal?.classList.contains('active') ? 'italic' : 'normal';
      const rColVal = rHex?.value || rCol?.value || meta?.color || '';
      const rUnchanged = Boolean(meta) && (
        rText.trim() === (meta.text || '').trim() &&
        rFontVal === (meta.fontFamily || rFontVal) &&
        Math.abs(rSizeVal - (meta.fontSize || rSizeVal)) < 1.2 &&
        rWeightVal === String(meta.fontWeight || rWeightVal) &&
        rStyleVal === String(meta.fontStyle || rStyleVal) &&
        rColVal.toLowerCase() === (meta.color || rColVal).toLowerCase() &&
        Math.abs(finalAng - (meta.angle || 0)) < 0.75
      );
      applyLocalTextRegionEdit(rightActiveObj, {
        _unchanged: rUnchanged,
        text: rText,
        fontFamily: rFontVal,
        fontSize: rSizeVal,
        fontWeight: rWeightVal,
        fontStyle: rStyleVal,
        underline: Boolean(rUnd?.classList.contains('active')),
        fill: rColVal,
        textAlign: rightAlignVal,
        charSpacing: parseInt(rSpace?.value || 0, 10),
        lineHeight: parseFloat(rLH?.value || 1.12),
        angle: finalAng,
      });
    };
  }
  if (rCancel) rCancel.onclick = () => syncRightEditPanel(rightActiveObj);

  // Find & Replace across detected OCR text regions (never replaces all without confirmation)
  const frBtn = document.getElementById('btnSmartFindReplace');
  const frPop = document.getElementById('smartFindReplacePopover');
  const frFind = document.getElementById('smartFindInput');
  const frRep = document.getElementById('smartReplaceInput');
  const frCount = document.getElementById('smartFindMatchesCount');
  const frNext = document.getElementById('smartFindNextBtn');
  const frReplaceOne = document.getElementById('smartReplaceSelectedBtn');
  const frClose = document.getElementById('smartFindCloseBtn');
  let frIdx = -1;

  function _getFindMatches() {
    if (!canvaCanvas || !frFind) return [];
    const q = (frFind.value || '').trim().toLowerCase();
    if (!q) return [];
    return canvaCanvas.getObjects().filter(
      o => (o.type === 'textbox' || o.type === 'i-text' || o.type === 'text')
        && o.visible !== false
        && (o.text || '').toLowerCase().includes(q)
    );
  }
  if (frBtn && frPop) {
    frBtn.onclick = () => {
      frPop.style.display = frPop.style.display === 'block' ? 'none' : 'block';
      if (frPop.style.display === 'block' && frFind) frFind.focus();
    };
  }
  if (frClose && frPop) frClose.onclick = () => { frPop.style.display = 'none'; };
  if (frFind) {
    frFind.oninput = () => {
      frIdx = -1;
      const m = _getFindMatches();
      if (frCount) frCount.textContent = m.length ? `${m.length} matching region(s) found` : 'No matching text regions';
    };
  }
  if (frNext) {
    frNext.onclick = () => {
      const m = _getFindMatches();
      if (frCount) frCount.textContent = m.length ? `${m.length} matching region(s) found` : 'No matching text regions';
      if (!m.length) return;
      frIdx = (frIdx + 1) % m.length;
      canvaCanvas.setActiveObject(m[frIdx]);
      canvaCanvas.renderAll();
    };
  }
  if (frReplaceOne) {
    frReplaceOne.onclick = () => {
      const q = (frFind?.value || '').trim();
      const rep = frRep?.value ?? '';
      const active = canvaCanvas?.getActiveObject();
      if (!q || !active || !(active.text || '').toLowerCase().includes(q.toLowerCase())) {
        return showToast('Select a matching text region with Find Next first.', 'info');
      }
      const rx = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      active.set('text', (active.text || '').replace(rx, rep));
      active.setCoords();
      canvaCanvas.renderAll();
      pushCanvasHistory();
      if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
      showToast('Replaced selected text occurrence', 'success');
    };
  }

  const pop = document.getElementById('quickEditTextPopover');
  const txtInput = document.getElementById('quickEditTextInput');
  const fontSel = document.getElementById('quickEditFontSelect');
  const sizeInput = document.getElementById('quickEditFontSize');
  const boldBtn = document.getElementById('quickEditBoldBtn');
  const italicBtn = document.getElementById('quickEditItalicBtn');
  const underBtn = document.getElementById('quickEditUnderlineBtn');
  const colInput = document.getElementById('quickEditColorInput');
  const hexInput = document.getElementById('quickEditHexInput');
  const alignSel = document.getElementById('quickEditAlignSelect');
  const spacingInput = document.getElementById('quickEditSpacingInput');
  const lineHInput = document.getElementById('quickEditLineHeightInput');
  const preserveStyleChk = document.getElementById('quickEditPreserveStyleChk');
  const restoreColBtn = document.getElementById('quickEditRestoreColorBtn');
  const swatchRow = document.getElementById('quickEditColorSwatches');
  const overflowWarn = document.getElementById('quickEditOverflowWarn');
  const applyBtn = document.getElementById('quickEditApplyBtn');
  const cancelBtn = document.getElementById('quickEditCancelBtn');
  const closeBtn = document.getElementById('quickEditCloseBtn');

  let activeTarget = null;
  let origState = null;
  let tempInlineText = null;
  let tempMaskRect = null;
  let tempRepairImg = null;
  let isSyncingFromCanvas = false;
  const recentColors = ['#142D19', '#9BC028', '#D62828', '#F77F00', '#FFFFFF', '#000000'];

  function _sampleGlyphColorAndBg(hotObj) {
    try {
      const refObj = canvaCanvas.getObjects().find(o => o.assetType === 'full_label_artwork' || o.assetType === 'original_reference');
      const imgEl = refObj?.getElement?.();
      if (!imgEl) return { fg: hotObj.ocrRegionMeta?.color || '#202820', bg: '#FFFFFF' };

      const w = Math.max(8, Math.min(240, Math.round(hotObj.width || 40)));
      const h = Math.max(8, Math.min(120, Math.round(hotObj.height || 16)));
      const scX = (imgEl.naturalWidth || imgEl.width) / (canvaCanvas._logicalWidth || 1536);
      const scY = (imgEl.naturalHeight || imgEl.height) / (canvaCanvas._logicalHeight || 512);
      const leftLogical = hotObj.originX === 'center' ? (hotObj.left || 0) - (hotObj.width || 40) * 0.5 : (hotObj.left || 0);
      const topLogical = hotObj.originY === 'center' ? (hotObj.top || 0) - (hotObj.height || 16) * 0.5 : (hotObj.top || 0);
      const sx = Math.max(0, Math.round(leftLogical * scX));
      const sy = Math.max(0, Math.round(topLogical * scY));
      const sw = Math.max(4, Math.round((hotObj.width || 40) * scX));
      const sh = Math.max(4, Math.round((hotObj.height || 16) * scY));

      const off = document.createElement('canvas');
      off.width = w;
      off.height = h;
      const octx = off.getContext('2d');
      octx.drawImage(imgEl, sx, sy, sw, sh, 0, 0, w, h);
      const data = octx.getImageData(0, 0, w, h).data;

      // Estimate background color from outer 1px perimeter
      const borderRgb = [];
      for (let x = 0; x < w; x++) {
        for (const y of [0, h - 1]) {
          const i = (y * w + x) * 4;
          borderRgb.push([data[i], data[i + 1], data[i + 2]]);
        }
      }
      const med = (arr, ch) => {
        const s = arr.map(p => p[ch]).sort((a, b) => a - b);
        return s[Math.floor(s.length / 2)] || 0;
      };
      const bgR = med(borderRgb, 0), bgG = med(borderRgb, 1), bgB = med(borderRgb, 2);

      // Collect interior pixels with high Euclidean distance from background
      const scored = [];
      for (let y = 1; y < h - 1; y++) {
        for (let x = 1; x < w - 1; x++) {
          const i = (y * w + x) * 4;
          const dr = data[i] - bgR, dg = data[i + 1] - bgG, db = data[i + 2] - bgB;
          const dist = dr * dr + dg * dg + db * db;
          if (dist > 900) scored.push({ dist, y, r: data[i], g: data[i + 1], b: data[i + 2] });
        }
      }
      const toHex = (r, g, b) => '#' + [r, g, b].map(v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');
      if (scored.length < 3) {
        return { fg: hotObj.ocrRegionMeta?.color || '#202820', bg: toHex(bgR, bgG, bgB), gradientColors: null };
      }
      scored.sort((a, b) => b.dist - a.dist);
      const top = scored.slice(0, Math.max(3, Math.floor(scored.length * 0.45)));
      const fgR = med(top.map(p => [p.r, p.g, p.b]), 0);
      const fgG = med(top.map(p => [p.r, p.g, p.b]), 1);
      const fgB = med(top.map(p => [p.r, p.g, p.b]), 2);

      // Estimate vertical linear gradient (e.g. gold metallic) across top/mid/bottom glyph bands
      let gradientColors = null;
      const ys = top.map(p => p.y);
      const yMin = Math.min(...ys), yMax = Math.max(...ys);
      const ySpan = yMax - yMin;
      if (ySpan >= 4 && top.length >= 9) {
        const bTop = top.filter(p => p.y <= yMin + ySpan * 0.33);
        const bMid = top.filter(p => p.y > yMin + ySpan * 0.33 && p.y < yMin + ySpan * 0.67);
        const bBot = top.filter(p => p.y >= yMin + ySpan * 0.67);
        if (bTop.length >= 2 && bBot.length >= 2) {
          const midPool = bMid.length >= 2 ? bMid : top;
          const bandRgb = (arr) => [med(arr.map(p => [p.r, p.g, p.b]), 0), med(arr.map(p => [p.r, p.g, p.b]), 1), med(arr.map(p => [p.r, p.g, p.b]), 2)];
          const c0 = bandRgb(bTop), c1 = bandRgb(midPool), c2 = bandRgb(bBot);
          const span = Math.max(
            Math.hypot(c0[0] - c2[0], c0[1] - c2[1], c0[2] - c2[2]),
            Math.hypot(c0[0] - c1[0], c0[1] - c1[1], c0[2] - c1[2]),
            Math.hypot(c1[0] - c2[0], c1[1] - c2[1], c1[2] - c2[2])
          );
          if (span >= 24) {
            gradientColors = [toHex(c0[0], c0[1], c0[2]), toHex(c1[0], c1[1], c1[2]), toHex(c2[0], c2[1], c2[2])];
          }
        }
      }
      return { fg: toHex(fgR, fgG, fgB), bg: toHex(bgR, bgG, bgB), gradientColors };
    } catch (_) {
      return { fg: hotObj.ocrRegionMeta?.color || '#202820', bg: '#FFFFFF', gradientColors: null };
    }
  }

  function _positionPopoverNearObj(obj) {
    if (!pop || !obj || !canvaCanvas) return;
    const cEl = canvaCanvas.getElement();
    if (!cEl) return;
    const cRect = cEl.getBoundingClientRect();
    const vpt = canvaCanvas.viewportTransform || [1, 0, 0, 1, 0, 0];
    const b = obj.getBoundingRect(true, true);
    const objLeft = cRect.left + (b.left * vpt[0] + vpt[4]);
    const objTop = cRect.top + (b.top * vpt[3] + vpt[5]);
    const objRight = objLeft + b.width * vpt[0];
    const objBot = objTop + b.height * vpt[3];

    const popW = pop.offsetWidth || 340;
    const popH = pop.offsetHeight || 260;
    // Clamp inside the canvas viewport area so the popover does not cover the left sidebar or right 3D panel.
    const safeMinX = Math.max(12, Math.floor(cRect.left) + 8);
    const safeMaxX = Math.min(window.innerWidth - popW - 12, Math.ceil(cRect.right) - popW - 8);
    const safeMinY = Math.max(12, Math.floor(cRect.top) + 8);
    const safeMaxY = Math.min(window.innerHeight - popH - 12, Math.ceil(cRect.bottom) - popH - 8);
    const minX = safeMaxX >= safeMinX ? safeMinX : 12;
    const maxX = safeMaxX >= safeMinX ? safeMaxX : Math.max(12, window.innerWidth - popW - 12);
    const minY = safeMaxY >= safeMinY ? safeMinY : 12;
    const maxY = safeMaxY >= safeMinY ? safeMaxY : Math.max(12, window.innerHeight - popH - 12);

    const rawCandidates = [
      { left: objLeft, top: objBot + 16 },
      { left: objLeft, top: objTop - popH - 16 },
      { left: objRight + 16, top: objTop },
      { left: objLeft - popW - 16, top: objTop },
      { left: maxX, top: maxY },
      { left: minX, top: maxY },
      { left: maxX, top: minY },
      { left: minX, top: minY },
    ];
    const clampCand = (c) => ({
      left: Math.round(Math.max(minX, Math.min(c.left, maxX))),
      top: Math.round(Math.max(minY, Math.min(c.top, maxY))),
    });
    const overlapArea = (cand) => {
      const ox = Math.max(0, Math.min(cand.left + popW, objRight + 4) - Math.max(cand.left, objLeft - 4));
      const oy = Math.max(0, Math.min(cand.top + popH, objBot + 4) - Math.max(cand.top, objTop - 4));
      return ox * oy;
    };
    const clamped = rawCandidates.map(clampCand);
    clamped.sort((a, b2) => overlapArea(a) - overlapArea(b2));
    const chosen = clamped[0];

    pop.style.position = 'fixed';
    pop.style.transform = 'none';
    pop.style.left = `${chosen.left}px`;
    pop.style.top = `${chosen.top}px`;
  }

  function _renderColorSwatches(origColor) {
    if (!swatchRow) return;
    swatchRow.innerHTML = '';
    const list = Array.from(new Set([origColor, ...recentColors].filter(Boolean))).slice(0, 9);
    list.forEach(c => {
      const sw = document.createElement('button');
      sw.type = 'button';
      sw.style.cssText = `width:16px;height:16px;border-radius:3px;border:1px solid #BFC7BC;background:${c};cursor:pointer;padding:0;`;
      sw.title = c === origColor ? `Original: ${c}` : c;
      sw.onclick = () => _applyColorToEditor(c);
      swatchRow.appendChild(sw);
    });
  }

  let _inlineEnterTimer = null;
  function _discardTempInlineTransaction() {
    if (_inlineEnterTimer) { clearTimeout(_inlineEnterTimer); _inlineEnterTimer = null; }
    if (!canvaCanvas) return;
    if (tempInlineText) {
      if (typeof tempInlineText.abortCursorAnimation === 'function') tempInlineText.abortCursorAnimation();
      if (tempInlineText.isEditing) tempInlineText.exitEditing();
      canvaCanvas.remove(tempInlineText);
      tempInlineText = null;
    }
    if (tempMaskRect) {
      canvaCanvas.remove(tempMaskRect);
      tempMaskRect = null;
    }
    if (tempRepairImg) {
      canvaCanvas.remove(tempRepairImg);
      tempRepairImg = null;
    }
    if (activeTarget && activeTarget.isOcrHotspot) {
      activeTarget.set({ visible: true, opacity: 1, stroke: 'transparent' });
    }
    if (canvaCanvas.contextTop) {
      try { canvaCanvas.clearContext(canvaCanvas.contextTop); } catch (_) { }
    }
    canvaCanvas.discardActiveObject();
    canvaCanvas.renderAll();
  }

  function _checkOverflow(obj) {
    if (!obj || !origState) return;
    const origW = origState.regionWidth || obj.width || 120;
    const draft = obj === tempInlineText;
    const isOver = draft ? !fitsOcrRegion(obj, origW, activeTarget.height)
      : obj.getScaledWidth() > origW * 1.15;
    const pending = draft && !tempRepairImg;
    if (draft) {
      const visible = !pending && !isOver;
      obj.set({ visible, opacity: visible ? 1 : 0 });
      if (tempRepairImg) tempRepairImg.set({ visible });
      canvaCanvas.requestRenderAll();
    }
    if (overflowWarn) overflowWarn.style.display = isOver ? 'block' : 'none';
    if (applyBtn) {
      const isOcrRegion = Boolean(activeTarget?.isOcrHotspot || activeTarget?.ocrRegionMeta);
      const isTableCell = Boolean(activeTarget?.ocrRegionMeta?.isTableCell);
      const isEmpty = !String(obj.text || '').trim();
      applyBtn.disabled = pending || isEmpty || Boolean(isOver && (isOcrRegion || isTableCell || (obj.isTempInlineEdit && (obj.fontSize || 12) <= 7)));
      applyBtn.title = isEmpty
        ? 'Text cannot be empty — use Delete to remove a region.'
        : isOver
          ? (isTableCell ? 'Text exceeds Nutrition Table cell bounds — shorten text to fit.' : 'Text exceeds original region width — shorten text or adjust tracking/size.')
          : '';
    }
  }

  function _buildPreviewFill(targetObj, fillHex, useOrigStyle) {
    const gradCols = origState?.gradientColors;
    if (useOrigStyle && Array.isArray(gradCols) && gradCols.length >= 3 && typeof fabric.Gradient === 'function') {
      const gh = Math.max(16, targetObj?.height || origState?.fontSize || 24);
      return new fabric.Gradient({
        type: 'linear',
        gradientUnits: 'pixels',
        coords: { x1: 0, y1: -gh * 0.5, x2: 0, y2: gh * 0.5 },
        colorStops: [
          { offset: 0, color: gradCols[0] },
          { offset: 0.5, color: gradCols[1] },
          { offset: 1, color: gradCols[2] },
        ],
      });
    }
    return fillHex;
  }

  function _fetchRegionRepairPatch(obj) {
    if (!obj || !obj.ocrRegionMeta) return Promise.resolve(null);
    if (obj._cachedDraftRepair) return Promise.resolve(obj._cachedDraftRepair);
    if (obj._cachedDraftRepairPromise) return obj._cachedDraftRepairPromise;
    const origUrl = _resolveOriginalReferenceUrl();
    if (!origUrl) return Promise.resolve(null);
    const meta = obj.ocrRegionMeta;
    obj._cachedDraftRepairPromise = (async () => {
      try {
        let imgDataUrl = origUrl;
        if (!imgDataUrl.startsWith('data:')) {
          const resp = await fetch(origUrl);
          const blob = await resp.blob();
          imgDataUrl = await new Promise((resolve) => {
            const rd = new FileReader();
            rd.onload = () => resolve(rd.result);
            rd.readAsDataURL(blob);
          });
        }
        const repRes = await fetch('/api/canva/repair-text-region', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            image_data: imgDataUrl,
            left: meta.left,
            top: meta.top,
            width: meta.width,
            height: meta.height,
            polygon: meta.polygon || null,
            pad_px: Math.max(2, Math.min(5, Math.round((meta.height || 16) * 0.18))),
          }),
        });
        const rep = await _safeJsonResponse(repRes);
        if (rep?.success && rep.patch_data_url) {
          obj._cachedDraftRepair = rep;
          return rep;
        }
        return null;
      } catch (_) {
        return null;
      } finally {
        obj._cachedDraftRepairPromise = null;
      }
    })();
    return obj._cachedDraftRepairPromise;
  }

  function _triggerDraftRepairPreview() {
    if (!tempInlineText || !activeTarget || !activeTarget.isOcrHotspot) return;
    if (tempRepairImg && canvaCanvas.getObjects().includes(tempRepairImg)) {
      activeTarget.set({ visible: false, opacity: 1 });
      _checkOverflow(tempInlineText);
      canvaCanvas.requestRenderAll();
      return;
    }
    if (tempInlineText._repairRequested) return;
    tempInlineText._repairRequested = true;
    const obj = activeTarget;
    const meta = obj.ocrRegionMeta;
    const editSessId = window._inlineEditSessionId || 0;
    if (!meta) return;
    (async () => {
      const rep = await _fetchRegionRepairPatch(obj);
      if (editSessId !== window._inlineEditSessionId || !tempInlineText || activeTarget !== obj) return;
      if (rep?.success && rep.patch_data_url) {
        fabric.Image.fromURL(rep.patch_data_url, (pImg) => {
          if (editSessId !== window._inlineEditSessionId || !tempInlineText || activeTarget !== obj) return;
          if (!pImg) {
            tempInlineText._repairRequested = false;
            delete obj._cachedDraftRepair;
            showToast('Cannot load repaired background. Edit again to retry.', 'warning');
            return;
          }
          const scX = meta.scX || 1;
          const scY = meta.scY || 1;
          pImg.set({
            left: rep.patch_left * scX,
            top: rep.patch_top * scY,
            scaleX: scX,
            scaleY: scY,
            selectable: false,
            evented: false,
            excludeFromExport: true,
            isTempInlineMask: true,
          });
          tempRepairImg = pImg;
          const idx = canvaCanvas.getObjects().indexOf(tempInlineText);
          if (idx >= 0) canvaCanvas.insertAt(pImg, idx, false);
          else canvaCanvas.add(pImg);
          obj.set({ visible: false, opacity: 1 });
          _checkOverflow(tempInlineText);
          canvaCanvas.requestRenderAll();
        });
      } else {
        tempInlineText._repairRequested = false;
        showToast('Repair unavailable. Original preserved. Edit again to retry.', 'warning');
      }
    })();
  }

  function _applyStyleToPreview(prop, value) {
    const target = tempInlineText || (activeTarget && !activeTarget.isOcrHotspot ? activeTarget : null);
    if (!target || !canvaCanvas) return;
    if (tempInlineText && target === tempInlineText) {
      window._editTxState = 'DRAFT_CHANGED';
      _triggerDraftRepairPreview();
    }
    const hasCharSel = target.isEditing && target.selectionStart !== target.selectionEnd;
    if (hasCharSel && ['fill', 'fontWeight', 'fontStyle', 'underline', 'fontFamily', 'fontSize'].includes(prop)) {
      target.setSelectionStyles({ [prop]: value });
    } else {
      target.set(prop, value);
    }
    const cmpStrip = document.getElementById('quickEditCompareStrip');
    const cmpOrig = document.getElementById('quickEditCompareOrig');
    const cmpDraft = document.getElementById('quickEditCompareDraft');
    if (cmpStrip && cmpOrig && cmpDraft && origState) {
      const curTxt = target.text || '';
      if (curTxt !== (origState.text || '')) {
        cmpStrip.style.display = 'block';
        cmpOrig.textContent = origState.text || '';
        cmpDraft.textContent = curTxt;
      } else {
        cmpStrip.style.display = 'none';
      }
    }
    canvaCanvas.requestRenderAll();
    _checkOverflow(target);
  }

  function _applyColorToEditor(hex, fromOrigRestore = false) {
    if (!/^#[0-9a-f]{6}$/i.test(hex)) return;
    if (colInput) colInput.value = hex;
    if (hexInput) hexInput.value = hex;
    if (preserveStyleChk && !fromOrigRestore) preserveStyleChk.checked = false;
    const useOrig = Boolean(preserveStyleChk?.checked && fromOrigRestore);
    const target = tempInlineText || (activeTarget && !activeTarget.isOcrHotspot ? activeTarget : null);
    const fillVal = _buildPreviewFill(target, hex, useOrig);
    _applyStyleToPreview('fill', fillVal);
    if (target) {
      if (useOrig && origState?.shadow && typeof fabric.Shadow === 'function') {
        target.set('shadow', new fabric.Shadow(origState.shadow));
      } else if (!useOrig) {
        target.set('shadow', null);
      }
      if (canvaCanvas) canvaCanvas.requestRenderAll();
    }
  }

  function _syncPopover(obj, opts = {}) {
    const isHot = Boolean(obj && obj.isOcrHotspot && obj.ocrRegionMeta);
    if (obj && obj.isProtectedBrandLogo && !obj._logoUnlocked) {
      _discardTempInlineTransaction();
      if (pop) pop.style.display = 'none';
      activeTarget = null;
      if (opts.enterInline) {
        showToast('Brand wordmark is protected. Unlock logo explicitly before replacing.', 'info', 3500);
      }
      return;
    }
    if (!isHot && (!obj || (obj.type !== 'textbox' && obj.type !== 'i-text' && obj.type !== 'text'))) {
      if (pop) pop.style.display = 'none';
      _discardTempInlineTransaction();
      activeTarget = null;
      return;
    }

    _discardTempInlineTransaction();
    const src = isHot ? obj.ocrRegionMeta : (obj.ocrRegionMeta || obj);
    const sampled = isHot ? _sampleGlyphColorAndBg(obj) : { fg: typeof obj.fill === 'string' ? obj.fill : '#202820', bg: '#FFFFFF', gradientColors: obj.ocrRegionMeta?.textEffects?.gradientColors || null };
    const canonicalColor = ((isHot || obj.ocrRegionMeta) && /^#[0-9a-f]{6}$/i.test(src.color || '')) ? src.color : (/^#[0-9a-f]{6}$/i.test(sampled.fg) ? sampled.fg : '#202820');
    const scX = src.scX || 1;
    const scY = src.scY || 1;
    const detectedGrad = (Array.isArray(src.textEffects?.gradientColors) && src.textEffects.gradientColors.length >= 3)
      ? src.textEffects.gradientColors
      : (Array.isArray(sampled.gradientColors) && sampled.gradientColors.length >= 3 ? sampled.gradientColors : null);
    activeTarget = obj;
    origState = {
      text: isHot ? (src.text || '') : (obj.text || src.text || ''),
      fontFamily: (isHot ? src.fontFamily : obj.fontFamily) || 'Montserrat',
      fontSize: Math.round((isHot ? src.fontSize : obj.fontSize) || (isHot ? Math.max(11, Math.round(((obj.height || 20) / Math.max(0.1, scY)) * 0.78)) : 24)),
      fontWeight: (isHot ? src.fontWeight : obj.fontWeight) || '400',
      fontStyle: (isHot ? src.fontStyle : obj.fontStyle) || 'normal',
      underline: Boolean(isHot ? src.underline : obj.underline),
      fill: canonicalColor,
      bg: sampled.bg,
      gradientColors: detectedGrad,
      shadow: src.textEffects?.shadow || null,
      textAlign: (isHot ? src.align : obj.textAlign) || src.textAlign || 'left',
      charSpacing: (isHot ? src.charSpacing : obj.charSpacing) || 0,
      lineHeight: (isHot ? src.lineHeight : obj.lineHeight) || 1.12,
      regionWidth: isHot ? (obj.width || 120) : Math.max(24, ((src.oriented_width || src.width || obj.width || 120) * scX)),
      scY,
    };
    if (preserveStyleChk) preserveStyleChk.checked = true;
    const confBadge = document.getElementById('quickEditFontConfBadge');
    if (confBadge) {
      if (obj.isNativeVectorText) {
        confBadge.textContent = 'Native Vector';
      } else {
        const pct = Math.round((src.fontConfidence || src.conf || 0.85) * 100);
        confBadge.textContent = `${pct}% match`;
      }
    }
    const gradBar = document.getElementById('quickEditGradientPreview');
    if (gradBar) {
      if (Array.isArray(detectedGrad) && detectedGrad.length >= 3) {
        gradBar.style.display = 'block';
        gradBar.style.background = `linear-gradient(90deg, ${detectedGrad[0]}, ${detectedGrad[1]}, ${detectedGrad[2]})`;
      } else {
        gradBar.style.display = 'none';
      }
    }
    const cmpStrip = document.getElementById('quickEditCompareStrip');
    if (cmpStrip) cmpStrip.style.display = 'none';

    _ensureFontOptionInSelects(origState.fontFamily);
    if (Array.isArray(src.fontCandidates)) {
      src.fontCandidates.forEach(c => { if (c?.family) _ensureFontOptionInSelects(c.family); });
    }
    _ensureStudioFontLoaded(origState.fontFamily, origState.fontWeight, origState.fontStyle, src.fontFileUrl || '');
    if (txtInput) txtInput.value = origState.text;
    if (fontSel) fontSel.value = origState.fontFamily;
    if (sizeInput) sizeInput.value = origState.fontSize;
    if (colInput) colInput.value = origState.fill;
    if (hexInput) hexInput.value = origState.fill;
    if (alignSel) alignSel.value = origState.textAlign;
    if (spacingInput) spacingInput.value = origState.charSpacing;
    if (lineHInput) lineHInput.value = origState.lineHeight;
    if (boldBtn) boldBtn.classList.toggle('active', String(origState.fontWeight) === 'bold' || parseInt(origState.fontWeight, 10) >= 700);
    if (italicBtn) italicBtn.classList.toggle('active', origState.fontStyle === 'italic');
    if (underBtn) underBtn.classList.toggle('active', origState.underline);
    _renderColorSwatches(origState.fill);
    if (overflowWarn) overflowWarn.style.display = 'none';
    if (applyBtn) { applyBtn.disabled = false; applyBtn.title = ''; }

    if (opts.enterInline) {
      if (isHot) {
        // Zero-Modification Selection: open editor in read-only state (0 pixels altered, no repair until DRAFT_CHANGED)
        window._editTxState = 'EDITOR_OPEN';
        const editSessId = (window._inlineEditSessionId = (window._inlineEditSessionId || 0) + 1);
        const maxInlineFs = Math.max(8, Math.round((obj.height || 20) * 0.87));
        tempInlineText = new fabric.IText(origState.text, {
          left: obj.left,
          top: obj.top,
          originX: obj.originX || 'center',
          originY: obj.originY || 'center',
          angle: obj.angle || 0,
          fontSize: Math.min(maxInlineFs, Math.max(8, Math.round(origState.fontSize * (origState.scY || 1)))),
          fontFamily: origState.fontFamily,
          fontWeight: origState.fontWeight,
          fontStyle: origState.fontStyle,
          underline: origState.underline,
          fill: _buildPreviewFill({ height: maxInlineFs }, origState.fill, true),
          shadow: (origState.shadow && typeof fabric.Shadow === 'function') ? new fabric.Shadow(origState.shadow) : null,
          textAlign: origState.textAlign,
          charSpacing: origState.charSpacing,
          lineHeight: origState.lineHeight,
          visible: false,
          opacity: 0,
          editable: true,
          excludeFromExport: true,
          isTempInlineEdit: true,
        });
        tempInlineText._repairRequested = false;
        canvaCanvas.add(tempInlineText);
        // Pre-warm repair patch silently in background (zero canvas changes until DRAFT_CHANGED)
        _fetchRegionRepairPatch(obj);

        _inlineEnterTimer = setTimeout(() => {
          _inlineEnterTimer = null;
          if (tempInlineText && canvaCanvas && activeTarget === obj) {
            canvaCanvas.setActiveObject(tempInlineText);
            tempInlineText.enterEditing();
            if (tempInlineText.hiddenTextarea) tempInlineText.hiddenTextarea.focus();
            canvaCanvas.requestRenderAll();
          }
        }, 25);
        tempInlineText.on('changed', () => {
          if (isSyncingFromCanvas) return;
          isSyncingFromCanvas = true;
          if (txtInput) txtInput.value = tempInlineText.text || '';
          if ((tempInlineText.text || '') !== (origState?.text || '')) {
            window._editTxState = 'DRAFT_CHANGED';
            _triggerDraftRepairPreview();
          }
          _checkOverflow(tempInlineText);
          isSyncingFromCanvas = false;
        });
      } else {
        canvaCanvas.setActiveObject(obj);
        if (typeof obj.enterEditing === 'function') obj.enterEditing();
        obj.off('changed._proSync');
        obj.on('changed._proSync', () => {
          if (isSyncingFromCanvas) return;
          isSyncingFromCanvas = true;
          if (txtInput) txtInput.value = obj.text || '';
          isSyncingFromCanvas = false;
        });
      }
      canvaCanvas.requestRenderAll();
    }

    if (pop) {
      pop.style.display = 'block';
      _positionPopoverNearObj(obj);
    }
  }

  window._openQuickEditForTarget = _syncPopover;
  window._repositionQuickEditOnViewportChange = () => {
    if (pop && pop.style.display === 'block' && activeTarget) {
      _positionPopoverNearObj(activeTarget);
    }
  };

  if (txtInput) {
    txtInput.oninput = () => {
      if (isSyncingFromCanvas) return;
      _applyStyleToPreview('text', txtInput.value);
    };
  }
  if (fontSel) fontSel.onchange = () => _applyStyleToPreview('fontFamily', fontSel.value);
  if (sizeInput) sizeInput.onchange = () => _applyStyleToPreview('fontSize', Math.max(6, parseInt(sizeInput.value || 20, 10)));
  if (alignSel) alignSel.onchange = () => _applyStyleToPreview('textAlign', alignSel.value);
  if (spacingInput) spacingInput.oninput = () => _applyStyleToPreview('charSpacing', parseInt(spacingInput.value || 0, 10));
  if (lineHInput) lineHInput.oninput = () => _applyStyleToPreview('lineHeight', Math.max(0.7, parseFloat(lineHInput.value || 1.12)));
  if (colInput) colInput.oninput = () => _applyColorToEditor(colInput.value);
  if (hexInput) {
    hexInput.onchange = () => {
      let v = hexInput.value.trim();
      if (!v.startsWith('#')) v = '#' + v;
      _applyColorToEditor(v);
    };
  }
  const _restoreOriginalStyle = () => {
    if (!origState) return;
    if (preserveStyleChk) preserveStyleChk.checked = true;
    const gradBar = document.getElementById('quickEditGradientPreview');
    if(gradBar){
      const colors=origState.gradientColors;
      gradBar.style.display=Array.isArray(colors)&&colors.length>=3?'block':'none';
      if(Array.isArray(colors)&&colors.length>=3)gradBar.style.background='linear-gradient(90deg, '+colors.slice(0,3).join(', ')+')';
    }
    const cmpStrip = document.getElementById('quickEditCompareStrip');
    if (cmpStrip) cmpStrip.style.display = 'none';
    if (fontSel) fontSel.value = origState.fontFamily;
    if (sizeInput) sizeInput.value = origState.fontSize;
    if (spacingInput) spacingInput.value = origState.charSpacing;
    if (lineHInput) lineHInput.value = origState.lineHeight;
    if (boldBtn) boldBtn.classList.toggle('active', String(origState.fontWeight) === 'bold' || parseInt(origState.fontWeight, 10) >= 700);
    if (italicBtn) italicBtn.classList.toggle('active', origState.fontStyle === 'italic');
    if (underBtn) underBtn.classList.toggle('active', Boolean(origState.underline));
    _applyStyleToPreview('fontFamily', origState.fontFamily);
    _applyStyleToPreview('fontWeight', origState.fontWeight);
    _applyStyleToPreview('fontStyle', origState.fontStyle);
    _applyStyleToPreview('charSpacing', origState.charSpacing);
    _applyColorToEditor(origState.fill, true);
  };
  if (restoreColBtn) restoreColBtn.onclick = _restoreOriginalStyle;
  if (preserveStyleChk) {
    preserveStyleChk.onchange = () => {
      if (preserveStyleChk.checked) {
        _restoreOriginalStyle();
      } else if (colInput) {
        _applyColorToEditor(colInput.value, false);
      }
    };
  }
  if (boldBtn) boldBtn.onclick = () => {
    boldBtn.classList.toggle('active');
    _applyStyleToPreview('fontWeight', boldBtn.classList.contains('active') ? '700' : '400');
  };
  if (italicBtn) italicBtn.onclick = () => {
    italicBtn.classList.toggle('active');
    _applyStyleToPreview('fontStyle', italicBtn.classList.contains('active') ? 'italic' : 'normal');
  };
  if (underBtn) underBtn.onclick = () => {
    underBtn.classList.toggle('active');
    _applyStyleToPreview('underline', underBtn.classList.contains('active'));
  };

  if (applyBtn) {
    applyBtn.onclick = async () => {
      if (!activeTarget || !canvaCanvas || applyBtn.disabled) return;
      const stylesCopy = tempInlineText && tempInlineText.styles ? JSON.parse(JSON.stringify(tempInlineText.styles)) : undefined;
      const origWNorm = (String(origState.fontWeight) === 'bold' || parseInt(origState.fontWeight, 10) >= 700) ? '700' : '400';
      const curWNorm = boldBtn?.classList.contains('active') ? '700' : '400';
      const isInlineUnchanged =
        (txtInput?.value || '').trim() === (origState.text || '').trim() &&
        (fontSel?.value || '').trim().toLowerCase() === String(origState.fontFamily || '').trim().toLowerCase() &&
        Math.abs(parseFloat(sizeInput?.value || origState.fontSize) - origState.fontSize) < 1.2 &&
        curWNorm === origWNorm &&
        (italicBtn?.classList.contains('active') ? 'italic' : 'normal') === String(origState.fontStyle) &&
        Boolean(underBtn?.classList.contains('active')) === Boolean(origState.underline) &&
        (colInput?.value || '').toLowerCase() === (origState.fill || '').toLowerCase();
      const committedProps = {
        _unchanged: isInlineUnchanged,
        _inlineStyles: stylesCopy,
        _preserveOriginalStyle: Boolean(preserveStyleChk ? preserveStyleChk.checked : ((colInput?.value || '').toLowerCase() === (origState.fill || '').toLowerCase())),
        _gradientColors: origState.gradientColors || null,
        text: txtInput?.value,
        fontFamily: fontSel?.value,
        fontSize: Math.max(6, parseInt(sizeInput?.value || origState.fontSize || 20, 10)),
        fontWeight: boldBtn?.classList.contains('active') ? '700' : '400',
        fontStyle: italicBtn?.classList.contains('active') ? 'italic' : 'normal',
        underline: Boolean(underBtn?.classList.contains('active')),
        fill: colInput?.value || origState.fill,
        textAlign: alignSel?.value || 'left',
        charSpacing: parseInt(spacingInput?.value || 0, 10),
        lineHeight: parseFloat(lineHInput?.value || 1.12),
      };
      const targetToCommit = activeTarget;
      window._editTxState = 'COMMITTING';
      _discardTempInlineTransaction();
      await applyLocalTextRegionEdit(targetToCommit, committedProps);
      window._editTxState = 'COMMITTED';

      if (pop) pop.style.display = 'none';
    };
  }
  const _hidePop = () => {
    window._editTxState = 'CANCELLED';
    _discardTempInlineTransaction();
    if (pop) pop.style.display = 'none';
    window._editTxState = 'IDLE';
  };
  if (cancelBtn) cancelBtn.onclick = _hidePop;
  if (closeBtn) closeBtn.onclick = _hidePop;
  document.addEventListener('keydown', (e) => {
    if (document.body.dataset.activeView && document.body.dataset.activeView !== 'studio') return;
    if (e.key === 'Escape' && pop && pop.style.display === 'block') {
      e.preventDefault();
      _hidePop();
    }
  });

  if (typeof canvaCanvas !== 'undefined' && canvaCanvas) {
    canvaCanvas.on('after:render', () => {
      if (!_showOcrBoxOverlays || canvaCanvas._suppressOcrOverlays) return;
      const ctx = canvaCanvas.getContext();
      if (!ctx) return;
      const vpt = canvaCanvas.viewportTransform || [1, 0, 0, 1, 0, 0];
      const invZ = 1 / (canvaCanvas.getZoom() || 1);
      ctx.save();
      ctx.transform(vpt[0], vpt[1], vpt[2], vpt[3], vpt[4], vpt[5]);
      ctx.lineWidth = 1.4 * invZ;
      ctx.setLineDash([4 * invZ, 3 * invZ]);
      canvaCanvas.getObjects().forEach((o) => {
        if ((o.isOcrHotspot || (o.assetType === 'editable_text' && !o.isNativeVectorText)) && o.visible !== false) {
          const needsRev = Boolean(o.ocrRegionMeta?.needs_review || (o.ocrConfidence != null && o.ocrConfidence < 0.65));
          ctx.strokeStyle = needsRev ? 'rgba(245, 158, 11, 0.88)' : 'rgba(56, 189, 248, 0.88)';
          const poly = o.isOcrHotspot && o.ocrRegionMeta?.polygon;
          if (Array.isArray(poly) && poly.length >= 4 && o.ocrRegionMeta?.scX && o.ocrRegionMeta?.scY) {
            const sx = o.ocrRegionMeta.scX;
            const sy = o.ocrRegionMeta.scY;
            ctx.beginPath();
            ctx.moveTo(poly[0][0] * sx, poly[0][1] * sy);
            for (let pi = 1; pi < poly.length; pi++) {
              ctx.lineTo(poly[pi][0] * sx, poly[pi][1] * sy);
            }
            ctx.closePath();
            ctx.stroke();
          } else {
            const w = (o.width || 0) * (o.scaleX || 1);
            const h = (o.height || 0) * (o.scaleY || 1);
            const ang = ((o.angle || 0) * Math.PI) / 180;
            const ox = o.originX === 'center' ? -w * 0.5 : 0;
            const oy = o.originY === 'center' ? -h * 0.5 : 0;
            if (Math.abs(ang) > 0.001) {
              ctx.save();
              ctx.translate(o.left || 0, o.top || 0);
              ctx.rotate(ang);
              ctx.strokeRect(ox, oy, w, h);
              ctx.restore();
            } else {
              ctx.strokeRect((o.left || 0) + ox, (o.top || 0) + oy, w, h);
            }
          }
        }
      });
      ctx.restore();
    });
    canvaCanvas.on('mouse:over', (e) => {
      if (e.target && e.target.isOcrHotspot) {
        e.target.set('stroke', '#2589FF');
        canvaCanvas.requestRenderAll();
      }
    });
    canvaCanvas.on('mouse:out', (e) => {
      if (e.target && e.target.isOcrHotspot) {
        e.target.set('stroke', 'transparent');
        canvaCanvas.requestRenderAll();
      }
    });
    canvaCanvas.on('mouse:dblclick', (e) => {
      const target=studioTextTarget(e);
      if(target)editStudioTextTarget(target);
    });
    canvaCanvas.on('selection:created', (e) => {
      const sel = e.selected?.[0];
      if (typeof syncRightEditPanel === 'function') syncRightEditPanel(sel);
      if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    });
    canvaCanvas.on('selection:updated', (e) => {
      const sel = e.selected?.[0];
      if (!sel || (activeTarget && sel !== activeTarget && sel !== tempInlineText) || (!sel.isOcrHotspot && sel.assetType !== 'editable_text' && !sel.isTempInlineEdit)) {
        _hidePop();
      }
      if (typeof syncRightEditPanel === 'function') syncRightEditPanel(sel);
      if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    });
    canvaCanvas.on('selection:cleared', () => {
      if (!tempInlineText) _hidePop();
      if (typeof syncRightEditPanel === 'function') syncRightEditPanel(null);
      if (typeof renderSmartBottomTabs === 'function') renderSmartBottomTabs();
    });
  }
}

// PDF first-page text separation uses the same conservative pixel-cache service
// as Photo Studio. Do not redraw untouched text or reconstruct arbitrary curves.
async function openSourcePdfDesign(file, relevant) {
  // Do not allocate a second, complex SVG scene unless the user requests it.
  const checkVectors=confirm('Also check editable PDF graphic vectors? OK: compare vector artwork (uses extra memory). Cancel: keep original artwork pixels and all available editable text layers.');
  if(!relevant())return;
  const requestPage=async(pageIndex)=>{
    const form=new FormData();form.append('file',file);form.append('dpi','300');form.append('editable','1');form.append('vectors',checkVectors?'1':'0');form.append('page_index',String(pageIndex));
    const res=await fetch('/api/photo-studio/render-document',{method:'POST',body:form});
    if(res.status===404)throw Error('PDF backend route is missing. Stop the old server and run Start-Vector-Studio.cmd from the updated project folder (port 5050)');
    if(!res.ok)throw Error((await res.json().catch(()=>({}))).error||'PDF render failed');
    return res;
  };
  let res=await requestPage(0),d=null,pageIndex=0;
  if((res.headers.get('content-type')||'').includes('application/json'))d=await res.json();
  const pages=Number(d?.pages||res.headers.get('X-Photo-Pages')||1);
  if(pages>1){
    const choice=prompt('PDF contains '+pages+' pages. Enter the page number to open (1–'+pages+').','1');
    if(choice===null)return;
    if(!/^\d+$/.test(choice)||Number(choice)<1||Number(choice)>pages)throw Error('Invalid PDF page number.');
    pageIndex=Number(choice)-1;
    if(pageIndex){if(!relevant())throw Error('Document changed during PDF import.');res=await requestPage(pageIndex);d=(res.headers.get('content-type')||'').includes('application/json')?await res.json():null;}
  }
  const imageFrom=(src,props)=>new Promise((resolve,reject)=>{
    if(!/^data:image\/png;base64,/i.test(src))return reject(Error('Invalid PDF layer'));
    fabric.Image.fromURL(src,(im,err)=>{if(err||!im?.width)return reject(Error('PDF layer decode failed'));im.set({originX:'left',originY:'top',...props});resolve(im);});
  });
  let staged;
  if(d){
    if(!Number.isInteger(d.width)||!Number.isInteger(d.height)||d.width<1||d.height<1||d.width*d.height>16000000||!Array.isArray(d.layers)||d.layers.length>140||!(d.dpi>0))throw Error('Invalid PDF editable response');
    const base=await imageFrom(d.background,{left:0,top:0,assetType:'original_artwork',name:'PDF artwork — protected',isLockedArtwork:true,locked:true,selectable:false,evented:false});
    if(base.width!==d.width||base.height!==d.height)throw Error('PDF background dimensions differ');
    const objects=[base];
    for(const l of d.layers){
      const t=l.text;
      if(!t||typeof t.str!=='string'||!Number.isFinite(t.x)||!Number.isFinite(t.y)||!Number.isFinite(t.size)||!Number.isFinite(l.x)||!Number.isFinite(l.y))throw Error('Invalid PDF text layer');
      // Keep original ink until a user explicitly edits; never replace it at import.
      const im=await imageFrom(l.png,{left:l.x,top:l.y,assetType:'pdf_source_text',name:'Text: '+t.str.slice(0,80),lockMovementX:true,lockMovementY:true,lockScalingX:true,lockScalingY:true,lockRotation:true,hasControls:false,pdfSourceText:{...t,cacheX:l.x,cacheY:l.y}});
      objects.push(im);
    }
    staged={objects,width:d.width,height:d.height,dimensions:{width:d.width_mm||d.width*25.4/d.dpi,height:d.height_mm||d.height*25.4/d.dpi},filename:file.name,pdfFonts:d.fonts||{},
      warnings:['Original PDF pixels retained; '+d.layers.length+' individual text cache layers. Double-click a text layer to edit. Graphics and unsupported text remain protected. Page '+(pageIndex+1)+' of '+pages+'.']};
    if(checkVectors&&d.vector_svg&&window.GomziVectorStudio){
      try{
        const vectorDoc=new DOMParser().parseFromString(d.vector_svg,'image/svg+xml');
        const root=vectorDoc.documentElement;root.setAttribute('width',String(d.width));root.setAttribute('height',String(d.height));
        const candidate=await GomziVectorStudio.stageSvg(new XMLSerializer().serializeToString(vectorDoc),file.name,{preserveGroups:true});
        if(candidate.width!==d.width||candidate.height!==d.height)throw Error('Vector size mismatch');
        const check=await GomziVectorStudio.compareAppearance({...candidate,referenceImage:base.getElement()});
        if(!relevant())throw Error('Document changed during PDF vector check.');
        // A particularly conservative gate for the mixed PDF layers: cached
        // original text stays the same, so compare the clean backgrounds.
        if(check.mean<=.006&&check.different<=.012&&check.local<=.15&&candidate.objects.some(o=>o.type!=='image')){
          const dialog=document.getElementById('pdfVectorChoice');
          document.getElementById('pdfVectorOriginal').src=check.originalPreview;
          document.getElementById('pdfVectorCandidate').src=check.editablePreview;
          const choice=await new Promise(resolve=>{
            dialog.returnValue='cancel';
            dialog.onclose=()=>resolve(dialog.returnValue);
            dialog.showModal();
          });
          if(choice==='cancel'||!relevant())return;
          if(choice==='vector'){
            staged.objects=[...candidate.objects,...objects.slice(1)];
            staged.warnings=['Verified source-derived PDF vector artwork plus '+d.layers.length+' original text cache layers. Sampled appearance check passed; inspect before print. Page '+(pageIndex+1)+' of '+pages+'.'];
            staged.pdfVectorMode=true;
          }
        }else staged.warnings.push('Source vector preview differed; original appearance kept.');
      }catch(e){staged.warnings.push('Complex PDF vectors could not be verified; original appearance kept.');}
    }
  }else{
    const blob=await res.blob();if(blob.type!=='image/png')throw Error('Unexpected PDF response');
    const src=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
    const base=await imageFrom(src,{left:0,top:0,assetType:'original_artwork',name:'PDF original preview — protected',isLockedArtwork:true,locked:true,selectable:false,evented:false});
    const dpi=Number(res.headers.get('X-Photo-DPI'))||300;
    staged={objects:[base],width:base.width,height:base.height,dimensions:{width:base.width*25.4/dpi,height:base.height*25.4/dpi},filename:file.name,warnings:['Source preview only; no supported editable text separation.']};
  }
  if(!relevant())throw Error('Document changed during PDF import.');
  if(!confirm('Open PDF as a new unsaved design? Save current work first.'))return;
  commitNativeVectorDocument(staged,staged.pdfVectorMode?'PDF source vectors — checked':'PDF original appearance');
}
// PDF font aliases avoid substituting another locally installed face with the
// same family name. Only fonts already cleared for embedding by the backend
// are sent here. A subset cannot be used for characters it does not contain.
const loadedPdfFaces=new Map();
async function loadPdfSourceFonts(source) {
  const faces=Object.values(source?.pdfFonts||{}).slice(0,32);
  let budget=0;
  await Promise.all(faces.map(async f=>{
    if(!/^pdf-[a-f0-9]{20}$/.test(f?.id||'')||!/^data:font\/ttf;base64,[a-z0-9+/=]+$/i.test(f.data||'')||
       !Array.isArray(f.codes)||(budget+=f.data.length)>4*1024*1024)return;
    if(loadedPdfFaces.has(f.id))return await loadedPdfFaces.get(f.id);
    const family='GomziPDF-'+f.id;
    const task=new FontFace(family,'url("'+f.data+'")').load().then(face=>{document.fonts.add(face);return family;}).catch(()=>null);
    loadedPdfFaces.set(f.id,task);return await task;
  }));
}
// One text interaction path. Native text is not routed through OCR or
// reconstructed with different typography just because the text tool was used.
function studioTextTarget(event){
  const targets=[...(event?.subTargets||[]),event?.target];
  return targets.find(o=>o&&(o.pdfSourceText||o.isOcrHotspot||['text','i-text','textbox'].includes(o.type)))||null;
}
function editStudioTextTarget(obj){
  const canvas=canvaCanvas;
  if(!canvas||!obj||!(obj.pdfSourceText||obj.isOcrHotspot||['text','i-text','textbox'].includes(obj.type)))return false;
  if(obj.pdfSourceText){editPdfSourceText(obj);return true;}
  if(obj.visible===false||obj.isLockedArtwork||obj.locked||(obj.isProtectedBrandLogo&&!obj._logoUnlocked)){
    showToast('Unlock the text layer before editing.','info');return true;
  }
  // OCR hit regions are intentionally movement-locked; text repair still works.
  if(obj.isOcrHotspot){window._openQuickEditForTarget?.(obj,{enterInline:true});return true;}
  if(obj.lockMovementX||obj.lockMovementY){showToast('Unlock the text layer before editing.','info');return true;}
  for(let parent=obj.group;parent;parent=parent.group){
    if(parent.locked||parent.lockMovementX||parent.lockMovementY||parent.visible===false){
      showToast('Unlock the parent group before editing.','info');return true;
    }
  }
  if(obj.isOcrHotspot||obj.ocrRegionMeta){
    window._openQuickEditForTarget?.(obj,{enterInline:true});return true;
  }
  // Native top-level IText/Textbox edits in place. Preserve the original
  // object, font weight, styles, position, transforms and layer identity.
  if(!obj.group&&typeof obj.enterEditing==='function'){
    canvas.setActiveObject(obj);
    if(!obj.isEditing)obj.enterEditing();
    obj.hiddenTextarea?.focus();canvas.requestRenderAll();return true;
  }
  // Fabric groups and plain Text are edited in place via the text dialog.
  const next=prompt('Edit text',obj.text);
  if(next!==null&&next!==obj.text){
    pushCanvasHistory();obj.set('text',next);obj.initDimensions?.();obj.setCoords();
    for(let parent=obj.group;parent;parent=parent.group){parent.dirty=true;}
    canvas.fire('object:modified',{target:obj});canvas.requestRenderAll();
    pushCanvasHistory();window.gomziProV2?.refreshAll();setSaveStatus('unsaved');
  }
  return true;
}
async function editPdfSourceText(obj) {
  const canvas=canvaCanvas,doc=canvas?._activeDocId,rev=historyIndex;
  if(!obj?.pdfSourceText||!canvas?.getObjects().includes(obj))return;
  const t=obj.pdfSourceText;
  const next=prompt('Edit PDF text. Original ink stays until confirmed; review replacement spacing before export.',t.str);
  if(next===null||next===t.str)return;
  const source=canvas._vectorSource,face=source?.pdfFonts?.[t.sourceFont];
  await loadPdfSourceFonts(source);
  const embedded=face&&Array.isArray(face.codes)&&[...next].every(ch=>face.codes.includes(ch.codePointAt(0)))&&await loadedPdfFaces.get(face.id);
  if(canvas!==canvaCanvas||doc!==canvas._activeDocId||rev!==historyIndex||!canvas.getObjects().includes(obj))return showToast('Document changed; edit cancelled.','warn');
  if(!embedded&&!confirm('Original embedded font is unavailable for the replacement characters. Use '+(t.font||'Arial')+' and review appearance?'))return;
  const text=new fabric.IText(next,{left:t.x+(obj.left-(t.cacheX??obj.left)),top:t.y+(obj.top-(t.cacheY??obj.top)),originX:'left',originY:'top',fontFamily:embedded||t.font||'Arial',fontSize:t.size,fill:t.color||'#000000',fontWeight:embedded?'normal':t.bold?'bold':'normal',fontStyle:embedded?'normal':t.italic?'italic':'normal',name:'PDF text',assetType:'editable_text',isNativeVectorText:true,originalText:t.str,fontFaceId:embedded?face.id:undefined});
  pushCanvasHistory();const idx=canvas.getObjects().indexOf(obj),old=isHistoryLocked;isHistoryLocked=true;
  try{canvas.remove(obj);canvas.insertAt(text,idx,false);canvas.setActiveObject(text);}finally{isHistoryLocked=old;}
  canvas.requestRenderAll();pushCanvasHistory();refreshLayersList();window.gomziProV2?.refreshAll();setSaveStatus('unsaved');
  showToast(embedded?'Original embedded font used; review spacing before export.':'Text edited with a fallback font; review before export.','info');
}

let universalImportGeneration=0;
async function processUniversalDesignFile(file) {
  if(!file)return;
  ++universalImportGeneration;
  // All paths (Open, Full Label, drop, Photo Studio exchange) use native SVG.
  if(/\.svg$/i.test(file.name)){
    if(!window.GomziVectorStudio)return showToast('Native SVG engine unavailable; reload the studio. Original unchanged.','error');
    return openNativeVectorFile(file);
  }
  if(/\.cdr$/i.test(file.name)&&window.openCdrImportMode)return window.openCdrImportMode(file);
  const gen=universalImportGeneration,source=canvaCanvas,doc=source?._activeDocId,rev=historyIndex;
  pendingImportData=null;
  const relevant=()=>gen===universalImportGeneration&&source===canvaCanvas&&doc===source?._activeDocId&&rev===historyIndex;
  if(/\.(pdf|ai)$/i.test(file.name)){
    try{
      const signature=await file.slice(0,5).text();
      if(signature==='%PDF-'){showToast('Preserving PDF appearance and source text layers…','info',12000);return await openSourcePdfDesign(file,relevant);}
    }catch(e){showToast('PDF import failed: '+e.message+'; current artwork kept.','error');return;}
  }
  showToast(`Analyzing & reconstructing ${file.name}...`, 'info', 8000);
  const formData = new FormData();
  formData.append('file', file);
  try {
    // Submit to async background worker queue so UI stays responsive on CPU laptops
    const jobRes = await fetch('/api/canva/import-design/async', { method: 'POST', body: formData });
    const jobInit = await jobRes.json();
    let data = null;

    if (jobInit.success && jobInit.job_id) {
      for (let attempt = 0; attempt < 360; attempt++) {
        await new Promise(r => setTimeout(r, 500));
        const stRes = await fetch(`/api/canva/import-design/status/${jobInit.job_id}`);
        const stJson = await stRes.json();
        if (stJson.status === 'completed' && stJson.result) {
          data = stJson.result;
          break;
        }
        if (stJson.status === 'failed' || stJson.status === 'cancelled') {
          return showToast(`Import error: ${stJson.error || stJson.status}`, 'error', 4500);
        }
      }
      if (!data) {
        return showToast('Reconstruction timed out after 120s; please try again.', 'error', 4500);
      }
    } else {
      const syncForm = new FormData();
      syncForm.append('file', file);
      const res = await fetch('/api/canva/import-design', { method: 'POST', body: syncForm });
      data = await _safeJsonResponse(res);
    }
    if (!data?.success) return showToast(`Import error: ${data?.error || 'Failed'}`, 'error', 4500);

    if(!relevant())return showToast('Document changed during import; current artwork kept.','warn');
    pendingImportData = {...data,_relevant:relevant};
    const st = data.stats || {};
    document.getElementById('importModalTitle').textContent = `Reconstructed ${data.format?.toUpperCase()} Design: ${file.name}`;
    document.getElementById('importModalPreviewImg').src = data.preview_url || (data.format === 'svg' && data.svg_content ? 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(data.svg_content) : '');
    document.getElementById('importModalDims').textContent = data.dimensions_mm ? `${data.dimensions_mm.width} × ${data.dimensions_mm.height} mm` : 'Detected';
    document.getElementById('importModalTotalObjs').textContent = st.total_objects || '1';
    document.getElementById('importModalTextObjs').textContent = st.text_objects || '0';
    document.getElementById('importModalVectorObjs').textContent = `${st.vector_objects || 0} (${st.illustrations_vectorized || 0} illust., ${st.icons_vectorized || 0} icons, ${st.retained_rasters || 0} raster)`;
    const warnEl = document.getElementById('importModalWarning');
    const warnMsgs = ['Reconstruction is an approximation. Choose original appearance for fidelity; editable reconstruction requires review.',...(data.warnings || [])];
    if (data.source_render) warnMsgs.unshift(`Original PDF image: ${data.source_render.width} × ${data.source_render.height} px at ${data.source_render.dpi} PPI. Import as image preserves this render; raster source detail cannot be invented.`);
    if (data.vision_provider) warnMsgs.unshift(`Engine: Hybrid Tiled OCR + ${data.vision_provider} + VTracer`);
    if (warnMsgs.length) {
      warnEl.textContent = warnMsgs.join(' · ');
      warnEl.style.display = 'block';
    } else {
      warnEl.style.display = 'none';
    }
    document.getElementById('designImportPreviewModal').style.display = 'flex';
  } catch (e) {
    showToast(`Import failed: ${e.message}`, 'error');
  }
}

/* ============================================================================
   BRAND KIT DRAWER, SHAPES, BACKGROUND & NUTRITION TOOLS
   ============================================================================ */
function initBrandKitDrawerControls() {
  const posXSlider = document.getElementById('canvaBrandLogoPosXSlider');
  const posYSlider = document.getElementById('canvaBrandLogoPosYSlider');
  const sizeSlider = document.getElementById('canvaBrandLogoSizeSlider');
  const rotSlider = document.getElementById('canvaBrandLogoRotSlider');

  document.getElementById('canvaInsertBrandNameBtn')?.addEventListener('click', () => {
    const val = (document.getElementById('canvaBrandNameInput')?.value || 'GOMZI NUTRITION').trim();
    const existing = canvaCanvas.getObjects().find(o => o.isBrandNameText);
    if (existing) {
      existing.set('text', val);
    } else {
      const tb = new fabric.Textbox(val, {
        left: 650, top: 96, width: 260, fontSize: 18, fontFamily: 'Montserrat', fontWeight: '900',
        fill: '#74883D', textAlign: 'center', isBrandNameText: true, assetType: 'editable_text', name: 'Brand Name'
      });
      canvaCanvas.add(tb);
      canvaCanvas.setActiveObject(tb);
    }
    canvaCanvas.renderAll();
    showToast(`Brand text "${val}" updated`, 'success');
  });

  if (posXSlider) posXSlider.oninput = () => {
    if (!brandLogoObject) return;
    const x = (parseFloat(posXSlider.value) / 100) * (canvaCanvas._logicalWidth || 1536);
    brandLogoObject.set('left', x);
    document.getElementById('canvaBrandLogoPosXVal').textContent = `${Math.round(x)} px`;
    canvaCanvas.renderAll();
  };
  if (posYSlider) posYSlider.oninput = () => {
    if (!brandLogoObject) return;
    const y = (parseFloat(posYSlider.value) / 100) * (canvaCanvas._logicalHeight || 512);
    brandLogoObject.set('top', y);
    document.getElementById('canvaBrandLogoPosYVal').textContent = `${Math.round(y)} px`;
    canvaCanvas.renderAll();
  };
  if (sizeSlider) sizeSlider.oninput = () => {
    if (!brandLogoObject) return;
    const sz = parseFloat(sizeSlider.value);
    brandLogoObject.scale(sz / (brandLogoObject.width || 200));
    document.getElementById('canvaBrandLogoSizeVal').textContent = `${Math.round(sz)} px`;
    canvaCanvas.renderAll();
  };
  if (rotSlider) rotSlider.oninput = () => {
    if (!brandLogoObject) return;
    const ang = parseFloat(rotSlider.value);
    brandLogoObject.set('angle', ang);
    document.getElementById('canvaBrandLogoRotVal').textContent = `${Math.round(ang)}°`;
    canvaCanvas.renderAll();
  };

  document.getElementById('canvaRestoreFactoryLogoBtn')?.addEventListener('click', () => {
    if (brandLogoObject) canvaCanvas.remove(brandLogoObject);
    fabric.loadSVGFromURL('/static/assets/gomzi_logo.svg', (objects, options) => {
      const logo = fabric.util.groupSVGElements(objects, options);
      logo.set({ left: 668, top: 36, scaleX: 0.62, scaleY: 0.62, selectable: true, assetType: 'brand_logo', isBrandLogo: true, name: 'GOMZI NUTRITION Logo' });
      brandLogoObject = logo;
      canvaCanvas.add(logo);
      canvaCanvas.setActiveObject(logo);
      canvaCanvas.renderAll();
      document.getElementById('brandLogoPreviewImg').src = '/static/assets/gomzi_logo.svg';
      showToast('Restored official GOMZI logo', 'success');
    });
  });

  document.getElementById('canvaUploadBrandLogoInput')?.addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      fabric.Image.fromURL(ev.target.result, (img) => {
        if (brandLogoObject) canvaCanvas.remove(brandLogoObject);
        img.scaleToWidth(180);
        img.set({ left: 668, top: 36, selectable: true, assetType: 'brand_logo', isBrandLogo: true, name: `Logo: ${file.name}` });
        brandLogoObject = img;
        canvaCanvas.add(img);
        canvaCanvas.setActiveObject(img);
        canvaCanvas.renderAll();
        document.getElementById('brandLogoPreviewImg').src = ev.target.result;
        showToast('Updated brand logo', 'success');
      });
    };
    reader.readAsDataURL(file);
  });
}

function syncBrandSliders(obj) {
  if (!obj || !canvaCanvas) return;
  const cw = canvaCanvas._logicalWidth || 1536;
  const ch = canvaCanvas._logicalHeight || 512;
  const w = Math.round((obj.width || 200) * (obj.scaleX || 1));
  const px = document.getElementById('canvaBrandLogoPosXSlider');
  const py = document.getElementById('canvaBrandLogoPosYSlider');
  const ps = document.getElementById('canvaBrandLogoSizeSlider');
  const pr = document.getElementById('canvaBrandLogoRotSlider');
  if (px) px.value = Math.round((obj.left / cw) * 100);
  if (py) py.value = Math.round((obj.top / ch) * 100);
  if (ps) ps.value = w;
  if (pr) pr.value = Math.round(obj.angle || 0);
}

function initDrawerToolBindings() {
  // Layer ordering & search
  document.getElementById('layerBringForwardBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (act) { canvaCanvas.bringForward(act); canvaCanvas.renderAll(); refreshLayersList(); }
  });
  document.getElementById('layerSendBackwardBtn')?.addEventListener('click', () => {
    const act = canvaCanvas?.getActiveObject();
    if (act) { canvaCanvas.sendBackwards(act); canvaCanvas.renderAll(); refreshLayersList(); }
  });
  document.getElementById('layersSearchInput')?.addEventListener('input', refreshLayersList);

  // Text Drawer buttons
  document.getElementById('canvaAddHeadingBtn')?.addEventListener('click', () => {
    const tb = new fabric.Textbox('ADD HEADING TEXT', { left: 540, top: 180, width: 420, fontSize: 38, fontFamily: 'Montserrat', fontWeight: '800', fill: '#202820', assetType: 'editable_text', name: 'Heading' });
    canvaCanvas.add(tb); canvaCanvas.setActiveObject(tb); canvaCanvas.renderAll();
  });
  document.getElementById('canvaAddSubheadingBtn')?.addEventListener('click', () => {
    const tb = new fabric.Textbox('Add Subheading Text', { left: 540, top: 240, width: 340, fontSize: 22, fontFamily: 'Montserrat', fontWeight: '700', fill: '#304331', assetType: 'editable_text', name: 'Subheading' });
    canvaCanvas.add(tb); canvaCanvas.setActiveObject(tb); canvaCanvas.renderAll();
  });
  document.getElementById('canvaAddBodyBtn')?.addEventListener('click', () => {
    const tb = new fabric.Textbox('Product usage instructions and descriptive details.', { left: 540, top: 290, width: 320, fontSize: 13.5, fontFamily: 'Inter', fontWeight: '500', fill: '#68736D', assetType: 'editable_text', name: 'Body Copy' });
    canvaCanvas.add(tb); canvaCanvas.setActiveObject(tb); canvaCanvas.renderAll();
  });

  // Shapes Drawer
  document.getElementById('shapeAddRectBtn')?.addEventListener('click', () => {
    const r = new fabric.Rect({ left: 650, top: 180, width: 220, height: 110, rx: 0, ry: 0, strokeWidth:0, fill: '#74883D', assetType: 'decorative_graphic', name: 'Rectangle Shape' });
    canvaCanvas.add(r); canvaCanvas.setActiveObject(r); canvaCanvas.renderAll();
  });
  document.getElementById('shapeAddCircleBtn')?.addEventListener('click', () => {
    const c = new fabric.Circle({ left: 680, top: 180, radius: 55, fill: '#25372A', assetType: 'decorative_graphic', name: 'Circle Badge' });
    canvaCanvas.add(c); canvaCanvas.setActiveObject(c); canvaCanvas.renderAll();
  });
  document.getElementById('shapeAddBadgeBtn')?.addEventListener('click', () => {
    const p = new fabric.Rect({ left: 640, top: 220, width: 240, height: 40, rx: 20, ry: 20, fill: '#74883D', assetType: 'decorative_graphic', name: 'Pill Banner' });
    canvaCanvas.add(p); canvaCanvas.setActiveObject(p); canvaCanvas.renderAll();
  });
  document.getElementById('shapeAddDividerBtn')?.addEventListener('click', () => {
    const l = new fabric.Rect({ left: 550, top: 260, width: 380, height: 3, fill: '#74883D', assetType: 'decorative_graphic', name: 'Accent Divider' });
    canvaCanvas.add(l); canvaCanvas.setActiveObject(l); canvaCanvas.renderAll();
  });

  // Background Drawer color swatches & presets
  document.querySelectorAll('.bg-color-btn').forEach(btn => {
    btn.onclick = () => {
      canvaCanvas.setBackgroundColor(btn.getAttribute('data-bg'), () => {
        canvaCanvas.renderAll();
        if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
      });
    };
  });
  document.getElementById('bgStudioPresetSelect')?.addEventListener('change', async (e) => {
    const preset = e.target.value;
    if (!preset) return;
    showToast('Generating studio background...', 'info');
    try {
      const res = await fetch('/api/canva/bg-generator', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preset, width: canvaCanvas._logicalWidth || 1536, height: canvaCanvas._logicalHeight || 512 })
      });
      const d = await res.json();
      if (d.image_url) {
        fabric.Image.fromURL(d.image_url, (img) => {
          canvaCanvas.setBackgroundImage(img, () => {
            canvaCanvas.renderAll();
            if (typeof updateThreeLabelTextureFromCanvas === 'function') updateThreeLabelTextureFromCanvas();
          });
        });
      }
    } catch (err) {
      showToast(`Background generation error: ${err.message}`, 'error');
    }
  });

  // Quick Barcode Generator into Images drawer
  document.getElementById('btnInsertBarcode')?.addEventListener('click', () => {
    const val = (document.getElementById('barcodeValueInput')?.value || '8901234567890').trim();
    const tmpSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    if (window.JsBarcode) {
      try {
        JsBarcode(tmpSvg, val, { format: 'CODE128', lineColor: '#202820', width: 2, height: 48, displayValue: true });
        const xml = new XMLSerializer().serializeToString(tmpSvg);
        fabric.loadSVGFromString(xml, (objs, opts) => {
          const g = fabric.util.groupSVGElements(objs, opts);
          g.set({ left: 1180, top: 340, name: `Barcode ${val}`, assetType: 'barcode_box' });
          canvaCanvas.add(g);
          canvaCanvas.setActiveObject(g);
          canvaCanvas.renderAll();
          showToast('Inserted vector barcode', 'success');
        });
      } catch (err) { showToast(`Invalid barcode: ${err.message}`, 'error'); }
    }
  });

  // Nutrition Drawer quick insert button
  document.getElementById('canvaAddNutritionTableBtn')?.addEventListener('click', () => {
    const sSize = document.getElementById('nutServingSizeInput')?.value || '1 Scoop (33g)';
    const sCount = document.getElementById('nutServingsInput')?.value || '30';
    const customRows = document.getElementById('nutRowsTextarea')?.value || 'Energy: -- kcal\nProtein: -- g\nCarbohydrate: -- g\nTotal Fat: -- g';
    const txt = `NUTRITIONAL INFORMATION\nServing Size: ${sSize} | Servings: ${sCount}\n\n${customRows}`;
    const tb = new fabric.Textbox(txt, {
      left: 60, top: 90, width: 340, fontSize: 13, fontFamily: 'Inter', fontWeight: '600',
      fill: '#202820', backgroundColor: '#FFFFFF', padding: 12, assetType: 'table_box', name: 'Nutrition Facts Table'
    });
    canvaCanvas.add(tb);
    canvaCanvas.setActiveObject(tb);
    canvaCanvas.renderAll();
    showToast('Added editable Nutrition Facts table', 'success');
  });
  document.getElementById('canvaAddVegBtn')?.addEventListener('click', () => {
    const rect = new fabric.Rect({ left: 1300, top: 360, width: 28, height: 28, rx: 4, ry: 4, fill: '#FFFFFF', stroke: '#459568', strokeWidth: 2 });
    const dot = new fabric.Circle({ left: 1307, top: 367, radius: 7, fill: '#459568' });
    const grp = new fabric.Group([rect, dot], { name: 'Veg Indicator Mark', assetType: 'seal_graphic' });
    canvaCanvas.add(grp);
    canvaCanvas.setActiveObject(grp);
    canvaCanvas.renderAll();
  });
}

/* ============================================================================
   CLEAN CANVAS DATA URL & PROJECT PERSISTENCE & EXPORT
   ============================================================================ */
function getCleanCanvasDataURL(multiplier = 1, {preview = false} = {}) {
  if (!canvaCanvas) return null;
  const prevZoom = typeof canvaCanvas.getZoom === 'function' ? canvaCanvas.getZoom() : 1;
  const prevVpt = canvaCanvas.viewportTransform ? canvaCanvas.viewportTransform.slice() : [1, 0, 0, 1, 0, 0];
  const prevW = canvaCanvas.width;
  const prevH = canvaCanvas.height;
  const logW = canvaCanvas._logicalWidth || 1536;
  const logH = canvaCanvas._logicalHeight || 512;

  const activeObj = canvaCanvas.getActiveObject ? canvaCanvas.getActiveObject() : null;
  const hidden = [];
  const prevSuppress = Boolean(canvaCanvas._suppressOcrOverlays);
  try {
    if (typeof canvaCanvas.discardActiveObject === 'function') canvaCanvas.discardActiveObject();
    canvaCanvas._suppressOcrOverlays = true;
    (canvaCanvas.getObjects ? canvaCanvas.getObjects() : []).forEach(o => {
      if ((o.isGuideLine || o.isTempOcrBox || o.excludeFromExport) && o.visible !== false) {
        o.visible = false;
        hidden.push(o);
      }
    });

    // A 3D-only texture never needs to resize both interactive canvas buffers.
    if(preview){
      canvaCanvas.setViewportTransform([1, 0, 0, 1, 0, 0]);
      const offscreen=canvaCanvas.toCanvasElement(multiplier,{left:0,top:0,width:logW,height:logH});
      try{return offscreen.toDataURL("image/png");}finally{offscreen.width=offscreen.height=1;}
    }
    canvaCanvas.setDimensions({ width: logW, height: logH });
    canvaCanvas.setViewportTransform([1, 0, 0, 1, 0, 0]);
    canvaCanvas.renderAll();

    return canvaCanvas.toDataURL({ format: 'png', multiplier: multiplier });
  } finally {
    canvaCanvas._suppressOcrOverlays = prevSuppress;
    hidden.forEach(o => { o.visible = true; });
    if(!preview)try { canvaCanvas.setDimensions({ width: prevW, height: prevH }); } catch (_) { }
    try { canvaCanvas.setViewportTransform(prevVpt); } catch (_) { }
    if (typeof applyAdaptiveVectorRendering === 'function') {
      try { applyAdaptiveVectorRendering(canvaCanvas, prevZoom || 1); } catch (_) { }
    }
    if (activeObj && typeof canvaCanvas.setActiveObject === 'function') {
      try { canvaCanvas.setActiveObject(activeObj); } catch (_) { }
    }
    try { canvaCanvas.renderAll(); } catch (_) { }
  }
}

async function saveCurrentProject(options = {}) {
  if (!canvaCanvas) return;
  const copyTitle = options?.copyTitle;
  const sourceId = activeProjectId, sourceDoc = canvaCanvas._activeDocId;
  const saveId = copyTitle ? null : sourceId;
  const revision = historyIndex;
  setSaveStatus('saving');
  const title = copyTitle || document.getElementById('canvaDocTitleInput')?.value || 'GOMZI Whey Protein 1kg';
  let thumb = null;
  try { thumb = getCleanCanvasDataURL(0.4); } catch (_) { thumb = null; }
  try {
    const isCust = window.WORKSPACE_MODE === 'customer';
    const url = isCust
      ? (saveId ? `/api/customer/projects/${encodeURIComponent(saveId)}` : '/api/customer/projects')
      : '/api/projects';
    const method = (isCust && saveId) ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        id: saveId,
        title,
        product: title,
        container: document.getElementById('bottomCanvasDimsLabel')?.textContent || '1536 × 512 px',
        brand_name: document.getElementById('canvaBrandNameInput')?.value || 'GOMZI NUTRITION',
        container_color: document.getElementById('threeBodyColorPicker')?.value || '#181A1C',
        canvas_json: {
          ...canvaCanvas.toDatalessJSON(CANONICAL_CANVAS_PROPS),
          width: canvaCanvas._logicalWidth || 1536,
          height: canvaCanvas._logicalHeight || 512,
          physicalWidthMm: canvaCanvas._physicalWidthMm || 160.0,
          physicalHeightMm: canvaCanvas._physicalHeightMm || 65.0,
          artifactId: canvaCanvas._artifactId || null,
          vectorSource: canvaCanvas._vectorSource || null,
          studioPages: window.gomziProV2?.serializePages() || null,
          originalReferenceUrl: canvaCanvas._originalReferenceUrl || null,
          docRevision: window._activeLabelDocRev || 0,
        },
        thumbnail: thumb,
      }),
    });
    const d = await res.json();
    if (!d.success && !d.ok) throw new Error(d.error || 'Save failed');
    const nextId = d.project?.id || d.id;
    if (sourceId !== activeProjectId || sourceDoc !== canvaCanvas._activeDocId) {
      showToast('Saved the previous document. The current project is unchanged.', 'info');
      return false;
    }
    if (copyTitle && (!nextId || nextId === sourceId)) throw Error('Could not verify the new project ID.');
    activeProjectId = nextId || sourceId;
    if (copyTitle) document.getElementById('canvaDocTitleInput').value = copyTitle;
    window.activeProjectId = activeProjectId;
    const now = new Date();
    const hm = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    setSaveStatus(revision === historyIndex ? 'saved' : 'unsaved', hm);
    showToast(copyTitle ? 'Working in a new copy' : 'Project saved cleanly', 'success');
    return true;
  } catch (e) {
    setSaveStatus('unsaved');
    showToast(`Save error: ${e.message}`, 'error');
  }
}

function initExportControls() {
  const btn = document.getElementById('canvaExportMenuBtn');
  const dd = document.getElementById('canvaExportDropdown');
  if (btn && dd) {
    btn.onclick = (e) => { e.stopPropagation(); dd.style.display = dd.style.display === 'flex' ? 'none' : 'flex'; };
    dd.addEventListener('click', (e) => {
      if (e.target && (e.target.tagName === 'SELECT' || e.target.tagName === 'LABEL')) {
        e.stopPropagation();
      }
    });
    document.addEventListener('click', () => { if (dd) dd.style.display = 'none'; });
  }

  // Probe optional Windows CorelDRAW Desktop Bridge status honestly
  const openCorelBtn = document.getElementById('canvaOpenCorelBtn');
  const nativeCdrBtn = document.getElementById('canvaDownloadNativeCdrBtn');
  fetch('/api/coreldraw/status')
    .then(r => r.json())
    .then(status => {
      const available = Boolean(status && status.native_cdr_available);
      const msg = (status && status.message) || 'Requires Windows CorelDRAW Desktop Bridge + licensed CorelDRAW.';
      [openCorelBtn, nativeCdrBtn].forEach((b) => {
        if (!b) return;
        b.disabled = !available;
        b.style.opacity = available ? '1' : '0.55';
        b.style.cursor = available ? 'pointer' : 'not-allowed';
        b.title = available ? `CorelDRAW ${status.coreldraw_version || ''} connected` : msg;
      });
    })
    .catch(() => {
      [openCorelBtn, nativeCdrBtn].forEach((b) => {
        if (!b) return;
        b.disabled = true;
        b.style.opacity = '0.55';
      });
    });

  function dlBlob(blob, filename) {
    const u = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = u;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(u);
  }

  function _getScenePayload(docTitle) {
    return {
      ...canvaCanvas.toDatalessJSON(CANONICAL_CANVAS_PROPS),
      width: canvaCanvas._logicalWidth || 1536,
      height: canvaCanvas._logicalHeight || 512,
      physicalWidthMm: canvaCanvas._physicalWidthMm || 160.0,
      physicalHeightMm: canvaCanvas._physicalHeightMm || 65.0,
      title: docTitle,
    };
  }

  window.getGomziExportContext = function () {
    const docTitle = (document.getElementById('canvaDocTitleInput')?.value || 'GOMZI_Label').replace(/[^a-zA-Z0-9_-]/g, '_');
    if (!canvaCanvas) {
      return { title: docTitle, width_mm: 160, height_mm: 65, fabric_json: {}, image_data: '', source_px: { width: 0, height: 0 }, project_id: window.activeProjectId || window.INITIAL_PROJECT_ID || '' };
    }
    const sceneJson = _getScenePayload(docTitle);
    const logW = canvaCanvas._logicalWidth || 1536;
    const logH = canvaCanvas._logicalHeight || 512;
    let imageData = '';
    try {
      imageData = getCleanCanvasDataURL(1) || '';
    } catch (_) {
      imageData = '';
    }
    return {
      title: docTitle,
      width_mm: sceneJson.physicalWidthMm || 160.0,
      height_mm: sceneJson.physicalHeightMm || 65.0,
      fabric_json: sceneJson,
      image_data: imageData,
      source_px: { width: logW, height: logH },
      project_id: window.activeProjectId || window.INITIAL_PROJECT_ID || '',
    };
  };

  async function runExport(fmt) {
    if (!canvaCanvas) return;
    const docTitle = (document.getElementById('canvaDocTitleInput')?.value || 'GOMZI_Label').replace(/[^a-zA-Z0-9_-]/g, '_');

    if (fmt === 'json') {
      const fullJson = {
        ...window.serializeCanvasCanonical(canvaCanvas, { stripOverlays: true }),
        studioPages: window.gomziProV2?.serializePages() || null,
        width: canvaCanvas._logicalWidth || 1536,
        height: canvaCanvas._logicalHeight || 512,
        physicalWidthMm: canvaCanvas._physicalWidthMm || 160.0,
        physicalHeightMm: canvaCanvas._physicalHeightMm || 65.0,
      };
      const jsonBlob = new Blob([JSON.stringify(fullJson, null, 2)], { type: 'application/json' });
      dlBlob(jsonBlob, `${docTitle}_project.json`);
      return showToast('Exported editable project JSON', 'success');
    }
    // Export native Fabric geometry rather than approximating paths/gradients
    // through the legacy reconstruction exporter. Zoom must not affect output.
    const hasPathText = objects => objects.some(o => (o.path && ['text','i-text','textbox'].includes(o.type)) || (o.type==='group' && hasPathText(o.getObjects())));
    if (['svg','svg_outlined','pdf','cdr','native_cdr','open_coreldraw'].includes(fmt) && hasPathText(canvaCanvas.getObjects())) {
      return showToast('Text-on-path is retained in editable project JSON. Vector export of this effect is not verified; save the project or use a raster export.','warn',6500);
    }
    if(fmt==='svg'&&getSourceSvgLayer()&&canvaCanvas.getObjects().filter(o=>!o.excludeFromExport).length===1)return downloadOriginalSourceSvg();
    if (fmt === 'svg' && canvaCanvas._vectorSource) {
      const oldViewport = canvaCanvas.svgViewportTransformation;
      try {
        canvaCanvas.svgViewportTransformation = false;
        const w = canvaCanvas._logicalWidth || canvaCanvas.getWidth();
        const h = canvaCanvas._logicalHeight || canvaCanvas.getHeight();
        const svg = canvaCanvas.toSVG({
          suppressPreamble: true,
          width: (canvaCanvas._physicalWidthMm || w * 25.4 / 96) + 'mm',
          height: (canvaCanvas._physicalHeightMm || h * 25.4 / 96) + 'mm',
          viewBox: {x:0,y:0,width:w,height:h}
        });
        dlBlob(new Blob([svg], {type:'image/svg+xml'}), docTitle + '.svg');
        showToast('Editable SVG downloaded; fonts must be installed on the destination.', 'success');
      } catch (e) {
        showToast('SVG export error: ' + e.message, 'error');
      } finally { canvaCanvas.svgViewportTransformation = oldViewport; }
      return;
    }
    if (fmt === 'svg' || fmt === 'svg_outlined' || fmt === 'pdf' || fmt === 'cdr') {
      const vecFmtMap = {
        svg: 'svg_editable',
        svg_outlined: 'svg_outlined',
        pdf: 'pdf_vector',
        cdr: 'cdr_exchange',
      };
      const targetVecFmt = vecFmtMap[fmt];
      showToast(`Building CorelDRAW-compatible ${fmt.toUpperCase()} vector export...`, 'info', 4000);
      const sceneJson = _getScenePayload(docTitle);
      try {
        const res = await fetch('/api/canva/export-vector', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            fabric_json: sceneJson,
            format: targetVecFmt,
            width_mm: sceneJson.physicalWidthMm,
            height_mm: sceneJson.physicalHeightMm,
            filename: docTitle,
          }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const dlNameMap = {
          svg: `${docTitle}.svg`,
          svg_outlined: `${docTitle}_outlined.svg`,
          pdf: `${docTitle}_vector.pdf`,
          cdr: `${docTitle}_coreldraw_bundle.zip`,
        };
        dlBlob(blob, dlNameMap[fmt]);
        showToast(`Downloaded ${dlNameMap[fmt]} cleanly!`, 'success');
      } catch (e) {
        showToast(`Vector export error: ${e.message}`, 'error');
      }
      return;
    }

    if (fmt === 'open_coreldraw' || fmt === 'native_cdr') {
      const sceneJson = _getScenePayload(docTitle);
      const endpoint = fmt === 'open_coreldraw' ? '/api/coreldraw/open' : '/api/coreldraw/export-cdr';
      showToast(fmt === 'open_coreldraw' ? 'Opening artwork in CorelDRAW...' : 'Exporting native .cdr via CorelDRAW Bridge...', 'info', 5000);
      try {
        const res = await fetch(endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            fabric_json: sceneJson,
            width_mm: sceneJson.physicalWidthMm,
            height_mm: sceneJson.physicalHeightMm,
            filename: docTitle,
          }),
        });
        if (!res.ok) {
          const errData = await res.json().catch(() => ({}));
          throw new Error(errData.error || `HTTP ${res.status}`);
        }
        if (fmt === 'open_coreldraw') {
          const d = await res.json();
          showToast(`Opened in CorelDRAW ${d.coreldraw_version || ''}!`, 'success');
        } else {
          const blob = await res.blob();
          dlBlob(blob, `${docTitle}.cdr`);
          showToast(`Downloaded native ${docTitle}.cdr!`, 'success');
        }
      } catch (e) {
        showToast(`CorelDRAW Bridge: ${e.message}`, 'error', 6000);
      }
      return;
    }

    const dpi = parseInt(document.getElementById('exportPrintDpiSelect')?.value || '300', 10);
    const bleedMm = parseFloat(document.getElementById('exportPrintBleedSelect')?.value || '0');
    const wMm = canvaCanvas._physicalWidthMm || 160.0;
    const hMm = canvaCanvas._physicalHeightMm || 65.0;
    showToast(`Rendering ${fmt.toUpperCase()} (${dpi} DPI, ${bleedMm}mm bleed)...`, 'info', 4000);
    const dataUrl = getCleanCanvasDataURL(2);
    try {
      const res = await fetch('/api/canva/export-print', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_data: dataUrl,
          format: fmt,
          filename: docTitle,
          width_mm: wMm,
          height_mm: hMm,
          dpi,
          bleed_mm: bleedMm,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const ext = fmt === 'png_transparent' ? 'png' : fmt;
      const suffix = fmt === 'png_transparent' ? `_${dpi}dpi_transparent` : `_${dpi}dpi`;
      dlBlob(blob, `${docTitle}${suffix}.${ext}`);
      showToast(`Downloaded ${fmt.toUpperCase()} (${dpi} DPI) print master`, 'success');
    } catch (e) {
      showToast(`Export error: ${e.message}`, 'error');
    }
  }

  document.getElementById('canvaExportPngBtn')?.addEventListener('click', () => runExport('png'));
  document.getElementById('canvaExportPngTransBtn')?.addEventListener('click', () => runExport('png_transparent'));
  document.getElementById('canvaExportJpgBtn')?.addEventListener('click', () => runExport('jpg'));
  document.getElementById('canvaExportTiffBtn')?.addEventListener('click', () => runExport('tiff'));
  document.getElementById('canvaExportSvgBtn')?.addEventListener('click', () => runExport('svg'));
  document.getElementById('canvaExportSvgOutlinedBtn')?.addEventListener('click', () => runExport('svg_outlined'));
  document.getElementById('canvaExportPdfBtn')?.addEventListener('click', () => runExport('pdf'));
  document.getElementById('canvaExportCdrBtn')?.addEventListener('click', () => runExport('cdr'));
  document.getElementById('canvaExportDesignerPkgBtn')?.addEventListener('click', async () => {
    if (!canvaCanvas) return;
    const docTitle = (document.getElementById('canvaDocTitleInput')?.value || 'GOMZI_Label').replace(/[^a-zA-Z0-9_-]/g, '_');
    showToast('Building CorelDRAW Designer Handoff ZIP package...', 'info', 5000);
    const sceneJson = _getScenePayload(docTitle);
    const manifest = (window._smartEditHistory || []).map((h, i) => ({
      revision: i + 1,
      operation: 'replace_text',
      region_name: h.regionName || '',
      previous_value: h.orig || '',
      new_value: h.replacement || '',
      timestamp: h.timestamp || '',
    }));
    try {
      const res = await fetch('/api/cdr/export-designer-package', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fabric_json: sceneJson,
          filename: docTitle,
          width_mm: sceneJson.physicalWidthMm,
          height_mm: sceneJson.physicalHeightMm,
          doc_id: canvaCanvas._activeCdrDocId || '',
          preview_data_url: getCleanCanvasDataURL(1),
          edit_manifest: manifest,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      dlBlob(blob, `${docTitle}_CorelDRAW_Designer.zip`);
      showToast(`Downloaded ${docTitle}_CorelDRAW_Designer.zip!`, 'success');
    } catch (e) {
      showToast(`Designer Handoff export error: ${e.message}`, 'error');
    }
  });
  openCorelBtn?.addEventListener('click', () => runExport('open_coreldraw'));
  nativeCdrBtn?.addEventListener('click', () => runExport('native_cdr'));
  document.getElementById('canvaExportJsonBtn')?.addEventListener('click', () => runExport('json'));
}
