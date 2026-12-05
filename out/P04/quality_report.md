# Quality report: P04_appointments_api_negative

Config `P04-appointments-api-negative`, schema `service_appointments_api` 1.0.0, seed `20261201`, profile `negative`.

**Result: PASS.** 32 records, 15 valid (46.9%). 17 deliberate findings expected from the anomaly ledger; 17 found. Missed: 0. Unexplained: 0.

## Volume (requested vs generated)

| Entity | Requested | Generated |
| --- | --- | --- |
| appointment_request | 20 single + 8 batch items | 28 |
| appointment_created | 4 response contract cases | 4 |

## Volume and quality mix (requested vs generated vs detected)

| Entity | Records | Bad % requested | Bad rows generated | Bad rows detected | Anomaly % requested | Anomaly rows generated | Anomaly rows flagged | Boundary-valid rows | Validity rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| appointment_request | 28 | 60 | 15 | 15 | 0 | 0 | 0 | 0 | 46.4% |
| appointment_created | 4 | 60 | 2 | 2 | 0 | 0 | 0 | 0 | 50.0% |

## Defects by type

| Defect | Requested rows | Injected rows | Detected rows |
| --- | --- | --- | --- |
| EXCESSIVE_LENGTH | 1 | 1 | 1 |
| ILLEGAL_CHARACTERS | 1 | 1 | 1 |
| INCONSISTENT_FIELD_COMBINATION | 3 | 3 | 3 |
| INVALID_ENUM | 3 | 3 | 3 |
| INVALID_TYPE | 2 | 2 | 2 |
| MALFORMED_DATE | 1 | 1 | 1 |
| MISSING_FIELD | 2 | 2 | 2 |
| NULL_VALUE | 1 | 1 | 1 |
| OUT_OF_RANGE | 3 | 3 | 3 |

## Checks (expected from ledger vs found by validation)

| Entity | Check | Class | Expected | Found | Match |
| --- | --- | --- | --- | --- | --- |
| appointment_created | enum | failure | 1 | 1 | yes |
| appointment_created | required | failure | 1 | 1 | yes |
| appointment_request | array_size | failure | 1 | 1 | yes |
| appointment_request | enum | failure | 2 | 2 | yes |
| appointment_request | length | failure | 1 | 1 | yes |
| appointment_request | pattern | failure | 1 | 1 | yes |
| appointment_request | range | failure | 2 | 2 | yes |
| appointment_request | required | failure | 2 | 2 | yes |
| appointment_request | rule:R01 | failure | 2 | 2 | yes |
| appointment_request | rule:R02 | failure | 1 | 1 | yes |
| appointment_request | type | failure | 3 | 3 | yes |

## Referential integrity

None.

## Business rule conformance

| Rule | Entity | Rule text | Violations expected | Violations found |
| --- | --- | --- | --- | --- |
| R01 | appointment_request | end_time is after start_time. | 2 | 2 |
| R02 | appointment_request | An appointment lasts at most 240 minutes. | 1 | 1 |

## Output files

| File | Format | Records | Parsed back OK |
| --- | --- | --- | --- |
| `P04/data/requests.jsonl` | jsonl | 20 | yes |
| `P04/data/responses.jsonl` | jsonl | 20 | yes |
| `P04/data/batch_request.json` | json | 1 | yes |
| `P04/data/batch_response.json` | json | 1 | yes |
| `P04/data/response_contract_cases.jsonl` | jsonl | 4 | yes |
| `P04/data/expected_validation_outcomes.csv` | csv | 32 | yes |

## Reproducibility

Same configuration file, same seed and same generator version produce byte-identical output files. Compare the sha256 values in manifest.json.
