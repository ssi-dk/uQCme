"""Typed form of the mapping file (mapping.yaml)."""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, ValidationError

from .exceptions import ConfigError

logger = logging.getLogger(__name__)

# Report roles whose QC mapping names a column that loading renames into place.
STANDARD_COLUMNS = ("sample_name", "species")


# Base for the YAML boundary models: unknown keys are rejected so typos fail
# loudly. A key set to YAML null counts as absent.
class RawModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RawFieldData(RawModel):
    # Column name in the run data.
    mapping: StrictStr | None = None
    unique: StrictBool | None = None


class RawFieldQC(RawModel):
    # Name or names QC rules use for this field.
    mapping: StrictStr | list[StrictStr] | None = None
    description: StrictStr | None = None
    # Legacy keys without effect; see `LEGACY_KEYS`.
    software: Any = None
    assembly_type: Any = None


class RawFieldReport(RawModel):
    id: StrictBool | None = None
    filter: StrictBool | None = None
    species: StrictBool | None = None
    unique: StrictBool | None = None
    hidden: StrictBool | None = None
    quality_metric: StrictBool | None = None
    label: StrictStr | None = None
    description: StrictStr | None = None
    # Legacy keys without effect; see `LEGACY_KEYS`.
    priority_coloring: Any = None
    outcome: Any = None
    action: Any = None


class RawField(RawModel):
    data: RawFieldData | None = None
    QC: RawFieldQC | None = None
    report: RawFieldReport | None = None
    hidden: StrictBool | None = None


class RawQCOverrides(RawModel):
    # Software whose QC rules apply; rules naming other software are skipped.
    software: StrictStr | list[StrictStr] | None = None
    # Assembly type for samples without an `assembly_type` column value.
    assembly_type: StrictStr | None = None


# A mapping.yaml file as written. Validate it with `to_mapping_config`.
# Section entries that are booleans (such as `unmapped: true`) are a legacy
# form without effect.
class RawMapping(RawModel):
    Sections: dict[StrictStr, dict[StrictStr, RawField | StrictBool] | None] | None = (
        None
    )
    SpeciesAliases: dict[StrictStr, list[StrictStr]] | None = None
    QC_overrides: RawQCOverrides | None = None
    # Legacy keys without effect; see `LEGACY_KEYS`.
    qc_rules_file: Any = None
    qc_judgement_file: Any = None
    FilteringSections: Any = None


# Keys older mapping files carry that have never affected uQCme. They are
# accepted so those files keep loading, and reported so they can be removed.
LEGACY_KEYS = {
    RawMapping: ("qc_rules_file", "qc_judgement_file", "FilteringSections"),
    RawFieldQC: ("software", "assembly_type"),
    RawFieldReport: ("priority_coloring", "outcome", "action"),
}


# One field of a mapping section, validated.
@dataclass(frozen=True)
class MappedField:
    section: str
    # The field's key in its section, used as its display name.
    name: str
    # Column holding the value in the run data, if any.
    data_column: str | None = None
    # Names QC rules use for the field.
    qc_fields: tuple[str, ...] = ()
    unique: bool = False
    hidden: bool = False
    is_id: bool = False
    is_species: bool = False
    filter: bool = False
    # Explicit plot-metric choice: True includes, False excludes, None infers.
    quality_metric: bool | None = None
    label: str | None = None
    description: str | None = None


# Which QC rules apply to a sample, from `QC_overrides`.
@dataclass(frozen=True)
class QCOverrides:
    # Allowed rule software, compared case-insensitively; None allows all.
    software: tuple[str, ...] | None = None
    assembly_type: str = "short"


# A validated mapping file. Fields keep their file order.
@dataclass(frozen=True)
class MappingConfig:
    sections: tuple[str, ...] = ()
    fields: tuple[MappedField, ...] = ()
    species_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    qc_overrides: QCOverrides = field(default_factory=QCOverrides)
    # Paths of legacy keys present in the file, such as "Sections.Other.unmapped".
    legacy_keys: tuple[str, ...] = ()

    def section_fields(self, section: str) -> tuple[MappedField, ...]:
        return tuple(f for f in self.fields if f.section == section)

    # Fields that name a run data column.
    def data_fields(self) -> tuple[MappedField, ...]:
        return tuple(f for f in self.fields if f.data_column is not None)

    @property
    def id_field(self) -> MappedField | None:
        return next((f for f in self.fields if f.is_id), None)

    # Column identifying a sample: the id field's first QC name, else its
    # data column.
    @property
    def id_column(self) -> str | None:
        id_field = self.id_field
        if id_field is None:
            return None
        if id_field.qc_fields:
            return id_field.qc_fields[0]
        return id_field.data_column

    # Run data column holding the provided species. Legacy data uses `species`.
    @property
    def species_column(self) -> str:
        for f in self.fields:
            if f.is_species and f.data_column is not None:
                return f.data_column
        return "species"

    # Data columns marked unique, without repeats.
    def unique_columns(self) -> list[str]:
        columns = [
            f.data_column for f in self.fields if f.unique and f.data_column is not None
        ]
        return list(dict.fromkeys(columns))

    # Map each QC field name to the data column holding it.
    def qc_field_columns(self) -> dict[str, str]:
        return {
            qc_field: f.data_column
            for f in self.fields
            if f.data_column is not None
            for qc_field in f.qc_fields
        }

    # Renames applied to loaded run data: source column to the standard column
    # (see STANDARD_COLUMNS) its QC mapping names. Later fields win.
    def standard_column_renames(self) -> dict[str, str]:
        renames = {}
        for f in self.fields:
            target = next((q for q in f.qc_fields if q in STANDARD_COLUMNS), None)
            if target is not None and f.data_column is not None:
                renames[f.data_column] = target
        return renames


EMPTY_MAPPING = MappingConfig()


def legacy_paths(model: BaseModel, prefix: str) -> list[str]:
    return [
        f"{prefix}{key}"
        for key in LEGACY_KEYS.get(type(model), ())
        if getattr(model, key) is not None
    ]


def to_field(section: str, name: str, raw: RawField) -> tuple[MappedField, list[str]]:
    where = f"Sections.{section}.{name}"
    data = raw.data or RawFieldData()
    qc = raw.QC or RawFieldQC()
    report = raw.report or RawFieldReport()
    legacy = legacy_paths(qc, f"{where}.QC.") + legacy_paths(report, f"{where}.report.")

    if data.mapping is not None and not data.mapping.strip():
        raise ConfigError(f"{where}: data.mapping must not be empty")
    if qc.mapping is None:
        qc_fields = ()
    elif isinstance(qc.mapping, str):
        qc_fields = (qc.mapping,)
    else:
        qc_fields = tuple(qc.mapping)
    if any(not q.strip() for q in qc_fields):
        raise ConfigError(f"{where}: QC.mapping names must not be empty")
    if report.species is True and data.mapping is None:
        raise ConfigError(f"{where}: a report.species field needs data.mapping")
    if report.id is True and data.mapping is None and not qc_fields:
        raise ConfigError(f"{where}: a report.id field needs data.mapping")

    description = report.description
    if description is None:
        description = qc.description
    mapped = MappedField(
        section=section,
        name=name,
        data_column=data.mapping,
        qc_fields=qc_fields,
        unique=data.unique is True or report.unique is True,
        hidden=raw.hidden is True or report.hidden is True,
        is_id=report.id is True,
        is_species=report.species is True,
        filter=report.filter is True,
        quality_metric=report.quality_metric,
        label=report.label,
        description=description,
    )
    return mapped, legacy


# At most one field may carry each report role, and each QC field name must
# come from a single data column.
def check_unambiguous(fields: list[MappedField]) -> None:
    for role, flag in (("report.id", "is_id"), ("report.species", "is_species")):
        names = [f"{f.section}.{f.name}" for f in fields if getattr(f, flag)]
        if len(names) > 1:
            raise ConfigError(
                f"Only one mapping field may set {role}; found " + ", ".join(names)
            )
    sources: dict[str, str] = {}
    for f in fields:
        if f.data_column is None:
            continue
        for qc_field in f.qc_fields:
            previous = sources.setdefault(qc_field, f.data_column)
            if previous != f.data_column:
                raise ConfigError(
                    f"QC field '{qc_field}' is mapped from both data columns "
                    f"'{previous}' and '{f.data_column}'"
                )


# Validate a raw mapping file into a MappingConfig.
def to_mapping_config(raw: RawMapping) -> MappingConfig:
    legacy = legacy_paths(raw, "")
    sections: list[str] = []
    fields: list[MappedField] = []
    for section, entries in (raw.Sections or {}).items():
        sections.append(section)
        for name, entry in (entries or {}).items():
            if isinstance(entry, bool):
                legacy.append(f"Sections.{section}.{name}")
                continue
            mapped, field_legacy = to_field(section, name, entry)
            fields.append(mapped)
            legacy.extend(field_legacy)
    check_unambiguous(fields)

    overrides = raw.QC_overrides or RawQCOverrides()
    if isinstance(overrides.software, str):
        software = (overrides.software,)
    elif overrides.software is None:
        software = None
    else:
        software = tuple(overrides.software)

    return MappingConfig(
        sections=tuple(sections),
        fields=tuple(fields),
        species_aliases={
            canonical: tuple(aliases)
            for canonical, aliases in (raw.SpeciesAliases or {}).items()
        },
        qc_overrides=QCOverrides(
            software=software,
            assembly_type=(
                "short" if overrides.assembly_type is None else overrides.assembly_type
            ),
        ),
        legacy_keys=tuple(legacy),
    )


# Validate mapping content already parsed from YAML. Raises ConfigError.
def parse_mapping(content: Any, source: str = "mapping") -> MappingConfig:
    if content is None:
        content = {}
    try:
        raw = RawMapping.model_validate(content)
    except ValidationError as error:
        raise ConfigError(f"Invalid {source}: {error}") from error
    try:
        return to_mapping_config(raw)
    except ConfigError as error:
        raise ConfigError(f"Invalid {source}: {error}") from error


# Load and validate a mapping file, logging any legacy keys it contains.
def load_mapping(path: Path) -> MappingConfig:
    try:
        content = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ConfigError(f"Cannot read mapping file {path}: {error}") from error
    mapping = parse_mapping(content, source=f"mapping file {path}")
    if mapping.legacy_keys:
        logger.warning(
            "Mapping file %s has keys without effect, which can be removed: %s",
            path,
            ", ".join(mapping.legacy_keys),
        )
    return mapping
