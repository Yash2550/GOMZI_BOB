/* ============================================================================
   studio_ai.js - GOMZI BOB AI Design Assistant, Dynamic API/Model Selector,
   Multilingual Web Speech Input, Enhance Prompt & Non-Destructive AI Editing
   ============================================================================ */

window.gomziAiProviders = [];
window.currentAiMode = 'generate';
window.currentAiAspectRatio = '3:1';
window.aiReferenceAttachments = [];
window.aiPromptHistory = [];
let gomziSpeechRecognizer = null;
let isVoiceRecording = false;
let pendingAiEditResult = null;

async function initAiStudioEngine() {
  // The provider configuration endpoint is restricted to the admin workspace.
  if (window.WORKSPACE_MODE !== 'customer') await loadAiProviderCatalog();
  initAiModeSelectors();
  initWebSpeechEngine();
  initPromptAttachments();
  initAiAspectRatioAndPresets();
  initAiComposerAndToolActions();
}

async function loadAiProviderCatalog() {
  const pSelect = document.getElementById('aiProviderSelect');
  try {
    const res = await fetch('/api/ai/providers');
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    if (data.success && Array.isArray(data.providers)) {
      window.gomziAiProviders = data.providers;
      populateAiProviderDropdown(data.providers);
    } else {
      throw new Error(data.error || 'Provider catalog unavailable');
    }
  } catch (e) {
    console.error('Failed to load AI provider catalog:', e);
    if (pSelect) {
      pSelect.innerHTML = '<option value="">AI Providers unavailable — check connection</option>';
    }
    if (typeof showToast === 'function') {
      showToast(`AI provider catalog failed to load: ${e.message}`, 'error', 5000);
    }
  }
}

function populateAiProviderDropdown(providers) {
  const pSelect = document.getElementById('aiProviderSelect');
  if (!pSelect) return;
  const prevVal = pSelect.value;
  pSelect.innerHTML = '';

  providers.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.id;
    const statusTag = !p.is_configured ? ' (Not Configured)' : (!p.is_enabled ? ' (Disabled)' : '');
    opt.textContent = `${p.name}${statusTag}`;
    if (prevVal && prevVal === p.id) opt.selected = true;
    else if (!prevVal && p.is_default) opt.selected = true;
    pSelect.appendChild(opt);
  });

  pSelect.onchange = () => updateModelsAndCapabilitiesForProvider(pSelect.value);
  updateModelsAndCapabilitiesForProvider(pSelect.value);
}

function updateModelsAndCapabilitiesForProvider(providerId) {
  const mSelect = document.getElementById('aiModelSelect');
  const qSelect = document.getElementById('aiQualitySelect');
  const oSelect = document.getElementById('aiOutputsSelect');
  const costTag = document.getElementById('aiModelCostTag');

  const provider = window.gomziAiProviders.find(p => p.id === providerId) || window.gomziAiProviders[0];
  if (!mSelect || !provider) return;

  mSelect.innerHTML = '';
  const imageModels = (provider.models || []).filter(m => m.type !== 'text');
  const modelsToShow = imageModels.length ? imageModels : (provider.models || []);

  modelsToShow.forEach(m => {
    const opt = document.createElement('option');
    opt.value = m.id;
    opt.textContent = m.name;
    if (m.recommended || m.id === provider.default_model) opt.selected = true;
    mSelect.appendChild(opt);
  });

  function syncModelConstraints() {
    const m = modelsToShow.find(x => x.id === mSelect.value) || modelsToShow[0];
    if (!m) return;
    if (costTag) costTag.textContent = m.cost || 'Metered';

    if (qSelect && m.quality_options?.length) {
      qSelect.innerHTML = '';
      m.quality_options.forEach(q => {
        const qo = document.createElement('option');
        qo.value = q;
        qo.textContent = q;
        if (q.toLowerCase().includes('high') || q.toLowerCase().includes('ultra')) qo.selected = true;
        qSelect.appendChild(qo);
      });
    }
    if (oSelect) {
      const maxO = m.max_outputs || 1;
      oSelect.innerHTML = '';
      for (let i = 1; i <= maxO; i++) {
        const oo = document.createElement('option');
        oo.value = i;
        oo.textContent = String(i);
        oSelect.appendChild(oo);
      }
      oSelect.disabled = maxO <= 1;
    }

    // Validate aspect ratio options against selected model
    const arSel = document.getElementById('aiAspectRatioSelect');
    if (arSel && m.aspect_ratios?.length && !m.aspect_ratios.includes('custom')) {
      Array.from(arSel.options).forEach(opt => {
        const r = opt.value;
        const ok = r === 'custom' || m.aspect_ratios.includes(r);
        opt.disabled = !ok;
      });
    } else if (arSel) {
      Array.from(arSel.options).forEach(opt => { opt.disabled = false; });
    }
  }

  mSelect.onchange = syncModelConstraints;
  syncModelConstraints();
}

function initAiModeSelectors() {
  const btns = document.querySelectorAll('.ai-mode-btn, .mode-chip-btn');
  const generateSection = document.getElementById('aiGenerateFieldsWrap');
  const editTargetsWrap = document.getElementById('aiEditTargetFieldsWrap');
  const targetInputWrap = document.getElementById('aiEditTargetInputGroup');
  const replaceInputWrap = document.getElementById('aiEditReplaceInputGroup');
  const targetLabel = document.getElementById('aiEditTargetLabel');
  const replaceLabel = document.getElementById('aiEditReplaceLabel');
  const submitBtnLabel = document.getElementById('btnGenerateArtworkLabel');

  btns.forEach(btn => {
    btn.addEventListener('click', () => {
      const mode = btn.getAttribute('data-mode');
      window.currentAiMode = mode;
      btns.forEach(b => b.classList.toggle('active', b.getAttribute('data-mode') === mode));

      if (mode === 'generate') {
        if (generateSection) generateSection.style.display = 'flex';
        if (editTargetsWrap) editTargetsWrap.style.display = 'none';
        if (submitBtnLabel) submitBtnLabel.textContent = 'Generate Design';
      } else {
        if (editTargetsWrap) editTargetsWrap.style.display = 'flex';
        if (targetInputWrap) targetInputWrap.style.display = (mode === 'add') ? 'none' : 'block';
        if (replaceInputWrap) replaceInputWrap.style.display = (mode === 'remove') ? 'none' : 'block';

        if (targetLabel) {
          targetLabel.textContent = mode === 'perfect_text' ? 'Original Text on Label' : 'Target Element to ' + (mode === 'remove' ? 'Remove' : 'Modify');
        }
        if (replaceLabel) {
          replaceLabel.textContent = mode === 'perfect_text' ? 'Exact Replacement Text' : (mode === 'add' ? 'New Element to Add' : 'Replacement Instructions');
        }
        if (submitBtnLabel) submitBtnLabel.textContent = `Apply AI ${mode.replace('_', ' ')}`;
      }
    });
  });
}

/* ============================================================================
   MULTILINGUAL WEB SPEECH API (Gujarati, Hindi, Indian/US English)
   ============================================================================ */
function initWebSpeechEngine() {
  const micBtn = document.getElementById('btnVoiceInput');
  const langSelect = document.getElementById('aiLanguageSelect');
  const promptInput = document.getElementById('aiPromptInput');
  const tray = document.getElementById('voiceRecordingTray');
  const interimEl = document.getElementById('interimTranscript');
  const btnStop = document.getElementById('btnStopVoice');
  const btnCancel = document.getElementById('btnCancelVoice');
  const btnClearTranscript = document.getElementById('btnClearTranscript');

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    let mediaRecorder = null;
    let audioChunks = [];
    let activeStream = null;
    const stopRec = () => {
      try { if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop(); } catch (_) {}
      try { activeStream?.getTracks().forEach(t => t.stop()); } catch (_) {}
      isVoiceRecording = false;
      micBtn?.classList.remove('recording');
    };
    if (btnStop) btnStop.onclick = stopRec;
    if (btnCancel) btnCancel.onclick = () => { audioChunks = []; stopRec(); if (tray) tray.style.display = 'none'; };
    if (micBtn) {
      micBtn.onclick = async () => {
        if (isVoiceRecording) { stopRec(); return; }
        if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
          showToast('Voice recording unavailable in this browser. Type your prompt directly.', 'warn', 4000);
          return;
        }
        try {
          activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          audioChunks = [];
          mediaRecorder = new MediaRecorder(activeStream);
          mediaRecorder.ondataavailable = (ev) => { if (ev.data?.size) audioChunks.push(ev.data); };
          mediaRecorder.onstop = async () => {
            if (!audioChunks.length) return;
            const blob = new Blob(audioChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
            const fd = new FormData();
            fd.append('audio', blob, 'voice.webm');
            fd.append('lang', langSelect?.value || 'gu-IN');
            if (interimEl) interimEl.textContent = 'Transcribing audio...';
            try {
              const trRes = await fetch('/api/ai/transcribe', { method: 'POST', body: fd });
              const trData = await trRes.json().catch(() => ({}));
              if (trRes.ok && trData.transcript && promptInput) {
                promptInput.value = `${promptInput.value} ${trData.transcript}`.trim();
                if (interimEl) interimEl.textContent = 'Transcript ready — review before generating.';
              } else {
                showToast(trData.error || 'Voice transcription service unavailable; please type or edit prompt.', 'warn', 4500);
              }
            } catch (err) {
              showToast(`Transcription error: ${err.message}`, 'error', 4000);
            }
          };
          isVoiceRecording = true;
          micBtn.classList.add('recording');
          if (tray) tray.style.display = 'flex';
          if (interimEl) interimEl.textContent = `Recording audio (${langSelect?.value || 'gu-IN'})...`;
          mediaRecorder.start(250);
        } catch (err) {
          showToast(`Microphone permission error: ${err.message}`, 'error', 4000);
        }
      };
    }
    return;
  }

  gomziSpeechRecognizer = new SpeechRecognition();
  gomziSpeechRecognizer.continuous = true;
  gomziSpeechRecognizer.interimResults = true;

  gomziSpeechRecognizer.onstart = () => {
    isVoiceRecording = true;
    micBtn?.classList.add('recording');
    if (tray) tray.style.display = 'flex';
    if (interimEl) interimEl.textContent = `Listening (${langSelect?.value || 'gu-IN'})...`;
  };

  gomziSpeechRecognizer.onresult = (event) => {
    let interim = '';
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const txt = event.results[i][0].transcript;
      if (event.results[i].isFinal) {
        const prev = promptInput.value.trim();
        promptInput.value = prev ? `${prev} ${txt.trim()}` : txt.trim();
      } else {
        interim += txt;
      }
    }
    if (interimEl) interimEl.textContent = interim || 'Listening...';
  };

  gomziSpeechRecognizer.onerror = (ev) => {
    stopVoiceUi();
    if (ev.error === 'not-allowed') showToast('Microphone permission denied by browser.', 'error');
    else if (ev.error !== 'no-speech' && ev.error !== 'aborted') showToast(`Speech recognition error: ${ev.error}`, 'warn');
  };

  gomziSpeechRecognizer.onend = () => stopVoiceUi();

  function stopVoiceUi() {
    isVoiceRecording = false;
    micBtn?.classList.remove('recording');
    if (tray) tray.style.display = 'none';
  }

  if (micBtn) {
    micBtn.onclick = () => {
      if (isVoiceRecording) {
        gomziSpeechRecognizer.stop();
      } else {
        gomziSpeechRecognizer.lang = langSelect?.value || 'gu-IN';
        try { gomziSpeechRecognizer.start(); } catch (e) { gomziSpeechRecognizer.stop(); }
      }
    };
  }
  btnStop?.addEventListener('click', () => gomziSpeechRecognizer.stop());
  btnCancel?.addEventListener('click', () => { gomziSpeechRecognizer.abort(); stopVoiceUi(); });
  btnClearTranscript?.addEventListener('click', () => {
    if (promptInput) promptInput.value = '';
    if (interimEl) interimEl.textContent = 'Cleared.';
  });
}

/* ============================================================================
   REFERENCE IMAGE ATTACHMENTS
   ============================================================================ */
function initPromptAttachments() {
  const thumbs = document.getElementById('aiAttachmentsThumbnails');
  const fileIn = document.getElementById('aiReferenceFileInput');

  function renderAtts() {
    if (!thumbs) return;
    thumbs.innerHTML = '';
    window.aiReferenceAttachments.forEach((att, idx) => {
      const chip = document.createElement('div');
      chip.style.cssText = 'display:inline-flex;align-items:center;gap:5px;background:#EDF1DF;border:1px solid #C4D29F;border-radius:6px;padding:3px 6px;font-size:10.5px;font-weight:600;color:#202820;';
      chip.innerHTML = `<img src="${att.src}" style="width:18px;height:18px;object-fit:cover;border-radius:3px;" /><span>${att.label}</span><button type="button" style="border:none;background:transparent;color:#D65D5D;cursor:pointer;font-weight:700;">×</button>`;
      chip.querySelector('button').onclick = () => { window.aiReferenceAttachments.splice(idx, 1); renderAtts(); };
      thumbs.appendChild(chip);
    });
  }

  document.getElementById('btnAttachCanvas')?.addEventListener('click', () => {
    if (typeof getCleanCanvasDataURL !== 'function') return;
    window.aiReferenceAttachments.push({ src: getCleanCanvasDataURL(0.5), label: 'Current Canvas' });
    renderAtts();
    showToast('Attached current canvas artwork', 'success');
  });
  document.getElementById('btnAttachLogo')?.addEventListener('click', () => {
    const src = document.getElementById('brandLogoPreviewImg')?.src || '/static/assets/gomzi_logo.svg';
    window.aiReferenceAttachments.push({ src, label: 'Brand Logo' });
    renderAtts();
    showToast('Attached brand logo', 'success');
  });
  document.getElementById('btnAttachUpload')?.addEventListener('click', () => fileIn?.click());
  fileIn?.addEventListener('change', (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    if (f.size > 8 * 1024 * 1024) return showToast('Reference image must be under 8 MB', 'warn');
    const r = new FileReader();
    r.onload = (ev) => {
      window.aiReferenceAttachments.push({ src: ev.target.result, label: f.name.slice(0, 12) });
      renderAtts();
    };
    r.readAsDataURL(f);
    fileIn.value = '';
  });
}

/* ============================================================================
   ASPECT RATIO & PACKAGING DIMENSION PRESETS
   ============================================================================ */
function initAiAspectRatioAndPresets() {
  const arSel = document.getElementById('aiAspectRatioSelect');
  const customWrap = document.getElementById('aiCustomDimsWrap');
  const wIn = document.getElementById('aiCustomWidthInput');
  const hIn = document.getElementById('aiCustomHeightInput');
  const uIn = document.getElementById('aiCustomUnitSelect');

  if (arSel) {
    arSel.onchange = () => {
      window.currentAiAspectRatio = arSel.value;
      if (customWrap) customWrap.style.display = (arSel.value === 'custom') ? 'grid' : 'none';
      // Auto-populate custom mm presets
      if (arSel.value === '7:11' && wIn && hIn) { wIn.value = 70; hIn.value = 110; if (uIn) uIn.value = 'mm'; }
      if (arSel.value === '2:3' && wIn && hIn) { wIn.value = 160; hIn.value = 240; if (uIn) uIn.value = 'mm'; }
      if (arSel.value === '3:1' && wIn && hIn) { wIn.value = 315; hIn.value = 110; if (uIn) uIn.value = 'mm'; }
    };
  }
}

/* ============================================================================
   PROMPT ENHANCEMENT, GENERATION, EDITING & PRO TOOLS
   ============================================================================ */
function initAiComposerAndToolActions() {
  const promptInput = document.getElementById('aiPromptInput');
  const btnEnhance = document.getElementById('btnEnhancePrompt');
  const btnGenerate = document.getElementById('btnGenerateArtwork');
  const reviewCard = document.getElementById('aiEnhancedReviewCard');
  const reviewTa = document.getElementById('aiReviewPromptTextarea');

  // Legacy compatibility trigger (#canvaAiPromptInput / #canvaAiPromptBtn)
  const legacyBtn = document.getElementById('canvaAiPromptBtn');
  const legacyIn = document.getElementById('canvaAiPromptInput');
  if (legacyBtn && legacyIn) {
    legacyBtn.onclick = async () => {
      const val = legacyIn.value.trim();
      if (!val) return;
      await fetch('/api/canva/ai-prompt-edit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt: val, width: canvaCanvas?._logicalWidth || 1536, height: canvaCanvas?._logicalHeight || 512 })
      });
    };
  }

  document.getElementById('btnClearPrompt')?.addEventListener('click', () => {
    if (promptInput) promptInput.value = '';
    if (reviewCard) reviewCard.style.display = 'none';
  });
  document.getElementById('btnCopyPrompt')?.addEventListener('click', () => {
    if (promptInput?.value) {
      navigator.clipboard?.writeText(promptInput.value);
      showToast('Prompt copied to clipboard', 'success');
    }
  });

  // Shift+Enter newline, Enter optional
  promptInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.ctrlKey) {
      e.preventDefault();
      btnGenerate?.click();
    }
  });

  // Enhance Prompt
  btnEnhance?.addEventListener('click', async () => {
    const raw = (promptInput?.value || '').trim();
    if (!raw) return showToast('Enter or speak a prompt first', 'warn');

    btnEnhance.disabled = true;
    showToast('Enhancing prompt for flat 2D print packaging...', 'info', 3500);
    try {
      const res = await fetch('/api/ai/enhance-prompt', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: raw,
          language: document.getElementById('aiLanguageSelect')?.value || 'en-US',
          aspect_ratio: window.currentAiAspectRatio || '3:1',
          provider: document.getElementById('aiProviderSelect')?.value || 'auto',
        }),
      });
      const d = await res.json();
      btnEnhance.disabled = false;
      if (d.success && d.enhanced_prompt) {
        if (reviewCard) reviewCard.style.display = 'flex';
        if (reviewTa) reviewTa.value = d.enhanced_prompt;
        const origPreview = document.getElementById('aiOriginalTranscriptPreview');
        if (origPreview) origPreview.textContent = raw;
        const pills = document.getElementById('aiDetectedPills');
        if (pills) {
          pills.innerHTML = [
            d.detected_brand ? `<span class="badge-soft badge-olive">${d.detected_brand}</span>` : '',
            d.detected_product ? `<span class="badge-soft badge-olive">${d.detected_product}</span>` : '',
            d.detected_flavor ? `<span class="badge-soft badge-olive">${d.detected_flavor}</span>` : '',
            d.detected_weight ? `<span class="badge-soft badge-olive">${d.detected_weight}</span>` : '',
          ].join('');
        }
        showToast('Prompt enhanced! Review & apply below.', 'success');
      } else {
        showToast(`Enhance error: ${d.error}`, 'error');
      }
    } catch (e) {
      btnEnhance.disabled = false;
      showToast(`Enhance failed: ${e.message}`, 'error');
    }
  });

  document.getElementById('btnApplyEnhancedPrompt')?.addEventListener('click', () => {
    if (promptInput && reviewTa) {
      promptInput.value = reviewTa.value;
      if (reviewCard) reviewCard.style.display = 'none';
      showToast('Applied enhanced prompt', 'success');
    }
  });
  document.getElementById('btnDismissEnhancedReview')?.addEventListener('click', () => {
    if (reviewCard) reviewCard.style.display = 'none';
  });

  // Primary Generate / Edit Button
  btnGenerate?.addEventListener('click', async () => {
    const mode = window.currentAiMode || 'generate';
    const provider = document.getElementById('aiProviderSelect')?.value || 'auto';
    const model = document.getElementById('aiModelSelect')?.value || null;
    const ratio = document.getElementById('aiAspectRatioSelect')?.value || '3:1';
    const quality = document.getElementById('aiQualitySelect')?.value || 'High';
    const outputCount = parseInt(document.getElementById('aiOutputsSelect')?.value || '1', 10);

    if (mode !== 'generate') {
      return executeNonDestructiveAiEdit(mode, provider);
    }

    const prompt = (promptInput?.value || '').trim();
    if (!prompt) return showToast('Prompt cannot be empty', 'warn');

    // Save to local prompt history
    window.aiPromptHistory.unshift({ prompt, provider, model, at: new Date().toLocaleTimeString() });
    if (window.aiPromptHistory.length > 20) window.aiPromptHistory.pop();

    const guard=aiSourceGuard();
    btnGenerate.disabled = true;
    showToast(`Generating artwork via ${provider} (${model || 'default'})...`, 'info', 15000);

    try {
      const res = await fetch('/api/ai/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          provider,
          model,
          aspect_ratio: ratio === 'custom' ? '3:1' : ratio,
          quality,
          output_count: outputCount,
          reference_images: window.aiReferenceAttachments.map(a => a.src),
        }),
      });
      const d = await res.json();
      btnGenerate.disabled = false;

      if (d.success && (d.image_url || d.saved_asset?.url)) {
        const finalUrl = d.saved_asset?.url || d.image_url;
        showGeneratedResultModal(finalUrl, prompt, d.provider, d.model, guard);
      } else {
        showToast(`Generation failed: ${d.error || 'Provider returned an error'}`, 'error', 6000);
      }
    } catch (e) {
      btnGenerate.disabled = false;
      showToast(`Generation exception: ${e.message}`, 'error', 5000);
    }
  });

  // Canva Pro Quick Actions (Grab Text, Convert to Vector, Grab Object, Background Repair / Clean Plate, Smart Resize)
  document.getElementById('canvaToolGrabTextBtn')?.addEventListener('click', runGrabTextOcr);
  document.getElementById('canvaToolConvertVectorBtn')?.addEventListener('click', runConvertToVector);
  document.getElementById('canvaToolMagicGrabBtn')?.addEventListener('click', runGrabObjectLayer);
  document.getElementById('canvaToolBgRemoverBtn')?.addEventListener('click', runBgRemoverOnSelection);
  document.getElementById('canvaToolMagicEraserBtn')?.addEventListener('click', runCleanPlateRepair);
  document.getElementById('canvaToolCleanPlateBtn')?.addEventListener('click', runCleanPlateRepair);
  document.getElementById('canvaToolUpscaleBtn')?.addEventListener('click', runUpscaleSelection);
  document.getElementById('canvaToolRestoreOriginalBtn')?.addEventListener('click', () => {
    if (typeof restoreOriginalArtwork === 'function') restoreOriginalArtwork();
  });
}

/* Result Workflow Modal (Open in Editor, Regenerate, View in 3D, Download) */
function showGeneratedResultModal(imgUrl, prompt, provider, model, guard=aiSourceGuard()) {
  const modal = document.getElementById('aiResultWorkflowModal');
  if (!modal) return showToast('AI result dialog unavailable. The current artwork was not changed.', 'error');
  document.getElementById('aiResultPreviewImg').src = imgUrl;
  document.getElementById('aiResultMetaText').textContent = `Provider: ${provider} · Model: ${model}`;
  modal.style.display = 'flex';

  document.getElementById('aiResultOpenEditorBtn').onclick = () => {
    if(!guard.relevant())return showToast('Source page changed; download the result or regenerate.','error');
    if (!confirm('Open AI artwork as a new unsaved design? Save your current project first if needed.')) return;
    modal.style.display = 'none';
    openImageAsFullLabel(imgUrl, `AI Generated ${provider}`, {
      skipConfirm: true, newPhotoDocument: true, preservePhotoPixels:true,
      onLoaded: () => {
        if (typeof runDetectionOnlyOcrFromUrl === 'function') {
          runDetectionOnlyOcrFromUrl(imgUrl, `ai_${provider}.png`);
        }
      },
    });
  };
  const addLayerBtn=document.getElementById('aiResultAddLayerBtn');
  if(addLayerBtn)addLayerBtn.onclick=()=>{
    if(!guard.relevant())return showToast('Source page changed; regenerate before adding.','error');
    modal.style.display='none';
    addStickerToCanvas(imgUrl, 'AI-generated raster artwork ('+provider+')',guard.relevant);
  };
  const traceBtn=document.getElementById('aiResultTraceBtn');
  if(traceBtn)traceBtn.onclick=()=>aiTraceIntoCurrent(guard,imgUrl,null,traceBtn,modal);
  document.getElementById('aiResultDownloadBtn').onclick = () => {
    const a = document.createElement('a');
    a.href = imgUrl;
    a.download = `gomzi_ai_${provider}.png`;
    a.click();
  };
  document.getElementById('aiResultCloseBtn').onclick = () => { modal.style.display = 'none'; };
}

/* Non-Destructive Before/After AI Edit Workflow */
async function executeNonDestructiveAiEdit(mode, provider) {
  if(!canvaCanvas)return;
  const guard=aiSourceGuard(),origin=guard.c,relevant=guard.relevant;
  const target=document.getElementById('aiEditTargetInput')?.value||'';
  const replacement=document.getElementById('aiEditReplaceInput')?.value||'';
  const prompt=document.getElementById('aiPromptInput')?.value||'';
  const originalUrl=getCleanCanvasDataURL(1);
  if(!originalUrl)return showToast('No source artwork to edit.', 'error');
  const btn=document.getElementById('btnGenerateArtwork');
  if(btn)btn.disabled=true;
  let stage;
  showToast('Running AI '+mode+' on a copy…','info',8000);
  try{
    const res=await fetch('/api/ai/edit',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({mode,provider,image_data:originalUrl,target,replacement,prompt})});
    const d=await res.json();
    if(!res.ok||!d.success)throw Error(d.error||'AI edit failed.');
    if(!relevant())throw Error('Page changed during AI edit. Original artwork kept.');
    if(d.fabric_json){
      const json=d.fabric_json;
      if(!Array.isArray(json.objects)||!json.objects.length||json.objects.length>6000)throw Error('No complete editable AI scene was returned.');
      stage=new fabric.StaticCanvas(null,{width:1,height:1,renderOnAddRemove:false});
      await new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>reject(Error('AI scene loading timed out.')),20000);
        stage.loadFromJSON(json,()=>{clearTimeout(timer);resolve();});
      });
      if(!relevant()||stage.getObjects().length!==json.objects.length)throw Error('Incomplete or stale AI scene. Original artwork kept.');
      if(!confirm('Open digitized AI artwork as a NEW unsaved design? Original project is preserved.'))return;
      const width=Number(json.width)||origin._logicalWidth,height=Number(json.height)||origin._logicalHeight;
      if(!(width>0&&height>0&&width<=8192&&height<=8192&&width*height<=16000000))throw Error('AI scene exceeds safe page limits.');
      const objects=stage.getObjects().slice();stage.remove(...objects);
      commitNativeVectorDocument({objects,width,height,dimensions:{width:origin._physicalWidthMm||width*25.4/96,height:origin._physicalHeightMm||height*25.4/96},
        filename:'AI digitized design',warnings:['AI reconstruction is approximate; inspect typography, layers and colors.']},'AI digitized');
      return;
    }
    if(!d.edited_image_url)throw Error('Provider returned no edited image.');
    pendingAiEditResult=d;
    document.getElementById('beforeAfterOrigImg').src=d.original_data_url||originalUrl;
    document.getElementById('beforeAfterEditedImg').src=d.edited_image_url;
    document.getElementById('aiBeforeAfterModal').style.display='flex';
    document.getElementById('btnAcceptAiEdit').onclick=()=>{
      if(!relevant())return showToast('Source page changed. Close this preview and retry.','error');
      if(!confirm('Open AI edit as a new unsaved design? Original project is preserved.'))return;
      document.getElementById('aiBeforeAfterModal').style.display='none';
      openImageAsFullLabel(d.edited_image_url,'AI Edited ('+mode+')',{skipConfirm:true,newPhotoDocument:true,preservePhotoPixels:true});
    };
    document.getElementById('btnAiEditAddLayer').onclick=()=>{
      if(!relevant())return showToast('Source page changed. Close this preview and retry.','error');
      document.getElementById('aiBeforeAfterModal').style.display='none';
      addStickerToCanvas(d.edited_image_url,'AI edit ('+mode+')',relevant);
    };
    const traceBtn=document.getElementById('btnAiEditTrace');
    if(traceBtn)traceBtn.onclick=()=>aiTraceIntoCurrent(guard,d.edited_image_url,null,traceBtn,document.getElementById('aiBeforeAfterModal'));
    document.getElementById('btnRejectAiEdit').onclick=()=>{
      document.getElementById('aiBeforeAfterModal').style.display='none';showToast('Kept original artwork unchanged','info');
    };
  }catch(e){showToast('AI Edit error: '+e.message,'error');}
  finally{if(stage)stage.dispose();if(btn)btn.disabled=false;}
}

async function runConvertToVector() {
  if (!canvaCanvas) return;
  if(!confirm('Trace the current page into a NEW reconstructed design? Existing vector objects will be rasterized for analysis; the original project will not be overwritten.'))return;
  const origin=canvaCanvas, doc=origin._activeDocId, revision=historyIndex;
  showToast('Vectorizing a copy into editable shapes, clean plate & text...', 'info', 8000);
  const dataUrl = getCleanCanvasDataURL(1);
  try {
    const res = await fetch('/api/canva/convert-to-vector', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_data: dataUrl,
        width_mm: canvaCanvas._physicalWidthMm || 160.0,
        height_mm: canvaCanvas._physicalHeightMm || 65.0,
        use_vision: false,
      }),
    });
    const d = await res.json();
    if (!d.success || !d.fabric_json) {
      return showToast(`Vectorization failed: ${d.error || 'Unknown error'}`, 'error', 5000);
    }
    if (typeof hydrateReconstructedScene === 'function') {
      if(origin!==canvaCanvas||origin._activeDocId!==doc||revision!==historyIndex)return showToast('Page changed while tracing. Original artwork is unchanged.','error');
      await hydrateReconstructedScene(d, () => {
        activeProjectId=null;window.activeProjectId=null;window.INITIAL_PROJECT_ID=null;
        canvaCanvas._activeDocId='trace_'+Date.now();
        canvaCanvas._vectorSource={kind:'Reconstructed vectors',filename:'Traced artwork',warnings:['Approximate reconstruction; inspect before print.']};
        window.gomziProV2?.resetPages();
        window.gomziProV2?.refreshAll();
        const st = d.stats || {};
        showToast(
          `Converted to ${st.vector_objects || 0} vector & ${st.text_objects || 0} text layers`,
          'success',
          4000
        );
      }, {strict:true});
    }
  } catch (e) {
    showToast(`Convert to Vector failed: ${e.message}`, 'error', 5000);
  }
}

async function runGrabTextOcr() {
  if (!canvaCanvas) return;
  // Unify with non-destructive Pixel-Locked Detection-Only OCR so original artwork is never replaced
  if (typeof runDetectionOnlyOcr === 'function') {
    const refObj = canvaCanvas.getObjects().find(o => o.assetType === 'original_reference');
    const refUrl = refObj?.getSrc?.() || canvaCanvas._originalReferenceUrl || getCleanCanvasDataURL(1);
    try {
      const resp = await fetch(refUrl);
      const blob = await resp.blob();
      return await runDetectionOnlyOcr(blob, canvaCanvas._originalFilename || 'label.png');
    } catch (e) {
      showToast(`OCR detection error: ${e.message}`, 'error');
      return;
    }
  }
  showToast('Detection-only OCR engine is not loaded.', 'error');
}

/* AI raster tools stage results, check the page revision and never silently
   flatten or delete the source vector document. */
function aiSourceGuard(){
  const c=canvaCanvas,doc=c?._activeDocId,rev=historyIndex;
  const snapshot=typeof canvasHistory==='undefined'?null:canvasHistory[rev];
  return {c,relevant:()=>c&&c===canvaCanvas&&doc===c._activeDocId&&rev===historyIndex&&
    (typeof canvasHistory==='undefined'||snapshot===canvasHistory[historyIndex])&&
    (typeof isHistoryLocked==='undefined'||!isHistoryLocked)};
}
function aiLoadImage(url){
  return new Promise((resolve,reject)=>{
    if(!url)return reject(Error('No image returned by provider.'));
    const timer=setTimeout(()=>reject(Error('Image loading timed out.')),20000);
    fabric.Image.fromURL(url,(image,error)=>{clearTimeout(timer);error||!image?.width||!image?.height?reject(Error('Image load failed.')):resolve(image);},{crossOrigin:'anonymous'});
  });
}
function aiImageSource(o){
  if(o.clipPath||o.cropX||o.cropY||o.filters?.length||o.resizeFilter)throw Error('Use an unclipped, unfiltered image layer or export a copy first.');
  const el=o.getElement(),w=el.naturalWidth||el.width,h=el.naturalHeight||el.height;
  if(!w||!h||w*h>32000000)throw Error('Image exceeds safe AI processing bounds.');
  const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h;canvas.getContext('2d').drawImage(el,0,0);
  return canvas.toDataURL('image/png');
}
// Trace only the chosen raster, with a staged, editable group and a single
// history transaction. Keep the original page and image untouched.
async function aiTraceIntoCurrent(g,url,source=null,button=null,modal=null){
  if(button)button.disabled=true;
  try{
    if(!g.relevant())throw Error('Source page changed; retry.');
    const image=source||await aiLoadImage(url);
    const data=aiImageSource(image),c=g.c;
    const res=await fetch('/api/canva/convert-to-vector',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({image_data:data,width_mm:image.width*25.4/96,height_mm:image.height*25.4/96,use_vision:false})});
    const d=await res.json(),j=d.fabric_json;
    if(!res.ok||!d.success||!j)throw Error(d.error||'Vector reconstruction failed.');
    const w=Number(j.width),h=Number(j.height);
    if(!(w>0&&h>0&&w*h<=32000000)||!Array.isArray(j.objects)||!j.objects.length||j.objects.length>2000)throw Error('Invalid or oversized reconstruction.');
    const specs=j.objects.filter(o=>!o.excludeFromExport&&o.assetType!=='original_reference');
    let timer;
    let objects;
    try{objects=await Promise.race([Promise.all(specs.map(o=>_hydrateSingleObjectAsync(o))),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Reconstruction loading timed out.')),25000);})]);}
    finally{clearTimeout(timer);}
    if(objects.some(o=>!o)||!objects.some(o=>['path','polygon','rect','ellipse','circle','textbox','i-text','text'].includes(o.type)))throw Error('No complete editable scene returned; original kept.');
    if(!g.relevant()||(source&&!c.getObjects().includes(source)))throw Error('Source page changed; original kept.');
    for(const o of objects){if(['textbox','i-text','text'].includes(o.type))o.set({isNativeVectorText:true,needsReview:true});}
    // An invisible page-sized anchor keeps reconstruction coordinates aligned.
    const anchor=new fabric.Rect({left:0,top:0,width:w,height:h,fill:'rgba(0,0,0,0)',strokeWidth:0,selectable:false,evented:false,excludeFromExport:true,name:'Trace bounds'});
    const group=new fabric.Group([anchor,...objects],{originX:'center',originY:'center',name:'AI reconstruction — review',assetType:'ai_reconstruction',layerCategory:'AI editable reconstruction',needsReview:true});
    // Remove the temporary anchor without recomputing the group's coordinate system.
    group.remove(anchor);
    if(source){
      const matrix=fabric.util.multiplyTransformMatrices(source.calcTransformMatrix(),[source.width/w,0,0,source.height/h,0,0]);
      // Correct the center if the actual reconstruction extends beyond the source page.
      const center=group.getCenterPoint(),offset=fabric.util.transformPoint(new fabric.Point(center.x-w/2,center.y-h/2),matrix,true);
      matrix[4]+=offset.x;matrix[5]+=offset.y;fabric.util.applyTransformToObject(group,matrix);
    }else{
      const pw=c._logicalWidth||c.getWidth(),ph=c._logicalHeight||c.getHeight(),scale=Math.min(pw*.8/w,ph*.8/h,1);
      group.set({left:pw/2,top:ph/2,scaleX:scale,scaleY:scale});
    }
    pushCanvasHistory();const was=isHistoryLocked;isHistoryLocked=true;
    try{c.discardActiveObject();c.insertAt(group,source?c.getObjects().indexOf(source)+1:c.getObjects().length,false);c.setActiveObject(group);group.setCoords();}
    finally{isHistoryLocked=was;}
    c.requestRenderAll();pushCanvasHistory();refreshLayersList();setSaveStatus('unsaved');window.gomziProV2?.refreshAll();
    if(modal)modal.style.display='none';
    showToast('Added editable reconstruction; ungroup to edit. Review OCR, fonts and raster regions. Original retained.','success',7000);
    return group;
  }catch(e){showToast('Trace: '+e.message,'error');}
  finally{if(button)button.disabled=false;}
}
function runTraceSelectedImage(){
  const g=aiSourceGuard(),o=g.c?.getActiveObject();
  if(!o||o.type!=='image')return showToast('Select a single raster image layer to trace.','warn');
  return aiTraceIntoCurrent(g,null,o);
}
function aiCommitImageVariant(g,source,image,label){
  if(!g.relevant()||!g.c.getObjects().includes(source))throw Error('Page changed. Original image kept.');
  if(source.locked||source.isLockedArtwork||source.isProtectedBrandLogo)throw Error('Unlock the source image before editing it.');
  const c=g.c,matrix=source.calcTransformMatrix(),scaled=fabric.util.multiplyTransformMatrices(matrix,[source.width/image.width,0,0,source.height/image.height,0,0]);
  fabric.util.applyTransformToObject(image,scaled);image.set({name:(source.name||'Image')+' ('+label+')',assetType:'ai_raster_variant',opacity:source.opacity});
  pushCanvasHistory();const was=isHistoryLocked;isHistoryLocked=true;
  try{c.discardActiveObject();source.set({visible:false});c.insertAt(image,c.getObjects().indexOf(source)+1,false);c.setActiveObject(image);image.setCoords();}
  finally{isHistoryLocked=was;}
  c.requestRenderAll();pushCanvasHistory();refreshLayersList();setSaveStatus('unsaved');showToast('Added AI variant; original layer retained (hidden).','success');
}
async function aiRasterVariant(endpoint,label,extra={}){
  const g=aiSourceGuard(),act=g.c?.getActiveObject();
  if(!act||act.type!=='image')return showToast('Select an image layer first.','warn');
  if(act.locked||act.isLockedArtwork||act.isProtectedBrandLogo)return showToast('Unlock the image layer first.','warn');
  try{
    const src=aiImageSource(act);
    showToast(label+' on a copy…','info');
    const res=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_data:src,...extra})});
    const d=await res.json();if(!res.ok||!d.result_url)throw Error(d.error||'No result returned.');
    const img=await aiLoadImage(d.result_url);aiCommitImageVariant(g,act,img,label);
  }catch(e){showToast(label+': '+e.message,'error');}
}
function aiNewRasterDesign(g,objects,label){
  if(!g.relevant())throw Error('Page changed. Original document kept.');
  if(!confirm('Open '+label+' as a NEW unsaved raster design? Original vector project is preserved.'))return;
  const w=g.c._logicalWidth||1536,h=g.c._logicalHeight||512;
  commitNativeVectorDocument({objects,width:w,height:h,dimensions:{width:g.c._physicalWidthMm||w*25.4/96,height:g.c._physicalHeightMm||h*25.4/96},filename:label,warnings:['AI raster result: vector source is not reconstructed.']},'AI raster result');
}
async function runGrabObjectLayer(){
  const g=aiSourceGuard();if(!g.c)return;
  const act=g.c.getActiveObject(),b=act?.getBoundingRect(true,true);
  const bbox=b?{left:Math.round(b.left),top:Math.round(b.top),width:Math.round(b.width),height:Math.round(b.height)}:null;
  try{
    const res=await fetch('/api/canva/grab-object',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image:getCleanCanvasDataURL(1),bbox})});
    const d=await res.json();if(!res.ok||!d.success)throw Error(d.error||'Grab object failed.');
    const [bg,fg]=await Promise.all([aiLoadImage(d.background_data_url),aiLoadImage(d.foreground_data_url)]);
    const w=g.c._logicalWidth||1536,h=g.c._logicalHeight||512;
    bg.set({left:0,top:0,scaleX:w/bg.width,scaleY:h/bg.height,name:'AI repaired background',assetType:'ai_raster_variant'});
    fg.set({left:d.bbox?.left??0,top:d.bbox?.top??0,name:'AI extracted object',assetType:'ai_raster_variant'});
    aiNewRasterDesign(g,[bg,fg],'Extracted object');
  }catch(e){showToast('Grab Object: '+e.message,'error');}
}
async function runBgRemoverOnSelection(){return aiRasterVariant('/api/canva/bg-remover','Background removed');}
async function runCleanPlateRepair(){
  const g=aiSourceGuard(),act=g.c?.getActiveObject();if(!act)return showToast('Select a region or object to repair.','warn');
  const b=act.getBoundingRect(true,true);
  try{
    const res=await fetch('/api/canva/inpaint-text',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_data:getCleanCanvasDataURL(1),regions:[{left:Math.round(b.left),top:Math.round(b.top),width:Math.round(b.width),height:Math.round(b.height)}]})});
    const d=await res.json();if(!res.ok||!d.clean_background_url)throw Error(d.error||'No clean plate returned.');
    const img=await aiLoadImage(d.clean_background_url),w=g.c._logicalWidth||1536,h=g.c._logicalHeight||512;
    img.set({left:0,top:0,scaleX:w/img.width,scaleY:h/img.height,name:'AI repaired plate',assetType:'ai_raster_variant'});
    aiNewRasterDesign(g,[img],'Clean plate');
  }catch(e){showToast('Clean Plate: '+e.message,'error');}
}
async function runUpscaleSelection(){
  const g=aiSourceGuard();if(!g.c)return;
  if(g.c.getActiveObject()?.type==='image')return aiRasterVariant('/api/canva/upscale','Upscaled',{scale:2});
  try{
    const res=await fetch('/api/canva/upscale',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_data:getCleanCanvasDataURL(1),scale:2})});
    const d=await res.json();if(!res.ok||!d.result_url)throw Error(d.error||'No upscaled result.');
    const img=await aiLoadImage(d.result_url),w=g.c._logicalWidth||1536,h=g.c._logicalHeight||512;
    img.set({left:0,top:0,scaleX:w/img.width,scaleY:h/img.height,name:'AI upscaled artwork',assetType:'ai_raster_variant'});
    aiNewRasterDesign(g,[img],'Upscaled artwork');
  }catch(e){showToast('Upscale: '+e.message,'error');}
}
