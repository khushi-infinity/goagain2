"""Rules written as text.

Most formats cannot express rules across fields, so the organisers wrote them as text:
SQL comments, JSON Schema descriptions, OpenAPI x-rules, the CSV dictionary's
description column. The sentence shapes repeat, so one reader serves every converter:

    line_total = quantity x unit_price            -> derived_product
    total_amount = SUM(order_items.line_total)    -> derived_sum
    end_time - start_time <= 240 minutes          -> max_duration_minutes
    at least 16 on event_date                     -> min_age               (needs the subject field)
    Required for PROFESSIONAL and SPEAKER         -> conditional_required  (otherwise may_be_empty)
    Required for STUDENT, empty otherwise         -> conditional_required  (otherwise must_be_empty)
    ingest_time >= event_time                     -> compare
    On or before event_date                       -> compare (<=)          (needs the subject field)

The "subject" is the field whose description holds the sentence. A sentence that
fits none of these shapes gives None, and the converter reports the rule as lost.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, Callable

_NAME = r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)"     # a field name, dotted for nested fields

# English comparisons, longest phrase first so "on or before" wins over "before".
_COMPARE_WORDS: tuple[tuple[str, str], ...] = (
    ("on or before", "<="), ("on or after", ">="), ("no later than", "<="), ("no earlier than", ">="),
    ("not after", "<="), ("not before", ">="), ("after", ">"), ("before", "<"),
)
_MUST_BE_EMPTY = re.compile(
    r"empty otherwise|otherwise (?:it )?(?:must be )?empty|blank otherwise|null otherwise|otherwise null"
    r"|empty for (?:everyone|everybody|all|any|anyone) else|must be empty", re.I)


@dataclass(frozen=True)
class RuleContext:
    """What the reader may refer to while reading one entity's rules."""
    entity: str
    fields: dict[str, str]                                  # field name -> canonical type
    enums: dict[str, list[Any]] = field(default_factory=dict)  # category field -> allowed values
    relationships: tuple[dict[str, Any], ...] = ()
    subject: str | None = None                              # field whose text holds the sentence
    related: tuple[str, ...] = ()                           # other fields tied to the same rule


def context_for(entity: dict[str, Any], relationships: list[dict[str, Any]] = ()) -> RuleContext:
    """Build a RuleContext from an entity dictionary (fields, with nested ones as dotted names)."""
    fields: dict[str, str] = {}
    enums: dict[str, list[Any]] = {}

    def visit(prefix: str, items: list[dict[str, Any]]) -> None:
        for f in items:
            name = prefix + f["name"]
            fields[name] = f.get("type", "string")
            if f.get("enum"):
                enums[name] = list(f["enum"])
            if f.get("fields"):
                visit(name + ".", f["fields"])

    visit("", entity.get("fields", []))
    return RuleContext(entity=entity["name"], fields=fields, enums=enums, relationships=tuple(relationships))


def parse_rule_text(rule_id: str, text: str, ctx: RuleContext) -> dict[str, Any] | None:
    """Read one rule sentence. Returns a canonical rule dictionary, or None if it does not fit."""
    sentence = _normalise(text)
    if ctx.subject is None:
        leading = re.match(_NAME, sentence)
        if leading and leading.group(1) in ctx.fields:      # "shipped_date required when ..."
            ctx = replace(ctx, subject=leading.group(1))
    for reader in _READERS:
        params = reader(sentence, ctx)
        if params:
            return {"rule_id": rule_id, "entity": ctx.entity, **params, "description": text.strip()}
    return None


def find_rule_sentences(text: str | None) -> list[tuple[str, str]]:
    """'Rule R01: a >= b (note). More text' -> [('R01', 'a >= b (note)')].

    Also reads 'R02 (not expressible as CHECK): ...' as SQL comments write it."""
    found = []
    pattern = r"\b(?:rule\s+)?(R\d+)\b\s*(?:\([^)]*\))?\s*:\s*(.+?)(?=\.\s|\.$|;|$)"
    for match in re.finditer(pattern, text or "", re.I | re.M):
        found.append((match.group(1).upper(), match.group(2).strip()))
    return found


def rule_ids_mentioned(text: str | None) -> list[str]:
    """'Drives rules R01 and R02.' -> ['R01', 'R02']."""
    return list(dict.fromkeys(m.upper() for m in re.findall(r"\b(R\d+)\b", text or "", re.I)))


def rules_from_mentions(mentions: dict[str, list[str]], descriptions: dict[str, str], ctx: RuleContext,
                        skip: set[str], notes) -> list[dict[str, Any]]:
    """Rules that fields only mention ('... (rule R03)'): try each mentioning field's description.

    mentions maps rule id -> fields that mention it, in order; descriptions maps field -> text."""
    rules = []
    for rule_id, field_names in mentions.items():
        if rule_id in skip:
            continue
        rule = None
        for name in field_names:
            sentence_ctx = replace(ctx, subject=name, related=tuple(n for n in field_names if n != name))
            rule = parse_rule_text(rule_id, descriptions.get(name, ""), sentence_ctx)
            if rule:
                notes.inferred(f"rule {rule_id}", f"{rule['type']} read from the description of {ctx.entity}.{name}")
                break
        if rule:
            rules.append(rule)
        else:
            notes.lost(f"rule {rule_id}", f"mentioned by {', '.join(field_names)} but its wording was not understood; "
                                          "add it to the canonical file by hand")
    return rules


# ---- the readers, tried in this order --------------------------------------------------

def _derived_sum(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(rf"{_NAME}\s*=\s*SUM\s*\(\s*(\w+)\.(\w+)\s*\)", s, re.I)
    if not m or m.group(1) not in ctx.fields:
        return None
    target, child, child_field = m.groups()
    rel = next((r for r in ctx.relationships if r["parent"] == ctx.entity and r["child"] == child), None)
    if rel is None:
        return None
    return {"type": "derived_sum", "target": target, "relationship": rel["relationship_id"], "child_field": child_field}


def _derived_product(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(rf"{_NAME}\s*=\s*{_NAME}\s*(?:\*|\bx\b)\s*{_NAME}", s)
    if m and all(name in ctx.fields for name in m.groups()):
        return {"type": "derived_product", "target": m.group(1), "operands": [m.group(2), m.group(3)]}
    return None


def _max_duration(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(rf"{_NAME}\s*-\s*{_NAME}\s*<=\s*(\d+)\s*min(?:ute)?s?\b", s, re.I)
    if m and m.group(1) in ctx.fields and m.group(2) in ctx.fields:
        return {"type": "max_duration_minutes", "start": m.group(2), "end": m.group(1), "value": int(m.group(3))}
    m = re.search(rf"at most (\d+) min(?:ute)?s? (?:after|later than) {_NAME}", s, re.I)
    if m and ctx.subject and m.group(2) in ctx.fields:
        return {"type": "max_duration_minutes", "start": m.group(2), "end": ctx.subject, "value": int(m.group(1))}
    return None


def _min_age(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(rf"at least (\d+)(?:\s+years?)?(?:\s+old)?\s+(?:on|at|by|as of)\s+{_NAME}", s, re.I)
    if m and ctx.subject and m.group(2) in ctx.fields:
        return {"type": "min_age", "field": ctx.subject, "reference": m.group(2), "years": int(m.group(1))}
    return None


def _conditional_required(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(r"\brequired\s+(?:only\s+)?(?:for|when|if)\s+(.+?)"
                  r"(?=\(|;|\.\s|\.$|,\s*(?:and\s+)?(?:empty|otherwise|blank|null)|$)", s, re.I)
    if not m or not ctx.subject:
        return None
    when_field, values = _values_in(m.group(1), ctx)
    if not when_field:
        return None
    otherwise = "must_be_empty" if _MUST_BE_EMPTY.search(s) else "may_be_empty"
    return {"type": "conditional_required", "field": ctx.subject,
            "when": {"field": when_field, "in": values}, "otherwise": otherwise}


def _compare_symbols(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    m = re.search(rf"{_NAME}\s*(>=|<=|!=|<>|==|>|<|=)\s*{_NAME}", s)
    if m and m.group(1) in ctx.fields and m.group(3) in ctx.fields:
        operator = {"<>": "!=", "==": "="}.get(m.group(2), m.group(2))
        return {"type": "compare", "left": m.group(1), "operator": operator, "right": m.group(3)}
    return None


def _compare_words(s: str, ctx: RuleContext) -> dict[str, Any] | None:
    for phrase, operator in _COMPARE_WORDS:
        for m in re.finditer(rf"\b{phrase}\s+{_NAME}", s, re.I):
            right = m.group(1)
            if right not in ctx.fields:
                continue
            before = re.search(rf"{_NAME}\s+(?:is\s+|must\s+be\s+|be\s+)?$", s[: m.start()])
            left = before.group(1) if before and before.group(1) in ctx.fields else ctx.subject
            if left and left != right:
                return {"type": "compare", "left": left, "operator": operator, "right": right}
    return None


_READERS: tuple[Callable[[str, RuleContext], dict[str, Any] | None], ...] = (
    _derived_sum, _derived_product, _max_duration, _min_age, _conditional_required, _compare_symbols, _compare_words,
)


# ---- helpers ----------------------------------------------------------------------------

def _normalise(text: str) -> str:
    for old, new in (("≥", ">="), ("≤", "<="), ("≠", "!="), ("×", " x "), ("−", "-")):
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text).strip()


def _values_in(clause: str, ctx: RuleContext) -> tuple[str | None, list[Any]]:
    """Which category field's values does the clause name? 'PROFESSIONAL and SPEAKER' -> attendee_type."""
    candidates = [(name, values) for name, values in ctx.enums.items() if name != ctx.subject]
    explicit = re.match(rf"\s*{_NAME}\s*(?:\bis\b|\bin\b|=|\bequals\b)", clause)
    if explicit and explicit.group(1) in ctx.enums:          # "when status is SHIPPED or DELIVERED"
        candidates = [(explicit.group(1), ctx.enums[explicit.group(1)])]
    candidates.sort(key=lambda item: item[0] not in ctx.related)   # fields tied to the same rule first
    best: tuple[str | None, list[Any]] = (None, [])
    for name, allowed in candidates:
        hits = []
        for value in allowed:
            hit = re.search(rf"(?<![\w-]){re.escape(str(value))}(?![\w-])", clause)
            if hit:
                hits.append((hit.start(), value))
        if len(hits) > len(best[1]):
            best = (name, [value for _, value in sorted(hits, key=lambda h: h[0])])
    return best
