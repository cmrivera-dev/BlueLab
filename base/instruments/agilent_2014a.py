# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..visa import VISAInstrument


# AGILENT (Oscilloscpe)
# DSO-X 2014A
class AgilentOscilloscope(VISAInstrument):
    def __init__(self, name, id):
        super().__init__(name, id)
        if self.inst is None:
            return

        try:
            self.configure()
            self.mark_online()
        except Exception as error:
            self.mark_offline(error)

    def configure(self):
        self.inst.timeout = 10000  # timeout in milliseconds (10 seconds)
        commands = [
            ":WAVeform:FORMat ASCii",
            ":WAVeform:POINts:MODE MAX",
        ]
        for command in commands:
            self.inst.write(command)

    def after_reconnect(self):
        self.configure()

