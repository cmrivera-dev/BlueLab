# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""Textual dashboard for a running BlueLab instrument server."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from time import monotonic
from typing import ClassVar

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, DataTable, ProgressBar, Static

if __package__:
    from .base.core import Instrument
    from .base.server_config import (
        DRIVERS,
        InstrumentDefinition,
        MeasurementDefinition,
        ServerConfiguration,
        ServerSettings,
        build_instrument,
        create_configured_measurement,
    )
    from .tui_editors import (
        ConfirmQuit,
        ConfirmRemove,
        InstrumentEditor,
        MeasurementEditor,
        SettingsEditor,
    )
else:  # Direct execution from a cloned BlueLab directory.
    from base.core import Instrument
    from base.server_config import (
        DRIVERS,
        InstrumentDefinition,
        MeasurementDefinition,
        ServerConfiguration,
        ServerSettings,
        build_instrument,
        create_configured_measurement,
    )
    from tui_editors import (
        ConfirmQuit,
        ConfirmRemove,
        InstrumentEditor,
        MeasurementEditor,
        SettingsEditor,
    )


logger = logging.getLogger(__name__)

HEALTH_CHECK_INTERVAL = 60
INFLUXDB_HEALTH_INTERVAL = 30


STATE_STYLES = {
    "online": ("●", "online", "bold #3fb950"),
    "degraded": ("●", "in error", "bold #d29922"),
    "reconnecting": ("◐", "retrying", "bold #d29922"),
    "offline": ("●", "offline", "bold #f85149"),
    "idle": ("○", "idle", "#8b949e"),
    "paused": ("Ⅱ", "paused", "bold #8b949e"),
}


def displayed_state(state: str) -> str:
    return STATE_STYLES.get(state, ("○", state, "#8b949e"))[1]


def state_label(state: str) -> Text:
    marker, name, style = STATE_STYLES.get(
        state,
        ("○", state, "#8b949e"),
    )
    label = Text()
    label.append(f"{marker} {name}", style=style)
    return label


def activity_age(timestamp: datetime | None) -> str:
    if timestamp is None:
        return "—"
    elapsed = max(0, int((datetime.now(timezone.utc) - timestamp).total_seconds()))
    if elapsed < 2:
        return "now"
    if elapsed < 60:
        return f"{elapsed} s ago"
    minutes, seconds = divmod(elapsed, 60)
    if minutes < 60:
        return f"{minutes} min {seconds:02d} s ago"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min ago"


def instrument_type_name(instrument: Instrument) -> str:
    driver = getattr(instrument, "configured_driver", None)
    if driver in DRIVERS:
        return DRIVERS[driver].class_name
    return type(instrument).__name__


def instrument_device_name(instrument: Instrument) -> str | None:
    identity = getattr(instrument, "device_identity", None)
    if not identity:
        return None
    parts = [part.strip() for part in identity.split(",")[:2]]
    return " ".join(part for part in parts if part) or identity


def measurement_state(measurement: dict) -> str:
    if measurement.get("paused", False):
        return "paused"
    return "running"


def bounded_column_width(
    header: str,
    values,
    *,
    minimum: int,
    maximum: int,
) -> int:
    longest = max(
        [cell_len(header), *(cell_len(str(value)) for value in values)],
    )
    return min(maximum, max(minimum, longest))


def resize_column(
    table: DataTable,
    key: str,
    header: str,
    values,
    *,
    minimum: int,
    maximum: int,
) -> None:
    width = bounded_column_width(
        header,
        values,
        minimum=minimum,
        maximum=maximum,
    )
    for column in table.ordered_columns:
        if column.key.value == key and column.width != width:
            column.width = width
            table.refresh(layout=True)
            return


class PaneTable(DataTable):
    """Data table that reports which dashboard pane received focus."""

    class Focused(Message):
        def __init__(self, pane: str) -> None:
            super().__init__()
            self.pane = pane

    def __init__(self, pane: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.pane = pane

    def on_focus(self) -> None:
        self.post_message(self.Focused(self.pane))


class ActionButton(Button):
    """Mouse button omitted from the pane-only Tab order."""

    can_focus = False


class ServerDashboard(App[None]):
    """Live status display for instruments and the ZeroMQ control service."""

    TITLE = "BlueLab server"
    SUB_TITLE = "Instrument status"
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("up,k", "cursor_up", "Previous entry"),
        ("down,j", "cursor_down", "Next entry"),
        ("tab", "switch_pane", "Switch pane"),
        ("a", "add_entry", "Add entry"),
        ("e", "edit_entry", "Edit entry"),
        ("x", "remove_entry", "Remove entry"),
        ("r", "reconnect", "Reconnect"),
        ("shift+r", "reconnect_all", "Reconnect all"),
        ("p", "pause", "Pause or resume"),
        ("s", "settings", "Settings"),
        ("q", "quit", "Stop dashboard"),
    ]
    CSS = """
    Screen {
        min-width: 100;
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

    #body {
        height: 1fr;
        margin: 0 1;
    }

    #content {
        height: 1fr;
    }

    #startup-panel {
        height: 2;
        padding: 0 1;
        background: #161b22;
    }

    #startup-status, #startup-progress {
        height: 1;
    }

    #instruments-panel {
        width: 3fr;
        height: 1fr;
        border: solid #30363d;
        border-title-color: #58a6ff;
    }

    #measurements-panel {
        width: 2fr;
        height: 1fr;
        margin-left: 1;
        border: solid #30363d;
        border-title-color: #58a6ff;
    }

    #instruments-panel.active-pane, #measurements-panel.active-pane {
        border: heavy #58a6ff;
        border-title-color: #f0f6fc;
        border-title-style: bold;
    }

    #details-panel {
        width: 1fr;
        height: 6;
        padding: 0 1;
        border: solid #30363d;
        border-title-color: #58a6ff;
    }

    #summary-panel {
        width: 1fr;
        height: 6;
        padding: 0 1;
        border: solid #30363d;
        border-title-color: #58a6ff;
    }

    DataTable {
        height: 1fr;
        background: #0d1117;
        color: #c9d1d9;
    }

    DataTable > .datatable--header {
        background: #161b22;
        color: #8b949e;
        text-style: bold;
    }

    DataTable > .datatable--cursor {
        background: #1f2937;
        color: #f0f6fc;
        text-style: bold;
    }

    #instrument-detail, #runtime-summary, #influxdb-status, #control-status {
        height: auto;
    }

    #influxdb-status {
        height: 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }

    #actions {
        dock: bottom;
        height: 1;
        background: #161b22;
    }

    #action-buttons {
        height: 1;
        align-horizontal: center;
    }

    Button {
        width: auto;
        min-width: 0;
        height: 1;
        line-pad: 1;
        margin: 0 1 0 0;
        border: none;
        background: #30363d;
        color: #f0f6fc;
        text-style: bold;
    }

    Button:focus {
        background: #1f6feb;
        color: #ffffff;
    }

    Button:hover {
        background: #484f58;
        color: #ffffff;
    }

    Button:disabled {
        background: #161b22;
        color: #484f58;
        text-style: none;
    }

    """

    def __init__(
        self,
        instruments,
        external_control=None,
        configuration: ServerConfiguration | None = None,
        load_instruments: bool = False,
        influxdb=None,
    ) -> None:
        super().__init__()
        self.instruments: list[Instrument] = (
            instruments if isinstance(instruments, list) else list(instruments)
        )
        self.external_control = external_control
        self.influxdb = influxdb
        self.configuration = configuration
        self._loading = load_instruments
        self._loading_cancelled = threading.Event()
        self._loader_thread: threading.Thread | None = None
        self._loading_total = (
            len(configuration.definitions)
            if load_instruments and configuration is not None
            else 0
        )
        self._active_pane = "instrument"
        self._measurement_instrument_id: int | None = None
        self._started_at = monotonic()
        self._last_retry: dict[int, float] = {}
        self._last_health_check: dict[int, float] = {}
        self._last_influx_check = self._started_at - INFLUXDB_HEALTH_INTERVAL
        self._active_reconnects: set[int] = set()
        self._active_health_checks: set[int] = set()
        self._influx_check_active = False
        self._worker_lock = threading.Lock()
        self._configuration_lock = threading.Lock()
        self._last_seen_refresh = 0.0
        self._last_seen_text: dict[int, str] = {}
        self._last_request_text = "—"
        self._last_influx_check_text = "—"

    def compose(self) -> ComposeResult:
        yield Static(
            "BlueLab by Carlos RIVERA | "
            "[link='https://github.com/cmrivera-dev/BlueLab']"
            "github.com/cmrivera-dev/BlueLab[/link] | Server status",
            id="title-bar",
        )
        with Vertical(id="body"):
            with Vertical(id="startup-panel"):
                yield Static("Preparing instruments…", id="startup-status")
                yield ProgressBar(
                    total=self._loading_total,
                    show_eta=False,
                    id="startup-progress",
                )
            with Horizontal(id="content"):
                with Vertical(id="instruments-panel"):
                    yield PaneTable(
                        "instrument",
                        id="instrument-table",
                        cursor_type="row",
                        zebra_stripes=True,
                    )
                with Vertical(id="measurements-panel"):
                    yield PaneTable(
                        "measurement",
                        id="measurement-table",
                        cursor_type="row",
                        zebra_stripes=True,
                    )
            with Vertical(id="details-panel"):
                yield Static("No instrument selected.", id="instrument-detail")
            with Vertical(id="summary-panel"):
                yield Static("Server starting…", id="runtime-summary")
                yield Static("InfluxDB: checking", id="influxdb-status")
                yield Static(
                    "External control not configured.",
                    id="control-status",
                )
        with Vertical(id="actions"):
            with Horizontal(id="action-buttons"):
                yield ActionButton("Add (a)", id="add-entry", compact=True, flat=True)
                yield ActionButton("Edit (e)", id="edit-entry", compact=True, flat=True)
                yield ActionButton(
                    "Remove (x)", id="remove-entry", compact=True, flat=True
                )
                yield ActionButton(
                    "Reconnect (r)", id="reconnect", compact=True, flat=True
                )
                yield ActionButton("Pause (p)", id="pause", compact=True, flat=True)
                yield ActionButton(
                    "Settings (s)", id="settings", compact=True, flat=True
                )
                yield ActionButton("Close (q)", id="close", compact=True, flat=True)

    def on_mount(self) -> None:
        self.query_one("#instruments-panel", Vertical).border_title = "Instruments"
        self.query_one("#measurements-panel", Vertical).border_title = "Measurements"
        self.query_one("#details-panel", Vertical).border_title = (
            "Details - Instrument"
        )
        self.query_one("#summary-panel", Vertical).border_title = "Summary"
        table = self.query_one("#instrument-table", DataTable)
        self._rebuild_instrument_table()
        self._sync_measurement_table(force=True)
        self.refresh_status()
        self.set_interval(0.5, self.refresh_status)
        table.focus()
        self._set_active_pane("instrument")
        if self._loading:
            self._start_instrument_loading()
        else:
            self.query_one("#startup-panel", Vertical).display = False

    def _start_instrument_loading(self) -> None:
        if self.configuration is None:
            self._finish_instrument_loading("No server configuration is available.")
            return

        definitions = list(self.configuration.definitions)
        progress = self.query_one("#startup-progress", ProgressBar)
        progress.update(total=len(definitions), progress=0)
        if not definitions:
            self._finish_instrument_loading()
            return

        def load() -> None:
            try:
                for index, definition in enumerate(definitions, start=1):
                    if self._loading_cancelled.is_set():
                        return
                    self.call_from_thread(
                        self._show_loading_instrument,
                        definition.name,
                        index,
                        len(definitions),
                    )
                    instrument = build_instrument(
                        definition,
                        self.configuration.settings.timestamp_timezone,
                        start_paused=self.configuration.instrument_starts_paused(
                            definition.name
                        ),
                        paused_measurements=self.configuration.paused_measurements_for(
                            definition.name
                        ),
                    )
                    if self._loading_cancelled.is_set():
                        for name in list(instrument.measurements):
                            instrument.stop_measurement(name)
                        instrument.close()
                        return
                    self.call_from_thread(
                        self._add_loaded_instrument,
                        instrument,
                        index,
                        len(definitions),
                    )
            except Exception as error:
                logger.exception("Unexpected instrument-loading error")
                if not self._loading_cancelled.is_set():
                    try:
                        self.call_from_thread(
                            self._finish_instrument_loading,
                            str(error),
                        )
                    except RuntimeError:
                        pass
                return
            if not self._loading_cancelled.is_set():
                try:
                    self.call_from_thread(self._finish_instrument_loading)
                except RuntimeError:
                    pass

        self._loader_thread = threading.Thread(
            target=load,
            name="instrument-loader",
            daemon=True,
        )
        self._loader_thread.start()

    def _show_loading_instrument(self, name: str, index: int, total: int) -> None:
        self.query_one("#startup-status", Static).update(
            f"Connecting instrument {index}/{total}: {name}"
        )

    def _add_loaded_instrument(
        self,
        instrument: Instrument,
        index: int,
        total: int,
    ) -> None:
        self.instruments.append(instrument)
        self.query_one("#startup-progress", ProgressBar).update(progress=index)
        self.query_one("#startup-status", Static).update(
            f"Loaded instrument {index}/{total}: {instrument.name}"
        )
        self._rebuild_instrument_table()
        self._sync_measurement_table(force=True)
        self.refresh_status()

    def _finish_instrument_loading(self, error: str | None = None) -> None:
        self._loading = False
        panel = self.query_one("#startup-panel", Vertical)
        if error:
            self.query_one("#startup-status", Static).update(
                f"Instrument loading failed: {error}"
            )
        else:
            panel.display = False
        self._update_detail()
        self._update_action_buttons()
        self._update_runtime_status(refresh_activity_ages=True)

    def on_unmount(self) -> None:
        self._loading_cancelled.set()

    def refresh_status(self) -> None:
        table = self.query_one("#instrument-table", DataTable)
        now = monotonic()
        refresh_last_seen = now - self._last_seen_refresh >= 5
        if refresh_last_seen:
            self._last_seen_refresh = now

        for instrument in self.instruments:
            snapshot = instrument.status_snapshot()
            row_key = str(id(instrument))
            table.update_cell(row_key, "state", state_label(snapshot.state))
            if refresh_last_seen:
                last_seen = activity_age(snapshot.last_activity)
                self._last_seen_text[id(instrument)] = last_seen
        resize_column(
            table,
            "state",
            "State",
            (
                state_label(instrument.status_snapshot().state).plain
                for instrument in self.instruments
            ),
            minimum=5,
            maximum=12,
        )
        self._sync_measurement_table()
        self._update_detail()
        self._update_action_buttons()
        self._update_runtime_status(refresh_activity_ages=refresh_last_seen)
        self._schedule_background_actions()

    def _rebuild_instrument_table(self) -> None:
        table = self.query_one("#instrument-table", DataTable)
        table.clear(columns=True)
        names = [instrument.name for instrument in self.instruments]
        types = [instrument_type_name(instrument) for instrument in self.instruments]
        addresses = [str(instrument.id or "—") for instrument in self.instruments]
        states = [
            state_label(instrument.status_snapshot().state).plain
            for instrument in self.instruments
        ]
        table.add_column(
            "State",
            key="state",
            width=bounded_column_width(
                "State",
                states,
                minimum=5,
                maximum=12,
            ),
        )
        table.add_column(
            "Instrument",
            key="instrument",
            width=bounded_column_width(
                "Instrument",
                names,
                minimum=10,
                maximum=28,
            ),
        )
        table.add_column(
            "Type",
            key="type",
            width=bounded_column_width(
                "Type",
                types,
                minimum=4,
                maximum=28,
            ),
        )
        table.add_column(
            "Address",
            key="address",
            width=bounded_column_width(
                "Address",
                addresses,
                minimum=7,
                maximum=42,
            ),
        )
        for instrument in self.instruments:
            snapshot = instrument.status_snapshot()
            self._last_seen_text[id(instrument)] = activity_age(snapshot.last_activity)
            table.add_row(
                state_label(snapshot.state),
                instrument.name,
                instrument_type_name(instrument),
                str(instrument.id or "—"),
                key=str(id(instrument)),
            )

    def _sync_measurement_table(self, *, force: bool = False) -> None:
        table = self.query_one("#measurement-table", DataTable)
        instrument = self._selected_instrument()
        instrument_id = id(instrument) if instrument is not None else None
        current_names = list(instrument.measurements) if instrument else []
        existing_names = [str(key.value) for key in table.rows]
        if (
            force
            or instrument_id != self._measurement_instrument_id
            or current_names != existing_names
        ):
            table.clear(columns=True)
            self._measurement_instrument_id = instrument_id
            entries = list(instrument.measurements.items()) if instrument else []
            names = [name for name, _ in entries]
            queries = [str(item.get("query", "")) for _, item in entries]
            intervals = [f"{item.get('refresh_rate', 1):g} s" for _, item in entries]
            table.add_column(
                "State",
                key="state",
                width=bounded_column_width(
                    "State",
                    (measurement_state(item) for _, item in entries),
                    minimum=5,
                    maximum=10,
                ),
            )
            table.add_column(
                "Measurement",
                key="measurement",
                width=bounded_column_width(
                    "Measurement",
                    names,
                    minimum=11,
                    maximum=28,
                ),
            )
            table.add_column(
                "Query",
                key="query",
                width=bounded_column_width(
                    "Query",
                    queries,
                    minimum=5,
                    maximum=36,
                ),
            )
            table.add_column(
                "Every",
                key="interval",
                width=bounded_column_width(
                    "Every",
                    intervals,
                    minimum=5,
                    maximum=12,
                ),
            )
            for (name, measurement), query, interval in zip(
                entries,
                queries,
                intervals,
            ):
                table.add_row(
                    measurement_state(measurement),
                    name,
                    query,
                    interval,
                    key=name,
                )
            return

        if instrument is not None:
            for name, measurement in instrument.measurements.items():
                table.update_cell(
                    name,
                    "state",
                    measurement_state(measurement),
                )
            resize_column(
                table,
                "state",
                "State",
                (
                    measurement_state(measurement)
                    for measurement in instrument.measurements.values()
                ),
                minimum=5,
                maximum=10,
            )

    def _selected_instrument(self) -> Instrument | None:
        table = self.query_one("#instrument-table", DataTable)
        if not self.instruments or table.cursor_row >= len(self.instruments):
            return None
        return self.instruments[table.cursor_row]

    def _selected_measurement(self) -> dict | None:
        instrument = self._selected_instrument()
        table = self.query_one("#measurement-table", DataTable)
        measurements = list(instrument.measurements.values()) if instrument else []
        if not measurements or table.cursor_row >= len(measurements):
            return None
        return measurements[table.cursor_row]

    def _update_detail(self) -> None:
        instrument = self._selected_instrument()
        detail = self.query_one("#instrument-detail", Static)
        if instrument is None:
            detail.update(
                "Waiting for instruments to load."
                if self._loading
                else "No instruments are registered."
            )
            for button_id in ("#reconnect", "#pause"):
                self.query_one(button_id, Button).disabled = True
            return

        snapshot = instrument.status_snapshot()
        reconnect_button = self.query_one("#reconnect", Button)
        pause_button = self.query_one("#pause", Button)
        busy = snapshot.state == "reconnecting"
        reconnect_button.disabled = not snapshot.reconnect_supported or busy
        last_seen = self._last_seen_text.get(
            id(instrument),
            activity_age(snapshot.last_activity),
        )
        device = instrument_device_name(instrument)
        instrument_heading = f"Instrument: {instrument.name}"
        if device is not None:
            instrument_heading += f" | Device: {device}"
        measurement = self._selected_measurement()
        if self._active_pane == "measurement" and measurement is None:
            pause_button.disabled = True
            pause_button.label = "Pause (p)"
            detail.update(
                f"{instrument_heading}\nNo measurement selected."
            )
            return
        if self._active_pane == "measurement" and measurement is not None:
            state = measurement_state(measurement)
            conversion = measurement.get("conversion_type")
            if conversion is None and measurement.get("has_conversion"):
                conversion = "python"
            pause_button.disabled = False
            pause_button.label = "Resume (p)" if state == "paused" else "Pause (p)"
            detail.update(
                f"{instrument_heading}\n"
                f"Measurement: {measurement['measurement']} | State: {state}\n"
                f"Query: {measurement.get('query', '')}\n"
                f"Interval: {measurement.get('refresh_rate', 1):g} s | "
                f"Bucket: {measurement.get('bucket', 'Main')} | "
                f"Conversion: {conversion or 'none'}"
            )
            return
        pause_button.disabled = False
        pause_button.label = "Resume (p)" if snapshot.paused else "Pause (p)"
        details = f"Name: {instrument.name} | Type: {instrument_type_name(instrument)}"
        if device is not None:
            details += f" | Device: {device}"
        details += (
            f"\nAddress: {instrument.id or '—'}\n"
            f"State: {displayed_state(snapshot.state)} | Last seen: {last_seen} | "
            f"Reconnect attempts: {snapshot.reconnect_attempts}/"
            f"{snapshot.max_reconnect_attempts}"
        )
        if snapshot.last_error:
            details += f"\nLast error: {snapshot.last_error}"
        detail.update(details)

    def _update_action_buttons(self) -> None:
        if self._loading:
            for button_id in (
                "#add-entry",
                "#edit-entry",
                "#remove-entry",
                "#reconnect",
                "#pause",
                "#settings",
            ):
                self.query_one(button_id, Button).disabled = True
            return
        instrument = self._selected_instrument()
        managed = (
            instrument is not None
            and self.configuration is not None
            and self.configuration.definition_for(instrument) is not None
        )
        measurement_selected = self._selected_measurement() is not None
        can_add = self.configuration is not None and (
            self._active_pane == "instrument" or managed
        )
        can_modify = managed and (
            self._active_pane == "instrument" or measurement_selected
        )
        self.query_one("#add-entry", Button).disabled = not can_add
        self.query_one("#edit-entry", Button).disabled = not can_modify
        self.query_one("#remove-entry", Button).disabled = not can_modify
        self.query_one("#settings", Button).disabled = self.configuration is None

    def _update_runtime_status(self, *, refresh_activity_ages: bool) -> None:
        states = [instrument.status_snapshot().state for instrument in self.instruments]
        online = states.count("online")
        offline = states.count("offline")
        in_error = states.count("degraded")
        reconnecting = states.count("reconnecting")
        idle = states.count("idle")
        paused_instruments = states.count("paused")
        measurement_states = [
            measurement_state(measurement)
            for instrument in self.instruments
            for measurement in instrument.measurements.values()
        ]
        self.query_one("#runtime-summary", Static).update(
            f"Instruments: {len(states)} | online: {online} | offline: {offline} | "
            f"in error: {in_error} | retrying: {reconnecting} | "
            f"paused: {paused_instruments} | idle: {idle}\n"
            f"Measurements: {len(measurement_states)} | "
            f"running: {measurement_states.count('running')} | "
            f"paused: {measurement_states.count('paused')}"
        )

        influx_target = self.query_one("#influxdb-status", Static)
        if self.influxdb is None:
            influx_target.update("InfluxDB: not configured")
        else:
            influx_snapshot = self.influxdb.status_snapshot()
            if refresh_activity_ages:
                self._last_influx_check_text = activity_age(
                    influx_snapshot["last_check"]
                )
            influx_target.update(
                f"InfluxDB: {influx_snapshot['state']} | "
                f"last check: {self._last_influx_check_text} | "
                f"error: {influx_snapshot['last_error'] or 'none'}"
            )

        target = self.query_one("#control-status", Static)
        if self.external_control is None:
            target.update("ZeroMQ: not configured")
            return
        snapshot = self.external_control.status_snapshot()
        if refresh_activity_ages:
            self._last_request_text = activity_age(snapshot["last_activity"])
        target.update(
            f"ZeroMQ: {snapshot['state']} | "
            f"last request: {self._last_request_text} | "
            f"error: {snapshot['last_error'] or 'none'}"
        )

    def _schedule_background_actions(self) -> None:
        now = monotonic()
        if (
            self.influxdb is not None
            and now - self._last_influx_check >= INFLUXDB_HEALTH_INTERVAL
        ):
            self._last_influx_check = now
            self._start_influxdb_health_check()
        if self._loading:
            return
        for instrument in self.instruments:
            key = id(instrument)
            snapshot = instrument.status_snapshot()
            if snapshot.paused:
                continue

            if (
                snapshot.state == "offline"
                and snapshot.reconnect_supported
                and snapshot.auto_reconnect
                and snapshot.reconnect_attempts < snapshot.max_reconnect_attempts
            ):
                retry_delay = min(30, 5 * (2**snapshot.reconnect_attempts))
                previous = self._last_retry.get(key, self._started_at)
                if now - previous >= retry_delay:
                    self._last_retry[key] = now
                    self._start_reconnect(instrument, automatic=True)

            # Successful measurements already provide a stronger liveness
            # signal. Avoid injecting generic probes into active acquisition
            # protocols such as triggered frequency counters.
            if (
                snapshot.state == "online"
                and snapshot.health_check_supported
                and not instrument.measurements
            ):
                previous = self._last_health_check.get(key, self._started_at)
                if now - previous >= HEALTH_CHECK_INTERVAL:
                    self._last_health_check[key] = now
                    self._start_health_check(instrument)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        if event.data_table.has_focus:
            self._active_pane = (
                "measurement"
                if event.data_table.id == "measurement-table"
                else "instrument"
            )
        if event.data_table.id == "instrument-table":
            self._sync_measurement_table(force=True)
        self._update_detail()
        self._update_action_buttons()

    def on_pane_table_focused(self, event: PaneTable.Focused) -> None:
        self._set_active_pane(event.pane)

    def _set_active_pane(self, pane: str) -> None:
        self._active_pane = pane
        instrument_panel = self.query_one("#instruments-panel", Vertical)
        measurement_panel = self.query_one("#measurements-panel", Vertical)
        if pane == "measurement":
            instrument_panel.remove_class("active-pane")
            measurement_panel.add_class("active-pane")
            instrument_panel.border_title = "Instruments"
            measurement_panel.border_title = "▶ MEASUREMENTS — ACTIVE"
            self.query_one("#details-panel", Vertical).border_title = (
                "Details - Measurements"
            )
        else:
            measurement_panel.remove_class("active-pane")
            instrument_panel.add_class("active-pane")
            measurement_panel.border_title = "Measurements"
            instrument_panel.border_title = "▶ INSTRUMENTS — ACTIVE"
            self.query_one("#details-panel", Vertical).border_title = (
                "Details - Instrument"
            )
        self._update_detail()
        self._update_action_buttons()

    def action_cursor_up(self) -> None:
        self._active_table().action_cursor_up()

    def action_cursor_down(self) -> None:
        self._active_table().action_cursor_down()

    def _active_table(self) -> DataTable:
        table_id = (
            "#measurement-table"
            if self._active_pane == "measurement"
            else "#instrument-table"
        )
        return self.query_one(table_id, DataTable)

    def action_switch_pane(self) -> None:
        pane = "measurement" if self._active_pane == "instrument" else "instrument"
        self._set_active_pane(pane)
        self._active_table().focus()

    def action_add_entry(self) -> None:
        if self._loading:
            return
        if self.configuration is None:
            self.notify(
                "Python-defined servers are edited in their Python file.",
                severity="warning",
            )
            return
        if self._active_pane == "instrument":
            self.push_screen(InstrumentEditor(), self._add_instrument)
            return
        instrument = self._selected_instrument()
        if instrument is None or self.configuration.definition_for(instrument) is None:
            self.notify(
                "Measurements can only be added to TOML-managed instruments.",
                severity="warning",
            )
            return
        settings = getattr(self.configuration, "settings", ServerSettings())
        self.push_screen(
            MeasurementEditor(
                default_bucket=settings.default_bucket,
            ),
            lambda result: self._add_measurement(instrument, result),
        )

    def action_settings(self) -> None:
        if self._loading:
            return
        if self.configuration is None:
            self.notify(
                "Python-defined servers do not have TOML-backed settings.",
                severity="warning",
            )
            return
        self.push_screen(
            SettingsEditor(self.configuration.settings),
            self._replace_settings,
        )

    def action_edit_entry(self) -> None:
        if self._loading:
            return
        if self.configuration is None:
            self.notify(
                "Python-defined entries must be edited in their Python file.",
                severity="warning",
            )
            return
        instrument = self._selected_instrument()
        if instrument is None:
            return
        definition = self.configuration.definition_for(instrument)
        if definition is None:
            self.notify(
                "This instrument is defined by Python and is read-only here.",
                severity="warning",
            )
            return
        if self._active_pane == "instrument":
            self.push_screen(
                InstrumentEditor(definition),
                lambda result: self._edit_instrument(instrument, result),
            )
            return
        measurement = self._selected_measurement()
        if measurement is None:
            return
        current = next(
            (
                item
                for item in definition.measurements
                if item.name == measurement["measurement"]
            ),
            None,
        )
        if current is None:
            self.notify(
                "The selected measurement is missing from server.toml.",
                severity="error",
            )
            return
        self.push_screen(
            MeasurementEditor(current),
            lambda result: self._edit_measurement(instrument, current.name, result),
        )

    def action_remove_entry(self) -> None:
        if self._loading:
            return
        if self.configuration is None:
            self.notify(
                "Python-defined entries must be removed from their Python file.",
                severity="warning",
            )
            return
        instrument = self._selected_instrument()
        if instrument is None or self.configuration.definition_for(instrument) is None:
            self.notify(
                "This instrument is defined by Python and is read-only here.",
                severity="warning",
            )
            return
        if self._active_pane == "instrument":
            self.push_screen(
                ConfirmRemove(f"instrument '{instrument.name}'"),
                lambda confirmed: (
                    self._remove_instrument(instrument) if confirmed else None
                ),
            )
            return
        measurement = self._selected_measurement()
        if measurement is None:
            return
        name = measurement["measurement"]
        self.push_screen(
            ConfirmRemove(f"measurement '{name}'"),
            lambda confirmed: (
                self._remove_measurement(instrument, name) if confirmed else None
            ),
        )

    def _run_configuration_change(self, operation, on_success) -> None:
        def worker() -> None:
            try:
                with self._configuration_lock:
                    result = operation()
            except Exception as error:
                logger.exception("Configuration change failed")
                self.call_from_thread(
                    self.notify,
                    str(error),
                    severity="error",
                )
            else:
                self.call_from_thread(on_success, result)

        threading.Thread(
            target=worker,
            name="configuration-change",
            daemon=True,
        ).start()

    def _replace_settings(self, settings: ServerSettings | None) -> None:
        if settings is None or self.configuration is None:
            return
        self._run_configuration_change(
            lambda: self.configuration.replace_settings(settings),
            self._finish_settings_change,
        )

    def _finish_settings_change(self, settings: ServerSettings) -> None:
        if self.configuration is not None:
            for instrument in self.instruments:
                if self.configuration.definition_for(instrument) is not None:
                    instrument.set_timestamp_timezone(settings.timestamp_timezone)
        self._save_paused_state()
        self.notify(
            f"Default bucket: {settings.default_bucket} | "
            f"Timestamp timezone: {settings.timestamp_timezone} | "
            f"Remember paused: {'on' if settings.remember_paused_state else 'off'}"
        )

    def _add_instrument(self, definition: InstrumentDefinition | None) -> None:
        if definition is None or self.configuration is None:
            return
        self._run_configuration_change(
            lambda: self.configuration.add_instrument(definition),
            self._finish_add_instrument,
        )

    def _finish_add_instrument(self, instrument: Instrument) -> None:
        self.instruments.append(instrument)
        self._rebuild_instrument_table()
        self._sync_measurement_table(force=True)
        self.notify(f"Added {instrument.name}")

    def _edit_instrument(
        self,
        instrument: Instrument,
        replacement: InstrumentDefinition | None,
    ) -> None:
        if replacement is None or self.configuration is None:
            return
        was_paused = instrument.status_snapshot().paused
        paused_measurements = {
            name
            for name, measurement in instrument.measurements.items()
            if measurement.get("paused", False)
        }

        def replace() -> Instrument:
            self.configuration.replace_instrument(
                instrument.name,
                replacement,
            )
            self._stop_instrument(instrument)
            return build_instrument(
                replacement,
                self.configuration.settings.timestamp_timezone,
                start_paused=was_paused,
                paused_measurements=paused_measurements,
            )

        self._run_configuration_change(
            replace,
            lambda new_instrument: self._finish_replace_instrument(
                instrument,
                new_instrument,
            ),
        )

    def _finish_replace_instrument(
        self,
        previous: Instrument,
        replacement: Instrument,
    ) -> None:
        index = self.instruments.index(previous)
        self.instruments[index] = replacement
        self._measurement_instrument_id = None
        self._rebuild_instrument_table()
        self._sync_measurement_table(force=True)
        self._save_paused_state()
        self.notify(f"Updated {replacement.name}")

    def _remove_instrument(self, instrument: Instrument) -> None:
        if self.configuration is None:
            return

        def remove() -> Instrument:
            self.configuration.remove_instrument(instrument.name)
            self._stop_instrument(instrument)
            return instrument

        self._run_configuration_change(remove, self._finish_remove_instrument)

    def _finish_remove_instrument(self, instrument: Instrument) -> None:
        self.instruments.remove(instrument)
        self._measurement_instrument_id = None
        self._rebuild_instrument_table()
        self._sync_measurement_table(force=True)
        self._save_paused_state()
        self.notify(f"Removed {instrument.name}")

    @staticmethod
    def _stop_instrument(instrument: Instrument) -> None:
        for name in list(instrument.measurements):
            instrument.stop_measurement(name)
        try:
            instrument.close()
        except Exception as error:
            logger.warning("Error closing %s: %s", instrument.name, error)

    def _add_measurement(
        self,
        instrument: Instrument,
        definition: MeasurementDefinition | None,
    ) -> None:
        if definition is None or self.configuration is None:
            return

        def add() -> MeasurementDefinition:
            self.configuration.add_measurement(instrument.name, definition)
            create_configured_measurement(
                instrument,
                definition,
                self.configuration.settings.timestamp_timezone,
            )
            return definition

        self._run_configuration_change(add, self._finish_measurement_change)

    def _edit_measurement(
        self,
        instrument: Instrument,
        current_name: str,
        replacement: MeasurementDefinition | None,
    ) -> None:
        if replacement is None or self.configuration is None:
            return
        was_paused = bool(
            instrument.measurements.get(current_name, {}).get("paused", False)
        )

        def replace() -> MeasurementDefinition:
            self.configuration.replace_measurement(
                instrument.name,
                current_name,
                replacement,
            )
            instrument.stop_measurement(current_name)
            create_configured_measurement(
                instrument,
                replacement,
                self.configuration.settings.timestamp_timezone,
                start_paused=was_paused,
            )
            return replacement

        self._run_configuration_change(replace, self._finish_measurement_change)

    def _remove_measurement(self, instrument: Instrument, name: str) -> None:
        if self.configuration is None:
            return

        def remove() -> str:
            self.configuration.remove_measurement(instrument.name, name)
            instrument.stop_measurement(name)
            return name

        self._run_configuration_change(remove, self._finish_measurement_change)

    def _finish_measurement_change(self, result) -> None:
        self._sync_measurement_table(force=True)
        self._save_paused_state()
        self.notify(
            f"Updated measurement configuration: {getattr(result, 'name', result)}"
        )

    def action_reconnect(self) -> None:
        if self._loading:
            return
        instrument = self._selected_instrument()
        if (
            instrument is not None
            and instrument.status_snapshot().state != "reconnecting"
        ):
            instrument.reset_reconnect_attempts()
            self._start_reconnect(instrument, automatic=False)

    def action_reconnect_all(self) -> None:
        if self._loading:
            return
        for instrument in self.instruments:
            snapshot = instrument.status_snapshot()
            if snapshot.state in {"offline", "degraded"}:
                instrument.reset_reconnect_attempts()
                self._start_reconnect(instrument, automatic=False)

    def action_pause(self) -> None:
        if self._loading:
            return
        instrument = self._selected_instrument()
        if instrument is None:
            return
        if self._active_pane == "measurement":
            measurement = self._selected_measurement()
            if measurement is None:
                return
            name = measurement["measurement"]
            if measurement.get("paused", False):
                instrument.resume_measurement(name)
            else:
                instrument.pause_measurement(name)
            self._save_paused_state()
            return
        if instrument.status_snapshot().paused:
            instrument.resume()
        else:
            instrument.pause()
        self._save_paused_state()

    def _save_paused_state(self) -> None:
        if self.configuration is None:
            return
        try:
            self.configuration.save_paused_state(self.instruments)
        except OSError as error:
            logger.exception("Could not save paused state")
            self.notify(str(error), severity="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        actions = {
            "add-entry": self.action_add_entry,
            "edit-entry": self.action_edit_entry,
            "remove-entry": self.action_remove_entry,
            "reconnect": self.action_reconnect,
            "pause": self.action_pause,
            "settings": self.action_settings,
            "close": self.action_quit,
        }
        action = actions.get(event.button.id)
        if action is not None:
            action()

    def action_quit(self) -> None:
        if self._has_active_acquisition():
            self.push_screen(ConfirmQuit(), self._finish_quit_if_confirmed)
            return
        self._finish_quit()

    def _has_active_acquisition(self) -> bool:
        for instrument in self.instruments:
            if instrument.status_snapshot().paused:
                continue
            if any(
                measurement.get("is_measuring", False)
                and not measurement.get("paused", False)
                for measurement in instrument.measurements.values()
            ):
                return True
        return False

    def _finish_quit_if_confirmed(self, confirmed: bool) -> None:
        if confirmed:
            self._finish_quit()

    def _finish_quit(self) -> None:
        self._loading_cancelled.set()
        self.exit()

    def _start_reconnect(self, instrument: Instrument, *, automatic: bool) -> None:
        snapshot = instrument.status_snapshot()
        if not snapshot.reconnect_supported or snapshot.state == "reconnecting":
            return
        key = id(instrument)
        with self._worker_lock:
            if key in self._active_reconnects:
                return
            self._active_reconnects.add(key)

        def reconnect() -> None:
            try:
                instrument.reconnect(automatic=automatic)
            except Exception:
                snapshot = instrument.status_snapshot()
                logger.exception(
                    "Reconnect failed for %s (%s/%s)",
                    instrument.name,
                    snapshot.reconnect_attempts,
                    snapshot.max_reconnect_attempts,
                )
                if (
                    automatic
                    and snapshot.reconnect_attempts >= snapshot.max_reconnect_attempts
                ):
                    logger.error(
                        "Automatic reconnect limit reached for %s; "
                        "the server will continue without it",
                        instrument.name,
                    )
            finally:
                with self._worker_lock:
                    self._active_reconnects.discard(key)

        threading.Thread(
            target=reconnect,
            name=f"reconnect-{instrument.name}",
            daemon=True,
        ).start()

    def _start_health_check(self, instrument: Instrument) -> None:
        health_check = getattr(instrument, "health_check", None)
        if not callable(health_check):
            return
        key = id(instrument)
        with self._worker_lock:
            if key in self._active_health_checks:
                return
            self._active_health_checks.add(key)

        def check() -> None:
            try:
                health_check()
            except Exception as error:
                instrument.mark_offline(error)
                logger.warning("Health check failed for %s: %s", instrument.name, error)
            finally:
                with self._worker_lock:
                    self._active_health_checks.discard(key)

        threading.Thread(
            target=check,
            name=f"health-{instrument.name}",
            daemon=True,
        ).start()

    def _start_influxdb_health_check(self) -> None:
        health_check = getattr(self.influxdb, "health_check", None)
        if not callable(health_check):
            return
        with self._worker_lock:
            if self._influx_check_active:
                return
            self._influx_check_active = True

        def check() -> None:
            try:
                health_check()
            except Exception:
                logger.exception("Unexpected InfluxDB health-check failure")
            finally:
                with self._worker_lock:
                    self._influx_check_active = False

        threading.Thread(
            target=check,
            name="health-influxdb",
            daemon=True,
        ).start()


def run_dashboard(
    instruments,
    external_control=None,
    configuration: ServerConfiguration | None = None,
    load_instruments: bool = False,
) -> None:
    """Run the status dashboard until the user presses ``q``."""
    logger.info("Starting server dashboard with %s instruments", len(instruments))
    try:
        ServerDashboard(
            instruments,
            external_control,
            configuration,
            load_instruments=load_instruments,
            influxdb=Instrument.influxdb_client,
        ).run()
    except Exception:
        logger.exception("Server dashboard stopped because of an unhandled error")
        raise
    else:
        logger.info("Server dashboard closed normally")
