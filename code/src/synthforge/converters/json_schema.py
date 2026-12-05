"""JSON Schema -> common format.

A JSON Schema describes one record type: it becomes one entity, its properties become
fields (mapping in common/jsonschema_fields.py). A schema whose top level only holds
definitions ($defs) gives one entity per object definition.

JSON Schema has no keys, relationships or cross-field rules, so:
    primary key     the first required uuid field named *_id (reported as a guess), or x-primary-key
    stream block    guessed for event records (event_time + ingest_time), or x-stream
    rules           read from text: "Rule R01: ingest_time >= event_time" in a description, or x-rules
"""
from __future__ import annotations

import re
from typing import Any

from .base import ConversionError, Converter, Hints, Notes
from .common.documents import load_json_or_yaml
from .common.jsonschema_fields import guess_primary_key, object_to_fields, resolve_refs
from .common.names import find_version, name_from_title, schema_id_from_filename
from .common.rule_text import (
    context_for,
    find_rule_sentences,
    parse_rule_text,
    rule_ids_mentioned,
    rules_from_mentions,
)
from .common.streams import infer_stream
from .registry import register


@register
class JsonSchemaConverter(Converter):
    format_id = "json_schema"
    label = "JSON Schema"
    extensions = (".schema.json", ".schema.yaml", ".schema.yml")

    def sniff(self, text: str, filename: str = "") -> int:
        head = text[:5000]
        if re.search(r"""(?:^|[{,])\s*["']?(openapi|swagger|canonical_version)["']?\s*:""", head, re.M):
            return 0
        score = 4 if filename.lower().endswith(self.extensions) else 0
        if re.search(r"""["']?\$schema["']?\s*:""", head):
            score += 6
        elif re.search(r'"properties"\s*:', head):
            score += 3
        return score

    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        doc = load_json_or_yaml(text)
        if not isinstance(doc, dict):
            raise ConversionError("JSON Schema: the document is not an object")
        doc = resolve_refs(doc, doc)
        record_types = self._record_types(doc, hints, notes)
        if not record_types:
            raise ConversionError("JSON Schema: no object with properties found")

        entities, rules = [], []
        for name, obj in record_types:
            entity = self._entity(name, obj, notes)
            entities.append(entity)
            rules += self._rules(entity, obj, doc, notes, taken={r["rule_id"] for r in rules})

        version = hints.schema_version or find_version(doc.get("$id"), doc.get("title")) or "1.0.0"
        return {
            "schema_id": hints.schema_id or schema_id_from_filename(hints.source_name)
                         or name_from_title(doc.get("title")) or "json_schema",
            "schema_version": version,
            "title": hints.title or doc.get("title"),
            "description": doc.get("description"),
            "entities": entities,
            "relationships": [],
            "rules": sorted(rules, key=lambda r: r["rule_id"]),
        }

    @staticmethod
    def _record_types(doc: dict[str, Any], hints: Hints, notes: Notes) -> list[tuple[str, dict[str, Any]]]:
        """The object schemas that become entities, with their names."""
        if doc.get("properties"):
            name = hints.entity_name or name_from_title(doc.get("title")) or schema_id_from_filename(hints.source_name)
            if not hints.entity_name:
                notes.inferred(name or "record", "entity name made from the schema title; pass entity_name to choose it")
            return [(name or "record", doc)]
        definitions = doc.get("$defs") or doc.get("definitions") or {}
        return [(name, obj) for name, obj in definitions.items() if isinstance(obj, dict) and obj.get("properties")]

    @staticmethod
    def _entity(name: str, obj: dict[str, Any], notes: Notes) -> dict[str, Any]:
        fields = object_to_fields(obj, name, notes)
        primary_key = obj.get("x-primary-key") or guess_primary_key(fields)
        if primary_key and not obj.get("x-primary-key"):
            notes.inferred(name, f"primary key {primary_key[0]} guessed (first required uuid field named *_id)")
        entity = {"name": name, "primary_key": list(primary_key), "fields": fields}
        infer_stream(entity, notes, declared=obj.get("x-stream"))
        return entity

    @staticmethod
    def _rules(entity: dict[str, Any], obj: dict[str, Any], doc: dict[str, Any], notes: Notes,
               taken: set[str]) -> list[dict[str, Any]]:
        """x-rules first, then 'Rule Rnn: ...' sentences, then rules fields only mention."""
        ctx = context_for(entity)
        rules: list[dict[str, Any]] = []
        written = [(x.get("id"), x.get("rule", "")) for x in obj.get("x-rules", []) if isinstance(x, dict)]
        written += find_rule_sentences(obj.get("description"))
        if obj is not doc:
            written += find_rule_sentences(doc.get("description"))
        for rule_id, sentence in written:
            if not rule_id or rule_id in taken | {r["rule_id"] for r in rules}:
                continue
            rule = parse_rule_text(rule_id, sentence, ctx)
            if rule:
                rules.append(rule)
                notes.inferred(f"rule {rule_id}", f"{rule['type']} read from the schema text: {sentence}")
            else:
                notes.lost(f"rule {rule_id}", f"not understood: {sentence}")

        descriptions = {f["name"]: f.get("description", "") for f in entity["fields"]}
        mentions: dict[str, list[str]] = {}
        for field_name, text in descriptions.items():
            for rule_id in rule_ids_mentioned(text):
                mentions.setdefault(rule_id, []).append(field_name)
        rules += rules_from_mentions(mentions, descriptions, ctx, taken | {r["rule_id"] for r in rules}, notes)
        return rules
