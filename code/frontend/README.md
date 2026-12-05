# SynthForge — frontend

This is the frontend for SynthForge's New Generation workflow, a single page with six steps. It needs no build tools and no dependencies.

* **Run it:** open `dist/synthforge.html` in a browser, or serve the `dist/` folder.
* **Edit it:** change the files in `src/`, then run `python3 build.py` to rebuild `dist/synthforge.html`.
* **Backend contract:** see `docs/API.md` and `docs/openapi.yaml`. The base URL is set in `<meta name="synthforge-api-base">` and defaults to `/api/v1`.

## The six steps

1. **Schema.** Import JSON Schema, OpenAPI, SQL DDL, CSV + data dictionary or canonical JSON, or start from a sample. The schema is converted to the canonical format in the browser.
2. **Relationships & Rules.** Review entities and fields, edit relationships and business rules.
3. **Generation Configuration.** Set volumes, seed, dates, locale, output formats and distributions.
4. **Scenario Builder.** Pick a testing profile, set the quality mix, configure defects and check feasibility.
5. **Preview & Generate.** Review the plan, then choose one of two buttons:
   * **Generate Synthetic Dataset** sends `POST /generation-jobs` with the schema, `generation_config` and `profile` in one request, then polls the job.
   * **Upload Configuration Generation** downloads `generation_config.json` and `profile.json` in one zip.
6. **Results & Export.** Shows the summary, quality report and downloads that the backend returns.

If the backend isn't reachable, step 5 offers two options: download the exact request body, or run the in-browser generator. The results page then labels the data as generated in the browser.

## Source files (`src/js`, loaded in order)

| File | Purpose |
|---|---|
| `01-util.js` | Formatting, seeded random numbers, CSV, a ZIP writer, icons, downloads |
| `02-catalog.js` | Data types, semantic types, defect catalogue, testing profiles, sample schemas |
| `03-store.js` | App state and saving to browser storage |
| `04-parsers.js` | Schema importers that produce the canonical schema |
| `05-engine.js` | In-browser generator and validator, used only when running without the backend |
| `06-charts.js` | SVG charts |
| `07-app.js` | Rendering, events, page header, dialogs |
| `08-pages.js` | Page-level actions |
| `09-wizard.js` | Workflow and steps 1–4 |
| `10-results.js` | Step 5, the in-browser generation fallback, local results |
| `11-backend.js` | **API client, request payload, and the `generation_config.json` / `profile.json` export** |
