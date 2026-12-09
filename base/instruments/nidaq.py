# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from PyDAQmx.DAQmxFunctions import (
    DAQmxCreateTask,
    DAQmxResetDevice,
    TaskHandle,
    DAQmxCreateAIVoltageChan,
    DAQmxStopTask,
    DAQmxClearTask,
    DAQmxReadAnalogF64,
    DAQmxStartTask,
    int32,
    byref,
)
from PyDAQmx.DAQmxConstants import (
    DAQmx_Val_RSE,
    DAQmx_Val_Volts,
    DAQmx_Val_GroupByChannel,
)

import numpy as np
import logging
from ..core import Instrument, threadsafe


logger = logging.getLogger(__name__)


# syncAIAO (NI-DAQ)
class NIDAQ(Instrument):
    def __init__(
        self,
        name,
        id="Dev1",
        physicalChannel=["Dev1/ai0", "Dev1/ai1"],
        limit=None,
        reset=False,
    ):
        super().__init__(name, id)

        if type(physicalChannel) == type(""):
            self.physicalChannel = [physicalChannel]
        else:
            self.physicalChannel = physicalChannel

        self.numberOfChannel = physicalChannel.__len__()

        if limit is None:
            self.limit = dict([(name, (-10.0, 10.0)) for name in self.physicalChannel])
        elif type(limit) == tuple:
            self.limit = dict([(name, limit) for name in self.physicalChannel])
        else:
            self.limit = dict(
                [(name, limit[i]) for i, name in enumerate(self.physicalChannel)]
            )

        self.taskHandles = {}

        if reset:
            DAQmxResetDevice(physicalChannel[0].split("/")[0])

        try:
            self.connect()
        except Exception as error:
            logger.warning("NI-DAQ connection error: %s", error)

    def connect(self):
        try:
            self.configure()
            self.mark_online()
        except Exception as error:
            self.mark_offline(error)
            raise

    def configure(self):
        # Create one task handle per Channel
        taskHandles = dict([(name, TaskHandle(0)) for name in self.physicalChannel])
        for name in self.physicalChannel:
            DAQmxCreateTask("", byref(taskHandles[name]))
            DAQmxCreateAIVoltageChan(
                taskHandles[name],
                name,
                "",
                DAQmx_Val_RSE,
                self.limit[name][0],
                self.limit[name][1],
                DAQmx_Val_Volts,
                None,
            )
        self.taskHandles = taskHandles

    def write(self, query):
        return self.read(query)

    @threadsafe
    def read(self, name=None):
        if name is None:
            name = self.physicalChannel[0]
        taskHandle = self.taskHandles[name]
        DAQmxStartTask(taskHandle)
        data = np.zeros((1,), dtype=np.float64)
        read = int32()
        DAQmxReadAnalogF64(
            taskHandle, 1, 10.0, DAQmx_Val_GroupByChannel, data, 1, byref(read), None
        )
        DAQmxStopTask(taskHandle)
        return data[0]

    def close(self):
        for name, taskHandle in self.taskHandles.items():
            try:
                DAQmxStopTask(taskHandle)
            except Exception as e:
                logger.warning("Error stopping task %s: %s", name, e)

            try:
                DAQmxClearTask(taskHandle)
            except Exception as e:
                logger.warning("Error clearing task %s: %s", name, e)

