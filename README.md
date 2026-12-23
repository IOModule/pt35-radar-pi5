# pt35-radar-pi5

Touch-friendly Tkinter GUI (`pt35pi5mmwc3.py`) for **Raspberry Pi 5 / PocketTerm** to control and monitor the ESP32-C3 servo-mounted mmWave radar (`pt35radarC`).

## One-Command Install (Raspberry Pi 5 / PocketTerm)

```bash
curl -fsSL https://raw.githubusercontent.com/IOModule/pt35-radar-pi5/main/install.sh | bash
```

This automatically:
- Installs `python3`, `python3-tk`, `python3-serial`, `python3-venv`, `alsa-utils`, and PipeWire/PulseAudio playback tools (PEP 668 safe on RPi OS Bookworm/Trixie)
- Downloads the app to `~/pt35-radar-pi5`
- Sets up `dialout`/`tty`/`audio` group access plus a udev rule so USB-TTL (`/dev/ttyUSB*`) and ESP32-C3 USB-C (`/dev/ttyACM*`) work immediately without rebooting
- Installs the `pt35radar` command and creates a Desktop / Applications menu shortcut

## Usage

```bash
pt35radar                     # Launch 640x480 window (auto-detects USB/ACM port)
pt35radar --fullscreen        # Fullscreen for PocketTerm (F11 / Esc toggles)
pt35radar --port /dev/ttyUSB0 # Force a specific serial port
```

## Features
- **Auto-reconnect serial loop** (`115200` baud) supporting USB-TTL adapters (`ttyUSB*`), native ESP32-C3 USB-C (`ttyACM*`), and `/dev/serial0` without pulsing DTR/RTS
- **Live distance & speed readout** (`cm` and `cm/s`) with motion classification (`PRESENT`, `SLOW MOVE`, `FAST MOVE`)
- **Touch controls** for `OPEN RADAR`, `CLOSE RADAR`, and `BEEP: ON/OFF`
- **Built-in audio beeps** auto-selecting `pw-play`, `paplay`, or `aplay`
- **Bounded serial log** (last 500 lines) for long-running sessions

## Serial Protocol (`115200` baud, newline-terminated)
- **Commands sent to ESP32-C3:** `OPEN`, `CLOSE`
- **Status / sensor messages received:** `STATUS:BOOT_CLOSED`, `STATUS:ROTATING_OUT`, `STATUS:ROTATING_IN`, `STATUS:OPEN_ACTIVE`, `STATUS:CLOSED_IDLE`, `SENSOR:DETECTED:<cm>`, `SENSOR:CLEAR`

## License
MIT © nelhorr (IOModule)
