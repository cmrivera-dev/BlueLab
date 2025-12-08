from abc import ABC, abstractmethod
import threading
import time
import numpy as np
import pyvisa as visa
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import re

from base.influxDBWriter import InfluxDBWriter

from PyDAQmx.DAQmxFunctions import *
from PyDAQmx.DAQmxConstants import *

from pylablib.devices import Thorlabs
from ThorlabsPM100 import ThorlabsPM100

from toptica.lasersdk.client import Client, NetworkConnection

# Thread-safe decorator
def threadsafe(method):
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return wrapper

# Abstract instrument Base Class
class Instrument(ABC):
    influxdb_client = None

    @classmethod
    def initialize_indluxdb(cls, path):
        result_dct = cls.load_config(None, path)
        url = result_dct['influxdb']['url']
        token = result_dct['influxdb']['token']
        org = result_dct['influxdb']['org']
        cls.influxdb_client = InfluxDBWriter(url,token,org)

    def load_config(self, config_path):
        """Load configuration from a JSON file."""
        try:
            with open(config_path, 'r') as f:
                content = f.read()
                # Remove comments only when they start a line or follow whitespace
                content = re.sub(r'^\s*//.*', '', content, flags=re.MULTILINE)
                content = '\n'.join(line for line in content.splitlines() if line.strip())
                config = json.loads(content)
            return config
        except FileNotFoundError:
            raise FileNotFoundError(f"Configuration file not found: {config_path}")
        except json.JSONDecodeError:
            raise ValueError(f"Invalid JSON format in configuration file: {config_path}")

    def __init__(self, name, id):
        self.name = name
        self.id = id
        self.measurements = {} # Dictionary to hold threads for each measurement
        self.lock = threading.Lock()

    def write_to_influxdb(self, measurement_name, value, timestamp, bucket="Main"):
        self.__class__.influxdb_client.log_data(measurement_name,value,timestamp,bucket)

    def create_measurement(self, measurement_name, query, refresh_rate=1, bucket="Main", conv_function=None, create_ts=False):
        # Define a new measurement thread with a unique name
        measurement_thread = threading.Thread(
            target=self._measurement_loop,
            args=(measurement_name, query, refresh_rate, bucket, conv_function, create_ts),
            daemon=True
        )

        self.measurements[measurement_name] = {
            "instrument": self,
            "measurement": measurement_name,
            "thread": measurement_thread,
            "is_measuring": True  # To control the loop in _measurement_loop
        }
        measurement_thread.start()

    def _measurement_loop(self, measurement_name, query, refresh_rate, bucket, conv_function, create_ts=False):
        while self.measurements[measurement_name]["is_measuring"]:
            try:
                measurement_data = float(self.read(query))
                if not conv_function == None:
                    measurement_data = conv_function(measurement_data)

                if create_ts:
                    timestamp=datetime.now().replace(tzinfo=ZoneInfo("Europe/Paris"))
                else:
                    timestamp=None

                self.write_to_influxdb(measurement_name, measurement_data, timestamp, bucket)
            except Exception as e:
                print("Measurement {} error: {}".format(measurement_name,e))
            time.sleep(refresh_rate)

    def stop_measurement(self, measurement_name):
        """Stops a specific measurement by name."""
        if measurement_name in self.measurements:
            self.measurements[measurement_name]["is_measuring"] = False
            self.measurements[measurement_name]["thread"].join()
            del self.measurements[measurement_name]

    @abstractmethod
    def read(self,query):
        pass

    @abstractmethod
    def close(self):
        pass

    # @abstractmethod
    # def set_parameter(self, param, value):
    #     pass

    # @abstractmethod
    # def query_parameter(self, param):
    #     pass


# SCPI-based VISA instrument
class VISAInstrument(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        rm = visa.ResourceManager()
        try:
            self.inst = rm.open_resource(self.id)
            print("Connected: ", " ".join(self.inst.query('*IDN?').split(",")[:2]), " ({})".format(id))
        except Exception as e:
            print("Visa instrument {} error: {}".format(name, e))

    @threadsafe
    def read(self,query):
        return self.inst.query(query)

    @threadsafe
    def write(self,query):
        return self.inst.write(query)

    def close(self):
        self.inst.close()

# syncAIAO (NI-DAQ)
class NIDAQ(Instrument):
    def __init__(self, name, id="Dev1", physicalChannel=["Dev1/ai0","Dev1/ai1"], limit = None, reset = False):
        super().__init__(name, id)

        if type(physicalChannel) == type(""):
            self.physicalChannel = [physicalChannel]
        else:
            self.physicalChannel = physicalChannel

        self.numberOfChannel = physicalChannel.__len__()

        if limit is None:
            self.limit = dict([(name, (-10.0,10.0)) for name in self.physicalChannel])
        elif type(limit) == tuple:
            self.limit = dict([(name, limit) for name in self.physicalChannel])
        else:
            self.limit = dict([(name, limit[i]) for  i,name in enumerate(self.physicalChannel)])

        if reset:
            DAQmxResetDevice(physicalChannel[0].split('/')[0])

        #
        self.configure()

    def configure(self):
        # Create one task handle per Channel
        taskHandles = dict([(name,TaskHandle(0)) for name in self.physicalChannel])
        for name in self.physicalChannel:
            DAQmxCreateTask("",byref(taskHandles[name]))
            DAQmxCreateAIVoltageChan(taskHandles[name],name,"",DAQmx_Val_RSE,
                                    self.limit[name][0],self.limit[name][1],
                                    DAQmx_Val_Volts,None)
        self.taskHandles = taskHandles

    @threadsafe
    def read(self,name = None):
        if name is None:
            name = self.physicalChannel[0]
        taskHandle = self.taskHandles[name]
        DAQmxStartTask(taskHandle)
        data = numpy.zeros((1,), dtype=numpy.float64)
        read = int32()
        DAQmxReadAnalogF64(taskHandle,1,10.0,DAQmx_Val_GroupByChannel,data,1,byref(read),None)
        DAQmxStopTask(taskHandle)
        return data[0]

    def close(self):
        for name, taskHandle in self.taskHandles.items():
            try:
                DAQmxStopTask(taskHandle)
            except Exception as e:
                print(f"Error stopping task {name}: {e}")

            try:
                DAQmxClearTask(taskHandle)
            except Exception as e:
                print(f"Error clearing task {name}: {e}")

# Digital Multimeters (HP34401A)
class HP34401A(VISAInstrument):
    def configure(self,mode="RES",range=10000,resolution=1e-2):
        # Voltage:
        # "VOLT:DC",1,1e-5
        # Resistance:
        # 'RES',10000,1e-2

        self.inst.write("CONF:{} {}, {}".format(mode,range,resolution))
        # Set trigger
        self.inst.write("TRIG:SOUR:IMM")
        self.inst.write("TRIG:COUN 1")
        self.init()

    def init(self):
        self.inst.write("INIT")

    @threadsafe
    def read(self,query):
        result = self.inst.query(query)
        self.init()
        return result

# Counter (HP53132A)
class HP53132A(VISAInstrument):
    def __init__(self, name, id="", gate_time=1):
        super().__init__(name, id)
        self.gate_time = gate_time # in seconds
        self.use_external_oscillator = True
        self.use_filter = False # 100 kHz filter

        self.reset()
        self.configure()

    def reset(self):
        # Programming Guide p.3-96 (3-73, 3-35)
        self.inst.write("*RST")		# Reset the counter
        self.inst.write("*CLS")		# Clear event registers and error queue
        self.inst.write("*SRE 0")		# Clear service request enable register
        self.inst.write("*ESE 0")		# Clear event status enable register
        self.inst.write(":STAT:PRES")	# Preset enable register and transition filters

        self.set_gate()             # Gate selection
        self.set_oscillator()       # Oscillator selection
        self.set_filter()           # Filter selection

        self.inst.write(":INIT:CONT ON")

    def set_gate(self):
        self.inst.write(":FREQ:ARM:STOP:TIM {:.3f}".format(self.gate_time))

    def set_oscillator(self):
        if self.use_external_oscillator:
            self.inst.write(":ROSC:SOUR EXT") 	    # External oscillator
            self.inst.write(":ROSC:EXT:CHEC OFF")  # Turn off autodetection of the external frequency value
        else:
            self.inst.write(":ROSC:SOUR INT")	    # Internal oscillator

    def set_filter(self):
        if self.use_filter:
            self.inst.write(":INP1:FILT ON")   # 100 kHz filter ON
        else:
            self.inst.write(":INP1:FILT OFF")  #  100 kHz filter OFF

    def configure(self):
        self.inst.write(":INP1:IMP 50") # Set impedance to 50 Ohm (50|1e6)
        self.inst.write(":INP1:ATT 1") # Set attenuation to x10 (10|1)

        # The following lines will provide the highest throughput, regardless
        # of the state of the counter before these lines are executed.
        # Programming Guide p.3-96 (3-73, 3-35),
        # Arming p.4-85 (2-1O)

        self.inst.write(":FORMAT ASCII")            # ASCII format for fastest throughout
        self.inst.write(":FUNC 'FREQ 1'")           # Select frequency measurements
        self.inst.write(":FREQ:ARM:STAR:SOUR IMM")  # These 2 lines enable the
        self.inst.write(":FREQ:ARM:STOP:SOUR TIM")  # TIME arming mode
        self.inst.write(":EVENT1:LEVEL 0")          # Set a trigger level for channel 1. This disables the auto trigger.

        self.inst.write(":DIAG:CAL:INT:AUTO OFF")   # Disable automatic interpolater calibration
        self.inst.write(":DISP:ENABLE OFF")         # Turn off the counter display
        self.inst.write(":HCOPY:CONT OFF")          # Disable any printing	operation
        self.inst.write(":CALC:MATH:STATE OFF")     # Disable any post processing
        self.inst.write(":CALC2:LIM:STATE OFF")
        self.inst.write(":CALC3:AVER:STATE OFF")

        self.inst.write("*DDT #15FETC?")            # Define the Trigger command. This means the command FETC? does not need to be sent for every measurement
        self.inst.write(":INIT:CONT ON")            # Put the counter in Run mode (Specify continuous measurements)

        expected_freq = self.inst.query("FETCH:FREQ?") # Fetch the frequency to be the expected frequency
        self.inst.write(":FREQ:EXP1 {:.3f}".format(float(expected_freq))) # Send the expected frequency

    @threadsafe
    def read(self,query):
        if query == "FETCH:FREQ?":
            # Trigger
            self.inst.assert_trigger()
            # Read
            return self.inst.read()
        else:
            return self.inst.query(query)

# Vescent Photonics (temperature controller)
class VescentPhotonics(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        self.configure()

    def configure(self):
        self.inst.baud_rate = 115200
        self.inst.data_bits = 8
        self.inst.parity = visa.constants.Parity.none
        self.inst.stop_bits = visa.constants.StopBits.one
        self.inst.timeout = 10_000  # Timeout in milliseconds

# ThorlabsPM100 (Powermeter)
class ThorlabsPM100D(VISAInstrument):
    def __init__(self, name, id=""):
        super().__init__(name, id)
        self.inst = ThorlabsPM100(inst=self.inst)

    @threadsafe
    def read(self,query):
        return self.inst.read

# Constant Datalog
# Mock instrument to monitor independent variables in light-shift tests
class ConstantDatalog(Instrument):
    def create_measurement(self, measurement_name, query, refresh_rate=1, bucket="Main", conv_function=None, create_ts=False):
        super().create_measurement(measurement_name, query, refresh_rate, bucket, conv_function, create_ts)
        self.measurements[measurement_name]["stop_event"] = threading.Event()
        self.measurements[measurement_name]["constant"] = 0.0

    def _measurement_loop(self, measurement_name, query, refresh_rate, bucket, conv_function, create_ts=False):
        while self.measurements[measurement_name]["is_measuring"]:
            try:
                if self.measurements[measurement_name].get("stop_event"):
                    self.measurements[measurement_name]["stop_event"].wait(refresh_rate)

                if self.measurements[measurement_name].get("constant"):
                    measurement_data = self.measurements[measurement_name]["constant"]
                else:
                    measurement_data = 0.0

                self.write_to_influxdb(measurement_name, measurement_data, None, bucket)
            except Exception as e:
                print("Measurement {} error: {}".format(measurement_name,e))

    def write(self, query):
        # Decompose query
        try:
            measurement = query.split(" ")[0]
            value = query.split(" ")[1]
        except Exception as e:
            print("ConstantDatalog Error: Decomposing query.", e)
            return

        # Apply to measurement
        if measurement in self.measurements:
            self.measurements[measurement]["stop_event"].set()
            self.measurements[measurement]["stop_event"].clear()
            self.measurements[measurement]["constant"] = float(value)
            print(f"{value} applied to '{measurement}' measurement.")
        else:
            print(f"'{measurement}' not found in measurements.")

    def read(self, query):
        measurement = query.replace("?","")
        return self.measurements[measurement]["constant"]

    def close(self):
        pass

# Thorlabs motor control
# PRM1/M-Z8
class KinesisMotor(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        self.conversion_factor = 19197/10.0001
        try:
            self.motor = Thorlabs.KinesisMotor(id)
        except Exception as e:
            print("Kinesis motor error: ", e)

    @threadsafe
    def get_position(self):
        return self.motor.get_position()/self.conversion_factor

    @threadsafe
    def set_position(self, angle):
        self.motor.move_to(int(float(angle)*self.conversion_factor))

    def read(self, query):
        if "position" in query:
            return self.get_position()

    def write(self, query):
        if "position" in query:
            return self.set_position(float(query.split(" ")[-1]))

    def close(self):
        pass

# AGILENT (Oscilloscpe)
# DSO-X 2014A
class AgilentOscilloscope(VISAInstrument):
    def __init__(self, name, id):
        super().__init__(name, id)
        self.inst.timeout = 10000   # timeout in milliseconds (10 seconds)

        commands = [
            ':WAVeform:FORMat ASCii',
            ':WAVeform:POINts:MODE MAX',
        ]

        for command in commands:
            self.inst.write(command)

# TOPTICA laser controllers
class TOPTICALaser(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)

        try:
            self.client = Client(NetworkConnection(id))
            self.client.open()
            serial = self.client.get("serial-number")

            print("Connected: ", serial, "\t({})".format(id))
        except Exception as e:
            print("TOPTICA laser error: ", e)

    @threadsafe
    def read(self,query):
        query = query.replace("?", "")
        if "idn" in query.lower():
            query = ":product-name"

        return str(self.client.get(query))

    @threadsafe
    def write(self,query):
        command = query.split(" ")[0]
        value = query.split(" ")[1]
        return self.client.set(command,float(value))

    def close(self):
        self.client.close()