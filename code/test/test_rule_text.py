"""Rules written as text, read the same way for every format."""
from dataclasses import replace

import pytest
from synthforge.converters.common.rule_text import (
    RuleContext,
    find_rule_sentences,
    parse_rule_text,
)

ORDERS = RuleContext(
    entity="orders",
    fields={"order_date": "date", "shipped_date": "date", "status": "category", "total_amount": "decimal",
            "quantity": "integer", "unit_price": "decimal", "line_total": "decimal"},
    enums={"status": ["NEW", "PAID", "SHIPPED", "DELIVERED", "CANCELLED"]},
    relationships=({"relationship_id": "REL4", "parent": "orders", "child": "order_items"},),
)
FORM = RuleContext(
    entity="registrations",
    fields={"attendee_type": "category", "company": "string", "student_id": "string",
            "date_of_birth": "date", "event_date": "date", "submitted_at": "timestamp",
            "start_time": "timestamp", "end_time": "timestamp"},
    enums={"attendee_type": ["STUDENT", "PROFESSIONAL", "SPEAKER"]},
)


def _params(rule):
    return {k: v for k, v in rule.items() if k not in ("rule_id", "entity", "description")}


@pytest.mark.parametrize("text, ctx, subject, expected", [
    ("line_total = quantity x unit_price", ORDERS, None,
     {"type": "derived_product", "target": "line_total", "operands": ["quantity", "unit_price"]}),
    ("total_amount = SUM(order_items.line_total) for the order", ORDERS, None,
     {"type": "derived_sum", "target": "total_amount", "relationship": "REL4", "child_field": "line_total"}),
    ("shipped_date >= order_date", ORDERS, None,
     {"type": "compare", "left": "shipped_date", "operator": ">=", "right": "order_date"}),
    ("shipped_date on or after order_date", ORDERS, None,
     {"type": "compare", "left": "shipped_date", "operator": ">=", "right": "order_date"}),
    ("shipped_date required when status is SHIPPED or DELIVERED, empty otherwise", ORDERS, None,
     {"type": "conditional_required", "field": "shipped_date",
      "when": {"field": "status", "in": ["SHIPPED", "DELIVERED"]}, "otherwise": "must_be_empty"}),
    ("end_time - start_time <= 240 minutes", FORM, None,
     {"type": "max_duration_minutes", "start": "start_time", "end": "end_time", "value": 240}),
    ("Required for PROFESSIONAL and SPEAKER (rule R01).", FORM, "company",
     {"type": "conditional_required", "field": "company",
      "when": {"field": "attendee_type", "in": ["PROFESSIONAL", "SPEAKER"]}, "otherwise": "may_be_empty"}),
    ("Required for STUDENT, empty otherwise (rule R02).", FORM, "student_id",
     {"type": "conditional_required", "field": "student_id",
      "when": {"field": "attendee_type", "in": ["STUDENT"]}, "otherwise": "must_be_empty"}),
    ("Attendee must be at least 16 on event_date (rule R03).", FORM, "date_of_birth",
     {"type": "min_age", "field": "date_of_birth", "reference": "event_date", "years": 16}),
    ("When the form was submitted (UTC). On or before event_date (rule R04).", FORM, "submitted_at",
     {"type": "compare", "left": "submitted_at", "operator": "<=", "right": "event_date"}),
])
def test_sentence_shapes(text, ctx, subject, expected):
    if subject:
        ctx = replace(ctx, subject=subject)
    rule = parse_rule_text("R99", text, ctx)
    assert rule is not None and _params(rule) == expected
    assert rule["rule_id"] == "R99" and rule["entity"] == ctx.entity


@pytest.mark.parametrize("text", [
    "Drives rules R01 and R02.",                  # mentions rules, defines none
    "price >= 10",                                 # 10 is not a field
    "Required for VIP guests",                     # VIP is no allowed value
])
def test_sentences_that_do_not_fit_give_none(text):
    assert parse_rule_text("R01", text, replace(FORM, subject="company")) is None


def test_find_rule_sentences_in_descriptions_and_sql_comments():
    assert find_rule_sentences("Rule R01: ingest_time >= event_time (not in JSON Schema). x-scale gives places.") == \
        [("R01", "ingest_time >= event_time (not in JSON Schema)")]
    assert find_rule_sentences(" R02 (not expressible as CHECK): total_amount = SUM(order_items.line_total)") == \
        [("R02", "total_amount = SUM(order_items.line_total)")]
