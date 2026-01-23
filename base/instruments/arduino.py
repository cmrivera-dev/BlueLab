from ..core import Instrument, threadsafe

import serial
import time

# Serial instrument
class ArduinoInstrument(Instrument):
    def __init__(self, name, id, baudrate=115200, timeout=1):
        super().__init__(name, id)
        self.inst = serial.Serial(baudrate=baudrate, timeout=timeout)
        self.inst.port = self.id
        try:
            self.inst.open()
            if self.inst.is_open:
                print(f"Connected: {self.name} ({self.id})")
            else:
                print("Serial port not connected")

            # Flush the input buffer:
            time.sleep(2)
            self.inst.read_all()
        except Exception as e:
            print("Arduino instrument error: ", e)


    @threadsafe
    def read(self, query):
        query = query.replace("?","")
        self.inst.write((query + "\r\n").encode("utf-8"))

        return self.inst.readline().decode(errors="ignore").strip()

    @threadsafe
    def write(self,query):
        self.inst.write((query + "\r\n").encode("utf-8"))

    def close(self):
        self.inst.close()