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

    @threadsafe
    def get_position(self):
        return self.motor.get_position() / self.conversion_factor

    @threadsafe
    def set_position(self, angle):
        self.motor.move_to(int(float(angle) * self.conversion_factor))

    def read(self, query):
        if "position" in query:
            return self.get_position()

    def write(self, query):
        if "position" in query:
            return self.set_position(float(query.split(" ")[-1]))

    def close(self):
        pass

