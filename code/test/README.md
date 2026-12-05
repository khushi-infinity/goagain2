# Tests

Run from the repo root (or from any folder):

```bash
pip install -r code/requirements.txt
python -m pytest -q
```

| File | What it checks |
| --- | --- |
| `test_samples_vs_reference.py` | **Stage 1 answer key.** Each organiser sample converted from its native format gives the organisers' own canonical file, apart from the known gaps |
| `test_engines_vs_reference.py` | **Stage 3 answer key.** The organisers' rows, written by our engines in every format, match the organisers' files (P01, the nested example, and P02's bad data) |
| `test_generator.py` | **Stage 2.** The organisers' configs give rows with 0 findings; same seed same rows; links, rules, weights, date ranges; clear errors |
| `test_mutation.py` | **Step 4.** P02 and P05 configs: every change found by the validator and nothing else, on many seeds; rows per rule equal the organisers' for their row counts; P05 findings equal theirs; every profile on its own; the ledger file |
| `test_pipeline_mode.py` | **Pipeline mode (P03).** The organisers' layout; defect allocation, findings by check and rule violations equal `expected_results.json`; the report equals theirs apart from the record count; every ledger entry found in the written files; exact weighted counts (`tags.count` too); byte-identical reruns; our validator on the organisers' P03 files finds exactly their ledger |
| `test_validator.py` | Every check name, root causes only, config checks, and the organisers' P01/P02 rows giving their expected findings |
| `test_sql_ddl_converter.py`, `test_json_schema_converter.py`, `test_openapi_converter.py`, `test_csv_dictionary_converter.py`, `test_canonical_json_converter.py` | Each converter on small examples written in the test |
| `test_output_engines.py` | Each output engine on a small made-up dataset: nesting, arrays, nulls, missing fields, broken values, part files, refusals, same bytes every run |
| `test_dataset.py` | The dataset contract: how each type is held, reading JSON rows, what typed formats accept |
| `test_rule_text.py` | Rules written as text ("Required for STUDENT, empty otherwise") |
| `test_conventions.py` | The tidy-ups every converter's output gets |
| `test_canonical_model.py` | The common format accepts the organisers' files and rejects broken ones |
| `test_converter_registry.py` | The right converter is picked for each file |
| `test_synthforge_cli.py` | The command line |

The answer-key tests read `docs/Data and FAQs/UC08_SynthForge_Sample_Data.zip` in place
(it is never unpacked or changed). If the zip isn't found they are skipped; set
`SYNTHFORGE_SAMPLES` to point at the zip or an unzipped copy.
