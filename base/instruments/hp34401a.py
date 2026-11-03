# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..core import threadsafe
from ..visa import VISAInstrument


# Digital Multimeters (HP34401A)
class HP34401A(VISAInstrument):
    def configure(self, mode="RES", range=10000, resolution=1e-2):
        # Voltage:
        # "VOLT:DC",1,1e-5
        # Resistance:
        # 'RES',10000,1e-2

        self.inst.write("CONF:{} {}, {}".format(mode, range, resolution))
        # Set trigger
        self.inst.write("TRIG:SOUR IMM")
        self.inst.write("TRIG:COUN 1")
        self.init()

    def init(self):
        self.inst.write("INIT")

    @threadsafe
    def read(self, query):
        result = self.inst.query(query)
        self.init()
        return result

