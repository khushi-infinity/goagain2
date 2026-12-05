/* ==========================================================================
   SynthForge — catalogues: types, semantics, defects, profiles, sample schemas
   ========================================================================== */
'use strict';

SF.TYPES = ['string', 'integer', 'decimal', 'boolean', 'date', 'datetime', 'enum', 'uuid'];
SF.isNum = (t) => t === 'integer' || t === 'decimal';
SF.isDate = (t) => t === 'date' || t === 'datetime';

SF.SEMANTICS = [
  'generic', 'identifier.customer', 'identifier.order', 'identifier.account', 'identifier.transaction', 'identifier.shipment', 'identifier.generic',
  'person.full_name', 'person.first_name', 'person.last_name', 'person.email', 'person.phone', 'person.age',
  'address.street', 'address.city', 'address.postal_code', 'address.country',
  'finance.currency_amount', 'finance.account_number', 'finance.currency_code', 'finance.merchant_category', 'finance.branch_code',
  'commerce.product_name', 'commerce.sku', 'commerce.quantity', 'commerce.unit_price',
  'logistics.carrier', 'logistics.weight_kg',
  'datetime.timestamp', 'datetime.date', 'code.status', 'text.description', 'boolean.flag', 'sequence.number',
];

/** Name-based semantic suggestions (shown as recommendations, never auto-confirmed). */
SF.SEMANTIC_RULES = [
  [/^e?mail(_address)?$|_email$/i, 'person.email'],
  [/^(full_?name|customer_name|name)$/i, 'person.full_name'],
  [/^first_?name$/i, 'person.first_name'], [/^last_?name|surname$/i, 'person.last_name'],
  [/phone|mobile/i, 'person.phone'], [/^age$/i, 'person.age'],
  [/(created|updated|modified)_(at|on|ts)|_ts$|timestamp/i, 'datetime.timestamp'],
  [/_date$|^date$|_on$/i, 'datetime.date'],
  [/balance|amount|total|price_total/i, 'finance.currency_amount'],
  [/unit_price|price$/i, 'commerce.unit_price'], [/quantity|qty/i, 'commerce.quantity'],
  [/^customer_id$/i, 'identifier.customer'], [/^order_id$/i, 'identifier.order'], [/^account_id$/i, 'identifier.account'],
  [/^(txn|transaction)_id$/i, 'identifier.transaction'], [/^shipment_id$/i, 'identifier.shipment'], [/(^id$|_id$|uuid)/i, 'identifier.generic'],
  [/city/i, 'address.city'], [/street|line1|address/i, 'address.street'], [/postal|zip/i, 'address.postal_code'], [/country/i, 'address.country'],
  [/currency/i, 'finance.currency_code'], [/merchant/i, 'finance.merchant_category'], [/branch/i, 'finance.branch_code'],
  [/product/i, 'commerce.product_name'], [/sku/i, 'commerce.sku'], [/carrier/i, 'logistics.carrier'], [/weight/i, 'logistics.weight_kg'],
  [/status|state$/i, 'code.status'], [/desc|notes|comment/i, 'text.description'], [/^is_|^has_|flag/i, 'boolean.flag'], [/seq|sequence/i, 'sequence.number'],
];
SF.suggestSemantic = (name) => { for (const [re, s] of SF.SEMANTIC_RULES) if (re.test(name)) return s; return null; };

/* ---------- canonical schema helpers ---------- */
SF.field = (name, type, o = {}) => ({
  id: SF.uid('f'), name, type,
  semantic: o.semantic || SF.suggestSemantic(name) || 'generic',
  semanticConfirmed: o.semantic ? true : false,
  required: o.required ?? false, nullable: o.nullable ?? !o.required, unique: o.unique ?? false, pk: o.pk ?? false,
  min: o.min ?? null, max: o.max ?? null, minLength: o.minLength ?? null, maxLength: o.maxLength ?? null,
  pattern: o.pattern ?? null, enum: o.enum ?? [], default: o.default ?? null, description: o.description ?? '',
  genPattern: o.genPattern ?? null,
});
SF.entity = (name, fields, o = {}) => ({ id: SF.uid('e'), name, description: o.description || '', fields });
SF.pkOf = (ent) => (ent.fields.find((f) => f.pk) || {}).name || null;
SF.findEntity = (schema, name) => schema && schema.entities.find((e) => e.name === name);
SF.findField = (ent, name) => ent && ent.fields.find((f) => f.name === name);
SF.fkOf = (schema, entName, fieldName) => (schema.relationships || []).find((r) => r.child === entName && r.childField === fieldName);
SF.ruleTargets = (schema) => new Set((schema.rules || []).filter((r) => r.enabled !== false && (r.type === 'derived' || r.type === 'aggregate')).map((r) => r.entity + '.' + r.target));
SF.schemaStats = (s) => {
  const fields = s.entities.reduce((n, e) => n + e.fields.length, 0);
  const constraints = s.entities.reduce((n, e) => n + e.fields.reduce((m, f) =>
    m + (f.required ? 1 : 0) + (f.unique ? 1 : 0) + (f.pk ? 1 : 0) + (f.min != null ? 1 : 0) + (f.max != null ? 1 : 0) + (f.maxLength != null ? 1 : 0) + (f.minLength != null ? 1 : 0) + (f.pattern ? 1 : 0) + (f.enum && f.enum.length ? 1 : 0), 0), 0);
  return { entities: s.entities.length, fields, relationships: (s.relationships || []).length, constraints, rules: (s.rules || []).length };
};
SF.makeSchema = (name, format, entities, relationships = [], rules = []) => ({
  canonical_version: '1.0', name, source_format: format, created_at: new Date().toISOString(),
  entities, relationships: relationships.map((r) => ({ id: SF.uid('rel'), cardinality: '1:N', optional: false, ...r })),
  rules: rules.map((r) => ({ id: SF.uid('rule'), enabled: true, ...r })), warnings: [], unsupported: [],
});

/* ---------- sample schemas ---------- */
SF.SAMPLES = {
  retail: () => SF.makeSchema('Retail Orders', 'sample', [
    SF.entity('customers', [
      SF.field('customer_id', 'integer', { pk: true, required: true, unique: true, semantic: 'identifier.customer' }),
      SF.field('full_name', 'string', { required: true, maxLength: 80 }),
      SF.field('email', 'string', { required: true, unique: true, maxLength: 120, pattern: '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$' }),
      SF.field('age', 'integer', { required: true, min: 18, max: 90 }),
      SF.field('account_type', 'enum', { required: true, enum: ['STANDARD', 'PREMIUM', 'BUSINESS'] }),
      SF.field('city', 'string', { required: false, maxLength: 60 }),
      SF.field('created_at', 'datetime', { required: true }),
    ], { description: 'Registered retail customers' }),
    SF.entity('orders', [
      SF.field('order_id', 'integer', { pk: true, required: true, unique: true, semantic: 'identifier.order' }),
      SF.field('customer_id', 'integer', { required: true, semantic: 'identifier.customer' }),
      SF.field('order_date', 'datetime', { required: true }),
      SF.field('status', 'enum', { required: true, enum: ['PLACED', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'RETURNED'] }),
      SF.field('payment_method', 'enum', { required: true, enum: ['CARD', 'UPI', 'NETBANKING', 'COD'] }),
      SF.field('delivered_at', 'datetime', { required: false, nullable: true }),
      SF.field('total_amount', 'decimal', { required: true, min: 0 }),
    ], { description: 'Customer orders' }),
    SF.entity('order_items', [
      SF.field('item_id', 'integer', { pk: true, required: true, unique: true }),
      SF.field('order_id', 'integer', { required: true, semantic: 'identifier.order' }),
      SF.field('sku', 'string', { required: true, pattern: '^SKU-\\d{5}$', genPattern: 'SKU-#####' }),
      SF.field('product_name', 'string', { required: true, maxLength: 100 }),
      SF.field('quantity', 'integer', { required: true, min: 1, max: 10 }),
      SF.field('unit_price', 'decimal', { required: true, min: 1, max: 2500 }),
      SF.field('line_total', 'decimal', { required: true, min: 0 }),
    ], { description: 'Line items for each order' }),
  ], [
    { parent: 'customers', parentField: 'customer_id', child: 'orders', childField: 'customer_id', cardinality: '1:N' },
    { parent: 'orders', parentField: 'order_id', child: 'order_items', childField: 'order_id', cardinality: '1:N' },
  ], [
    { type: 'derived', entity: 'order_items', target: 'line_total', expression: 'quantity * unit_price', description: 'Line total equals quantity × unit price' },
    { type: 'aggregate', entity: 'orders', target: 'total_amount', expression: 'SUM(order_items.line_total)', description: 'Order total equals the sum of its line totals' },
    { type: 'condition', entity: 'orders', when: { field: 'status', op: '=', value: 'DELIVERED' }, then: { field: 'delivered_at', op: 'not_null', value: '' }, description: 'Delivered orders must have a delivery timestamp' },
    { type: 'condition', entity: 'orders', when: { field: 'status', op: 'in', value: 'PLACED,CANCELLED' }, then: { field: 'delivered_at', op: 'is_null', value: '' }, description: 'Undelivered orders cannot have a delivery timestamp' },
    { type: 'cross_field', entity: 'orders', left: 'delivered_at', op: '>=', right: 'order_date', description: 'Delivery happens on or after the order date' },
  ]),

  banking: () => SF.makeSchema('Banking Transactions', 'sample', [
    SF.entity('accounts', [
      SF.field('account_id', 'string', { pk: true, required: true, unique: true, pattern: '^ACC-\\d{8}$', genPattern: 'ACC-########', semantic: 'identifier.account' }),
      SF.field('customer_name', 'string', { required: true, maxLength: 80, semantic: 'person.full_name' }),
      SF.field('account_type', 'enum', { required: true, enum: ['CHECKING', 'SAVINGS', 'CREDIT'] }),
      SF.field('branch_code', 'string', { required: true, pattern: '^BR\\d{4}$', genPattern: 'BR####' }),
      SF.field('opened_on', 'date', { required: true }),
      SF.field('balance', 'decimal', { required: true, min: 0, max: 250000 }),
      SF.field('currency', 'enum', { required: true, enum: ['USD', 'EUR', 'GBP'] }),
    ]),
    SF.entity('transactions', [
      SF.field('txn_id', 'uuid', { pk: true, required: true, unique: true, semantic: 'identifier.transaction' }),
      SF.field('account_id', 'string', { required: true, semantic: 'identifier.account' }),
      SF.field('txn_type', 'enum', { required: true, enum: ['DEBIT', 'CREDIT', 'TRANSFER', 'FEE'] }),
      SF.field('amount', 'decimal', { required: true, min: 0.01, max: 20000 }),
      SF.field('txn_ts', 'datetime', { required: true }),
      SF.field('channel', 'enum', { required: true, enum: ['ATM', 'ONLINE', 'BRANCH', 'MOBILE'] }),
      SF.field('merchant_category', 'string', { required: false, maxLength: 40 }),
      SF.field('status', 'enum', { required: true, enum: ['POSTED', 'PENDING', 'REVERSED'] }),
    ]),
  ], [
    { parent: 'accounts', parentField: 'account_id', child: 'transactions', childField: 'account_id', cardinality: '1:N' },
  ], [
    { type: 'condition', entity: 'transactions', when: { field: 'txn_type', op: '=', value: 'FEE' }, then: { field: 'channel', op: '=', value: 'ONLINE' }, description: 'Fees are always posted through the online channel' },
  ]),

  shipment: () => SF.makeSchema('Shipment Events', 'sample', [
    SF.entity('shipments', [
      SF.field('shipment_id', 'string', { pk: true, required: true, unique: true, pattern: '^SHP-\\d{6}$', genPattern: 'SHP-######', semantic: 'identifier.shipment' }),
      SF.field('origin_city', 'string', { required: true, semantic: 'address.city' }),
      SF.field('destination_city', 'string', { required: true, semantic: 'address.city' }),
      SF.field('carrier', 'enum', { required: true, enum: ['BLUEDART', 'DHL', 'FEDEX', 'UPS'] }),
      SF.field('weight_kg', 'decimal', { required: true, min: 0.1, max: 500 }),
      SF.field('created_at', 'datetime', { required: true }),
    ]),
    SF.entity('shipment_events', [
      SF.field('event_id', 'integer', { pk: true, required: true, unique: true }),
      SF.field('shipment_id', 'string', { required: true, semantic: 'identifier.shipment' }),
      SF.field('event_type', 'enum', { required: true, enum: ['CREATED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED'] }),
      SF.field('event_ts', 'datetime', { required: true }),
      SF.field('location', 'string', { required: true, semantic: 'address.city' }),
      SF.field('sequence_no', 'integer', { required: true, min: 1, max: 20 }),
    ]),
  ], [
    { parent: 'shipments', parentField: 'shipment_id', child: 'shipment_events', childField: 'shipment_id', cardinality: '1:N' },
  ]),

  customer_api: () => SF.makeSchema('Customer API', 'sample', [
    SF.entity('customers', [
      SF.field('id', 'uuid', { pk: true, required: true, unique: true, semantic: 'identifier.customer' }),
      SF.field('first_name', 'string', { required: true, maxLength: 40 }),
      SF.field('last_name', 'string', { required: true, maxLength: 40 }),
      SF.field('email', 'string', { required: true, unique: true, pattern: '^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$' }),
      SF.field('phone', 'string', { required: false, maxLength: 20 }),
      SF.field('status', 'enum', { required: true, enum: ['ACTIVE', 'SUSPENDED', 'CLOSED'] }),
      SF.field('created_at', 'datetime', { required: true }),
    ]),
    SF.entity('addresses', [
      SF.field('address_id', 'integer', { pk: true, required: true, unique: true }),
      SF.field('customer_id', 'uuid', { required: true, semantic: 'identifier.customer' }),
      SF.field('line1', 'string', { required: true, maxLength: 120, semantic: 'address.street' }),
      SF.field('city', 'string', { required: true }),
      SF.field('postal_code', 'string', { required: true, pattern: '^\\d{5}$', genPattern: '#####' }),
      SF.field('country', 'enum', { required: true, enum: ['US', 'IN', 'GB'] }),
      SF.field('is_primary', 'boolean', { required: true }),
    ]),
  ], [
    { parent: 'customers', parentField: 'id', child: 'addresses', childField: 'customer_id', cardinality: '1:N' },
  ]),
};
SF.SAMPLE_META = [
  { key: 'retail', name: 'Retail Orders', desc: 'Customers, orders and line items with derived totals', icon: 'box', useCase: 'relational_etl' },
  { key: 'banking', name: 'Banking Transactions', desc: 'Accounts and posted card / transfer transactions', icon: 'database', useCase: 'data_pipeline' },
  { key: 'shipment', name: 'Shipment Events', desc: 'Shipments and their tracking event stream', icon: 'pipeline', useCase: 'data_pipeline' },
  { key: 'customer_api', name: 'Customer API', desc: 'REST customer resource with nested addresses', icon: 'api', useCase: 'api_testing' },
];

/* ---------- workflow vocab ---------- */
SF.USE_CASES = [
  { key: 'relational_etl', name: 'Relational ETL Testing', desc: 'Validate loads, joins and transformations across related tables.', icon: 'database' },
  { key: 'api_testing', name: 'API Testing', desc: 'Exercise request/response contracts with valid and malformed payloads.', icon: 'api' },
  { key: 'data_pipeline', name: 'Data Pipeline Testing', desc: 'Stress streaming & batch pipelines with late, duplicate or drifting data.', icon: 'pipeline' },
  { key: 'web_app', name: 'Web Application Testing', desc: 'Seed realistic fixtures for UI, form and integration tests.', icon: 'globe' },
];
SF.FORMATS = [
  { key: 'json_schema', name: 'JSON Schema', desc: 'Draft-07 / 2020-12 object schemas with definitions.', ext: ['.json'], icon: 'json' },
  { key: 'openapi', name: 'OpenAPI', desc: 'OpenAPI 3.x component schemas in YAML or JSON.', ext: ['.yaml', '.yml', '.json'], icon: 'api' },
  { key: 'sql', name: 'SQL DDL', desc: 'CREATE TABLE statements with keys and checks.', ext: ['.sql', '.ddl', '.txt'], icon: 'database' },
  { key: 'csv_dict', name: 'CSV + Data Dictionary', desc: 'A CSV header template plus a field dictionary.', ext: ['.csv'], icon: 'table' },
  { key: 'canonical', name: 'Canonical Metadata JSON', desc: 'SynthForge’s own canonical representation.', ext: ['.json'], icon: 'layers' },
];
SF.DISTRIBUTIONS = {
  auto: 'Automatic (recommended)', uniform: 'Uniform', normal: 'Normal / Gaussian', weighted: 'Weighted categorical', skewed: 'Skewed',
  sequential: 'Sequential', constant: 'Constant', pattern: 'Pattern-based', relationship: 'Relationship-based',
};
SF.distOptions = (f, isFk) => {
  if (isFk) return ['relationship'];
  if (f.pk) return ['auto', 'sequential', 'pattern'];
  if (SF.isNum(f.type)) return ['auto', 'uniform', 'normal', 'skewed', 'sequential', 'constant'];
  if (f.type === 'enum') return ['auto', 'weighted', 'uniform', 'constant'];
  if (f.type === 'boolean') return ['auto', 'weighted', 'constant'];
  if (SF.isDate(f.type)) return ['auto', 'uniform', 'skewed', 'sequential'];
  if (f.type === 'uuid') return ['auto'];
  return ['auto', 'pattern', 'constant', 'weighted'];
};
SF.LOCALES = [['en-US', 'English (United States)'], ['en-IN', 'English (India)'], ['en-GB', 'English (United Kingdom)'], ['de-DE', 'Deutsch (Deutschland)']];
SF.OUTPUTS = [['csv', 'CSV'], ['json', 'JSON'], ['jsonl', 'JSONL']];

/* ---------- defect catalogue ---------- */
const numF = (f) => SF.isNum(f.type) && !f.pk;
const strF = (f) => (f.type === 'string') && !f.pk;
SF.DEFECT_CATEGORIES = ['BOUNDARY', 'COMPLETENESS', 'VALIDITY', 'UNIQUENESS', 'REFERENTIAL INTEGRITY', 'BUSINESS CONSISTENCY', 'STATISTICAL ANOMALIES', 'TEMPORAL AND PIPELINE'];
SF.DEFECTS = [
  { type: 'boundary_values', name: 'Boundary values', cat: 'BOUNDARY', cls: 'boundary', check: 'range_check (expected to pass)', desc: 'Set values exactly on the declared min/max or length limits.',
    applies: (f) => !f.pk && ((SF.isNum(f.type) && (f.min != null || f.max != null)) || (f.type === 'string' && f.maxLength != null)),
    params: [{ key: 'edge', label: 'Edge', type: 'select', options: [['both', 'Min and max'], ['min', 'Minimum only'], ['max', 'Maximum only']], def: 'both' }] },
  { type: 'null_values', name: 'Null values', cat: 'COMPLETENESS', cls: 'invalid', check: 'not_null', desc: 'Replace required values with NULL or an empty string.',
    applies: (f) => !f.pk && (f.required || f.nullable === false),
    params: [{ key: 'nullStyle', label: 'Null representation', type: 'select', options: [['null', 'NULL'], ['empty', 'Empty string ""']], def: 'null' }] },
  { type: 'blank_strings', name: 'Blank strings', cat: 'COMPLETENESS', cls: 'invalid', check: 'not_blank', desc: 'Whitespace-only text in required string fields.',
    applies: (f) => (f.type === 'string' || f.type === 'enum') && !f.pk && f.required,
    params: [{ key: 'ws', label: 'Whitespace', type: 'select', options: [['spaces', 'Spaces "   "'], ['tabs', 'Tab / newline']], def: 'spaces' }] },
  { type: 'missing_fields', name: 'Missing fields', cat: 'COMPLETENESS', cls: 'invalid', check: 'field_present', desc: 'Drop the key entirely from the record.',
    applies: (f) => !f.pk && f.required, params: [] },
  { type: 'invalid_type', name: 'Invalid data types', cat: 'VALIDITY', cls: 'invalid', check: 'type_check', desc: 'Put text into numeric, boolean or date fields.',
    applies: (f) => !f.pk && (SF.isNum(f.type) || f.type === 'boolean' || SF.isDate(f.type)),
    params: [{ key: 'token', label: 'Injected token', type: 'text', def: 'N/A' }] },
  { type: 'malformed_date', name: 'Malformed dates', cat: 'VALIDITY', cls: 'invalid', check: 'date_format', desc: 'Impossible or wrongly formatted dates.',
    applies: (f) => SF.isDate(f.type) && !f.pk,
    params: [{ key: 'style', label: 'Malformation', type: 'select', options: [['impossible', 'Impossible date (2026-13-45)'], ['format', 'Wrong format (31/12/2026)'], ['text', 'Free text ("yesterday")']], def: 'impossible' }] },
  { type: 'invalid_enum', name: 'Invalid enum values', cat: 'VALIDITY', cls: 'invalid', check: 'enum_domain', desc: 'Values outside the allowed set.',
    applies: (f) => f.type === 'enum' && !f.pk, params: [{ key: 'token', label: 'Injected value', type: 'text', def: 'UNKNOWN' }] },
  { type: 'out_of_range', name: 'Out-of-range values', cat: 'VALIDITY', cls: 'invalid', check: 'range_check', desc: 'Numbers below the minimum or above the maximum.',
    applies: (f) => numF(f) && (f.min != null || f.max != null),
    params: [{ key: 'direction', label: 'Direction', type: 'select', options: [['both', 'Below min and above max'], ['above', 'Above max'], ['below', 'Below min']], def: 'both' },
      { key: 'spread', label: 'Injected distance beyond bound (%)', type: 'number', def: 25 }] },
  { type: 'excessive_length', name: 'Excessive string length', cat: 'VALIDITY', cls: 'invalid', check: 'max_length', desc: 'Strings longer than the maximum length.',
    applies: (f) => strF(f) && f.maxLength != null, params: [{ key: 'overBy', label: 'Characters over the limit', type: 'number', def: 20 }] },
  { type: 'illegal_chars', name: 'Illegal characters', cat: 'VALIDITY', cls: 'invalid', check: 'pattern_check', desc: 'Control characters and markup inside patterned text.',
    applies: (f) => strF(f) && !!f.pattern, params: [{ key: 'chars', label: 'Characters to inject', type: 'text', def: '<>;§' }] },
  { type: 'duplicate_records', name: 'Duplicate records', cat: 'UNIQUENESS', cls: 'invalid', check: 'pk_unique', desc: 'Exact copies of existing rows appended to the entity.', recordLevel: true, params: [] },
  { type: 'duplicate_pk', name: 'Duplicate primary keys', cat: 'UNIQUENESS', cls: 'invalid', check: 'pk_unique', desc: 'Different rows sharing the same primary key.',
    applies: (f) => f.pk, params: [{ key: 'refExisting', label: 'Reference existing records', type: 'bool', def: true }] },
  { type: 'duplicate_unique', name: 'Duplicate unique values', cat: 'UNIQUENESS', cls: 'invalid', check: 'unique_check', desc: 'Collisions in UNIQUE columns such as email.',
    applies: (f) => f.unique && !f.pk, params: [] },
  { type: 'broken_fk', name: 'Broken foreign keys', cat: 'REFERENTIAL INTEGRITY', cls: 'invalid', check: 'fk_exists', desc: 'References to parent keys that do not exist.',
    applies: (f, ent, schema) => !!SF.fkOf(schema, ent.name, f.name),
    params: [{ key: 'strategy', label: 'Invalid reference', type: 'select', options: [['nonexistent', 'Never-existing key'], ['deleted', 'Key of a “deleted” parent']], def: 'nonexistent' }] },
  { type: 'orphan_records', name: 'Orphan records', cat: 'REFERENTIAL INTEGRITY', cls: 'invalid', check: 'fk_exists', desc: 'New child rows whose parent never existed.', recordLevel: true,
    appliesEntity: (ent, schema) => (schema.relationships || []).some((r) => r.child === ent.name), params: [] },
  { type: 'incorrect_derived', name: 'Incorrect derived values', cat: 'BUSINESS CONSISTENCY', cls: 'invalid', check: 'derived_rule', desc: 'Derived fields that no longer match their formula.',
    applies: (f, ent, schema) => (schema.rules || []).some((r) => r.type === 'derived' && r.entity === ent.name && r.target === f.name),
    params: [{ key: 'deviation', label: 'Deviation (%)', type: 'number', def: 15 }] },
  { type: 'invalid_combination', name: 'Invalid field combinations', cat: 'BUSINESS CONSISTENCY', cls: 'invalid', check: 'condition_rule', desc: 'Records breaking a conditional business rule.', recordLevel: true,
    appliesEntity: (ent, schema) => (schema.rules || []).some((r) => r.type === 'condition' && r.entity === ent.name), params: [] },
  { type: 'inconsistent_totals', name: 'Inconsistent totals', cat: 'BUSINESS CONSISTENCY', cls: 'invalid', check: 'aggregate_rule', desc: 'Parent totals that disagree with their children.',
    applies: (f, ent, schema) => (schema.rules || []).some((r) => r.type === 'aggregate' && r.entity === ent.name && r.target === f.name),
    params: [{ key: 'deviation', label: 'Deviation (%)', type: 'number', def: 10 }] },
  { type: 'value_outlier', name: 'Value outliers', cat: 'STATISTICAL ANOMALIES', cls: 'anomalous', check: 'zscore_monitor', desc: 'Extreme but technically valid numeric values.',
    applies: numF,
    params: [{ key: 'severity', label: 'Anomaly severity', type: 'select', options: [['mild', 'Mild (≈3σ)'], ['strong', 'Strong (≈5σ)'], ['extreme', 'Extreme (≈8σ)']], def: 'strong' },
      { key: 'side', label: 'Statistical strategy', type: 'select', options: [['high', 'High tail'], ['low', 'Low tail'], ['both', 'Both tails']], def: 'high' }] },
  { type: 'distribution_shift', name: 'Distribution shifts', cat: 'STATISTICAL ANOMALIES', cls: 'anomalous', check: 'drift_monitor', desc: 'A block of records whose mean drifts.',
    applies: numF, params: [{ key: 'factor', label: 'Shift factor (×)', type: 'number', def: 1.6 }] },
  { type: 'volume_spike', name: 'Volume spikes', cat: 'STATISTICAL ANOMALIES', cls: 'anomalous', check: 'volume_monitor', desc: 'Burst of extra valid records on a single day.', recordLevel: true,
    appliesEntity: (ent) => ent.fields.some((f) => SF.isDate(f.type)), params: [] },
  { type: 'late_arriving', name: 'Late-arriving events', cat: 'TEMPORAL AND PIPELINE', cls: 'anomalous', check: 'freshness_monitor', desc: 'Events stamped days earlier than their batch.',
    applies: (f) => SF.isDate(f.type) && !f.pk, params: [{ key: 'days', label: 'Lateness (days)', type: 'number', def: 14 }] },
  { type: 'out_of_order', name: 'Out-of-order events', cat: 'TEMPORAL AND PIPELINE', cls: 'anomalous', check: 'ordering_monitor', desc: 'Neighbouring timestamps swapped.',
    applies: (f) => SF.isDate(f.type) && !f.pk, params: [] },
  { type: 'missing_batches', name: 'Missing batches', cat: 'TEMPORAL AND PIPELINE', cls: 'anomalous', check: 'completeness_monitor', desc: 'Records for a time window removed entirely.', recordLevel: true,
    appliesEntity: (ent) => ent.fields.some((f) => SF.isDate(f.type)), params: [] },
  { type: 'timestamp_gaps', name: 'Timestamp gaps', cat: 'TEMPORAL AND PIPELINE', cls: 'anomalous', check: 'continuity_monitor', desc: 'A block of timestamps pushed forward, leaving a gap.',
    applies: (f) => SF.isDate(f.type) && !f.pk, params: [{ key: 'hours', label: 'Gap (hours)', type: 'number', def: 48 }] },
  { type: 'schema_drift', name: 'Schema drift', cat: 'TEMPORAL AND PIPELINE', cls: 'invalid', check: 'schema_conformance', desc: 'Unexpected or renamed columns appear in records.', recordLevel: true,
    params: [{ key: 'mode', label: 'Drift type', type: 'select', options: [['add', 'Add unexpected column'], ['rename', 'Rename a required column']], def: 'add' }] },
];
SF.defectDef = (type) => SF.DEFECTS.find((d) => d.type === type);
SF.CLS_META = {
  valid: { label: 'Valid', chip: 'green', color: 'var(--c-valid)' },
  invalid: { label: 'Invalid', chip: 'coral', color: 'var(--c-invalid)' },
  anomalous: { label: 'Anomalous', chip: 'amber', color: 'var(--c-anom)' },
  boundary: { label: 'Boundary', chip: 'blue', color: 'var(--c-bound)' },
};

/* ---------- testing profiles ---------- */
SF.PROFILES = [
  { key: 'all_valid', name: 'All Valid', icon: 'checkCircle', desc: 'Clean, constraint-respecting data only.', mix: [100, 0, 0], defects: [] },
  { key: 'boundary', name: 'Boundary Testing', icon: 'ruler', desc: 'Values that sit exactly on declared limits.', mix: [100, 0, 0], defects: ['boundary_values', 'boundary_values'] },
  { key: 'negative', name: 'Negative Testing', icon: 'ban', desc: 'Invalid payloads that systems must reject.', mix: [60, 40, 0], defects: ['null_values', 'invalid_enum', 'out_of_range', 'broken_fk', 'malformed_date'] },
  { key: 'mixed', name: 'Mixed Quality', icon: 'mix', desc: 'Mostly clean with a realistic mix of defects.', mix: [85, 10, 5], defects: ['null_values', 'out_of_range', 'duplicate_pk', 'value_outlier'] },
  { key: 'sparse', name: 'Sparse Data', icon: 'sparse', desc: 'Missing values, blanks and dropped keys.', mix: [75, 25, 0], defects: ['null_values', 'blank_strings', 'missing_fields'] },
  { key: 'anomaly', name: 'Anomaly Rich', icon: 'activity', desc: 'Outliers, drifts and temporal surprises.', mix: [70, 5, 25], defects: ['value_outlier', 'distribution_shift', 'late_arriving', 'volume_spike', 'null_values'] },
  { key: 'high_volume', name: 'High Volume', icon: 'bars', desc: 'Scale entity volumes ×5 with light defects.', mix: [95, 3, 2], defects: ['null_values', 'value_outlier'], scale: 5 },
  { key: 'schema_drift', name: 'Schema Drift', icon: 'drift', desc: 'Columns appear, vanish or get renamed.', mix: [90, 10, 0], defects: ['schema_drift', 'missing_fields'] },
  { key: 'custom', name: 'Custom Scenario', icon: 'sliders', desc: 'Start empty and compose your own.', mix: null, defects: null },
];

/* ---------- example files per format (to try the importers) ---------- */
SF.EXAMPLE_FILES = {
  json_schema: { name: 'payments.schema.json', text: JSON.stringify({
    $schema: 'https://json-schema.org/draft/2020-12/schema', title: 'Payments', type: 'object',
    $defs: {
      Merchant: { type: 'object', required: ['merchant_id', 'name', 'country'], properties: {
        merchant_id: { type: 'string', pattern: '^MER-[0-9]{6}$' }, name: { type: 'string', maxLength: 80 },
        country: { type: 'string', enum: ['US', 'IN', 'GB', 'DE'] }, onboarded_at: { type: 'string', format: 'date-time' } } },
      Payment: { type: 'object', required: ['payment_id', 'merchant_id', 'amount', 'currency', 'status', 'created_at'], properties: {
        payment_id: { type: 'string', format: 'uuid' }, merchant_id: { type: 'string', 'x-references': 'Merchant.merchant_id' },
        amount: { type: 'number', minimum: 0.5, maximum: 50000 }, currency: { type: 'string', enum: ['USD', 'INR', 'GBP', 'EUR'] },
        status: { type: 'string', enum: ['AUTHORIZED', 'CAPTURED', 'REFUNDED', 'FAILED'] }, card_last4: { type: 'string', pattern: '^[0-9]{4}$' },
        customer_email: { type: 'string', format: 'email' }, created_at: { type: 'string', format: 'date-time' },
        metadata: { oneOf: [{ type: 'object' }, { type: 'null' }] } } },
    },
  }, null, 2) },
  openapi: { name: 'customer-api.yaml', text: `openapi: 3.0.3
info:
  title: Customer API
  version: 1.4.0
paths: {}
components:
  schemas:
    Customer:
      type: object
      required: [id, email, status]
      properties:
        id:
          type: string
          format: uuid
        full_name:
          type: string
          maxLength: 80
        email:
          type: string
          format: email
        status:
          type: string
          enum: [ACTIVE, SUSPENDED, CLOSED]
        created_at:
          type: string
          format: date-time
    Address:
      type: object
      required: [address_id, customer, city]
      properties:
        address_id:
          type: integer
          minimum: 1
        customer:
          $ref: '#/components/schemas/Customer'
        city:
          type: string
        postal_code:
          type: string
          pattern: '^[0-9]{5}$'
        tags:
          type: array
          items:
            type: string
` },
  sql: { name: 'retail_dw.sql', text: `-- Retail warehouse staging tables
CREATE TABLE customers (
  customer_id   INTEGER PRIMARY KEY,
  full_name     VARCHAR(80)  NOT NULL,
  email         VARCHAR(120) NOT NULL UNIQUE,
  age           INTEGER CHECK (age BETWEEN 18 AND 90),
  account_type  VARCHAR(10) NOT NULL CHECK (account_type IN ('STANDARD','PREMIUM','BUSINESS')),
  created_at    TIMESTAMP NOT NULL
);

CREATE TABLE orders (
  order_id      BIGINT PRIMARY KEY,
  customer_id   INTEGER NOT NULL REFERENCES customers(customer_id),
  order_date    TIMESTAMP NOT NULL,
  status        VARCHAR(12) NOT NULL CHECK (status IN ('PLACED','SHIPPED','DELIVERED','CANCELLED')),
  total_amount  DECIMAL(12,2) NOT NULL CHECK (total_amount >= 0)
);

CREATE TABLE order_items (
  item_id       BIGINT PRIMARY KEY,
  order_id      BIGINT NOT NULL,
  sku           CHAR(9) NOT NULL,
  quantity      SMALLINT NOT NULL CHECK (quantity > 0),
  unit_price    NUMERIC(10,2) NOT NULL,
  line_total    NUMERIC(12,2) NOT NULL,
  CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
  CONSTRAINT chk_line CHECK (line_total = quantity * unit_price)
);

CREATE INDEX idx_orders_customer ON orders(customer_id);
` },
  csv_dict: { name: 'loans_template.csv', text: 'loan_id,borrower_name,principal,interest_rate,term_months,disbursed_on,status\nLN-000001,Asha Rao,250000.00,8.75,60,2026-03-14,ACTIVE\n',
    dictName: 'loans_dictionary.csv',
    dict: 'field_name,data_type,required,unique,min,max,max_length,allowed_values,pattern,description\nloan_id,string,yes,yes,,,,,^LN-\\d{6}$,Loan identifier\nborrower_name,string,yes,no,,,80,,,Borrower full name\nprincipal,decimal,yes,no,10000,5000000,,,,Principal amount\ninterest_rate,decimal,yes,no,4.5,24,,,,Annual interest rate in percent\nterm_months,integer,yes,no,6,360,,,,Loan tenure\ndisbursed_on,date,yes,no,,,,,,Disbursal date\nstatus,enum,yes,no,,,,ACTIVE|CLOSED|DEFAULTED|RESTRUCTURED,,Loan status\n' },
  canonical: { name: 'shipments.canonical.json', text: '' },
};
