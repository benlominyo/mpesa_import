"""The frozen openapi.json is the contract; these tests keep the live models matching it."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.openapi.utils import get_openapi

from finance_workflow.api import schemas as api_schemas
from finance_workflow.api.app import create_app
from tests.fixtures.workbooks import create_supported_workbook

FROZEN_PATH = Path(__file__).resolve().parents[2] / "finance_workflow" / "api" / "openapi.json"
# The frozen contract names two schemas differently from their Pydantic model classes.
FROZEN_NAME_ALIASES = {"TaxonomyNode": "TaxonomyNodeResponse", "FoodShare": "FoodShareResponse"}
_METHODS = {"get", "post", "put", "patch", "delete"}


def _frozen() -> dict:
    return json.loads(FROZEN_PATH.read_text(encoding="utf-8"))


def _live_schema(tmp_path: Path) -> dict:
    app = create_app(create_supported_workbook(tmp_path / "w.xlsx"), tmp_path / "i.sqlite3")
    return get_openapi(title=app.title, version=app.version, routes=app.routes)


def _routes(spec: dict) -> set[tuple[str, str]]:
    return {(path, method) for path, ops in spec["paths"].items() for method in ops if method in _METHODS}


def _query_names(operation: dict) -> set[str]:
    return {p["name"] for p in operation.get("parameters", []) if p.get("in") == "query"}


def test_frozen_contract_lists_every_live_route(tmp_path: Path) -> None:
    assert _routes(_frozen()) == _routes(_live_schema(tmp_path))


def test_frozen_contract_matches_model_fields() -> None:
    # Each model's own schema covers models that no route uses as a response (for example ApiError).
    frozen = _frozen()["components"]["schemas"]
    mismatches = []
    for name, schema in frozen.items():
        if "properties" not in schema:
            continue
        live_schema = getattr(api_schemas, FROZEN_NAME_ALIASES.get(name, name)).schema()
        if "$ref" in live_schema:  # self-referencing models put their body under definitions
            live_schema = live_schema["definitions"][live_schema["$ref"].rsplit("/", 1)[-1]]
        if set(schema["properties"]) != set(live_schema["properties"]):
            mismatches.append((name, "properties", set(schema["properties"]) ^ set(live_schema["properties"])))
        if set(schema.get("required", [])) != set(live_schema.get("required", [])):
            mismatches.append((name, "required", set(schema.get("required", [])) ^ set(live_schema.get("required", []))))
    assert mismatches == []


def test_frozen_query_parameters_match_routes(tmp_path: Path) -> None:
    frozen, live = _frozen()["paths"], _live_schema(tmp_path)["paths"]
    for path, ops in frozen.items():
        if "get" in ops:
            assert _query_names(ops["get"]) == _query_names(live[path]["get"]), path
