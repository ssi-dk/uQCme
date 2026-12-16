import argparse
import json
from unittest.mock import Mock

import pytest
import requests

from uQCme.core import identity, loader
from uQCme.core.exceptions import ConfigError, DataLoadError


# A certificate failure must never trigger an unverified second request.
def test_tls_failure_stops_before_retry(monkeypatch):
    get = Mock(side_effect=requests.exceptions.SSLError("test certificate"))
    monkeypatch.setattr(requests, "get", get)
    with pytest.raises(DataLoadError) as exc:
        loader._load_api_payload("https://example.invalid", bearer_token="fixture")
    assert exc.value.error_type == "tls"
    get.assert_called_once()
    assert get.call_args.kwargs["verify"] is True


# Empty placeholders are common in development templates.
def test_single_credential_source(monkeypatch):
    monkeypatch.setenv("TEST_APP_TOKEN", "synthetic")
    assert loader._resolve_api_bearer_token("", "TEST_APP_TOKEN") == "synthetic"
    assert loader._resolve_api_bearer_token("", "") is None
    with pytest.raises(ConfigError, match="only one"):
        loader._resolve_api_bearer_token("other", "TEST_APP_TOKEN")


# Metadata must never include arbitrary keys or the contents of the config.
@pytest.mark.parametrize("valid", [True, False])
def test_diagnostics_allowlist(tmp_path, monkeypatch, capsys, valid):
    monkeypatch.setattr(identity, "__file__", str(tmp_path / "core" / "identity.py"))
    build = {"revision": "b" * 40, "dirty": False}
    deployment = {"flow_revision": "a" * 40}
    if not valid:
        build["unknown"] = deployment["unknown"] = "private-value"
    (tmp_path / "_build_info.json").write_text(json.dumps(build))
    (tmp_path / "deployment.json").write_text(json.dumps(deployment))
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    identity.add_identity_options(parser)
    assert not identity.print_identity(parser.parse_args([]))
    path = tmp_path / "config" / "missing.yaml"
    assert identity.print_identity(
        parser.parse_args(["--diagnostics", "--config", str(path)])
    )
    output = capsys.readouterr().out
    assert "private-value" not in output
    assert str(tmp_path) not in output
    result = json.loads(output)
    assert result["software"]["revision"] == ("b" * 40 if valid else None)
    assert result["deployment"]["flow_revision"] == ("a" * 40 if valid else None)
    assert identity.print_identity(parser.parse_args(["--version"]))
    assert ("b" * 12 if valid else "unknown") in capsys.readouterr().out
