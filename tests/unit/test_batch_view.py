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
