import json
import subprocess
from datetime import datetime, timedelta

import pytest

from scripts import build_python_standalone_bundle as builder

pytestmark = pytest.mark.standalone


# Exercise the packaging hook without invoking pip or loading application code.
@pytest.mark.parametrize("profile", ["cli", "dashboard"])
def test_exported_source_identity(tmp_path, monkeypatch, profile):
    monkeypatch.setattr(builder, "APP_ROOT", tmp_path)
    (tmp_path / "SOURCE_REVISION").write_text("a" * 40 + "\n")
    target = tmp_path / "site-packages"
    package = target / "uQCme"
    monkeypatch.setattr(builder, "run", lambda command: package.mkdir())
    requirements = tmp_path / f"{profile}.txt"
    requirements.touch()
    builder.install_application("python", target, requirements, None)
    data = json.loads((package / "_build_info.json").read_text())
    assert set(data) == {"revision", "dirty", "built_at"}
    assert data["revision"] == "a" * 40
    assert data["dirty"] is False
    assert datetime.fromisoformat(data["built_at"]).utcoffset() == timedelta(0)


# Invalid source metadata must fail before an identity file is published.
def test_invalid_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(builder, "APP_ROOT", tmp_path)
    (tmp_path / "SOURCE_REVISION").write_text("short")
    with pytest.raises(ValueError, match="full Git revision"):
        builder.write_build_identity(tmp_path)


# Verify clean and modified source states in a disposable repository.
def test_checkout_identity(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.setattr(builder, "APP_ROOT", root)
    package = tmp_path / "uQCme"
    package.mkdir()
    git = [
        "git",
        "-C",
        str(root),
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
    ]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run(
        [*git, "commit", "--allow-empty", "--no-gpg-sign", "-qm", "Fixture"], check=True
    )
    revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    for dirty in (False, True):
        if dirty:
            (root / "untracked.txt").touch()
        builder.write_build_identity(tmp_path)
        data = json.loads((package / "_build_info.json").read_text())
        assert data["revision"] == revision
        assert data["dirty"] is dirty
