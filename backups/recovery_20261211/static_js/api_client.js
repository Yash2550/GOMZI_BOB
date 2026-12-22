/**
 * Centralized API Request & CSRF Token Recovery Manager for GOMZI BOB PRO.
 * - Rewrites customer workspace URLs when window.WORKSPACE_MODE === 'customer'
 * - Attaches latest X-CSRFToken on same-origin mutating requests
 * - Automatically refreshes expired/rotated CSRF tokens via GET /api/auth/csrf-token
 *   and retries the request at most once if the session is still authenticated.
 */
(function () {
  if (window.__gomziApiClientInstalled) return;
  window.__gomziApiClientInstalled = true;

  const origFetch = window.fetch.bind(window);
  let _inFlightRefresh = null;

  function _getCurrentCsrfToken() {
    if (window.__gomziCsrfToken) return window.__gomziCsrfToken;
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? (meta.getAttribute('content') || '') : '';
  }

  function _setCurrentCsrfToken(token) {
    if (!token) return;
    window.__gomziCsrfToken = token;
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta) meta.setAttribute('content', token);
  }

  async function refreshCsrfToken() {
    if (_inFlightRefresh) return _inFlightRefresh;
    _inFlightRefresh = (async () => {
      try {
        const res = await origFetch('/api/auth/csrf-token', {
          method: 'GET',
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        });
        if (res.status === 401) {
          return { ok: false, unauthenticated: true, token: '' };
        }
        if (!res.ok) {
          return { ok: false, unauthenticated: false, token: '' };
        }
        const data = await res.json();
        const tok = data && data.csrf_token ? String(data.csrf_token) : '';
        if (tok) _setCurrentCsrfToken(tok);
        return { ok: Boolean(tok), unauthenticated: false, token: tok };
      } catch (_) {
        return { ok: false, unauthenticated: false, token: '' };
      } finally {
        _inFlightRefresh = null;
      }
    })();
    return _inFlightRefresh;
  }

  window.gomziRefreshCsrfToken = refreshCsrfToken;

  window.fetch = async function (input, init) {
    const opts = Object.assign({}, init || {});
    const method = (opts.method || (input && input.method) || 'GET').toUpperCase();
    let url = typeof input === 'string' ? input : (input && input.url) || '';

    if (window.WORKSPACE_MODE === 'customer' && typeof url === 'string') {
      if (url === '/api/projects' || url.startsWith('/api/projects/')) {
        url = url.replace('/api/projects', '/api/customer/projects');
      } else if (url === '/api/brand-kits') {
        url = '/api/customer/brand-kit';
      }
    }

    const isSameOrigin = !url || url.startsWith('/') || url.startsWith(window.location.origin);
    const isMutating = ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method);

    if (isSameOrigin && isMutating) {
      const token = _getCurrentCsrfToken();
      if (token) {
        const headers = new Headers(opts.headers || (input instanceof Request ? input.headers : undefined) || {});
        if (!headers.has('X-CSRFToken')) headers.set('X-CSRFToken', token);
        opts.headers = headers;
      }
    }

    const target = typeof input === 'string' ? url : (url && url !== input.url ? url : input);
    const resp = await origFetch(target, opts);

    // Recover automatically from expired/rotated CSRF token (HTTP 400) once per request
    if (isSameOrigin && isMutating && resp.status === 400 && !opts._csrfRetried) {
      let isCsrfFailure = false;
      try {
        const clone = resp.clone();
        const txt = await clone.text();
        if (txt && (txt.includes('Security token') || txt.toLowerCase().includes('csrf'))) {
          isCsrfFailure = true;
        }
      } catch (_) {}

      if (isCsrfFailure) {
        const ref = await refreshCsrfToken();
        if (ref.ok && ref.token) {
          const retryOpts = Object.assign({}, opts, { _csrfRetried: true });
          const retryHeaders = new Headers(opts.headers || {});
          retryHeaders.set('X-CSRFToken', ref.token);
          retryOpts.headers = retryHeaders;
          return origFetch(target, retryOpts);
        }
      }
    }

    return resp;
  };
})();
