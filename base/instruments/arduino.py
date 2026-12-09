# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import Instrument, threadsafe

import logging
import serial
import time


logger = logging.getLogger(__name__)


# Serial instrument
class ArduinoInstrument(Instrument):
    def __init__(self, name, id, baudrate=115200, timeout=1):
        super().__init__(name, id)
        self.baudrate = baudrate
        self.timeout = timeout
        self.inst = None
        try:
            self.connect()
        except Exception as e:
            logger.warning("Arduino instrument error: %s", e)

    def connect(self):
        try:
            self.inst = serial.Serial(
                port=self.id,
                baudrate=self.baudrate,
                timeout=self.timeout,
            )
            if not self.inst.is_open:
                raise ConnectionError(f"Serial port {self.id} did not open")
            logger.info("Connected to %s (%s)", self.name, self.id)
            time.sleep(2)
            self.inst.read_all()
            self.mark_online()
        except Exception as error:
            self.mark_offline(error)
            raise

    def write_read(self, query):
        self.inst.write((query + "\r\n").encode("utf-8"))
        return self.inst.readline().decode(errors="ignore").strip()

    @threadsafe
    def read(self, query):
        return self.write_read(query)

    @threadsafe
    def write(self, query):
        return self.write_read(query)

    def close(self):
        if self.inst is not None and self.inst.is_open:
            self.inst.close()
