#!/usr/bin/env python3
"""
mmWave Radar Control GUI for Raspberry Pi 5 / PocketTerm.
Communicates over 115200 baud serial with the ESP32-C3 radar controller (pt35radarC).
"""

import argparse
import math
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import wave
import tkinter as tk
from tkinter import scrolledtext

import serial
import serial.tools.list_ports

MAX_LOG_LINES = 500


class RadarApp:
    def __init__(self, root, port_override=None, baud=115200, fullscreen=False, geometry="640x480"):
        self.root = root
        self.root.title("mmWave Radar Control")
        self.root.configure(bg="#121212")

        if fullscreen:
            self.root.attributes("-fullscreen", True)
        else:
            self.root.geometry(geometry)
            self.root.minsize(420, 300)

        self.fullscreen = fullscreen
        self.root.bind("<F11>", self.toggle_fullscreen)
        self.root.bind("<Escape>", self.exit_fullscreen)

        self.port_override = port_override
        self.baud = baud
        self.ser = None
        self.running = True
        self.last_dist = None
        self.last_dist_time = None
        self.last_beep_time = 0.0
        self.last_err_msg = None
        self.sound_enabled = True
        self.audio_cmd = self._detect_audio_player()

        # Pre-generate two clean beep WAV files in /tmp (no external audio libs needed)
        self.slow_wav = self._make_beep_wav(freq=520, duration=0.09, volume=0.4)
        self.fast_wav = self._make_beep_wav(freq=1150, duration=0.06, volume=0.6)

        # Top Status Banner
        self.status_label = tk.Label(
            root, text="DISCONNECTED", font=("Helvetica", 18, "bold"),
            bg="#333333", fg="white", height=2
        )
        self.status_label.pack(fill=tk.X, padx=10, pady=(8, 4))

        # Distance & Speed Display Row
        readout_frame = tk.Frame(root, bg="#1E1E1E")
        readout_frame.pack(fill=tk.X, padx=10, pady=4)

        self.dist_label = tk.Label(
            readout_frame, text="-- cm", font=("Helvetica", 34, "bold"),
            bg="#1E1E1E", fg="#00E5FF", width=8
        )
        self.dist_label.pack(side=tk.LEFT, expand=True, fill=tk.X, pady=8)

        self.speed_label = tk.Label(
            readout_frame, text="STANDBY\n0 cm/s", font=("Helvetica", 15, "bold"),
            bg="#1E1E1E", fg="#AAAAAA", width=12
        )
        self.speed_label.pack(side=tk.RIGHT, expand=True, fill=tk.X, pady=8)

        # Touch Control Buttons
        btn_frame = tk.Frame(root, bg="#121212")
        btn_frame.pack(fill=tk.X, padx=10, pady=6)

        self.btn_open = tk.Button(
            btn_frame, text="OPEN RADAR", font=("Helvetica", 15, "bold"),
            bg="#2E7D32", fg="white", activebackground="#388E3C", activeforeground="white",
            height=2, command=lambda: self.send_cmd("OPEN")
        )
        self.btn_open.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))

        self.btn_close = tk.Button(
            btn_frame, text="CLOSE RADAR", font=("Helvetica", 15, "bold"),
            bg="#C62828", fg="white", activebackground="#D32F2F", activeforeground="white",
            height=2, command=lambda: self.send_cmd("CLOSE")
        )
        self.btn_close.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=4)

        self.btn_mute = tk.Button(
            btn_frame, text="BEEP: ON", font=("Helvetica", 13, "bold"),
            bg="#1565C0", fg="white", activebackground="#1976D2", activeforeground="white",
            height=2, width=9, command=self.toggle_sound
        )
        self.btn_mute.pack(side=tk.RIGHT, padx=(4, 0))

        # Serial Log
        self.log_box = scrolledtext.ScrolledText(
            root, height=6, bg="#0D0D0D", fg="#00FF66",
            font=("Courier", 10), state=tk.DISABLED
        )
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 8))

        if not self.audio_cmd:
            self.log("Audio: no player found (install alsa-utils or pipewire)")

        self.thread = threading.Thread(target=self.serial_loop, daemon=True)
        self.thread.start()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def toggle_fullscreen(self, _event=None):
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)

    def exit_fullscreen(self, _event=None):
        if self.fullscreen:
            self.fullscreen = False
            self.root.attributes("-fullscreen", False)

    @staticmethod
    def _detect_audio_player():
        # Prefer PipeWire/PulseAudio on modern RPi OS (Bookworm/Trixie), fallback to ALSA aplay
        for cmd in (["pw-play"], ["paplay"], ["aplay", "-q"]):
            if shutil.which(cmd[0]):
                return cmd
        return None

    def _make_beep_wav(self, freq, duration, volume=0.5, sample_rate=22050):
        fd, path = tempfile.mkstemp(prefix="pt35radar_", suffix=".wav")
        os.close(fd)
        n_samples = int(sample_rate * duration)
        with wave.open(path, "w") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            frames = bytearray()
            for i in range(n_samples):
                sample = int(32767 * volume * math.sin(2 * math.pi * freq * i / sample_rate))
                frames += struct.pack("<h", sample)
            wf.writeframes(frames)
        return path

    def play_beep(self, fast=False):
        if not self.sound_enabled or not self.audio_cmd:
            return
        now = time.time()
        min_gap = 0.22 if fast else 0.55
        if now - self.last_beep_time < min_gap:
            return
        self.last_beep_time = now
        wav_path = self.fast_wav if fast else self.slow_wav
        try:
            subprocess.Popen(
                self.audio_cmd + [wav_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            pass

    def toggle_sound(self):
        self.sound_enabled = not self.sound_enabled
        if self.sound_enabled:
            self.btn_mute.config(text="BEEP: ON", bg="#1565C0")
        else:
            self.btn_mute.config(text="BEEP: OFF", bg="#555555")

    def find_port(self):
        if self.port_override:
            return self.port_override if os.path.exists(self.port_override) else None
        ports = serial.tools.list_ports.comports()
        # Prefer USB-TTL adapters (/dev/ttyUSB*) and native USB CDC (/dev/ttyACM*)
        for p in ports:
            if "USB" in p.device or "ACM" in p.device:
                return p.device
        # Fallback to Raspberry Pi UART symlink if configured and present
        if os.path.exists("/dev/serial0"):
            return "/dev/serial0"
        return None

    def _open_serial(self, port):
        # Open without pulsing DTR/RTS so ESP32-C3 over USB-C is not reset into download mode
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = self.baud
        ser.timeout = 1
        ser.dsrdtr = False
        ser.rtscts = False
        ser.dtr = False
        ser.rts = False
        ser.open()
        return ser

    def log(self, text):
        try:
            self.root.after(0, self._append_log, text)
        except tk.TclError:
            pass

    def _append_log(self, text):
        self.log_box.config(state=tk.NORMAL)
        self.log_box.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {text}\n")
        line_count = int(self.log_box.index("end-1c").split(".")[0])
        if line_count > MAX_LOG_LINES:
            self.log_box.delete("1.0", f"{line_count - MAX_LOG_LINES + 1}.0")
        self.log_box.see(tk.END)
        self.log_box.config(state=tk.DISABLED)

    def send_cmd(self, cmd):
        if self.ser and self.ser.is_open:
            try:
                self.ser.write((cmd + "\n").encode("utf-8"))
                self.ser.flush()
                self.log(f"> {cmd}")
            except Exception as e:
                self.log(f"TX Error: {e}")
        else:
            self.log(f"Cannot send {cmd}: not connected")

    def update_ui(self, line):
        self.log(line)
        if "STATUS:ROTATING" in line:
            self.status_label.config(text=line.replace("STATUS:", ""), bg="#2E7D32")
            self.dist_label.config(text="-- cm", fg="#FFCC00")
            self.speed_label.config(text="MOVING SERVO\n-- cm/s", fg="#FFCC00")
            self.last_dist = None
        elif "STATUS:OPEN_ACTIVE" in line:
            self.status_label.config(text="OPEN & ACTIVE", bg="#B71C1C")
            self.dist_label.config(text="-- cm", fg="#00E5FF")
            self.speed_label.config(text="CLEAR\n0 cm/s", fg="#FFFFFF")
        elif "STATUS:CLOSED" in line or "STATUS:BOOT_CLOSED" in line:
            self.status_label.config(text="CLOSED (IDLE)", bg="#424242")
            self.dist_label.config(text="-- cm", fg="#AAAAAA")
            self.speed_label.config(text="STANDBY\n0 cm/s", fg="#AAAAAA")
            self.last_dist = None
        elif line.startswith("SENSOR:DETECTED:"):
            try:
                dist = int(line.split(":")[2])
                now = time.time()
                self.dist_label.config(text=f"{dist} cm", fg="#4FC3F7")

                speed = 0.0
                if self.last_dist is not None and self.last_dist_time is not None:
                    dt = now - self.last_dist_time
                    if dt > 0.05:
                        speed = abs(dist - self.last_dist) / dt

                self.last_dist = dist
                self.last_dist_time = now

                if speed >= 40:
                    self.speed_label.config(text=f"FAST MOVE\n{speed:.0f} cm/s", fg="#FF5252")
                    self.play_beep(fast=True)
                elif speed >= 10:
                    self.speed_label.config(text=f"SLOW MOVE\n{speed:.0f} cm/s", fg="#FFD740")
                    self.play_beep(fast=False)
                else:
                    self.speed_label.config(text=f"PRESENT\n{speed:.0f} cm/s", fg="#69F0AE")
            except (ValueError, IndexError):
                pass
        elif "SENSOR:CLEAR" in line:
            self.dist_label.config(text="-- cm", fg="#FFFFFF")
            self.speed_label.config(text="CLEAR\n0 cm/s", fg="#FFFFFF")
            self.last_dist = None

    def serial_loop(self):
        while self.running:
            if not self.ser or not self.ser.is_open:
                port = self.find_port()
                if port:
                    try:
                        self.ser = self._open_serial(port)
                        self.last_err_msg = None
                        self.root.after(0, lambda p=port: self.status_label.config(
                            text=f"CONNECTED: {p}", bg="#B71C1C"
                        ))
                        self.log(f"Connected to {port} @ {self.baud}")
                    except PermissionError:
                        msg = f"Permission denied on {port} (add user to dialout or re-run installer)"
                        if msg != self.last_err_msg:
                            self.last_err_msg = msg
                            self.log(msg)
                        time.sleep(2)
                    except Exception as e:
                        msg = f"Waiting for {port}: {e}"
                        if msg != self.last_err_msg:
                            self.last_err_msg = msg
                            self.log(msg)
                        time.sleep(2)
                else:
                    time.sleep(2)
            else:
                try:
                    raw = self.ser.readline().decode("utf-8", errors="ignore").strip()
                    if raw:
                        self.root.after(0, self.update_ui, raw)
                except Exception as e:
                    try:
                        if self.ser:
                            self.ser.close()
                    except Exception:
                        pass
                    self.ser = None
                    self.log(f"Disconnected: {e}")
                    try:
                        self.root.after(0, lambda: self.status_label.config(
                            text="DISCONNECTED", bg="#333333"
                        ))
                    except tk.TclError:
                        pass
                    time.sleep(1)

    def on_close(self):
        self.running = False
        try:
            if self.ser and self.ser.is_open:
                self.ser.close()
        except Exception:
            pass
        for path in (self.slow_wav, self.fast_wav):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        self.root.destroy()


def parse_args():
    parser = argparse.ArgumentParser(description="mmWave Radar Control GUI (RPi 5 / PocketTerm)")
    parser.add_argument("-p", "--port", default=None, help="Explicit serial device (e.g. /dev/ttyUSB0, /dev/ttyACM0)")
    parser.add_argument("-b", "--baud", type=int, default=115200, help="Serial baud rate (default: 115200)")
    parser.add_argument("-f", "--fullscreen", action="store_true", help="Launch in fullscreen mode (F11/Esc toggles)")
    parser.add_argument("-g", "--geometry", default="640x480", help="Window geometry WxH (default: 640x480)")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    root = tk.Tk()
    app = RadarApp(
        root,
        port_override=args.port,
        baud=args.baud,
        fullscreen=args.fullscreen,
        geometry=args.geometry,
    )
    root.mainloop()
