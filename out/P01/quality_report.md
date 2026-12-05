# Quality report: P01_retail_orders_valid

Config `P01-retail-orders-valid`, schema `retail_orders` 1.0.0, seed `20261125`, profile `valid`.

**Result: PASS.** 386 records, 386 valid (100.0%). 0 deliberate findings expected from the anomaly ledger; 0 found. Missed: 0. Unexplained: 0.

## Volume (requested vs generated)

| Entity | Requested | Generated |
| --- | --- | --- |
| suppliers | 6 | 6 |
| products | 20 | 20 |
| customers | 40 | 40 |
| loyalty_accounts | 60% of customers | 27 |
| orders | 80 | 80 |
| order_items | 1-4 per order | 213 |

## Volume and quality mix (requested vs generated vs detected)

| Entity | Records | Bad % requested | Bad rows generated | Bad rows detected | Anomaly % requested | Anomaly rows generated | Anomaly rows flagged | Boundary-valid rows | Validity rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| suppliers | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| products | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| customers | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| loyalty_accounts | 27 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| orders | 80 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |
| order_items | 213 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100.0% |

## Defects by type

None.

## Checks (expected from ledger vs found by validation)

None.

## Referential integrity

| Relationship | Parent | Child | Cardinality | Violations expected | Violations found |
| --- | --- | --- | --- | --- | --- |
| REL1 | suppliers | products | one_to_many | 0 | 0 |
| REL2 | customers | loyalty_accounts | one_to_one | 0 | 0 |
| REL3 | customers | orders | one_to_many | 0 | 0 |
| REL4 | orders | order_items | one_to_many | 0 | 0 |
| REL5 | products | order_items | one_to_many | 0 | 0 |

## Business rule conformance

| Rule | Entity | Rule text | Violations expected | Violations found |
| --- | --- | --- | --- | --- |
| R01 | order_items | line_total equals quantity x unit_price. | 0 | 0 |
| R02 | orders | total_amount equals the sum of the order's line_total values. | 0 | 0 |
| R03 | orders | shipped_date is required when status is SHIPPED or DELIVERED, and empty otherwise. | 0 | 0 |
| R04 | orders | shipped_date is on or after order_date. | 0 | 0 |

## Output files

| File | Format | Records | Parsed back OK |
| --- | --- | --- | --- |
| `P01/data/csv/suppliers.csv` | csv | 6 | yes |
| `P01/data/csv/products.csv` | csv | 20 | yes |
| `P01/data/csv/customers.csv` | csv | 40 | yes |
| `P01/data/csv/loyalty_accounts.csv` | csv | 27 | yes |
| `P01/data/csv/orders.csv` | csv | 80 | yes |
| `P01/data/csv/order_items.csv` | csv | 213 | yes |
| `P01/data/json/suppliers.json` | json | 6 | yes |
| `P01/data/json/products.json` | json | 20 | yes |
| `P01/data/json/customers.json` | json | 40 | yes |
| `P01/data/json/loyalty_accounts.json` | json | 27 | yes |
| `P01/data/json/orders.json` | json | 80 | yes |
| `P01/data/json/order_items.json` | json | 213 | yes |
| `P01/data/jsonl/suppliers.jsonl` | jsonl | 6 | yes |
| `P01/data/jsonl/products.jsonl` | jsonl | 20 | yes |
| `P01/data/jsonl/customers.jsonl` | jsonl | 40 | yes |
| `P01/data/jsonl/loyalty_accounts.jsonl` | jsonl | 27 | yes |
| `P01/data/jsonl/orders.jsonl` | jsonl | 80 | yes |
| `P01/data/jsonl/order_items.jsonl` | jsonl | 213 | yes |
| `P01/data/xml/suppliers.xml` | xml | 6 | yes |
| `P01/data/xml/products.xml` | xml | 20 | yes |
| `P01/data/xml/customers.xml` | xml | 40 | yes |
| `P01/data/xml/loyalty_accounts.xml` | xml | 27 | yes |
| `P01/data/xml/orders.xml` | xml | 80 | yes |
| `P01/data/xml/order_items.xml` | xml | 213 | yes |
| `P01/data/sql_insert/retail_orders_inserts.sql` | sql_insert | 386 | yes |
| `P01/data/parquet/suppliers.parquet` | parquet | 6 | yes |
| `P01/data/parquet/products.parquet` | parquet | 20 | yes |
| `P01/data/parquet/customers.parquet` | parquet | 40 | yes |
| `P01/data/parquet/loyalty_accounts.parquet` | parquet | 27 | yes |
| `P01/data/parquet/orders.parquet` | parquet | 80 | yes |
| `P01/data/parquet/order_items.parquet` | parquet | 213 | yes |
| `P01/data/xlsx/retail_orders.xlsx` | xlsx | 386 | yes |

## Reproducibility

Same configuration file, same seed and same generator version produce byte-identical output files. Compare the sha256 values in manifest.json.
