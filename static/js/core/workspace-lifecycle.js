/* GOMZI BOB PRO V23.0 — Workspace Lifecycle, Page Capability Registry & Shortcut Scope Engine
 *
 * Keeps Dashboard and non-editor pages isolated from Design Studio toolbars,
 * keyboard shortcuts, and stale asynchronous navigation responses.
 */
(function (global) {
  'use strict';

  const PAGE_CAPABILITIES = Object.freeze({
    dashboard:          { workspace: 'DASHBOARD',    toolbar: 'global_only',   shortcutScope: 'DASHBOARD',       supportsDocument: false, supportsCanvas: false },
    studio:             { workspace: 'DESIGN_STUDIO', toolbar: 'coreldraw_full', shortcutScope: 'DESIGN_STUDIO',  supportsDocument: true,  supportsCanvas: true  },
    'ai-generator':     { workspace: 'AI_GENERATOR',  toolbar: 'ai_controls',   shortcutScope: 'AI_GENERATOR',   supportsDocument: true,  supportsCanvas: true  },
    // Photo Studio owns an independent bitmap and keeps Fabric controls suspended.
    'photo-studio':     { workspace: 'PHOTO_STUDIO', toolbar: 'photo_controls', shortcutScope: 'PHOTO_STUDIO', supportsDocument: true, supportsCanvas: false },
    '3d-studio':        { workspace: 'THREE_D_STUDIO',toolbar: '3d_controls',   shortcutScope: 'THREE_D_STUDIO', supportsDocument: true,  supportsCanvas: true  },
    'my-designs':       { workspace: 'MY_DESIGNS',    toolbar: 'search_filter', shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    templates:          { workspace: 'TEMPLATES',     toolbar: 'search_filter', shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    'brand-kit':        { workspace: 'BRAND_KIT',     toolbar: 'brand_assets',  shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    'asset-library':    { workspace: 'ASSET_LIBRARY', toolbar: 'asset_upload',  shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    'prompt-library':   { workspace: 'PROMPT_LIBRARY',toolbar: 'prompt_mgmt',   shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    'nutrition-facts':  { workspace: 'NUTRITION',     toolbar: 'nutrition_edit',shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    'api-management':   { workspace: 'API_MGMT',      toolbar: 'api_config',    shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    settings:           { workspace: 'SETTINGS',      toolbar: 'settings',      shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
    help:               { workspace: 'HELP',          toolbar: 'global_only',   shortcutScope: 'GLOBAL',         supportsDocument: false, supportsCanvas: false },
  });

  let activePage = 'studio';
  let activeState = 'INITIALIZING';
  let navGeneration = 0;
  let activeScopeController = null;
  let transitionCount = 0;

  function getPageCapabilities(pageId) {
    return PAGE_CAPABILITIES[pageId] || PAGE_CAPABILITIES.dashboard;
  }

  function createEventScope() {
    if (activeScopeController) {
      try { activeScopeController.abort(); } catch (_) {}
    }
    activeScopeController = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    return activeScopeController;
  }

  function isEditableElement(target) {
    if (!target || !target.tagName) return false;
    const tag = target.tagName.toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || Boolean(target.isContentEditable);
  }

  function activate(pageId) {
    const caps = getPageCapabilities(pageId);
    navGeneration += 1;
    transitionCount += 1;
    activePage = pageId;
    activeState = 'ACTIVE';

    // Fresh AbortController scope per workspace activation (cleans up previous listeners)
    createEventScope();

    if (typeof document !== 'undefined' && document.body) {
      document.body.setAttribute('data-active-view', pageId);
      document.body.setAttribute('data-workspace', caps.workspace);
      document.body.setAttribute('data-shortcut-scope', caps.shortcutScope);
      document.body.setAttribute('data-studio-active', caps.supportsCanvas ? 'true' : 'false');
    }
    global.__gomziNavGeneration = navGeneration;
    global.__gomziShortcutScope = caps.shortcutScope;
    return { pageId, navGeneration, state: activeState, capabilities: caps };
  }

  function isShortcutAllowed(requiredScope, event) {
    if (event && event.isComposing) return false;
    if (event && isEditableElement(event.target)) return false;
    const current = getPageCapabilities(activePage).shortcutScope;
    if (requiredScope === 'GLOBAL') return true;
    return current === requiredScope;
  }

  function getDiagnostics() {
    const caps = getPageCapabilities(activePage);
    return {
      version: '23.0.0',
      activePage,
      activeWorkspace: caps.workspace,
      toolbarType: caps.toolbar,
      shortcutScope: caps.shortcutScope,
      supportsCanvas: caps.supportsCanvas,
      state: activeState,
      navGeneration,
      transitionCount,
      hasAbortScope: Boolean(activeScopeController && !activeScopeController.signal.aborted),
    };
  }

  global.GomziWorkspaceManager = {
    PAGE_CAPABILITIES,
    getPageCapabilities,
    activate,
    isShortcutAllowed,
    createEventScope,
    getDiagnostics,
  };
})(window);
