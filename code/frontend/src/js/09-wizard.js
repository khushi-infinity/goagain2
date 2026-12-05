/* ==========================================================================
   SynthForge — New Generation workflow (shell + steps 1–4)
   ========================================================================== */
'use strict';

SF.STEPS = [['Schema', 'Import & convert'], ['Relationships & Rules', 'Review structure'], ['Generation Configuration', 'Volumes & distributions'], ['Scenario Builder', 'Defects & anomalies'], ['Preview & Generate', 'Review the plan'], ['Results & Export', 'Quality & artifacts']];
const W = () => SF.state.wizard;
const esc = SF.esc, I = SF.icon;

SF.autosaveHTML = () => { const w = W(); return w.savedAt ? `<span class="dotc"></span>Saved ${SF.timeAgo(w.savedAt)}` : w.dirty ? '<span class="dotc" style="background:var(--amber)"></span>Saving…' : '<span class="dotc" style="background:var(--border-strong)"></span>Draft not saved yet'; };

/* ---------- config / scenario helpers ---------- */
SF.initConfigForSchema = (w) => {
  const defs = SF.defaultVolumes(w.schema, SF.state.settings.defaultVolume || 1000);
  const old = w.config.volumes || {};
  w.config.volumes = {}; Object.keys(defs).forEach((k) => (w.config.volumes[k] = old[k] && (old[k].mode !== 'ratio' || SF.findEntity(w.schema, old[k].parent)) ? old[k] : defs[k]));
  const keys = new Set(); w.schema.entities.forEach((e) => e.fields.forEach((f) => keys.add(e.name + '.' + f.name)));
  Object.keys(w.config.distributions || {}).forEach((k) => { if (!keys.has(k)) delete w.config.distributions[k]; });
  w.config.distributions = w.config.distributions || {};
};
SF.makeDefect = (w, type, entName, fieldName) => {
  const def = SF.defectDef(type); const ents = SF.defectEntities(type, w.schema);
  const ent = ents.find((e) => e.name === entName) || ents[0];
  const fields = ent ? SF.defectFields(type, ent, w.schema) : [];
  return { id: SF.uid('def'), type, entity: ent ? ent.name : '', field: def.recordLevel ? '*' : (fields.find((f) => f.name === fieldName) || fields[0] || {}).name || '', mode: 'count', value: 0, strategy: 'random', condition: { field: '', op: '=', value: '' },
    params: Object.assign({}, ...(def.params || []).map((p) => ({ [p.key]: p.def }))), allowOverlap: false, preserve: true, enabled: true, expanded: false };
};
SF.applyProfile = (w, key) => {
  const prof = SF.PROFILES.find((p) => p.key === key); if (!prof || !w.schema) return;
  const sc = w.scenario; sc.profile = key;
  if (sc.volumeBoost && key !== 'high_volume') { Object.values(w.config.volumes).forEach((v) => { if (v.mode === 'fixed') v.count = Math.round(v.count / sc.volumeBoost); }); sc.volumeBoost = 0; }
  if (!prof.mix) return;
  sc.mix = { valid: prof.mix[0], invalid: prof.mix[1], anomalous: prof.mix[2] };
  if (prof.scale && !sc.volumeBoost) { Object.values(w.config.volumes).forEach((v) => { if (v.mode === 'fixed') v.count = v.count * prof.scale; }); sc.volumeBoost = prof.scale; }
  sc.defects = []; const used = new Set();
  const vols = SF.resolveVolumes(w.schema, w.config); const load = {};
  prof.defects.forEach((type) => {
    const def = SF.defectDef(type);
    const ents = SF.defectEntities(type, w.schema).slice().sort((a, b) => ((load[a.name + def.cls] || 0) - (load[b.name + def.cls] || 0)) || ((vols[b.name] || 0) - (vols[a.name] || 0)));
    for (const e of ents) {
      const tg = SF.ruleTargets(w.schema); const pen = (f) => (SF.fkOf(w.schema, e.name, f.name) && type !== 'broken_fk' ? 2 : 0) + (tg.has(e.name + '.' + f.name) && !['incorrect_derived', 'inconsistent_totals'].includes(type) ? 1 : 0);
      const fields = def.recordLevel ? [{ name: '*' }] : SF.defectFields(type, e, w.schema).slice().sort((a, b) => pen(a) - pen(b));
      const f = fields.find((x) => !used.has(type + e.name + x.name));
      if (f) { used.add(type + e.name + f.name); load[e.name + def.cls] = (load[e.name + def.cls] || 0) + 1; sc.defects.push(SF.makeDefect(w, type, e.name, f.name)); break; }
    }
  });
  sc.autoAllocate = true; SF.autoAllocate(w);
};
SF.autoAllocate = (w) => {
  const vols = SF.resolveVolumes(w.schema, w.config); const sc = w.scenario;
  const groups = {};
  sc.defects.filter((d) => d.enabled !== false).forEach((d) => { const cls = SF.defectDef(d.type).cls; const k = cls + '|' + d.entity; (groups[k] = groups[k] || []).push(d); });
  Object.entries(groups).forEach(([k, ds]) => {
    const [cls, en] = k.split('|'); const n = vols[en] || 0;
    const pct = cls === 'invalid' ? sc.mix.invalid : cls === 'anomalous' ? sc.mix.anomalous : (sc.profile === 'boundary' ? 10 : 4);
    const each = Math.floor((n * pct) / 100 / ds.length);
    ds.forEach((d) => { d.mode = 'count'; d.value = Math.max(pct > 0 && n ? 1 : 0, each); });
  });
};
SF.setMix = (w, key, v) => {
  const m = w.scenario.mix; v = SF.clamp(Number(v) || 0, 0, 100);
  if (key === 'valid') { const rest = 100 - v; const tot = m.invalid + m.anomalous; const ratio = tot ? m.invalid / tot : 0.67; m.valid = v; m.invalid = SF.round(rest * ratio, 2); m.anomalous = SF.round(rest - m.invalid, 2); }
  else { const other = key === 'invalid' ? 'anomalous' : 'invalid'; m[key] = v; m.valid = SF.round(100 - v - m[other], 2); if (m.valid < 0) { m[other] = SF.round(m[other] + m.valid, 2); m.valid = 0; } }
  if (w.scenario.profile !== 'custom') w.scenario.profile = 'custom';
  if (w.scenario.autoAllocate !== false) SF.autoAllocate(w);
};
SF.defectCount = (w, d, vols) => { const n = (vols || SF.resolveVolumes(w.schema, w.config))[d.entity] || 0; return Math.min(n, d.mode === 'percent' ? Math.round((n * (Number(d.value) || 0)) / 100) : Math.round(Number(d.value) || 0)); };

/** Feasibility checker — warnings with explanations and suggested fixes. */
SF.feasibility = (w) => {
  const out = []; const status = {}; const sc = w.scenario; const schema = w.schema;
  if (!schema) return { items: out, status, errors: 0 };
  const vols = SF.resolveVolumes(schema, w.config);
  const mark = (d, lvl) => { if (!d) return; const cur = status[d.id]; if (lvl === 'error' || (lvl === 'warning' && cur !== 'error')) status[d.id] = lvl; };
  const name = (d) => `${SF.defectDef(d.type).name} on ${d.entity}${d.field && d.field !== '*' ? '.' + d.field : ''}`;
  const active = sc.defects.filter((d) => d.enabled !== false);
  const perEntity = {};
  active.forEach((d) => {
    const def = SF.defectDef(d.type); const ent = SF.findEntity(schema, d.entity);
    if (!ent) { out.push({ level: 'error', msg: `${def.name}: target entity “${d.entity || '—'}” does not exist.`, fix: { label: 'Remove defect', act: 'removeDefect', id: d.id } }); mark(d, 'error'); return; }
    if (!def.recordLevel) {
      const f = SF.findField(ent, d.field);
      if (!f) { out.push({ level: 'error', msg: `${def.name}: choose a target field on ${d.entity}.`, fix: { label: 'Configure', act: 'expandDefect', id: d.id } }); mark(d, 'error'); return; }
      if (!SF.defectFields(d.type, ent, schema).some((x) => x.name === f.name)) { out.push({ level: 'error', msg: `${d.entity}.${f.name} does not support “${def.name}” (${f.type}${f.pk ? ', primary key' : ''}${f.required ? '' : ', optional'}).`, why: 'Pick a field whose type and constraints make this defect meaningful.', fix: { label: 'Pick a valid field', act: 'fixDefectField', id: d.id } }); mark(d, 'error'); }
    } else if (!SF.defectEntities(d.type, schema).some((e) => e.name === d.entity)) { out.push({ level: 'error', msg: `${def.name} cannot target ${d.entity}.`, why: d.type === 'missing_batches' ? 'Removing parent records would orphan their children; choose a leaf entity with a date field.' : 'The entity lacks what this defect needs (relationship, rule or date field).', fix: { label: 'Remove defect', act: 'removeDefect', id: d.id } }); mark(d, 'error'); }
    const n = vols[d.entity] || 0; const req = d.mode === 'percent' ? Math.round((n * (Number(d.value) || 0)) / 100) : Math.round(Number(d.value) || 0);
    if (req > n) { out.push({ level: 'error', msg: `${name(d)} requests ${SF.fmt(req)} records but ${d.entity} only has ${SF.fmt(n)}.`, fix: { label: `Cap at ${SF.fmt(n)}`, act: 'capDefect', id: d.id } }); mark(d, 'error'); }
    if (req === 0) { out.push({ level: 'warning', msg: `${name(d)} targets 0 records and will have no effect.`, fix: { label: 'Configure', act: 'expandDefect', id: d.id } }); mark(d, 'warning'); }
    if (d.strategy === 'conditional' && !(d.condition && d.condition.field)) { out.push({ level: 'error', msg: `${name(d)} uses conditional targeting without a condition.`, fix: { label: 'Configure', act: 'expandDefect', id: d.id } }); mark(d, 'error'); }
    if ((d.type === 'duplicate_pk' || d.type === 'duplicate_records') && d.preserve !== false) { out.push({ level: 'warning', msg: `${name(d)} breaks primary-key uniqueness, which conflicts with “preserve unrelated constraints”.`, why: 'Uniqueness cannot be preserved for duplicated keys; the setting only applies to other constraints.', fix: { label: 'Turn off preservation', act: 'noPreserve', id: d.id } }); mark(d, 'warning'); }
    if (!d.allowOverlap && !['duplicate_records', 'orphan_records', 'volume_spike'].includes(d.type)) perEntity[d.entity] = (perEntity[d.entity] || 0) + req;
    const inputs = new Set(); (schema.rules || []).filter((r) => r.entity === d.entity && r.type === 'derived' && r.enabled !== false).forEach((r) => (r.expression.match(/[A-Za-z_]\w*/g) || []).forEach((t) => inputs.add(t)));
    if (def.cls === 'anomalous' && inputs.has(d.field) && d.preserve === false) { out.push({ level: 'warning', msg: `${name(d)}: derived values that use ${d.field} will not be recomputed.`, why: 'With preservation off, the derived rule cannot be maintained and validation will report related violations.', fix: { label: 'Preserve constraints', act: 'yesPreserve', id: d.id } }); mark(d, 'warning'); }
    if (def.cls === 'invalid' && inputs.has(d.field)) out.push({ level: 'info', msg: `${name(d)}: derived rules using ${d.field} can't be maintained for affected records — validation will trace those as related, not unexpected.` });
  });
  Object.entries(perEntity).forEach(([en, n]) => { if (n > (vols[en] || 0)) { out.push({ level: 'error', msg: `Defects on ${en} need ${SF.fmt(n)} distinct records but only ${SF.fmt(vols[en] || 0)} exist.`, why: 'Without overlap, each record can receive only one defect.', fix: { label: 'Allow overlap on these defects', act: 'allowOverlapEntity', id: en } }); active.filter((d) => d.entity === en).forEach((d) => mark(d, 'error')); } });
  const byField = {}; active.forEach((d) => { if (d.field && d.field !== '*') { const k = d.entity + '.' + d.field; (byField[k] = byField[k] || []).push(d); } });
  Object.entries(byField).forEach(([k, ds]) => { if (ds.length > 1 && ds.some((d) => d.allowOverlap)) { out.push({ level: 'warning', msg: `${ds.length} overlapping defects target ${k}; a later defect may overwrite an earlier one on the same record.`, fix: { label: 'Disable overlap', act: 'noOverlapField', id: k } }); ds.forEach((d) => mark(d, 'warning')); } });
  // quality-mix coverage
  const total = Object.values(vols).reduce((a, b) => a + b, 0);
  ['invalid', 'anomalous'].forEach((cls) => {
    const want = Math.round((total * sc.mix[cls]) / 100); const ds = active.filter((d) => SF.defectDef(d.type).cls === cls);
    const have = ds.reduce((s, d) => s + Math.min(vols[d.entity] || 0, d.mode === 'percent' ? Math.round(((vols[d.entity] || 0) * d.value) / 100) : Number(d.value) || 0), 0);
    if (want > 0 && !ds.length) out.push({ level: 'warning', msg: `The quality mix asks for ${SF.pct(sc.mix[cls], 1)} ${cls} records, but no ${cls} defects are configured.`, fix: { label: cls === 'invalid' ? 'Add null-value defect' : 'Add outlier defect', act: 'addRecommended', id: cls } });
    else if (want > 0 && Math.abs(have - want) / want > 0.1) out.push({ level: 'warning', msg: `Configured ${cls} defects cover ${SF.fmt(have)} records; the quality mix asks for ${SF.fmt(want)} (${SF.pct(sc.mix[cls], 1)} of ${SF.fmt(total)}).`, why: have < want ? 'Entities without defects stay fully valid, so their share is not covered. Add defects on more entities or raise counts.' : 'Counts were edited manually.', fix: { label: 'Auto-allocate counts', act: 'autoAllocateNow', id: '' } });
    else if (want === 0 && have > 0) out.push({ level: 'info', msg: `${SF.fmt(have)} ${cls} records are configured although the quality mix asks for 0%.` });
  });
  active.forEach((d) => { if (!status[d.id]) status[d.id] = 'ready'; });
  return { items: out, status, errors: out.filter((x) => x.level === 'error').length, warnings: out.filter((x) => x.level === 'warning').length };
};

/* ---------- wizard page ---------- */
SF.pages.new = {
  render() {
    const w = W(); const step = w.step;
    const body = [SF.step1, SF.step2, SF.step3, SF.step4, SF.step5, SF.step6][step - 1]();
    return `<nav class="stepper" aria-label="Generation steps">${SF.STEPS.map(([t], i) => { const n = i + 1; const done = n < w.maxStep || (n === 6 && w.runId); const can = n <= w.maxStep; return `<button class="step ${n === step ? 'active' : ''} ${done && n !== step ? 'done' : ''}" data-act="goStep" data-step="${n}" ${can ? '' : 'disabled'} ${n === step ? 'aria-current="step"' : ''}><span class="sn">${done && n !== step ? I('check', 13) : n}</span><span class="st">${t}</span></button>`; }).join('')}</nav>
    <div class="step-body">${body}</div>
    ${SF.wizardFoot()}`;
  },
};
SF.wizardFoot = () => {
  const w = W(); const s = w.step; const v = SF.stepCheck(s);
  let next = '';
  if (s < 5) next = `<button class="btn primary" data-act="nextStep">Continue ${I('arrowR', 15)}</button>`;
  else if (s === 5) next = w.runId && SF.runtime.results[w.runId] ? `<button class="btn" data-act="goStep" data-step="6">View results ${I('arrowR', 15)}</button>` : '';
  else next = `<button class="btn primary" data-act="newGeneration">${I('plus', 15)} New generation</button>`;
  return `<div class="wizard-foot">
    ${s > 1 ? `<button class="btn ghost" data-act="prevStep">${I('arrowL', 15)} Back</button>` : ''}
    <div class="grow small" style="${v.ok ? 'color:var(--muted)' : 'color:#B43226'}">${v.ok ? `Step ${s} of 6` : `${esc(v.msg)}`}</div>
    ${next}</div>`;
};
SF.stepCheck = (s) => {
  const w = W();
  if (s === 1) { if (!w.schema) return { ok: false, msg: 'Import a schema, start from a sample, or create one manually to continue.' }; if (!w.project.name.trim()) return { ok: false, msg: 'Give the project a name to continue.' }; }
  if (s === 2) { const errs = SF.validateSchema(w.schema).filter((i) => i.level === 'error'); if (errs.length) return { ok: false, msg: errs[0].msg }; }
  if (s === 3) { const v = SF.resolveVolumes(w.schema, w.config); const tot = Object.values(v).reduce((a, b) => a + b, 0); if (!tot) return { ok: false, msg: 'Set at least one entity volume above zero.' }; if (tot > 500000) return { ok: false, msg: 'Browser generation is limited to 500,000 records per run.' }; if (w.config.startDate > w.config.endDate) return { ok: false, msg: 'Start date must be before end date.' }; if (!w.config.formats.length) return { ok: false, msg: 'Choose at least one output format.' }; }
  if (s === 4) { const f = SF.feasibility(w); if (f.errors) return { ok: false, msg: `${f.errors} feasibility error(s) to resolve first.` }; }
  return { ok: true };
};
Object.assign(SF.act, {
  goStep: (el) => { const w = W(); const n = +el.dataset.step; if (n <= w.maxStep) { w.step = n; SF.state.navKey = 'new'; SF.persist(); SF.render(); window.scrollTo({ top: 0 }); } },
  prevStep: () => { const w = W(); if (w.step > 1) { w.step--; SF.state.navKey = 'new'; SF.persist(); SF.render(); window.scrollTo({ top: 0 }); } },
  nextStep: () => {
    const w = W(); const v = SF.stepCheck(w.step);
    if (!v.ok) { SF.toast(v.msg, 'error'); return; }
    if (w.step === 1 && w.schema) SF.initConfigForSchema(w);
    w.step++; w.maxStep = Math.max(w.maxStep, w.step); SF.state.navKey = 'new'; SF.touch(); SF.render(); window.scrollTo({ top: 0 });
  },
  _saveDraftUnused: async () => { const w = W(); if (!w.project.name.trim()) { w.project.name = (w.schema && w.schema.name) || 'Untitled project'; } await SF.api.saveDraft(w); w.savedAt = Date.now(); w.dirty = false; SF.persist(); SF.toast('Draft saved to My Projects'); SF.render(); },
});

/* =====================================================================
   STEP 1 — Schema importer
   ===================================================================== */
const PROC_STAGES = ['Reading schema', 'Detecting entities', 'Extracting fields', 'Identifying relationships', 'Extracting constraints', 'Converting to canonical representation', 'Validating canonical schema'];
SF.regions.proc = () => {
  const p = W().processing; if (!p) return '';
  const r = p.result;
  const detail = r ? [`${(p.textLen / 1024).toFixed(1)} KB read`, `${r.stats.entities} entities`, `${r.stats.fields} fields`, `${r.stats.relationships} relationships`, `${r.stats.constraints} constraints, ${r.stats.rules} rules`, `${r.warnings.length} warnings, ${r.unsupported.length} unsupported`, r.issues.filter((i) => i.level === 'error').length ? `${r.issues.filter((i) => i.level === 'error').length} issue(s) need review` : 'Schema is consistent'] : [];
  const pct = p.status === 'done' ? 100 : Math.round((p.stage / PROC_STAGES.length) * 100);
  return `<div class="panel-head"><div class="ttl">${I('refresh', 18)}<h2 class="sec">${p.status === 'error' ? 'Import failed' : p.status === 'done' ? 'Schema converted' : 'Processing schema…'}</h2></div><span class="small muted">${pct}%</span></div>
    <div class="bigbar mb" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%;${p.status === 'error' ? 'background:var(--coral)' : ''}"></i></div>
    <div class="proc-list">${PROC_STAGES.map((s, i) => { const cls = p.status === 'error' && i === p.stage ? 'fail' : i < p.stage || p.status === 'done' ? 'done' : i === p.stage ? 'run' : ''; return `<div class="proc-step ${cls}"><span class="pi">${cls === 'done' ? I('check', 12) : cls === 'fail' ? I('x', 12) : ''}</span><span class="grow">${s}</span>${cls === 'done' && detail[i] ? `<span class="small muted">${esc(detail[i])}</span>` : ''}</div>`; }).join('')}</div>
    ${p.status === 'error' ? `<div class="callout err mt">${I('alert', 16)}<div><b>${esc(PROC_STAGES[p.stage])} failed.</b> ${esc(p.error)}<br><span class="small">Check the file matches the selected format, or try “Load example” to see what the importer expects.</span></div></div>` : ''}`;
};
SF.step1 = () => {
  const w = W(); const fmt = SF.FORMATS.find((f) => f.key === w.format);
  const accept = (slot) => (slot === 'dictionary' ? ['.csv'] : fmt.ext);
  const fileRow = (slot, label) => {
    const f = w.files[slot];
    if (f) return `<div class="file-row">${I('file', 20)}<div class="grow"><div class="row between"><b class="small">${esc(f.name)}</b><span class="tiny muted">${SF.bytes(f.size)}</span></div><div class="tiny ${f.error ? '' : 'muted'}" style="${f.error ? 'color:#B43226' : ''}">${f.error ? esc(f.error) : f.progress < 100 ? 'Reading… ' + f.progress + '%' : label + ' · ready'}</div><div class="bar"><i style="width:${f.progress}%;${f.error ? 'background:var(--coral)' : ''}"></i></div></div><button class="icon-btn sm" data-act="removeFile" data-slot="${slot}" aria-label="Remove ${esc(f.name)}">${I('x', 14)}</button></div>`;
    return `<label class="dropzone" data-drop="${slot}" for="file-${slot}" tabindex="0" role="button" aria-label="Upload ${label}"><span class="dz-ic">${I('upload', 20)}</span><b>${label}</b><span class="small muted"><span class="link">Browse files</span> or drag and drop · ${accept(slot).join(', ')}</span></label>
      <input id="file-${slot}" type="file" class="sr-only" accept="${accept(slot).join(',')}" data-change="pickUpload" data-slot="${slot}">`;
  };
  const pills = (items, cur, act) => `<div class="pills" role="radiogroup">${items.map(([k, l]) => `<button class="pill ${cur === k ? 'on' : ''}" role="radio" aria-checked="${cur === k}" data-act="${act}" data-val="${k}">${l}</button>`).join('')}</div>`;
  const busy = w.processing && w.processing.status === 'running';
  return `<div class="narrow">
    <h2 class="title">Start with your schema</h2>
    <p class="subtitle">Import your existing data structure. We'll take care of understanding and preparing it for generation.</p>
    <section class="section">
      <div class="form-grid">
        <div class="field"><label for="wz-name">Project name</label><input id="wz-name" class="input" placeholder="e.g. Retail Order ETL Testing" data-bind="wizard.project.name" value="${SF.attr(w.project.name)}" maxlength="80"></div>
        <div class="field"><label for="wz-desc">Short description</label><input id="wz-desc" class="input" placeholder="Optional" data-bind="wizard.project.description" value="${SF.attr(w.project.description)}" maxlength="160"></div>
      </div>
      <div class="field mt"><span class="lbl">Testing use case</span>${pills(SF.USE_CASES.map((u) => [u.key, u.name]), w.project.useCase, 'setUseCase')}</div>
    </section>
    <section class="section">
      <h3 class="sec">Schema source</h3>
      ${pills([['import', 'Import a file'], ['sample', 'Start with a sample'], ['manual', 'Create manually']], w.source, 'setSource')}
      ${w.source === 'import' ? `
        <div class="field mt"><span class="lbl">Format</span>${pills(SF.FORMATS.map((f) => [f.key, f.name]), w.format, 'setFormat')}
          <span class="hint">${fmt.desc} Accepts ${fmt.ext.join(', ')}. <button class="link" data-act="loadExample" data-val="${fmt.key}">Load an example file</button> · <label class="check" style="font-size:12px;display:inline-flex"><input type="checkbox" ${w.pasteMode ? 'checked' : ''} data-bind="wizard.pasteMode"> Paste text instead</label></span></div>
        ${w.format === 'csv_dict' ? `<p class="small muted mt-s">Two files: a <b>data template</b> CSV whose header lists the columns, and a <b>data dictionary</b> CSV with one row per field (<span class="mono">field_name, data_type, required, unique, min, max, max_length, allowed_values, pattern</span>).</p>` : ''}
        <div class="mt ${w.format === 'csv_dict' ? 'grid-2' : ''}">
          ${w.pasteMode ? `<textarea id="wz-paste" class="textarea mono" rows="10" aria-label="Schema text" placeholder="Paste your ${fmt.name} here" data-bind="wizard.pasteText">${esc(w.pasteText)}</textarea>` : fileRow('primary', w.format === 'csv_dict' ? 'Data template (CSV)' : `${fmt.name} file`)}
          ${w.format === 'csv_dict' ? fileRow('dictionary', 'Data dictionary (CSV)') : ''}
        </div>
        ${w.importError ? `<div class="callout err mt">${I('alert', 16)}<div>${esc(w.importError)}</div></div>` : ''}
        <div class="mt"><button class="btn primary" data-act="processSchema" ${busy ? 'aria-busy="true"' : ''}>${I('zap', 15)} Convert to canonical schema</button></div>`
      : w.source === 'manual' ? `<p class="small muted mt">Define entities, fields, relationships and rules yourself. We start you with one entity and a primary key.</p><button class="btn primary" data-act="createManual">${I('plus', 15)} Create empty schema</button>`
      : `<div class="field mt"><span class="lbl">Sample</span>${pills(SF.SAMPLE_META.map((m) => [m.key, m.name]), w.sampleKey, 'setSample')}<span class="hint">${esc(SF.SAMPLE_META.find((m) => m.key === w.sampleKey).desc)}</span></div><div class="mt"><button class="btn primary" data-act="useSample">${I('sparkle', 15)} Use this sample</button></div>`}
    </section>
    ${w.processing ? `<section class="section" data-region="proc" aria-live="polite">${SF.regions.proc()}</section>` : ''}
    ${w.importResult && w.schema && (!w.processing || w.processing.status === 'done') ? SF.importResultsHTML() : ''}
  </div>`;
};
SF.importResultsHTML = () => {
  const w = W(); const r = w.importResult; const st = SF.schemaStats(w.schema);
  const issues = r.issues || SF.validateSchema(w.schema);
  return `<section class="section"><div class="panel-head"><div class="ttl">${I('checkCircle', 18)}<h2 class="sec">Import results</h2></div><button class="btn sm" data-act="goDesigner">Review in designer ${I('arrowR', 14)}</button></div>
    <div class="tiles">${[['Entities', st.entities], ['Fields', st.fields], ['Relationships', st.relationships], ['Constraints', st.constraints], ['Warnings', r.warnings.length, r.warnings.length ? 'warn' : ''], ['Unsupported', r.unsupported.length, r.unsupported.length ? 'bad' : '']].map(([l, v, c]) => `<div class="tile ${c || ''}"><div class="tv">${v}</div><div class="tl">${l}</div></div>`).join('')}</div>
    ${issues.filter((i) => i.level === 'error').map((i) => `<div class="callout err mt-s">${I('alert', 16)}<div>${esc(i.msg)}</div></div>`).join('')}
    ${r.unsupported.length ? `<h3 class="sub mt">Unsupported constructs — need manual review</h3><div class="table-wrap mt-s"><table class="tbl"><thead><tr><th>Location</th><th>Construct</th><th>What to do</th></tr></thead><tbody>${r.unsupported.map((u) => `<tr><td class="mono">${esc(u.where)}</td><td>${esc(u.construct)}</td><td class="small">${esc(u.action)}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${r.warnings.length ? `<details class="collapse mt" ${r.warnings.length <= 4 ? 'open' : ''}><summary>${I('chevR', 14, 'class="chev"')} ${r.warnings.length} warning(s)</summary><div class="cbody">${r.warnings.map((x) => `<div class="callout warn mb-s">${I('alert', 14)}<div><span class="mono">${esc(x.where)}</span> — ${esc(x.msg)}</div></div>`).join('')}</div></details>` : ''}
    <details class="collapse mt"><summary>${I('chevR', 14, 'class="chev"')} ${I('json', 15)} Canonical JSON <span class="small muted" style="font-weight:400">· ${SF.bytes(JSON.stringify(w.schema).length)}</span></summary><div class="cbody"><div class="row mb-s"><button class="btn sm" data-act="copyCanonical">${I('copy', 14)} Copy</button><button class="btn sm" data-act="downloadCanonical">${I('download', 14)} Download</button></div><pre class="code">${SF.highlightJSON(SF.exportCanonical(w.schema))}</pre></div></details>
  </section>`;
};
SF.exportCanonical = (s) => JSON.parse(JSON.stringify({ canonical_version: s.canonical_version, name: s.name, source_format: s.source_format, entities: s.entities.map((e) => ({ name: e.name, description: e.description, fields: e.fields.map(({ id, semanticConfirmed, ...f }) => f) })), relationships: s.relationships.map(({ id, ...r }) => r), rules: s.rules.map(({ id, ...r }) => r), warnings: s.warnings, unsupported: s.unsupported }));

SF.readUpload = (file, slot) => {
  const w = W();
    const fmt = SF.FORMATS.find((f) => f.key === w.format); const allowed = slot === 'dictionary' ? ['.csv'] : fmt.ext;
  const ext = (file.name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
  const rec = { name: file.name, size: file.size, progress: 0, text: '', error: null };
  w.files[slot] = rec;
  if (!allowed.includes(ext)) { rec.error = `“${ext || 'no extension'}” is not a ${fmt.name} file. Expected ${allowed.join(', ')}.`; rec.progress = 100; SF.render(); return; }
  if (file.size > 10 * 1048576) { rec.error = 'File is larger than 10 MB.'; rec.progress = 100; SF.render(); return; }
  if (!file.size) { rec.error = 'File is empty.'; rec.progress = 100; SF.render(); return; }
  const fr = new FileReader();
  fr.onprogress = (e) => { if (e.lengthComputable) { rec.progress = Math.round((e.loaded / e.total) * 100); SF.render(); } };
  fr.onload = () => { rec.text = fr.result; rec.progress = 100; w.processing = null; w.importError = null; SF.touch(); SF.render(); };
  fr.onerror = () => { rec.error = 'The file could not be read.'; rec.progress = 100; SF.render(); };
  SF.render(); fr.readAsText(file);
};
SF.finishImport = (w, result, fromName) => {
  w.importResult = { stats: result.stats, warnings: result.warnings, unsupported: result.unsupported, issues: result.issues };
  w.schema = result.schema;
  if (!w.project.name.trim()) w.project.name = result.schema.name || fromName || 'Untitled project';
  SF.initConfigForSchema(w); SF.applyProfile(w, w.scenario.profile && w.scenario.profile !== 'custom' ? w.scenario.profile : 'mixed');
  w.maxStep = Math.max(w.maxStep, 2); w.runId = null; SF.runtime.preview = null;
  SF.state.ui.entity = w.schema.entities[0] ? w.schema.entities[0].name : null; SF.state.ui.field = null;
  SF.api.saveSchema({ id: 'sch_' + w.id, name: w.schema.name || w.project.name, format: w.format, schema: SF.clone(w.schema), updatedAt: Date.now(), source: 'local' });
  SF.touch();
};
Object.assign(SF.act, {
  setUseCase: (el) => { W().project.useCase = el.dataset.val; SF.touch(); SF.render(); },
  setSource: (el) => { W().source = el.dataset.val; SF.touch(); SF.render(); },
  setFormat: (el) => { const w = W(); if (w.format !== el.dataset.val) { w.format = el.dataset.val; w.files = { primary: null, dictionary: null }; w.processing = null; w.importError = null; } SF.touch(); SF.render(); },
  setSample: (el) => { W().sampleKey = el.dataset.val; SF.render(); },
  setSourceClear: () => {},
  pickUpload: (el) => { const f = el.files && el.files[0]; if (f) SF.readUpload(f, el.dataset.slot); el.value = ''; },
  removeFile: (el) => { const w = W(); w.files[el.dataset.slot] = null; w.processing = null; SF.touch(); SF.render(); },
  loadExample: (el) => {
    const w = W(); const k = el.dataset.val; const ex = SF.EXAMPLE_FILES[k];
    w.format = k; w.pasteMode = false; w.processing = null; w.importError = null;
    w.files = { primary: { name: ex.name, size: ex.text.length, progress: 100, text: ex.text, error: null }, dictionary: k === 'csv_dict' ? { name: ex.dictName, size: ex.dict.length, progress: 100, text: ex.dict, error: null } : null };
    SF.touch(); SF.render(); SF.toast(`Loaded example ${ex.name}`);
  },
  processSchema: async () => {
    const w = W();
    if (w.processing && w.processing.status === 'running') return;
    const pf = w.files.primary, df = w.files.dictionary; const fmtName = SF.FORMATS.find((f) => f.key === w.format).name;
    w.importError = null;
    if (w.pasteMode ? !w.pasteText.trim() : !pf) w.importError = w.pasteMode ? `Paste your ${fmtName} text first.` : `Add a ${fmtName} file first — browse, drag and drop, or load the example.`;
    else if (!w.pasteMode && pf.error) w.importError = pf.error;
    else if (!w.pasteMode && pf.progress < 100) w.importError = 'The file is still being read — try again in a moment.';
    else if (w.format === 'csv_dict' && (!df || df.error)) w.importError = df && df.error ? df.error : 'Add the data dictionary CSV as well.';
    if (w.importError) { SF.render(); return; }
    const text = w.pasteMode ? w.pasteText : w.files.primary && w.files.primary.text;
    const name = w.pasteMode ? 'pasted' : w.files.primary && w.files.primary.name;
    const dictText = w.files.dictionary && w.files.dictionary.text;
    w.processing = { stage: 0, status: 'running', error: null, textLen: (text || '').length, result: null }; SF.render();
    let result, err;
    try { result = SF.importSchema({ format: w.format, text, name, dictText }); } catch (e) { err = e; }
    w.processing.result = result || null;
    const failStage = err ? (/JSON|YAML|read|empty|Upload/i.test(err.message) ? 0 : 1) : -1;
    for (let i = 0; i < PROC_STAGES.length; i++) {
      w.processing.stage = i; SF.renderRegion('proc');
      if (i === failStage) { w.processing.status = 'error'; w.processing.error = err.message; SF.render(); return; }
      await SF.sleep(i === 0 ? 300 : 220);
    }
    w.processing.status = 'done';
    SF.finishImport(w, result, name);
    SF.api.logActivity('import', `Imported ${SF.FORMATS.find((f) => f.key === w.format).name} schema`, w.project.name);
    SF.render(); SF.toast(`Converted ${result.stats.entities} entities and ${result.stats.fields} fields`);
  },
  createManual: () => {
    const w = W();
    const schema = SF.makeSchema(w.project.name || 'New schema', 'manual', [SF.entity('records', [SF.field('id', 'integer', { pk: true, required: true, unique: true }), SF.field('name', 'string', { required: true, maxLength: 80 }), SF.field('created_at', 'datetime', { required: true })])]);
    w.format = 'canonical';
    SF.finishImport(w, { schema, stats: SF.schemaStats(schema), warnings: [], unsupported: [], issues: [] }, 'New schema');
    w.step = 2; SF.state.ui.designerTab = 'fields'; SF.render();
  },
  useSample: () => {
    const w = W(); const k = w.sampleKey; const schema = SF.SAMPLES[k](); const meta = SF.SAMPLE_META.find((m) => m.key === k);
    w.format = 'canonical'; if (!w.project.name.trim()) w.project.useCase = meta.useCase;
    w.processing = null;
    SF.finishImport(w, { schema, stats: SF.schemaStats(schema), warnings: [], unsupported: [], issues: SF.validateSchema(schema) }, meta.name);
    SF.api.logActivity('import', `Started from sample “${meta.name}”`, w.project.name);
    SF.render(); SF.toast(`Loaded the ${meta.name} sample`);
  },
  goDesigner: () => { const w = W(); if (!w.project.name.trim()) { SF.toast('Give the project a name first', 'error'); document.getElementById('wz-name')?.focus(); return; } w.step = 2; w.maxStep = Math.max(w.maxStep, 2); SF.render(); window.scrollTo({ top: 0 }); },
  copyCanonical: () => { const t = JSON.stringify(SF.exportCanonical(W().schema), null, 2); (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => SF.toast('Canonical JSON copied'), () => SF.toast('Clipboard unavailable — use Download instead', 'error')); },
  downloadCanonical: () => { const w = W(); SF.download(SF.toSnake(w.schema.name || 'schema') + '.canonical.json', JSON.stringify(SF.exportCanonical(w.schema), null, 2), 'application/json'); },
});

/* =====================================================================
   STEP 2 — Schema designer
   ===================================================================== */
const curEntity = () => { const w = W(); const u = SF.state.ui; let e = SF.findEntity(w.schema, u.entity); if (!e) { e = w.schema.entities[0]; u.entity = e ? e.name : null; } return e; };
const constraintChips = (w, e, f) => {
  const c = [];
  if (f.pk) c.push(`<span class="chip dark">${I('key', 10)} PK</span>`);
  const fk = SF.fkOf(w.schema, e.name, f.name); if (fk) c.push(`<span class="chip blue mono">→ ${esc(fk.parent)}.${esc(fk.parentField)}</span>`);
  if (f.min != null || f.max != null) c.push(`<span class="chip mono">${f.min ?? '−∞'} … ${f.max ?? '∞'}</span>`);
  if (f.maxLength != null) c.push(`<span class="chip mono">len ≤ ${f.maxLength}</span>`);
  if (f.pattern) c.push(`<span class="chip mono" title="${SF.attr(f.pattern)}">regex</span>`);
  if (f.enum && f.enum.length) c.push(`<span class="chip mono" title="${SF.attr(f.enum.join(', '))}">${f.enum.length} values</span>`);
  if (SF.ruleTargets(w.schema).has(e.name + '.' + f.name)) c.push(`<span class="chip lav">${I('fx', 10)} derived</span>`);
  return c.join(' ') || '<span class="muted small">—</span>';
};
const semCell = (e, f) => {
  const sug = SF.suggestSemantic(f.name);
  if (f.semanticConfirmed) return `<span class="mono small">${esc(f.semantic)}</span>`;
  if (f.semantic !== 'generic') return `<span class="chip lav mono" title="Suggested from the field name — not confirmed">${esc(f.semantic)} · suggested</span> <button class="icon-btn sm" style="width:24px;height:24px" data-act="semConfirm" data-id="${f.id}" aria-label="Confirm suggestion" title="Confirm">${I('check', 12)}</button><button class="icon-btn sm" style="width:24px;height:24px" data-act="semDismiss" data-id="${f.id}" aria-label="Dismiss suggestion" title="Dismiss">${I('x', 12)}</button>`;
  return sug ? `<button class="chip lav" data-act="semApply" data-id="${f.id}" data-val="${sug}" title="Apply suggestion">${I('sparkle', 10)} ${esc(sug)}?</button>` : '<span class="muted small mono">generic</span>';
};
SF.step2 = () => {
  const w = W(); const u = SF.state.ui; const e = curEntity();
  const issues = SF.validateSchema(w.schema);
  const tab = u.designerTab;
  const field = e && u.field ? e.fields.find((f) => f.id === u.field) : null;
  const unconfirmed = w.schema.entities.reduce((n, en) => n + en.fields.filter((f) => !f.semanticConfirmed && f.semantic !== 'generic').length, 0);
  return `<div class="row between wrap mb"><div><h2 class="title" style="font-size:22px">Review your data structure</h2><p class="subtitle">Your schema has been converted into a unified representation. Review entities, relationships and business rules before generating data.</p></div>
    <div class="row">${unconfirmed ? `<button class="btn sm" data-act="semConfirmAll">${I('check', 14)} Confirm ${unconfirmed} suggested semantic type(s)</button>` : ''}</div></div>
    ${issues.length ? `<details class="collapse mb" ${issues.some((i) => i.level === 'error') ? 'open' : ''}><summary>${I('chevR', 14, 'class="chev"')} ${I('alert', 15)} ${issues.filter((i) => i.level === 'error').length} error(s), ${issues.filter((i) => i.level === 'warning').length} warning(s) in the schema</summary><div class="cbody">${issues.map((i) => `<div class="callout ${i.level === 'error' ? 'err' : 'warn'} mb-s">${I('alert', 14)}<div>${esc(i.msg)}</div></div>`).join('')}</div></details>` : ''}
    <div class="designer-grid ${field && tab === 'fields' ? 'with-ins' : ''}">
      <aside class="panel tight" aria-label="Entities">
        <div class="row between mb-s"><h3 class="sub">Entities</h3><button class="icon-btn sm" data-act="addEntity" aria-label="Add entity" title="Add entity">${I('plus', 15)}</button></div>
        <div class="ent-list">${w.schema.entities.map((en) => { const rc = w.schema.relationships.filter((r) => r.parent === en.name || r.child === en.name).length; return `<button class="ent ${e && en.name === e.name ? 'on' : ''}" data-act="selEntity" data-val="${SF.attr(en.name)}" aria-pressed="${e && en.name === e.name}"><span class="en">${esc(en.name)}</span><span class="em"><span>${en.fields.length} fields</span><span>PK ${esc(SF.pkOf(en) || '—')}</span><span>${rc} rel.</span></span></button>`; }).join('')}</div>
      </aside>
      <section class="panel" style="min-width:0">
        <div class="itabs" role="tablist">${[['fields', 'Fields', e ? e.fields.length : 0], ['relationships', 'Relationships', w.schema.relationships.length], ['rules', 'Business Rules', w.schema.rules.length], ['json', 'Canonical JSON', null]].map(([k, l, n]) => `<button role="tab" aria-selected="${tab === k}" class="itab ${tab === k ? 'on' : ''}" data-act="setUi" data-key="designerTab" data-val="${k}">${l}${n != null ? ` <span class="chip">${n}</span>` : ''}</button>`).join('')}</div>
        ${tab === 'fields' ? SF.fieldsTab(e) : tab === 'relationships' ? SF.relTab() : tab === 'rules' ? SF.rulesTab() : `<div class="row mb-s"><button class="btn sm" data-act="copyCanonical">${I('copy', 14)} Copy</button><button class="btn sm" data-act="downloadCanonical">${I('download', 14)} Download</button></div><pre class="code" style="max-height:560px">${SF.highlightJSON(SF.exportCanonical(w.schema))}</pre>`}
      </section>
      ${field && tab === 'fields' ? SF.inspector(e, field) : ''}
    </div>`;
};
SF.fieldsTab = (e) => {
  if (!e) return SF.h.empty('box', 'No entities', 'Add an entity to start defining fields.', `<button class="btn primary sm" data-act="addEntity">${I('plus', 14)} Add entity</button>`);
  const w = W(); const u = SF.state.ui;
  return `<div class="row between wrap mb-s"><div class="row"><span class="mono" style="font-weight:650">${esc(e.name)}</span><button class="icon-btn sm" data-act="renameEntityPrompt" aria-label="Rename entity" title="Rename">${I('edit', 13)}</button><button class="icon-btn sm" data-act="deleteEntity" aria-label="Delete entity" title="Delete entity">${I('trash', 13)}</button></div><button class="btn sm primary" data-act="addField">${I('plus', 14)} Add field</button></div>
    <div class="table-wrap"><table class="tbl"><thead><tr><th>Field name</th><th>Data type</th><th>Semantic type ${SF.tip('Semantic types decide how realistic values are generated (names, emails, amounts…). Suggestions come from field names and stay unconfirmed until you accept them.')}</th><th>Required</th><th>Unique</th><th>Constraints</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>
    ${e.fields.map((f) => `<tr class="clickable ${u.field === f.id ? 'sel' : ''}" data-act="selField" data-id="${f.id}" tabindex="0" aria-label="Edit field ${SF.attr(f.name)}">
      <td class="mono" style="font-weight:600">${esc(f.name)}</td><td><span class="chip mono">${f.type}</span></td><td>${semCell(e, f)}</td>
      <td>${f.required ? I('check', 15, 'style="color:var(--green-ink)"') : '<span class="muted">—</span>'}</td><td>${f.unique ? I('check', 15, 'style="color:var(--green-ink)"') : '<span class="muted">—</span>'}</td>
      <td style="max-width:260px"><div class="row wrap" style="gap:4px">${constraintChips(w, e, f)}</div></td>
      <td><div class="row" style="gap:4px"><button class="icon-btn sm" data-act="selField" data-id="${f.id}" aria-label="Edit ${SF.attr(f.name)}">${I('edit', 13)}</button><button class="icon-btn sm" data-act="deleteField" data-id="${f.id}" aria-label="Delete ${SF.attr(f.name)}">${I('trash', 13)}</button></div></td></tr>`).join('')}
    </tbody></table></div>`;
};
SF.inspector = (e, f) => {
  const w = W(); const p = `wizard.schema.entities[id=${e.id}].fields[id=${f.id}]`;
  const fk = SF.fkOf(w.schema, e.name, f.name);
  const pkOpts = [['', 'None'], ...w.schema.entities.filter((x) => x.name !== e.name).flatMap((x) => x.fields.filter((y) => y.pk || y.unique).map((y) => [x.name + '.' + y.name, x.name + '.' + y.name]))];
  const sug = SF.suggestSemantic(f.name);
  const num = (k, l, step = 'any') => `<div class="field"><label for="ins-${k}">${l}</label><input id="ins-${k}" class="input sm" type="number" step="${step}" data-type="number" data-bind="${p}.${k}" value="${f[k] ?? ''}"></div>`;
  return `<aside class="panel inspector" aria-label="Field inspector">
    <div class="row between"><div><div class="tiny muted">${esc(e.name)}</div><h3 class="sub mono">${esc(f.name)}</h3></div><button class="icon-btn sm" data-act="closeInspector" aria-label="Close inspector">${I('x', 15)}</button></div>
    ${sug && sug !== f.semantic ? `<div class="suggest mt">${I('sparkle', 14)}<span class="grow">Suggested semantic type <b class="mono">${sug}</b></span><button class="btn sm" data-act="semApply" data-id="${f.id}" data-val="${sug}">Apply</button></div>` : ''}
    <div class="ins-sec">Basics</div>
    <div class="col">
      <div class="field"><label for="ins-name">Field name</label><input id="ins-name" class="input sm mono" value="${SF.attr(f.name)}" data-change="renameField" data-id="${f.id}"></div>
      <div class="form-grid"><div class="field"><label for="ins-type">Data type</label><select id="ins-type" class="select sm" data-change="setFieldType" data-id="${f.id}">${SF.h.opts(SF.TYPES, f.type)}</select></div>
      <div class="field"><label for="ins-sem">Semantic type</label><select id="ins-sem" class="select sm" data-bind="${p}.semantic" data-after="semManual">${SF.h.opts(SF.SEMANTICS, f.semantic)}</select></div></div>
    </div>
    <div class="ins-sec">Constraints</div>
    <div class="row wrap gap-lg">
      <label class="check"><input type="checkbox" ${f.required ? 'checked' : ''} data-bind="${p}.required" data-after="syncNullable"> Required</label>
      <label class="check"><input type="checkbox" ${f.nullable !== false && !f.required ? 'checked' : ''} ${f.required ? 'disabled' : ''} data-bind="${p}.nullable"> Nullable</label>
      <label class="check"><input type="checkbox" ${f.unique ? 'checked' : ''} data-bind="${p}.unique"> Unique</label>
      <label class="check"><input type="checkbox" ${f.pk ? 'checked' : ''} data-change="setPk" data-id="${f.id}"> Primary key</label>
    </div>
    <div class="field mt"><label for="ins-fk">Foreign key ${SF.tip('Values will be drawn from the referenced key, keeping referential integrity.')}</label><select id="ins-fk" class="select sm" data-change="setFk" data-id="${f.id}">${SF.h.opts(pkOpts, fk ? fk.parent + '.' + fk.parentField : '')}</select></div>
    ${SF.isNum(f.type) ? `<div class="form-grid mt">${num('min', 'Minimum value')}${num('max', 'Maximum value')}</div>` : ''}
    ${f.type === 'string' ? `<div class="form-grid mt">${num('minLength', 'Minimum length', 1)}${num('maxLength', 'Maximum length', 1)}</div>
      <div class="field mt"><label for="ins-pat">Regex pattern ${SF.tip('Used for validation. For generation, simple patterns are converted to a template automatically; set one in step 3 for complex regexes.')}</label><input id="ins-pat" class="input sm mono" placeholder="^SKU-\\d{5}$" value="${SF.attr(f.pattern || '')}" data-change="setPattern" data-id="${f.id}"></div>` : ''}
    ${f.type === 'enum' ? `<div class="field mt"><label for="ins-enum">Allowed enum values</label><textarea id="ins-enum" class="textarea mono" rows="3" data-type="list" data-bind="${p}.enum" placeholder="ACTIVE, SUSPENDED, CLOSED">${esc((f.enum || []).join(', '))}</textarea><span class="hint">Comma-separated</span></div>` : ''}
    <div class="field mt"><label for="ins-def">Default value</label><input id="ins-def" class="input sm mono" value="${SF.attr(f.default ?? '')}" data-bind="${p}.default"></div>
    <div class="field mt"><label for="ins-desc">Description</label><textarea id="ins-desc" class="textarea" rows="2" data-bind="${p}.description">${esc(f.description || '')}</textarea></div>
    <div class="row mt"><button class="btn sm danger" data-act="deleteField" data-id="${f.id}">${I('trash', 14)} Delete field</button></div>
  </aside>`;
};
const renameRefs = (w, entName, oldF, newF) => {
  w.schema.relationships.forEach((r) => { if (r.parent === entName && r.parentField === oldF) r.parentField = newF; if (r.child === entName && r.childField === oldF) r.childField = newF; });
  w.schema.rules.forEach((r) => {
    if (r.entity === entName) { if (r.target === oldF) r.target = newF; if (r.left === oldF) r.left = newF; if (r.right === oldF) r.right = newF; if (r.when && r.when.field === oldF) r.when.field = newF; if (r.then && r.then.field === oldF) r.then.field = newF; if (r.expression && r.type !== 'aggregate') r.expression = r.expression.replace(new RegExp('\\b' + oldF + '\\b', 'g'), newF); }
    if (r.type === 'aggregate') r.expression = r.expression.replace(new RegExp('\\b' + entName + '\\.' + oldF + '\\b', 'g'), entName + '.' + newF);
  });
  const d = w.config.distributions; if (d[entName + '.' + oldF]) { d[entName + '.' + newF] = d[entName + '.' + oldF]; delete d[entName + '.' + oldF]; }
  w.scenario.defects.forEach((x) => { if (x.entity === entName && x.field === oldF) x.field = newF; if (x.entity === entName && x.condition && x.condition.field === oldF) x.condition.field = newF; });
};
const schemaChanged = () => { SF.runtime.preview = null; SF.touch(); SF.render(); };
Object.assign(SF.act, {
  selEntity: (el) => { const u = SF.state.ui; u.entity = el.dataset.val; u.field = null; SF.render(); },
  selField: (el, ev) => { if (ev && ev.target.closest('button') && ev.target.closest('button') !== el && ev.target.closest('button').dataset.act !== 'selField') return; SF.state.ui.field = el.dataset.id; SF.render(); },
  closeInspector: () => { SF.state.ui.field = null; SF.render(); },
  semConfirm: (el) => { const f = SF.findFieldById(el.dataset.id); if (f) f.semanticConfirmed = true; schemaChanged(); },
  semDismiss: (el) => { const f = SF.findFieldById(el.dataset.id); if (f) { f.semantic = 'generic'; f.semanticConfirmed = true; } schemaChanged(); },
  semApply: (el) => { const f = SF.findFieldById(el.dataset.id); if (f) { f.semantic = el.dataset.val; f.semanticConfirmed = true; } schemaChanged(); },
  semManual: (el) => { const f = SF.findFieldById(SF.state.ui.field); if (f) f.semanticConfirmed = true; SF.runtime.preview = null; },
  semConfirmAll: () => { W().schema.entities.forEach((e) => e.fields.forEach((f) => { f.semanticConfirmed = true; })); schemaChanged(); SF.toast('Semantic types confirmed'); },
  syncNullable: () => { const f = SF.findFieldById(SF.state.ui.field); if (f && f.required) f.nullable = false; SF.runtime.preview = null; },
  addEntity: () => {
    const w = W(); let n = 'new_entity', k = 1; while (SF.findEntity(w.schema, n)) n = 'new_entity_' + ++k;
    const e = SF.entity(n, [SF.field('id', 'integer', { pk: true, required: true, unique: true })]); w.schema.entities.push(e);
    w.config.volumes[n] = { mode: 'fixed', count: SF.state.settings.defaultVolume || 1000 };
    SF.state.ui.entity = n; SF.state.ui.field = null; SF.state.ui.designerTab = 'fields'; schemaChanged(); SF.act.renameEntityPrompt();
  },
  renameEntityPrompt: () => {
    const e = curEntity(); if (!e) return;
    SF.modal({ title: 'Rename entity', html: `<div class="field"><label for="ren-ent">Entity name</label><input id="ren-ent" class="input mono" value="${SF.attr(e.name)}" autofocus data-enter="doRenameEntity"><span class="hint">Lowercase letters, digits and underscores.</span></div>`, actions: [{ label: 'Cancel', fn: SF.closeModal }, { label: 'Rename', cls: 'primary', fn: () => SF.act.doRenameEntity() }] });
  },
  doRenameEntity: () => {
    const w = W(); const e = curEntity(); const v = SF.toSnake(document.getElementById('ren-ent').value.trim());
    if (!v) { SF.toast('Name cannot be empty', 'error'); return; }
    if (v !== e.name && SF.findEntity(w.schema, v)) { SF.toast('An entity with that name exists', 'error'); return; }
    const old = e.name; e.name = v;
    w.schema.relationships.forEach((r) => { if (r.parent === old) r.parent = v; if (r.child === old) r.child = v; });
    w.schema.rules.forEach((r) => { if (r.entity === old) r.entity = v; if (r.type === 'aggregate') r.expression = r.expression.replace(new RegExp('\\(\\s*' + old + '\\.'), '(' + v + '.'); });
    if (w.config.volumes[old]) { w.config.volumes[v] = w.config.volumes[old]; delete w.config.volumes[old]; } Object.values(w.config.volumes).forEach((x) => { if (x.parent === old) x.parent = v; });
    Object.keys(w.config.distributions).forEach((k) => { if (k.startsWith(old + '.')) { w.config.distributions[v + k.slice(old.length)] = w.config.distributions[k]; delete w.config.distributions[k]; } });
    w.scenario.defects.forEach((d) => { if (d.entity === old) d.entity = v; });
    SF.state.ui.entity = v; SF.state.ui.modal = null; schemaChanged();
  },
  deleteEntity: () => {
    const w = W(); const e = curEntity(); if (!e) return;
    SF.confirm('Delete entity?', `“${esc(e.name)}” and its relationships, rules and defects will be removed.`, 'Delete entity', () => {
      w.schema.entities = w.schema.entities.filter((x) => x !== e);
      w.schema.relationships = w.schema.relationships.filter((r) => r.parent !== e.name && r.child !== e.name);
      w.schema.rules = w.schema.rules.filter((r) => r.entity !== e.name && !(r.type === 'aggregate' && r.expression.includes(e.name + '.')));
      delete w.config.volumes[e.name]; Object.values(w.config.volumes).forEach((x) => { if (x.parent === e.name) { x.mode = 'fixed'; x.count = 1000; delete x.parent; } });
      w.scenario.defects = w.scenario.defects.filter((d) => d.entity !== e.name);
      SF.state.ui.entity = null; SF.state.ui.field = null; schemaChanged();
    }, true);
  },
  addField: () => {
    const e = curEntity(); let n = 'new_field', k = 1; while (SF.findField(e, n)) n = 'new_field_' + ++k;
    const f = SF.field(n, 'string', { maxLength: 100 }); e.fields.push(f); SF.state.ui.field = f.id; schemaChanged();
    setTimeout(() => { const el = document.getElementById('ins-name'); if (el) { el.focus(); el.select(); } }, 20);
  },
  deleteField: (el) => {
    const w = W(); const e = curEntity(); const f = e.fields.find((x) => x.id === el.dataset.id); if (!f) return;
    const refs = w.schema.relationships.filter((r) => (r.parent === e.name && r.parentField === f.name) || (r.child === e.name && r.childField === f.name)).length + w.schema.rules.filter((r) => r.entity === e.name && JSON.stringify(r).includes(f.name)).length;
    SF.confirm('Delete field?', `<span class="mono">${esc(e.name)}.${esc(f.name)}</span> will be removed${refs ? `, along with ${refs} relationship(s)/rule(s) that reference it` : ''}.`, 'Delete field', () => {
      e.fields = e.fields.filter((x) => x !== f);
      w.schema.relationships = w.schema.relationships.filter((r) => !((r.parent === e.name && r.parentField === f.name) || (r.child === e.name && r.childField === f.name)));
      w.schema.rules = w.schema.rules.filter((r) => !(r.entity === e.name && JSON.stringify(r).includes('"' + f.name + '"')) && !(r.entity === e.name && r.expression && new RegExp('\\b' + f.name + '\\b').test(r.expression)));
      delete w.config.distributions[e.name + '.' + f.name];
      w.scenario.defects = w.scenario.defects.filter((d) => !(d.entity === e.name && d.field === f.name));
      if (SF.state.ui.field === f.id) SF.state.ui.field = null; schemaChanged();
    }, true);
  },
  renameField: (el) => {
    const w = W(); const e = curEntity(); const f = e.fields.find((x) => x.id === el.dataset.id); const v = SF.toSnake(el.value.trim());
    if (!v) { SF.toast('Field name cannot be empty', 'error'); SF.render(); return; }
    if (v !== f.name && SF.findField(e, v)) { SF.toast(`${e.name} already has a field named ${v}`, 'error'); SF.render(); return; }
    renameRefs(w, e.name, f.name, v); f.name = v;
    if (!f.semanticConfirmed) { const s = SF.suggestSemantic(v); f.semantic = s || 'generic'; }
    schemaChanged();
  },
  setFieldType: (el) => {
    const f = SF.findFieldById(el.dataset.id); f.type = el.value;
    if (!SF.isNum(f.type)) { f.min = null; f.max = null; }
    if (f.type !== 'string') { f.minLength = null; f.maxLength = null; f.pattern = null; f.genPattern = null; }
    if (f.type === 'enum' && !(f.enum && f.enum.length)) f.enum = ['A', 'B', 'C'];
    delete W().config.distributions[curEntity().name + '.' + f.name];
    schemaChanged();
  },
  setPattern: (el) => { const f = SF.findFieldById(el.dataset.id); const v = el.value.trim(); if (v) { try { new RegExp(v); } catch (e) { SF.toast('Invalid regular expression', 'error'); return; } } f.pattern = v || null; f.genPattern = v ? SF.regexToTemplate(v) : null; schemaChanged(); },
  setPk: (el) => { const e = curEntity(); const f = e.fields.find((x) => x.id === el.dataset.id); e.fields.forEach((x) => { x.pk = false; }); if (el.checked) { f.pk = true; f.unique = true; f.required = true; f.nullable = false; } schemaChanged(); },
  setFk: (el) => {
    const w = W(); const e = curEntity(); const f = e.fields.find((x) => x.id === el.dataset.id);
    w.schema.relationships = w.schema.relationships.filter((r) => !(r.child === e.name && r.childField === f.name));
    if (el.value) { const [pe, pf] = el.value.split('.'); const pfield = SF.findField(SF.findEntity(w.schema, pe), pf); if (pfield && pfield.type !== f.type) { f.type = pfield.type; SF.toast(`Type changed to ${pfield.type} to match ${el.value}`); } w.schema.relationships.push({ id: SF.uid('rel'), parent: pe, parentField: pf, child: e.name, childField: f.name, cardinality: '1:N', optional: !f.required }); }
    SF.initConfigForSchema(w); schemaChanged();
  },
});
SF.findFieldById = (id) => { for (const e of W().schema.entities) { const f = e.fields.find((x) => x.id === id); if (f) return f; } return null; };

/* ---- relationships ---- */
SF.relTab = () => {
  const w = W(); const u = SF.state.ui; const s = w.schema;
  const depth = {}; SF.topoOrder(s).forEach((n) => { const pr = SF.parentRel(s, n); depth[n] = pr && depth[pr.parent] != null ? depth[pr.parent] + 1 : 0; });
  const cols = {}; s.entities.forEach((e) => { (cols[depth[e.name] || 0] = cols[depth[e.name] || 0] || []).push(e); });
  const NW = 210, RH = 22, HH = 34, GX = 110, GY = 26; const pos = {};
  let H = 0;
  Object.entries(cols).forEach(([d, list]) => { let y = 20; list.forEach((e) => { const shown = e.fields.filter((f) => f.pk || SF.fkOf(s, e.name, f.name)); const extra = e.fields.length - shown.length; const h = HH + shown.length * RH + (extra ? RH : 0) + 8; pos[e.name] = { x: 20 + Number(d) * (NW + GX), y, h, shown, extra }; y += h + GY; }); H = Math.max(H, y); });
  const Wd = 40 + (Object.keys(cols).length) * (NW + GX) - GX;
  const rowY = (en, fn) => { const p = pos[en]; const i = p.shown.findIndex((f) => f.name === fn); return p.y + HH + (i < 0 ? 0 : i) * RH + RH / 2 + 2; };
  let svg = `<svg width="${Math.max(Wd, 600)}" height="${Math.max(H, 220)}" role="img" aria-label="Entity relationship diagram">`;
  s.relationships.forEach((r) => {
    if (!pos[r.parent] || !pos[r.child]) return;
    const a = pos[r.parent], b = pos[r.child];
    let x1 = a.x + NW, y1 = rowY(r.parent, r.parentField), x2 = b.x, y2 = rowY(r.child, r.childField);
    if (b.x <= a.x) { x2 = b.x + NW; x1 = a.x + NW; }
    const mx = (x1 + x2) / 2; const cx = b.x <= a.x ? Math.max(x1, x2) + 60 : mx;
    svg += `<g class="er-edge ${u.relSel === r.id ? 'on' : ''} ${r.optional ? 'opt' : ''}" data-act="selRel" data-id="${r.id}" tabindex="0" role="button" aria-label="Relationship ${SF.attr(r.parent)} to ${SF.attr(r.child)}"><path d="M${x1},${y1} C${cx},${y1} ${cx},${y2} ${x2},${y2}"/><path d="M${x1},${y1} C${cx},${y1} ${cx},${y2} ${x2},${y2}" stroke="transparent" stroke-width="14"/>
      <rect x="${(x1 + x2) / 2 - 22}" y="${(y1 + y2) / 2 - 11}" width="44" height="22" rx="11" fill="var(--surface)" stroke="var(--border)"/><text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)" style="font-family:var(--mono)">${r.cardinality === '1:1' ? '1 : 1' : '1 : N'}</text></g>`;
  });
  s.entities.forEach((e) => {
    const p = pos[e.name];
    svg += `<g class="er-node" data-act="selEntityRel" data-val="${SF.attr(e.name)}" style="cursor:pointer"><rect x="${p.x}" y="${p.y}" width="${NW}" height="${p.h}" rx="12" fill="var(--surface)" stroke="${u.entity === e.name ? 'var(--ink)' : 'var(--border-strong)'}" stroke-width="${u.entity === e.name ? 2 : 1}"/>
      <path d="M${p.x},${p.y + 12} a12,12 0 0 1 12,-12 h${NW - 24} a12,12 0 0 1 12,12 v${HH - 12} h-${NW} z" fill="#17191F"/>
      <text x="${p.x + 12}" y="${p.y + 22}" fill="#fff" font-size="12.5" font-weight="700" style="font-family:var(--mono)">${esc(e.name)}</text><text x="${p.x + NW - 12}" y="${p.y + 22}" fill="#A5A8B1" font-size="11" text-anchor="end">${e.fields.length} fields</text>
      ${p.shown.map((f, i) => `<text x="${p.x + 12}" y="${p.y + HH + i * RH + 16}" font-size="11.5" fill="var(--text)" style="font-family:var(--mono)">${f.pk ? '🔑 ' : '↳ '}${esc(f.name)}</text><text x="${p.x + NW - 12}" y="${p.y + HH + i * RH + 16}" font-size="10.5" text-anchor="end" fill="var(--muted)">${f.pk ? 'PK' : 'FK'} · ${f.type}</text>`).join('')}
      ${p.extra ? `<text x="${p.x + 12}" y="${p.y + HH + p.shown.length * RH + 16}" font-size="11" fill="var(--muted)">+ ${p.extra} more field${p.extra > 1 ? 's' : ''}</text>` : ''}</g>`;
  });
  svg += '</svg>';
  const d = u.relDraft;
  const entOpts = s.entities.map((e) => e.name);
  const fieldsOf = (en) => { const e = SF.findEntity(s, en); return e ? e.fields.map((f) => f.name) : []; };
  return `<div class="row between wrap mb-s"><p class="small muted" style="margin:0">Click a connection to edit it. Dashed lines are optional relationships.</p><button class="btn sm primary" data-act="newRel">${I('plus', 14)} Add relationship</button></div>
    <div class="er-wrap" data-keep-scroll="er">${s.entities.length ? svg : '<div class="muted small" style="padding:30px">No entities.</div>'}</div>
    ${d ? `<div class="panel flat mt"><div class="row between mb"><h3 class="sub">${d.id ? 'Edit relationship' : 'New relationship'}</h3><button class="icon-btn sm" data-act="cancelRel" aria-label="Cancel">${I('x', 14)}</button></div>
      <div class="form-grid three">
        <div class="field"><label for="rel-card">Cardinality</label><select id="rel-card" class="select sm" data-bind="ui.relDraft.cardinality">${SF.h.opts([['1:N', 'One-to-many'], ['1:1', 'One-to-one'], ['M:N', 'Many-to-many (junction)']], d.cardinality)}</select></div>
        <div class="field"><label for="rel-pe">Parent entity</label><select id="rel-pe" class="select sm" data-bind="ui.relDraft.parent" data-after="relParentChanged">${SF.h.opts(entOpts, d.parent)}</select></div>
        <div class="field"><label for="rel-pf">Parent field</label><select id="rel-pf" class="select sm" data-bind="ui.relDraft.parentField">${SF.h.opts(fieldsOf(d.parent), d.parentField)}</select></div>
        ${d.cardinality === 'M:N' ? `<div class="field"><label for="rel-j">Junction entity</label><select id="rel-j" class="select sm" data-bind="ui.relDraft.junction">${SF.h.opts([['', 'Choose…'], ...entOpts], d.junction || '')}</select></div>` : ''}
        <div class="field"><label for="rel-ce">${d.cardinality === 'M:N' ? 'Other entity' : 'Child entity'}</label><select id="rel-ce" class="select sm" data-bind="ui.relDraft.child" data-after="relChildChanged">${SF.h.opts(entOpts, d.child)}</select></div>
        ${d.cardinality !== 'M:N' ? `<div class="field"><label for="rel-cf">Child field</label><select id="rel-cf" class="select sm" data-bind="ui.relDraft.childField">${SF.h.opts(fieldsOf(d.child), d.childField)}</select></div>` : ''}
        <div class="field" style="justify-content:flex-end"><label class="check"><input type="checkbox" ${d.optional ? 'checked' : ''} data-bind="ui.relDraft.optional"> Optional relationship</label></div>
      </div>
      ${d.cardinality === 'M:N' ? `<div class="callout info mt">${I('info', 16)}<div>Many-to-many is modelled through a junction entity: two one-to-many relationships point into it (e.g. <span class="mono">students → enrollments ← courses</span>). Missing key fields are added to the junction automatically.</div></div>` : ''}
      ${d.error ? `<div class="callout err mt">${I('alert', 16)}<div>${esc(d.error)}</div></div>` : ''}
      <div class="row mt"><button class="btn primary sm" data-act="saveRel">${I('check', 14)} ${d.id ? 'Update' : 'Add'} relationship</button>${d.id ? `<button class="btn sm danger" data-act="deleteRel">${I('trash', 14)} Delete</button>` : ''}</div></div>` : ''}
    <div class="table-wrap mt"><table class="tbl"><thead><tr><th>Parent</th><th></th><th>Child</th><th>Cardinality</th><th>Optional</th></tr></thead><tbody>${s.relationships.map((r) => `<tr class="clickable ${u.relSel === r.id ? 'sel' : ''}" data-act="selRel" data-id="${r.id}" tabindex="0"><td class="mono">${esc(r.parent)}.${esc(r.parentField)}</td><td>${I('arrowR', 14)}</td><td class="mono">${esc(r.child)}.${esc(r.childField)}</td><td><span class="chip">${r.cardinality}${r.via ? ' · via ' + esc(r.via) : ''}</span></td><td>${r.optional ? 'Yes' : 'No'}</td></tr>`).join('') || '<tr><td colspan="5" class="muted small">No relationships yet.</td></tr>'}</tbody></table></div>`;
};
Object.assign(SF.act, {
  selRel: (el) => { const r = W().schema.relationships.find((x) => x.id === el.dataset.id); if (!r) return; SF.state.ui.relSel = r.id; SF.state.ui.relDraft = { ...SF.clone(r), error: null }; SF.render(); },
  selEntityRel: (el) => { SF.state.ui.entity = el.dataset.val; SF.render(); },
  newRel: () => { const s = W().schema; const p = s.entities[0], c = s.entities[1] || s.entities[0]; SF.state.ui.relSel = null; SF.state.ui.relDraft = { parent: p.name, parentField: SF.pkOf(p) || p.fields[0].name, child: c.name, childField: c.fields[0].name, cardinality: '1:N', optional: false, junction: '', error: null }; SF.render(); },
  cancelRel: () => { SF.state.ui.relDraft = null; SF.state.ui.relSel = null; SF.render(); },
  relParentChanged: () => { const d = SF.state.ui.relDraft; const e = SF.findEntity(W().schema, d.parent); d.parentField = SF.pkOf(e) || e.fields[0].name; },
  relChildChanged: () => { const d = SF.state.ui.relDraft; const s = W().schema; const e = SF.findEntity(s, d.child); const guess = e.fields.find((f) => f.name === d.parentField || f.name === SF.singular(d.parent) + '_id'); d.childField = (guess || e.fields[0]).name; },
  saveRel: () => {
    const w = W(); const s = w.schema; const d = SF.state.ui.relDraft;
    const pe = SF.findEntity(s, d.parent), ce = SF.findEntity(s, d.child);
    if (d.cardinality === 'M:N') {
      const j = SF.findEntity(s, d.junction);
      if (!j || j === pe || j === ce) { d.error = 'Choose a separate junction entity.'; SF.render(); return; }
      if (pe === ce) { d.error = 'Many-to-many needs two different entities.'; SF.render(); return; }
      [pe, ce].forEach((e) => {
        const pk = SF.findField(e, SF.pkOf(e)); if (!pk) return; const fn = SF.singular(e.name) + '_id';
        if (!SF.findField(j, fn)) j.fields.push(SF.field(fn, pk.type, { required: true }));
        if (!s.relationships.some((r) => r.parent === e.name && r.child === j.name && r.childField === fn)) s.relationships.push({ id: SF.uid('rel'), parent: e.name, parentField: pk.name, child: j.name, childField: fn, cardinality: '1:N', optional: false, via: j.name });
      });
      SF.state.ui.relDraft = null; SF.initConfigForSchema(w); schemaChanged(); SF.toast(`Linked ${pe.name} and ${ce.name} through ${j.name}`); return;
    }
    if (pe === ce && d.parentField === d.childField) { d.error = 'A field cannot reference itself.'; SF.render(); return; }
    const pf = SF.findField(pe, d.parentField), cf = SF.findField(ce, d.childField);
    if (!pf || !cf) { d.error = 'Choose both fields.'; SF.render(); return; }
    if (!pf.pk && !pf.unique) { d.error = `${pe.name}.${pf.name} must be a primary key or unique field to be referenced.`; SF.render(); return; }
    if (s.relationships.some((r) => r.id !== d.id && r.child === ce.name && r.childField === cf.name)) { d.error = `${ce.name}.${cf.name} already references another entity.`; SF.render(); return; }
    if (pf.type !== cf.type) { cf.type = pf.type; SF.toast(`${ce.name}.${cf.name} type set to ${pf.type} to match`); }
    const rec = { id: d.id || SF.uid('rel'), parent: pe.name, parentField: pf.name, child: ce.name, childField: cf.name, cardinality: d.cardinality, optional: !!d.optional };
    const i = s.relationships.findIndex((r) => r.id === d.id); if (i >= 0) s.relationships[i] = rec; else s.relationships.push(rec);
    SF.state.ui.relDraft = null; SF.state.ui.relSel = rec.id; SF.initConfigForSchema(w); schemaChanged(); SF.toast('Relationship saved');
  },
  deleteRel: () => { const w = W(); const d = SF.state.ui.relDraft; w.schema.relationships = w.schema.relationships.filter((r) => r.id !== d.id); w.schema.rules = w.schema.rules.filter((r) => !SF.ruleError(w.schema, r) || r.type !== 'aggregate'); SF.state.ui.relDraft = null; SF.state.ui.relSel = null; SF.initConfigForSchema(w); schemaChanged(); },
});

/* ---- business rules ---- */
const RULE_TYPES = [['derived', 'Derived field', 'fx'], ['aggregate', 'Cross-entity aggregation', 'layers'], ['condition', 'Conditional requirement', 'filter'], ['cross_field', 'Cross-field condition', 'shuffle'], ['custom', 'Custom constraint', 'code']];
const OPS = [['=', '='], ['!=', '≠'], ['in', 'in list'], ['not_in', 'not in list'], ['>', '>'], ['>=', '≥'], ['<', '<'], ['<=', '≤'], ['is_null', 'is null'], ['not_null', 'is not null']];
SF.ruleText = (r) => {
  const op = (o) => (OPS.find((x) => x[0] === o) || [o, o])[1];
  if (r.type === 'derived') return `${r.entity}.${r.target} = ${r.expression}`;
  if (r.type === 'aggregate') return `${r.entity}.${r.target} = ${r.expression}`;
  if (r.type === 'condition') return `IF ${r.when.field} ${op(r.when.op)} ${['is_null', 'not_null'].includes(r.when.op) ? '' : r.when.value} THEN ${r.then.field} ${op(r.then.op)} ${['is_null', 'not_null'].includes(r.then.op) ? '' : r.then.value}`.replace(/\s+/g, ' ');
  if (r.type === 'cross_field') return `${r.left} ${op(r.op)} ${r.right}`;
  return r.expression;
};
SF.rulesTab = () => {
  const w = W(); const s = w.schema; const d = SF.state.ui.ruleDraft;
  return `<div class="row between wrap mb"><p class="small muted" style="margin:0;max-width:520px">Rules are enforced while generating (except custom constraints) and re-checked by the validator.</p>
    <div class="row wrap">${RULE_TYPES.map(([k, l, ic]) => `<button class="btn sm" data-act="newRule" data-val="${k}">${I(ic, 14)} ${l}</button>`).join('')}</div></div>
    ${d ? SF.ruleForm(d) : ''}
    <div class="col">${s.rules.length ? s.rules.map((r) => { const err = SF.ruleError(s, r); const t = RULE_TYPES.find((x) => x[0] === r.type); return `<div class="rule ${r.enabled === false ? 'off' : ''}"><span class="ic-bubble lav">${I(t[2], 16)}</span><div class="grow"><div class="row wrap"><b class="small">${t[1]}</b><span class="chip mono">${esc(r.entity)}</span>${err ? `<span class="chip coral">${I('alert', 10)} ${esc(err)}</span>` : ''}</div><div class="small muted">${esc(r.description || '')}</div><span class="expr">${esc(SF.ruleText(r))}</span></div>
      <label class="switch" title="Enable rule"><input type="checkbox" ${r.enabled !== false ? 'checked' : ''} data-change="toggleRule" data-id="${r.id}" aria-label="Enable rule"><span></span></label><button class="icon-btn sm" data-act="editRule" data-id="${r.id}" aria-label="Edit rule">${I('edit', 13)}</button><button class="icon-btn sm" data-act="deleteRule" data-id="${r.id}" aria-label="Delete rule">${I('trash', 13)}</button></div>`; }).join('') : SF.h.empty('fx', 'No business rules', 'Add derived fields, aggregations or conditional requirements so generated data stays consistent.')}</div>`;
};
SF.ruleForm = (d) => {
  const s = W().schema; const ent = SF.findEntity(s, d.entity) || s.entities[0]; const fnames = ent ? ent.fields.map((f) => f.name) : [];
  const bind = (k) => `data-bind="ui.ruleDraft.${k}"`;
  const childEnts = s.relationships.filter((r) => r.parent === d.entity).map((r) => r.child);
  const childFields = (SF.findEntity(s, d.aggChild) || { fields: [] }).fields.filter((f) => SF.isNum(f.type)).map((f) => f.name);
  let body = '';
  if (d.type === 'derived') body = `<div class="field"><label>Target field</label><select class="select sm" ${bind('target')}>${SF.h.opts(fnames, d.target)}</select></div><div class="field" style="grid-column:span 2"><label for="rule-expr">Expression</label><input id="rule-expr" class="input sm mono" ${bind('expression')} value="${SF.attr(d.expression || '')}" placeholder="quantity * unit_price"><span class="hint">Fields: ${fnames.map((n) => `<span class="mono">${n}</span>`).join(', ')} · functions ROUND, ABS, MIN, MAX</span></div>`;
  else if (d.type === 'aggregate') body = `<div class="field"><label>Target field</label><select class="select sm" ${bind('target')}>${SF.h.opts(fnames, d.target)}</select></div><div class="field"><label>Function</label><select class="select sm" ${bind('aggFn')}>${SF.h.opts(['SUM', 'COUNT', 'AVG', 'MIN', 'MAX'], d.aggFn)}</select></div><div class="field"><label>Child entity</label><select class="select sm" ${bind('aggChild')}>${SF.h.opts(childEnts.length ? childEnts : [['', 'No child entities']], d.aggChild)}</select></div>${d.aggFn !== 'COUNT' ? `<div class="field"><label>Child field</label><select class="select sm" ${bind('aggField')}>${SF.h.opts(childFields, d.aggField)}</select></div>` : ''}`;
  else if (d.type === 'condition') body = `<div class="field"><label>When field</label><select class="select sm" ${bind('when.field')}>${SF.h.opts(fnames, d.when.field)}</select></div><div class="field"><label>Operator</label><select class="select sm" ${bind('when.op')}>${SF.h.opts(OPS, d.when.op)}</select></div><div class="field"><label>Value</label><input class="input sm mono" ${bind('when.value')} value="${SF.attr(d.when.value)}" ${['is_null', 'not_null'].includes(d.when.op) ? 'disabled' : ''}></div>
      <div class="field"><label>Then field</label><select class="select sm" ${bind('then.field')}>${SF.h.opts(fnames, d.then.field)}</select></div><div class="field"><label>Requirement</label><select class="select sm" ${bind('then.op')}>${SF.h.opts(OPS, d.then.op)}</select></div><div class="field"><label>Value</label><input class="input sm mono" ${bind('then.value')} value="${SF.attr(d.then.value)}" ${['is_null', 'not_null'].includes(d.then.op) ? 'disabled' : ''}></div>`;
  else if (d.type === 'cross_field') body = `<div class="field"><label>Field</label><select class="select sm" ${bind('left')}>${SF.h.opts(fnames, d.left)}</select></div><div class="field"><label>Must be</label><select class="select sm" ${bind('op')}>${SF.h.opts([['>=', '≥'], ['>', '>'], ['<=', '≤'], ['<', '<'], ['=', '='], ['!=', '≠']], d.op)}</select></div><div class="field"><label>Than field</label><select class="select sm" ${bind('right')}>${SF.h.opts(fnames, d.right)}</select></div>`;
  else body = `<div class="field" style="grid-column:1/-1"><label for="rule-expr">Boolean expression</label><input id="rule-expr" class="input sm mono" ${bind('expression')} value="${SF.attr(d.expression || '')}" placeholder="quantity <= 10 AND unit_price > 0"><span class="hint">Use =, !=, &lt;, &lt;=, &gt;, &gt;=, AND, OR, NOT, 'text', NULL. Validated after generation, not enforced.</span></div>`;
  return `<div class="panel flat mb"><div class="row between mb"><h3 class="sub">${d.id ? 'Edit' : 'New'} ${RULE_TYPES.find((x) => x[0] === d.type)[1].toLowerCase()}</h3><button class="icon-btn sm" data-act="cancelRule" aria-label="Cancel">${I('x', 14)}</button></div>
    <div class="form-grid three"><div class="field"><label>${d.type === 'aggregate' ? 'Parent entity' : 'Entity'}</label><select class="select sm" data-bind="ui.ruleDraft.entity" data-after="ruleEntityChanged">${SF.h.opts(s.entities.map((e) => e.name), d.entity)}</select></div>${body}
    <div class="field" style="grid-column:1/-1"><label>Description</label><input class="input sm" data-bind="ui.ruleDraft.description" value="${SF.attr(d.description || '')}" placeholder="Explain the rule in plain words"></div></div>
    ${d.error ? `<div class="callout err mt">${I('alert', 16)}<div>${esc(d.error)}</div></div>` : ''}
    <div class="row mt"><button class="btn primary sm" data-act="saveRule">${I('check', 14)} Save rule</button><button class="btn sm" data-act="cancelRule">Cancel</button></div></div>`;
};
Object.assign(SF.act, {
  newRule: (el) => {
    const s = W().schema; const e = curEntity() || s.entities[0]; const f0 = e.fields[0].name; const num = (e.fields.find((f) => SF.isNum(f.type) && !f.pk) || e.fields[0]).name;
    const child = s.relationships.find((r) => r.parent === e.name);
    SF.state.ui.ruleDraft = { type: el.dataset.val, entity: e.name, target: num, expression: '', aggFn: 'SUM', aggChild: child ? child.child : '', aggField: '', when: { field: f0, op: '=', value: '' }, then: { field: f0, op: 'not_null', value: '' }, left: f0, op: '>=', right: f0, description: '', enabled: true };
    if (child) { const ce = SF.findEntity(s, child.child); const nf = ce.fields.find((f) => SF.isNum(f.type) && !f.pk && !SF.fkOf(s, ce.name, f.name)); SF.state.ui.ruleDraft.aggField = nf ? nf.name : ''; }
    SF.render();
  },
  ruleEntityChanged: () => { const d = SF.state.ui.ruleDraft; const e = SF.findEntity(W().schema, d.entity); const f0 = e.fields[0].name; d.target = (e.fields.find((f) => SF.isNum(f.type) && !f.pk) || e.fields[0]).name; d.when.field = d.then.field = d.left = d.right = f0; const c = W().schema.relationships.find((r) => r.parent === e.name); d.aggChild = c ? c.child : ''; },
  editRule: (el) => { const r = W().schema.rules.find((x) => x.id === el.dataset.id); if (!r) return; const d = SF.clone(r); if (r.type === 'aggregate') { const m = r.expression.match(SF.AGG_RE) || []; d.aggFn = (m[1] || 'SUM').toUpperCase(); d.aggChild = m[2] || ''; d.aggField = m[3] || ''; } d.when = d.when || { field: '', op: '=', value: '' }; d.then = d.then || { field: '', op: 'not_null', value: '' }; SF.state.ui.ruleDraft = d; SF.render(); },
  cancelRule: () => { SF.state.ui.ruleDraft = null; SF.render(); },
  saveRule: () => {
    const w = W(); const d = SF.state.ui.ruleDraft; const r = { id: d.id || SF.uid('rule'), type: d.type, entity: d.entity, description: d.description, enabled: d.enabled !== false };
    if (d.type === 'derived' || d.type === 'aggregate') r.target = d.target;
    if (d.type === 'derived' || d.type === 'custom') r.expression = d.expression;
    if (d.type === 'aggregate') r.expression = `${d.aggFn}(${d.aggChild}${d.aggFn === 'COUNT' ? '' : '.' + d.aggField})`;
    if (d.type === 'condition') { r.when = d.when; r.then = d.then; }
    if (d.type === 'cross_field') { r.left = d.left; r.op = d.op; r.right = d.right; if (d.left === d.right) { d.error = 'Compare two different fields.'; SF.render(); return; } }
    const err = SF.ruleError(w.schema, r); if (err) { d.error = err; SF.render(); return; }
    const i = w.schema.rules.findIndex((x) => x.id === r.id); if (i >= 0) w.schema.rules[i] = r; else w.schema.rules.push(r);
    SF.state.ui.ruleDraft = null; schemaChanged(); SF.toast('Rule saved');
  },
  toggleRule: (el) => { const r = W().schema.rules.find((x) => x.id === el.dataset.id); r.enabled = el.checked; schemaChanged(); },
  deleteRule: (el) => { const w = W(); w.schema.rules = w.schema.rules.filter((x) => x.id !== el.dataset.id); schemaChanged(); },
});

/* =====================================================================
   STEP 3 — Generation configuration
   ===================================================================== */
SF.distLabel = (w, e, f) => { const d = w.config.distributions[e.name + '.' + f.name]; if (SF.fkOf(w.schema, e.name, f.name)) return 'Relationship-based'; return SF.DISTRIBUTIONS[(d && d.type) || 'auto']; };
SF.sampleField = (w, e, f, n = 1500) => {
  const ctx = { keys: {} }; const r = SF.rng(String(w.config.seed) + ':preview:' + e.name + f.name);
  const fk = SF.fkOf(w.schema, e.name, f.name);
  if (fk) { const vols = SF.resolveVolumes(w.schema, w.config); ctx.keys[fk.parent] = Array.from({ length: Math.min(vols[fk.parent] || 1, 50) }, (_, i) => i + 1); }
  const g = SF.buildGenerator(w.schema, e, f, w.config, ctx);
  const vals = []; for (let i = 0; i < n; i++) vals.push(g(r, i, {}));
  return vals;
};
SF.histogram = (w, e, f) => {
  const vals = SF.sampleField(w, e, f); const nn = vals.filter((v) => v !== null);
  const nulls = vals.length - nn.length;
  let labels = [], counts = [], stats = [];
  if (SF.isNum(f.type) && nn.length) {
    const lo = Math.min(...nn), hi = Math.max(...nn); const bins = 18; const wdt = (hi - lo) / bins || 1;
    counts = new Array(bins).fill(0); nn.forEach((v) => { counts[Math.min(bins - 1, Math.floor((v - lo) / wdt))]++; });
    labels = counts.map((_, i) => SF.compact(SF.round(lo + i * wdt, f.type === 'integer' ? 0 : 1)));
    const mean = nn.reduce((a, b) => a + b, 0) / nn.length; const sd = Math.sqrt(nn.reduce((a, b) => a + (b - mean) ** 2, 0) / nn.length);
    stats = [['Min', SF.fmt(lo, 2)], ['Max', SF.fmt(hi, 2)], ['Mean', SF.fmt(mean, 2)], ['Std dev', SF.fmt(sd, 2)]];
  } else if (SF.isDate(f.type) && nn.length) {
    const m = new Map(); nn.forEach((v) => { const k = String(v).slice(0, 7); m.set(k, (m.get(k) || 0) + 1); });
    [...m.keys()].sort().forEach((k) => { labels.push(k); counts.push(m.get(k)); });
    const sorted = nn.slice().sort(); stats = [['Earliest', String(sorted[0]).slice(0, 10)], ['Latest', String(sorted[sorted.length - 1]).slice(0, 10)], ['Months', labels.length]];
  } else {
    const m = new Map(); nn.forEach((v) => { const k = String(v); m.set(k, (m.get(k) || 0) + 1); });
    const top = [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10); labels = top.map((x) => x[0]); counts = top.map((x) => x[1]);
    stats = [['Distinct', SF.fmt(m.size)], ['Most common', top[0] ? top[0][0].slice(0, 22) : '—']];
  }
  stats.push(['Null rate', SF.pct((nulls / vals.length) * 100)]);
  return { labels, counts, stats, sample: nn.slice(0, 5) };
};
SF.step3 = () => {
  const w = W(); const c = w.config; const s = w.schema; const u = SF.state.ui;
  const vols = SF.resolveVolumes(s, c); const total = Object.values(vols).reduce((a, b) => a + b, 0);
  const order = SF.topoOrder(s);
  const fields = s.entities.flatMap((e) => e.fields.map((f) => [e, f]));
  if (!u.distSel || !fields.some(([e, f]) => e.name + '.' + f.name === u.distSel)) { const pick = fields.find(([e, f]) => SF.isNum(f.type) && !f.pk && !SF.fkOf(s, e.name, f.name)) || fields[0]; u.distSel = pick ? pick[0].name + '.' + pick[1].name : null; }
  const [selE, selF] = u.distSel ? (() => { const [en, fn] = u.distSel.split('.'); const e = SF.findEntity(s, en); return [e, SF.findField(e, fn)]; })() : [null, null];
  const estBytes = order.reduce((sum, en) => sum + (vols[en] || 0) * (SF.findEntity(s, en).fields.length * 14 + 10), 0);
  const unpatterned = s.entities.flatMap((e) => e.fields.filter((f) => f.pattern && !f.genPattern && f.semantic !== 'person.email' && !f.pattern.includes('@') && !(c.distributions[e.name + '.' + f.name] || {}).params?.pattern).map((f) => e.name + '.' + f.name));
  return `<div class="mb"><h2 class="title" style="font-size:22px">Configure your dataset</h2><p class="subtitle">Choose how much data you need and how realistic it should be.</p></div>
  <div class="stack">
      <section class="panel"><h2 class="sec mb">Global dataset configuration</h2>
        <div class="form-grid three">
          <div class="field"><label for="cfg-total">Total record volume ${SF.tip('Scales every fixed-count entity proportionally. Child entities follow their parent ratio.')}</label><input id="cfg-total" class="input" type="number" min="1" value="${total}" data-change="setTotalVolume"></div>
          <div class="field"><label for="cfg-seed">Random seed ${SF.tip('The same seed and configuration always produce identical data.')}</label><div class="row" style="gap:6px"><input id="cfg-seed" class="input mono" type="number" data-type="number" data-bind="wizard.config.seed" value="${c.seed}"><button class="icon-btn" data-act="randomSeed" aria-label="Random seed" title="New random seed">${I('shuffle', 15)}</button></div></div>
          <div class="field"><label for="cfg-loc">Locale</label><select id="cfg-loc" class="select" data-bind="wizard.config.locale">${SF.h.opts(SF.LOCALES, c.locale)}</select></div>
          <div class="field"><label for="cfg-start">Start date</label><input id="cfg-start" class="input" type="date" data-bind="wizard.config.startDate" value="${c.startDate}"></div>
          <div class="field"><label for="cfg-end">End date</label><input id="cfg-end" class="input" type="date" data-bind="wizard.config.endDate" value="${c.endDate}"></div>
          <div class="field"><label>Output formats</label><div class="row wrap" style="min-height:38px">${SF.OUTPUTS.map(([k, l]) => `<label class="check"><input type="checkbox" ${c.formats.includes(k) ? 'checked' : ''} data-change="toggleFormat" data-val="${k}"> ${l}</label>`).join('')}</div></div>
        </div>
        ${c.startDate > c.endDate ? `<div class="callout err mt">${I('alert', 16)}<div>Start date must be on or before the end date.</div></div>` : ''}
        <details class="collapse mt" ${c.advanced ? 'open' : ''}><summary data-act="toggleAdvanced">${I('chevR', 14, 'class="chev"')} Advanced parameters</summary><div class="cbody"><div class="form-grid">
          <div class="field"><label for="cfg-season">Date seasonality</label><select id="cfg-season" class="select" data-bind="wizard.config.seasonality">${SF.h.opts([['none', 'None — spread evenly'], ['weekday', 'Weekday heavy'], ['month_end', 'Month-end peaks'], ['q4', 'Q4 holiday peak']], c.seasonality)}</select></div>
        </div></div></details>
      </section>
      <section class="panel"><div class="panel-head"><h2 class="sec">Entity volumes</h2><span class="small muted"><b style="color:var(--text)">${SF.fmt(total)}</b> records in total${total > 200000 ? ' · large runs take a while' : ''}</span></div>
        <div class="table-wrap"><table class="tbl"><thead><tr><th>Entity</th><th>Mode</th><th>Volume</th><th class="num">Records</th></tr></thead><tbody>
        ${order.map((en) => { const v = c.volumes[en] || { mode: 'fixed', count: 0 }; const parents = s.relationships.filter((r) => r.child === en).map((r) => r.parent); const base = `wizard.config.volumes.${en}`; return `<tr><td class="mono" style="font-weight:600">${esc(en)}</td>
          <td><div class="seg"><button class="${v.mode !== 'ratio' ? 'on' : ''}" data-act="volMode" data-ent="${en}" data-val="fixed">Fixed</button><button class="${v.mode === 'ratio' ? 'on' : ''}" data-act="volMode" data-ent="${en}" data-val="ratio" ${parents.length ? '' : 'disabled title="No parent entity"'}>Ratio</button></div></td>
          <td>${v.mode === 'ratio' ? `<div class="row" style="gap:6px"><input class="input sm" style="width:80px" type="number" min="0" step="0.1" data-type="number" data-bind="${base}.ratio" value="${v.ratio}" aria-label="Records per parent"><span class="small muted">per</span><select class="select sm" style="width:150px" data-bind="${base}.parent" aria-label="Parent entity">${SF.h.opts(parents, v.parent)}</select></div>` : `<input class="input sm" style="width:130px" type="number" min="0" data-type="number" data-bind="${base}.count" value="${v.count}" aria-label="Record count">`}</td>
          <td class="num mono">${SF.fmt(vols[en])}</td></tr>`; }).join('')}
        </tbody></table></div>
      </section>
      <section class="panel"><div class="panel-head"><h2 class="sec">Distribution configuration</h2></div>
        ${unpatterned.length ? `<div class="callout warn mb">${I('alert', 16)}<div>Regex too complex to generate from: <span class="mono">${unpatterned.map(esc).join(', ')}</span>. Choose <b>Pattern-based</b> and give a template (<span class="mono">#</span> digit, <span class="mono">?</span> letter) or values may fail validation.</div></div>` : ''}
        <div class="dist-grid">
          <div class="dist-list" role="listbox" aria-label="Fields" data-keep-scroll="distlist">${s.entities.map((e) => `<div class="tiny muted" style="padding:8px 10px 4px;font-weight:700;letter-spacing:.05em">${esc(e.name.toUpperCase())}</div>` + e.fields.map((f) => { const k = e.name + '.' + f.name; const custom = c.distributions[k] && c.distributions[k].type !== 'auto'; return `<button role="option" aria-selected="${u.distSel === k}" class="dist-item ${u.distSel === k ? 'on' : ''}" data-act="selDist" data-val="${k}"><span class="mono">${esc(f.name)}</span><span class="tiny ${custom ? '' : 'muted'}" style="${custom ? 'color:var(--accent-ink);font-weight:600' : ''}">${SF.distLabel(w, e, f)}</span></button>`; }).join('')).join('')}</div>
          <div>${selF ? SF.distEditor(selE, selF) : ''}</div>
        </div>
      </section>
  </div>`;
};
SF.distEditor = (e, f) => {
  const w = W(); const k = e.name + '.' + f.name; const fk = SF.fkOf(w.schema, e.name, f.name);
  const d = w.config.distributions[k] || { type: 'auto', params: {} }; const p = d.params || {};
  const opts = SF.distOptions(f, !!fk);
  const base = `wizard.config.distributions.${k.replace('.', '__DOT__')}`;
  const num = (key, label, ph) => `<div class="field"><label for="dp-${key}">${label}</label><input id="dp-${key}" class="input sm" type="number" step="any" value="${p[key] ?? ''}" placeholder="${ph ?? ''}" data-change="setDistParam" data-key="${key}" data-num="1"></div>`;
  const txt = (key, label, ph) => `<div class="field"><label for="dp-${key}">${label}</label><input id="dp-${key}" class="input sm mono" value="${SF.attr(p[key] ?? '')}" placeholder="${SF.attr(ph || '')}" data-change="setDistParam" data-key="${key}"></div>`;
  const [lo, hi] = SF.isNum(f.type) ? SF.numRange(f) : [null, null];
  let params = '';
  const t = fk ? 'relationship' : d.type;
  if (t === 'relationship') params = `<div class="callout info">${I('link', 16)}<div>Values are drawn from <span class="mono">${esc(fk.parent)}.${esc(fk.parentField)}</span>${fk.cardinality === '1:1' ? ', one child per parent' : ', spread randomly across parents'}${fk.optional ? '; about 8% are left empty because the relationship is optional' : ''}.</div></div>`;
  else if (SF.isNum(f.type)) {
    if (['uniform', 'normal', 'skewed', 'auto'].includes(t)) params += num('min', 'Minimum', lo) + num('max', 'Maximum', hi);
    if (t === 'normal') params += num('mean', 'Mean', SF.round((lo + hi) / 2, 2)) + num('std', 'Standard deviation', SF.round((hi - lo) / 6, 2));
    if (t === 'skewed') params += num('skew', 'Skew (1 = none, higher = more small values)', 2.4);
    if (t === 'sequential') params += num('start', 'Start', lo) + num('step', 'Step', 1);
    if (t === 'constant') params += num('value', 'Value', lo);
  } else if (f.type === 'enum' && (t === 'weighted' || t === 'auto')) {
    const wts = p.weights || {}; const sum = f.enum.reduce((a, v) => a + Number(wts[v] ?? 0), 0);
    if (t === 'weighted') params = `<div style="grid-column:1/-1"><div class="lbl mb-s">Percentage per category ${sum !== 100 ? `<span class="chip ${Math.abs(sum - 100) > 0.01 ? 'amber' : ''}">Sum ${SF.round(sum, 1)}% — normalised automatically</span>` : '<span class="chip green">Sum 100%</span>'}</div>${f.enum.map((v) => `<div class="row mb-s"><span class="mono small" style="width:150px">${esc(v)}</span><input type="range" min="0" max="100" value="${wts[v] ?? 0}" data-change="setWeight" data-val="${SF.attr(v)}" aria-label="Weight for ${SF.attr(v)}"><input class="input sm" style="width:70px" type="number" min="0" max="100" value="${wts[v] ?? 0}" data-change="setWeight" data-val="${SF.attr(v)}" aria-label="Percent for ${SF.attr(v)}"></div>`).join('')}</div>`;
  } else if (f.type === 'enum' && t === 'constant') params = `<div class="field"><label>Value</label><select class="select sm" data-change="setDistParam" data-key="value">${SF.h.opts(f.enum, p.value)}</select></div>`;
  else if (f.type === 'boolean') params = t === 'constant' ? `<div class="field"><label>Value</label><select class="select sm" data-change="setDistParam" data-key="value">${SF.h.opts([['true', 'true'], ['false', 'false']], String(p.value ?? 'true'))}</select></div>` : num('pTrue', 'Percentage true', 50);
  else if (SF.isDate(f.type)) params = t === 'sequential' ? num('stepMinutes', 'Step (minutes)', 60) : `<div class="small muted" style="grid-column:1/-1">Dates fall between ${esc(w.config.startDate)} and ${esc(w.config.endDate)}${w.config.seasonality !== 'none' ? ' with ' + w.config.seasonality.replace('_', '-') + ' seasonality' : ''}. ${t === 'skewed' ? 'Skewed toward recent dates.' : ''}</div>`;
  else if (t === 'pattern') params = txt('pattern', 'Pattern template (# digit, ? letter, * alphanumeric)', f.genPattern || 'ABC-####');
  else if (t === 'constant') params = txt('value', 'Value', '');
  else if (t === 'weighted') params = txt('categories', 'Categories (comma-separated)', 'alpha, beta, gamma');
  if (!f.required && !f.pk && f.nullable !== false && !fk) params += num('nullRate', 'Null rate (%)', 4);
  const h = SF.histogram(w, e, f);
  return `<div class="row between wrap mb"><div><div class="tiny muted">${esc(e.name)}</div><div class="mono" style="font-weight:650">${esc(f.name)} <span class="chip">${f.type}</span> <span class="chip lav">${esc(f.semantic)}</span></div></div>
    <select class="select sm" style="width:230px" aria-label="Distribution" data-change="setDistType" ${fk ? 'disabled' : ''}>${SF.h.opts(opts.map((o) => [o, SF.DISTRIBUTIONS[o]]), fk ? 'relationship' : d.type)}</select></div>
    ${params ? `<div class="form-grid mb">${params}</div>` : ''}
    <div class="panel flat tight"><div class="row between mb-s"><span class="small" style="font-weight:650">Preview · 1,500 samples</span><span class="tiny muted">seed ${w.config.seed}</span></div>
      ${h.counts.length ? SF.charts.bars({ labels: h.labels, series: [{ name: f.name, color: '#6B78DC', values: h.counts }], height: 190, rotate: h.labels.length > 8, title: 'Distribution preview' }) : '<div class="muted small">No values.</div>'}
      <div class="row wrap mt-s" style="gap:6px">${h.stats.map(([l, v]) => `<span class="chip"><span class="muted">${l}</span>&nbsp;${esc(v)}</span>`).join('')}</div>
      <div class="tiny muted mt-s">Sample: <span class="mono">${h.sample.map((v) => esc(String(v))).join(' · ')}</span></div>
    </div>`;
};
const distKey = () => SF.state.ui.distSel;
Object.assign(SF.act, {
  setTotalVolume: (el) => {
    const w = W(); const target = Math.max(1, Number(el.value) || 1); const vols = SF.resolveVolumes(w.schema, w.config); const cur = Object.values(vols).reduce((a, b) => a + b, 0) || 1;
    const f = target / cur; Object.values(w.config.volumes).forEach((v) => { if (v.mode !== 'ratio') v.count = Math.max(1, Math.round(v.count * f)); });
    if (w.scenario.autoAllocate !== false) SF.autoAllocate(w); SF.touch(); SF.render();
  },
  randomSeed: () => { W().config.seed = Math.floor(Math.random() * 1e8); SF.touch(); SF.render(); },
  toggleFormat: (el) => { const c = W().config; const k = el.dataset.val; if (el.checked && !c.formats.includes(k)) c.formats.push(k); if (!el.checked) c.formats = c.formats.filter((x) => x !== k); SF.touch(); SF.render(); },
  toggleAdvanced: (el, e) => { e.preventDefault(); W().config.advanced = !W().config.advanced; SF.render(); },
  volMode: (el) => { const w = W(); const v = w.config.volumes[el.dataset.ent] || (w.config.volumes[el.dataset.ent] = { mode: 'fixed', count: 1000 }); const vols = SF.resolveVolumes(w.schema, w.config); v.mode = el.dataset.val; if (v.mode === 'ratio') { const pr = SF.parentRel(w.schema, el.dataset.ent); v.parent = v.parent || (pr && pr.parent); v.ratio = v.ratio || SF.round((vols[el.dataset.ent] || 1) / (vols[v.parent] || 1), 2) || 1; } else v.count = vols[el.dataset.ent] || 1000; SF.touch(); SF.render(); },
  selDist: (el) => { SF.state.ui.distSel = el.dataset.val; SF.render(); },
  setDistType: (el) => { const w = W(); const k = distKey(); const d = w.config.distributions[k] || (w.config.distributions[k] = { type: 'auto', params: {} }); d.type = el.value; if (d.type === 'weighted') { const [en, fn] = k.split('.'); const f = SF.findField(SF.findEntity(w.schema, en), fn); if (f.enum && f.enum.length && !d.params.weights) { const each = SF.round(100 / f.enum.length, 1); d.params.weights = Object.fromEntries(f.enum.map((v) => [v, each])); } } if (d.type === 'auto' && !Object.keys(d.params).length) delete w.config.distributions[k]; SF.runtime.preview = null; SF.touch(); SF.render(); },
  setDistParam: (el) => { const w = W(); const k = distKey(); const d = w.config.distributions[k] || (w.config.distributions[k] = { type: 'auto', params: {} }); const v = el.dataset.num ? (el.value === '' ? undefined : Number(el.value)) : el.value; if (v === undefined || v === '') delete d.params[el.dataset.key]; else d.params[el.dataset.key] = v; SF.runtime.preview = null; SF.touch(); SF.render(); },
  setWeight: (el) => { const w = W(); const d = w.config.distributions[distKey()]; d.params.weights = d.params.weights || {}; d.params.weights[el.dataset.val] = SF.clamp(Number(el.value) || 0, 0, 100); SF.runtime.preview = null; SF.touch(); SF.render(); },
});

/* =====================================================================
   STEP 4 — Scenario builder
   ===================================================================== */
SF.regions.catalog = () => {
  const w = W(); const u = SF.state.ui; const q = u.catSearch.toLowerCase();
  const added = new Map(); w.scenario.defects.forEach((d) => added.set(d.type, (added.get(d.type) || 0) + 1));
  return SF.DEFECT_CATEGORIES.map((cat) => {
    const list = SF.DEFECTS.filter((d) => d.cat === cat && (!q || d.name.toLowerCase().includes(q) || d.desc.toLowerCase().includes(q) || cat.toLowerCase().includes(q)));
    if (!list.length) return '';
    const open = q ? true : !!u.openCats[cat];
    return `<div class="cat ${open ? 'open' : ''}"><button class="cat-h" data-act="toggleCat" data-val="${cat}" aria-expanded="${open}">${I('chevR', 14, 'class="chev"')}<span class="grow">${cat}</span><span class="chip">${list.length}</span>${list.some((d) => added.has(d.type)) ? `<span class="chip dark">${list.reduce((n, d) => n + (added.get(d.type) || 0), 0)} added</span>` : ''}</button>
      ${open ? `<div class="cat-body">${list.map((d) => { const ok = SF.defectEntities(d.type, w.schema).length > 0; const n = added.get(d.type) || 0; return `<div class="dcard ${n ? 'added' : ''}" ${ok ? '' : 'style="opacity:.55"'}><span class="dn">${d.name}</span><span class="dd">${d.desc}</span><span class="row wrap" style="gap:4px;margin-top:2px">${SF.h.cls(d.cls)}<span class="chip mono">${d.check.split(' ')[0]}</span></span>
        <button class="icon-btn sm dadd" data-act="addDefect" data-val="${d.type}" ${ok ? '' : 'disabled title="Not applicable to this schema"'} aria-label="Add ${d.name}" title="${ok ? 'Add to scenario' : 'Not applicable to this schema'}">${n ? `<b class="tiny">${n}</b>` : I('plus', 14)}</button></div>`; }).join('')}</div>` : ''}</div>`;
  }).join('') || `<div class="muted small" style="padding:14px">No defects match “${esc(u.catSearch)}”.</div>`;
};
SF.defectCard = (d, vols, status) => {
  const w = W(); const def = SF.defectDef(d.type); const s = w.schema;
  const ents = SF.defectEntities(d.type, s); const ent = SF.findEntity(s, d.entity); const fields = ent ? SF.defectFields(d.type, ent, s) : [];
  const base = `wizard.scenario.defects[id=${d.id}]`; const n = vols[d.entity] || 0; const eff = SF.defectCount(w, d, vols);
  const f = ent && SF.findField(ent, d.field);
  const st = status[d.id] || 'ready';
  const color = SF.CLS_META[def.cls].color;
  let ctx = '';
  if (d.type === 'out_of_range' && f) ctx = `<div class="form-grid mt"><div class="field"><label>Permitted lower bound ${SF.tip('Edits the schema constraint — validation uses these bounds.')}</label><input class="input sm" type="number" step="any" data-type="number" data-bind="wizard.schema.entities[id=${ent.id}].fields[id=${f.id}].min" value="${f.min ?? ''}"></div><div class="field"><label>Permitted upper bound</label><input class="input sm" type="number" step="any" data-type="number" data-bind="wizard.schema.entities[id=${ent.id}].fields[id=${f.id}].max" value="${f.max ?? ''}"></div></div>`;
  if (d.type === 'broken_fk' && f) { const rel = SF.fkOf(s, ent.name, f.name); if (rel) ctx = `<div class="callout mt">${I('link', 15)}<div>Relationship <span class="mono">${esc(rel.parent)}.${esc(rel.parentField)} → ${esc(rel.child)}.${esc(rel.childField)}</span></div></div>`; }
  if (d.type === 'invalid_combination' && ent) { const r = s.rules.find((x) => x.type === 'condition' && x.entity === ent.name); if (r) ctx = `<div class="callout mt">${I('filter', 15)}<div>Breaks <span class="mono">${esc(SF.ruleText(r))}</span></div></div>`; }
  if (d.type === 'value_outlier' && f && (f.min != null || f.max != null)) ctx = `<div class="callout info mt">${I('info', 15)}<div>Outliers are clamped to the declared bounds (${f.min ?? '−∞'} … ${f.max ?? '∞'}) so they remain valid data.</div></div>`;
  const pInputs = (def.params || []).map((p) => {
    const v = d.params[p.key] ?? p.def; const id = `dp-${d.id}-${p.key}`;
    if (p.type === 'select') return `<div class="field"><label for="${id}">${p.label}</label><select id="${id}" class="select sm" data-bind="${base}.params.${p.key}">${SF.h.opts(p.options, v)}</select></div>`;
    if (p.type === 'bool') return `<div class="field" style="justify-content:flex-end"><label class="check"><input type="checkbox" ${v ? 'checked' : ''} data-bind="${base}.params.${p.key}"> ${p.label}</label></div>`;
    return `<div class="field"><label for="${id}">${p.label}</label><input id="${id}" class="input sm ${p.type === 'text' ? 'mono' : ''}" ${p.type === 'number' ? 'type="number" step="any" data-type="number"' : ''} data-bind="${base}.params.${p.key}" value="${SF.attr(v)}"></div>`;
  }).join('');
  return `<div class="dconf ${d.enabled === false ? 'off' : ''}">
    <div class="dconf-h" data-act="expandDefect" data-id="${d.id}" role="button" tabindex="0" aria-expanded="${!!d.expanded}"><span class="stripe" style="background:${color}"></span>
      <div class="grow" style="min-width:0"><div class="row wrap" style="gap:6px"><b class="small">${def.name}</b>${SF.h.cls(def.cls)}<span class="chip mono">${esc(d.entity || '—')}${!def.recordLevel ? '.' + esc(d.field || '—') : ''}</span></div><div class="tiny muted">${def.cat} · ${SF.fmt(eff)} record${eff === 1 ? '' : 's'}${n ? ` (${SF.pct((eff / n) * 100)} of ${d.entity})` : ''}</div></div>
      ${st === 'error' ? `<span class="chip coral">${I('alert', 10)} Error</span>` : st === 'warning' ? '<span class="chip amber">Warning</span>' : '<span class="chip green">Ready</span>'}
      <label class="switch" title="Enable defect"><input type="checkbox" ${d.enabled !== false ? 'checked' : ''} data-bind="${base}.enabled" aria-label="Enable ${def.name}"><span></span></label>
      <button class="icon-btn sm" data-act="removeDefect" data-id="${d.id}" aria-label="Remove ${def.name}">${I('trash', 13)}</button>
      <span class="muted">${I(d.expanded ? 'chevU' : 'chevD', 16)}</span></div>
    ${d.expanded ? `<div class="dconf-b">
      <div class="form-grid three mt">
        <div class="field"><label>Target entity</label><select class="select sm" data-change="defectEntity" data-id="${d.id}">${SF.h.opts(ents.map((e) => e.name), d.entity)}</select></div>
        ${def.recordLevel ? '<div class="field"><label>Target field</label><div class="small muted" style="padding-top:8px">Whole record</div></div>' : `<div class="field"><label>Target field</label><select class="select sm" data-bind="${base}.field">${SF.h.opts(fields.map((x) => [x.name, `${x.name} (${x.type})`]), d.field)}</select></div>`}
        <div class="field"><label>Expected validation check</label><div style="padding-top:6px"><span class="chip mono">${esc(def.check)}</span></div></div>
        <div class="field"><label>Targeting method</label><div class="seg"><button class="${d.mode === 'percent' ? 'on' : ''}" data-act="defectMode" data-id="${d.id}" data-val="percent">Percentage</button><button class="${d.mode !== 'percent' ? 'on' : ''}" data-act="defectMode" data-id="${d.id}" data-val="count">Exact count</button></div></div>
        <div class="field"><label for="dv-${d.id}">${d.mode === 'percent' ? 'Percentage of records' : 'Number of records'}</label><input id="dv-${d.id}" class="input sm" type="number" min="0" step="${d.mode === 'percent' ? '0.1' : '1'}" data-type="number" data-bind="${base}.value" data-after="manualCount" value="${d.value}"><span class="hint">≈ ${SF.fmt(eff)} of ${SF.fmt(n)} records</span></div>
        <div class="field"><label>Selection strategy</label><select class="select sm" data-bind="${base}.strategy">${SF.h.opts([['random', 'Random sample'], ['first', 'First N records'], ['last', 'Last N records'], ['conditional', 'Conditional']], d.strategy)}</select></div>
      </div>
      ${d.strategy === 'conditional' && ent ? `<div class="form-grid three mt"><div class="field"><label>Only where field</label><select class="select sm" data-bind="${base}.condition.field">${SF.h.opts([['', 'Choose…'], ...ent.fields.map((x) => x.name)], d.condition.field)}</select></div><div class="field"><label>Operator</label><select class="select sm" data-bind="${base}.condition.op">${SF.h.opts(OPS, d.condition.op)}</select></div><div class="field"><label>Value</label><input class="input sm mono" data-bind="${base}.condition.value" value="${SF.attr(d.condition.value)}"></div></div>` : ''}
      ${pInputs ? `<div class="lbl mt">Injection parameters</div><div class="form-grid three mt-s">${pInputs}</div>` : ''}
      ${ctx}
      <div class="row wrap gap-lg mt"><label class="check"><input type="checkbox" ${d.allowOverlap ? 'checked' : ''} data-bind="${base}.allowOverlap"> Allow overlapping defects ${SF.tip('When off, each record receives at most one defect, which keeps the anomaly ledger easy to reason about.')}</label>
      <label class="check"><input type="checkbox" ${d.preserve !== false ? 'checked' : ''} data-bind="${base}.preserve"> Preserve unrelated business constraints where feasible ${SF.tip('Recomputes derived values, totals and date ordering around valid anomalies so only the intended property changes.')}</label></div>
    </div>` : ''}
  </div>`;
};
SF.step4 = () => {
  const w = W(); const sc = w.scenario; const m = sc.mix; const vols = SF.resolveVolumes(w.schema, w.config); const total = Object.values(vols).reduce((a, b) => a + b, 0);
  const feas = SF.feasibility(w); const u = SF.state.ui;
  const cnt = (p) => Math.round((total * p) / 100);
  const slider = (k, label, color, icon, help) => `<div class="qslider"><div class="qn"><i class="dotc" style="background:${color};width:12px;height:12px"></i>${I(icon, 15)} ${label} ${SF.tip(help)}</div>
    <input type="range" min="0" max="100" step="0.5" value="${m[k]}" data-change="setMix" data-input="mixPreview" data-key="${k}" aria-label="${label} percentage">
    <div class="qv">${sc.mixMode === 'percent' ? `<input class="input sm" type="number" min="0" max="100" step="0.1" value="${m[k]}" data-change="setMix" data-key="${k}" aria-label="${label} percent"><span class="small">%</span>` : `<input class="input sm" type="number" min="0" max="${total}" value="${cnt(m[k])}" data-change="setMixCount" data-key="${k}" aria-label="${label} records">`}</div></div>`;
  const sev = (d) => { const def = SF.defectDef(d.type); if (def.cls === 'boundary') return 'Low'; if (d.type === 'value_outlier') return { mild: 'Low', strong: 'Medium', extreme: 'High' }[d.params.severity] || 'Medium'; if (def.cls === 'anomalous') return 'Medium'; return ['REFERENTIAL INTEGRITY', 'UNIQUENESS', 'BUSINESS CONSISTENCY'].includes(def.cat) || d.type === 'schema_drift' ? 'High' : 'Medium'; };
  return `<div class="mb"><h2 class="title" style="font-size:22px">Design your testing scenarios</h2><p class="subtitle">Introduce controlled imperfections, edge cases and unusual data patterns to test how your systems respond.</p></div>
  <div class="stack">
      <section class="panel"><div class="panel-head"><h2 class="sec">Testing profiles</h2></div>
        <div class="grid-auto" style="grid-template-columns:repeat(auto-fill,minmax(180px,1fr))" role="radiogroup" aria-label="Testing profile">${SF.PROFILES.map((p) => `<button class="opt-card ${sc.profile === p.key ? 'on' : ''}" role="radio" aria-checked="${sc.profile === p.key}" data-act="pickProfile" data-val="${p.key}"><span class="oc-check">${sc.profile === p.key ? I('check', 12) : ''}</span><span class="oc-ic">${I(p.icon, 18)}</span><span class="oc-t">${p.name}</span><span class="oc-d">${p.desc}</span></button>`).join('')}</div>
      </section>
      <section class="panel"><div class="panel-head"><h2 class="sec">Quality distribution</h2><div class="row"><div class="seg"><button class="${sc.mixMode === 'percent' ? 'on' : ''}" data-act="mixMode" data-val="percent">Percent</button><button class="${sc.mixMode === 'count' ? 'on' : ''}" data-act="mixMode" data-val="count">Records</button></div></div></div>
        <div class="qbar" aria-hidden="true" id="qbar">${[['valid', 'q-valid', 'Valid'], ['invalid', 'q-invalid', 'Invalid'], ['anomalous', 'q-anom', 'Anomalous']].map(([k, c, l]) => `<div class="${c}" style="width:${m[k]}%">${m[k] >= 9 ? `<b>${SF.round(m[k], 1)}%</b><span>${l} · ${SF.compact(cnt(m[k]))}</span>` : ''}</div>`).join('')}</div>
        <div class="mt-s">${slider('valid', 'Valid data', 'var(--c-valid)', 'checkCircle', 'Records that satisfy every constraint and business rule.')}${slider('invalid', 'Invalid / bad data', 'var(--c-invalid)', 'ban', 'Records that break a constraint. Downstream systems should reject or quarantine them.')}${slider('anomalous', 'Valid but anomalous', 'var(--c-anom)', 'activity', 'Legal values that are statistically unusual — outliers, drifts, spikes, late events. Monitoring should flag them; validation should not reject them.')}</div>

        <div class="row between wrap mt"><label class="check small"><input type="checkbox" ${sc.autoAllocate !== false ? 'checked' : ''} data-change="toggleAutoAlloc"> Keep defect counts in sync with this mix</label><button class="btn sm" data-act="autoAllocateNow">${I('refresh', 14)} Re-allocate now</button></div>
      </section>
      <section class="panel"><div class="panel-head"><h2 class="sec">Defect catalogue</h2><input class="input sm" style="max-width:240px" id="cat-q" type="search" placeholder="Search defects" value="${SF.attr(u.catSearch)}" data-input="catSearch" aria-label="Search defects"></div>
        <div data-region="catalog">${SF.regions.catalog()}</div></section>
      <section class="panel"><div class="panel-head"><h2 class="sec">Configured defects <span class="chip">${sc.defects.length}</span></h2>${sc.defects.length ? '<button class="btn sm ghost danger" data-act="clearDefects">Clear all</button>' : ''}</div>
        ${sc.defects.length ? sc.defects.map((d) => SF.defectCard(d, vols, feas.status)).join('') : SF.h.empty('flask', 'No defects yet', 'Pick a testing profile or add defects from the catalogue above.')}
      </section>
      ${feas.items.length ? `<section class="panel"><div class="panel-head"><div class="ttl">${I('shield', 18)}<h2 class="sec">Feasibility check</h2></div>${feas.errors ? `<span class="chip coral">${feas.errors} error(s)</span>` : feas.warnings ? `<span class="chip amber">${feas.warnings} warning(s)</span>` : '<span class="chip green">All clear</span>'}</div>
        ${feas.items.length ? feas.items.map((x) => `<div class="callout ${x.level === 'error' ? 'err' : x.level === 'warning' ? 'warn' : 'info'} mb-s">${I(x.level === 'info' ? 'info' : 'alert', 15)}<div><div>${esc(x.msg)}</div>${x.why ? `<div class="tiny muted" style="margin-top:3px">${esc(x.why)}</div>` : ''}${x.fix ? `<button class="link small" style="margin-top:4px" data-act="${x.fix.act}" data-id="${SF.attr(x.fix.id)}">${esc(x.fix.label)} →</button>` : ''}</div></div>`).join('') : `<div class="callout ok">${I('checkCircle', 15)}<div>The scenario is feasible for ${SF.fmt(total)} records.</div></div>`}
      </section>` : ''}
  </div>
  <section class="panel mt"><div class="panel-head"><h2 class="sec">Scenario summary</h2><span class="small muted">${SF.fmt(sc.defects.filter((d) => d.enabled !== false).reduce((s2, d) => s2 + SF.defectCount(w, d, vols), 0))} targeted records</span></div>
    ${sc.defects.length ? `<div class="table-wrap"><table class="tbl"><thead><tr><th>Defect</th><th>Entity</th><th>Field</th><th class="num">Target count</th><th>Severity</th><th>Expected check</th><th>Status</th></tr></thead><tbody>${sc.defects.map((d) => { const def = SF.defectDef(d.type); const stt = d.enabled === false ? 'off' : feas.status[d.id] || 'ready'; const sv = sev(d); return `<tr><td><span class="row" style="gap:6px"><i class="dotc" style="background:${SF.CLS_META[def.cls].color}"></i>${def.name}</span></td><td class="mono">${esc(d.entity)}</td><td class="mono">${def.recordLevel ? '<span class="muted">record</span>' : esc(d.field)}</td><td class="num">${SF.fmt(SF.defectCount(w, d, vols))}</td><td><span class="chip ${sv === 'High' ? 'coral' : sv === 'Medium' ? 'amber' : 'blue'}">${sv}</span></td><td class="mono small">${esc(def.check)}</td><td>${stt === 'off' ? '<span class="chip">Disabled</span>' : stt === 'error' ? '<span class="chip coral">Error</span>' : stt === 'warning' ? '<span class="chip amber">Warning</span>' : '<span class="chip green">Ready</span>'}</td></tr>`; }).join('')}</tbody></table></div>` : '<div class="muted small">Nothing configured — the dataset will be fully valid.</div>'}
  </section>`;
};
Object.assign(SF.act, {
  pickProfile: (el) => { const w = W(); SF.applyProfile(w, el.dataset.val); if (el.dataset.val === 'custom') w.scenario.profile = 'custom'; SF.runtime.preview = null; SF.touch(); SF.render(); },
  mixMode: (el) => { W().scenario.mixMode = el.dataset.val; SF.touch(); SF.render(); },
  setMix: (el) => { SF.setMix(W(), el.dataset.key, el.value); SF.runtime.preview = null; SF.touch(); SF.render(); },
  mixPreview: (el) => { const w = W(); const tmp = SF.clone(w.scenario.mix); const fake = { scenario: { mix: tmp, profile: 'x', autoAllocate: false } }; SF.setMix(fake, el.dataset.key, el.value); const bar = document.getElementById('qbar'); if (bar) [...bar.children].forEach((c, i) => { c.style.width = tmp[['valid', 'invalid', 'anomalous'][i]] + '%'; }); },
  setMixCount: (el) => { const w = W(); const vols = SF.resolveVolumes(w.schema, w.config); const total = Object.values(vols).reduce((a, b) => a + b, 0) || 1; SF.setMix(w, el.dataset.key, SF.round((Number(el.value) / total) * 100, 2)); SF.runtime.preview = null; SF.touch(); SF.render(); },
  toggleAutoAlloc: (el) => { const w = W(); w.scenario.autoAllocate = el.checked; if (el.checked) SF.autoAllocate(w); SF.touch(); SF.render(); },
  autoAllocateNow: () => { const w = W(); w.scenario.autoAllocate = true; SF.autoAllocate(w); SF.runtime.preview = null; SF.touch(); SF.render(); SF.toast('Defect counts re-allocated to the quality mix'); },
  manualCount: () => { W().scenario.autoAllocate = false; SF.runtime.preview = null; },
  catSearch: (el) => { SF.state.ui.catSearch = el.value; SF.renderRegion('catalog'); },
  toggleCat: (el) => { const o = SF.state.ui.openCats; o[el.dataset.val] = !o[el.dataset.val]; SF.renderRegion('catalog'); },
  addDefect: (el) => {
    const w = W(); const d = SF.makeDefect(w, el.dataset.val); const ent = d.entity; const n = SF.resolveVolumes(w.schema, w.config)[ent] || 0; const cls = SF.defectDef(d.type).cls;
    d.value = Math.max(1, Math.round((n * (cls === 'invalid' ? Math.max(1, w.scenario.mix.invalid) : cls === 'anomalous' ? Math.max(1, w.scenario.mix.anomalous) : 4)) / 100 / 2)); d.expanded = true;
    w.scenario.defects.forEach((x) => { x.expanded = false; }); w.scenario.defects.push(d);
    if (w.scenario.profile !== 'custom') w.scenario.profile = 'custom';
    if (w.scenario.autoAllocate !== false) SF.autoAllocate(w);
    SF.runtime.preview = null; SF.touch(); SF.render(); SF.toast(`${SF.defectDef(d.type).name} added`);
  },
  removeDefect: (el) => { const w = W(); w.scenario.defects = w.scenario.defects.filter((d) => d.id !== el.dataset.id); if (w.scenario.autoAllocate !== false) SF.autoAllocate(w); SF.runtime.preview = null; SF.touch(); SF.render(); },
  clearDefects: () => SF.confirm('Remove all defects?', 'The scenario will produce fully valid data until you add defects again.', 'Remove all', () => { W().scenario.defects = []; W().scenario.profile = 'custom'; SF.runtime.preview = null; SF.touch(); SF.render(); }, true),
  expandDefect: (el, e) => { if (e && e.target.closest('input,label,.switch')) return; const d = W().scenario.defects.find((x) => x.id === el.dataset.id); if (!d) return; const was = d.expanded; W().scenario.defects.forEach((x) => { x.expanded = false; }); d.expanded = !was || el.tagName === 'BUTTON'; SF.render(); },
  defectEntity: (el) => { const w = W(); const d = w.scenario.defects.find((x) => x.id === el.dataset.id); d.entity = el.value; const ent = SF.findEntity(w.schema, d.entity); const fs = SF.defectFields(d.type, ent, w.schema); if (!SF.defectDef(d.type).recordLevel) d.field = (fs[0] || {}).name || ''; d.condition = { field: '', op: '=', value: '' }; if (w.scenario.autoAllocate !== false) SF.autoAllocate(w); SF.runtime.preview = null; SF.touch(); SF.render(); },
  defectMode: (el) => { const w = W(); const d = w.scenario.defects.find((x) => x.id === el.dataset.id); const n = SF.resolveVolumes(w.schema, w.config)[d.entity] || 1; if (d.mode !== el.dataset.val) { d.value = el.dataset.val === 'percent' ? SF.round((d.value / n) * 100, 1) : Math.round((d.value * n) / 100); d.mode = el.dataset.val; } SF.touch(); SF.render(); },
  capDefect: (el) => { const w = W(); const d = w.scenario.defects.find((x) => x.id === el.dataset.id); const n = SF.resolveVolumes(w.schema, w.config)[d.entity] || 0; if (d.mode === 'percent') d.value = 100; else d.value = n; w.scenario.autoAllocate = false; SF.touch(); SF.render(); },
  fixDefectField: (el) => { const w = W(); const d = w.scenario.defects.find((x) => x.id === el.dataset.id); const ents = SF.defectEntities(d.type, w.schema); const e = ents.find((x) => x.name === d.entity) || ents[0]; if (!e) { SF.toast('No field in this schema supports that defect', 'error'); return; } d.entity = e.name; d.field = SF.defectFields(d.type, e, w.schema)[0].name; d.expanded = true; SF.touch(); SF.render(); },
  noPreserve: (el) => { const d = W().scenario.defects.find((x) => x.id === el.dataset.id); d.preserve = false; SF.touch(); SF.render(); },
  yesPreserve: (el) => { const d = W().scenario.defects.find((x) => x.id === el.dataset.id); d.preserve = true; SF.touch(); SF.render(); },
  allowOverlapEntity: (el) => { W().scenario.defects.forEach((d) => { if (d.entity === el.dataset.id) d.allowOverlap = true; }); SF.touch(); SF.render(); },
  noOverlapField: (el) => { W().scenario.defects.forEach((d) => { if (d.entity + '.' + d.field === el.dataset.id) d.allowOverlap = false; }); SF.touch(); SF.render(); },
  addRecommended: (el) => { const w = W(); const type = el.dataset.id === 'invalid' ? 'null_values' : 'value_outlier'; if (!SF.defectEntities(type, w.schema).length) { SF.toast('No suitable field for a recommended defect — add one from the catalogue', 'error'); return; } w.scenario.defects.push(SF.makeDefect(w, type)); w.scenario.autoAllocate = true; SF.autoAllocate(w); SF.touch(); SF.render(); },
});
