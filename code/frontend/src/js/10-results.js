/* ==========================================================================
   SynthForge — Preview & Generate, generation orchestration, Results
   ========================================================================== */
'use strict';
{
const W = () => SF.state.wizard;
const esc = SF.esc, I = SF.icon;
const LEDGER_COLS = ['ledger_id', 'pack_id', 'config_rule_id', 'case_class', 'defect_id', 'entity', 'record_ref', 'record_position', 'field', 'original_value', 'injected_value', 'expected_check', 'notes'];
SF.LEDGER_COLS = LEDGER_COLS;
const configKey = (w) => SF.hashHex(JSON.stringify([w.schema, w.config, w.scenario]));

/* =====================================================================
   STEP 5 — Preview & Generate
   ===================================================================== */
SF.checkCounts = (s) => {
  const c = { 'Required / not null': 0, 'Type & format': 0, 'Enum domain': 0, 'Range': 0, 'Length': 0, 'Pattern': 0, 'Primary key & unique': 0, 'Foreign keys': (s.relationships || []).length, 'Business rules': (s.rules || []).filter((r) => r.enabled !== false).length };
  s.entities.forEach((e) => e.fields.forEach((f) => { if (f.required || f.pk) c['Required / not null']++; c['Type & format']++; if (f.enum && f.enum.length) c['Enum domain']++; if (f.min != null || f.max != null) c.Range++; if (f.maxLength != null || f.minLength != null) c.Length++; if (f.pattern) c.Pattern++; if (f.pk || f.unique) c['Primary key & unique']++; }));
  return c;
};
SF.plannedFiles = (w, p) => {
  const vols = SF.resolveVolumes(w.schema, w.config); const total = Object.values(vols).reduce((a, b) => a + b, 0);
  const bpr = p && p.bytesPerRow ? p.bytesPerRow : {}; const jsonBytes = Object.keys(vols).reduce((s, en) => s + vols[en] * (bpr[en] || 120), 0);
  const ledgerRows = W().scenario.defects.filter((d) => d.enabled !== false).reduce((s, d) => s + SF.defectCount(w, d, vols), 0);
  const files = [];
  if (w.config.formats.includes('csv')) files.push([w.schema.entities.length > 1 ? 'dataset_csv.zip' : SF.topoOrder(w.schema)[0] + '.csv', total, jsonBytes * 0.62]);
  if (w.config.formats.includes('json')) files.push(['dataset.json', total, jsonBytes]);
  if (w.config.formats.includes('jsonl')) files.push(['dataset.jsonl', total, jsonBytes * 1.08]);
  files.push(['canonical_schema.json', null, JSON.stringify(w.schema).length * 0.8], ['anomaly_ledger.csv', ledgerRows, ledgerRows * 150], ['quality_report.json', null, 4000], ['generation_manifest.json', null, 1500], ['generation_config.json', null, JSON.stringify([w.config, w.scenario]).length]);
  return files;
};
SF.step5 = () => {
  const w = W(); const vols = SF.resolveVolumes(w.schema, w.config); const total = Object.values(vols).reduce((a, b) => a + b, 0);
  const sc = w.scenario; const m = sc.mix; const st = SF.schemaStats(w.schema);
  const files = SF.plannedFiles(w, null); const checks = SF.checkCounts(w.schema);
  const feas = SF.feasibility(w); const prof = SF.PROFILES.find((x) => x.key === sc.profile) || { name: 'Custom Scenario' };
  const active = sc.defects.filter((d) => d.enabled !== false);
  const kv = (l, v) => `<div class="kv"><span>${l}</span><b>${v}</b></div>`;
  return `<div class="narrow">
    <h2 class="title">Review your generation plan</h2>
    <p class="subtitle">Check the plan, then send it to the backend. The same plan and seed always produce the same data.</p>
    <section class="section"><div class="kv-grid">
      ${kv('Project', esc(w.project.name))}
      ${kv('Schema', `${esc(w.schema.name || '')} <span class="muted">· ${st.entities} entities · ${st.fields} fields · ${st.relationships} relationships · ${w.schema.rules.length} rules</span>`)}
      ${kv('Records', `${SF.fmt(total)} <span class="muted">· ${SF.topoOrder(w.schema).map((en) => `${esc(en)} ${SF.fmt(vols[en])}`).join(' · ')}</span>`)}
      ${kv('Testing profile', `${esc(prof.name)} <span class="muted">· ${active.length} defect rule${active.length === 1 ? '' : 's'} · pack ${SF.packId(w.config, sc)}</span>`)}
      ${kv('Quality mix', `${SF.round(m.valid, 1)}% valid · ${SF.round(m.invalid, 1)}% invalid · ${SF.round(m.anomalous, 1)}% anomalous`)}
      ${kv('Seed, locale, dates', `<span class="mono">${w.config.seed}</span> · ${esc(w.config.locale)} · ${esc(w.config.startDate)} → ${esc(w.config.endDate)}`)}
      ${kv('Output', esc(w.config.formats.map((x) => x.toUpperCase()).join(', ')) + ` <span class="muted">· ~${SF.bytes(Math.round(files.reduce((a, f) => a + f[2], 0)))} expected</span>`)}
      ${kv('Validation checks', Object.entries(checks).filter(([, n]) => n).map(([k, n]) => `${k} <span class="muted">${n}</span>`).join(' · '))}
    </div></section>
    ${feas.errors ? `<div class="callout err">${I('alert', 16)}<div>${feas.errors} problem(s) in the Scenario Builder must be fixed first. <button class="link" data-act="goStep" data-step="4">Review scenarios</button></div></div>` : ''}
    <section class="section">
      <div class="actions-2">
        <div><button class="btn primary lg" style="width:100%" data-act="submitGeneration">${I('zap', 18)} Generate Synthetic Dataset</button><p class="tiny muted">Sends the schema, <span class="mono">generation_config.json</span> and <span class="mono">profile.json</span> to the backend in one request.</p></div>
        <div><button class="btn lg" style="width:100%" data-act="exportConfig">${I('download', 18)} Upload Configuration Generation</button><p class="tiny muted">Downloads <span class="mono">generation_config.json</span> and <span class="mono">profile.json</span> together as a zip.</p></div>
      </div>
    </section>
  </div>`;
};

/* ---------- generation orchestration ---------- */
const GEN_STAGES = ['Generating records', 'Applying business rules', 'Injecting test scenarios', 'Validating records', 'Verifying reproducibility', 'Packaging artifacts'];
SF.genProgressHTML = () => {
  const g = SF.runtime.generating; if (!g) return '';
  const stageIdx = g.stage.startsWith('Generating') ? 0 : Math.max(0, GEN_STAGES.indexOf(g.stage));
  return `<div class="row between mb-s"><span class="small" style="font-weight:600">${esc(g.stage)}…</span><span class="small mono">${Math.round(g.pct * 100)}%</span></div>
    <div class="bigbar mb" role="progressbar" aria-valuenow="${Math.round(g.pct * 100)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${g.pct * 100}%"></i></div>
    <div class="proc-list">${GEN_STAGES.map((s, i) => `<div class="proc-step ${g.error && i === stageIdx ? 'fail' : i < stageIdx ? 'done' : i === stageIdx ? 'run' : ''}"><span class="pi">${i < stageIdx ? I('check', 12) : ''}</span><span class="grow">${i === 0 && stageIdx === 0 ? esc(g.stage) : s}</span>${g.notes[i] ? `<span class="small muted">${esc(g.notes[i])}</span>` : ''}</div>`).join('')}</div>
    ${g.error ? `<div class="callout err mt">${I('alert', 16)}<div><b>Generation failed.</b> ${esc(g.error)}</div></div><div class="modal-f"><button class="btn" data-act="closeModal">Close</button></div>` : ''}`;
};
const updateGen = () => { const el = document.querySelector('[data-region="genprog"]'); if (el) el.innerHTML = SF.genProgressHTML(); };
SF.nextRunId = () => 'RUN-' + (Math.max(1040, ...SF.state.runs.map((r) => Number(String(r.id).replace(/\D/g, '')) || 0)) + 1);

SF.executeRun = async ({ schema, config, scenario, project, runId, existing }) => {
  const st = SF.state;
  SF.runtime.generating = { stage: 'Preparing', pct: 0, notes: {}, error: null };
  SF.modal({ title: existing ? `Regenerating ${runId}` : 'Generating synthetic dataset', locked: true, html: '<div data-region="genprog">' + SF.genProgressHTML() + '</div>' });
  const g = SF.runtime.generating; const t0 = performance.now();
  try {
    const res = await SF.generate(schema, config, scenario, { onProgress: (label, pct) => { g.stage = label; g.pct = pct; if (label === 'Applying business rules') g.notes[0] = SF.compact(Object.values(SF.resolveVolumes(schema, config)).reduce((a, b) => a + b, 0)) + ' records'; updateGen(); } });
    g.notes[2] = `${SF.fmt(res.ledger.length)} ledger entries`;
    g.stage = 'Validating records'; g.pct = 0.86; updateGen(); await SF.sleep(20);
    const val = SF.validate(schema, res.data, res.ledger);
    g.notes[3] = `${SF.fmt(val.rowsChecked)} rows · ${SF.fmt(val.violations.length)} violations`;
    g.stage = 'Verifying reproducibility'; g.pct = 0.92; updateGen(); await SF.sleep(20);
    const fpA = SF.fingerprint(res.data); const again = await SF.generate(schema, config, scenario, {}); const fpB = SF.fingerprint(again.data);
    const repro = { a: fpA, b: fpB, match: fpA === fpB };
    g.notes[4] = repro.match ? 'fingerprints match' : 'mismatch';
    g.stage = 'Packaging artifacts'; g.pct = 0.97; updateGen(); await SF.sleep(20);
    const id = runId || SF.nextRunId();
    const report = SF.buildReport(schema, res.data, res.ledger, val, repro, { runId: id, seed: config.seed });
    const classCount = { valid: 0, invalid: 0, anomalous: 0, boundary: 0 }; Object.values(res.classes).forEach((arr) => arr.forEach((c) => { classCount[c]++; }));
    const records = Object.values(res.data).reduce((a, b) => a + b.length, 0);
    const duration = performance.now() - t0;
    const validation = !repro.match ? 'failed' : val.unexpected.length ? 'warnings' : 'passed';
    const prev = existing || {};
    const run = {
      id, projectId: project.id, projectName: project.name, schemaVersion: prev.schemaVersion || 'v1.' + st.runs.filter((r) => r.projectId === project.id).length, records, seed: config.seed,
      date: prev.date || Date.now(), status: 'completed', validation, valid: classCount.valid + classCount.boundary, invalid: classCount.invalid, anomalous: classCount.anomalous, boundary: classCount.boundary,
      defectsInjected: res.ledger.length, defectsDetected: val.detected.length, unexpected: val.unexpected.length, durationMs: prev.durationMs || Math.round(duration), entities: schema.entities.length,
      source: 'local', fingerprint: fpA, pack: res.pack, snapshot: SF.clone({ schema, config, scenario, project }),
      sections: report.sections.map((s) => ({ key: s.key, title: s.title, status: s.status, detail: s.detail })),
    };
    SF.runtime.results[id] = { data: res.data, ledger: res.ledger, classes: res.classes, val, report, schema, config, scenario, run, blobs: {} };
    await SF.buildArtifacts(id, config.formats);
    if (existing) { Object.assign(existing, { fingerprint: fpA }); } else { await SF.api.saveRun(run); SF.api.logActivity('generation', `Generated ${SF.compact(records)} records (${id})`, project.name); SF.api.logActivity('validation', `Validation ${validation}: ${SF.fmt(val.detected.length)}/${SF.fmt(val.invalidEntries.length)} injected cases detected`, project.name); }
    SF.runtime.generating = null; st.ui.modal = null; st.ui.ledger = SF.freshUI().ledger;
    return { id, run, sameAsBefore: existing ? existing.fingerprint === fpA : null };
  } catch (e) {
    console.error(e); g.error = e.message || String(e); st.ui.modal.locked = false; updateGen(); return null;
  }
};
Object.assign(SF.act, {
  runLocalGeneration: () => {
    const w = W(); const v = SF.stepCheck(4); if (!v.ok) { SF.toast(v.msg, 'error'); return; }
    const total = Object.values(SF.resolveVolumes(w.schema, w.config)).reduce((a, b) => a + b, 0);
    const go = async () => {
      const out = await SF.executeRun({ schema: SF.clone(w.schema), config: SF.clone(w.config), scenario: SF.clone(w.scenario), project: { id: w.id, name: w.project.name } });
      if (!out) return;
      w.backendJob = null; w.runId = out.id; w.step = 6; w.maxStep = 6; SF.touch(); SF.api.saveDraft(w); SF.state.navKey = 'new'; SF.render(); window.scrollTo({ top: 0 });
      SF.toast(`Dataset ready — ${SF.compact(out.run.records)} records`);
    };
    if (total > 50000) SF.confirm('Generate a large dataset?', `This run creates <b>${SF.fmt(total)}</b> records in your browser and then regenerates them once to verify reproducibility. It may take a little while; keep this tab open.`, 'Generate', go);
    else go();
  },
  regenerateRun: async (el) => {
    const run = SF.state.runs.find((r) => r.id === el.dataset.id); if (!run || !run.snapshot) return;
    const s = run.snapshot; const out = await SF.executeRun({ schema: s.schema, config: s.config, scenario: s.scenario, project: s.project, runId: run.id, existing: run });
    if (!out) return; SF.render(); SF.toast(out.sameAsBefore ? 'Regenerated — identical to the original run (fingerprint match)' : 'Regenerated — fingerprint differs from the original run', out.sameAsBefore ? 'info' : 'error');
  },
});

/* ---------- artifacts ---------- */
const enc = new TextEncoder();
SF.ARTIFACTS = [
  { key: 'csv', name: 'Synthetic Dataset (CSV)', type: 'CSV', color: 'var(--green)', fmt: 'csv' },
  { key: 'json', name: 'Synthetic Dataset (JSON)', type: 'JSON', color: 'var(--yellow)', fmt: 'json' },
  { key: 'jsonl', name: 'Synthetic Dataset (JSONL)', type: 'JSONL', color: 'var(--blue-soft)', fmt: 'jsonl' },
  { key: 'schema', name: 'Canonical Schema (JSON)', type: 'JSON', color: 'var(--lav)' },
  { key: 'ledger', name: 'Anomaly Ledger (CSV)', type: 'CSV', color: 'var(--coral-soft)' },
  { key: 'report', name: 'Quality Report (JSON)', type: 'JSON', color: 'var(--green)' },
  { key: 'manifest', name: 'Generation Manifest (JSON)', type: 'JSON', color: 'var(--pink)' },
  { key: 'config', name: 'Generation Configuration (JSON)', type: 'JSON', color: 'var(--amber-soft)' },
];
const artifactFile = (res, key) => {
  const multi = Object.keys(res.data).length > 1;
  return { csv: multi ? 'dataset_csv.zip' : Object.keys(res.data)[0] + '.csv', json: 'dataset.json', jsonl: 'dataset.jsonl', schema: 'canonical_schema.json', ledger: 'anomaly_ledger.csv', report: 'quality_report.json', manifest: 'generation_manifest.json', config: 'generation_config.json' }[key];
};
SF.buildArtifact = (id, key) => {
  const res = SF.runtime.results[id]; if (!res) return null;
  if (res.blobs[key]) return res.blobs[key];
  const order = SF.topoOrder(res.schema); let blob;
  if (key === 'csv') {
    if (order.length > 1) blob = SF.zip(order.map((en) => ({ name: en + '.csv', content: SF.toCSV(res.data[en], [...new Set([...SF.findEntity(res.schema, en).fields.map((f) => f.name), ...res.data[en].flatMap((r) => Object.keys(r))])]) })));
    else blob = new Blob([SF.toCSV(res.data[order[0]])], { type: 'text/csv' });
  } else if (key === 'json') blob = new Blob([JSON.stringify(res.data)], { type: 'application/json' });
  else if (key === 'jsonl') blob = new Blob(order.map((en) => res.data[en].map((r) => JSON.stringify({ _entity: en, ...r })).join('\n') + '\n'), { type: 'application/x-ndjson' });
  else if (key === 'schema') blob = new Blob([JSON.stringify(SF.exportCanonical(res.schema), null, 2)], { type: 'application/json' });
  else if (key === 'ledger') blob = new Blob([SF.toCSV(res.ledger, LEDGER_COLS)], { type: 'text/csv' });
  else if (key === 'report') blob = new Blob([JSON.stringify(res.report, null, 2)], { type: 'application/json' });
  else if (key === 'config') blob = new Blob([JSON.stringify({ project: res.run.projectName, seed: res.config.seed, config: res.config, scenario: res.scenario }, null, 2)], { type: 'application/json' });
  else if (key === 'manifest') {
    const files = SF.ARTIFACTS.filter((a) => a.key !== 'manifest' && res.blobs[a.key]).map((a) => ({ name: artifactFile(res, a.key), bytes: res.blobs[a.key].size }));
    blob = new Blob([JSON.stringify({ run_id: res.run.id, project: res.run.projectName, generated_at: new Date(res.run.date).toISOString(), generator: 'SynthForge Web 1.0 (client-side engine)', seed: res.config.seed, pack_id: res.run.pack,
      data_fingerprint: res.run.fingerprint, schema_fingerprint: SF.hashHex(JSON.stringify(SF.exportCanonical(res.schema))), reproducibility: res.report.sections.find((s) => s.key === 'repro'),
      record_counts: Object.fromEntries(order.map((en) => [en, res.data[en].length])), ledger_entries: res.ledger.length, validation: res.run.validation, validated_by: res.report.generated_by, files }, null, 2)], { type: 'application/json' });
  }
  res.blobs[key] = blob; return blob;
};
SF.buildArtifacts = async (id, formats) => {
  for (const a of SF.ARTIFACTS) { if (a.fmt && !formats.includes(a.fmt)) continue; if (a.key === 'manifest') continue; SF.buildArtifact(id, a.key); await SF.sleep(0); }
  SF.buildArtifact(id, 'manifest');
};
Object.assign(SF.act, {
  dlArtifact: (el) => { const id = el.dataset.id; const res = SF.runtime.results[id]; if (!res) return; const k = el.dataset.key; if (k === 'manifest') delete res.blobs.manifest; const b = SF.buildArtifact(id, k); SF.download(`${id}_${artifactFile(res, k)}`, b); },
  buildArtifact: (el) => { const res = SF.runtime.results[el.dataset.id]; SF.buildArtifact(el.dataset.id, el.dataset.key); delete res.blobs.manifest; SF.buildArtifact(el.dataset.id, 'manifest'); SF.render(); SF.toast('Artifact created'); },
  dlBundle: async (el) => {
    const id = el.dataset.id; const res = SF.runtime.results[id]; if (!res) return;
    delete res.blobs.manifest; SF.buildArtifact(id, 'manifest');
    const keys = SF.ARTIFACTS.map((a) => a.key).filter((k) => res.blobs[k]);
    const files = await Promise.all(keys.map(async (k) => ({ name: artifactFile(res, k), content: new Uint8Array(await res.blobs[k].arrayBuffer()) })));
    SF.download(`${id}_bundle.zip`, SF.zip(files)); SF.toast(`Bundle with ${files.length} files downloaded`);
  },
});

/* =====================================================================
   STEP 6 / Run results
   ===================================================================== */
SF.reportHTML = (rep) => {
  const icon = { pass: 'checkCircle', warn: 'alert', fail: 'xCircle', info: 'info' };
  const lab = { pass: 'Pass', warn: 'Expected findings', fail: 'Needs review', info: 'Info' };
  return `<div class="callout info mb">${I('info', 15)}<div>${esc(rep.generated_by)} ${SF.fmt(rep.rows_checked)} rows checked · ${new Date(rep.created_at).toLocaleString()}</div></div>
    ${rep.sections.map((s) => `<div class="rep"><span class="rs ${s.status}">${I(icon[s.status], 16)}</span><div class="grow"><div class="row between wrap"><b class="small">${esc(s.title)}</b><span class="chip ${s.status === 'pass' ? 'green' : s.status === 'fail' ? 'coral' : s.status === 'warn' ? 'amber' : 'blue'}">${lab[s.status]}</span></div><div class="small muted">${esc(s.detail)}</div></div></div>`).join('')}`;
};
SF.regions.ledger = () => {
  const st = SF.state; const L = st.ui.ledger; const res = SF.runtime.results[st.ui.ledgerRun]; if (!res) return '';
  const q = L.q.trim().toLowerCase();
  let rows = res.ledger.filter((e) => (L.cls === 'all' || e.case_class === L.cls) && (L.entity === 'all' || e.entity === L.entity) && (L.defect === 'all' || e.defect_id === L.defect) && (!q || LEDGER_COLS.some((c) => String(e[c] ?? '').toLowerCase().includes(q))));
  if (L.sort) { const k = L.sort; rows = rows.slice().sort((a, b) => { const x = a[k], y = b[k]; if (x == null) return 1; if (y == null) return -1; return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * L.dir; }); }
  SF.runtime.ledgerView = rows;
  const per = 20; const page = Math.min(L.page, Math.max(0, Math.ceil(rows.length / per) - 1));
  const shown = ['ledger_id', 'case_class', 'defect_id', 'entity', 'record_ref', 'record_position', 'field', 'original_value', 'injected_value', 'expected_check'];
  const dets = res.val.detected; const detSet = new Set(dets.map((e) => e.ledger_id));
  return `<div class="table-wrap" data-keep-scroll="ledger"><table class="tbl"><thead><tr><th></th>${shown.map((c) => `<th class="sortable" data-act="lgSort" data-val="${c}" aria-sort="${L.sort === c ? (L.dir > 0 ? 'ascending' : 'descending') : 'none'}">${c} ${L.sort === c ? (L.dir > 0 ? '▲' : '▼') : ''}</th>`).join('')}</tr></thead><tbody>
    ${rows.slice(page * per, page * per + per).map((e) => { const open = L.open === e.ledger_id; return `<tr class="clickable" data-act="lgOpen" data-id="${e.ledger_id}" tabindex="0" aria-expanded="${open}"><td>${I(open ? 'chevD' : 'chevR', 13)}</td><td class="mono">${e.ledger_id}</td><td>${SF.h.cls(e.case_class)}</td><td class="mono small">${e.defect_id}</td><td class="mono">${esc(e.entity)}</td><td class="mono">${SF.h.val(e.record_ref)}</td><td class="num">${e.record_position ?? '<span class="muted">removed</span>'}</td><td class="mono">${esc(e.field)}</td><td class="mono cell-trunc">${SF.h.val(e.original_value)}</td><td class="mono cell-trunc">${SF.h.val(e.injected_value)}</td><td class="mono small">${esc(e.expected_check)}</td></tr>
      ${open ? `<tr class="expand"><td colspan="${shown.length + 1}"><div class="grid-2"><div><div class="small"><b>pack_id</b> <span class="mono">${e.pack_id}</span> · <b>config_rule_id</b> <span class="mono">${e.config_rule_id}</span></div><div class="small mt-s"><b>Notes</b> ${esc(e.notes)}</div>
        <div class="small mt-s"><b>Validation</b> ${e.case_class === 'invalid' ? (detSet.has(e.ledger_id) ? `<span class="chip green">Detected</span> ${esc((res.val.violations.filter((v) => v.entity === e.entity && v.pos === e.record_position).map((v) => v.check)).filter((x, i, a) => a.indexOf(x) === i).join(', '))}` : '<span class="chip coral">Not detected</span>') : e.case_class === 'anomalous' ? '<span class="chip amber">Valid anomaly — not a schema violation</span>' : '<span class="chip blue">Boundary value — should pass</span>'}</div></div>
        <div>${e.record_position != null ? `<pre class="code" style="max-height:220px">${SF.highlightJSON(res.data[e.entity][e.record_position])}</pre>` : '<div class="small muted">The record was removed from the output by this defect.</div>'}</div></div></td></tr>` : ''}`; }).join('') || `<tr><td colspan="${shown.length + 1}" class="muted small">No ledger entries match.</td></tr>`}
  </tbody></table></div>${SF.h.pager('lgPage', page, rows.length, per)}`;
};
Object.assign(SF.act, {
  lgSet: (el) => { const L = SF.state.ui.ledger; L[el.dataset.key] = el.value; L.page = 0; SF.renderRegion('ledger'); },
  lgSearch: SF.debounce((el) => { const L = SF.state.ui.ledger; L.q = el.value; L.page = 0; SF.renderRegion('ledger'); }, 200),
  lgSort: (el) => { const L = SF.state.ui.ledger; if (L.sort === el.dataset.val) L.dir = -L.dir; else { L.sort = el.dataset.val; L.dir = 1; } SF.renderRegion('ledger'); },
  lgPage: (el) => { SF.state.ui.ledger.page = +el.dataset.page; SF.renderRegion('ledger'); },
  lgOpen: (el) => { const L = SF.state.ui.ledger; L.open = L.open === el.dataset.id ? null : el.dataset.id; SF.renderRegion('ledger'); },
  lgExport: (el) => { const rows = SF.runtime.ledgerView || []; SF.download(`${el.dataset.id}_anomaly_ledger${rows.length !== SF.runtime.results[el.dataset.id].ledger.length ? '_filtered' : ''}.csv`, SF.toCSV(rows, LEDGER_COLS), 'text/csv'); SF.toast(`Exported ${SF.fmt(rows.length)} ledger rows`); },
});

SF.resultsView = (runId, inWizard) => {
  const st = SF.state; const run = st.runs.find((r) => r.id === runId);
  if (!run) return SF.h.empty('run', 'This run is no longer available', 'Start a new generation to create a dataset.', '<button class="btn primary sm" data-act="newGeneration">New generation</button>');
  const res = SF.runtime.results[runId];
  const head = `<div class="row between wrap mb"><div><h2 class="title" style="font-size:22px">Your dataset is ready</h2><p class="subtitle">Generated in your browser (not by the backend), independently validated and reproduced from seed <span class="mono">${run.seed}</span>.</p></div><div class="row wrap"><span class="chip mono">${run.id}</span><span class="chip mono">${run.pack || ''}</span><span class="chip mono" title="Data fingerprint">${I('hash', 10)} ${run.fingerprint || ''}</span></div></div>`;
  const ms = run.durationMs || 0;
  const cards = `<section class="metrics six" aria-label="Generation metrics">
    ${SF.h.metric('yellow', 'Records generated', SF.compact(run.records), null, `${SF.fmt(run.valid)} valid · ${SF.fmt(run.invalid)} invalid · ${SF.fmt(run.anomalous)} anomalous`)}
    ${SF.h.metric('blue', 'Entities generated', SF.fmt(run.entities), null, res ? SF.topoOrder(res.schema).map((en) => `${en} ${SF.compact(res.data[en].length)}`).join(' · ') : '')}
    ${SF.h.metric('lav', 'Generation duration', SF.fmtDur(ms), null, ms ? `${SF.compact(Math.round(run.records / (ms / 1000)))} records/s incl. validation` : '')}
    ${SF.h.metric(run.validation === 'passed' ? 'green' : 'coral', 'Schema validation', run.validation === 'passed' ? 'Passed' : run.validation === 'warnings' ? 'Review' : 'Failed', null, run.validation === 'passed' ? 'No unexplained violations' : `${SF.fmt(run.unexpected || 0)} unexpected violation(s)`)}
    ${SF.h.metric('coral', 'Defects injected', SF.fmt(run.defectsInjected), null, 'Anomaly ledger entries')}
    ${SF.h.metric('pink', 'Defects detected', SF.fmt(run.defectsDetected), null, res ? `${SF.fmt(res.val.invalidEntries.length)} invalid cases injected` : 'Injected invalid cases caught')}
  </section>`;
  if (!res) {
    return `${head}${cards}<section class="panel mt">${run.source === 'demo' ? `<div class="callout info">${I('info', 16)}<div>This is a seeded <b>demo run</b>. It has summary statistics only — no records, ledger or artifacts exist for it.</div></div>`
      : `<div class="callout info">${I('info', 16)}<div>Generated records are kept in browser memory for the session that created them. Regenerate from the saved configuration — the same seed reproduces identical data, which is verified against the stored fingerprint <span class="mono">${esc(run.fingerprint || '')}</span>.</div></div>
        ${run.sections ? `<h3 class="sub mt mb-s">Saved quality summary</h3>${SF.reportHTML({ generated_by: 'SynthForge client validator (in-browser). Not verified by a backend service.', rows_checked: run.records, created_at: new Date(run.date).toISOString(), sections: run.sections })}` : ''}
        <div class="row mt"><button class="btn primary" data-act="regenerateRun" data-id="${run.id}" ${run.snapshot ? '' : 'disabled'}>${I('refresh', 15)} Regenerate run</button></div>`}</section>`;
  }
  st.ui.ledgerRun = runId;
  const total = run.records; const mix = res.scenario.mix;
  const actual = { valid: 0, invalid: 0, anomalous: 0, boundary: 0 }; Object.values(res.classes).forEach((a) => a.forEach((c) => actual[c]++));
  const catCount = {}; const entCls = {}; const fieldCls = {};
  res.ledger.forEach((e) => { const cat = SF.defectDef(e.defect_id).cat; catCount[cat] = catCount[cat] || { invalid: 0, anomalous: 0, boundary: 0 }; catCount[cat][e.case_class]++; (entCls[e.entity] = entCls[e.entity] || { invalid: 0, anomalous: 0, boundary: 0 })[e.case_class]++; const fk = e.entity + '.' + e.field; (fieldCls[fk] = fieldCls[fk] || { invalid: 0, anomalous: 0, boundary: 0 })[e.case_class]++; });
  const seg = (o) => [['invalid', 'var(--c-invalid)'], ['anomalous', 'var(--c-anom)'], ['boundary', 'var(--c-bound)']].filter(([k]) => o[k]).map(([k, c]) => ({ name: SF.CLS_META[k].label, value: o[k], color: c }));
  const tot = (o) => o.invalid + o.anomalous + o.boundary;
  const checkRel = {}; res.val.related.forEach((v) => { checkRel[v.check] = (checkRel[v.check] || 0) + 1; }); const checkUn = {}; res.val.unexpected.forEach((v) => { checkUn[v.check] = (checkUn[v.check] || 0) + 1; });
  const checks = [...new Set([...Object.keys(checkRel), ...Object.keys(checkUn)])].sort((a, b) => ((checkRel[b] || 0) + (checkUn[b] || 0)) - ((checkRel[a] || 0) + (checkUn[a] || 0)));
  const order = SF.topoOrder(res.schema);
  const L = st.ui.ledger;
  const defectTypes = [...new Set(res.ledger.map((e) => e.defect_id))];
  return `${head}${cards}
  <h2 class="sec mt mb">Quality analytics</h2>
  <div class="grid-2">
    <section class="panel"><div class="panel-head"><h3 class="sub">Requested vs actual quality distribution <span class="muted" style="font-weight:400">(% of records)</span></h3>${SF.charts.legend([['Requested', '#C9CBEF'], ['Actual', '#6B78DC']])}</div>
      ${SF.charts.bars({ labels: ['Valid', 'Invalid', 'Anomalous', 'Boundary'], series: [{ name: 'Requested', color: '#C9CBEF', values: [mix.valid, mix.invalid, mix.anomalous, 0] }, { name: 'Actual', color: '#6B78DC', values: [actual.valid, actual.invalid, actual.anomalous, actual.boundary].map((v) => SF.round((v / (total || 1)) * 100, 2)) }], height: 220, fmt: (v) => SF.round(v, 1) + '%', title: 'Requested vs actual quality (% of records)' })}
      <div class="tiny muted">Actual counts are record-level classes from the ledger. Entities without configured defects stay fully valid.</div></section>
    <section class="panel"><div class="panel-head"><h3 class="sub">Validation results by check</h3>${SF.charts.legend([['Traced to ledger', 'var(--accent)'], ['Unexpected', 'var(--c-invalid)']])}</div>
      ${checks.length ? SF.charts.hbars(checks.map((c) => ({ label: c, mono: true, total: (checkRel[c] || 0) + (checkUn[c] || 0), segments: [{ name: 'Traced to ledger', value: checkRel[c] || 0, color: 'var(--accent)' }, { name: 'Unexpected', value: checkUn[c] || 0, color: 'var(--c-invalid)' }] }))) : `<div class="callout ok">${I('checkCircle', 15)}<div>No constraint violations in the dataset.</div></div>`}</section>
    <section class="panel"><div class="panel-head"><h3 class="sub">Defects by category</h3>${SF.charts.legend([['Invalid', 'var(--c-invalid)'], ['Anomalous', 'var(--c-anom)'], ['Boundary', 'var(--c-bound)']])}</div>
      ${SF.charts.hbars(Object.entries(catCount).sort((a, b) => tot(b[1]) - tot(a[1])).map(([k, o]) => ({ label: SF.cap(k.toLowerCase()), total: tot(o), segments: seg(o) })))}</section>
    <section class="panel"><div class="panel-head"><h3 class="sub">Generation volume by entity</h3></div>
      ${SF.charts.bars({ labels: order, series: [{ name: 'Records', color: '#829DEB', values: order.map((en) => res.data[en].length) }], height: 220, title: 'Volume by entity' })}</section>
  </div>
  <section class="panel mt"><div class="panel-head"><div class="ttl">${I('book', 18)}<h2 class="sec">Anomaly ledger</h2><span class="chip">${SF.fmt(res.ledger.length)} entries</span></div>
    <div class="row wrap"><input class="input sm" style="width:200px" type="search" id="lg-q" placeholder="Search ledger" value="${SF.attr(L.q)}" data-input="lgSearch" aria-label="Search ledger">
      <select class="select sm" style="width:130px" data-change="lgSet" data-key="cls" aria-label="Case class">${SF.h.opts([['all', 'All classes'], ['invalid', 'Invalid'], ['anomalous', 'Anomalous'], ['boundary', 'Boundary']], L.cls)}</select>
      <select class="select sm" style="width:140px" data-change="lgSet" data-key="entity" aria-label="Entity">${SF.h.opts([['all', 'All entities'], ...order], L.entity)}</select>
      <select class="select sm" style="width:170px" data-change="lgSet" data-key="defect" aria-label="Defect">${SF.h.opts([['all', 'All defects'], ...defectTypes.map((d) => [d, SF.defectDef(d).name])], L.defect)}</select>
      <button class="btn sm" data-act="lgExport" data-id="${runId}">${I('download', 14)} Export CSV</button></div></div>
    ${res.ledger.length ? `<div data-region="ledger">${SF.regions.ledger()}</div>` : '<div class="muted small">No deliberate changes were made — this is an all-valid dataset.</div>'}
  </section>
  <div class="layout-split wide-right mt">
    <section class="panel"><div class="panel-head"><div class="ttl">${I('shield', 18)}<h2 class="sec">Quality report</h2></div></div>
      <div class="tiles mb">
        <div class="tile"><div class="tv" style="color:#C23B30">${SF.fmt(res.val.invalidEntries.length)}</div><div class="tl">Deliberately injected defects</div></div>
        <div class="tile"><div class="tv" style="color:#A06A00">${SF.fmt(res.val.anomalous.length)}</div><div class="tl">Valid anomalies</div></div>
        <div class="tile ${res.val.unexpected.length ? 'bad' : ''}"><div class="tv">${SF.fmt(res.val.unexpected.length)}</div><div class="tl">Unexpected generation errors</div></div>
      </div>
      ${SF.reportHTML(res.report)}
      ${res.val.unexpected.length ? `<details class="collapse mt"><summary>${I('chevR', 14, 'class="chev"')} Unexpected violations (${SF.fmt(res.val.unexpected.length)})</summary><div class="cbody"><div class="table-wrap" style="max-height:280px"><table class="tbl"><thead><tr><th>Check</th><th>Entity.field</th><th class="num">Row</th><th>Value</th><th>Detail</th></tr></thead><tbody>${res.val.unexpected.slice(0, 100).map((v) => `<tr><td class="mono">${v.check}</td><td class="mono">${esc(v.entity)}.${esc(v.field)}</td><td class="num">${v.pos}</td><td class="mono cell-trunc">${SF.h.val(v.value)}</td><td class="small">${esc(v.msg)}</td></tr>`).join('')}</tbody></table></div></div></details>` : ''}
      ${res.val.missed.length ? `<details class="collapse mt"><summary>${I('chevR', 14, 'class="chev"')} Injected cases not detected (${SF.fmt(res.val.missed.length)})</summary><div class="cbody small muted">${res.val.missed.slice(0, 50).map((e) => `<div class="mono">${e.ledger_id} · ${e.defect_id} · ${esc(e.entity)}.${esc(e.field)}${e.record_position == null ? ' (record removed)' : ''}</div>`).join('')}</div></details>` : ''}
    </section>
    <section class="panel outline-dark"><div class="panel-head"><div class="ttl">${I('download', 18)}<h2 class="sec">Download center</h2></div></div>
      ${SF.ARTIFACTS.map((a) => { const b = res.blobs[a.key]; const req = !a.fmt || res.config.formats.includes(a.fmt); return `<div class="art"><span class="ft" style="background:${a.color}">${a.type}</span><div class="grow" style="min-width:0"><div class="small" style="font-weight:600">${a.name}</div><div class="tiny muted"><span class="mono">${esc(artifactFile(res, a.key))}</span> · ${b ? SF.bytes(b.size) : '—'}</div></div>${b ? SF.h.status('ready') : SF.h.status('pending')}${b ? `<button class="icon-btn sm" data-act="dlArtifact" data-id="${runId}" data-key="${a.key}" aria-label="Download ${a.name}">${I('download', 14)}</button>` : `<button class="btn sm" data-act="buildArtifact" data-id="${runId}" data-key="${a.key}" title="${req ? '' : 'Not in the requested output formats'}">Create</button>`}</div>`; }).join('')}
      <button class="btn primary lg mt" style="width:100%" data-act="dlBundle" data-id="${runId}">${I('download', 18)} Download Complete Bundle</button>
      <p class="tiny muted" style="margin:8px 0 0">ZIP of every ready artifact plus a manifest with sizes and fingerprints.</p>
    </section>
  </div>`;
};
SF.step6 = () => { const w = W(); if (w.backendJob && w.backendJob.status === 'completed') return SF.backendResultsView(w.backendJob); return w.runId ? SF.resultsView(w.runId, true) : SF.h.empty('zap', 'Nothing generated yet', 'Go back to Preview & Generate to create the dataset.', '<button class="btn primary sm" data-act="goStep" data-step="5">Preview & Generate</button>'); };
}
