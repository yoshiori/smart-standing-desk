# smart-standing-desk

Control a FlexiSpot EN1B standing desk from the LAN with an M5Stack Core running ESPHome,
so that answering a stand-coach nudge moves the desk.

The desk's controller box (label `E1B-JA`) speaks the same RJ45 UART protocol as the
desks supported by [iMicknl/LoctekMotion_IoT](https://github.com/iMicknl/LoctekMotion_IoT).
The original control panel is unplugged: with it connected, the panel holds the command
line at 5V and the M5Stack's commands are ignored.

> [!WARNING]
> Use this at your own risk. It is a personal project, tested on one desk, and not affiliated
> with FlexiSpot. Wiring mistakes can damage the controller, the ESP32 or the desk. Commands
> move heavy furniture near people, possibly from another room: keep the area clear and the
> desk's power plug within reach. The LAN API has no password, so do not expose it to the internet.

## Hardware

- FlexiSpot EN1B, controller `E1B-JA`
- M5Stack Core (Basic / Gray, ESP32)
- LAN cable (straight-through, all 8 wires), RJ45-to-screw-terminal adapter
- Small signal diode (for pin 5), jumper wires, USB power supply

No RJ45 splitter is needed, since the original control panel is unplugged.

| RJ45 pin | Role | M5Stack |
|---|---|---|
| 4 | Wake line: controller listens only while HIGH | G5 (GPIO5), held HIGH |
| 5 | Controller TX (height frames), 5V | R2 (GPIO16), through a diode |
| 6 | Commands to the controller, 5V | T2 (GPIO17) |
| 7 | GND | G |
| 8 | +5V | not connected |

Pin 5 carries 5V, which is outside the ESP32 spec, so a small signal diode sits in that wire
with its cathode (the band) on the RJ45 side. It only lets the controller pull the line down;
GPIO16's internal pull-up supplies the HIGH level. Pins 4 and 6 are driven by the M5Stack at
3.3V, which the controller accepts.

The M5Stack is powered over USB. **Do not wire pin 8 to its 5V pin**: the battery inside the
M5Stack's bottom case (soldered, under the "BOTTOM" board) feeds the same 5V net, as does USB.
Connect USB first and the LAN cable second; unplug in the reverse order.

This M5Stack (board dated 2018.3) does not start by itself when power is applied: press the
red button once after a power cut. If the screen shows `--` instead of a height, check the GND
wire first.

## Setup

```sh
uv tool install esphome
cp esphome/secrets.yaml.example esphome/secrets.yaml   # fill in Wi-Fi
esphome run --device /dev/ttyUSB0 esphome/desk.yaml     # first flash over USB
esphome run esphome/desk.yaml                            # later: over the air
```

## The `desk` command

Needs only Python 3 (standard library).

```sh
bin/desk status   # prints the height, e.g. "74.0 cm"
bin/desk stand    # memory 2, 105 cm
bin/desk sit      # memory 3, 74 cm
bin/desk stop
bin/desk save stand   # store the current height as the standing height (or: save sit)
```

`save` overwrites the old height in the controller, and is refused while the desk moves.

`stand` and `sit` return once the M5Stack accepts the command, not when the desk arrives.
They are sent only if the height can be read, and never twice: without a reply the desk may
already be moving. `status` and `stop` are retried. Errors go to stderr with exit code 1.
The M5Stack only knows memory numbers; `MEMORY` in `bin/desk` maps them to standing and sitting.
Set `DESK_URL` if the M5Stack is not at `http://192.168.0.15`.

Tests run against a fake M5Stack, so the desk does not move:

```sh
python3 -m unittest discover -s tests
```

## LAN API

ESPHome `web_server` (v3), without a password. POST needs a `Content-Length` header.

| Request | Effect |
|---|---|
| `GET /sensor/height` | current height |
| `POST /button/memory_1/press` (also `_2`, `_3`) | move to a height stored in the controller |
| `POST /button/stop/press` | stop |
| `POST /number/move_to_height/set?value=100` | move to any height, 74 to 123 cm in 0.5 cm steps |
| `POST /button/save_memory_1/press` (also `_2`, `_3`) | overwrite a stored height with the current one |
| `GET /text_sensor/save_result` | outcome of the last save, e.g. `3 sent memory_2 105.0 cm` |
| `POST /button/wake/press` | make the controller report its height again (takes 3 s, ignored while moving) |

```sh
curl -s http://192.168.0.15/sensor/height
curl -s -X POST -H 'Content-Length: 0' http://192.168.0.15/button/memory_2/press
```

A button always answers 200, even when a save is refused because the desk is moving or stopped
less than about 3 s ago. Read `save_result`: its number goes up with every attempt, and it says
`sent` or `refused`. The controller itself does not confirm a save.

Memory positions live in the controller, so they still work with the panel unplugged.
The controller runs a preset to its end by itself, so Stop interrupts it with one brief up/down
command against the movement. This was found by testing on this desk, not in any manual.
The M5Stack's own buttons: left = stop, middle = up while held, right = down while held.

## Diagnostics

- `esphome/diagnostics/desk-readonly.yaml`: listen only, log every frame from the controller
- `esphome/diagnostics/desk-level.yaml`: count edges on GPIO16 (is the wire actually connected?)
- `tools/decode-height.awk`: turn logged height frames into numbers

## License

[MIT](LICENSE). The height sensor component and the command frames come from
[iMicknl/LoctekMotion_IoT](https://github.com/iMicknl/LoctekMotion_IoT) (MIT, Mick Vleeshouwer).
