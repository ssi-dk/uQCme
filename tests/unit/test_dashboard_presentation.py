"""Presentation checks with fictional rows and placeholder charts."""

from unittest.mock import Mock

import pandas as pd
import pytest

from uQCme.app.main import QCDashboard


# Text from a record must be displayed literally, even if it looks like markup.
def test_detail_value_escapes_text(streamlit_stub):
    QCDashboard.render_detail_value("A & B", "<tag>")
    QCDashboard.render_detail_value("Count", 0)
    QCDashboard.render_detail_value("Label", pd.NA)
    first, second, third = streamlit_stub.html_calls
    assert "A &amp; B" in first and "&lt;tag&gt;" in first
    assert "<strong>0</strong>" in second
    assert "<strong>—</strong>" in third


# Display labels should leave the table's backing keys and order untouched.
def test_table_headers_keep_numeric_format(streamlit_stub):
    view = Mock()
    view.get_id_column.return_value = None
    view.get_action_field.return_value = None
    view.get_species_field.return_value = None
    view.get_columns_by_section.return_value = {
        "Example": [
            {"column": "a", "field_name": "Label", "hidden": False},
            {"column": "b", "field_name": "Total", "hidden": False},
            {"column": "a", "field_name": "Duplicate", "hidden": False},
        ]
    }
    data = pd.DataFrame({"a": ["Box"], "b": [3.5]})
    QCDashboard.render_styled_dataframe(view, data, ["a", "b"], "preview")
    displayed, options = streamlit_stub.data_editor_calls[0]
    assert displayed.equals(data)
    assert options["column_config"]["a"] == "Label"
    assert options["column_config"]["b"] == (
        "number",
        ("Total",),
        {"format": "compact"},
    )


# Optional charts should occupy only the columns they need.
@pytest.mark.parametrize("count", [0, 1, 2])
def test_overview_layout(streamlit_stub, monkeypatch, count):
    view = Mock()
    view.get_quality_metric_catalog.return_value = []
    figures = ["metric_dist", "correlation"][:count]
    view.plotter.create_quality_overview_dashboard.return_value = dict.fromkeys(
        figures, "figure"
    )
    monkeypatch.setattr(streamlit_stub, "divider", Mock(), raising=False)
    QCDashboard.render_overview_tab(view, pd.DataFrame())
    assert [spec for spec, _ in streamlit_stub.columns_calls] == [2] + (
        [count] if count else []
    )
    assert streamlit_stub.divider.call_count == bool(count)
