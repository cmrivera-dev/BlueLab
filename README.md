# BlueLab

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25025607.svg)](https://doi.org/10.5281/zenodo.25025607)
[![Release](https://img.shields.io/github/v/release/cmrivera-dev/BlueLab)](https://github.com/cmrivera-dev/BlueLab/releases/latest)
[![License](https://img.shields.io/github/license/cmrivera-dev/BlueLab)](https://github.com/cmrivera-dev/BlueLab/blob/HEAD/LICENSE)
[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Pixi](https://img.shields.io/badge/environment-Pixi-7545A8)](https://pixi.sh/)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-blue)
[![InfluxDB](https://img.shields.io/badge/InfluxDB-2.x-22ADF6?logo=influxdb&logoColor=white)](https://www.influxdata.com/)
[![ZeroMQ](https://img.shields.io/badge/communication-ZeroMQ-DF0000)](https://zeromq.org/)

BlueLab is a modular, clone-and-run laboratory instrument control and data acquisition framework designed to centralize access to experimental hardware and automate measurement routines. It provides a common interface for communicating with actuators and measurement instruments, enabling local and remote operation of experimental setups while continuously recording data in the background.

![BlueLab runtime dashboard](docs/images/bluelab-dashboard.svg)

Originally developed as part of my PhD research on cesium microcell-based frequency references (thesis link coming soon!), BlueLab was used to control and characterize both a microwave atomic clock based on coherent population trapping (CPT) and an optical frequency reference operating at 459 nm. Its modular architecture allows users to adapt the framework to their own experimental setups.

## Key features

- **Unified instrument control:** common interface for instruments using VISA/SCPI, GPIB, USB, serial communication, TCP/IP, and vendor-specific libraries.
- **Concurrent acquisition:** multithreaded measurements with synchronized instrument access and independent error recovery.
- **Experimental automation:** local or remote control through custom scripts via ZeroMQ without interrupting background acquisitions.
- **Continuous data logging:** timestamped measurements in InfluxDB, with configurable acquisition rates, physical-unit conversions, and optional raw data retention.
- **Live monitoring:** recorded data can be visualized using external tools such as Grafana.
- **Interactive dashboard:** configure instruments, manage measurements, and monitor connection status during operation.
- **Modular and reproducible setups:** extensible instrument drivers and version-controlled TOML or Python configurations.

## How it works

BlueLab runs as a central instrument server between the experimental hardware, external clients, and data storage infrastructure.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/bluelab-architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/bluelab-architecture-light.svg">
  <img alt="BlueLab functional architecture" src="docs/images/bluelab-architecture-light.svg">
</picture>

<br>

Instrument-specific drivers translate commands and queries into the communication protocols required by each device. Individual background measurements run in separate threads, accommodating different acquisition intervals and instrument communication times.

Local or remote clients communicate with the server over ZeroMQ to retrieve measurements, modify instrument settings, and coordinate experimental procedures. Access to each instrument is synchronized to prevent conflicting communication operations, allowing external control and background measurements to coexist without interrupting the overall acquisition process.

Background measurements are recorded in InfluxDB, independently of external client activity.

> [!WARNING]
> BlueLab controls physical hardware. Validate addresses, limits, commands, and emergency procedures before connecting real instruments. The example ZeroMQ configuration binds to all network interfaces without authentication or encryption. Use it only on a trusted network, behind a firewall or VPN, and never expose it directly to the public internet.

## Supported instruments

BlueLab currently supports the following instruments and communication interfaces:

- Arduino and other serial devices.
- VISA/SCPI instruments, including the following tested models:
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
- Vendor drivers or SDKs required by the selected instruments (see [Optional instrument support](#optional-instrument-support)).

## Quick start with Pixi

Clone the repository, install the core environment, and launch the hardware configurator:

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
pixi install
pixi run configure
```

Use the arrow keys and Space, or click with the mouse, to select the hardware support required by your experiment, then choose **Apply**.

The configurator updates only the `runtime` feature list in `pixi.toml` and synchronizes the corresponding dependencies. It can be run again at any time to add or remove hardware support. Commit the resulting `pixi.toml` to reproduce the environment for a particular experiment.

Create `server.toml` with the server and InfluxDB settings:

```toml
[server]
external_control_address = "tcp://*:8087"

[influxdb]
url = "http://localhost:8086"
org = "your-influxdb-organization"
# token = "your-secret-token" # Not recommended
# Do not commit this file with a token. Use an environment variable instead:
token_env = "BLUELAB_INFLUXDB_TOKEN"
```

Set the referenced token for the current PowerShell session:

```powershell
$env:BLUELAB_INFLUXDB_TOKEN = "your-influxdb-token"
```

Or on Linux:

```bash
export BLUELAB_INFLUXDB_TOKEN="your-influxdb-token"
```

Start the server:

```console
pixi run server
```

The server can start without any instruments. Instruments and measurements can then be added directly through the runtime dashboard, as described below.

See the [example configuration](server.example.toml) and the [step-by-step getting-started guide](docs/getting-started.md) for additional configuration options.

## Runtime dashboard

The dashboard displays instruments in the left pane and the measurements associated with the selected instrument in the right pane.

During startup, a progress bar indicates instrument initialization, and each instrument appears as soon as its connection attempt finishes. Unavailable instruments are marked offline without preventing the remaining instruments from loading. Controls become available once initialization is complete.

Instrument status is indicated by color:

- **Green:** recent successful activity.
- **Yellow:** communication error or retry in progress.
- **Red:** offline.
- **Gray:** no communication has occurred yet.

The dashboard provides the following keyboard controls:

| Key | Action |
| --- | --- |
| Arrow keys or `j`/`k` | Navigate within a pane |
| `Tab` | Switch between instrument and measurement panes |
| `a` | Add an instrument or measurement |
| `e` | Edit the selected entry |
| `x` | Remove the selected entry after confirmation |
| `p` | Pause or resume the selected instrument or measurement |
| `r` | Reconnect the selected instrument and reset its retry counter |
| `R` | Reconnect all offline instruments |
| `s` | Open server settings |
| `q` | Close the dashboard |

When adding an instrument, specify its unique name, hardware address, and driver. Measurements are defined by their query, acquisition interval, and InfluxDB bucket, together with any optional processing or driver-specific settings. Press `s` to change the default bucket suggested for new measurements, the IANA timezone used for explicit measurement timestamps, and whether paused acquisitions remain paused after restarting. Dashboard settings are saved in `server.toml`; remembered runtime state is maintained separately in `server.state.json`.

Automatic retry stops after five failures, while idle connection checks run once per minute.

## Experimental configuration

BlueLab supports two approaches to defining an experimental setup.

### TOML-defined servers

The standard server (`instrument_server.py`) loads instrument and measurement definitions from `server.toml`. Changes made through the dashboard are saved to this file, allowing experimental configurations to be reused and version-controlled.

TOML measurements support built-in `linear` and `steinhart_hart` conversions, optional retention of unconverted values, and explicit timestamps. Driver-specific settings can define parameters such as multimeter range, counter gate time, and NI-DAQ channels and limits. These advanced fields are preserved when entries are edited through the dashboard.

Use `token_env` to keep the InfluxDB token outside the configuration file. A literal `token` is also supported for private local configurations but must never be committed.

### Python-defined servers

For setups requiring custom initialization, drivers, or conversion functions, instruments and measurements can be defined directly in Python and passed to `run_dashboard()`.

Python-defined entries retain the same runtime controls and status reporting but cannot be structurally edited through the dashboard. BlueLab never modifies Python source files.

Custom servers can also use the `ServerConfiguration` helper to load shared server and InfluxDB settings.

### Using BlueLab as a submodule

When BlueLab is included as a submodule in an experimental project containing its own `server.toml`, start the server from the experiment directory with:

```console
pixi run --manifest-path ./BlueLab/pixi.toml --environment runtime parent-server
```

## Quick start with Mamba

The Mamba environment provides BlueLab's core, serial, and VISA dependencies. For configurable hardware-specific dependency sets, use Pixi instead.

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
mamba env create -f environment.yml
mamba activate bluelab
```

Copy `server.example.toml` to `server.toml`, configure the server and InfluxDB settings as described in the Pixi quick start, and run:

```console
python instrument_server.py
```

## Optional instrument support

NumPy and pyzmq are core dependencies. Additional Python packages are selected through the Pixi hardware configurator.

| Instrument or protocol | Configurator option | Python dependency | External requirement |
| --- | --- | --- | --- |
| Arduino and generic serial devices | `serial` | `pyserial` | Device-specific serial/USB driver |
| SCPI instruments over VISA | `visa` | `pyvisa`, `pyvisa-py` | NI-VISA, Keysight IO Libraries, or another VISA backend |
| National Instruments DAQ devices | `nidaq` | `PyDAQmx` | NI-DAQmx; Windows only |
| Thorlabs Kinesis motors | `kinesis` | `pylablib`, `pyft232` | FTDI D2XX driver (`ftd2xx.dll`); Windows only |
| Thorlabs PM100 power meters | `pm100` | `ThorlabsPM100`, `pyvisa` | VISA backend; selecting PM100 also enables VISA support |
| TOPTICA laser controllers | `toptica` | `toptica-lasersdk` | Network access to the controller |

Pixi and Mamba install Python dependencies but do not install the InfluxDB server or external vendor software. These components must be installed separately.

## Runtime diagnostics

Runtime diagnostics are written to `logs/bluelab.log`, keeping diagnostic output separate from the terminal dashboard. The log file rotates at approximately 2 MB and retains three backups.

Low-level Python or native crashes are additionally recorded in `logs/bluelab-fault.log` when the interpreter can capture them.

## Citation

If you use BlueLab in your research, please consider citing it in your publications.

DOI: [10.5281/zenodo.25025607](https://doi.org/10.5281/zenodo.25025607)

```bibtex
@software{rivera_aguilar_2026_bluelab,
  author    = {Rivera-Aguilar, Carlos Manuel},
  title     = {BlueLab},
  year      = {2026},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25025607},
  url       = {https://doi.org/10.5281/zenodo.25025607}
}
```

Citation metadata is also available in the [CITATION.cff](CITATION.cff) file.

## License

BlueLab is licensed under the [GNU General Public License v3.0](LICENSE).

Copyright 2025-2026 [Carlos RIVERA](https://cmrivera.dev/).
