/* global canvaCanvas, isHistoryLocked, fabric, readStudioRaster, getCleanCanvasDataURL,
          openImageAsFullLabel, runDetectionOnlyOcr, switchMainView, switchStudioDrawer */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const panel = $('viewPhotoStudio'), stage = $('photoStage'), canvas = $('photoCanvas');
  const sliders = [...panel.querySelectorAll('[data-setting]')];
  const active = () => panel.classList.contains('active');
  let image, initial, edits = [], index = -1, original = false, zoom = 0, requestId = 0, busy = false;
  let filename = '', pendingFrame, dirty = false, transferring = false;
  const state = () => edits[index];
  function status(message, error = false) {
    $('photoStatus').textContent = message;
    $('photoStatus').dataset.error = String(error);
  }
  function controls() {
    for (const b of panel.querySelectorAll('[data-loaded]')) b.disabled = busy || !image || (original && !['photoCompare','photoMore','photoLess','photoFit'].includes(b.id));
    $('photoUndo').disabled = original || busy || index <= 0;
    $('photoRedo').disabled = original || busy || index + 1 >= edits.length;
    $('photoReset').disabled = original || busy || !image || JSON.stringify(state()) === JSON.stringify(initial);
    $('photoCompare').setAttribute('aria-pressed', String(original));
    $('photoCompare').textContent = original ? 'Show edits' : 'Original';
    $('photoCurrent').disabled = busy;
    $('photoWelcome').hidden = !!image;
    canvas.hidden = !image;
  }
  function fit() {
    if (!image || !active() || !stage.clientWidth) return;
    const gap = parseFloat(getComputedStyle(stage).paddingLeft) * 2;
    const ratio = Math.max(.001, Math.min((stage.clientWidth-gap)/canvas.width, (stage.clientHeight-gap)/canvas.height));
    const scale = zoom || ratio;
    canvas.style.width = canvas.width * scale + 'px';
    canvas.style.height = canvas.height * scale + 'px';
    $('photoFit').textContent = zoom ? Math.round(100*scale)+'% · Fit' : 'Fit';
  }
  function paint(s) {
    const sideways = s.turn % 2;
    const width = sideways ? s.h : s.w, height = sideways ? s.w : s.h;
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0,0,width,height);
    ctx.save();
    ctx.translate(width/2,height/2);
    ctx.scale(s.flip ? -1 : 1, 1);
    ctx.rotate(s.turn * Math.PI/2);
    ctx.filter = 'brightness(' + (100+s.brightness) + '%) contrast(' + (100+s.contrast) + '%) saturate(' + (100+s.saturation) + '%)';
    ctx.drawImage(image, Math.floor((image.naturalWidth-s.w)/2), Math.floor((image.naturalHeight-s.h)/2),s.w,s.h,-s.w/2,-s.h/2,s.w,s.h);
    ctx.restore();
    $('photoSize').textContent = width + ' × ' + height + ' px';
    fit();
  }
  function render() {
    cancelAnimationFrame(pendingFrame);
    controls();
    if (!image) return;
    const s = original ? initial : state();
    sliders.forEach(node => {
      node.value = s[node.dataset.setting];
      node.previousElementSibling.value = node.value;
    });
    paint(s);
  }
  function edit(change) {
    if (busy || original || !image) return;
    const next = {...state(), ...change};
    if (JSON.stringify(next) === JSON.stringify(state())) return;
    edits.splice(index+1);
    edits.push(next);
    if (edits.length > 50) edits.shift();
    index = edits.length-1;
    dirty = true;
    status('Editing a copy. Download to keep your changes.');
    render();
  }
  sliders.forEach(node => {
    node.oninput = () => {
      node.previousElementSibling.value = node.value;
      cancelAnimationFrame(pendingFrame);
      pendingFrame = requestAnimationFrame(() => paint({...state(), [node.dataset.setting]: +node.value}));
    };
    node.onchange = () => edit({[node.dataset.setting]: +node.value});
  });
  $('photoReset').onclick = () => edit(initial);
  $('photoCompare').onclick = () => { original = !original; render(); };
  $('photoRotate').onclick = () => edit({turn:(state().turn + (state().flip ? 3 : 1)) % 4});
  $('photoFlip').onclick = () => edit({flip:!state().flip});
  $('photoCrop').onclick = () => {
    const {w,h,turn} = state();
    const choice = +$('photoRatio').value, ratio = turn%2 ? 1/choice : choice;
    edit({w:Math.max(1, Math.min(w, Math.round(h*ratio))),h:Math.max(1, Math.min(h, Math.round(w/ratio)))});
  };
  $('photoUndo').onclick = () => { index--; dirty = true; render(); };
  $('photoRedo').onclick = () => { index++; dirty = true; render(); };
  $('photoFit').onclick = () => { zoom = 0; fit(); };
  function changeScale(factor) {
    const start = canvas.getBoundingClientRect().width / canvas.width;
    zoom = Math.min(Math.max(8, start),Math.max(.01,start*factor));
    fit();
    stage.scrollLeft = (stage.scrollWidth-stage.clientWidth)/2;
    stage.scrollTop = (stage.scrollHeight-stage.clientHeight)/2;
  }
  $('photoMore').onclick = () => changeScale(1.25);
  $('photoLess').onclick = () => changeScale(.8);
  new ResizeObserver(fit).observe(stage);

  function psPreview(file) {
    return new Promise((resolve, reject) => {
      const worker = new Worker('/static/js/photoshop_worker.js?v=3');
      const timer = setTimeout(() => finish(null,'Photoshop preview timed out.'),45000);
      function finish(blob, error) {
        clearTimeout(timer);
        worker.terminate();
        if (!blob) reject(Error(error || 'This Photoshop file needs a saved RGB composite.'));
        else resolve(blob);
      }
      worker.onerror = () => finish(null,'Photoshop preview unavailable. Try a PNG copy.');
      worker.onmessage = ({data}) => finish(data.blob,data.error);
      worker.postMessage({file,separate:false});
    });
  }
  function checkStudio() {
    if (!canvaCanvas || isHistoryLocked || canvaCanvas.getObjects().some(o => o.isEditing || o.isTempInlineEdit || o.isTempInlineMask))
      throw Error('Finish the current Design Studio edit first.');
  }
  async function load(file) {
    if (dirty && !confirm('Replace your unsaved photo edits? Download first to keep them.')) return;
    const id = ++requestId;
    busy = true;
    controls();
    status('Opening image…');
    let blobUrl;
    try {
      const candidate = new Image();
      const psd = file && /\.ps[db]$/i.test(file.name);
      if (!file) {
        checkStudio();
        candidate.src = getCleanCanvasDataURL(1);
      } else {
        if (!file.size || file.size > 64*1024*1024) throw Error('Choose a non-empty image up to 64 MB.');
        if (psd) {
          blobUrl = URL.createObjectURL(await psPreview(file));
          candidate.src = blobUrl;
        } else {
          if (!/\.(png|jpe?g|webp|avif|bmp|gif|tiff?|heif|heic)$/i.test(file.name)) throw Error('Choose a supported raster image or Photoshop file.');
          candidate.src = (await readStudioRaster(file)).url;
        }
      }
      await candidate.decode();
      if (id !== requestId) return;
      const w = candidate.naturalWidth, h = candidate.naturalHeight;
      if (!w || !h || w*h > 32000000 || Math.max(w,h) > 16384) throw Error('Choose a smaller copy up to 32 MP and 16,384 px per side.');
      image = candidate;
      filename = file?.name || 'Current design.png';
      $('photoFileName').textContent = filename;
      initial = {w,h,turn:0,flip:false,brightness:0,contrast:0,saturation:0};
      edits = [initial];
      index = zoom = 0;
      original = dirty = false;
      status(psd ? 'Merged preview. The original Photoshop layers stay in the source file.' : 'Your original file stays unchanged.');
      render();
    } catch (e) {
      if (id === requestId) status(e.message || 'Image unavailable. Try another file.',true);
    } finally {
      if (blobUrl) URL.revokeObjectURL(blobUrl);
      if (id === requestId) { busy = false; controls(); }
    }
  }
  $('photoOpen').onclick = $('photoPick').onclick = () => $('photoFile').click();
  $('photoCurrent').onclick = () => load(null);
  $('photoFile').onchange = e => {
    const file = e.target.files[0];
    e.target.value = '';
    if (file) load(file);
  };
  stage.ondragover = e => { e.preventDefault(); stage.classList.add('ph-drop'); };
  stage.ondragleave = () => stage.classList.remove('ph-drop');
  stage.ondrop = e => {
    e.preventDefault();
    e.stopPropagation();
    stage.classList.remove('ph-drop');
    if (e.dataTransfer.files.length) load(e.dataTransfer.files[0]);
  };
  const outputName = () => filename.replace(/\.[^.]+$/, '').slice(0,100) + '-edited.png';
  const png = () => new Promise((resolve,reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(Error('PNG export failed. Try a smaller copy.')),'image/png'));
  $('photoPng').onclick = async () => {
    const source = image, revision = state(), name = outputName();
    try {
      const url = URL.createObjectURL(await png());
      const link = document.createElement('a');
      link.download = name;
      link.href = url;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url),60000);
      if (source === image && state() === revision) { dirty = false; status('PNG download started.'); }
    } catch (e) { status(e.message,true); }
  };
  async function transfer(ocr) {
    if (transferring) return;
    transferring = true;
    try {
      checkStudio();
      const doc = canvaCanvas._activeDocId, revision = state(), id = requestId;
      if (ocr && canvaCanvas.getObjects().length && !confirm('Start a new label for OCR? This replaces the open canvas. Save unsaved Design Studio work first.')) return;
      const file = new File([await png()], outputName(), {type:'image/png'});
      const url = (await readStudioRaster(file)).url;
      const layer = new Image();
      layer.src = url;
      await layer.decode();
      if (!active() || id !== requestId || state() !== revision || original || canvaCanvas._activeDocId !== doc) return;
      checkStudio();
      if (ocr) {
        switchMainView('studio');
        switchStudioDrawer('smartedit');
        openImageAsFullLabel(url,file.name,{skipConfirm:true,newPhotoDocument:true,
          onLoaded:() => runDetectionOnlyOcr(file,file.name)});
      } else {
        const scale = Math.min(1,canvaCanvas._logicalWidth/layer.naturalWidth,canvaCanvas._logicalHeight/layer.naturalHeight);
        const item = new fabric.Image(layer,{name:file.name,assetType:'sticker',left:canvaCanvas._logicalWidth/2,top:canvaCanvas._logicalHeight/2,
          originX:'center',originY:'center',scaleX:scale,scaleY:scale});
        canvaCanvas.add(item);
        canvaCanvas.setActiveObject(item);
        switchMainView('studio');
        canvaCanvas.requestRenderAll();
      }
    } catch (e) { status(e.message,true); }
    finally { transferring = false; }
  }
  $('photoOcr').onclick = () => transfer(true);
  $('photoLayer').onclick = () => transfer(false);
  $('photoPs').onclick = () => { switchMainView('studio'); $('psStart').click(); };
  window.addEventListener('keydown', e => {
    if (!active() || e.defaultPrevented || e.isComposing || !(e.ctrlKey || e.metaKey)) return;
    const key = e.key.toLowerCase();
    const btn = key === 's' ? 'photoPng' : key === '0' ? 'photoFit' : key === 'y' || (e.shiftKey && key === 'z') ? 'photoRedo' : key === 'z' ? 'photoUndo' : null;
    if (btn) { e.preventDefault(); if (!e.repeat) $(btn).click(); }
  });
  window.addEventListener('beforeunload', event => {
    if (dirty) { event.preventDefault(); event.returnValue = ''; }
  });
  window.openPhotoWorkspace = async () => {
    render();
    if (window.WORKSPACE_MODE === 'customer' || !$('psStart')) return;
    try {
      const r = await fetch('/api/photoshop/status',{cache:'no-store'});
      $('photoPs').hidden = !(r.ok && (await r.json()).available);
    } catch { $('photoPs').hidden = true; }
  };
  controls();
})();
