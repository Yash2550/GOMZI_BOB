/* GOMZI BOB PRO V11.0 — Signature Creative Studio Controller */
(function () {
  function initSignatureCreativeStudio() {
    // 1. Create Packaging Tabs (Product | Assets | Details)
    const pkgTabs = document.querySelectorAll('[data-pkg-tab]');
    const pkgPanes = document.querySelectorAll('[data-pkg-pane]');
    pkgTabs.forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-pkg-tab');
        pkgTabs.forEach((b) => {
          const active = b === btn;
          b.classList.toggle('active', active);
          b.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        pkgPanes.forEach((p) => p.classList.toggle('active', p.getAttribute('data-pkg-pane') === target));
      });
    });

    // 2. Right Gallery Tabs (Creations | Inspiration)
    const galTabs = document.querySelectorAll('[data-gal-tab]');
    const galPanes = document.querySelectorAll('[data-gal-pane]');
    galTabs.forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-gal-tab');
        galTabs.forEach((b) => {
          const active = b === btn;
          b.classList.toggle('active', active);
          b.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        galPanes.forEach((p) => p.classList.toggle('active', p.getAttribute('data-gal-pane') === target));
      });
    });

    // 3. Central Exclusive View Mode Switcher (Flat Artwork | 3D Mockup | Wrap View)
    const viewPills = document.querySelectorAll('[data-sig-view]');
    function setViewMode(mode) {
      viewPills.forEach((p) => {
        const active = p.getAttribute('data-sig-view') === mode;
        p.classList.toggle('active', active);
        p.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      const flatCard = document.getElementById('aigFlatCard');
      const card3d = document.getElementById('aig3dCard');
      const grid = document.getElementById('aigResultsGrid');
      const drawer3d = document.getElementById('sig3dSettingsDrawer');
      if (!flatCard || !card3d || !grid) return;

      grid.classList.add('aig-3d-expanded');
      if (mode === 'flat') {
        flatCard.style.display = '';
        card3d.style.display = 'none';
      } else if (mode === '3d') {
        flatCard.style.display = 'none';
        card3d.style.display = 'block';
        if (drawer3d) drawer3d.open = false;
      } else if (mode === 'wrap') {
        flatCard.style.display = 'none';
        card3d.style.display = 'block';
        if (drawer3d) drawer3d.open = true;
      }
      requestAnimationFrame(() => {
        if (typeof window._aigResize3dViewport === 'function') window._aigResize3dViewport();
      });
    }
    window._setSigViewMode = setViewMode;
    viewPills.forEach((p) => p.addEventListener('click', () => setViewMode(p.getAttribute('data-sig-view'))));

    const quick3dBtn = document.getElementById('sigQuick3dBtn');
    if (quick3dBtn) quick3dBtn.addEventListener('click', () => setViewMode('3d'));

    // 4. Preview Toolbar Zoom, Reset & Fullscreen (3D-aware + 2D Flat)
    let previewScale = 1.0;
    const previewImg = document.getElementById('aigActivePreviewImg');
    function is3dVisible() {
      const card3d = document.getElementById('aig3dCard');
      return Boolean(card3d && getComputedStyle(card3d).display !== 'none');
    }
    function applyPreviewZoom() {
      if (previewImg) {
        previewImg.style.transform = `scale(${previewScale})`;
        previewImg.style.transformOrigin = 'center center';
        previewImg.style.transition = 'transform 0.15s ease';
      }
    }
    document.getElementById('sigZoomInBtn')?.addEventListener('click', () => {
      if (is3dVisible() && typeof window._aig3dZoomBy === 'function') {
        window._aig3dZoomBy(0.85);
        return;
      }
      previewScale = Math.min(2.5, +(previewScale + 0.2).toFixed(2));
      applyPreviewZoom();
    });
    document.getElementById('sigZoomOutBtn')?.addEventListener('click', () => {
      if (is3dVisible() && typeof window._aig3dZoomBy === 'function') {
        window._aig3dZoomBy(1.18);
        return;
      }
      previewScale = Math.max(0.6, +(previewScale - 0.2).toFixed(2));
      applyPreviewZoom();
    });
    document.getElementById('sigResetViewBtn')?.addEventListener('click', () => {
      if (is3dVisible() && typeof window._aig3dResetView === 'function') {
        window._aig3dResetView();
        return;
      }
      previewScale = 1.0;
      applyPreviewZoom();
      setViewMode('flat');
    });
    document.getElementById('sigFullscreenBtn')?.addEventListener('click', () => {
      if (is3dVisible() && typeof window._aig3dToggleFullscreen === 'function') {
        window._aig3dToggleFullscreen();
        return;
      }
      if (previewImg && previewImg.src) previewImg.click();
    });

    // 5. Export DPI Pixel Readout
    const wInput = document.getElementById('aigWidthInput');
    const hInput = document.getElementById('aigHeightInput');
    const uSelect = document.getElementById('aigUnitSelect');
    const dpiSelect = document.getElementById('orbitDpiSelect');
    const pxReadout = document.getElementById('orbitPrintPxReadout');
    function updatePrintPx() {
      if (!wInput || !hInput || !uSelect || !dpiSelect || !pxReadout) return;
      const w = parseFloat(wInput.value) || 0;
      const h = parseFloat(hInput.value) || 0;
      const unit = uSelect.value || 'mm';
      const dpi = parseInt(dpiSelect.value || '300', 10) || 300;
      const mmFactor = unit === 'cm' ? 10 : (unit === 'in' ? 25.4 : 1);
      const pxW = unit === 'px' ? Math.round(w) : Math.round((w * mmFactor) / 25.4 * dpi);
      const pxH = unit === 'px' ? Math.round(h) : Math.round((h * mmFactor) / 25.4 * dpi);
      pxReadout.textContent = `${pxW.toLocaleString()} × ${pxH.toLocaleString()} px`;
    }
    window._aigUpdatePrintPx = updatePrintPx;
    [wInput, hInput, uSelect, dpiSelect].forEach((el) => {
      if (el) {
        el.addEventListener('input', updatePrintPx);
        el.addEventListener('change', updatePrintPx);
      }
    });
    updatePrintPx();

    // 6. Real Packaging Capacity Calculator (weight / bulk_density / (1 - headspace))
    const cwInput = document.getElementById('sigCalcWeightG');
    const cdInput = document.getElementById('sigCalcDensity');
    const chInput = document.getElementById('sigCalcHeadspace');
    const cReadout = document.getElementById('sigCalcReadout');
    function updateCapacityCalc() {
      if (!cwInput || !cdInput || !chInput || !cReadout) return;
      const g = Math.max(1, parseFloat(cwInput.value) || 0);
      const d = Math.max(0.05, parseFloat(cdInput.value) || 0.45);
      const hs = Math.min(0.65, Math.max(0, (parseFloat(chInput.value) || 0) / 100));
      const powderMl = g / d;
      const minCapMl = powderMl / Math.max(0.1, 1 - hs);
      cReadout.textContent = `${Math.round(minCapMl).toLocaleString()} ml (Powder ${Math.round(powderMl).toLocaleString()} ml)`;
    }
    [cwInput, cdInput, chInput].forEach((el) => {
      if (el) {
        el.addEventListener('input', updateCapacityCalc);
        el.addEventListener('change', updateCapacityCalc);
      }
    });
    updateCapacityCalc();
    if (window.lucide) window.lucide.createIcons();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSignatureCreativeStudio);
  } else {
    initSignatureCreativeStudio();
  }
})();
