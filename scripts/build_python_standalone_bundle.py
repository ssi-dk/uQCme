#!/usr/bin/env python3
"""Build relocatable uQCme bundles from python-build-standalone."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path

# Verified bootstrap published by the Python eMudhra security advisory.
MINIMUM_PIP = (26, 2, 2)
PIP_WHEEL = "pip-26.2.2-py3-none-any.whl"
PIP_WHEEL_URL = "https://files.pythonhosted.org/packages/3f/06/3e4420302363fbb71be3c7f35ce042f54bfca330e3e66b3a2e3c4cca579f/pip-26.2.2-py3-none-any.whl"
PIP_WHEEL_SHA256 = "fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70"

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUILD_ROOT = APP_ROOT / "packaging" / "build" / "python-standalone"
DEFAULT_DIST_BASE = APP_ROOT / "packaging" / "dist"

PROFILES = {
    "cli": {
        "dist_name": "uqcme-cli-standalone",
        "launchers": {
            "uqcme": "uQCme.cli.main",
        },
        "description": "uQCme CLI standalone bundle",
    },
    "dashboard": {
        "dist_name": "uqcme-dashboard-standalone",
        "launchers": {
            "uqcme": "uQCme.cli.main",
            "uqcme-dashboard": "uQCme.app.main",
            "uqcme-dashboard-smoke": "uQCme.app.smoke",
        },
        "description": "uQCme dashboard standalone bundle",
    },
}


# Run a command, failing with the child process exit code.
def run(command, **kwargs):
    print("+ {}".format(" ".join(str(part) for part in command)))
    subprocess.run(command, check=True, **kwargs)


# Run a command and return stripped stdout.
def capture(command, **kwargs):
    result = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        **kwargs,
    )
    return result.stdout.strip()


# Build CLI parser.
def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Build relocatable uQCme bundles using a python-build-standalone runtime."
        )
    )
    parser.add_argument(
        "--profile",
        choices=("cli", "dashboard", "all"),
        default=os.environ.get("UQCME_STANDALONE_PROFILE", "dashboard"),
        help="Bundle profile to build.",
    )
    parser.add_argument(
        "--python-bin",
        default=os.environ.get("PBS_PYTHON", ""),
        help="Path to an extracted python-build-standalone Python executable.",
    )
    parser.add_argument(
        "--python-archive",
        default=os.environ.get("PBS_ARCHIVE", ""),
        help="Path to a python-build-standalone install_only archive.",
    )
    parser.add_argument(
        "--download-python",
        action="store_true",
        help="Download a python-build-standalone archive using getpybs.",
    )
    parser.add_argument(
        "--python-version",
        default=os.environ.get("PBS_PYTHON_VERSION", "3.12"),
        help="Python version to download when --download-python is used.",
    )
    parser.add_argument(
        "--architecture",
        default=os.environ.get("PBS_ARCHITECTURE", ""),
        help=(
            "Target python-build-standalone architecture for getpybs. "
            "Defaults to the build host's Linux architecture."
        ),
    )
    parser.add_argument(
        "--build-version",
        default=os.environ.get("PBS_BUILD_VERSION", "latest"),
        help="python-build-standalone release for getpybs.",
    )
    parser.add_argument(
        "--build-config",
        default=os.environ.get("PBS_BUILD_CONFIG", "pgo+lto"),
        help="python-build-standalone build config for getpybs.",
    )
    parser.add_argument(
        "--content-type",
        default=os.environ.get("PBS_CONTENT_TYPE", "install_only_stripped"),
        help="python-build-standalone content type for getpybs.",
    )
    parser.add_argument(
        "--wheelhouse",
        default=os.environ.get("WHEELHOUSE", ""),
        help="Optional local wheelhouse for offline dependency installation.",
    )
    parser.add_argument(
        "--build-root",
        default=os.environ.get("BUILD_ROOT", str(DEFAULT_BUILD_ROOT)),
        help="Temporary build directory.",
    )
    parser.add_argument(
        "--dist-base",
        default=os.environ.get("DIST_BASE", str(DEFAULT_DIST_BASE)),
        help="Directory where bundle directories and tarballs are written.",
    )
    return parser


# Return the getpybs command invocation.
def getpybs_command():
    executable = shutil.which("getpybs")
    if executable:
        return [executable]
    return [sys.executable, "-m", "getpybs"]


# Return the python-build-standalone target matching the build host. getpybs
# itself defaults to x86_64 whatever the host, so an aarch64 host needs this.
def host_architecture():
    if platform.system() != "Linux":
        raise SystemExit(
            "Pass --architecture to download a runtime on a non-Linux host."
        )
    return f"{platform.machine()}-unknown-linux-gnu"


# Download a python-build-standalone archive via getpybs.
def download_python_archive(args, download_dir):
    download_dir.mkdir(parents=True, exist_ok=True)
    command = getpybs_command() + [
        "--build-version",
        args.build_version,
        "--python-version",
        args.python_version,
        "--build-config",
        args.build_config,
        "--content-type",
        args.content_type,
        "--architecture",
        args.architecture or host_architecture(),
        "--dest",
        str(download_dir),
    ]
    try:
        run(command)
    except subprocess.CalledProcessError:
        raise SystemExit(
            "Failed to download python-build-standalone with getpybs. "
            "Run the build with `pixi run --locked` so getpybs is installed, or pass "
            "--python-archive/--python-bin."
        )

    archives = sorted(
        path
        for path in download_dir.iterdir()
        if path.name.startswith("cpython-") and ".tar." in path.name
    )
    if not archives:
        raise SystemExit("getpybs did not produce a cpython tar archive")
    return archives[-1]


# Extract a python-build-standalone archive.
def extract_archive(archive, target_dir):
    target_dir.mkdir(parents=True, exist_ok=True)
    run(["tar", "-xf", str(archive), "-C", str(target_dir)])


# Find the Python executable inside an extracted standalone runtime.
def find_python_bin(root):
    candidates = []
    for pattern in ("python3.14", "python3.13", "python3.12", "python3", "python"):
        candidates.extend(root.glob(f"**/bin/{pattern}"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise SystemExit(f"Could not find a Python executable under {root}")


# Return basic compatibility metadata for the bundled Python runtime.
def describe_python_runtime(python_bin):
    script = (
        "import platform, sys; "
        "print(platform.system()); "
        "print(platform.machine()); "
        "print(sys.version.split()[0])"
    )
    output = capture([str(python_bin), "-c", script])
    system, machine, version = output.splitlines()[:3]
    return {
        "system": system,
        "machine": machine,
        "version": version,
    }


# Fail early when the selected runtime cannot execute on this host.
def validate_runtime_matches_host(python_bin):
    try:
        metadata = describe_python_runtime(python_bin)
    except Exception as exc:
        raise SystemExit(
            "The selected python-build-standalone runtime could not execute on "
            f"this build host: {exc}. This usually means the archive architecture "
            "or OS target does not match the machine running the build."
        )

    host_system = platform.system()
    host_machine = platform.machine()
    print(
        "Selected runtime: Python {version} for {system}/{machine}".format(**metadata)
    )
    print(f"Build host: {host_system}/{host_machine}")
    if metadata["system"] != host_system:
        raise SystemExit(
            "Runtime OS mismatch: selected {}, build host is {}. Build Linux "
            "standalone bundles on Linux, or pass a Linux archive to a Linux "
            "build job.".format(metadata["system"], host_system)
        )
    if metadata["machine"] != host_machine:
        raise SystemExit(
            "Runtime architecture mismatch: selected {}, build host is {}.".format(
                metadata["machine"], host_machine
            )
        )
    return metadata


# Reject old and prerelease pip before it can download application packages.
def pip_is_current(python_bin):
    result = subprocess.run(
        [str(python_bin), "-m", "pip", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.match(r"^pip (\d+)\.(\d+)(?:\.(\d+))? ", result.stdout)
    return (
        result.returncode == 0
        and match is not None
        and tuple(int(part or 0) for part in match.groups()) >= MINIMUM_PIP
    )


# Keep offline builds offline; an old runtime needs the verified wheel in its wheelhouse.
def ensure_pip(python_bin, wheelhouse=""):
    if pip_is_current(python_bin):
        return
    wheel_url = PIP_WHEEL_URL
    if wheelhouse:
        wheel = Path(wheelhouse).resolve() / PIP_WHEEL
        if not wheel.is_file():
            raise SystemExit(
                "Offline bootstrap requires the verified wheel: " + str(wheel)
            )
        wheel_url = wheel.as_uri()
    available = subprocess.run(
        [str(python_bin), "-m", "pip", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if available.returncode:
        run([str(python_bin), "-m", "ensurepip", "--upgrade"])
    command = [
        str(python_bin),
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--no-cache-dir",
        "--no-deps",
        "--upgrade",
    ]
    if wheelhouse:
        command.append("--no-index")
    command.append("pip @ " + wheel_url + "#sha256=" + PIP_WHEEL_SHA256)
    run(command)
    if not pip_is_current(python_bin):
        raise SystemExit(
            "Bootstrap did not provide pip >=26.2.2; use a supported Python runtime"
        )


# Export the PyPI packages for the profile, platform and Python minor version
# in pixi.lock. Conda supplies the build environment's Python and system libs.
def export_locked_requirements(profile, runtime, requirements_path):
    # The release bootstrap imports ensure_pip before dependencies exist.
    import yaml

    subdirs = {
        ("Linux", "x86_64"): "linux-64",
        ("Linux", "aarch64"): "linux-aarch64",
        ("Darwin", "x86_64"): "osx-64",
        ("Darwin", "arm64"): "osx-arm64",
    }
    subdir = subdirs.get((runtime["system"], runtime["machine"]))
    python_minor = "".join(runtime["version"].split(".")[:2])
    environment = f"bundle-{profile}-py{python_minor}"
    lock = yaml.safe_load((APP_ROOT / "pixi.lock").read_text(encoding="utf-8"))
    try:
        references = lock["environments"][environment]["packages"][subdir]
    except KeyError:
        raise SystemExit(
            f"pixi.lock has no {environment} profile for "
            f"{runtime['system']}/{runtime['machine']}."
        ) from None

    packages = {
        package["pypi"]: package for package in lock["packages"] if "pypi" in package
    }
    requirements = []
    for reference in references:
        if "pypi" not in reference:
            continue
        package = packages[reference["pypi"]]
        if package["name"] == "uqcme":
            continue  # The local application wheel is built and hashed below.
        digest = package.get("sha256", "")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SystemExit(
                f"pixi.lock has no SHA-256 for {package['name']} in {environment}."
            )
        requirements.append(
            f"{package['name']}=={package['version']} --hash=sha256:{digest}\n"
        )
    requirements_path.write_text("".join(requirements), encoding="utf-8")


# Build the uQCme wheel and add it, with its hash, to the requirements, so
# that one hash-checked pip install puts everything in place.
def add_application_wheel(python_bin, requirements_path, wheel_dir, wheelhouse):
    command = [str(python_bin), "-m", "pip", "wheel", "--no-deps"]
    if wheelhouse:
        command.extend(["--no-index", "--find-links", wheelhouse])
    run(command + ["--wheel-dir", str(wheel_dir), str(APP_ROOT)])
    (wheel,) = wheel_dir.glob("uqcme-*.whl")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    with requirements_path.open("a", encoding="utf-8") as handle:
        handle.write(f"{wheel} --hash=sha256:{digest}\n")


# Install uQCme and its locked dependencies into bundle site-packages.
# Hashes are required, so pip installs exactly what pixi.lock pins.
def install_application(python_bin, site_packages, requirements_path, wheelhouse):
    site_packages.mkdir(parents=True, exist_ok=True)
    command = [str(python_bin), "-m", "pip", "install", "--target", str(site_packages)]
    if wheelhouse:
        command.extend(["--no-index", "--find-links", wheelhouse])
    command.extend(["--require-hashes", "--requirement", str(requirements_path)])
    run(command)
    write_build_identity(site_packages)


# Bake source identity into the installed package so moving a bundle preserves provenance.
def write_build_identity(site_packages):
    revision_file = APP_ROOT / "SOURCE_REVISION"
    if revision_file.is_file():
        revision = revision_file.read_text().strip()
        dirty = False
    else:
        revision = capture(["git", "-C", str(APP_ROOT), "rev-parse", "HEAD"])
        dirty = bool(capture(["git", "-C", str(APP_ROOT), "status", "--porcelain"]))
    import re

    if re.fullmatch(r"[0-9a-f]{40}", revision) is None:
        raise ValueError("Build source must identify a full Git revision")
    metadata = {
        "revision": revision,
        "dirty": dirty,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (site_packages / "uQCme" / "_build_info.json").write_text(
        json.dumps(metadata, sort_keys=True) + "\n"
    )


# Write one relocatable launcher.
def write_launcher(dist_root, launcher_name, module_name):
    launcher = dist_root / launcher_name
    launcher.write_text(
        f"""#!/bin/sh
set -eu
SELF_DIR="$(CDPATH= cd "$(dirname "$0")" && pwd)"
PYTHON_BIN="$SELF_DIR/python/bin/python3"
if [ ! -x "$PYTHON_BIN" ]; then
    PYTHON_BIN="$SELF_DIR/python/bin/python"
fi
export PYTHONPATH="$SELF_DIR/site-packages${{PYTHONPATH:+:$PYTHONPATH}}"
exec "$PYTHON_BIN" -c 'from {module_name} import main; raise SystemExit(main())' "$@"
""",
        encoding="utf-8",
    )
    launcher.chmod(0o755)


# Write bundle-local operator notes.
def write_readme(dist_root, profile):
    launcher_lines = "\n".join(
        f"  ./{name} --help" for name in sorted(PROFILES[profile]["launchers"])
    )
    extra_lines = ""
    if profile == "dashboard":
        extra_lines = """
  ./uqcme-dashboard --config config/config.yaml --server.port=49104 --server.address=0.0.0.0 --server.headless=true
  ./uqcme-dashboard-smoke --config config/config.yaml --port 49105
"""
    (dist_root / "README.txt").write_text(
        """{description}

Run:
{launcher_lines}{extra_lines}
This bundle carries Python and Python packages only. Runtime config, input,
output, and log files are copied by deployment automation.
""".format(
            description=PROFILES[profile]["description"],
            launcher_lines=launcher_lines,
            extra_lines=extra_lines,
        ),
        encoding="utf-8",
    )


# Create a tar.gz archive beside the bundle directory.
def create_tarball(dist_root):
    archive_path = dist_root.with_suffix(dist_root.suffix + ".tar.gz")
    if archive_path.exists():
        archive_path.unlink()
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(dist_root, arcname=dist_root.name)
    return archive_path


# Return profile names selected by the CLI.
def selected_profiles(profile):
    if profile == "all":
        return ["cli", "dashboard"]
    return [profile]


# Resolve, validate, and return a standalone Python executable.
def prepare_python_runtime(args, build_root):
    python_archive = (
        Path(args.python_archive).expanduser() if args.python_archive else None
    )
    python_bin = Path(args.python_bin).expanduser() if args.python_bin else None

    if args.download_python:
        python_archive = download_python_archive(args, build_root / "downloads")

    if python_archive:
        if not python_archive.is_file():
            raise SystemExit(f"Python archive does not exist: {python_archive}")
        extract_archive(python_archive, build_root / "runtime")
        python_bin = find_python_bin(build_root / "runtime")

    if not python_bin:
        raise SystemExit(
            "Provide --python-bin, --python-archive, or --download-python."
        )
    if not python_bin.is_file() or not os.access(python_bin, os.X_OK):
        raise SystemExit(f"Python executable is not executable: {python_bin}")
    return python_bin, validate_runtime_matches_host(python_bin)


# Build one standalone profile.
def build_profile(profile, python_bin, runtime, build_root, dist_base, wheelhouse):
    dist_root = dist_base / PROFILES[profile]["dist_name"]
    shutil.rmtree(dist_root, ignore_errors=True)
    dist_root.mkdir(parents=True)

    python_root = python_bin.parent.parent
    shutil.copytree(python_root, dist_root / "python", symlinks=True)
    bundle_python = dist_root / "python" / "bin" / python_bin.name
    python3_link = dist_root / "python" / "bin" / "python3"
    if not python3_link.exists():
        python3_link.symlink_to(bundle_python.name)

    requirements_path = build_root / f"requirements-{profile}.txt"
    export_locked_requirements(profile, runtime, requirements_path)
    ensure_pip(bundle_python, wheelhouse)
    add_application_wheel(
        bundle_python, requirements_path, build_root / f"wheel-{profile}", wheelhouse
    )
    install_application(
        bundle_python, dist_root / "site-packages", requirements_path, wheelhouse
    )
    for launcher_name, module_name in PROFILES[profile]["launchers"].items():
        write_launcher(dist_root, launcher_name, module_name)
    write_readme(dist_root, profile)
    archive_path = create_tarball(dist_root)

    print(dist_root)
    print(archive_path)


# Run bundle build.
def main(argv=None):
    args = build_parser().parse_args(argv)
    build_root = Path(args.build_root).resolve()
    dist_base = Path(args.dist_base).resolve()

    shutil.rmtree(build_root, ignore_errors=True)
    build_root.mkdir(parents=True)
    dist_base.mkdir(parents=True, exist_ok=True)

    python_bin, runtime = prepare_python_runtime(args, build_root)
    for profile in selected_profiles(args.profile):
        build_profile(
            profile, python_bin, runtime, build_root, dist_base, args.wheelhouse
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
