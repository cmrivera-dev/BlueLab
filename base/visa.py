# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

import logging

import pyvisa as visa
from .core import Instrument, threadsafe


logger = logging.getLogger(__name__)


# SCPI-based VISA instrument
class VISAInstrument(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)
        self.inst = None
        self.rm = None
        try:
            self.connect()
        except Exception as e:
            logger.warning("VISA instrument %s error: %s", name, e)

    def connect(self):
        try:
            if self.rm is None:
                self.rm = visa.ResourceManager()
            self.inst = self.rm.open_resource(self.id)
            self.device_identity = self.inst.query("*IDN?").strip()
            identity = " ".join(
                part.strip()
                for part in self.device_identity.split(",")[:2]
                if part.strip()
            )
            logger.info(
                "Connected to %s (%s)",
                identity,
                self.id,
            )
            self.mark_online()
        except Exception as e:
            if self.inst is not None:
                try:
                    self.inst.close()
                except Exception:
                    pass
                self.inst = None
            self.mark_offline(e)
            raise

    @threadsafe
    def read(self, query):
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        return self.inst.query(query)

    @threadsafe
    def write(self, query):
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        return self.inst.write(query)

    @threadsafe
    def health_check(self):
        """Use the standard SCPI identity query as a safe liveness check."""
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        identity = self.inst.query("*IDN?").strip()
        self.device_identity = identity
        self.mark_online()
        return identity

    def close(self):
        if self.inst is not None:
            self.inst.close()
            self.inst = None
        # Do not close the ResourceManager here. PyVISA may share its manager
        # session across instruments, which would invalidate unrelated devices
        # during a single-instrument reconnect. The process owns its lifetime.

