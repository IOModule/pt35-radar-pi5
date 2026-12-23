#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/IOModule/pt35-radar-pi5.git"
RAW_BASE="https://raw.githubusercontent.com/IOModule/pt35-radar-pi5/main"
INSTALL_DIR="${HOME}/pt35-radar-pi5"
LOCAL_BIN="${HOME}/.local/bin"
LAUNCHER="${LOCAL_BIN}/pt35radar"

echo "==> Installing mmWave Radar Control (pt35pi5mmwc3) for Raspberry Pi 5 / PocketTerm"

if [[ "$(id -u)" -eq 0 ]]; then
    SUDO=""
else
    SUDO="sudo"
fi

# 1. Install all required system packages (handles Bookworm/Trixie & minimal images)
echo "==> Updating apt package index and installing dependencies..."
$SUDO apt-get update -y
$SUDO apt-get install -y \
    python3 \
    python3-tk \
    python3-serial \
    alsa-utils \
    curl \
    git \
    udev

# Optional PipeWire/PulseAudio CLI players (ignore if package name differs on distro)
$SUDO apt-get install -y pipewire-bin 2>/dev/null || true
$SUDO apt-get install -y pulseaudio-utils 2>/dev/null || true

# 2. Download / update app repository
echo "==> Fetching pt35-radar-pi5 into ${INSTALL_DIR}..."
if [[ -d "${INSTALL_DIR}/.git" ]]; then
    git -C "${INSTALL_DIR}" fetch --all --prune
    git -C "${INSTALL_DIR}" reset --hard origin/main
else
    rm -rf "${INSTALL_DIR}"
    if ! git clone --depth 1 "${REPO_URL}" "${INSTALL_DIR}"; then
        mkdir -p "${INSTALL_DIR}"
        curl -fsSL "${RAW_BASE}/pt35pi5mmwc3.py" -o "${INSTALL_DIR}/pt35pi5mmwc3.py"
        curl -fsSL "${RAW_BASE}/requirements.txt" -o "${INSTALL_DIR}/requirements.txt"
    fi
fi
chmod +x "${INSTALL_DIR}/pt35pi5mmwc3.py"

# 3. Verify Python runtime (tkinter + pyserial); create venv fallback if needed (PEP 668 safe)
PYTHON_BIN="$(command -v python3)"
if ! "${PYTHON_BIN}" -c "import tkinter, serial" 2>/dev/null; then
    echo "==> Setting up local Python virtual environment for missing modules..."
    $SUDO apt-get install -y python3-venv python3-pip
    "${PYTHON_BIN}" -m venv --system-site-packages "${INSTALL_DIR}/.venv"
    "${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip
    "${INSTALL_DIR}/.venv/bin/pip" install -r "${INSTALL_DIR}/requirements.txt"
    PYTHON_BIN="${INSTALL_DIR}/.venv/bin/python3"
fi

# Final sanity check
"${PYTHON_BIN}" -c "import tkinter, serial, serial.tools.list_ports; print('Python OK:', serial.__version__)"

# 4. Configure serial & audio permissions (works immediately via udev rule, no reboot needed)
echo "==> Configuring serial and audio permissions..."
TARGET_USER="${SUDO_USER:-$USER}"
for grp in dialout tty audio; do
    if getent group "${grp}" >/dev/null 2>&1; then
        $SUDO usermod -aG "${grp}" "${TARGET_USER}" 2>/dev/null || true
    fi
done

$SUDO tee /etc/udev/rules.d/99-pt35radar.rules >/dev/null <<'EOF'
# Allow non-root access to common USB-TTL adapters & ESP32-C3 USB-Serial/JTAG
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", MODE="0666", GROUP="dialout"
SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", MODE="0666", GROUP="dialout"
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", MODE="0666", GROUP="dialout"
SUBSYSTEM=="tty", ATTRS{idVendor}=="067b", MODE="0666", GROUP="dialout"
SUBSYSTEM=="tty", ATTRS{idVendor}=="303a", MODE="0666", GROUP="dialout"
KERNEL=="ttyUSB[0-9]*", MODE="0666", GROUP="dialout"
KERNEL=="ttyACM[0-9]*", MODE="0666", GROUP="dialout"
EOF

$SUDO udevadm control --reload-rules 2>/dev/null || true
$SUDO udevadm trigger 2>/dev/null || true

# 5. Create launcher command (`pt35radar`)
mkdir -p "${LOCAL_BIN}"
cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env bash
export DISPLAY="\${DISPLAY:-:0}"
exec "${PYTHON_BIN}" "${INSTALL_DIR}/pt35pi5mmwc3.py" "\$@"
EOF
chmod +x "${LAUNCHER}"
$SUDO ln -sf "${LAUNCHER}" /usr/local/bin/pt35radar

# 6. Create Desktop and Application Menu shortcuts
DESKTOP_ENTRY="[Desktop Entry]
Type=Application
Name=mmWave Radar Control
Comment=ESP32-C3 mmWave Radar & Servo Control
Exec=/usr/local/bin/pt35radar
Icon=utilities-system-monitor
Terminal=false
Categories=Utility;HardwareSettings;
"

mkdir -p "${HOME}/.local/share/applications"
printf '%s' "${DESKTOP_ENTRY}" > "${HOME}/.local/share/applications/pt35radar.desktop"

if [[ -d "${HOME}/Desktop" ]]; then
    printf '%s' "${DESKTOP_ENTRY}" > "${HOME}/Desktop/mmWave-Radar.desktop"
    chmod +x "${HOME}/Desktop/mmWave-Radar.desktop"
fi

echo ""
echo "==> Installation complete!"
echo "    Run windowed:    pt35radar"
echo "    Run fullscreen:  pt35radar --fullscreen"
echo "    Custom port:     pt35radar --port /dev/ttyUSB0"
echo "    Shortcut added:  Applications menu & ~/Desktop/mmWave-Radar.desktop"
