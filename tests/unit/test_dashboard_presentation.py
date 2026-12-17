"""Presentation checks with fictional rows and placeholder charts."""

from unittest.mock import Mock

import pandas as pd
import pytest

from tests.support.dashboard import bare_dashboard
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
    view = bare_dashboard()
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
    assert view.detail_panels(data, {"id"}) == ({}, {})
    streamlit_stub.session_state["data_preview_visible_columns"] = [
        "id",
        "note",
        "number",
        "hidden",
    ]
    side, groups = view.detail_panels(data, {"id"})
    assert not side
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


# Exercise real chart objects using only fictional inventory rows.
def test_configured_figures(streamlit_stub):
    view = bare_dashboard()
    view.config.app.dashboard = DashboardConfig(
        overview={
            "figures": {
                "status": {"kind": "summary", "column": "state"},
                "by_site": {"kind": "stacked", "column": "state", "group_by": "site"},
                "size": {"kind": "box", "column": "length", "group_by": "site"},
                "missing": {"kind": "box", "column": "absent"},
            },
            "charts": ["size", "missing", "status", "by_site"],
            "labels": {"by_site": "Stock by site"},
        }
    )
    view.render_plotly_chart = Mock()
    data = pd.DataFrame(
        {
            "state": ["open", "closed", "open"],
            "site": ["A", "A", "B"],
            "length": ["2", "4", "n/a"],
        }
    )
    before = data.copy()
    view.render_overview_tab(data)
    assert data.equals(before)
    box, summary, stacked = [c.args for c in view.render_plotly_chart.call_args_list]
    assert box[0].data[0].type == "box"
    assert list(box[0].data[0].y) == [2, 4]
    assert summary[1:] == ("overview_status", "Status")
    assert len(summary[0].data) == 2
    assert {v for trace in summary[0].data for v in trace.y} == {"State"}
    assert stacked[1:] == ("overview_by_site", "Stock by site")
    assert stacked[0].layout.barmode == "stack"
    assert {v for trace in stacked[0].data for v in trace.y} == {"A", "B"}
    assert [n for n, _ in streamlit_stub.columns_calls] == [2, 1]


# Keep configured detail groups independent of a narrow table preset.
def test_configured_detail_panels(streamlit_stub):
    view = bare_dashboard()
    view.config.app.dashboard = DashboardConfig(
        sample_details={
            "side_panel": {"Location": ["site", "shelf", "unknown"]},
            "additional_groups": {
                "Notes": ["note", "private"],
                "Unavailable": ["missing"],
            },
        }
    )
    view.get_columns_by_section = Mock(
        return_value={
            "Inventory": [
                {"column": name, "field_name": name, "hidden": name == "private"}
                for name in ("item", "site", "shelf", "note", "private")
            ]
        }
    )
    data = pd.DataFrame(
        [
            {
                "item": "Box",
                "site": "A",
                "shelf": 3,
                "note": "<demo>",
                "private": "secret",
            }
        ]
    )
    streamlit_stub.session_state["data_preview_visible_columns"] = ["item"]
    side, extra = view.detail_panels(data, {"item"})
    assert [f["column"] for f in side["Location"]] == ["site", "shelf"]
    assert list(extra) == ["Notes"]
    view.get_sample_quality_metric_entries = Mock(return_value=[])
    view.render_single_sample_details(
        data, data.iloc[0], "item", None, None, None, None, side
    )
    view.render_extra_fields(data.iloc[0], extra)
    assert streamlit_stub.columns_calls[0][0] == 3
    assert "subheader:Location" in streamlit_stub.events
    assert "expander" in streamlit_stub.events
    text = "".join(streamlit_stub.html_calls)
    assert "&lt;demo&gt;" in text and "secret" not in text


# Missing or hidden fields should not leave a blank panel or expose table data.
def test_unavailable_panels_and_charts(streamlit_stub):
    view = bare_dashboard()
    view.config.app.dashboard = DashboardConfig(
        sample_details={
            "side_panel": {"Unavailable": ["private"]},
            "additional_groups": {},
        },
        overview={
            "charts": ["internal"],
            "figures": {"internal": {"kind": "summary", "column": "private"}},
        },
    )
    view.get_columns_by_section = Mock(
        return_value={
            "Inventory": [
                {"column": "private", "field_name": "Private", "hidden": True}
            ]
        }
    )
    data = pd.DataFrame({"private": ["secret"]})
    assert view.detail_panels(data, set()) == ({}, {})
    view.render_overview_tab(data)
    assert not streamlit_stub.columns_calls
    assert (
        "caption:No selected charts are available for this view."
        in streamlit_stub.events
    )


# Validate reusable presentation options before starting a dashboard.
@pytest.mark.parametrize(
    "settings",
    [
        {"overview": {"figures": {"metric_box": {"kind": "box", "column": "a"}}}},
        {"overview": {"figures": {"custom": {"kind": "stacked", "column": "a"}}}},
        {
            "sample_details": {
                "side_panel": {"Info": ["x"]},
                "additional_groups": {"Extra": ["x"]},
            }
        },
        {"sample_details": {"side_panel": {"Empty": []}}},
    ],
)
def test_invalid_table_views(settings):
    with pytest.raises(ValueError):
        DashboardConfig.model_validate(settings)


# Confirm the documented layout renders in Streamlit without a running service.
def test_readme_dashboard_layout():
    from pathlib import Path

    import yaml
    from streamlit.testing.v1 import AppTest

    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text()
    example = (
        readme.split("### Overview and detail layout", 1)[1]
        .split("```yaml", 1)[1]
        .split("```", 1)[0]
    )
    settings = yaml.safe_load(example)["app"]["dashboard"]
    app = AppTest.from_string("""
import pandas as pd
import streamlit as st
from tests.support.dashboard import bare_dashboard
from uQCme.core.config import DashboardConfig
from unittest.mock import Mock

view = bare_dashboard()
view.config.app.dashboard = DashboardConfig.model_validate(st.session_state["settings"])
data = pd.DataFrame([{"item":"Box","state":"open","site":"A","shelf":3,"length":4,"width":2,"note":"blue"}])
view.render_overview_tab(data)
side, extra = view.detail_panels(data, {"item"})
view.get_sample_quality_metric_entries = Mock(return_value=[])
view.render_single_sample_details(data,data.iloc[0],"item",None,None,None,None,side)
view.render_extra_fields(data.iloc[0],extra)
""")
    app.session_state["settings"] = settings
    app.run(timeout=12)
    assert not app.exception
    assert len(app.get("plotly_chart")) == 3
    assert [h.value for h in app.subheader[:3]] == [
        "Stock status",
        "Status by site",
        "Package length",
    ]
    assert "Location" in [h.value for h in app.subheader]
    assert app.expander[0].label == "Additional Results"


# "all" should extend both original groups without removing built-in figures.
def test_all_includes_configured_charts(streamlit_stub, monkeypatch):
    view = bare_dashboard()
    view.config.app.dashboard = DashboardConfig(
        overview={
            "charts": "all",
            "figures": {
                "state_summary": {"kind": "summary", "column": "state"},
                "lengths": {"kind": "box", "column": "length"},
            },
        }
    )
    view.get_quality_metric_catalog = Mock(return_value=[])
    view.plotter = Mock()
    view.plotter.create_quality_overview_dashboard.return_value = {
        "outcome_pie": "first",
        "metric_box": "second",
    }
    view.render_plotly_chart = Mock()
    monkeypatch.setattr(streamlit_stub, "divider", Mock(), raising=False)
    view.render_overview_tab(
        pd.DataFrame({"state": ["open", "closed"], "length": [1, 2]})
    )
    assert [call.args[1] for call in view.render_plotly_chart.call_args_list] == [
        "overview_outcome_pie",
        "overview_state_summary",
        "overview_metric_box",
        "overview_lengths",
    ]
