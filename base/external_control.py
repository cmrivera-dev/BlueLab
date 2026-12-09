# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

import json
import logging
import threading
from datetime import datetime, timezone

import numpy as np
import zmq


logger = logging.getLogger(__name__)


class NumpyArrayEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return json.JSONEncoder.default(self, obj)


class ExternalControl:
    def __init__(self, instruments, address="tcp://*:8087"):
        self.address = address
        self.main_context = zmq.Context()
        self.main_socket = None
        self._status_lock = threading.Lock()
        self._state = "starting"
        self._last_activity = None
        self._last_error = None

        self.connect()
        self.instruments = instruments
        self.measurements = {}  # Dictionary to hold the main thread

    def connect(self):
        logger.info("Starting ZeroMQ server on %s", self.address)

        # Recreate only the socket; keep the context and receive loop alive.
        if self.main_socket is not None:
            try:
                self.main_socket.close(linger=0)
            except Exception as e:
                logger.warning("Error closing old socket: %s", e)

        self.main_socket = self.main_context.socket(zmq.REP)
        self.main_socket.setsockopt(zmq.LINGER, 0)

        # For local IPv4 access only, use this in server.toml:
        # external_control_address = "tcp://127.0.0.1:8087"
        self.main_socket.setsockopt(zmq.IPV6, 1)  # or: Enable IPv6 (For network access)
        self.main_socket.bind(self.address)

        self.main_socket.setsockopt(zmq.RCVTIMEO, 100)  # 0.1 s
        self._set_status("online")

    def _set_status(self, state, error=None, activity=False):
        with self._status_lock:
            self._state = state
            if activity:
                self._last_activity = datetime.now(timezone.utc)
            self._last_error = None if error is None else str(error)

    def status_snapshot(self):
        with self._status_lock:
            return {
                "state": self._state,
                "last_activity": self._last_activity,
                "last_error": self._last_error,
            }

    def close(self):
        # Full application shutdown only.
        if "external_control" in self.measurements:
            self.measurements["external_control"]["is_measuring"] = False

        try:
            if self.main_socket is not None:
                self.main_socket.close(linger=0)
                self.main_socket = None
        except Exception as e:
            logger.warning("Error closing socket: %s", e)

        try:
            if self.main_context is not None:
                self.main_context.term()
        except Exception as e:
            logger.warning("Error terminating context: %s", e)
        self._set_status("stopped")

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
        logger.warning("Restarting ZeroMQ context and socket")

        try:
            if self.main_socket is not None:
                self.main_socket.close(linger=0)
        except Exception as e:
            logger.warning("Error closing socket during restart: %s", e)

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
                    logger.info("ZeroMQ context terminated during shutdown")
                    return

                logger.error("ZeroMQ context terminated unexpectedly")
                self._set_status("offline", "ZeroMQ context terminated")

                try:
                    self.restart_context_and_socket()
                except Exception as reconnect_error:
                    logger.exception(
                        "Error restarting ZeroMQ: %s",
                        reconnect_error,
                    )

                continue

            except zmq.ZMQError as e:
                if not self.measurements["external_control"]["is_measuring"]:
                    return

                logger.error("ZeroMQ receive error: %s", e)
                self._set_status("offline", e)

                try:
                    # Genuine socket error: recreate the socket automatically.
                    self.connect()
                except Exception as reconnect_error:
                    logger.exception(
                        "Error recreating ZeroMQ socket: %s",
                        reconnect_error,
                    )

                continue

            instrument_obj = None
            try:
                self._set_status("online", activity=True)
                instrument, command, value = json.loads(message)

                result = "No reply"

                # Identify instrument
                instrument_found = False

                for instrument_candidate in self.instruments:
                    if instrument_candidate.name == instrument:
                        instrument_obj = instrument_candidate
                        instrument_found = True
                        break

                if instrument_found:
                    logger.info(
                        "Communication with %s (%s)",
                        instrument_obj.name,
                        instrument_obj.id,
                    )

                    if "?" in command:
                        result = str(instrument_obj.read(command))
                    else:
                        result = str(instrument_obj.write(command + value))
                    instrument_obj.mark_online()
                else:
                    result = (
                        f"ERROR:InstrumentNotFound: "
                        f"Instrument {instrument!r} was not found"
                    )

            except Exception as e:
                # Instrument/request errors are returned to the client.
                logger.warning("Instrument/request error: %s", e)
                if instrument_obj is not None:
                    instrument_obj.mark_offline(e)
                result = f"ERROR:{type(e).__name__}:{e}"

            try:
                # REP must always reply after receiving a request.
                self.main_socket.send_string(result)

            except zmq.ContextTerminated:
                if not self.measurements["external_control"]["is_measuring"]:
                    logger.info("ZeroMQ context terminated during shutdown")
                    return

                logger.error("ZeroMQ context terminated unexpectedly while sending")

                try:
                    self.restart_context_and_socket()
                except Exception as reconnect_error:
                    logger.exception(
                        "Error restarting ZeroMQ: %s",
                        reconnect_error,
                    )

            except zmq.ZMQError as e:
                if not self.measurements["external_control"]["is_measuring"]:
                    return

                logger.error("ZeroMQ send error: %s", e)

                try:
                    # Failed reply may leave REP in an invalid state.
                    self.connect()
                except Exception as reconnect_error:
                    logger.exception(
                        "Error recreating ZeroMQ socket: %s",
                        reconnect_error,
                    )
