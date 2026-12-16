"""Tests for optional python-build-standalone bundle assets."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from scripts import build_python_standalone_bundle as builder

APP_ROOT = Path(__file__).resolve().parents[1]


# The standalone bundle builder should document required inputs.
@pytest.mark.standalone
def test_python_standalone_build_script_help():
    script_path = APP_ROOT / "scripts" / "build_python_standalone_bundle.py"

    proc = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0
    assert "--profile" in proc.stdout
    assert "--python-bin" in proc.stdout
    assert "--python-archive" in proc.stdout
    assert "--download-python" in proc.stdout
    assert "python-build-standalone" in proc.stdout


# The builder should define the CLI and dashboard artifact profiles.
@pytest.mark.standalone
def test_python_standalone_build_script_contains_profiles_and_launchers():
    script_path = APP_ROOT / "scripts" / "build_python_standalone_bundle.py"
    script_text = script_path.read_text(encoding="utf-8")

    assert "uqcme-cli-standalone" in script_text
    assert "uqcme-dashboard-standalone" in script_text
    assert '"uqcme": "uQCme.cli.main"' in script_text
    assert '"uqcme-dashboard": "uQCme.app.main"' in script_text
    assert '"uqcme-dashboard-smoke": "uQCme.app.smoke"' in script_text
    assert 'tarfile.open(archive_path, "w:gz")' in script_text


# The dev environment should provide the runtime downloader the builder uses.
@pytest.mark.standalone
def test_pixi_dev_feature_includes_standalone_build_tools():
    manifest = tomllib.loads((APP_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    assert "getpybs" in manifest["feature"]["dev"]["pypi-dependencies"]


# Runtime downloads should follow the build host, since getpybs itself
# defaults to x86_64.
@pytest.mark.standalone
def test_runtime_download_defaults_to_host_architecture(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "bundle_builder", APP_ROOT / "scripts/build_python_standalone_bundle.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    monkeypatch.setattr(builder.platform, "system", lambda: "Linux")
    monkeypatch.setattr(builder.platform, "machine", lambda: "aarch64")

    assert builder.host_architecture() == "aarch64-unknown-linux-gnu"


# The dashboard smoke command should be a standard package script.
@pytest.mark.standalone
def test_package_defines_dashboard_smoke_console_script():
    pyproject_path = APP_ROOT / "pyproject.toml"
    pyproject_text = pyproject_path.read_text(encoding="utf-8")

    assert 'uqcme-dashboard-smoke = "uQCme.app.smoke:main"' in pyproject_text


# The CLI standalone bundle needs dependencies imported by shared core code.
@pytest.mark.standalone
def test_cli_profile_installs_core_runtime_dependencies():
    pyproject_path = APP_ROOT / "pyproject.toml"
    pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    dependencies = pyproject["project"]["dependencies"]

    assert "requests>=2.31.0" in dependencies


# Bundles carry the pinned PyPI dependencies for the selected profile and target.
@pytest.mark.standalone
@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
@pytest.mark.parametrize("profile", ["cli", "dashboard"])
def test_bundle_installs_hash_checked_locked_dependencies(tmp_path, profile, machine):
    requirements = tmp_path / "requirements.txt"
    builder.export_locked_requirements(
        profile,
        {"system": "Linux", "machine": machine, "version": "3.12.0"},
        requirements,
    )
    lines = requirements.read_text().splitlines()
    names = {line.split("==", 1)[0] for line in lines}
    assert {"requests", "pandas", "pyyaml"} <= names
    assert ("streamlit" in names) == (profile == "dashboard")
    assert names.isdisjoint({"uqcme", "ruff", "pytest", "getpybs"})
    assert all(len(line.rsplit(" --hash=sha256:", 1)[1]) == 64 for line in lines)


# The GitHub workflow should publish both tarballs for both architectures.
@pytest.mark.standalone
def test_github_action_builds_and_uploads_both_standalone_bundles():
    workflow_path = APP_ROOT / ".github" / "workflows" / "build-standalone.yml"
    with workflow_path.open("r", encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle)
    workflow_text = workflow_path.read_text(encoding="utf-8")

    assert workflow["name"] == "Build Standalone Bundles"
    assert "workflow_dispatch" in workflow_text
    assert "pixi run --locked build-standalone" in workflow_text
    manifest = tomllib.loads((APP_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    assert "--download-python --profile all" in manifest["tasks"]["build-standalone"]
    architectures = {
        entry["arch"]
        for entry in workflow["jobs"]["build"]["strategy"]["matrix"]["include"]
    }
    assert architectures == {"x86_64", "aarch64"}
    assert (
        "uqcme-${profile}-standalone-linux-${{ matrix.arch }}.tar.gz" in workflow_text
    )
    assert "sha256sum" in workflow_text


# The actual builder embeds source metadata, rather than relying on a source checkout at runtime.
@pytest.mark.standalone
def test_build_identity_is_baked_into_package(tmp_path, monkeypatch):
    import importlib.util
    import json

    spec = importlib.util.spec_from_file_location(
        "bundle_builder", APP_ROOT / "scripts/build_python_standalone_bundle.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    source = tmp_path / "source"
    source.mkdir()
    (source / "SOURCE_REVISION").write_text("a" * 40)
    package = tmp_path / "site-packages/uQCme"
    package.mkdir(parents=True)
    monkeypatch.setattr(builder, "APP_ROOT", source)
    builder.write_build_identity(package.parent)
    metadata = json.loads((package / "_build_info.json").read_text())
    assert metadata["revision"] == "a" * 40
    assert metadata["dirty"] is False
    assert metadata["built_at"].endswith("+00:00")
