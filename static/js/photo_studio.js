/* global canvaCanvas, isHistoryLocked, fabric, readStudioRaster, getCleanCanvasDataURL,
          openImageAsFullLabel, runDetectionOnlyOcr, switchMainView, switchStudioDrawer */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const panel = $('viewPhotoStudio'), stage = $('photoStage'), canvas = $('photoCanvas');
  if(!panel||!stage||!canvas){console.error('Photo workspace markup missing');return;}
  const sliders = [...panel.querySelectorAll('[data-setting]')];
  const active = () => panel.classList.contains('active');
  const frame = $('photoNativeFrame'), origin = window.location.origin;
  const MAX_BYTES = 64 * 1024 * 1024, MAX_PIXELS = 16000000;
  let mode = 'native', nativeReady = false, nativeDirty = false, nativeOutput = null;
  let nativeOpening = false, nativeReceiving = false, nativeTimer, openTimer, openId = 0;
  const basicActive = () => active() && mode === 'basic';
  const nativeStatus = (message, error = false) => {
    $('photoNativeStatus').textContent = message;
    $('photoNativeStatus').dataset.error = String(error);
  };
  const postNative = data => frame.contentWindow?.postMessage(data, origin);
  function nativeControls() {
    for (const id of ['photoNativeCurrent','photoNativeOpen','photoNativeSave']) $(id).disabled = !nativeReady || nativeOpening || nativeReceiving;
    $('photoNativeRetry').hidden = nativeReady;
    for (const id of ['photoNativeLayer','photoNativeOcr','photoNativeProject','photoNativeNewLabel']) {
      $(id).disabled = !nativeOutput || nativeReceiving;
    }
  }
  function mountNative() {
    if (frame.getAttribute('src')) return;
    frame.src = frame.dataset.src;
    nativeStatus('Loading native editor…');
    nativeTimer = setTimeout(() => {
      if (!nativeReady) { nativeStatus('Native editor did not respond. Use Retry, Basic editor, or Open editor directly.',true); $('photoNativeRetry').hidden = false; }
    },15000);
  }
  $('photoNativeRetry').onclick = () => {
    if (nativeDirty && !confirm('Restart editor and discard unsaved changes?')) return;
    clearTimeout(nativeTimer); clearTimeout(openTimer); nativeReady = nativeOpening = nativeDirty = false;
    nativeOutput = null; nativeControls(); frame.removeAttribute('src'); mountNative();
  };
  frame.addEventListener('load', () => postNative({type:'gomzi-photo:hello'}));
  function setMode(next) {
    mode = next;
    $('photoNative').hidden = next !== 'native';
    $('photoBasic').hidden = next !== 'basic';
    $('photoNativeMode').setAttribute('aria-pressed',String(next === 'native'));
    $('photoBasicMode').setAttribute('aria-pressed',String(next === 'basic'));
    if (next === 'native' && active()) mountNative();
    if (next === 'basic') render();
  }
  $('photoNativeMode').onclick = () => setMode('native');
  $('photoBasicMode').onclick = () => setMode('basic');
  $('photoExternal').onclick = () => {
    if (confirm('Open the external Photopea site in a new tab? No GOMZI artwork is sent automatically.')) {
      window.open('https://www.photopea.com/','_blank','noopener,noreferrer');
    }
  };
  function validDimensions(w,h) {
    return Number.isInteger(w) && Number.isInteger(h) && w > 0 && h > 0 &&
      w <= 8192 && h <= 8192 && w*h <= MAX_PIXELS;
  }
  const safeName = name => String(name || 'Photo').replace(/[^\p{L}\p{N} ._-]/gu,'_').slice(0,100) || 'Photo';
  function validBlob(blob,type) {
    return blob instanceof Blob && blob.type === type && blob.size > 0 && blob.size <= MAX_BYTES;
  }
  function openNative(file,name) {
    if (!nativeReady || nativeOpening) return;
    nativeOpening = true;
    const id = ++openId;
    nativeControls();
    nativeStatus('Opening ' + name + '…');
    postNative({type:'gomzi-photo:open',file,name,id,dpi:Number($('photoNativeDpi').value)});
    openTimer = setTimeout(() => {
      if (nativeOpening && openId === id) {
        nativeOpening = false; nativeControls();
        nativeStatus('The editor did not confirm opening the file. Retry if needed.',true);
      }
    },90000);
  }
  $('photoNativeOpen').onclick = () => $('photoNativeFile').click();
  $('photoNativeFile').onchange = e => {
    const f = e.target.files[0]; e.target.value = '';
    if (f) openNative(f,f.name);
  };
  $('photoNativeSave').onclick = () => {
    nativeStatus('Requesting snapshot. Choose a destination when it is ready.');
    postNative({type:'gomzi-photo:request-save'});
  };
  $('photoNativeCurrent').onclick = () => {
    try {
      checkStudio();
      const file = getCleanCanvasDataURL(1);
      if (typeof file !== 'string' || !file.startsWith('data:image/png;base64,') || file.length > MAX_BYTES * 1.4)
        throw Error('The current design exceeds the native editor limits.');
      openNative(file,'Current design.png');
    } catch(e) { nativeStatus(e.message,true); }
  };
  async function acceptNative(data) {
    if (nativeReceiving) return;
    nativeReceiving = true;
    nativeControls();
    let url;
    try {
      if (!validDimensions(data.width,data.height) || !validBlob(data.png,'image/png') ||
          !validBlob(data.project,'application/json')) throw Error('Invalid or oversized snapshot.');
      const header = new Uint8Array(await data.png.slice(0,24).arrayBuffer());
      if (header.length !== 24 || ![137,80,78,71,13,10,26,10].every((v,i)=>header[i]===v) ||
          new DataView(header.buffer).getUint32(16)!==data.width || new DataView(header.buffer).getUint32(20)!==data.height)
        throw Error('Snapshot PNG header does not match the document.');
      const project = JSON.parse(await data.project.text());
      if (project.gomzi !== 1 || project.w !== data.width || project.h !== data.height ||
          !Array.isArray(project.layers) || project.layers.length > 150) throw Error('Snapshot project does not match the document.');
      const img = new Image();
      url = URL.createObjectURL(data.png);
      img.src = url;
      await img.decode();
      if (img.naturalWidth !== data.width || img.naturalHeight !== data.height) throw Error('Snapshot size mismatch.');
      nativeOutput = {png:data.png, project:data.project, name:safeName(data.name),width:data.width,height:data.height,dpi:data.dpi};
      const message = 'Snapshot ready: ' + nativeOutput.name + ' · ' + data.width + ' × ' + data.height +
        ' px. Download the editable copy or send to Design Studio.';
      nativeStatus(message);
      postNative({type:'gomzi-photo:saved',message:'Snapshot received. Download the editable project to keep it.'});
    } catch(e) {
      nativeStatus(e.message || 'Snapshot rejected.',true);
      postNative({type:'gomzi-photo:error',message:'Snapshot rejected. Your native document is unchanged.'});
    } finally {
      if(url) URL.revokeObjectURL(url);
      nativeReceiving = false;
      nativeControls();
    }
  }
  window.addEventListener('message', event => {
    if (event.origin !== origin || event.source !== frame.contentWindow || !event.data ||
        typeof event.data.type !== 'string') return;
    const data = event.data;
    switch(data.type) {
      case 'gomzi-photo:ready':
        if (nativeReady) break;
        nativeReady = true;
        clearTimeout(nativeTimer);
        postNative({type:'gomzi-photo:hello'});
        nativeStatus('Native editor ready. Send a snapshot to use Design Studio tools.');
        nativeControls();
        break;
      case 'gomzi-photo:dirty': nativeDirty = data.dirty === true; break;
      case 'gomzi-photo:opened':
      case 'gomzi-photo:open-error':
        if (data.id != null && data.id !== openId) break;
        clearTimeout(openTimer);
        nativeOpening = false;
        if (data.type === 'gomzi-photo:opened') nativeOutput = null;
        nativeControls();
        if (data.type === 'gomzi-photo:open-error') nativeStatus(data.message || 'File could not be opened.',true);
        else nativeStatus(data.name === 'Current design' ? 'Current design opened as a copy.' :
          (data.name || 'File') + ' · ' + data.width + ' × ' + data.height + ' px · ' + data.layers + ' layers' +
          (data.importNote ? ' · ' + data.importNote : '') + (data.psdImport ? (data.psdImport.changed ? ' · saved composite differs' : ' · exact PSD pixel match') : ''));
        break;
      case 'gomzi-photo:operation-error': nativeStatus(data.message || 'Operation failed.',true); break;
      case 'gomzi-photo:edit-source':
        if (nativeReady && data.file instanceof Blob && data.file.size && data.file.size<=MAX_BYTES &&
            /\.(pdf|ai|cdr)$/i.test(data.name) && confirm('Open original source in Design Studio? Save existing Design Studio work first.')) {
          const source = new File([data.file],data.name);
          switchMainView('studio');
          if (/\.cdr$/i.test(source.name)) {
            const input = $('universalDesignFileInput'), dt = new DataTransfer();
            dt.items.add(source); input.files = dt.files; input.dispatchEvent(new Event('change',{bubbles:true}));
          } else void processUniversalDesignFile(source);
        }
        break;
      case 'gomzi-photo:save': if (nativeReady) void acceptNative(data); break;
      case 'gomzi-photo:close': if (active()) setMode('basic'); break;
    }
  });
  $('photoNativeProject').onclick = () => {
    if (!nativeOutput) return;
    const url = URL.createObjectURL(nativeOutput.project), a = document.createElement('a');
    a.href = url; a.download = nativeOutput.name + '.gomzi'; a.click();
    setTimeout(() => URL.revokeObjectURL(url),60000);
  };
  $('photoNativeLayer').onclick = () => transfer(false,true);
  $('photoNativeOcr').onclick = () => transfer(true,true);
  $('photoNativeNewLabel').onclick = () => transfer(false,true,true);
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
    if (!image || !basicActive() || !stage.clientWidth) return;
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
  async function transfer(ocr, native = false, fullLabel = false) {
    if (transferring || (native && (!nativeOutput || nativeReceiving))) return;
    transferring = true;
    try {
      checkStudio();
      const doc = canvaCanvas._activeDocId, revision = state(), id = requestId, snapshot = native ? nativeOutput : null;
      if ((ocr || fullLabel) && canvaCanvas.getObjects().length && !confirm('Start a new label? This replaces the open canvas. Save unsaved Design Studio work first.')) return;
      const file = new File([native ? snapshot.png : await png()], native ? snapshot.name + '-native.png' : outputName(), {type:'image/png'});
      const url = (await readStudioRaster(file)).url;
      const layer = new Image();
      layer.src = url;
      await layer.decode();
      if (!active() || (native ? nativeOutput !== snapshot : (id !== requestId || state() !== revision || original)) || canvaCanvas._activeDocId !== doc) return;
      checkStudio();
      if (ocr || fullLabel) {
        switchMainView('studio');
        if(ocr) switchStudioDrawer('smartedit');
        openImageAsFullLabel(url,file.name,{skipConfirm:true,newPhotoDocument:true,preservePhotoPixels:true,sourceRender:native?{width:snapshot.width,height:snapshot.height,dpi:snapshot.dpi}:undefined,
          onLoaded:() => { if(ocr) runDetectionOnlyOcr(file,file.name); }});
      } else {
        const scale = Math.min(1,canvaCanvas._logicalWidth/layer.naturalWidth,canvaCanvas._logicalHeight/layer.naturalHeight);
        const item = new fabric.Image(layer,{name:file.name,assetType:'sticker',left:canvaCanvas._logicalWidth/2,top:canvaCanvas._logicalHeight/2,
          originX:'center',originY:'center',scaleX:scale,scaleY:scale});
        canvaCanvas.add(item);
        canvaCanvas.setActiveObject(item);
        switchMainView('studio');
        canvaCanvas.requestRenderAll();
      }
    } catch (e) { (native ? nativeStatus : status)(e.message,true); }
    finally { transferring = false; }
  }
  $('photoOcr').onclick = () => transfer(true);
  $('photoLayer').onclick = () => transfer(false);
  $('photoPs').onclick = () => { switchMainView('studio'); $('psStart').click(); };
  window.addEventListener('keydown', e => {
    if (!basicActive() || e.defaultPrevented || e.isComposing || !(e.ctrlKey || e.metaKey)) return;
    const key = e.key.toLowerCase();
    const btn = key === 's' ? 'photoPng' : key === '0' ? 'photoFit' : key === 'y' || (e.shiftKey && key === 'z') ? 'photoRedo' : key === 'z' ? 'photoUndo' : null;
    if (btn) { e.preventDefault(); if (!e.repeat) $(btn).click(); }
  });
  window.addEventListener('beforeunload', event => {
    if (dirty || nativeDirty) { event.preventDefault(); event.returnValue = ''; }
  });
  window.openPhotoWorkspace = async () => {
    setMode(mode);
    render();
    if (window.WORKSPACE_MODE === 'customer' || !$('psStart')) return;
    try {
      const r = await fetch('/api/photoshop/status',{cache:'no-store'});
      $('photoPs').hidden = !(r.ok && (await r.json()).available);
    } catch { $('photoPs').hidden = true; }
  };
  controls();
})();
