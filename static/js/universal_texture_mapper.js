/**
 * GOMZI BOB PRO — Universal Packaging Texture Mapping & Fit Engine
 * Handles Jar, Bottle, Sachet, Pouch, and Box artwork placement with:
 *   - 6 Fit Modes: smart_auto, contain, cover, full_bleed, dieline, manual
 *   - Edge-sampled substrate background matching (eliminates grey bottom/side gaps)
 *   - Zero text cropping (safety-expanded hero bounds & untrimmed portrait/square front art)
 *   - Independent Front & Back artwork support
 *   - Printable Area / Safe Area / Dieline visual guides
 */
(function (global) {
  'use strict';

  function sampleEdgeColors(img) {
    const sw = img.naturalWidth || img.width || 512;
    const sh = img.naturalHeight || img.height || 512;
    const c = document.createElement('canvas');
    c.width = 64;
    c.height = 64;
    const ctx = c.getContext('2d');
    ctx.drawImage(img, 0, 0, 64, 64);
    let data;
    try {
      data = ctx.getImageData(0, 0, 64, 64).data;
    } catch (_) {
      return { topHex: '#FFFFFF', botHex: '#FFFFFF', edgeHex: '#FFFFFF' };
    }
    const avgRow = (y) => {
      let r = 0, g = 0, b = 0, n = 0;
      for (let x = 2; x < 62; x++) {
        const i = (y * 64 + x) * 4;
        if (data[i + 3] < 20) continue;
        r += data[i]; g += data[i + 1]; b += data[i + 2]; n++;
      }
      if (!n) return '#FFFFFF';
      const toH = (v) => Math.max(0, Math.min(255, Math.round(v / n))).toString(16).padStart(2, '0');
      return `#${toH(r)}${toH(g)}${toH(b)}`;
    };
    const topHex = avgRow(1);
    const botHex = avgRow(62);
    return { topHex, botHex, edgeHex: botHex || topHex || '#FFFFFF' };
  }

  function drawFittedPanel(ctx, tw, th, img, sx, sy, sw, sh, opts) {
    const fitMode = String(opts?.fitMode || 'smart_auto').toLowerCase();
    const tr = opts?.transform || {};
    const topHex = opts?.bgTop || '#FFFFFF';
    const botHex = opts?.bgBot || '#FFFFFF';

    // Seamless edge-matched substrate background (never generic grey!)
    const grad = ctx.createLinearGradient(0, 0, 0, th);
    grad.addColorStop(0, topHex);
    grad.addColorStop(0.5, opts?.bgMid || topHex);
    grad.addColorStop(1, botHex);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, tw, th);

    const padX = fitMode === 'full_bleed' || fitMode === 'cover' ? 0.0 : (opts?.sidePadFrac ?? 0.01);
    const padT = fitMode === 'full_bleed' || fitMode === 'cover' ? 0.0 : (opts?.topPad ?? 0.01);
    const padB = fitMode === 'full_bleed' || fitMode === 'cover' ? 0.0 : (opts?.botPad ?? 0.01);

    const availW = Math.max(24, tw * (1.0 - padX * 2));
    const availH = Math.max(24, th * (1.0 - padT - padB));

    let baseScaleX, baseScaleY;
    if (fitMode === 'cover' || fitMode === 'full_bleed') {
      const s = Math.max(availW / sw, availH / sh);
      baseScaleX = s; baseScaleY = s;
    } else if (fitMode === 'fit_width') {
      const s = availW / sw;
      baseScaleX = s; baseScaleY = s;
    } else if (fitMode === 'fit_height') {
      const s = availH / sh;
      baseScaleX = s; baseScaleY = s;
    } else if (fitMode === 'full_label' || fitMode === 'contain' || fitMode === 'dieline' || fitMode === 'manual') {
      // Full Label Fit: 100% of source artwork centered proportionally inside printable rect (zero crop/stretch)
      const s = Math.min(availW / sw, availH / sh);
      baseScaleX = s; baseScaleY = s;
    } else {
      // smart_auto: preserve aspect ratio without cropping
      const s = Math.min(availW / sw, availH / sh);
      baseScaleX = s; baseScaleY = s;
    }

    const userScale = Math.max(0.25, Math.min(3.0, Number(tr.scale ?? 1.0)));
    const lockAspect = tr.lockAspect !== false;
    const sxMul = lockAspect ? userScale : Math.max(0.25, Math.min(3.0, Number(tr.scaleX ?? userScale)));
    const syMul = lockAspect ? userScale : Math.max(0.25, Math.min(3.0, Number(tr.scaleY ?? userScale)));

    const dw = sw * baseScaleX * sxMul;
    const dh = sh * baseScaleY * syMul;
    const offX = Number(tr.offsetX || 0) * tw;
    const offY = Number(tr.offsetY || 0) * th;
    const rotRad = (Number(tr.rotation || 0) * Math.PI) / 180;

    const cx = tw * 0.5 + offX;
    const cy = th * padT + availH * 0.5 + offY;

    ctx.save();
    ctx.translate(cx, cy);
    if (Math.abs(rotRad) > 0.0005) ctx.rotate(rotRad);
    ctx.drawImage(img, sx, sy, sw, sh, -dw * 0.5, -dh * 0.5, dw, dh);
    ctx.restore();

    // Optional technical overlays (Printable Area / Safe Area / Dieline)
    if (opts?.showPrintableArea) {
      ctx.save();
      ctx.strokeStyle = '#22C55E';
      ctx.lineWidth = Math.max(3, Math.round(tw * 0.004));
      ctx.strokeRect(tw * padX + 2, th * padT + 2, availW - 4, availH - 4);
      ctx.restore();
    }
    if (opts?.showSafeArea) {
      ctx.save();
      ctx.setLineDash([12, 8]);
      ctx.strokeStyle = '#38BDF8';
      ctx.lineWidth = Math.max(2, Math.round(tw * 0.003));
      const mx = tw * 0.055;
      const my = th * 0.055;
      ctx.strokeRect(mx, my, tw - mx * 2, th - my * 2);
      ctx.restore();
    }
    if (opts?.showDieline) {
      ctx.save();
      ctx.setLineDash([16, 10]);
      ctx.strokeStyle = '#F59E0B';
      ctx.lineWidth = Math.max(3, Math.round(tw * 0.0035));
      ctx.strokeRect(4, 4, tw - 8, th - 8);
      ctx.restore();
    }

    // Compute mismatch telemetry for UI warning
    const artRatio = sw / Math.max(1, sh);
    const panelRatio = availW / Math.max(1, availH);
    const mismatchPct = Math.round((Math.abs(artRatio - panelRatio) / Math.max(0.01, panelRatio)) * 100);
    return { artRatio, panelRatio, mismatchPct };
  }

  function safeHeroCropBounds(img, layout, heroPanel) {
    const sw = img.naturalWidth || img.width || 1536;
    const sh = img.naturalHeight || img.height || 512;
    const baseL = heroPanel?.x0Frac ?? 0.0;
    const baseR = heroPanel?.x1Frac ?? 1.0;

    // Expand by 0.8% safety margin on each side so hero text is NEVER clipped without bleeding neighbor panels
    const x0 = Math.max(0.0, baseL - 0.008);
    const x1 = Math.min(1.0, baseR + 0.008);
    return {
      sx: Math.round(sw * x0),
      sw: Math.max(16, Math.round(sw * (x1 - x0))),
      sy: 0,
      sh,
    };
  }

  /**
   * Portrait Smart Stack for narrow vertical packages (Stick Pack / slim sachet):
   * Arranges extracted vertical bands/sections top-to-bottom without stretching,
   * filling the portrait printable surface cleanly instead of a tiny center strip.
   */
  function drawPortraitSmartStack(ctx, tw, th, img, sx, sy, sw, sh, opts) {
    const topHex = opts?.bgTop || '#FFFFFF';
    const botHex = opts?.bgBot || '#FFFFFF';
    const grad = ctx.createLinearGradient(0, 0, 0, th);
    grad.addColorStop(0, topHex);
    grad.addColorStop(0.5, opts?.bgMid || topHex);
    grad.addColorStop(1, botHex);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, tw, th);

    const padX = opts?.sidePadFrac ?? 0.03;
    const padT = opts?.topPad ?? 0.03;
    const padB = opts?.botPad ?? 0.03;
    const availW = Math.max(24, tw * (1.0 - padX * 2));
    const availH = Math.max(24, th * (1.0 - padT - padB));

    // If source is already portrait or nearly square, draw proportionally centered
    if ((sw / Math.max(1, sh)) <= (availW / Math.max(1, availH)) * 1.6) {
      const s = Math.min(availW / sw, availH / sh);
      const dw = sw * s, dh = sh * s;
      ctx.drawImage(img, sx, sy, sw, sh, (tw - dw) * 0.5, th * padT + (availH - dh) * 0.5, dw, dh);
      return { artRatio: sw / Math.max(1, sh), panelRatio: availW / Math.max(1, availH), mismatchPct: 0 };
    }

    // Split wide hero source into 2 stacked portrait bands (left/primary brand + right/product badge)
    // or center-weighted crop when single compact emblem
    const halfW = Math.max(16, Math.round(sw * 0.5));
    const gap = Math.round(availH * 0.035);
    const bandH = Math.floor((availH - gap) * 0.5);
    const s1 = Math.min(availW / halfW, bandH / sh);
    const s2 = Math.min(availW / Math.max(16, sw - halfW), bandH / sh);
    const dw1 = halfW * s1, dh1 = sh * s1;
    const dw2 = (sw - halfW) * s2, dh2 = sh * s2;
    const totalH = dh1 + gap + dh2;
    const y0 = th * padT + Math.max(0, (availH - totalH) * 0.5);

    ctx.drawImage(img, sx, sy, halfW, sh, (tw - dw1) * 0.5, y0, dw1, dh1);
    ctx.drawImage(img, sx + halfW, sy, sw - halfW, sh, (tw - dw2) * 0.5, y0 + dh1 + gap, dw2, dh2);
    return { artRatio: sw / Math.max(1, sh), panelRatio: availW / Math.max(1, availH), mismatchPct: 0 };
  }

  global.GomziUniversalMapper = {
    sampleEdgeColors,
    drawFittedPanel,
    drawPortraitSmartStack,
    safeHeroCropBounds,
  };
})(typeof window !== 'undefined' ? window : globalThis);
