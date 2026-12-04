"""Tests for dashboard plotting metric selection."""

from __future__ import annotations

import pandas as pd
import plotly.io as pio
import pytest

from uQCme.app.plot import (
    QCPlotter,
    build_quality_metric_catalog,
    get_available_metrics,
    get_plottable_quality_metric_columns,
    validate_metric_for_plotting,
)
from uQCme.core.config import UQCMeConfig
from uQCme.core.mapping import parse_mapping


@pytest.fixture(autouse=True)
def plotly_theme(monkeypatch):
    # Real Streamlit rendering registers its own global Plotly theme.
    monkeypatch.setattr(pio.templates, "default", "plotly")


def _plotter_with_species_styling() -> QCPlotter:
    return QCPlotter(
        UQCMeConfig(
            app={
                "input": {
                    "data": {"file": "output/qc_results.tsv"},
                    "mapping": "config/mapping.yaml",
                    "qc_rules": "config/QC_rules.tsv",
                    "qc_tests": "config/QC_tests.tsv",
                },
                "ui_styling": {
                    "unsupported_species_color_light": "#123456",
                    "unsupported_species_color_dark": "#654321",
                    "missing_species_color": "#ABCDEF",
                    "missing_species_opacity": 0.25,
                },
            }
        )
    )


def test_species_bar_chart_uses_standard_color_and_includes_missing_values():
    plotter = _plotter_with_species_styling()
    data = pd.DataFrame(
        {
            "species": [
                "Escherichia coli",
                " escherichia COLI ",
                "Salmonella enterica",
                None,
                "   ",
            ]
        }
    )

    figure = plotter.create_species_bar_chart(data)

    labels = list(figure.data[0].y)
    assert labels == [
        "Missing species",
        "Escherichia coli",
        "escherichia COLI",
        "Salmonella enterica",
    ]
    assert figure.data[0].marker.color == "#636efa"
    assert figure.layout.showlegend is False


def test_species_bar_chart_honors_top_n_and_handles_missing_column():
    plotter = _plotter_with_species_styling()
    data = pd.DataFrame({"species": ["A", "A", "B", "C"]})

    figure = plotter.create_species_bar_chart(data, top_n=2)
    empty_figure = plotter.create_species_bar_chart(pd.DataFrame({"sample": ["S1"]}))

    assert list(figure.data[0].y) == ["A", "B"]
    assert len(empty_figure.data) == 0


# API payloads may encode metric values as strings.
def test_get_available_metrics_accepts_numeric_strings_and_excludes_ids():
    data = pd.DataFrame(
        {
            "Runid": ["1001", "1002"],
            "RunID": [1001, 1002],
            "SeqSampleID": ["501", "502"],
            "sample_name": ["S1", "S2"],
            "species": ["Escherichia coli", "Listeria monocytogenes"],
            "qc_outcome": ["PASS", "FAIL"],
            "Average_Coverage": ["42.5", "87.1"],
            "fastp_Before_Filtering_Total_Reads": ["1000", "2500"],
            "notes": ["not numeric", "still not numeric"],
            "empty_metric": ["", None],
            "nested_payload": [{"value": 1}, {"value": 2}],
        }
    )
    mapping = parse_mapping(
        {
            "Sections": {
                "Basic": {
                    "Run ID": {
                        "data": {"mapping": "Runid"},
                        "report": {"id": True},
                    },
                    "Run ID Canonical": {
                        "data": {"mapping": "RunID"},
                        "report": {"quality_metric": False},
                    },
                    "SeqSample ID": {
                        "data": {"mapping": "SeqSampleID"},
                        "report": {"quality_metric": False},
                    },
                }
            }
        }
    )

    assert get_available_metrics(data, mapping) == [
        "Average_Coverage",
        "fastp_Before_Filtering_Total_Reads",
    ]


def test_validate_metric_for_plotting_requires_numeric_values():
    data = pd.DataFrame(
        {
            "RunID": ["1001"],
            "Average_Coverage": ["42.5"],
            "notes": ["not numeric"],
        }
    )

    mapping = parse_mapping(
        {
            "Sections": {
                "Basic": {
                    "Run ID": {
                        "data": {"mapping": "RunID"},
                        "report": {"id": True},
                    },
                }
            }
        }
    )

    assert validate_metric_for_plotting(data, "Average_Coverage") is True
    assert validate_metric_for_plotting(data, "RunID", mapping) is False
    assert validate_metric_for_plotting(data, "notes") is False


def test_quality_metric_catalog_uses_qc_mapping_without_section_names():
    data = pd.DataFrame(
        {
            "coverage_x": ["45.5", "30"],
            "species": ["A", "B"],
        }
    )
    mapping = parse_mapping(
        {
            "Sections": {
                "Measurements": {
                    "Coverage": {
                        "data": {"mapping": "coverage_x"},
                        "QC": {"mapping": ["Coverage", "coverage_x"]},
                    }
                }
            }
        }
    )
    qc_rules = pd.DataFrame(
        [
            {"field": "Coverage"},
            {"field": "coverage_x"},
        ]
    )

    catalog = build_quality_metric_catalog(data, mapping, qc_rules)

    assert len(catalog) == 1
    assert catalog[0].label == "Coverage"
    assert catalog[0].data_column == "coverage_x"
    assert catalog[0].rule_fields == ("Coverage", "coverage_x")
    assert catalog[0].section == "Measurements"
    assert catalog[0].plottable is True
    assert get_plottable_quality_metric_columns(catalog) == ["coverage_x"]


def test_quality_metric_catalog_honors_explicit_include_and_exclude():
    data = pd.DataFrame(
        {
            "explicit_metric": ["A", "B"],
            "excluded_metric": ["1", "2"],
        }
    )
    mapping = parse_mapping(
        {
            "Sections": {
                "Basic": {
                    "Explicit Metric": {
                        "data": {"mapping": "explicit_metric"},
                        "report": {"quality_metric": True},
                    },
                },
                "Read_QC": {
                    "Excluded Metric": {
                        "data": {"mapping": "excluded_metric"},
                        "QC": {"mapping": "ExcludedField"},
                        "report": {"quality_metric": False},
                    },
                },
            }
        }
    )
    qc_rules = pd.DataFrame(
        [
            {"field": "ExcludedField"},
        ]
    )

    catalog = build_quality_metric_catalog(data, mapping, qc_rules)

    assert [entry.label for entry in catalog] == ["Explicit Metric"]
    assert catalog[0].plottable is False
    assert catalog[0].non_plottable_reason == "non-numeric/categorical"


def test_quality_metric_catalog_reports_missing_and_empty_reasons():
    data = pd.DataFrame(
        {
            "empty_metric": [None, ""],
        }
    )
    mapping = parse_mapping(
        {
            "Sections": {
                "Read_QC": {
                    "Missing Metric": {
                        "data": {"mapping": "missing_metric"},
                        "QC": {"mapping": "MissingField"},
                    },
                    "Empty Metric": {
                        "data": {"mapping": "empty_metric"},
                        "QC": {"mapping": "EmptyField"},
                    },
                }
            }
        }
    )
    qc_rules = pd.DataFrame(
        [
            {"field": "MissingField"},
            {"field": "EmptyField"},
        ]
    )

    catalog = build_quality_metric_catalog(data, mapping, qc_rules)
    reasons = {entry.label: entry.non_plottable_reason for entry in catalog}

    assert reasons == {
        "Missing Metric": "missing column",
        "Empty Metric": "all values empty",
    }
