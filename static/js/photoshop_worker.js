// Single-use worker. Only decoded pixels and placement return to Studio.
'use strict';
importScripts('/static/js/vendor/ag-psd-34.2.9.min.js');
agPsd.initializeCanvas((w, h) => new OffscreenCanvas(w, h));

function checkSize(w, h) {
  if (!w || !h || w > 8192 || h > 8192 || w * h > 16000000) {
    throw Error('Use desktop Photoshop and export a smaller PNG copy (up to 16 MP and 8192 px per side).');
  }
}

async function preview(file, separate) {
  if (file.size > 64 * 1024 * 1024) throw Error('Over 64 MiB. Open in desktop Photoshop and export a smaller PNG copy.');
  const header = new DataView(await file.slice(0, 26).arrayBuffer());
  if (header.byteLength < 26) throw Error('Incomplete image header.');
  const kind = header.getUint32(0);
  if (kind === 0x89504e47 && header.getUint32(4) === 0x0d0a1a0a &&
      header.getUint32(8) === 13 && header.getUint32(12) === 0x49484452) {
    checkSize(header.getUint32(16), header.getUint32(20));
    const bitmap = await createImageBitmap(file);
    const c = new OffscreenCanvas(bitmap.width, bitmap.height);
    c.getContext('2d').drawImage(bitmap, 0, 0);
    bitmap.close();
    return { blob: await c.convertToBlob() };
  }
  if (kind !== 0x38425053 || ![1, 2].includes(header.getUint16(4))) throw Error('Choose a PSD, PSB or PNG.');
  const w = header.getUint32(18), h = header.getUint32(14);
  checkSize(w, h);
  if (header.getUint16(22) !== 8 || header.getUint16(24) !== 3 || ![3, 4].includes(header.getUint16(12))) {
    throw Error('For this color mode or bit depth, export an 8-bit RGB PNG copy from Photoshop.');
  }
  const doc = agPsd.readPsd(await file.arrayBuffer(), {
    skipLayerImageData: !separate, skipLinkedFilesData: true, skipThumbnail: true,
    imageResourcesWhitelist: [], totalMemoryLimit: 128 * 1024 * 1024
  });
  if (!doc.canvas || doc.canvas.width !== w || doc.canvas.height !== h) throw Error('No compatible composite. Export a PNG copy.');
  if (!separate) return { blob: await doc.canvas.convertToBlob() };
  const layers = (doc.children || []).filter(l => !l.hidden);
  const unsupported = 'This file needs merged import. Uncheck separate layers or open the original in Photoshop.';
  if (!layers.length || layers.length > 80 || layers.some(l =>
    !l.canvas || l.children || l.mask || l.realMask || l.vectorMask || l.placedLayer ||
    l.adjustment || l.effects || l.clipping || l.text || (l.blendMode && l.blendMode !== 'normal') ||
    l.canvas.width > 8192 || l.canvas.height > 8192 ||
    l.left < 0 || l.top < 0 || l.left + l.canvas.width > w || l.top + l.canvas.height > h
  )) throw Error(unsupported);
  const check = new OffscreenCanvas(w, h).getContext('2d');
  const items = [];
  let area = 0;
  for (const layer of layers) {
    area += layer.canvas.width * layer.canvas.height;
    if (area > 16000000) throw Error(unsupported);
    check.globalAlpha = layer.opacity ?? 1;
    check.drawImage(layer.canvas, layer.left, layer.top);
    items.push({ blob: await layer.canvas.convertToBlob(), x: layer.left, y: layer.top, opacity: check.globalAlpha });
  }
  // Compare strips to avoid retaining two extra full-size pixel buffers.
  for (let y = 0; y < h; y += 128) {
    const rows = Math.min(128, h - y);
    const actual = check.getImageData(0, y, w, rows).data;
    const wanted = doc.canvas.getContext('2d').getImageData(0, y, w, rows).data;
    for (let i = 0; i < actual.length; i++) {
      if (Math.abs(actual[i] - wanted[i]) > 2) throw Error(unsupported);
    }
  }
  return { items, width: w, height: h };
}

self.onmessage = async ({ data }) => {
  try {
    if (data.file) {
      self.postMessage(await preview(data.file, data.separate));
      return;
    }
    const { width, height, layers, types = [], dpi } = data;
    checkSize(width, height);
    const merged = new OffscreenCanvas(width, height);
    const ctx = merged.getContext('2d');
    const children = layers.map(({ name, bitmap }) => {
      const canvas = new OffscreenCanvas(width, height);
      canvas.getContext('2d').drawImage(bitmap, 0, 0);
      ctx.drawImage(bitmap, 0, 0);
      bitmap.close();
      return { name, canvas };
    });
    // Keep the original pixel composite intact until a designer reviews each draft.
    for (const t of types) {
      const fontSize = Math.max(4, t.height * 0.8);
      const [r, g, b] = t.color.slice(1).match(/../g).map(v => parseInt(v, 16));
      children.push({
        name: 'Draft • ' + t.text.slice(0, 60), hidden: true,
        text: {
          text: t.text, transform: [1, 0, 0, 1, t.x, t.y + fontSize],
          style: { font: {name: t.bold ? 'Arial-BoldMT' : 'ArialMT'}, fontSize, fillColor: {r, g, b} }
        }
      });
    }
    const imageResources = Number.isFinite(dpi) && dpi > 0 && dpi <= 1200 ? {resolutionInfo: {
      horizontalResolution: dpi, horizontalResolutionUnit: 'PPI', widthUnit: 'Inches',
      verticalResolution: dpi, verticalResolutionUnit: 'PPI', heightUnit: 'Inches'
    }} : undefined;
    const bytes = agPsd.writePsd({ width, height, canvas: merged, children, imageResources },
      { trimImageData: true, noBackground: true, invalidateTextLayers: types.length > 0 });
    self.postMessage({ blob: new Blob([bytes], { type: 'image/vnd.adobe.photoshop' }) });
  } catch (e) {
    self.postMessage({ error: e.message || 'Photoshop conversion failed.' });
  }
};
