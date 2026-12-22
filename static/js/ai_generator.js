/* GOMZI AI Packaging Studio — Full-Page Workspace Controller */
(function () {
  "use strict";

  const state = {
    bootstrap: null,
    packagingLibrary: [],
    selectedGroup: "all",
    selectedModelId: "protein_jar",
    selectedCapacity: "1kg",
    category: "product_label",
    stylePreset: "sports_nutrition",
    aspectRatio: "3:1",
    unit: "mm",
    widthVal: 300,
    heightVal: 100,
    referenceImages: [],
    session: null,
    activeConcept: null,
    activeImageUrl: "",
    activeTabMode: "EMPTY",
    prevPage: 1,
    prevHasMore: false,
    prevItems: [],
    packagingConfig: {
      model_id: "protein_jar",
      category: "whey",
      packaging_type: "jar",
      capacity: "1kg",
      dia_mm: 150,
      h_mm: 248,
      w_mm: 150,
      depth_mm: 150,
      shoulder_h_mm: 28,
      neck_dia_mm: 118,
      cap_dia_mm: 124,
      cap_h_mm: 30,
      label_w_mm: 465.2,
      label_h_mm: 180.0,
      style: "broad_shoulder",
      material: "matte_plastic",
      body_color: "#18181b",
      cap_color: "#111827",
    },
    three: {
      loaded: false,
      loading: false,
      scene: null,
      camera: null,
      renderer: null,
      group: null,
      animId: null,
      autoSpin: false,
      presentation: "single",
      isDragging: false,
      prevMouse: { x: 0, y: 0 },
      rotY: 0,
      rotX: 0.08,
      zoomDist: 5.2,
    },
  };

  const $ = (id) => document.getElementById(id);

  function csrfHeaders(extra) {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const h = Object.assign({ "Content-Type": "application/json" }, extra || {});
    if (meta && meta.content) h["X-CSRFToken"] = meta.content;
    return h;
  }

  async function apiJson(url, opts) {
    const o = Object.assign({ credentials: "same-origin" }, opts || {});
    if (o.method && o.method !== "GET") o.headers = csrfHeaders(o.headers);
    const resp = await fetch(url, o);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function setStatus(mode, text, isError) {
    state.activeTabMode = mode;
    window.__aigLifecycleState = mode;
    const bar = $("aigStatusBar");
    const sp = $("aigStatusSpinner");
    const badge = $("aigStatusBadge");
    const msg = $("aigStatusText");
    if (!bar) return;
    if (mode === "EMPTY" || mode === "COMPLETED") {
      bar.classList.remove("visible", "error");
      return;
    }
    bar.classList.add("visible");
    bar.classList.toggle("error", !!isError);
    if (sp) sp.style.display = isError ? "none" : "block";
    if (badge) badge.textContent = mode;
    if (msg) msg.textContent = text;
  }

  function getSelectedModel() {
    return state.packagingLibrary.find((m) => m.id === state.selectedModelId) || state.packagingLibrary[0] || null;
  }

  function getSelectedCapSpec() {
    const model = getSelectedModel();
    if (!model) return null;
    const caps = model.capacities || [];
    return caps.find((c) => c.capacity === state.selectedCapacity) || caps[0] || null;
  }

  function toMm(val, unit) {
    const n = parseFloat(val) || 0;
    if (unit === "cm") return n * 10;
    if (unit === "in") return n * 25.4;
    if (unit === "px") return n * (25.4 / 300);
    return n;
  }

  function fromMm(mm, unit) {
    const n = parseFloat(mm) || 0;
    if (unit === "cm") return +(n / 10).toFixed(2);
    if (unit === "in") return +(n / 25.4).toFixed(2);
    if (unit === "px") return Math.round((n * 300) / 25.4);
    return +n.toFixed(1);
  }

  function computeClosestProviderRatio(ratioStr) {
    let val = 3.0;
    if (ratioStr && ratioStr.includes(":")) {
      const [a, b] = ratioStr.split(":").map(Number);
      if (a > 0 && b > 0) val = a / b;
    }
    const supported = [
      ["1:1", 1.0], ["3:1", 3.0], ["4:1", 4.0], ["16:9", 16 / 9],
      ["9:16", 9 / 16], ["4:3", 4 / 3], ["3:4", 3 / 4], ["2:3", 2 / 3],
    ];
    let best = "3:1";
    let bestDiff = Infinity;
    for (const [k, r] of supported) {
      const d = Math.abs(Math.log(Math.max(0.05, val) / r));
      if (d < bestDiff) { bestDiff = d; best = k; }
    }
    return best;
  }

  function updateCalculatedRatioUI() {
    const w = Math.max(1, parseFloat($("aigWidthInput").value) || 300);
    const h = Math.max(1, parseFloat($("aigHeightInput").value) || 100);
    state.widthVal = w;
    state.heightVal = h;
    state.unit = $("aigUnitSelect").value || "mm";
    const ratioNum = w / h;
    const ratioFormatted = `${ratioNum.toFixed(2)}:1`;
    $("aigCalculatedRatioBadge").textContent = `Custom dimension ratio: ${ratioFormatted}`;

    const prov = computeClosestProviderRatio(ratioFormatted);
    $("aigProviderRatioNote").textContent = `Provider output adapts cleanly to ${prov}`;
  }

  function syncAspectRatioSelection(ratioId, updateDimsFromRatio) {
    state.aspectRatio = ratioId;
    document.querySelectorAll("#aigRatioChips .aig-chip").forEach((ch) => {
      ch.classList.toggle("active", ch.dataset.ratio === ratioId);
    });
    const sel = $("aigRatioSelect");
    if (sel) {
      if (![...sel.options].some((o) => o.value === ratioId)) {
        const opt = document.createElement("option");
        opt.value = ratioId;
        opt.textContent = ratioId;
        sel.appendChild(opt);
      }
      sel.value = ratioId;
    }
    if (updateDimsFromRatio && ratioId !== "custom" && ratioId.includes(":")) {
      const [rw, rh] = ratioId.split(":").map(Number);
      if (rw > 0 && rh > 0) {
        const baseH = 100;
        $("aigWidthInput").value = fromMm(baseH * (rw / rh), state.unit);
        $("aigHeightInput").value = fromMm(baseH, state.unit);
      }
    }
    updateCalculatedRatioUI();
  }

  function renderPackagingLibrary() {
    const grid = $("aigPackagingGrid");
    if (!grid) return;
    const filtered = state.selectedGroup === "all"
      ? state.packagingLibrary
      : state.packagingLibrary.filter((m) => m.group === state.selectedGroup);

    grid.innerHTML = filtered.map((m) => `
      <div class="aig-pkg-card ${m.id === state.selectedModelId ? "active" : ""}" data-model-id="${m.id}">
        <img src="${m.thumbnail || "/static/models/packaging/thumbnails/jar.png"}" alt="${m.name}" loading="lazy" />
        <div class="aig-pkg-card-name">${m.name}</div>
        <div class="aig-pkg-card-meta">${m.group} · ${(m.capacities || []).length} sizes</div>
      </div>
    `).join("");

    grid.querySelectorAll(".aig-pkg-card").forEach((card) => {
      card.addEventListener("click", () => {
        const mid = card.dataset.modelId;
        const model = state.packagingLibrary.find((x) => x.id === mid);
        if (!model) return;
        state.selectedModelId = mid;
        state.selectedCapacity = model.default_capacity || (model.capacities[0] && model.capacities[0].capacity) || "1kg";
        state.category = model.category_key || "product_label";
        renderPackagingLibrary();
        renderCapacityChips();
        applySelectedPackagingSpec(true);
        if (state.three.loaded) {
          rebuild3DPackagingMesh();
        }
      });
    });
  }

  function renderCapacityChips() {
    const model = getSelectedModel();
    const wrap = $("aigCapacityChips");
    const sel3d = $("aig3dCapacitySelect");
    if (!model || !wrap) return;
    const caps = model.capacities || [];
    wrap.innerHTML = caps.map((c) => `
      <button type="button" class="aig-chip ${c.capacity === state.selectedCapacity ? "active" : ""}" data-cap="${c.capacity}">
        ${c.capacity}
      </button>
    `).join("");

    if (sel3d) {
      sel3d.innerHTML = caps.map((c) => `<option value="${c.capacity}">${c.capacity} (${c.label_w_mm}×${c.label_h_mm} mm)</option>`).join("");
      sel3d.value = state.selectedCapacity;
    }

    wrap.querySelectorAll(".aig-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedCapacity = btn.dataset.cap;
        renderCapacityChips();
        applySelectedPackagingSpec(true);
        if (state.three.loaded) {
          rebuild3DPackagingMesh();
        }
      });
    });
  }

  function applySelectedPackagingSpec(syncLabelDims) {
    const model = getSelectedModel();
    const spec = getSelectedCapSpec();
    if (!model || !spec) return;

    const isCustom = model.id === "custom_packaging" || spec.capacity === "Custom";
    const customPanel = $("aigCustomPkgPanel");
    if (customPanel) customPanel.style.display = isCustom ? "block" : "none";

    let diaMm = spec.dia_mm || 150;
    let hMm = spec.h_mm || 248;
    let pkgType = spec.packaging_type || "jar";
    let capLabel = spec.capacity;
    let labelW = spec.label_w_mm || 300;
    let labelH = spec.label_h_mm || 100;

    if (isCustom && customPanel) {
      pkgType = $("aigCustomShapeSelect").value || pkgType;
      capLabel = $("aigCustomCapInput").value.trim() || "Custom";
      diaMm = Math.max(20, parseFloat($("aigCustomDiaInput").value) || 140);
      hMm = Math.max(30, parseFloat($("aigCustomHeightInput").value) || 210);
      if (pkgType === "jar" || pkgType === "bottle") {
        labelW = +(Math.PI * diaMm - 6).toFixed(1);
        labelH = +Math.max(25, hMm * 0.72).toFixed(1);
      } else {
        labelW = +Math.max(20, diaMm - 10).toFixed(1);
        labelH = +Math.max(20, hMm - 20).toFixed(1);
      }
    }

    state.packagingConfig = Object.assign({}, state.packagingConfig, {
      model_id: model.id,
      category: model.packaging_cat || "whey",
      packaging_type: pkgType,
      capacity: capLabel,
      dia_mm: diaMm,
      h_mm: hMm,
      w_mm: spec.w_mm || diaMm,
      depth_mm: spec.depth_mm || diaMm,
      shoulder_h_mm: spec.shoulder_h_mm || hMm * 0.12,
      neck_dia_mm: spec.neck_dia_mm || diaMm * 0.78,
      cap_dia_mm: spec.cap_dia_mm || diaMm * 0.82,
      cap_h_mm: spec.cap_h_mm || hMm * 0.13,
      label_w_mm: labelW,
      label_h_mm: labelH,
      style: spec.style || "broad_shoulder",
    });

    const badgeText = spec.spec_status === "verified" ? "Verified" : (spec.spec_status === "custom" ? "Custom" : "Estimated");
    $("aigSelectedPkgReadout").textContent = `${model.name} · ${capLabel} · ${Math.round(diaMm)}×${Math.round(hMm)} mm · Label ${labelW}×${labelH} mm (${badgeText})`;
    const label3d = $("aig3dSpecLabel");
    if (label3d) label3d.textContent = `${model.name} (${capLabel}) · ${Math.round(diaMm)}×${Math.round(hMm)} mm`;

    if (syncLabelDims) {
      $("aigWidthInput").value = fromMm(labelW, state.unit);
      $("aigHeightInput").value = fromMm(labelH, state.unit);
      const calcRatio = labelW / Math.max(1, labelH);
      const activePreset = ($("aigRatioSelect") && $("aigRatioSelect").value) || state.aspectRatio;
      const parts = String(activePreset).split(":");
      const presetRatio = parts.length === 2 ? (parseFloat(parts[0]) / Math.max(0.01, parseFloat(parts[1]))) : calcRatio;
      if (Math.abs(calcRatio - presetRatio) / Math.max(0.01, presetRatio) > 0.04) {
        state.aspectRatio = "custom";
        if ($("aigRatioSelect")) $("aigRatioSelect").value = "custom";
        document.querySelectorAll("#aigRatioChips [data-ratio]").forEach((b) => {
          b.classList.toggle("active", b.dataset.ratio === "custom");
        });
      }
      updateCalculatedRatioUI();
      if (typeof window._aigUpdatePrintPx === "function") window._aigUpdatePrintPx();
    }
  }

  function renderAspectRatios(ratios) {
    const wrap = $("aigRatioChips");
    const sel = $("aigRatioSelect");
    if (!wrap) return;
    wrap.innerHTML = ratios.map((r) => `
      <button type="button" class="aig-chip ${r.id === state.aspectRatio ? "active" : ""}" data-ratio="${r.id}">${r.label}</button>
    `).join("");
    if (sel) {
      sel.innerHTML = ratios.map((r) => `<option value="${r.id}">${r.label}</option>`).join("");
      sel.value = state.aspectRatio;
    }
    wrap.querySelectorAll(".aig-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        syncAspectRatioSelection(btn.dataset.ratio, btn.dataset.ratio !== "custom");
      });
    });
  }

  function renderSizePresets(presets) {
    const wrap = $("aigSizePresetChips");
    if (!wrap) return;
    wrap.innerHTML = presets.map((p) => `
      <button type="button" class="aig-chip" data-w="${p.width_mm}" data-h="${p.height_mm}" data-ratio="${p.ratio}">${p.label}</button>
    `).join("");
    wrap.querySelectorAll(".aig-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("aigUnitSelect").value = "mm";
        state.unit = "mm";
        $("aigWidthInput").value = btn.dataset.w;
        $("aigHeightInput").value = btn.dataset.h;
        syncAspectRatioSelection("custom", false);
      });
    });
  }

  function renderStyles(styles) {
    const grid = $("aigStylesGrid");
    if (!grid) return;
    grid.innerHTML = styles.map((s) => `
      <div class="aig-style-card ${s.id === state.stylePreset ? "active" : ""}" data-style="${s.id}">
        <strong>${s.label}</strong>
        <span>${s.prompt_hint}</span>
      </div>
    `).join("");
    grid.querySelectorAll(".aig-style-card").forEach((el) => {
      el.addEventListener("click", () => {
        state.stylePreset = el.dataset.style;
        grid.querySelectorAll(".aig-style-card").forEach((x) => x.classList.toggle("active", x === el));
      });
    });
  }

  function populateModels(providers) {
    state.providers = providers || [];
    const sel = $("aigModelSelect");
    if (!sel) return;
    const prevVal = sel.value || "auto";
    sel.innerHTML = `<option value="auto">Auto Select (Best Available)</option>`;

    const unavailable = [];
    (providers || []).forEach((p) => {
      if (!p || p.id === "auto") return;
      const isReady = Boolean(p.is_configured && p.is_enabled);
      const imageModels = (p.models || []).filter((m) => m.type !== "text");
      if (!imageModels.length) return;

      if (isReady) {
        const grp = document.createElement("optgroup");
        grp.label = `${p.name} · Connected${p.is_default ? " (Default)" : ""}`;
        imageModels.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = `${p.id}::${m.id}`;
          opt.textContent = `${m.name}${m.cost ? " · " + m.cost : ""}`;
          grp.appendChild(opt);
        });
        sel.appendChild(grp);
      } else {
        unavailable.push({ p, imageModels });
      }
    });

    if (unavailable.length) {
      const grpDis = document.createElement("optgroup");
      grpDis.label = "Unavailable (Setup Required / Disabled)";
      unavailable.forEach(({ p, imageModels }) => {
        const statusTxt = !p.is_configured ? "Setup Required" : "Disabled";
        imageModels.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = `${p.id}::${m.id}`;
          opt.disabled = true;
          opt.textContent = `${p.name} — ${m.name} (${statusTxt})`;
          grpDis.appendChild(opt);
        });
      });
      sel.appendChild(grpDis);
    }

    if ([...sel.options].some((o) => o.value === prevVal && !o.disabled)) {
      sel.value = prevVal;
    } else {
      sel.value = "auto";
    }
    updateModelCapabilitiesUI();
  }

  function updateModelCapabilitiesUI() {
    const sel = $("aigModelSelect");
    const bar = $("aigModelCapabilitiesBar");
    if (!sel || !bar) return;
    const val = sel.value || "auto";
    if (val === "auto") {
      const defProv = (state.providers || []).find((p) => p.is_default && p.is_configured && p.is_enabled);
      bar.innerHTML = `<span class="aig-pill-badge">Auto Select</span><span>Routes to ${defProv ? defProv.name : "best available configured provider"} · Reference &amp; multi-concept enabled</span>`;
      return;
    }
    const [pid, mid] = val.split("::");
    const prov = (state.providers || []).find((p) => p.id === pid);
    const mod = prov && (prov.models || []).find((m) => m.id === mid);
    if (!prov || !mod) return;

    const caps = [
      `<span class="aig-pill-badge">${prov.name}</span>`,
      `<span>Model: <strong>${mod.name}</strong></span>`,
      mod.type === "digitize"
        ? `<span style="color:#92400E;font-weight:700;">Layout Digitizer / Edit only (not text-to-image)</span>`
        : `<span>Ref Images: <strong>${mod.supports_reference ? ("Up to " + (mod.max_reference_images || 1)) : "No"}</strong></span>`,
      `<span>Max Concepts: <strong>${mod.max_outputs || 1}</strong></span>`,
      mod.cost ? `<span>Est: <strong>${mod.cost}</strong></span>` : "",
    ].filter(Boolean);
    bar.innerHTML = caps.join(" ");

    const qSel = $("aigQualitySelect");
    if (qSel && Array.isArray(mod.quality_options) && mod.quality_options.length) {
      const curQ = qSel.value;
      qSel.innerHTML = mod.quality_options.map((q) => `<option value="${q}">${q}</option>`).join("");
      if (mod.quality_options.includes(curQ)) qSel.value = curQ;
    }
  }

  async function refreshProvidersFromBackend() {
    const res = await apiJson("/api/ai-generator/providers");
    if (res && Array.isArray(res.providers)) {
      populateModels(res.providers);
    }
    return res.providers || [];
  }

  async function openApiConnectionsModal() {
    const modal = $("aigApiModal");
    const body = $("aigApiModalBody");
    if (!modal || !body) return;
    modal.style.display = "flex";
    body.innerHTML = `<div style="padding:12px;color:#525B4A;">Loading live provider status...</div>`;

    try {
      const providers = await refreshProvidersFromBackend();
      const isAdmin = window.WORKSPACE_MODE !== "customer";
      body.innerHTML = providers.filter((p) => p.id !== "auto").map((p) => {
        const badge = p.is_configured
          ? (p.is_enabled ? `<span class="aig-pill-badge">Connected · Enabled</span>` : `<span class="aig-pill-badge" style="background:#FEF3C7;color:#92400E;">Configured · Disabled</span>`)
          : `<span class="aig-pill-badge" style="background:#FEE2E2;color:#991B1B;">Setup Required</span>`;
        const modelsTxt = (p.models || []).filter((m) => m.type !== "text").map((m) => m.name).join(", ") || "N/A";
        const adminControls = isAdmin ? `
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <input type="password" class="aig-input aig-api-key-input" data-pid="${p.id}" placeholder="${p.masked_key ? ("Saved: " + p.masked_key + " (enter to update)") : ("Enter " + (p.env_var_name || p.id.toUpperCase()) + " key")}" style="flex:1;min-width:200px;" />
            <button type="button" class="aig-btn-ghost" data-api-act="save" data-pid="${p.id}">Save Key</button>
            <button type="button" class="aig-btn-ghost" data-api-act="test" data-pid="${p.id}">Test Connection</button>
            <button type="button" class="aig-btn-ghost" data-api-act="toggle" data-pid="${p.id}" data-enabled="${p.is_enabled ? "1" : "0"}">${p.is_enabled ? "Disable" : "Enable"}</button>
            <button type="button" class="aig-btn-ghost" data-api-act="default" data-pid="${p.id}">${p.is_default ? "Default ✓" : "Set Default"}</button>
          </div>
          <div class="aig-api-msg" id="aigApiMsg_${p.id}" style="font-size:12px;color:#525B4A;"></div>
        ` : `<div style="font-size:12px;color:#525B4A;">Managed by workspace administrator.</div>`;

        return `
          <div class="aig-api-row">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
              <strong>${p.name}</strong>
              ${badge}
            </div>
            <div style="font-size:12px;color:#525B4A;">Models: ${modelsTxt}</div>
            ${adminControls}
          </div>
        `;
      }).join("");

      body.querySelectorAll("[data-api-act]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const pid = btn.dataset.pid;
          const act = btn.dataset.apiAct;
          const msgEl = $(`aigApiMsg_${pid}`);
          const keyEl = body.querySelector(`.aig-api-key-input[data-pid="${pid}"]`);
          const keyVal = keyEl ? keyEl.value.trim() : "";
          try {
            if (msgEl) msgEl.textContent = "Working...";
            if (act === "test") {
              const r = await apiJson("/api/ai/test-connection", { method: "POST", body: JSON.stringify({ provider: pid, api_key: keyVal || undefined }) });
              if (msgEl) msgEl.textContent = r.message || (r.success ? "Connection verified." : "Connection failed.");
            } else if (act === "save") {
              const r = await apiJson("/api/ai/save-config", { method: "POST", body: JSON.stringify({ provider: pid, api_key: keyVal }) });
              if (msgEl) msgEl.textContent = r.message || "Configuration saved.";
              if (keyEl) keyEl.value = "";
            } else if (act === "toggle") {
              const nextEn = btn.dataset.enabled !== "1";
              await apiJson("/api/ai/toggle-provider", { method: "POST", body: JSON.stringify({ provider: pid, enabled: nextEn }) });
            } else if (act === "default") {
              await apiJson("/api/ai/save-config", { method: "POST", body: JSON.stringify({ provider: pid, set_default: true }) });
            }
            await refreshProvidersFromBackend();
            if (act === "toggle" || act === "default" || act === "save") {
              openApiConnectionsModal();
            }
          } catch (err) {
            if (msgEl) msgEl.textContent = err.message || "Action failed.";
          }
        });
      });
    } catch (err) {
      body.innerHTML = `<div style="padding:12px;color:#991B1B;">${err.message || "Failed to load providers."}</div>`;
    }
  }

  function renderPreviousDesigns(items, append) {
    const grid = $("aigPrevDesignsGrid");
    const empty = $("aigPrevEmptyState");
    const loadMoreBtn = $("aigPrevLoadMoreBtn");
    if (!grid) return;
    if (!append) state.prevItems = items;
    else state.prevItems = state.prevItems.concat(items);

    if (state.prevItems.length === 0) {
      grid.innerHTML = "";
      if (empty) empty.style.display = "block";
      if (loadMoreBtn) loadMoreBtn.style.display = "none";
      return;
    }
    if (empty) empty.style.display = "none";

    grid.innerHTML = state.prevItems.map((it, idx) => {
      const dimsTxt = (it.width && it.height) ? `${it.width}×${it.height}` : "";
      const fmtTxt = it.file_format ? `AI · ${it.file_format}` : (it.category || "Artwork");
      const metaParts = [fmtTxt, dimsTxt, it.aspect_ratio || ""].filter(Boolean).join(" · ");
      return `
      <div class="aig-prev-card" data-idx="${idx}">
        <img class="aig-prev-thumb" src="${it.thumbnail_url || it.image_url}" alt="${it.title}" data-action="fullscreen" data-idx="${idx}" loading="lazy" />
        <div class="aig-prev-body">
          <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:6px;">
            <div class="aig-prev-title" title="${it.title || ""}">${it.title || "Packaging Design"}</div>
            <button type="button" class="aig-prev-fav-btn ${it.is_favourite ? "active" : ""}" data-action="fav" data-idx="${idx}" title="Favourite" style="border:1px solid var(--aig-border);background:var(--aig-surface);border-radius:8px;padding:2px 7px;cursor:pointer;flex-shrink:0;">${it.is_favourite ? "♥" : "♡"}</button>
          </div>
          <div class="aig-prev-meta">${metaParts}</div>
          <div class="aig-prev-actions">
            <button type="button" data-action="studio" data-idx="${idx}">Open Studio</button>
            <button type="button" data-action="mockup" data-idx="${idx}">3D Mockup</button>
            <a href="${it.image_url}" download="${it.filename || ("packaging_" + (idx + 1) + ".png")}">Download</a>
            <div class="aig-prev-more-wrap">
              <button type="button" data-more-toggle="${idx}" title="More actions">⋯</button>
              <div class="aig-prev-more-menu" id="aigPrevMore_${idx}">
                <button type="button" data-action="fullscreen" data-idx="${idx}">Inspect Fullscreen</button>
                ${it.prompt ? `<button type="button" data-action="reuse" data-idx="${idx}">Reuse Prompt</button>` : ""}
                <button type="button" data-action="rename" data-idx="${idx}">Rename</button>
                <button type="button" data-action="archive" data-idx="${idx}">Archive</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
    }).join("");

    if (loadMoreBtn) loadMoreBtn.style.display = state.prevHasMore ? "inline-flex" : "none";

    grid.querySelectorAll("[data-more-toggle]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const targetId = `aigPrevMore_${btn.dataset.moreToggle}`;
        grid.querySelectorAll(".aig-prev-more-menu").forEach((m) => {
          if (m.id !== targetId) m.classList.remove("open");
        });
        const menu = $(targetId);
        if (menu) menu.classList.toggle("open");
      });
    });
    document.addEventListener("click", () => {
      grid.querySelectorAll(".aig-prev-more-menu.open").forEach((m) => m.classList.remove("open"));
    }, { once: true });

    grid.querySelectorAll("[data-action]").forEach((el) => {
      el.addEventListener("click", async () => {
        const item = state.prevItems[Number(el.dataset.idx)];
        if (!item) return;
        const act = el.dataset.action;
        if (act === "reuse") {
          $("aigPromptInput").value = item.prompt || "";
          window.scrollTo({ top: 0, behavior: "smooth" });
        } else if (act === "fullscreen") {
          openLightbox(item.image_url, `${item.title} (${item.width || "?"}×${item.height || "?"})`);
        } else if (act === "mockup") {
          loadExistingDesignIntoStudio(item);
        } else if (act === "fav" && item.design_id) {
          const res = await apiJson(`/api/ai-generator/results/${encodeURIComponent(item.design_id)}/favourite`, { method: "POST" });
          item.is_favourite = !!res.is_favourite;
          el.classList.toggle("active", item.is_favourite);
          el.textContent = item.is_favourite ? "♥" : "♡";
        } else if (act === "rename" && item.design_id) {
          const nextTitle = window.prompt("Rename packaging design:", item.title || "");
          if (nextTitle && nextTitle.trim()) {
            const res = await apiJson(`/api/ai-generator/results/${encodeURIComponent(item.design_id)}/rename`, {
              method: "POST",
              body: JSON.stringify({ title: nextTitle.trim() }),
            });
            item.title = res.title;
            fetchPreviousDesigns(false).catch(() => {});
          }
        } else if (act === "archive" && item.design_id) {
          await apiJson(`/api/ai-generator/results/${encodeURIComponent(item.design_id)}/archive`, { method: "POST" });
          fetchPreviousDesigns(false).catch(() => {});
        } else if (act === "studio") {
          if (item.project_id) {
            const base = window.WORKSPACE_MODE === "customer" ? "/customer/studio" : "/design-studio";
            window.location.href = `${base}?project_id=${encodeURIComponent(item.project_id)}`;
          } else {
            await openImageInStudio(item.image_url, item.title, item.width_mm, item.height_mm, { session_id: item.design_id || "" });
          }
        }
      });
    });
  }

  async function fetchPreviousDesigns(append, refreshFolder) {
    const q = ($("aigPrevSearchInput") && $("aigPrevSearchInput").value) || "";
    const cat = ($("aigPrevCatSelect") && $("aigPrevCatSelect").value) || "all";
    const sort = ($("aigPrevSortSelect") && $("aigPrevSortSelect").value) || "newest";
    const page = append ? state.prevPage + 1 : 1;
    const refQ = refreshFolder ? "&refresh=1" : "";
    const data = await apiJson(`/api/ai-generator/previous-designs?q=${encodeURIComponent(q)}&category=${encodeURIComponent(cat)}&sort=${encodeURIComponent(sort)}&page=${page}&limit=18${refQ}`);
    state.prevPage = data.page || page;
    state.prevHasMore = !!data.has_more;
    if ($("aigPrevCountBadge")) $("aigPrevCountBadge").textContent = `${data.total || 0} designs`;
    renderPreviousDesigns(data.items || [], append);
  }

  function openLightbox(url, caption) {
    $("aigLightboxImg").src = url;
    $("aigLightboxCaption").textContent = caption || "Packaging Preview";
    $("aigLightboxModal").style.display = "flex";
  }

  function loadExistingDesignIntoStudio(item) {
    state.session = {
      id: item.id,
      title: item.title,
      category: item.category || "product_label",
      aspect_ratio: item.aspect_ratio || "3:1",
      width_mm: item.width_mm || 245,
      height_mm: item.height_mm || 95,
      concepts: [{
        concept_id: "existing_1",
        image_url: item.image_url,
        provider: item.source || "database",
        model: "saved",
      }],
      revisions: [],
    };
    state.activeConcept = state.session.concepts[0];
    state.activeImageUrl = item.image_url;
    revealValidResults(state.session);
    $("aigResultsWorkspace").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function openImageInStudio(imageUrl, title, widthMm, heightMm, extra) {
    const ex = extra || {};
    const data = await apiJson("/api/ai-generator/open-in-studio", {
      method: "POST",
      body: JSON.stringify({
        session_id: ex.session_id || (state.session ? state.session.id : ""),
        project_id: ex.project_id || "",
        image_url: imageUrl,
        title: title || "AI Packaging Design",
        width_mm: widthMm || toMm(state.widthVal, state.unit),
        height_mm: heightMm || toMm(state.heightVal, state.unit),
        packaging_config: ex.packaging_config || state.packagingConfig,
      }),
    });
    if (data.redirect_url) window.location.href = data.redirect_url;
  }

  /* ── Conditional Three.js 3D Packaging Studio (Strictly Lazy) ────────── */
  function loadThreeJs() {
    const loadScript = (src) => new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = res;
      s.onerror = () => rej(new Error(`Failed to load ${src}`));
      document.head.appendChild(s);
    });
    if (window.THREE && window.THREE.OrbitControls) {
      state.three.loaded = true;
      return Promise.resolve();
    }
    if (state.three.loading) {
      return new Promise((res) => {
        const iv = setInterval(() => {
          if (window.THREE && window.THREE.OrbitControls) {
            clearInterval(iv);
            state.three.loaded = true;
            res();
          }
        }, 60);
      });
    }
    state.three.loading = true;
    const ensureCore = window.THREE
      ? Promise.resolve()
      : loadScript("https://cdn.jsdelivr.net/npm/three@0.128.0/build/three.min.js");
    return ensureCore
      .then(() => (window.THREE.OrbitControls ? Promise.resolve() : loadScript("https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js")))
      .then(() => { state.three.loaded = true; state.three.loading = false; })
      .catch((err) => { state.three.loading = false; throw err; });
  }

  function dispose3DStudio() {
    const t = state.three;
    if (t.animId) cancelAnimationFrame(t.animId);
    t.animId = null;
    if (t.group) {
      t.group.traverse((obj) => {
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) {
          if (obj.material.map) obj.material.map.dispose();
          obj.material.dispose();
        }
      });
    }
    if (t.renderer) { t.renderer.dispose(); t.renderer = null; }
    t.scene = null; t.camera = null; t.group = null;
    const vp = $("aig3dViewport");
    if (vp) vp.innerHTML = "";
  }

  function buildSingleContainerMesh(THREE, spec, labelTex, bodyColorHex, capColorHex, matType) {
    const container = new THREE.Group();
    const isGoldFoil = matType === "gold_foil";
    const rough = matType === "glossy_plastic" ? 0.16 : isGoldFoil ? 0.24 : matType === "metallic_foil" ? 0.28 : matType === "kraft_paper" ? 0.85 : 0.62;
    const metal = isGoldFoil ? 0.82 : matType === "metallic_foil" ? 0.72 : 0.08;
    const resolvedBodyCol = isGoldFoil ? "#d4af37" : bodyColorHex;
    const bodyMat = new THREE.MeshStandardMaterial({ color: resolvedBodyCol, roughness: rough, metalness: metal });
    const capMat = new THREE.MeshStandardMaterial({ color: capColorHex, roughness: 0.42, metalness: 0.14 });
    const labelMat = labelTex
      ? new THREE.MeshStandardMaterial({ map: labelTex, roughness: matType === "glossy_plastic" ? 0.18 : isGoldFoil ? 0.28 : 0.48, metalness: isGoldFoil ? 0.42 : matType === "metallic_foil" ? 0.35 : 0.05 })
      : bodyMat;

    const pkgType = String(spec.packaging_type || "jar").toLowerCase();
    const styleLow = String(spec.style || "").toLowerCase();
    const modelIdLow = String(spec.model_id || "").toLowerCase();
    const scale = 0.011; // mm -> scene units (~248mm tall -> 2.72 units)

    container.userData.modelId = spec.model_id || "";
    container.userData.capacity = spec.capacity || "";

    const isFlex = pkgType === "pouch" || pkgType === "sachet" || pkgType === "stick_pack"
      || styleLow.includes("pouch") || styleLow.includes("sachet") || styleLow.includes("stick_pack");
    const isCarton = pkgType === "box" || pkgType === "carton" || styleLow.includes("carton") || styleLow.includes("display_box") || modelIdLow.includes("carton");
    const isBottle = !isFlex && !isCarton && (
      pkgType === "bottle" || styleLow.includes("bottle") || modelIdLow.includes("bottle")
    );

    if (isFlex && window.GomziFlexiblePackaging) {
      const flexCat = (pkgType === "pouch") ? "pouch" : "sachet";
      const resolvedStyle = (!spec.style || spec.style === "sachet") ? "four_side_seal" : spec.style;
      const flexPreset = {
        w: spec.w_mm || spec.dia_mm || (flexCat === "sachet" ? 70 : 160),
        h: spec.h_mm || (flexCat === "sachet" ? 110 : 240),
        depth: spec.depth_mm || (flexCat === "sachet" ? 14 : 78),
        style: resolvedStyle,
      };
      const flexGrp = window.GomziFlexiblePackaging.buildFlexiblePackagingGroup(THREE, flexCat, flexPreset, flexPreset.style);
      const ratio = scale / window.GomziFlexiblePackaging.WORLD_SCALE;
      flexGrp.scale.set(ratio, ratio, ratio);
      let flexLabelMat = labelMat;
      if (labelTex) {
        const flexTex = labelTex.clone();
        flexTex.flipY = false;
        flexTex.needsUpdate = true;
        flexLabelMat = labelMat.clone();
        flexLabelMat.map = flexTex;
        flexLabelMat.needsUpdate = true;
      }
      flexGrp.traverse((node) => {
        if (!node.isMesh) return;
        const slot = node.userData?.slotKey;
        const role = node.userData?.materialRole;
        node.material = (role === "printable" && (slot === "front" || slot === "back")) ? flexLabelMat : bodyMat;
      });
      container.userData.packagingCategory = flexCat;
      container.add(flexGrp);
    } else if (isCarton && window.GomziParametricCartons) {
      const cartonGrp = window.GomziParametricCartons.buildParametricCartonGroup(THREE, spec, {
        bodyMat,
        labelMat,
      });
      container.userData.packagingCategory = "box";
      container.add(cartonGrp);
    } else if (isCarton || isFlex) {
      const w = (spec.w_mm || 160) * scale;
      const h = (spec.h_mm || 240) * scale;
      const d = Math.max(0.18, (spec.depth_mm || 65) * scale * (pkgType === "sachet" ? 0.7 : 0.85));
      const bodyGeo = new THREE.BoxGeometry(w, h, d);
      const body = new THREE.Mesh(bodyGeo, bodyMat);
      container.add(body);

      const lblGeo = new THREE.PlaneGeometry(w * 0.94, h * 0.88);
      const frontLbl = new THREE.Mesh(lblGeo, labelMat);
      frontLbl.position.z = d / 2 + 0.012;
      container.add(frontLbl);

      const backLbl = new THREE.Mesh(lblGeo, labelMat);
      backLbl.position.z = -(d / 2 + 0.012);
      backLbl.rotation.y = Math.PI;
      container.add(backLbl);
      container.userData.packagingCategory = isCarton ? "box" : pkgType;
    } else if (isBottle && window.GomziParametricBottles) {
      let bottleLabelMat = labelMat;
      if (labelTex) {
        const bTex = labelTex.clone();
        bTex.flipY = false;
        bTex.needsUpdate = true;
        bottleLabelMat = labelMat.clone();
        bottleLabelMat.map = bTex;
        bottleLabelMat.needsUpdate = true;
      }
      const bottleGrp = window.GomziParametricBottles.buildParametricBottleGroup(THREE, spec, spec.style, {
        bodyMat,
        lidMat: capMat,
        labelMat: bottleLabelMat,
      });
      const ratio = scale / window.GomziParametricBottles.WORLD_SCALE;
      bottleGrp.scale.set(ratio, ratio, ratio);
      container.userData.packagingCategory = "bottle";
      container.add(bottleGrp);
    } else if (window.GomziParametricJars) {
      const jarPreset = {
        dia: spec.dia_mm || 138,
        h: spec.h_mm || 208,
        shoulder_h: spec.shoulder_h_mm || 26,
        cap_h: spec.cap_h_mm || 29,
        cap_dia: spec.cap_dia_mm || 118,
        neck_dia: spec.neck_dia_mm || 110,
        style: spec.style || "broad_shoulder",
      };
      let jarLabelMat = labelMat;
      if (labelTex) {
        const jarTex = labelTex.clone();
        jarTex.flipY = false;
        jarTex.needsUpdate = true;
        jarLabelMat = labelMat.clone();
        jarLabelMat.map = jarTex;
        jarLabelMat.needsUpdate = true;
      }
      const jarGrp = window.GomziParametricJars.buildParametricJarGroup(THREE, jarPreset, jarPreset.style, {
        bodyMat,
        lidMat: capMat,
        labelMat: jarLabelMat,
      });
      const ratio = scale / window.GomziParametricJars.WORLD_SCALE;
      jarGrp.scale.set(ratio, ratio, ratio);
      container.userData.packagingCategory = "jar";
      container.add(jarGrp);
    } else {
      const r = ((spec.dia_mm || 150) * scale) / 2;
      const totalH = (spec.h_mm || 248) * scale;
      const capH = (spec.cap_h_mm || 30) * scale;
      const shoulderH = (spec.shoulder_h_mm || 28) * scale;
      const capR = ((spec.cap_dia_mm || 124) * scale) / 2;
      const neckR = ((spec.neck_dia_mm || 118) * scale) / 2;
      const bodyH = Math.max(0.5, totalH - capH - shoulderH);

      const body = new THREE.Mesh(new THREE.CylinderGeometry(r, r * 0.98, bodyH, 64), bodyMat);
      body.position.y = -capH * 0.35;
      container.add(body);

      const shoulder = new THREE.Mesh(new THREE.CylinderGeometry(neckR, r, shoulderH, 64), bodyMat);
      shoulder.position.y = body.position.y + bodyH / 2 + shoulderH / 2;
      container.add(shoulder);

      const cap = new THREE.Mesh(new THREE.CylinderGeometry(capR, capR, capH, 64), capMat);
      cap.position.y = shoulder.position.y + shoulderH / 2 + capH / 2;
      container.add(cap);

      const wrapH = bodyH * 0.9;
      const wrapGeo = new THREE.CylinderGeometry(r + 0.012, r * 0.98 + 0.012, wrapH, 72, 1, true);
      const wrapMesh = new THREE.Mesh(wrapGeo, labelMat);
      wrapMesh.position.y = body.position.y;
      wrapMesh.rotation.y = -Math.PI / 2;
      container.add(wrapMesh);
    }
    return container;
  }

  function disposeObject3D(root) {
    if (!root) return;
    root.traverse((node) => {
      if (node.geometry && typeof node.geometry.dispose === "function") node.geometry.dispose();
      const mats = Array.isArray(node.material) ? node.material : [node.material];
      mats.forEach((m) => {
        if (!m) return;
        if (m.map && typeof m.map.dispose === "function") m.map.dispose();
        if (typeof m.dispose === "function") m.dispose();
      });
    });
  }

  function fitGroupToCamera(group, camera, padding = 1.18) {
    if (!group || !camera || !window.THREE) return;
    if (window.Gomzi3DCore) {
      const res = window.Gomzi3DCore.fitObjectToCamera(group, camera, state.three.controls, padding);
      if (res) {
        state.three.zoomDist = res.distance;
        state.three.modelCenter = res.center.clone();
        state.three.modelRadius = res.radius;
      }
      return;
    }
    const THREE = window.THREE;
    group.updateWorldMatrix(true, true);
    const box = new THREE.Box3().setFromObject(group);
    if (box.isEmpty()) return;
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const radius = sphere.radius;
    if (!Number.isFinite(radius) || radius <= 0) return;

    const vFov = THREE.MathUtils.degToRad(camera.fov);
    const hFov = 2 * Math.atan(Math.tan(vFov / 2) * (camera.aspect || 1));
    const halfFov = Math.min(vFov, hFov) / 2;
    const dist = (radius * padding) / Math.max(0.05, Math.sin(halfFov));
    state.three.zoomDist = dist;
    state.three.modelCenter = sphere.center.clone();
    state.three.modelRadius = radius;

    const dir = new THREE.Vector3(0, 0.08, 1).normalize();
    camera.position.copy(sphere.center).addScaledVector(dir, dist);
    camera.near = Math.max(radius / 1000, 0.01);
    camera.far = dist + radius * 50;
    camera.updateProjectionMatrix();

    if (state.three.controls) {
      state.three.controls.target.copy(sphere.center);
      state.three.controls.minDistance = Math.max(0.15, radius * 0.55);
      state.three.controls.maxDistance = Math.max(dist * 4.5, radius * 12);
      state.three.controls.update();
      if (typeof state.three.controls.saveState === "function") {
        state.three.controls.saveState();
      }
    } else {
      camera.lookAt(sphere.center);
    }
  }

  function rebuild3DPackagingMesh() {
    const t = state.three;
    if (!t.loaded || !t.scene || !t.group || !window.THREE) return;
    const THREE = window.THREE;

    const buildToken = (t.buildToken = (t.buildToken || 0) + 1);
    const specSnapshot = Object.assign({}, state.packagingConfig);
    const presSnapshot = t.presentation || "single";
    const modelSnapshot = getSelectedModel();

    const bodyCol = ($("aig3dBodyColor") && $("aig3dBodyColor").value) || "#18181b";
    const capCol = ($("aig3dCapColor") && $("aig3dCapColor").value) || "#111827";
    const matType = ($("aig3dMaterialSelect") && $("aig3dMaterialSelect").value) || "matte_plastic";

    const buildWithTexture = (rawTex) => {
      if (buildToken !== t.buildToken) {
        if (rawTex && typeof rawTex.dispose === "function") rawTex.dispose();
        return;
      }

      let tex = rawTex;
      if (tex) {
        tex.colorSpace = THREE.SRGBColorSpace;
        if (window.Gomzi3DCore && typeof window.Gomzi3DCore.createFittedLabelTexture === "function") {
          const fitRes = window.Gomzi3DCore.createFittedLabelTexture(
            THREE,
            tex,
            specSnapshot.label_w_mm || specSnapshot.w_mm || specSnapshot.dia_mm || 100,
            specSnapshot.label_h_mm || specSnapshot.h_mm || 100,
            matType === "gold_foil" ? "#c6a34b" : bodyCol,
            "fit"
          );
          if (fitRes && fitRes.texture) {
            if (fitRes.texture !== tex && typeof tex.dispose === "function") tex.dispose();
            tex = fitRes.texture;
          }
          const label3d = $("aig3dSpecLabel");
          if (label3d && modelSnapshot) {
            const baseTxt = `${modelSnapshot.name} (${specSnapshot.capacity}) · ${Math.round(specSnapshot.dia_mm || specSnapshot.w_mm || 0)}×${Math.round(specSnapshot.h_mm || 0)} mm`;
            label3d.textContent = fitRes && fitRes.warning ? `${baseTxt} · ${fitRes.warning}` : baseTxt;
          }
        }
      }

      const candidateItems = [];
      if (presSnapshot === "front_back") {
        const left = buildSingleContainerMesh(THREE, specSnapshot, tex, bodyCol, capCol, matType);
        const right = buildSingleContainerMesh(THREE, specSnapshot, tex, bodyCol, capCol, matType);
        right.rotation.y = Math.PI;
        const lb = new THREE.Box3().setFromObject(left);
        const rb = new THREE.Box3().setFromObject(right);
        const lw = lb.isEmpty() ? 1.2 : (lb.max.x - lb.min.x);
        const rw = rb.isEmpty() ? 1.2 : (rb.max.x - rb.min.x);
        const gap = Math.max(0.25, Math.min(lw, rw) * 0.22);
        if (!lb.isEmpty()) left.position.y -= lb.min.y;
        if (!rb.isEmpty()) right.position.y -= rb.min.y;
        left.position.x = -(lw * 0.5 + gap * 0.5);
        right.position.x = (rw * 0.5 + gap * 0.5);
        candidateItems.push(left, right);
      } else if (presSnapshot === "lineup") {
        const caps = (modelSnapshot && modelSnapshot.capacities) || [specSnapshot];
        const picks = caps.length >= 3 ? [caps[0], caps[Math.floor(caps.length / 2)], caps[caps.length - 1]] : [specSnapshot];
        const built = picks.map((sp) => {
          const item = buildSingleContainerMesh(THREE, sp, tex, bodyCol, capCol, matType);
          const itemBox = new THREE.Box3().setFromObject(item);
          if (!itemBox.isEmpty()) item.position.y -= itemBox.min.y;
          const w = itemBox.isEmpty() ? 1.0 : Math.max(0.25, itemBox.max.x - itemBox.min.x);
          return { item, w };
        });
        const gaps = built.slice(0, -1).map((b, idx) => Math.max(0.24, Math.min(b.w, built[idx + 1].w) * 0.22));
        const totalW = built.reduce((s, b) => s + b.w, 0) + gaps.reduce((s, g) => s + g, 0);
        let cursorX = -totalW * 0.5;
        built.forEach((b, idx) => {
          b.item.position.x = cursorX + b.w * 0.5;
          candidateItems.push(b.item);
          cursorX += b.w + (gaps[idx] || 0);
        });
      } else {
        const single = buildSingleContainerMesh(THREE, specSnapshot, tex, bodyCol, capCol, matType);
        const sb = new THREE.Box3().setFromObject(single);
        if (!sb.isEmpty()) single.position.y -= sb.min.y;
        candidateItems.push(single);
      }

      // Validate candidate geometry before atomic swap
      if (window.Gomzi3DCore && typeof window.Gomzi3DCore.validateGroup === "function") {
        for (const item of candidateItems) {
          const errs = window.Gomzi3DCore.validateGroup(item);
          if (errs.length > 0) {
            console.warn("3D candidate validation failed:", errs);
            candidateItems.forEach((c) => disposeObject3D(c));
            return;
          }
        }
      }

      // Atomic swap: only dispose previous model AFTER validated candidate is ready
      while (t.group.children.length > 0) {
        const ch = t.group.children[0];
        t.group.remove(ch);
        disposeObject3D(ch);
      }
      candidateItems.forEach((item) => t.group.add(item));
      t.activeModelId = specSnapshot.model_id || "";
      t.activeCategory = candidateItems[0]?.userData?.packagingCategory || specSnapshot.packaging_type || "";
      fitGroupToCamera(t.group, t.camera, presSnapshot === "lineup" ? 1.12 : 1.18);
    };

    if (state.activeImageUrl) {
      const loader = new THREE.TextureLoader();
      loader.setCrossOrigin("anonymous");
      loader.load(state.activeImageUrl, (tex) => buildWithTexture(tex), undefined, () => buildWithTexture(null));
    } else {
      buildWithTexture(null);
    }
  }

  async function initOrUpdate3DStudio() {
    const vp = $("aig3dViewport");
    if (!vp || !state.activeImageUrl) return;
    await loadThreeJs();
    const THREE = window.THREE;

    if (!state.three.renderer) {
      const w = vp.clientWidth || 440;
      const h = vp.clientHeight || 380;
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(36, w / h, 0.1, 100);
      camera.position.set(0, 0.4, 5.0);

      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
      renderer.setSize(w, h);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      if ("outputColorSpace" in renderer && THREE.SRGBColorSpace) {
        renderer.outputColorSpace = THREE.SRGBColorSpace;
      }
      if (THREE.ACESFilmicToneMapping !== undefined) {
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 0.88;
      }
      vp.innerHTML = "";
      vp.appendChild(renderer.domElement);

      if (window.Gomzi3DCore && typeof window.Gomzi3DCore.createStudioEnvironment === "function") {
        const envTex = window.Gomzi3DCore.createStudioEnvironment(THREE, renderer);
        if (envTex) scene.environment = envTex;
      }

      renderer.domElement.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        state.three.contextLost = true;
        const lbl = $("aig3dSpecLabel");
        if (lbl) lbl.textContent = "WebGL context lost — restoring 3D preview...";
      }, false);
      renderer.domElement.addEventListener("webglcontextrestored", () => {
        state.three.contextLost = false;
        if (window.Gomzi3DCore && typeof window.Gomzi3DCore.createStudioEnvironment === "function") {
          const envTex = window.Gomzi3DCore.createStudioEnvironment(THREE, renderer);
          if (envTex) scene.environment = envTex;
        }
        rebuild3DPackagingMesh();
      }, false);

      scene.add(new THREE.AmbientLight(0xffffff, 0.55));
      if (typeof THREE.HemisphereLight === "function") {
        scene.add(new THREE.HemisphereLight(0xffffff, 0xe8efe0, 0.5));
      }
      const key = new THREE.DirectionalLight(0xffffff, 1.15);
      key.position.set(4, 6, 5);
      scene.add(key);
      const rim = new THREE.DirectionalLight(0xddebc0, 0.65);
      rim.position.set(-4, 3, -4);
      scene.add(rim);

      const group = new THREE.Group();
      scene.add(group);

      let controls = null;
      if (typeof THREE.OrbitControls === "function") {
        controls = new THREE.OrbitControls(camera, renderer.domElement);
        controls.enabled = true;
        controls.enableZoom = true;
        controls.enableRotate = true;
        controls.enablePan = true;
        controls.enableDamping = true;
        controls.dampingFactor = 0.08;
        controls.zoomSpeed = 1.0;
        controls.rotateSpeed = 0.8;
        controls.panSpeed = 0.8;
        controls.autoRotate = Boolean(state.three.autoSpin);
        controls.autoRotateSpeed = 2.0;
      }

      vp.style.touchAction = "none";
      renderer.domElement.style.touchAction = "none";
      renderer.domElement.style.display = "block";
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";

      state.three.scene = scene;
      state.three.camera = camera;
      state.three.renderer = renderer;
      state.three.group = group;
      state.three.controls = controls;

      const syncRendererSize = () => {
        const cw = vp.clientWidth;
        const ch = vp.clientHeight;
        if (cw <= 20 || ch <= 20 || !state.three.renderer || !state.three.camera) return;
        const pr = Math.min(window.devicePixelRatio || 1, 2);
        const effPr = Math.min(pr, Math.sqrt((3840 * 2160) / (cw * ch)));
        state.three.renderer.setPixelRatio(effPr);
        state.three.renderer.setSize(cw, ch, false);
        state.three.camera.aspect = cw / ch;
        state.three.camera.updateProjectionMatrix();
        if (state.three.group && state.three.group.children.length > 0) {
          fitGroupToCamera(state.three.group, state.three.camera, state.three.presentation === "lineup" ? 1.08 : 1.12);
        }
      };
      window._aigResize3dViewport = syncRendererSize;
      if (typeof ResizeObserver !== "undefined") {
        const ro = new ResizeObserver(() => syncRendererSize());
        ro.observe(vp);
      }

      window._aig3dZoomBy = (factor) => {
        if (window.Gomzi3DCore) {
          return window.Gomzi3DCore.zoomCameraBy(state.three.camera, state.three.controls, factor);
        }
        return false;
      };

      window._aig3dSetCameraPreset = (cam) => {
        if (window.Gomzi3DCore) {
          return window.Gomzi3DCore.setCameraPreset(state.three.camera, state.three.controls, cam, state.three.zoomDist || 4.0);
        }
        return false;
      };

      window._aig3dResetView = () => {
        state.three.autoSpin = false;
        if (state.three.controls) state.three.controls.autoRotate = false;
        $("aig3dSpinBtn")?.classList.remove("active");
        if (state.three.group && state.three.camera) {
          fitGroupToCamera(state.three.group, state.three.camera, state.three.presentation === "lineup" ? 1.12 : 1.18);
        }
      };

      window._aig3dToggleFullscreen = () => {
        const card = $("aig3dCard") || vp;
        if (!document.fullscreenElement && card.requestFullscreen) {
          card.requestFullscreen().catch(() => $("aig3dExpandBtn")?.click());
        } else if (document.fullscreenElement && document.exitFullscreen) {
          document.exitFullscreen().catch(() => {});
        } else {
          $("aig3dExpandBtn")?.click();
        }
      };

      window._aigGet3dDiagnostics = () => {
        if (window.Gomzi3DCore && state.three.renderer) {
          const base = window.Gomzi3DCore.getDiagnostics(state.three.renderer, state.three.scene, state.three.camera, state.three.controls, state.three.group);
          return Object.assign({}, base, {
            buildId: window.Gomzi3DCore.BUILD_ID || "v13.0",
            selectedModelId: state.selectedModelId || "",
            selectedCapacity: state.selectedCapacity || "",
            activeModelId: state.three.activeModelId || "",
            activeCategory: state.three.activeCategory || "",
          });
        }
        return null;
      };

      vp.addEventListener("dblclick", () => window._aig3dResetView());

      const animate = () => {
        state.three.animId = requestAnimationFrame(animate);
        if (state.three.controls) {
          state.three.controls.autoRotate = Boolean(state.three.autoSpin);
          state.three.controls.update();
        }
        renderer.render(scene, camera);
      };
      animate();
    }
    rebuild3DPackagingMesh();
  }

  function revealValidResults(session) {
    const ws = $("aigResultsWorkspace");
    const card3d = $("aig3dCard");
    if (!ws || !session || !session.concepts || !session.concepts.length) return;

    ws.classList.add("visible");
    ws.setAttribute("aria-hidden", "false");
    if (card3d) card3d.style.display = "block";

    const strip = $("aigConceptsGrid");
    strip.innerHTML = session.concepts.map((c, idx) => `
      <div class="aig-concept-tile ${c.concept_id === (state.activeConcept && state.activeConcept.concept_id) ? "active" : ""}" data-cid="${c.concept_id}">
        <img src="${c.image_url}" alt="Concept ${idx + 1}" />
        <div class="aig-concept-tile-meta">Concept ${idx + 1} · ${c.provider}</div>
      </div>
    `).join("");

    strip.querySelectorAll(".aig-concept-tile").forEach((tile) => {
      tile.addEventListener("click", () => {
        const found = session.concepts.find((c) => c.concept_id === tile.dataset.cid);
        if (!found) return;
        state.activeConcept = found;
        state.activeImageUrl = found.image_url;
        $("aigActivePreviewImg").src = found.image_url;
        strip.querySelectorAll(".aig-concept-tile").forEach((t) => t.classList.toggle("active", t === tile));
        initOrUpdate3DStudio();
      });
    });

    const active = state.activeConcept || session.concepts[0];
    state.activeConcept = active;
    state.activeImageUrl = active.image_url;
    $("aigActivePreviewImg").src = active.image_url;
    $("aigActiveMeta").textContent = `${session.title || "Packaging Concept"} · ${session.aspect_ratio || state.aspectRatio} (${session.width_mm || 300}×${session.height_mm || 100} mm)`;

    initOrUpdate3DStudio();
    if (typeof window._setSigViewMode === "function") {
      window._setSigViewMode("3d");
    }
  }

  async function handleGenerate() {
    const prompt = ($("aigPromptInput").value || "").trim();
    if (!prompt) {
      setStatus("FAILED", "Please describe your packaging design first.", true);
      return;
    }

    const genBtn = $("aigGenerateBtn");
    genBtn.disabled = true;
    setStatus("GENERATING", "Generating flat print-ready packaging concepts...", false);

    try {
      const modelVal = $("aigModelSelect").value || "auto";
      let provider = "auto", model = "";
      if (modelVal.includes("::")) [provider, model] = modelVal.split("::");

      const wMm = toMm($("aigWidthInput").value, $("aigUnitSelect").value);
      const hMm = toMm($("aigHeightInput").value, $("aigUnitSelect").value);
      const ratioStr = state.aspectRatio === "custom" ? `${(wMm / Math.max(1, hMm)).toFixed(2)}:1` : state.aspectRatio;

      const data = await apiJson("/api/ai-generator/generate", {
        method: "POST",
        body: JSON.stringify({
          prompt,
          category: state.category,
          style_preset: state.stylePreset,
          mode: $("aigModeSelect").value,
          provider,
          model,
          aspect_ratio: ratioStr,
          quality: $("aigQualitySelect").value,
          concepts_count: Number($("aigConceptsSelect").value || 2),
          negative_prompt: $("aigNegativeInput").value,
          reference_images: state.referenceImages,
          brand_lock: $("aigBrandLockCheck").checked,
          width_mm: wMm,
          height_mm: hMm,
          packaging_config: state.packagingConfig,
          product_info: {
            brand_name: $("aigProdBrand").value,
            product_name: $("aigProdName").value,
            flavour: $("aigProdFlavour").value,
            net_weight: $("aigProdWeight").value,
            key_claims: $("aigProdClaims").value,
            nutrition_highlights: $("aigProdNutrition").value,
          },
        }),
      });

      state.session = data.session;
      state.activeConcept = data.session.concepts[0];
      setStatus("COMPLETED", "Ready", false);
      revealValidResults(data.session);
      fetchPreviousDesigns(false).catch(() => {});
    } catch (err) {
      setStatus("FAILED", err.message || "Generation failed.", true);
    } finally {
      genBtn.disabled = false;
    }
  }

  function initVoiceToPrompt() {
    const voiceBtn = $("aigVoiceBtn");
    const panel = $("aigVoicePanel");
    const startBtn = $("aigVoiceStartBtn");
    const stopBtn = $("aigVoiceStopBtn");
    const cancelBtn = $("aigVoiceCancelBtn");
    const retryBtn = $("aigVoiceRetryBtn");
    const appendBtn = $("aigVoiceAppendBtn");
    const replaceBtn = $("aigVoiceReplaceBtn");
    const enhanceBtn = $("aigVoiceEnhanceBtn");
    const langSel = $("aigVoiceLangSelect");
    const badge = $("aigVoiceStateBadge");
    const statusTxt = $("aigVoiceStatusText");
    const timerEl = $("aigVoiceTimer");
    const transcriptEl = $("aigVoiceTranscript");
    const waveCanvas = $("aigVoiceWaveCanvas");
    if (!voiceBtn || !panel) return;

    const vState = {
      status: "IDLE",
      recognition: null,
      mediaRecorder: null,
      mediaStream: null,
      audioCtx: null,
      analyser: null,
      waveAnimId: null,
      timerId: null,
      seconds: 0,
      chunks: [],
      finalTranscript: "",
      interimTranscript: "",
      cancelled: false,
      manualStop: false,
      recPermanentError: false,
    };

    function setVoiceUI(nextStatus, message) {
      vState.status = nextStatus;
      if (badge) badge.textContent = nextStatus;
      if (statusTxt && message) statusTxt.textContent = message;
      const isLive = nextStatus === "LISTENING" || nextStatus === "REQUESTING PERMISSION";
      if (startBtn) startBtn.style.display = isLive ? "none" : "inline-flex";
      if (stopBtn) stopBtn.style.display = isLive ? "inline-flex" : "none";
      if (cancelBtn) cancelBtn.style.display = isLive ? "inline-flex" : "none";
      voiceBtn.classList.toggle("active", isLive);
    }

    function drawIdleWave() {
      if (!waveCanvas) return;
      const ctx = waveCanvas.getContext("2d");
      ctx.clearRect(0, 0, waveCanvas.width, waveCanvas.height);
      ctx.strokeStyle = "#E2E6DB";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, waveCanvas.height / 2);
      ctx.lineTo(waveCanvas.width, waveCanvas.height / 2);
      ctx.stroke();
    }

    function drawLiveWave() {
      if (!waveCanvas || !vState.analyser) return;
      const ctx = waveCanvas.getContext("2d");
      const buf = new Uint8Array(vState.analyser.frequencyBinCount);
      const render = () => {
        if (vState.status !== "LISTENING") return;
        vState.waveAnimId = requestAnimationFrame(render);
        vState.analyser.getByteTimeDomainData(buf);
        ctx.clearRect(0, 0, waveCanvas.width, waveCanvas.height);
        ctx.strokeStyle = "#65852F";
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        const slice = waveCanvas.width / buf.length;
        for (let i = 0; i < buf.length; i++) {
          const y = (buf[i] / 128.0) * (waveCanvas.height / 2);
          if (i === 0) ctx.moveTo(0, y);
          else ctx.lineTo(i * slice, y);
        }
        ctx.stroke();
      };
      render();
    }

    function cleanupAudioResources() {
      if (vState.waveAnimId) cancelAnimationFrame(vState.waveAnimId);
      vState.waveAnimId = null;
      if (vState.timerId) clearInterval(vState.timerId);
      vState.timerId = null;
      if (vState.recognition) {
        try { vState.recognition.onend = null; vState.recognition.stop(); } catch (_) {}
        vState.recognition = null;
      }
      if (vState.mediaRecorder && vState.mediaRecorder.state !== "inactive") {
        try { vState.mediaRecorder.stop(); } catch (_) {}
      }
      if (vState.mediaStream) {
        vState.mediaStream.getTracks().forEach((t) => { try { t.stop(); } catch (_) {} });
        vState.mediaStream = null;
      }
      if (vState.audioCtx) {
        try { vState.audioCtx.close(); } catch (_) {}
        vState.audioCtx = null;
      }
      vState.analyser = null;
      drawIdleWave();
    }

    async function transcribeViaBackend(blob) {
      setVoiceUI("PROCESSING", "Processing audio with backend speech engine...");
      try {
        const fd = new FormData();
        fd.append("audio", blob, "voice.webm");
        fd.append("language", (langSel && langSel.value) || "gu-IN");
        const meta = document.querySelector('meta[name="csrf-token"]');
        const headers = meta && meta.content ? { "X-CSRFToken": meta.content } : {};
        const resp = await fetch("/api/ai-generator/transcribe", {
          method: "POST",
          credentials: "same-origin",
          headers,
          body: fd,
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.success || !data.transcript) {
          throw new Error(data.error || "Could not transcribe audio.");
        }
        transcriptEl.value = data.transcript;
        applyTranscriptToPrompt(false);
        setVoiceUI("PROMPT UPDATED", `Transcribed via ${data.engine || "backend"} (${data.language || ""}) & added to prompt.`);
      } catch (err) {
        setVoiceUI("FAILED", err.message || "Backend transcription failed.");
      }
    }

    async function startVoiceCapture() {
      panel.classList.add("open");
      vState.cancelled = false;
      vState.manualStop = false;
      vState.recPermanentError = false;
      vState.finalTranscript = "";
      vState.interimTranscript = "";
      vState.chunks = [];
      vState.seconds = 0;
      if (timerEl) timerEl.textContent = "00:00";

      if (!window.isSecureContext && location.hostname !== "localhost" && location.hostname !== "127.0.0.1") {
        setVoiceUI("FAILED", "Microphone requires HTTPS or localhost.");
        return;
      }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setVoiceUI("FAILED", "Browser microphone capture (MediaDevices) is unavailable.");
        return;
      }

      setVoiceUI("REQUESTING PERMISSION", "Requesting microphone access...");
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        vState.mediaStream = stream;

        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (AudioCtx) {
          vState.audioCtx = new AudioCtx();
          const src = vState.audioCtx.createMediaStreamSource(stream);
          vState.analyser = vState.audioCtx.createAnalyser();
          vState.analyser.fftSize = 512;
          src.connect(vState.analyser);
        }

        if (typeof MediaRecorder !== "undefined") {
          const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
          vState.mediaRecorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
          vState.mediaRecorder.ondataavailable = (ev) => {
            if (ev.data && ev.data.size > 0) vState.chunks.push(ev.data);
          };
          vState.mediaRecorder.onstop = () => {
            if (vState.cancelled) return;
            const currentTxt = (transcriptEl.value || "").trim();
            if (!currentTxt && vState.chunks.length > 0) {
              const blob = new Blob(vState.chunks, { type: vState.mediaRecorder.mimeType || "audio/webm" });
              transcribeViaBackend(blob);
            } else if (currentTxt) {
              setVoiceUI("TRANSCRIPT READY", "Transcript ready. Edit or insert into your prompt.");
            } else {
              setVoiceUI("FAILED", "No speech detected. Please speak closer to the microphone and try again.");
            }
          };
          vState.mediaRecorder.start(250);
        }

        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
        const selectedLang = (langSel && langSel.value) || "gu-IN";
        if (SpeechRec) {
          const rec = new SpeechRec();
          rec.continuous = true;
          rec.interimResults = true;
          rec.lang = selectedLang === "auto" ? "gu-IN" : selectedLang;
          rec.onresult = (event) => {
            let finalPart = "";
            let interimPart = "";
            for (let i = event.resultIndex; i < event.results.length; i++) {
              const seg = event.results[i][0].transcript;
              if (event.results[i].isFinal) finalPart += seg + " ";
              else interimPart += seg;
            }
            if (finalPart) vState.finalTranscript = (vState.finalTranscript + " " + finalPart).trim();
            vState.interimTranscript = interimPart.trim();
            transcriptEl.value = [vState.finalTranscript, vState.interimTranscript].filter(Boolean).join(" ").trim();
          };
          rec.onerror = (ev) => {
            if (ev.error === "not-allowed") {
              vState.recPermanentError = true;
              cleanupAudioResources();
              setVoiceUI("FAILED", "Microphone permission denied. Please allow microphone in browser Site Settings.");
            } else if (ev.error === "network" || ev.error === "service-not-allowed" || ev.error === "audio-capture") {
              vState.recPermanentError = true;
              if (statusTxt) statusTxt.textContent = `Recording audio (${selectedLang}) — Python AI transcription will run when you click Stop.`;
            }
          };
          rec.onend = () => {
            if (vState.status === "LISTENING" && !vState.manualStop && !vState.recPermanentError) {
              try { rec.start(); } catch (_) {}
            }
          };
          try { rec.start(); vState.recognition = rec; } catch (_) {}
        }

        setVoiceUI("LISTENING", `Listening (${selectedLang})... Speak your packaging instructions.`);
        drawLiveWave();
        vState.timerId = setInterval(() => {
          vState.seconds += 1;
          const m = String(Math.floor(vState.seconds / 60)).padStart(2, "0");
          const s = String(vState.seconds % 60).padStart(2, "0");
          if (timerEl) timerEl.textContent = `${m}:${s}`;
        }, 1000);
      } catch (err) {
        cleanupAudioResources();
        if (err && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")) {
          setVoiceUI("FAILED", "Microphone permission denied. Please allow microphone access in your browser.");
        } else if (err && err.name === "NotFoundError") {
          setVoiceUI("FAILED", "No microphone device found.");
        } else {
          setVoiceUI("FAILED", err.message || "Could not start microphone recording.");
        }
      }
    }

    function applyTranscriptToPrompt(replaceMode) {
      const txt = (transcriptEl.value || "").trim();
      if (!txt) return;
      const promptBox = $("aigPromptInput");
      if (!promptBox) return;
      const existing = (promptBox.value || "").trim();
      promptBox.value = (replaceMode || !existing) ? txt : `${existing}\n${txt}`;
      promptBox.dispatchEvent(new Event("input"));
      setVoiceUI("PROMPT UPDATED", "Transcript added to your creative brief.");
    }

    voiceBtn.addEventListener("click", () => {
      if (vState.status === "LISTENING") {
        cleanupAudioResources();
        return;
      }
      panel.classList.toggle("open");
      drawIdleWave();
    });
    if (startBtn) startBtn.addEventListener("click", startVoiceCapture);
    if (stopBtn) stopBtn.addEventListener("click", () => {
      vState.manualStop = true;
      cleanupAudioResources();
    });
    if (cancelBtn) cancelBtn.addEventListener("click", () => {
      vState.manualStop = true;
      vState.cancelled = true;
      cleanupAudioResources();
      setVoiceUI("IDLE", "Recording cancelled.");
    });
    if (retryBtn) retryBtn.addEventListener("click", () => {
      transcriptEl.value = "";
      startVoiceCapture();
    });
    if (appendBtn) appendBtn.addEventListener("click", () => applyTranscriptToPrompt(false));
    if (replaceBtn) replaceBtn.addEventListener("click", () => applyTranscriptToPrompt(true));
    if (enhanceBtn) enhanceBtn.addEventListener("click", async () => {
      const txt = (transcriptEl.value || "").trim();
      if (!txt) return;
      setVoiceUI("PROCESSING", "Enhancing & translating voice transcript...");
      try {
        const res = await apiJson("/api/ai-generator/enhance-prompt", {
          method: "POST",
          body: JSON.stringify({ prompt: txt, language: (langSel && langSel.value) || "gu-IN", aspect_ratio: state.aspectRatio }),
        });
        if (res.enhanced_prompt) transcriptEl.value = res.enhanced_prompt;
        setVoiceUI("TRANSCRIPT READY", "Enhanced transcript ready. Click Append or Replace Prompt.");
      } catch (err) {
        setVoiceUI("FAILED", err.message || "Could not enhance transcript.");
      }
    });

    window.addEventListener("beforeunload", cleanupAudioResources);
    drawIdleWave();
  }

  function wireEvents() {
    if ($("aigMobileSidebarBtn")) {
      $("aigMobileSidebarBtn").addEventListener("click", () => {
        $("aigSidebar").classList.toggle("open");
      });
    }

    document.querySelectorAll("#aigCategoryBar .aig-cat-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.selectedGroup = pill.dataset.group || "all";
        document.querySelectorAll("#aigCategoryBar .aig-cat-pill").forEach((p) => p.classList.toggle("active", p === pill));
        renderPackagingLibrary();
      });
    });

    ["aigCustomShapeSelect", "aigCustomCapInput", "aigCustomDiaInput", "aigCustomHeightInput"].forEach((id) => {
      const el = $(id);
      if (el) el.addEventListener("input", () => applySelectedPackagingSpec(true));
    });

    ["aigWidthInput", "aigHeightInput", "aigUnitSelect"].forEach((id) => {
      const el = $(id);
      if (el) el.addEventListener("input", () => {
        syncAspectRatioSelection("custom", false);
      });
    });

    if ($("aigRatioSelect")) {
      $("aigRatioSelect").addEventListener("change", (e) => {
        syncAspectRatioSelection(e.target.value, e.target.value !== "custom");
      });
    }

    if ($("aigApplyPkgSizeBtn")) {
      $("aigApplyPkgSizeBtn").addEventListener("click", () => applySelectedPackagingSpec(true));
    }

    if ($("aigCopyBriefBtn")) {
      $("aigCopyBriefBtn").addEventListener("click", () => {
        const text = `${$("aigPromptInput").value}\nPackaging: ${state.packagingConfig.model_id} (${state.packagingConfig.capacity})\nDimensions: ${state.widthVal} x ${state.heightVal} ${state.unit}`;
        navigator.clipboard && navigator.clipboard.writeText(text);
      });
    }

    $("aigToggleBrandBtn").addEventListener("click", () => $("aigBrandPanel").classList.toggle("open"));
    $("aigToggleProductBtn").addEventListener("click", () => $("aigProductPanel").classList.toggle("open"));
    $("aigToggleAdvBtn").addEventListener("click", () => $("aigAdvPanel").classList.toggle("open"));
    if ($("aigModelSelect")) $("aigModelSelect").addEventListener("change", updateModelCapabilitiesUI);
    if ($("aigManageApisBtn")) $("aigManageApisBtn").addEventListener("click", openApiConnectionsModal);
    if ($("aigApiModalClose")) $("aigApiModalClose").addEventListener("click", () => { $("aigApiModal").style.display = "none"; });
    if ($("aigApiModalBackdrop")) $("aigApiModalBackdrop").addEventListener("click", () => { $("aigApiModal").style.display = "none"; });

    initVoiceToPrompt();

    $("aigRefInput").addEventListener("change", (e) => {
      Array.from(e.target.files || []).slice(0, 4).forEach((file) => {
        const reader = new FileReader();
        reader.onload = () => {
          state.referenceImages.push(reader.result);
          $("aigRefThumbs").innerHTML = state.referenceImages.map((src, i) => `
            <div class="aig-ref-thumb"><img src="${src}" /><button type="button" data-rm="${i}">×</button></div>
          `).join("");
          $("aigRefThumbs").querySelectorAll("[data-rm]").forEach((b) => {
            b.addEventListener("click", () => {
              state.referenceImages.splice(Number(b.dataset.rm), 1);
              b.parentElement.remove();
            });
          });
        };
        reader.readAsDataURL(file);
      });
    });

    $("aigEnhanceBtn").addEventListener("click", async () => {
      const raw = ($("aigPromptInput").value || "").trim();
      if (!raw) return;
      $("aigEnhanceBtn").disabled = true;
      try {
        const res = await apiJson("/api/ai-generator/enhance-prompt", {
          method: "POST",
          body: JSON.stringify({ prompt: raw, aspect_ratio: state.aspectRatio }),
        });
        if (res.enhanced_prompt) $("aigPromptInput").value = res.enhanced_prompt;
      } finally {
        $("aigEnhanceBtn").disabled = false;
      }
    });

    $("aigGenerateBtn").addEventListener("click", handleGenerate);
    $("aigPromptInput").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") handleGenerate();
    });

    $("aigEditSendBtn").addEventListener("click", async () => {
      const instr = ($("aigEditInput").value || "").trim();
      if (!instr || !state.activeImageUrl) return;
      setStatus("GENERATING", "Applying AI edit to your flat packaging artwork...", false);
      try {
        const res = await apiJson("/api/ai-generator/edit", {
          method: "POST",
          body: JSON.stringify({
            session_id: state.session ? state.session.id : "",
            concept_id: state.activeConcept ? state.activeConcept.concept_id : "",
            image_url: state.activeImageUrl,
            instruction: instr,
          }),
        });
        state.activeImageUrl = res.edited_image_url;
        $("aigActivePreviewImg").src = res.edited_image_url;
        $("aigEditInput").value = "";
        setStatus("COMPLETED", "Edited", false);
        initOrUpdate3DStudio();
      } catch (err) {
        setStatus("FAILED", err.message, true);
      }
    });

    $("aigSaveDesignsBtn").addEventListener("click", async () => {
      if (!state.activeImageUrl) return;
      const res = await apiJson("/api/ai-generator/save-to-designs", {
        method: "POST",
        body: JSON.stringify({
          session_id: state.session ? state.session.id : "",
          image_url: state.activeImageUrl,
          title: (state.session && state.session.title) || "AI Packaging Design",
          width_mm: toMm(state.widthVal, state.unit),
          height_mm: toMm(state.heightVal, state.unit),
        }),
      });
      if (res.success) {
        $("aigSaveDesignsBtn").textContent = "Saved!";
        fetchPreviousDesigns(false).catch(() => {});
      }
    });

    $("aigOpenStudioBtn").addEventListener("click", () => {
      if (state.activeImageUrl) openImageInStudio(state.activeImageUrl, state.session && state.session.title);
    });

    $("aigDownloadFlatBtn").addEventListener("click", () => {
      if (!state.activeImageUrl) return;
      const a = document.createElement("a");
      a.href = state.activeImageUrl;
      a.download = "gomzi_flat_packaging.png";
      a.click();
    });

    $("aigNewDesignBtn").addEventListener("click", () => {
      dispose3DStudio();
      state.session = null;
      state.activeConcept = null;
      state.activeImageUrl = "";
      $("aigResultsWorkspace").classList.remove("visible");
      $("aigResultsWorkspace").setAttribute("aria-hidden", "true");
      $("aig3dCard").style.display = "none";
      setStatus("EMPTY", "", false);
    });

    // 3D Controls
    $("aig3dExpandBtn").addEventListener("click", () => {
      const grid = $("aigResultsGrid");
      const expanded = grid.classList.toggle("aig-3d-expanded");
      if (state.three.renderer && $("aig3dViewport")) {
        const vp = $("aig3dViewport");
        state.three.camera.aspect = vp.clientWidth / (vp.clientHeight || 380);
        state.three.camera.updateProjectionMatrix();
        state.three.renderer.setSize(vp.clientWidth, vp.clientHeight || 380);
      }
      $("aig3dExpandBtn").querySelector("span").textContent = expanded ? "Collapse 3D" : "Expand 3D";
    });

    document.querySelectorAll("#aig3dPresentationModes [data-pres]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.three.presentation = btn.dataset.pres;
        document.querySelectorAll("#aig3dPresentationModes [data-pres]").forEach((b) => b.classList.toggle("active", b === btn));
        rebuild3DPackagingMesh();
      });
    });

    document.querySelectorAll(".aig-3d-toolbar [data-cam]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".aig-3d-toolbar [data-cam]").forEach((b) => b.classList.toggle("active", b === btn));
        if (typeof window._aig3dSetCameraPreset === "function") {
          window._aig3dSetCameraPreset(btn.dataset.cam);
        }
      });
    });

    $("aig3dSpinBtn").addEventListener("click", () => {
      state.three.autoSpin = !state.three.autoSpin;
      if (state.three.controls) state.three.controls.autoRotate = state.three.autoSpin;
      $("aig3dSpinBtn").classList.toggle("active", state.three.autoSpin);
    });
    $("aig3dResetBtn").addEventListener("click", () => {
      if (typeof window._aig3dResetView === "function") {
        window._aig3dResetView();
      }
    });

    $("aig3dCapacitySelect").addEventListener("change", (e) => {
      state.selectedCapacity = e.target.value;
      renderCapacityChips();
      applySelectedPackagingSpec(true);
      rebuild3DPackagingMesh();
    });

    ["aig3dMaterialSelect", "aig3dBodyColor", "aig3dCapColor"].forEach((id) => {
      $(id).addEventListener("input", rebuild3DPackagingMesh);
    });

    window._aig3dExportHighRes = (reqW = 3840, reqH = 2160) => {
      const r = state.three.renderer;
      const s = state.three.scene;
      const c = state.three.camera;
      const vp = $("aig3dViewport");
      if (!r || !s || !c || !vp) return null;
      const maxDim = (r.capabilities && r.capabilities.maxTextureSize) ? Math.min(4096, r.capabilities.maxTextureSize) : 3840;
      const w = Math.min(reqW, maxDim);
      const h = Math.round(w * (reqH / reqW));
      const prevW = vp.clientWidth || 440;
      const prevH = vp.clientHeight || 380;
      const prevPr = r.getPixelRatio();
      const prevBg = s.background;

      s.background = null;
      r.setPixelRatio(1);
      r.setSize(w, h, false);
      c.aspect = w / h;
      c.updateProjectionMatrix();
      r.render(s, c);
      const dataUrl = r.domElement.toDataURL("image/png");

      s.background = prevBg;
      r.setPixelRatio(prevPr);
      r.setSize(prevW, prevH, false);
      c.aspect = prevW / prevH;
      c.updateProjectionMatrix();
      r.render(s, c);
      return { dataUrl, width: w, height: h };
    };

    $("aig3dExportBtn").addEventListener("click", () => {
      const res = window._aig3dExportHighRes(3840, 2160);
      if (!res || !res.dataUrl) return;
      const a = document.createElement("a");
      a.href = res.dataUrl;
      a.download = `gomzi_3d_mockup_${state.packagingConfig.capacity || "pack"}_${res.width}x${res.height}.png`;
      a.click();
    });

    // Previous Designs Filters & Lightbox
    let searchTimer = null;
    $("aigPrevSearchInput").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => fetchPreviousDesigns(false).catch(() => {}), 260);
    });
    $("aigPrevCatSelect").addEventListener("change", () => {
      document.querySelectorAll("#aigPrevCatPills [data-pcat]").forEach((p) => p.classList.toggle("active", p.dataset.pcat === $("aigPrevCatSelect").value));
      fetchPreviousDesigns(false).catch(() => {});
    });
    document.querySelectorAll("#aigPrevCatPills [data-pcat]").forEach((pill) => {
      pill.addEventListener("click", () => {
        $("aigPrevCatSelect").value = pill.dataset.pcat;
        document.querySelectorAll("#aigPrevCatPills [data-pcat]").forEach((p) => p.classList.toggle("active", p === pill));
        fetchPreviousDesigns(false).catch(() => {});
      });
    });
    if ($("aigPrevSortSelect")) {
      $("aigPrevSortSelect").addEventListener("change", () => fetchPreviousDesigns(false).catch(() => {}));
    }
    if ($("aigPrevViewToggleBtn")) {
      $("aigPrevViewToggleBtn").addEventListener("click", () => {
        const isList = $("aigPrevDesignsGrid").classList.toggle("aig-prev-list");
        $("aigPrevViewToggleBtn").querySelector("span").textContent = isList ? "Grid" : "List";
      });
    }
    if ($("aigPrevRefreshBtn")) {
      $("aigPrevRefreshBtn").addEventListener("click", () => fetchPreviousDesigns(false, true).catch(() => {}));
    }
    $("aigPrevLoadMoreBtn").addEventListener("click", () => fetchPreviousDesigns(true).catch(() => {}));
    $("aigLightboxClose").addEventListener("click", () => { $("aigLightboxModal").style.display = "none"; });
    $("aigLightboxBackdrop").addEventListener("click", () => { $("aigLightboxModal").style.display = "none"; });
  }

  async function init() {
    window.__aigLifecycleState = "EMPTY";
    if (window.lucide && window.lucide.createIcons) window.lucide.createIcons();
    wireEvents();
    try {
      const boot = await apiJson("/api/ai-generator/bootstrap");
      state.bootstrap = boot;
      state.packagingLibrary = boot.packaging_library || [];
      populateModels(boot.providers || []);
      renderPackagingLibrary();
      renderCapacityChips();
      applySelectedPackagingSpec(true);
      renderAspectRatios(boot.aspect_ratios || []);
      renderSizePresets(boot.size_presets || []);
      renderStyles(boot.styles || []);

      if (boot.brand_kit) {
        $("aigBrandSummary").textContent = `Active Brand: ${boot.brand_kit.brand_name || "GOMZI"} · Primary ${boot.brand_kit.primary_color || "#65852F"}`;
      } else {
        $("aigBrandSummary").textContent = "No Brand Kit profile configured yet.";
      }

      const prev = boot.previous_designs || {};
      state.prevPage = prev.page || 1;
      state.prevHasMore = !!prev.has_more;
      if ($("aigPrevCountBadge")) $("aigPrevCountBadge").textContent = `${prev.total || 0} designs`;
      renderPreviousDesigns(prev.items || [], false);
    } catch (err) {
      setStatus("FAILED", err.message || "Failed to initialize AI Studio.", true);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
