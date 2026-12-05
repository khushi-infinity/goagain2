"""The list of output engines, by the format ids they write.

Each engine module marks its class with @register. One engine may write several
formats: the JSON engine writes both "json" and "jsonl".
"""
from __future__ import annotations

from .base import OutputEngine

_REGISTRY: dict[str, OutputEngine] = {}


def register(cls: type[OutputEngine]) -> type[OutputEngine]:
    """Class decorator: make an engine available under each of its format ids."""
    engine = cls()
    for fmt in engine.formats:
        if fmt in _REGISTRY:
            raise ValueError(f"format '{fmt}' is registered twice")
        _REGISTRY[fmt] = engine
    return cls


def get_engine(fmt: str) -> OutputEngine:
    try:
        return _REGISTRY[fmt]
    except KeyError:
        raise ValueError(f"unknown output format '{fmt}'; known formats: {', '.join(available_formats())}") from None


def available_formats() -> list[str]:
    return list(_REGISTRY)


def all_engines() -> list[OutputEngine]:
    """Each engine once, in registration order."""
    return list(dict.fromkeys(_REGISTRY.values()))
