# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..visa import VISAInstrument
from ..core import threadsafe
import pyvisa as visa


# Vescent Photonics (temperature controller)
class VescentPhotonics(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        self.configure()

    def configure(self):
        self.inst.baud_rate = 115200
        self.inst.data_bits = 8
        self.inst.parity = visa.constants.Parity.none
        self.inst.stop_bits = visa.constants.StopBits.one
        self.inst.timeout = 10_000  # Timeout in milliseconds

    @threadsafe
    def write(self, query):
        return self.inst.query(query)
