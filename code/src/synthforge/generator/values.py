"""One valid value for one field, following its type, its limits and the config.

    integer, decimal   inside min/max; uniform unless the config gives another distribution
    boolean            50/50, or mostly the field's default, or weighted
    date, timestamp    inside the config's date_range, else the field's min/max (timestamps can step)
    string             a realistic value for its semantic hint (names, companies...), else one made
                       from its pattern, else plain words; always within min/max length
    text               a short sentence within max_length
    email, url, uuid   first.last.N@example.test, https://name.example.com, random UUID v4
    category           weighted from the config, else any allowed value
    array, object      items (distinct allowed values for categories) / nested fields, recursively

Optional fields are left empty now and then (null_rate, 10% unless the config's weights
already include "" for empty); an array whose length has a distribution ("tags.count") is
never empty for that reason. Keys, foreign keys and rules are handled by the builder.

Dealt values: `dealt` maps a field path ("event_type", "location.country_code", or
"tags.count" for an array's length) to the value each row index gets. The event-stream
generator fills it with exact weighted counts (distributions.deal); a dealt value is used as is.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..canonical import FieldSpec
from ..converters.common.semantics import guess_semantic_type
from . import distributions as dist
from . import vocab
from .config import ConfigError, GenerationConfig
from .patterns import from_pattern
from .randomness import Streams

DEFAULT_NULL_RATE = 0.10
DEFAULT_DATES = ("2024-01-01", "2026-12-31")
_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class ValueMaker:
    def __init__(self, config: GenerationConfig, streams: Streams) -> None:
        self.config = config
        self.streams = streams
        self.null_rate = float(config.raw.get("optional_field_null_rate", DEFAULT_NULL_RATE))
        self.dealt: dict[str, dict[int, Any]] = {}       # path -> row index -> value (exact weighted counts)

    # ---- entry point ---------------------------------------------------------------------
    def value(self, entity: str, field: FieldSpec, row: dict[str, Any], index: int,
              path: str | None = None, allow_null: bool = True) -> Any:
        """A valid value for the field (or None for an optional field, now and then)."""
        path = path or field.name
        if path in self.config.fixed_values:
            return self._typed_fixed(field, self.config.fixed_values[path])
        if index in self.dealt.get(path, {}) and field.type not in ("array", "object"):
            choice = self.dealt[path][index]
            return None if choice == "" else self._typed_fixed(field, choice)
        spec = self.config.distribution(entity, path)
        rng = self.streams.get(entity, path)
        sized = field.type == "array" and self.config.distribution(entity, f"{path}.count") is not None
        if allow_null and not field.required and spec is None and not sized and rng.random() < self.null_rate:
            return None
        for _ in range(20):
            value = self._make(entity, field, row, index, path, spec, rng)
            if value is not None or (allow_null and not field.required):
                return value
        raise ConfigError(f"{entity}.{path} is required but its distribution only gives empty values")

    def _make(self, entity, field, row, index, path, spec, rng) -> Any:
        if spec and spec.get("type") == "weighted" and field.type not in ("array", "object"):
            choice = dist.weighted(rng, spec["weights"])
            return None if choice == "" else self._typed_fixed(field, choice)
        maker = getattr(self, f"_{field.type}")
        return maker(entity=entity, field=field, row=row, index=index, path=path, spec=spec or {}, rng=rng)

    def with_spec(self, entity: str, field: FieldSpec, row: dict[str, Any], index: int, spec: dict[str, Any],
                  rng, path: str | None = None) -> Any:
        """A value drawn from the given distribution instead of the config's (a distribution shift)."""
        return self._make(entity, field, row, index, path or field.name, spec, rng)

    def typed_value(self, field: FieldSpec, value: Any) -> Any:
        """A value written in the config (a weight key, a fixed value) in the field's type."""
        return self._typed_fixed(field, value)

    # ---- numbers -------------------------------------------------------------------------
    def _integer(self, field, spec, rng, index, **_) -> int:
        low, high = _number_limits(field, spec)
        kind = spec.get("type", "uniform")
        if kind == "sequential":
            return int(dist.sequential(spec, index))
        if kind == "normal":
            return int(round(dist.normal(rng, spec["mean"], spec["stddev"], low, high)))
        if kind == "skewed":
            return dist.skewed(rng, int(low), int(high), float(spec.get("decay", 0.5)))
        return rng.randint(int(low), int(high))

    def _decimal(self, field, spec, rng, index, **_) -> Decimal:
        low, high = _number_limits(field, spec)
        scale = field.scale if field.scale is not None else 2
        kind = spec.get("type", "uniform")
        if kind == "sequential":
            raw = dist.sequential(spec, index)
        elif kind == "normal":
            raw = dist.normal(rng, spec["mean"], spec["stddev"], low, high)
        else:
            raw = rng.uniform(low, high)
        step = Decimal(1).scaleb(-scale)
        value = Decimal(str(raw)).quantize(step, rounding=ROUND_HALF_UP)
        low_d, high_d = Decimal(str(low)), Decimal(str(high))
        return min(max(value, low_d.quantize(step, rounding="ROUND_CEILING")), high_d.quantize(step, rounding="ROUND_FLOOR"))

    def _boolean(self, field, rng, **_) -> bool:
        if isinstance(field.default, bool):
            return field.default if rng.random() < 0.8 else not field.default
        return rng.random() < 0.5

    # ---- dates and times -----------------------------------------------------------------
    def _date(self, entity, field, spec, rng, path, **_) -> str:
        low, high = self._date_limits(entity, field, spec, path)
        first, last = dt.date.fromisoformat(low[:10]), dt.date.fromisoformat(high[:10])
        return (first + dt.timedelta(days=rng.randint(0, (last - first).days))).isoformat()

    def _timestamp(self, entity, field, spec, rng, path, **_) -> str:
        low, high = self._date_limits(entity, field, spec, path)
        first, last = parse_moment(low, start=True), parse_moment(high, start=False)
        step = int(spec.get("step_minutes", 0)) * 60 or 1
        moment = first + dt.timedelta(seconds=rng.randint(0, int((last - first).total_seconds()) // step) * step)
        return moment.strftime(_TIMESTAMP_FORMAT)

    def _date_limits(self, entity, field, spec, path) -> tuple[str, str]:
        low, high = field.min, field.max
        fixed = self.config.date_range(entity, path)
        if fixed:
            low, high = max_text(low, fixed[0]), min_text(high, fixed[1])
        low, high = dist.bounds(spec, low, high)
        low, high = str(low or DEFAULT_DATES[0]), str(high or DEFAULT_DATES[1])
        if low[:10] > high[:10]:
            raise ConfigError(f"{entity}.{path}: the date range {low}..{high} is empty")
        return low, high

    # ---- text ----------------------------------------------------------------------------
    def _string(self, entity, field, row, index, rng, **_) -> str:
        hint = field.semantic_type or guess_semantic_type(field.name)
        candidate = self._semantic(hint, rng, index) if hint else None
        if candidate is not None:
            candidate = candidate[: field.max_length] if field.max_length else candidate
            if _fits(candidate, field):
                return candidate
        if field.pattern:
            return from_pattern(field.pattern, rng, field.min_length, field.max_length)
        low, high = field.min_length or 1, field.max_length or max(field.min_length or 1, 24)
        words = []
        while len(" ".join(words)) < low or (len(words) < 2 and len(" ".join(words)) < high):
            words.append(rng.choice(vocab.WORDS).capitalize())
        return " ".join(words)[:high]

    def _text(self, field, rng, **_) -> str:
        high = min(field.max_length or 140, 140)
        low = field.min_length or 1
        words = [rng.choice(vocab.WORDS) for _ in range(rng.randint(3, 12))]
        sentence = (" ".join(words).capitalize() + ".")[:high]
        return sentence if len(sentence) >= low else (sentence + " " + "x" * low)[:max(low, high)]

    def _email(self, field, row, index, rng, **_) -> str:
        first, last = _person(row)
        local = ".".join(_ascii(p) for p in (first, last) if p) or "user"
        address = f"{local}.{index + 1}@example.test"
        if field.max_length and len(address) > field.max_length:
            address = f"user.{index + 1}@example.test"
        if field.pattern and not re.fullmatch(field.pattern, address):
            return from_pattern(field.pattern, rng, field.min_length, field.max_length)
        return address

    def _url(self, field, row, index, rng, **_) -> str:
        company = next((v for k, v in row.items() if isinstance(v, str) and guess_semantic_type(k) == "company.name"), None)
        slug = "-".join(_ascii(w) for w in company.split()) if company else f"{rng.choice(vocab.COMPANY_FIRST).lower()}-{index + 1}"
        url = f"https://{slug}.example.com"
        return url if not field.max_length or len(url) <= field.max_length else f"https://site-{index + 1}.example.com"

    def _uuid(self, rng, **_) -> str:
        return str(uuid.UUID(int=rng.getrandbits(128), version=4))

    def _category(self, field, rng, **_) -> Any:
        return rng.choice(field.enum)

    # ---- structures ----------------------------------------------------------------------
    def _array(self, entity, field, row, index, path, rng, **_) -> list[Any]:
        low = field.min_items or 0
        high = field.max_items if field.max_items is not None else low + 3
        count_spec = self.config.distribution(entity, f"{path}.count")
        if index in self.dealt.get(f"{path}.count", {}):
            count = int(self.dealt[f"{path}.count"][index])
        elif count_spec and count_spec.get("type") == "weighted":
            count = int(dist.weighted(rng, count_spec["weights"]))
        else:
            count = rng.randint(low, high)
        count = min(max(count, low), high)
        item = field.items
        if item.enum and count <= len(item.enum):
            chosen = set(rng.sample(range(len(item.enum)), count))      # distinct values, kept in enum order
            return [v for i, v in enumerate(item.enum) if i in chosen]
        item_field = FieldSpec(name=f"{field.name}[]", type=item.type, required=True, enum=item.enum,
                               pattern=item.pattern, min_length=item.min_length, max_length=item.max_length,
                               min=item.min, max=item.max, scale=item.scale)
        return [self.value(entity, item_field, row, index, f"{path}[]", allow_null=False) for _ in range(count)]

    def _object(self, entity, field, row, index, path, **_) -> dict[str, Any]:
        record: dict[str, Any] = {}
        for sub in field.fields or []:
            record[sub.name] = self.value(entity, sub, record, index, f"{path}.{sub.name}")
        return record

    # ---- helpers -------------------------------------------------------------------------
    def _semantic(self, hint: str, rng, index: int) -> str | None:
        first, last = rng.choice(vocab.FIRST_NAMES), rng.choice(vocab.LAST_NAMES)
        return {
            "person.full_name": f"{first} {last}",
            "person.first_name": first,
            "person.last_name": last,
            "company.name": f"{rng.choice(vocab.COMPANY_FIRST)} {rng.choice(vocab.COMPANY_SECOND)}",
            "product.name": f"{rng.choice(vocab.PRODUCT_ADJECTIVES)} {rng.choice(vocab.PRODUCT_NOUNS)}",
            "address.city": rng.choice(vocab.CITIES),
            "person.phone": f"+1-555-01{rng.randint(0, 99):02d}",
        }.get(hint)

    def _typed_fixed(self, field: FieldSpec, value: Any) -> Any:
        """A value written in the config (a weight key, a fixed value) in the field's type."""
        if field.type == "integer":
            return int(value)
        if field.type == "decimal":
            return Decimal(str(value))
        if field.type == "boolean":
            return value if isinstance(value, bool) else str(value).lower() == "true"
        if field.type == "category" and field.enum and value not in field.enum:
            raise ConfigError(f"{field.name}: {value!r} is not one of its allowed values {field.enum}")
        return value


def parse_moment(text: str, start: bool) -> dt.datetime:
    """A timestamp, or a date taken as the start (or end) of that day."""
    if len(text) == 10:
        day = dt.date.fromisoformat(text)
        return dt.datetime.combine(day, dt.time.min if start else dt.time(23, 59, 59))
    return dt.datetime.strptime(text, _TIMESTAMP_FORMAT)


def max_text(a: Any, b: Any) -> Any:
    return b if a is None else max(str(a), str(b))


def min_text(a: Any, b: Any) -> Any:
    return b if a is None else min(str(a), str(b))


def _number_limits(field: FieldSpec, spec: dict[str, Any]) -> tuple[float, float]:
    low, high = dist.bounds(spec, field.min, field.max)
    if low is None and high is None:
        low, high = 1, 1000
    elif low is None:
        low = high - 1000
    elif high is None:
        high = low + 1000
    if low > high:
        raise ConfigError(f"{field.name}: min {low} is above max {high}")
    return low, high


def _fits(text: str, field: FieldSpec) -> bool:
    if field.min_length and len(text) < field.min_length:
        return False
    return not field.pattern or re.fullmatch(field.pattern, text) is not None


def _person(row: dict[str, Any]) -> tuple[str | None, str | None]:
    """First and last name from the row's name fields, if it has any."""
    first = next((v for k, v in row.items() if guess_semantic_type(k) == "person.first_name" and isinstance(v, str)), None)
    last = next((v for k, v in row.items() if guess_semantic_type(k) == "person.last_name" and isinstance(v, str)), None)
    if not (first and last):
        full = next((v for k, v in row.items() if guess_semantic_type(k) == "person.full_name" and isinstance(v, str)), None)
        if full and " " in full:
            first, last = full.split(" ", 1)
    return first, last


def _ascii(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())
