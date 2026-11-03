# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..core import Instrument, threadsafe

import zmq
import threading
import numpy as np
import json
import time


# Red Pitaya
class RedPitaya(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        # ZMQ Client
        self.ip_port = id
        self.connect()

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

            self.check_connection(print_success=True)
        except Exception as e:
            print("Error in ZMQ control: ", e)

    def close(self):
        try:
            self.control_socket.close()
            self.context.term()
        except Exception as e:
            print("Error closing ZMQ control: ", e)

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

    def reconnect(self):
        self.close()
        self.connect()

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
                print("Connected: Red Pitaya ZMQ server ({})".format(self.ip_port))
            return True
        except zmq.ZMQError:
            return False

    def send(self, query, print_reply=False):
        print("Sending to red pitaya: ", query)

        try:
            if not self.check_connection():
                print("No connection with Red Pitaya. Reconnecting...")
                self.reconnect()
                return None

            reply = self.send_and_wait(query, 60_000)
            if reply is None:
                return None
            if print_reply:
                print("reply:", reply)
            return reply
        except zmq.ZMQError as e:
            print("zmq error: ", e)
            self.reconnect()
            return None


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
                print("Error: ", e)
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

