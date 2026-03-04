from ..core import Instrument

from datetime import datetime


class SystemClock(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

    def read(self, query):
        return str(datetime.now())

    def close(self):
        pass
