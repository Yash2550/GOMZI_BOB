/**
 * GOMZI BOB PRO — Centralized Production Export Dialog & Resolution Calculator
 */
(function () {
  let selectedFormat = 'coreldraw_zip';
  let bridgeCapabilities = null;

  function _getContext() {
    if (typeof window.getGomziExportContext === 'function') {
      return window.getGomziExportContext();
    }
    return {
      title: (document.getElementById('canvaDocTitleInput')?.value || 'GOMZI_Label').replace(/[^a-zA-Z0-9_-]/g, '_'),
      width_mm: 160,
      height_mm: 65,
      fabric_json: {},
      image_data: '',
      source_px: { width: 0, height: 0 },
      project_id: window.activeProjectId || window.INITIAL_PROJECT_ID || '',
    };
  }

  function _calcPx(wMm, hMm, dpi, bleedMm) {
    const totW = Math.max(5, wMm) + 2 * Math.max(0, bleedMm);
    const totH = Math.max(5, hMm) + 2 * Math.max(0, bleedMm);
    let pxW = Math.max(16, Math.round((totW * dpi) / 25.4));
    let pxH = Math.max(16, Math.round((totH * dpi) / 25.4));
    let mp = (pxW * pxH) / 1e6;
    let capped = false;
    let effDpi = dpi;
    if (mp > 80.0) {
      const scale = Math.sqrt(80.0 / mp);
      pxW = Math.max(16, Math.round(pxW * scale));
      pxH = Math.max(16, Math.round(pxH * scale));
      effDpi = Math.max(72, Math.round(dpi * scale));
      mp = (pxW * pxH) / 1e6;
      capped = true;
    }
    return { pxW, pxH, mp: mp.toFixed(2), capped, effDpi };
  }

  function _updateCalculatorUI() {
    const wMm = parseFloat(document.getElementById('peWidthMm')?.value || '160') || 160;
    const hMm = parseFloat(document.getElementById('peHeightMm')?.value || '65') || 65;
    const dpi = parseInt(document.getElementById('peDpiSelect')?.value || '300', 10) || 300;
    const bleed = parseFloat(document.getElementById('peBleedSelect')?.value || '0') || 0;

    const c = _calcPx(wMm, hMm, dpi, bleed);
    const dimEl = document.getElementById('peCalcPixels');
    const mpEl = document.getElementById('peCalcMegapixels');
    const warnEl = document.getElementById('peCalcWarning');

    if (dimEl) dimEl.textContent = `${c.pxW} × ${c.pxH} px`;
    if (mpEl) mpEl.textContent = `${c.mp} MP @ ${c.effDpi} DPI`;

    const ctx = _getContext();
    const warnings = [];
    if (c.capped) {
      warnings.push(`Memory protection capped output to ${c.effDpi} DPI (80 MP max).`);
    }
    if (
      ['png', 'png_transparent', 'jpg'].includes(selectedFormat) &&
      ctx.source_px &&
      ctx.source_px.width > 0 &&
      ctx.source_px.width < c.pxW * 0.5
    ) {
      warnings.push(
        `Source canvas (${ctx.source_px.width}×${ctx.source_px.height}px) is smaller than ${c.pxW}×${c.pxH}px. Use SVG or PDF for razor-sharp vector text.`
      );
    }
    if (warnEl) {
      warnEl.style.display = warnings.length ? 'block' : 'none';
      warnEl.textContent = warnings.join(' ');
    }
  }

  function _selectCard(fmt) {
    selectedFormat = fmt;
    document.querySelectorAll('#peFormatGrid .pe-format-card').forEach((card) => {
      const active = card.getAttribute('data-fmt') === fmt;
      card.style.borderColor = active ? '#9BC028' : '#E0E7DA';
      card.style.background = active ? '#F0F5E8' : '#FFFFFF';
      card.style.boxShadow = active ? '0 0 0 2px rgba(155,192,40,0.22)' : 'none';
    });
    const dpiRow = document.getElementById('peDpiBleedRow');
    if (dpiRow) {
      const showRasterOpts = ['coreldraw_zip', 'png', 'png_transparent', 'jpg', 'pdf_print'].includes(fmt);
      dpiRow.style.opacity = showRasterOpts ? '1' : '0.5';
    }
    _updateCalculatorUI();
  }

  async function _loadCapabilities() {
    if (bridgeCapabilities) return bridgeCapabilities;
    try {
      const res = await fetch('/api/export/capabilities');
      if (res.ok) {
        bridgeCapabilities = await res.json();
        const badge = document.getElementById('peCdrBridgeBadge');
        if (badge && bridgeCapabilities.coreldraw_bridge) {
          const online = !!bridgeCapabilities.coreldraw_bridge.native_cdr_available;
          badge.textContent = online
            ? `CorelDRAW Bridge Online (${bridgeCapabilities.coreldraw_bridge.coreldraw_version || 'Native .CDR included'})`
            : 'Native .CDR Bridge Offline — Package includes Editable SVG + Vector PDF + 600 DPI PNG';
          badge.style.background = online ? '#E5F4C8' : '#F4F7EF';
          badge.style.color = online ? '#233020' : '#667361';
        }
      }
    } catch (_) {}
    return bridgeCapabilities;
  }

  window.openProductionExportModal = function (defaultFmt) {
    const modal = document.getElementById('productionExportModal');
    if (!modal) return;
    const dd = document.getElementById('canvaExportDropdown');
    if (dd) dd.style.display = 'none';

    const ctx = _getContext();
    const titleInput = document.getElementById('peProjectName');
    const wInput = document.getElementById('peWidthMm');
    const hInput = document.getElementById('peHeightMm');
    if (titleInput) titleInput.value = ctx.title || 'GOMZI_Label';
    if (wInput) wInput.value = Number(ctx.width_mm || 160).toFixed(1);
    if (hInput) hInput.value = Number(ctx.height_mm || 65).toFixed(1);

    _selectCard(defaultFmt || 'coreldraw_zip');
    modal.style.display = 'flex';
    _loadCapabilities();
    _updateCalculatorUI();
  };

  window.closeProductionExportModal = function () {
    const modal = document.getElementById('productionExportModal');
    if (modal) modal.style.display = 'none';
  };

  async function _executeDownload() {
    const btn = document.getElementById('peDownloadBtn');
    const ctx = _getContext();
    const filename = (document.getElementById('peProjectName')?.value || ctx.title || 'GOMZI_Label').trim();
    const width_mm = parseFloat(document.getElementById('peWidthMm')?.value || ctx.width_mm || 160);
    const height_mm = parseFloat(document.getElementById('peHeightMm')?.value || ctx.height_mm || 65);
    const dpi = parseInt(document.getElementById('peDpiSelect')?.value || '300', 10);
    const bleed_mm = parseFloat(document.getElementById('peBleedSelect')?.value || '0');

    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Generating Export...';
    }
    try {
      const res = await fetch('/api/export/production', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          format: selectedFormat,
          filename,
          project_id: ctx.project_id || '',
          fabric_json: ctx.fabric_json || {},
          image_data: ctx.image_data || '',
          width_mm,
          height_mm,
          dpi,
          bleed_mm,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.error || `Export failed (HTTP ${res.status})`);
      }
      const disp = res.headers.get('Content-Disposition') || '';
      const match = disp.match(/filename="?([^"]+)"?/i);
      const dlName = match ? match[1] : `${filename}_export`;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = dlName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);

      if (typeof showToast === 'function') {
        showToast(`Downloaded ${dlName}`, 'success');
      }
      window.closeProductionExportModal();
    } catch (e) {
      if (typeof showToast === 'function') showToast(e.message, 'error');
      else alert(e.message);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Download Design';
      }
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('openProductionExportBtn')?.addEventListener('click', () => {
      window.openProductionExportModal('coreldraw_zip');
    });
    document.querySelectorAll('#peFormatGrid .pe-format-card').forEach((card) => {
      card.addEventListener('click', () => _selectCard(card.getAttribute('data-fmt')));
    });
    ['peWidthMm', 'peHeightMm', 'peDpiSelect', 'peBleedSelect'].forEach((id) => {
      document.getElementById(id)?.addEventListener('input', _updateCalculatorUI);
      document.getElementById(id)?.addEventListener('change', _updateCalculatorUI);
    });
    document.getElementById('peDownloadBtn')?.addEventListener('click', _executeDownload);
  });
})();
