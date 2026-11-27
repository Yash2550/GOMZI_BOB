/* ==========================================================================
   GOMZI BOB PRO — Admin Profile, Security, Active Sessions & Logout
   ========================================================================== */
(function () {
  function getOverlayRoot() {
    let root = document.getElementById('globalOverlayRoot');
    if (!root) {
      root = document.createElement('div');
      root.id = 'globalOverlayRoot';
      document.body.appendChild(root);
    }
    return root;
  }

  function positionFloatingMenu(anchorEl, menuEl, gap = 10) {
    if (!anchorEl || !menuEl) return;
    const rect = anchorEl.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const menuW = Math.min(268, vw - 16);

    let top = rect.bottom + gap;
    let left = rect.right - menuW;
    if (left < 8) left = 8;
    if (left + menuW > vw - 8) left = vw - menuW - 8;

    const availBelow = vh - top - 12;
    if (availBelow < 180 && rect.top > availBelow) {
      // Flip above if near bottom edge
      const maxH = Math.max(140, rect.top - gap - 12);
      menuEl.style.maxHeight = maxH + 'px';
      top = Math.max(8, rect.top - gap - Math.min(menuEl.scrollHeight || 320, maxH));
    } else {
      menuEl.style.maxHeight = Math.max(140, availBelow) + 'px';
    }

    menuEl.style.width = menuW + 'px';
    menuEl.style.top = Math.round(top) + 'px';
    menuEl.style.left = Math.round(left) + 'px';
    menuEl.style.right = 'auto';
  }

  function ensurePortalMounted() {
    const root = getOverlayRoot();
    const menu = document.getElementById('adminProfileMenu');
    if (menu && menu.parentElement !== root) {
      root.appendChild(menu);
    }
    const exportMenu = document.getElementById('canvaExportDropdown');
    if (exportMenu && exportMenu.parentElement !== root) {
      root.appendChild(exportMenu);
      exportMenu.style.position = 'fixed';
      exportMenu.style.pointerEvents = 'auto';
      exportMenu.style.zIndex = '99998';
    }
  }

  function repositionOpenOverlays() {
    const menu = document.getElementById('adminProfileMenu');
    const avatar = document.getElementById('userAvatarBtn');
    if (menu && menu.style.display === 'block' && avatar) {
      positionFloatingMenu(avatar, menu, 10);
    }
    const exportMenu = document.getElementById('canvaExportDropdown');
    const exportBtn = document.getElementById('canvaExportMenuBtn');
    if (exportMenu && exportMenu.style.display !== 'none' && exportBtn) {
      positionFloatingMenu(exportBtn, exportMenu, 8);
    }
  }

  window.addEventListener('DOMContentLoaded', ensurePortalMounted);
  window.addEventListener('resize', repositionOpenOverlays);
  window.addEventListener('scroll', repositionOpenOverlays, true);
  document.addEventListener('fullscreenchange', repositionOpenOverlays);

  document.addEventListener('keydown', (e) => {
    const menu = document.getElementById('adminProfileMenu');
    if (!menu || menu.style.display !== 'block') return;
    if (e.key === 'Escape') {
      menu.style.display = 'none';
      const avatar = document.getElementById('userAvatarBtn');
      if (avatar) avatar.focus();
      return;
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const items = Array.from(menu.querySelectorAll('.floating-menu-item'));
      if (!items.length) return;
      e.preventDefault();
      const idx = items.indexOf(document.activeElement);
      const next = e.key === 'ArrowDown'
        ? items[(idx + 1) % items.length]
        : items[(idx - 1 + items.length) % items.length];
      next.focus();
    }
  });

  window.toggleAdminProfileMenu = function (e) {
    if (e) e.stopPropagation();
    ensurePortalMounted();
    const menu = document.getElementById('adminProfileMenu');
    const avatar = document.getElementById('userAvatarBtn');
    if (!menu || !avatar) return;
    const isHidden = menu.style.display === 'none' || !menu.style.display;
    if (isHidden) {
      menu.style.display = 'block';
      positionFloatingMenu(avatar, menu, 10);
      if (window.lucide) window.lucide.createIcons();
    } else {
      menu.style.display = 'none';
    }
  };

  document.addEventListener('click', (e) => {
    const wrap = document.getElementById('adminProfileWrap');
    const menu = document.getElementById('adminProfileMenu');
    if (menu && menu.style.display === 'block') {
      const clickedInsideWrap = wrap && wrap.contains(e.target);
      const clickedInsideMenu = menu.contains(e.target);
      if (!clickedInsideWrap && !clickedInsideMenu) {
        menu.style.display = 'none';
      }
    }
    const exportBtn = document.getElementById('canvaExportMenuBtn');
    const exportMenu = document.getElementById('canvaExportDropdown');
    if (exportBtn && exportMenu && e.target.closest('#canvaExportMenuBtn')) {
      setTimeout(() => positionFloatingMenu(exportBtn, exportMenu, 8), 0);
    }
  });

  window.openAccountModal = async function (tabName) {
    const menu = document.getElementById('adminProfileMenu');
    if (menu) menu.style.display = 'none';
    const modal = document.getElementById('adminAccountModal');
    if (!modal) return;
    modal.style.display = 'flex';
    switchAccountModalTab(tabName || 'profile');
    await refreshAccountData();
  };

  window.closeAccountModal = function () {
    const modal = document.getElementById('adminAccountModal');
    if (modal) modal.style.display = 'none';
  };

  window.switchAccountModalTab = function (tabName) {
    ['profile', 'password', 'security', 'sessions'].forEach((t) => {
      const panel = document.getElementById('accTab_' + t);
      const btn = document.getElementById('accBtn_' + t);
      if (panel) panel.style.display = t === tabName ? 'block' : 'none';
      if (btn) {
        btn.style.background = t === tabName ? '#E7F5CB' : 'transparent';
        btn.style.fontWeight = t === tabName ? '700' : '500';
      }
    });
  };

  function showAccountMsg(msg, isError) {
    const el = document.getElementById('accModalMsg');
    if (!el) return;
    el.textContent = msg;
    el.style.display = msg ? 'block' : 'none';
    el.style.background = isError ? '#FEF2F2' : '#F0FDF4';
    el.style.color = isError ? '#DC4545' : '#2E7D32';
    el.style.border = isError ? '1px solid #FECACA' : '1px solid #BBF7D0';
  }

  async function refreshAccountData() {
    const res = await fetch('/api/auth/me');
    if (!res.ok) return;
    const data = await res.json();
    const u = data.user || {};
    const nameEl = document.getElementById('accFullName');
    const compEl = document.getElementById('accCompanyName');
    const emailEl = document.getElementById('accEmail');
    const twoFaEl = document.getElementById('accTwoFaToggle');
    if (nameEl) nameEl.value = u.full_name || '';
    if (compEl) compEl.value = u.company_name || '';
    if (emailEl) emailEl.value = u.email || '';
    if (twoFaEl) twoFaEl.checked = Boolean(u.two_factor_enabled);

    const listEl = document.getElementById('accSessionsList');
    if (listEl) {
      const sessions = data.sessions || [];
      if (!sessions.length) {
        listEl.innerHTML = '<div style="font-size:12px;color:#687264;">No active sessions found.</div>';
      } else {
        listEl.innerHTML = sessions.map((s) => `
          <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 12px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:8px;background:#FCFDFB;">
            <div>
              <div style="font-size:12.5px;font-weight:600;color:#202820;">${s.ip_address || 'Unknown IP'} ${s.is_current ? '<span style="background:#E7F5CB;color:#3E4D1C;padding:2px 6px;border-radius:6px;font-size:10.5px;margin-left:6px;">Current</span>' : ''}</div>
              <div style="font-size:11px;color:#687264;">Last active: ${s.last_seen_at || s.created_at}</div>
            </div>
            ${s.is_current ? '' : `<button type="button" class="btn-outline-clean" style="padding:4px 10px;font-size:11.5px;" onclick="revokeUserSession(${s.id})">Revoke</button>`}
          </div>
        `).join('');
      }
    }
  }

  window.saveAccountProfile = async function (e) {
    e.preventDefault();
    showAccountMsg('');
    const res = await fetch('/api/auth/profile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        full_name: document.getElementById('accFullName').value.trim(),
        company_name: document.getElementById('accCompanyName').value.trim(),
        email: document.getElementById('accEmail').value.trim(),
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAccountMsg(data.error || 'Could not update profile.', true);
      return;
    }
    showAccountMsg('Profile updated successfully.', false);
  };

  window.saveAccountPassword = async function (e) {
    e.preventDefault();
    showAccountMsg('');
    const res = await fetch('/api/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        current_password: document.getElementById('accCurrPw').value,
        new_password: document.getElementById('accNewPw').value,
        confirm_password: document.getElementById('accConfirmPw').value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAccountMsg(data.error || 'Could not change password.', true);
      return;
    }
    document.getElementById('accCurrPw').value = '';
    document.getElementById('accNewPw').value = '';
    document.getElementById('accConfirmPw').value = '';
    showAccountMsg('Password updated successfully.', false);
  };

  window.saveSecuritySettings = async function () {
    showAccountMsg('');
    const enabled = document.getElementById('accTwoFaToggle').checked;
    const res = await fetch('/api/auth/security', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ two_factor_enabled: enabled }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      document.getElementById('accTwoFaToggle').checked = !enabled;
      showAccountMsg(data.error || 'Could not update security settings.', true);
      return;
    }
    showAccountMsg('Security settings saved.', false);
  };

  window.revokeUserSession = async function (id) {
    const res = await fetch('/api/auth/sessions/' + id + '/revoke', { method: 'POST' });
    if (res.ok) refreshAccountData();
  };

  window.adminLogout = async function () {
    await fetch('/api/auth/logout', { method: 'POST' });
    window.location.href = '/login';
  };
})();
