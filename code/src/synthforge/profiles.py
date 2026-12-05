"""Generation profiles: starting points that a config builds on ("profile": "mixed_quality").

A profile gives default quality percentages, the defects to use when the config lists none,
and a few settings (sparse: optional fields mostly empty; boundary: out-of-range values just
outside the limit). The config's own values always win.

The profile file named in the config (profile_file) is read when it can be found; otherwise
these built-in definitions, which follow the organisers' nine profiles, are used.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_ALL_BAD = ("NULL_VALUE", "BLANK_VALUE", "INVALID_TYPE", "MALFORMED_DATE", "OUT_OF_RANGE", "EXCESSIVE_LENGTH",
            "ILLEGAL_CHARACTERS", "INVALID_ENUM", "DUPLICATE_RECORD", "DUPLICATE_KEY", "BROKEN_FOREIGN_KEY",
            "ORPHAN_RECORD", "INCONSISTENT_FIELD_COMBINATION")

BUILT_IN: dict[str, dict[str, Any]] = {
    "valid": {"quality_mix": {"bad_pct": 0, "anomaly_pct": 0, "boundary_valid_pct": 0}, "suggested_defects": []},
    "mixed_quality": {"quality_mix": {"bad_pct": 8, "anomaly_pct": 2, "boundary_valid_pct": 0},
                      "suggested_defects": [{"defect_id": d, "weight": 1} for d in _ALL_BAD + ("VALUE_OUTLIER",)]},
    "negative": {"quality_mix": {"bad_pct": 60, "anomaly_pct": 0, "boundary_valid_pct": 0},
                 "suggested_defects": [{"defect_id": d, "weight": 1} for d in (
                     "MISSING_FIELD", "NULL_VALUE", "INVALID_TYPE", "MALFORMED_DATE", "OUT_OF_RANGE", "EXCESSIVE_LENGTH",
                     "ILLEGAL_CHARACTERS", "INVALID_ENUM", "INCONSISTENT_FIELD_COMBINATION")]},
    "boundary": {"quality_mix": {"bad_pct": 30, "anomaly_pct": 0, "boundary_valid_pct": 30}, "defect_mode": "just_outside",
                 "suggested_defects": [{"defect_id": "BOUNDARY_VALUE", "weight": 1},
                                       {"defect_id": "EXCESSIVE_LENGTH", "weight": 1, "params": {"extra": 1}},
                                       {"defect_id": "OUT_OF_RANGE", "weight": 1, "params": {"mode": "just_outside"}},
                                       {"defect_id": "INCONSISTENT_FIELD_COMBINATION", "weight": 1}]},
    "anomaly_rich": {"quality_mix": {"bad_pct": 3, "anomaly_pct": 15, "boundary_valid_pct": 0},
                     "suggested_defects": [{"defect_id": d, "weight": 1} for d in (
                         "VOLUME_SPIKE", "DISTRIBUTION_SHIFT", "TIMESTAMP_GAP", "VALUE_OUTLIER",
                         "LATE_OR_OUT_OF_ORDER_EVENT", "DUPLICATE_RECORD", "MISSING_BATCH")]},
    "sparse": {"quality_mix": {"bad_pct": 0, "anomaly_pct": 0, "boundary_valid_pct": 0},
               "optional_field_null_rate": 0.7, "suggested_defects": []},
    "high_volume": {"quality_mix": {"bad_pct": 1, "anomaly_pct": 0.5, "boundary_valid_pct": 0},
                    "suggested_defects": [{"defect_id": d, "weight": 1} for d in ("NULL_VALUE", "DUPLICATE_RECORD", "VOLUME_SPIKE")]},
    "schema_drift": {"quality_mix": {"bad_pct": 0, "anomaly_pct": 0, "boundary_valid_pct": 0},
                     "suggested_defects": [{"defect_id": "SCHEMA_DRIFT", "weight": 1}]},
    "custom": {"quality_mix": {}, "suggested_defects": []},
}


@dataclass
class Profile:
    profile_id: str = "valid"
    quality_mix: dict[str, Any] = field(default_factory=dict)
    suggested_defects: list[dict[str, Any]] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)      # optional_field_null_rate, defect_mode, ...
    source: str = "built-in"

    @classmethod
    def from_dict(cls, data: dict[str, Any], source: str) -> Profile:
        mix = {k: v for k, v in (data.get("quality_mix") or {}).items() if isinstance(v, (int, float))}
        settings = {k: v for k, v in data.items()
                    if k not in ("profile_id", "title", "purpose", "notes", "quality_mix", "suggested_defects")}
        suggested = [d for d in data.get("suggested_defects") or [] if str(d.get("defect_id", "")).isupper()]
        return cls(str(data.get("profile_id", "custom")), mix, suggested, settings, source)


def load_profile(raw_config: dict[str, Any], config_path: str | Path | None = None) -> Profile:
    """The config's profile: its profile_file when found next to the config (or above it), else built-in."""
    name = raw_config.get("profile") or "valid"
    profile_file = raw_config.get("profile_file")
    if profile_file and config_path:
        config_dir = Path(config_path).resolve().parent
        for base in [Path.cwd(), config_dir, *config_dir.parents]:
            candidate = base / profile_file
            if candidate.is_file():
                return Profile.from_dict(json.loads(candidate.read_text(encoding="utf-8")), str(candidate))
    if name not in BUILT_IN:
        raise ValueError(f"unknown profile '{name}'; known profiles: {', '.join(BUILT_IN)}")
    return Profile.from_dict({"profile_id": name, **BUILT_IN[name]}, "built-in")


GENERATION_SETTINGS = ("optional_field_null_rate",)


def apply_to_config(profile: Profile, raw_config: dict[str, Any]) -> list[str]:
    """Copy the profile's generation settings into the config where the config has none.
    Returns what was applied, e.g. ["optional_field_null_rate 0.7 (from sparse)"]."""
    applied = []
    for key in GENERATION_SETTINGS:
        if key in profile.settings and key not in raw_config:
            raw_config[key] = profile.settings[key]
            applied.append(f"{key} {profile.settings[key]} (from {profile.profile_id})")
    return applied
