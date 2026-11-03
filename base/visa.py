# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

import pyvisa as visa
from .core import Instrument, threadsafe


# SCPI-based VISA instrument
class VISAInstrument(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        rm = visa.ResourceManager()
        try:
            self.inst = rm.open_resource(self.id)
            print(
                "Connected: ",
                " ".join(self.inst.query("*IDN?").split(",")[:2]),
                " ({})".format(id),
            )
        except Exception as e:
            print("Visa instrument {} error: {}".format(name, e))

    @threadsafe
    def read(self, query):
        return self.inst.query(query)

    @threadsafe
    def write(self, query):
        return self.inst.write(query)

    def close(self):
        self.inst.close()

