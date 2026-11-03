# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

from toptica.lasersdk.client import Client, NetworkConnection
from ..core import Instrument, threadsafe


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
    def read(self, query):
        query = query.replace("?", "")
        if "idn" in query.lower():
            query = ":product-name"

        return str(self.client.get(query))

    @threadsafe
    def write(self, query):
        command = query.split(" ")[0]
        value = query.split(" ")[1]
        return self.client.set(command, float(value))

    def close(self):
        self.client.close()

