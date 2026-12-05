# Source code: `synthforge`

SynthForge works in three stages. Each stage only talks to the next through a common format:

```
schema file: SQL, JSON Schema, OpenAPI, CSV dictionary or canonical JSON
   │   STAGE 1  converters, one per schema format
   ▼
canonical schema (the common format)          + generation config (counts, weights, ranges, seed)
   │   STAGE 2  generator: the full volume of valid rows
   │            validator: every row checked against the schema and the config -> must be 0 findings
   │   STEP 4   mutation: defects, anomalies and boundary values by the config and its profile,
   │            each recorded in anomaly_ledger.csv; checked again: every bad entry found, nothing else
   ▼
dataset: the rows, made once
   │   STAGE 3  output engines, one per data format
   ▼
CSV · JSON · JSON Lines · XML · XLSX · Parquet · SQL INSERT   (api mode: requests, responses, batch, answer sheet)
   │   REPORT   anomaly checks flag unusual rows; quality_report.json / .md: requested vs generated vs
   │            detected, PASS or FAIL; manifest.json: SHA-256 of the config, schema and every file
```

Stages 1, 2, step 4 (dataset and api mode) and 3 are built. The engines can also write rows that already exist
as JSON files (the organisers' sample packs), which is how we test them.

## Layout

| Path | What it does |
| --- | --- |
| `synthforge/canonical/` | The common schema format as Pydantic models, plus consistency checks |
| `synthforge/converters/` | **Stage 1.** One module per schema format, all producing the common format |
| `synthforge/generator/` | **Stage 2.** Reads the generation config and makes the full volume of valid rows |
| `synthforge/validator/` | Checks rows against the schema and the config, with the organisers' check names |
| `synthforge/profiles.py` | The nine generation profiles (valid, mixed_quality, negative, boundary, ...) |
| `synthforge/mutation/` | **Step 4.** Defects, anomalies and boundary values, the anomaly ledger, and its reconciliation |
| `synthforge/dataset/stream.py`, `generator/stream.py`, `mutation/stream.py`, `validator/stream_checks.py`, `engines/stream_writer.py` | **Pipeline mode.** The event stream and its batches, made, changed, checked and written |
| `synthforge/api/` | **API mode.** The cases from the config's `api` block, and the request, response, batch and answer-sheet files |
| `synthforge/report/` | The quality report (JSON and Markdown) and the manifest, with every written file read back |
| `synthforge/pipeline.py` | One run: generate, validate (must be 0 findings), mutate, check again against the ledger, write, report |
| `synthforge/dataset/` | The rows: `Dataset` (schema + rows per entity), how each type is held, readers for JSON data |
| `synthforge/engines/` | **Stage 3.** One output engine per format family, all writing the same `Dataset` |
| `synthforge/compare.py` | Compares two canonical schemas (ours against the organisers') |
| `synthforge/output_check.py` | Compares a file we wrote with a reference file |
| `synthforge/samples.py` | The organisers' samples as answer keys, read straight from their zip |
| `synthforge/cli.py` | The command line |

Inside `converters/` and `engines/` the shape is the same: `base.py` says what every
converter or engine looks like, `registry.py` picks one by format, each format has its
own module, and `common/` holds the helpers they share.

## Stage 2: the generator and the validator

The generator reads the organisers' `generation_config.json` as it is:

| Config | What the generator does |
| --- | --- |
| `seed` | One random stream per entity and field, all from this seed: same seed, same rows |
| `volume` | Fixed counts (`customers: 40`), children per parent (`order_items: 1-4 per order`) or a chance per parent (`loyalty_accounts: 60%`) |
| `distributions` | `uniform`, `normal`, `weighted`, `sequential`, `skewed`, `optional_parent` (with `null_rate`) |
| `date_range` | Narrows a date field (`orders.order_date` between June and November) |
| a field name at the top | Fixes that field for every row (`event_date` in P05) |

| What | How |
| --- | --- |
| Values | Inside each field's limits (length, min/max, scale, pattern, enum). Realistic fictional names, companies and products; emails `first.last.N@example.test`, websites `*.example.com`, phones `+1-555-01xx` |
| Keys | Numbered when the pattern allows (`SUP-001`), otherwise random and unique; a key made of the parent's key plus a number counts `1, 2, 3` per parent (`line_no`) |
| Relationships | Every foreign key points at a real parent; one-to-one parents are used once; a price shared by name with the parent is copied (`order_items.unit_price` = the product's price) |
| Rules | `conditional_required`, `min_age`, `max_duration_minutes`, `compare`, `derived_product`, then `derived_sum` once the children exist |

The validator then checks every row against the schema (`required`, `type`, `enum`, `pattern`,
`length`, `range`, `array_size`, `unique`, `primary_key_unique`, `duplicate_record`,
`referential_integrity`, `cardinality`, `unknown_field`, `rule:Rxx`) and against the config
(`config:volume`, `config:date_range`, `config:distribution`, `config:fixed_value`). It reports
root causes only, as the organisers do. The run stops unless there are 0 findings, and only then
can step 4 corrupt rows on purpose. We test against these constraints, not against the
organisers' particular random values, which no other random generator could reproduce.

## Step 4: defects, anomalies and boundary values

Only after the valid rows pass are some of them changed on purpose, by the config's
`quality_mix`, `defects` and `boundary_cases` and by its `profile`:

| What | How |
| --- | --- |
| How many rows | Per table and class (bad, anomaly, boundary_valid): `round_half_up(rows × percentage / 100)`, the percentage from the entity, else the dataset, else the profile. Rules with a count, percentage or record positions take their rows first; weighted rules share the rest (largest remainder) |
| Which defects | The config's rules. A table with a budget and no rules gets the profile's suggested defects, but only those the table can take (no date defect on a table without dates) |
| Order | Anomalies (derived fields recalculated) → boundary values → order totals recalculated → bad defects (not repaired) |
| One change per row | Rows are picked at random from the seed. Each change is checked at once: a bad defect must give exactly its check, an anomaly or boundary value none, and no change may reuse another row's unique value or key. Otherwise it is undone and another row is tried |
| No knock-ons | An orphan rule removes a parent that nothing else points to. A broken link to an order recalculates that order's total without the item. A copied row only reports `duplicate_record` / `primary_key_unique` |
| Profile settings | `sparse` leaves 70% of free optional fields empty; `boundary` puts out-of-range values just outside the limit |

Every change is a line in `anomaly_ledger.csv` (the organisers' columns). The changed rows are
then validated against the schema and matched with the ledger: every bad entry must be found,
at its row and with its check, and nothing else; otherwise the run stops. For P05 (fixed
volume) the findings equal the organisers' expected results check for check; for P02 they
differ only where the random row counts differ. A nested field is targeted by its dotted path
(`vehicle.model_year`) and reported at that path. Event-stream defects are done by batch, in
pipeline mode (below).

## API mode (P04)

A config with `"mode": "api"` describes one endpoint instead of tables. Its `api` block sets the cases:

| Group | Rows | Case ids | Defect rules |
| --- | --- | --- | --- |
| Single requests | `valid_cases` + one per defect rule (by its `count`) | `API-001`, `API-002`, ... | every rule not named below |
| Batch items | `batch.valid_items` + one per rule in `invalid_items_from` | `BATCH-01#0`, ... | `invalid_items_from` |
| Response bodies | `response_contract_cases.valid` + one per rule in `invalid_from` | `RSP-001`, ... | `invalid_from` |

The request and response entities are the endpoint's, from the schema's `api` block. The rows go
through the same generator, validator and step 4 as in dataset mode; each rule only changes rows
of its own group, one defect per case. Each response body echoes an extra valid request (its
`customer_ref`, times, ...) and keeps its own key and status, like a real 201 answer.

| File in `data/` | What it holds |
| --- | --- |
| `requests.jsonl` | One line per single request: `case_id`, `case_class`, method, path, headers, body |
| `responses.jsonl` | The answer to each: 201 with the created body, or 422 with `errors` (`path`, `check`, `rule_id`, `message`) |
| `batch_request.json`, `batch_response.json` | The batch call with every item, and its 207 answer with one result per item |
| `response_contract_cases.jsonl` | 201 bodies to test a client against the response schema |
| `expected_validation_outcomes.csv` | The answer sheet: expected status and `path:check` errors of every case, and the rules behind them |

The answer sheet comes from the ledger (what was broken on purpose) and the responses from the
validator (what a server enforcing the contract would answer). They must agree case by case,
error path included, or the run stops. The ledger names each case by its id. For P04 the result
equals the organisers' `expected_results.json` check for check: 28 requests and 4 response bodies,
15 and 2 invalid, 17 findings.

## Pipeline mode (P03)

A config with `"mode": "pipeline"` describes one event stream delivered in batches. Its `pipeline`
block sets them, with the organisers' conventions (How_To_Use_Data.md, Part C):

| Setting | What it does |
| --- | --- |
| `start`, `batches`, `batch_minutes` | Batch n is the window from start + n × batch_minutes; P03 has 12 hourly batches |
| `events_per_batch`, `events_minute_window` | Events in each batch (a number, or `{"min", "max"}`), their event times spread over those minutes of the window |
| `shipments` (a number named after a field) | That many `shipment_id` values; each one's events get `sequence_no` 1, 2, 3 in event-time order |
| `distributions.ingest_delay_seconds` | `ingest_time` = `event_time` + this delay |
| `checkpoint_start` | Batch n's checkpoint is `CP-` and checkpoint_start + n in six digits (`CP-000101`) |
| `allowed_lateness_minutes` | An event ingested later than this after its event time fails `late_arrival` |
| `partitioning`, `checkpoint_log` | Where each batch and the checkpoint log go |

Weighted fields get exact counts over the stream: rows × weight / total, largest remainder (a tie
goes to the value listed first), dealt over the events in a seeded order. P03's 480 events hold
exactly 216 `IN_TRANSIT` (45%), and `tags.count` does the same for array lengths (240 empty, 168
with one tag, 72 with two). Dataset mode still draws weighted values one by one.

The defects name their batches in `target`, and only after the valid stream has 0 findings:

| Rule | Batches | What changes | Found by |
| --- | --- | --- | --- |
| `MISSING_BATCH` | `{"batch": 5}` | No file and no checkpoint line | `checkpoint_continuity` (fail) |
| `SCHEMA_DRIFT` | `{"from_batch": 10}` | Every event rewritten in `params.to_schema`'s version (`weight_kg` → `weight_grams`) | `schema_conformance`, per event |
| `VOLUME_SPIKE` | `{"batch": 7}` | `multiplier` × the batch's events | `volume_profile` (flag) |
| `TIMESTAMP_GAP` | `{"batch": 8}` | No events in the batch's first `gap_minutes` | `timestamp_continuity` (flag) |
| `DISTRIBUTION_SHIFT` | `{"batch": 3, "field": "weight_kg"}` | The field drawn from `params` (mean 24) | `distribution_drift` (flag) |
| `DUPLICATE_RECORD` | `{"from_batches": [..], "to_batch": 4}` | Events re-delivered in batch 4 with a new `ingest_time` and checkpoint | `duplicate_record` (delivery fields aside) |
| `LATE_OR_OUT_OF_ORDER_EVENT` | `{"from_batches": [..], "to_batch": 6}` | Events arrive in batch 6, past the allowed lateness | `late_arrival` |
| field and rule defects | `{"field": .., "batches": [..]}` | `count` events of those batches, as in dataset mode | the field's check, `rule:R01` |

The output, under `--out`, is the organisers' layout. Only `jsonl` is written; another format stops the run:

| File | What it holds |
| --- | --- |
| `data/shipment_events/ingest_date=YYYY-MM-DD/hour=HH/part-00000.jsonl` | One file per delivered batch, events in arrival order, each in its schema version's field order |
| `data/_checkpoints.jsonl` | One line per delivered batch: checkpoint, window, record count, file |
| `anomaly_ledger.csv` | Event defects at `file:line`; batch defects with no position and the checkpoint as `record_ref` |
| `quality_report.json` / `.md`, `manifest.json` | As in dataset mode, plus `batch_findings`: each batch check, its checkpoint, fail or flag |

The written batches are read back and checked again: they must give the same findings as in
memory, and every ledger entry must be found at its event or checkpoint, nothing else.

For P03 the defect allocation, the 105 findings check by check (80 `schema_conformance`, 5
`late_arrival`, 4 `duplicate_record`, ...), the 101 bad rows, the batch findings and the file
layout all equal the organisers' `expected_results.json` and report. We write 564 events to their
565: our batches hold exactly the config's 40 events, theirs 36–44 (FAQ Q9). Our validator, run
on the organisers' own P03 files, finds exactly their 105 ledger entries.

## Quality report and manifest

Every `generate` run ends with three files next to `anomaly_ledger.csv`, in the organisers' layout
(How_To_Use_Data.md, Part D):

| File | What it holds |
| --- | --- |
| `quality_report.json` / `.md` | Summary (PASS or FAIL, validity rate, missed and unexplained findings), volume and quality mix per entity, defects by type, every check expected vs found, referential integrity per relationship, every business rule, and each output file read back |
| `manifest.json` | Pack, config and schema (with the SHA-256 of their files), seed, profile, generator version, record counts, the rows each rule asked for and got, expected and actual quality, and the size and SHA-256 of every output file, both reports included |

| What | How |
| --- | --- |
| Expected | From the ledger: every bad entry at its row with its check, and every anomaly on a field that an `anomaly_checks` entry looks at |
| Found | The validator's findings on the written rows, plus the flags of the config's `anomaly_checks` (IQR `outlier`, computed over rows with no failure) |
| PASS | Nothing missed, nothing unexplained, and every file reads back with the number of records written (SQL is loaded into an in-memory SQLite database). A rule that got fewer rows than it asked for is listed in `summary.notes` and `defects_by_type` but doesn't fail the run, as in the organisers' samples |
| Paths | Relative to the folder above the output folder: with `--out <pack>/output` they read `output/data/...` and `input/generation_config.json`, as in the samples |
| Reruns | Every file the manifest hashes is byte-identical on a rerun (same config, seed and version). `generated_at` is only in the manifest; set `SOURCE_DATE_EPOCH` to fix it too |

`generate` exits with 1 when the report says FAIL. For P04 and P05 (fixed volumes) every section
equals the organisers' report; P02's numbers differ only where its random row counts do.

## Stage 3: the output engines

| Engine | Formats | How the data is written |
| --- | --- | --- |
| `json_engine.py` | `json`, `jsonl` | Objects stay objects, arrays stay lists, decimals are numbers (12.5), a missing field is absent |
| `csv_engine.py` | `csv` | Nested objects as dotted columns (`location.city`), arrays joined with `\|`, decimals at fixed scale (12.50), null is an empty cell |
| `xml_engine.py` | `xml` | One `<record>` per row, null is `nil="true"`, arrays use `<item>`, a missing field has no element |
| `xlsx_engine.py` | `xlsx` | One sheet per entity, same columns as CSV, valid dates as real Excel dates |
| `parquet_engine.py` | `parquet` | Typed columns (int64, decimal128, date32, timestamp UTC, struct, list) |
| `sql_engine.py` | `sql_insert` | One file, parent tables first so it loads with foreign keys on |

Every engine writes the same rows, so all formats agree. A deliberately broken value (for
example `quantity = "3.5"`) is written as it is in the text formats. Parquet and SQL have
typed columns that can't hold it, so they refuse that entity (or file) and say which value
stopped them. The organisers' bad-data pack P02 does the same.

Big data streams: rows can come from a function instead of a list, and `--rows-per-file`
splits each entity into `part-00000`, `part-00001`, ... files. One million rows takes about
7 seconds per format with flat memory use.

## Run it

From the repo root:

```bash
pip install -r code/requirements.txt
export PYTHONPATH=code/src

python -m synthforge formats                                   # what we read and write
python -m synthforge convert my_schema.sql -o my_schema.canonical.json
python -m synthforge generate my_generation_config.json --out output     # generate, validate, mutate, write, report
python -m synthforge generate my_config.json --profile negative --out output   # another built-in profile
python -m synthforge generate <P03 pack>/input --out <P03 pack>/output   # pipeline mode: batches, checkpoints, report
python -m synthforge export my_schema.canonical.json my_rows/ --formats csv,parquet --out output/data
python -m synthforge samples                                   # every organiser answer key, scored
```

## How close we get to the organisers' files

**Stage 1**, native schema to canonical JSON:

| Native schema | Format | Match | Conflicts | Gaps the format can't express |
| --- | --- | --- | --- | --- |
| retail_orders.sql | SQL DDL | 98.2% | 0 | 3 × "not empty" (min_length 1) |
| shipment_event.v1.schema.json | JSON Schema | 100% | 0 | none |
| shipment_event.v2.schema.json | JSON Schema | 100% | 0 | none |
| appointments.openapi.yaml | OpenAPI | 94.2% | 0 | 4 × date-time min/max |
| event_registration.data_dictionary.csv | CSV dictionary | 100% | 0 | none |

**Stage 2**, the organisers' configs run by our generator, and our validator on their rows:

| Sample | Result |
| --- | --- |
| P01 config (6 related tables) | 386 rows, 0 findings against schema and config |
| P05 config (registration form) | 30 rows, 0 findings |
| Organisers' P01 rows (valid) | 0 findings |
| Organisers' P02 rows (bad data) | 33 findings, the same checks and tables as their `expected_results.json` |
| P01 config at 250 times the volume | 91,891 rows in about 4 seconds, 0 findings |

**Stage 3**, the organisers' rows written in every format and compared file by file:

| Sample | Result |
| --- | --- |
| P01 retail orders (6 tables) | CSV, JSON, JSON Lines, XML, Parquet, SQL INSERT: all 31 files byte-for-byte identical. XLSX: every file inside the zip identical (the compressed zip bytes depend on the machine's zlib) |
| Nested shipment events | CSV, JSON, JSON Lines, XML, Parquet identical; XLSX same content |
| P02 (bad data) | CSV and JSON identical, broken values included; Parquet and SQL refuse the broken `quantity`, as in the organisers' pack |

Byte-for-byte Parquet needs pyarrow 26.0.1 (Python 3.11+), the version the organisers
used. On Python 3.10 the tables are compared by value instead.

## Add a format

- **Schema format:** create `synthforge/converters/<format>.py` with a `Converter` subclass marked
  `@register` that writes `build()`, and add it to the import line in `converters/__init__.py`.
- **Output format:** create `synthforge/engines/<format>_engine.py` with an `OutputEngine` subclass
  marked `@register` that writes `write()`, and add it to the import line in `engines/__init__.py`.

## The web page

`python -m synthforge serve` starts the backend on http://127.0.0.1:8000 (`--port` to change it).

* **`/`, upload and generate.** Upload `generation_config.json` and the schema it names (any format we read;
  Stage 1 detects which), optionally a profile JSON, or one `.zip` of them. The backend runs the same pipeline as
  `generate` and offers everything it wrote as one zip: the data in each format, `anomaly_ledger.csv`, the quality
  report and the manifest. API: `POST /api/v1/runs` (multipart `files`), `GET /api/v1/runs/{id}/download`.
* **`/wizard`, the step-by-step web app** in `code/frontend`. Its API (`/api/v1/generation-jobs`, see
  `code/frontend/docs/API.md`) is served by `synthforge/server/adapter.py`, which translates the wizard's
  configuration and profile into the organisers' format.
