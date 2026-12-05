"""Seeded random numbers, one independent stream per purpose.

Each (entity, field) gets its own stream, seeded from the config seed and the field's
name. So the same seed always gives the same rows, and adding or changing one field (or
injecting defects later) does not shift the values of any other field.
Python seeds a Random from text through SHA-512, so this is stable across runs and machines.
"""
from __future__ import annotations

import random


class Streams:
    def __init__(self, seed: int) -> None:
        self.seed = seed
        self._streams: dict[str, random.Random] = {}

    def get(self, *purpose: object) -> random.Random:
        """The stream for a purpose, e.g. get("customers", "email") or get("orders", "#count")."""
        key = "|".join(str(p) for p in purpose)
        if key not in self._streams:
            self._streams[key] = random.Random(f"{self.seed}|{key}")
        return self._streams[key]
