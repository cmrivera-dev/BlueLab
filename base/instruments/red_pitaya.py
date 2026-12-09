# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import Instrument, threadsafe

import zmq
import threading
import numpy as np
import json
import logging
import time


logger = logging.getLogger(__name__)


# Red Pitaya
class RedPitaya(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        # ZMQ Client
        self.ip_port = id
        try:
            self.connect()
        except Exception as error:
            logger.warning("Error in Red Pitaya control: %s", error)

    def connect(self):
        try:
            self.context = zmq.Context()
            self.control_socket = self.context.socket(zmq.REQ)
            # Set timeout
            self.control_socket.setsockopt(zmq.LINGER, 0)
            # use poll for timeouts:
            self.poller = zmq.Poller()
            self.poller.register(self.control_socket, zmq.POLLIN)

            self.control_socket.connect("tcp://{}".format(self.ip_port))

            if not self.check_connection(print_success=True):
                raise ConnectionError(f"No response from Red Pitaya at {self.ip_port}")
            self.mark_online()
        except Exception as e:
            self.mark_offline(e)
            raise

    def close(self):
        try:
            self.control_socket.close()
            self.context.term()
        except Exception as e:
            logger.warning("Error closing Red Pitaya control: %s", e)

    @threadsafe
    def read(self, query):
        # Queries are marked with '?' to request a reply.
        # The '?' is stripped before forwarding the command to the Red Pitaya,
        # and the device response is returned.
        query = query.replace("?", "")
        return self.send(query)

    @threadsafe
    def write(self, query):
        return self.send(query)

    def send_and_wait(self, message, timeout_ms):
        self.control_socket.send_string(message)
        if self.poller.poll(timeout_ms):
            return self.control_socket.recv_string()
        return None

    def check_connection(self, print_success=False):
        try:
            reply = self.send_and_wait(json.dumps(["check_connection", "", ""]), 1000)
            if reply is None:
                return False

            if print_success:
                logger.info("Connected to Red Pitaya (%s)", self.ip_port)
            return True
        except zmq.ZMQError:
            return False

    @threadsafe
    def health_check(self):
        if not self.check_connection():
            error = ConnectionError(f"No response from Red Pitaya at {self.ip_port}")
            self.mark_offline(error)
            raise error
        self.mark_online()
        return True

    def send(self, query, print_reply=False):
        logger.debug("Sending to Red Pitaya: %s", query)

        try:
            if not self.check_connection():
                error = ConnectionError(
                    f"No response from Red Pitaya at {self.ip_port}"
                )
                self.mark_offline(error)
                raise error

            reply = self.send_and_wait(query, 60_000)
            if reply is None:
                error = TimeoutError(
                    f"Timed out waiting for Red Pitaya at {self.ip_port}"
                )
                self.mark_offline(error)
                raise error
            if print_reply:
                logger.debug("Red Pitaya reply: %s", reply)
            self.mark_online()
            return reply
        except zmq.ZMQError as e:
            logger.warning("Red Pitaya ZeroMQ error: %s", e)
            self.mark_offline(e)
            raise


class RedPitayaDatalog(Instrument):
    # Class level attributes
    redpitaya_settings = {}

    def __init__(
        self,
        ip,
        port,
        measurement="measurement1",
        conversion_function=None,
        bucket="Main",
    ):
        # Variables
        self.bucket = bucket
        self.measurement = measurement

        if conversion_function == None:
            self.conversion_function = self.default_function
        else:
            self.conversion_function = conversion_function

        self.enable_datalog = True

        endpoint = f"tcp://{ip}:{port}"
        endpoint_context = zmq.Context()
        self.endpoint_socket = endpoint_context.socket(zmq.SUB)
        self.endpoint_socket.connect(endpoint)
        self.endpoint_socket.setsockopt_string(zmq.SUBSCRIBE, "")

        self.thread = threading.Thread(target=self.receive_data)
        self.thread.daemon = True
        self.thread.start()

    def default_function(self, input):
        return input

    def receive_data(self):
        while self.enable_datalog:
            try:
                msg = self.endpoint_socket.recv()
                self.process_data(msg)
            except Exception as e:
                logger.warning("Red Pitaya datalog error: %s", e)
                self.enable_datalog = False

    def process_data(self, msg):
        data = np.frombuffer(msg, dtype=np.int64)
        value = data[0 : len(data) // 2]  # Take first half of received elements
        timestamp = data[len(data) // 2 : :]  # Take second half of received elements

        converted_value = self.conversion_function(value)

        # Create Points list
        # points = [
        #     Point(self.measurement).field("value", float(val)).time(ts)
        #     for val, ts in zip(converted_value, timestamp)
        # ]

        # Save to database
        # if ENABLE_DB:
        #     write_api.write(bucket=self.bucket, org="your-influxdb-organization", record=points)
        [
            self.write_to_influxdb(self.measurement, val, ts)
            for val, ts in zip(converted_value, timestamp)
        ]

    def read(self, query):
        pass

    def close(self):
        pass

