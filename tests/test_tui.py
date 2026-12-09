# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

import asyncio
import threading
import time

from textual.app import App
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, DataTable, Input, Static

from base.core import Instrument
from base.server_config import (
    ConversionDefinition,
    InstrumentDefinition,
    MeasurementDefinition,
)
from server_tui import HEALTH_CHECK_INTERVAL, ServerDashboard
from tui_editors import ConfirmRemove, InstrumentEditor, MeasurementEditor


class Sink:
    def log_data(self, *args, **kwargs):
        pass


class FakeInstrument(Instrument):
    influxdb_client = Sink()

    def __init__(self, name="meter", address="TEST::1"):
        super().__init__(name, address)
        self.read_count = 0
        self.connect_count = 0

    def read(self, query):
        self.read_count += 1
        return 1

    def connect(self):
        self.connect_count += 1

    def health_check(self):
        return True

    def close(self):
        pass


class ConfigurationStub:
    def __init__(self):
        self.definition = InstrumentDefinition(
            name="meter",
            driver="visa",
            address="TEST::1",
            measurements=[
                MeasurementDefinition(
                    name="reading",
                    query="READ?",
                    refresh_rate=1,
                    bucket="Main",
                )
            ],
        )
        self.definitions = [self.definition]

    def definition_for(self, instrument):
        return self.definition if instrument.name == self.definition.name else None


class EditorHost(App):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.result = "pending"

    def on_mount(self):
        self.push_screen(self.editor, self._save_result)

    def _save_result(self, result):
        self.result = result


def make_dashboard():
    instrument = FakeInstrument()
    instrument.create_measurement("reading", "READ?", refresh_rate=1)
    app = ServerDashboard([instrument], configuration=ConfigurationStub())
    return app, instrument


def stop_instrument(instrument):
    for name in list(instrument.measurements):
        instrument.stop_measurement(name)


def test_health_check_interval_is_one_minute():
    assert HEALTH_CHECK_INTERVAL == 60


def test_dashboard_loads_instruments_incrementally(monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def build(_definition):
        started.set()
        release.wait(timeout=2)
        return FakeInstrument()

    monkeypatch.setattr("server_tui.build_instrument", build)

    async def scenario():
        instruments = []
        app = ServerDashboard(
            instruments,
            configuration=ConfigurationStub(),
            load_instruments=True,
        )
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                deadline = time.monotonic() + 1
                while not started.is_set() and time.monotonic() < deadline:
                    await pilot.pause(0.01)

                assert started.is_set()
                assert app._loading
                assert app.query_one("#startup-panel", Vertical).display
                assert "Connecting instrument 1/1" in str(
                    app.query_one("#startup-status", Static).render()
                )
                for button_id in (
                    "#add-entry",
                    "#edit-entry",
                    "#remove-entry",
                    "#reconnect",
                    "#pause",
                ):
                    assert app.query_one(button_id, Button).disabled
                assert not app.query_one("#close", Button).disabled
                assert app.query_one("#instrument-table", DataTable).row_count == 0

                release.set()
                deadline = time.monotonic() + 1
                while app._loading and time.monotonic() < deadline:
                    await pilot.pause(0.01)

                assert not app._loading
                assert instruments and instruments[0].name == "meter"
                assert app.query_one("#instrument-table", DataTable).row_count == 1
                assert not app.query_one("#startup-panel", Vertical).display
        finally:
            release.set()

    asyncio.run(scenario())


def test_details_summary_and_columns_follow_the_active_pane():
    async def scenario():
        app, instrument = make_dashboard()
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                details = app.query_one("#details-panel", Vertical)
                summary = app.query_one("#summary-panel", Vertical)
                runtime_summary = app.query_one("#runtime-summary", Static)
                reconnect_button = app.query_one("#reconnect", Button)
                instrument_table = app.query_one("#instrument-table", DataTable)
                measurement_table = app.query_one("#measurement-table", DataTable)

                assert details.border_title == "Details - Instrument"
                assert summary.border_title == "Summary"
                assert runtime_summary.parent is summary
                summary_text = str(runtime_summary.render())
                assert "Instruments:" in summary_text
                assert "Measurements:" in summary_text
                assert "stopped" not in summary_text
                assert str(reconnect_button.label) == "Reconnect (r)"
                assert reconnect_button.styles.width.value == 16
                assert (
                    reconnect_button.size.width
                    - 2 * reconnect_button.styles.line_pad
                    >= len(str(reconnect_button.label))
                )
                assert instrument_table.ordered_columns[0].width <= 9
                assert measurement_table.ordered_columns[0].width == len("running")

                await pilot.press("tab")
                assert details.border_title == "Details - Measurements"
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_add_and_edit_target_the_active_pane():
    async def scenario():
        app, instrument = make_dashboard()
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.press("a")
                assert isinstance(app.screen, InstrumentEditor)
                await pilot.press("escape")

                await pilot.press("e")
                assert isinstance(app.screen, InstrumentEditor)
                await pilot.press("escape")

                await pilot.press("tab")
                await pilot.press("a")
                assert isinstance(app.screen, MeasurementEditor)
                await pilot.press("escape")

                await pilot.press("e")
                assert isinstance(app.screen, MeasurementEditor)
                await pilot.press("escape")
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_edit_button_works_with_mouse():
    async def scenario():
        app, instrument = make_dashboard()
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.click("#edit-entry")
                assert isinstance(app.screen, InstrumentEditor)
                await pilot.click("#cancel")
                await pilot.pause()
                assert isinstance(app.screen, Screen)
                assert not isinstance(app.screen, InstrumentEditor)
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_remove_cancel_is_safe_for_both_panes():
    async def scenario():
        app, instrument = make_dashboard()
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.press("x")
                assert isinstance(app.screen, ConfirmRemove)
                await pilot.click("#cancel")
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmRemove)

                await pilot.press("tab")
                await pilot.press("x")
                assert isinstance(app.screen, ConfirmRemove)
                screen = app.screen
                screen.action_cancel()
                screen.action_cancel()
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmRemove)
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_remove_confirmation_calls_the_selected_action():
    async def scenario():
        app, instrument = make_dashboard()
        removed = []
        app._remove_instrument = removed.append
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.press("x")
                await pilot.click("#remove")
                await pilot.pause()
                assert removed == [instrument]
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_measurement_remove_confirmation_uses_selected_measurement():
    async def scenario():
        app, instrument = make_dashboard()
        removed = []
        app._remove_measurement = lambda selected, name: removed.append(
            (selected, name)
        )
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.press("tab")
                await pilot.press("x")
                await pilot.click("#remove")
                await pilot.pause()
                assert removed == [(instrument, "reading")]
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_cursor_navigation_changes_the_selected_instrument():
    async def scenario():
        first = FakeInstrument("first", "TEST::1")
        second = FakeInstrument("second", "TEST::2")
        app = ServerDashboard([first, second])
        async with app.run_test(size=(120, 35)) as pilot:
            assert app._selected_instrument() is first
            await pilot.press("down")
            assert app._selected_instrument() is second
            await pilot.press("k")
            assert app._selected_instrument() is first

    asyncio.run(scenario())


def test_manual_reconnect_restarts_the_selected_instrument():
    async def scenario():
        instrument = FakeInstrument()
        instrument.mark_offline("test failure")
        instrument._reconnect_attempts = 4
        app = ServerDashboard([instrument])
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.press("r")
            deadline = time.monotonic() + 1
            while instrument.connect_count == 0 and time.monotonic() < deadline:
                await pilot.pause(0.01)
            assert instrument.connect_count == 1
            assert instrument.status_snapshot().reconnect_attempts == 0
            assert instrument.status_snapshot().state == "online"

    asyncio.run(scenario())


def test_pause_targets_instrument_or_measurement_by_pane():
    async def scenario():
        app, instrument = make_dashboard()
        try:
            async with app.run_test(size=(120, 35)) as pilot:
                await pilot.press("p")
                assert instrument.status_snapshot().paused
                assert not instrument.measurements["reading"]["paused"]
                await pilot.press("p")
                assert not instrument.status_snapshot().paused

                await pilot.press("tab")
                await pilot.press("p")
                assert instrument.measurements["reading"]["paused"]
                assert not instrument.status_snapshot().paused
                await pilot.press("p")
                assert not instrument.measurements["reading"]["paused"]
        finally:
            stop_instrument(instrument)

    asyncio.run(scenario())


def test_measurement_pause_stops_and_resumes_reads():
    instrument = FakeInstrument()
    instrument.create_measurement("reading", "READ?", refresh_rate=0.02)
    try:
        deadline = time.monotonic() + 1
        while instrument.read_count < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert instrument.read_count >= 2

        instrument.pause_measurement("reading")
        time.sleep(0.25)
        paused_count = instrument.read_count
        time.sleep(0.25)
        assert instrument.read_count == paused_count

        instrument.resume_measurement("reading")
        deadline = time.monotonic() + 1
        while instrument.read_count == paused_count and time.monotonic() < deadline:
            time.sleep(0.01)
        assert instrument.read_count > paused_count
    finally:
        stop_instrument(instrument)


def test_instrument_editor_validates_and_submits_with_enter():
    async def scenario():
        app = EditorHost(InstrumentEditor())
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.click("#save")
            error = str(app.screen.query_one("#editor-error", Static).render())
            assert "required" in error

            app.screen.query_one("#name", Input).value = "meter"
            address = app.screen.query_one("#address", Input)
            address.value = "TEST::1"
            address.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.result.name == "meter"

    asyncio.run(scenario())


def test_measurement_editor_validates_and_submits_with_enter():
    async def scenario():
        app = EditorHost(MeasurementEditor())
        async with app.run_test(size=(100, 35)) as pilot:
            await pilot.click("#save")
            error = str(app.screen.query_one("#editor-error", Static).render())
            assert "required" in error

            app.screen.query_one("#name", Input).value = "reading"
            app.screen.query_one("#query", Input).value = "READ?"
            bucket = app.screen.query_one("#bucket", Input)
            bucket.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.result.name == "reading"

    asyncio.run(scenario())


def test_editors_preserve_advanced_toml_fields():
    async def instrument_scenario():
        current = InstrumentDefinition(
            "meter",
            "hp34401a",
            "GPIB::22::INSTR",
            settings={"range": 100000, "resolution": 0.1},
        )
        app = EditorHost(InstrumentEditor(current))
        async with app.run_test(size=(100, 30)) as pilot:
            address = app.screen.query_one("#address", Input)
            address.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.result.settings == current.settings

    async def measurement_scenario():
        conversion = ConversionDefinition(
            "linear",
            {"slope": 1.5, "offset": -0.5},
        )
        current = MeasurementDefinition(
            "power",
            "READ?",
            save_raw=True,
            create_timestamp=True,
            conversion=conversion,
        )
        app = EditorHost(MeasurementEditor(current))
        async with app.run_test(size=(100, 35)) as pilot:
            bucket = app.screen.query_one("#bucket", Input)
            bucket.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.result.save_raw
            assert app.result.create_timestamp
            assert app.result.conversion == conversion

    asyncio.run(instrument_scenario())
    asyncio.run(measurement_scenario())
