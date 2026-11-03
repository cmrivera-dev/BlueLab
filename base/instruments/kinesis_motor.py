# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from ..core import Instrument, threadsafe

from pylablib.devices import Thorlabs


# Thorlabs motor control
# PRM1/M-Z8
class KinesisMotor(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        self.conversion_factor = 19197 / 10.0001
        try:
            self.motor = Thorlabs.KinesisMotor(id)
        except Exception as e:
            print("Kinesis motor error: ", e)

    def get_position(self):
        return self.motor.get_position() / self.conversion_factor

    def set_position(self, angle):
        self.motor.move_to(int(float(angle) * self.conversion_factor))

    def get_velocity(self):
        return str(self.motor.get_velocity_parameters())

    def set_velocity(self, query):
        min_velocity, acceleration, max_velocity, scale = [float(val) for val in query.split(" ")[1::]]
        self.motor.setup_velocity(min_velocity, acceleration, max_velocity, scale=bool(int(scale)))

    @threadsafe
    def read(self, query):
        if "IDN?" in query:
            return self.motor.get_stage()

        if "status" in query:
            return self.motor.get_status()

        if "position" in query:
            return self.get_position()

        if "velocity" in query:
            return self.get_velocity()

    @threadsafe
    def write(self, query):
        if "home" in query:
            return self.motor.home()

        if "stop" in query:
            return self.motor.stop(immediate=True, timeout=1)

        if "position" in query:
            return self.set_position(float(query.split(" ")[-1]))


        if "velocity" in query:
            return self.set_velocity(query)

    def close(self):
        pass

# "velocity 0.0 19121.21661007404 19196.972250938416 1" # Default
# "velocity 0.0 1912.21661007404 1919.972250938416 1" # Slower
