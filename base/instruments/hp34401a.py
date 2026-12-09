# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import threadsafe
from ..visa import VISAInstrument


# Digital Multimeters (HP34401A)
class HP34401A(VISAInstrument):
    def configure(self, mode="RES", range=10000, resolution=1e-2):
        # Voltage:
        # "VOLT:DC",1,1e-5
        # Resistance:
        # 'RES',10000,1e-2

        self._measurement_configuration = (mode, range, resolution)
        if self.inst is None:
            return False
        try:
            self.inst.write("CONF:{} {}, {}".format(mode, range, resolution))
            # Set trigger
            self.inst.write("TRIG:SOUR IMM")
            self.inst.write("TRIG:COUN 1")
            self.init()
            self.mark_online()
            return True
        except Exception as error:
            self.mark_offline(error)
            return False

    def after_reconnect(self):
        configuration = getattr(
            self,
            "_measurement_configuration",
            ("RES", 10000, 1e-2),
        )
        if not self.configure(*configuration):
            raise RuntimeError(f"Could not configure {self.name} after reconnecting")

    def init(self):
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        self.inst.write("INIT")

    @threadsafe
    def read(self, query):
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        result = self.inst.query(query)
        self.init()
        return result

