# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import threadsafe
from ..visa import VISAInstrument

from ThorlabsPM100 import ThorlabsPM100


# ThorlabsPM100 (Powermeter)
class ThorlabsPM100D(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        if self.inst is not None:
            try:
                self.inst = ThorlabsPM100(inst=self.inst)
                self.mark_online()
            except Exception as error:
                self.mark_offline(error)

    def after_reconnect(self):
        self.inst = ThorlabsPM100(inst=self.inst)

    @threadsafe
    def read(self, query):
        return self.inst.read

