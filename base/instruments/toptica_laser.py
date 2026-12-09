# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from toptica.lasersdk.client import Client, NetworkConnection
from ..core import Instrument, threadsafe
import logging


logger = logging.getLogger(__name__)


# TOPTICA laser controllers
class TOPTICALaser(Instrument):
    def __init__(self, name, id):
        super().__init__(name, id)
        self.client = None

        try:
            self.connect()
        except Exception as e:
            logger.warning("TOPTICA laser error: %s", e)

    def connect(self):
        try:
            self.client = Client(NetworkConnection(self.id))
            self.client.open()
            serial = self.client.get("serial-number")
            logger.info("Connected to TOPTICA %s (%s)", serial, self.id)
            self.mark_online()
        except Exception as e:
            self.mark_offline(e)
            raise

    @threadsafe
    def read(self, query):
        query = query.replace("?", "")
        if "idn" in query.lower():
            query = ":product-name"

        return str(self.client.get(query))

    @threadsafe
    def health_check(self):
        if self.client is None:
            raise ConnectionError(f"{self.name} is not connected")
        serial = self.client.get("serial-number")
        self.mark_online()
        return serial

    @threadsafe
    def write(self, query):
        command = query.split(" ")[0]
        value = query.split(" ")[1]
        return self.client.set(command, float(value))

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client = None

