# Getting started with BlueLab

This guide walks through creating and operating a laboratory instrument server using Pixi and TOML, without requiring Python programming experience. You will configure the software environment, connect to InfluxDB, add an instrument, and start acquiring measurements.

## Configuration overview

BlueLab separates software dependencies from experimental configuration:

- **Software environment:** `pixi run configure` selects the optional Python libraries required by your hardware.
- **Experimental configuration:** `server.toml` defines the server settings, InfluxDB connection, instruments, and measurements.

Enabling hardware support does not automatically create an instrument. Hardware addresses, commands, measurement names, acquisition intervals, and conversions are defined separately for each experimental setup.

For advanced setups, instruments and measurements can also be defined directly in Python.

## 1. Install BlueLab

Install [Pixi](https://pixi.sh/), then open a terminal and run:

```console
git clone https://github.com/cmrivera-dev/BlueLab.git
cd BlueLab
pixi install
```

## 2. Select your hardware support

Run the interactive hardware configurator:

```console
pixi run configure
```

Use the arrow keys and Space, or click with the mouse, to select the hardware support required by your experiment, then choose **Apply**.

For example, enable `visa` for an HP multimeter or another instrument that uses SCPI commands over USB, GPIB, Ethernet, or a serial VISA resource. NumPy and ZeroMQ are core dependencies, so Red Pitaya support requires no additional selection.

The configurator can be run again at any time to add or remove hardware support. The resulting `pixi.toml` can be version-controlled to reproduce the software environment for a particular experiment.

The configurator installs Python packages only. External vendor software, such as NI-VISA, NI-DAQmx, and FTDI D2XX drivers, must be installed separately. See the [optional instrument support table](../README.md#optional-instrument-support) for details.

## 3. Configure the server and InfluxDB

BlueLab requires an accessible InfluxDB 2 server for data logging. Before proceeding, make sure that InfluxDB is running and that you have:

- The server URL.
- An existing organization.
- A bucket for storing measurements, such as `Main`.
- An API token with write access to the required buckets.

Create a `server.toml` file in the BlueLab directory with the following settings:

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

The InfluxDB server may run locally or on another computer. Adjust the URL and organization accordingly.

> [!WARNING]
> The example ZeroMQ address binds to all network interfaces without authentication or encryption. Use BlueLab only on a trusted network, behind a firewall or VPN, and never expose the server directly to the public internet. For local-only access, use `tcp://127.0.0.1:8087`.

Set the referenced environment variable in the terminal session before starting BlueLab.

On Windows (PowerShell):

```powershell
$env:BLUELAB_INFLUXDB_TOKEN = "your-influxdb-token"
```

On Linux:

```bash
export BLUELAB_INFLUXDB_TOKEN="your-influxdb-token"
```

Using an environment variable keeps the InfluxDB token outside `server.toml`, allowing the experimental configuration to be version-controlled without exposing the token.

A literal `token` is also supported for private local configurations but must never be committed.

See [server.example.toml](../server.example.toml) for additional configuration options.

## 4. Start the server

Run the standard instrument server:

```console
pixi run server
```

The server opens its interactive terminal dashboard.

![BlueLab runtime dashboard](images/bluelab-dashboard.svg)

During startup, the dashboard displays instrument connection progress. Unavailable instruments are marked offline without preventing the remaining instruments from loading. Editing and runtime controls become available once initialization is complete.

The dashboard is divided into two panes:

- **Instruments:** configured actuators and measurement instruments.
- **Measurements:** background acquisitions associated with the selected instrument.

The runtime summary also reports the InfluxDB health status.

On the first run, both panes may be empty. Instruments and measurements can be added directly through the dashboard, with their definitions automatically saved to `server.toml`.

Press `s` to open the Settings window. The default InfluxDB bucket configured there is saved as `settings.default_bucket` in `server.toml` and pre-fills the bucket field for new measurements. The `settings.timestamp_timezone` value is an IANA timezone such as `Europe/Paris` and controls explicit timestamps generated by measurement loops.

## 5. Add an instrument

Focus the instrument pane and press `a` to add an instrument.

For example, to connect an HP 34401A digital multimeter over GPIB:

- **Driver:** `HP 34401A multimeter`
- **Name:** `temperature_dmm`
- **Address:** `GPIB::22::INSTR`

The name must be unique within the server. The hardware address depends on the device and communication interface.

Saving creates the runtime instrument and updates `server.toml`. If the device is unavailable, its entry remains visible as offline and can be reconnected later.

For VISA instruments, the available resources can be listed from another terminal using:

```console
pixi run --environment runtime python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

> [!WARNING]
> BlueLab communicates with physical hardware. Verify instrument addresses, operating limits, and commands before connecting devices or starting automated procedures.

## 6. Add a measurement

Select the instrument, press `Tab` to switch to its measurement pane, then press `a`.

For example, to periodically acquire resistance readings from the multimeter:

- **Name:** `cell_resistance`
- **Query:** `FETC?`
- **Acquisition interval:** `1` second
- **InfluxDB bucket:** `Main`

Saving creates the measurement definition in `server.toml` and starts its background acquisition.

The measurement loop queries the instrument, converts its response to a numeric value, and writes the result to InfluxDB at the configured interval. Acquisition continues while the measurement is active and the server is running.

The correct query and instrument settings depend on the device and the quantity being measured. Consult the equipment programming manual or the corresponding BlueLab driver.

Multiple measurements can be defined for the same instrument. Each runs in a separate thread, with synchronized access to the device.

Actuators, such as motorized stages or other controllers, may primarily receive commands and do not necessarily require background measurements.

## 7. Apply a measurement conversion

BlueLab supports declarative conversions in `server.toml`, allowing instrument readings to be converted into physical quantities before being written to InfluxDB.

For example, a linear photodiode voltage-to-power calibration can be defined as:

```toml
conversion = { type = "linear", slope = 1.52e-3, offset = -7.29e-6 }
save_raw = true
```

The converted value is calculated from the instrument reading using the specified slope and offset. The units of the result depend on the calibration coefficients.

For a measurement named `optical_power`, setting `save_raw = true` also stores the unconverted reading as `optical_power_raw`.

A thermistor resistance-to-temperature conversion can instead use the Steinhart-Hart model:

```toml
conversion = { type = "steinhart_hart", a = 1.129241e-3, b = 2.341077e-4, c = 8.775468e-8 }
save_raw = true
```

The coefficients shown in these examples are illustrative. Use the calibration coefficients and units appropriate for your sensor.

Without a conversion entry, the numeric instrument response is stored unchanged.

Conversions and advanced driver settings can be edited directly in `server.toml` and are preserved when instrument or measurement definitions are edited through the dashboard.

## 8. Equivalent TOML configuration

Instruments and measurements created through the dashboard are represented as TOML tables. They can also be defined manually.

For example, a multimeter configured for resistance measurements, with an associated thermistor temperature conversion, can be defined as follows:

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
name = "cell_temperature"
query = "FETC?"
refresh_rate = 1.0
bucket = "Main"
save_raw = true
conversion = { type = "steinhart_hart", a = 1.129241e-3, b = 2.341077e-4, c = 8.775468e-8 }
```

In this example, the stored measurement represents the converted temperature, while `cell_temperature_raw` retains the original resistance reading.

The instrument-specific settings configure the measurement mode, range, and resolution. Other drivers may expose different settings, such as frequency counter gate times or NI-DAQ channels and limits.

The dashboard updates `server.toml` after each successful structural edit. Manually defined advanced settings are preserved.

Keeping this file under version control allows the experimental configuration to be reproduced or adapted to another setup.

## 9. Operate the server

The runtime dashboard provides interactive control of instruments and measurements while background acquisitions remain active.

Instrument status is indicated by color:

| Color | Status |
| --- | --- |
| Green | Recent successful activity |
| Yellow | Communication error or retry in progress |
| Red | Offline |
| Gray | No communication has occurred yet |

The following keyboard shortcuts are available:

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
| `q` | Close the dashboard and shut down the server |

The detail panel displays information about the selected entry, including its driver, recent activity, retry state, and latest connection error.

Automatic reconnection attempts use increasing delays and stop after five failures. The affected instrument remains offline until a manual retry, without interrupting the operation of other instruments.

Instruments without active measurements receive an automatic health check once per minute when supported by their driver.

## 10. Visualize recorded measurements

Background measurements are stored in the configured InfluxDB buckets and can be accessed independently of the BlueLab server.

Use the InfluxDB interface to verify that measurements are being recorded, inspect their values, and query historical data.

External visualization tools such as [Grafana](https://grafana.com/) can connect to InfluxDB to create live experimental dashboards, display measurement trends, and monitor experimental quantities over extended periods.

Grafana is optional and is installed and configured separately from BlueLab.

## 11. Optional: define instruments in Python

For experimental setups requiring custom instrument initialization, drivers, or conversion functions, instruments and measurements can be defined directly in Python instead of TOML.

The general pattern for creating an instrument and its associated measurements is:

```python
instrument = DriverClass("unique_name", "hardware_address")
instruments.append(instrument)
instrument.create_measurement("unique_measurement", query="COMMAND?")
```

Here, `DriverClass` represents the appropriate instrument driver, and the query must be adapted to the device.

The configured instruments are then passed to `run_dashboard()`. Custom Python servers can also use the `ServerConfiguration` helper to load shared server and InfluxDB settings.

Python-defined instruments and measurements appear in the same dashboard panes and retain runtime controls, including pausing and reconnecting. However, their definitions are marked as Python-owned and cannot be structurally edited through the dashboard. BlueLab never rewrites Python source files.

Custom conversion functions remain explicit in Python rather than being loaded from TOML.

An experimental project may use TOML-defined servers, Python-defined servers, or both, depending on its requirements.

## Runtime diagnostics

BlueLab writes diagnostic information to:

- `logs/bluelab.log`: runtime errors, instrument communication failures, and worker-thread exceptions.
- `logs/bluelab-fault.log`: low-level Python or native crashes, when they can be captured by the interpreter.

The main log rotates at approximately 2 MB and retains three backups.

If an instrument fails or the dashboard exits unexpectedly, inspect the latest entries in these files to identify the cause.

## Common problems

### A Python package is missing

Run `pixi run configure`, enable the corresponding hardware support, and apply the changes.

### A VISA instrument is not found

Check the instrument's power supply, communication cable, VISA backend, and hardware address.

List the available VISA resources using:

```console
pixi run --environment runtime python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

If the instrument does not appear, verify that the required vendor software and communication drivers are installed.

### NI-DAQ or Kinesis imports fail

Pixi installs the Python dependencies but not the required Windows hardware drivers.

Install NI-DAQmx for National Instruments hardware or the FTDI D2XX driver for Thorlabs Kinesis motors, then restart the terminal.

For Kinesis motors, BlueLab installs `pyft232`, but Windows must also provide the FTDI D2XX driver and a discoverable `ftd2xx.dll`. Installing the current FTDI driver package is preferred over copying the DLL manually.

### InfluxDB is unavailable

Check that:

- The InfluxDB server is running and accessible.
- The URL and organization in `server.toml` are correct.
- The token environment variable is defined in the terminal session used to launch BlueLab.
- The token has the required permissions.

Check the InfluxDB health status in the runtime dashboard and inspect `logs/bluelab.log` for connection or authentication errors.

### The instrument connects but no data appears

Check that:

- The measurement is active.
- The instrument query returns a valid numeric response.
- The instrument is configured for the intended measurement mode.
- The specified InfluxDB bucket exists.
- The API token has write access to that bucket.
- Any configured conversion is appropriate for the instrument response.

Consult the instrument programming manual and inspect the runtime logs for acquisition or data logging errors.

### Another computer cannot reach the server

Check `external_control_address` in the `[server]` section of `server.toml`, together with the corresponding firewall rules and network configuration.

An address bound to `127.0.0.1` accepts only local connections, while `tcp://*:8087` listens on all available network interfaces.

The current ZeroMQ server does not provide authentication or encryption. Remote access should be restricted to trusted networks or provided through a VPN.

## Further information

- [BlueLab README](../README.md)
- [Example server configuration](../server.example.toml)
- [Optional instrument support](../README.md#optional-instrument-support)
- [Python-defined servers](../README.md#python-defined-servers)
