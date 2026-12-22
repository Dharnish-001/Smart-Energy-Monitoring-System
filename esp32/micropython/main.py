"""
VoltGuard IoT — ESP32-WROOM-32 MicroPython Telemetry Gateway

Reads 3 PZEM-004T v3.0 energy meters (House 1, House 2, House 3),
optionally updates an SSD1306 I2C OLED display, and posts live JSON
telemetry to the VoltGuard FastAPI server over Wi-Fi.
"""

import json
import time
import network
import urequests

from pzem004t import PZEM004TReader

# =========================================================
# CONFIGURATION — UPDATE THESE BEFORE FLASHING
# =========================================================
WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASSWORD = "YOUR_WIFI_PASSWORD"

# Use your PC's LAN IPv4 address (server started with --host 0.0.0.0)
API_BASE_URL = "http://192.168.1.50:8001"
ESP32_API_KEY = "voltguard-esp32-key"  # Must match Admin -> Settings -> ESP32 API Key
POLL_INTERVAL_SEC = 3

# ESP32-WROOM-32 UART pin pairs for each house's PZEM-004T module
# Note: Use 5V <-> 3.3V level shifters on PZEM TX -> ESP32 RX!
HOUSE_METERS = [
    {"house_id": 1, "rx": 16, "tx": 17},
    {"house_id": 2, "rx": 18, "tx": 19},
    {"house_id": 3, "rx": 25, "tx": 26},
]

# Optional SSD1306 I2C OLED Display (GPIO 21 SDA, GPIO 22 SCL)
ENABLE_OLED = True


def init_oled():
    if not ENABLE_OLED:
        return None
    try:
        from machine import I2C, Pin
        import ssd1306

        i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=400000)
        return ssd1306.SSD1306_I2C(128, 64, i2c)
    except Exception as exc:
        print("OLED not attached or ssd1306.py missing:", exc)
        return None


def connect_wifi(ssid: str, password: str, max_wait_sec: int = 20):
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        return wlan

    print("Connecting to Wi-Fi:", ssid)
    wlan.connect(ssid, password)
    start = time.time()
    while not wlan.isconnected():
        if time.time() - start > max_wait_sec:
            print("Wi-Fi connection timeout")
            return wlan
        time.sleep(0.5)

    print("Wi-Fi connected:", wlan.ifconfig())
    return wlan


def update_oled(oled, readings, status_text: str):
    if not oled:
        return
    try:
        oled.fill(0)
        oled.text("VoltGuard IoT", 0, 0)
        y = 14
        for r in readings[:3]:
            line = "H{}: {}W {}kWh".format(r["house_id"], int(r["power"]), round(r["energy"], 1))
            oled.text(line[:16], 0, y)
            y += 12
        oled.text(status_text[:16], 0, 54)
        oled.show()
    except Exception:
        pass


def send_batch_telemetry(readings):
    if not readings:
        return False

    url = API_BASE_URL.rstrip("/") + "/api/telemetry/sync"
    headers = {
        "Content-Type": "application/json",
        "X-API-Key": ESP32_API_KEY,
    }
    payload = {
        "houses": readings,
    }

    resp = None
    try:
        resp = urequests.post(url, data=json.dumps(payload), headers=headers)
        print("POST /api/telemetry/sync ->", resp.status_code, resp.text)
        return 200 <= resp.status_code < 300
    except Exception as exc:
        print("HTTP POST error:", exc)
        return False
    finally:
        if resp is not None:
            resp.close()


def main():
    oled = init_oled()
    wlan = connect_wifi(WIFI_SSID, WIFI_PASSWORD)
    reader = PZEM004TReader(uart_id=2, slave_addr=0xF8)

    while True:
        if not wlan.isconnected():
            wlan = connect_wifi(WIFI_SSID, WIFI_PASSWORD)

        batch = []
        for meter in HOUSE_METERS:
            hid = meter["house_id"]
            reading = reader.read_pins(rx_pin=meter["rx"], tx_pin=meter["tx"])
            if reading:
                print(
                    "House {}: {}V | {}A | {}W | {}kWh | {}Hz | PF {}".format(
                        hid,
                        reading["voltage"],
                        reading["current"],
                        reading["power"],
                        reading["energy"],
                        reading["frequency"],
                        reading["pf"],
                    )
                )
                batch.append({
                    "house_id": hid,
                    "voltage": reading["voltage"],
                    "current": reading["current"],
                    "power": reading["power"],
                    "energy": reading["energy"],
                    "frequency": reading["frequency"],
                    "pf": reading["pf"],
                })
            else:
                print("House {}: No response from PZEM-004T".format(hid))

        if batch:
            ok = send_batch_telemetry(batch)
            update_oled(oled, batch, "Synced OK" if ok else "Sync Failed")
        else:
            update_oled(oled, [], "No PZEM Data")

        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    main()
