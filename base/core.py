# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from .influxDBWriter import InfluxDBWriter

from abc import ABC, abstractmethod
import re
import json
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo


# Thread-safe decorator
def threadsafe(method):
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)

    return wrapper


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
        # Define a new measurement thread with a unique name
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
            try:
                raw_value = float(self.read(query))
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
                print("Measurement {} error: {}".format(measurement_name, e))
            time.sleep(refresh_rate)

    def stop_measurement(self, measurement_name):
        """Stops a specific measurement by name."""
        if measurement_name in self.measurements:
            self.measurements[measurement_name]["is_measuring"] = False
            self.measurements[measurement_name]["thread"].join()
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
