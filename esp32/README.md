# ESP32-WROOM-32 + 3× PZEM-004T v3.0 Hardware Integration

This folder provides ready-to-flash code in both **MicroPython** and **Arduino C++** for reading **three PZEM-004T v3.0 energy meters** from an **ESP32-WROOM-32** and sending live telemetry to the VoltGuard FastAPI backend over Wi-Fi.

---

## ⚠️ Safety & Voltage Warning

1. **Mains AC Hazard:** PZEM-004T terminals carry **230V AC mains**. Never touch the meter PCB, CT coil leads, or mains wiring while powered, and keep the ESP32 optically isolated / enclosed before energizing AC loads.
2. **5V vs 3.3V Logic Level:** PZEM-004T v3.0 UART pins operate at **5V TTL**, whereas ESP32-WROOM-32 GPIOs are **3.3V** (not 5V-tolerant). Use a **bi-directional 5V ↔ 3.3V logic level shifter** (or a 1kΩ / 2kΩ voltage divider on `PZEM TX → ESP32 RX`), and power the PZEM UART optocouplers from `5V` (`VIN` / external 5V) with common `GND`.

---

## 🔌 ESP32-WROOM-32 Wiring Table

| House | PZEM-004T Module | PZEM TX → ESP32 RX (via level shifter) | PZEM RX ← ESP32 TX |
|---|---|---|---|
| **House 1** | PZEM Meter 1 | `GPIO 16` | `GPIO 17` |
| **House 2** | PZEM Meter 2 | `GPIO 18` | `GPIO 19` |
| **House 3** | PZEM Meter 3 | `GPIO 25` | `GPIO 26` |

- **Optional SSD1306 OLED (I2C):** `SDA → GPIO 21`, `SCL → GPIO 22`, `VCC → 3.3V`, `GND → GND`
- **Power:** `PZEM VCC → 5V`, `PZEM GND → ESP32 GND`

---

## 🌐 Backend Configuration Checklist

1. Run the FastAPI server bound to **`0.0.0.0`** (so the ESP32 on Wi-Fi can reach your computer's LAN IP):
   ```bash
   cd smart-energy
   python -m uvicorn main:app --host 0.0.0.0 --port 8001
   ```
2. Find your PC's local Wi-Fi IPv4 address (`ipconfig` on Windows, e.g., `192.168.1.50`).
3. Update `WIFI_SSID`, `WIFI_PASSWORD`, and `API_BASE_URL` in the ESP32 code (`http://192.168.1.50:8001`).
4. Ensure `ESP32_API_KEY` matches **Admin → Settings** (default: `voltguard-esp32-key`).
5. Allow inbound TCP traffic on port `8001` (or `8000`) in Windows Firewall for Private networks.

---

## 🚀 Option 1: MicroPython (`micropython/`)

1. Flash MicroPython firmware onto your ESP32-WROOM-32 (`esptool`).
2. Edit Wi-Fi & server IP at the top of [main.py](micropython/main.py).
3. Upload both [pzem004t.py](micropython/pzem004t.py) and [main.py](micropython/main.py) to the ESP32 root filesystem (using Thonny, `mpremote`, or `ampy`).
4. *(Optional)* Upload `ssd1306.py` if using an I2C OLED display.
5. Reset the ESP32 — readings will be sent every 3 seconds to `POST /api/telemetry/sync` and labeled **`ESP32 Live`** on the VoltGuard dashboard.

---

## 🚀 Option 2: Arduino IDE (`arduino/voltguard_esp32/voltguard_esp32.ino`)

1. Open [voltguard_esp32.ino](arduino/voltguard_esp32/voltguard_esp32.ino) in Arduino IDE with the **ESP32 Board Package** installed (no external PZEM or JSON libraries required).
2. Edit `WIFI_SSID`, `WIFI_PASSWORD`, `SERVER_URL`, and `API_KEY`.
3. Select board **ESP32 Dev Module** and upload.
4. Open Serial Monitor at `115200` baud to verify readings and HTTP `200` responses.
