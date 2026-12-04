"""
Shared test fixtures and configuration for uQCme tests.

This module contains pytest fixtures that are shared across
all test modules in the uQCme test suite.
"""

from pathlib import Path

import pandas as pd
import pytest
import requests
import yaml

from tests.support.processing import make_processor


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def unexpected_request(*args, **kwargs):
        raise AssertionError("Tests must use synthetic fixtures or mock HTTP requests")

    monkeypatch.setattr(requests.sessions.Session, "request", unexpected_request)


@pytest.fixture
def processor_factory(tmp_path):
    def build(schema="legacy"):
        return make_processor(schema, tmp_path / schema)

    return build


# Return path to test data directory.
@pytest.fixture
def test_data_dir():
    return Path(__file__).parent / "data"


# Return path to test fixtures directory.
@pytest.fixture
def test_fixtures_dir():
    return Path(__file__).parent / "fixtures"


# Load test configuration file.
@pytest.fixture
def sample_config(test_fixtures_dir):
    config_path = test_fixtures_dir / "config_example.yaml"
    with open(config_path) as f:
        return yaml.safe_load(f)


# Return dictionary of test data file paths.
@pytest.fixture
def test_data_paths(test_data_dir):
    return {
        "example_run_data": test_data_dir / "example_run_data.tsv",
        "qc_rules": test_data_dir / "QC_rules.tsv",
        "qc_tests": test_data_dir / "QC_tests.tsv",
        "mapping": test_data_dir / "mapping.yaml",
    }


# Load sample run data for testing.
@pytest.fixture
def sample_run_data(test_data_paths):
    return pd.read_csv(test_data_paths["example_run_data"], sep="\t")


# Load QC rules data for testing.
@pytest.fixture
def qc_rules_data(test_data_paths):
    return pd.read_csv(test_data_paths["qc_rules"], sep="\t")


# Load QC tests data for testing.
@pytest.fixture
def qc_tests_data(test_data_paths):
    return pd.read_csv(test_data_paths["qc_tests"], sep="\t")


# Load mapping configuration for testing.
@pytest.fixture
def mapping_config(test_data_paths):
    with open(test_data_paths["mapping"]) as f:
        return yaml.safe_load(f)
