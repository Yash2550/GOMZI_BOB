/* Compatibility entry point for old integrations. The sole controller is photo_studio.js. */
(() => {
  'use strict';
  window.GomziPhotoStudio = {
    open: () => window.switchMainView('photo-studio'),
    loadLabel: () => document.getElementById('photoNativeCurrent')?.click(),
    saveToStudio: () => document.getElementById('photoNativeSave')?.click()
  };
})();
