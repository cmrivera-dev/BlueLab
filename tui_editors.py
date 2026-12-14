# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""Small modal editors used by the server dashboard."""

from __future__ import annotations

from zoneinfo import available_timezones

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Select, Static

if __package__:
    from .base.server_config import (
        DRIVERS,
        InstrumentDefinition,
        MeasurementDefinition,
        ServerSettings,
    )
else:
    from base.server_config import (
        DRIVERS,
        InstrumentDefinition,
        MeasurementDefinition,
        ServerSettings,
    )


EDITOR_CSS = """
#editor-dialog, #confirmation-dialog {
    width: 68;
    max-width: 90%;
    height: auto;
    padding: 1 2;
    border: heavy #58a6ff;
    background: #161b22;
}

#confirmation-dialog {
    width: 60;
}

.editor-title {
    height: 1;
    margin-bottom: 1;
    color: #58a6ff;
    text-style: bold;
}

.field-label {
    height: 1;
    margin-top: 1;
    color: #8b949e;
}

#timezone-hint {
    height: 1;
    color: #6e7681;
    text-style: italic;
}

#remember-paused-state {
    margin-top: 1;
}

.editor-error {
    height: 1;
    margin-top: 1;
    color: #f85149;
}

.editor-actions {
    height: 3;
    margin-top: 1;
    align-horizontal: right;
}

.editor-actions Button {
    width: 12;
    min-width: 0;
    margin-left: 1;
}
"""


class EditorScreen(ModalScreen):
    CSS = EDITOR_CSS
    BINDINGS = [("escape", "cancel", "Cancel")]
    cancel_result = None

    def __init__(self) -> None:
        super().__init__()
        # Inline screen styles must outrank the dashboard's global ``Screen``
        # rule so the underlying interface remains visible through the modal.
        self.styles.align_horizontal = "center"
        self.styles.align_vertical = "middle"
        self.styles.background = "#010409 72%"
        self._dismiss_started = False

    def dismiss_once(self, result) -> None:
        if self._dismiss_started:
            return
        self._dismiss_started = True
        self.dismiss(result)

    def action_cancel(self) -> None:
        self.dismiss_once(self.cancel_result)

    def on_key(self, event: events.Key) -> None:
        if event.key not in {"left", "right"}:
            return
        focused = self.focused
        if not isinstance(focused, Button):
            return
        buttons = list(self.query(".editor-actions Button"))
        if focused not in buttons or len(buttons) < 2:
            return
        offset = -1 if event.key == "left" else 1
        buttons[(buttons.index(focused) + offset) % len(buttons)].focus()
        event.stop()
        event.prevent_default()

    @on(Button.Pressed, "#cancel")
    def cancel(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss_once(self.cancel_result)

    def show_error(self, message: str) -> None:
        self.query_one("#editor-error", Static).update(message)


class InstrumentEditor(EditorScreen):
    def __init__(self, current: InstrumentDefinition | None = None):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        current = self.current
        with Vertical(id="editor-dialog"):
            yield Static(
                "Edit instrument" if current else "Add instrument",
                classes="editor-title",
            )
            yield Static("Driver", classes="field-label")
            yield Select(
                [(spec.label, spec.key) for spec in DRIVERS.values()],
                value=current.driver if current else next(iter(DRIVERS)),
                allow_blank=False,
                id="driver",
                compact=True,
            )
            yield Static("Unique name", classes="field-label")
            yield Input(
                value=current.name if current else "",
                id="name",
                compact=True,
            )
            yield Static("Hardware address", classes="field-label")
            yield Input(
                value=current.address if current else "",
                id="address",
                compact=True,
            )
            yield Static("", id="editor-error", classes="editor-error")
            with Horizontal(classes="editor-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        name = self.query_one("#name", Input).value.strip()
        address = self.query_one("#address", Input).value.strip()
        driver = self.query_one("#driver", Select).value
        if not name:
            self.show_error("Instrument name is required.")
            return
        if not isinstance(driver, str) or driver not in DRIVERS:
            self.show_error("Select a valid driver.")
            return
        if not address and driver not in {"constant", "system_clock"}:
            self.show_error("Hardware address is required for this driver.")
            return
        measurements = list(self.current.measurements) if self.current else []
        settings = (
            dict(self.current.settings)
            if self.current and self.current.driver == driver
            else {}
        )
        self.dismiss_once(
            InstrumentDefinition(
                name=name,
                driver=driver,
                address=address,
                settings=settings,
                measurements=measurements,
            )
        )

    @on(Input.Submitted, "#address")
    def submit_address(self) -> None:
        self.save()


class MeasurementEditor(EditorScreen):
    def __init__(
        self,
        current: MeasurementDefinition | None = None,
        *,
        default_bucket: str = "Main",
    ):
        super().__init__()
        self.current = current
        self.default_bucket = default_bucket

    def compose(self) -> ComposeResult:
        current = self.current
        with Vertical(id="editor-dialog"):
            yield Static(
                "Edit measurement" if current else "Add measurement",
                classes="editor-title",
            )
            yield Static("Unique name", classes="field-label")
            yield Input(
                value=current.name if current else "",
                id="name",
                compact=True,
            )
            yield Static("Instrument query", classes="field-label")
            yield Input(
                value=current.query if current else "",
                id="query",
                compact=True,
            )
            yield Static("Interval in seconds", classes="field-label")
            yield Input(
                value=str(current.refresh_rate if current else 1.0),
                id="refresh-rate",
                compact=True,
            )
            yield Static("InfluxDB bucket", classes="field-label")
            yield Input(
                value=current.bucket if current else self.default_bucket,
                id="bucket",
                compact=True,
            )
            yield Static("", id="editor-error", classes="editor-error")
            with Horizontal(classes="editor-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        name = self.query_one("#name", Input).value.strip()
        query = self.query_one("#query", Input).value
        bucket = self.query_one("#bucket", Input).value.strip()
        try:
            refresh_rate = float(self.query_one("#refresh-rate", Input).value)
        except ValueError:
            self.show_error("Interval must be a number.")
            return
        if not name:
            self.show_error("Measurement name is required.")
            return
        if not query.strip():
            self.show_error("Instrument query is required.")
            return
        if refresh_rate < 0:
            self.show_error("Interval cannot be negative.")
            return
        if not bucket:
            self.show_error("InfluxDB bucket is required.")
            return
        self.dismiss_once(
            MeasurementDefinition(
                name=name,
                query=query,
                refresh_rate=refresh_rate,
                bucket=bucket,
                save_raw=self.current.save_raw if self.current else False,
                create_timestamp=(
                    self.current.create_timestamp if self.current else False
                ),
                conversion=self.current.conversion if self.current else None,
            )
        )

    @on(Input.Submitted, "#bucket")
    def submit_bucket(self) -> None:
        self.save()


class SettingsEditor(EditorScreen):
    def __init__(self, current: ServerSettings):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(id="editor-dialog"):
            yield Static("Settings", classes="editor-title")
            yield Static(
                "Default bucket for new measurements",
                classes="field-label",
            )
            yield Input(
                value=self.current.default_bucket,
                id="default-bucket",
                compact=True,
            )
            yield Static("Timestamp timezone", classes="field-label")
            yield Select(
                [
                    (timezone, timezone)
                    for timezone in sorted(available_timezones())
                ],
                value=self.current.timestamp_timezone,
                allow_blank=False,
                type_to_search=True,
                id="timestamp-timezone",
                compact=True,
            )
            yield Static("Open, then type a city to search.", id="timezone-hint")
            yield Checkbox(
                "Restore paused instruments and measurements on startup",
                value=self.current.remember_paused_state,
                id="remember-paused-state",
                compact=True,
            )
            yield Static("", id="editor-error", classes="editor-error")
            with Horizontal(classes="editor-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        default_bucket = self.query_one("#default-bucket", Input).value.strip()
        timestamp_timezone = self.query_one(
            "#timestamp-timezone",
            Select,
        ).value
        if not default_bucket:
            self.show_error("Default bucket is required.")
            return
        if not isinstance(timestamp_timezone, str):
            self.show_error("Select a timestamp timezone.")
            return
        try:
            settings = ServerSettings(
                default_bucket=default_bucket,
                timestamp_timezone=timestamp_timezone,
                remember_paused_state=self.query_one(
                    "#remember-paused-state",
                    Checkbox,
                ).value,
            )
        except ValueError as error:
            self.show_error(str(error))
            return
        self.dismiss_once(settings)

    @on(Input.Submitted, "#default-bucket")
    def submit_default_bucket(self) -> None:
        self.query_one("#timestamp-timezone", Select).focus()


class ConfirmationDialog(EditorScreen):
    """Reusable floating confirmation with an optional keyboard shortcut."""

    cancel_result = False

    def __init__(
        self,
        title: str,
        message: str,
        *,
        confirm_label: str,
        confirm_shortcut: str | None = None,
        confirm_id: str = "confirm",
    ) -> None:
        super().__init__()
        self.title = title
        self.message = message
        self.confirm_label = confirm_label
        self.confirm_shortcut = confirm_shortcut
        self.confirm_id = confirm_id

    def compose(self) -> ComposeResult:
        confirm_text = self.confirm_label
        if self.confirm_shortcut:
            confirm_text += f" ({self.confirm_shortcut})"
        with Vertical(id="confirmation-dialog"):
            yield Static(self.title, classes="editor-title")
            yield Static(self.message)
            with Horizontal(classes="editor-actions"):
                yield Button("Cancel (Esc)", id="cancel")
                yield Button(confirm_text, id=self.confirm_id, variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == self.confirm_id:
            event.stop()
            self.action_confirm()

    def action_confirm(self) -> None:
        self.dismiss_once(True)


class ConfirmRemove(ConfirmationDialog):
    def __init__(self, description: str):
        super().__init__(
            "Remove entry",
            f"Remove {description}? This cannot be undone.",
            confirm_label="Remove",
            confirm_id="remove",
        )


class ConfirmQuit(ConfirmationDialog):
    BINDINGS = [
        ("escape", "cancel", "Cancel"),
        ("q", "confirm", "Quit"),
    ]

    def __init__(self):
        super().__init__(
            "Quit BlueLab?",
            "Measurements are still running. Quit and stop the acquisition?",
            confirm_label="Quit",
            confirm_shortcut="q",
        )
