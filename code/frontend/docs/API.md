# SynthForge backend API contract

The frontend has finished its side of this contract. The backend needs to implement the endpoints below. The machine-readable version is `openapi.yaml`.

**Base URL:** `/api/v1` by default. To change it, edit `<meta name="synthforge-api-base">` in `index.template.html`, or set `window.SYNTHFORGE_API_BASE` before the app loads. Requests and responses use JSON unless noted otherwise.

## Flow

1. The user imports a schema (step 1) and reviews it (step 2). Conversion to the canonical schema runs in the browser, so nothing is sent yet.
2. The user configures volumes (step 3) and the testing profile (step 4), then reviews the plan (step 5).
3. **Generate Synthetic Dataset** sends **one** request that contains everything: the original schema files, the canonical schema, `generation_config` and `profile`.
4. The frontend polls the job until it reaches `completed` or `failed`, then shows the summary and downloads in step 6.

**Upload Configuration Generation** makes no network call. It downloads `generation_config.json` and `profile.json` as a zip. These two files are exactly the `generation_config` and `profile` objects in the request body.

## `POST /generation-jobs`

This endpoint submits a generation job.

### Request body

```json
{
  "request_id": "req_k2j9x1a",
  "submitted_at": "2026-12-06T10:15:00.000Z",
  "client": { "app": "synthforge-web", "version": "1.0" },
  "project": { "id": "prj_abc", "name": "Retail Order ETL Testing", "description": "", "use_case": "relational_etl" },
  "schema": {
    "source": "import",
    "source_format": "sql",
    "source_files": [ { "role": "schema", "filename": "retail_dw.sql", "content": "CREATE TABLE …" } ],
    "canonical": { "canonical_version": "1.0", "name": "…", "entities": [], "relationships": [], "rules": [] }
  },
  "generation_config": { },
  "profile": { }
}
```

**Values for `schema.source`:**

| Value | Meaning |
|---|---|
| `import` | The schema came from an uploaded or pasted file. |
| `sample` | The schema is one of the built-in samples. |
| `manual` | The user built the schema by hand. |

`source_files` is empty unless `source` is `import`.

**Values for `role` in `source_files`:**

| Value | Meaning |
|---|---|
| `schema` | The schema file itself. |
| `data_template` | The CSV template, for the CSV + data dictionary format. |
| `data_dictionary` | The dictionary CSV, for the same format. |

**Values for `source_format`:** `json_schema`, `openapi`, `sql`, `csv_dict` or `canonical`.

### `generation_config`

This object is the same as `generation_config.json`.

```json
{
  "config_version": "1.0",
  "project": { "name": "…", "description": "", "use_case": "relational_etl" },
  "schema_ref": { "name": "Retail Orders", "source_format": "sql", "canonical_version": "1.0", "fingerprint": "9f2c…" },
  "random_seed": 20261205,
  "locale": "en-US",
  "date_range": { "start": "2026-01-01", "end": "2026-11-30" },
  "seasonality": "none",
  "output_formats": ["csv", "json"],
  "total_records": 13000,
  "entities": [
    { "entity": "customers", "volume_mode": "fixed", "count": 1000, "resolved_count": 1000 },
    { "entity": "orders", "volume_mode": "ratio", "parent_entity": "customers", "records_per_parent": 3, "resolved_count": 3000 }
  ],
  "distributions": [
    { "entity": "customers", "field": "age", "distribution": "normal", "params": { "mean": 45, "std": 12 } },
    { "entity": "orders", "field": "customer_id", "distribution": "relationship", "params": { "parent_entity": "customers", "parent_field": "customer_id" } }
  ]
}
```

**Values for `distribution`:** `auto`, `uniform`, `normal`, `weighted`, `skewed`, `sequential`, `constant`, `pattern` or `relationship`. `auto` means the backend picks a sensible distribution from the field's type and semantic type.

### `profile`

This object is the same as `profile.json`.

```json
{
  "profile_version": "1.0",
  "pack_id": "PK-4A9BC68E",
  "profile": "mixed",
  "profile_name": "Mixed Quality",
  "random_seed": 20261205,
  "quality_mix": { "valid_pct": 85, "invalid_pct": 10, "anomalous_pct": 5 },
  "rules": [
    {
      "config_rule_id": "def_qf8rycp",
      "defect_id": "null_values",
      "defect_name": "Null values",
      "case_class": "invalid",
      "category": "COMPLETENESS",
      "enabled": true,
      "target": { "entity": "customers", "field": "email" },
      "targeting": { "mode": "count", "value": 50, "resolved_count": 50 },
      "selection": { "strategy": "random", "condition": null },
      "params": { "nullStyle": "null" },
      "expected_check": "not_null",
      "allow_overlap": false,
      "preserve_constraints": true
    }
  ]
}
```

**Values for `case_class`:**

| Value | Meaning |
|---|---|
| `invalid` | The record must fail validation. |
| `anomalous` | The record is valid but statistically unusual. |
| `boundary` | The value sits exactly on a declared limit. |

**`target.field`** is `*` for record-level defects, such as duplicate records, orphan records, volume spikes, missing batches and schema drift.

**`selection.strategy`** is `random`, `first`, `last` or `conditional`. When it is `conditional`, `condition` holds `{ field, op, value }`.

**`pack_id` and `config_rule_id`** should be copied into the anomaly ledger columns with the same names, so every ledger row traces back to the rule that produced it.

### Responses

| Status | Body |
|---|---|
| `202` | `{ "job_id": "job_123", "status": "queued" }` |
| `400` / `422` | `{ "message": "…", "details": { … } }`. The UI shows `message`, plus `details` formatted as JSON. |

If a synchronous backend has already finished the job, it can reply with `status: "completed"` and the full job object, and the UI skips polling.

## `GET /generation-jobs/{job_id}`

This endpoint returns the job's status. The UI calls it every 2 seconds.

```json
{
  "job_id": "job_123",
  "status": "running",
  "progress": 0.5,
  "stage": "Generating records"
}
```

**Values for `status`:**

| Value | What the UI does |
|---|---|
| `queued` | Keeps polling. |
| `running` | Keeps polling and shows `progress` (0–1) and `stage`. |
| `completed` | Stops polling and shows the results. |
| `failed` | Stops polling and shows `error`. |

When the job is `completed`, the response should also include:

```json
{
  "summary": {
    "records_generated": 13000, "entities_generated": 3, "duration_ms": 4200,
    "schema_validation_status": "passed", "defects_injected": 1300, "defects_detected": 1300
  },
  "quality_report": {
    "generated_by": "SynthForge backend validator", "rows_checked": 13000, "created_at": "…",
    "sections": [ { "key": "schema", "title": "Schema conformance", "status": "pass", "detail": "No violations found" } ]
  },
  "artifacts": [
    { "artifact_id": "a1", "name": "dataset.json", "label": "Synthetic Dataset (JSON)", "type": "json", "size_bytes": 900000, "url": "optional absolute URL" }
  ],
  "bundle_url": "optional absolute URL"
}
```

**Values for `quality_report.sections[].status`:** `pass`, `warn`, `fail` or `info`.

**Artifacts to return:**

| Artifact | File |
|---|---|
| Dataset as CSV | A zip with one CSV per entity |
| Dataset as JSON | One JSON file |
| Dataset as JSONL | One JSONL file |
| Canonical schema | JSON |
| Anomaly ledger | CSV |
| Quality report | JSON |
| Generation manifest | JSON |
| Generation configuration | JSON |

## `GET /generation-jobs/{job_id}/artifacts/{artifact_id}`

This endpoint returns the artifact's file bytes. The UI uses it when an artifact has no `url`.

## `GET /generation-jobs/{job_id}/bundle`

This endpoint returns all artifacts in one zip. The UI uses it when the job has no `bundle_url`.

## Anomaly ledger columns

`ledger_id, pack_id, config_rule_id, case_class, defect_id, entity, record_ref, record_position, field, original_value, injected_value, expected_check, notes`

## When the backend is unreachable

If the request fails, or the endpoint returns 404 or 405, the UI says the backend isn't available. It then offers two options:

* **Download the exact request body**, so your backend team can test against it.
* **Run the built-in generator in the browser.** The results page then says clearly that the data was generated in the browser, not by the backend.
