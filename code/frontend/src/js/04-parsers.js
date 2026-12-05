/* ==========================================================================
   SynthForge — schema importers → canonical metadata representation
   Every importer reports warnings and unsupported constructs instead of
   silently discarding information.
   ========================================================================== */
'use strict';

SF.toSnake = (s) => String(s).replace(/([a-z0-9])([A-Z])/g, '$1_$2').replace(/[\s\-]+/g, '_').replace(/[^\w]/g, '').toLowerCase();
SF.plural = (s) => (/(s|x|z|ch|sh)$/.test(s) ? s + 'es' : /[^aeiou]y$/.test(s) ? s.slice(0, -1) + 'ies' : s + 's');
SF.singular = (s) => (/ies$/.test(s) ? s.slice(0, -3) + 'y' : /(ses|xes|zes|ches|shes)$/.test(s) ? s.slice(0, -2) : /s$/.test(s) ? s.slice(0, -1) : s);

/* ---------- minimal YAML (subset used by OpenAPI documents) ---------- */
SF.parseYAML = (src) => {
  const lines = String(src).split(/\r?\n/)
    .map((raw) => { // strip comments outside quotes
      let out = '', q = null;
      for (let i = 0; i < raw.length; i++) { const c = raw[i]; if (q) { if (c === q) q = null; } else if (c === '"' || c === "'") q = c; else if (c === '#' && (i === 0 || /\s/.test(raw[i - 1]))) break; out += c; }
      return out.replace(/\s+$/, '');
    })
    .map((raw) => ({ ind: raw.match(/^ */)[0].length, t: raw.trim() }))
    .filter((l) => l.t && l.t !== '---' && l.t !== '...');
  let i = 0;
  const splitFlow = (s) => { const out = []; let depth = 0, cur = '', q = null; for (const c of s) { if (q) { cur += c; if (c === q) q = null; continue; } if (c === '"' || c === "'") { q = c; cur += c; continue; } if (c === '[' || c === '{') depth++; if (c === ']' || c === '}') depth--; if (c === ',' && depth === 0) { out.push(cur); cur = ''; } else cur += c; } if (cur.trim()) out.push(cur); return out; };
  const scalar = (s) => {
    s = s.trim();
    if (s === '' || s === '~' || s === 'null') return null;
    if (/^'.*'$/.test(s)) return s.slice(1, -1).replace(/''/g, "'");
    if (/^".*"$/.test(s)) { try { return JSON.parse(s); } catch (e) { return s.slice(1, -1); } }
    if (s[0] === '[') { const inner = s.slice(1, -1).trim(); return inner ? splitFlow(inner).map(scalar) : []; }
    if (s[0] === '{') { const inner = s.slice(1, -1).trim(); const o = {}; if (inner) splitFlow(inner).forEach((kv) => { const j = kv.indexOf(':'); o[kv.slice(0, j).trim().replace(/^["']|["']$/g, '')] = scalar(kv.slice(j + 1)); }); return o; }
    if (/^(true|false)$/i.test(s)) return s.toLowerCase() === 'true';
    if (/^-?\d+(\.\d+)?([eE][+-]?\d+)?$/.test(s)) return Number(s);
    return s;
  };
  const isItem = (l) => l.t === '-' || l.t.startsWith('- ');
  const parseBlock = () => (i >= lines.length ? null : isItem(lines[i]) ? parseList(lines[i].ind) : parseMap(lines[i].ind));
  const parseMap = (ind) => {
    const obj = {};
    while (i < lines.length && lines[i].ind === ind && !isItem(lines[i])) {
      const l = lines[i];
      const m = l.t.match(/^("[^"]*"|'[^']*'|[^:]+?)\s*:(?:\s+(.*))?$/);
      if (!m) throw new Error(`YAML: cannot read line “${l.t}”`);
      const key = m[1].replace(/^["']|["']$/g, ''); const rest = (m[2] || '').trim(); i++;
      if (rest === '|' || rest === '>' || rest === '|-' || rest === '>-') {
        const buf = []; while (i < lines.length && lines[i].ind > ind) buf.push(lines[i++].t); obj[key] = buf.join(rest[0] === '|' ? '\n' : ' ');
      } else if (rest === '') {
        obj[key] = i < lines.length && (lines[i].ind > ind || (lines[i].ind === ind && isItem(lines[i]))) ? parseBlock() : null;
      } else obj[key] = scalar(rest);
    }
    if (i < lines.length && lines[i].ind > ind) throw new Error(`YAML: unexpected indentation near “${lines[i].t}”`);
    return obj;
  };
  const parseList = (ind) => {
    const arr = [];
    while (i < lines.length && lines[i].ind === ind && isItem(lines[i])) {
      const rest = lines[i].t === '-' ? '' : lines[i].t.slice(2).trim();
      if (rest === '') { i++; arr.push(parseBlock()); }
      else if (/^[^'"[{][^:]*:(\s|$)/.test(rest)) { lines[i] = { ind: ind + 2, t: rest }; arr.push(parseMap(ind + 2)); }
      else { i++; arr.push(scalar(rest)); }
    }
    return arr;
  };
  return parseBlock();
};

/* ---------- normalisation & validation ---------- */
SF.normalizeSchema = (s) => {
  s.canonical_version = s.canonical_version || '1.0';
  s.entities = (s.entities || []).map((e) => ({
    id: e.id || SF.uid('e'), name: e.name, description: e.description || '',
    fields: (e.fields || []).map((f) => ({ ...SF.field(f.name, f.type || 'string', {}), ...f, id: f.id || SF.uid('f'), enum: f.enum || [] })),
  }));
  s.relationships = (s.relationships || []).map((r) => ({ id: r.id || SF.uid('rel'), cardinality: '1:N', optional: false, ...r }));
  s.rules = (s.rules || []).map((r) => ({ id: r.id || SF.uid('rule'), enabled: true, ...r }));
  s.warnings = s.warnings || []; s.unsupported = s.unsupported || [];
  return s;
};

SF.validateSchema = (s) => {
  const issues = [];
  const names = new Set();
  s.entities.forEach((e) => {
    if (names.has(e.name)) issues.push({ level: 'error', msg: `Entity “${e.name}” is defined twice.` });
    names.add(e.name);
    if (!e.fields.length) issues.push({ level: 'error', msg: `Entity “${e.name}” has no fields.` });
    if (!e.fields.some((f) => f.pk)) issues.push({ level: 'warning', msg: `Entity “${e.name}” has no primary key — uniqueness checks will be limited.` });
    const fn = new Set();
    e.fields.forEach((f) => {
      if (fn.has(f.name)) issues.push({ level: 'error', msg: `Field “${e.name}.${f.name}” is duplicated.` });
      fn.add(f.name);
      if (f.type === 'enum' && !(f.enum && f.enum.length)) issues.push({ level: 'error', msg: `Enum field “${e.name}.${f.name}” has no allowed values.` });
      if (f.min != null && f.max != null && Number(f.min) > Number(f.max)) issues.push({ level: 'error', msg: `“${e.name}.${f.name}” has min greater than max.` });
      if (f.minLength != null && f.maxLength != null && Number(f.minLength) > Number(f.maxLength)) issues.push({ level: 'error', msg: `“${e.name}.${f.name}” has minLength greater than maxLength.` });
      if (f.pattern) { try { new RegExp(f.pattern); } catch (err) { issues.push({ level: 'error', msg: `“${e.name}.${f.name}” has an invalid regex pattern.` }); } }
    });
  });
  s.relationships.forEach((r) => {
    const p = SF.findEntity(s, r.parent), c = SF.findEntity(s, r.child);
    if (!p || !c) issues.push({ level: 'error', msg: `Relationship ${r.parent}.${r.parentField} → ${r.child}.${r.childField} references a missing entity.` });
    else if (!SF.findField(p, r.parentField) || !SF.findField(c, r.childField)) issues.push({ level: 'error', msg: `Relationship ${r.parent}.${r.parentField} → ${r.child}.${r.childField} references a missing field.` });
  });
  (s.rules || []).forEach((r) => { const err = SF.ruleError(s, r); if (err) issues.push({ level: 'warning', msg: `Rule on ${r.entity}: ${err}` }); });
  return issues;
};

/* ---------- JSON Schema / OpenAPI ---------- */
const mapJsonType = (p) => {
  let t = p.type, nullable = false;
  if (Array.isArray(t)) { nullable = t.includes('null'); t = t.find((x) => x !== 'null'); }
  if (p.nullable) nullable = true;
  if (p.enum) return { type: 'enum', nullable };
  if (t === 'integer') return { type: 'integer', nullable };
  if (t === 'number') return { type: 'decimal', nullable };
  if (t === 'boolean') return { type: 'boolean', nullable };
  if (t === 'string') {
    if (p.format === 'date-time') return { type: 'datetime', nullable };
    if (p.format === 'date') return { type: 'date', nullable };
    if (p.format === 'uuid') return { type: 'uuid', nullable };
    return { type: 'string', nullable };
  }
  return { type: t || null, nullable };
};

SF.fromJSONSchemaDefs = (defs, refPrefix, ctx) => {
  const { warnings, unsupported } = ctx;
  const entities = []; const pending = []; const nameMap = {};
  Object.keys(defs).forEach((k) => { nameMap[k] = SF.plural(SF.toSnake(k)); });
  for (const [defName, def] of Object.entries(defs)) {
    if (!def || (def.type !== 'object' && !def.properties)) { unsupported.push({ where: defName, construct: def && def.type ? `non-object definition (${def.type})` : 'non-object definition', action: 'Ignored. Inline it into an object or model it as a field.' }); continue; }
    const ename = nameMap[defName];
    const req = new Set(def.required || []);
    const fields = [];
    for (const [pname, p0] of Object.entries(def.properties || {})) {
      const p = p0 || {};
      const where = `${ename}.${pname}`;
      if (p.$ref) {
        const target = p.$ref.replace(refPrefix, '');
        if (!defs[target]) { unsupported.push({ where, construct: `external $ref ${p.$ref}`, action: 'Not resolved. Import the referenced document or add the entity manually.' }); continue; }
        const fname = /_id$/.test(pname) ? pname : pname + '_id';
        fields.push(SF.field(fname, 'string', { required: req.has(pname), description: `Reference to ${nameMap[target]}` }));
        pending.push({ parent: nameMap[target], child: ename, childField: fname, optional: !req.has(pname) });
        warnings.push({ where, msg: `Nested object $ref converted to foreign key “${fname}” → ${nameMap[target]}.` });
        continue;
      }
      if (p.type === 'array') {
        if (p.items && p.items.$ref && defs[p.items.$ref.replace(refPrefix, '')]) {
          const target = p.items.$ref.replace(refPrefix, '');
          pending.push({ parent: ename, child: nameMap[target], childField: SF.singular(ename) + '_id', addChildField: true, optional: false });
          warnings.push({ where, msg: `Array of ${target} converted to a one-to-many relationship (${nameMap[target]}.${SF.singular(ename)}_id).` });
        } else unsupported.push({ where, construct: 'array of scalars', action: 'Not generated. Model as a child entity or a delimited string field.' });
        continue;
      }
      if (p.oneOf || p.anyOf || p.allOf) { unsupported.push({ where, construct: p.oneOf ? 'oneOf' : p.anyOf ? 'anyOf' : 'allOf', action: 'Polymorphic composition is not supported. Choose a concrete type for this field.' }); continue; }
      if (p.type === 'object') { unsupported.push({ where, construct: 'inline nested object', action: 'Not generated. Promote it to its own definition so it becomes an entity.' }); continue; }
      const m = mapJsonType(p);
      if (!m.type) { unsupported.push({ where, construct: 'property without a type', action: 'Set a data type in the Schema Designer.' }); continue; }
      const f = SF.field(pname, m.type, {
        required: req.has(pname), nullable: m.nullable || !req.has(pname), enum: p.enum ? p.enum.map(String) : [],
        min: p.minimum ?? (p.exclusiveMinimum != null ? p.exclusiveMinimum : null), max: p.maximum ?? (p.exclusiveMaximum != null ? p.exclusiveMaximum : null),
        minLength: p.minLength ?? null, maxLength: p.maxLength ?? null, pattern: p.pattern ?? null, default: p.default ?? null, description: p.description || '',
        semantic: p.format === 'email' ? 'person.email' : undefined,
      });
      if (p.exclusiveMinimum != null || p.exclusiveMaximum != null) warnings.push({ where, msg: 'Exclusive bounds approximated as inclusive bounds.' });
      if (p['x-references']) { const [pe, pf] = String(p['x-references']).split('.'); pending.push({ parent: nameMap[pe] || SF.toSnake(pe), parentField: pf, child: ename, childField: pname, optional: !req.has(pname) }); }
      if (p.format && !['email', 'date-time', 'date', 'uuid'].includes(p.format)) warnings.push({ where, msg: `Format “${p.format}” is not enforced; treated as plain ${m.type}.` });
      fields.push(f);
    }
    const singularId = SF.singular(ename) + '_id';
    let pk = fields.find((f) => f.name === 'id') || fields.find((f) => f.name === singularId) || fields.find((f) => f.name === SF.toSnake(defName) + '_id');
    if (!pk && fields.length) { pk = fields[0]; warnings.push({ where: ename, msg: `No obvious primary key — “${pk.name}” was assumed. Review in the Schema Designer.` }); }
    if (pk) { pk.pk = true; pk.unique = true; pk.required = true; pk.nullable = false; }
    entities.push(SF.entity(ename, fields, { description: def.description || '' }));
  }
  const relationships = [];
  pending.forEach((p) => {
    const parent = entities.find((e) => e.name === p.parent); const child = entities.find((e) => e.name === p.child);
    if (!parent || !child) { unsupported.push({ where: `${p.child}.${p.childField}`, construct: `reference to unknown entity ${p.parent}`, action: 'Relationship skipped.' }); return; }
    const pf = p.parentField || SF.pkOf(parent);
    if (p.addChildField && !SF.findField(child, p.childField)) { const pkF = SF.findField(parent, pf); child.fields.push(SF.field(p.childField, pkF ? pkF.type : 'string', { required: true })); }
    const cf = SF.findField(child, p.childField); const pkF = SF.findField(parent, pf);
    if (cf && pkF && cf.type !== pkF.type) cf.type = pkF.type;
    relationships.push({ parent: parent.name, parentField: pf, child: child.name, childField: p.childField, cardinality: '1:N', optional: !!p.optional });
  });
  return { entities, relationships };
};

SF.parseJSONSchema = (text, ctx) => {
  let doc; try { doc = JSON.parse(text); } catch (e) { throw new Error('The file is not valid JSON: ' + e.message); }
  let defs = doc.$defs || doc.definitions || {};
  if (!Object.keys(defs).length && doc.properties) defs = { [doc.title || 'Record']: doc };
  else if (doc.properties) {
    const roots = Object.entries(doc.properties).filter(([, p]) => !(p.$ref || (p.items && p.items.$ref)));
    if (roots.length) ctx.unsupported.push({ where: 'root', construct: `${roots.length} root-level scalar properties`, action: 'Root properties that are not entity references were ignored.' });
  }
  if (!Object.keys(defs).length) throw new Error('No object definitions found. Expected $defs, definitions or root properties.');
  const prefix = doc.$defs ? '#/$defs/' : '#/definitions/';
  return { name: doc.title || 'Imported JSON Schema', ...SF.fromJSONSchemaDefs(defs, prefix, ctx) };
};

SF.parseOpenAPI = (text, name, ctx) => {
  let doc;
  const t = text.trim();
  if (t.startsWith('{')) { try { doc = JSON.parse(t); } catch (e) { throw new Error('Invalid JSON: ' + e.message); } }
  else { try { doc = SF.parseYAML(t); } catch (e) { throw new Error(e.message + '. Complex YAML (anchors, multi-documents) is not supported — try exporting the spec as JSON.'); } }
  if (!doc || typeof doc !== 'object') throw new Error('Could not read the OpenAPI document.');
  const v3 = doc.components && doc.components.schemas;
  const defs = v3 || doc.definitions;
  if (!defs) throw new Error('No component schemas found (components.schemas or definitions).');
  if (doc.paths && Object.keys(doc.paths).length) ctx.warnings.push({ where: 'paths', msg: `${Object.keys(doc.paths).length} API paths found. Only component schemas become entities.` });
  const out = SF.fromJSONSchemaDefs(defs, v3 ? '#/components/schemas/' : '#/definitions/', ctx);
  return { name: (doc.info && doc.info.title) || name || 'Imported OpenAPI', ...out };
};

/* ---------- SQL DDL ---------- */
SF.parseSQL = (text, ctx) => {
  const { warnings, unsupported } = ctx;
  const clean = text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/--[^\n]*/g, '');
  const stmts = clean.split(';').map((s) => s.trim()).filter(Boolean);
  const entities = []; const relationships = []; const rules = []; const pendingFk = [];
  const unq = (s) => s.replace(/^[`"[]|[`"\]]$/g, '').split('.').pop();
  const splitTop = (s) => { const out = []; let d = 0, cur = ''; for (const c of s) { if (c === '(') d++; if (c === ')') d--; if (c === ',' && d === 0) { out.push(cur.trim()); cur = ''; } else cur += c; } if (cur.trim()) out.push(cur.trim()); return out; };
  const mapType = (raw, arg) => {
    const t = raw.toLowerCase();
    if (/^(int|integer|bigint|smallint|tinyint|serial|bigserial|mediumint)$/.test(t)) return { type: 'integer' };
    if (/^(decimal|numeric|float|real|double|money|number)/.test(t)) return { type: 'decimal' };
    if (/^(varchar|character varying|nvarchar|char|nchar|text|string|varchar2|clob)/.test(t)) return { type: 'string', maxLength: arg && /^\d+$/.test(arg.trim()) ? Number(arg) : null };
    if (/^(timestamp|datetime|timestamptz|datetime2)/.test(t)) return { type: 'datetime' };
    if (t === 'date') return { type: 'date' };
    if (/^(bool|boolean|bit)$/.test(t)) return { type: 'boolean' };
    if (/^(uuid|uniqueidentifier)$/.test(t)) return { type: 'uuid' };
    return null;
  };
  const applyCheck = (ent, expr, where) => {
    let e = expr.trim(); if (e.startsWith('(') && e.endsWith(')')) e = e.slice(1, -1).trim();
    let m;
    if ((m = e.match(/^(\w+)\s+between\s+(-?[\d.]+)\s+and\s+(-?[\d.]+)$/i))) { const f = SF.findField(ent, m[1]); if (f) { f.min = Number(m[2]); f.max = Number(m[3]); return true; } }
    if ((m = e.match(/^(\w+)\s*(>=|>|<=|<)\s*(-?[\d.]+)$/))) {
      const f = SF.findField(ent, m[1]); if (f) { const v = Number(m[3]);
        if (m[2] === '>=') f.min = v; else if (m[2] === '>') f.min = f.type === 'integer' ? v + 1 : v; else if (m[2] === '<=') f.max = v; else f.max = f.type === 'integer' ? v - 1 : v;
        if (m[2] === '>' && f.type !== 'integer') warnings.push({ where, msg: `Exclusive bound “${e}” approximated as inclusive.` }); return true; }
    }
    if ((m = e.match(/^(\w+)\s+in\s*\((.+)\)$/i))) { const f = SF.findField(ent, m[1]); if (f) { f.type = 'enum'; f.enum = m[2].split(',').map((x) => x.trim().replace(/^'|'$/g, '')); f.maxLength = null; return true; } }
    if ((m = e.match(/^(?:length|char_length|len)\s*\(\s*(\w+)\s*\)\s*(<=|<)\s*(\d+)$/i))) { const f = SF.findField(ent, m[1]); if (f) { f.maxLength = Number(m[3]) - (m[2] === '<' ? 1 : 0); return true; } }
    if ((m = e.match(/^(\w+)\s*=\s*([\w\s*+\-/().]+)$/)) && SF.findField(ent, m[1])) {
      const exprR = m[2].trim();
      const ids = exprR.match(/[a-z_]\w*/gi) || [];
      if (ids.every((id) => SF.findField(ent, id) || /^(round|abs)$/i.test(id))) { rules.push({ type: 'derived', entity: ent.name, target: m[1], expression: exprR, description: 'Imported from CHECK constraint' }); return true; }
    }
    unsupported.push({ where, construct: `CHECK (${e})`, action: 'Not translated. Recreate it as a custom rule in the Business Rule Builder if it matters.' });
    return false;
  };
  for (const st of stmts) {
    const m = st.match(/^create\s+(?:temporary\s+|temp\s+)?table\s+(?:if\s+not\s+exists\s+)?([`"[\]\w.]+)\s*\(([\s\S]*)\)\s*[^)]*$/i);
    if (!m) {
      const head = st.split(/\s+/).slice(0, 3).join(' ');
      if (/^create\s+(unique\s+)?index/i.test(st)) warnings.push({ where: head, msg: 'Index definitions do not affect generated data and were skipped.' });
      else if (/^alter\s+table/i.test(st)) unsupported.push({ where: head, construct: 'ALTER TABLE', action: 'Not applied. Merge the change into the CREATE TABLE statement.' });
      else unsupported.push({ where: head, construct: head.toUpperCase(), action: 'Statement type not supported; skipped.' });
      continue;
    }
    const ename = SF.toSnake(unq(m[1]));
    const ent = SF.entity(ename, []);
    const tableChecks = [];
    for (const part0 of splitTop(m[2])) {
      let part = part0.replace(/^constraint\s+\w+\s+/i, '');
      let mm;
      if ((mm = part.match(/^primary\s+key\s*\(([^)]+)\)/i))) { const cols = mm[1].split(',').map((c) => unq(c.trim())); if (cols.length > 1) unsupported.push({ where: ename, construct: `composite primary key (${cols.join(', ')})`, action: `“${cols[0]}” used as the key; uniqueness of the combination is not enforced.` }); const f = SF.findField(ent, cols[0]); if (f) { f.pk = true; f.unique = true; f.required = true; f.nullable = false; } continue; }
      if ((mm = part.match(/^foreign\s+key\s*\(([^)]+)\)\s*references\s+([`"\w.]+)\s*\(([^)]+)\)/i))) { pendingFk.push({ child: ename, childField: unq(mm[1].trim()), parent: SF.toSnake(unq(mm[2])), parentField: unq(mm[3].trim()) }); continue; }
      if ((mm = part.match(/^unique\s*\(([^)]+)\)/i))) { const cols = mm[1].split(',').map((c) => unq(c.trim())); if (cols.length === 1) { const f = SF.findField(ent, cols[0]); if (f) f.unique = true; } else unsupported.push({ where: ename, construct: `composite UNIQUE (${cols.join(', ')})`, action: 'Not enforced during generation.' }); continue; }
      if ((mm = part.match(/^check\s*\(([\s\S]+)\)$/i))) { tableChecks.push(mm[1]); continue; }
      const cm = part.match(/^([`"[\]\w]+)\s+([a-z]+(?:\s+varying)?)\s*(?:\(([^)]*)\))?(.*)$/i);
      if (!cm) { unsupported.push({ where: ename, construct: part.slice(0, 60), action: 'Could not parse this column definition.' }); continue; }
      const cname = unq(cm[1]); const rest = cm[4] || '';
      const tm = mapType(cm[2], cm[3]);
      const where = `${ename}.${cname}`;
      if (!tm) { unsupported.push({ where, construct: `type ${cm[2].toUpperCase()}`, action: 'Mapped to string. Review the data type.' }); }
      const f = SF.field(cname, tm ? tm.type : 'string', { maxLength: tm && tm.maxLength ? tm.maxLength : null });
      if (/not\s+null/i.test(rest)) { f.required = true; f.nullable = false; }
      if (/primary\s+key/i.test(rest)) { f.pk = true; f.unique = true; f.required = true; f.nullable = false; }
      if (/\bunique\b/i.test(rest)) f.unique = true;
      const dm = rest.match(/default\s+('[^']*'|[\w.\-]+(?:\(\))?)/i); if (dm) f.default = dm[1].replace(/^'|'$/g, '');
      const rm = rest.match(/references\s+([`"\w.]+)\s*\(([^)]+)\)/i); if (rm) pendingFk.push({ child: ename, childField: cname, parent: SF.toSnake(unq(rm[1])), parentField: unq(rm[2].trim()) });
      ent.fields.push(f);
      const ck = rest.match(/check\s*\(([\s\S]+)\)/i); if (ck) applyCheck(ent, ck[1], where);
      if (tm && tm.type === 'decimal' && cm[3]) warnings.push({ where, msg: `Precision (${cm[3]}) noted; generated decimals use 2 places.` });
    }
    tableChecks.forEach((c) => applyCheck(ent, c, ename));
    if (!ent.fields.some((f) => f.pk)) warnings.push({ where: ename, msg: 'No PRIMARY KEY declared.' });
    entities.push(ent);
  }
  if (!entities.length) throw new Error('No CREATE TABLE statements were found.');
  pendingFk.forEach((p) => {
    if (!entities.some((e) => e.name === p.parent)) { unsupported.push({ where: `${p.child}.${p.childField}`, construct: `REFERENCES ${p.parent}`, action: 'Referenced table not in this file; relationship skipped.' }); return; }
    relationships.push({ ...p, cardinality: '1:N', optional: !(SF.findField(SF.findEntity({ entities }, p.child), p.childField) || {}).required });
  });
  return { name: 'Imported SQL schema', entities, relationships, rules };
};

/* ---------- CSV + data dictionary ---------- */
SF.parseCSVDict = (tplText, tplName, dictText, ctx) => {
  const { warnings, unsupported } = ctx;
  if (!tplText) throw new Error('Upload the CSV data template (the file with column headers).');
  if (!dictText) throw new Error('Upload the data dictionary CSV (one row per field describing its type and rules).');
  const tpl = SF.parseCSV(tplText); const dict = SF.parseCSV(dictText);
  if (!tpl.length) throw new Error('The data template is empty.');
  if (dict.length < 2) throw new Error('The data dictionary has no field rows.');
  const header = tpl[0].map((h) => h.trim());
  const sample = tpl[1] || [];
  const dh = dict[0].map((h) => h.trim().toLowerCase());
  const col = (...names) => dh.findIndex((h) => names.includes(h));
  const ix = { name: col('field_name', 'field', 'name', 'column'), type: col('data_type', 'type', 'datatype'), req: col('required', 'nullable_flag', 'mandatory'), uniq: col('unique'), min: col('min', 'minimum'), max: col('max', 'maximum'),
    maxLen: col('max_length', 'maxlength', 'length'), values: col('allowed_values', 'enum', 'values'), pattern: col('pattern', 'regex'), desc: col('description', 'desc'), ref: col('references', 'foreign_key', 'fk') };
  if (ix.name < 0 || ix.type < 0) throw new Error('The dictionary needs at least “field_name” and “data_type” columns.');
  const yes = (v) => /^(y|yes|true|1|required)$/i.test(String(v || '').trim());
  const ename = SF.toSnake((tplName || 'records').replace(/\.[^.]+$/, '').replace(/_?template$/i, '')) || 'records';
  const ent = SF.entity(ename, []);
  const byName = {};
  dict.slice(1).forEach((row) => {
    const name = (row[ix.name] || '').trim(); if (!name) return;
    let type = (row[ix.type] || 'string').trim().toLowerCase();
    const alias = { int: 'integer', number: 'decimal', float: 'decimal', double: 'decimal', numeric: 'decimal', text: 'string', varchar: 'string', bool: 'boolean', timestamp: 'datetime' };
    type = alias[type] || type;
    if (!SF.TYPES.includes(type)) { unsupported.push({ where: `${ename}.${name}`, construct: `type “${row[ix.type]}”`, action: 'Mapped to string.' }); type = 'string'; }
    const vals = ix.values >= 0 && row[ix.values] ? row[ix.values].split(/[|;]/).map((x) => x.trim()).filter(Boolean) : [];
    if (vals.length && type === 'string') type = 'enum';
    const num = (k) => (ix[k] >= 0 && row[ix[k]] !== undefined && String(row[ix[k]]).trim() !== '' ? Number(row[ix[k]]) : null);
    const f = SF.field(name, type, { required: ix.req >= 0 ? yes(row[ix.req]) : false, unique: ix.uniq >= 0 ? yes(row[ix.uniq]) : false, min: num('min'), max: num('max'), maxLength: num('maxLen'),
      enum: vals, pattern: ix.pattern >= 0 && row[ix.pattern] ? row[ix.pattern].trim() : null, description: ix.desc >= 0 ? row[ix.desc] || '' : '' });
    if (ix.ref >= 0 && row[ix.ref]) unsupported.push({ where: `${ename}.${name}`, construct: `reference ${row[ix.ref]}`, action: 'A single CSV describes one entity; add the parent entity manually to keep this relationship.' });
    byName[name] = f;
  });
  header.forEach((h, k) => {
    if (byName[h]) { ent.fields.push(byName[h]); return; }
    const v = (sample[k] || '').trim();
    const type = /^-?\d+$/.test(v) ? 'integer' : /^-?\d+\.\d+$/.test(v) ? 'decimal' : /^\d{4}-\d{2}-\d{2}$/.test(v) ? 'date' : /^\d{4}-\d{2}-\d{2}T/.test(v) ? 'datetime' : /^(true|false)$/i.test(v) ? 'boolean' : 'string';
    ent.fields.push(SF.field(h, type, {}));
    warnings.push({ where: `${ename}.${h}`, msg: `Column is in the template but not the dictionary — type “${type}” was inferred from the sample row.` });
  });
  Object.keys(byName).forEach((n) => { if (!header.includes(n)) { ent.fields.push(byName[n]); warnings.push({ where: `${ename}.${n}`, msg: 'Described in the dictionary but missing from the template header — included anyway.' }); } });
  let pk = ent.fields.find((f) => f.unique && f.required) || ent.fields.find((f) => /_id$|^id$/.test(f.name));
  if (pk) { pk.pk = true; pk.unique = true; pk.required = true; pk.nullable = false; if (pk.pattern && /\\d\{(\d+)\}/.test(pk.pattern)) pk.genPattern = SF.regexToTemplate(pk.pattern); }
  else warnings.push({ where: ename, msg: 'No primary key could be identified.' });
  return { name: SF.cap(ename.replace(/_/g, ' ')), entities: [ent], relationships: [], rules: [] };
};

/* ---------- canonical JSON ---------- */
SF.parseCanonical = (text) => {
  let doc; try { doc = JSON.parse(text); } catch (e) { throw new Error('Invalid JSON: ' + e.message); }
  if (!doc.entities || !Array.isArray(doc.entities)) throw new Error('A canonical schema needs an “entities” array.');
  return { name: doc.name || 'Canonical schema', entities: doc.entities, relationships: doc.relationships || [], rules: doc.rules || [], keep: doc };
};

/** Best-effort conversion of simple regexes (^SKU-\d{5}$) into generation templates (SKU-#####). */
SF.regexToTemplate = (re) => {
  if (!re) return null;
  let s = re.replace(/^\^/, '').replace(/\$$/, '');
  s = s.replace(/\\d\{(\d+)\}|\[0-9\]\{(\d+)\}/g, (m, a, b) => '#'.repeat(Number(a || b)))
    .replace(/\[A-Z\]\{(\d+)\}/g, (m, a) => '?'.repeat(Number(a))).replace(/\[a-z\]\{(\d+)\}/g, (m, a) => '~'.repeat(Number(a)))
    .replace(/\\d/g, '#').replace(/\[0-9\]/g, '#').replace(/\[A-Z\]/g, '?').replace(/\\-/g, '-').replace(/\\\./g, '.');
  return /[\\[\](){}*+|]/.test(s) ? null : s;
};

/** Import driver: returns canonical schema + stats + warnings + unsupported list. */
SF.importSchema = ({ format, text, name, dictText }) => {
  const ctx = { warnings: [], unsupported: [] };
  let out;
  if (format === 'json_schema') out = SF.parseJSONSchema(text, ctx);
  else if (format === 'openapi') out = SF.parseOpenAPI(text, name, ctx);
  else if (format === 'sql') out = SF.parseSQL(text, ctx);
  else if (format === 'csv_dict') out = SF.parseCSVDict(text, name, dictText, ctx);
  else if (format === 'canonical') out = SF.parseCanonical(text);
  else throw new Error('Unknown format');
  const base = out.keep ? out.keep : { name: out.name, entities: out.entities, relationships: out.relationships, rules: out.rules };
  const schema = SF.normalizeSchema({ ...base, canonical_version: '1.0', source_format: format, created_at: new Date().toISOString() });
  // generation templates for simple patterns
  schema.entities.forEach((e) => e.fields.forEach((f) => { if (f.pattern && !f.genPattern) f.genPattern = SF.regexToTemplate(f.pattern); if (f.pattern && !f.genPattern && f.semantic !== 'person.email' && !f.pattern.includes('@')) ctx.warnings.push({ where: `${e.name}.${f.name}`, msg: 'Regex is too complex to generate from automatically — set a pattern template in Generation Configuration.' }); }));
  schema.warnings = ctx.warnings; schema.unsupported = ctx.unsupported;
  const issues = SF.validateSchema(schema);
  return { schema, stats: SF.schemaStats(schema), warnings: ctx.warnings, unsupported: ctx.unsupported, issues };
};

SF.EXAMPLE_FILES.canonical.text = (() => { const s = SF.SAMPLES.shipment(); const strip = (o) => JSON.parse(JSON.stringify(o, (k, v) => (k === 'id' ? undefined : v))); return JSON.stringify(strip({ name: s.name, canonical_version: '1.0', entities: s.entities, relationships: s.relationships, rules: s.rules }), null, 2); })();
