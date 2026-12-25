/* global canvaCanvas, fabric, isHistoryLocked */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const panel = $('psWorkspace'), menu = $('psDialog'), proof = $('psProof');
  let state, selected, pending = false, currentCanvas, documentId;
  const selectedLayer = () => state?.layers.find(l => l.id === selected);
  const locked = () => pending || !state;

  function zoom() {
    if (!panel.open) return;
    const scale = Number($('psZoom').value) / 100;
    proof.style.width = Math.floor(proof.parentElement.clientWidth * scale) + 'px';
    proof.style.height = Math.floor(proof.parentElement.clientHeight * scale) + 'px';
    $('psFit').textContent = scale === 1 ? 'Fit' : Math.round(scale * 100) + '% · Fit';
  }
  new ResizeObserver(zoom).observe(proof.parentElement);
  $('psZoom').oninput = zoom;
  $('psFit').onclick = () => { $('psZoom').value = '100'; zoom(); };

  function controls() {
    panel.querySelectorAll('button,input,textarea').forEach(e => {
      e.disabled = pending || (!state && e.id !== 'psBack');
    });
    if (!state) return;
    $('psWrite').disabled = pending || state.saved;
    const layer = selectedLayer();
    $('psProperties').hidden = !layer || layer.locked;
    $('psEditText').hidden = layer?.kind !== 'text';
    $('psLayers').querySelectorAll('input[data-locked]').forEach(e => { e.disabled = true; });
  }

  function list() {
    const query = $('psFilter').value.toLowerCase();
    const rows = document.createDocumentFragment();
    for (const layer of state.layers) {
      if (!layer.name.toLowerCase().includes(query)) continue;
      const row = document.createElement('div');
      row.className = 'psRow';
      row.setAttribute('aria-current', String(layer.id === selected));
      row.style.paddingLeft = Math.min(layer.depth, 6) * 12 + 4 + 'px';
      const check = document.createElement('input');
      check.type = 'checkbox';
      check.checked = layer.visible;
      check.setAttribute('aria-label', 'Show ' + layer.name);
      if (layer.locked) check.dataset.locked = 'true';
      check.onchange = () => {
        selected = layer.id;
        run('visible', { layer: layer.id, value: check.checked });
      };
      const name = document.createElement('button');
      name.type = 'button';
      name.title = layer.name;
      name.textContent = (layer.kind === 'group' ? '▾  ' : layer.kind === 'text' ? 'T  ' : '') + layer.name;
      name.onclick = () => { selected = layer.id; list(); properties(); };
      row.append(check, name);
      rows.append(row);
    }
    $('psLayers').replaceChildren(rows);
    controls();
  }

  function properties() {
    const layer = selectedLayer();
    if (!layer) return;
    $('psOpacity').value = layer.opacity;
    $('psPercent').textContent = layer.opacity + '%';
    $('psWords').value = layer.text || '';
    $('psNotice').textContent = layer.locked ? 'Layer locked or too long for inline editing.' :
      state.saved ? 'Working copy saved on this PC.' : 'Unsaved changes in the working copy.';
  }
  $('psFilter').oninput = list;

  function paint() {
    if (!state) return;
    $('psWorkName').textContent = state.name + (state.saved ? '' : ' *');
    $('psDimensions').textContent = state.width + ' × ' + state.height + ' px · Preview';
    proof.src = state.preview;
    if (!selectedLayer()) selected = state.layers[0]?.id;
    $('psResume').hidden = false;
    list();
    properties();
    zoom();
  }

  async function run(action, fields = {}) {
    if (pending || (action !== 'start' && !state)) return;
    pending = true;
    controls();
    $('psNotice').textContent = action === 'start' ?
      'Choose a local file in the Windows dialog. Copying and rendering may take several minutes.' :
      'Processing in Photoshop…';
    try {
      const res = await fetch('/api/photoshop/studio', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(action === 'start' ? { action } : { action, key: state.key, ...fields })
      });
      const result = await res.json();
      if (!res.ok || result.error) throw Error(result.error || 'Photoshop is unavailable.');
      if (result.cancelled) {
        if (!state) { panel.close(); menu.showModal(); }
        else paint();
        return;
      }
      if (!result.preview?.startsWith('data:image/png;base64,') || !Array.isArray(result.layers)) {
        throw Error('No preview received. Check Photoshop on this PC.');
      }
      if (action === 'start') {
        currentCanvas = canvaCanvas;
        documentId = canvaCanvas?._activeDocId;
        selected = undefined;
        $('psFilter').value = '';
        $('psZoom').value = '100';
      }
      state = result;
      paint();
    } catch (e) {
      paint();
      $('psNotice').textContent = e.message;
    } finally { pending = false; controls(); }
  }

  $('psStart').onclick = () => {
    if (state && !window.confirm('Start another copy? Your previous copy stays open in Photoshop.')) return;
    menu.close();
    panel.showModal();
    run('start');
  };
  $('psResume').onclick = () => { menu.close(); panel.showModal(); paint(); run('refresh'); };
  $('psRefresh').onclick = () => run('refresh');
  $('psUndo').onclick = () => run('undo');
  $('psWrite').onclick = () => run('save');
  $('psBack').onclick = () => panel.close();
  panel.oncancel = e => { if (pending) e.preventDefault(); };
  $('psOpacity').oninput = e => { $('psPercent').textContent = e.target.value + '%'; };
  $('psOpacity').onchange = e => run('opacity', { layer: selected, value: Number(e.target.value) });
  $('psApplyText').onclick = () => {
    const value = $('psWords').value;
    if (!value.trim()) { $('psNotice').textContent = 'Text cannot be empty.'; return; }
    run('text', { layer: selected, value });
  };
  $('psToStudio').onclick = async () => {
    if (locked()) return;
    pending = true;
    controls();
    try {
      await proof.decode();
      const c = currentCanvas;
      if (!c || c !== canvaCanvas || c._activeDocId !== documentId || isHistoryLocked ||
          c.getObjects().some(o => o.isTempInlineEdit || o.isTempInlineMask || o.isEditing)) {
        throw Error('Studio document changed or busy. Finish editing before inserting a preview.');
      }
      const img = new Image();
      img.src = state.preview;
      await img.decode();
      if (c !== canvaCanvas || c._activeDocId !== documentId || isHistoryLocked) throw Error('Studio document changed.');
      const scale = Math.min(c._logicalWidth / img.naturalWidth, c._logicalHeight / img.naturalHeight);
      const item = new fabric.Image(img, {
        name: 'Photoshop preview', scaleX: scale, scaleY: scale,
        originX: 'center', originY: 'center', left: c._logicalWidth / 2, top: c._logicalHeight / 2
      });
      c.add(item);
      c.setActiveObject(item);
      c.requestRenderAll();
      panel.close();
    } catch (e) { $('psNotice').textContent = e.message; }
    finally { pending = false; controls(); }
  };
})();
