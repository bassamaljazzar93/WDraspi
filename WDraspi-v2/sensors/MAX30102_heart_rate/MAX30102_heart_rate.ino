/*
 * ╔══════════════════════════════════════════════════════╗
 * ║  WDraspi v2 — MAX30102 Heart Rate & Oximeter        ║
 * ║  SKU : SEN0344  |  Protocol : I2C  |  Addr : 0x57  ║
 * ║  Library: DFRobot_BloodOxygen_S + DFRobot_RTU      ║
 * ║                                                      ║
 * ║  Wiring (Arduino Nano):                             ║
 * ║    3V3 → 3.3V  (⚠ NOT 5V!)    GND → GND            ║
 * ║    SDA → A4    SCL → A5                             ║
 * ╚══════════════════════════════════════════════════════╝
 *
 * Output format sent to Raspberry Pi (Serial @ 115200):
 *   ---
 *   SENSOR_ID:MAX30102
 *   SENSOR_TYPE:heart_rate
 *   HEART_RATE:<bpm or --)
 *   SPO2:<percent or -->
 *   BOARD_TEMP:<celsius>
 *   ALERT:<NONE|LOW_SPO2|LOW_HR|HIGH_HR|NO_FINGER>
 *   STATUS:OK
 *   ---
 */

#include "DFRobot_BloodOxygen_S.h"

// ── I2C mode ─────────────────────────────────────────
#define I2C_ADDRESS  0x57
DFRobot_BloodOxygen_S_I2C MAX30102(&Wire, I2C_ADDRESS);

// ── Config ────────────────────────────────────────────
#define SERIAL_BAUD        115200
#define REPORT_INTERVAL_MS 4000   // sensor updates every 4 s

// Alert thresholds
#define SPO2_LOW_THRESH    90    // % — below = hypoxia warning
#define HR_LOW_THRESH      50    // bpm
#define HR_HIGH_THRESH     130   // bpm

// ── Helpers ───────────────────────────────────────────
void sendStatus(const char *msg) {
  Serial.println("---");
  Serial.println("SENSOR_ID:MAX30102");
  Serial.print("STATUS:"); Serial.println(msg);
  Serial.println("---");
}

String buildAlert(int hr, int spo2, bool noFinger) {
  if (noFinger) return "NO_FINGER";
  String a = "";
  if (spo2 > 0 && spo2 < SPO2_LOW_THRESH) a += "LOW_SPO2,";
  if (hr   > 0 && hr   < HR_LOW_THRESH)   a += "LOW_HR,";
  if (hr   > 0 && hr   > HR_HIGH_THRESH)  a += "HIGH_HR,";
  if (a.length() > 0) {
    a.remove(a.length() - 1);   // trim trailing comma
    return a;
  }
  return "NONE";
}

// ── Setup ─────────────────────────────────────────────
void setup() {
  Serial.begin(SERIAL_BAUD);
  delay(200);

  sendStatus("BOOTING");

  // Retry until sensor responds
  uint8_t attempt = 0;
  while (!MAX30102.begin()) {
    attempt++;
    Serial.println("---");
    Serial.println("SENSOR_ID:MAX30102");
    Serial.print("STATUS:ERROR_INIT_");
    Serial.println(attempt);
    Serial.println("---");
    delay(1000);
    if (attempt >= 15) {
      // Give up — keep sending error so Pi knows we're alive
      while (true) {
        sendStatus("ERROR_NOT_FOUND");
        delay(5000);
      }
    }
  }

  // Start continuous measurement
  MAX30102.sensorStartCollect();
  sendStatus("READY");
}

// ── Main Loop ─────────────────────────────────────────
void loop() {
  // Poll the sensor (blocks ~4 s internally while collecting)
  MAX30102.getHeartbeatSPO2();

  int  spo2    = (int)MAX30102._sHeartbeatSPO2.SPO2;
  int  hr      = (int)MAX30102._sHeartbeatSPO2.Heartbeat;
  float boardT = MAX30102.getTemperature_C();

  // Detect "no finger" — library returns 0 for both when no contact
  bool noFinger = (spo2 == 0 && hr == 0);

  // Build alert string
  String alert = buildAlert(hr, spo2, noFinger);

  // ── Send block ───────────────────────────────────────
  Serial.println("---");
  Serial.println("SENSOR_ID:MAX30102");
  Serial.println("SENSOR_TYPE:heart_rate");

  // Show "--" when no valid reading, actual value otherwise
  Serial.print("HEART_RATE:");
  if (noFinger || hr <= 0)   Serial.println("--");
  else                        Serial.println(hr);

  Serial.print("SPO2:");
  if (noFinger || spo2 <= 0) Serial.println("--");
  else                        Serial.println(spo2);

  Serial.print("BOARD_TEMP:");
  Serial.println(boardT, 1);

  Serial.print("ALERT:");
  Serial.println(alert);

  Serial.println("STATUS:OK");
  Serial.println("---");

  // sensor updates every 4 s — no extra delay needed
}
