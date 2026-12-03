"""docs/api/openapi.json is the contract the frontend generates its types from.

It must match what the code serves, so an API change cannot be merged without re-exporting it.
"""

import json
from pathlib import Path

from app.main import create_app

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"


def test_the_committed_openapi_contract_matches_the_code() -> None:
    live = create_app().openapi()
    saved = json.loads(CONTRACT.read_text(encoding="utf-8"))

    added = sorted(set(live["paths"]) - set(saved["paths"]))
    removed = sorted(set(saved["paths"]) - set(live["paths"]))
    changed = sorted(
        path
        for path in set(live["paths"]) & set(saved["paths"])
        if live["paths"][path] != saved["paths"][path]
    )
    schemas = sorted(
        name
        for name in set(live["components"]["schemas"]) | set(saved["components"]["schemas"])
        if live["components"]["schemas"].get(name) != saved["components"]["schemas"].get(name)
    )
    assert live == saved, (
        "docs/api/openapi.json is out of date. Run `python -m scripts.export_openapi` in backend/ "
        f"and commit it.\nnew paths: {added}\nremoved paths: {removed}\n"
        f"changed paths: {changed}\nchanged schemas: {schemas}"
    )
