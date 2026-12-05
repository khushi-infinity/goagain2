# UC08 · SynthForge: Configurable Synthetic Data Generator

## What you're building

A tool that makes realistic **fake** test data from a description of the data (a schema) and a few settings (a generation config). The user chooses how many rows, how many should be broken on purpose and in which ways, and which file formats to write. Your tool also reports exactly what it broke, so testers know what their checks should catch, and it gives identical output when run again with the same seed.

The sample data shows one possible way to do this. It is a reference, not a template: you may design your own config, file layout, ledger and report, as long as they carry the same information.

## Quick start

1. **Read** `Problem_Statement.md`: what to build and how it is judged.
2. **Unzip** `UC08_SynthForge_Sample_Data.zip` and open `README.md` inside it.
3. **Study one example end to end:** open `03_sample_packs/P02_retail_orders_mixed_quality/`. `input/` is what the user gives the tool, and `output/` is what our sample generator produced from it: one example of correct output.
4. **Compare P02 with P01:** same schema and seed, but P01 is all valid. Every difference is listed in P02's `output/anomaly_ledger.csv`.
5. **Start building:** begin with one schema, one format and the valid profile, then add defects, more formats and the other modes. Use `FAQ.md` when you get stuck.

## Files in this folder

| File | What it is |
|---|---|
| `Problem_Statement.md` | The challenge: context, requirements, scoring, what to submit |
| `FAQ.md` | Answers to common student questions (37) |
| `UC08_SynthForge_Sample_Data.zip` | Sample inputs and worked examples (see below) |

## What's in the zip

| Folder or file | What it holds |
|---|---|
| `README.md` | Start here: the idea in one picture and a 15-minute tour |
| `How_To_Use_Data.md` | Data guide: one pack explained end to end, conventions, field dictionary |
| `01_schemas/` | 4 fictional schemas (retail orders, shipment events, appointments API, event registration form), each in its usual format (SQL, JSON Schema, OpenAPI, CSV dictionary) plus one standard "canonical" JSON version |
| `02_generation_config/` | The defect catalog (22 kinds of bad data, anomalies and boundary cases you can inject) and 9 ready-made profiles (valid, mixed quality, boundary and more) |
| `03_sample_packs/` | 5 worked examples (P01–P05), each an input config plus everything generated from it: data, anomaly ledger, manifest, quality report, expected results |
| `04_format_examples/` | How nested records (objects inside objects, lists) look in JSON, JSON Lines, XML, Parquet, flattened CSV and Excel |
