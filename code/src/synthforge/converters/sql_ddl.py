"""SQL DDL (CREATE TABLE statements) -> common format. Parsing is done by sqlglot.

What SQL says, and where it goes:
    table and column names                  entity and field names
    VARCHAR(n), INT, DECIMAL(p,s), DATE...  type, max_length, scale
    NOT NULL, DEFAULT                       required, default
    PRIMARY KEY, UNIQUE                     primary_key, unique
    FOREIGN KEY ... REFERENCES              relationships REL1, REL2, ... in file order
    CHECK (x IN ...), BETWEEN, >=, <=       enum (category), min, max
    CHECK across columns                    rules (derived_product, compare, conditional_required)

What SQL cannot say, so we read it from comments or names:
    -- pattern ^SUP-[0-9]{3}$               pattern
    -- UUID v4                              type uuid
    -- R02 ...: a = SUM(child.col)          rules with no CHECK (read by rule_text)
    columns named email, website, *_url     type email / url
    a foreign key column                    takes the parent key's type and pattern
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp

from .base import ConversionError, Converter, Hints, Notes
from .common.names import find_version, schema_id_from_filename
from .common.rule_text import context_for, find_rule_sentences, parse_rule_text
from .common.values import parse_number
from .registry import register

# sqlglot type name -> canonical type
_TYPES: dict[str, str] = {
    **dict.fromkeys(("VARCHAR", "CHAR", "NVARCHAR", "NCHAR", "BPCHAR", "STRING", "NAME"), "string"),
    **dict.fromkeys(("TEXT", "TINYTEXT", "MEDIUMTEXT", "LONGTEXT", "CLOB", "NTEXT"), "text"),
    **dict.fromkeys(("INT", "BIGINT", "SMALLINT", "TINYINT", "MEDIUMINT", "SERIAL", "BIGSERIAL",
                     "SMALLSERIAL", "UINT", "UBIGINT", "USMALLINT", "UTINYINT"), "integer"),
    **dict.fromkeys(("DECIMAL", "NUMERIC", "DOUBLE", "FLOAT", "REAL", "MONEY", "SMALLMONEY"), "decimal"),
    **dict.fromkeys(("BOOLEAN", "BIT"), "boolean"),
    "DATE": "date",
    **dict.fromkeys(("TIMESTAMP", "TIMESTAMPTZ", "TIMESTAMPLTZ", "TIMESTAMPNTZ", "DATETIME", "DATETIME2",
                     "SMALLDATETIME", "DATETIME64"), "timestamp"),
    **dict.fromkeys(("UUID", "UNIQUEIDENTIFIER"), "uuid"),
    **dict.fromkeys(("JSON", "JSONB"), "text"),
}
_COMPARE = {exp.GTE: ">=", exp.GT: ">", exp.LTE: "<=", exp.LT: "<", exp.EQ: "=", exp.NEQ: "!="}
_FLIP = {">=": "<=", ">": "<", "<=": ">=", "<": ">", "=": "=", "!=": "!="}
_NOT_A_LITERAL = object()


@dataclass
class Table:
    """What one CREATE TABLE statement says, before it becomes an entity."""
    name: str
    fields: list[dict[str, Any]] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    unique_sets: list[list[str]] = field(default_factory=list)
    foreign_keys: list[tuple[list[str], str, list[str]]] = field(default_factory=list)   # cols, parent, parent cols
    checks: list[tuple[str, exp.Expression]] = field(default_factory=list)              # constraint name, condition

    def field(self, name: str) -> dict[str, Any] | None:
        return next((f for f in self.fields if f["name"] == name), None)


@register
class SqlDdlConverter(Converter):
    format_id = "sql_ddl"
    label = "SQL DDL (CREATE TABLE statements)"
    extensions = (".sql", ".ddl")

    def sniff(self, text: str, filename: str = "") -> int:
        score = 3 if filename.lower().endswith(self.extensions) else 0
        return score + (6 if re.search(r"\bCREATE\s+TABLE\b", text, re.I) else 0)

    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        tables = [read_table(stmt, notes) for stmt in sqlglot.parse(text)
                  if isinstance(stmt, exp.Create) and str(stmt.args.get("kind", "")).upper() == "TABLE"]
        if not tables:
            raise ConversionError("SQL DDL: no CREATE TABLE statements found")

        relationships = build_relationships(tables)
        copy_parent_key_types(tables, relationships, notes)
        rules = build_rules(tables, rule_comments(text), relationships, notes)

        title, version, description = read_header(text)
        multi_unique = [f"{t.name}: UNIQUE ({', '.join(cols)})" for t in tables for cols in t.unique_sets
                        if len(cols) > 1 and cols != t.primary_key]
        for item in multi_unique:
            notes.lost(item.split(":")[0], f"{item} spans several columns; canonical fields can only be unique one by one")
        return {
            "schema_id": hints.schema_id or schema_id_from_filename(hints.source_name) or "sql_schema",
            "schema_version": hints.schema_version or version or "1.0.0",
            "title": hints.title or title,
            "description": description,
            "entities": [{"name": t.name, "primary_key": t.primary_key, "fields": t.fields} for t in tables],
            "relationships": relationships,
            "rules": rules,
        }


# ---- one table ---------------------------------------------------------------------------

def read_table(stmt: exp.Create, notes: Notes) -> Table:
    schema = stmt.this
    table = Table(name=schema.this.name)
    for item in schema.expressions:
        if isinstance(item, exp.ColumnDef):
            read_column(table, item, notes)
            continue
        constraint_name = item.name if isinstance(item, exp.Constraint) else ""
        for node in (item.expressions if isinstance(item, exp.Constraint) else [item]):
            if isinstance(node, exp.PrimaryKey):
                table.primary_key = [_name(e) for e in node.expressions]
            elif isinstance(node, exp.ForeignKey):
                parent, parent_cols = _reference(node.args["reference"])
                table.foreign_keys.append(([_name(e) for e in node.expressions], parent, parent_cols))
            elif isinstance(node, exp.UniqueColumnConstraint):
                table.unique_sets.append([i.name for i in node.find_all(exp.Identifier)])
            elif isinstance(node, exp.CheckColumnConstraint):
                table.checks.append((constraint_name, node.this))
    for cols in table.unique_sets:                       # one-column UNIQUE -> field flag
        if len(cols) == 1 and table.field(cols[0]):
            table.field(cols[0])["unique"] = True
    return table


def read_column(table: Table, col: exp.ColumnDef, notes: Notes) -> None:
    name = col.name
    where = f"{table.name}.{name}"
    f: dict[str, Any] = {"name": name, **column_type(col.args["kind"], where, notes), "required": False}
    comment = " ".join(c.strip() for c in (col.comments or []))
    read_comment_hints(f, comment, where, notes)
    read_name_hints(f, where, notes)

    for c in col.constraints:
        kind = c.kind
        if isinstance(kind, exp.NotNullColumnConstraint):
            f["required"] = not kind.args.get("allow_null")
        elif isinstance(kind, exp.PrimaryKeyColumnConstraint):
            table.primary_key = [name]
        elif isinstance(kind, exp.UniqueColumnConstraint):
            f["unique"] = True
        elif isinstance(kind, exp.DefaultColumnConstraint):
            value = literal(kind.this)
            if value is _NOT_A_LITERAL:
                notes.lost(where, f"DEFAULT {kind.this.sql()} is an expression, not a value; left out")
            else:
                f["default"] = value
        elif isinstance(kind, exp.Reference):
            parent, parent_cols = _reference(kind)
            table.foreign_keys.append(([name], parent, parent_cols or [name]))
        elif isinstance(kind, exp.CheckColumnConstraint):
            table.checks.append(("", kind.this))
    table.fields.append(f)


def column_type(kind: exp.DataType, where: str, notes: Notes) -> dict[str, Any]:
    type_name = kind.this.name
    params = [p.sql() for p in kind.expressions]
    canonical = _TYPES.get(type_name)
    if canonical is None:
        notes.lost(where, f"SQL type {kind.sql()} has no canonical match; read as string")
        canonical = "string"
    elif type_name in ("JSON", "JSONB"):
        notes.lost(where, f"{type_name} column read as text (its inner structure is not described)")
    result: dict[str, Any] = {"type": canonical}
    if canonical == "string" and params and params[0].isdigit():
        result["max_length"] = int(params[0])
    if canonical == "decimal" and len(params) == 2 and params[1].isdigit():
        result["scale"] = int(params[1])
    return result


def read_comment_hints(f: dict[str, Any], comment: str, where: str, notes: Notes) -> None:
    """'-- pattern ^SUP-[0-9]{3}$' gives a pattern, '-- UUID v4' a uuid type; other words a description."""
    pattern = re.search(r"\bpattern\s+(\S.*?)\s*$", comment)
    if pattern:
        f["pattern"] = pattern.group(1)
    if re.search(r"\buuid\b", comment, re.I) and f["type"] == "string":
        f["type"] = "uuid"
        notes.inferred(where, "type uuid taken from the column comment")
    description = re.sub(r"\bpattern\s+\S.*$", "", comment).strip(" -;,.")
    if description:
        f["description"] = description


def read_name_hints(f: dict[str, Any], where: str, notes: Notes) -> None:
    if f["type"] != "string":
        return
    name = f["name"].lower()
    if re.fullmatch(r"(\w+_)?e?mail(_address)?", name):
        f["type"] = "email"
        notes.inferred(where, "type email guessed from the column name")
    elif re.fullmatch(r"(\w+_)?(url|website|web_site|homepage)", name):
        f["type"] = "url"
        notes.inferred(where, "type url guessed from the column name")


# ---- CHECK constraints -------------------------------------------------------------------

def column_limits(cond: exp.Expression) -> tuple[str, dict[str, Any], set[str]] | None:
    """A CHECK about one column (IN, BETWEEN, >=, LENGTH(...)) as (column, limits, strict keys), else None."""
    cond = _unparen(cond)
    if isinstance(cond, exp.And):
        left, right = column_limits(cond.this), column_limits(cond.expression)
        if left and right and left[0] == right[0]:
            return left[0], {**left[1], **right[1]}, left[2] | right[2]
        return None
    if isinstance(cond, exp.In) and not cond.args.get("query"):
        column, measure = _target(cond.this)
        values = [literal(v) for v in cond.expressions]
        if column and measure == "value" and _NOT_A_LITERAL not in values:
            return column, {"enum": values}, set()
        return None
    if isinstance(cond, exp.Between):
        column, measure = _target(cond.this)
        low, high = literal(cond.args["low"]), literal(cond.args["high"])
        if column and _NOT_A_LITERAL not in (low, high):
            keys = ("min", "max") if measure == "value" else ("min_length", "max_length")
            return column, {keys[0]: low, keys[1]: high}, set()
        return None
    if type(cond) in _COMPARE:
        op = _COMPARE[type(cond)]
        (column, measure), value = _target(cond.this), literal(cond.expression)
        if not column:                                   # literal on the left: 5 <= x
            (column, measure), value, op = _target(cond.expression), literal(cond.this), _FLIP[op]
        if not column or value is _NOT_A_LITERAL or op in ("=", "!="):
            return None
        lower, upper = ("min", "max") if measure == "value" else ("min_length", "max_length")
        key = lower if op in (">", ">=") else upper
        return column, {key: value}, ({key} if op in (">", "<") else set())
    return None


def check_to_rule(cond: exp.Expression) -> dict[str, Any] | None:
    """A CHECK across columns as rule parameters (type, ...), or None if its shape is unknown."""
    node = _unparen(cond)

    # target = a * b  ->  derived_product
    if isinstance(node, exp.EQ):
        for target, product in ((node.this, node.expression), (node.expression, node.this)):
            product = _unparen(product)
            if _column(target) and isinstance(product, exp.Mul) and _column(product.this) and _column(product.expression):
                return {"type": "derived_product", "target": _column(target),
                        "operands": [_column(product.this), _column(product.expression)]}

    # a >= b, or "a IS NULL OR a >= b" (the check only applies when a is set)  ->  compare
    comparison = node
    if isinstance(node, exp.Or):
        sides = [_unparen(node.this), _unparen(node.expression)]
        nulls = [s for s in sides if isinstance(s, exp.Is)]
        others = [s for s in sides if not isinstance(s, exp.Is)]
        comparison = others[0] if len(nulls) == 1 and len(others) == 1 else node
    if type(comparison) in _COMPARE and _column(comparison.this) and _column(comparison.expression):
        return {"type": "compare", "left": _column(comparison.this), "operator": _COMPARE[type(comparison)],
                "right": _column(comparison.expression)}

    # (status IN (...) AND f IS NOT NULL) OR (status NOT IN (...) AND f IS NULL)  ->  conditional_required
    when = next((n for n in node.find_all(exp.In) if not isinstance(n.parent, exp.Not)), None)
    required = [_column(n.this.this) for n in node.find_all(exp.Not) if isinstance(n.this, exp.Is)]
    if when is not None and _column(when.this) and required and required[0]:
        target = required[0]
        empty_otherwise = any(_column(n.this) == target                  # "... AND f IS NULL" in the other branch
                              for n in node.find_all(exp.Is) if not isinstance(n.parent, exp.Not))
        values = [literal(v) for v in when.expressions]
        if _NOT_A_LITERAL not in values:
            return {"type": "conditional_required", "field": target,
                    "when": {"field": _column(when.this), "in": values},
                    "otherwise": "must_be_empty" if empty_otherwise else "may_be_empty"}
    return None


def build_rules(tables: list[Table], comments: dict[str, dict[str, str]], relationships: list[dict[str, Any]],
                notes: Notes) -> list[dict[str, Any]]:
    """Rules from CHECK constraints first (exact), then from comments for rules SQL has no CHECK for."""
    rules: list[dict[str, Any]] = []
    unnamed: list[dict[str, Any]] = []
    for table in tables:
        for constraint_name, cond in table.checks:
            limits = column_limits(cond)
            if limits and table.field(limits[0]):
                apply_limits(table, *limits, notes)
                continue
            params = check_to_rule(cond)
            if params is None:
                notes.lost(table.name, f"CHECK ({cond.sql()}) has a shape we don't read; left out")
                continue
            number = re.match(r"r(\d+)", constraint_name or "", re.I)
            rule = {"rule_id": f"R{int(number.group(1)):02d}" if number else "", "entity": table.name, **params}
            (rules if number else unnamed).append(rule)

    used = {r["rule_id"] for r in rules} | {rid for by_rule in comments.values() for rid in by_rule}
    for rule in unnamed:                                 # unnamed CHECKs get the next free id
        rule["rule_id"] = next(f"R{n:02d}" for n in range(1, 1000) if f"R{n:02d}" not in used)
        used.add(rule["rule_id"])
        rules.append(rule)
    for rule in rules:
        text = comments.get(rule["entity"], {}).get(rule["rule_id"])
        if text:
            rule["description"] = text

    for table in tables:
        context = context_for({"name": table.name, "fields": table.fields}, relationships)
        for rule_id, text in comments.get(table.name, {}).items():
            if any(r["rule_id"] == rule_id for r in rules):
                continue
            rule = parse_rule_text(rule_id, text, context)
            if rule:
                rules.append(rule)
                notes.inferred(f"rule {rule_id}", f"{rule['type']} read from a SQL comment (SQL has no CHECK for it)")
            else:
                notes.lost(f"rule {rule_id}", f"comment not understood: {text}")
    return sorted(rules, key=lambda r: r["rule_id"])


def apply_limits(table: Table, column: str, limits: dict[str, Any], strict: set[str], notes: Notes) -> None:
    f = table.field(column)
    for key in strict:                                   # x > 0 on an integer (or a length) is x >= 1
        if (f["type"] == "integer" or key.endswith("_length")) and isinstance(limits[key], int):
            limits[key] += 1 if key in ("min", "min_length") else -1
        else:
            notes.lost(f"{table.name}.{column}", f"strict bound on {key} kept as inclusive")
    f.update(limits)


# ---- relationships -----------------------------------------------------------------------

def build_relationships(tables: list[Table]) -> list[dict[str, Any]]:
    """One relationship per foreign key, numbered REL1, REL2, ... in file order."""
    relationships = []
    for table in tables:
        for child_key, parent, parent_key in table.foreign_keys:
            one_to_one = child_key == table.primary_key or any(sorted(u) == sorted(child_key) for u in table.unique_sets)
            optional = not all((table.field(k) or {}).get("required") for k in child_key)
            relationships.append({
                "relationship_id": f"REL{len(relationships) + 1}",
                "parent": parent, "parent_key": parent_key, "child": table.name, "child_key": child_key,
                "cardinality": "one_to_one" if one_to_one else "one_to_many",
                "optional_parent": optional,
            })
    return relationships


def copy_parent_key_types(tables: list[Table], relationships: list[dict[str, Any]], notes: Notes) -> None:
    """A foreign key holds the parent's key values, so it takes the parent key's type and pattern."""
    by_name = {t.name: t for t in tables}
    for rel in relationships:
        child, parent = by_name.get(rel["child"]), by_name.get(rel["parent"])
        if not (child and parent):
            continue
        for child_col, parent_col in zip(rel["child_key"], rel["parent_key"]):
            c, p = child.field(child_col), parent.field(parent_col)
            if not (c and p):
                continue
            copied = []
            if c["type"] == "string" and p["type"] != "string":
                c["type"] = p["type"]
                copied.append(f"type {p['type']}")
            if not c.get("pattern") and p.get("pattern"):
                c["pattern"] = p["pattern"]
                copied.append("pattern")
            if copied:
                notes.inferred(f"{child.name}.{child_col}",
                               f"{' and '.join(copied)} copied from {parent.name}.{parent_col} ({rel['relationship_id']})")


# ---- comments ----------------------------------------------------------------------------

def rule_comments(text: str) -> dict[str, dict[str, str]]:
    """Rule comments ('-- R02 ...: total_amount = ...') per table, read from the raw text."""
    starts = list(re.finditer(r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.\"`\[\]]+)", text, re.I))
    found: dict[str, dict[str, str]] = {}
    for i, start in enumerate(starts):
        block = text[start.start(): starts[i + 1].start() if i + 1 < len(starts) else len(text)]
        table = re.sub(r"[\"`\[\]]", "", start.group(1)).split(".")[-1]
        for line in re.findall(r"--(.*)$", block, re.M):
            for rule_id, sentence in find_rule_sentences(line):
                found.setdefault(table, {}).setdefault(rule_id, sentence)
    return found


def read_header(text: str) -> tuple[str | None, str | None, str | None]:
    """Title, version and description from the comment lines at the top of the file."""
    lines = []
    for line in text.lstrip().splitlines():
        if not line.strip().startswith("--"):
            break
        lines.append(line.strip()[2:].strip())
    if not lines:
        return None, None, None
    version = find_version(lines[0])
    title = re.sub(r"\s*[-,:]?\s*(?:schema\s+)?version\s*v?[\d.]+\s*$", "", lines[0], flags=re.I).strip() or None
    description = " ".join(line for line in lines[1:] if line) or None
    return title, version, description


# ---- small sqlglot helpers ---------------------------------------------------------------

def literal(node: exp.Expression) -> Any:
    """The value of a constant: 0.50 -> 0.5, 'US' -> 'US', DATE '2024-01-01' -> '2024-01-01', TRUE -> True."""
    node = _unparen(node)
    if isinstance(node, exp.Cast):
        node = node.this
    if isinstance(node, exp.Neg):
        inner = literal(node.this)
        return -inner if isinstance(inner, (int, float)) and not isinstance(inner, bool) else _NOT_A_LITERAL
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Null):
        return None
    if isinstance(node, exp.Literal):
        return str(node.this) if node.is_string else parse_number(node.this)
    return _NOT_A_LITERAL


def _target(node: exp.Expression) -> tuple[str | None, str]:
    """('price', 'value') for a column, ('name', 'length') for LENGTH(name), (None, '') otherwise."""
    node = _unparen(node)
    if isinstance(node, exp.Length) and _column(node.this):
        return _column(node.this), "length"
    return (_column(node), "value") if _column(node) else (None, "")


def _column(node: exp.Expression | None) -> str | None:
    node = _unparen(node) if node is not None else None
    return node.name if isinstance(node, exp.Column) else None


def _unparen(node: exp.Expression) -> exp.Expression:
    while isinstance(node, exp.Paren):
        node = node.this
    return node


def _name(node: exp.Expression) -> str:
    return node.name if hasattr(node, "name") else str(node)


def _reference(ref: exp.Expression) -> tuple[str, list[str]]:
    """Parent table and columns of REFERENCES parent (col, ...)."""
    target = ref.this if isinstance(ref, exp.Reference) else ref
    if isinstance(target, exp.Schema):
        return target.this.name, [_name(e) for e in target.expressions]
    return target.name, []
