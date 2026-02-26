/*
 * ╔══════════════════════════════════════════════════════╗
 * ║  WDraspi v2 — Fermion MEMS Smoke Sensor             ║
 * ║  SKU : SEN0570  |  Protocol : Analog                ║
 * ║  Wiring (Arduino Nano):                             ║
 * ║    VCC → 5V (or 3.3V)    GND → GND                 ║
 * ║    A   → A0  (analog signal)                        ║
 * ╚══════════════════════════════════════════════════════╝
 *
 * No external library required.
 *
 * ⚠ IMPORTANT:
 *   First use  → warm up at least 5 minutes after power-on.
 *   After long storage → pre-heat at least 24 hours.
 *   Readings are qualitative (no ppm formula available).
 *
 * Output format sent to Raspberry Pi (Serial @ 115200):
 *   SENSOR_ID:SMOKE
 *   SENSOR_TYPE:smoke
 *   RAW_ADC:<0-1023>
 *   SMOKE_LEVEL:<Low|Medium|High|Critical>
 *   STATUS:OK
 */

// ── Config ────────────────────────────────────────────
#define SENSOR_ID       "SMOKE"
#define SIGNAL_PIN      A0
#define SERIAL_BAUD     115200
#define REPORT_INTERVAL 500    // ms — fast polling for safety
#define WARMUP_MS       300000 // 5 min warmup (non-blocking)

// ADC thresholds (0–1023, tune after calibration)
#define THRESH_MEDIUM   300
#define THRESH_HIGH     600
#define THRESH_CRITICAL 800

// ── Globals ───────────────────────────────────────────
unsigned long startTime;
bool warmedUp = false;

// ── Setup ─────────────────────────────────────────────
void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(SIGNAL_PIN, INPUT);
  startTime = millis();

  sendStatus("WARMING_UP");
}

// ── Main Loop ─────────────────────────────────────────
void loop() {
  // Track warmup (non-blocking)
  if (!warmedUp && (millis() - startTime >= WARMUP_MS)) {
    warmedUp = true;
    sendStatus("READY");
  }

  int raw = analogRead(SIGNAL_PIN);

  // Average over 5 readings for stability
  long sum = raw;
  for (int i = 0; i < 4; i++) {
    delay(10);
    sum += analogRead(SIGNAL_PIN);
  }
  raw = sum / 5;

  String level = getSmokeLevel(raw);

  // ── Serial report ─────────────────────────────────
  Serial.println("---");
  Serial.print("SENSOR_ID:");    Serial.println(SENSOR_ID);
  Serial.print("SENSOR_TYPE:");  Serial.println("smoke");
  Serial.print("RAW_ADC:");      Serial.println(raw);
  Serial.print("SMOKE_LEVEL:");  Serial.println(level);
  Serial.print("WARMED_UP:");    Serial.println(warmedUp ? "YES" : "NO");
  Serial.print("STATUS:");       Serial.println("OK");
  Serial.println("---");

  delay(REPORT_INTERVAL);
}

// ── ADC → Smoke level ─────────────────────────────────
String getSmokeLevel(int raw) {
  if (raw >= THRESH_CRITICAL) return "Critical";
  if (raw >= THRESH_HIGH)     return "High";
  if (raw >= THRESH_MEDIUM)   return "Medium";
  return "Low";
}

// ── Helpers ───────────────────────────────────────────
void sendStatus(const char* msg) {
  Serial.println("---");
  Serial.print("SENSOR_ID:"); Serial.println(SENSOR_ID);
  Serial.print("STATUS:");    Serial.println(msg);
  Serial.println("---");
}
