import zmq
import json
import threading
import numpy as np
import json

class NumpyArrayEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return json.JSONEncoder.default(self, obj)

class ExternalControl():
    def __init__(self, instruments):
        self.connect()
        self.instruments = instruments
        self.measurements = {} # Dictionary to hold the main thread

    def connect(self):
        print("Starting ZMQ server...")
        self.main_context = zmq.Context()
        self.main_socket = self.main_context.socket(zmq.REP)

        # self.main_socket.bind("tcp://127.0.0.1:8085") # force IPv4 loopback

        self.main_socket.setsockopt(zmq.IPV6, 1) # or: Enable IPv6
        self.main_socket.bind(f"tcp://*:8085")

        self.main_socket.setsockopt(zmq.RCVTIMEO, 100) # 0.1 s

    def close(self):
        try:
            self.main_socket.close(linger=0)
        except Exception as e:
            print(f"Error closing socket: {e}")

        try:
            self.main_context.term()
        except Exception as e:
            print(f"Error terminating context: {e}")

    def create_loop(self):
        # Define a new measurement thread with a unique name
        measurement_thread = threading.Thread(
            target=self.receive_commands,
            daemon=True
        )

        self.measurements["external_control"] = {
            "instrument": self,
            "measurement": "external_control",
            "thread": measurement_thread,
            "is_measuring": True  # To control the loop in _measurement_loop
        }
        measurement_thread.start()

    def receive_commands(self):
        while self.measurements["external_control"]["is_measuring"]:
            try:
                message = self.main_socket.recv_string()
                print(message)
                instrument, command, value = json.loads(message)

                result = "No reply"
                if not "?" in command:
                    self.main_socket.send_string("") # Mandatory reply

                # Identify instrument
                instrument_found = False
                for instrument_obj in self.instruments:
                    if instrument_obj.name == instrument:
                        instrument_found = True
                        break

                if instrument_found:
                    print("Communication with: ", instrument_obj.name, instrument_obj.id)

                    if "?" in command:
                        result = str(instrument_obj.read(command))
                    else:
                        instrument_obj.write(command+value)


                if "?" in command:
                    print(result)
                    self.main_socket.send_string(result)

            except zmq.Again:
                # Timeout (RCVTIMEO): just loop and re-check the flag
                continue
            except zmq.ZMQError as e:
                if e.errno == zmq.ETERM:
                    print("ZMQ context terminated, exiting receive_commands")
                    break  # no reconnection
            except Exception as e:
                    print("ZMQ error in receive_commands:", e)
                    # Reconnect:
                    self.main_socket.close()
                    self.connect()