# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: MPL-2.0

import argparse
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
from base.runtime_logging import configure_runtime_logging
from base.server_config import ServerConfiguration
from server_tui import run_dashboard
from tqdm import tqdm
from pathlib import Path


def main(project_dir=None):
    blue_lab_dir = Path(__file__).resolve().parent
    project_dir = Path(project_dir).resolve() if project_dir else blue_lab_dir
    configuration = ServerConfiguration(project_dir / "server.toml")
    influx_config = Path(configuration.influx_config)
    if not influx_config.is_absolute():
        influx_config = project_dir / influx_config

    log_path = configure_runtime_logging(project_dir / "logs")
    print("Connecting to instruments. The dashboard will open when setup is complete.")
    print(f"Server configuration: {configuration.path}")
    print(f"InfluxDB configuration: {influx_config}")
    print(f"Runtime log: {log_path}")

    Instrument.initialize_indluxdb(str(influx_config))
    instruments = configuration.load_instruments()

    # ╔═════════════════╗
    # ║ Exernal control ║
    # ╚═════════════════╝
    external_control = ExternalControl(instruments)
    external_control.create_loop()

    # ╔════════════════╗
    # ║  Stop program  ║
    # ╚════════════════╝

    run_dashboard(instruments, external_control, configuration)

    measuring_threads = list(external_control.measurements.values())
    for instrument in instruments:
        measuring_threads.extend(instrument.measurements.values())

    # Wait for all threads to finish
    for thread in (pbar := tqdm(measuring_threads)):
        pbar.set_description("Stopping '{}' thread.".format(thread["measurement"]))

        thread["is_measuring"] = False
        if thread.get("stop_event") is not None:
            thread["stop_event"].set()
        if thread["thread"] is not None:
            thread["thread"].join(timeout=1)

    external_control.close()

    # Close every registered instrument, including those without measurements.
    for instrument in instruments:
        try:
            instrument.close()
        except Exception as error:
            print(f"Error closing {instrument.name}: {error}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a BlueLab instrument server")
    parser.add_argument(
        "--project-dir",
        type=Path,
        help="Directory containing server.toml (defaults to the BlueLab directory)",
    )
    arguments = parser.parse_args()
    main(arguments.project_dir)
