/*
 * ╔══════════════════════════════════════════════════════╗
 * ║  WDraspi v2 — C1001 mmWave Human Detection Sensor   ║
 * ║  SKU : SEN0623  |  Protocol : UART @ 115200         ║
 * ║  Wiring (Arduino Nano — SoftwareSerial):            ║
 * ║    VIN → 5V       GND → GND                         ║
 * ║    TX  → D2  (sensor TX → Nano RX)                  ║
 * ║    RX  → D3  (sensor RX → Nano TX)                  ║
 * ║    IO1 → D4  (optional: fall status, HIGH=fall)     ║
 * ║    IO2 → D5  (optional: presence status, HIGH=present)║
 * ╚══════════════════════════════════════════════════════╝
 *
 * Library : DFRobot_HumanDetection
 *   Install via Arduino IDE Library Manager
 *   or: https://github.com/DFRobot/DFRobot_HumanDetection
 *
 * ⚠  Arduino Nano uses SoftwareSerial because hardware
 *    Serial is needed for USB communication.
 * ⚠  C1001 TX is 3.3V logic — safe for Nano inputs.
 * ⚠  Call sensorRet() after ANY configuration change!
 *
 * Output format sent to Raspberry Pi (Serial @ 115200):
 *   SENSOR_ID:C1001
 *   SENSOR_TYPE:mmwave_human
 *   PRESENCE:<0|1>
 *   MOVEMENT:<0|1|2>       (0=none, 1=stationary, 2=active)
 *   BREATHE:<bpm>
 *   HEART_RATE:<bpm>
 *   FALL:<0|1>
 *   STATUS:OK
 */

#include <SoftwareSerial.h>
#include "DFRobot_HumanDetection.h"

// ── Config ────────────────────────────────────────────
#define SENSOR_ID       "C1001"
#define SW_RX_PIN       2       // Nano RX ← Sensor TX
#define SW_TX_PIN       3       // Nano TX → Sensor RX
#define IO1_PIN         4       // Fall output (optional)
#define IO2_PIN         5       // Presence output (optional)
#define SERIAL_BAUD     115200
#define SENSOR_BAUD     115200
#define REPORT_INTERVAL 1000   // ms

// Install height of sensor in cm (adjust to your vest setup)
#define INSTALL_HEIGHT_CM  160

// ── Objects ───────────────────────────────────────────
SoftwareSerial sensorSerial(SW_RX_PIN, SW_TX_PIN);
DFRobot_HumanDetection hu(&sensorSerial);

// ── Setup ─────────────────────────────────────────────
void setup() {
  Serial.begin(SERIAL_BAUD);
  sensorSerial.begin(SENSOR_BAUD);

  pinMode(IO1_PIN, INPUT);
  pinMode(IO2_PIN, INPUT);

  sendStatus("BOOTING");

  // Init — retries until sensor responds
  uint8_t retries = 0;
  while (hu.begin() != 0) {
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

  // ── Configure: Fall Detection Mode ───────────────
  hu.configWorkMode(hu.eFallingMode);

  // Enable status LEDs on sensor
  hu.configLEDLight(hu.eHPLed,   1);   // Human presence LED
  hu.configLEDLight(hu.eFALLLed, 1);   // Fall detection LED

  // Physical setup
  hu.dmInstallHeight(INSTALL_HEIGHT_CM);

  // Fall detection tuning
  hu.dmFallTime(3);                           // Detect after 3s of fall posture
  hu.dmUnmannedTime(1);                       // 1s to confirm no person
  hu.dmFallConfig(hu.eResidenceTime,   200);  // Dwell time ms
  hu.dmFallConfig(hu.eFallSensitivityC, 3);  // Sensitivity 0-3 (3=highest)

  // ⚠ MANDATORY: reset to apply all settings
  hu.sensorRet();
  delay(1000);

  sendStatus("READY");
}

// ── Main Loop ─────────────────────────────────────────
void loop() {
  // Read all data
  int presence   = hu.smHumanData(hu.eHumanPresence);
  int movement   = hu.smHumanData(hu.eHumanMovement);
  int breathe    = hu.getBreatheValue();
  int heartRate  = hu.getHeartRate();
  int fallState  = hu.getFallData(hu.eFallState);

  // IO pin fallbacks (hardware lines — instant response)
  int io1Fall    = digitalRead(IO1_PIN);   // HIGH = fall
  int io2Present = digitalRead(IO2_PIN);   // HIGH = person present

  // Use IO pins as fallback if UART values are 0
  if (presence == 0 && io2Present == HIGH) presence = 1;
  if (fallState == 0 && io1Fall   == HIGH) fallState = 1;

  String movStr = movementStr(movement);

  // ── Serial report ─────────────────────────────────
  Serial.println("---");
  Serial.print("SENSOR_ID:");    Serial.println(SENSOR_ID);
  Serial.print("SENSOR_TYPE:");  Serial.println("mmwave_human");
  Serial.print("PRESENCE:");     Serial.println(presence);
  Serial.print("MOVEMENT:");     Serial.println(movStr);
  Serial.print("BREATHE:");      Serial.println(breathe);
  Serial.print("HEART_RATE:");   Serial.println(heartRate);
  Serial.print("FALL:");         Serial.println(fallState);
  Serial.print("STATUS:");       Serial.println("OK");
  Serial.println("---");

  delay(REPORT_INTERVAL);
}

// ── Movement code → string ────────────────────────────
String movementStr(int code) {
  switch (code) {
    case 0:  return "None";
    case 1:  return "Stationary";
    case 2:  return "Active";
    default: return "Unknown";
  }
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
  Serial.print("SENSOR_ID:");    Serial.println(SENSOR_ID);
  Serial.print("STATUS:ERROR_"); Serial.println(code);
  if (attempt) { Serial.print("ATTEMPT:"); Serial.println(attempt); }
  Serial.println("---");
  delay(500);
}
