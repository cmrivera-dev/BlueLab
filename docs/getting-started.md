# Getting started with BlueLab

This guide walks through creating a small instrument server without assuming
much Python experience. You will select your hardware dependencies, configure
InfluxDB, add an instrument, define a measurement, and start the server.

## The three configuration layers

BlueLab separates three different kinds of configuration:

1. `pixi run configure` selects the optional Python libraries required by your
   hardware.
2. `config.json` contains the connection information for InfluxDB.
3. `instrument_server.py` defines the instruments and measurements in your
   experiment.

Selecting a driver does not create an instrument automatically. The server file
is where you provide hardware addresses, commands, measurement names, sampling
rates, and conversions.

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

The configurator opens in the terminal. Use the arrow keys to move through the
list and press Space to select or deselect a driver. You can also click entries
with the mouse. Select **Apply** when the list is correct. Run the configurator
again later to add or remove drivers.

For example, enable `visa` for an HP multimeter or another instrument that uses
SCPI commands over USB, GPIB, Ethernet, or a serial VISA resource. BlueLab keeps
NumPy and ZeroMQ in its core environment, so Red Pitaya support requires no
additional selection.

The configurator installs Python packages only. Vendor software such as NI-VISA,
NI-DAQmx, and FTDI D2XX drivers must be installed separately.

## 3. Configure InfluxDB

Create your private configuration file.

On Windows PowerShell:

```powershell
Copy-Item config.example.json config.json
```

On Linux:

```bash
cp config.example.json config.json
```

Open `config.json` and replace the example values:

```json
{
  "influxdb": {
    "url": "http://localhost:8086",
    "token": "your-influxdb-token",
    "org": "your-influxdb-organization"
  }
}
```

Make sure the organization exists in InfluxDB and create every bucket referenced
by your measurements, such as the `Main` bucket used in the examples below.

Do not commit `config.json`; it may contain a private API token and is ignored by
Git.

## 4. Open the server file

Open `instrument_server.py` in your text editor. This is the file you customize
for your experiment.

The template already initializes InfluxDB, starts external control, and waits for
a shutdown request. Your changes normally have two parts:

1. Add the driver import near the top of the file.
2. Create and configure the instrument inside `main()`, after
   `instruments = []` and before `ExternalControl` is created.

## 5. Add an instrument

The following example uses an HP 34401A digital multimeter.

Add this import near the top of `instrument_server.py`:

```python
from base.instruments.hp34401a import HP34401A
```

Then add the following inside `main()` after `instruments = []`:

```python
dmm = HP34401A("temperature_dmm", "GPIB::22::INSTR")
dmm.configure(mode="RES", range=100_000, resolution=0.1)
instruments.append(dmm)
```

In this example:

- `dmm` is the Python variable used later in the file.
- `"temperature_dmm"` is the unique name exposed by the BlueLab server.
- `"GPIB::22::INSTR"` is the VISA address of the physical instrument.
- `configure()` prepares the multimeter to measure resistance.
- `instruments.append(dmm)` makes the instrument available to external control.

Every instrument needs a unique BlueLab name. Hardware addresses depend on the
device and communication interface.

To list VISA resources visible to the configured runtime environment, run:

```console
pixi run --environment runtime python -c "import pyvisa; print(pyvisa.ResourceManager().list_resources())"
```

## 6. Add a measurement

After creating the multimeter, define a measurement:

```python
dmm.create_measurement(
    "cell_resistance",
    query="FETC?",
    refresh_rate=1,
    bucket="Main",
)
```

The arguments mean:

- `"cell_resistance"`: measurement name written to InfluxDB. Use a unique and
  descriptive name.
- `query="FETC?"`: command sent to the instrument for every reading.
- `refresh_rate=1`: wait one second between readings.
- `bucket="Main"`: InfluxDB bucket receiving the data.

Calling `create_measurement()` starts a background measurement loop. The loop
queries the instrument, converts the result to a number, and writes it to
InfluxDB until the server stops.

The correct query is instrument-specific. Consult the equipment programming
manual or an existing BlueLab driver.

## 7. Convert a raw measurement

You can provide a Python function that converts each raw value before it is
stored. For example, a linear photodiode calibration could be written as:

```python
def voltage_to_power(voltage):
    return 0.00152 * voltage - 0.00000729


photodiode.create_measurement(
    "optical_power",
    query="MEAS:VOLT?",
    refresh_rate=0.5,
    conv_function=voltage_to_power,
    save_not_converted=True,
)
```

With `save_not_converted=True`, BlueLab stores the converted measurement and an
additional raw measurement named `optical_power_raw`. Calibration coefficients
in this example are illustrative; use values established for your own sensor.

## 8. Add more instruments

Repeat the same pattern for each device:

```python
instrument = DriverClass("unique_name", "hardware_address")
instruments.append(instrument)
instrument.create_measurement("unique_measurement", query="COMMAND?")
```

Some devices, such as motors or serial controllers, may primarily receive
commands and may not need a continuously logged measurement.

## 9. Check and run the server

Check that the Python files compile:

```console
pixi run check
```

Start the configured server:

```console
pixi run server
```

BlueLab connects to the configured instruments, starts their measurement loops,
listens for external commands, and opens the runtime dashboard. Instruments with
recent successful measurements or commands appear in green. Failed instruments
remain visible in red while the rest of the server continues running.

Use the arrow keys or `j`/`k` to select an instrument. Press `c` to perform a
safe health check, `r` to reconnect the selected instrument, `p` to pause or
resume its measurement loops, and `e` to enable or disable its automatic retry.
`R` retries all offline instruments manually and `q` closes the dashboard and
shuts down the server. Automatic retries use increasing delays and stop after
five failed attempts. The detail panel shows the driver class, recent activity,
retry state, and latest connection error.

BlueLab writes runtime diagnostics to `logs/bluelab.log`, with three rotating
backups. If the dashboard exits unexpectedly, inspect the end of that file for
the exception and thread name. Reaching the automatic reconnect limit does not
stop the server; the affected instrument remains offline until a manual retry.
If the regular log ends without an exception, also inspect
`logs/bluelab-fault.log` for a native driver or interpreter crash.

## Common problems

### A Python package is missing

Run `pixi run configure`, enable the corresponding instrument support, and apply
the changes.

### The VISA instrument is not found

Check its cable, power, vendor driver, and VISA address. Confirm that it appears
in the `list_resources()` command shown above.

### NI-DAQ or Kinesis imports fail

Pixi installs the Python libraries, but the required Windows hardware drivers
must also be installed. Install NI-DAQmx for NI hardware or the FTDI D2XX driver
for Kinesis motors, then restart the terminal.

For Kinesis motors, BlueLab installs `pyft232`, but Windows must also provide the
FTDI D2XX driver and a discoverable `ftd2xx.dll`. Installing the current FTDI
driver package is preferred over copying the DLL manually.

### The instrument connects but no data appears

Check the InfluxDB URL, organization, token, bucket, instrument query, and the
terminal output. Test the query directly using the instrument manual when
possible.

### Another computer cannot reach the server

The ZeroMQ control server uses TCP port `8085`. Check the firewall and network
route. Use BlueLab only on a trusted network or through a VPN; the current server
does not provide authentication or encryption.
