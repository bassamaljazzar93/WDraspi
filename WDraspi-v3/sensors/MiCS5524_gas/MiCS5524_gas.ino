/*
 * ╔══════════════════════════════════════════════════════╗
 * ║  WDraspi v2 — MiCS-5524 Gas Sensor                  ║
 * ║  SKU : SEN0440  |  Protocol : Analog + EN pin       ║
 * ║  Wiring (Arduino Nano):                             ║
 * ║    5V  → 5V  (MUST be 5V, not 3.3V!)               ║
 * ║    GND → GND                                        ║
 * ║    A0  → A0  (analog signal)                        ║
 * ║    EN  → D10 (active LOW = sensor enabled)          ║
 * ╚══════════════════════════════════════════════════════╝
 *
 * Library : DFRobot_MICS
 *   Install via Arduino IDE Library Manager
 *   or: https://github.com/DFRobot/DFRobot_MICS
 *
 * ⚠ IMPORTANT:
 *   Sensor requires stable 5V supply.
 *   Warm-up / calibration: minimum 3 minutes.
 *
 * Detectable gases: CO, C2H5OH, H2, NH3, CH4, C3H8, C4H10, H2S
 *
 * Output format sent to Raspberry Pi (Serial @ 115200):
 *   SENSOR_ID:MICS5524
 *   SENSOR_TYPE:gas
 *   CO:<ppm>
 *   C2H5OH:<ppm>
 *   H2:<ppm>
 *   NH3:<ppm>
 *   CH4:<ppm>
 *   GAS_ALERT:<NONE|CO|C2H5OH|H2|NH3|CH4>
 *   STATUS:OK
 */

#include "DFRobot_MICS.h"

// ── Config ────────────────────────────────────────────
#define SENSOR_ID         "MICS5524"
#define ADC_PIN           A0
#define POWER_PIN         10        // EN — active LOW
#define CALIBRATION_MIN   3         // minutes warmup
#define SERIAL_BAUD       115200
#define REPORT_INTERVAL   1000      // ms

// Alert PPM thresholds
#define CO_ALERT_PPM      50.0
#define C2H5OH_ALERT_PPM  100.0
#define H2_ALERT_PPM      200.0
#define NH3_ALERT_PPM     25.0
#define CH4_ALERT_PPM     1000.0

// ── Sensor object ─────────────────────────────────────
DFRobot_MICS_ADC mics(ADC_PIN, POWER_PIN);

// ── Setup ─────────────────────────────────────────────
void setup() {
  Serial.begin(SERIAL_BAUD);

  sendStatus("BOOTING");

  // Init — retries if not found
  uint8_t retries = 0;
  while (!mics.begin()) {
    retries++;
    sendError("INIT_FAILED", retries);
    if (retries >= 10) {
      while (true) {
        sendError("SENSOR_NOT_FOUND", 0);
        delay(5000);
      }
    }
    delay(1000);
  }

  // Wake up from sleep if needed
  if (mics.getPowerState() == SLEEP_MODE) {
    mics.wakeUpMode();
    sendStatus("WAKING_UP");
  }

  // Blocking warmup — sends progress every second
  sendStatus("WARMING_UP");
  int totalSec = CALIBRATION_MIN * 60;
  for (int s = 0; s < totalSec; s++) {
    // Send progress so Pi knows we're alive
    if (s % 10 == 0) {
      Serial.println("---");
      Serial.print("SENSOR_ID:");   Serial.println(SENSOR_ID);
      Serial.print("STATUS:");      Serial.print("WARMING_UP_");
      Serial.print(totalSec - s);   Serial.println("s");
      Serial.println("---");
    }
    delay(1000);

    // Check if warmup complete via library
    if (mics.warmUpTime(CALIBRATION_MIN)) break;
  }

  sendStatus("READY");
}

// ── Main Loop ─────────────────────────────────────────
void loop() {
  float co      = mics.getGasData(CO);
  float ethanol = mics.getGasData(C2H5OH);
  float h2      = mics.getGasData(H2);
  float nh3     = mics.getGasData(NH3);
  float ch4     = mics.getGasData(CH4);

  // Clamp negatives (library may return -1 for unsupported range)
  co      = max(co, 0.0f);
  ethanol = max(ethanol, 0.0f);
  h2      = max(h2, 0.0f);
  nh3     = max(nh3, 0.0f);
  ch4     = max(ch4, 0.0f);

  String alert = detectAlert(co, ethanol, h2, nh3, ch4);

  // ── Serial report ─────────────────────────────────
  Serial.println("---");
  Serial.print("SENSOR_ID:");    Serial.println(SENSOR_ID);
  Serial.print("SENSOR_TYPE:");  Serial.println("gas");
  Serial.print("CO:");           Serial.println(co, 2);
  Serial.print("C2H5OH:");       Serial.println(ethanol, 2);
  Serial.print("H2:");           Serial.println(h2, 2);
  Serial.print("NH3:");          Serial.println(nh3, 2);
  Serial.print("CH4:");          Serial.println(ch4, 2);
  Serial.print("GAS_ALERT:");    Serial.println(alert);
  Serial.print("STATUS:");       Serial.println("OK");
  Serial.println("---");

  delay(REPORT_INTERVAL);
}

// ── Build alert string ────────────────────────────────
String detectAlert(float co, float eth, float h2,
                   float nh3, float ch4) {
  String a = "";
  if (co  > CO_ALERT_PPM)      a += "CO,";
  if (eth > C2H5OH_ALERT_PPM)  a += "C2H5OH,";
  if (h2  > H2_ALERT_PPM)      a += "H2,";
  if (nh3 > NH3_ALERT_PPM)     a += "NH3,";
  if (ch4 > CH4_ALERT_PPM)     a += "CH4,";
  if (a.length() > 0) a.remove(a.length() - 1); // trim trailing comma
  return a.length() > 0 ? a : "NONE";
}

// ── Helpers ───────────────────────────────────────────
void sendStatus(const char* msg) {
  Serial.println("---");
  Serial.print("SENSOR_ID:"); Serial.println(SENSOR_ID);
  Serial.print("STATUS:");    Serial.println(msg);
  Serial.println("---");
}

void sendError(const char* code, uint8_t attempt) {
  Serial.println("---");
  Serial.print("SENSOR_ID:");   Serial.println(SENSOR_ID);
  Serial.print("STATUS:ERROR_"); Serial.println(code);
  if (attempt) { Serial.print("ATTEMPT:"); Serial.println(attempt); }
  Serial.println("---");
  delay(500);
}
