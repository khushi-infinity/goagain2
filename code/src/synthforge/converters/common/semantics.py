"""Generation hints ('semantic_type') guessed from field names.

The generator uses them to make realistic values, e.g. a person's name rather than
random letters. They never change what counts as valid, so a wrong guess is harmless.
A hint already present in the source is kept.
"""
from __future__ import annotations

import re
from typing import Any

# (field name pattern, semantic type), checked in order.
_GUESSES: tuple[tuple[str, str], ...] = (
    (r"full_name|person_name|customer_name|contact_name", "person.full_name"),
    (r"first_name|given_name|forename", "person.first_name"),
    (r"last_name|family_name|surname", "person.last_name"),
    (r"company|company_name|supplier_name|vendor_name|organisation|organization", "company.name"),
    (r"product_name|item_name", "product.name"),
    (r"(\w+_)?email(_address)?", "person.email"),
    (r"(\w+_)?phone(_number)?|mobile", "person.phone"),
    (r"city|town", "address.city"),
)
# Types for which a name-based hint makes sense.
_HINTABLE_TYPES = {"string", "text", "email"}


def guess_semantic_type(field_name: str) -> str | None:
    for pattern, semantic_type in _GUESSES:
        if re.fullmatch(pattern, field_name.lower()):
            return semantic_type
    return None


def add_semantic_hints(schema: dict[str, Any], notes) -> None:
    """Fill in semantic_type where the name makes it obvious and the source gave none."""
    for entity in schema.get("entities", []):
        _add(entity["name"], entity.get("fields", []), notes)


def _add(where: str, fields: list[dict[str, Any]], notes) -> None:
    for f in fields:
        if f.get("fields"):
            _add(f"{where}.{f['name']}", f["fields"], notes)
        if f.get("semantic_type") or f.get("type") not in _HINTABLE_TYPES:
            continue
        guess = guess_semantic_type(f["name"])
        if guess:
            f["semantic_type"] = guess
            notes.inferred(f"{where}.{f['name']}", f"semantic_type {guess} guessed from the name")
