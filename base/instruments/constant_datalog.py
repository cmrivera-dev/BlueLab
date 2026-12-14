# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import Instrument

import logging


logger = logging.getLogger(__name__)


# Constant Datalog
# Mock instrument to monitor independent variables in light-shift tests
class ConstantDatalog(Instrument):
    def create_measurement(
        self,
        measurement_name,
        query,
        refresh_rate=1,
        bucket="Main",
        conv_function=None,
        create_ts=False,
        save_not_converted=False,
        timestamp_timezone="Europe/Paris",
        start_paused=False,
    ):
        super().create_measurement(
            measurement_name,
            query,
            refresh_rate,
            bucket,
            conv_function,
            create_ts,
            save_not_converted,
            timestamp_timezone,
            start_paused,
        )
        self.measurements[measurement_name]["constant"] = 0.0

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
            if self.measurements[measurement_name]["paused"]:
                self.measurements[measurement_name]["stop_event"].wait(timeout=0.2)
                continue
            try:
                if self.measurements[measurement_name].get("stop_event"):
                    self.measurements[measurement_name]["stop_event"].wait(refresh_rate)

                if self.measurements[measurement_name].get("constant"):
                    measurement_data = self.measurements[measurement_name]["constant"]
                else:
                    measurement_data = 0.0

                self.write_to_influxdb(measurement_name, measurement_data, None, bucket)
            except Exception as e:
                logger.warning("Measurement %s error: %s", measurement_name, e)

    def write(self, query):
        # Decompose query
        try:
            measurement = query.split(" ")[0]
            value = query.split(" ")[1]
        except Exception as e:
            logger.warning("ConstantDatalog query error: %s", e)
            return

        # Apply to measurement
        if measurement in self.measurements:
            self.measurements[measurement]["stop_event"].set()
            self.measurements[measurement]["stop_event"].clear()
            self.measurements[measurement]["constant"] = float(value)
            logger.info("Applied %s to %s", value, measurement)
        else:
            logger.info("Adding %s to measurements", measurement)
            self.create_measurement(measurement, "", 1)

    def read(self, query):
        measurement = query.replace("?", "")
        return self.measurements[measurement]["constant"]

    def close(self):
        pass
