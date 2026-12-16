"""Run a small functional baseline, the remaining regressions, or the complete local suite."""

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Development keeps the software checks in separate test modules.
ESSENTIAL = (
    "tests/test_bundle_identity.py",
    "tests/test_pip_security.py",
    "tests/test_python_standalone_packaging.py",
    "tests/test_software_metadata.py",
    "tests/unit/test_dashboard_smoke.py",
)


# Exclude whole modules, including every parametrized case.
class RemainingTests:
    def pytest_collection_modifyitems(self, config, items):
        excluded = [
            item for item in items if item.nodeid.partition("::")[0] in ESSENTIAL
        ]
        config.hook.pytest_deselected(items=excluded)
        items[:] = [item for item in items if item not in excluded]


# Keep core selectors explicit and leave slow/external rehearsal opt-in.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite",
        choices=("essential", "conditional", "all"),
        nargs="?",
        default="essential",
    )
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    selection = ["--noconftest", *ESSENTIAL] if args.suite == "essential" else []
    import os

    import pytest

    os.chdir(ROOT)
    return pytest.main(
        [
            "-q",
            "--strict-markers",
            *selection,
            *(["--collect-only"] if args.list else []),
        ],
        plugins=[RemainingTests()] if args.suite == "conditional" else [],
    )


if __name__ == "__main__":
    raise SystemExit(main())
