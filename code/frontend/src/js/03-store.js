/* ==========================================================================
   SynthForge — state store, persistence and the mock service layer
   --------------------------------------------------------------------------
   SF.api is the ONLY boundary the UI uses for workspace data (projects, runs,
   schema library, activity). Today it is backed by a local mock service that
   persists to localStorage. To connect a real backend, implement the same
   async interface with fetch() calls — see SF.api.describe().
   Demo seed data is created by SF.mock and every demo record carries
   source:'demo' so the UI can label it; nothing demo is ever presented as a
   backend result.
   ========================================================================== */
'use strict';

const STORE_KEY = 'synthforge.state.v3';

/* ---------- demo seed data (clearly marked) ---------- */
SF.mock = {
  seed() {
    const r = SF.rng(4242);
    const DAY = 86400000;
    const now = Date.now();
    const projects = [
      { id: 'prj_demo_retail', name: 'Retail Order ETL Testing', sample: 'retail', format: 'sql', useCase: 'relational_etl', status: 'active' },
      { id: 'prj_demo_bank', name: 'Banking Transaction Testing', sample: 'banking', format: 'json_schema', useCase: 'data_pipeline', status: 'active' },
      { id: 'prj_demo_ship', name: 'Shipment Event Generation', sample: 'shipment', format: 'openapi', useCase: 'data_pipeline', status: 'active' },
      { id: 'prj_demo_api', name: 'Customer API Testing', sample: 'customer_api', format: 'openapi', useCase: 'api_testing', status: 'draft' },
    ].map((p, i) => {
      const schema = SF.SAMPLES[p.sample]();
      schema.name = p.name; schema.source_format = p.format;
      return { ...p, description: 'Demo project seeded for exploration.', schema, entities: schema.entities.length, source: 'demo', createdAt: now - (40 - i * 6) * DAY, updatedAt: now - (i + 1) * DAY * 0.7 };
    });
    const runs = [];
    let n = 1040;
    for (let d = 58; d >= 0; d--) {
      const count = r.chance(0.45) ? r.int(1, 2) : 0;
      for (let k = 0; k < count; k++) {
        const p = projects[r.int(0, 3)];
        const records = r.pick([5000, 12000, 21000, 48000, 75000, 120000]);
        const inv = r.int(2, 14) / 100, an = r.int(1, 7) / 100;
        const injected = Math.round(records * (inv + an) * 0.6);
        const unexpected = r.chance(0.15) ? r.int(1, 30) : 0;
        const status = r.chance(0.06) ? 'failed' : 'completed';
        runs.push({
          id: 'RUN-' + n++, projectId: p.id, projectName: p.name, schemaVersion: 'v1.' + r.int(0, 4), records, seed: r.int(1000, 99999),
          date: now - d * DAY - r.int(1, 20) * 3600000, status, validation: status === 'failed' ? 'failed' : unexpected ? 'warnings' : 'passed',
          valid: Math.round(records * (1 - inv - an)), invalid: Math.round(records * inv), anomalous: Math.round(records * an),
          defectsInjected: injected, defectsDetected: Math.max(0, injected - (r.chance(0.2) ? r.int(1, 8) : 0)), unexpected,
          durationMs: Math.round(records / r.int(18, 40)), entities: p.entities, source: 'demo',
        });
      }
    }
    projects.forEach((p) => { const last = runs.filter((x) => x.projectId === p.id).pop(); p.lastRunId = last ? last.id : null; });
    const activity = [];
    runs.slice(-10).forEach((x) => activity.push({ id: SF.uid('act'), type: 'generation', text: `Generated ${SF.compact(x.records)} records`, target: x.projectName, at: x.date, who: r.pick(SF.mock.team).name, source: 'demo' }));
    activity.push({ id: SF.uid('act'), type: 'import', text: 'Imported SQL DDL schema', target: 'Retail Order ETL Testing', at: now - 3 * DAY, who: 'Meera Iyer', source: 'demo' });
    activity.push({ id: SF.uid('act'), type: 'scenario', text: 'Created “Late events” scenario', target: 'Shipment Event Generation', at: now - 1.4 * DAY, who: 'Daniel Okafor', source: 'demo' });
    activity.push({ id: SF.uid('act'), type: 'validation', text: 'Validation report completed', target: 'Banking Transaction Testing', at: now - 0.3 * DAY, who: 'Sofia Marin', source: 'demo' });
    activity.push({ id: SF.uid('act'), type: 'config', text: 'Updated output formats to CSV + JSONL', target: 'Customer API Testing', at: now - 0.1 * DAY, who: 'Meera Iyer', source: 'demo' });
    activity.sort((a, b) => b.at - a.at);
    const library = projects.map((p) => ({ id: 'sch_' + p.id, name: p.schema.name, format: p.format, schema: p.schema, updatedAt: p.updatedAt, source: 'demo' }));
    return { projects, runs, activity, library };
  },
  team: [
    { name: 'Meera Iyer', role: 'Data Engineer' },
    { name: 'Daniel Okafor', role: 'QA Lead' },
    { name: 'Sofia Marin', role: 'API Developer' },
    { name: 'Arjun Mehta', role: 'ETL Developer' },
  ],
};

/* ---------- defaults ---------- */
SF.defaultSettings = () => ({ userName: 'Alex Morgan', role: 'Data Engineer', workspace: 'Engineering QA', theme: 'light',
  defaultVolume: 1000, defaultLocale: 'en-US', defaultFormats: ['csv', 'json'], seedStrategy: 'fixed', defaultSeed: 20261205, defaultStart: '2026-01-01', defaultEnd: '2026-11-30' });
SF.defaultConfig = (settings) => {
  const s = settings || SF.defaultSettings();
  return { seed: s.seedStrategy === 'random' ? Math.floor(Math.random() * 1e8) : s.defaultSeed, startDate: s.defaultStart, endDate: s.defaultEnd, locale: s.defaultLocale,
    formats: [...s.defaultFormats], volumes: {}, distributions: {}, seasonality: 'none', advanced: false };
};
SF.defaultScenario = () => ({ profile: 'mixed', mix: { valid: 85, invalid: 10, anomalous: 5 }, mixMode: 'percent', defects: [] });
SF.newWizard = (settings) => ({
  id: SF.uid('prj'), step: 1, maxStep: 1,
  project: { name: '', description: '', useCase: 'relational_etl' },
  source: 'import', format: 'json_schema', files: { primary: null, dictionary: null }, pasteMode: false, pasteText: '',
  sampleKey: 'retail', processing: null, importResult: null, schema: null,
  config: SF.defaultConfig(settings), scenario: SF.defaultScenario(), savedAt: null, runId: null, dirty: false,
});

/* ---------- store ---------- */
SF.state = null;
SF.runtime = { results: {}, preview: null, previewBusy: false, generating: null };
SF.loadState = () => {
  const saved = SF.ls.get(STORE_KEY, null);
  if (saved && saved.version === 3) {
    SF.state = saved;
    SF.state.ui = SF.freshUI();
    return;
  }
  const settings = SF.defaultSettings();
  SF.state = { version: 3, route: 'new', routeArg: null, settings, projects: [], runs: [], activity: [], library: [], templates: [], wizard: SF.newWizard(settings), ui: SF.freshUI(), notifSeen: 0 };
};
SF.freshUI = () => ({ modal: null, drawer: null, sidebarOpen: false, search: '', searchOpen: false, notifOpen: false, entity: null, field: null, designerTab: 'fields', relSel: null, relDraft: null, ruleDraft: null, distSel: null, openCats: {}, catSearch: '', analyticsRange: 'daily', analyticsMetric: 'quality', preview: { entity: null, page: 0, q: '', cls: 'all', sort: null, dir: 1, ffield: '', fval: '' }, ledger: { page: 0, q: '', cls: 'all', entity: 'all', defect: 'all', sort: null, dir: 1, open: null }, list: { q: '', filter: 'all', page: 0 }, docSection: 'start' });

SF.persist = SF.debounce(() => {
  const { ui, ...rest } = SF.state;
  const ok = SF.ls.set(STORE_KEY, rest);
  if (!ok && !SF._warnedStorage) { SF._warnedStorage = true; console.warn('SynthForge: browser storage unavailable — work will not persist across reloads.'); }
}, 400);

/** Mark wizard as changed → autosave draft. */
SF.touch = () => {
  const w = SF.state.wizard;
  w.dirty = true;
  SF.autosaveDraft();
  SF.persist();
};
SF.autosaveDraft = SF.debounce(() => {
  const w = SF.state.wizard;
  if (!w.project.name && !w.schema) return;
  SF.api.saveDraft(w).then(() => { w.savedAt = Date.now(); w.dirty = false; const el = document.getElementById('autosave'); if (el) el.innerHTML = SF.autosaveHTML(); SF.persist(); });
}, 900);

/* ---------- path binding (data-bind="wizard.config.seed", supports [id=x]) ---------- */
SF.resolvePath = (path) => {
  const segs = path.match(/[^.[\]]+|\[[^\]]+\]/g);
  let obj = SF.state;
  for (let i = 0; i < segs.length - 1; i++) obj = SF.stepInto(obj, segs[i]);
  return { obj, key: segs[segs.length - 1] };
};
SF.stepInto = (obj, seg) => {
  if (obj == null) return obj;
  if (seg[0] === '[') { const [k, v] = seg.slice(1, -1).split('='); return obj.find((x) => String(x[k]) === v); }
  return obj[seg];
};
SF.getPath = (path) => { const { obj, key } = SF.resolvePath(path); return obj ? SF.stepInto(obj, key) : undefined; };
SF.setPath = (path, val) => { const { obj, key } = SF.resolvePath(path); if (obj) obj[key] = val; };

/* ---------- API (mock implementation) ---------- */
const latency = () => SF.sleep(120 + Math.random() * 180);
SF.api = {
  describe: () => ({
    mode: 'mock',
    endpoints: ['GET /projects', 'PUT /projects/:id', 'DELETE /projects/:id', 'GET /runs', 'POST /runs', 'GET /schemas', 'PUT /schemas/:id', 'DELETE /schemas/:id', 'GET /activity', 'POST /generate (future: server-side generation)'],
  }),
  async listProjects() { await latency(); return SF.state.projects; },
  async saveDraft(w) {
    const S = SF.state;
    const rec = {
      id: w.id, name: w.project.name || 'Untitled project', description: w.project.description, useCase: w.project.useCase,
      format: w.format, schema: w.schema, entities: w.schema ? w.schema.entities.length : 0, status: w.runId ? 'active' : 'draft',
      snapshot: { project: w.project, format: w.format, source: w.source, schema: w.schema, config: w.config, scenario: w.scenario, importResult: w.importResult ? { stats: w.importResult.stats, warnings: w.importResult.warnings, unsupported: w.importResult.unsupported } : null, step: w.step, maxStep: w.maxStep },
      lastRunId: w.runId, source: 'local', updatedAt: Date.now(),
    };
    const i = S.projects.findIndex((p) => p.id === w.id);
    if (i >= 0) S.projects[i] = { ...S.projects[i], ...rec }; else S.projects.unshift({ ...rec, createdAt: Date.now() });
    return rec;
  },
  async deleteProject(id) { await latency(); SF.state.projects = SF.state.projects.filter((p) => p.id !== id); },
  async saveRun(run) { SF.state.runs.push(run); return run; },
  async saveSchema(entry) {
    const L = SF.state.library; const i = L.findIndex((x) => x.id === entry.id);
    if (i >= 0) L[i] = entry; else L.unshift(entry); return entry;
  },
  async deleteSchema(id) { await latency(); SF.state.library = SF.state.library.filter((x) => x.id !== id); },
  logActivity(type, text, target) { SF.state.activity.unshift({ id: SF.uid('act'), type, text, target, at: Date.now(), who: SF.state.settings.userName, source: 'local' }); SF.state.activity = SF.state.activity.slice(0, 80); },
};
