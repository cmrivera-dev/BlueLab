# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

"""TOML-backed instrument and measurement definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
import logging
from pathlib import Path

from .core import Instrument


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DriverSpec:
    key: str
    label: str
    module: str
    class_name: str


DRIVERS = {
    spec.key: spec
    for spec in (
        DriverSpec("visa", "Generic VISA/SCPI", "visa", "VISAInstrument"),
        DriverSpec(
            "hp34401a",
            "HP 34401A multimeter",
            "instruments.hp34401a",
            "HP34401A",
        ),
        DriverSpec(
            "hp53132a",
            "HP 53132A counter",
            "instruments.hp53132a",
            "HP53132A",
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
class MeasurementDefinition:
    name: str
    query: str
    refresh_rate: float = 1.0
    bucket: str = "Main"


@dataclass
class InstrumentDefinition:
    name: str
    driver: str
    address: str = ""
    measurements: list[MeasurementDefinition] = field(default_factory=list)


class UnavailableInstrument(Instrument):
    """Keep an invalid TOML entry visible instead of aborting the server."""

    def __init__(self, definition: InstrumentDefinition, error: Exception):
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
            }

    def read(self, query):
        raise ConnectionError(self.status_snapshot().last_error)

    def close(self):
        pass


def build_instrument(definition: InstrumentDefinition) -> Instrument:
    spec = DRIVERS.get(definition.driver)
    if spec is None:
        error = ValueError(f"Unknown driver: {definition.driver}")
        return UnavailableInstrument(definition, error)

    instrument = None
    try:
        module = import_module(f"{__package__}.{spec.module}")
        driver_class = getattr(module, spec.class_name)
        instrument = driver_class(definition.name, definition.address)
        instrument.configured_driver = definition.driver
        for measurement in definition.measurements:
            instrument.create_measurement(
                measurement.name,
                query=measurement.query,
                refresh_rate=measurement.refresh_rate,
                bucket=measurement.bucket,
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
        return UnavailableInstrument(definition, error)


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

    def _load(self) -> None:
        if self.path.exists():
            self._document = self._tomlkit.parse(self.path.read_text(encoding="utf-8"))
        for item in self._document.get("instrument", []):
            measurements = [
                MeasurementDefinition(
                    name=str(measurement["name"]),
                    query=str(measurement.get("query", "")),
                    refresh_rate=float(measurement.get("refresh_rate", 1)),
                    bucket=str(measurement.get("bucket", "Main")),
                )
                for measurement in item.get("measurement", [])
            ]
            self.definitions.append(
                InstrumentDefinition(
                    name=str(item["name"]),
                    driver=str(item["driver"]),
                    address=str(item.get("address", "")),
                    measurements=measurements,
                )
            )
        self._validate()

    def _validate(self) -> None:
        names = [definition.name for definition in self.definitions]
        if len(names) != len(set(names)):
            raise ValueError("Instrument names in server.toml must be unique")
        for definition in self.definitions:
            measurement_names = [item.name for item in definition.measurements]
            if len(measurement_names) != len(set(measurement_names)):
                raise ValueError(
                    f"Measurement names for {definition.name} must be unique"
                )

    def load_instruments(self) -> list[Instrument]:
        return [build_instrument(definition) for definition in self.definitions]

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
        return build_instrument(definition)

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
        instruments = self._tomlkit.aot()
        for definition in self.definitions:
            item = self._tomlkit.table()
            item["name"] = definition.name
            item["driver"] = definition.driver
            item["address"] = definition.address
            measurements = self._tomlkit.aot()
            for definition_measurement in definition.measurements:
                measurement = self._tomlkit.table()
                measurement["name"] = definition_measurement.name
                measurement["query"] = definition_measurement.query
                measurement["refresh_rate"] = definition_measurement.refresh_rate
                measurement["bucket"] = definition_measurement.bucket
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
