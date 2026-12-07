# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from math import isclose
from types import SimpleNamespace

from base.conversions import build_conversion
from base.server_config import (
    ConversionDefinition,
    InstrumentDefinition,
    MeasurementDefinition,
    ServerConfiguration,
    build_instrument,
    create_configured_measurement,
)


def test_linear_conversion():
    convert = build_conversion("linear", {"slope": 2.5, "offset": -1})
    assert convert(4) == 9


def test_steinhart_hart_conversion_matches_experiment_formula():
    convert = build_conversion(
        "steinhart_hart",
        {"a": 1.129241e-3, "b": 2.341077e-4, "c": 8.775468e-8},
    )
    assert isclose(convert(10_000), 24.999969, rel_tol=1e-5)


def test_configuration_round_trip_preserves_advanced_fields(tmp_path):
    path = tmp_path / "server.toml"
    configuration = ServerConfiguration(path)
    configuration.influx_config = "config_ble.json"
    configuration.definitions = [
        InstrumentDefinition(
            name="meter",
            driver="hp34401a",
            address="GPIB::22::INSTR",
            settings={"mode": "RES", "range": 100000, "resolution": 0.1},
            measurements=[
                MeasurementDefinition(
                    name="temperature",
                    query="FETC?",
                    refresh_rate=0,
                    bucket="Main",
                    save_raw=True,
                    create_timestamp=True,
                    conversion=ConversionDefinition(
                        "linear",
                        {"slope": 2.5, "offset": -1},
                    ),
                )
            ],
        )
    ]
    configuration.save()

    loaded = ServerConfiguration(path)
    assert loaded.influx_config == "config_ble.json"
    assert loaded.definitions == configuration.definitions


def test_driver_settings_are_applied(monkeypatch):
    class FakeMeter:
        def __init__(self, name, address):
            self.name = name
            self.id = address
            self.measurements = {}
            self.configuration = None

        def configure(self, **settings):
            self.configuration = settings

        def close(self):
            pass

    monkeypatch.setattr(
        "base.server_config.import_module",
        lambda _name: SimpleNamespace(HP34401A=FakeMeter),
    )
    instrument = build_instrument(
        InstrumentDefinition(
            name="meter",
            driver="hp34401a",
            address="GPIB::22::INSTR",
            settings={"mode": "RES", "range": 100000, "resolution": 0.1},
        )
    )
    assert instrument.configuration == {
        "mode": "RES",
        "range": 100000,
        "resolution": 0.1,
    }


def test_nidaq_settings_map_to_driver_constructor(monkeypatch):
    class FakeNIDAQ:
        def __init__(self, name, address, **settings):
            self.name = name
            self.id = address
            self.settings = settings
            self.measurements = {}

        def close(self):
            pass

    monkeypatch.setattr(
        "base.server_config.import_module",
        lambda _name: SimpleNamespace(NIDAQ=FakeNIDAQ),
    )
    instrument = build_instrument(
        InstrumentDefinition(
            name="daq",
            driver="nidaq",
            address="Dev1",
            settings={
                "physical_channels": ["Dev1/ai0"],
                "limits": [[0, 10]],
            },
        )
    )
    assert instrument.settings == {
        "physicalChannel": ["Dev1/ai0"],
        "limit": [[0, 10]],
    }


def test_configured_measurement_passes_runtime_options():
    class FakeInstrument:
        def __init__(self):
            self.arguments = None
            self.measurements = {"power": {}}

        def create_measurement(self, name, **arguments):
            self.arguments = (name, arguments)

    instrument = FakeInstrument()
    definition = MeasurementDefinition(
        "power",
        "Dev1/ai0",
        refresh_rate=0.5,
        save_raw=True,
        create_timestamp=True,
        conversion=ConversionDefinition(
            "linear",
            {"slope": 2.0, "offset": 1.0},
        ),
    )
    create_configured_measurement(instrument, definition)

    name, arguments = instrument.arguments
    assert name == "power"
    assert arguments["save_not_converted"]
    assert arguments["create_ts"]
    assert arguments["conv_function"](3) == 7
    assert instrument.measurements["power"]["conversion_type"] == "linear"
