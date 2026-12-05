# Quality report: P05_event_registration_boundary

Config `P05-event-registration-boundary`, schema `event_registration` 1.0.0, seed `20261210`, profile `boundary`.

**Result: PASS.** 30 records, 21 valid (70.0%). 9 deliberate findings expected from the anomaly ledger; 9 found. Missed: 0. Unexplained: 0.

## Volume (requested vs generated)

| Entity | Requested | Generated |
| --- | --- | --- |
| registrations | 30 | 30 |

## Volume and quality mix (requested vs generated vs detected)

| Entity | Records | Bad % requested | Bad rows generated | Bad rows detected | Anomaly % requested | Anomaly rows generated | Anomaly rows flagged | Boundary-valid rows | Validity rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| registrations | 30 | 30 | 9 | 9 | 0 | 0 | 0 | 9 | 70.0% |

## Defects by type

| Defect | Requested rows | Injected rows | Detected rows |
| --- | --- | --- | --- |
| BLANK_VALUE | 1 | 1 | 1 |
| BOUNDARY_VALUE | 9 | 9 | 0 |
| EXCESSIVE_LENGTH | 2 | 2 | 2 |
| INCONSISTENT_FIELD_COMBINATION | 3 | 3 | 3 |
| INVALID_ENUM | 1 | 1 | 1 |
| OUT_OF_RANGE | 2 | 2 | 2 |

## Checks (expected from ledger vs found by validation)

| Entity | Check | Class | Expected | Found | Match |
| --- | --- | --- | --- | --- | --- |
| registrations | array_size | failure | 1 | 1 | yes |
| registrations | enum | failure | 1 | 1 | yes |
| registrations | length | failure | 2 | 2 | yes |
| registrations | range | failure | 1 | 1 | yes |
| registrations | required | failure | 1 | 1 | yes |
| registrations | rule:R01 | failure | 1 | 1 | yes |
| registrations | rule:R02 | failure | 1 | 1 | yes |
| registrations | rule:R03 | failure | 1 | 1 | yes |

## Referential integrity

None.

## Business rule conformance

| Rule | Entity | Rule text | Violations expected | Violations found |
| --- | --- | --- | --- | --- |
| R01 | registrations | company is required for PROFESSIONAL and SPEAKER attendees. | 1 | 1 |
| R02 | registrations | student_id is required for STUDENT attendees and empty for everyone else. | 1 | 1 |
| R03 | registrations | Attendee is at least 16 years old on event_date. | 1 | 1 |
| R04 | registrations | The form is submitted on or before the event date (compared by date). | 0 | 0 |

## Output files

| File | Format | Records | Parsed back OK |
| --- | --- | --- | --- |
| `P05/data/csv/registrations.csv` | csv | 30 | yes |
| `P05/data/json/registrations.json` | json | 30 | yes |
| `P05/data/xlsx/event_registration.xlsx` | xlsx | 30 | yes |

## Reproducibility

Same configuration file, same seed and same generator version produce byte-identical output files. Compare the sha256 values in manifest.json.
