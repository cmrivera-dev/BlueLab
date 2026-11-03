# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..visa import VISAInstrument


# AGILENT (Oscilloscpe)
# DSO-X 2014A
class AgilentOscilloscope(VISAInstrument):
    def __init__(self, name, id):
        super().__init__(name, id)
        self.inst.timeout = 10000  # timeout in milliseconds (10 seconds)

        commands = [
            ":WAVeform:FORMat ASCii",
            ":WAVeform:POINts:MODE MAX",
        ]

        for command in commands:
            self.inst.write(command)

