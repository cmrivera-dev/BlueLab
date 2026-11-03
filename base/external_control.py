# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

import json
import threading

import numpy as np
import zmq


class NumpyArrayEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return json.JSONEncoder.default(self, obj)


class ExternalControl:
    def __init__(self, instruments):
        self.main_context = zmq.Context()
        self.main_socket = None

        self.connect()
        self.instruments = instruments
        self.measurements = {}  # Dictionary to hold the main thread

    def connect(self):
        print("Starting ZMQ server at port 8085...")

        # Recreate only the socket; keep the context and receive loop alive.
        if self.main_socket is not None:
            try:
                self.main_socket.close(linger=0)
            except Exception as e:
                print(f"Error closing old socket: {e}")

        self.main_socket = self.main_context.socket(zmq.REP)
        self.main_socket.setsockopt(zmq.LINGER, 0)

        # self.main_socket.bind("tcp://127.0.0.1:8085") # force IPv4 loopback

        self.main_socket.setsockopt(zmq.IPV6, 1)  # or: Enable IPv6
        self.main_socket.bind("tcp://*:8085")

        self.main_socket.setsockopt(zmq.RCVTIMEO, 100)  # 0.1 s

    def close(self):
        # Full application shutdown only.
        if "external_control" in self.measurements:
            self.measurements["external_control"]["is_measuring"] = False

        try:
            if self.main_socket is not None:
                self.main_socket.close(linger=0)
                self.main_socket = None
        except Exception as e:
            print(f"Error closing socket: {e}")

        try:
            if self.main_context is not None:
                self.main_context.term()
        except Exception as e:
            print(f"Error terminating context: {e}")

    def create_loop(self):
        # Define a new measurement thread with a unique name
        measurement_thread = threading.Thread(
            target=self.receive_commands,
            daemon=True,
        )

        self.measurements["external_control"] = {
            "instrument": self,
            "measurement": "external_control",
            "thread": measurement_thread,
            "is_measuring": True,  # To control the loop in _measurement_loop
        }
        measurement_thread.start()

    def restart_context_and_socket(self):
        print("Restarting ZMQ context and socket...")

        try:
            if self.main_socket is not None:
                self.main_socket.close(linger=0)
        except Exception as e:
            print(f"Error closing socket during restart: {e}")

        self.main_socket = None
        self.main_context = zmq.Context()
        self.connect()

    def receive_commands(self):
        while self.measurements["external_control"]["is_measuring"]:
            try:
                message = self.main_socket.recv_string()

            except zmq.Again:
                # Timeout (RCVTIMEO): just loop and re-check the flag
                continue

            except zmq.ContextTerminated:
                if not self.measurements["external_control"]["is_measuring"]:
                    print("ZMQ context terminated during shutdown")
                    return

                print("ZMQ context terminated unexpectedly")

                try:
                    self.restart_context_and_socket()
                except Exception as reconnect_error:
                    print("Error restarting ZMQ:", reconnect_error)

                continue

            except zmq.ZMQError as e:
                if not self.measurements["external_control"]["is_measuring"]:
                    return

                print("ZMQ receive error:", e)

                try:
                    # Genuine socket error: recreate the socket automatically.
                    self.connect()
                except Exception as reconnect_error:
                    print("Error recreating ZMQ socket:", reconnect_error)

                continue

            try:
                instrument, command, value = json.loads(message)

                result = "No reply"

                # Identify instrument
                instrument_found = False
                instrument_obj = None

                for instrument_candidate in self.instruments:
                    if instrument_candidate.name == instrument:
                        instrument_obj = instrument_candidate
                        instrument_found = True
                        break

                if instrument_found:
                    print(
                        "Communication with: ",
                        instrument_obj.name,
                        instrument_obj.id,
                    )

                    if "?" in command:
                        result = str(instrument_obj.read(command))
                    else:
                        result = str(instrument_obj.write(command + value))
                else:
                    result = (
                        f"ERROR:InstrumentNotFound: "
                        f"Instrument {instrument!r} was not found"
                    )

            except Exception as e:
                # Instrument/request errors are returned to the client.
                print("Instrument/request error:", e)
                result = f"ERROR:{type(e).__name__}:{e}"

            try:
                # REP must always reply after receiving a request.
                self.main_socket.send_string(result)

            except zmq.ContextTerminated:
                if not self.measurements["external_control"]["is_measuring"]:
                    print("ZMQ context terminated during shutdown")
                    return

                print("ZMQ context terminated unexpectedly while sending")

                try:
                    self.restart_context_and_socket()
                except Exception as reconnect_error:
                    print("Error restarting ZMQ:", reconnect_error)

            except zmq.ZMQError as e:
                if not self.measurements["external_control"]["is_measuring"]:
                    return

                print("ZMQ send error:", e)

                try:
                    # Failed reply may leave REP in an invalid state.
                    self.connect()
                except Exception as reconnect_error:
                    print("Error recreating ZMQ socket:", reconnect_error)
