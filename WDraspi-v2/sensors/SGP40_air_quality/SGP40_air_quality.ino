/*
 * ╔══════════════════════════════════════════════════════╗
 * ║  WDraspi v2 — SGP40 Air Quality Sensor              ║
 * ║  SKU : SEN0394  |  Protocol : I2C  |  Addr : 0x59  ║
 * ║  Wiring (Arduino Nano):                             ║
 * ║    VCC → 5V     GND → GND                          ║
 * ║    SDA → A4     SCL → A5                           ║
 * ╚══════════════════════════════════════════════════════╝
 *
 * Library : DFRobot_SGP40
 *   Install via Arduino IDE Library Manager
 *   or: https://github.com/DFRobot/DFRobot_SGP40
 *
 * Output format sent to Raspberry Pi (Serial @ 115200):
 *   SENSOR_ID:SGP40
 *   SENSOR_TYPE:air_quality
 *   VOC_INDEX:<0-500>
 *   AQ_LEVEL:<Excellent|Good|Lightly Polluted|...>
 *   STATUS:OK
 *
 * The Raspberry Pi sensor_handler.py detects this sensor
 * by the SENSOR_ID line in the serial output.
 */

#include <Wire.h>
#include <DFRobot_SGP40.h>

// ── Config ────────────────────────────────────────────
#define SENSOR_ID       "SGP40"
#define SERIAL_BAUD     115200
#define REPORT_INTERVAL 1000   // ms between reports
#define WARMUP_MS       10000  // 10s minimum warmup

// Optional: set these if you have a temp/humidity sensor
// connected.  If not, library uses 25°C / 50% as defaults.
#define AMBIENT_TEMP_C  25.0
#define AMBIENT_RH      50.0

// ── Globals ───────────────────────────────────────────
DFRobot_SGP40 sgp40;
bool sensorReady = false;

// ── Setup ─────────────────────────────────────────────
void setup() {
  Serial.begin(SERIAL_BAUD);
  Wire.begin();

  sendStatus("BOOTING");

  // Try to initialise — begin() blocks for WARMUP_MS
  uint8_t retries = 0;
  while (!sgp40.begin(WARMUP_MS)) {
    retries++;
    sendError("INIT_FAILED", retries);
    if (retries >= 5) {
      sendError("FATAL_NO_SENSOR", 0);
      // Stay in error loop — Raspberry Pi will see repeated errors
      while (true) {
        sendError("SENSOR_NOT_FOUND", 0);
        delay(5000);
      }
    }
    delay(2000);
  }

  sensorReady = true;
  sendStatus("READY");
}

// ── Main Loop ─────────────────────────────────────────
void loop() {
  if (!sensorReady) { delay(1000); return; }

  // Set ambient conditions for compensation (optional)
  sgp40.setRhT(AMBIENT_RH, AMBIENT_TEMP_C);

  uint16_t vocIndex = sgp40.getVoclndex();
  String   level    = getAQLevel(vocIndex);

  // ── Serial report (parsed by sensor_handler.py) ───
  Serial.println("---");
  Serial.print("SENSOR_ID:");    Serial.println(SENSOR_ID);
  Serial.print("SENSOR_TYPE:");  Serial.println("air_quality");
  Serial.print("VOC_INDEX:");    Serial.println(vocIndex);
  Serial.print("AQ_LEVEL:");     Serial.println(level);
  Serial.print("STATUS:");       Serial.println("OK");
  Serial.println("---");

  delay(REPORT_INTERVAL);
}

// ── VOC Index → Human-readable level ─────────────────
String getAQLevel(uint16_t idx) {
  if (idx <= 100) return "Excellent";
  if (idx <= 200) return "Good";
  if (idx <= 300) return "Lightly Polluted";
  if (idx <= 400) return "Moderately Polluted";
  return "Heavily Polluted";
}

// ── Helper: send status line ──────────────────────────
void sendStatus(const char* msg) {
  Serial.println("---");
  Serial.print("SENSOR_ID:");  Serial.println(SENSOR_ID);
  Serial.print("STATUS:");     Serial.println(msg);
  Serial.println("---");
}

void sendError(const char* code, uint8_t attempt) {
  Serial.println("---");
  Serial.print("SENSOR_ID:");   Serial.println(SENSOR_ID);
  Serial.print("STATUS:ERROR_"); Serial.println(code);
  if (attempt) {
    Serial.print("ATTEMPT:");   Serial.println(attempt);
  }
  Serial.println("---");
  delay(1000);
}
