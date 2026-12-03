# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

"""Textual dashboard for a running BlueLab instrument server."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from time import monotonic
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Static

try:
    from .base.core import Instrument
except ImportError:  # Direct execution from a cloned BlueLab directory.
    from base.core import Instrument


logger = logging.getLogger(__name__)


STATE_STYLES = {
    "online": ("●", "bold #3fb950"),
    "degraded": ("●", "bold #d29922"),
    "reconnecting": ("◐", "bold #d29922"),
    "offline": ("●", "bold #f85149"),
    "idle": ("○", "#8b949e"),
    "paused": ("Ⅱ", "bold #8b949e"),
}


def state_label(state: str) -> Text:
    marker, style = STATE_STYLES.get(state, ("○", "#8b949e"))
    label = Text()
    label.append(f"{marker} {state}", style=style)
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


class ServerDashboard(App[None]):
    """Live status display for instruments and the ZeroMQ control service."""

    TITLE = "BlueLab server"
    SUB_TITLE = "Instrument status"
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("up,k", "cursor_up", "Previous instrument"),
        ("down,j", "cursor_down", "Next instrument"),
        ("c", "check", "Check connection"),
        ("r", "reconnect", "Reconnect"),
        ("shift+r", "reconnect_all", "Reconnect all"),
        ("p", "pause", "Pause or resume"),
        ("e", "auto_reconnect", "Enable or disable reconnect"),
        ("q", "quit", "Stop dashboard"),
    ]
    CSS = """
    Screen {
        min-width: 82;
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
        margin: 1;
    }

    #content {
        height: 1fr;
    }

    #instruments-panel {
        width: 1fr;
        height: 1fr;
        border: solid #30363d;
        border-title-color: #58a6ff;
    }

    #details-panel {
        width: 1fr;
        height: 10;
        margin-top: 1;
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

    #instrument-detail {
        height: 5;
    }

    #runtime-summary, #control-status {
        height: auto;
    }

    #runtime-summary {
        margin-top: 1;
    }

    #actions {
        dock: bottom;
        height: 1;
        align-horizontal: center;
        background: #161b22;
    }

    Button {
        width: 15;
        min-width: 0;
        height: 1;
        margin: 0 1;
        border: none;
        background: #21262d;
        color: #c9d1d9;
    }

    Button:focus {
        background: #1f6feb;
        color: #ffffff;
    }

    """

    def __init__(self, instruments, external_control=None) -> None:
        super().__init__()
        self.instruments: list[Instrument] = list(instruments)
        self.external_control = external_control
        self._started_at = monotonic()
        self._last_retry: dict[int, float] = {}
        self._last_health_check: dict[int, float] = {}
        self._active_reconnects: set[int] = set()
        self._active_health_checks: set[int] = set()
        self._worker_lock = threading.Lock()
        self._last_seen_refresh = 0.0
        self._last_seen_text: dict[int, str] = {}
        self._last_request_text = "—"

    def compose(self) -> ComposeResult:
        yield Static("BlueLab by Carlos RIVERA /  server status", id="title-bar")
        with Vertical(id="body"):
            with Vertical(id="content"):
                with Vertical(id="instruments-panel"):
                    yield DataTable(
                        id="instrument-table",
                        cursor_type="row",
                        zebra_stripes=True,
                    )
                with Vertical(id="details-panel"):
                    yield Static("No instrument selected.", id="instrument-detail")
                    yield Static("Server starting…", id="runtime-summary")
                    yield Static(
                        "External control not configured.",
                        id="control-status",
                    )
        with Horizontal(id="actions"):
            yield Button("Check (c)", id="check", compact=True, flat=True)
            yield Button("Reconnect (r)", id="reconnect", compact=True, flat=True)
            yield Button("Pause (p)", id="pause", compact=True, flat=True)
            yield Button("Auto retry (e)", id="auto-reconnect", compact=True, flat=True)
            yield Button("Close (q)", id="close", compact=True, flat=True)

    def on_mount(self) -> None:
        self.query_one("#instruments-panel", Vertical).border_title = "Instruments"
        self.query_one("#details-panel", Vertical).border_title = "Details"
        table = self.query_one("#instrument-table", DataTable)
        table.add_column("State", key="state", width=12)
        table.add_column("Instrument", key="instrument", width=18)
        table.add_column("Type", key="type", width=18)
        table.add_column("Address", key="address", width=28)
        for index, instrument in enumerate(self.instruments):
            snapshot = instrument.status_snapshot()
            last_seen = activity_age(snapshot.last_activity)
            self._last_seen_text[id(instrument)] = last_seen
            table.add_row(
                state_label(snapshot.state),
                instrument.name,
                type(instrument).__name__,
                str(instrument.id or "—"),
                key=str(index),
            )
        self.refresh_status()
        self.set_interval(0.5, self.refresh_status)
        table.focus()

    def refresh_status(self) -> None:
        table = self.query_one("#instrument-table", DataTable)
        now = monotonic()
        refresh_last_seen = now - self._last_seen_refresh >= 5
        if refresh_last_seen:
            self._last_seen_refresh = now

        for index, instrument in enumerate(self.instruments):
            snapshot = instrument.status_snapshot()
            row_key = str(index)
            table.update_cell(row_key, "state", state_label(snapshot.state))
            if refresh_last_seen:
                last_seen = activity_age(snapshot.last_activity)
                self._last_seen_text[id(instrument)] = last_seen
        self._update_detail()
        self._update_runtime_status(refresh_activity_ages=refresh_last_seen)
        self._schedule_background_actions()

    def _selected_instrument(self) -> Instrument | None:
        table = self.query_one("#instrument-table", DataTable)
        if not self.instruments or table.cursor_row >= len(self.instruments):
            return None
        return self.instruments[table.cursor_row]

    def _update_detail(self) -> None:
        instrument = self._selected_instrument()
        detail = self.query_one("#instrument-detail", Static)
        if instrument is None:
            detail.update("No instruments are registered.")
            for button_id in ("#check", "#reconnect", "#pause", "#auto-reconnect"):
                self.query_one(button_id, Button).disabled = True
            return

        snapshot = instrument.status_snapshot()
        check_button = self.query_one("#check", Button)
        reconnect_button = self.query_one("#reconnect", Button)
        pause_button = self.query_one("#pause", Button)
        auto_button = self.query_one("#auto-reconnect", Button)
        busy = snapshot.state == "reconnecting"
        check_button.disabled = not snapshot.health_check_supported or busy
        reconnect_button.disabled = not snapshot.reconnect_supported or busy
        pause_button.disabled = False
        auto_button.disabled = not snapshot.reconnect_supported
        pause_button.label = "Resume (p)" if snapshot.paused else "Pause (p)"
        auto_button.label = (
            f"Auto: {'on' if snapshot.auto_reconnect else 'off'} (e)"
        )
        error = snapshot.last_error or "None"
        retry_state = "on" if snapshot.auto_reconnect else "off"
        last_seen = self._last_seen_text.get(
            id(instrument),
            activity_age(snapshot.last_activity),
        )
        detail.update(
            f"Name: {instrument.name}    Type: {type(instrument).__name__}\n"
            f"Address: {instrument.id or '—'}\n"
            f"State: {snapshot.state}    Last seen: {last_seen}    "
            f"Auto retry: {retry_state} "
            f"({snapshot.reconnect_attempts}/{snapshot.max_reconnect_attempts})\n"
            f"Last error: {error}"
        )

    def _update_runtime_status(self, *, refresh_activity_ages: bool) -> None:
        states = [instrument.status_snapshot().state for instrument in self.instruments]
        online = states.count("online")
        offline = states.count("offline")
        degraded = states.count("degraded")
        reconnecting = states.count("reconnecting")
        paused = states.count("paused")
        self.query_one("#runtime-summary", Static).update(
            f"Server — instruments: {len(states)}  online: {online}  "
            f"offline: {offline}  degraded: {degraded}  "
            f"retrying: {reconnecting}  paused: {paused}"
        )

        target = self.query_one("#control-status", Static)
        if self.external_control is None:
            target.update("ZeroMQ: not configured")
            return
        snapshot = self.external_control.status_snapshot()
        if refresh_activity_ages:
            self._last_request_text = activity_age(snapshot["last_activity"])
        target.update(
            f"ZeroMQ: {snapshot['state']}  "
            f"last request: {self._last_request_text}  "
            f"error: {snapshot['last_error'] or 'none'}"
        )

    def _schedule_background_actions(self) -> None:
        now = monotonic()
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
                if now - previous >= 30:
                    self._last_health_check[key] = now
                    self._start_health_check(instrument)

    def on_data_table_row_highlighted(
        self, _event: DataTable.RowHighlighted
    ) -> None:
        self._update_detail()

    def action_cursor_up(self) -> None:
        self.query_one("#instrument-table", DataTable).action_cursor_up()

    def action_cursor_down(self) -> None:
        self.query_one("#instrument-table", DataTable).action_cursor_down()

    def action_check(self) -> None:
        instrument = self._selected_instrument()
        if instrument is not None and instrument.status_snapshot().state != "reconnecting":
            self._start_health_check(instrument)

    def action_reconnect(self) -> None:
        instrument = self._selected_instrument()
        if instrument is not None and instrument.status_snapshot().state != "reconnecting":
            instrument.reset_reconnect_attempts()
            self._start_reconnect(instrument, automatic=False)

    def action_reconnect_all(self) -> None:
        for instrument in self.instruments:
            snapshot = instrument.status_snapshot()
            if snapshot.state in {"offline", "degraded"}:
                instrument.reset_reconnect_attempts()
                self._start_reconnect(instrument, automatic=False)

    def action_pause(self) -> None:
        instrument = self._selected_instrument()
        if instrument is None:
            return
        if instrument.status_snapshot().paused:
            instrument.resume()
        else:
            instrument.pause()

    def action_auto_reconnect(self) -> None:
        instrument = self._selected_instrument()
        if instrument is None:
            return
        snapshot = instrument.status_snapshot()
        instrument.set_auto_reconnect(not snapshot.auto_reconnect)
        if not snapshot.auto_reconnect:
            instrument.reset_reconnect_attempts()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        actions = {
            "check": self.action_check,
            "reconnect": self.action_reconnect,
            "pause": self.action_pause,
            "auto-reconnect": self.action_auto_reconnect,
            "close": self.action_quit,
        }
        action = actions.get(event.button.id)
        if action is not None:
            action()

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
                    and snapshot.reconnect_attempts
                    >= snapshot.max_reconnect_attempts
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


def run_dashboard(instruments, external_control=None) -> None:
    """Run the status dashboard until the user presses ``q``."""
    logger.info("Starting server dashboard with %s instruments", len(instruments))
    try:
        ServerDashboard(instruments, external_control).run()
    except Exception:
        logger.exception("Server dashboard stopped because of an unhandled error")
        raise
    else:
        logger.info("Server dashboard closed normally")

