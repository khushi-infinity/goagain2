"""The web backend: requests shaped exactly like the web app builds them (docs/API.md), run
through the real pipeline. A job must finish, its ledger must match the validator, and the
results must have the shape the web app reads (summary, quality_report.sections, artifacts)."""
import csv
import io
import json
import zipfile

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from synthforge.server import create_app, translate  # noqa: E402
from synthforge.server.adapter import RequestError  # noqa: E402

RETAIL_SQL = "01_schemas/relational_etl/retail_orders.sql"


def _browser_retail() -> dict:
    """The web app's own Retail Orders sample, as SF.exportCanonical() sends it."""
    f = lambda name, type_, **o: {"name": name, "type": type_, "required": o.get("required", True), "pk": o.get("pk", False),
                                  "unique": o.get("unique", False), "min": o.get("min"), "max": o.get("max"),
                                  "minLength": None, "maxLength": o.get("maxLength"), "pattern": o.get("pattern"),
                                  "enum": o.get("enum", []), "semantic": "generic"}
    return {
        "canonical_version": "1.0", "name": "Retail Orders", "source_format": "sample",
        "entities": [
            {"name": "customers", "fields": [f("customer_id", "integer", pk=True, unique=True), f("full_name", "string", maxLength=80),
                                             f("email", "string", unique=True, maxLength=120, pattern="^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"),
                                             f("age", "integer", min=18, max=90),
                                             f("account_type", "enum", enum=["STANDARD", "PREMIUM", "BUSINESS"]),
                                             f("city", "string", required=False, maxLength=60), f("created_at", "datetime")]},
            {"name": "orders", "fields": [f("order_id", "integer", pk=True, unique=True), f("customer_id", "integer"),
                                          f("order_date", "datetime"),
                                          f("status", "enum", enum=["PLACED", "SHIPPED", "DELIVERED", "CANCELLED", "RETURNED"]),
                                          f("delivered_at", "datetime", required=False), f("total_amount", "decimal", min=0)]},
            {"name": "order_items", "fields": [f("item_id", "integer", pk=True, unique=True), f("order_id", "integer"),
                                               f("sku", "string", pattern="^SKU-\\d{5}$"), f("quantity", "integer", min=1, max=10),
                                               f("unit_price", "decimal", min=1, max=2500), f("line_total", "decimal", min=0)]},
        ],
        "relationships": [
            {"parent": "customers", "parentField": "customer_id", "child": "orders", "childField": "customer_id", "cardinality": "1:N"},
            {"parent": "orders", "parentField": "order_id", "child": "order_items", "childField": "order_id", "cardinality": "1:N"},
        ],
        "rules": [
            {"type": "derived", "entity": "order_items", "target": "line_total", "expression": "quantity * unit_price"},
            {"type": "aggregate", "entity": "orders", "target": "total_amount", "expression": "SUM(order_items.line_total)"},
            {"type": "condition", "entity": "orders", "when": {"field": "status", "op": "=", "value": "DELIVERED"},
             "then": {"field": "delivered_at", "op": "not_null", "value": ""}},
            {"type": "cross_field", "entity": "orders", "left": "delivered_at", "op": ">=", "right": "order_date"},
        ],
    }


def _rule(rid, defect, entity, field="*", count=2, cls="invalid", **params):
    return {"config_rule_id": rid, "defect_id": defect, "case_class": cls, "enabled": True,
            "target": {"entity": entity, "field": field}, "targeting": {"mode": "count", "value": count, "resolved_count": count},
            "selection": {"strategy": "random", "condition": None}, "params": params}


def _request(schema: dict, rules: list, profile="mixed", source="sample", files=(), fmt="sample", volumes=None) -> dict:
    volumes = volumes or [{"entity": "customers", "volume_mode": "fixed", "count": 40, "resolved_count": 40},
                          {"entity": "orders", "volume_mode": "ratio", "parent_entity": "customers", "records_per_parent": 2, "resolved_count": 80},
                          {"entity": "order_items", "volume_mode": "ratio", "parent_entity": "orders", "records_per_parent": 2, "resolved_count": 160}]
    return {
        "request_id": "req_test", "submitted_at": "2026-12-06T10:15:00.000Z", "client": {"app": "synthforge-web", "version": "1.0"},
        "project": {"id": "prj_1", "name": "Retail Order ETL Testing", "description": "", "use_case": "relational_etl"},
        "schema": {"source": source, "source_format": fmt, "source_files": list(files), "canonical": schema},
        "generation_config": {"config_version": "1.0", "random_seed": 20261206, "locale": "en-US",
                              "date_range": {"start": "2026-01-01", "end": "2026-11-30"}, "seasonality": "none",
                              "output_formats": ["csv", "json", "jsonl"], "entities": volumes,
                              "distributions": [{"entity": "orders", "field": "status", "distribution": "weighted",
                                                 "params": {"weights": {"PLACED": 20, "SHIPPED": 20, "DELIVERED": 50, "CANCELLED": 10}}},
                                                {"entity": "customers", "field": "age", "distribution": "normal",
                                                 "params": {"mean": 40, "std": 10, "min": 18, "max": 90}}]},
        "profile": {"profile_version": "1.0", "pack_id": "PK-TEST0001", "profile": profile, "profile_name": "Mixed Quality",
                    "random_seed": 20261206, "quality_mix": {"valid_pct": 85, "invalid_pct": 10, "anomalous_pct": 5}, "rules": rules},
    }


@pytest.fixture
def client():
    return TestClient(create_app(wait=True))


def _run(client, body) -> dict:
    r = client.post("/api/v1/generation-jobs", json=body)
    assert r.status_code in (200, 202), r.text
    job = client.get(f"/api/v1/generation-jobs/{r.json()['job_id']}").json()
    assert job["status"] == "completed", job.get("error")
    return job


def test_browser_schema_with_defects_runs_end_to_end(client):
    rules = [_rule("def_1", "null_values", "customers", "full_name"), _rule("def_2", "out_of_range", "order_items", "quantity", direction="above"),
             _rule("def_3", "duplicate_pk", "customers"), _rule("def_4", "broken_fk", "orders", "customer_id"),
             _rule("def_5", "value_outlier", "order_items", "unit_price", cls="anomalous"),
             _rule("def_6", "inconsistent_totals", "orders", "total_amount"),
             _rule("def_7", "volume_spike", "orders", cls="anomalous")]
    job = _run(client, _request(_browser_retail(), rules))
    s = job["summary"]
    assert s["records_generated"] >= 280 and s["schema_validation_status"] == "passed" and s["status"] == "PASS"
    sections = {x["key"]: x for x in job["quality_report"]["sections"]}
    assert sections["schema"]["status"] == sections["reconciliation"]["status"] == "pass"
    assert "def_7" in sections["notes"]["detail"]                      # a pipeline defect is reported, not dropped
    names = {a["name"] for a in job["artifacts"]}
    assert {"anomaly_ledger.csv", "quality_report.json", "manifest.json", "canonical_schema.json"} <= names
    ledger_id = next(a["artifact_id"] for a in job["artifacts"] if a["name"] == "anomaly_ledger.csv")
    ledger = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/generation-jobs/{job['job_id']}/artifacts/{ledger_id}").text)))
    assert {r["pack_id"] for r in ledger} == {"PK-TEST0001"}
    assert {r["config_rule_id"] for r in ledger} == {"def_1", "def_2", "def_3", "def_4", "def_5", "def_6"}
    bundle = zipfile.ZipFile(io.BytesIO(client.get(f"/api/v1/generation-jobs/{job['job_id']}/bundle").content))
    assert "anomaly_ledger.csv" in bundle.namelist()


def test_uploaded_sql_is_converted_by_our_stage_1(client, samples):
    sql = samples.read_text(RETAIL_SQL)
    rules = [_rule("d1", "invalid_enum", "orders", "status", token="ON_HOLD"), _rule("d2", "illegal_chars", "customers", "email", chars="<>")]
    volumes = [{"entity": e, "volume_mode": "fixed", "count": n, "resolved_count": n}
               for e, n in (("suppliers", 5), ("products", 20), ("customers", 30), ("loyalty_accounts", 10), ("orders", 60))]
    volumes.append({"entity": "order_items", "volume_mode": "ratio", "parent_entity": "orders", "records_per_parent": 2, "resolved_count": 120})
    body = _request({"canonical_version": "1.0", "name": "retail", "entities": [{"name": "x", "fields": []}]}, rules, source="import",
                    fmt="sql", files=[{"role": "schema", "filename": "retail_orders.sql", "content": sql}], volumes=volumes)
    body["generation_config"]["distributions"] = []
    job = _run(client, body)
    sections = {x["key"]: x for x in job["quality_report"]["sections"]}
    assert "converted from retail_orders.sql" in sections["schema_source"]["detail"]
    assert sections["reconciliation"]["status"] == "pass"


def test_every_web_profile_runs(client):
    for profile in ("all_valid", "boundary", "negative", "mixed", "sparse", "anomaly", "high_volume", "schema_drift", "custom"):
        rules = [] if profile == "all_valid" else [_rule("b1", "boundary_values", "customers", "age", cls="boundary", edge="max"),
                                                   _rule("n1", "missing_fields", "customers", "full_name")]
        job = _run(client, _request(_browser_retail(), rules, profile=profile))
        assert job["summary"]["status"] == "PASS", (profile, job["quality_report"])


def test_bad_requests_get_a_clear_422(client):
    r = client.post("/api/v1/generation-jobs", json={"schema": {}})
    assert r.status_code == 422 and r.json()["message"]
    assert client.get("/api/v1/generation-jobs/job_nope").status_code == 404
    with pytest.raises(RequestError):
        translate({"schema": {"source": "sample"}, "generation_config": {}, "profile": {}})


def test_the_web_app_is_served(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


# ---- upload and generate (the main page) -------------------------------------------------------

PACKS = {"P01": "P01_retail_orders_valid", "P02": "P02_retail_orders_mixed_quality",
         "P04": "P04_appointments_api_negative", "P05": "P05_event_registration_boundary"}


def _upload(samples, pack, extra_schemas=(), schema_name=None):
    config = samples.read_bytes(f"03_sample_packs/{pack}/input/generation_config.json")
    path = json.loads(config)["schema"]["path"]
    files = [("config", ("generation_config.json", config, "application/json")),
             ("schemas", (schema_name or path.rsplit("/", 1)[-1], samples.read_bytes(path), "application/octet-stream"))]
    files += [("schemas", (name, data, "application/octet-stream")) for name, data in extra_schemas]
    return files


@pytest.mark.parametrize("pack", PACKS)
def test_upload_config_and_schema_and_download_the_zip(client, samples, pack):
    r = client.post("/api/v1/runs", files=_upload(samples, PACKS[pack]))
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "PASS", run
    assert any("nothing else" in s for s in run["steps"])
    names = zipfile.ZipFile(io.BytesIO(client.get(run["download"]).content)).namelist()
    assert {"output/anomaly_ledger.csv", "output/quality_report.json", "output/manifest.json",
            "input/generation_config.json"} <= set(names)


def test_several_schemas_the_one_the_config_names_is_used(client, samples):
    sql = ("retail_orders.sql", samples.read_bytes(RETAIL_SQL))
    r = client.post("/api/v1/runs", files=_upload(samples, PACKS["P02"], extra_schemas=[sql]), data={"formats": "csv"})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["steps"][0].startswith("schema retail_orders.canonical.json read as canonical_json")
    assert "also uploaded: retail_orders.sql" in run["steps"][0]
    assert not any("retail_orders.sql" in n for n in run["notes"])       # the config names it (also_available_as)
    assert all(f["path"].startswith(("data/csv/", "anomaly", "quality", "manifest")) for f in run["files"])


def test_one_schema_with_another_name_is_still_used(client, samples):
    r = client.post("/api/v1/runs", files=_upload(samples, PACKS["P05"], schema_name="my_schema.json"))
    assert r.status_code == 200 and r.json()["status"] == "PASS", r.text


def test_upload_problems_are_explained(client, samples):
    files = _upload(samples, PACKS["P02"])
    r = client.post("/api/v1/runs", files=files[:1])                                  # no schema
    assert r.status_code == 422 and "schema" in r.json()["message"]
    r = client.post("/api/v1/runs", files=files[1:])                                  # no config
    assert r.status_code == 422 and "generation config" in r.json()["message"]
    r = client.post("/api/v1/runs", files=[("config", files[1][1]), ("schemas", files[1][1])])    # schema as config
    assert r.status_code == 422 and "does not look like a generation config" in r.json()["message"]
    two = files + [("schemas", ("other.sql", samples.read_bytes(RETAIL_SQL), "text/plain"))]
    two[1] = ("schemas", ("renamed.json",) + files[1][1][1:])                          # none has the configured name
    r = client.post("/api/v1/runs", files=two)
    assert r.status_code == 422 and "schema.path names retail_orders.canonical.json" in r.json()["message"]
    page = client.get("/").text
    assert "1. Generation config" in page and "2. Schema files" in page
