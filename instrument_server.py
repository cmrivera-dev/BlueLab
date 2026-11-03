# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

import os
import sys
import platform
import psutil

# Get current process
p = psutil.Process(os.getpid())

# ----- Set process priority -----
if platform.system() == "Windows":
    # Windows priority classes
    p.nice(psutil.HIGH_PRIORITY_CLASS)
else:
    # Linux / macOS use numeric nice values
    # Lower is higher priority; -20 is highest allowed
    try:
        p.nice(-10)  # Safe, elevated priority
    except PermissionError:
        # Requires root for < 0 nice values
        p.nice(0)  # fallback: normal priority


# ----- Set COM apartment state (Windows only) -----
if platform.system() == "Windows":
    # Only Windows has COM
    # 2 = COINIT_APARTMENTTHREADED (STA)
    sys.coinit_flags = 2


from base.core import Instrument
from base.external_control import ExternalControl
from tqdm import tqdm
from pathlib import Path


def main():
    Instrument.initialize_indluxdb(
        str(Path(__file__).resolve().parent)  # Main file path
        + "/config.json"
    )

    # Instruments
    instruments = []
    threads = {}
    #

    # ╔═════════════════╗
    # ║ Exernal control ║
    # ╚═════════════════╝
    external_control = ExternalControl(instruments)
    external_control.create_loop()
    threads.update(external_control.measurements)

    # ╔════════════════╗
    # ║  Stop program  ║
    # ╚════════════════╝

    input("Press any key to exit the program.")

    # Wait for all threads to finish
    instruments_set = set()
    for key, thread in (pbar := tqdm(threads.items())):
        pbar.set_description("Stopping '{}' thread.".format(thread["measurement"]))

        thread["is_measuring"] = False
        thread["thread"].join(timeout=1)

        instruments_set.add(thread["instrument"])

    # Close instrument connections
    for instrument in instruments_set:
        instrument.close()


if __name__ == "__main__":
    main()

