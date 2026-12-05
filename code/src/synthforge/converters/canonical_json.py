"""Canonical JSON -> common format: the input is already in the common format.

It is checked (models and consistency) and passed through unchanged, so every
input, including the organisers' own *.canonical.json files, enters the same way.
"""
from __future__ import annotations

import json
from typing import Any

from ..canonical import CANONICAL_VERSION
from .base import ConversionError, Converter, Hints, Notes
from .registry import register


@register
class CanonicalJsonConverter(Converter):
    format_id = "canonical_json"
    label = "Canonical JSON (already in the common format)"
    extensions = (".canonical.json",)
    tidy = False          # pass it through exactly as written

    def sniff(self, text: str, filename: str = "") -> int:
        score = 5 if filename.lower().endswith(self.extensions) else 0
        return score + (10 if '"canonical_version"' in text[:5000] else 0)

    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        data = json.loads(text)
        if not isinstance(data, dict) or "canonical_version" not in data:
            raise ConversionError("canonical JSON: 'canonical_version' is missing")
        if str(data["canonical_version"]) != CANONICAL_VERSION:
            notes.warning("canonical_version", f"version {data['canonical_version']} is not {CANONICAL_VERSION}; read as-is")
        notes.info("schema", "already in the common format: checked and passed through unchanged")
        return data
