# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from .influxDBWriter import InfluxDBWriter

from abc import ABC, abstractmethod
from dataclasses import dataclass
import logging
import re
import json
import threading
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


logger = logging.getLogger(__name__)


# Thread-safe decorator
def threadsafe(method):
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)

    return wrapper


@dataclass(frozen=True)
class InstrumentStatus:
    """Thread-safe snapshot consumed by dashboards and remote interfaces."""

    state: str
    last_activity: datetime | None
    last_error: str | None
    reconnect_supported: bool
    health_check_supported: bool
    paused: bool
    auto_reconnect: bool
    reconnect_attempts: int
    max_reconnect_attempts: int


# Abstract instrument Base Class
class Instrument(ABC):
    influxdb_client = None

    @classmethod
    def initialize_indluxdb(cls, path):
        result_dct = cls.load_config(None, path)
        url = result_dct["influxdb"]["url"]
        token = result_dct["influxdb"]["token"]
        org = result_dct["influxdb"]["org"]
        cls.influxdb_client = InfluxDBWriter(url, token, org)

    def load_config(self, config_path):
        """Load configuration from a JSON file."""
        try:
            with open(config_path, "r") as f:
                content = f.read()
                # Remove comments only when they start a line or follow whitespace
                content = re.sub(r"^\s*//.*", "", content, flags=re.MULTILINE)
                content = "\n".join(
                    line for line in content.splitlines() if line.strip()
                )
                config = json.loads(content)
            return config
        except FileNotFoundError:
            raise FileNotFoundError(f"Configuration file not found: {config_path}")
        except json.JSONDecodeError:
            raise ValueError(
                f"Invalid JSON format in configuration file: {config_path}"
            )

    def __init__(self, name, id):
        self.name = name
        self.id = id
        self.measurements = {}  # Dictionary to hold threads for each measurement
        self.lock = threading.Lock()
        self._status_lock = threading.Lock()
        self._state = "idle"
        self._last_activity = None
        self._last_error = None
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._user_paused = False
        self._reconnect_active = False
        self._auto_reconnect = True
        self._reconnect_attempts = 0
        self._max_reconnect_attempts = 5

    def mark_online(self):
        """Record successful communication with this instrument."""
        with self._status_lock:
            self._state = "online"
            self._last_activity = datetime.now(timezone.utc)
            self._last_error = None
            self._reconnect_attempts = 0

    def mark_degraded(self, error):
        """Record a non-connection failure, such as conversion or logging."""
        error_text = f"{type(error).__name__}: {error}"
        with self._status_lock:
            changed = self._state != "degraded" or self._last_error != error_text
            self._state = "degraded"
            self._last_error = error_text
            return changed

    def mark_offline(self, error):
        """Record a failed attempt to communicate with this instrument."""
        error_text = f"{type(error).__name__}: {error}"
        with self._status_lock:
            changed = self._state != "offline" or self._last_error != error_text
            self._state = "offline"
            self._last_error = error_text
            return changed

    def status_snapshot(self):
        """Return an immutable view of the current runtime status."""
        connect = getattr(self, "connect", None)
        health_check = getattr(self, "health_check", None)
        with self._status_lock:
            state = self._state
            if self._reconnect_active:
                state = "reconnecting"
            elif self._user_paused:
                state = "paused"
            return InstrumentStatus(
                state=state,
                last_activity=self._last_activity,
                last_error=self._last_error,
                reconnect_supported=callable(connect),
                health_check_supported=callable(health_check),
                paused=self._user_paused,
                auto_reconnect=self._auto_reconnect,
                reconnect_attempts=self._reconnect_attempts,
                max_reconnect_attempts=self._max_reconnect_attempts,
            )

    def configure_reconnect(self, *, automatic=True, max_attempts=5):
        """Configure automatic reconnect behavior for this instrument."""
        if max_attempts < 0:
            raise ValueError("max_attempts must be zero or greater")
        with self._status_lock:
            self._auto_reconnect = automatic
            self._max_reconnect_attempts = max_attempts
            self._reconnect_attempts = min(
                self._reconnect_attempts,
                max_attempts,
            )

    def set_auto_reconnect(self, enabled):
        with self._status_lock:
            self._auto_reconnect = bool(enabled)

    def reset_reconnect_attempts(self):
        with self._status_lock:
            self._reconnect_attempts = 0

    def pause(self):
        """Pause this instrument's background measurement loops."""
        with self._status_lock:
            self._user_paused = True
        self._pause_event.clear()

    def resume(self):
        """Resume this instrument's background measurement loops."""
        with self._status_lock:
            self._user_paused = False
            reconnect_active = self._reconnect_active
        if not reconnect_active:
            self._pause_event.set()

    def reconnect(self, *, automatic=False):
        """Reconnect drivers that implement a public ``connect`` method."""
        connect = getattr(self, "connect", None)
        if not callable(connect):
            raise NotImplementedError(
                f"{type(self).__name__} does not provide reconnect support"
            )

        with self._status_lock:
            if automatic and (
                not self._auto_reconnect
                or self._reconnect_attempts >= self._max_reconnect_attempts
            ):
                return False
            self._reconnect_attempts += 1
            reconnect_attempt = self._reconnect_attempts
            self._reconnect_active = True
            self._state = "reconnecting"
            self._last_error = None

        self._pause_event.clear()

        try:
            # Prevent measurement and health-check threads from using a handle
            # while it is being closed and replaced.
            with self.lock:
                try:
                    self.close()
                except Exception as error:
                    logger.warning(
                        "Error closing %s before reconnect: %s",
                        self.name,
                        error,
                    )

                connect()
                # Some driver connect methods mark the transport online before
                # their device-specific configuration has been restored.
                with self._status_lock:
                    self._reconnect_attempts = reconnect_attempt
                after_reconnect = getattr(self, "after_reconnect", None)
                if callable(after_reconnect):
                    after_reconnect()
            self.mark_online()
            return True
        except Exception as error:
            self.mark_offline(error)
            raise
        finally:
            with self._status_lock:
                self._reconnect_active = False
                should_resume = not self._user_paused
            if should_resume:
                self._pause_event.set()

    def write_to_influxdb(self, measurement_name, value, timestamp, bucket="Main"):
        self.__class__.influxdb_client.log_data(
            measurement_name, value, timestamp, bucket
        )

    def create_measurement(
        self,
        measurement_name,
        query,
        refresh_rate=1,
        bucket="Main",
        conv_function=None,
        create_ts=False,
        save_not_converted=False,
    ):
        if refresh_rate < 0:
            raise ValueError("refresh_rate must be zero or greater")
        if measurement_name in self.measurements:
            raise ValueError(f"Measurement already exists: {measurement_name}")
        # Define a new measurement thread with a unique name
        stop_event = threading.Event()
        measurement_thread = threading.Thread(
            target=self._measurement_loop,
            args=(
                measurement_name,
                query,
                refresh_rate,
                bucket,
                conv_function,
                create_ts,
                save_not_converted,
            ),
            daemon=True,
        )

        self.measurements[measurement_name] = {
            "instrument": self,
            "measurement": measurement_name,
            "thread": measurement_thread,
            "is_measuring": True,  # To control the loop in _measurement_loop
            "paused": False,
            "stop_event": stop_event,
            "query": query,
            "refresh_rate": refresh_rate,
            "bucket": bucket,
            "has_conversion": conv_function is not None,
        }
        measurement_thread.start()

    def _measurement_loop(
        self,
        measurement_name,
        query,
        refresh_rate,
        bucket,
        conv_function,
        create_ts=False,
        save_not_converted=False,
    ):
        while self.measurements[measurement_name]["is_measuring"]:
            if not self._pause_event.wait(timeout=0.2):
                continue
            measurement = self.measurements[measurement_name]
            if measurement["paused"]:
                measurement["stop_event"].wait(timeout=0.2)
                continue
            try:
                raw_value = float(self.read(query))
                self.mark_online()
            except Exception as e:
                changed = self.mark_offline(e)
                if changed:
                    logger.warning(
                        "Measurement %s communication error: %s",
                        measurement_name,
                        e,
                    )
                # A zero refresh rate is valid for successful high-throughput
                # acquisition, but failures must never spin without delay.
                self.measurements[measurement_name]["stop_event"].wait(
                    max(refresh_rate, 1.0)
                )
                continue

            try:
                converted_value = (
                    conv_function(raw_value) if conv_function else raw_value
                )

                timestamp = (
                    datetime.now().replace(tzinfo=ZoneInfo("Europe/Paris"))
                    if create_ts
                    else None
                )

                # Always save converted value (or raw if no conversion)
                self.write_to_influxdb(
                    measurement_name, converted_value, timestamp, bucket
                )

                # Optionally also save the raw value (if conversion exists)
                if save_not_converted and conv_function:
                    self.write_to_influxdb(
                        f"{measurement_name}_raw", raw_value, timestamp, bucket
                    )
            except Exception as e:
                changed = self.mark_degraded(e)
                if changed:
                    logger.warning(
                        "Measurement %s processing or logging error: %s",
                        measurement_name,
                        e,
                    )
            self.measurements[measurement_name]["stop_event"].wait(refresh_rate)

    def pause_measurement(self, measurement_name):
        """Pause one measurement loop without removing its definition."""
        measurement = self.measurements.get(measurement_name)
        if measurement is None:
            raise ValueError(f"Unknown measurement: {measurement_name}")
        if not measurement["is_measuring"] or measurement["thread"] is None:
            return False
        measurement["paused"] = True
        return True

    def resume_measurement(self, measurement_name):
        """Resume one previously paused measurement loop."""
        measurement = self.measurements.get(measurement_name)
        if measurement is None:
            raise ValueError(f"Unknown measurement: {measurement_name}")
        if not measurement["is_measuring"] or measurement["thread"] is None:
            return False
        measurement["paused"] = False
        return True

    def stop_measurement(self, measurement_name):
        """Stops a specific measurement by name."""
        if measurement_name in self.measurements:
            measurement = self.measurements[measurement_name]
            measurement["is_measuring"] = False
            if measurement["stop_event"] is not None:
                measurement["stop_event"].set()
            if measurement["thread"] is not None:
                measurement["thread"].join()
            del self.measurements[measurement_name]

    @abstractmethod
    def read(self, query):
        return str("")

    @abstractmethod
    def close(self):
        pass

    # @abstractmethod
    # def set_parameter(self, param, value):
    #     pass

    # @abstractmethod
    # def query_parameter(self, param):
    #     pass
