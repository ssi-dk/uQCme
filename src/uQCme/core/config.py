import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .exceptions import ConfigError

HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")


# The `data` section of a QC or app input, exactly as written in YAML.
# It is unvalidated: any combination of fields may be set. A present key,
# including an empty string, counts as configured; only an omitted key (or
# YAML null) means absent. Convert it with `to_data_source` before use.
class RawDataInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: Optional[str] = None
    api_call: Optional[str] = None
    api_query_params: Optional[Union[List[str], Dict[str, str]]] = None
    api_bearer_token: Optional[str] = None
    api_bearer_token_env: Optional[str] = None
    api_headers: Optional[Dict[str, str]] = None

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
    forwarded_query_params: Dict[str, str] = field(default_factory=dict)
    # Resolved token for the `Authorization: Bearer` header, if any. Kept out
    # of the repr so logging or printing a source cannot leak it.
    bearer_token: Optional[str] = field(default=None, repr=False)
    # Extra request headers. A legacy `X-Project-Id` header is sent as the
    # `project_id` query parameter instead; see the loader.
    headers: Dict[str, str] = field(default_factory=dict)


# A validated data source: exactly one of a file or an API.
DataSource = Union[TSVDataSource, APIDataSource]

_API_ONLY_FIELDS = (
    "api_query_params",
    "api_bearer_token",
    "api_bearer_token_env",
    "api_headers",
)


# Resolve a bearer token given either literally or by environment variable
# name. At most one may be set; an empty token is rejected rather than
# silently sending unauthenticated requests.
def resolve_bearer_token(
    token: Optional[str], token_env: Optional[str], owner: str = "API"
) -> Optional[str]:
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
        present = [name for name in _API_ONLY_FIELDS if getattr(raw, name) is not None]
        if present:
            raise ConfigError(
                "File data input cannot include API-only fields: " + ", ".join(present)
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
    mapping: Path
    qc_rules: Path
    qc_tests: Path


# Output files for a QC processing run.
class QCOutput(BaseModel):
    results: Path = Path("qc_results.tsv")
    warnings: Path = Path("qc_warnings.tsv")


class QCConfig(BaseModel):
    input: QCInput
    output: QCOutput


class AppServer(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8501


class AppInput(BaseModel):
    data: RawDataInput
    mapping: Path
    qc_rules: Path
    qc_tests: Path
    warnings: Optional[Path] = None


class SampleApiAction(BaseModel):
    label: str
    api_call: str
    value_field: str
    method: str = "POST"
    api_bearer_token: Optional[str] = None
    api_bearer_token_env: Optional[str] = None
    payload_field: Optional[str] = None
    timeout_seconds: int = 30
    send_as_list: bool = True
    include_sample_ids: bool = False
    sample_ids_field: str = "sample_ids"
    headers: Optional[Dict[str, str]] = None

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
    default_visible_sections: Dict[str, bool] = Field(default_factory=dict)
    default_filters: Dict[str, Any] = Field(default_factory=dict)


class ColumnPresetConfig(BaseModel):
    default: str = "Standard"
    presets: Dict[str, Any] = Field(default_factory=dict)


class SampleDetailsConfig(BaseModel):
    index_columns: Optional[List[str]] = None


class DashboardConfig(BaseModel):
    categorical_filter_threshold: int = 20
    max_displayed_rules: int = 10
    table_height: int = Field(default=3600, ge=200)
    column_presets: ColumnPresetConfig = Field(default_factory=ColumnPresetConfig)
    sample_details: SampleDetailsConfig = Field(default_factory=SampleDetailsConfig)
    debug_api: bool = False
    debug_diagnostics: bool = False
    report_mode: ReportModeConfig = Field(default_factory=ReportModeConfig)
    sample_api_actions: List[SampleApiAction] = Field(default_factory=list)

    @field_validator("column_presets", "sample_details", mode="before")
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
        return cls._validate_hex_color(value)

    # Validate the color format shared by the species support cues.
    @staticmethod
    def _validate_hex_color(value):
        if not isinstance(value, str) or HEX_COLOR_PATTERN.fullmatch(value) is None:
            raise ValueError("species colors must use six-digit hex format (#RRGGBB)")
        return value


class AppConfig(BaseModel):
    server: AppServer = Field(default_factory=AppServer)
    input: AppInput
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    ui_styling: UIStylingConfig = Field(default_factory=UIStylingConfig)
    priority_colors: Optional[Dict[Union[int, str], Any]] = None

    @field_validator("ui_styling", mode="before")
    @classmethod
    def default_ui_styling(cls, value):
        if value is None:
            return {}
        return value


class LogConfig(BaseModel):
    file: Path = Path("uqcme.log")


class UQCMeConfig(BaseModel):
    title: str = "uQCme - Microbial QC Reporter"
    version: str = "0.9.4"
    qc: Optional[QCConfig] = None
    app: Optional[AppConfig] = None
    log: LogConfig = Field(default_factory=LogConfig)
    outcome_priorities: Optional[Dict[str, int]] = None

    @field_validator("qc", "app", mode="before")
    @classmethod
    def ensure_dict(cls, v):
        if v is None:
            return {}
        return v
