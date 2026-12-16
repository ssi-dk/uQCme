"""Display-only checks with fictional table rows."""

from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from uQCme.app import batch_view


# Exercise the real selector, retaining row order and rows without batch labels.
def test_switch_loaded_batches():
    view = AppTest.from_string("""
import pandas as pd
import streamlit as st
from uQCme.app.batch_view import select_loaded_batch
rows = pd.DataFrame({"BatchID": ["A", "B", "A", None], "row": [4, 3, 2, 1]})
selected, visible = select_loaded_batch(rows)
assert visible
st.dataframe(selected)
""").run()
    assert not view.exception
    assert view.selectbox[0].options == ["All loaded batches (4)", "A (2)", "B (1)"]
    assert view.dataframe[0].value["row"].tolist() == [4, 3, 2, 1]
    view.selectbox[0].select("A").run()
    assert view.dataframe[0].value["row"].tolist() == [4, 2]
    view.selectbox[0].select("B").run()
    assert view.dataframe[0].value["row"].tolist() == [3]
    view.selectbox[0].select(None).run()
    assert view.dataframe[0].value["row"].tolist() == [4, 3, 2, 1]


# Tables without multiple batches should not acquire a redundant widget.
@pytest.mark.parametrize(
    "rows", [{"row": [1]}, {"BatchID": [1, 1]}, {"BatchID": ["", None]}]
)
def test_single_batch_is_unchanged(monkeypatch, rows):
    data = pd.DataFrame(rows)
    sidebar = Mock()
    monkeypatch.setattr(
        batch_view, "st", SimpleNamespace(sidebar=sidebar, session_state={})
    )
    selected, visible = batch_view.select_loaded_batch(data)
    assert selected is data and not visible
    sidebar.selectbox.assert_not_called()


# A batch change clears transient row state and keeps column preferences.
def test_selection_reset(monkeypatch):
    state = {
        "selected_samples": {"a"},
        "data_preview_table": {},
        "filter_group": "A",
        "range_size": (1, 3),
        "search_name": "test",
        "data_preview_active_preset": "Wide",
    }
    monkeypatch.setattr(batch_view, "st", SimpleNamespace(session_state=state))
    batch_view.clear_batch_state()
    assert state == {"data_preview_active_preset": "Wide"}


# Old widget values must not select rows in a replacement table.
def test_stale_batch_is_cleared(monkeypatch):
    state = {batch_view.BATCH_KEY: "Gone", "data_preview_table": {"selected": [2]}}
    sidebar = Mock()
    sidebar.selectbox.return_value = None
    monkeypatch.setattr(
        batch_view, "st", SimpleNamespace(sidebar=sidebar, session_state=state)
    )
    rows = pd.DataFrame({"BatchID": [10, 20]})
    selected, visible = batch_view.select_loaded_batch(rows)
    assert selected is rows and visible
    assert not state


# Exercise typed dashboard inputs and query handling without running the dashboard.
def test_dashboard_batch_source(monkeypatch):
    from uQCme.app import main
    from uQCme.core.config import AppInput

    raw = AppInput.model_validate(
        {
            "data": {
                "api_call": "https://example.invalid/table?batchIDs=old&keep=yes",
                "api_batches_call": "https://example.invalid/list",
                "api_query_params": {"pick": "batchIDs", "page": "page"},
                "api_bearer_token_env": "DEMO_TOKEN",
                "api_headers": {"X-Project-Id": "demo"},
            },
            "mapping": "a",
            "qc_rules": "b",
            "qc_tests": "c",
        }
    ).data
    monkeypatch.setenv("DEMO_TOKEN", "fake")
    params = {"pick": "A & B", "page": "2"}
    monkeypatch.setattr(
        main,
        "st",
        SimpleNamespace(
            query_params=type("Query", (dict,), {"to_dict": dict.copy})(params)
        ),
    )
    view = main.QCDashboard.__new__(main.QCDashboard)
    view.report_mode = False
    source = view.resolve_data_source(raw)
    assert (
        source.url == "https://example.invalid/table?page=2&keep=yes&batchIDs=A+%26+B"
    )
    assert view.batch_browser_key == "pick"
    assert view.batch_catalogue.url == raw.api_batches_call
    assert view.batch_catalogue.headers == raw.api_headers
    assert view.batch_catalogue.bearer_token == "fake"
    main.st.query_params.clear()
    assert view.resolve_data_source(raw).url == "https://example.invalid/table?keep=yes"
    view.report_mode = True
    assert view.resolve_data_source(raw).url == raw.api_call
    assert view.batch_catalogue is None


# Simulate a shared link, two selections and a return to the service default.
def test_api_dropdown(monkeypatch):
    fetch = Mock(return_value=pd.DataFrame({"BatchID": ["A", "B"], "Samples": [3, 4]}))
    monkeypatch.setattr(batch_view, "load_data_from_api", fetch)
    batch_view.batch_labels.clear()
    view = AppTest.from_string("""
import pandas as pd
import streamlit as st
from uQCme.app.batch_view import render_api_batches, batch_url
from uQCme.core.config import APIDataSource
url = "https://example.invalid/table?keep=1&keep=2&batchIDs=old"
catalogue = APIDataSource("https://example.invalid/list", bearer_token="fake", headers={"X-Test":"demo"})
render_api_batches(catalogue, url, "batchIDs", pd.DataFrame({"BatchID":["B","B"]}))
st.text(batch_url(url, st.query_params.get("batchIDs")))
""")
    view.query_params.update({"batchIDs": "older", "keep": "ok"})
    view.run()
    assert not view.exception
    assert view.selectbox[0].value == "older"
    assert view.selectbox[0].options == [
        "Latest batch (automatic)",
        "A (3 samples)",
        "B (4 samples)",
        "older (selected)",
    ]
    view.selectbox[0].select("A").run()
    assert view.text[0].value.endswith("?keep=1&keep=2&batchIDs=A")
    view.selectbox[0].select("B").run()
    assert view.text[0].value.endswith("&batchIDs=B")
    view.selectbox[0].select("latest").run()
    assert view.text[0].value.endswith("?keep=1&keep=2")
    assert view.selectbox[0].options[0] == "Latest batch (B)"
    assert "batchIDs" not in view.query_params and "keep" in view.query_params
    view.selectbox[0].select("A").run()
    assert view.selectbox[0].options[0] == "Latest batch (B)"
    fetch.assert_called_once_with(
        "https://example.invalid/list",
        bearer_token="fake",
        custom_headers={"X-Test": "demo"},
    )


# Reject unrelated origins and avoid displaying credentials from transport errors.
@pytest.mark.parametrize("host", ["other.invalid", "example.invalid"])
def test_failed_catalogue(monkeypatch, host):
    from uQCme.core.config import APIDataSource
    from uQCme.core.exceptions import DataLoadError

    stub = SimpleNamespace(
        sidebar=Mock(), session_state={}, query_params={"batchIDs": "archive"}
    )
    monkeypatch.setattr(batch_view, "st", stub)
    fetch = Mock(side_effect=DataLoadError("private"))
    monkeypatch.setattr(batch_view, "load_data_from_api", fetch)
    batch_view.render_api_batches(
        APIDataSource(f"https://{host}/failed"),
        "https://example.invalid/table",
        "batchIDs",
        pd.DataFrame(),
    )
    assert fetch.call_count == int(host == "example.invalid")
    stub.sidebar.warning.assert_called_once_with(
        "Could not load the recent batch list."
    )
    assert stub.sidebar.selectbox.call_args.kwargs["options"] == ["latest", "archive"]


# Empty catalogues are valid, but malformed entries cannot become picker options.
def test_catalogue_shape(monkeypatch):
    fetch = Mock(
        side_effect=[
            pd.DataFrame(),
            pd.DataFrame({"BatchID": ["A"]}),
            pd.DataFrame({"BatchID": [None], "Samples": [3]}),
        ]
    )
    monkeypatch.setattr(batch_view, "load_data_from_api", fetch)
    batch_view.batch_labels.clear()
    url = "https://example.invalid/empty"
    assert batch_view.batch_labels(url, None, {}) == {}
    for token in ("mock1", "mock2"):
        with pytest.raises(ValueError):
            batch_view.batch_labels(url, token, {})
