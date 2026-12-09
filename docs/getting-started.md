# Getting started with BlueLab

This guide walks through creating a small instrument server without assuming much Python experience. You will select your hardware dependencies, configure InfluxDB, add an instrument, define a measurement, and start the server.

## The configuration layers

BlueLab separates two different kinds of configuration:

1. `pixi run configure` selects the optional Python libraries required by your hardware.
2. `server.toml` contains the server address, InfluxDB connection information, instruments, and measurements created through the terminal dashboard. A Python server can define advanced or custom behavior instead.

Selecting a driver does not create an instrument automatically. The server file is where you provide hardware addresses, commands, measurement names, sampling rates, and conversions.

## 1. Install BlueLab

Install [Pixi](https://pixi.sh/), then open a terminal and run:

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
pixi install
```

## 2. Select your hardware support

Run the interactive configurator:

```console
pixi run configure
```

The configurator opens in the terminal. Use the arrow keys to move through the list and press Space to select or deselect a driver. You can also click entries with the mouse. Select **Apply** when the list is correct. Run the configurator again later to add or remove drivers.

For example, enable `visa` for an HP multimeter or another instrument that uses SCPI commands over USB, GPIB, Ethernet, or a serial VISA resource. BlueLab keeps NumPy and ZeroMQ in its core environment, so Red Pitaya support requires no additional selection.

The configurator installs Python packages only. Vendor software such as NI-VISA, NI-DAQmx, and FTDI D2XX drivers must be installed separately.

## 3. Configure InfluxDB

Create `server.toml` with the operational settings:

```toml
[server]
external_control_address = "tcp://*:8087"

[influxdb]
url = "http://localhost:8086"
org = "your-influxdb-organization"
token_env = "BLUELAB_INFLUXDB_TOKEN"
```

Make sure the organization exists in InfluxDB and create every bucket referenced by your measurements, such as the `Main` bucket used in the examples below.

Set the token environment variable before starting BlueLab. In PowerShell:

```powershell
$env:BLUELAB_INFLUXDB_TOKEN = "your-influxdb-token"
```

or on Linux:

```bash
export BLUELAB_INFLUXDB_TOKEN="your-influxdb-token"
```

The environment variable keeps the secret out of `server.toml`, so the file can be committed safely. A literal `token = "..."` is accepted instead of `token_env` for a private local configuration, but a file containing it must not be committed. The standard server loads these settings automatically. A custom Python server can load them with the `ServerConfiguration` helper.

## 4. Start the dashboard

Run the standard server:

```console
pixi run server
```

The dashboard opens and displays connection progress. Editing and runtime-control buttons remain disabled until loading completes, while **Close** remains available. A failed device remains visible as offline and does not prevent the remaining devices from loading.

The first run may show an empty instrument pane. Instrument and measurement definitions are added to the `server.toml` created in the previous step.

The left pane contains instruments. The right pane contains measurements for the selected instrument. Press `Tab` to switch panes. In either pane:

- `a` adds an entry.
- `e` edits the selected entry.
- `x` removes it after confirmation.

## 5. Add an instrument

Focus the instrument pane and press `a`. Choose the driver, provide a unique BlueLab name, and enter the hardware address. For example:

- Driver: `HP 34401A multimeter`
- Name: `temperature_dmm`
- Address: `GPIB::22::INSTR`

Saving immediately updates `server.toml` and creates the runtime instrument. If the device is disconnected, its entry remains visible in red and can be retried later. Hardware addresses depend on the device and communication interface.

To list VISA resources visible to the configured runtime environment, run:

```console
pixi run --environment runtime python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

## 6. Add a measurement

Select the instrument, press `Tab` to focus its measurement pane, then press `a`. Enter:

- `"cell_resistance"`: measurement name written to InfluxDB. Use a unique and descriptive name.
- `FETC?`: command sent to the instrument for every reading.
- `1`: interval in seconds between readings.
- `Main`: InfluxDB bucket receiving the data.

Saving starts the background measurement loop and records the definition under the selected instrument in `server.toml`. The loop queries the instrument, converts the response to a number, and writes it to InfluxDB until removed or the server stops.

The correct query is instrument-specific. Consult the equipment programming manual or an existing BlueLab driver.

## 7. Add a declarative conversion

BlueLab supports validated linear and Steinhart-Hart conversions directly in `server.toml`. For example, a photodiode voltage-to-power calibration is:

```toml
conversion = { type = "linear", slope = 1.52e-3, offset = -7.29e-6 }
save_raw = true
```

For a measurement named `optical_power`, `save_raw = true` also stores `optical_power_raw`. Calibration coefficients in this example are illustrative; use values established for your own sensor. A thermistor may instead use:

```toml
conversion = { type = "steinhart_hart", a = 1.129241e-3, b = 2.341077e-4, c = 8.775468e-8 }
```

No conversion entry means the numeric instrument response is stored unchanged. Arbitrary Python functions are not loaded from TOML; genuinely custom behavior remains available through a Python-defined server.

Python-created instruments and measurements appear in the same two panes and support runtime checks, reconnects, and pausing. Their definition is labeled `Python` and cannot be added, edited, or removed through the TUI because BlueLab does not rewrite source code.

## 8. TOML format

The equivalent declarative configuration looks like this:

```toml
[[instrument]]
name = "temperature_dmm"
driver = "hp34401a"
address = "GPIB::22::INSTR"

[instrument.settings]
mode = "RES"
range = 100000
resolution = 0.1

[[instrument.measurement]]
name = "cell_resistance"
query = "FETC?"
refresh_rate = 1.0
bucket = "Main"
save_raw = true
conversion = { type = "steinhart_hart", a = 1.129241e-3, b = 2.341077e-4, c = 8.775468e-8 }
```

The dashboard updates this file after each successful structural edit. When the InfluxDB token is supplied through `token_env`, `server.toml` contains no secret and may be committed when the setup should be reproducible. Advanced settings and conversions are preserved by the current TUI and edited directly in TOML.

## 9. Optional: define instruments in Python

For behavior that cannot be described in `server.toml`, a custom Python server can create each device and measurement directly:

```python
instrument = DriverClass("unique_name", "hardware_address")
instruments.append(instrument)
instrument.create_measurement("unique_measurement", query="COMMAND?")
```

Some devices, such as motors or serial controllers, may primarily receive commands and may not need a continuously logged measurement.

## 10. Runtime controls

Check that the Python files compile:

```console
pixi run check
```

Start the configured server:

```console
pixi run server
```

BlueLab connects to the configured instruments, starts their measurement loops, listens for external commands, and opens the runtime dashboard. Instruments with recent successful measurements or commands appear in green. Failed instruments remain visible in red while the rest of the server continues running.

Use the arrow keys or `j`/`k` to select an entry and `Tab` to switch panes. Press `p` to pause or resume the selected instrument or measurement, according to the active pane. Press `r` to reconnect the selected instrument and restart its retry counter. `R` retries all offline instruments manually and `q` closes the dashboard and shuts down the server. Automatic retries use increasing delays and stop after five failed attempts. Instruments without measurements receive an automatic health check once per minute when their driver supports it; successful measurement reads already provide the same liveness signal. The detail panel shows the driver class, recent activity, retry state, and latest connection error.

BlueLab writes runtime diagnostics to `logs/bluelab.log`, with three rotating backups. If the dashboard exits unexpectedly, inspect the end of that file for the exception and thread name. Reaching the automatic reconnect limit does not stop the server; the affected instrument remains offline until a manual retry. If the regular log ends without an exception, also inspect `logs/bluelab-fault.log` for a native driver or interpreter crash.

## Common problems

### A Python package is missing

Run `pixi run configure`, enable the corresponding instrument support, and apply the changes.

### The VISA instrument is not found

Check its cable, power, vendor driver, and VISA address. Confirm that it appears in the `list_resources()` command shown above.

### NI-DAQ or Kinesis imports fail

Pixi installs the Python libraries, but the required Windows hardware drivers must also be installed. Install NI-DAQmx for NI hardware or the FTDI D2XX driver for Kinesis motors, then restart the terminal.

For Kinesis motors, BlueLab installs `pyft232`, but Windows must also provide the FTDI D2XX driver and a discoverable `ftd2xx.dll`. Installing the current FTDI driver package is preferred over copying the DLL manually.

### The instrument connects but no data appears

Check the InfluxDB URL, organization, token, bucket, instrument query, and the terminal output. Test the query directly using the instrument manual when possible.

### Another computer cannot reach the server

Check `external_control_address` in the `[server]` section, then check the corresponding firewall rule and network route. Use BlueLab only on a trusted network or through a VPN; the current server does not provide authentication or encryption.
