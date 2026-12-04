import importlib

import pandas as pd
import pytest
import requests
import yaml

from tests.support.dashboard import (
    DummyResponse,
    _build_api_config,
    _build_dashboard_with_sample_action,
)
from uQCme import app
from uQCme.core import loader

dashboard_main = importlib.import_module("uQCme.app.main")


# QCDashboard.load_data should populate data from an API endpoint.
def test_load_data_from_api(streamlit_stub, monkeypatch, tmp_path, test_data_paths):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(tmp_path, test_data_paths, expected_url)
    dashboard = app.QCDashboard(str(config_path))

    api_payload = [
        {
            "sample_name": "S1",
            "qc_outcome": "PASS",
            "species": "E. coli",
            "provided_species": "E. coli",
        },
        {
            "sample_name": "S2",
            "qc_outcome": "FAIL",
            "species": "Listeria",
            "provided_species": "Listeria",
        },
    ]

    response = DummyResponse(api_payload)

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        assert headers == {"accept": "application/json"}
        assert timeout == 30
        assert verify is True
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()

    expected_df = pd.DataFrame(api_payload)
    pd.testing.assert_frame_equal(
        dashboard.data.sort_index(axis=1), expected_df.sort_index(axis=1)
    )


# API data without sample_name should load when mapping does not require it.
def test_load_data_from_api_allows_missing_sample_name_when_not_required(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    mapping_path = tmp_path / "mapping_without_sample_name.yaml"
    mapping_path.write_text(
        yaml.safe_dump(
            {
                "Sections": {
                    "QC_metrics": {
                        "QC outcome": {
                            "data": {"mapping": "qc_outcome"},
                            "report": {"filter": True},
                        },
                        "Provided Species": {
                            "data": {"mapping": "species"},
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    config = {
        "app": {
            "input": {
                "data": {"api_call": expected_url},
                "mapping": str(mapping_path),
                "qc_rules": str(test_data_paths["qc_rules"]),
                "qc_tests": str(test_data_paths["qc_tests"]),
            }
        }
    }
    config_path = tmp_path / "config_api_without_sample_name.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    dashboard = app.QCDashboard(str(config_path))

    api_payload = [
        {
            "qc_outcome": "PASS",
            "species": "E. coli",
            "provided_species": "E. coli",
        },
        {
            "qc_outcome": "FAIL",
            "species": "Listeria",
            "provided_species": "Listeria",
        },
    ]

    response = DummyResponse(api_payload)

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        assert headers == {"accept": "application/json"}
        assert timeout == 30
        assert verify is True
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()

    expected_df = pd.DataFrame(api_payload)
    pd.testing.assert_frame_equal(
        dashboard.data.sort_index(axis=1), expected_df.sort_index(axis=1)
    )


# API data loading should include bearer token from config.
def test_load_data_from_api_with_bearer_token(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        api_bearer_token="token-from-config",
    )
    dashboard = app.QCDashboard(str(config_path))

    response = DummyResponse(
        [
            {
                "sample_name": "S1",
                "qc_outcome": "PASS",
                "species": "E. coli",
                "provided_species": "E. coli",
            }
        ]
    )

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        assert headers == {
            "accept": "application/json",
            "Authorization": "Bearer token-from-config",
        }
        assert timeout == 30
        assert verify is True
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()


# API data loading should include bearer token from configured env var.
def test_load_data_from_api_with_bearer_token_env(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()
    monkeypatch.setenv("UQCME_TEST_API_TOKEN", "token-from-env")

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        api_bearer_token_env="UQCME_TEST_API_TOKEN",
    )
    dashboard = app.QCDashboard(str(config_path))

    response = DummyResponse(
        [
            {
                "sample_name": "S1",
                "qc_outcome": "PASS",
                "species": "E. coli",
                "provided_species": "E. coli",
            }
        ]
    )

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        assert headers == {
            "accept": "application/json",
            "Authorization": "Bearer token-from-env",
        }
        assert timeout == 30
        assert verify is True
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()


# Debug mode should retain API payload preview for browser inspection.
def test_load_data_from_api_debug_captures_payload(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        debug_api=True,
    )
    dashboard = app.QCDashboard(str(config_path))

    api_payload = [
        {
            "sample_name": "S1",
            "qc_outcome": "PASS",
            "species": "E. coli",
            "provided_species": "E. coli",
        },
        {
            "sample_name": "S2",
            "qc_outcome": "FAIL",
            "species": "Listeria",
            "provided_species": "Listeria",
        },
    ]

    response = DummyResponse(api_payload)

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()

    assert dashboard.api_debug_info is not None
    assert dashboard.api_debug_info["resolved_url"] == expected_url
    assert dashboard.api_debug_info["payload_preview"] == api_payload
    assert dashboard.api_debug_info["row_count"] == 2
    assert "sample_name" in dashboard.api_debug_info["columns"]


# Debug panel should render payload preview and table preview.
def test_render_api_debug_panel_shows_payload(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        debug_api=True,
    )
    dashboard = app.QCDashboard(str(config_path))
    dashboard.api_debug_info = {
        "resolved_url": expected_url,
        "status_code": 200,
        "payload_type": "list",
        "payload_preview": [{"sample_name": "S1"}],
        "row_count": 1,
        "columns": ["sample_name"],
        "normalized_columns": ["sample_name", "qc_outcome"],
    }
    dashboard.data = pd.DataFrame([{"sample_name": "S1", "qc_outcome": "PASS"}])

    dashboard._render_api_debug_panel()

    assert streamlit_stub.json_calls == [[{"sample_name": "S1"}]]
    assert len(streamlit_stub.dataframe_calls) == 1


# URL debug query param should override config and enable debug.
def test_url_debug_param_enables_api_debug(streamlit_stub, tmp_path, test_data_paths):
    streamlit_stub.reset()
    streamlit_stub.query_params["debug"] = "TRUE"

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        debug_api=False,
    )
    dashboard = app.QCDashboard(str(config_path))

    assert dashboard._is_api_debug_enabled() is True


# URL debug query param should override config and disable debug.
def test_url_debug_param_disables_api_debug(streamlit_stub, tmp_path, test_data_paths):
    streamlit_stub.reset()
    streamlit_stub.query_params["debug"] = "FALSE"

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        debug_api=True,
    )
    dashboard = app.QCDashboard(str(config_path))

    assert dashboard._is_api_debug_enabled() is False


# Sample action requests should include bearer token from config.
def test_trigger_sample_api_action_with_bearer_token(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()
    dashboard = _build_dashboard_with_sample_action(
        tmp_path,
        test_data_paths,
        {
            "label": "Notify",
            "api_call": "https://example.test/api/action",
            "value_field": "sample_name",
            "api_bearer_token": "action-token",
            "headers": {"X-Trace-Id": "trace-123"},
        },
    )
    action = dashboard.config.app.dashboard.sample_api_actions[0]
    selected_rows = pd.DataFrame(
        [
            {"sample_name": "S1", "sample_id": "ID-1"},
            {"sample_name": "S2", "sample_id": "ID-2"},
        ]
    )
    response = DummyResponse({"ok": True})

    def fake_request(**kwargs):
        assert kwargs["method"] == "POST"
        assert kwargs["url"] == "https://example.test/api/action"
        assert kwargs["timeout"] == 30
        assert kwargs["headers"] == {
            "X-Trace-Id": "trace-123",
            "Authorization": "Bearer action-token",
        }
        assert kwargs["json"] == {"sample_name": ["S1", "S2"]}
        return response

    monkeypatch.setattr(dashboard_main.requests, "request", fake_request)

    result = dashboard._trigger_sample_api_action(action, selected_rows, "sample_id")

    assert result is response


# Sample action requests should include bearer token from env var.
def test_trigger_sample_api_action_with_bearer_token_env(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()
    monkeypatch.setenv("UQCME_ACTION_TOKEN", "env-action-token")
    dashboard = _build_dashboard_with_sample_action(
        tmp_path,
        test_data_paths,
        {
            "label": "Notify",
            "api_call": "https://example.test/api/action",
            "value_field": "sample_name",
            "api_bearer_token_env": "UQCME_ACTION_TOKEN",
            "send_as_list": False,
        },
    )
    action = dashboard.config.app.dashboard.sample_api_actions[0]
    selected_rows = pd.DataFrame(
        [
            {"sample_name": "S1", "sample_id": "ID-1"},
        ]
    )
    response = DummyResponse({"ok": True})

    def fake_request(**kwargs):
        assert kwargs["headers"] == {
            "Authorization": "Bearer env-action-token",
        }
        assert kwargs["json"] == {"sample_name": "S1"}
        return response

    monkeypatch.setattr(dashboard_main.requests, "request", fake_request)

    result = dashboard._trigger_sample_api_action(action, selected_rows, "sample_id")

    assert result is response


# X-Project-Id header should be converted to project_id query param.
def test_load_data_from_api_with_custom_headers(
    streamlit_stub, monkeypatch, tmp_path, test_data_paths
):
    streamlit_stub.reset()

    expected_url = "https://example.test/api/run-data"
    config_path = _build_api_config(
        tmp_path,
        test_data_paths,
        expected_url,
        api_headers={
            "X-Project-Id": "project-123",
            "X-Trace-Id": "trace-abc",
        },
    )
    dashboard = app.QCDashboard(str(config_path))

    response = DummyResponse(
        [
            {
                "sample_name": "S1",
                "qc_outcome": "PASS",
                "species": "E. coli",
                "provided_species": "E. coli",
            }
        ]
    )

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == f"{expected_url}?project_id=project-123"
        assert headers == {
            "accept": "application/json",
            "X-Trace-Id": "trace-abc",
        }
        assert timeout == 30
        assert verify is True
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    dashboard.load_data()


# 401 NOT_AUTHENTICATED should retry using viewer_session cookie.
def test_load_data_from_api_retries_with_session_cookie(monkeypatch):
    expected_url = "https://example.test/api/run-data"
    payload = [
        {
            "sample_name": "S1",
            "qc_outcome": "PASS",
            "species": "E. coli",
            "provided_species": "E. coli",
        }
    ]
    call_count = {"value": 0}

    class UnauthorizedResponse:
        status_code = 401
        text = '{"detail":"NOT_AUTHENTICATED"}'
        url = expected_url

        def json(self):
            return {"detail": "NOT_AUTHENTICATED"}

        def raise_for_status(self):
            raise requests.exceptions.HTTPError(
                "401 Client Error: Unauthorized", response=self
            )

    response = DummyResponse(payload)

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        call_count["value"] += 1

        if call_count["value"] == 1:
            assert headers.get("Authorization") == "Bearer token-from-config"
            assert cookies is None
            return UnauthorizedResponse()

        assert "Authorization" not in headers
        assert cookies == {"viewer_session": "token-from-config"}
        return response

    monkeypatch.setattr(loader.requests, "get", fake_get)

    df = loader.load_data_from_api(expected_url, bearer_token="token-from-config")

    assert call_count["value"] == 2
    expected_df = pd.DataFrame(payload)
    pd.testing.assert_frame_equal(df.sort_index(axis=1), expected_df.sort_index(axis=1))


# HTTP errors should include API 'detail' from JSON response body.
def test_load_data_from_api_http_error_surfaces_detail(monkeypatch):
    detail = "No Bifrost results found for the resolved sample selection"
    expected_url = "https://example.test/api/run-data"

    class ErrorResponse:
        status_code = 404
        text = '{"detail":"No Bifrost results found for the resolved sample selection"}'

        def raise_for_status(self):
            raise requests.exceptions.HTTPError(
                "404 Client Error: Bad Request", response=self
            )

        def json(self):
            return {"detail": detail}

    def fake_get(url, headers, timeout, verify, cookies=None):
        assert url == expected_url
        return ErrorResponse()

    monkeypatch.setattr(loader.requests, "get", fake_get)

    with pytest.raises(loader.DataLoadError) as exc_info:
        loader.load_data_from_api(expected_url)

    message = str(exc_info.value)
    assert "HTTP 404" in message
    assert expected_url in message
    assert detail in message


# A certificate failure is reported, never retried without verification,
# because the request carries the bearer token.
def test_load_data_from_api_never_disables_tls_verification(monkeypatch):
    calls = []

    def fake_get(url, headers, timeout, verify, cookies=None):
        calls.append(verify)
        raise requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(loader.requests, "get", fake_get)

    with pytest.raises(loader.DataLoadError) as exc_info:
        loader.load_data_from_api(
            "https://example.test/api/run-data", bearer_token="token"
        )

    assert calls == [True]
    assert exc_info.value.error_type == "tls"
    assert "REQUESTS_CA_BUNDLE" in str(exc_info.value)
