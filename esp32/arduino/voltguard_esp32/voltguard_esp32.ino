/*
 * VoltGuard IoT — ESP32-WROOM-32 + 3x PZEM-004T v3.0 (Arduino Core)
 *
 * Self-contained sketch using only built-in ESP32 core libraries:
 *   - WiFi.h
 *   - HTTPClient.h
 *   - HardwareSerial (Serial2 pin-switched across 3 meters)
 *
 * Wiring (use 5V <-> 3.3V logic level shifter on PZEM TX -> ESP32 RX!):
 *   House 1: RX = GPIO 16, TX = GPIO 17
 *   House 2: RX = GPIO 18, TX = GPIO 19
 *   House 3: RX = GPIO 25, TX = GPIO 26
 */

#include <WiFi.h>
#include <HTTPClient.h>

// =========================================================
// CONFIGURATION — UPDATE BEFORE UPLOADING
// =========================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Your PC's LAN IPv4 address (run FastAPI with --host 0.0.0.0)
const char* SERVER_URL    = "http://10.100.186.181:8001/api/telemetry/sync";
const char* ESP32_API_KEY = "voltguard-esp32-key";  // Must match Admin -> Settings

const unsigned long POLL_INTERVAL_MS = 3000;
const uint8_t PZEM_SLAVE_ADDR = 0xF8;  // General broadcast address on dedicated UART pins

struct HouseMeterPins {
  uint8_t houseId;
  int8_t rxPin;
  int8_t txPin;
};

HouseMeterPins HOUSE_METERS[3] = {
  {1, 16, 17},
  {2, 18, 19},
  {3, 25, 26}
};

struct PzemReading {
  bool valid;
  float voltage;
  float current;
  float power;
  float energy;
  float frequency;
  float pf;
};

HardwareSerial PzemSerial(2);  // UART2

uint16_t modbusCRC16(const uint8_t* buf, size_t len) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < len; i++) {
    crc ^= buf[i];
    for (uint8_t b = 0; b < 8; b++) {
      if (crc & 0x0001) {
        crc = (crc >> 1) ^ 0xA001;
      } else {
        crc >>= 1;
      }
    }
  }
  return crc;
}

PzemReading readPzemOnPins(int8_t rxPin, int8_t txPin) {
  PzemReading out = {false, 0, 0, 0, 0, 0, 0};

  PzemSerial.begin(9600, SERIAL_8N1, rxPin, txPin);
  delay(20);
  while (PzemSerial.available()) {
    PzemSerial.read();
  }

  uint8_t req[8] = {PZEM_SLAVE_ADDR, 0x04, 0x00, 0x00, 0x00, 0x0A, 0x00, 0x00};
  uint16_t crc = modbusCRC16(req, 6);
  req[6] = crc & 0xFF;
  req[7] = (crc >> 8) & 0xFF;

  PzemSerial.write(req, 8);
  PzemSerial.flush();

  uint8_t resp[32];
  size_t idx = 0;
  unsigned long start = millis();
  while ((millis() - start) < 450 && idx < sizeof(resp)) {
    while (PzemSerial.available() && idx < sizeof(resp)) {
      resp[idx++] = PzemSerial.read();
    }
    if (idx >= 25) break;
    delay(10);
  }

  PzemSerial.end();

  if (idx < 25) return out;

  for (size_t offset = 0; offset <= idx - 25; offset++) {
    if (resp[offset + 1] != 0x04 || resp[offset + 2] != 0x14) continue;
    uint16_t calcCrc = modbusCRC16(&resp[offset], 23);
    uint16_t recvCrc = resp[offset + 23] | (resp[offset + 24] << 8);
    if (calcCrc != recvCrc) continue;

    auto u16 = [&](size_t p) -> uint16_t {
      return ((uint16_t)resp[offset + p] << 8) | resp[offset + p + 1];
    };
    auto u32 = [&](size_t p) -> uint32_t {
      uint32_t lo = ((uint32_t)resp[offset + p] << 8) | resp[offset + p + 1];
      uint32_t hi = ((uint32_t)resp[offset + p + 2] << 8) | resp[offset + p + 3];
      return (hi << 16) | lo;
    };

    out.valid     = true;
    out.voltage   = u16(3) / 10.0f;
    out.current   = u32(5) / 1000.0f;
    out.power     = u32(9) / 10.0f;
    out.energy    = u32(13) / 1000.0f;
    out.frequency = u16(17) / 10.0f;
    out.pf        = u16(19) / 100.0f;
    return out;
  }

  return out;
}

void ensureWifiConnected() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.printf("Connecting to Wi-Fi %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start) < 20000) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("Wi-Fi connected! ESP32 IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("Wi-Fi connection failed; will retry.");
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\nVoltGuard IoT ESP32-WROOM-32 Starting...");
  ensureWifiConnected();
}

void loop() {
  ensureWifiConnected();

  String itemsJson = "";
  int validCount = 0;

  for (int i = 0; i < 3; i++) {
    HouseMeterPins m = HOUSE_METERS[i];
    PzemReading r = readPzemOnPins(m.rxPin, m.txPin);

    if (r.valid) {
      Serial.printf(
        "House %d -> %.1fV | %.3fA | %.1fW | %.3fkWh | %.1fHz | PF %.2f\n",
        m.houseId, r.voltage, r.current, r.power, r.energy, r.frequency, r.pf
      );

      char itemBuf[220];
      snprintf(
        itemBuf, sizeof(itemBuf),
        "{\"house_id\":%d,\"voltage\":%.2f,\"current\":%.3f,\"power\":%.2f,\"energy\":%.3f,\"frequency\":%.2f,\"pf\":%.2f}",
        m.houseId, r.voltage, r.current, r.power, r.energy, r.frequency, r.pf
      );
      if (validCount > 0) itemsJson += ",";
      itemsJson += String(itemBuf);
      validCount++;
    } else {
      Serial.printf("House %d -> No response from PZEM-004T (RX=%d, TX=%d)\n", m.houseId, m.rxPin, m.txPin);
    }
  }

  if (validCount > 0 && WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(SERVER_URL);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-API-Key", ESP32_API_KEY);

    String payload = "{\"houses\":[" + itemsJson + "]}";
    int httpCode = http.POST(payload);
    if (httpCode > 0) {
      Serial.printf("POST %s -> HTTP %d: %s\n", SERVER_URL, httpCode, http.getString().c_str());
    } else {
      Serial.printf("HTTP POST failed: %s\n", http.errorToString(httpCode).c_str());
    }
    http.end();
  }

  delay(POLL_INTERVAL_MS);
}
