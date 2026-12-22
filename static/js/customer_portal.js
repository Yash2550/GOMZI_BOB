/* ==========================================================================
   GOMZI BOB PRO — Customer Portal Application Controller
   ========================================================================== */
(function () {
  let currentView = window.CUSTOMER_INITIAL_VIEW || 'dashboard';
  let fabricCanvas = null;
  let currentProjectId = null;
  let undoStack = [];
  let redoStack = [];
  let activeOcrImageUrl = null;
  let activeOcrRegion = null;
  let lastWizardDataUrl = null;

  const VIEW_TITLES = {
    'dashboard': 'Customer Home',
    'create-design': 'Create Design (AI Wizard)',
    'studio': 'Easy Design Studio',
    'templates': 'Packaging Templates',
    'designs': 'My Designs',
    'projects': 'My Projects',
    'mockups': '3D Packaging Mockups',
    'brand-kit': 'Company Brand Kit',
    'support': 'Designer Support',
    'approvals': 'Approvals & Revisions',
    'downloads': 'Authorized Downloads',
    'settings': 'Account & Company Settings',
  };

  function showToast(msg, isError) {
    const el = document.getElementById('custToast');
    if (!el) return;
    el.textContent = msg;
    el.style.background = isError ? '#DC4545' : '#202820';
    el.style.display = 'block';
    setTimeout(() => { el.style.display = 'none'; }, 3200);
  }

  window.toggleCustomerSidebar = function () {
    const sb = document.getElementById('customerSidebar');
    if (!sb) return;
    if (window.innerWidth <= 768) {
      sb.classList.toggle('mobile-open');
    } else {
      sb.classList.toggle('collapsed');
    }
  };

  function getCustOverlayRoot() {
    let root = document.getElementById('globalOverlayRoot');
    if (!root) {
      root = document.createElement('div');
      root.id = 'globalOverlayRoot';
      root.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:99999;';
      document.body.appendChild(root);
    }
    return root;
  }

  function positionCustMenu() {
    const m = document.getElementById('custProfileMenu');
    const btn = document.querySelector('#custProfileWrap button:last-of-type');
    if (!m || !btn || m.style.display !== 'block') return;
    const rect = btn.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const w = Math.min(260, vw - 16);
    const top = rect.bottom + 10;
    const left = Math.max(8, Math.min(rect.right - w, vw - w - 8));
    m.style.position = 'fixed';
    m.style.pointerEvents = 'auto';
    m.style.zIndex = '99999';
    m.style.width = w + 'px';
    m.style.top = Math.round(top) + 'px';
    m.style.left = Math.round(left) + 'px';
    m.style.right = 'auto';
    m.style.maxHeight = Math.max(140, vh - top - 12) + 'px';
    m.style.overflowY = 'auto';
  }

  window.toggleCustProfileMenu = function (e) {
    if (e) e.stopPropagation();
    const m = document.getElementById('custProfileMenu');
    if (!m) return;
    const root = getCustOverlayRoot();
    if (m.parentElement !== root) root.appendChild(m);
    const isHidden = m.style.display !== 'block';
    m.style.display = isHidden ? 'block' : 'none';
    if (isHidden) positionCustMenu();
  };

  window.addEventListener('resize', positionCustMenu);
  window.addEventListener('scroll', positionCustMenu, true);
  document.addEventListener('keydown', (e) => {
    const m = document.getElementById('custProfileMenu');
    if (e.key === 'Escape' && m && m.style.display === 'block') m.style.display = 'none';
  });

  document.addEventListener('click', (e) => {
    const wrap = document.getElementById('custProfileWrap');
    const menu = document.getElementById('custProfileMenu');
    if (menu && menu.style.display === 'block') {
      if ((!wrap || !wrap.contains(e.target)) && !menu.contains(e.target)) {
        menu.style.display = 'none';
      }
    }
  });

  window.switchCustomerView = function (view) {
    currentView = view;
    document.querySelectorAll('.view-section').forEach((s) => s.classList.remove('active'));
    const target = document.getElementById('cview-' + view);
    if (target) target.classList.add('active');

    document.querySelectorAll('.portal-nav-btn[data-cview]').forEach((b) => {
      b.classList.toggle('active', b.getAttribute('data-cview') === view);
    });
    const bc = document.getElementById('portalBreadcrumb');
    if (bc) bc.textContent = VIEW_TITLES[view] || 'Customer Portal';

    if (window.history && window.history.replaceState) {
      window.history.replaceState({}, '', '/customer/' + view);
    }

    if (view === 'dashboard') loadDashboard();
    if (view === 'create-design') initAiGeneratorView();
    if (view === 'studio') initEasyStudio();
    if (view === 'templates') loadCustomerTemplates();
    if (view === 'designs' || view === 'projects') loadCustomerProjects();
    if (view === 'mockups') init3dMockups();
    if (view === 'brand-kit') loadBrandKit();
    if (view === 'support') initSupportView();
    if (view === 'approvals') loadApprovals();
    if (view === 'downloads') loadDownloads();
  };

  // ---------------- 1. Dashboard ----------------
  async function loadDashboard() {
    const res = await fetch('/api/customer/dashboard');
    if (!res.ok) return;
    const data = await res.json();
    const m = data.metrics || {};
    document.getElementById('custMetricsRow').innerHTML = `
      <div class="p-card"><div style="font-size:12px;color:var(--c-muted);">Active Projects</div><div style="font-size:24px;font-weight:800;margin-top:4px;">${m.active_projects ?? 0}</div></div>
      <div class="p-card"><div style="font-size:12px;color:var(--c-muted);">Saved Designs</div><div style="font-size:24px;font-weight:800;margin-top:4px;">${m.total_designs ?? 0}</div></div>
      <div class="p-card"><div style="font-size:12px;color:var(--c-muted);">Pending Approvals</div><div style="font-size:24px;font-weight:800;margin-top:4px;">${m.pending_approvals ?? 0}</div></div>
      <div class="p-card"><div style="font-size:12px;color:var(--c-muted);">Completed Designs</div><div style="font-size:24px;font-weight:800;margin-top:4px;">${m.completed_designs ?? 0}</div></div>
    `;

    const projs = data.recent_projects || [];
    document.getElementById('custRecentProjects').innerHTML = projs.length
      ? projs.map((p) => `
        <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 0;border-bottom:1px solid var(--c-border);">
          <div>
            <div style="font-weight:600;font-size:13.5px;">${p.title}</div>
            <div style="font-size:11.5px;color:var(--c-muted);">${p.packaging_type} · v${p.version_count || 1}</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            <span class="status-badge">${p.status}</span>
            <button type="button" class="btn-soft-outline" style="padding:5px 10px;font-size:12px;" onclick="openProjectInStudio('${p.id}')">Edit</button>
          </div>
        </div>
      `).join('')
      : '<div style="font-size:13px;color:var(--c-muted);">No projects yet. Click "Create with AI" to begin.</div>';

    const notifs = data.notifications || [];
    document.getElementById('custNotificationsList').innerHTML = notifs.length
      ? notifs.map((n) => `
        <div style="padding:10px 0;border-bottom:1px solid var(--c-border);">
          <div style="font-weight:600;font-size:13px;">${n.title}</div>
          <div style="font-size:12px;color:var(--c-muted);">${n.message}</div>
        </div>
      `).join('')
      : '<div style="font-size:13px;color:var(--c-muted);">No new notifications.</div>';
  }

  // ---------------- 2. Smart AI Label Generator & Dimension Engine ----------------
  let aiPkgManifest = null;
  let aiReferenceUrl = null;
  let aiVariations = [];

  async function initAiGeneratorView() {
    if (!aiPkgManifest) {
      try {
        const res = await fetch('/api/packaging/models');
        if (res.ok) aiPkgManifest = await res.json();
      } catch (_) { }
    }
    onAiPackagingChange();
  }

  window.jumpAiSection = function (stepNum) {
    [1, 2, 3, 4].forEach((n) => {
      const el = document.getElementById('wfStep' + n);
      if (!el) return;
      el.classList.toggle('active', n === stepNum);
      el.classList.toggle('done', n < stepNum);
    });
  };

  window.onAiCategoryChange = function () {
    const cat = document.getElementById('wizCategory')?.value || 'Whey Protein';
    const prodInp = document.getElementById('wizProductName');
    if (prodInp) prodInp.value = cat;
    const pkgSel = document.getElementById('wizPackaging');
    if (pkgSel) {
      if (cat.includes('Biotin') || cat.includes('Omega') || cat.includes('Vitamin') || cat.includes('Calcium')) {
        pkgSel.value = 'bottle';
      } else if (cat.includes('Electrolytes')) {
        pkgSel.value = 'sachet';
      } else {
        pkgSel.value = 'jar';
      }
      onAiPackagingChange();
    }
    jumpAiSection(2);
  };

  window.onAiPackagingChange = function () {
    const pkgId = document.getElementById('wizPackaging')?.value || 'jar';
    const capSel = document.getElementById('wizCapacity');
    if (!capSel) return;
    const catObj = aiPkgManifest?.categories?.find((c) => c.id === pkgId);
    const presets = catObj?.presets || [];
    if (presets.length) {
      capSel.innerHTML = presets.map((p) => `<option value="${p.id}">${p.name} (${p.label_w} × ${p.label_h} mm)</option>`).join('');
    } else {
      capSel.innerHTML = '<option value="default">Standard Size</option>';
    }
    onAiCapacityChange();
  };

  window.onAiCapacityChange = function () {
    const pkgId = document.getElementById('wizPackaging')?.value || 'jar';
    const capId = document.getElementById('wizCapacity')?.value;
    const catObj = aiPkgManifest?.categories?.find((c) => c.id === pkgId);
    const preset = catObj?.presets?.find((p) => p.id === capId) || catObj?.presets?.[0];
    if (preset) {
      const wMm = preset.label_w || 245;
      const hMm = preset.label_h || 95;
      const wPx = Math.round((wMm / 25.4) * 300);
      const hPx = Math.round((hMm / 25.4) * 300);
      document.getElementById('wizDimText').textContent = `${wMm} × ${hMm} mm · 300 DPI (${wPx} × ${hPx} px)`;
      document.getElementById('wizDimensions').value = `${(wMm / 10).toFixed(1)} × ${(hMm / 10).toFixed(1)} cm`;
      document.getElementById('wizWeight').value = preset.capacity || '';
      const ratio = wMm / hMm;
      document.getElementById('wizAspect').value = ratio >= 1.6 ? '16:9' : (ratio >= 1.2 ? '4:3' : '1:1');
    }
  };

  window.selectAiStyle = function (styleName, btn) {
    document.getElementById('wizStyle').value = styleName;
    document.querySelectorAll('#wizStyleGrid .style-mini-card').forEach((b) => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
  };

  window.openCustomSizeModal = function () {
    document.getElementById('customSizeModal').style.display = 'flex';
    updateCustomSizeCalc();
  };

  window.updateCustomSizeCalc = function () {
    const w = parseFloat(document.getElementById('csWidth').value) || 245;
    const h = parseFloat(document.getElementById('csHeight').value) || 95;
    const unit = document.getElementById('csUnit').value;
    const dpi = parseInt(document.getElementById('csDpi').value || '300', 10);
    const toMm = unit === 'cm' ? 10 : (unit === 'inch' ? 25.4 : (unit === 'px' ? 25.4 / dpi : 1));
    const wMm = Math.round(w * toMm);
    const hMm = Math.round(h * toMm);
    const wPx = Math.round((wMm / 25.4) * dpi);
    const hPx = Math.round((hMm / 25.4) * dpi);
    document.getElementById('csCalcSummary').textContent = `${wMm} × ${hMm} mm · ${dpi} DPI · ${wPx} × ${hPx} px`;
  };

  window.applyCustomLabelSize = function () {
    const summary = document.getElementById('csCalcSummary').textContent;
    document.getElementById('wizDimText').textContent = summary;
    document.getElementById('wizDimensions').value = summary.split('·')[0].trim();
    document.getElementById('customSizeModal').style.display = 'none';
  };

  window.handleWizRefUpload = async function (e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const form = new FormData();
    form.append('image', file);
    const res = await fetch('/api/canva/upload-image', { method: 'POST', body: form });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.url) {
      aiReferenceUrl = data.url;
      document.getElementById('wizRefLabel').textContent = `Reference attached: ${file.name}`;
      showToast('Reference artwork uploaded');
    } else {
      showToast(data.error || 'Reference upload failed', true);
    }
  };

  window.enhanceCustomerPrompt = async function () {
    const raw = document.getElementById('wizPromptInput').value.trim() || `${document.getElementById('wizStyle').value} ${document.getElementById('wizCategory').value} packaging label`;
    const res = await fetch('/api/ai/enhance-prompt', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt: raw }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.enhanced_prompt) {
      document.getElementById('wizPromptInput').value = data.enhanced_prompt;
      document.getElementById('wizPromptCount').textContent = data.enhanced_prompt.length + '/1000';
      showToast('Prompt enhanced');
    }
  };

  window.startProductWizard = function (pkgType) {
    const map = { 'Protein Jar': 'jar', 'Pouch': 'pouch', 'Bottle': 'bottle', 'Sachet': 'sachet', 'Box': 'box' };
    switchCustomerView('create-design');
    const sel = document.getElementById('wizPackaging');
    if (sel && map[pkgType]) {
      sel.value = map[pkgType];
      onAiPackagingChange();
    }
  };

  window.runCustomerAiGenerate = async function () {
    const btn = document.getElementById('wizGenerateBtn');
    if (btn.disabled) return;
    jumpAiSection(4);
    btn.disabled = true;
    btn.innerHTML = '<span>Generating Flat Label Artwork...</span>';

    const style = document.getElementById('wizStyle').value;
    const palette = document.getElementById('wizPalette').value;
    const brand = document.getElementById('wizBrandName').value.trim() || 'Brand';
    const product = document.getElementById('wizProductName').value.trim() || document.getElementById('wizCategory').value;
    const flavour = document.getElementById('wizFlavour').value.trim();
    const userPrompt = document.getElementById('wizPromptInput').value.trim();
    const varCount = parseInt(document.getElementById('wizVarCount').value || '1', 10);

    const structuredPrompt = [
      `Flat 2D printable packaging label artwork only (no jar, no bottle, no 3D mockup, no perspective, straight front view).`,
      `Brand: ${brand}. Product: ${product}.`,
      flavour ? `Flavour: ${flavour}.` : '',
      `Style: ${style}. Color palette: ${palette}.`,
      userPrompt ? `Customer notes: ${userPrompt}.` : '',
    ].filter(Boolean).join(' ');

    try {
      const res = await fetch('/api/ai/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: structuredPrompt,
          aspect_ratio: document.getElementById('wizAspect').value,
          count: varCount,
          reference_url: aiReferenceUrl || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.result_url) {
        showToast(data.error || 'AI generation failed. Check provider configuration.', true);
      } else {
        const urls = Array.isArray(data.results) && data.results.length ? data.results : [data.result_url];
        aiVariations = urls;
        selectAiVariation(0);
        document.getElementById('wizSaveBtn').disabled = false;
        document.getElementById('wizEditBtn').disabled = false;
        showToast('Label generated!');
      }
    } catch (err) {
      showToast((err && err.message) || 'Network error during AI generation.', true);
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i data-lucide="sparkles" style="width:16px;height:16px;"></i><span>Generate Label</span><i data-lucide="arrow-right" style="width:16px;height:16px;"></i>';
      if (window.lucide) window.lucide.createIcons();
    }
  };

  window.selectAiVariation = function (idx) {
    const url = aiVariations[idx];
    if (!url) return;
    lastWizardDataUrl = url;
    document.getElementById('wizEmptyState').style.display = 'none';
    const img = document.getElementById('wizGenImg');
    img.src = url;
    img.style.display = 'block';

    const wrap = document.getElementById('wizVariationsWrap');
    const grid = document.getElementById('wizVariationsGrid');
    if (aiVariations.length > 1 && wrap && grid) {
      wrap.style.display = 'block';
      grid.innerHTML = aiVariations.map((u, i) => `
        <div class="variation-thumb ${i === idx ? 'active' : ''}" onclick="selectAiVariation(${i})">
          <img src="${u}" alt="Variation ${i + 1}" style="width:100%;height:100%;object-fit:cover;" />
        </div>
      `).join('');
    } else if (wrap) {
      wrap.style.display = 'none';
    }
  };

  window.previewGeneratedIn3d = function () {
    if (lastWizardDataUrl) window._externalLabelDataUrl = lastWizardDataUrl;
    switchCustomerView('mockups');
  };

  window.saveWizardToProject = async function (openInStudio) {
    const title = document.getElementById('wizProductName').value.trim() || `${document.getElementById('wizCategory').value} Label`;
    const pkgSel = document.getElementById('wizPackaging');
    const pkgText = pkgSel ? pkgSel.options[pkgSel.selectedIndex].text : 'Protein Jar';
    const res = await fetch('/api/customer/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title,
        product: document.getElementById('wizCategory').value,
        packaging_type: pkgText,
        dimensions: document.getElementById('wizDimensions').value,
        brand_name: document.getElementById('wizBrandName').value,
        thumbnail: lastWizardDataUrl || '',
        canvas_json: { version: '5.3.1', objects: [], backgroundImageUrl: lastWizardDataUrl || '' },
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showToast(data.error || 'Could not save project.', true);
      return;
    }
    currentProjectId = data.project.id;
    showToast('Design saved to project!');
    if (openInStudio) {
      openProjectInStudio(currentProjectId);
    } else {
      switchCustomerView('projects');
    }
  };

  // ---------------- 3. Easy Design Studio (Fabric.js + OCR) ----------------
  function initEasyStudio() {
    if (!fabricCanvas) {
      fabricCanvas = new fabric.Canvas('customerStudioCanvas', {
        backgroundColor: '#FFFFFF',
        preserveObjectStacking: true,
      });
      fabricCanvas.on('selection:created', syncSelectionPanel);
      fabricCanvas.on('selection:updated', syncSelectionPanel);
      fabricCanvas.on('object:modified', pushUndoState);
      fabricCanvas.on('mouse:wheel', function (opt) {
        const delta = opt.e.deltaY;
        let zoom = fabricCanvas.getZoom();
        zoom *= 0.999 ** delta;
        zoom = Math.min(3, Math.max(0.4, zoom));
        fabricCanvas.zoomToPoint({ x: opt.e.offsetX, y: opt.e.offsetY }, zoom);
        opt.e.preventDefault();
        opt.e.stopPropagation();
      });
      pushUndoState();
    }
    refreshLayersList();
  }

  function pushUndoState() {
    if (!fabricCanvas) return;
    const props = (typeof window !== 'undefined' && Array.isArray(window.CANONICAL_CANVAS_PROPS))
      ? window.CANONICAL_CANVAS_PROPS
      : undefined;
    undoStack.push(JSON.stringify(fabricCanvas.toJSON(props)));
    if (undoStack.length > 25) undoStack.shift();
    redoStack = [];
    refreshLayersList();
  }

  window.studioUndo = function () {
    if (undoStack.length < 2 || !fabricCanvas) return;
    const curr = undoStack.pop();
    redoStack.push(curr);
    const prev = undoStack[undoStack.length - 1];
    fabricCanvas.loadFromJSON(prev, () => { fabricCanvas.renderAll(); refreshLayersList(); });
  };

  window.studioRedo = function () {
    if (!redoStack.length || !fabricCanvas) return;
    const next = redoStack.pop();
    undoStack.push(next);
    fabricCanvas.loadFromJSON(next, () => { fabricCanvas.renderAll(); refreshLayersList(); });
  };

  window.studioFitZoom = function () {
    if (!fabricCanvas) return;
    fabricCanvas.setViewportTransform([1, 0, 0, 1, 0, 0]);
    fabricCanvas.renderAll();
  };

  window.studioAddText = function () {
    initEasyStudio();
    const tb = new fabric.Textbox('Double-click to edit', {
      left: 80, top: 80, width: 260, fontSize: 28, fontFamily: 'Inter', fill: '#202820', fontWeight: 'bold',
    });
    fabricCanvas.add(tb);
    fabricCanvas.setActiveObject(tb);
    pushUndoState();
  };

  window.studioAddNutritionBox = function () {
    initEasyStudio();
    const tb = new fabric.Textbox('NUTRITION FACTS\nServing Size: 30g\nProtein: 24g\nCarbs: 2g\nFat: 1g', {
      left: 520, top: 60, width: 220, fontSize: 14, fontFamily: 'Inter', fill: '#202820', backgroundColor: '#FAFCF8',
    });
    fabricCanvas.add(tb);
    fabricCanvas.setActiveObject(tb);
    pushUndoState();
  };

  window.studioApplyBrandKit = async function () {
    const res = await fetch('/api/customer/brand-kit');
    if (!res.ok) return;
    const data = await res.json();
    const kit = data.brand_kit || {};
    initEasyStudio();
    const bar = new fabric.Rect({ left: 0, top: 0, width: 840, height: 42, fill: kit.primary_color || '#9BC028' });
    const brandText = new fabric.Textbox((kit.name || 'MY BRAND').toUpperCase(), {
      left: 28, top: 10, width: 400, fontSize: 20, fontFamily: kit.font_family || 'Inter', fill: '#FFFFFF', fontWeight: 'bold',
    });
    fabricCanvas.add(bar, brandText);
    pushUndoState();
    showToast('Brand Kit applied');
  };

  function syncSelectionPanel() {
    const obj = fabricCanvas && fabricCanvas.getActiveObject();
    if (!obj) return;
    if (typeof obj.text === 'string') document.getElementById('propTextVal').value = obj.text;
    if (obj.fontFamily) document.getElementById('propFontFamily').value = obj.fontFamily;
    if (obj.fontSize) document.getElementById('propFontSize').value = obj.fontSize;
    if (typeof obj.fill === 'string' && obj.fill.startsWith('#')) document.getElementById('propFillColor').value = obj.fill;
  }

  window.updateSelectedProp = function (prop, val) {
    const obj = fabricCanvas && fabricCanvas.getActiveObject();
    if (!obj) return;
    obj.set(prop, val);
    fabricCanvas.renderAll();
  };

  window.deleteSelectedStudioObject = function () {
    const obj = fabricCanvas && fabricCanvas.getActiveObject();
    if (!obj) return;
    fabricCanvas.remove(obj);
    pushUndoState();
  };

  function refreshLayersList() {
    const el = document.getElementById('studioLayersList');
    if (!el || !fabricCanvas) return;
    const objs = fabricCanvas.getObjects();
    el.innerHTML = objs.length
      ? objs.map((o, i) => `<div style="padding:4px 6px;border-radius:6px;cursor:pointer;" onclick="selectStudioLayer(${i})">${o.type}${o.text ? ': ' + o.text.slice(0, 18) : ''}</div>`).join('')
      : '<div>No layers yet</div>';
  }

  window.selectStudioLayer = function (idx) {
    const objs = fabricCanvas.getObjects();
    if (objs[idx]) {
      fabricCanvas.setActiveObject(objs[idx]);
      fabricCanvas.renderAll();
    }
  };

  window.handleStudioArtworkUpload = async function (e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    initEasyStudio();
    const form = new FormData();
    form.append('image', file);
    const upRes = await fetch('/api/canva/upload-image', { method: 'POST', body: form });
    const upData = await upRes.json().catch(() => ({}));
    if (!upRes.ok || !upData.url) {
      showToast(upData.error || 'Upload failed.', true);
      return;
    }
    activeOcrImageUrl = upData.url;
    fabric.Image.fromURL(upData.url, (img) => {
      const scale = Math.min(840 / img.width, 360 / img.height);
      img.set({ left: 0, top: 0, scaleX: scale, scaleY: scale, selectable: false });
      fabricCanvas.setBackgroundImage(img, fabricCanvas.renderAll.bind(fabricCanvas));
      pushUndoState();
    });

    // Run non-destructive OCR detection (regions hidden until hovered/clicked)
    const ocrRes = await fetch('/api/canva/ocr-detect-only', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image_url: upData.url }),
    });
    const ocrData = await ocrRes.json().catch(() => ({}));
    if (ocrRes.ok && Array.isArray(ocrData.regions)) {
      renderOcrOverlays(ocrData.regions);
      showToast(`Artwork loaded (${ocrData.regions.length} editable text regions detected)`);
    }
  };

  function renderOcrOverlays(regions) {
    const layer = document.getElementById('ocrOverlayLayer');
    if (!layer) return;
    layer.innerHTML = '';
    layer.style.pointerEvents = 'auto';
    regions.forEach((r) => {
      const box = document.createElement('div');
      box.className = 'ocr-overlay-box';
      box.title = 'Double-click to edit: ' + (r.text || '');
      box.style.left = (r.x || 0) + 'px';
      box.style.top = (r.y || 0) + 'px';
      box.style.width = (r.w || 80) + 'px';
      box.style.height = (r.h || 24) + 'px';
      box.ondblclick = () => {
        activeOcrRegion = r;
        document.getElementById('ocrRepairBox').style.display = 'block';
        document.getElementById('ocrEditInput').value = r.text || '';
      };
      layer.appendChild(box);
    });
  }

  window.applyOcrRegionEdit = async function () {
    if (!activeOcrImageUrl || !activeOcrRegion) return;
    const newText = document.getElementById('ocrEditInput').value;
    const res = await fetch('/api/canva/repair-text-region', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_url: activeOcrImageUrl,
        region: activeOcrRegion,
        new_text: newText,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showToast(data.error || 'Text repair failed.', true);
      return;
    }
    if (data.result_url) {
      activeOcrImageUrl = data.result_url;
      fabric.Image.fromURL(data.result_url, (img) => {
        const scale = Math.min(840 / img.width, 360 / img.height);
        img.set({ left: 0, top: 0, scaleX: scale, scaleY: scale, selectable: false });
        fabricCanvas.setBackgroundImage(img, fabricCanvas.renderAll.bind(fabricCanvas));
      });
      showToast('Selected text region updated; original artwork preserved.');
    }
  };

  window.openProjectInStudio = async function (projId) {
    window.location.href = '/customer/studio?project_id=' + encodeURIComponent(projId);
  };

  window.saveCustomerStudioProject = async function () {
    initEasyStudio();
    const title = document.getElementById('studioProjTitle').value.trim() || 'Untitled Design';
    const props = (typeof window !== 'undefined' && Array.isArray(window.CANONICAL_CANVAS_PROPS))
      ? window.CANONICAL_CANVAS_PROPS
      : undefined;
    const canvasJson = (typeof window !== 'undefined' && typeof window.serializeCanvasCanonical === 'function')
      ? window.serializeCanvasCanonical(fabricCanvas, { stripOverlays: true })
      : fabricCanvas.toJSON(props);
    const thumb = fabricCanvas.toDataURL({ format: 'png', multiplier: 0.4 });
    let res;
    if (currentProjectId) {
      res = await fetch('/api/customer/projects/' + encodeURIComponent(currentProjectId), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, canvas_json: canvasJson, thumbnail: thumb, create_version: true }),
      });
    } else {
      res = await fetch('/api/customer/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, canvas_json: canvasJson, thumbnail: thumb }),
      });
    }
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.project) {
      currentProjectId = data.project.id;
      document.getElementById('studioSaveStatus').textContent = 'Saved v' + (data.project.version_count || 1);
      showToast('Project saved');
    } else {
      showToast(data.error || 'Save failed', true);
    }
  };

  window.exportCustomerStudio = function (fmt) {
    initEasyStudio();
    const normFmt = String(fmt || 'png').trim().toLowerCase();
    const baseName = (document.getElementById('studioProjTitle')?.value || 'design').replace(/[^\w.-]+/g, '_');
    const a = document.createElement('a');
    if (normFmt === 'svg') {
      const svgMarkup = fabricCanvas.toSVG();
      const blob = new Blob([svgMarkup], { type: 'image/svg+xml;charset=utf-8' });
      const blobUrl = URL.createObjectURL(blob);
      a.href = blobUrl;
      a.download = `${baseName}.svg`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
      return;
    }
    if (normFmt === 'json') {
      const props = (typeof window !== 'undefined' && Array.isArray(window.CANONICAL_CANVAS_PROPS))
        ? window.CANONICAL_CANVAS_PROPS
        : undefined;
      const jsonStr = JSON.stringify(fabricCanvas.toJSON(props), null, 2);
      const blob = new Blob([jsonStr], { type: 'application/json;charset=utf-8' });
      const blobUrl = URL.createObjectURL(blob);
      a.href = blobUrl;
      a.download = `${baseName}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
      return;
    }
    if (normFmt === 'jpg' || normFmt === 'jpeg') {
      a.href = fabricCanvas.toDataURL({ format: 'jpeg', quality: 0.95, multiplier: 2 });
      a.download = `${baseName}.jpg`;
      a.click();
      return;
    }
    if (normFmt !== 'png') {
      showToast(`Format "${normFmt.toUpperCase()}" requires server vector/print export; use Export Package.`, true);
      return;
    }
    a.href = fabricCanvas.toDataURL({ format: 'png', multiplier: 2 });
    a.download = `${baseName}.png`;
    a.click();
  };

  window.submitCurrentProjectReview = async function () {
    await saveCustomerStudioProject();
    if (!currentProjectId) return;
    const res = await fetch(`/api/customer/projects/${encodeURIComponent(currentProjectId)}/submit-review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comments: 'Submitted from Customer Design Studio' }),
    });
    if (res.ok) {
      showToast('Submitted for designer review!');
      switchCustomerView('approvals');
    }
  };

  // ---------------- 4. Templates ----------------
  window.loadCustomerTemplates = async function () {
    const q = (document.getElementById('tplSearchInput')?.value || '').trim();
    const cat = document.getElementById('tplCatFilter').value;
    const pkg = document.getElementById('tplPkgFilter').value;
    const style = document.getElementById('tplStyleFilter').value;
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (cat) params.set('category', cat);
    if (pkg) params.set('packaging_type', pkg);
    if (style) params.set('style', style);
    const res = await fetch('/api/customer/templates?' + params.toString());
    if (!res.ok) return;
    const data = await res.json();
    const list = data.templates || [];
    document.getElementById('templatesGrid').innerHTML = list.length ? list.map((t) => `
      <div class="p-card" style="display:flex;flex-direction:column;justify-content:space-between;">
        <div>
          <div style="height:130px;background:#F1F2EF;border:1px solid var(--c-border);border-radius:10px;margin-bottom:10px;display:flex;align-items:center;justify-content:center;overflow:hidden;padding:6px;">
            ${t.thumbnail_url ? `<img src="${t.thumbnail_url}" alt="${t.title}" loading="lazy" style="max-width:100%;max-height:100%;object-fit:contain;" />` : `<div style="width:100%;height:10px;border-radius:6px;background:${t.color_tag || '#9BC028'};"></div>`}
          </div>
          <div style="font-weight:700;font-size:14.5px;">${t.title}</div>
          <div style="font-size:12px;color:var(--c-muted);margin:4px 0 12px;">${t.category} · ${t.packaging_type} · ${t.dimensions} · ${t.editability_status === 'native_editable' ? 'Vector Editable' : 'Preview Ready'}</div>
        </div>
        <div style="display:flex;gap:8px;">
          <button type="button" class="btn-soft-outline" style="flex:1;" onclick='previewCustomerTemplate(${JSON.stringify(t).replace(/'/g, "&#39;")})'>Preview</button>
          <button type="button" class="btn-lime-primary" style="flex:1;" onclick="useCustomerTemplate(${t.id})">Use Template</button>
        </div>
      </div>
    `).join('') : '<div class="p-card">No templates match your filters.</div>';
  };

  window.previewCustomerTemplate = function (t) {
    document.getElementById('tplModalTitle').textContent = t.title;
    document.getElementById('tplModalMeta').textContent = `${t.category} · ${t.packaging_type} · ${t.dimensions}`;
    document.getElementById('tplModalImg').src = t.preview_url || t.thumbnail_url || '';
    document.getElementById('tplModalUseBtn').onclick = () => useCustomerTemplate(t.id);
    document.getElementById('tplPreviewModal').style.display = 'flex';
  };

  window.useCustomerTemplate = async function (id) {
    const res = await fetch(`/api/customer/templates/${id}/use`, { method: 'POST' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showToast(data.error || 'Failed to load template', true); return; }
    showToast('Template cloned to your workspace');
    openProjectInStudio(data.project.id);
  };

  // ---------------- 5. Unified My Designs (Saved + CDR Library) ----------------
  let _myDesignsCache = { saved_designs: [], cdr_templates: [], counts: {} };
  let _activeDesignTab = 'all';

  window.setDesignFilterTab = function (tab) {
    _activeDesignTab = tab || 'all';
    document.querySelectorAll('#myDesignsTabs .design-tab-btn').forEach((btn) => {
      const active = btn.getAttribute('data-dtab') === _activeDesignTab;
      btn.className = (active ? 'btn-lime-primary' : 'btn-soft-outline') + ' design-tab-btn';
    });
    renderUnifiedDesignsGrid();
  };

  window.loadCustomerProjects = async function () {
    const res = await fetch('/api/customer/my-designs');
    if (!res.ok) return;
    _myDesignsCache = await res.json();
    const c = _myDesignsCache.counts || {};
    const setC = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = `(${v ?? 0})`; };
    setC('dCountAll', c.all);
    setC('dCountSaved', c.saved);
    setC('dCountCdr', c.cdr_library);
    setC('dCountAi', c.ai_generated);
    setC('dCountDrafts', c.drafts);
    setC('dCountApproved', c.approved);
    setC('dCountArchived', c.archived);
    renderUnifiedDesignsGrid();
  };

  window.renderUnifiedDesignsGrid = function () {
    const grid = document.getElementById('designsGrid');
    if (!grid) return;
    const q = (document.getElementById('myDesignsSearch')?.value || '').trim().toLowerCase();
    const sortBy = document.getElementById('myDesignsSort')?.value || 'newest';

    const saved = (_myDesignsCache.saved_designs || []).map((p) => ({
      kind: 'saved',
      id: p.id,
      title: p.title || 'Untitled Design',
      subtitle: `${p.packaging_type || 'Label'} · v${p.version_count || 1}`,
      meta: p.updated_at || '',
      status: p.status || 'Draft',
      source_type: p.source_type || 'manual',
      thumb: p.thumbnail || '',
      raw: p,
    }));
    const tpls = (_myDesignsCache.cdr_templates || []).map((t) => ({
      kind: 'cdr',
      id: t.id,
      title: t.title || t.original_filename || 'CDR Template',
      subtitle: `${t.category || 'Supplement'} · ${t.packaging_type || 'Label'} · ${t.dimensions || ''}`,
      meta: t.editability_status === 'vector_editable' ? 'Vector Editable' : (t.conversion_status || 'Ready'),
      status: 'CDR Template',
      source_type: 'cdr_template',
      thumb: t.thumbnail_url || t.preview_url || '',
      raw: t,
    }));

    let items = [];
    if (_activeDesignTab === 'all') {
      items = [...saved.filter((x) => x.status !== 'Archived'), ...tpls];
    } else if (_activeDesignTab === 'saved') {
      items = saved.filter((x) => x.status !== 'Archived');
    } else if (_activeDesignTab === 'cdr') {
      items = tpls;
    } else if (_activeDesignTab === 'ai') {
      items = saved.filter((x) => x.status !== 'Archived' && x.source_type === 'ai_generated');
    } else if (_activeDesignTab === 'drafts') {
      items = saved.filter((x) => ['Draft', 'In Design'].includes(x.status));
    } else if (_activeDesignTab === 'approved') {
      items = saved.filter((x) => ['Approved', 'Completed'].includes(x.status));
    } else if (_activeDesignTab === 'archived') {
      items = saved.filter((x) => x.status === 'Archived');
    }

    if (q) {
      items = items.filter((it) =>
        it.title.toLowerCase().includes(q) ||
        it.subtitle.toLowerCase().includes(q) ||
        (it.raw.original_filename || '').toLowerCase().includes(q)
      );
    }
    if (sortBy === 'name') {
      items.sort((a, b) => a.title.localeCompare(b.title));
    }

    grid.innerHTML = items.length ? items.map((it) => `
      <div class="p-card" style="display:flex;flex-direction:column;justify-content:space-between;">
        <div>
          <div style="height:145px;background:#F4F6F0;border:1px solid var(--c-border);border-radius:10px;margin-bottom:10px;display:flex;align-items:center;justify-content:center;overflow:hidden;padding:6px;">
            ${it.thumb
        ? `<img src="${it.thumb}" alt="${it.title}" loading="lazy" style="max-width:100%;max-height:100%;object-fit:contain;" />`
        : `<span style="font-size:12px;color:var(--c-muted);">No preview yet</span>`}
          </div>
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:4px;">
            <strong style="font-size:14px;line-height:1.3;">${it.title}</strong>
            <span class="status-badge" style="flex-shrink:0;${it.kind === 'cdr' ? 'background:#E5F4C8;color:#233020;' : ''}">${it.status}</span>
          </div>
          <div style="font-size:12px;color:var(--c-muted);margin-bottom:12px;">${it.subtitle}${it.meta ? ' · ' + it.meta : ''}</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${it.kind === 'saved'
        ? `<button type="button" class="btn-lime-primary" style="flex:1;padding:6px 10px;font-size:12px;" onclick="openProjectInStudio('${it.id}')">Edit Design</button>
               <button type="button" class="btn-soft-outline" style="padding:6px 10px;font-size:12px;" onclick="duplicateCustProject('${it.id}')">Duplicate</button>
               <button type="button" class="btn-soft-outline" style="padding:6px 10px;font-size:12px;" onclick="archiveCustProject('${it.id}')">Archive</button>`
        : `<button type="button" class="btn-lime-primary" style="flex:1;padding:6px 10px;font-size:12px;" onclick="useCustomerTemplate(${it.id})">Edit Design</button>
               <button type="button" class="btn-soft-outline" style="padding:6px 10px;font-size:12px;" onclick='previewCustomerTemplate(${JSON.stringify(it.raw).replace(/'/g, "&#39;")})'>Preview</button>`}
        </div>
      </div>
    `).join('') : '<div class="p-card">No designs match this filter.</div>';
  };

  window.duplicateCustProject = async function (id) {
    const res = await fetch(`/api/customer/projects/${encodeURIComponent(id)}/duplicate`, { method: 'POST' });
    if (res.ok) { showToast('Project duplicated'); loadCustomerProjects(); }
  };

  window.archiveCustProject = async function (id) {
    const res = await fetch(`/api/customer/projects/${encodeURIComponent(id)}/archive`, { method: 'POST' });
    if (res.ok) { showToast('Project archived'); loadCustomerProjects(); }
  };

  // ---------------- 7. Shared Professional 3D Mockups (studio_3d.js) ----------------
  let shared3dInitialized = false;
  window.getSharedLabelCanvas = function () {
    return fabricCanvas || null;
  };

  async function init3dMockups() {
    if (!shared3dInitialized && typeof initThreePackagingEngine === 'function') {
      shared3dInitialized = true;
      await initThreePackagingEngine();
    } else if (typeof resizeThreeViewport === 'function') {
      resizeThreeViewport();
    }
    requestAnimationFrame(() => {
      if (typeof resizeThreeViewport === 'function') resizeThreeViewport();
    });
    await populateCustomerMockupProjects();
  }

  async function populateCustomerMockupProjects() {
    const sel = document.getElementById('custMockupProjectSelect');
    if (!sel) return;
    const res = await fetch('/api/customer/projects');
    if (!res.ok) return;
    const data = await res.json();
    const list = data.projects || [];
    if (!list.length) {
      sel.innerHTML = '<option value="">No saved projects yet — upload a label or create a design</option>';
      document.getElementById('custMockupSyncBadge').textContent = 'Select or Upload Label';
      return;
    }
    sel.innerHTML = list.map((p) => `<option value="${p.id}">${p.title} (${p.packaging_type} · v${p.version_count || 1})</option>`).join('');
    if (currentProjectId && list.some((p) => p.id === currentProjectId)) {
      sel.value = currentProjectId;
    }
    await onCustMockupProjectChange();
  }

  window.onCustMockupProjectChange = async function () {
    const sel = document.getElementById('custMockupProjectSelect');
    const badge = document.getElementById('custMockupSyncBadge');
    const thumb = document.getElementById('custMockupThumb');
    const projId = sel ? sel.value : '';
    if (!projId) return;
    currentProjectId = projId;

    const res = await fetch('/api/customer/projects/' + encodeURIComponent(projId));
    if (!res.ok) return;
    const data = await res.json();
    const proj = data.project || {};

    let cj = proj.canvas_json;
    if (typeof cj === 'string') {
      try { cj = JSON.parse(cj); } catch (_) { cj = {}; }
    }
    cj = cj || {};
    if (proj.mockup_config && typeof proj.mockup_config === 'object') {
      const mc = proj.mockup_config;
      if (mc.body_color && typeof setCustBodyColor === 'function') setCustBodyColor(mc.body_color);
      if (mc.lid_color && typeof setCustLidColor === 'function') setCustLidColor(mc.lid_color);
      if (mc.category && typeof select3DCategory === 'function') {
        select3DCategory(mc.category, mc.preset || null);
      }
    }
    window._externalLabelSvgUrl = cj.svgUrl || '';
    const imgSrc = proj.thumbnail || cj.backgroundImageUrl || cj.svgUrl || '';
    if (imgSrc || window._externalLabelSvgUrl) {
      if (thumb) thumb.src = imgSrc || window._externalLabelSvgUrl;
      window._externalLabelDataUrl = imgSrc;
      if (badge) badge.textContent = (window._externalLabelSvgUrl ? 'Vector SVG Synced · v' : 'Label Synced · v') + (proj.version_count || 1);
      if (typeof updateThreeLabelTextureFromCanvas === 'function') {
        updateThreeLabelTextureFromCanvas(true);
      }
    } else if (cj.objects && cj.objects.length) {
      initEasyStudio();
      fabricCanvas.loadFromJSON(proj.canvas_json, () => {
        fabricCanvas.renderAll();
        if (badge) badge.textContent = 'Canvas Synced · v' + (proj.version_count || 1);
        if (typeof updateThreeLabelTextureFromCanvas === 'function') {
          updateThreeLabelTextureFromCanvas(true);
        }
      });
    } else {
      if (badge) badge.textContent = 'No Artwork Yet';
    }
  };

  window.handleMockupLabelUpload = async function (e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const form = new FormData();
    form.append('image', file);
    const res = await fetch('/api/canva/upload-image', { method: 'POST', body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.url) {
      showToast(data.error || 'Upload failed', true);
      return;
    }
    window._externalLabelDataUrl = data.url;
    const thumb = document.getElementById('custMockupThumb');
    if (thumb) thumb.src = data.url;
    const badge = document.getElementById('custMockupSyncBadge');
    if (badge) badge.textContent = 'Uploaded Label Synced';
    if (typeof updateThreeLabelTextureFromCanvas === 'function') {
      updateThreeLabelTextureFromCanvas(true);
    }
    showToast('Label loaded onto 3D packaging');
  };

  window.custZoom3d = function (factor) {
    if (typeof threeCamera === 'undefined' || !threeCamera || typeof threeOrbitControls === 'undefined' || !threeOrbitControls) return;
    const offset = threeCamera.position.clone().sub(threeOrbitControls.target);
    offset.multiplyScalar(factor);
    threeCamera.position.copy(threeOrbitControls.target).add(offset);
    threeOrbitControls.update();
  };

  window.setCamRailActive = function (btn) {
    document.querySelectorAll('.cam-rail-btn').forEach((b) => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
  };

  let _inSetCustBodyColor = false;
  window.setCustBodyColor = function (hex, btn) {
    if (_inSetCustBodyColor) return;
    _inSetCustBodyColor = true;
    try {
      const up = (hex || '#181A1C').toUpperCase();
      const picker = document.getElementById('threeBodyColorPicker');
      if (picker) {
        picker.value = hex;
        picker.dispatchEvent(new Event('input', { bubbles: true }));
      }
      const lbl = document.getElementById('bodyColorHexLabel');
      if (lbl) lbl.textContent = up;
      document.querySelectorAll('#bodySwatchRow .swatch-dot').forEach((d) => d.classList.remove('active'));
      if (btn) btn.classList.add('active');
    } finally {
      _inSetCustBodyColor = false;
    }
  };

  let _inSetCustLidColor = false;
  window.setCustLidColor = function (hex, btn) {
    if (_inSetCustLidColor) return;
    _inSetCustLidColor = true;
    try {
      const up = (hex || '#141618').toUpperCase();
      const picker = document.getElementById('threeLidColorPicker');
      if (picker) {
        picker.value = hex;
        picker.dispatchEvent(new Event('input', { bubbles: true }));
      }
      const lbl = document.getElementById('lidColorHexLabel');
      if (lbl) lbl.textContent = up;
      document.querySelectorAll('#lidSwatchRow .swatch-dot').forEach((d) => d.classList.remove('active'));
      if (btn) btn.classList.add('active');
    } finally {
      _inSetCustLidColor = false;
    }
  };

  window.setCustStudioBg = function (val) {
    const wrap = document.getElementById('threeStageWrapper');
    if (val === 'transparent') {
      if (wrap) wrap.style.background = 'repeating-conic-gradient(#e5e8e2 0% 25%, #ffffff 0% 50%) 50% / 16px 16px';
      if (typeof threeScene !== 'undefined' && threeScene) threeScene.background = null;
    } else {
      if (wrap) wrap.style.background = val;
      if (typeof threeScene !== 'undefined' && threeScene && typeof THREE !== 'undefined') {
        threeScene.background = new THREE.Color(val);
      }
    }
  };

  window.custExportHighRes = function (w, h, transparent) {
    if (typeof window.exportThreeHighRes === 'function') {
      window.exportThreeHighRes(w, h, transparent);
      showToast(`Exported ${w}×${h} PNG mockup`);
    }
  };

  window.saveCustomerMockupConfig = async function () {
    if (!currentProjectId) {
      showToast('Select or create a project first', true);
      return;
    }
    const bodyColor = document.getElementById('threeBodyColorPicker')?.value || '#181A1C';
    const lidColor = document.getElementById('threeLidColorPicker')?.value || '#141618';
    const pkgType = document.getElementById('threeSelectCategory')?.value || 'jar';
    const presetId = document.getElementById('threeSelectPreset')?.value || '';
    const materialId = document.getElementById('threeSelectMaterialFinish')?.value || 'matte';
    const lighting = document.getElementById('threeSelectLighting')?.value || 'studio';
    const bg = document.getElementById('threeSelectBackground')?.value || '#EEF0F2';

    const res = await fetch('/api/customer/projects/' + encodeURIComponent(currentProjectId), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        container_color: bodyColor,
        packaging_type: pkgType,
        mockup_config: {
          category: pkgType,
          preset: presetId,
          material: materialId,
          body_color: bodyColor,
          lid_color: lidColor,
          lighting,
          background: bg,
        },
      }),
    });
    if (res.ok) {
      showToast('3D mockup configuration saved to project');
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(err.error || 'Failed to save 3D mockup configuration', true);
    }
  };

  // ---------------- 8. Brand Kit ----------------
  async function loadBrandKit() {
    const res = await fetch('/api/customer/brand-kit');
    if (!res.ok) return;
    const data = await res.json();
    const k = data.brand_kit || {};
    document.getElementById('bkName').value = k.name || '';
    document.getElementById('bkFont').value = k.font_family || 'Inter';
    document.getElementById('bkPrimary').value = k.primary_color || '#9BC028';
    document.getElementById('bkSecondary').value = k.secondary_color || '#202820';
    document.getElementById('bkMfg').value = k.manufacturer_details || '';
    document.getElementById('bkGuidelines').value = k.guidelines || '';
  }

  window.saveCustomerBrandKit = async function (e) {
    e.preventDefault();
    const res = await fetch('/api/customer/brand-kit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: document.getElementById('bkName').value,
        font_family: document.getElementById('bkFont').value,
        primary_color: document.getElementById('bkPrimary').value,
        secondary_color: document.getElementById('bkSecondary').value,
        manufacturer_details: document.getElementById('bkMfg').value,
        guidelines: document.getElementById('bkGuidelines').value,
      }),
    });
    if (res.ok) {
      showToast('Brand Kit saved');
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(err.error || 'Failed to save Brand Kit', true);
    }
  };

  // ---------------- 9. Designer Support ----------------
  async function initSupportView() {
    const res = await fetch('/api/customer/projects');
    if (!res.ok) return;
    const data = await res.json();
    const sel = document.getElementById('supportProjSelect');
    sel.innerHTML = (data.projects || []).map((p) => `<option value="${p.id}">${p.title}</option>`).join('');
    if (sel.value) loadCustomerMessages();
  }

  window.loadCustomerMessages = async function () {
    const projId = document.getElementById('supportProjSelect').value;
    if (!projId) return;
    const res = await fetch('/api/customer/messages?project_id=' + encodeURIComponent(projId));
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('supportMessagesBox').innerHTML = (data.messages || []).map((m) => `
      <div style="margin-bottom:10px;padding:10px 12px;border-radius:10px;background:#fff;border:1px solid var(--c-border);">
        <div style="font-size:11.5px;font-weight:700;color:var(--c-muted);">${m.sender_name} (${m.sender_role}) · ${m.created_at}</div>
        <div style="font-size:13.5px;margin-top:4px;">${m.message}</div>
      </div>
    `).join('') || '<div style="font-size:13px;color:var(--c-muted);">No messages yet for this project.</div>';
  };

  window.sendCustomerMessage = async function (e) {
    e.preventDefault();
    const projId = document.getElementById('supportProjSelect').value;
    const msg = document.getElementById('supportMsgInput').value.trim();
    if (!projId || !msg) return;
    const res = await fetch('/api/customer/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project_id: projId, message: msg }),
    });
    if (res.ok) {
      document.getElementById('supportMsgInput').value = '';
      loadCustomerMessages();
    }
  };

  // ---------------- 10. Approvals ----------------
  async function loadApprovals() {
    const res = await fetch('/api/customer/approvals');
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('approvalsListContainer').innerHTML = (data.approvals || []).map((a) => `
      <div class="p-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong>${a.project_title}</strong>
          <span class="status-badge">${a.status}</span>
        </div>
        <div style="font-size:12.5px;color:var(--c-muted);margin-bottom:12px;">${a.comments || ''}</div>
        <div style="display:flex;gap:8px;">
          <button type="button" class="btn-lime-primary" style="padding:7px 12px;font-size:12px;" onclick="approveProjectDesign('${a.project_id}')">Approve Design</button>
          <button type="button" class="btn-soft-outline" style="padding:7px 12px;font-size:12px;" onclick="requestProjectRevision('${a.project_id}')">Request Revision</button>
        </div>
      </div>
    `).join('') || '<div class="p-card">No approval requests yet.</div>';
  }

  window.approveProjectDesign = async function (projId) {
    const res = await fetch(`/api/customer/projects/${encodeURIComponent(projId)}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comments: 'Approved by customer' }),
    });
    if (res.ok) { showToast('Design approved!'); loadApprovals(); }
  };

  window.requestProjectRevision = async function (projId) {
    const notes = window.prompt('Enter revision instructions:');
    if (!notes) return;
    const res = await fetch(`/api/customer/projects/${encodeURIComponent(projId)}/request-revision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comments: notes }),
    });
    if (res.ok) { showToast('Revision requested'); loadApprovals(); }
  };

  // ---------------- 11. Downloads ----------------
  async function loadDownloads() {
    const res = await fetch('/api/customer/downloads');
    if (!res.ok) return;
    const data = await res.json();
    const files = data.files || [];
    document.getElementById('downloadsTableWrap').innerHTML = files.length ? `
      <table style="width:100%;border-collapse:collapse;font-size:13px;">
        <thead><tr style="text-align:left;border-bottom:1px solid var(--c-border);"><th style="padding:8px;">Project</th><th style="padding:8px;">Format</th><th style="padding:8px;">Status</th><th style="padding:8px;">Date</th><th style="padding:8px;">Action</th></tr></thead>
        <tbody>
          ${files.map((f) => `<tr style="border-bottom:1px solid var(--c-border);"><td style="padding:8px;">${f.project_title}</td><td style="padding:8px;">${f.file_format}</td><td style="padding:8px;">${f.project_status}</td><td style="padding:8px;">${f.created_at}</td><td style="padding:8px;"><a class="btn-soft-outline" href="/api/customer/downloads/${f.id}/file">Download</a></td></tr>`).join('')}
        </tbody>
      </table>
    ` : '<div style="font-size:13px;color:var(--c-muted);">No exported files recorded yet. Export from Design Studio or 3D Mockups.</div>';
  }

  // ---------------- 12. Settings & Logout ----------------
  window.saveCustProfile = async function (e) {
    e.preventDefault();
    const res = await fetch('/api/auth/profile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        full_name: document.getElementById('setFullName').value,
        company_name: document.getElementById('setCompany').value,
        email: document.getElementById('setEmail').value,
      }),
    });
    if (res.ok) showToast('Profile saved');
  };

  window.saveCustPassword = async function (e) {
    e.preventDefault();
    const res = await fetch('/api/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        current_password: document.getElementById('setCurrPw').value,
        new_password: document.getElementById('setNewPw').value,
        confirm_password: document.getElementById('setConfPw').value,
      }),
    });
    const d = await res.json().catch(() => ({}));
    showToast(res.ok ? 'Password updated' : (d.error || 'Error'), !res.ok);
  };

  window.customerLogout = async function () {
    await fetch('/api/auth/logout', { method: 'POST' });
    window.location.href = '/login';
  };

  window.addEventListener('DOMContentLoaded', () => {
    if (window.lucide) window.lucide.createIcons();
    switchCustomerView(currentView);
  });
})();
