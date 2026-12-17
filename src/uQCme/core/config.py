import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .exceptions import ConfigError

HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")


# Reject an empty or blank path string before it is coerced to Path, where
# pathlib would silently read it as ".". An absent value is expressed by
# omitting the key, never by an empty string.
def reject_empty_path(value: object) -> object:
    if isinstance(value, str) and value.strip() == "":
        raise ValueError("path must not be empty; omit the key instead")
    return value


NonEmptyPath = Annotated[Path, BeforeValidator(reject_empty_path)]


# The `data` section of a QC or app input, exactly as written in YAML.
# It is unvalidated: any combination of fields may be set. A present key,
# including an empty string, counts as configured; only an omitted key (or
# YAML null) means absent. Convert it with `to_data_source` before use.
class RawDataInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str | None = None
    api_call: str | None = None
    api_query_params: list[str] | dict[str, str] | None = None
    api_bearer_token: str | None = None
    api_bearer_token_env: str | None = None
    api_headers: dict[str, str] | None = None

    # True when the config names any data source, valid or not.
    def has_source(self) -> bool:
        return self.file is not None or self.api_call is not None


# Run data read from a local tab-separated file.
@dataclass(frozen=True)
class TSVDataSource:
    path: Path


# Run data fetched as JSON from an HTTP API.
@dataclass(frozen=True)
class APIDataSource:
    # Base request URL, possibly with its own query string.
    url: str
    # Dashboard URL query parameters to forward to the API, as a mapping
    # from the dashboard parameter name to the API parameter name.
    forwarded_query_params: dict[str, str] = field(default_factory=dict)
    # Resolved token for the `Authorization: Bearer` header, if any. Kept out
    # of the repr so logging or printing a source cannot leak it.
    bearer_token: str | None = field(default=None, repr=False)
    # Extra request headers. A legacy `X-Project-Id` header is sent as the
    # `project_id` query parameter instead; see the loader.
    headers: dict[str, str] = field(default_factory=dict)


# A validated data source: exactly one of a file or an API.
DataSource = TSVDataSource | APIDataSource

API_ONLY_FIELDS = (
    "api_query_params",
    "api_bearer_token",
    "api_bearer_token_env",
    "api_headers",
)


# Resolve a bearer token given either literally or by environment variable
# name. At most one may be set; an empty token is rejected rather than
# silently sending unauthenticated requests.
def resolve_bearer_token(
    token: str | None, token_env: str | None, owner: str = "API"
) -> str | None:
    if token is not None and token_env is not None:
        raise ConfigError(
            f"{owner} config cannot set both 'api_bearer_token' and "
            "'api_bearer_token_env'; remove one of them"
        )
    if token is not None:
        if token == "":
            raise ConfigError(
                f"{owner} config sets an empty 'api_bearer_token'; omit the key "
                "to send no bearer token"
            )
        return token
    if token_env is not None:
        value = os.environ.get(token_env)
        if value is None or value == "":
            raise ConfigError(
                f"Environment variable '{token_env}' is not set, but it is "
                "required for API bearer token authentication."
            )
        return value
    return None


# Validate a raw data section and convert it to the source it describes.
def to_data_source(raw: RawDataInput) -> DataSource:
    if raw.file is not None and raw.api_call is not None:
        raise ConfigError(
            "Data input cannot set both 'file' and 'api_call'; remove one "
            "of them (an empty string still counts as set)"
        )
    if raw.file is not None:
        present = [name for name in API_ONLY_FIELDS if getattr(raw, name) is not None]
        if present:
            raise ConfigError(
                "File data input cannot include API-only fields: " + ", ".join(present)
            )
        if raw.file.strip() == "":
            raise ConfigError(
                "Data input 'file' must not be empty; omit the key instead"
            )
        return TSVDataSource(path=Path(raw.file))
    if raw.api_call is None:
        raise ConfigError("Data input must set either 'file' or 'api_call'")

    query_params = raw.api_query_params
    if query_params is None:
        forwarded = {}
    elif isinstance(query_params, list):
        forwarded = {name: name for name in query_params}
    else:
        forwarded = dict(query_params)

    return APIDataSource(
        url=raw.api_call,
        forwarded_query_params=forwarded,
        bearer_token=resolve_bearer_token(
            raw.api_bearer_token, raw.api_bearer_token_env, owner="Data input"
        ),
        headers={} if raw.api_headers is None else dict(raw.api_headers),
    )


# Apply a command-line data override on top of the configured data section.
# A file override replaces the section. An API override keeps configured API
# settings (headers, forwarded parameters, credentials) that it does not
# itself replace; giving one kind of bearer token drops the other kind.
def override_data_input(base: RawDataInput, override: RawDataInput) -> RawDataInput:
    if override.file is not None:
        return override
    merged = base.model_dump()
    merged["file"] = None
    if override.api_bearer_token is not None:
        merged["api_bearer_token_env"] = None
    if override.api_bearer_token_env is not None:
        merged["api_bearer_token"] = None
    merged.update(override.model_dump(exclude_none=True))
    return RawDataInput(**merged)


# Input files for a QC processing run.
class QCInput(BaseModel):
    data: RawDataInput
    mapping: NonEmptyPath
    qc_rules: NonEmptyPath
    qc_tests: NonEmptyPath


# Output files for a QC processing run.
class QCOutput(BaseModel):
    results: NonEmptyPath = Path("qc_results.tsv")
    warnings: NonEmptyPath = Path("qc_warnings.tsv")


class QCConfig(BaseModel):
    input: QCInput
    output: QCOutput


class AppServer(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8501


# Only interactive dashboards can opt into browsing a recent batch catalogue.
class DashboardDataInput(RawDataInput):
    api_batches_call: str | None = None


class AppInput(BaseModel):
    data: DashboardDataInput | RawDataInput
    mapping: NonEmptyPath
    qc_rules: NonEmptyPath
    qc_tests: NonEmptyPath
    warnings: NonEmptyPath | None = None


class SampleApiAction(BaseModel):
    label: str
    api_call: str
    value_field: str
    method: str = "POST"
    api_bearer_token: str | None = None
    api_bearer_token_env: str | None = None
    payload_field: str | None = None
    timeout_seconds: int = 30
    send_as_list: bool = True
    include_sample_ids: bool = False
    sample_ids_field: str = "sample_ids"
    headers: dict[str, str] | None = None

    @field_validator("method", mode="before")
    @classmethod
    def normalize_method(cls, value):
        method = str(value or "POST").upper()
        allowed_methods = {"GET", "POST", "PUT", "PATCH", "DELETE"}
        if method not in allowed_methods:
            raise ValueError(
                f"Unsupported method '{method}'. "
                f"Allowed methods: {sorted(allowed_methods)}"
            )
        return method


class ReportModeConfig(BaseModel):
    enabled: bool = False
    default_visible_sections: dict[str, bool] = Field(default_factory=dict)
    default_filters: dict[str, Any] = Field(default_factory=dict)


class ColumnPresetConfig(BaseModel):
    default: str = "Standard"
    presets: dict[str, Any] = Field(default_factory=dict)


# Ordered groups contain existing table columns, addressed by source name.
class SampleDetailsConfig(BaseModel):
    index_columns: list[str] | None = None
    side_panel: dict[str, list[str]] = Field(default_factory=dict)
    additional_groups: dict[str, list[str]] | None = None

    # A configured column belongs in a single extra panel.
    @model_validator(mode="after")
    def validate_groups(self):
        seen = set()
        for groups in (self.side_panel, self.additional_groups or {}):
            for heading, columns in groups.items():
                if not heading.strip() or not columns:
                    raise ValueError("Detail groups require a heading and columns")
                for name in columns:
                    if not name.strip() or name in seen:
                        raise ValueError("Detail columns must be nonblank and unique")
                    seen.add(name)
        return self


# Figure keys are stable across changes to dashboard headings.
SUMMARY_LABELS = {
    "outcome_pie": "QC Outcomes Distribution",
    "species_bar": "Species Distribution",
    "failed_rules": "Most Common Failed Rules",
}
DISTRIBUTION_LABELS = {
    "metric_dist": "Quality Metrics Distribution",
    "metric_box": "Box Plot",
    "correlation": "Metrics Correlation",
}
OVERVIEW_LABELS = SUMMARY_LABELS | DISTRIBUTION_LABELS


# Optional display-only charts use columns already available to the table.
class TableChartConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["summary", "stacked", "box"]
    column: str = Field(min_length=1)
    group_by: str | None = Field(default=None, min_length=1)

    # A stacked comparison needs a second categorical axis.
    @model_validator(mode="after")
    def validate_grouping(self):
        if self.kind == "stacked" and self.group_by is None:
            raise ValueError("Stacked charts require group_by")
        if self.kind == "summary" and self.group_by is not None:
            raise ValueError("Use a stacked chart for grouped summaries")
        if self.column == self.group_by:
            raise ValueError("Use distinct chart and grouping columns")
        return self


# Built-in and configured charts share the same ordering and heading controls.
class OverviewConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    charts: Literal["all"] | list[str] = "all"
    labels: dict[str, str] = Field(default_factory=dict)
    figures: dict[str, TableChartConfig] = Field(default_factory=dict)

    # Reject typos and repeated widget keys before rendering.
    @model_validator(mode="after")
    def validate_chart_options(self):
        for key in self.figures:
            if key in OVERVIEW_LABELS or not re.fullmatch(
                r"[a-zA-Z][a-zA-Z0-9_-]*", key
            ):
                raise ValueError(f"Invalid or reserved overview chart ID: {key}")
        selected = [] if self.charts == "all" else self.charts
        unknown = (
            (set(selected) | set(self.labels))
            - OVERVIEW_LABELS.keys()
            - self.figures.keys()
        )
        if unknown:
            raise ValueError(f"Unknown overview chart IDs: {sorted(unknown)}")
        if len(set(selected)) != len(selected):
            raise ValueError("Overview chart IDs must be unique")
        if any(not label.strip() for label in self.labels.values()):
            raise ValueError("Overview labels must not be blank")
        return self


class DashboardConfig(BaseModel):
    overview: OverviewConfig = Field(default_factory=OverviewConfig)
    categorical_filter_threshold: int = 20
    max_displayed_rules: int = 10
    table_height: int = Field(default=3600, ge=200)
    column_presets: ColumnPresetConfig = Field(default_factory=ColumnPresetConfig)
    sample_details: SampleDetailsConfig = Field(default_factory=SampleDetailsConfig)
    debug_api: bool = False
    debug_diagnostics: bool = False
    report_mode: ReportModeConfig = Field(default_factory=ReportModeConfig)
    sample_api_actions: list[SampleApiAction] = Field(default_factory=list)

    @field_validator("column_presets", "sample_details", "overview", mode="before")
    @classmethod
    def optional_dashboard_defaults(cls, value):
        return {} if value is None else value


# Validate configuration-driven colors used by dashboard UI surfaces.
class UIStylingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unsupported_species_color_light: str = "#1D4ED8"
    unsupported_species_color_dark: str = "#60A5FA"
    missing_species_color: str = "#808080"
    missing_species_opacity: float = Field(default=0.15, ge=0, le=1)

    @field_validator(
        "unsupported_species_color_light",
        "unsupported_species_color_dark",
        "missing_species_color",
    )
    @classmethod
    def validate_species_color(cls, value):
        return cls.validate_hex_color(value)

    # Validate the color format shared by the species support cues.
    @staticmethod
    def validate_hex_color(value):
        if not isinstance(value, str) or HEX_COLOR_PATTERN.fullmatch(value) is None:
            raise ValueError("species colors must use six-digit hex format (#RRGGBB)")
        return value


class AppConfig(BaseModel):
    server: AppServer = Field(default_factory=AppServer)
    input: AppInput
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    ui_styling: UIStylingConfig = Field(default_factory=UIStylingConfig)
    priority_colors: dict[int | str, Any] | None = None

    @field_validator("ui_styling", mode="before")
    @classmethod
    def default_ui_styling(cls, value):
        if value is None:
            return {}
        return value


class LogConfig(BaseModel):
    file: NonEmptyPath = Path("uqcme.log")


class UQCMeConfig(BaseModel):
    title: str = "uQCme - Microbial QC Reporter"
    version: str = "0.9.4"
    qc: QCConfig | None = None
    app: AppConfig | None = None
    log: LogConfig = Field(default_factory=LogConfig)
    outcome_priorities: dict[str, int] | None = None

    @field_validator("qc", "app", mode="before")
    @classmethod
    def ensure_dict(cls, v):
        if v is None:
            return {}
        return v
