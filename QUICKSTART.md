# 🚀 Quick Start Guide

## Overview
This system combines weapon detection from dual cameras with real-time environmental sensor monitoring. Perfect for security applications!

## What You Get

```
📁 Project Files:
├── main.py                      # Main application
├── sensor_handler.py            # Sensor management system
├── seeeduino_sensors.ino       # Arduino code for sensors
├── requirements.txt            # Python dependencies
├── install.sh                  # Installation script
├── README.md                   # Full documentation
├── templates/
│   └── dashboard.html          # Web dashboard
└── static/
    ├── style.css               # Dashboard styling
    └── script.js               # Dashboard functionality
```

## 5-Minute Setup

### 1️⃣ Install Dependencies
```bash
chmod +x install.sh
./install.sh
```

### 2️⃣ Setup Hardware

**Cameras:**
- Connect 2 USB cameras to Raspberry Pi
- Note their device paths: `/dev/video0` and `/dev/video2`

**Seeeduino Sensors:**
- Connect sensors to Seeeduino according to pin map
- Upload `seeeduino_sensors.ino` using Arduino IDE
- Connect Seeeduino to Raspberry Pi via USB

### 3️⃣ Configure

**Set your camera paths in `main.py`:**
```python
CAMERAS = ["/dev/video0", "/dev/video2"]
```

**Place your YOLO model:**
```bash
mkdir -p Normal_Compressed/weights
# Copy your model to Normal_Compressed/weights/best.pt
```

### 4️⃣ Run

```bash
python3 main.py
```

### 5️⃣ Access Dashboard

Open browser to: `http://raspberry-pi-ip:5000`

To find your IP:
```bash
hostname -I
```

## Sensor Module IDs

When setting up Seeeduino sensors, use these IDs:

| ID | Sensor Type        | Example Reading |
|----|-------------------|-----------------|
| 1  | Heart Rate        | `1:72` (72 BPM) |
| 2  | Gas Sensor        | `2:350` (350 PPM) |
| 3  | Temperature       | `3:25.5` (25.5°C) |
| 4  | Humidity          | `4:65.2` (65.2%) |
| 5  | Motion (PIR)      | `5:1` (Motion detected) |
| 6  | Pressure          | `6:1013.2` (1013.2 hPa) |
| 7  | Light             | `7:450` (450 Lux) |
| 8  | Sound             | `8:65` (65 dB) |

## Testing Sensors

Run the sensor test:
```bash
python3 sensor_handler.py
```

Send test data from Arduino Serial Monitor:
```
1:72
2:350
3:25.5
```

## Dashboard Features

### 📹 Live Camera Feed
- Side-by-side merged camera view
- Real-time weapon detection
- Threat counters per camera

### 🔔 Alerts
- Instant threat notifications
- Confidence levels
- Audio alerts

### 📊 Sensors
- Real-time readings
- Status indicators
- Threshold alerts

### 💻 System Health
- CPU usage
- Memory usage
- Temperature
- Uptime

## Common Commands

```bash
# Start the system
python3 main.py

# Test sensors only
python3 sensor_handler.py

# Check cameras
ls -l /dev/video*

# Check serial devices
ls -l /dev/ttyUSB* /dev/ttyACM*

# Monitor system logs
tail -f /var/log/syslog

# If installed as service:
sudo systemctl start security-dashboard
sudo systemctl status security-dashboard
sudo systemctl stop security-dashboard
```

## Troubleshooting

### No Camera Feed
```bash
# Test camera
ffplay /dev/video0

# Add user to video group
sudo usermod -a -G video $USER
```

### No Sensor Data
```bash
# Add user to dialout group
sudo usermod -a -G dialout $USER

# Test serial connection
python3 sensor_handler.py
```

### Can't Access Dashboard
```bash
# Check if running
ps aux | grep python

# Allow firewall
sudo ufw allow 5000
```

## Customization

### Change Detection Frequency
In `main.py`:
```python
DETECT_EVERY_N_FRAMES = 5  # Increase for better performance
```

### Change Sensor Thresholds
In `sensor_handler.py`:
```python
'alert_threshold': {'min': 60, 'max': 100}
```

### Enable/Disable Sensors
In `seeeduino_sensors.ino`:
```cpp
bool ENABLE_HEARTRATE = true;   // Set to false to disable
bool ENABLE_GAS = true;
```

## Performance Tips

**For Better FPS:**
- Use smaller `INFER_SIZE` (256 or 192)
- Increase `DETECT_EVERY_N_FRAMES`
- Reduce camera resolution

**For Lower CPU:**
- Disable unused sensors
- Increase update intervals
- Use `opencv-python-headless`

## Need Help?

1. Check the full `README.md`
2. Review error logs
3. Test components individually
4. Verify all connections

## What's Next?

- 📱 Add mobile notifications
- 💾 Implement data logging
- 📧 Email alerts on threats
- 🎥 Video recording on detection
- ☁️ Cloud integration

## Resources

- [Ultralytics YOLO Documentation](https://docs.ultralytics.com)
- [Flask Documentation](https://flask.palletsprojects.com)
- [Raspberry Pi Documentation](https://www.raspberrypi.org/documentation)
- [Arduino/Seeeduino Reference](https://www.arduino.cc/reference)

---

**Ready to monitor! 🛡️**
