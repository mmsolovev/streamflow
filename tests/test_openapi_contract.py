"""Guard offline contract checks against false positives and accidental rewrites."""
import json
import sys

import pytest

from tests import openapi


@pytest.fixture
def contract(tmp_path, monkeypatch):
    path = tmp_path / "openapi.json"
    document = {"openapi": "3.1.0", "paths": {"/api/v1/health": {"get": {"operationId": "health"}}}}
    monkeypatch.setattr(openapi, "SNAPSHOT", path)
    monkeypatch.setattr(openapi, "schema", lambda: document)
    monkeypatch.setattr(sys, "argv", ["openapi"])
    return path, document


def test_contract_check_read_only_and_explicit_generation(contract, monkeypatch, capsys):
    path, document = contract
    assert openapi.main() == 1 and not path.exists()
    monkeypatch.setattr(sys, "argv", ["openapi", "--write"])
    assert openapi.main() == 0
    assert json.loads(path.read_bytes()) == document
    original = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["openapi"])
    document["paths"]["/api/v1/health"]["get"]["operationId"] = "renamed"
    assert openapi.main() == 1
    assert "renamed" in capsys.readouterr().err
    assert path.read_bytes() == original


def test_contract_ignores_json_formatting_and_rejects_sandbox(contract, monkeypatch):
    path, document = contract
    path.write_text(json.dumps(dict(reversed(document.items()))), encoding="utf-8")
    assert openapi.main() == 0
    document["paths"]["/api/sandbox/session"] = {}
    monkeypatch.setattr(sys, "argv", ["openapi", "--write"])
    with pytest.raises(ValueError, match="Sandbox"):
        openapi.main()
    assert "/api/sandbox/session" not in json.loads(path.read_bytes())["paths"]
