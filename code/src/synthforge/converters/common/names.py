"""Names: snake_case, schema ids taken from file names, version numbers found in text."""
from __future__ import annotations

import re
from pathlib import PurePath

# Double extensions the organisers use; removed before a file name becomes a schema id.
_KNOWN_SUFFIXES = (
    ".canonical.json", ".schema.json", ".schema.yaml", ".schema.yml",
    ".openapi.yaml", ".openapi.yml", ".openapi.json",
    ".data_dictionary.csv", ".dictionary.csv", ".template.csv",
)


def snake_case(name: str) -> str:
    """'AppointmentRequest' -> 'appointment_request'; 'Order Items' -> 'order_items'."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name.strip())
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    s = re.sub(r"[^0-9A-Za-z]+", "_", s)
    return s.strip("_").lower()


def name_from_title(title: str | None) -> str | None:
    """'Vehicle service appointments API (fictional)' -> 'vehicle_service_appointments_api'."""
    if not title:
        return None
    title = re.sub(r"\([^)]*\)", " ", title)                  # drop remarks in brackets
    title = re.sub(r"\bv?\d+(\.\d+)+\b", " ", title)          # drop version numbers
    return snake_case(title) or None


def schema_id_from_filename(filename: str | None) -> str | None:
    """'shipment_event.v1.schema.json' -> 'shipment_event'; 'retail_orders.sql' -> 'retail_orders'."""
    if not filename:
        return None
    name = PurePath(filename).name
    lower = name.lower()
    suffix = next((s for s in _KNOWN_SUFFIXES if lower.endswith(s)), None)
    name = name[: -len(suffix)] if suffix else PurePath(name).stem
    name = re.sub(r"[._-]v\d+(\.\d+)*$", "", name)            # drop a version tag such as .v1
    return snake_case(name) or None


def find_version(*texts: object) -> str | None:
    """First version number such as 1.0.0 found in the given texts."""
    for text in texts:
        match = re.search(r"\b(\d+\.\d+\.\d+)\b", str(text or ""))
        if match:
            return match.group(1)
    return None
