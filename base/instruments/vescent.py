# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..visa import VISAInstrument
from ..core import threadsafe
import pyvisa as visa


# Vescent Photonics (temperature controller)
class VescentPhotonics(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        if self.inst is not None:
            try:
                self.configure()
                self.mark_online()
            except Exception as error:
                self.mark_offline(error)

    def configure(self):
        self.inst.baud_rate = 115200
        self.inst.data_bits = 8
        self.inst.parity = visa.constants.Parity.none
        self.inst.stop_bits = visa.constants.StopBits.one
        self.inst.timeout = 10_000  # Timeout in milliseconds

    def after_reconnect(self):
        self.configure()

    @threadsafe
    def write(self, query):
        return self.inst.query(query)
