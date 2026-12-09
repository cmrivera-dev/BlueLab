# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

import logging
import threading
from datetime import datetime, timezone

from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

logger = logging.getLogger(__name__)


def _error_text(error):
    text = " ".join(str(error).split())
    return text if len(text) <= 200 else f"{text[:197]}..."


# InfluxDB Writer Class
class InfluxDBWriter:
    def __init__(self, url, token, org):
        self.client = InfluxDBClient(url=url, token=token, org=org, timeout=5000)
        self.write_api = self.client.write_api(write_options=SYNCHRONOUS)
        self._status_lock = threading.Lock()
        self._state = "checking"
        self._last_check = None
        self._last_error = None
        self._write_error = False

    def status_snapshot(self):
        with self._status_lock:
            return {
                "state": self._state,
                "last_check": self._last_check,
                "last_error": self._last_error,
            }

    def health_check(self):
        checked_at = datetime.now(timezone.utc)
        try:
            health = self.client.health()
            if str(health.status).lower() != "pass":
                raise ConnectionError(health.message or "InfluxDB health check failed")
        except Exception as error:
            error_text = _error_text(error)
            with self._status_lock:
                changed = (
                    self._state != "offline" or self._last_error != error_text
                )
                self._state = "offline"
                self._last_check = checked_at
                self._last_error = error_text
            if changed:
                logger.warning("InfluxDB health check failed: %s", error)
            return False

        with self._status_lock:
            self._last_check = checked_at
            if not self._write_error:
                self._state = "online"
                self._last_error = None
        return True

    def log_data(self, name, value, timestamp=None, bucket="Main"):
        """
        Logs data to an InfluxDB point and adds it to the write queue.

        Parameters
        ----------
            name (str): The name of the measurement (e.g., "temperature", "humidity").
            value (float or int): The value to be stored in the InfluxDB measurement.
            bucket (str, optional): The InfluxDB bucket to write the data to. Default is "Main".
            timestamp (datetime, optional): The timestamp for the data point. If not provided, the current time will be used.
        """

        point = Point(name).field("value", value)

        if timestamp:
            point = point.time(timestamp)

        try:
            self.write_api.write(bucket=bucket, org=self.client.org, record=point)
        except Exception as error:
            with self._status_lock:
                self._state = "error"
                self._last_error = _error_text(error)
                self._write_error = True
            raise

        with self._status_lock:
            self._state = "online"
            self._last_error = None
            self._write_error = False
