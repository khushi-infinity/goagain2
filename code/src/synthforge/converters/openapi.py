"""OpenAPI 3.x contract -> common format.

    request bodies, 200/201 response bodies   entities (in the order the paths first use them)
    their properties                          fields (same mapping as JSON Schema)
    x-rules on a schema                       rules (read by rule_text)
    paths and operations                      the "api" block: method, path, request, responses

Error bodies (422) and per-item batch results (207) describe the API's answers, not
records, so they appear in the api block but do not become entities.
"""
from __future__ import annotations

import re
from typing import Any

from .base import ConversionError, Converter, Hints, Notes
from .common.documents import load_json_or_yaml
from .common.jsonschema_fields import guess_primary_key, object_to_fields, resolve_refs
from .common.names import name_from_title, schema_id_from_filename, snake_case
from .common.rule_text import context_for, parse_rule_text
from .registry import register

_HTTP_METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
_RECORD_STATUSES = ("200", "201")


@register
class OpenApiConverter(Converter):
    format_id = "openapi"
    label = "OpenAPI 3.x contract"
    extensions = (".openapi.yaml", ".openapi.yml", ".openapi.json")

    def sniff(self, text: str, filename: str = "") -> int:
        score = 4 if filename.lower().endswith(self.extensions) else 0
        return score + (6 if re.search(r"""(?:^|[{,])\s*["']?(openapi|swagger)["']?\s*:""", text[:5000], re.M) else 0)

    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        doc = load_json_or_yaml(text)
        if not isinstance(doc, dict) or not ("paths" in doc or "components" in doc):
            raise ConversionError("OpenAPI: no 'paths' or 'components' found")
        components = (doc.get("components") or {}).get("schemas") or {}

        record_names: list[str] = []          # component schemas that become entities, first use first
        endpoints = []
        for path, operations in (doc.get("paths") or {}).items():
            for method, op in (operations or {}).items():
                if method.lower() not in _HTTP_METHODS or not isinstance(op, dict):
                    continue
                request, request_label = _body(op.get("requestBody"))
                _add(record_names, request)
                responses = {}
                for status, response in (op.get("responses") or {}).items():
                    name, label = _body(response)
                    responses[str(status)] = label
                    if str(status) in _RECORD_STATUSES:
                        _add(record_names, name)
                endpoints.append({"method": method.upper(), "path": path, "request": request_label,
                                  "responses": responses})

        entities, rules = [], []
        for name in record_names:
            if name not in components:
                notes.lost(name, "schema referenced but not found under components/schemas")
                continue
            schema = resolve_refs(components[name], doc)
            entity_name = snake_case(name)
            fields = object_to_fields(schema, entity_name, notes)
            primary_key = schema.get("x-primary-key") or guess_primary_key(fields)
            if primary_key and not schema.get("x-primary-key"):
                notes.inferred(entity_name, f"primary key {primary_key[0]} guessed (first required uuid field named *_id)")
            entity = {"name": entity_name, "description": schema.get("description"),
                      "primary_key": list(primary_key), "fields": fields}
            entities.append(entity)
            rules += _x_rules(entity, schema.get("x-rules") or [], notes)

        info = doc.get("info") or {}
        return {
            "schema_id": hints.schema_id or name_from_title(info.get("title"))
                         or schema_id_from_filename(hints.source_name) or "api_contract",
            "schema_version": hints.schema_version or str(info.get("version") or "1.0.0"),
            "title": hints.title or info.get("title"),
            "description": (info.get("description") or "").strip() or None,
            "entities": entities,
            "relationships": [],
            "rules": sorted(rules, key=lambda r: r["rule_id"]),
            "api": {"endpoints": endpoints},
        }


def _x_rules(entity: dict[str, Any], x_rules: list[Any], notes: Notes) -> list[dict[str, Any]]:
    ctx = context_for(entity)
    rules = []
    for item in x_rules:
        rule_id, sentence = (item.get("id"), item.get("rule", "")) if isinstance(item, dict) else (None, str(item))
        rule_id = rule_id or f"R{len(rules) + 1:02d}"
        rule = parse_rule_text(rule_id, sentence, ctx)
        if rule:
            rules.append(rule)
            notes.inferred(f"rule {rule_id}", f"{rule['type']} read from x-rules: {sentence}")
        else:
            notes.lost(f"rule {rule_id}", f"x-rule not understood: {sentence}")
    return rules


def _body(container: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """(component name or None, label for the api block) of a request or response body."""
    content = (container or {}).get("content") or {}
    media = next(iter(content.values()), None) if content else None
    schema = (media or {}).get("schema")
    if not schema:
        return None, None
    ref = _ref_name(schema)
    if ref:
        return ref, snake_case(ref)
    wrapped = _wrapped_list(schema)
    if wrapped:
        return wrapped
    return None, "inline object"


def _wrapped_list(schema: dict[str, Any]) -> tuple[str, str] | None:
    """{"items": [AppointmentRequest, ...]} bodies: name the element type and the allowed count."""
    props = schema.get("properties") or {}
    if len(props) != 1:
        return None
    key, array = next(iter(props.items()))
    item = _ref_name((array or {}).get("items"))
    if (array or {}).get("type") != "array" or not item:
        return None
    count = ""
    if "minItems" in array and "maxItems" in array:
        count = f" ({array['minItems']}-{array['maxItems']} items)"
    return item, f'{{"{key}": [{snake_case(item)}, ...]}}{count}'


def _ref_name(node: dict[str, Any] | None) -> str | None:
    ref = (node or {}).get("$ref", "")
    return ref.rsplit("/", 1)[-1] if isinstance(ref, str) and ref.startswith("#/components/schemas/") else None


def _add(names: list[str], name: str | None) -> None:
    if name and name not in names:
        names.append(name)
