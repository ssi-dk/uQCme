from pathlib import Path

import pytest
import requests
from pydantic import ValidationError

from uQCme.core import loader
from uQCme.core.config import (
    APIDataSource,
    RawDataInput,
    TSVDataSource,
    UQCMeConfig,
    override_data_input,
    resolve_bearer_token,
    to_data_source,
)
from uQCme.core.engine import QCProcessor
from uQCme.core.exceptions import ConfigError, DataLoadError

FIXTURES = Path(__file__).parents[1] / "fixtures"
API_URL = "https://example.test/api/data"


# Build a minimal app config around a data section.
def app_config(data):
    return UQCMeConfig(
        app={
            "input": {
                "data": data,
                "mapping": "config/mapping.yaml",
                "qc_rules": "config/QC_rules.tsv",
                "qc_tests": "config/QC_tests.tsv",
            }
        }
    )


# The YAML boundary keeps any combination of known keys for later validation.
def test_raw_data_input_keeps_unvalidated_combinations():
    data = app_config({"file": "results.tsv", "api_call": API_URL}).app.input.data
    assert isinstance(data, RawDataInput)
    assert data.file == "results.tsv"
    assert data.api_call == API_URL


# A scalar file path, unknown keys and a missing data section are rejected.
@pytest.mark.parametrize(
    "data",
    ["results.tsv", {"file": "results.tsv", "typo": "x"}],
)
def test_raw_data_input_rejects_legacy_and_unknown_shapes(data):
    with pytest.raises(ValidationError):
        app_config(data)


def test_data_section_is_required():
    with pytest.raises(ValidationError):
        UQCMeConfig(
            app={
                "input": {
                    "mapping": "m.yaml",
                    "qc_rules": "r.tsv",
                    "qc_tests": "t.tsv",
                }
            }
        )


# Reference, output and log paths parse to Path objects.
def test_config_paths_are_paths():
    config = UQCMeConfig(
        qc={
            "input": {
                "data": {"file": "input/run_data.tsv"},
                "mapping": "config/mapping.yaml",
                "qc_rules": "config/QC_rules.tsv",
                "qc_tests": "config/QC_tests.tsv",
            },
            "output": {"results": "out/results.tsv", "warnings": "out/w.tsv"},
        },
        app={
            "input": {
                "data": {"file": "out/results.tsv"},
                "mapping": "config/mapping.yaml",
                "qc_rules": "config/QC_rules.tsv",
                "qc_tests": "config/QC_tests.tsv",
                "warnings": "out/w.tsv",
            }
        },
        log={"file": "logs/uqcme.log"},
    )
    assert config.qc.input.mapping == Path("config/mapping.yaml")
    assert config.qc.input.qc_rules == Path("config/QC_rules.tsv")
    assert config.qc.input.qc_tests == Path("config/QC_tests.tsv")
    assert config.qc.output.results == Path("out/results.tsv")
    assert config.qc.output.warnings == Path("out/w.tsv")
    assert config.app.input.warnings == Path("out/w.tsv")
    assert config.log.file == Path("logs/uqcme.log")
    assert UQCMeConfig().log.file == Path("uqcme.log")


def test_file_source():
    source = to_data_source(RawDataInput(file="results.tsv"))
    assert source == TSVDataSource(path=Path("results.tsv"))


# An explicit empty string is a configured value, not an absent one, but it
# is not a valid path, so it is rejected rather than read as ".".
def test_empty_string_counts_as_configured():
    with pytest.raises(ConfigError, match="'file' must not be empty"):
        to_data_source(RawDataInput(file=""))
    with pytest.raises(ConfigError, match="'file' must not be empty"):
        to_data_source(RawDataInput(file="  "))
    with pytest.raises(ConfigError, match="both 'file' and 'api_call'"):
        to_data_source(RawDataInput(file="", api_call=API_URL))


def test_api_source_with_literal_token_and_headers():
    source = to_data_source(
        RawDataInput(
            api_call=API_URL,
            api_bearer_token="token",
            api_headers={"X-Project-Id": "p1"},
        )
    )
    assert source == APIDataSource(
        url=API_URL, bearer_token="token", headers={"X-Project-Id": "p1"}
    )


def test_api_source_resolves_token_from_environment(monkeypatch):
    monkeypatch.setenv("UQCME_TEST_TOKEN", "from-env")
    source = to_data_source(
        RawDataInput(api_call=API_URL, api_bearer_token_env="UQCME_TEST_TOKEN")
    )
    assert source.bearer_token == "from-env"
    assert "from-env" not in repr(source)


# Listed query parameters are forwarded under their own names.
@pytest.mark.parametrize(
    ("configured", "forwarded"),
    [
        (None, {}),
        (["project_id"], {"project_id": "project_id"}),
        ({"project": "project_id"}, {"project": "project_id"}),
    ],
)
def test_api_source_normalizes_forwarded_query_params(configured, forwarded):
    source = to_data_source(RawDataInput(api_call=API_URL, api_query_params=configured))
    assert source.forwarded_query_params == forwarded


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (RawDataInput(), "must set either 'file' or 'api_call'"),
        (
            RawDataInput(file="results.tsv", api_call=API_URL),
            "both 'file' and 'api_call'",
        ),
        (
            RawDataInput(file="results.tsv", api_bearer_token_env=""),
            "API-only fields: api_bearer_token_env",
        ),
        (
            RawDataInput(
                api_call=API_URL, api_bearer_token="t", api_bearer_token_env="E"
            ),
            "both 'api_bearer_token' and 'api_bearer_token_env'",
        ),
        (
            RawDataInput(api_call=API_URL, api_bearer_token=""),
            "empty 'api_bearer_token'",
        ),
    ],
)
def test_invalid_data_sources_are_rejected(raw, message):
    with pytest.raises(ConfigError, match=message):
        to_data_source(raw)


@pytest.mark.parametrize("value", [None, ""])
def test_missing_or_empty_token_environment_is_rejected(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("UQCME_TEST_TOKEN", raising=False)
    else:
        monkeypatch.setenv("UQCME_TEST_TOKEN", value)
    with pytest.raises(ConfigError, match="'UQCME_TEST_TOKEN' is not set"):
        resolve_bearer_token(None, "UQCME_TEST_TOKEN")


def test_has_source():
    assert not RawDataInput().has_source()
    assert RawDataInput(file="").has_source()
    assert RawDataInput(api_call=API_URL).has_source()


# A file override replaces any configured API settings.
def test_file_override_replaces_data_section():
    base = RawDataInput(api_call=API_URL, api_headers={"A": "1"})
    merged = override_data_input(base, RawDataInput(file="local.tsv"))
    assert merged == RawDataInput(file="local.tsv")


# An API override keeps configured headers and swaps the token kind.
def test_api_override_keeps_settings_it_does_not_replace():
    base = RawDataInput(
        api_call="https://old.test",
        api_headers={"A": "1"},
        api_query_params=["project_id"],
        api_bearer_token="old-token",
    )
    merged = override_data_input(
        base, RawDataInput(api_call=API_URL, api_bearer_token_env="UQCME_TEST_TOKEN")
    )
    assert merged == RawDataInput(
        api_call=API_URL,
        api_headers={"A": "1"},
        api_query_params=["project_id"],
        api_bearer_token_env="UQCME_TEST_TOKEN",
    )
    assert override_data_input(
        RawDataInput(file="configured.tsv"), RawDataInput(api_call=API_URL)
    ) == RawDataInput(api_call=API_URL)


def test_processor_applies_cli_override():
    processor = QCProcessor(
        str(FIXTURES / "config_example.yaml"),
        data_override=RawDataInput(api_call=API_URL),
    )
    assert processor.qc_config.input.data == RawDataInput(api_call=API_URL)


# The bundled defaults name no QC data but load results from a file.
def test_bundled_default_config():
    config = loader.load_default_config()
    assert not config.qc.input.data.has_source()
    assert to_data_source(config.app.input.data) == TSVDataSource(
        path=Path("qc_results.tsv")
    )
    for inp in (config.qc.input, config.app.input):
        assert inp.mapping.exists()
        assert inp.qc_rules.exists()
        assert inp.qc_tests.exists()


# API failures keep their error type so the dashboard can explain timeouts.
def test_load_data_from_source_preserves_api_error_type(monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.exceptions.Timeout("slow")

    monkeypatch.setattr(loader.requests, "get", timeout)
    with pytest.raises(DataLoadError) as raised:
        loader.load_data_from_source(APIDataSource(url=API_URL))
    assert raised.value.error_type == "timeout"
