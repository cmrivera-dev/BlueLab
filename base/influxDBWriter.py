# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS


# InfluxDB Writer Class
class InfluxDBWriter:
    def __init__(self, url, token, org):
        self.client = InfluxDBClient(url=url, token=token, org=org)
        self.write_api = self.client.write_api(write_options=SYNCHRONOUS)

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

        self.write_api.write(bucket=bucket, org=self.client.org, record=point)
