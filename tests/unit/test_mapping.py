import logging
from pathlib import Path

import pytest

from uQCme.core.exceptions import ConfigError
from uQCme.core.mapping import (
    MappedField,
    QCOverrides,
    load_mapping,
    parse_mapping,
)

ROOT = Path(__file__).parents[2]
BUNDLED_MAPPINGS = [
    ROOT / "src/uQCme/defaults/mapping.yaml",
    ROOT / "input/example/mapping.yaml",
    ROOT / "tests/data/mapping.yaml",
]


# Build a mapping with one section from field definitions.
def _section(**fields):
    return {"Sections": {"Basic": fields}}


def test_fields_keep_file_order_and_normalize_values():
    mapping = parse_mapping(
        {
            "Sections": {
                "Basic": {
                    "Sample": {
                        "data": {"mapping": "isolate_id", "unique": True},
                        "report": {"id": True, "label": "Isolate"},
                    },
                    "Species": {
                        "data": {"mapping": "organism"},
                        "QC": {"mapping": "species", "description": "From QC"},
                        "report": {"species": True, "filter": True},
                    },
                },
                "Metrics": {
                    "Depth": {
                        "data": {"mapping": "depth"},
                        "QC": {"mapping": ["Depth", "Coverage"]},
                        "hidden": True,
                    },
                    "QC only": {"QC": {"mapping": "Unmapped"}},
                },
            }
        }
    )

    assert mapping.sections == ("Basic", "Metrics")
    assert [f.name for f in mapping.fields] == ["Sample", "Species", "Depth", "QC only"]
    assert mapping.fields[0] == MappedField(
        section="Basic",
        name="Sample",
        data_column="isolate_id",
        unique=True,
        is_id=True,
        label="Isolate",
    )
    assert mapping.fields[1].description == "From QC"
    assert mapping.fields[2].qc_fields == ("Depth", "Coverage")
    assert mapping.fields[2].hidden
    assert [f.name for f in mapping.data_fields()] == ["Sample", "Species", "Depth"]
    assert mapping.id_column == "isolate_id"
    assert mapping.species_column == "organism"
    assert mapping.unique_columns() == ["isolate_id"]
    assert mapping.qc_field_columns() == {
        "species": "organism",
        "Depth": "depth",
        "Coverage": "depth",
    }
    assert mapping.standard_column_renames() == {"organism": "species"}


def test_empty_and_null_sections_use_defaults():
    for content in (None, {}, {"Sections": None}, {"Sections": {"Other": None}}):
        mapping = parse_mapping(content)
        assert mapping.fields == ()
        assert mapping.id_column is None
        assert mapping.species_column == "species"
        assert mapping.qc_overrides == QCOverrides()


def test_report_description_wins_over_qc_description():
    mapping = parse_mapping(
        _section(
            Depth={
                "data": {"mapping": "depth"},
                "QC": {"description": "qc"},
                "report": {"description": "report"},
            }
        )
    )
    assert mapping.fields[0].description == "report"


@pytest.mark.parametrize(
    ("software", "expected"),
    [(None, None), ("quast", ("quast",)), (["quast", "fastp"], ("quast", "fastp"))],
)
def test_qc_overrides(software, expected):
    overrides = {} if software is None else {"software": software}
    mapping = parse_mapping({"QC_overrides": {**overrides, "assembly_type": "long"}})
    assert mapping.qc_overrides == QCOverrides(software=expected, assembly_type="long")


# Typos and wrong types fail when the file is loaded, not later in the UI.
@pytest.mark.parametrize(
    "content",
    [
        {"Sectons": {}},
        _section(Depth={"data": {"maping": "depth"}}),
        _section(Depth={"data": {"mapping": "depth"}, "report": {"fliter": True}}),
        _section(Depth={"data": {"mapping": "depth"}, "report": {"filter": "yes"}}),
        _section(Depth={"data": {"mapping": 3}}),
        {"SpeciesAliases": {"Species A": "A"}},
        {"QC_overrides": {"softwares": ["quast"]}},
    ],
)
def test_unknown_keys_and_wrong_types_are_rejected(content):
    with pytest.raises(ConfigError, match="Invalid mapping"):
        parse_mapping(content)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (_section(Depth={"data": {"mapping": " "}}), "data.mapping must not be empty"),
        (_section(Depth={"QC": {"mapping": [""]}}), "QC.mapping names"),
        (_section(Species={"report": {"species": True}}), "needs data.mapping"),
        (_section(Sample={"report": {"id": True}}), "needs data.mapping"),
        (
            _section(
                A={"data": {"mapping": "a"}, "report": {"id": True}},
                B={"data": {"mapping": "b"}, "report": {"id": True}},
            ),
            "Only one mapping field may set report.id; found Basic.A, Basic.B",
        ),
        (
            _section(
                A={"data": {"mapping": "a"}, "report": {"species": True}},
                B={"data": {"mapping": "b"}, "report": {"species": True}},
            ),
            "report.species",
        ),
        (
            _section(
                A={"data": {"mapping": "a"}, "QC": {"mapping": "Depth"}},
                B={"data": {"mapping": "b"}, "QC": {"mapping": ["Depth"]}},
            ),
            "'Depth' is mapped from both data columns 'a' and 'b'",
        ),
    ],
)
def test_ambiguous_or_empty_definitions_are_rejected(content, message):
    with pytest.raises(ConfigError, match=message):
        parse_mapping(content)


# The same data column may appear in several sections.
def test_a_data_column_may_be_shown_in_several_fields():
    mapping = parse_mapping(
        {
            "Sections": {
                "Basic": {"Species": {"data": {"mapping": "species"}}},
                "Species": {"Provided": {"data": {"mapping": "species"}}},
            }
        }
    )
    assert len(mapping.fields) == 2


# Keys that never had an effect still load, and are listed for removal.
def test_legacy_keys_are_accepted_and_reported():
    mapping = parse_mapping(
        {
            "qc_rules_file": "./input/QC_rules.csv",
            "qc_judgement_file": "./input/qc_judgment.tsv",
            "FilteringSections": {"Basic": True},
            "Sections": {
                "Basic": {
                    "QC outcome": {
                        "data": {"mapping": "qc_outcome"},
                        "report": {
                            "priority_coloring": True,
                            "outcome": True,
                            "action": False,
                        },
                    },
                    "Genome size": {
                        "data": {"mapping": "genome_size"},
                        "QC": {"software": "checkm", "assembly_type": "short"},
                    },
                },
                "Other": {"unmapped": True},
            },
        }
    )

    assert [f.name for f in mapping.fields] == ["QC outcome", "Genome size"]
    assert mapping.legacy_keys == (
        "qc_rules_file",
        "qc_judgement_file",
        "FilteringSections",
        "Sections.Basic.QC outcome.report.priority_coloring",
        "Sections.Basic.QC outcome.report.outcome",
        "Sections.Basic.QC outcome.report.action",
        "Sections.Basic.Genome size.QC.software",
        "Sections.Basic.Genome size.QC.assembly_type",
        "Sections.Other.unmapped",
    )


def test_load_mapping_warns_once_about_legacy_keys(tmp_path, caplog):
    path = tmp_path / "mapping.yaml"
    path.write_text("qc_rules_file: x\nSections:\n  Other:\n    unmapped: true\n")
    with caplog.at_level(logging.WARNING, logger="uQCme.core.mapping"):
        load_mapping(path)
    assert len(caplog.records) == 1
    assert "qc_rules_file, Sections.Other.unmapped" in caplog.records[0].message


def test_load_mapping_reports_unreadable_files(tmp_path):
    with pytest.raises(ConfigError, match="Cannot read mapping file"):
        load_mapping(tmp_path / "missing.yaml")
    path = tmp_path / "broken.yaml"
    path.write_text("Sections: [unclosed")
    with pytest.raises(ConfigError, match="Cannot read mapping file"):
        load_mapping(path)


# The maintained mapping files are valid and free of legacy keys.
@pytest.mark.parametrize("path", BUNDLED_MAPPINGS, ids=lambda p: p.parent.name)
def test_bundled_mappings_load_cleanly(path):
    mapping = load_mapping(path)
    assert mapping.id_column == "sample_name"
    assert mapping.legacy_keys == ()
