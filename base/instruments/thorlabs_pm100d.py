# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..core import threadsafe
from ..visa import VISAInstrument

from ThorlabsPM100 import ThorlabsPM100


# ThorlabsPM100 (Powermeter)
class ThorlabsPM100D(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        self.inst = ThorlabsPM100(inst=self.inst)

    @threadsafe
    def read(self, query):
        return self.inst.read

