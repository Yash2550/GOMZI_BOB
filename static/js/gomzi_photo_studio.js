/* GOMZI BOB PRO - Photo Studio (full Photoshop-style editor inside the app)
 * One self-contained file. It creates its own page, styles and sidebar button,
 * so it works even if an earlier Photo Studio section is empty or missing.
 * Load it AFTER studio_core.js. Editor engine: https://www.photopea.com
 */
(function () {
  'use strict';
  if (window.GomziPhotoStudio) return;

  const EDITOR_URL = '/static/photo_editor.html?v=2';
  const PHOTOPEA_ORIGIN = 'https://www.photopea.com';
  const ORIGIN = window.location.origin;
  const VIEW = 'photo-studio';
  const LOAD_TIMEOUT = 30000;

  let view, holder, frame, statusEl, cover, coverText, retryBtn, engineSel;
  let engine = 'native';     // 'native' (default) | 'photopea' (optional fallback)
  let ready = null;          // promise: editor has started
  let readyResolve = null;
  let busy = false, touched = false, docName = 'label', docId = null, pendingOpen = null;

  /* ---------- page ---------- */
  const CSS = `
  #gomziPhotoStudioView.active{display:flex;flex-direction:column;flex:1;min-width:0;width:100%;height:100%;background:#E9EDE6}
  #gomziPhotoStudioView .gps-bar{display:flex;align-items:center;gap:8px;flex:0 0 auto;padding:8px 14px;background:#fff;border-bottom:1px solid #E4E9DE;flex-wrap:wrap}
  #gomziPhotoStudioView .gps-title{font-weight:700;font-size:14px;color:#263321}
  #gomziPhotoStudioView .gps-status{font-size:12.5px;color:#5b6756;margin-right:auto;padding-left:6px}
  #gomziPhotoStudioView button{font:600 12.5px Inter,system-ui,sans-serif;color:#263321;background:#fff;border:1px solid #CFD6C4;border-radius:8px;padding:8px 12px;cursor:pointer}
  #gomziPhotoStudioView button:hover{background:#F3F7EB}
  #gomziPhotoStudioView button:focus-visible{outline:2px solid #7fa23a;outline-offset:2px}
  #gomziPhotoStudioView button:disabled{opacity:.5;cursor:default}
  #gomziPhotoStudioView .gps-main{background:#E2F3BC;border-color:#C6DE96}
  #gomziPhotoStudioView .gps-holder{position:relative;flex:1 1 auto;min-height:0}
  #gomziPhotoStudioView iframe{position:absolute;inset:0;width:100%;height:100%;border:0;display:block}
  #gomziPhotoStudioView .gps-cover{position:absolute;inset:0;display:flex;flex-direction:column;gap:14px;align-items:center;justify-content:center;background:#E9EDE6;color:#263321;font-size:14px;text-align:center;padding:24px}
  #gomziPhotoStudioView .gps-cover[hidden]{display:none}`;

  function build() {
    const st = document.createElement('style');
    st.textContent = CSS;
    document.head.appendChild(st);

    view = document.createElement('section');
    view.className = 'app-view';
    view.id = 'gomziPhotoStudioView';
    view.innerHTML = `
      <div class="gps-bar">
        <span class="gps-title">Photo Studio</span>
        <select class="gps-engine" aria-label="Editor engine" style="font:600 12px Inter,system-ui,sans-serif;color:#263321;background:#F3F7EB;border:1px solid #CFD6C4;border-radius:8px;padding:6px 8px">
          <option value="native" selected>GOMZI Photo (Default)</option>
          <option value="photopea">Photopea (Fallback)</option>
        </select>
        <span class="gps-status" role="status">Starting…</span>
        <button type="button" data-act="load">Load current label</button>
        <button type="button" data-act="open">Open image / PSD</button>
        <button type="button" data-act="save" class="gps-main">Save to Design Studio</button>
        <input type="file" hidden accept=".psd,.psb,.ai,.pdf,.svg,.tif,.tiff,.webp,image/*">
      </div>
      <div class="gps-holder">
        <div class="gps-cover"><div class="gps-cover-text">Opening the editor…</div>
        <button type="button" data-act="retry" hidden>Try again</button></div>
      </div>`;
    (document.querySelector('main.app-main') || document.body).appendChild(view);

    holder = view.querySelector('.gps-holder');
    statusEl = view.querySelector('.gps-status');
    cover = view.querySelector('.gps-cover');
    coverText = view.querySelector('.gps-cover-text');
    retryBtn = view.querySelector('[data-act="retry"]');
    engineSel = view.querySelector('.gps-engine');
    const input = view.querySelector('input[type=file]');

    engineSel.addEventListener('change', () => {
      engine = engineSel.value === 'photopea' ? 'photopea' : 'native';
      stop();
      start().then(() => { if (studioHasArtwork()) loadLabel(); }).catch(() => {});
    });

    const actions = {
      load: () => loadLabel(),
      open: () => input.click(),
      save: () => saveToStudio(),
      retry: () => { stop(); show(); },
    };
    view.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]');
      if (b) actions[b.dataset.act]();
    });
    input.addEventListener('change', () => {
      const f = input.files[0];
      input.value = '';
      if (f) run('Opening ' + f.name + '…', async () => {
        const result = await openBuffer(await f.arrayBuffer(), f.name);
        return describeOpened(f.name, result);
      });
    });
  }

  function say(t) { statusEl.textContent = t; }
  function setBusy(on) {
    busy = on;
    view.querySelectorAll('.gps-bar button').forEach((b) => { b.disabled = on; });
  }

  /* ---------- talking to the local GOMZI Photo Editor ---------- */
  window.addEventListener('message', (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== ORIGIN) return;
    const m = e.data;
    if (!m || typeof m.type !== 'string' || !m.type.startsWith('gomzi-photo:')) return;
    if (m.type === 'gomzi-photo:ready') {
      cover.hidden = true;
      say('Ready');
      if (readyResolve) { const r = readyResolve; readyResolve = null; r(); }
      return;
    }
    if (m.type === 'gomzi-photo:opened' || m.type === 'gomzi-photo:open-error') {
      if (!pendingOpen || m.id !== pendingOpen.id) return;
      const p = pendingOpen; pendingOpen = null; clearTimeout(p.timer);
      if (m.type === 'gomzi-photo:open-error') p.reject(new Error('Editor could not open this file.'));
      else p.resolve(m);
      return;
    }
    if (m.type === 'gomzi-photo:save') {
      applySavedFromEditor(m);
      return;
    }
    if (m.type === 'gomzi-photo:close') {
      window.switchMainView('studio');
    }
  });

  function postToEditor(msg) {
    if (!frame || !frame.contentWindow) throw new Error('Photo Editor is not ready.');
    frame.contentWindow.postMessage(msg, ORIGIN);
  }

  function start() {
    if (ready) return ready;
    cover.hidden = false;
    retryBtn.hidden = true;
    coverText.textContent = engine === 'photopea' ? 'Opening Photopea fallback…' : 'Opening GOMZI Photo Editor…';
    say('Starting…');
    frame = document.createElement('iframe');
    frame.title = engine === 'photopea' ? 'Photopea editor (fallback)' : 'GOMZI Photo Editor';
    frame.allow = 'clipboard-read; clipboard-write; fullscreen; local-fonts';
    if (engine === 'photopea') {
      const config = { environment: { lang: 'en', customIO: { save: 'app.echoToOE("gomzi:save");' } } };
      frame.src = PHOTOPEA_ORIGIN + '#' + encodeURIComponent(JSON.stringify(config));
      holder.prepend(frame);
      ready = new Promise((resolve) => {
        frame.addEventListener('load', () => { cover.hidden = true; say('Photopea fallback ready'); resolve(); }, { once: true });
      });
      return ready;
    }
    frame.src = EDITOR_URL;
    holder.prepend(frame);
    ready = new Promise((resolve, reject) => {
      readyResolve = resolve;
      const t = setTimeout(() => {
        if (readyResolve === resolve) {
          readyResolve = null;
          reject(new Error('Photo Editor did not finish starting in time.'));
        }
      }, LOAD_TIMEOUT);
      frame.addEventListener('load', () => {
        // Editor normally posts gomzi-photo:ready immediately on load.
        // Keep timeout guard active if script failed.
        if (!readyResolve) clearTimeout(t);
      }, { once: true });
    });
    ready.catch(() => {
      if (!frame) return;
      coverText.textContent = 'GOMZI Photo Editor could not open. Try reloading.';
      retryBtn.hidden = false;
      say('Failed to start');
    });
    return ready;
  }
  function stop() {
    if (pendingOpen) { const p = pendingOpen; pendingOpen = null; clearTimeout(p.timer); p.reject(new Error('Editor switched before the file opened.')); }
    if (frame) frame.remove();
    frame = null; ready = null; readyResolve = null; touched = false;
  }

  async function run(label, fn) {
    if (busy) return;
    setBusy(true);
    say(label);
    try {
      await start();
      say(label);
      say((await fn()) || 'Ready');
    } catch (err) {
      console.error('[Photo Studio]', err);
      say(err.message || 'Something went wrong');
    } finally { setBusy(false); }
  }

  /* ---------- label in, label out ---------- */
  async function openBuffer(buf, name) {
    docName = name.replace(/\.[^/.]+$/, '') || 'label';
    docId = 'label-' + Date.now();
    const msg = {type: 'gomzi-photo:open', file: buf, name: name || (docName + '.png'), id: docId};
    if (engine !== 'native') { postToEditor(msg); return null; }
    const result = await new Promise((resolve,reject) => {
      const id = docId;
      const timer = setTimeout(() => {
        if (pendingOpen?.id === id) { pendingOpen = null; reject(new Error('Editor did not confirm opening the file.')); }
      }, LOAD_TIMEOUT);
      pendingOpen = {id, timer, resolve, reject};
      try { postToEditor(msg); } catch(e) { clearTimeout(timer); pendingOpen = null; reject(e); }
    });
    touched = false;
    return result;
  }
  function describeOpened(name, result) {
    if (!result) return name + ' sent to editor';
    const detail = result.psdImport ? (result.psdImport.changed ? ' · saved composite differs' : ' · exact PSD pixel match') : '';
    return name + ' · ' + result.width + ' × ' + result.height + ' px · ' + result.layers + ' layers' + detail;
  }
  function studioHasArtwork() {
    try { return !!canvaCanvas && canvaCanvas.getObjects().length > 0; } catch (_) { return false; }
  }
  function loadLabel() {
    if (!studioHasArtwork()) { say('Design Studio has no label yet. Use Open image / PSD.'); return; }
    return run('Loading the label…', async () => {
      const url = getCleanCanvasDataURL(1);
      if (!url) throw new Error('The label could not be read from Design Studio.');
      const title = (document.getElementById('canvaDocTitleInput') || {}).value || 'label';
      const result = await openBuffer(await (await fetch(url)).arrayBuffer(), title + '.png');
      return describeOpened(title, result);
    });
  }
  async function applySavedFromEditor(m) {
    try {
      const blob = m && m.png;
      if (!blob) { say('Nothing to save from Photo Editor.'); return; }
      const url = await new Promise((ok, no) => {
        const r = new FileReader();
        r.onload = () => ok(r.result);
        r.onerror = () => no(new Error('The image could not be read.'));
        r.readAsDataURL(blob);
      });
      if (studioHasArtwork() && !confirm('Replace the label in Design Studio with this edited one?')) {
        say('Not saved');
        return;
      }
      const name = (m.name || docName || 'label') + '.png';
      window.switchMainView('studio');
      openImageAsFullLabel(url, name, { skipConfirm: true, preservePhotoPixels: true });
      touched = false;
      say('Saved to Design Studio');
      try { postToEditor({ type: 'gomzi-photo:saved', message: 'Saved to Design Studio.' }); } catch (_) {}
    } catch (err) {
      console.error('[Photo Studio] save failed:', err);
      say(err.message || 'Save failed');
    }
  }
  function saveToStudio() {
    say('Use Save inside Photo Editor (Ctrl+S) to send the edited label back to Design Studio.');
  }

  /* ---------- opening the page ---------- */
  const coreSwitch = window.switchMainView;
  let firstOpen = true;

  function show() {
    // The core function hides the Design Studio bars. In customer mode it would
    // send every unknown page back to 'studio', so it runs as a plain page here.
    const mode = window.WORKSPACE_MODE;
    try {
      window.WORKSPACE_MODE = 'admin';
      coreSwitch(VIEW);
    } catch (err) {
      console.error('[Photo Studio] page switch:', err);
    } finally { window.WORKSPACE_MODE = mode; }

    document.querySelectorAll('.app-view').forEach((v) => v.classList.toggle('active', v === view));
    document.querySelectorAll('.sidebar-item').forEach((i) => i.classList.toggle('active', i === navItem()));
    start().then(() => {
      if (firstOpen) { firstOpen = false; if (studioHasArtwork()) loadLabel(); }
    }).catch(() => {});
  }

  window.switchMainView = function (name) {
    if (/^photo[-_ ]?(studio|shop)$/i.test(String(name))) return show();
    return coreSwitch.apply(this, arguments);
  };

  function navItem() {
    return Array.from(document.querySelectorAll('.sidebar-item')).find((i) =>
      /^photo[-_ ]?(studio|shop)$/i.test(i.dataset.view || '') || /^\s*photo\s*studio\s*$/i.test(i.textContent));
  }

  function init() {
    build();
    if (!navItem()) {
      const a = document.createElement('a');
      a.className = 'sidebar-item';
      a.dataset.view = VIEW;
      a.innerHTML = '<i data-lucide="image-plus"></i><span>Photo Studio</span>';
      const after = document.getElementById('sidebarNavStudio');
      if (after) after.after(a); else document.querySelector('.sidebar-menu')?.appendChild(a);
      if (window.lucide) window.lucide.createIcons();
    }
    // Capture phase: runs before any older Photo Studio click code.
    document.addEventListener('click', (e) => {
      const item = e.target.closest && e.target.closest('.sidebar-item');
      if (!item) return;
      if (item === navItem()) {
        e.preventDefault(); e.stopImmediatePropagation(); show();
      } else if (view.classList.contains('active') && item.dataset.view === 'studio') {
        // Customer sidebar uses a link here; a page reload would lose the edit.
        e.preventDefault(); e.stopImmediatePropagation(); window.switchMainView('studio');
      }
    }, true);
    // Clicking into the editor means there may be unsaved work.
    window.addEventListener('blur', () => { if (frame && document.activeElement === frame) touched = true; });
    window.addEventListener('beforeunload', (e) => { if (touched) { e.preventDefault(); e.returnValue = ''; } });
  }

  window.GomziPhotoStudio = { open: show, loadLabel, saveToStudio };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
