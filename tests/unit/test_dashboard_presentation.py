"""Presentation checks with fictional rows and placeholder charts."""

from unittest.mock import Mock

import pandas as pd
import pytest

from uQCme.app.main import QCDashboard
from uQCme.core.config import OVERVIEW_LABELS, DashboardConfig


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
@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_overview_layout(streamlit_stub, monkeypatch, count):
    view = Mock()
    view.app_config.dashboard = DashboardConfig()
    view.get_quality_metric_catalog.return_value = []
    figures = ["metric_dist", "metric_box", "correlation"][:count]
    view.plotter.create_quality_overview_dashboard.return_value = dict.fromkeys(
        figures, "figure"
    )
    monkeypatch.setattr(streamlit_stub, "divider", Mock(), raising=False)
    QCDashboard.render_overview_tab(view, pd.DataFrame())
    assert [spec for spec, _ in streamlit_stub.columns_calls] == (
        [2, 1] if count == 3 else [count] if count else []
    )
    assert [call.args[1] for call in view.render_plotly_chart.call_args_list] == [
        f"overview_{key}" for key in figures
    ]
    assert streamlit_stub.divider.call_count == bool(count)


# Only current visible fields should appear, once, and literal text must stay escaped.
def test_extra_details(streamlit_stub):
    view = QCDashboard.__new__(QCDashboard)
    view.get_quality_metric_catalog = Mock(return_value=[])
    view.get_columns_by_section = Mock(
        return_value={
            "Notes & labels": [
                {"column": name, "field_name": name, "hidden": name == "hidden"}
                for name in ("id", "hidden", "omitted", "note", "note", "number")
            ]
        }
    )
    data = pd.DataFrame(
        [
            {
                "id": "a",
                "hidden": "private",
                "omitted": "old",
                "note": "<demo>",
                "number": 0,
            }
        ]
    )
    assert not view.extra_detail_groups(data, {"id"})
    streamlit_stub.session_state["data_preview_visible_columns"] = [
        "id",
        "note",
        "number",
        "hidden",
    ]
    groups = view.extra_detail_groups(data, {"id"})
    view.render_extra_fields(data.iloc[0], groups)
    assert "expander" in streamlit_stub.events
    heading, note, number = streamlit_stub.html_calls
    assert "Notes &amp; labels" in heading
    assert "&lt;demo&gt;" in note
    assert "<strong>0</strong>" in number


# Custom order spans both default groups and skips unavailable figures.
def test_ordered_overview(streamlit_stub):
    view = Mock()
    view.app_config.dashboard = DashboardConfig(
        overview={
            "charts": ["metric_box", "correlation", "outcome_pie"],
            "labels": {"metric_box": "Custom heading"},
        }
    )
    view.get_quality_metric_catalog.return_value = []
    view.plotter.create_quality_overview_dashboard.return_value = {
        "metric_box": "box",
        "outcome_pie": "pie",
        "species_bar": "unused",
    }
    QCDashboard.render_overview_tab(view, pd.DataFrame())
    assert [c.args for c in view.render_plotly_chart.call_args_list] == [
        ("box", "overview_metric_box", "Custom heading"),
        ("pie", "overview_outcome_pie", OVERVIEW_LABELS["outcome_pie"]),
    ]
    assert streamlit_stub.columns_calls == [(2, {"gap": "large"})]


# All charts retain stable identities even if two headings are identical.
def test_all_overview_labels(streamlit_stub, monkeypatch):
    view = Mock()
    view.app_config.dashboard = DashboardConfig(
        overview={"charts": "all", "labels": dict.fromkeys(OVERVIEW_LABELS, "Example")}
    )
    view.get_quality_metric_catalog.return_value = []
    view.plotter.create_quality_overview_dashboard.return_value = dict.fromkeys(
        OVERVIEW_LABELS, "figure"
    )
    monkeypatch.setattr(streamlit_stub, "divider", Mock(), raising=False)
    QCDashboard.render_overview_tab(view, pd.DataFrame())
    assert [c.args for c in view.render_plotly_chart.call_args_list] == [
        ("figure", f"overview_{key}", "Example") for key in OVERVIEW_LABELS
    ]


# Incorrect identifiers and empty headings are actionable configuration errors.
@pytest.mark.parametrize(
    "options",
    [
        {"charts": ["unknown"]},
        {"charts": ["metric_box", "metric_box"]},
        {"labels": {"unknown": "Test"}},
        {"labels": {"metric_box": "  "}},
    ],
)
def test_invalid_overview_options(options):
    with pytest.raises(ValueError):
        DashboardConfig(overview=options)


# An empty list should neither build figures nor leave an unexplained blank tab.
def test_empty_overview(streamlit_stub):
    view = Mock()
    view.app_config.dashboard = DashboardConfig(overview={"charts": []})
    QCDashboard.render_overview_tab(view, pd.DataFrame())
    view.plotter.create_quality_overview_dashboard.assert_not_called()
    assert "caption:No overview charts selected." in streamlit_stub.events
