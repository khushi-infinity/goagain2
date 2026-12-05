"""The list of converters, and how we pick one for a given input.

Each converter module marks its class with @register. To pick a converter for a
file we ask every registered converter how sure it is (sniff) and take the most sure.
"""
from __future__ import annotations

from .base import ConversionError, Converter

_REGISTRY: dict[str, Converter] = {}


def register(cls: type[Converter]) -> type[Converter]:
    """Class decorator: make a converter available under its format_id."""
    converter = cls()
    if converter.format_id in _REGISTRY:
        raise ValueError(f"format '{converter.format_id}' is registered twice")
    _REGISTRY[converter.format_id] = converter
    return cls


def get_converter(format_id: str) -> Converter:
    try:
        return _REGISTRY[format_id]
    except KeyError:
        raise ConversionError(f"unknown format '{format_id}'; known formats: {', '.join(sorted(_REGISTRY))}") from None


def all_converters() -> list[Converter]:
    return list(_REGISTRY.values())


def detect_format(text: str, filename: str = "") -> str:
    """Return the format_id of the converter most sure it can read this input."""
    scores = {format_id: converter.sniff(text, filename) for format_id, converter in _REGISTRY.items()}
    best = max(scores, key=lambda format_id: scores[format_id], default=None)
    if best is None or scores[best] <= 0:
        raise ConversionError("could not tell the format of this input; name it with --format "
                              "(see 'python -m synthforge formats')")
    return best
