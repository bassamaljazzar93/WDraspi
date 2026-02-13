/*
 * ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 * Seeeduino Multi-Sensor Module Code
 * ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 * 
 * This code manages multiple sensor modules and sends
 * data to Raspberry Pi via Serial communication.
 * 
 * Data Format: ID:VALUE
 * Example: 1:72 (Heart rate sensor, 72 BPM)
 * 
 * Sensor Module IDs:
 * ID 1 - Heart Rate Monitor
 * ID 2 - Gas Sensor (MQ-2, MQ-135, etc.)
 * ID 3 - Temperature Sensor (DHT11, DHT22, DS18B20)
 * ID 4 - Humidity Sensor (DHT11, DHT22)
 * ID 5 - Motion Sensor (PIR)
 * ID 6 - Pressure Sensor (BMP180, BMP280)
 * ID 7 - Light Sensor (LDR, BH1750)
 * ID 8 - Sound Sensor (Microphone)
 * 
 * ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 */

// ───────────────────────────────────────────────────────
// Pin Configuration (Adjust based on your wiring)
// ───────────────────────────────────────────────────────
#define HEARTRATE_PIN A0      // Heart rate sensor
#define GAS_SENSOR_PIN A1     // Gas sensor (MQ-2/MQ-135)
#define TEMP_SENSOR_PIN 2     // Temperature sensor (DHT)
#define MOTION_SENSOR_PIN 3   // PIR motion sensor
#define LIGHT_SENSOR_PIN A2   // Light sensor (LDR)
#define SOUND_SENSOR_PIN A3   // Sound sensor

// ───────────────────────────────────────────────────────
// Libraries (Install via Arduino Library Manager)
// ───────────────────────────────────────────────────────
// Uncomment and install required libraries:
// #include <DHT.h>           // For DHT temperature/humidity sensors
// #include <Wire.h>          // For I2C sensors
// #include <Adafruit_BMP280.h> // For BMP280 pressure sensor

// DHT sensor setup (if using DHT11/DHT22)
// #define DHTTYPE DHT11
// DHT dht(TEMP_SENSOR_PIN, DHTTYPE);

// ───────────────────────────────────────────────────────
// Configuration
// ───────────────────────────────────────────────────────
const unsigned long SEND_INTERVAL = 1000; // Send data every 1 second
unsigned long lastSendTime = 0;

// Enable/disable sensors (set to true to enable)
bool ENABLE_HEARTRATE = true;
bool ENABLE_GAS = true;
bool ENABLE_TEMPERATURE = true;
bool ENABLE_HUMIDITY = true;
bool ENABLE_MOTION = true;
bool ENABLE_PRESSURE = false;  // Requires BMP280 library
bool ENABLE_LIGHT = true;
bool ENABLE_SOUND = true;

// ───────────────────────────────────────────────────────
// Setup
// ───────────────────────────────────────────────────────
void setup() {
  // Initialize Serial (115200 baud rate)
  Serial.begin(115200);
  while (!Serial) {
    ; // Wait for serial port to connect
  }
  
  // Initialize pins
  pinMode(MOTION_SENSOR_PIN, INPUT);
  
  // Initialize sensors
  // dht.begin();  // Uncomment if using DHT sensor
  
  Serial.println("# Seeeduino Sensor System Initialized");
  Serial.println("# Sending sensor data to Raspberry Pi...");
  
  delay(2000); // Give sensors time to stabilize
}

// ───────────────────────────────────────────────────────
// Main Loop
// ───────────────────────────────────────────────────────
void loop() {
  unsigned long currentTime = millis();
  
  // Send sensor data at specified interval
  if (currentTime - lastSendTime >= SEND_INTERVAL) {
    sendSensorData();
    lastSendTime = currentTime;
  }
  
  delay(10); // Small delay for stability
}

// ───────────────────────────────────────────────────────
// Send All Sensor Data
// ───────────────────────────────────────────────────────
void sendSensorData() {
  // ID 1 - Heart Rate Monitor
  if (ENABLE_HEARTRATE) {
    int heartRate = readHeartRate();
    sendData(1, heartRate);
  }
  
  // ID 2 - Gas Sensor
  if (ENABLE_GAS) {
    int gasLevel = readGasSensor();
    sendData(2, gasLevel);
  }
  
  // ID 3 - Temperature
  if (ENABLE_TEMPERATURE) {
    float temperature = readTemperature();
    sendData(3, temperature);
  }
  
  // ID 4 - Humidity
  if (ENABLE_HUMIDITY) {
    float humidity = readHumidity();
    sendData(4, humidity);
  }
  
  // ID 5 - Motion
  if (ENABLE_MOTION) {
    int motion = readMotionSensor();
    sendData(5, motion);
  }
  
  // ID 6 - Pressure (requires BMP280)
  if (ENABLE_PRESSURE) {
    float pressure = readPressure();
    sendData(6, pressure);
  }
  
  // ID 7 - Light
  if (ENABLE_LIGHT) {
    int lightLevel = readLightSensor();
    sendData(7, lightLevel);
  }
  
  // ID 8 - Sound
  if (ENABLE_SOUND) {
    int soundLevel = readSoundSensor();
    sendData(8, soundLevel);
  }
}

// ───────────────────────────────────────────────────────
// Send Data Function (ID:VALUE format)
// ───────────────────────────────────────────────────────
void sendData(int sensorId, float value) {
  Serial.print(sensorId);
  Serial.print(":");
  Serial.println(value);
}

// ───────────────────────────────────────────────────────
// Sensor Reading Functions
// ───────────────────────────────────────────────────────

// ID 1 - Heart Rate Monitor
int readHeartRate() {
  // Example: Read from heart rate sensor
  // For real implementation, use a pulse sensor library
  int reading = analogRead(HEARTRATE_PIN);
  
  // Simulate heart rate (60-100 BPM) - replace with actual sensor code
  int heartRate = map(reading, 0, 1023, 60, 100);
  return heartRate;
}

// ID 2 - Gas Sensor (MQ-2/MQ-135)
int readGasSensor() {
  // Read gas sensor value
  int gasLevel = analogRead(GAS_SENSOR_PIN);
  
  // Convert to PPM (parts per million)
  // This is simplified - actual conversion depends on your sensor
  int ppm = map(gasLevel, 0, 1023, 0, 1000);
  return ppm;
}

// ID 3 - Temperature Sensor
float readTemperature() {
  // Using DHT sensor:
  // float temp = dht.readTemperature();
  // return temp;
  
  // Simulated temperature (replace with actual sensor)
  return random(200, 300) / 10.0; // 20.0 - 30.0°C
}

// ID 4 - Humidity Sensor
float readHumidity() {
  // Using DHT sensor:
  // float humidity = dht.readHumidity();
  // return humidity;
  
  // Simulated humidity (replace with actual sensor)
  return random(400, 700) / 10.0; // 40.0 - 70.0%
}

// ID 5 - Motion Sensor (PIR)
int readMotionSensor() {
  // Read PIR sensor (returns 1 for motion, 0 for no motion)
  int motion = digitalRead(MOTION_SENSOR_PIN);
  return motion;
}

// ID 6 - Pressure Sensor (BMP280)
float readPressure() {
  // Using BMP280:
  // float pressure = bmp.readPressure() / 100.0F; // Convert to hPa
  // return pressure;
  
  // Simulated pressure (replace with actual sensor)
  return random(9800, 10200) / 10.0; // 980.0 - 1020.0 hPa
}

// ID 7 - Light Sensor (LDR)
int readLightSensor() {
  // Read light sensor value
  int lightLevel = analogRead(LIGHT_SENSOR_PIN);
  
  // Convert to Lux (simplified)
  int lux = map(lightLevel, 0, 1023, 0, 1000);
  return lux;
}

// ID 8 - Sound Sensor
int readSoundSensor() {
  // Read sound sensor value
  int soundLevel = analogRead(SOUND_SENSOR_PIN);
  
  // Convert to decibels (simplified)
  int db = map(soundLevel, 0, 1023, 30, 100);
  return db;
}

// ───────────────────────────────────────────────────────
// Alternative: JSON Format Output
// ───────────────────────────────────────────────────────
/*
void sendDataJSON(int sensorId, float value) {
  Serial.print("{\"id\":");
  Serial.print(sensorId);
  Serial.print(",\"value\":");
  Serial.print(value);
  Serial.println("}");
}
*/

// ───────────────────────────────────────────────────────
// Debug Function
// ───────────────────────────────────────────────────────
void debugPrint(String message) {
  // Use "# " prefix for debug messages (ignored by Python parser)
  Serial.print("# ");
  Serial.println(message);
}
