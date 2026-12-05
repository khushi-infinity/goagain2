# SynthForge: Frequently Asked Questions

Start with `Problem_Statement.md`, then unzip `UC08_SynthForge_Sample_Data.zip` and open its `README.md`. Details are in `How_To_Use_Data.md` inside the zip. If your question is not here, ask the organizers.

## 1. The challenge

**Q1. What are we building, in one sentence?**
A tool where a user defines or imports a schema, chooses how much good, bad and anomalous data they want, and downloads reproducible fictional data with a manifest, an anomaly ledger and a quality report that explain exactly what was generated.

**Q2. What are the inputs and outputs of our tool?**
Inputs: a schema and a generation configuration (volume, seed, quality mix, defects, formats). Outputs: data files, anomaly ledger, manifest and quality report. Each sample pack shows one input and its outputs.

**Q3. Is this a data-masking tool?**
No. You never start from real data. Everything is generated from definitions.

**Q4. Must it work for any business domain?**
Yes. The brief asks for a tool that is reusable across application types, not built for one domain. The four sample schemas use four different domains to help you test this.

**Q5. Is AI or an LLM required?**
No. A rule-based generator fully meets the brief. AI is an optional extra, for example suggesting a schema from a description. It must not make a seeded run unrepeatable.

## 2. The sample data

**Q6. Where do we start?**
Pack P02: `input/generation_config.json` is the input, and `output/` is what our sample generator produced from it: one example of correct output. Then compare it with P01.

**Q7. Why do the packs point to the canonical JSON and not the SQL or OpenAPI file?**
Every schema folder describes one model in several formats. Canonical JSON holds everything in one place, including rules that SQL, JSON Schema and OpenAPI cannot express. Your importer should turn the native formats into an equivalent model. See `01_schemas/README.md`.

**Q8. Must our tool use the same config, file layout, ledger or report format as the samples?**
No. The samples are a reference. Design your own config layout, file and folder names, ids, column names and report style, but carry the same information: what was requested, what was generated, and where every deliberate change is.

**Q9. Will our output match the sample row for row?**
No, because your random generator differs. What should match is the behaviour: fixed volumes give the same counts, percentages turn into rows the same way, and every defect you inject is listed in your ledger and found by your validation. Numbers that depend on random choices (for example, how many lines each order gets) will differ. Use `expected_results.json` to see what a complete, consistent result looks like.

**Q10. Values like `Mia<>art` look wrong. Are they mistakes?**
No, they are deliberate defects. Each one is in the pack's `anomaly_ledger.csv`.

## 3. Schemas and generation

**Q11. How many schema import formats are required?**
At least two (requirement 2). Your tool must be able to import at least 2 formats; a user imports one schema at a time. Samples are given in five.

**Q12. Which types and relationships must we support?**
All types in requirement 3, plus primary and foreign keys, one-to-one, one-to-many and optional parent (requirement 4). The retail schema covers every relationship type.

**Q13. What do the distributions mean?**
- uniform: every value equally likely;
- normal: values cluster around a mean;
- weighted: categories with relative weights;
- sequential: start plus step;
- skewed: small values much more likely.

**Q14. What is the seed for?**
Repeatability. The same config, seed and tool version must give the same data. Prove it with file hashes in the manifest, as the samples do. This means your tool repeats itself; it will not reproduce our sample rows (see Q9).

**Q15. How do we put nested objects and arrays into CSV?**
Flatten them and document how. `04_format_examples/` uses dotted columns (`location.city`) and `|`-joined arrays.

**Q16. Must we generate a million rows?**
No. Requirement 6 asks for a high-volume profile; a good design streams rows to disk instead of holding them all in memory. How large you go in the demo is your choice. See the `high_volume` profile.

## 4. Quality mix and defects

**Q17. What is the difference between bad, anomaly and boundary data?**
- Bad data breaks a rule and must fail validation.
- An anomaly is valid but unusual (an extreme value, a spike, a gap) and should be flagged.
- Boundary data sits exactly at a limit and must pass.

**Q18. Percentages can be set at several levels. Which one wins?**
In the samples, the most specific one: rule > field > entity > dataset > profile. Explicit counts are applied first, and weighted rules share the rest. You may choose a different rule, but state it and show requested vs actual in the report.

**Q19. How does a percentage become a row count?**
The samples use `round_half_up(rows × percent / 100)`. For example, 12% of 80 orders gives 10 rows. Any clear rule is fine if you show it.

**Q20. Can one row have several defects?**
The samples use one defect per row so that each finding has one cause. Supporting more is optional, but the ledger must list every defect.

**Q21. What is a broken foreign key vs an orphan record?**
- Broken foreign key: the child's key is changed to a value that doesn't exist.
- Orphan record: the child is unchanged but its parent is removed.

Both fail referential integrity.

**Q22. What is NULL vs blank vs missing?**
- NULL: a null value (an empty cell in CSV).
- Blank: whitespace only.
- Missing: the key is absent, which is only possible in JSON or XML.

**Q23. Should one defect cause knock-on failures?**
Report the root cause only. For example, a malformed date fails its type check, and date rules are skipped for that row. If you choose differently, document it.

**Q24. Can we add defect types not in the catalog?**
Yes. Give each one an id, parameters and an expected check, and include it in your ledger.

## 5. Formats, API mode and pipeline mode

**Q25. Which output formats are required?**
At least four from CSV, JSON, JSON Lines, SQL INSERT, XML, Excel and Parquet. P01 shows all seven.

**Q26. How do we write bad values to Parquet?**
You can't put text into a typed column. Write bad data only to text formats (as P02 does), or document another approach.

**Q27. What must API mode produce?**
Valid and invalid requests and responses, batch requests, and the expected outcome of each. You don't need a running API. See P04.

**Q28. What must pipeline mode produce?**
Partitioned files with arrival order, duplicates, missing batches, schema drift and checkpoint ids. You don't need Kafka. See P03.

## 6. Validation, reproducibility and privacy

**Q29. What makes a good validation report?**
Reconciliation: everything the validator finds is in the ledger, and everything in the ledger is found. The validator should check the written files themselves, not just repeat the ledger.

**Q30. What is the validity rate?**
Valid records divided by total records. Anomaly and boundary records count as valid.

**Q31. Can we use Faker or other libraries?**
Yes, any open-source library is fine; there is no approved list. Keep generated values fictional (for example `example.test` emails and `555-01xx` phone numbers).

**Q32. What does "prevent upload of production data" (requirement 17) mean in practice?**
Your tool generates data from definitions, so it never needs real data. The simplest safe design is to accept definitions only (schemas, configs, data dictionaries) and reject any upload that contains records. Extra checks are a bonus, for example warning on "CONFIDENTIAL" or "PROD" labels, credentials or sensitive field names. When the tool rejects something, it should say why. There is no single required method: choose your own and explain it in your privacy note.

**Q33. Can the tool tell real data from fake data?**
Not reliably, and you are not expected to. Refusing records protects you whether the values are real or not. Say in your privacy note what your checks catch and what they cannot.

## 7. Demo and submission

**Q34. What must the demo show?**
The four use cases (ETL, pipeline, API, web form), a preview of good and bad records, the downloads, a reproducibility rerun (same seed, same hashes), the dashboard, and a short architecture walkthrough. Use the sample schemas for testing and learning; in the demo, use only fictional schemas you wrote yourselves.

**Q35. What must we submit?**
- the prototype;
- source code and a README;
- a one-page architecture diagram;
- four sample configurations;
- an evaluation summary;
- a 3 to 5 minute demo;
- a privacy note;
- an optional backup video.

**Q36. Should our tool work with schemas we have not seen before?**
Yes. It should be generic (section 3 of the problem statement). Test it on the four sample schemas and on schemas you write yourselves.

**Q37. If the samples and the problem statement disagree?**
The problem statement wins. Please tell the organizers.
