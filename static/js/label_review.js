/* global canvaCanvas, isHistoryLocked, saveCurrentProject, showToast */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const dialog = el('labelReview');
  const drafts = new WeakMap();
  let rows = [], selected, doc, source;
  const meta = obj => obj.ocrRegionMeta;
  const flagged = o => meta(o).needs_review || meta(o).review_reasons?.length || /[0-9%₹°]/.test(meta(o).text);
  const draft = obj => {
    if (!drafts.has(obj)) drafts.set(obj, { text: meta(obj).text || '', include: false });
    return drafts.get(obj);
  };
  function current() {
    if (!canvaCanvas || canvaCanvas._activeDocId !== doc || isHistoryLocked ||
        rows.some(o => !canvaCanvas.contains(o))) {
      dialog.close();
      showToast('Artwork changed. Reopen Check label.', 'info');
      return false;
    }
    return true;
  }
  function detail(obj) {
    selected = obj;
    el('lrDetail').hidden = !obj;
    if (!obj) return;
    const m = meta(obj), d = draft(obj), preview = el('lrPreview');
    const image = source?.getElement();
    preview.width = preview.height = 0;
    if (image && m.srcW && m.srcH) {
      const x = Math.max(0, m.left - 5), y = Math.max(0, m.top - 4);
      const w = Math.min(m.width + 10, m.srcW - x), h = Math.min(m.height + 8, m.srcH - y);
      const scale = Math.min(4, 1600 / w, 500 / h);
      if (w > 0 && h > 0) {
        preview.width = Math.ceil(w * scale);
        preview.height = Math.ceil(h * scale);
        preview.getContext('2d').drawImage(image, x*image.naturalWidth/m.srcW, y*image.naturalHeight/m.srcH,
          w*image.naturalWidth/m.srcW, h*image.naturalHeight/m.srcH, 0, 0, preview.width, preview.height);
      }
    }
    el('lrReason').textContent = obj.isProtectedBrandLogo ? 'Protected brand mark' :
      (m.review_reasons || []).join(' · ') || (flagged(obj) ? 'Review carefully' : 'Verify against the original');
    el('lrPrimary').value = m.text || '';
    el('lrOther').value = m.second_reading || 'No second reading available';
    el('lrUse').disabled = !m.second_reading || m.second_reading === m.text;
    el('lrDraft').value = d.text;
    el('lrInclude').checked = d.include;
    el('lrEdit').disabled = !!obj.isProtectedBrandLogo || !d.text.trim();
    for (const b of el('lrLines').children) b.setAttribute('aria-pressed', b.row === obj);
  }
  function render() {
    const query = el('lrSearch').value.toLowerCase();
    const matches = rows.filter(o => (!el('lrFlag').checked || flagged(o)) &&
      [meta(o).text, meta(o).second_reading, draft(o).text].join(' ').toLowerCase().includes(query));
    const list = el('lrLines');
    list.replaceChildren();
    for (const o of matches) {
      const b = document.createElement('button');
      b.type = 'button';
      b.row = o;
      b.textContent = (flagged(o) ? '⚠  ' : '') + meta(o).text;
      b.onclick = () => detail(o);
      list.append(b);
    }
    el('lrCount').textContent = rows.length ?
      matches.length + ' shown · ' + rows.filter(flagged).length + ' flagged · ' +
      rows.filter(o => meta(o).second_reading).length + ' second readings' :
      'No active OCR regions. Use Read text again on the original artwork.';
    detail(matches[0]);
  }
  el('lrOpen').onclick = () => {
    if (!canvaCanvas || isHistoryLocked) return;
    if (canvaCanvas.getObjects().some(o => o.isTempInlineEdit || o.isTempInlineMask || o.isEditing)) {
      showToast('Finish the current text edit before reviewing the label.', 'info');
      return;
    }
    doc = canvaCanvas._activeDocId;
    source = canvaCanvas.getObjects().find(o => o.assetType === 'full_label_artwork');
    rows = canvaCanvas.getObjects().filter(o => o.isOcrHotspot && meta(o));
    el('lrSearch').value = '';
    el('lrFlag').checked = false;
    render();
    dialog.showModal();
  };
  el('lrSearch').oninput = el('lrFlag').onchange = render;
  el('lrClose').onclick = () => dialog.close();
  el('lrRead').onclick = () => {
    if (rows.length && !confirm('Replace the OCR list and its temporary drafts?')) return;
    dialog.close();
    el('smartToolDetectOcrBtn').click();
  };
  el('lrDraft').oninput = () => {
    const text = el('lrDraft').value;
    const d = draft(selected);
    d.text = text;
    if (!text.trim()) d.include = el('lrInclude').checked = false;
    el('lrEdit').disabled = !!selected.isProtectedBrandLogo || !text.trim();
  };
  el('lrInclude').onchange = () => {
    draft(selected).include = el('lrInclude').checked = !!draft(selected).text.trim() && el('lrInclude').checked;
  };
  el('lrUse').onclick = () => {
    el('lrDraft').value = meta(selected).second_reading;
    el('lrDraft').oninput();
  };
  el('lrEdit').onclick = () => {
    if (!current() || !selected || selected.isProtectedBrandLogo) return;
    const value = draft(selected).text;
    if (!value.trim()) return;
    dialog.close();
    canvaCanvas.setActiveObject(selected);
    window._openQuickEditForTarget(selected, {enterInline: true});
    if (value !== meta(selected).text) {
      el('quickEditTextInput').value = value;
      el('quickEditTextInput').dispatchEvent(new Event('input', {bubbles:true}));
    }
    el('quickEditTextInput').focus();
  };
  el('lrVariant').onclick = async () => {
    const name = prompt('Save the current artwork as a new project. Unapplied OCR drafts are excluded.',
      (el('canvaDocTitleInput').value || 'Label') + ' Copy');
    if (!name?.trim() || !current()) return;
    el('lrVariant').disabled = true;
    try { if (await saveCurrentProject({copyTitle:name.trim()})) dialog.close(); }
    finally { el('lrVariant').disabled = false; }
  };
  el('lrMake').onclick = () => {
    if (!current()) return;
    if (!rows.some(o => draft(o).include)) {
      el('lrCount').textContent = 'Select Include in Type drafts on at least one line.';
      return;
    }
    dialog.close();
    el('psExportMenu').click();
    el('psTypeDrafts').checked = true;
  };
  window.getStudioTypeDrafts = canvas => canvas.getObjects()
    .filter(o => o.isOcrHotspot && drafts.get(o)?.include)
    .map(o => {
      const m = meta(o);
      if (Math.abs(o.angle || 0) > 0.5 || String(draft(o).text).length > 1000)
        throw Error('Use a horizontal draft under 1,001 characters. Uncheck rotated or long lines.');
      const color = /^#[0-9a-f]{6}$/i.test(m.color) ? m.color : '#202820';
      return {text:draft(o).text, x:o.left - o.width/2, y:o.top - o.height/2,
        width:o.width, height:o.height, color, bold:Number(m.fontWeight) >= 600};
    });
})();
