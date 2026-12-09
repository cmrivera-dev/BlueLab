# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""Configure BlueLab's Pixi runtime environment for the selected hardware."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Checkbox, Static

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
        "packages": "pylablib and pyft232",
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


def hardware_label(feature: str, selected: bool) -> Text:
    """Build a compact, unambiguous label for a hardware option."""
    details = HARDWARE[feature]
    label = Text()
    label.append(
        "[x]" if selected else "[ ]",
        style="bold #3fb950" if selected else "#8b949e",
    )
    label.append(f"  {details['label']}")
    if details.get("windows_only", False):
        label.append("  Windows only", style="#8b949e")
    return label


class DriverCheckbox(Checkbox):
    """Checkbox whose state is rendered by the explicit marker in its label."""

    BUTTON_LEFT = ""
    BUTTON_INNER = ""
    BUTTON_RIGHT = ""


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


class HardwareConfigurator(App[set[str] | None]):
    """Terminal user interface for selecting optional hardware support."""

    TITLE = "BlueLab hardware configuration"
    SUB_TITLE = "Select only the drivers required by this experiment"
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("up,k", "focus_previous", "Previous driver"),
        ("down,j", "focus_next", "Next driver"),
        ("a", "apply", "Apply"),
        ("q", "cancel", "Cancel"),
    ]
    CSS = """
    Screen {
        min-width: 78;
        background: #0d1117;
        color: #c9d1d9;
    }

    #title-bar {
        dock: top;
        height: 1;
        padding: 0 1;
        background: #161b22;
        color: #58a6ff;
        text-style: bold;
    }

    #content {
        height: 1fr;
        margin: 1;
    }

    #drivers {
        width: 3fr;
        border: solid #30363d;
        border-title-color: #58a6ff;
        padding: 0 1;
        scrollbar-color: #30363d;
        scrollbar-color-hover: #58a6ff;
        scrollbar-color-active: #58a6ff;
    }

    #details {
        width: 2fr;
        margin-left: 1;
        border: solid #30363d;
        border-title-color: #58a6ff;
        padding: 0 1;
    }

    .section-title {
        height: 1;
        margin-top: 1;
        color: #8b949e;
        text-style: bold;
    }

    #core-list {
        height: auto;
    }

    Checkbox {
        height: 1;
        margin: 0;
        padding: 0 1;
    }

    Checkbox:focus {
        background: #1f2937;
        color: #f0f6fc;
        text-style: bold;
    }

    .toggle--button, .toggle--button-on {
        color: transparent;
    }

    #status {
        height: auto;
        margin-top: 1;
        color: #3fb950;
    }

    #actions {
        dock: bottom;
        height: 1;
        align-horizontal: center;
        background: #161b22;
    }

    Button {
        width: 14;
        min-width: 0;
        height: 1;
        margin: 0 1;
        border: none;
    }

    #apply {
        background: #238636;
        color: #ffffff;
    }

    #cancel {
        background: #21262d;
        color: #c9d1d9;
    }
    """

    def __init__(self, current: set[str]) -> None:
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        yield Static("BlueLab  /  hardware configuration", id="title-bar")
        with Horizontal(id="content"):
            with VerticalScroll(id="drivers"):
                for feature in FEATURE_ORDER:
                    details = HARDWARE[feature]
                    windows_only = details.get("windows_only", False)
                    yield DriverCheckbox(
                        hardware_label(feature, feature in self.current),
                        value=feature in self.current,
                        id=f"feature-{feature}",
                        disabled=windows_only and sys.platform != "win32",
                        tooltip=details["packages"],
                        compact=True,
                        button_first=False,
                    )
            with Vertical(id="details"):
                yield Static("Always available", classes="section-title")
                yield Static(
                    "• InfluxDB logging\n"
                    "• NumPy processing\n"
                    "• ZeroMQ control",
                    id="core-list",
                )
                yield Static("Selection", classes="section-title")
                yield Static(
                    "Choose only the drivers used by this experiment. "
                    "Applying installs new packages and removes packages that "
                    "are no longer required.\n\n"
                    "↑/↓    move\nSpace  toggle\nA      apply\nQ      cancel"
                )
                yield Static("No optional drivers selected.", id="status")
        with Horizontal(id="actions"):
            yield Button("Apply  [a]", id="apply", compact=True, flat=True)
            yield Button("Cancel [q]", id="cancel", compact=True, flat=True)

    def on_mount(self) -> None:
        drivers = self.query_one("#drivers", VerticalScroll)
        drivers.border_title = "Drivers"
        self.query_one("#details", Vertical).border_title = "About"
        first_enabled = next(
            checkbox for checkbox in self.query(Checkbox) if not checkbox.disabled
        )
        first_enabled.focus()
        self.update_status()

    def selected_features(self) -> set[str]:
        return {
            feature
            for feature in FEATURE_ORDER
            if self.query_one(f"#feature-{feature}", Checkbox).value
        }

    def update_status(self, message: str | None = None) -> None:
        selected = self.selected_features()
        if message is None:
            if selected:
                names = ", ".join(
                    HARDWARE[feature]["label"]
                    for feature in FEATURE_ORDER
                    if feature in selected
                )
                message = f"Selected: {names}"
            else:
                message = "No optional drivers selected."
        self.query_one("#status", Static).update(message)

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        feature = event.checkbox.id.removeprefix("feature-")
        event.checkbox.label = hardware_label(feature, event.value)
        if event.checkbox.id == "feature-pm100" and event.value:
            visa = self.query_one("#feature-visa", Checkbox)
            if not visa.value:
                visa.value = True
                self.update_status("VISA enabled automatically for the PM100 driver.")
                return
        self.update_status()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "apply":
            self.action_apply()
        elif event.button.id == "cancel":
            self.action_cancel()

    def action_apply(self) -> None:
        selected = expand_requirements(self.selected_features())
        try:
            validate_selection(selected)
        except ValueError as error:
            self.update_status(str(error))
            return
        self.exit(selected)

    def action_cancel(self) -> None:
        self.exit(None)


def interactive_selection(current: set[str]) -> set[str] | None:
    return HardwareConfigurator(current).run()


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
