# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

"""Configure BlueLab's Pixi runtime environment for the selected hardware."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "pixi.toml"
RUNTIME_PATTERN = re.compile(r"(?m)^runtime[ \t]*=[ \t]*\{[^\r\n]*\}[ \t]*$")

HARDWARE = {
    "serial": {
        "label": "Arduino and generic serial devices",
        "packages": "pyserial",
    },
    "visa": {
        "label": "SCPI/VISA instruments",
        "packages": "pyvisa and pyvisa-py",
    },
    "nidaq": {
        "label": "National Instruments DAQ devices",
        "packages": "PyDAQmx",
        "windows_only": True,
    },
    "kinesis": {
        "label": "Thorlabs Kinesis motors",
        "packages": "pylablib",
        "windows_only": True,
    },
    "pm100": {
        "label": "Thorlabs PM100 power meters",
        "packages": "ThorlabsPM100 (also enables VISA)",
        "requires": {"visa"},
    },
    "toptica": {
        "label": "TOPTICA laser controllers",
        "packages": "toptica-lasersdk",
    },
}
FEATURE_ORDER = tuple(HARDWARE)


def read_runtime_features() -> list[str]:
    with MANIFEST.open("rb") as manifest_file:
        manifest = tomllib.load(manifest_file)

    runtime = manifest.get("environments", {}).get("runtime", {})
    features = runtime.get("features", []) if isinstance(runtime, dict) else runtime
    if not isinstance(features, list) or not all(
        isinstance(item, str) for item in features
    ):
        raise RuntimeError("The Pixi runtime environment has an invalid feature list.")
    return features


def expand_requirements(selected: set[str]) -> set[str]:
    expanded = set(selected)
    while True:
        required = {
            dependency
            for feature in expanded
            for dependency in HARDWARE.get(feature, {}).get("requires", set())
        }
        if required <= expanded:
            return expanded
        expanded.update(required)


def validate_selection(selected: set[str]) -> None:
    unknown = selected.difference(HARDWARE)
    if unknown:
        raise ValueError(f"Unknown hardware feature(s): {', '.join(sorted(unknown))}")

    if sys.platform != "win32":
        windows_features = {
            feature
            for feature in selected
            if HARDWARE[feature].get("windows_only", False)
        }
        if windows_features:
            names = ", ".join(sorted(windows_features))
            raise ValueError(
                f"Windows-only hardware selected on {sys.platform}: {names}"
            )


def write_runtime_features(selected: set[str]) -> None:
    existing = read_runtime_features()
    unmanaged = [
        feature
        for feature in existing
        if feature != "runtime" and feature not in HARDWARE
    ]
    ordered = ["runtime", *unmanaged]
    ordered.extend(feature for feature in FEATURE_ORDER if feature in selected)

    feature_text = ", ".join(f'"{feature}"' for feature in ordered)
    replacement = (
        f'runtime = {{ features = [{feature_text}], solve-group = "runtime" }}'
    )

    with MANIFEST.open("r", encoding="utf-8", newline="") as manifest_file:
        content = manifest_file.read()
    updated, replacements = RUNTIME_PATTERN.subn(replacement, content)
    if replacements != 1:
        raise RuntimeError(
            "Expected exactly one single-line runtime environment in pixi.toml."
        )

    temporary = MANIFEST.with_suffix(".toml.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as temporary_file:
            temporary_file.write(updated)
        temporary.replace(MANIFEST)
    finally:
        temporary.unlink(missing_ok=True)


def sync_runtime() -> None:
    pixi = shutil.which("pixi")
    if pixi is None:
        raise RuntimeError("Pixi was not found on PATH.")
    subprocess.run(
        [pixi, "install", "--environment", "runtime"],
        cwd=ROOT,
        check=True,
    )


def interactive_selection(current: set[str]) -> set[str] | None:
    selected = set(current)
    while True:
        print("\nBlueLab hardware configuration")
        print(
            "Core support for InfluxDB, NumPy, ZeroMQ, and Red Pitaya is always available.\n"
        )
        for index, feature in enumerate(FEATURE_ORDER, start=1):
            details = HARDWARE[feature]
            enabled = "x" if feature in selected else " "
            platform_note = " [Windows only]" if details.get("windows_only") else ""
            print(
                f"  {index}. [{enabled}] {details['label']}{platform_note} "
                f"({details['packages']})"
            )

        choice = input(
            "\nType one number and press Enter to toggle it, "
            "[A]pply, or [Q]uit without changes: "
        ).strip()
        if choice.lower() == "a":
            return expand_requirements(selected)
        if choice.lower() == "q":
            return None
        try:
            index = int(choice) - 1
            feature = FEATURE_ORDER[index]
        except (ValueError, IndexError):
            print("Type one displayed number at a time, then press Enter.")
            continue

        if HARDWARE[feature].get("windows_only") and sys.platform != "win32":
            print(f"{HARDWARE[feature]['label']} is only supported on Windows.")
            continue
        if feature in selected:
            selected.remove(feature)
        else:
            selected.add(feature)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--set",
        metavar="FEATURES",
        help="non-interactively enable a comma-separated hardware feature list",
    )
    parser.add_argument(
        "--no-install",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    existing = read_runtime_features()
    current = {feature for feature in existing if feature in HARDWARE}

    if args.set is None:
        selected = interactive_selection(current)
        if selected is None:
            print("No changes made.")
            return 0
    else:
        selected = {item.strip() for item in args.set.split(",") if item.strip()}
        selected = expand_requirements(selected)

    try:
        validate_selection(selected)
        write_runtime_features(selected)
        enabled = [feature for feature in FEATURE_ORDER if feature in selected]
        print("Enabled hardware: " + (", ".join(enabled) if enabled else "none"))
        if not args.no_install:
            print("Synchronizing the Pixi runtime environment...")
            sync_runtime()
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        print(f"Configuration failed: {error}", file=sys.stderr)
        return 1

    print("BlueLab is ready. Start it with: pixi run server")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
