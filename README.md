# BlueLab
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25025607.svg)](https://doi.org/10.5281/zenodo.25025607)
[![Release](https://img.shields.io/github/v/release/cmrivera-dev/BlueLab)](https://github.com/cmrivera-dev/BlueLab/releases/latest)
[![License](https://img.shields.io/github/license/cmrivera-dev/BlueLab)](https://github.com/cmrivera-dev/BlueLab/blob/HEAD/LICENSE)
[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Pixi](https://img.shields.io/badge/environment-Pixi-7545A8)](https://pixi.sh/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-blue)]()
[![InfluxDB](https://img.shields.io/badge/InfluxDB-2.x-22ADF6?logo=influxdb&logoColor=white)](https://www.influxdata.com/)
[![ZeroMQ](https://img.shields.io/badge/communication-ZeroMQ-DF0000)](https://zeromq.org/)

BlueLab is a clone-and-run laboratory instrument server for controlling hardware, logging measurements to InfluxDB, and accepting real-time commands over ZeroMQ.

![BlueLab runtime dashboard](docs/images/bluelab-dashboard.svg)

Originally developed as part of my PhD research on cesium microcell-based frequency references (thesis link coming soon!), BlueLab was used to control and characterize both a microwave atomic clock based on coherent population trapping (CPT) and an optical frequency reference operating at 459 nm. Its modular instrument-driver architecture allows users to adapt the framework to their own experimental setups and build custom instrument servers.

> [!WARNING]
> BlueLab controls physical hardware. Validate addresses, limits, commands, and emergency procedures before connecting real instruments. The example ZeroMQ configuration binds to all network interfaces without authentication or encryption. Use it only on a trusted network, behind a firewall or VPN, and never expose it directly to the public internet.

## Supported instruments

BlueLab currently supports the following instruments and communication interfaces:

- Arduino and other serial devices.
- Any VISA/SCPI instrument, including the following tested models:
  - Agilent DSO-X 2014A oscilloscope.
  - HP 34401A digital multimeter.
  - HP 53132A frequency counter.
- Vescent equipment.
- NI-DAQ data acquisition devices.
- Thorlabs Kinesis motorized stages.
- Thorlabs PM100D optical power meters.
- TOPTICA lasers.
- Red Pitaya devices over ZeroMQ.

Additional instruments can be integrated by implementing new drivers using the shared `Instrument` base class.

## Requirements

- Windows or Linux.
- [Pixi](https://pixi.sh/) (recommended) or Conda/Mamba.
- An accessible InfluxDB 2 server and an API token (setup guide coming soon).
- Vendor drivers or SDKs required by the instruments you choose to use.

Pixi and Mamba install the Python dependencies. They do not install the InfluxDB server, NI-VISA, NI-DAQmx, FTDI D2XX drivers, or other vendor software.

## Quick start with Pixi

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
pixi install
pixi run configure
```

The configurator opens a terminal interface. Use the arrow keys and Space, or click with the mouse, to select only the hardware support required by your experiment, then choose **Apply**. Run it again at any time to add or remove drivers; Pixi synchronizes the runtime environment and uninstalls packages that are no longer required. It changes only the `runtime` feature list in `pixi.toml`; the default core dependencies remain unchanged. Save (commit) the resulting `pixi.toml` when the hardware selection should be reproduced with a particular experiment.

Create `server.toml` and add the server and InfluxDB settings:

```toml
[server]
external_control_address = "tcp://*:8087"

[influxdb]
url = "http://localhost:8086"
org = "your-influxdb-organization"
token_env = "BLUELAB_INFLUXDB_TOKEN"
```

Set the referenced token for the current PowerShell session:

```powershell
$env:BLUELAB_INFLUXDB_TOKEN = "your-influxdb-token"
```

or on Linux:

```bash
export BLUELAB_INFLUXDB_TOKEN="your-influxdb-token"
```

Then start the server:

```console
pixi run server
```

The server can start with no instruments. In the dashboard, use `a` to add an instrument, enter its unique name and hardware address, and select its driver. Press `Tab` to move to the measurement pane and use `a` again to add a query, sampling interval, and InfluxDB bucket. `e` edits the selected entry and `x` removes it after confirmation.

These definitions and operational settings are stored in `server.toml`. When `token_env` is used, the file contains no InfluxDB token and may be committed with an experiment when its setup should be reproducible. A literal `token` also works for private local files but must never be committed. The standard server reads these settings from `server.toml`; a custom Python server can use the same `ServerConfiguration` helper when needed. See the [example configuration](server.example.toml) and the [step-by-step getting-started guide](docs/getting-started.md).

TOML measurements may use validated `linear` or `steinhart_hart` conversions, save the unconverted value alongside the result, and request an explicit timestamp. Driver-specific settings cover supported options such as multimeter range, counter gate time, and NI-DAQ channels and limits. The dashboard preserves these advanced fields when an entry is edited.

The server opens its compact runtime dashboard. A startup progress bar is shown while instruments connect, and each instrument appears as soon as its setup attempt finishes. Controls remain disabled until loading completes; an unavailable instrument is shown offline without preventing later instruments from loading. Green means recent successful activity, yellow means in error or retrying, red means offline, and gray means that no communication has occurred yet. The left pane lists instruments and the right pane lists measurements for the selected instrument. Use the arrow keys or `j`/`k` to move and `Tab` to switch panes. Press `p` to pause or resume the selected instrument or measurement, depending on the active pane. Press `r` to reconnect the selected instrument and restart its retry counter. Automatic retry stops after five failures, idle connection checks run once per minute, `R` retries all offline instruments manually, and `q` closes the dashboard.

## Python-defined servers

Python remains supported for instrument-specific setup, custom drivers, and conversion functions. A Python server creates its instruments and measurements normally, then passes them to `run_dashboard()`. They appear in both dashboard panes and retain all runtime controls, but their definitions are marked as Python-owned and cannot be structurally edited by the TUI. BlueLab never rewrites a Python source file.

This keeps files such as `ble_server.py` valid. A project may use TOML for the standard server, Python for an advanced server, or keep both entry points. TUI measurement definitions never reference arbitrary Python functions; conversions outside the built-in declarative types stay explicit in Python.

When BlueLab is a submodule of an experiment containing its own `server.toml`, run that parent configuration from the experiment directory with:

```console
pixi run --manifest-path ./BlueLab/pixi.toml --environment runtime parent-server
```

Runtime diagnostics are written to `logs/bluelab.log`. The file rotates at approximately 2 MB and keeps three backups, so an unexpected dashboard or worker-thread failure can be diagnosed without terminal output obscuring the status table. Low-level Python/native crashes are additionally written to `logs/bluelab-fault.log` when the interpreter can capture them.

## Quick start with Mamba

The Mamba environment provides BlueLab's core, serial, and VISA dependencies. Use Pixi for the supported hardware-specific dependency sets and the interactive hardware configurator.

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
mamba env create -f environment.yml
mamba activate bluelab
```

Copy `server.example.toml` to `server.toml`, edit it for your setup, and then start the standard server:

```console
python instrument_server.py
```

## How it works

1. `Instrument` provides the shared measurement, command, threading, and InfluxDB behavior.
2. Driver classes implement communication with individual instruments.
3. `server.toml` or a Python server defines the instruments and measurements.
4. `ExternalControl` accepts real-time commands over ZeroMQ.
5. Active measurements are written to InfluxDB while the server is running.
6. The runtime dashboard reports instrument activity, connection failures, and ZeroMQ requests while respecting whether definitions come from TOML or Python.

`instrument_server.py` loads the TUI-managed `server.toml`. A direct Python server such as `ble_server.py` remains a supported workflow and uses the same dashboard and status model without being rewritten by it.

## Optional instrument support

NumPy and pyzmq are core dependencies. The configurator manages the more specific instrument dependencies:

| Instrument or protocol | Configurator option | Python dependency | External requirement |
| --- | --- | --- | --- |
| Arduino and generic serial devices | `serial` | `pyserial` | Device-specific serial/USB driver |
| SCPI instruments over VISA, including the HP 34401A and HP 53132A | `visa` | `pyvisa`, `pyvisa-py` | NI-VISA, Keysight IO Libraries, or another VISA backend |
| National Instruments DAQ devices | `nidaq` | `PyDAQmx` | NI-DAQmx; Windows only |
| Thorlabs Kinesis motors | `kinesis` | `pylablib`, `pyft232` | FTDI D2XX driver (`ftd2xx.dll`); Windows only |
| Thorlabs PM100 power meters | `pm100` | `ThorlabsPM100`, `pyvisa` | VISA backend; selecting PM100 also enables VISA support |
| TOPTICA laser controllers | `toptica` | `toptica-lasersdk` | Network access to the controller |

Pixi installs the Python packages but not vendor software such as NI-DAQmx, NI-VISA, or FTDI D2XX drivers. Install those components separately before using their corresponding drivers.

## Citation

If you use BlueLab in your research, please consider citing this software in your publications.

## License

BlueLab is licensed under the [GNU General Public License v3.0](LICENSE).

Copyright 2025-2026 [Carlos RIVERA](https://cmrivera.dev/).
