/* ==========================================================================
   SynthForge — app core: render loop, routing, events, shell, modals
   ========================================================================== */
'use strict';

SF.pages = {};
SF.act = {};
SF.regions = {};

const S = () => SF.state;
SF.S = S;

/* ---------- small HTML helpers ---------- */
SF.h = {
  opts: (list, sel) => list.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${SF.attr(v)}" ${String(v) === String(sel) ? 'selected' : ''}>${SF.esc(l)}</option>`; }).join(''),
  head: ({ crumbs = [], title, subtitle, actions = '' }) => `
    <div class="page-head">
      <div class="grow">
        ${crumbs.length ? `<nav class="crumbs" aria-label="Breadcrumb">${crumbs.map((c, i) => (i < crumbs.length - 1 ? `<button data-act="nav" data-route="${c[1]}">${SF.esc(c[0])}</button>${SF.icon('chevR', 12)}` : `<span>${SF.esc(c[0])}</span>`)).join('')}</nav>` : ''}
        <h1 class="title">${title}</h1>
        ${subtitle ? `<p class="subtitle">${subtitle}</p>` : ''}
      </div>
      ${actions ? `<div class="row wrap">${actions}</div>` : ''}
    </div>`,
  metric: (color, name, value, trend, label, attrs = '') => `
    <div class="metric m-${color}" ${attrs}>
      <div class="mh"><span class="mn">${SF.esc(name)}</span>${trend != null ? `<span class="trend">${SF.esc(trend)}</span>` : ''}</div>
      <div class="mv">${value}</div>
      ${label ? `<div class="ml">${SF.esc(label)}</div>` : ''}
    </div>`,
  empty: (icon, title, text, actions = '') => `<div class="empty"><div class="ei">${SF.icon(icon, 22)}</div><h3>${SF.esc(title)}</h3><p>${text}</p>${actions ? `<div class="row" style="justify-content:center">${actions}</div>` : ''}</div>`,
  cls: (cls) => { const m = SF.CLS_META[cls] || { label: cls, chip: '' }; return `<span class="chip ${m.chip}">${m.label}</span>`; },
  status: (st) => {
    const map = { completed: ['green', 'Completed'], passed: ['green', 'Passed'], warnings: ['amber', 'Warnings'], failed: ['coral', 'Failed'], draft: ['', 'Draft'], active: ['blue', 'Active'], running: ['lav', 'Running'], ready: ['green', 'Ready'], pending: ['', 'Not requested'], expired: ['', 'Session expired'] };
    const [c, l] = map[st] || ['', st]; return `<span class="chip ${c}">${l}</span>`;
  },
  pager: (act, page, total, per) => {
    const pages = Math.max(1, Math.ceil(total / per)); const from = total ? page * per + 1 : 0, to = Math.min(total, (page + 1) * per);
    return `<div class="pager"><span>${SF.fmt(from)}–${SF.fmt(to)} of ${SF.fmt(total)}</span><div class="row">
      <button class="btn sm" data-act="${act}" data-page="0" ${page === 0 ? 'disabled' : ''} aria-label="First page">«</button>
      <button class="btn sm" data-act="${act}" data-page="${page - 1}" ${page === 0 ? 'disabled' : ''} aria-label="Previous page">${SF.icon('chevL', 14)}</button>
      <span>Page ${page + 1} / ${pages}</span>
      <button class="btn sm" data-act="${act}" data-page="${page + 1}" ${page >= pages - 1 ? 'disabled' : ''} aria-label="Next page">${SF.icon('chevR', 14)}</button>
      <button class="btn sm" data-act="${act}" data-page="${pages - 1}" ${page >= pages - 1 ? 'disabled' : ''} aria-label="Last page">»</button></div></div>`;
  },
  demo: (rec) => (rec && rec.source === 'demo' ? '<span class="demo-tag" title="Seeded demo data — not produced by this workspace">Demo</span>' : ''),
  val: (v) => (v === null ? '<span class="null">NULL</span>' : v === undefined ? '<span class="null">—missing—</span>' : v === '' ? '<span class="null">""</span>' : SF.esc(typeof v === 'object' ? JSON.stringify(v) : String(v))),
};

/* ---------- routing ---------- */
SF.go = () => {
  const st = S(); st.route = 'new'; st.navKey = 'new';
  SF.persist(); SF.render(); window.scrollTo({ top: 0 });
  const main = document.getElementById('main-content'); if (main) main.focus({ preventScroll: true });
};
SF.fromHash = () => {};

/* ---------- render ---------- */
SF.render = () => {
  const st = S(); const root = document.getElementById('app');
  document.documentElement.dataset.theme = st.settings.theme === 'dark' ? 'dark' : 'light';
  const a = document.activeElement; const fid = a && a.id; let sel = null;
  try { if (fid && a.selectionStart != null) sel = [a.selectionStart, a.selectionEnd]; } catch (e) { /* not selectable */ }
  const scrollers = {}; root.querySelectorAll('[data-keep-scroll]').forEach((el) => (scrollers[el.dataset.keepScroll] = [el.scrollLeft, el.scrollTop]));
  root.innerHTML = SF.shell();
  root.querySelectorAll('[data-keep-scroll]').forEach((el) => { const s = scrollers[el.dataset.keepScroll]; if (s) { el.scrollLeft = s[0]; el.scrollTop = s[1]; } });
  if (fid) { const el = document.getElementById(fid); if (el) { el.focus({ preventScroll: true }); if (sel) try { el.setSelectionRange(sel[0], sel[1]); } catch (e) { /* ignore */ } } }
  if (SF.pages.new.mount) SF.pages.new.mount();
};
SF.renderRegion = (name) => { const el = document.querySelector(`[data-region="${name}"]`); if (el && SF.regions[name]) el.innerHTML = SF.regions[name](); };

/* ---------- shell ---------- */
SF.navActive = () => 'new';
SF.shell = () => {
  const st = S(); const page = SF.pages.new;
  return `<a class="skip-link" href="#main-content" data-act="skip">Skip to content</a>
  <header class="appbar">
    <div class="appbar-in">
      <div class="brand"><div class="brand-mark">${SF.icon('logo', 22)}</div><div><div class="brand-name">SynthForge</div><div class="brand-sub">Synthetic Data Platform</div></div></div>
      <div class="row"><span class="autosave" id="autosave" aria-live="polite">${SF.autosaveHTML()}</span><button class="btn ghost" data-act="newGeneration">${SF.icon('plus', 15)} New generation</button></div>
    </div>
  </header>
  <main class="content" id="main-content" tabindex="-1">${page.render()}</main>
  ${SF.modalHTML()}${SF.drawerHTML()}`;
};

/* ---------- modal & drawer ---------- */
SF.modal = (m) => { S().ui.modal = m; SF.render(); setTimeout(() => { const el = document.querySelector('.modal [autofocus], .modal .btn.primary, .modal button'); if (el) el.focus(); }, 30); };
SF.closeModal = () => { S().ui.modal = null; SF.render(); };
SF.confirm = (title, body, label, fn, danger) => SF.modal({ title, html: `<p class="muted" style="margin:0">${body}</p>`, actions: [{ label: 'Cancel', cls: '', fn: SF.closeModal }, { label, cls: danger ? 'coral' : 'primary', fn: () => { S().ui.modal = null; fn(); } }] });
SF.modalHTML = () => {
  const m = S().ui.modal; if (!m) return '';
  const body = typeof m.html === 'function' ? m.html() : m.html;
  return `<div class="overlay" data-act="${m.locked ? '' : 'overlayClose'}"><div class="modal ${m.wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <div class="modal-h"><h3 id="modal-title">${SF.esc(m.title)}</h3>${m.locked ? '' : `<button class="icon-btn sm" data-act="closeModal" aria-label="Close">${SF.icon('x', 16)}</button>`}</div>
    <div>${body}</div>
    ${m.actions && m.actions.length ? `<div class="modal-f">${m.actions.map((a, i) => `<button class="btn ${a.cls || ''}" data-act="modalAction" data-i="${i}" ${a.disabled ? 'disabled' : ''}>${SF.esc(a.label)}</button>`).join('')}</div>` : ''}
  </div></div>`;
};
SF.drawer = (d) => { S().ui.drawer = d; SF.render(); };
SF.drawerHTML = () => {
  const d = S().ui.drawer; if (!d) return '';
  return `<div class="drawer-ov" data-act="closeDrawer"></div><aside class="drawer" role="dialog" aria-modal="true" aria-label="${SF.attr(d.title)}"><div class="modal-h"><h3>${SF.esc(d.title)}</h3><button class="icon-btn sm" data-act="closeDrawer" aria-label="Close">${SF.icon('x', 16)}</button></div>${typeof d.html === 'function' ? d.html() : d.html}</aside>`;
};

/* ---------- global actions ---------- */
Object.assign(SF.act, {
  nav: (el) => SF.go(el.dataset.route, el.dataset.arg || null),
  skip: (el, e) => { e.preventDefault(); const m = document.getElementById('main-content'); if (m) m.focus(); },
  toast: (el) => SF.toast(el.dataset.msg),
  closeModal: () => SF.closeModal(),
  overlayClose: (el, e) => { if (e.target === el) SF.closeModal(); },
  modalAction: (el) => { const m = S().ui.modal; const a = m && m.actions[+el.dataset.i]; if (a && a.fn) a.fn(); },
  closeDrawer: () => { S().ui.drawer = null; SF.render(); },
  setUi: (el) => { const u = S().ui; let v = el.dataset.val; if (v === 'true') v = true; else if (v === 'false') v = false; SF.setPath('ui.' + el.dataset.key, v); if (el.dataset.reset) SF.setPath('ui.' + el.dataset.reset, 0); SF.render(); },
  toggleUi: (el) => { const v = SF.getPath('ui.' + el.dataset.key); SF.setPath('ui.' + el.dataset.key, !v); SF.render(); },
});

/* ---------- event wiring ---------- */
const readVal = (el) => {
  if (el.type === 'checkbox') return el.checked;
  const t = el.dataset.type;
  if (t === 'number') return el.value === '' ? null : Number(el.value);
  if (t === 'list') return el.value.split(',').map((x) => x.trim()).filter(Boolean);
  if (t === 'bool') return el.value === 'true';
  return el.value;
};
SF.wire = () => {
  document.addEventListener('click', (e) => {
    const st = S();
    const t = e.target.closest('[data-act]');
    if (!e.target.closest('.top-search') && st.ui.searchOpen) { st.ui.searchOpen = false; const p = document.querySelector('.search-pop'); if (p) p.remove(); }
    if (st.ui.notifOpen && !e.target.closest('.pop') && !(t && t.dataset.act === 'toggleNotif')) { st.ui.notifOpen = false; if (!t) { SF.render(); return; } }
    if (!t || t.disabled) return;
    const fn = SF.act[t.dataset.act];
    if (fn) { if (t.tagName === 'A') e.preventDefault(); fn(t, e); }
  });
  document.addEventListener('input', (e) => {
    const el = e.target;
    if (el.dataset.input && SF.act[el.dataset.input]) { SF.act[el.dataset.input](el, e); return; }
    if (!el.dataset.bind || el.type === 'checkbox' || el.tagName === 'SELECT' || el.dataset.type === 'number' || el.type === 'range') {
      if (el.type === 'range' && el.dataset.bind) { SF.setPath(el.dataset.bind, Number(el.value)); if (el.dataset.live) SF.act[el.dataset.live] ? SF.act[el.dataset.live](el, e) : SF.render(); }
      return;
    }
    SF.setPath(el.dataset.bind, readVal(el));
    if (el.dataset.bind.startsWith('wizard')) SF.touch(); else SF.persist();
    if (el.dataset.live) SF.render();
  });
  document.addEventListener('change', (e) => {
    const el = e.target;
    if (el.dataset.change && SF.act[el.dataset.change]) { SF.act[el.dataset.change](el, e); return; }
    if (!el.dataset.bind) return;
    SF.setPath(el.dataset.bind, readVal(el));
    if (el.dataset.bind.startsWith('wizard')) SF.touch(); else SF.persist();
    if (el.dataset.after && SF.act[el.dataset.after]) SF.act[el.dataset.after](el, e);
    if (!el.dataset.norender) SF.render();
  });
  document.addEventListener('keydown', (e) => {
    const st = S();
    if (e.key === 'Escape') {
      if (st.ui.modal && !st.ui.modal.locked) { SF.closeModal(); return; }
      if (st.ui.drawer) { st.ui.drawer = null; SF.render(); return; }
      if (st.ui.notifOpen || st.ui.searchOpen || st.ui.sidebarOpen) { st.ui.notifOpen = false; st.ui.searchOpen = false; st.ui.sidebarOpen = false; SF.render(); return; }
      if (st.ui.field && st.route === 'new') { st.ui.field = null; SF.render(); return; }
    }
    const tag = (e.target.tagName || '').toLowerCase();
    if ((e.key === '/' || (e.key === 'k' && (e.metaKey || e.ctrlKey))) && !['input', 'textarea', 'select'].includes(tag)) { e.preventDefault(); const s = document.getElementById('global-search'); if (s) s.focus(); }
    if (e.key === 'Enter' && e.target.dataset && e.target.dataset.enter && SF.act[e.target.dataset.enter]) { e.preventDefault(); SF.act[e.target.dataset.enter](e.target, e); }
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('tr[data-act], div[data-act][role="button"]')) { e.preventDefault(); e.target.click(); }
  });
  document.addEventListener('dragover', (e) => { const z = e.target.closest && e.target.closest('[data-drop]'); if (z) { e.preventDefault(); z.classList.add('over'); } });
  document.addEventListener('dragleave', (e) => { const z = e.target.closest && e.target.closest('[data-drop]'); if (z) z.classList.remove('over'); });
  document.addEventListener('drop', (e) => { const z = e.target.closest && e.target.closest('[data-drop]'); if (!z) return; e.preventDefault(); z.classList.remove('over'); const f = e.dataTransfer.files && e.dataTransfer.files[0]; if (f) SF.readUpload(f, z.dataset.drop); });
  window.addEventListener('hashchange', () => { SF.fromHash(); SF.render(); });
};

SF.boot = () => {
  SF.loadState();
  SF.fromHash();
  SF.state.route = 'new'; SF.state.navKey = 'new';
  try { if (location.hash) history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* sandboxed */ }
  SF.wire();
  SF.initChartTips();
  SF.render();
  SF.initDownloads();
};
