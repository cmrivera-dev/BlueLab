# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from ..core import threadsafe
from ..visa import VISAInstrument


# Counter (HP53132A)
class HP53132A(VISAInstrument):
    def __init__(self, name, id="", gate_time=1.0):
        super().__init__(name, id)
        self.gate_time = gate_time  # in seconds
        self.use_external_oscillator = True
        self.use_filter = False  # 100 kHz filter

        if self.inst is None:
            return
        try:
            self.reset()
            self.configure()
            self.mark_online()
        except Exception as error:
            self.mark_offline(error)

    def after_reconnect(self):
        self.reset()
        self.configure()

    def reset(self):
        # Programming Guide p.3-96 (3-73, 3-35)
        self.inst.write("*RST")  # Reset the counter
        self.inst.write("*CLS")  # Clear event registers and error queue
        self.inst.write("*SRE 0")  # Clear service request enable register
        self.inst.write("*ESE 0")  # Clear event status enable register
        self.inst.write(":STAT:PRES")  # Preset enable register and transition filters

        self.set_gate()  # Gate selection
        self.set_oscillator()  # Oscillator selection
        self.set_filter()  # Filter selection

        self.inst.write(":INIT:CONT ON")

    def set_gate(self):
        self.inst.write(":FREQ:ARM:STOP:TIM {:.3f}".format(self.gate_time))

    def set_oscillator(self):
        if self.use_external_oscillator:
            self.inst.write(":ROSC:SOUR EXT")  # External oscillator
            self.inst.write(
                ":ROSC:EXT:CHEC OFF"
            )  # Turn off autodetection of the external frequency value
        else:
            self.inst.write(":ROSC:SOUR INT")  # Internal oscillator

    def set_filter(self):
        if self.use_filter:
            self.inst.write(":INP1:FILT ON")  # 100 kHz filter ON
        else:
            self.inst.write(":INP1:FILT OFF")  #  100 kHz filter OFF

    def configure(self):
        self.inst.write(":INP1:IMP 50")  # Set impedance to 50 Ohm (50|1e6)
        self.inst.write(":INP1:ATT 1")  # Set attenuation to x10 (10|1)

        # The following lines will provide the highest throughput, regardless
        # of the state of the counter before these lines are executed.
        # Programming Guide p.3-96 (3-73, 3-35),
        # Arming p.4-85 (2-1O)

        self.inst.write(":FORMAT ASCII")  # ASCII format for fastest throughout
        self.inst.write(":FUNC 'FREQ 1'")  # Select frequency measurements
        self.inst.write(":FREQ:ARM:STAR:SOUR IMM")  # These 2 lines enable the
        self.inst.write(":FREQ:ARM:STOP:SOUR TIM")  # TIME arming mode
        self.inst.write(
            ":EVENT1:LEVEL 0"
        )  # Set a trigger level for channel 1. This disables the auto trigger.

        self.inst.write(
            ":DIAG:CAL:INT:AUTO OFF"
        )  # Disable automatic interpolater calibration
        self.inst.write(":DISP:ENABLE OFF")  # Turn off the counter display
        self.inst.write(":HCOPY:CONT OFF")  # Disable any printing	operation
        self.inst.write(":CALC:MATH:STATE OFF")  # Disable any post processing
        self.inst.write(":CALC2:LIM:STATE OFF")
        self.inst.write(":CALC3:AVER:STATE OFF")

        self.inst.write(
            "*DDT #15FETC?"
        )  # Define the Trigger command. This means the command FETC? does not need to be sent for every measurement
        self.inst.write(
            ":INIT:CONT ON"
        )  # Put the counter in Run mode (Specify continuous measurements)

        expected_freq = self.inst.query(
            "FETCH:FREQ?"
        )  # Fetch the frequency to be the expected frequency
        self.inst.write(
            ":FREQ:EXP1 {:.3f}".format(float(expected_freq))
        )  # Send the expected frequency

    @threadsafe
    def read(self, query):
        if query == "FETCH:FREQ?":
            # Trigger
            self.inst.assert_trigger()
            # Read
            return self.inst.read()
        else:
            return self.inst.query(query)

    @threadsafe
    def health_check(self):
        """Use a serial poll without disturbing the triggered read buffer."""
        if self.inst is None:
            raise ConnectionError(f"{self.name} is not connected")
        status_byte = self.inst.read_stb()
        self.mark_online()
        return status_byte
