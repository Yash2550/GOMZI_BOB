/* global canvaCanvas, fabric, isHistoryLocked */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const panel = el('psDialog');
  let worker, job = 0;
  function message(text) { el('psStatus').textContent = text; }
  function busy(value) {
    for (const id of ['psImport', 'psSave', 'psTypeDrafts', 'psChoose', 'psSeparate', 'psStart', 'psResume']) el(id).disabled = value;
  }
  async function show() {
    if (panel.open) return;
    message('');
    el('psTypeDrafts').checked = false;
    el('psLocal').hidden = el('psDesktop').hidden = true;
    panel.showModal();
    if (window.WORKSPACE_MODE === 'customer') return;
    try {
      const r = await fetch('/api/photoshop/status', { cache: 'no-store' });
      if (r.ok && (await r.json()).available) el('psLocal').hidden = el('psDesktop').hidden = false;
    } catch { /* The file exchange works independently of the desktop bridge. */ }
  }
  el('psExportMenu').onclick = show;
  el('psImportMenu').onclick = () => {
    if(typeof switchMainView==='function') switchMainView('photo-studio');
    else show();
  };
  el('psClose').onclick = () => panel.close();
  panel.onclose = () => { job++; worker?.terminate(); worker = null; busy(false); };
  el('psChoose').onclick = async () => {
    busy(true);
    try {
      const r = await fetch('/api/photoshop/open', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}'
      });
      const result = await r.json();
      message(r.ok && result.picker_requested ? 'Choose your original or downloaded file in the Windows dialog.' :
        result.error || 'Open the file from desktop Photoshop.');
    } catch { message('Desktop picker unavailable. Open the file from Photoshop.'); }
    finally { busy(false); }
  };

  // Render the artboard in its own coordinate system without mutating the live viewport.
  function artwork(canvas) {
    const width = canvas._logicalWidth, height = canvas._logicalHeight;
    const objects = canvas.getObjects().filter(o => o.visible && !o.excludeFromExport &&
      !o.isGuideLine && !o.isOcrHotspot && !o.isTempOcrBox && !o.isTempSelectionRect);
    if (!objects.length) throw Error('Add artwork before exporting.');
    if (canvas.clipPath || canvas.overlayImage || canvas.overlayColor ||
        objects.some(o => o.globalCompositeOperation && o.globalCompositeOperation !== 'source-over')) {
      throw Error('This composition needs the Studio PNG export to preserve its blending or mask.');
    }
    const count = objects.length + Number(!!(canvas.backgroundColor || canvas.backgroundImage));
    if (!(width > 0 && height > 0) || width > 8192 || height > 8192 ||
        width * height > 16000000 || count > 150 || width * height * (count + 1) > 32000000) {
      throw Error('This layered export exceeds the browser memory budget. Use a smaller copy or PNG export.');
    }
    const types = el('psTypeDrafts').checked ? window.getStudioTypeDrafts(canvas) : [];
    if (el('psTypeDrafts').checked && !types.length) throw Error('Choose lines in Check label before export.');
    if (count + types.length > 150) throw Error('Select fewer lines. The maximum is 150 layers.');
    const layers = [];
    const surface = new OffscreenCanvas(width, height);
    const ctx = surface.getContext('2d');
    const add = name => layers.push({ name: String(name).slice(0, 120), bitmap: surface.transferToImageBitmap() });
    if (canvas.backgroundColor || canvas.backgroundImage) {
      const bg = canvas.backgroundColor;
      if (bg) {
        if (typeof bg !== 'string') throw Error('Use PNG export to preserve this background fill.');
        ctx.fillStyle = bg;
        ctx.fillRect(0, 0, width, height);
      }
      canvas.backgroundImage?.render(ctx);
      add('Studio background');
    }
    const oldSkip = canvas.skipOffscreen;
    try {
      canvas.skipOffscreen = false;
      for (const item of objects) {
        item.render(ctx);
        add(item.name || item.type + ' ' + (layers.length + 1));
      }
    } finally { canvas.skipOffscreen = oldSkip; }
    const source = objects.find(o => o.assetType === 'full_label_artwork' && o.sourcePdfResolution);
    const resolution = source?.sourcePdfResolution;
    const dpi = resolution && resolution.width === width && resolution.height === height &&
      source.scaleX === 1 && source.scaleY === 1 && Number.isFinite(resolution.dpi) && resolution.dpi > 0
      ? resolution.dpi : null;
    return { width, height, layers, types, dpi };
  }

  function convert(payload) {
    return new Promise((resolve, reject) => {
      const w = worker = new Worker('/static/js/photoshop_worker.js?v=4');
      const timer = setTimeout(() => finish(null, 'Conversion timed out. Use a smaller copy.'), 45000);
      function finish(blob, error) {
        clearTimeout(timer);
        w.terminate();
        if (worker === w) worker = null;
        if (error) reject(Error(error));
        else resolve(blob);
      }
      w.onerror = () => finish(null, 'Conversion unavailable. Check browser support and reload Studio.');
      w.onmessage = ({ data }) => finish(data, data.error);
      w.postMessage(payload, payload.layers?.map(l => l.bitmap) || []);
    });
  }

  function decodeLayer(item) {
    return new Promise((resolve, reject) => {
      // The generated PNG must survive undo, save and reload after all blob URLs expire.
      const reader = new FileReader();
      reader.onerror = () => reject(Error('Could not read Photoshop pixels.'));
      reader.onload = async () => {
        try {
          const img = new Image();
          img.src = reader.result;
          await img.decode();
          resolve(new fabric.Image(img, { opacity: item.opacity ?? 1 }));
        } catch { reject(Error('Could not decode this preview.')); }
      };
      reader.readAsDataURL(item.blob);
    });
  }

  async function exchange(file) {
    const id = ++job;
    busy(true);
    message(file ? 'Reading Photoshop preview…' : 'Preparing pixel layers…');
    try {
      if (typeof canvaCanvas === 'undefined' || !canvaCanvas || !window.OffscreenCanvas) {
        throw Error('Open Studio in a current desktop browser to use Photoshop exchange.');
      }
      const canvas = canvaCanvas, doc = canvas._activeDocId;
      const current = () => id === job && panel.open && canvas === canvaCanvas &&
        canvas._activeDocId === doc && !isHistoryLocked &&
        !canvas.getObjects().some(o => o.isTempInlineEdit || o.isTempInlineMask || o.isEditing);
      if (!current()) throw Error('Finish your current edit before Photoshop exchange.');
      const title = (el('canvaDocTitleInput')?.value || 'GOMZI').replace(/[^a-z0-9_-]/gi, '_').slice(0, 90);
      const result = await convert(file ? { file, separate: el('psSeparate').checked } : artwork(canvas));
      if (!current()) throw Error('Project changed. Try again.');
      if (!file) {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(result.blob);
        link.download = title + '.psd';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        message('PSD prepared. Open the download in Photoshop.');
        return;
      }
      const items = result.items || [{ blob: result.blob, x: 0, y: 0 }];
      const layers = await Promise.all(items.map(decodeLayer));
      if (!current()) throw Error('Project changed. Try again.');
      const width = result.width || layers[0].width, height = result.height || layers[0].height;
      const scale = Math.min(canvas._logicalWidth / width, canvas._logicalHeight / height);
      const dx = (canvas._logicalWidth - scale * width) / 2;
      const dy = (canvas._logicalHeight - scale * height) / 2;
      layers.forEach((layer, i) => layer.set({
        name: result.items ? 'Photoshop layer ' + (i + 1) : 'Photoshop preview',
        originX: 'left', originY: 'top', left: dx + items[i].x * scale,
        top: dy + items[i].y * scale, scaleX: scale, scaleY: scale
      }));
      // Submit one history state for the entire import using the existing mutation hook.
      canvas.discardActiveObject();
      if (layers.length > 1) {
        isHistoryLocked = true;
        try { canvas.add(...layers.slice(0, -1)); }
        finally { isHistoryLocked = false; }
      }
      const last = layers[layers.length - 1];
      canvas.add(last);
      canvas.setActiveObject(last);
      canvas.requestRenderAll();
      panel.close();
    } catch (e) {
      if (id === job) message(e.message || 'Photoshop exchange failed.');
    } finally { if (id === job) busy(false); }
  }
  el('psSave').onclick = () => exchange();
  el('psImport').onclick = () => el('psFile').click();
  el('psFile').onchange = e => {
    const file = e.target.files[0];
    e.target.value = '';
    if (file) exchange(file);
  };
})();
