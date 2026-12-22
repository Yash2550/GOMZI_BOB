/* ==========================================================================
   GOMZI BOB PRO — Admin Multi-Tenant Management (Customers, Projects, Approvals, Team, Reports)
   ========================================================================== */
(function () {
  window.openAdminPlatformModal = async function (tab) {
    const modal = document.getElementById('adminPlatformModal');
    if (!modal) return;
    modal.style.display = 'flex';
    switchAdminPlatformTab(tab || 'customers');
  };

  window.closeAdminPlatformModal = function () {
    const modal = document.getElementById('adminPlatformModal');
    if (modal) modal.style.display = 'none';
  };

  window.switchAdminPlatformTab = function (tab) {
    ['customers', 'projects', 'templates', 'approvals', 'team', 'reports'].forEach((t) => {
      const p = document.getElementById('apTab_' + t);
      const b = document.getElementById('apBtn_' + t);
      if (p) p.style.display = t === tab ? 'block' : 'none';
      if (b) {
        b.style.background = t === tab ? '#E7F5CB' : 'transparent';
        b.style.fontWeight = t === tab ? '700' : '500';
      }
    });
    if (tab === 'customers') loadAdminCustomers();
    if (tab === 'projects') loadAdminProjects();
    if (tab === 'templates') loadAdminTemplates();
    if (tab === 'approvals') loadAdminApprovals();
    if (tab === 'team') loadAdminTeam();
    if (tab === 'reports') loadAdminReports();
  };

  let _pollImportTimer = null;
  window.loadAdminTemplates = async function () {
    const q = (document.getElementById('apTplSearch')?.value || '').trim();
    const pub = (document.getElementById('apTplPubFilter')?.value || '').trim();
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (pub) params.set('publication_status', pub);
    const res = await fetch('/api/admin/templates?' + params.toString());
    if (!res.ok) return;
    const data = await res.json();
    const c = data.counts || {};
    document.getElementById('apTplCountsBar').innerHTML = `
      <span style="padding:3px 9px;border-radius:999px;background:#F3F7EB;">Total: <strong>${c.total ?? 0}</strong></span>
      <span style="padding:3px 9px;border-radius:999px;background:#E8F5E8;color:#287C3D;">Published: <strong>${c.published ?? 0}</strong></span>
      <span style="padding:3px 9px;border-radius:999px;background:#FFF4DA;color:#926414;">Needs Review: <strong>${c.needs_review ?? 0}</strong></span>
      <span style="padding:3px 9px;border-radius:999px;background:#F3F7EB;">Draft: <strong>${c.draft ?? 0}</strong></span>
    `;
    const list = data.templates || [];
    document.getElementById('apTemplatesList').innerHTML = list.length ? list.map((t) => `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 10px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:6px;background:#FCFDFB;">
        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
          ${t.thumbnail_url ? `<img src="${t.thumbnail_url}" alt="${t.title}" style="width:64px;height:36px;object-fit:contain;border:1px solid #E2E8DA;border-radius:6px;background:#fff;" />` : ''}
          <div style="min-width:0;">
            <div style="font-weight:700;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${t.title}</div>
            <div style="font-size:11.5px;color:#687264;">${t.category} · ${t.packaging_type} · ${t.dimensions} · ${t.editability_status} · <strong>${t.publication_status}</strong></div>
          </div>
        </div>
        <div style="display:flex;gap:5px;flex-shrink:0;">
          ${t.publication_status !== 'published' ? `<button type="button" class="btn-olive-primary" style="padding:4px 9px;font-size:11.5px;" onclick="toggleAdminTplPublish(${t.id},true)">Publish</button>` : `<button type="button" class="btn-outline-clean" style="padding:4px 9px;font-size:11.5px;" onclick="toggleAdminTplPublish(${t.id},false)">Unpublish</button>`}
          ${t.has_original ? `<a class="btn-outline-clean" style="padding:4px 8px;font-size:11.5px;text-decoration:none;" href="/api/admin/templates/${t.id}/download/original">CDR</a>` : ''}
          ${t.has_svg ? `<a class="btn-outline-clean" style="padding:4px 8px;font-size:11.5px;text-decoration:none;" href="/api/admin/templates/${t.id}/download/svg">SVG</a>` : ''}
        </div>
      </div>
    `).join('') : '<div style="font-size:13px;color:#687264;">No templates found.</div>';
  };

  window.toggleAdminTplPublish = async function (id, pub) {
    const res = await fetch(`/api/admin/templates/${id}/${pub ? 'publish' : 'unpublish'}`, { method: 'POST' });
    if (res.ok) loadAdminTemplates();
  };

  window.startAdminBulkImport = async function (fileList) {
    if (!fileList || !fileList.length) return;
    const form = new FormData();
    Array.from(fileList).forEach((f) => form.append('files', f));
    const res = await fetch('/api/admin/templates/bulk-import', { method: 'POST', body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { alert(data.error || 'Bulk import failed'); return; }
    pollAdminImportJob(data.job.id);
  };

  window.syncAdminMasterFolder = async function () {
    const res = await fetch('/api/admin/templates/sync-master', { method: 'POST' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { alert(data.error || 'Sync failed'); return; }
    if (!data.job) { alert(data.message || 'master_templates/ is empty'); return; }
    pollAdminImportJob(data.job.id);
  };

  window.startAdminFolderImport = async function () {
    const folder = document.getElementById('apFolderImportPath').value.trim();
    if (!folder) return;
    const res = await fetch('/api/admin/templates/import-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_path: folder }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { alert(data.error || 'Folder import failed'); return; }
    pollAdminImportJob(data.job.id);
  };

  function pollAdminImportJob(jobId) {
    clearInterval(_pollImportTimer);
    const panel = document.getElementById('apImportJobPanel');
    panel.style.display = 'block';
    const tick = async () => {
      const res = await fetch('/api/admin/templates/import-jobs/' + encodeURIComponent(jobId));
      if (!res.ok) return;
      const data = await res.json();
      const j = data.job;
      panel.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;margin-bottom:6px;">
          <strong>Import Job ${j.id} — ${j.status.toUpperCase()} (${j.processed_files}/${j.total_files})</strong>
          <span>Ready: ${j.success_count} · Review: ${j.review_count} · Dup: ${j.duplicate_count} · Failed: ${j.failed_count}</span>
        </div>
      `;
      if (['completed', 'partial', 'failed', 'cancelled'].includes(j.status)) {
        clearInterval(_pollImportTimer);
        loadAdminTemplates();
      }
    };
    tick();
    _pollImportTimer = setInterval(tick, 1200);
  }

  window.loadAdminCustomers = async function () {
    const q = (document.getElementById('apCustSearch')?.value || '').trim();
    const res = await fetch('/api/admin/customers' + (q ? '?q=' + encodeURIComponent(q) : ''));
    if (!res.ok) return;
    const data = await res.json();
    const list = data.customers || [];
    document.getElementById('apCustomersList').innerHTML = list.length ? list.map((c) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:8px;background:#FCFDFB;">
        <div>
          <div style="font-weight:700;font-size:13.5px;color:#202820;">${c.name} <span style="font-size:11px;padding:2px 8px;border-radius:999px;background:#E7F5CB;margin-left:6px;">${c.status}</span></div>
          <div style="font-size:12px;color:#687264;">${c.contact_person || ''} · ${c.email || ''} · Projects: ${c.project_count || 0}</div>
        </div>
        <div style="display:flex;gap:6px;">
          ${c.status !== 'active' ? `<button type="button" class="btn-olive-primary" style="padding:5px 10px;font-size:12px;" onclick="setCustomerCompanyStatus(${c.id},'active')">Approve</button>` : ''}
          ${c.status === 'active' ? `<button type="button" class="btn-outline-clean" style="padding:5px 10px;font-size:12px;color:#DC4545;" onclick="setCustomerCompanyStatus(${c.id},'suspended')">Suspend</button>` : ''}
        </div>
      </div>
    `).join('') : '<div style="font-size:13px;color:#687264;">No customer companies registered yet.</div>';
  };

  window.setCustomerCompanyStatus = async function (companyId, status) {
    const res = await fetch(`/api/admin/customers/${companyId}/status`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    });
    if (res.ok) loadAdminCustomers();
  };

  window.createAdminCustomer = async function (e) {
    e.preventDefault();
    const res = await fetch('/api/admin/customers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        company_name: document.getElementById('apNewCoName').value.trim(),
        contact_person: document.getElementById('apNewCoContact').value.trim(),
        email: document.getElementById('apNewCoEmail').value.trim(),
        password: document.getElementById('apNewCoPw').value,
      }),
    });
    if (res.ok) {
      e.target.reset();
      loadAdminCustomers();
    } else {
      const d = await res.json().catch(() => ({}));
      alert(d.error || 'Could not add customer');
    }
  };

  window.loadAdminProjects = async function () {
    const res = await fetch('/api/admin/projects');
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('apProjectsList').innerHTML = (data.projects || []).map((p) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:8px;">
        <div>
          <div style="font-weight:700;font-size:13.5px;">${p.title}</div>
          <div style="font-size:12px;color:#687264;">${p.company_name || 'Internal'} · ${p.status} · v${p.version_count || 1}</div>
        </div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn-outline-clean" style="padding:5px 10px;font-size:12px;" onclick="if(typeof loadSavedProject==='function'){loadSavedProject('${p.id}');closeAdminPlatformModal();switchMainView('studio');}">Open in Studio</button>
        </div>
      </div>
    `).join('') || '<div style="font-size:13px;color:#687264;">No projects found.</div>';
  };

  window.loadAdminApprovals = async function () {
    const res = await fetch('/api/admin/approvals');
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('apApprovalsList').innerHTML = (data.approvals || []).map((a) => `
      <div style="padding:10px 12px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:8px;">
        <div style="display:flex;justify-content:space-between;">
          <strong>${a.project_title} (${a.company_name})</strong>
          <span style="font-size:11.5px;font-weight:700;">${a.status}</span>
        </div>
        <div style="font-size:12px;color:#687264;margin:4px 0 8px;">${a.comments || ''}</div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn-olive-primary" style="padding:5px 10px;font-size:12px;" onclick="respondAdminApproval(${a.id},'approved')">Approve</button>
          <button type="button" class="btn-outline-clean" style="padding:5px 10px;font-size:12px;" onclick="respondAdminApproval(${a.id},'revision_requested')">Request Revision</button>
        </div>
      </div>
    `).join('') || '<div style="font-size:13px;color:#687264;">No approval requests.</div>';
  };

  window.respondAdminApproval = async function (id, action) {
    const res = await fetch(`/api/admin/approvals/${id}/respond`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    if (res.ok) loadAdminApprovals();
  };

  window.loadAdminTeam = async function () {
    const res = await fetch('/api/admin/team');
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('apTeamList').innerHTML = (data.team || []).map((m) => `
      <div style="display:flex;justify-content:space-between;padding:10px 12px;border:1px solid #E2E8DA;border-radius:10px;margin-bottom:8px;">
        <div><strong>${m.full_name || m.username}</strong> <span style="font-size:11.5px;color:#687264;">(${m.role})</span></div>
        <div style="font-size:12px;color:#687264;">Assigned: ${m.assigned_projects || 0} · ${m.status}</div>
      </div>
    `).join('');
  };

  window.loadAdminReports = async function () {
    const [res, healthRes] = await Promise.all([
      fetch('/api/admin/overview'),
      fetch('/api/system/health'),
    ]);
    if (!res.ok) return;
    const data = await res.json();
    const m = data.metrics || {};
    const h = healthRes.ok ? await healthRes.json() : {};
    const r = h.resources || {};
    const w = r.workers || {};
    document.getElementById('apReportsBox').innerHTML = `
      <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:14px;">
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">Customers</div><div style="font-size:20px;font-weight:800;">${m.total_customers ?? 0}</div></div>
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">Active Projects</div><div style="font-size:20px;font-weight:800;">${m.active_projects ?? 0}</div></div>
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">Pending Approvals</div><div style="font-size:20px;font-weight:800;">${m.pending_approvals ?? 0}</div></div>
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">Completed Designs</div><div style="font-size:20px;font-weight:800;">${m.completed_designs ?? 0}</div></div>
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">AI Generations</div><div style="font-size:20px;font-weight:800;">${m.ai_generations ?? 0}</div></div>
        <div style="padding:12px;border:1px solid #E2E8DA;border-radius:10px;"><div style="font-size:11.5px;color:#687264;">API Cost (USD)</div><div style="font-size:20px;font-weight:800;">$${m.monthly_api_cost ?? 0}</div></div>
      </div>
      <div style="border-top:1px solid #E2E8DA;padding-top:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <strong style="font-size:13.5px;color:#233020;">System Health Monitor</strong>
          <span style="font-size:11px;padding:3px 9px;border-radius:999px;background:#E5F4C8;color:#233020;font-weight:700;">${r.memory_pressure || 'Normal'} · ${r.operating_mode || 'BALANCED'}</span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:10px;">
          <div style="padding:10px;border:1px solid #E2E8DA;border-radius:10px;background:#F8FAF5;"><div style="font-size:11px;color:#687264;">RAM Usage</div><div style="font-size:15px;font-weight:800;">${r.ram_used_gb ?? 0} / ${r.ram_total_gb ?? 0} GB</div></div>
          <div style="padding:10px;border:1px solid #E2E8DA;border-radius:10px;background:#F8FAF5;"><div style="font-size:11px;color:#687264;">CPU Usage</div><div style="font-size:15px;font-weight:800;">${r.cpu_percent ?? 0}%</div></div>
          <div style="padding:10px;border:1px solid #E2E8DA;border-radius:10px;background:#F8FAF5;"><div style="font-size:11px;color:#687264;">Disk Usage</div><div style="font-size:15px;font-weight:800;">${r.disk_percent ?? 0}%</div></div>
          <div style="padding:10px;border:1px solid #E2E8DA;border-radius:10px;background:#F8FAF5;"><div style="font-size:11px;color:#687264;">Database</div><div style="font-size:15px;font-weight:800;color:#287C3D;">${r.database_connected ? 'Connected' : 'Error'}</div></div>
        </div>
        <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:6px;font-size:12px;">
          <div style="padding:7px 10px;border:1px solid #E2E8DA;border-radius:8px;">Python Main Server: <strong>${w.python_main_server || 'Running'}</strong></div>
          <div style="padding:7px 10px;border:1px solid #E2E8DA;border-radius:8px;">CDR Worker: <strong>${w.cdr_worker || 'Ready'}</strong></div>
          <div style="padding:7px 10px;border:1px solid #E2E8DA;border-radius:8px;">OCR Worker: <strong>${w.ocr_worker || 'Idle'}</strong></div>
          <div style="padding:7px 10px;border:1px solid #E2E8DA;border-radius:8px;">3D &amp; Export Workers: <strong>${w.model_3d_worker || 'Ready'}</strong></div>
        </div>
      </div>
    `;
  };
})();
