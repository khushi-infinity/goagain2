# CodeItOn Hackathon
This repository builds a synthetic data generation engine, for multiple input schemas and configurations and multiple output formats. Please refer to `docs/Data and FAQs/Problem_Statement.md` for the full problem statement.

# Agent Instructions for the CodeItOn Hackathon

These instructions apply to the Wells Fargo hackathon workspace and its subdirectories. The submission repository is `codeiton26-uc08-t36/`. Unless stated otherwise, repository paths and commands below are relative to that directory.

## Working style

* Prefer quality, simplicity, robustness, scalability, and long-term maintainability over saving development effort. Keep the architecture proportionate to a working hackathon prototype.
* Read the existing code and requirements before making changes. Do not assume a framework, package manager, or test command exists just because the starter README mentions it.
* Build working, end-to-end functionality in small increments. Do not replace real generation, validation, downloads, or demo results with hardcoded outputs.
* Do not work in the `main` branch. Always work and commit in new branches. Merge only when prompted, and have the user verify the merge before merging.
* Report what changed, what was actually verified, and any remaining limitations. Do not claim checks passed unless they ran.

## Project and source of truth

* This is CodeItOn 2026, use case UC08, team T36: SynthForge, a configurable synthetic data and test scenario generator.
* Read `USE_CASE.md`, the complete official PDF at `docs/Use case/UC08_SynthForge_Problem_Statement.pdf`, `docs/Data and FAQs/Problem_Statement.md`, and `docs/Data and FAQs/FAQ.md` before implementation.
* The official PDF is authoritative. The Markdown statement and FAQs provide operational detail, but do not silently override the PDF. In particular, the PDF marks cross-field rules, API mode, pipeline mode, and configuration management as good-to-have, while the Markdown statement lists them without that qualification. Flag material conflicts rather than inventing a resolution.
* Still plan for all four demonstration use cases and reusable configurations: relational ETL, pipeline events, API payloads, and web forms. Do not hardcode the generator to the supplied retail or shipment schemas.
* Treat organizer files as read-only: `USE_CASE.md`, `submission.yaml`, `docs/Use case/`, `docs/Data and FAQs/`, and the original presentation template. Do not change roster details or edit sample data to make tests pass.
* `docs/Data and FAQs/*/SynthForge_Sample_Data/` is the extracted reference package. Start with its `README.md` and `How_To_Use_Data.md`. Preserve this package unchanged.

## Tools and dependencies

* Use Context7 when looking up library or framework documentation, when available. If unavailable, use official documentation and state the limitation instead of guessing APIs.
* For diagrams, load the Mermaid or Excalidraw skill. Prefer Mermaid for Markdown-based diagrams and Excalidraw for brainstorming. Provide a judge-viewable artifact in `artifacts/arch/`.
* AI is optional. If added for schema suggestions, keep it outside deterministic seeded generation and provide an offline path.

## Validation and privacy

* Write regression tests alongside each feature, using fictional fixtures. Put submission tests under `code/test/` and implementation under `code/src/` unless there is a deliberate, documented layout change.
* Validate the files actually written, not just in-memory records or ledger expectations. Reconcile detected findings with the ledger in both directions and report missed defects and unexplained findings.
* Test counts, quality allocation, uniqueness, referential integrity, schema and business-rule conformance, format round-trips, invalid inputs, and reproducibility hashes. Cover root-cause handling so one malformed field does not create misleading cascading failures.
* Use supplied packs to check behavior and internal consistency, not to demand identical random rows from a different generator. Add unseen, team-created schemas to prove the implementation is generic.
* Accept definitions only: schemas, configurations, and data dictionaries. Reject uploaded records, production datasets, credentials, and confidential material with an explanation. Document safeguards and their limits; do not claim reliable real-versus-fictional data detection.
* Keep all generated values fictional, using safe example domains and reserved contact values. Never copy, reconstruct, or expose customer, employee, production, or confidential data.
* Never commit `.env`, real keys, credentials, or secrets. Keep `.env.example` complete with harmless dummy values. Avoid logging sensitive uploads or evaluating untrusted schema expressions as executable code.

## Build and verification

* The current starter has no implemented application or established language-specific test command. Its README and Dockerfile are placeholders, not proof of a working setup. Update commands here when the real stack is established.
* Replace the placeholder Dockerfile with a working image that includes the application and its test runner. Copy only committed files and ensure builds and tests do not depend on this laptop's environment or sibling folders.
* Account for the organizers' fresh-clone, offline evaluation. Package required dependencies and assets through a documented approach; runtime and tests must not require downloads or external services.
* Bind the application to `0.0.0.0`, expose its listening port, and start successfully with `.env.example` values. Prefer port 8080, a `GET /health` route, a non-root container user, and a `.dockerignore`.
* From the repository root, run `bash .github/scripts/self-check.sh` after major implementation changes and before submission when Docker is available. It builds the image, runs detected tests without network access, probes HTTP, and checks artifacts. Review warnings as well as the exit status.
* Also verify from a genuinely fresh clone or clean checkout containing only committed files. The local self-check script builds its current working directory; it does not itself create a fresh clone.
* Run the real stack's unit and integration tests, exercise schema-to-download flows, parse exported files, and demonstrate a same-seed rerun. Record blockers honestly if Docker or another prerequisite is unavailable.

## Submission and commits

* Follow conventional commits (`feat`, `fix`, `docs`, `test`, `build`, `chore`, etc.). Keep commits small and incremental, with separate commits for distinct functionality and descriptive explanations for fixes.
* Before committing, inspect the diff, run relevant checks, and stage only task-owned files. Do not push, rewrite history, or alter team configuration unless explicitly authorized.
* Replace the starter README with real setup, architecture, supported features, assumptions, limitations, security, and team information while preserving its required section headings.
* Keep the one-page architecture diagram in `artifacts/arch/`, the demo link in `artifacts/demo/DEMO.md`, and the completed presentation in `docs/CodeItOn_LT_Demo_UC08_Team36_2026.pptx`. Copy the template; do not edit the original. Remove slide placeholders and the guidance slide.
* Include four reusable configurations, an evaluation summary, and a privacy/responsible-data note. Demonstrate the four use cases, good/bad previews, downloads, dashboard, and reproducibility in the 3-to-5-minute demo.
