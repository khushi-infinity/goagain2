# UC08 · SynthForge: Configurable Synthetic Data and Test Scenario Generator

## 1. Theme

Enterprise test data, data quality, API testing, and privacy-safe engineering.

## 2. Challenge title

SynthForge: configurable synthetic data and test scenario generator.

## 3. Introduction and business context

Engineering teams need realistic data to develop and test ETL jobs, batch and streaming pipelines, APIs, web applications, databases, analytics, and data quality controls.

Production data creates privacy, security, access, and provisioning concerns, while manually created test data often lacks volume, variety, relationships, edge cases, and known defects.

This challenge asks students to build a generic self-service generator in which users define schemas, relationship distributions, formats, and deliberate quality conditions before generation. The solution must:

- create fictional data only;
- preserve requested relationships;
- produce repeatable test packs;
- explain exactly which valid cases, anomalies, and defects were generated.

It should be reusable across application types rather than designed for one business domain.

## 4. Problem statement

Build a working prototype that lets users define or import a schema, configure generation rules, choose one or more output formats, and select a desired mix of good data, bad data, data quality defects, anomalies, boundaries, and failure scenarios.

It should support a single table and related multi-entity datasets for ETL, pipelines, APIs, web applications, databases, and analytics.

Users must be able to preview the configuration, generate reproducible datasets, validate actual output against requested rules, and download the data with a manifest, anomaly ledger, and quality report.

The solution must not copy, reconstruct, or expose production, customer, employee, or confidential data.

## 5. Core requirements

1. Provide a schema designer for entities, fields, data types, required flags, ranges, lengths, patterns, enumerations, uniqueness, defaults, and descriptions.
2. Import at least 2 schema definitions, such as JSON Schema, OpenAPI schema, CSV with data dictionary, SQL DDL, or canonical metadata JSON.
3. Support integers, decimals, booleans, strings, dates, timestamps, UUIDs, fictional email and URL values, categories, free text, arrays, and nested objects.
4. Support primary and foreign keys, plus one-to-one, one-to-many, and optional parent relationships. Preserve referential integrity for valid use cases.
5. Let users select volume, random seed, date range, patterns, and distribution (uniform, normal, weighted, sequential, skewed).
6. Provide profiles for valid, boundary, negative, mixed quality, sparse, high volume, anomaly rich, schema drift, and custom testing.
7. Allow good data, bad data, and anomaly percentages at dataset, entity, field, or rule level.
8. Inject selectable defects: nulls, blanks, duplicates, invalid types, malformed dates, out-of-range values, excessive lengths, illegal characters, invalid enums, duplicate keys, broken foreign keys, orphan records, timestamp gaps, late or out-of-order events, volume spikes, distribution shifts, and inconsistent field combinations.
9. Target defects by field, entity, count, percentage, rule, or record position. Record every deliberately altered row in an anomaly ledger.
10. Support cross-field and derived rules, such as end date after start date, total equal to component sum, conditional mandatory fields, and status-dependent values.
11. Generate at least 4 selectable formats: CSV, JSON, JSON Lines, SQL insert, XML, Excel (XLSX), and Parquet where supported.
12. Provide API mode for valid and invalid request and response payloads, batches, and expected validation outcomes.
13. Provide pipeline mode for partitioned files or events with arrival ordering, duplicates, missing batches, schema drift, and checkpoint identifiers.
14. Generate a manifest with schema version, seed, record counts, applied rules, output inventory, expected quality, results, and file identifiers.
15. Run post-generation checks for counts, validity rate, anomaly totals, uniqueness, referential integrity, schema conformance, and business rule conformance.
16. Allow configurations to be saved, versioned, cloned, shared as files, and rerun for identical or intentionally varied datasets.
17. Use fictional definitions only. Prevent upload of production datasets, confidential data, customer records, employee information, or credentials.

## 6. Expected solution or demonstration

1. A guided web prototype: define or import a schema, configure scenarios and quality mix, select format and volume, preview, then generate.
2. Four demonstrations: relational ETL data, streaming or pipeline events, API payloads, and web application form data.
3. A schema and relationship view, plus a scenario builder for valid cases, edge cases, defects, anomalies, and expected outcomes.
4. A preview of representative good and bad records before full generation.
5. Downloadable data files, schema, reusable configuration, anomaly ledger, manifest, and quality report.
6. A reproducibility demonstration showing that the same configuration and seed generate the same dataset.
7. A dashboard comparing requested versus generated volume and quality mix, defects by type, conformance, and relationship integrity.
8. A brief architecture walkthrough covering schema processing, rules, generation, anomaly injection, writers, validation, and packaging.

## 7. Scoring criteria

| Criterion | Weight |
| --- | --- |
| Breadth of engineering use cases | 15% |
| Schema, constraint, relationship, and data correctness | 20% |
| Control and accuracy of anomaly and bad-data injection | 20% |
| Technical execution, modularity, extensibility, and reliability | 15% |
| Reproducibility, validation, manifest, and traceability | 10% |
| User experience for configuring complex scenarios | 10% |
| Privacy, safe design, and responsible data handling | 5% |
| Demo clarity and completeness | 5% |

## 8. Resources and data provided

1. Fictional sample schemas for relational ETL, event pipeline, API contract, and web form use cases.
2. Schema inputs in JSON Schema, OpenAPI or simplified API schema, SQL DDL, CSV plus data dictionary, and canonical metadata JSON.
3. A starter defect and anomaly catalog with parameters, compatible data types, and expected outcomes.
4. Generation profiles for valid, boundary, negative, mixed quality, sparse, high volume, anomaly rich, and schema drift scenarios.
5. Expected result files for small labeled datasets, to verify anomaly counts, rule conformance, and referential integrity.
6. Freedom to use any open-source libraries for fictional data generation, schema validation, tabular processing, and file creation.
7. No production datasets, customer or employee data, confidential schemas, credentials, or live system generations will be provided.

## 9. Submission requirements

1. A working prototype that runs locally or in the provided sandbox, demonstrating schema-to-download generation.
2. Source code and a README covering setup, schema inputs, formats, field types, rules, anomalies, assumptions, and limitations.
3. A one-page architecture diagram showing the UI, schema service, rules engine, generator, anomaly injector, writers, validator, and artifact store.
4. Four reusable sample configurations covering ETL, pipeline, API, and web application testing.
5. An evaluation summary covering schema conformance, requested versus actual quality mix, anomaly accuracy, referential integrity, format correctness, and reproducibility.
6. A 3 to 5 minute live demonstration using only the team's own created fictional definitions.
7. A privacy and responsible-data note explaining production data exclusion and safeguards against identifiable or confidential information.
8. An optional 2-minute backup demo video.
