# Quality report: P02_retail_orders_mixed_quality

Config `P02-retail-orders-mixed-quality`, schema `retail_orders` 1.0.0, seed `20261125`, profile `mixed_quality`.

**Result: PASS.** 389 records, 354 valid (91.0%). 39 deliberate findings expected from the anomaly ledger; 39 found. Missed: 0. Unexplained: 0.

## Volume (requested vs generated)

| Entity | Requested | Generated |
| --- | --- | --- |
| suppliers | 6 | 6 |
| products | 20 | 20 |
| customers | 40 | 40 |
| loyalty_accounts | 60% of customers | 27 |
| orders | 80 | 80 |
| order_items | 1-4 per order | 216 |

## Volume and quality mix (requested vs generated vs detected)

| Entity | Records | Bad % requested | Bad rows generated | Bad rows detected | Anomaly % requested | Anomaly rows generated | Anomaly rows flagged | Boundary-valid rows | Validity rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| suppliers | 6 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| products | 20 | 8 | 2 | 2 | 0 | 0 | 0 | 0 | 90.0% |
| customers | 40 | 10 | 4 | 4 | 0 | 0 | 0 | 0 | 90.0% |
| loyalty_accounts | 27 | 8 | 2 | 2 | 0 | 0 | 0 | 0 | 92.6% |
| orders | 80 | 12 | 10 | 10 | 0 | 0 | 0 | 0 | 87.5% |
| order_items | 216 | 8 | 17 | 17 | 2 | 4 | 4 | 0 | 92.1% |

## Defects by type

| Defect | Requested rows | Injected rows | Detected rows |
| --- | --- | --- | --- |
| BLANK_VALUE | 1 | 1 | 1 |
| BROKEN_FOREIGN_KEY | 5 | 5 | 5 |
| DUPLICATE_KEY | 3 | 3 | 3 |
| DUPLICATE_RECORD | 1 | 1 | 1 |
| EXCESSIVE_LENGTH | 1 | 1 | 1 |
| ILLEGAL_CHARACTERS | 1 | 1 | 1 |
| INCONSISTENT_FIELD_COMBINATION | 8 | 8 | 8 |
| INVALID_ENUM | 1 | 1 | 1 |
| INVALID_TYPE | 3 | 3 | 3 |
| MALFORMED_DATE | 1 | 1 | 1 |
| NULL_VALUE | 1 | 1 | 1 |
| ORPHAN_RECORD | 3 | 3 | 3 |
| OUT_OF_RANGE | 6 | 6 | 6 |
| VALUE_OUTLIER | 4 | 4 | 4 |

## Checks (expected from ledger vs found by validation)

| Entity | Check | Class | Expected | Found | Match |
| --- | --- | --- | --- | --- | --- |
| customers | duplicate_record | failure | 1 | 1 | yes |
| customers | pattern | failure | 1 | 1 | yes |
| customers | required | failure | 1 | 1 | yes |
| customers | type | failure | 1 | 1 | yes |
| loyalty_accounts | range | failure | 1 | 1 | yes |
| loyalty_accounts | required | failure | 1 | 1 | yes |
| order_items | outlier | anomaly_flag | 4 | 4 | yes |
| order_items | primary_key_unique | failure | 3 | 3 | yes |
| order_items | range | failure | 4 | 4 | yes |
| order_items | referential_integrity | failure | 3 | 3 | yes |
| order_items | rule:R01 | failure | 5 | 5 | yes |
| order_items | type | failure | 2 | 2 | yes |
| orders | enum | failure | 1 | 1 | yes |
| orders | referential_integrity | failure | 5 | 5 | yes |
| orders | rule:R02 | failure | 1 | 1 | yes |
| orders | rule:R03 | failure | 1 | 1 | yes |
| orders | rule:R04 | failure | 1 | 1 | yes |
| orders | type | failure | 1 | 1 | yes |
| products | length | failure | 1 | 1 | yes |
| products | range | failure | 1 | 1 | yes |

## Referential integrity

| Relationship | Parent | Child | Cardinality | Violations expected | Violations found |
| --- | --- | --- | --- | --- | --- |
| REL1 | suppliers | products | one_to_many | 0 | 0 |
| REL2 | customers | loyalty_accounts | one_to_one | 0 | 0 |
| REL3 | customers | orders | one_to_many | 5 | 5 |
| REL4 | orders | order_items | one_to_many | 0 | 0 |
| REL5 | products | order_items | one_to_many | 3 | 3 |

## Business rule conformance

| Rule | Entity | Rule text | Violations expected | Violations found |
| --- | --- | --- | --- | --- |
| R01 | order_items | line_total equals quantity x unit_price. | 5 | 5 |
| R02 | orders | total_amount equals the sum of the order's line_total values. | 1 | 1 |
| R03 | orders | shipped_date is required when status is SHIPPED or DELIVERED, and empty otherwise. | 1 | 1 |
| R04 | orders | shipped_date is on or after order_date. | 1 | 1 |

## Output files

| File | Format | Records | Parsed back OK |
| --- | --- | --- | --- |
| `P02/data/csv/suppliers.csv` | csv | 6 | yes |
| `P02/data/csv/products.csv` | csv | 20 | yes |
| `P02/data/csv/customers.csv` | csv | 40 | yes |
| `P02/data/csv/loyalty_accounts.csv` | csv | 27 | yes |
| `P02/data/csv/orders.csv` | csv | 80 | yes |
| `P02/data/csv/order_items.csv` | csv | 216 | yes |
| `P02/data/json/suppliers.json` | json | 6 | yes |
| `P02/data/json/products.json` | json | 20 | yes |
| `P02/data/json/customers.json` | json | 40 | yes |
| `P02/data/json/loyalty_accounts.json` | json | 27 | yes |
| `P02/data/json/orders.json` | json | 80 | yes |
| `P02/data/json/order_items.json` | json | 216 | yes |
| `P02/data/xlsx/retail_orders.xlsx` | xlsx | 389 | yes |

## Reproducibility

Same configuration file, same seed and same generator version produce byte-identical output files. Compare the sha256 values in manifest.json.
