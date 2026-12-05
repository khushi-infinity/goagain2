/* ==========================================================================
   SynthForge — backend API client, submission payload and config export
   --------------------------------------------------------------------------
   Contract (see docs/API.md and docs/openapi.yaml):
     POST {base}/generation-jobs                          submit everything at once
     GET  {base}/generation-jobs/{job_id}                 poll status / results
     GET  {base}/generation-jobs/{job_id}/artifacts/{id}  download one artifact
     GET  {base}/generation-jobs/{job_id}/bundle          download all artifacts (zip)
   The base URL comes from <meta name="synthforge-api-base">, or
   window.SYNTHFORGE_API_BASE, defaulting to /api/v1.
   ========================================================================== */
'use strict';
{
const W = () => SF.state.wizard;
const esc = SF.esc, I = SF.icon;

SF.backend = {
  base() {
    let b = window.SYNTHFORGE_API_BASE;
    if (!b) { const m = document.querySelector('meta[name="synthforge-api-base"]'); b = m && m.content; }
    return String(b || '/api/v1').replace(/\/+$/, '');
  },
  endpoints: {
    submit: { method: 'POST', path: '/generation-jobs' },
    status: { method: 'GET', path: '/generation-jobs/{job_id}' },
    artifact: { method: 'GET', path: '/generation-jobs/{job_id}/artifacts/{artifact_id}' },
    bundle: { method: 'GET', path: '/generation-jobs/{job_id}/bundle' },
  },
  url(name, params = {}) { return this.base() + this.endpoints[name].path.replace(/\{(\w+)\}/g, (m, k) => encodeURIComponent(params[k])); },
  async request(name, params, body) {
    const ep = this.endpoints[name];
    let res;
    try {
      res = await fetch(this.url(name, params), { method: ep.method, headers: body ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' }, body: body ? JSON.stringify(body) : undefined });
    } catch (e) { const err = new Error('The backend could not be reached.'); err.kind = 'network'; throw err; }
    let data = null; const text = await res.text();
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!res.ok) { const err = new Error((data && (data.message || data.error)) || `HTTP ${res.status}`); err.kind = res.status === 404 || res.status === 405 ? 'missing' : 'http'; err.status = res.status; err.details = data && data.details; throw err; }
    if (!data || typeof data !== 'object') { const err = new Error('The backend answered, but not with JSON.'); err.kind = 'missing'; throw err; }
    return data;
  },
  submit(payload) { return this.request('submit', {}, payload); },
  status(jobId) { return this.request('status', { job_id: jobId }); },
  async download(url, filename) {
    try { const r = await fetch(url); if (!r.ok) throw new Error('HTTP ' + r.status); SF.download(filename, await r.blob()); }
    catch (e) { SF.toast('Download failed: ' + e.message, 'error'); }
  },
};

/* ---------- export documents ---------- */
SF.packId = (config, scenario) => 'PK-' + SF.hashHex(String(config.seed) + JSON.stringify(scenario.defects.map((d) => d.id))).slice(0, 8).toUpperCase();

SF.buildGenerationConfig = (w) => {
  const c = w.config; const vols = SF.resolveVolumes(w.schema, c);
  return {
    config_version: '1.0',
    project: { name: w.project.name, description: w.project.description || '', use_case: w.project.useCase },
    schema_ref: { name: w.schema.name, source_format: w.format, canonical_version: w.schema.canonical_version, fingerprint: SF.hashHex(JSON.stringify(SF.exportCanonical(w.schema))) },
    random_seed: c.seed,
    locale: c.locale,
    date_range: { start: c.startDate, end: c.endDate },
    seasonality: c.seasonality || 'none',
    output_formats: c.formats.slice(),
    total_records: Object.values(vols).reduce((a, b) => a + b, 0),
    entities: SF.topoOrder(w.schema).map((en) => {
      const v = c.volumes[en] || { mode: 'fixed', count: vols[en] };
      return v.mode === 'ratio' ? { entity: en, volume_mode: 'ratio', parent_entity: v.parent, records_per_parent: Number(v.ratio), resolved_count: vols[en] } : { entity: en, volume_mode: 'fixed', count: Number(v.count), resolved_count: vols[en] };
    }),
    distributions: w.schema.entities.flatMap((e) => e.fields.map((f) => {
      const d = c.distributions[e.name + '.' + f.name];
      const rel = SF.fkOf(w.schema, e.name, f.name);
      return { entity: e.name, field: f.name, distribution: rel ? 'relationship' : (d && d.type) || 'auto', params: rel ? { parent_entity: rel.parent, parent_field: rel.parentField } : (d && d.params) || {} };
    })),
  };
};

SF.buildProfile = (w) => {
  const sc = w.scenario; const vols = SF.resolveVolumes(w.schema, w.config);
  const prof = SF.PROFILES.find((p) => p.key === sc.profile) || { name: 'Custom Scenario' };
  return {
    profile_version: '1.0',
    pack_id: SF.packId(w.config, sc),
    profile: sc.profile, profile_name: prof.name,
    random_seed: w.config.seed,
    quality_mix: { valid_pct: sc.mix.valid, invalid_pct: sc.mix.invalid, anomalous_pct: sc.mix.anomalous },
    rules: sc.defects.map((d) => {
      const def = SF.defectDef(d.type);
      return {
        config_rule_id: d.id, defect_id: d.type, defect_name: def.name, case_class: def.cls, category: def.cat,
        enabled: d.enabled !== false,
        target: { entity: d.entity, field: def.recordLevel ? '*' : d.field },
        targeting: { mode: d.mode === 'percent' ? 'percentage' : 'count', value: Number(d.value) || 0, resolved_count: SF.defectCount(w, d, vols) },
        selection: { strategy: d.strategy, condition: d.strategy === 'conditional' ? d.condition : null },
        params: Object.assign({}, ...(def.params || []).map((p) => ({ [p.key]: p.def })), d.params || {}),
        expected_check: def.check, allow_overlap: !!d.allowOverlap, preserve_constraints: d.preserve !== false,
      };
    }),
  };
};

SF.buildSubmission = (w) => {
  const files = [];
  if (w.source === 'import') {
    if (w.pasteMode) files.push({ role: w.format === 'csv_dict' ? 'data_template' : 'schema', filename: 'pasted.' + ((SF.FORMATS.find((f) => f.key === w.format) || { ext: ['.txt'] }).ext[0].slice(1)), content: w.pasteText });
    else if (w.files.primary) files.push({ role: w.format === 'csv_dict' ? 'data_template' : 'schema', filename: w.files.primary.name, content: w.files.primary.text });
    if (w.format === 'csv_dict' && w.files.dictionary) files.push({ role: 'data_dictionary', filename: w.files.dictionary.name, content: w.files.dictionary.text });
  }
  return {
    request_id: SF.uid('req'),
    submitted_at: new Date().toISOString(),
    client: { app: 'synthforge-web', version: '1.0' },
    project: { id: w.id, name: w.project.name, description: w.project.description || '', use_case: w.project.useCase },
    schema: { source: w.source, source_format: w.source === 'import' ? w.format : w.source, source_files: files, canonical: SF.exportCanonical(w.schema) },
    generation_config: SF.buildGenerationConfig(w),
    profile: SF.buildProfile(w),
  };
};

const slug = (s) => (SF.toSnake(s || 'synthforge') || 'synthforge').slice(0, 60);

/* ---------- actions ---------- */
const pollJob = async (jobId) => {
  const w = W(); const started = Date.now();
  while (Date.now() - started < 60 * 60 * 1000) {
    let job;
    try { job = await SF.backend.status(jobId); } catch (e) { SF.backendModal('error', { message: `Lost contact while checking job ${jobId}: ${e.message}`, jobId }); return; }
    w.backendJob = { ...job, job_id: job.job_id || jobId };
    if (job.status === 'completed') { SF.state.ui.modal = null; w.runId = null; w.step = 6; w.maxStep = 6; SF.touch(); SF.render(); window.scrollTo({ top: 0 }); SF.toast('Dataset ready'); return; }
    if (job.status === 'failed') { SF.backendModal('error', { message: job.error || 'The backend reported that the job failed.', jobId }); return; }
    const el = document.querySelector('[data-region="jobprog"]'); if (el) el.innerHTML = SF.jobProgressHTML();
    await SF.sleep(2000);
  }
  SF.backendModal('error', { message: 'Still not finished after an hour. The job keeps running on the backend.', jobId });
};
SF.jobProgressHTML = () => {
  const j = W().backendJob || {}; const pct = Math.round((Number(j.progress) || 0) * 100);
  return `<div class="row between mb-s small"><span>${esc(j.stage || (j.status === 'queued' ? 'Queued' : 'Working'))}…</span><span class="mono">${pct}%</span></div><div class="bigbar"><i style="width:${pct}%"></i></div><p class="tiny muted mt-s">Job <span class="mono">${esc(j.job_id || '')}</span> · checking every 2 seconds</p>`;
};
SF.backendModal = (kind, info = {}) => {
  const url = SF.backend.url('submit');
  if (kind === 'sending') return SF.modal({ title: 'Sending to the backend', locked: true, html: `<p class="small muted" style="margin:0 0 12px">Submitting the schema, generation configuration and profile in one request.</p><div class="mono small">POST ${esc(url)}</div><div class="bigbar mt"><i style="width:35%" class="indet"></i></div>` });
  if (kind === 'running') return SF.modal({ title: 'Generating on the backend', locked: true, html: `<div data-region="jobprog">${SF.jobProgressHTML()}</div>` });
  const unreachable = info.kind === 'network' || info.kind === 'missing';
  SF.modal({
    title: unreachable ? 'Backend not available yet' : 'Generation failed',
    html: `<p class="small" style="margin:0">${unreachable ? `The request to <span class="mono">POST ${esc(url)}</span> did not reach a working endpoint, so nothing was generated on a server.` : esc(info.message)}</p>
      ${unreachable ? `<p class="small muted">${esc(info.message || '')} When the backend implements this endpoint, the same button will work unchanged. Meanwhile you can download the exact request body or run the generator in your browser.</p>` : ''}
      ${info.details ? `<pre class="code" style="max-height:160px">${SF.highlightJSON(info.details)}</pre>` : ''}`,
    actions: [{ label: 'Close', fn: SF.closeModal }, { label: 'Download request body', fn: () => SF.act.downloadPayload() }, { label: 'Run in browser instead', cls: 'primary', fn: () => { SF.state.ui.modal = null; SF.act.runLocalGeneration(); } }],
  });
};
Object.assign(SF.act, {
  submitGeneration: async () => {
    const w = W(); const v = SF.stepCheck(4);
    if (!v.ok) { SF.toast(v.msg, 'error'); return; }
    const payload = SF.buildSubmission(w);
    SF.backendModal('sending');
    let res;
    try { res = await SF.backend.submit(payload); }
    catch (e) { SF.backendModal('error', { kind: e.kind, message: e.message, details: e.details }); return; }
    const jobId = res.job_id;
    if (!jobId) { SF.backendModal('error', { message: 'The backend accepted the request but returned no job_id.' }); return; }
    w.backendJob = { job_id: jobId, status: res.status || 'queued', progress: 0, submitted_at: payload.submitted_at };
    SF.api.logActivity('generation', `Submitted generation job ${jobId}`, w.project.name);
    SF.touch();
    if (res.status === 'completed') { w.backendJob = res; w.step = 6; w.maxStep = 6; SF.state.ui.modal = null; SF.render(); return; }
    SF.backendModal('running');
    pollJob(jobId);
  },
  exportConfig: () => {
    const w = W(); const v = SF.stepCheck(4);
    if (!v.ok) { SF.toast(v.msg, 'error'); return; }
    const zip = SF.zip([
      { name: 'generation_config.json', content: JSON.stringify(SF.buildGenerationConfig(w), null, 2) },
      { name: 'profile.json', content: JSON.stringify(SF.buildProfile(w), null, 2) },
    ]);
    SF.download(`${slug(w.project.name)}_generation_config.zip`, zip);
    SF.toast('generation_config.json and profile.json downloaded as a zip');
  },
  downloadPayload: () => { const w = W(); SF.download(`${slug(w.project.name)}_generation_request.json`, JSON.stringify(SF.buildSubmission(w), null, 2), 'application/json'); },
  dlBackendArtifact: (el) => { const a = ((W().backendJob || {}).artifacts || [])[+el.dataset.i]; if (a) SF.backend.download(a.url || SF.backend.url('artifact', { job_id: W().backendJob.job_id, artifact_id: a.artifact_id }), a.name || a.artifact_id); },
  dlBackendBundle: () => { const j = W().backendJob; SF.backend.download(j.bundle_url || SF.backend.url('bundle', { job_id: j.job_id }), `${j.job_id}_bundle.zip`); },
});

/* ---------- results returned by the backend ---------- */
SF.backendResultsView = (job) => {
  const s = job.summary || {};
  const item = (label, v) => (v == null ? '' : `<div class="kv"><span>${label}</span><b>${esc(String(v))}</b></div>`);
  const arts = job.artifacts || [];
  const rep = job.quality_report && Array.isArray(job.quality_report.sections) ? job.quality_report : null;
  return `<div class="narrow">
    <h2 class="title">Your dataset is ready</h2>
    <p class="subtitle">Generated and validated by the backend · job <span class="mono">${esc(job.job_id)}</span></p>
    <section class="section"><div class="kv-grid">
      ${item('Records generated', s.records_generated != null ? SF.fmt(s.records_generated) : null)}${item('Entities generated', s.entities_generated)}${item('Generation duration', s.duration_ms != null ? SF.fmtDur(s.duration_ms) : null)}
      ${item('Schema validation', s.schema_validation_status)}${item('Defects injected', s.defects_injected != null ? SF.fmt(s.defects_injected) : null)}${item('Defects detected', s.defects_detected != null ? SF.fmt(s.defects_detected) : null)}
    </div>${!Object.keys(s).length ? '<p class="small muted">The backend returned no summary.</p>' : ''}</section>
    ${rep ? `<section class="section"><h3 class="sec mb">Quality report</h3>${SF.reportHTML({ generated_by: rep.generated_by || 'Validated by the backend.', rows_checked: rep.rows_checked || 0, created_at: rep.created_at || new Date().toISOString(), sections: rep.sections })}</section>` : ''}
    <section class="section"><div class="row between mb"><h3 class="sec">Downloads</h3>${arts.length ? `<button class="btn primary" data-act="dlBackendBundle">${I('download', 15)} Download complete bundle</button>` : ''}</div>
      ${arts.length ? arts.map((a, i) => `<div class="art"><span class="ft" style="background:var(--lav)">${esc((a.type || '').toUpperCase().slice(0, 5))}</span><div class="grow"><div class="small" style="font-weight:600">${esc(a.label || a.name)}</div><div class="tiny muted mono">${esc(a.name || '')}${a.size_bytes != null ? ' · ' + SF.bytes(a.size_bytes) : ''}</div></div><button class="icon-btn sm" data-act="dlBackendArtifact" data-i="${i}" aria-label="Download ${SF.attr(a.name || '')}">${I('download', 14)}</button></div>`).join('') : '<p class="small muted">The backend listed no artifacts for this job.</p>'}
    </section>
  </div>`;
};
}
