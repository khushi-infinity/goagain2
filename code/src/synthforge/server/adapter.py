"""The frontend's request -> what the pipeline reads.

The web app (code/frontend, docs/API.md) sends one request: the uploaded schema files, the
schema it converted in the browser, its generation_config and its profile. Those use the web
app's own names. This module turns them into a CanonicalSchema, a generation config in the
organisers' format and a Profile, so the very same pipeline as the command line runs.

    schema    uploaded files are converted by our own converters (stage 1). If the user
              changed the schema in the browser (a config or a defect names a field our
              conversion doesn't have), or there are no files (a sample or a hand-built
              schema), the browser's schema is translated instead.
    config    volumes, seed, date range, distributions, output formats
    profile   quality mix, and one defects[] rule per enabled web rule

Everything that can't be carried over is listed in Translation.notes, never dropped silently.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..canonical import CanonicalSchema
from ..converters import Hints, convert_text
from ..profiles import BUILT_IN, Profile


class RequestError(ValueError):
    """The request can't be run; message and details go back to the web app (HTTP 422)."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


@dataclass
class Translation:
    schema: CanonicalSchema
    config: dict[str, Any]                     # the organisers' generation_config format
    profile: Profile
    pack_id: str
    schema_source: str                         # "converted from retail.sql (sql_ddl)" / "the browser's schema"
    notes: list[str] = field(default_factory=list)


# ---- names ------------------------------------------------------------------------------------

FORMATS = {"sql": "sql_ddl", "json_schema": "json_schema", "openapi": "openapi", "csv_dict": "csv_dictionary",
           "canonical": "canonical_json"}
OUTPUT_FORMATS = {"csv": "csv", "json": "json", "jsonl": "jsonl", "xml": "xml", "xlsx": "xlsx", "excel": "xlsx",
                  "parquet": "parquet", "sql": "sql_insert", "sql_insert": "sql_insert"}
TYPES = {"string": "string", "text": "text", "integer": "integer", "int": "integer", "decimal": "decimal",
         "number": "decimal", "float": "decimal", "boolean": "boolean", "bool": "boolean", "date": "date",
         "datetime": "timestamp", "timestamp": "timestamp", "enum": "category", "category": "category",
         "uuid": "uuid", "email": "email", "url": "url", "array": "array", "object": "object"}
PROFILES = {"all_valid": "valid", "valid": "valid", "boundary": "boundary", "negative": "negative",
            "mixed": "mixed_quality", "mixed_quality": "mixed_quality", "sparse": "sparse",
            "anomaly": "anomaly_rich", "anomaly_rich": "anomaly_rich", "high_volume": "high_volume",
            "schema_drift": "schema_drift", "custom": "custom"}
# web defect -> our catalog id; None: no dataset-mode equivalent yet (pipeline mode, or not in the catalog)
DEFECTS: dict[str, str | None] = {
    "boundary_values": "BOUNDARY_VALUE", "null_values": "NULL_VALUE", "blank_strings": "BLANK_VALUE",
    "missing_fields": "MISSING_FIELD", "invalid_type": "INVALID_TYPE", "malformed_date": "MALFORMED_DATE",
    "invalid_enum": "INVALID_ENUM", "out_of_range": "OUT_OF_RANGE", "excessive_length": "EXCESSIVE_LENGTH",
    "illegal_chars": "ILLEGAL_CHARACTERS", "duplicate_records": "DUPLICATE_RECORD", "duplicate_pk": "DUPLICATE_KEY",
    "broken_fk": "BROKEN_FOREIGN_KEY", "orphan_records": "ORPHAN_RECORD",
    "incorrect_derived": "INCONSISTENT_FIELD_COMBINATION", "invalid_combination": "INCONSISTENT_FIELD_COMBINATION",
    "inconsistent_totals": "INCONSISTENT_FIELD_COMBINATION", "value_outlier": "VALUE_OUTLIER",
    "duplicate_unique": None, "distribution_shift": None, "volume_spike": None, "late_arriving": None,
    "out_of_order": None, "missing_batches": None, "timestamp_gaps": None, "schema_drift": None,
}
RULE_KINDS = {"incorrect_derived": ("derived_product",), "inconsistent_totals": ("derived_sum",),
              "invalid_combination": ("conditional_required", "compare", "min_age", "max_duration_minutes")}


def translate(request: dict[str, Any]) -> Translation:
    if not isinstance(request, dict):
        raise RequestError("the request body must be a JSON object")
    for key in ("schema", "generation_config", "profile"):
        if not isinstance(request.get(key), dict):
            raise RequestError(f"the request has no '{key}' object", {"missing": key})
    notes: list[str] = []
    web_config, web_profile = request["generation_config"], request["profile"]
    schema, source = _schema(request["schema"], _names_used(web_config, web_profile), notes)
    config = _config(schema, web_config, request.get("project") or {}, notes)
    profile = _profile(web_profile, notes)
    config["profile"] = profile.profile_id
    config["quality_mix"] = {"dataset": {"bad_pct": profile.quality_mix.get("bad_pct", 0),
                                         "anomaly_pct": profile.quality_mix.get("anomaly_pct", 0)}}
    config["defects"], config["boundary_cases"] = _rules(schema, web_profile.get("rules") or [], notes)
    if profile.profile_id == "sparse":
        config.setdefault("optional_field_null_rate", 0.7)
    pack_id = str(web_profile.get("pack_id") or config["config_id"])
    return Translation(schema, config, profile, pack_id, source, notes)


# ---- schema -----------------------------------------------------------------------------------

def _schema(web: dict[str, Any], used: set[tuple[str, str]], notes: list[str]) -> tuple[CanonicalSchema, str]:
    files = [f for f in web.get("source_files") or [] if isinstance(f, dict) and f.get("content")]
    if web.get("source") == "import" and files:
        primary = next((f for f in files if f.get("role") in ("schema", "data_dictionary")), files[0])
        dictionary = next((f for f in files if f.get("role") == "data_dictionary"), None)
        chosen = dictionary or primary                      # our CSV converter reads the dictionary
        fmt = FORMATS.get(str(web.get("source_format")))
        try:
            converted = convert_text(chosen["content"], fmt, Hints(source_name=chosen.get("filename")),
                                     filename=chosen.get("filename") or "").schema
            missing = sorted(f"{e}.{f}" for e, f in used if not _has(converted, e, f))
            if not missing:
                return converted, f"converted from {chosen.get('filename') or 'the uploaded file'} by our {fmt or 'detected'} converter"
            notes.append("the schema was edited in the browser (the config names " + ", ".join(missing[:5])
                         + " that the uploaded file doesn't have), so the browser's schema was used")
        except Exception as exc:                            # a format our converter rejects: say so, go on
            notes.append(f"our converter could not read {chosen.get('filename')}: {exc}; the browser's schema was used")
    canonical = web.get("canonical")
    if not isinstance(canonical, dict) or not canonical.get("entities"):
        raise RequestError("the request has no schema: no readable source file and no canonical.entities")
    return _from_browser(canonical, notes), "the browser's schema"


def _has(schema: CanonicalSchema, entity: str, field_name: str) -> bool:
    e = next((x for x in schema.entities if x.name == entity), None)
    return e is not None and (field_name in ("", "*") or e.has_field(field_name))


def _names_used(config: dict[str, Any], profile: dict[str, Any]) -> set[tuple[str, str]]:
    used = {(str(v.get("entity")), "") for v in config.get("entities") or [] if v.get("entity")}
    used |= {(str(d.get("entity")), str(d.get("field"))) for d in config.get("distributions") or []
             if d.get("entity") and d.get("field") and (d.get("distribution") or "auto") not in ("auto", "relationship")}
    for r in profile.get("rules") or []:
        t = r.get("target") or {}
        if t.get("entity"):
            used.add((str(t["entity"]), str(t.get("field") or "")))
    return used


def _from_browser(web: dict[str, Any], notes: list[str]) -> CanonicalSchema:
    """The web app's schema (type 'enum', pk, maxLength, rules as expressions) -> canonical 1.0."""
    entities, relationships, rules = [], [], []
    for e in web["entities"]:
        fields, pk = [], []
        for f in e.get("fields") or []:
            t = TYPES.get(str(f.get("type", "string")).lower(), "string")
            spec: dict[str, Any] = {"name": f["name"], "type": t, "required": bool(f.get("required") or f.get("pk"))}
            for ours, theirs in (("min", "min"), ("max", "max"), ("min_length", "minLength"), ("max_length", "maxLength"),
                                 ("pattern", "pattern"), ("description", "description")):
                if f.get(theirs) not in (None, ""):
                    spec[ours] = f[theirs]
            if f.get("unique") and not f.get("pk"):
                spec["unique"] = True
            if t == "category":
                spec["enum"] = list(f.get("enum") or []) or ["UNKNOWN"]
            if t == "decimal":
                spec["scale"] = int(f.get("scale", 2))
            if f.get("semantic") and f.get("semantic") != "generic":
                spec["semantic_type"] = f["semantic"]
            if f.get("pk"):
                pk.append(f["name"])
            fields.append(spec)
        entities.append({"name": e["name"], "description": e.get("description") or None, "primary_key": pk, "fields": fields})
    for n, r in enumerate(web.get("relationships") or [], start=1):
        relationships.append({"relationship_id": r.get("relationship_id") or f"REL{n}", "parent": r["parent"],
                              "parent_key": [r["parentField"]], "child": r["child"], "child_key": [r["childField"]],
                              "cardinality": "one_to_one" if str(r.get("cardinality")) in ("1:1", "one_to_one") else "one_to_many",
                              "optional_parent": bool(r.get("optional"))})
    for n, r in enumerate(web.get("rules") or [], start=1):
        if r.get("enabled") is False:
            continue
        rule = _rule_from_browser(r, relationships, f"R{n:02d}")
        if rule is None:
            notes.append(f"rule '{r.get('description') or r.get('type')}' has no canonical equivalent; it is not enforced")
        else:
            rules.append(rule)
    name = str(web.get("name") or "schema")
    schema_id = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "schema"
    return CanonicalSchema.model_validate({"canonical_version": "1.0", "schema_id": schema_id, "title": name,
                                           "entities": entities, "relationships": relationships, "rules": rules})


def _rule_from_browser(r: dict[str, Any], rels: list[dict[str, Any]], rule_id: str) -> dict[str, Any] | None:
    kind, entity, desc = r.get("type"), r.get("entity"), r.get("description")
    base = {"rule_id": rule_id, "entity": entity, "description": desc}
    if kind == "derived":
        operands = re.findall(r"[A-Za-z_]\w*", str(r.get("expression", "")))
        if "*" in str(r.get("expression", "")) and len(operands) >= 2:
            return {**base, "type": "derived_product", "target": r["target"], "operands": operands}
    if kind == "aggregate":
        m = re.match(r"\s*SUM\(\s*(\w+)\.(\w+)\s*\)", str(r.get("expression", "")), re.I)
        rel = next((x for x in rels if m and x["parent"] == entity and x["child"] == m.group(1)), None)
        if m and rel:
            return {**base, "type": "derived_sum", "target": r["target"], "relationship": rel["relationship_id"],
                    "child_field": m.group(2)}
    if kind == "condition":
        when, then = r.get("when") or {}, r.get("then") or {}
        values = [v.strip() for v in str(when.get("value", "")).split(",")] if when.get("op") == "in" else [when.get("value")]
        if when.get("op") in ("=", "in") and then.get("op") in ("not_null", "is_null"):
            # web: "when X then not null" and "when Y then null" -> one conditional_required (required when X)
            if then["op"] == "not_null":
                return {**base, "type": "conditional_required", "field": then["field"],
                        "when": {"field": when["field"], "in": values}, "otherwise": "may_be_empty"}
    if kind == "cross_field" and r.get("op") in (">", ">=", "<", "<=", "=", "!="):
        return {**base, "type": "compare", "left": r["left"], "operator": r["op"], "right": r["right"]}
    return None


# ---- generation config ------------------------------------------------------------------------

def _config(schema: CanonicalSchema, web: dict[str, Any], project: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    seed = web.get("random_seed", web.get("seed", 1))
    config: dict[str, Any] = {
        "config_id": re.sub(r"[^A-Za-z0-9_-]+", "-", str(project.get("name") or schema.schema_id)).strip("-") or "web",
        "config_version": "1.0", "description": project.get("description") or "",
        "seed": int(seed) if str(seed).lstrip("-").isdigit() else abs(hash(str(seed))) % 2**31,
        "volume": {}, "distributions": {}, "outputs": {"formats": []},
    }
    known = {e.name for e in schema.entities}
    for v in web.get("entities") or []:
        name = v.get("entity")
        if name not in known:
            notes.append(f"volume for unknown entity {name!r} ignored")
            continue
        if v.get("volume_mode") == "ratio" and v.get("parent_entity"):
            rel = next((r for r in schema.relationships if r.child == name and r.parent == v["parent_entity"]), None)
            per = max(0, int(round(float(v.get("records_per_parent") or 1))))
            if rel is not None:
                config["volume"][name] = {"relationship": rel.relationship_id, "per_parent": {"min": per, "max": per}}
                continue
            notes.append(f"{name}: no relationship to {v['parent_entity']}, so {v.get('resolved_count')} rows were made instead")
        config["volume"][name] = int(v.get("resolved_count") or v.get("count") or 10)
    for e in schema.entities:                                   # an entity the web app sent no volume for
        config["volume"].setdefault(e.name, 10)

    for d in web.get("distributions") or []:
        spec = _distribution(schema, d, notes)
        if spec is not None:
            config["distributions"][f"{d['entity']}.{d['field']}"] = spec
    dates = web.get("date_range") or {}
    if dates.get("start") and dates.get("end"):
        config["date_range"] = [{"field": f"{e.name}.{f.name}", "start": dates["start"], "end": dates["end"]}
                                for e in schema.entities for f in e.fields
                                if f.type in ("date", "timestamp") and f.min is None and f.max is None
                                and f"{e.name}.{f.name}" not in config["distributions"] and not _in_age_rule(schema, e.name, f.name)]
    for fmt in web.get("output_formats") or ["csv", "json"]:
        ours = OUTPUT_FORMATS.get(str(fmt).lower())
        if ours and ours not in config["outputs"]["formats"]:
            config["outputs"]["formats"].append(ours)
        elif not ours:
            notes.append(f"output format {fmt!r} is not supported; skipped")
    for key in ("locale", "seasonality"):
        if web.get(key) not in (None, "", "none", "en-US"):
            notes.append(f"{key} {web[key]!r} is not used by the generator yet")
    return config


def _in_age_rule(schema: CanonicalSchema, entity: str, name: str) -> bool:
    return any(r.entity == entity and r.type == "min_age" and name in (r.params.get("field"), r.params.get("reference"))
               for r in schema.rules)


def _distribution(schema: CanonicalSchema, d: dict[str, Any], notes: list[str]) -> dict[str, Any] | None:
    kind, p = d.get("distribution") or "auto", d.get("params") or {}
    if kind in ("auto", "relationship", "pattern"):
        return None
    e = next((x for x in schema.entities if x.name == d.get("entity")), None)
    if e is None or not e.has_field(str(d.get("field"))):
        notes.append(f"distribution for unknown field {d.get('entity')}.{d.get('field')} ignored")
        return None
    f = e.field(d["field"])
    num = lambda k: float(p[k]) if p.get(k) not in (None, "") else None
    if kind == "weighted" and isinstance(p.get("weights"), dict):
        weights = {str(k): float(v) for k, v in p["weights"].items() if float(v or 0) > 0}
        if f.type == "boolean" and not weights:
            return None
        return {"type": "weighted", "weights": weights} if weights else None
    if kind == "weighted" and f.type == "boolean" and p.get("pTrue") is not None:
        t = max(0.0, min(100.0, float(p["pTrue"])))
        return {"type": "weighted", "weights": {k: w for k, w in (("true", t), ("false", 100 - t)) if w}}
    if kind == "constant":
        notes.append(f"{e.name}.{f.name}: 'constant' is generated as a single weighted value")
        return {"type": "weighted", "weights": {str(p.get("value", "")): 1}} if p.get("value") not in (None, "") else None
    if f.type in ("date", "timestamp"):
        if kind == "sequential":
            notes.append(f"{e.name}.{f.name}: sequential dates are generated as uniform dates in the date range")
        return None                                         # the date range covers it
    if kind == "uniform":
        spec = {"type": "uniform", "min": num("min"), "max": num("max")}
    elif kind == "normal":
        spec = {"type": "normal", "mean": num("mean"), "stddev": num("std") or num("stddev"), "min": num("min"), "max": num("max")}
        if spec["mean"] is None or not spec["stddev"]:
            return None
    elif kind == "skewed":
        skew = num("skew") or 2.0
        spec = {"type": "skewed", "min": num("min"), "max": num("max"), "decay": round(1 / max(skew, 1.01), 3)}
    elif kind == "sequential":
        spec = {"type": "sequential", "start": num("start") or 1, "step": num("step") or 1}
    else:
        notes.append(f"{e.name}.{f.name}: distribution {kind!r} not supported; the field's default is used")
        return None
    for bound, side in (("min", f.min), ("max", f.max)):    # stay inside the schema's own limits
        if spec.get(bound) is None:
            spec.pop(bound, None)
        elif side is not None and isinstance(side, (int, float)):
            spec[bound] = max(spec[bound], float(side)) if bound == "min" else min(spec[bound], float(side))
    if f.type == "integer":
        spec = {k: (int(v) if isinstance(v, float) and v.is_integer() else v) for k, v in spec.items()}
    return spec


# ---- profile and rules ------------------------------------------------------------------------

def _profile(web: dict[str, Any], notes: list[str]) -> Profile:
    name = PROFILES.get(str(web.get("profile") or "custom"), "custom")
    base = {"profile_id": name, **BUILT_IN.get(name, BUILT_IN["custom"])}
    profile = Profile.from_dict(base, "web app")
    mix = web.get("quality_mix") or {}
    if mix:
        profile.quality_mix = {"bad_pct": float(mix.get("invalid_pct") or 0), "anomaly_pct": float(mix.get("anomalous_pct") or 0),
                               "boundary_valid_pct": float(profile.quality_mix.get("boundary_valid_pct", 0))}
    return profile


def _rules(schema: CanonicalSchema, web_rules: list[dict[str, Any]], notes: list[str]) -> tuple[list[dict], list[dict]]:
    defects, boundary = [], []
    for n, r in enumerate(web_rules, start=1):
        if r.get("enabled") is False:
            continue
        rid = str(r.get("config_rule_id") or f"W{n:02d}")
        web_id = str(r.get("defect_id"))
        ours = DEFECTS.get(web_id)
        if ours is None:
            why = "needs pipeline mode (event streams)" if web_id in ("distribution_shift", "volume_spike", "late_arriving",
                  "out_of_order", "missing_batches", "timestamp_gaps", "schema_drift") else "has no generator equivalent yet"
            notes.append(f"rule {rid} ({r.get('defect_name') or web_id}) {why}; skipped")
            continue
        target = r.get("target") or {}
        entity = target.get("entity")
        if entity not in {e.name for e in schema.entities}:
            notes.append(f"rule {rid}: unknown entity {entity!r}; skipped")
            continue
        field_name = target.get("field") if target.get("field") not in (None, "", "*") else None
        if field_name and not _has(schema, entity, field_name):
            notes.append(f"rule {rid}: {entity} has no field {field_name!r}; skipped")
            continue
        item: dict[str, Any] = {"id": rid, "defect_id": ours, "target": {"entity": entity}, "params": {}}
        how = r.get("targeting") or {}
        value = float(how.get("value") or 0)
        if how.get("mode") == "percentage":
            item["percentage"] = value
        else:
            item["count"] = int(how.get("resolved_count") if how.get("resolved_count") is not None else value)
        if item.get("count") == 0 or item.get("percentage") == 0:
            continue
        p, params = r.get("params") or {}, item["params"]
        if ours in ("BROKEN_FOREIGN_KEY", "ORPHAN_RECORD"):
            rel = next((x for x in schema.relationships if x.child == entity
                        and (field_name is None or field_name in x.child_key)), None)
            if rel is None:
                notes.append(f"rule {rid}: {entity} has no parent relationship; skipped")
                continue
            item["target"]["relationship"] = rel.relationship_id
            if ours == "BROKEN_FOREIGN_KEY":
                item["target"]["field"] = rel.child_key[0]
        elif ours == "INCONSISTENT_FIELD_COMBINATION":
            rule = _schema_rule(schema, entity, field_name, RULE_KINDS[web_id])
            if rule is None:
                notes.append(f"rule {rid}: {entity} has no {'/'.join(RULE_KINDS[web_id])} rule to break; skipped")
                continue
            item["target"]["rule"] = rule
        elif field_name:
            item["target"]["field"] = field_name
        if web_id == "null_values" and p.get("nullStyle") == "empty":
            item["defect_id"], params["value"] = "BLANK_VALUE", ""
        if web_id == "blank_strings" and p.get("ws") == "tabs":
            params["value"] = "\t\n"
        if web_id == "invalid_enum" and p.get("token"):
            params["value"] = p["token"]
        if web_id == "out_of_range" and p.get("direction") in ("above", "below"):
            params["side"] = p["direction"]
        if web_id == "excessive_length" and p.get("overBy") not in (None, ""):
            params["extra"] = max(1, int(float(p["overBy"])))
        if web_id == "illegal_chars" and p.get("chars"):
            params["chars"] = str(p["chars"])
        if web_id == "boundary_values" and p.get("edge") in ("min", "max"):
            params["side"] = p["edge"]
        sel = (r.get("selection") or {}).get("strategy")
        if sel in ("first", "last") and "count" in item:
            notes.append(f"rule {rid}: selection '{sel}' is applied as random rows")
        elif sel == "conditional":
            notes.append(f"rule {rid}: conditional selection is not supported yet; random rows were used")
        (boundary if ours == "BOUNDARY_VALUE" else defects).append(item)
    return defects, boundary


def _schema_rule(schema: CanonicalSchema, entity: str, field_name: str | None, kinds: tuple[str, ...]) -> str | None:
    for r in schema.rules:
        if r.entity == entity and r.type in kinds:
            p = r.params
            if field_name is None or field_name in (p.get("target"), p.get("field"), p.get("left"), p.get("end")):
                return r.rule_id
    return next((r.rule_id for r in schema.rules if r.entity == entity and r.type in kinds), None)
