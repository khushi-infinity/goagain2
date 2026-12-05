"""SQL DDL converter, on small inline examples (no sample files needed)."""
from synthforge.converters import convert_text

DDL = """
-- Shop - schema version 2.1.0
-- Test schema.
CREATE TABLE customers (
    customer_id  CHAR(36)     NOT NULL,              -- UUID v4
    email        VARCHAR(120) NOT NULL UNIQUE,
    nickname     VARCHAR(30),                         -- pattern ^[a-z]+$
    age          INTEGER      CHECK (age > 17 AND age <= 120),
    name         VARCHAR(60)  NOT NULL CHECK (LENGTH(name) >= 1),
    CONSTRAINT pk_customers PRIMARY KEY (customer_id)
);
CREATE TABLE orders (
    order_id     INTEGER      PRIMARY KEY,
    customer_id  CHAR(36)     NOT NULL REFERENCES customers (customer_id),
    status       VARCHAR(10)  NOT NULL CHECK (status IN ('NEW','SHIPPED')),
    placed_on    DATE         NOT NULL CHECK (placed_on BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'),
    shipped_on   DATE,
    total        DECIMAL(8,2) NOT NULL DEFAULT 0,
    is_gift      BOOLEAN      NOT NULL DEFAULT FALSE,
    CONSTRAINT r01_shipped CHECK (
        (status IN ('SHIPPED') AND shipped_on IS NOT NULL) OR (status NOT IN ('SHIPPED') AND shipped_on IS NULL)),
    CONSTRAINT r02_order CHECK (shipped_on IS NULL OR shipped_on >= placed_on)
    -- R03: total = SUM(order_lines.amount)
);
CREATE TABLE order_lines (
    order_id  INTEGER NOT NULL,
    line_no   INTEGER NOT NULL,
    qty       INTEGER NOT NULL,
    price     DECIMAL(6,2) NOT NULL,
    amount    DECIMAL(8,2) NOT NULL,
    CONSTRAINT pk_lines PRIMARY KEY (order_id, line_no),
    CONSTRAINT fk_lines FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CHECK (amount = qty * price)
);
"""


def _convert():
    result = convert_text(DDL, "sql_ddl")
    return result, result.schema.to_dict()


def _field(schema, entity, name):
    e = next(e for e in schema["entities"] if e["name"] == entity)
    return next(f for f in e["fields"] if f["name"] == name)


def test_header_gives_title_and_version():
    _, s = _convert()
    assert (s["title"], s["schema_version"]) == ("Shop", "2.1.0")


def test_column_types_and_constraints():
    _, s = _convert()
    assert _field(s, "customers", "customer_id") == {"name": "customer_id", "type": "uuid", "required": True,
                                                    "description": "UUID v4"}
    assert _field(s, "customers", "email")["type"] == "email" and _field(s, "customers", "email")["unique"] is True
    assert _field(s, "customers", "nickname")["pattern"] == "^[a-z]+$"
    assert (_field(s, "customers", "age")["min"], _field(s, "customers", "age")["max"]) == (18, 120)  # > 17 -> 18
    assert _field(s, "customers", "name")["min_length"] == 1
    assert _field(s, "orders", "status") == {"name": "status", "type": "category", "required": True,
                                             "enum": ["NEW", "SHIPPED"]}
    placed_on = _field(s, "orders", "placed_on")
    assert (placed_on["min"], placed_on["max"]) == ("2026-01-01", "2026-12-31")
    assert _field(s, "orders", "total")["scale"] == 2 and _field(s, "orders", "total")["default"] == 0
    assert _field(s, "orders", "is_gift")["default"] is False


def test_keys_and_relationships():
    _, s = _convert()
    entities = {e["name"]: e for e in s["entities"]}
    assert entities["orders"]["primary_key"] == ["order_id"]
    assert entities["order_lines"]["primary_key"] == ["order_id", "line_no"]
    assert s["relationships"] == [
        {"relationship_id": "REL1", "parent": "customers", "parent_key": ["customer_id"], "child": "orders",
         "child_key": ["customer_id"], "cardinality": "one_to_many", "optional_parent": False},
        {"relationship_id": "REL2", "parent": "orders", "parent_key": ["order_id"], "child": "order_lines",
         "child_key": ["order_id"], "cardinality": "one_to_many", "optional_parent": False},
    ]
    assert _field(s, "orders", "customer_id")["type"] == "uuid"     # copied from the parent key


def test_rules_from_checks_and_comments():
    result, s = _convert()
    rules = {r["rule_id"]: r for r in s["rules"]}
    assert rules["R01"]["type"] == "conditional_required" and rules["R01"]["otherwise"] == "must_be_empty"
    assert rules["R01"]["when"] == {"field": "status", "in": ["SHIPPED"]}
    assert (rules["R02"]["left"], rules["R02"]["operator"], rules["R02"]["right"]) == ("shipped_on", ">=", "placed_on")
    assert rules["R03"]["type"] == "derived_sum" and rules["R03"]["relationship"] == "REL2"
    unnamed = [r for r in s["rules"] if r["type"] == "derived_product"]
    assert unnamed and unnamed[0]["rule_id"] == "R04" and unnamed[0]["operands"] == ["qty", "price"]
    assert not result.notes_at("warning")
