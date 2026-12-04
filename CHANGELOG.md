# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Breaking Changes

- `qc.input.data` and `app.input.data` must use the structured form; a scalar
  file path is rejected. Use `data: {file: "run_data.tsv"}` instead of
  `data: "run_data.tsv"`. The `data` section is required (`data: {}` names no
  source).
- A present key counts as set, even when its value is `""`. Placeholder
  configs such as `file: ""` next to `api_call`, or `api_bearer_token_env: ""`
  next to `api_bearer_token`, now fail with an error naming the conflicting
  keys. Omit unused keys instead.
- Unknown keys under `data` are rejected. API-only keys (`api_query_params`,
  `api_bearer_token`, `api_bearer_token_env`, `api_headers`) are rejected
  alongside `file`.
- `api_bearer_token` and `api_bearer_token_env` are mutually exclusive, for
  data input and for `sample_api_actions`. An empty `api_bearer_token` is
  rejected; omit it to send no token.
- API data loading no longer retries without TLS certificate verification
  when verification fails; it reports the failure instead. Trust a private CA
  with the `REQUESTS_CA_BUNDLE` environment variable.
- `mapping.yaml` is validated when loaded. Unknown keys and wrong value types
  are rejected, as are more than one `report.id` or `report.species` field, a
  QC name mapped from two data columns, and empty `data.mapping` or
  `QC.mapping` names. Keys that never had an effect (`qc_rules_file`,
  `qc_judgement_file`, `FilteringSections`, `report.priority_coloring`,
  `report.outcome`, `report.action`, field-level `QC.software` and
  `QC.assembly_type`, boolean entries such as `unmapped: true`) still load and
  are logged as removable.

### Fixed

- API data loading no longer sends the bearer token to an unverified TLS
  endpoint, and no longer silences urllib3's insecure-request warnings
  process-wide.
- Non-debug API loads keep the `timeout`/`502` error type, so the dashboard
  shows its upload hint instead of a generic "Unexpected error loading data".

### Changed

- The mapping file is read into a typed `MappingConfig` shared by the QC
  engine, loader and dashboard, replacing the hand-written walks over the raw
  YAML dictionary. QC results for the bundled example are unchanged.
- Config paths (`mapping`, `qc_rules`, `qc_tests`, outputs, `warnings`,
  `log.file`) are parsed as `pathlib.Path`.
- Raw YAML data sections (`RawDataInput`) are validated into typed
  `TSVDataSource`/`APIDataSource` objects before loading; the CLI and dashboard
  share one bundled-defaults loader.
- Development uses uv in place of Pixi. `pyproject.toml` is the only
  dependency list, pinned by `uv.lock`; the `dev` extra is now a `dev`
  dependency group. CI tests, lints and builds from the lock file.
- Standalone bundles are built for Linux aarch64 as well as x86-64, and each
  release asset has a `.sha256` file. Runtime downloads follow the build
  host's architecture unless `--architecture` is given.
- Standalone bundles install the dependency versions pinned in `uv.lock`,
  checked by hash, instead of the newest versions PyPI offers at build time.

### Removed

- The Anaconda package: the conda recipes, the conda build and upload tasks,
  and the Anaconda publishing workflow. The stale `requirements.txt` is gone
  too; install from `pyproject.toml`.
- PyPI publishing, together with the workflow that attached the sdist and
  wheel to GitHub Releases. Releases now carry only the standalone bundles;
  versions already on PyPI stay there but get no updates.

## [0.9.4] - 2026-10-23

### Changed

- Aligned application, Pixi, Conda recipe, configuration defaults/examples and
  README version metadata with `0.9.4`.
- Includes the previously merged QC/configuration fixes, build identity and
  test-suite updates from [PR #25](https://github.com/ssi-dk/uQCme/pull/25).

## Historical unversioned changes

### Added

- Shared, validated canonical species mappings for QC selection, species-value
  checks and dashboard comparisons/support, preserving original input values.
- Per-sample `skipped_rules` and `missing_qc_fields` result columns. Missing
  metrics retain existing QC outcomes and actions with visible caveats.
- Offline regression tests using fresh processor results, isolated dashboard
  mocks and real Streamlit widget lifecycles.
- Rule-aware species styling that distinguishes supported, unsupported,
  and missing species via `app.ui_styling`.
- `uqcme-dashboard-smoke` console command for starting a dashboard process,
  probing HTTP, and cleaning it up for deployment validation.
- Python standalone bundle builder with separate CLI and dashboard profiles:
  `uqcme-cli-standalone` and `uqcme-dashboard-standalone`.
- GitHub Actions workflow for publishing both standalone Linux release assets.
- Pytest markers `standalone` and `dashboard_smoke` for slower packaging and
  dashboard startup checks.
- Config-driven dashboard sample API actions via `app.dashboard.sample_api_actions`:
  - Configurable button label, endpoint, HTTP method, payload field, headers, and timeout.
  - Sends values from selected rows (for a configured `value_field`) to external APIs.
  - Optional inclusion of selected sample IDs in the payload.
- Local test action example in deployment config using an echo endpoint (`https://httpbin.org/post`) for integration testing.
- Unit tests for sample API action config validation (`tests/unit/test_config.py`).
- Config-driven dashboard report mode (`app.dashboard.report_mode`) with:
  - `enabled` flag
  - `default_visible_sections`
  - `default_filters` for deterministic non-interactive filtering.
- Config-driven dashboard table maximum height (`app.dashboard.table_height`)
  defaulting to 3600 pixels, sized to show about 100 sample rows.
- New PDF export module: `src/uQCme/app/report_export.py`.
- New dashboard CLI export option: `uqcme-dashboard --config <config.yaml> --export-pdf <report.pdf>`.

### Changed

- Bumped application version to `0.9.2` (`src/uQCme/__init__.py`) and aligned config version defaults to `0.9.2`.
- Dashboard summary metrics render at the top of the sidebar. Configured Column
  View presets and grouped column controls render above the Data Preview table;
  the basic table remains available when presets are omitted.
- Dashboard tables now shrink below `app.dashboard.table_height` when fewer
  rows are rendered than fit in the configured maximum height.
- Updated README for current behavior and layout:
  - Version badge now reflects `0.9.2`.
  - Output filename examples now use `qc_results.tsv` and `qc_warnings.tsv`.
  - QC tests example updated to `passed_rule_conditions`/`failed_rule_conditions` schema.
  - Project structure section updated to reflect `app/main.py`, `cli/main.py`, and `core/*`.
- Dashboard report mode now renders a table-only report view (filtered dataframe) and emits a ready marker for deterministic PDF capture.

### Fixed

- New-schema example metric mappings now point to actual source columns and
  evaluate the configured read, assembly and species rules.
- The default dashboard reads generated synthetic results; API integration
  remains an explicit configuration choice.
- CLI result and warning writers create their configured output directories.
- Sample navigation derives its default ID from the mapping, and Column
  Information displays configured descriptions and legacy fallbacks.
- Dashboard tests no longer replace installed modules globally; QC integration
  tests compare fresh output with the reviewed expected results.
- Added `requests` to core package dependencies so the CLI-only standalone
  bundle includes the dependency required by `uQCme.core.loader`.
- Fixed malformed `deploy/local/input/QC_tests.tsv` rows (extra tab delimiters on lines 3 and 4) that caused local startup failure with:
  `Error tokenizing data. C error: Expected 7 fields in line 3, saw 8`.

### Added (Historical)

- Initial project structure for uQCme - Microbial QC Reporter v0.1.0
- Configuration system using `config.yaml` for app settings and file paths
- Input data structure with example files:
  - `run_data.tsv`: Sequencing run data metrics with 99 samples
  - `mapping.yaml`: Column mapping and display configuration
  - `QC_rules.tsv`: Quality control rules with 365+ validation criteria
  - `QC_tests.tsv`: QC test outcomes with pass/warning/fail criteria
- Project documentation structure with PLAN.md outlining architecture
- Logging system configuration pointing to `./log/log.tsv`
- Output directory structure for generated reports
- **Comprehensive test suite following Python best practices**:
  - Organized tests directory with proper package structure (`__init__.py` files)
  - Separated unit tests (`tests/unit/`) and integration tests (`tests/integration/`)
  - Test data organization (`tests/data/` and `tests/fixtures/`)
  - Shared pytest fixtures in `tests/conftest.py`
  - 22 comprehensive tests (16 integration + 6 unit tests) all passing
  - Unit tests for individual QCProcessor methods and components
  - End-to-end integration tests validating complete QC workflows
  - Synthetic test dataset with 30 samples covering diverse QC scenarios

### Changed

- **Code quality improvements and refactoring**:
  - Extracted filter creation methods from `render_sidebar_filters()` for better modularity
  - Added `_create_numerical_filter()`, `_create_categorical_filter()`, and `_create_text_search_filter()` methods
  - Created reusable `_render_plotly_chart()` helper to eliminate code duplication
  - Added `_render_styled_dataframe()` method for consistent DataFrame rendering
  - **Moved hardcoded constants to configurable YAML settings**:
    - `categorical_filter_threshold`: Controls when to use dropdown vs text search (default: 20)
    - `max_displayed_rules`: Maximum rules shown in sample details (default: 10)
    - `table_height`: Main sample table maximum height in pixels (default: 3600)
    - Added `_get_dashboard_config()` helper for config value retrieval with fallbacks
  - Reduced function complexity: `render_sidebar_filters()` now 50% shorter and more readable
  - Eliminated repetitive Plotly chart rendering patterns across all visualization tabs
  - Improved type annotations with `Optional` for better code documentation
  - Enhanced maintainability through method extraction and consistent patterns
- **Enhanced UI layout and space optimization**:
  - Moved version, sample count, and QC metrics into a compact sidebar summary
  - Created dedicated `render_sidebar_metrics()` method for summary statistics
  - Significantly increased available space for data tables and visualizations
  - Improved information organization with logical grouping of filters and metrics
- **Fixed NaN handling in numerical filters**:
  - Resolved issue where samples with missing values in numerical columns were incorrectly filtered out
  - Range sliders now preserve NaN values when set to full range (no filtering applied)
  - Partial range filtering includes NaN values to prevent data loss
  - Now correctly shows all 97/97 samples when no filters are applied
- **Reorganized test directory structure according to Python best practices**:
  - Moved test data files to organized subdirectories (`data/`, `fixtures/`)
  - Created proper Python package structure with `__init__.py` files
  - Separated unit and integration tests into dedicated directories
  - Updated all test file paths and configuration to match new structure
  - Created `tests/README.md` with comprehensive documentation of test organization
  - Added shared pytest fixtures for better test maintainability
  - Enhanced test coverage with both unit tests and integration tests
- **Implemented comprehensive logging system**:
  - Replaced print statements with proper logging using Python's logging module
  - Added TSV-format log file output to location specified in `config.yaml`
  - Dual output: structured logs to file, readable format to console
  - Log levels: INFO for normal operations, WARNING for issues, ERROR for failures
  - Timestamp and log level tracking for better debugging and monitoring
  - Updated `.gitignore` to include comprehensive Python development patterns
- Restructured project for PyPI deployment:
  - Moved source code to `src/uQCme` directory
  - Renamed `uQCme.py` to `cli.py`
  - Added `pyproject.toml` and `MANIFEST.in`
  - Updated imports to use relative paths within the package
- Refactored data loading logic into `utils.py` to support API data loading in both CLI and App
- Refactored configuration loading logic into `utils.py` to be shared between CLI and App
- Updated README.md with correct usage instructions for `uqcme` and `uqcme-dashboard` commands
  - Implemented Streamlit launcher in `app.py` to support `uqcme-dashboard` entry point

### Fixed

- Fixed an issue where the dashboard would stop execution instead of offering a file upload option when the configured data file is missing or empty.

### In Progress

- [x] Implement `uQCme.py` CLI tool for QC processing (COMPLETED)
  - [x] Dynamic field mapping from configuration
  - [x] Species/assembly type/software filtering
  - [x] QC overrides system with case-insensitive matching
  - [x] Comprehensive rule evaluation and outcome determination
  - [x] Unique warning collection and summary reporting
- [x] Create comprehensive test input data (`./input/example/example_run_data.tsv`)
  - [x] Generated synthetic microbial sequencing data designed to trigger specific QC outcomes
  - [x] Included samples that will PASS, WARN, and FAIL different QC rules and tests
  - [x] Covered multiple species types, assembly types, and software combinations
  - [x] Ensured data includes realistic values for all mapped fields (GC, N50, contigs, completeness, contamination, etc.)
  - [x] Validated that test data triggers expected outcomes across QC tests
  - [x] Test data successfully demonstrates rule filtering logic and QC outcome determination
- [x] **Create unit tests**
  - [x] Unit tests for QCProcessor class methods (operator logic, field mapping, rule matching)
  - [x] Integration tests for complete QC processing workflows
  - [x] Test data integrity validation
  - [x] Organized test structure following Python best practices
  - [x] 22 tests covering all major functionality (100% passing)

### Pending Tasks

- [x] Implement `app.py` Streamlit web application (COMPLETED)
  - [x] Created comprehensive Streamlit dashboard for QC data visualization
  - [x] Modularized plotting functionality into separate `plot.py` library
  - [x] Implemented data filtering and interactive exploration features
  - [x] Added QC outcomes visualization, species distribution, and failed rules analysis
  - [x] Quality metrics visualization with distribution, box plots, and scatter plots
  - [x] Sample detail views with individual QC rule analysis
  - [x] Data export functionality with CSV/TSV download options
  - [x] Fixed Streamlit duplicate element ID issues with unique keys
- [x] Implement `plot.py` plotting module (COMPLETED)
  - [x] Created QCPlotter class with comprehensive plotting functionality
  - [x] Implemented pie charts, bar charts, histograms, box plots, and scatter plots
  - [x] Added correlation heatmaps and overview dashboard generation
  - [x] Integrated with Streamlit app for seamless visualization
  - [x] Data export functionality (CSV/TSV formats)
  - [x] Responsive multi-tab interface with sidebar filtering
- [x] Implement `plot.py` plotting module (COMPLETED)
  - [x] Extracted all plotting logic from app.py into dedicated plotting library
  - [x] Created QCPlotter class with comprehensive visualization methods
  - [x] Pie charts for QC outcome distribution
  - [x] Bar charts for species and failed rules analysis
  - [x] Distribution plots, box plots, and scatter plots for quality metrics
  - [x] Correlation heatmaps for multi-metric analysis
  - [x] Color mapping system using configuration-based themes
  - [x] Quality overview dashboard with integrated plot collections
- [ ] Create sample selection and filtering functionality (COMPLETED via Streamlit interface)
- [ ] Implement QC rule processing engine (COMPLETED via CLI integration)
- [ ] Add data visualization components (COMPLETED via plot.py)
- [ ] Implement API integration for sample handling
- [ ] Add comprehensive error handling and validation
- [ ] Add user documentation and examples

### Architecture Overview

The project follows a modular architecture:

1. **CLI Component** (`uQCme.py`): Data processing and QC rule evaluation
2. **Web Interface** (`app.py`): Interactive Streamlit dashboard
3. **Visualization** (`plot.py`): Chart and graph generation
4. **Configuration**: YAML-based settings management
5. **Data Flow**: TSV → Processing → Results → Visualization

---

## Project Structure

```text
uQCme/
├── config.yaml              # Main configuration
├── src/
│   └── uQCme/
│       ├── __init__.py      # Package initialization
│       ├── cli.py           # CLI QC processor (COMPLETED)
│       ├── app.py           # Streamlit web app (COMPLETED)
│       └── plot.py          # Plotting utilities (COMPLETED)
├── requirements.txt         # Python dependencies
├── input/example/           # Sample data files
│   ├── run_data.tsv        # Sequencing metrics (cleaned)
│   ├── mapping.yaml        # Column mappings
│   ├── QC_rules.tsv       # Quality control rules
│   └── QC_tests.tsv       # QC outcome definitions
├── output/                 # Generated results
├── log/                   # Application logs
└── tests/                 # Comprehensive test suite
    ├── __init__.py         # Package structure
    ├── conftest.py         # Shared pytest fixtures
    ├── README.md           # Test documentation
    ├── data/               # Test data files
    │   ├── example_run_data.tsv
    │   ├── mapping.yaml
    │   ├── QC_rules.tsv
    │   └── QC_tests.tsv
    ├── fixtures/           # Test configuration files
    │   └── config_example.yaml
    ├── integration/        # End-to-end tests
    │   ├── __init__.py
    │   └── test_uQCme_outcomes.py
    └── unit/               # Component tests
        ├── __init__.py
        └── test_qc_processor.py
```

---

*This changelog tracks both completed work and planned development for the uQCme project.*
