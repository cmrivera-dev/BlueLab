# BlueLab

BlueLab is a clone-and-run Python server for controlling laboratory instruments, logging measurements to InfluxDB, and accepting real-time commands over ZeroMQ.

Originally developed as part of my PhD research on cesium microcell-based frequency references (thesis link coming soon!), BlueLab was used to control and characterize both a microwave atomic clock based on coherent population trapping (CPT) and an optical frequency reference operating at 459 nm. Its modular instrument-driver architecture allows users to adapt the framework to their own experimental setups and build custom instrument servers.

> [!WARNING]
> BlueLab controls physical hardware. Validate addresses, limits, commands, and emergency procedures before connecting real instruments. The current ZeroMQ server binds to all network interfaces on port `8085` without authentication or encryption. Use it only on a trusted network, behind a firewall or VPN, and never expose it directly to the public internet.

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

The configurator opens a terminal interface. Use the arrow keys and Space, or
click with the mouse, to select only the hardware support required by your
experiment, then choose **Apply**. Run it again at any time to add or remove
drivers; Pixi synchronizes the runtime environment and uninstalls packages that
are no longer required.
It changes only the `runtime` feature list in `pixi.toml`; the default core
dependencies remain unchanged. Save (commit) the resulting `pixi.toml` when the
hardware selection should be reproduced with a particular experiment.

Create your local configuration (Windows):

```powershell
Copy-Item config.example.json config.json
```

or Linux:

```bash
cp config.example.json config.json
```

Set the InfluxDB URL, token, and organization in `config.json`, then check and start the server:

Next, open `instrument_server.py`. This file describes your experiment: import
the drivers you need, create each instrument with its hardware address, append it
to the `instruments` list, and add the measurements that should be recorded.

For example, inside `main()` after `instruments = []`:

```python
from base.instruments.hp34401a import HP34401A

dmm = HP34401A("temperature_dmm", "GPIB::22::INSTR")
dmm.configure(mode="RES", range=100_000, resolution=0.1)
instruments.append(dmm)

dmm.create_measurement(
    "cell_resistance",
    query="FETC?",
    refresh_rate=1,
    bucket="Main",
)
```

The import belongs near the top of the file; the remaining lines belong inside
`main()`. Replace the instrument address, query, and measurement settings with
values appropriate for your equipment.

See the [step-by-step getting-started guide](docs/getting-started.md) for a fuller
explanation of instrument addresses, measurements, conversion functions, and
common errors.

Then check and start the server:

```console
pixi run check
pixi run server
```

`pixi run server` automatically uses the configured runtime environment. The
instruments themselves are still defined by the imports and instances in your
Python server file; selecting a driver only makes its dependencies available.

The server opens a compact runtime dashboard. Each registered instrument remains
visible even when it is disconnected: green means recent successful activity,
yellow means degraded or reconnecting, red means offline, and gray means that no
communication has occurred yet. Use the arrow keys or `j`/`k` to move, `c` to
check the selected connection, `r` to reconnect it, `p` to pause or resume its
measurements, and `e` to enable or disable automatic retry. Automatic retry stops after
five failures. `R` retries all offline instruments manually, and `q` closes the
dashboard and shuts down the server.

Runtime diagnostics are written to `logs/bluelab.log`. The file rotates at
approximately 2 MB and keeps three backups, so an unexpected dashboard or
worker-thread failure can be diagnosed without terminal output obscuring the
status table. Low-level Python/native crashes are additionally written to
`logs/bluelab-fault.log` when the interpreter can capture them.

## Quick start with Mamba

Unlike the Pixi workflow, the Mamba environment installs all instrument-related Python dependencies listed in `environment.yml`, regardless of which instruments are used. Selective dependency installation through the interactive configurator is only available with Pixi.

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
mamba env create -f environment.yml
mamba activate bluelab
```

Copy and edit `config.example.json` and configure your instruments in `instrument_server.py` as described in the Pixi section above, then start the server:

```console
python instrument_server.py
```

## How it works

1. `Instrument` provides the shared measurement, command, threading, and InfluxDB behavior.
2. Driver classes implement communication with individual instruments.
3. A server script creates the instruments needed for one experiment.
4. `ExternalControl` accepts real-time commands over ZeroMQ.
5. Active measurements are written to InfluxDB while the server is running.
6. The runtime dashboard reports instrument activity, connection failures, and
   ZeroMQ requests without replacing the Python server definition.

`instrument_server.py` is intentionally minimal. Add only the drivers and instrument instances required by your setup, or use it as the basis for a separate `*_server.py` in the repository root.
A direct Python server such as `ble_server.py` remains a supported workflow and
uses the same dashboard and status model.

## Optional instrument support

NumPy and pyzmq are core dependencies. The configurator manages the more specific
instrument dependencies:

| Instrument or protocol | Configurator option | Python dependency | External requirement |
| --- | --- | --- | --- |
| Arduino and generic serial devices | `serial` | `pyserial` | Device-specific serial/USB driver |
| SCPI instruments over VISA, including the HP 34401A and HP 53132A | `visa` | `pyvisa`, `pyvisa-py` | NI-VISA, Keysight IO Libraries, or another VISA backend |
| National Instruments DAQ devices | `nidaq` | `PyDAQmx` | NI-DAQmx; Windows only |
| Thorlabs Kinesis motors | `kinesis` | `pylablib`, `pyft232` | FTDI D2XX driver (`ftd2xx.dll`); Windows only |
| Thorlabs PM100 power meters | `pm100` | `ThorlabsPM100`, `pyvisa` | VISA backend; selecting PM100 also enables VISA support |
| TOPTICA laser controllers | `toptica` | `toptica-lasersdk` | Network access to the controller |

Pixi installs the Python packages but not vendor software such as NI-DAQmx,
NI-VISA, or FTDI D2XX drivers. Install those components separately before using
their corresponding drivers.

## Development

Install the Pixi development environment:

```console
pixi install --environment dev
pixi run --environment dev check
pixi run --environment dev lint
```

The initial lint task checks for critical Python errors without imposing a style
rewrite on the existing drivers. Hardware-free tests will use the same development
environment:

```console
pixi run --environment dev test
```

## Citation

If you use BlueLab in your research, please consider citing this software in your publications.

## License

BlueLab is licensed under the [Mozilla Public License 2.0](LICENSE).

Copyright 2025-2026 [Carlos RIVERA](https://cmrivera.dev/).
