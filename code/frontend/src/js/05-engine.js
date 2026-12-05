/* ==========================================================================
   SynthForge — client-side generation engine
   Deterministic generation (seeded) → business rules → scenario injection
   (with anomaly ledger) → independent validation of the produced data.
   Everything here actually runs on the data; nothing is faked.
   ========================================================================== */
'use strict';

const POOLS = {
  'en-US': { first: ['James', 'Olivia', 'Liam', 'Emma', 'Noah', 'Ava', 'Ethan', 'Sophia', 'Mason', 'Isabella', 'Lucas', 'Mia', 'Logan', 'Amelia', 'Elijah', 'Harper', 'Aiden', 'Evelyn', 'Carter', 'Abigail', 'Daniel', 'Emily', 'Henry', 'Ella', 'Jack', 'Grace', 'Samuel', 'Chloe', 'David', 'Zoe'],
    last: ['Smith', 'Johnson', 'Williams', 'Brown', 'Jones', 'Garcia', 'Miller', 'Davis', 'Rodriguez', 'Martinez', 'Hernandez', 'Lopez', 'Wilson', 'Anderson', 'Thomas', 'Taylor', 'Moore', 'Jackson', 'Martin', 'Lee', 'Thompson', 'White', 'Harris', 'Clark', 'Lewis', 'Walker', 'Young', 'Allen', 'King', 'Wright'],
    city: ['New York', 'Charlotte', 'San Francisco', 'Chicago', 'Austin', 'Seattle', 'Denver', 'Boston', 'Atlanta', 'Phoenix', 'Minneapolis', 'Des Moines', 'Dallas', 'Portland'], phone: '+1-###-###-####', postal: '#####', country: 'US' },
  'en-IN': { first: ['Aarav', 'Ananya', 'Vihaan', 'Diya', 'Arjun', 'Isha', 'Rohan', 'Kavya', 'Aditya', 'Meera', 'Kabir', 'Saanvi', 'Reyansh', 'Aditi', 'Krishna', 'Priya', 'Ishaan', 'Riya', 'Vivaan', 'Nisha'],
    last: ['Sharma', 'Patel', 'Iyer', 'Reddy', 'Nair', 'Gupta', 'Mehta', 'Shah', 'Rao', 'Desai', 'Kulkarni', 'Joshi', 'Menon', 'Bose', 'Chopra', 'Malhotra', 'Agarwal', 'Pillai', 'Verma', 'Kapoor'],
    city: ['Mumbai', 'Bengaluru', 'Hyderabad', 'Chennai', 'Pune', 'Ahmedabad', 'Kolkata', 'Jaipur', 'Delhi', 'Kochi', 'Indore', 'Surat'], phone: '+91-9#########', postal: '######', country: 'IN' },
  'en-GB': { first: ['Oliver', 'Amelia', 'George', 'Isla', 'Harry', 'Ava', 'Jack', 'Freya', 'Charlie', 'Lily', 'Thomas', 'Poppy', 'Alfie', 'Ella', 'Oscar', 'Sophie'],
    last: ['Smith', 'Jones', 'Taylor', 'Brown', 'Williams', 'Wilson', 'Evans', 'Thomas', 'Roberts', 'Walker', 'Wright', 'Hughes', 'Edwards', 'Green', 'Hall', 'Wood'],
    city: ['London', 'Manchester', 'Leeds', 'Bristol', 'Glasgow', 'Edinburgh', 'Cardiff', 'Liverpool', 'Birmingham', 'Belfast'], phone: '+44-7###-######', postal: '??# #??', country: 'GB' },
  'de-DE': { first: ['Lukas', 'Mia', 'Leon', 'Emma', 'Finn', 'Hannah', 'Jonas', 'Lea', 'Paul', 'Lina', 'Felix', 'Marie', 'Noah', 'Sophie'],
    last: ['Müller', 'Schmidt', 'Schneider', 'Fischer', 'Weber', 'Meyer', 'Wagner', 'Becker', 'Schulz', 'Hoffmann', 'Koch', 'Richter'],
    city: ['Berlin', 'Hamburg', 'München', 'Köln', 'Frankfurt', 'Stuttgart', 'Düsseldorf', 'Leipzig', 'Dresden'], phone: '+49-15#-#######', postal: '#####', country: 'DE' },
};
const STREETS = ['Main St', 'Oak Avenue', 'Maple Drive', 'Park Road', 'Cedar Lane', 'Lake View', 'Hill Street', 'Station Road', 'Market Street', 'River Walk', 'MG Road', 'Church Lane'];
const DOMAINS = ['example.com', 'mail.example.org', 'inbox.test', 'corp.example.net'];
const PRODUCTS = ['Wireless Mouse', 'Mechanical Keyboard', 'USB-C Hub', 'Noise Cancelling Headphones', '27" Monitor', 'Laptop Stand', 'HD Webcam', 'LED Desk Lamp', 'Ergonomic Chair', 'Phone Case', 'Smart Watch', 'Bluetooth Speaker', 'Portable SSD 1TB', 'Steel Water Bottle', 'Running Shoes', 'Yoga Mat', 'Coffee Grinder', 'Air Fryer', 'Travel Backpack', 'Fitness Band'];
const MERCHANTS = ['Grocery', 'Fuel', 'Dining', 'Travel', 'Utilities', 'Electronics', 'Pharmacy', 'Apparel', 'Entertainment', 'Insurance'];
const WORDS = ['priority', 'standard', 'review', 'batch', 'internal', 'legacy', 'verified', 'seasonal', 'regional', 'express', 'bulk', 'pilot'];
const DAY = 86400000;
const SEM_RANGE = { 'person.age': [18, 90], 'commerce.quantity': [1, 10], 'commerce.unit_price': [1, 2500], 'finance.currency_amount': [1, 10000], 'logistics.weight_kg': [0.1, 500], 'sequence.number': [1, 20] };

/* ---------- helpers ---------- */
SF.isoDT = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');
SF.isoD = (ms) => new Date(ms).toISOString().slice(0, 10);
const uuid = (r) => { const h = () => Math.floor(r() * 16).toString(16); let s = ''; for (let i = 0; i < 32; i++) s += i === 12 ? '4' : i === 16 ? '89ab'[Math.floor(r() * 4)] : h(); return `${s.slice(0, 8)}-${s.slice(8, 12)}-${s.slice(12, 16)}-${s.slice(16, 20)}-${s.slice(20)}`; };
const fillPattern = (r, pat) => String(pat).replace(/[#?~*]/g, (c) => c === '#' ? String(Math.floor(r() * 10)) : c === '?' ? String.fromCharCode(65 + Math.floor(r() * 26)) : c === '~' ? String.fromCharCode(97 + Math.floor(r() * 26)) : 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'[Math.floor(r() * 32)]);
const fillPatternSeq = (pat, n) => { const slots = (pat.match(/#/g) || []).length; if (!slots) return pat + '-' + n; const digits = String(n).padStart(slots, '0').slice(-slots); let k = 0; return pat.replace(/#/g, () => digits[k++]); };
const toMs = (v) => { if (v == null) return NaN; const t = Date.parse(v); return t; };
const isDateStr = (v, withTime) => {
  if (typeof v !== 'string') return false;
  const m = withTime ? v.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d+)?(Z|[+-]\d{2}:?\d{2})$/) : v.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return false;
  const y = +m[1], mo = +m[2], d = +m[3];
  if (mo < 1 || mo > 12 || d < 1 || d > new Date(Date.UTC(y, mo, 0)).getUTCDate()) return false;
  if (withTime && (+m[4] > 23 || +m[5] > 59 || +m[6] > 59)) return false;
  return true;
};
SF.isDateStr = isDateStr;

/* ---------- topology & volumes ---------- */
SF.topoOrder = (schema) => {
  const names = schema.entities.map((e) => e.name);
  const deps = {}; names.forEach((n) => (deps[n] = new Set()));
  (schema.relationships || []).forEach((r) => { if (r.parent !== r.child && deps[r.child] && names.includes(r.parent)) deps[r.child].add(r.parent); });
  const out = []; const seen = new Set(); const visiting = new Set();
  const visit = (n) => { if (seen.has(n)) return; if (visiting.has(n)) return; visiting.add(n); deps[n].forEach(visit); visiting.delete(n); seen.add(n); out.push(n); };
  names.forEach(visit);
  return out;
};
SF.parentRel = (schema, ent) => (schema.relationships || []).find((r) => r.child === ent && r.parent !== ent);
SF.defaultVolumes = (schema, base = 1000) => {
  const v = {};
  SF.topoOrder(schema).forEach((n) => {
    const pr = SF.parentRel(schema, n);
    v[n] = pr ? { mode: 'ratio', parent: pr.parent, ratio: pr.cardinality === '1:1' ? 1 : 3, count: 0 } : { mode: 'fixed', count: base };
  });
  return v;
};
SF.resolveVolumes = (schema, config, scale = 1) => {
  const out = {};
  const vols = config.volumes || {};
  SF.topoOrder(schema).forEach((n) => {
    const v = vols[n] || { mode: 'fixed', count: 1000 };
    if (v.mode === 'ratio' && v.parent && out[v.parent] != null) out[n] = Math.max(0, Math.round(out[v.parent] * (Number(v.ratio) || 0)));
    else out[n] = Math.max(0, Math.round((Number(v.count) || 0) * scale));
  });
  return out;
};

/* ---------- expressions (derived & custom rules) ---------- */
const FUNCS = { ROUND: (x, d = 0) => Math.round(x * Math.pow(10, d)) / Math.pow(10, d), ABS: Math.abs, MIN: Math.min, MAX: Math.max, FLOOR: Math.floor, CEIL: Math.ceil, LEN: (s) => (s == null ? 0 : String(s).length) };
SF.compileExpr = (expr, fieldNames, boolean = false) => {
  const re = /\s*([A-Za-z_]\w*|\d+(?:\.\d+)?|'[^']*'|<=|>=|!=|<>|=|[-+*/(),<>%])\s*/y;
  let js = '', m, pos = 0; const s = String(expr || '').trim();
  if (!s) throw new Error('Expression is empty');
  re.lastIndex = 0;
  while (pos < s.length) {
    re.lastIndex = pos; m = re.exec(s);
    if (!m) throw new Error(`Unexpected “${s.slice(pos, pos + 8)}”`);
    pos = re.lastIndex; const t = m[1];
    if (/^[A-Za-z_]/.test(t)) {
      const U = t.toUpperCase();
      if (FUNCS[U]) js += 'F.' + U;
      else if (boolean && U === 'AND') js += '&&'; else if (boolean && U === 'OR') js += '||'; else if (boolean && U === 'NOT') js += '!';
      else if (U === 'NULL') js += 'null'; else if (U === 'TRUE') js += 'true'; else if (U === 'FALSE') js += 'false';
      else if (fieldNames.includes(t)) js += 'v[' + JSON.stringify(t) + ']';
      else throw new Error(`Unknown field “${t}”`);
    } else if (t[0] === "'") js += JSON.stringify(t.slice(1, -1));
    else if (t === '=') js += boolean ? '===' : (() => { throw new Error('Use = only in conditions'); })();
    else if (t === '!=' || t === '<>') js += '!==';
    else js += t;
    js += ' ';
  }
  // eslint-disable-next-line no-new-func
  const fn = new Function('v', 'F', 'return (' + js + ');');
  return (row) => fn(row, FUNCS);
};
SF.AGG_RE = /^\s*(SUM|COUNT|AVG|MIN|MAX)\s*\(\s*([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?\s*\)\s*$/i;
SF.ruleError = (schema, rule) => {
  const ent = SF.findEntity(schema, rule.entity);
  if (!ent) return `entity “${rule.entity}” not found`;
  const names = ent.fields.map((f) => f.name);
  try {
    if (rule.type === 'derived') { if (!names.includes(rule.target)) return `target field “${rule.target}” not found`; SF.compileExpr(rule.expression, names); }
    else if (rule.type === 'aggregate') {
      if (!names.includes(rule.target)) return `target field “${rule.target}” not found`;
      const m = String(rule.expression).match(SF.AGG_RE); if (!m) return 'use FUNC(child_entity.field), e.g. SUM(order_items.line_total)';
      const child = SF.findEntity(schema, m[2]); if (!child) return `child entity “${m[2]}” not found`;
      if (m[3] && !SF.findField(child, m[3])) return `field “${m[2]}.${m[3]}” not found`;
      if (!(schema.relationships || []).some((r) => r.parent === ent.name && r.child === child.name)) return `no relationship from ${ent.name} to ${child.name}`;
    } else if (rule.type === 'condition') {
      if (!names.includes(rule.when.field) || !names.includes(rule.then.field)) return 'condition references an unknown field';
    } else if (rule.type === 'cross_field') {
      if (!names.includes(rule.left) || !names.includes(rule.right)) return 'comparison references an unknown field';
    } else if (rule.type === 'custom') SF.compileExpr(rule.expression, names, true);
  } catch (e) { return e.message; }
  return null;
};
const cmp = (a, op, b) => {
  switch (op) {
    case '=': return String(a) === String(b);
    case '!=': return String(a) !== String(b);
    case 'in': return String(b).split(',').map((x) => x.trim()).includes(String(a));
    case 'not_in': return !String(b).split(',').map((x) => x.trim()).includes(String(a));
    case '>': return Number(a) > Number(b); case '>=': return Number(a) >= Number(b);
    case '<': return Number(a) < Number(b); case '<=': return Number(a) <= Number(b);
    case 'is_null': return a === null || a === undefined || a === '';
    case 'not_null': return !(a === null || a === undefined || a === '');
    default: return true;
  }
};
SF.condMatch = cmp;
const cmpVals = (a, op, b) => { // cross-field: dates or numbers
  if (a == null || b == null) return true;
  const A = typeof a === 'number' ? a : toMs(a), B = typeof b === 'number' ? b : toMs(b);
  if (isNaN(A) || isNaN(B)) return true;
  return op === '>=' ? A >= B : op === '>' ? A > B : op === '<=' ? A <= B : op === '<' ? A < B : op === '=' ? A === B : A !== B;
};

/* ---------- value generators ---------- */
SF.numRange = (f, p = {}) => {
  const sem = SEM_RANGE[f.semantic];
  let lo = p.min ?? f.min ?? (sem ? sem[0] : 0), hi = p.max ?? f.max ?? (sem ? sem[1] : f.min != null ? Number(f.min) + 1000 : 1000);
  lo = Number(lo); hi = Number(hi); if (lo > hi) [lo, hi] = [hi, lo];
  return [lo, hi];
};
SF.buildGenerator = (schema, ent, f, cfg, ctx) => {
  const key = ent.name + '.' + f.name;
  const d = (cfg.distributions || {})[key] || { type: 'auto', params: {} };
  const p = d.params || {}; let type = d.type || 'auto';
  const loc = POOLS[cfg.locale] || POOLS['en-US'];
  const start = toMs(cfg.startDate || '2026-01-01'), end = toMs(cfg.endDate || '2026-12-31') + DAY - 1000;
  const nullable = !f.required && f.nullable !== false && !f.pk;
  const nullRate = nullable ? Number(p.nullRate ?? 4) / 100 : 0;
  const rel = SF.fkOf(schema, ent.name, f.name);
  const isInt = f.type === 'integer';
  const finish = (v) => {
    if (typeof v === 'number') v = isInt ? Math.round(v) : SF.round(v, 2);
    if (typeof v === 'string' && f.maxLength != null && v.length > f.maxLength) v = v.slice(0, f.maxLength);
    if (typeof v === 'string' && f.minLength != null && v.length < f.minLength) v = v.padEnd(f.minLength, 'x');
    return v;
  };

  // primary keys
  if (f.pk) {
    if (type === 'pattern' && p.pattern) return (r, i) => fillPatternSeq(p.pattern, i + 1);
    if (f.type === 'uuid') return (r) => uuid(r);
    if (f.type === 'integer' || f.type === 'decimal') { const s0 = Number(p.start ?? 1), st = Number(p.step ?? 1); return (r, i) => s0 + i * st; }
    const pat = f.genPattern || (ent.name.slice(0, 3).toUpperCase() + '-######');
    return (r, i) => fillPatternSeq(pat, i + 1);
  }
  // foreign keys
  if (rel) {
    return (r, i) => {
      const keys = ctx.keys[rel.parent] || [];
      if (!keys.length) return null;
      if (rel.optional && r() < 0.08) return null;
      if (rel.cardinality === '1:1') return i < keys.length ? keys[i] : null;
      return keys[Math.floor(r() * keys.length)];
    };
  }

  let base;
  if (type === 'constant') { const c = f.type === 'boolean' ? p.value === true || p.value === 'true' : SF.isNum(f.type) ? Number(p.value ?? 0) : String(p.value ?? (f.enum[0] || '')); base = () => c; }
  else if (SF.isNum(f.type)) {
    const [lo, hi] = SF.numRange(f, p);
    if (type === 'auto') type = ['finance.currency_amount', 'commerce.unit_price', 'logistics.weight_kg'].includes(f.semantic) ? 'skewed' : f.semantic === 'person.age' ? 'normal' : f.semantic === 'commerce.quantity' ? 'skewed' : 'uniform';
    if (type === 'uniform') base = (r) => (isInt ? r.int(Math.ceil(lo), Math.floor(hi)) : lo + r() * (hi - lo));
    else if (type === 'normal') { const mean = Number(p.mean ?? (lo + hi) / 2), sd = Number(p.std ?? (hi - lo) / 6) || 1; base = (r) => SF.clamp(r.normal(mean, sd), lo, hi); }
    else if (type === 'skewed') { const k = Number(p.skew ?? 2.4); base = (r) => lo + (hi - lo) * Math.pow(r(), k); }
    else if (type === 'sequential') { const s0 = Number(p.start ?? lo), st = Number(p.step ?? 1); base = (r, i) => s0 + i * st; }
  } else if (f.type === 'enum' || (type === 'weighted' && f.type !== 'boolean')) {
    const vals = f.enum.length ? f.enum : String(p.categories || 'A,B,C').split(',').map((x) => x.trim());
    let w;
    if (type === 'uniform') w = vals.map(() => 1);
    else if (type === 'weighted' && p.weights) w = vals.map((v) => Number(p.weights[v] ?? 0));
    else w = vals.map((v, k) => 1 / (k + 1.6));
    const tot = w.reduce((a, b) => a + b, 0) || 1; const cum = []; let acc = 0; w.forEach((x) => { acc += x / tot; cum.push(acc); });
    base = (r) => { const u = r(); for (let k = 0; k < cum.length; k++) if (u <= cum[k]) return vals[k]; return vals[vals.length - 1]; };
  } else if (f.type === 'boolean') { const pt = Number(p.pTrue ?? 50) / 100; base = (r) => r() < pt; }
  else if (SF.isDate(f.type)) {
    const fmt = f.type === 'date' ? SF.isoD : SF.isoDT;
    const season = cfg.seasonality || 'none';
    const accept = (ms, r) => {
      if (season === 'weekday') { const wd = new Date(ms).getUTCDay(); return wd === 0 || wd === 6 ? r() < 0.35 : true; }
      if (season === 'month_end') { const dd = new Date(ms).getUTCDate(); return dd >= 24 ? true : r() < 0.45; }
      if (season === 'q4') { const mo = new Date(ms).getUTCMonth(); return mo >= 9 ? true : r() < 0.5; }
      return true;
    };
    if (type === 'sequential') { const stepMin = Number(p.stepMinutes ?? 60); base = (r, i) => fmt(start + i * stepMin * 60000); }
    else {
      const skew = type === 'skewed' ? 0.55 : 1;
      base = (r) => { let ms = start; for (let t = 0; t < 8; t++) { ms = start + (end - start) * Math.pow(r(), skew); if (accept(ms, r)) break; } return fmt(ms); };
    }
  } else if (f.type === 'uuid') base = (r) => uuid(r);
  else {
    // strings by semantic
    const pat = (type === 'pattern' && p.pattern) || (type === 'auto' ? f.genPattern : null);
    const sem = f.semantic;
    if (pat) base = (r) => fillPattern(r, pat);
    else if (type === 'weighted' || type === 'uniform') { const vals = String(p.categories || 'alpha,beta,gamma').split(',').map((x) => x.trim()); base = (r) => r.pick(vals); }
    else if (sem === 'person.full_name') base = (r) => r.pick(loc.first) + ' ' + r.pick(loc.last);
    else if (sem === 'person.first_name') base = (r) => r.pick(loc.first);
    else if (sem === 'person.last_name') base = (r) => r.pick(loc.last);
    else if (sem === 'person.email' || (f.pattern && f.pattern.includes('@'))) base = (r, i, row) => {
      const nm = row.full_name || row.customer_name || ((row.first_name || '') + ' ' + (row.last_name || '')).trim() || r.pick(loc.first) + ' ' + r.pick(loc.last);
      const slug = nm.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z ]/g, '').trim().replace(/\s+/g, '.');
      return `${slug || 'user'}${r.int(1, 999)}@${r.pick(DOMAINS)}`;
    };
    else if (sem === 'person.phone') base = (r) => fillPattern(r, loc.phone);
    else if (sem === 'address.street') base = (r) => `${r.int(1, 980)} ${r.pick(STREETS)}`;
    else if (sem === 'address.city') base = (r) => r.pick(loc.city);
    else if (sem === 'address.postal_code') base = (r) => fillPattern(r, loc.postal);
    else if (sem === 'address.country') base = () => loc.country;
    else if (sem === 'finance.currency_code') base = (r) => r.pick(['USD', 'EUR', 'GBP', 'INR']);
    else if (sem === 'finance.account_number') base = (r) => fillPattern(r, '##########');
    else if (sem === 'finance.merchant_category') base = (r) => r.pick(MERCHANTS);
    else if (sem === 'finance.branch_code') base = (r) => fillPattern(r, 'BR####');
    else if (sem === 'commerce.product_name') base = (r) => r.pick(PRODUCTS);
    else if (sem === 'commerce.sku') base = (r) => fillPattern(r, 'SKU-#####');
    else if (sem === 'logistics.carrier') base = (r) => r.pick(['BLUEDART', 'DHL', 'FEDEX', 'UPS']);
    else if (sem === 'code.status') base = (r) => r.pick(['ACTIVE', 'PENDING', 'CLOSED']);
    else if (/name/.test(f.name)) base = (r) => r.pick(PRODUCTS);
    else base = (r) => r.pick(WORDS) + ' ' + r.pick(WORDS);
  }
  if (!base) base = (r) => (SF.isNum(f.type) ? 0 : '');

  const uniq = f.unique ? new Set() : null;
  return (r, i, row) => {
    if (nullRate && r() < nullRate) return null;
    let v = finish(base(r, i, row));
    if (uniq) {
      let tries = 0;
      while (uniq.has(v) && tries < 6) { v = finish(base(r, i, row)); tries++; }
      if (uniq.has(v)) v = typeof v === 'number' ? v + i * 1e-3 + i : String(v).includes('@') ? String(v).replace('@', '.' + i + '@') : finish(v + '-' + i);
      uniq.add(v);
    }
    return v;
  };
};

/* ---------- rules ---------- */
SF.applyRules = (schema, data, gens, r, onlyRows) => {
  const rules = (schema.rules || []).filter((x) => x.enabled !== false && !SF.ruleError(schema, x));
  for (const rule of rules.filter((x) => x.type === 'condition')) {
    const rows = data[rule.entity] || []; const ent = SF.findEntity(schema, rule.entity); const tf = SF.findField(ent, rule.then.field);
    for (const row of rows) {
      if (onlyRows && !onlyRows.has(row)) continue;
      if (!cmp(row[rule.when.field], rule.when.op, rule.when.value) || cmp(row[rule.then.field], rule.then.op, rule.then.value)) continue;
      const op = rule.then.op;
      if (op === 'is_null') row[rule.then.field] = null;
      else if (op === 'not_null') { const g = gens[rule.entity + '.' + tf.name]; let v = null; for (let t = 0; t < 6 && (v === null || v === ''); t++) v = g ? g(r, 0, row) : 'value'; row[tf.name] = v; }
      else if (op === '=') row[tf.name] = SF.isNum(tf.type) ? Number(rule.then.value) : rule.then.value;
      else if (op === '!=' && tf.enum.length) row[tf.name] = tf.enum.find((x) => x !== rule.then.value) || row[tf.name];
      else if (op === 'in') row[tf.name] = String(rule.then.value).split(',')[0].trim();
    }
  }
  for (const rule of rules.filter((x) => x.type === 'cross_field')) {
    const rows = data[rule.entity] || []; const lf = SF.findField(SF.findEntity(schema, rule.entity), rule.left);
    for (const row of rows) {
      if (onlyRows && !onlyRows.has(row)) continue;
      const a = row[rule.left], b = row[rule.right];
      if (a == null || b == null || cmpVals(a, rule.op, b)) continue;
      if (typeof b === 'number') row[rule.left] = rule.op.startsWith('>') ? b + Math.abs(b) * 0.1 + 1 : b - Math.abs(b) * 0.1 - 1;
      else { const bm = toMs(b); const delta = (r.int(6, 120)) * 3600000; const ms = rule.op.startsWith('>') ? bm + delta : bm - delta; row[rule.left] = lf && lf.type === 'date' ? SF.isoD(ms) : SF.isoDT(ms); }
    }
  }
  for (const rule of rules.filter((x) => x.type === 'derived')) {
    const ent = SF.findEntity(schema, rule.entity); const fn = SF.compileExpr(rule.expression, ent.fields.map((f) => f.name));
    const tf = SF.findField(ent, rule.target);
    for (const row of data[rule.entity] || []) {
      if (onlyRows && !onlyRows.has(row)) continue;
      const v = fn(row); if (typeof v === 'number' && isFinite(v)) row[rule.target] = tf.type === 'integer' ? Math.round(v) : SF.round(v, 2);
    }
  }
  SF.applyAggregates(schema, data, rules, null);
};
SF.applyAggregates = (schema, data, rules, onlyParentKeys) => {
  rules = rules || (schema.rules || []).filter((x) => x.enabled !== false && !SF.ruleError(schema, x));
  for (const rule of rules.filter((x) => x.type === 'aggregate')) {
    const m = rule.expression.match(SF.AGG_RE); const fnName = m[1].toUpperCase(); const child = m[2]; const cfield = m[3];
    const rel = schema.relationships.find((x) => x.parent === rule.entity && x.child === child);
    const groups = new Map();
    for (const c of data[child] || []) {
      const k = c[rel.childField]; if (k == null) continue;
      const v = cfield ? Number(c[cfield]) : 1; if (cfield && (c[cfield] == null || typeof c[cfield] !== 'number' || !isFinite(v))) continue;
      if (!groups.has(k)) groups.set(k, []); groups.get(k).push(v);
    }
    const tf = SF.findField(SF.findEntity(schema, rule.entity), rule.target);
    for (const p of data[rule.entity] || []) {
      const k = p[rel.parentField];
      if (onlyParentKeys && !onlyParentKeys.has(k)) continue;
      const g = groups.get(k) || [];
      let v = fnName === 'SUM' ? g.reduce((a, b) => a + b, 0) : fnName === 'COUNT' ? g.length : fnName === 'AVG' ? (g.length ? g.reduce((a, b) => a + b, 0) / g.length : 0) : fnName === 'MIN' ? (g.length ? Math.min(...g) : 0) : (g.length ? Math.max(...g) : 0);
      p[rule.target] = tf && tf.type === 'integer' ? Math.round(v) : SF.round(v, 2);
    }
  }
};

/* ---------- defect targeting helpers ---------- */
SF.defectFields = (type, ent, schema) => {
  const def = SF.defectDef(type); if (!def || def.recordLevel || !ent) return [];
  const targets = SF.ruleTargets(schema);
  return ent.fields.filter((f) => {
    const isFk = !!SF.fkOf(schema, ent.name, f.name);
    if ((def.cls === 'anomalous' || def.cls === 'boundary') && (isFk || targets.has(ent.name + '.' + f.name))) return false;
    if (isFk && !['broken_fk', 'null_values', 'missing_fields'].includes(type)) return false;
    return def.applies(f, ent, schema);
  });
};
SF.defectEntities = (type, schema) => {
  const def = SF.defectDef(type); if (!def || !schema) return [];
  return schema.entities.filter((e) => {
    if (def.recordLevel) {
      if (def.type === 'missing_batches') return e.fields.some((f) => SF.isDate(f.type)) && !(schema.relationships || []).some((r) => r.parent === e.name);
      return def.appliesEntity ? def.appliesEntity(e, schema) : true;
    }
    return SF.defectFields(type, e, schema).length > 0;
  });
};

/* ---------- injection ---------- */
const nonexistentKey = (parentKeys, pkField, r, k) => {
  if (!pkField) return 'MISSING-' + k;
  if (pkField.type === 'integer' || pkField.type === 'decimal') { let mx = 0; for (const x of parentKeys) if (typeof x === 'number' && x > mx) mx = x; return mx + 100000 + k; }
  if (pkField.type === 'uuid') return uuid(r);
  return 'ZZ-MISSING-' + SF.pad(k + 1, 6);
};
const deletedKey = (parentKeys, pkField, r, k) => {
  if (!pkField) return 'DELETED-' + k;
  if (pkField.type === 'integer' || pkField.type === 'decimal') { let mx = 0; for (const x of parentKeys) if (typeof x === 'number' && x > mx) mx = x; return mx + 1 + k; }
  if (pkField.type === 'uuid') return uuid(r);
  return fillPatternSeq(pkField.genPattern || 'DEL-######', parentKeys.length + 1 + k);
};

SF.injectScenario = (schema, data, scenario, cfg, gens) => {
  const r = SF.rng(String(cfg.seed) + ':inject');
  const ledger = []; const rowOf = new Map(); const touched = new Set(); const removed = [];
  const preserveRows = new Set();
  const pack = 'PK-' + SF.hashHex(String(cfg.seed) + JSON.stringify(scenario.defects.map((d) => d.id))).slice(0, 8).toUpperCase();
  const statsCache = {};
  const numStats = (ent, field) => {
    const k = ent + '.' + field; if (statsCache[k]) return statsCache[k];
    const vals = (data[ent] || []).map((x) => x[field]).filter((v) => typeof v === 'number' && isFinite(v));
    const mean = vals.reduce((a, b) => a + b, 0) / (vals.length || 1);
    const sd = Math.sqrt(vals.reduce((a, b) => a + (b - mean) * (b - mean), 0) / (vals.length || 1)) || 1;
    return (statsCache[k] = { mean, sd });
  };
  const parentLink = (entName, row) => { const rel = SF.parentRel(schema, entName); return rel ? row[rel.childField] : undefined; };
  const add = (d, def, entName, row, field, orig, inj, notes, cls) => {
    const e = { ledger_id: '', pack_id: pack, config_rule_id: d.id, case_class: cls || def.cls, defect_id: d.type, entity: entName, record_ref: null, record_position: null, field: field || '*', original_value: orig === undefined ? null : orig, injected_value: inj === undefined ? null : inj, expected_check: def.check, notes: notes || '' };
    Object.defineProperty(e, '_parent', { value: parentLink(entName, row), enumerable: false, writable: true });
    ledger.push(e); rowOf.set(e, row); touched.add(row);
    return e;
  };
  const show = (v) => (v === undefined ? '<missing>' : v);

  for (const d of scenario.defects) {
    if (d.enabled === false) continue;
    const def = SF.defectDef(d.type); const ent = SF.findEntity(schema, d.entity); const rows = data[d.entity];
    if (!def || !ent || !rows || !rows.length) continue;
    const f = def.recordLevel ? null : SF.findField(ent, d.field);
    if (!def.recordLevel && !f) continue;
    let n = d.mode === 'percent' ? Math.round(rows.length * (Number(d.value) || 0) / 100) : Math.round(Number(d.value) || 0);
    n = Math.max(0, Math.min(n, rows.length));
    if (!n) continue;
    const pkName = SF.pkOf(ent);
    // candidate selection
    let pool = rows.map((row, i) => i);
    if (!d.allowOverlap) pool = pool.filter((i) => !touched.has(rows[i]));
    if (d.strategy === 'conditional' && d.condition && d.condition.field) pool = pool.filter((i) => cmp(rows[i][d.condition.field], d.condition.op || '=', d.condition.value));
    if (f && ['null_values', 'blank_strings', 'out_of_range', 'value_outlier', 'boundary_values', 'excessive_length', 'illegal_chars', 'incorrect_derived', 'inconsistent_totals', 'late_arriving', 'timestamp_gaps', 'out_of_order', 'malformed_date', 'invalid_type', 'duplicate_unique'].includes(d.type)) pool = pool.filter((i) => rows[i][f.name] != null);
    let pick;
    if (d.strategy === 'first') pick = pool.slice(0, n);
    else if (d.strategy === 'last') pick = pool.slice(-n);
    else pick = r.sample(pool.length, Math.min(n, pool.length)).map((k) => pool[k]).sort((a, b) => a - b);
    if (['distribution_shift', 'timestamp_gaps', 'missing_batches'].includes(d.type)) {
      // contiguous blocks ordered by time (or by position when no time field)
      const tf = f && SF.isDate(f.type) ? f.name : (ent.fields.find((x) => SF.isDate(x.type)) || {}).name;
      const ordered = pool.slice();
      if (tf) ordered.sort((a, b) => String(rows[a][tf]).localeCompare(String(rows[b][tf])));
      const startAt = d.strategy === 'first' ? 0 : d.strategy === 'last' ? Math.max(0, ordered.length - n) : r.int(0, Math.max(0, ordered.length - n));
      pick = ordered.slice(startAt, startAt + n);
    }
    const P = Object.assign({}, ...(def.params || []).map((x) => ({ [x.key]: x.def })), d.params || {});
    const pickSet = new Set(pick.map((i) => rows[i]));
    const parentRelOfField = f ? SF.fkOf(schema, ent.name, f.name) : null;

    pick.forEach((idx, k) => {
      const row = rows[idx];
      const fn = f && f.name; const orig = fn ? row[fn] : undefined;
      switch (d.type) {
        case 'boundary_values': {
          if (SF.isNum(f.type)) { const [lo, hi] = SF.numRange(f); const useMin = P.edge === 'min' || (P.edge === 'both' && k % 2 === 0); row[fn] = useMin ? (f.min != null ? Number(f.min) : lo) : (f.max != null ? Number(f.max) : hi); add(d, def, ent.name, row, fn, orig, row[fn], useMin ? 'Exactly at minimum' : 'Exactly at maximum'); }
          else { const L = Number(f.maxLength); row[fn] = String(orig || 'x').padEnd(L, 'x').slice(0, L); add(d, def, ent.name, row, fn, orig, row[fn], `Length exactly ${L}`); }
          preserveRows.add(row); break;
        }
        case 'null_values': row[fn] = P.nullStyle === 'empty' ? '' : null; add(d, def, ent.name, row, fn, orig, row[fn], P.nullStyle === 'empty' ? 'Empty string' : 'NULL'); break;
        case 'blank_strings': row[fn] = P.ws === 'tabs' ? '\t \n' : '   '; add(d, def, ent.name, row, fn, orig, JSON.stringify(row[fn]), 'Whitespace only'); break;
        case 'missing_fields': delete row[fn]; add(d, def, ent.name, row, fn, orig, '<missing>', 'Key removed from record'); break;
        case 'invalid_type': row[fn] = String(P.token ?? 'N/A'); add(d, def, ent.name, row, fn, orig, row[fn], `Text in ${f.type} field`); break;
        case 'malformed_date': {
          const ms = toMs(orig); const dt = isNaN(ms) ? new Date() : new Date(ms);
          row[fn] = P.style === 'format' ? `${SF.pad(dt.getUTCDate(), 2)}/${SF.pad(dt.getUTCMonth() + 1, 2)}/${dt.getUTCFullYear()}` : P.style === 'text' ? r.pick(['yesterday', 'N/A', 'tbd', 'soon']) : `${dt.getUTCFullYear()}-13-${r.int(32, 45)}${f.type === 'datetime' ? 'T25:61:00Z' : ''}`;
          add(d, def, ent.name, row, fn, orig, row[fn], 'Malformed: ' + P.style); break;
        }
        case 'invalid_enum': row[fn] = String(P.token || 'UNKNOWN') + (k % 3 === 0 ? '' : '_' + (k % 3)); add(d, def, ent.name, row, fn, orig, row[fn], 'Not in allowed values'); break;
        case 'out_of_range': {
          const lo = f.min != null ? Number(f.min) : null, hi = f.max != null ? Number(f.max) : null;
          const span = lo != null && hi != null ? hi - lo : Math.abs(lo ?? hi ?? 100) || 100;
          const dist = Math.max(f.type === 'integer' ? 1 : 0.01, span * (Number(P.spread) || 25) / 100 * (0.5 + r()));
          let dir = P.direction === 'both' ? (k % 2 ? 'below' : 'above') : P.direction;
          if (dir === 'above' && hi == null) dir = 'below'; if (dir === 'below' && lo == null) dir = 'above';
          let v = dir === 'above' ? hi + dist : lo - dist; v = f.type === 'integer' ? (dir === 'above' ? Math.ceil(v) : Math.floor(v)) : SF.round(v, 2);
          if (dir === 'above' && v <= hi) v = hi + 1; if (dir === 'below' && v >= lo) v = lo - 1;
          row[fn] = v; add(d, def, ent.name, row, fn, orig, v, `${dir === 'above' ? 'Above max ' + hi : 'Below min ' + lo}`); break;
        }
        case 'excessive_length': { const L = Number(f.maxLength) + (Number(P.overBy) || 20); row[fn] = String(orig || '').padEnd(L, '~'); add(d, def, ent.name, row, fn, orig, row[fn].slice(0, 40) + '…', `Length ${L} > max ${f.maxLength}`); break; }
        case 'illegal_chars': { const s = String(orig || ''); const pos = r.int(0, s.length); row[fn] = s.slice(0, pos) + (P.chars || '<>;') + s.slice(pos); add(d, def, ent.name, row, fn, orig, row[fn], 'Characters outside pattern'); break; }
        case 'duplicate_records': { const copy = { ...row }; rows.push(copy); add(d, def, ent.name, copy, '*', null, copy[pkName], `Exact copy of record ${row[pkName]}`); break; }
        case 'duplicate_pk': {
          let donor;
          if (P.refExisting === false || P.refExisting === 'false') donor = k % 2 === 1 ? rows[pick[k - 1]] : null;
          else { for (let t = 0; t < 40; t++) { const c = rows[r.int(0, rows.length - 1)]; if (c !== row && !touched.has(c) && !pickSet.has(c)) { donor = c; break; } } }
          if (!donor) { touched.add(row); break; }
          touched.add(donor);
          row[fn] = donor[fn]; add(d, def, ent.name, row, fn, orig, row[fn], 'Collides with another record'); break;
        }
        case 'duplicate_unique': { let donor; for (let t = 0; t < 40; t++) { const c = rows[r.int(0, rows.length - 1)]; if (c !== row && c[fn] != null && !touched.has(c) && !pickSet.has(c)) { donor = c; break; } } if (!donor) break; touched.add(donor); row[fn] = donor[fn]; add(d, def, ent.name, row, fn, orig, row[fn], 'Duplicates a unique value'); break; }
        case 'broken_fk': {
          const rel = parentRelOfField; const pEnt = SF.findEntity(schema, rel.parent); const pkF = SF.findField(pEnt, rel.parentField);
          const keys = (data[rel.parent] || []).map((x) => x[rel.parentField]);
          row[fn] = P.strategy === 'deleted' ? deletedKey(keys, pkF, r, k) : nonexistentKey(keys, pkF, r, k);
          const e = add(d, def, ent.name, row, fn, orig, row[fn], P.strategy === 'deleted' ? 'Points at a deleted parent' : 'Parent never existed'); e._parent = orig; break;
        }
        case 'orphan_records': {
          const rel = SF.parentRel(schema, ent.name); const pEnt = SF.findEntity(schema, rel.parent); const pkF = SF.findField(pEnt, rel.parentField);
          const keys = (data[rel.parent] || []).map((x) => x[rel.parentField]);
          const copy = { ...row }; copy[pkName] = SF.newPk(ent, rows, r); copy[rel.childField] = nonexistentKey(keys, pkF, r, k + 500);
          rows.push(copy); const e = add(d, def, ent.name, copy, rel.childField, null, copy[rel.childField], 'New orphan row'); e._parent = undefined; break;
        }
        case 'incorrect_derived': case 'inconsistent_totals': { const dev = (Number(P.deviation) || 10) / 100 * (k % 2 ? -1 : 1) * (0.6 + r() * 0.8); row[fn] = SF.round(Number(orig) * (1 + dev) + (k % 2 ? -1 : 1), 2); add(d, def, ent.name, row, fn, orig, row[fn], `Off by ${(dev * 100).toFixed(1)}%`); break; }
        case 'invalid_combination': {
          const rule = (schema.rules || []).find((x) => x.type === 'condition' && x.entity === ent.name && x.enabled !== false);
          if (!rule) break;
          const wf = SF.findField(ent, rule.when.field), tf = SF.findField(ent, rule.then.field);
          if (rule.when.op === '=' || rule.when.op === 'in') row[wf.name] = String(rule.when.value).split(',')[0].trim();
          const before = row[tf.name];
          if (rule.then.op === 'not_null') row[tf.name] = null;
          else if (rule.then.op === 'is_null') row[tf.name] = SF.isDate(tf.type) ? SF.isoDT(Date.now()) : (tf.enum[0] || 'X');
          else if (rule.then.op === '=') row[tf.name] = tf.enum.find((x) => x !== rule.then.value) ?? (SF.isNum(tf.type) ? Number(rule.then.value) + 1 : 'X');
          else if (rule.then.op === '!=') row[tf.name] = rule.then.value;
          else row[tf.name] = null;
          add(d, def, ent.name, row, tf.name, before, row[tf.name], `Breaks: ${rule.description || 'condition rule'}`); break;
        }
        case 'value_outlier': {
          const { mean, sd } = numStats(ent.name, fn); const kk = P.severity === 'mild' ? 3.2 : P.severity === 'extreme' ? 8 : 5;
          const side = P.side === 'both' ? (k % 2 ? 'low' : 'high') : P.side;
          let v = side === 'low' ? mean - kk * sd * (1 + r() * 0.3) : mean + kk * sd * (1 + r() * 0.3); let note = `${side === 'low' ? '−' : '+'}${kk}σ outlier`;
          if (f.max != null && v > f.max) { v = Number(f.max); note += ', clamped to declared max to stay valid'; }
          if (f.min != null && v < f.min) { v = Number(f.min); note += ', clamped to declared min to stay valid'; }
          v = f.type === 'integer' ? Math.round(v) : SF.round(v, 2); row[fn] = v; add(d, def, ent.name, row, fn, orig, v, note); preserveRows.add(row); break;
        }
        case 'distribution_shift': { let v = Number(orig) * (Number(P.factor) || 1.5); if (f.max != null) v = Math.min(v, Number(f.max)); if (f.min != null) v = Math.max(v, Number(f.min)); v = f.type === 'integer' ? Math.round(v) : SF.round(v, 2); row[fn] = v; add(d, def, ent.name, row, fn, orig, v, `Shifted ×${P.factor}`); preserveRows.add(row); break; }
        case 'volume_spike': {
          const tf = ent.fields.find((x) => SF.isDate(x.type));
          if (!statsCache['spike' + d.id]) statsCache['spike' + d.id] = toMs(rows[r.int(0, rows.length - 1)][tf.name]) || toMs(cfg.startDate);
          const day = Math.floor(statsCache['spike' + d.id] / DAY) * DAY;
          const copy = { ...row }; copy[pkName] = SF.newPk(ent, rows, r);
          ent.fields.filter((x) => x.unique && !x.pk && copy[x.name] != null).forEach((x) => { copy[x.name] = typeof copy[x.name] === 'string' && copy[x.name].includes('@') ? copy[x.name].replace('@', '.s' + k + '@') : typeof copy[x.name] === 'number' ? copy[x.name] + 1e6 + k : copy[x.name] + '-S' + k; });
          const ms = day + r.int(0, DAY - 1000); copy[tf.name] = tf.type === 'date' ? SF.isoD(ms) : SF.isoDT(ms);
          rows.push(copy); add(d, def, ent.name, copy, tf.name, null, copy[tf.name], `Spike on ${SF.isoD(day)}`); preserveRows.add(copy); break;
        }
        case 'late_arriving': { const ms = toMs(orig) - (Number(P.days) || 14) * DAY; row[fn] = f.type === 'date' ? SF.isoD(ms) : SF.isoDT(ms); add(d, def, ent.name, row, fn, orig, row[fn], `${P.days} days late`); preserveRows.add(row); break; }
        case 'out_of_order': {
          const j = idx + 1 < rows.length ? idx + 1 : idx - 1; const nb = rows[j]; if (!nb || nb[fn] == null) break;
          const o2 = nb[fn]; row[fn] = o2; nb[fn] = orig;
          add(d, def, ent.name, row, fn, orig, row[fn], 'Swapped with neighbour'); add(d, def, ent.name, nb, fn, o2, nb[fn], 'Swapped with neighbour'); preserveRows.add(row); preserveRows.add(nb); break;
        }
        case 'timestamp_gaps': { const ms = toMs(orig) + (Number(P.hours) || 48) * 3600000; row[fn] = f.type === 'date' ? SF.isoD(ms) : SF.isoDT(ms); add(d, def, ent.name, row, fn, orig, row[fn], `Shifted +${P.hours}h to open a gap`); preserveRows.add(row); break; }
        case 'missing_batches': { const e = add(d, def, ent.name, row, '*', row[pkName], '<removed>', 'Record removed with its batch window'); e._removed = true; removed.push(row); break; }
        case 'schema_drift': {
          if (P.mode === 'rename') { const cand = ent.fields.filter((x) => x.required && !x.pk && !SF.fkOf(schema, ent.name, x.name)); const tf = cand[k % Math.max(1, cand.length)]; if (!tf) break; const v = row[tf.name]; delete row[tf.name]; row[tf.name + '_v2'] = v; add(d, def, ent.name, row, tf.name, v, `<renamed to ${tf.name}_v2>`, 'Column renamed'); }
          else { row.legacy_source_code = 'SRC-' + r.int(100, 999); add(d, def, ent.name, row, 'legacy_source_code', null, row.legacy_source_code, 'Unexpected column added'); }
          break;
        }
        default: break;
      }
    });
  }
  // remove batch-deleted rows
  if (removed.length) { const rm = new Set(removed); Object.keys(data).forEach((en) => { data[en] = data[en].filter((x) => !rm.has(x)); }); }
  // preserve unrelated business constraints for valid edge cases / anomalies
  const preserveIds = new Set(scenario.defects.filter((d) => d.preserve !== false).map((d) => d.id));
  const keep = new Set([...preserveRows].filter((row) => ledger.some((e) => rowOf.get(e) === row && preserveIds.has(e.config_rule_id))));
  if (keep.size) {
    const invalidRows = new Set(ledger.filter((e) => e.case_class === 'invalid').map((e) => rowOf.get(e)));
    const safe = new Set([...keep].filter((x) => !invalidRows.has(x)));
    const touchedField = new Map(); ledger.forEach((e) => { const row = rowOf.get(e); if (!touchedField.has(row)) touchedField.set(row, new Set()); touchedField.get(row).add(e.field); });
    for (const rule of (schema.rules || []).filter((x) => x.type === 'cross_field' && x.enabled !== false && !SF.ruleError(schema, x))) {
      const lf = SF.findField(SF.findEntity(schema, rule.entity), rule.left);
      (data[rule.entity] || []).forEach((row) => {
        if (!safe.has(row) || (touchedField.get(row) || new Set()).has(rule.left)) return;
        const a = row[rule.left], b = row[rule.right]; if (a == null || b == null || cmpVals(a, rule.op, b)) return;
        if (typeof b === 'number') { row[rule.left] = rule.op.startsWith('>') ? b + 1 : b - 1; return; }
        const ms = toMs(b) + (rule.op.startsWith('>') ? 1 : -1) * r.int(6, 120) * 3600000; row[rule.left] = lf && lf.type === 'date' ? SF.isoD(ms) : SF.isoDT(ms);
      });
    }
    const derivedRules = (schema.rules || []).filter((x) => x.type === 'derived' && x.enabled !== false && !SF.ruleError(schema, x));
    for (const rule of derivedRules) {
      const ent = SF.findEntity(schema, rule.entity); const fn = SF.compileExpr(rule.expression, ent.fields.map((f) => f.name));
      (data[rule.entity] || []).forEach((row) => { if (safe.has(row)) { const v = fn(row); if (typeof v === 'number' && isFinite(v)) row[rule.target] = SF.round(v, 2); } });
    }
    const parentKeys = new Set();
    Object.keys(data).forEach((en) => {
      const rel = SF.parentRel(schema, en);
      const isParent = (schema.relationships || []).some((x) => x.parent === en); const pk = SF.pkOf(SF.findEntity(schema, en));
      data[en].forEach((row) => { if (!safe.has(row)) return; if (rel) parentKeys.add(row[rel.childField]); if (isParent && pk) parentKeys.add(row[pk]); });
    });
    const aggTargets = new Set(ledger.filter((e) => e.case_class === 'invalid' || e.defect_id === 'inconsistent_totals').map((e) => rowOf.get(e)));
    if (parentKeys.size) {
      const snapshot = new Map(); Object.keys(data).forEach((en) => data[en].forEach((row) => { if (aggTargets.has(row)) snapshot.set(row, { ...row }); }));
      SF.applyAggregates(schema, data, null, parentKeys);
      snapshot.forEach((v, row) => Object.assign(row, v));
    }
  }
  // finalise ledger positions, refs and record classes
  const posMap = {}; Object.keys(data).forEach((en) => { const m = new Map(); data[en].forEach((row, i) => m.set(row, i)); posMap[en] = m; });
  const classes = {}; Object.keys(data).forEach((en) => (classes[en] = new Array(data[en].length).fill('valid')));
  const rank = { valid: 0, boundary: 1, anomalous: 2, invalid: 3 };
  ledger.forEach((e, i) => {
    e.ledger_id = 'L-' + SF.pad(i + 1, 6);
    const row = rowOf.get(e); const ent = SF.findEntity(schema, e.entity); const pk = SF.pkOf(ent);
    if (e._removed) { e.record_ref = e.original_value; e.record_position = null; return; }
    const pos = posMap[e.entity].get(row); e.record_position = pos ?? null; e.record_ref = row && pk ? row[pk] ?? null : null;
    if (pos != null && rank[e.case_class] > rank[classes[e.entity][pos]]) classes[e.entity][pos] = e.case_class;
  });
  return { ledger, classes, pack };
};
SF.newPk = (ent, rows, r) => {
  const f = ent.fields.find((x) => x.pk); if (!f) return null;
  if (f.type === 'uuid') return uuid(r);
  if (SF.isNum(f.type)) { let mx = 0; for (const x of rows) if (typeof x[f.name] === 'number' && x[f.name] > mx) mx = x[f.name]; return mx + 1; }
  return fillPatternSeq(f.genPattern || ent.name.slice(0, 3).toUpperCase() + '-######', rows.length + 1 + r.int(0, 9999));
};

/* ---------- main generation ---------- */
SF.generate = async (schema, cfg, scenario, opts = {}) => {
  const t0 = performance.now();
  const r = SF.rng(String(cfg.seed) + ':gen');
  const vols = opts.volumes || SF.resolveVolumes(schema, cfg, opts.scale || 1);
  const order = SF.topoOrder(schema);
  const total = order.reduce((s, n) => s + (vols[n] || 0), 0) || 1;
  const data = {}; const ctx = { keys: {} }; const gens = {};
  let done = 0;
  const progress = async (label, pct) => { if (opts.onProgress) { opts.onProgress(label, pct); await SF.sleep(0); } };
  for (const en of order) {
    const ent = SF.findEntity(schema, en);
    ent.fields.forEach((f) => (gens[en + '.' + f.name] = SF.buildGenerator(schema, ent, f, cfg, ctx)));
    const n = vols[en] || 0; const rows = new Array(n);
    for (let i = 0; i < n; i++) {
      const row = {};
      for (const f of ent.fields) row[f.name] = gens[en + '.' + f.name](r, i, row);
      rows[i] = row;
      if (opts.onProgress && i % 2500 === 0) await progress(`Generating ${en}`, (done + i) / total * 0.7);
    }
    done += n; data[en] = rows;
    const pk = SF.pkOf(ent); ctx.keys[en] = pk ? rows.map((x) => x[pk]) : [];
  }
  await progress('Applying business rules', 0.72);
  SF.applyRules(schema, data, gens, r);
  await progress('Injecting test scenarios', 0.8);
  const inj = SF.injectScenario(schema, data, scenario || { defects: [] }, cfg, gens);
  return { data, ledger: inj.ledger, classes: inj.classes, pack: inj.pack, volumes: vols, ms: performance.now() - t0 };
};

SF.fingerprint = (data) => { let s = ''; Object.keys(data).sort().forEach((k) => { s += k + ':' + JSON.stringify(data[k]) + '|'; }); return SF.hashHex(s); };

/* ---------- independent validator ---------- */
SF.validate = (schema, data, ledger = []) => {
  const violations = [];
  const V = (check, entity, field, pos, value, msg) => violations.push({ check, entity, field, pos, value, msg });
  const rowsChecked = Object.values(data).reduce((s, a) => s + a.length, 0);
  const groupsOut = [];
  for (const ent of schema.entities) {
    const rows = data[ent.name] || []; const names = new Set(ent.fields.map((f) => f.name));
    const regex = {}; ent.fields.forEach((f) => { if (f.pattern) { try { regex[f.name] = new RegExp(f.pattern); } catch (e) { /* invalid pattern reported by schema validation */ } } });
    rows.forEach((row, pos) => {
      for (const k of Object.keys(row)) if (!names.has(k)) V('schema_conformance', ent.name, k, pos, row[k], `Unexpected column “${k}”`);
      for (const f of ent.fields) {
        if (!(f.name in row)) { if (f.required || f.pk) V('field_present', ent.name, f.name, pos, undefined, 'Required field missing'); continue; }
        const v = row[f.name];
        if (v === null || v === undefined) { if (f.required || f.pk || f.nullable === false) V('not_null', ent.name, f.name, pos, v, 'NULL in required field'); continue; }
        if (typeof v === 'string' && v.trim() === '') {
          if (f.type === 'string' || f.type === 'enum') { if (f.required) V(v === '' ? 'not_null' : 'not_blank', ent.name, f.name, pos, v, v === '' ? 'Empty string in required field' : 'Blank string'); }
          else V('type_check', ent.name, f.name, pos, v, 'Empty value in non-text field');
          continue;
        }
        let ok = true;
        switch (f.type) {
          case 'integer': ok = typeof v === 'number' && Number.isInteger(v); break;
          case 'decimal': ok = typeof v === 'number' && isFinite(v); break;
          case 'boolean': ok = typeof v === 'boolean'; break;
          case 'uuid': ok = typeof v === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v); break;
          case 'date': ok = isDateStr(v, false); break;
          case 'datetime': ok = isDateStr(v, true); break;
          case 'enum': ok = typeof v === 'string'; break;
          default: ok = typeof v === 'string';
        }
        if (!ok) { V(SF.isDate(f.type) ? 'date_format' : 'type_check', ent.name, f.name, pos, v, `Not a valid ${f.type}`); continue; }
        if (f.type === 'enum' && f.enum.length && !f.enum.includes(v)) V('enum_domain', ent.name, f.name, pos, v, 'Value outside enum');
        if (SF.isNum(f.type)) { if (f.min != null && v < f.min) V('range_check', ent.name, f.name, pos, v, `Below min ${f.min}`); if (f.max != null && v > f.max) V('range_check', ent.name, f.name, pos, v, `Above max ${f.max}`); }
        if (typeof v === 'string') {
          if (f.maxLength != null && v.length > f.maxLength) V('max_length', ent.name, f.name, pos, v.slice(0, 30), `Length ${v.length} > ${f.maxLength}`);
          if (f.minLength != null && v.length < f.minLength) V('min_length', ent.name, f.name, pos, v, `Length ${v.length} < ${f.minLength}`);
          if (regex[f.name] && !regex[f.name].test(v)) V('pattern_check', ent.name, f.name, pos, v, 'Does not match pattern');
        }
      }
    });
    // uniqueness (grouped)
    for (const f of ent.fields.filter((x) => x.pk || x.unique)) {
      const seen = new Map();
      rows.forEach((row, pos) => { const v = row[f.name]; if (v == null || v === '') return; const k = typeof v + ':' + v; if (!seen.has(k)) seen.set(k, []); seen.get(k).push(pos); });
      seen.forEach((positions) => { if (positions.length > 1) { const g = { check: f.pk ? 'pk_unique' : 'unique_check', entity: ent.name, field: f.name, positions }; groupsOut.push(g); positions.forEach((p) => V(g.check, ent.name, f.name, p, rows[p][f.name], `Shared by ${positions.length} records`)); } });
    }
  }
  // referential integrity
  for (const rel of schema.relationships || []) {
    const parents = data[rel.parent] || []; const kids = data[rel.child] || [];
    const keys = new Set(parents.map((p) => p[rel.parentField]));
    kids.forEach((row, pos) => { const v = row[rel.childField]; if (v == null || v === '') return; if (!keys.has(v)) V('fk_exists', rel.child, rel.childField, pos, v, `No ${rel.parent}.${rel.parentField} = ${v}`); });
  }
  // business rules
  const rules = (schema.rules || []).filter((x) => x.enabled !== false && !SF.ruleError(schema, x));
  for (const rule of rules) {
    const ent = SF.findEntity(schema, rule.entity); const rows = data[rule.entity] || []; const names = ent.fields.map((f) => f.name);
    if (rule.type === 'derived') {
      const fn = SF.compileExpr(rule.expression, names);
      rows.forEach((row, pos) => { const got = row[rule.target]; if (typeof got !== 'number') return; let exp; try { exp = fn(row); } catch (e) { return; } if (typeof exp !== 'number' || !isFinite(exp)) return; if (Math.abs(got - SF.round(exp, 2)) > 0.011 + Math.abs(exp) * 1e-9) V('derived_rule', rule.entity, rule.target, pos, got, `Expected ${SF.round(exp, 2)} (${rule.expression})`); });
    } else if (rule.type === 'aggregate') {
      const m = rule.expression.match(SF.AGG_RE); const fnName = m[1].toUpperCase(); const child = m[2]; const cfield = m[3];
      const rel = schema.relationships.find((x) => x.parent === rule.entity && x.child === child);
      const groups = new Map(); let skip = new Set();
      (data[child] || []).forEach((c) => { const k = c[rel.childField]; if (k == null) return; const raw = cfield ? c[cfield] : 1; if (cfield && (typeof raw !== 'number' || !isFinite(raw))) { skip.add(k); return; } if (!groups.has(k)) groups.set(k, []); groups.get(k).push(Number(raw)); });
      rows.forEach((p, pos) => {
        const k = p[rel.parentField]; const got = p[rule.target]; if (typeof got !== 'number' || skip.has(k)) return; const g = groups.get(k) || [];
        const exp = fnName === 'SUM' ? g.reduce((a, b) => a + b, 0) : fnName === 'COUNT' ? g.length : fnName === 'AVG' ? (g.length ? g.reduce((a, b) => a + b, 0) / g.length : 0) : fnName === 'MIN' ? (g.length ? Math.min(...g) : 0) : (g.length ? Math.max(...g) : 0);
        if (Math.abs(got - SF.round(exp, 2)) > 0.011 + g.length * 0.005) V('aggregate_rule', rule.entity, rule.target, pos, got, `Expected ${SF.round(exp, 2)} (${rule.expression})`);
      });
    } else if (rule.type === 'condition') {
      rows.forEach((row, pos) => { if (cmp(row[rule.when.field], rule.when.op, rule.when.value) && !cmp(row[rule.then.field], rule.then.op, rule.then.value)) V('condition_rule', rule.entity, rule.then.field, pos, row[rule.then.field], rule.description || 'Condition violated'); });
    } else if (rule.type === 'cross_field') {
      rows.forEach((row, pos) => { const a = row[rule.left], b = row[rule.right]; if (a == null || b == null) return; if (typeof a === 'string' && isNaN(toMs(a))) return; if (typeof b === 'string' && isNaN(toMs(b))) return; if (!cmpVals(a, rule.op, b)) V('cross_field_rule', rule.entity, rule.left, pos, a, `${rule.left} ${rule.op} ${rule.right} violated`); });
    } else if (rule.type === 'custom') {
      const fn = SF.compileExpr(rule.expression, names, true);
      rows.forEach((row, pos) => { let ok = true; try { ok = !!fn(row); } catch (e) { ok = true; } if (!ok) V('custom_rule', rule.entity, '*', pos, null, rule.description || rule.expression); });
    }
  }

  /* --- reconcile violations with the anomaly ledger --- */
  const ledgerAt = new Map(); // entity#pos → entries
  const touchedRefs = {}; // entity → Set(pk values) incl. parent links
  ledger.forEach((e) => {
    if (e.record_position != null) { const k = e.entity + '#' + e.record_position; if (!ledgerAt.has(k)) ledgerAt.set(k, []); ledgerAt.get(k).push(e); }
    (touchedRefs[e.entity] = touchedRefs[e.entity] || new Set()).add(e.record_ref);
    const ent0 = SF.findEntity(schema, e.entity); if (ent0 && e.field === SF.pkOf(ent0) && e.original_value != null) touchedRefs[e.entity].add(e.original_value);
    if (e._parent !== undefined && e._parent !== null) { const rel = SF.parentRel(schema, e.entity); if (rel) (touchedRefs[rel.parent] = touchedRefs[rel.parent] || new Set()).add(e._parent); }
  });
  const groupTouched = groupsOut.map((g) => g.positions.some((p) => ledgerAt.has(g.entity + '#' + p)));
  const groupOf = new Map(); groupsOut.forEach((g, gi) => g.positions.forEach((p) => groupOf.set(g.check + '|' + g.entity + '#' + p, gi)));
  const related = []; const unexpected = [];
  violations.forEach((v) => {
    const key = v.entity + '#' + v.pos;
    let isRel = ledgerAt.has(key);
    if (!isRel && (v.check === 'pk_unique' || v.check === 'unique_check')) { const gi = groupOf.get(v.check + '|' + key); isRel = gi != null && groupTouched[gi]; }
    if (!isRel && v.check === 'fk_exists') { const rel = (schema.relationships || []).find((x) => x.child === v.entity && x.childField === v.field); if (rel && touchedRefs[rel.parent] && touchedRefs[rel.parent].has(v.value)) isRel = true; }
    if (!isRel) { const ent = SF.findEntity(schema, v.entity); const pk = SF.pkOf(ent); const row = data[v.entity][v.pos]; if (pk && row && touchedRefs[v.entity] && touchedRefs[v.entity].has(row[pk])) isRel = true; }
    (isRel ? related : unexpected).push(v);
  });
  const violAt = new Map(); violations.forEach((v) => { const k = v.entity + '#' + v.pos; if (!violAt.has(k)) violAt.set(k, []); violAt.get(k).push(v); });
  const invalidEntries = ledger.filter((e) => e.case_class === 'invalid');
  const detected = []; const missed = [];
  invalidEntries.forEach((e) => {
    if (e.record_position == null) { missed.push(e); return; }
    const vs = violAt.get(e.entity + '#' + e.record_position) || [];
    (vs.length ? detected : missed).push(e);
  });
  // anomalies: never schema violations; additionally screened with a robust z-score
  const anomalous = ledger.filter((e) => e.case_class === 'anomalous');
  const flagged = anomalous.filter((e) => {
    if (e.defect_id !== 'value_outlier' || e.record_position == null) return false;
    const vals = (data[e.entity] || []).map((x) => x[e.field]).filter((v) => typeof v === 'number').sort((a, b) => a - b);
    if (!vals.length) return false;
    const med = vals[Math.floor(vals.length / 2)]; const dev = vals.map((v) => Math.abs(v - med)).sort((a, b) => a - b); const mad = dev[Math.floor(dev.length / 2)] || 1;
    return Math.abs(0.6745 * (e.injected_value - med) / mad) > 3.5;
  });
  const anomalyViolating = anomalous.filter((e) => e.record_position != null && (violAt.get(e.entity + '#' + e.record_position) || []).length && !invalidEntries.some((x) => x.entity === e.entity && x.record_position === e.record_position));
  const byCheck = {}; violations.forEach((v) => { byCheck[v.check] = (byCheck[v.check] || 0) + 1; });
  return { rowsChecked, violations, byCheck, related, unexpected, detected, missed, invalidEntries, anomalous, flagged, anomalyViolating, boundary: ledger.filter((e) => e.case_class === 'boundary') };
};

SF.CHECK_GROUPS = {
  schema: ['schema_conformance', 'field_present', 'not_null', 'not_blank', 'type_check', 'date_format', 'enum_domain', 'range_check', 'max_length', 'min_length', 'pattern_check'],
  referential: ['fk_exists'], unique: ['pk_unique', 'unique_check'], business: ['derived_rule', 'aggregate_rule', 'condition_rule', 'cross_field_rule', 'custom_rule'],
};

/** Build the quality report from validator output. Status reflects real results. */
SF.buildReport = (schema, data, ledger, val, repro, meta) => {
  const sec = (key, title, checks) => {
    const n = checks.reduce((s, c) => s + (val.byCheck[c] || 0), 0);
    const unexp = val.unexpected.filter((v) => checks.includes(v.check)).length;
    return { key, title, violations: n, expected: n - unexp, unexpected: unexp, status: unexp ? 'fail' : n ? 'warn' : 'pass',
      detail: unexp ? `${SF.fmt(unexp)} violation(s) not explained by the ledger` : n ? `${SF.fmt(n)} violation(s), all traced to injected cases` : 'No violations found' };
  };
  const det = val.invalidEntries.length ? val.detected.length / val.invalidEntries.length : 1;
  return {
    generated_by: 'SynthForge client validator (in-browser). Not verified by a backend service.',
    run_id: meta.runId, seed: meta.seed, rows_checked: val.rowsChecked, created_at: new Date().toISOString(),
    sections: [
      sec('schema', 'Schema conformance', SF.CHECK_GROUPS.schema),
      sec('referential', 'Referential integrity', SF.CHECK_GROUPS.referential),
      sec('unique', 'Unique constraint validation', SF.CHECK_GROUPS.unique),
      sec('business', 'Business rule validation', SF.CHECK_GROUPS.business),
      { key: 'expected', title: 'Expected defect detection', status: val.missed.length ? 'warn' : 'pass', violations: val.invalidEntries.length, detected: val.detected.length, missed: val.missed.length,
        detail: val.invalidEntries.length ? `${SF.fmt(val.detected.length)} of ${SF.fmt(val.invalidEntries.length)} injected invalid cases were caught by validation (${SF.pct(det * 100)})` : 'No invalid cases were injected' },
      { key: 'unexpected', title: 'Unexpected defects', status: val.unexpected.length ? 'fail' : 'pass', violations: val.unexpected.length, detail: val.unexpected.length ? `${SF.fmt(val.unexpected.length)} violation(s) on records that were not deliberately altered — review generation settings` : 'Every violation traces back to a ledger entry' },
      { key: 'anomalies', title: 'Valid anomalies', status: 'info', violations: val.anomalous.length, detail: `${SF.fmt(val.anomalous.length)} anomalous case(s) recorded; ${SF.fmt(val.flagged.length)} outlier(s) independently flagged by robust z-score. Anomalies are valid data, not schema violations.` + (val.anomalyViolating.length ? ` ${val.anomalyViolating.length} anomalous record(s) also break a constraint.` : '') },
      { key: 'repro', title: 'Reproducibility verification', status: repro ? (repro.match ? 'pass' : 'fail') : 'info', detail: repro ? (repro.match ? `Re-generated with seed ${meta.seed}: identical fingerprint ${repro.a}` : `Fingerprints differ (${repro.a} vs ${repro.b})`) : 'Not run' },
    ],
    breakdown: { by_check: val.byCheck, injected_invalid: val.invalidEntries.length, detected: val.detected.length, missed: val.missed.length, unexpected: val.unexpected.length, related_violations: val.related.length, anomalies: val.anomalous.length, boundary_cases: val.boundary.length },
    unexpected_samples: val.unexpected.slice(0, 50),
    missed_samples: val.missed.slice(0, 50).map((e) => ({ ledger_id: e.ledger_id, defect_id: e.defect_id, entity: e.entity, field: e.field })),
  };
};
