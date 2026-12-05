"""OpenAPI converter, on a small inline contract."""
from synthforge.converters import convert_text

CONTRACT = """
openapi: 3.0.3
info: {title: Pet clinic API (demo), version: 2.0.0}
paths:
  /v1/visits:
    post:
      requestBody:
        content:
          application/json:
            schema: {$ref: '#/components/schemas/VisitRequest'}
      responses:
        '201':
          content:
            application/json:
              schema: {$ref: '#/components/schemas/VisitCreated'}
        '422':
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Problem'}
  /v1/visits:batch:
    post:
      requestBody:
        content:
          application/json:
            schema:
              type: object
              properties:
                items: {type: array, minItems: 1, maxItems: 5, items: {$ref: '#/components/schemas/VisitRequest'}}
      responses:
        '207': {description: per item}
components:
  schemas:
    VisitRequest:
      type: object
      required: [pet_name, starts_at, ends_at]
      properties:
        pet_name: {type: string, maxLength: 30}
        starts_at: {type: string, format: date-time}
        ends_at: {type: string, format: date-time}
        species: {type: string, enum: [CAT, DOG]}
      x-rules:
        - {id: R01, rule: ends_at > starts_at}
        - {id: R02, rule: ends_at - starts_at <= 90 minutes}
        - {id: R03, rule: something we cannot read}
    VisitCreated:
      type: object
      required: [visit_id]
      properties:
        visit_id: {type: string, format: uuid}
    Problem:
      type: object
      properties:
        message: {type: string}
"""


def test_openapi_to_canonical():
    result = convert_text(CONTRACT, "openapi")
    s = result.schema.to_dict()
    assert (s["schema_id"], s["schema_version"]) == ("pet_clinic_api", "2.0.0")
    assert [e["name"] for e in s["entities"]] == ["visit_request", "visit_created"]   # no error body
    request = s["entities"][0]
    assert request["primary_key"] == []
    assert s["entities"][1]["primary_key"] == ["visit_id"]
    species = next(f for f in request["fields"] if f["name"] == "species")
    assert species["type"] == "category"
    rules = {r["rule_id"]: r for r in s["rules"]}
    assert rules["R01"]["type"] == "compare" and rules["R01"]["operator"] == ">"
    assert (rules["R02"]["start"], rules["R02"]["end"], rules["R02"]["value"]) == ("starts_at", "ends_at", 90)
    assert "R03" not in rules and any(n.where == "rule R03" for n in result.notes_at("lost"))
    assert s["api"]["endpoints"] == [
        {"method": "POST", "path": "/v1/visits", "request": "visit_request",
         "responses": {"201": "visit_created", "422": "problem"}},
        {"method": "POST", "path": "/v1/visits:batch", "request": '{"items": [visit_request, ...]} (1-5 items)',
         "responses": {"207": None}},
    ]
