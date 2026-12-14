# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""TOML-backed instrument and measurement definitions."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from importlib import import_module
import json
import logging
import os
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .conversions import build_conversion
from .core import Instrument


logger = logging.getLogger(__name__)


def _plain_value(value):
    if isinstance(value, Mapping):
        return {str(key): _plain_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain_value(item) for item in value]
    return value


@dataclass(frozen=True)
class DriverSpec:
    key: str
    label: str
    module: str
    class_name: str
    constructor_settings: tuple[tuple[str, str], ...] = ()
    configure_settings: tuple[str, ...] = ()


DRIVERS = {
    spec.key: spec
    for spec in (
        DriverSpec("visa", "Generic VISA/SCPI", "visa", "VISAInstrument"),
        DriverSpec(
            "hp34401a",
            "HP 34401A multimeter",
            "instruments.hp34401a",
            "HP34401A",
            configure_settings=("mode", "range", "resolution"),
        ),
        DriverSpec(
            "hp53132a",
            "HP 53132A counter",
            "instruments.hp53132a",
            "HP53132A",
            constructor_settings=(("gate_time", "gate_time"),),
        ),
        DriverSpec(
            "nidaq",
            "NI-DAQ analog input",
            "instruments.nidaq",
            "NIDAQ",
            constructor_settings=(
                ("physical_channels", "physicalChannel"),
                ("limits", "limit"),
                ("reset", "reset"),
            ),
        ),
        DriverSpec(
            "agilent_2014a",
            "Agilent DSO-X 2014A",
            "instruments.agilent_2014a",
            "AgilentOscilloscope",
        ),
        DriverSpec(
            "vescent",
            "Vescent Photonics",
            "instruments.vescent",
            "VescentPhotonics",
        ),
        DriverSpec(
            "arduino",
            "Arduino / serial",
            "instruments.arduino",
            "ArduinoInstrument",
        ),
        DriverSpec(
            "kinesis_motor",
            "Thorlabs Kinesis motor",
            "instruments.kinesis_motor",
            "KinesisMotor",
        ),
        DriverSpec(
            "thorlabs_pm100d",
            "Thorlabs PM100D",
            "instruments.thorlabs_pm100d",
            "ThorlabsPM100D",
        ),
        DriverSpec(
            "toptica_laser",
            "TOPTICA laser",
            "instruments.toptica_laser",
            "TOPTICALaser",
        ),
        DriverSpec(
            "red_pitaya",
            "Red Pitaya",
            "instruments.red_pitaya",
            "RedPitaya",
        ),
        DriverSpec(
            "constant",
            "Constant datalog",
            "instruments.constant_datalog",
            "ConstantDatalog",
        ),
        DriverSpec(
            "system_clock",
            "System clock",
            "instruments.system_clock",
            "SystemClock",
        ),
    )
}


@dataclass
class ConversionDefinition:
    kind: str
    parameters: dict[str, float] = field(default_factory=dict)


@dataclass
class InfluxDBSettings:
    url: str
    org: str
    token: str | None = None
    token_env: str | None = None

    def resolved_token(self) -> str:
        if self.token:
            return self.token
        if self.token_env:
            token = os.environ.get(self.token_env)
            if token:
                return token
            raise ValueError(
                f"InfluxDB token environment variable {self.token_env!r} is not set"
            )
        raise ValueError(
            "The [influxdb] table requires either 'token' or 'token_env'"
        )


@dataclass(frozen=True)
class ServerSettings:
    default_bucket: str = "Main"
    timestamp_timezone: str = "Europe/Paris"
    remember_paused_state: bool = True

    def __post_init__(self) -> None:
        if not self.default_bucket.strip():
            raise ValueError("settings.default_bucket cannot be empty")
        if not self.timestamp_timezone.strip():
            raise ValueError("settings.timestamp_timezone cannot be empty")
        try:
            ZoneInfo(self.timestamp_timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown timestamp timezone: {self.timestamp_timezone}"
            ) from error


@dataclass
class MeasurementDefinition:
    name: str
    query: str
    refresh_rate: float = 1.0
    bucket: str = "Main"
    save_raw: bool = False
    create_timestamp: bool = False
    conversion: ConversionDefinition | None = None


@dataclass
class InstrumentDefinition:
    name: str
    driver: str
    address: str = ""
    settings: dict[str, Any] = field(default_factory=dict)
    measurements: list[MeasurementDefinition] = field(default_factory=list)


class UnavailableInstrument(Instrument):
    """Keep an invalid TOML entry visible instead of aborting the server."""

    def __init__(
        self,
        definition: InstrumentDefinition,
        error: Exception,
        timestamp_timezone: str = "Europe/Paris",
    ):
        super().__init__(definition.name, definition.address)
        self.configured_driver = definition.driver
        self.mark_offline(error)
        for measurement in definition.measurements:
            self.measurements[measurement.name] = {
                "instrument": self,
                "measurement": measurement.name,
                "thread": None,
                "is_measuring": False,
                "paused": False,
                "stop_event": None,
                "query": measurement.query,
                "refresh_rate": measurement.refresh_rate,
                "bucket": measurement.bucket,
                "has_conversion": False,
                "create_timestamp": measurement.create_timestamp,
                "timestamp_zone": (
                    ZoneInfo(timestamp_timezone)
                    if measurement.create_timestamp
                    else None
                ),
                "conversion_type": (
                    measurement.conversion.kind if measurement.conversion else None
                ),
            }

    def read(self, query):
        raise ConnectionError(self.status_snapshot().last_error)

    def close(self):
        pass


def create_configured_measurement(
    instrument: Instrument,
    definition: MeasurementDefinition,
    timestamp_timezone: str = "Europe/Paris",
    *,
    start_paused: bool = False,
) -> None:
    conversion = None
    if definition.conversion is not None:
        conversion = build_conversion(
            definition.conversion.kind,
            definition.conversion.parameters,
        )
    instrument.create_measurement(
        definition.name,
        query=definition.query,
        refresh_rate=definition.refresh_rate,
        bucket=definition.bucket,
        conv_function=conversion,
        create_ts=definition.create_timestamp,
        save_not_converted=definition.save_raw,
        timestamp_timezone=timestamp_timezone,
        start_paused=start_paused,
    )
    instrument.measurements[definition.name]["conversion_type"] = (
        definition.conversion.kind if definition.conversion else None
    )


def build_instrument(
    definition: InstrumentDefinition,
    timestamp_timezone: str = "Europe/Paris",
    *,
    start_paused: bool = False,
    paused_measurements: Collection[str] = (),
) -> Instrument:
    spec = DRIVERS.get(definition.driver)
    if spec is None:
        error = ValueError(f"Unknown driver: {definition.driver}")
        return UnavailableInstrument(definition, error, timestamp_timezone)

    instrument = None
    try:
        module = import_module(f"{__package__}.{spec.module}")
        driver_class = getattr(module, spec.class_name)
        constructor_names = dict(spec.constructor_settings)
        configure_names = set(spec.configure_settings)
        supported = set(constructor_names).union(configure_names)
        unknown = set(definition.settings).difference(supported)
        if unknown:
            names = ", ".join(sorted(unknown))
            raise ValueError(f"Driver '{definition.driver}' does not support: {names}")
        constructor_arguments = {
            argument: definition.settings[key]
            for key, argument in constructor_names.items()
            if key in definition.settings
        }
        instrument = driver_class(
            definition.name,
            definition.address,
            **constructor_arguments,
        )
        instrument.configured_driver = definition.driver
        if start_paused:
            instrument.pause()
        configure_arguments = {
            key: definition.settings[key]
            for key in spec.configure_settings
            if key in definition.settings
        }
        if configure_arguments:
            instrument.configure(**configure_arguments)
        for measurement in definition.measurements:
            create_configured_measurement(
                instrument,
                measurement,
                timestamp_timezone,
                start_paused=measurement.name in paused_measurements,
            )
        return instrument
    except Exception as error:
        if instrument is not None:
            for name in list(instrument.measurements):
                instrument.stop_measurement(name)
            try:
                instrument.close()
            except Exception:
                logger.exception(
                    "Could not close partially configured instrument %s",
                    definition.name,
                )
        logger.exception(
            "Could not create configured instrument %s using %s",
            definition.name,
            definition.driver,
        )
        return UnavailableInstrument(definition, error, timestamp_timezone)


class ServerConfiguration:
    """Read and update the TUI-managed portion of ``server.toml``."""

    def __init__(self, path: Path):
        try:
            import tomlkit
        except ModuleNotFoundError as error:
            raise ModuleNotFoundError(
                "TOML-managed servers require tomlkit. Update the Pixi "
                "environment or install tomlkit before using instrument_server.py."
            ) from error
        self._tomlkit = tomlkit
        self.path = Path(path)
        self.state_path = self.path.with_suffix(".state.json")
        self._paused_state: dict[str, Any] = {}
        self.external_control_address = "tcp://*:8087"
        self.influxdb: InfluxDBSettings | None = None
        self.settings = ServerSettings()
        self.definitions: list[InstrumentDefinition] = []
        self._document = tomlkit.document()
        if not self.path.exists():
            self._document.add(
                tomlkit.comment(
                    "Instrument definitions managed by the BlueLab dashboard."
                )
            )
            self._document.add(tomlkit.nl())
        self._load()
        self._load_paused_state()

    def _load(self) -> None:
        if self.path.exists():
            self._document = self._tomlkit.parse(self.path.read_text(encoding="utf-8"))
        server = self._document.get("server", {})
        self.external_control_address = str(
            server.get("external_control_address", "tcp://*:8087")
        )
        settings = self._document.get("settings", {})
        self.settings = ServerSettings(
            default_bucket=str(settings.get("default_bucket", "Main")),
            timestamp_timezone=str(
                settings.get("timestamp_timezone", "Europe/Paris")
            ),
            remember_paused_state=bool(settings.get("remember_paused_state", True)),
        )
        influxdb = self._document.get("influxdb")
        if influxdb is not None:
            self.influxdb = InfluxDBSettings(
                url=str(influxdb.get("url", "")),
                org=str(influxdb.get("org", "")),
                token=(str(influxdb["token"]) if influxdb.get("token") else None),
                token_env=(
                    str(influxdb["token_env"])
                    if influxdb.get("token_env")
                    else None
                ),
            )
        for item in self._document.get("instrument", []):
            measurements = []
            for measurement in item.get("measurement", []):
                conversion_data = measurement.get("conversion")
                conversion = None
                if conversion_data:
                    conversion_values = _plain_value(conversion_data)
                    kind = str(conversion_values.pop("type"))
                    conversion = ConversionDefinition(
                        kind=kind,
                        parameters={
                            key: float(value)
                            for key, value in conversion_values.items()
                        },
                    )
                measurements.append(
                    MeasurementDefinition(
                        name=str(measurement["name"]),
                        query=str(measurement.get("query", "")),
                        refresh_rate=float(measurement.get("refresh_rate", 1)),
                        bucket=str(measurement.get("bucket", "Main")),
                        save_raw=bool(measurement.get("save_raw", False)),
                        create_timestamp=bool(
                            measurement.get("create_timestamp", False)
                        ),
                        conversion=conversion,
                    )
                )
            self.definitions.append(
                InstrumentDefinition(
                    name=str(item["name"]),
                    driver=str(item["driver"]),
                    address=str(item.get("address", "")),
                    settings=_plain_value(item.get("settings", {})),
                    measurements=measurements,
                )
            )
        self._validate()

    def initialize_influxdb(self) -> None:
        if self.influxdb is None:
            raise ValueError("server.toml requires an [influxdb] table")
        Instrument.initialize_influxdb(
            self.influxdb.url,
            self.influxdb.resolved_token(),
            self.influxdb.org,
        )

    def _validate(self) -> None:
        if not self.external_control_address:
            raise ValueError("external_control_address cannot be empty")
        if self.influxdb is not None:
            if not self.influxdb.url:
                raise ValueError("The [influxdb] table requires 'url'")
            if not self.influxdb.org:
                raise ValueError("The [influxdb] table requires 'org'")
            if not self.influxdb.token and not self.influxdb.token_env:
                raise ValueError(
                    "The [influxdb] table requires either 'token' or 'token_env'"
                )
            if self.influxdb.token and self.influxdb.token_env:
                raise ValueError(
                    "The [influxdb] table cannot define both 'token' and 'token_env'"
                )
        names = [definition.name for definition in self.definitions]
        if len(names) != len(set(names)):
            raise ValueError("Instrument names in server.toml must be unique")
        for definition in self.definitions:
            measurement_names = [item.name for item in definition.measurements]
            if len(measurement_names) != len(set(measurement_names)):
                raise ValueError(
                    f"Measurement names for {definition.name} must be unique"
                )
            for measurement in definition.measurements:
                if measurement.refresh_rate < 0:
                    raise ValueError(
                        f"Measurement {measurement.name} has a negative interval"
                    )
                if measurement.save_raw and measurement.conversion is None:
                    raise ValueError(
                        f"Measurement {measurement.name} enables save_raw without "
                        "a conversion"
                    )
                if measurement.conversion is not None:
                    build_conversion(
                        measurement.conversion.kind,
                        measurement.conversion.parameters,
                    )

    def load_instruments(self) -> list[Instrument]:
        return [
            build_instrument(
                definition,
                self.settings.timestamp_timezone,
                start_paused=self.instrument_starts_paused(definition.name),
                paused_measurements=self.paused_measurements_for(definition.name),
            )
            for definition in self.definitions
        ]

    def _load_paused_state(self) -> None:
        if not self.state_path.exists():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            logger.warning("Could not read %s: %s", self.state_path, error)
            return
        instruments = data.get("instruments", {}) if isinstance(data, dict) else {}
        if isinstance(instruments, dict):
            self._paused_state = instruments

    def instrument_starts_paused(self, name: str) -> bool:
        state = self._paused_state.get(name, {})
        return (
            self.settings.remember_paused_state
            and isinstance(state, dict)
            and state.get("paused") is True
        )

    def paused_measurements_for(self, instrument_name: str) -> set[str]:
        if not self.settings.remember_paused_state:
            return set()
        state = self._paused_state.get(instrument_name, {})
        measurements = state.get("measurements", {}) if isinstance(state, dict) else {}
        if not isinstance(measurements, dict):
            return set()
        return {name for name, paused in measurements.items() if paused is True}

    def save_paused_state(self, instruments: Collection[Instrument]) -> None:
        managed_names = {definition.name for definition in self.definitions}
        entries = {}
        if self.settings.remember_paused_state:
            for instrument in instruments:
                if instrument.name not in managed_names:
                    continue
                measurements = {
                    name: True
                    for name, measurement in instrument.measurements.items()
                    if measurement.get("paused", False)
                }
                paused = instrument.status_snapshot().paused
                if paused or measurements:
                    entries[instrument.name] = {
                        "paused": paused,
                        "measurements": measurements,
                    }
        self._paused_state = entries
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        temporary.write_text(
            json.dumps({"instruments": entries}, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        temporary.replace(self.state_path)

    def definition_for(self, instrument: Instrument) -> InstrumentDefinition | None:
        return next(
            (
                definition
                for definition in self.definitions
                if definition.name == instrument.name
            ),
            None,
        )

    def add_instrument(self, definition: InstrumentDefinition) -> Instrument:
        if any(item.name == definition.name for item in self.definitions):
            raise ValueError(f"Instrument name already exists: {definition.name}")
        self.definitions.append(definition)
        try:
            self.save()
        except Exception:
            self.definitions.pop()
            raise
        return build_instrument(definition, self.settings.timestamp_timezone)

    def replace_instrument(
        self,
        current_name: str,
        replacement: InstrumentDefinition,
    ) -> InstrumentDefinition:
        index = self._instrument_index(current_name)
        if any(
            item.name == replacement.name and position != index
            for position, item in enumerate(self.definitions)
        ):
            raise ValueError(f"Instrument name already exists: {replacement.name}")
        previous = self.definitions[index]
        self.definitions[index] = replacement
        try:
            self.save()
        except Exception:
            self.definitions[index] = previous
            raise
        return replacement

    def remove_instrument(self, name: str) -> None:
        index = self._instrument_index(name)
        removed = self.definitions.pop(index)
        try:
            self.save()
        except Exception:
            self.definitions.insert(index, removed)
            raise

    def add_measurement(
        self,
        instrument_name: str,
        measurement: MeasurementDefinition,
    ) -> None:
        definition = self.definitions[self._instrument_index(instrument_name)]
        if any(item.name == measurement.name for item in definition.measurements):
            raise ValueError(f"Measurement name already exists: {measurement.name}")
        definition.measurements.append(measurement)
        try:
            self.save()
        except Exception:
            definition.measurements.pop()
            raise

    def replace_measurement(
        self,
        instrument_name: str,
        current_name: str,
        replacement: MeasurementDefinition,
    ) -> None:
        definition = self.definitions[self._instrument_index(instrument_name)]
        index = self._measurement_index(definition, current_name)
        if any(
            item.name == replacement.name and position != index
            for position, item in enumerate(definition.measurements)
        ):
            raise ValueError(f"Measurement name already exists: {replacement.name}")
        previous = definition.measurements[index]
        definition.measurements[index] = replacement
        try:
            self.save()
        except Exception:
            definition.measurements[index] = previous
            raise

    def remove_measurement(self, instrument_name: str, name: str) -> None:
        definition = self.definitions[self._instrument_index(instrument_name)]
        index = self._measurement_index(definition, name)
        removed = definition.measurements.pop(index)
        try:
            self.save()
        except Exception:
            definition.measurements.insert(index, removed)
            raise

    def replace_settings(self, replacement: ServerSettings) -> ServerSettings:
        previous = self.settings
        self.settings = replacement
        try:
            self._validate()
            self.save()
        except Exception:
            self.settings = previous
            raise
        return replacement

    def _instrument_index(self, name: str) -> int:
        for index, definition in enumerate(self.definitions):
            if definition.name == name:
                return index
        raise KeyError(f"Unknown instrument: {name}")

    @staticmethod
    def _measurement_index(
        definition: InstrumentDefinition,
        name: str,
    ) -> int:
        for index, measurement in enumerate(definition.measurements):
            if measurement.name == name:
                return index
        raise KeyError(f"Unknown measurement: {name}")

    def save(self) -> None:
        server = self._tomlkit.table()
        server["external_control_address"] = self.external_control_address
        self._document["server"] = server
        settings = self._document.get("settings")
        if settings is None:
            settings = self._tomlkit.table()
        settings["default_bucket"] = self.settings.default_bucket
        settings["timestamp_timezone"] = self.settings.timestamp_timezone
        settings["remember_paused_state"] = self.settings.remember_paused_state
        self._document["settings"] = settings
        if self.influxdb is not None:
            influxdb = self._tomlkit.table()
            influxdb["url"] = self.influxdb.url
            influxdb["org"] = self.influxdb.org
            if self.influxdb.token_env:
                influxdb["token_env"] = self.influxdb.token_env
            elif self.influxdb.token:
                influxdb["token"] = self.influxdb.token
            self._document["influxdb"] = influxdb
        else:
            self._document.pop("influxdb", None)
        instruments = self._tomlkit.aot()
        for definition in self.definitions:
            item = self._tomlkit.table()
            item["name"] = definition.name
            item["driver"] = definition.driver
            item["address"] = definition.address
            if definition.settings:
                settings = self._tomlkit.table()
                for key, value in definition.settings.items():
                    settings[key] = value
                item["settings"] = settings
            measurements = self._tomlkit.aot()
            for definition_measurement in definition.measurements:
                measurement = self._tomlkit.table()
                measurement["name"] = definition_measurement.name
                measurement["query"] = definition_measurement.query
                measurement["refresh_rate"] = definition_measurement.refresh_rate
                measurement["bucket"] = definition_measurement.bucket
                if definition_measurement.save_raw:
                    measurement["save_raw"] = True
                if definition_measurement.create_timestamp:
                    measurement["create_timestamp"] = True
                if definition_measurement.conversion is not None:
                    conversion = self._tomlkit.inline_table()
                    conversion["type"] = definition_measurement.conversion.kind
                    for (
                        key,
                        value,
                    ) in definition_measurement.conversion.parameters.items():
                        conversion[key] = value
                    measurement["conversion"] = conversion
                measurements.append(measurement)
            if measurements:
                item["measurement"] = measurements
            instruments.append(item)
        self._document["instrument"] = instruments
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            self._tomlkit.dumps(self._document),
            encoding="utf-8",
            newline="\n",
        )
        temporary.replace(self.path)
