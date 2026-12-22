/**
 * GOMZI BOB PRO V18.0 — Centralized Frontend Client for V18 Production Pipelines
 * Connects AI Studio, Design Studio, and 3D Mockup to:
 *   - POST /api/v18/print/preflight
 *   - POST /api/v18/packaging/capacity
 *   - POST /api/v18/ai/prompt-compile
 */
(function (global) {
  'use strict';

  function getCsrfHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    const meta = (typeof document !== 'undefined')
      ? document.querySelector('meta[name="csrf-token"]')
      : null;
    if (meta && meta.content) {
      headers['X-CSRFToken'] = meta.content;
    }
    return headers;
  }

  async function postJson(url, payload, options) {
    const opts = options || {};
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timeoutMs = Number.isFinite(opts.timeoutMs) ? opts.timeoutMs : 15000;
    let timer = null;
    if (controller) {
      timer = setTimeout(() => controller.abort(), timeoutMs);
    }
    try {
      const resp = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: getCsrfHeaders(),
        body: JSON.stringify(payload || {}),
        signal: opts.signal || (controller ? controller.signal : undefined),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.success === false) {
        const err = new Error(data.error || `Request failed (${resp.status})`);
        err.status = resp.status;
        err.details = data.details || null;
        throw err;
      }
      return data;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function runPrintPreflight(payload, options) {
    return postJson('/api/v18/print/preflight', payload, options).then((d) => d.report);
  }

  function calculateCapacity(payload, options) {
    return postJson('/api/v18/packaging/capacity', payload, options).then((d) => d.capacity);
  }

  function compilePrompt(payload, options) {
    return postJson('/api/v18/ai/prompt-compile', payload, options).then((d) => d.prompt);
  }

  global.GomziV18 = {
    version: '18.0.0',
    runPrintPreflight,
    calculateCapacity,
    compilePrompt,
  };
})(typeof window !== 'undefined' ? window : globalThis);
