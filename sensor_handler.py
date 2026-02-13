import serial
import serial.tools.list_ports
import threading
import time
import json
from collections import deque

# ───────────────────────────────
# Sensor Module Definitions
# ───────────────────────────────
SENSOR_MODULES = {
    1: {
        'name': 'Heart Rate Monitor',
        'type': 'heartrate',
        'unit': 'BPM',
        'icon': '❤️',
        'alert_threshold': {'min': 60, 'max': 100}
    },
    2: {
        'name': 'Gas Sensor',
        'type': 'gas',
        'unit': 'PPM',
        'icon': '💨',
        'alert_threshold': {'min': 0, 'max': 400}
    },
    3: {
        'name': 'Temperature Sensor',
        'type': 'temperature',
        'unit': '°C',
        'icon': '🌡️',
        'alert_threshold': {'min': 15, 'max': 35}
    },
    4: {
        'name': 'Humidity Sensor',
        'type': 'humidity',
        'unit': '%',
        'icon': '💧',
        'alert_threshold': {'min': 30, 'max': 70}
    },
    5: {
        'name': 'Motion Sensor',
        'type': 'motion',
        'unit': 'Status',
        'icon': '🏃',
        'alert_threshold': None
    },
    6: {
        'name': 'Pressure Sensor',
        'type': 'pressure',
        'unit': 'hPa',
        'icon': '🎚️',
        'alert_threshold': {'min': 950, 'max': 1050}
    },
    7: {
        'name': 'Light Sensor',
        'type': 'light',
        'unit': 'Lux',
        'icon': '💡',
        'alert_threshold': {'min': 0, 'max': 10000}
    },
    8: {
        'name': 'Sound Sensor',
        'type': 'sound',
        'unit': 'dB',
        'icon': '🔊',
        'alert_threshold': {'min': 0, 'max': 85}
    }
}

# ───────────────────────────────
# Sensor Manager Class
# ───────────────────────────────
class SensorManager:
    def __init__(self, baudrate=115200, history_size=50):
        """
        Initialize Sensor Manager
        
        Args:
            baudrate: Serial communication baud rate
            history_size: Number of readings to keep in history
        """
        self.baudrate = baudrate
        self.history_size = history_size
        self.sensors = {}
        self.serial_connection = None
        self.running = False
        self.thread = None
        
        # Initialize sensor data structures
        for sensor_id, config in SENSOR_MODULES.items():
            self.sensors[sensor_id] = {
                'id': sensor_id,
                'config': config,
                'value': 0,
                'status': 'disconnected',
                'last_update': 0,
                'history': deque(maxlen=history_size),
                'alert': False
            }
    
    def find_arduino_port(self):
        """Find Arduino/Seeeduino serial port automatically"""
        ports = serial.tools.list_ports.comports()
        
        for port in ports:
            # Look for common Arduino/Seeeduino identifiers
            if any(keyword in port.description.lower() for keyword in 
                   ['arduino', 'ch340', 'cp210', 'ftdi', 'usb serial']):
                return port.device
        
        # If not found, try common ports
        common_ports = ['/dev/ttyUSB0', '/dev/ttyUSB1', '/dev/ttyACM0', '/dev/ttyACM1']
        for port in common_ports:
            try:
                test = serial.Serial(port, self.baudrate, timeout=1)
                test.close()
                return port
            except:
                continue
        
        return None
    
    def connect(self):
        """Connect to Seeeduino via serial"""
        port = self.find_arduino_port()
        
        if port is None:
            print("❌ No Arduino/Seeeduino found")
            return False
        
        try:
            self.serial_connection = serial.Serial(
                port=port,
                baudrate=self.baudrate,
                timeout=1
            )
            time.sleep(2)  # Wait for connection to stabilize
            print(f"✅ Connected to Seeeduino on {port}")
            return True
        except Exception as e:
            print(f"❌ Failed to connect: {e}")
            return False
    
    def parse_sensor_data(self, line):
        """
        Parse incoming sensor data
        Expected format: ID:VALUE or {"id": 1, "value": 72}
        
        Examples:
            "1:72" - Heart rate sensor (ID 1) reading 72 BPM
            "2:350" - Gas sensor (ID 2) reading 350 PPM
            '{"id": 3, "value": 25.5}' - Temperature (ID 3) reading 25.5°C
        """
        try:
            line = line.strip()
            
            # Try JSON format first
            if line.startswith('{'):
                data = json.loads(line)
                sensor_id = data.get('id')
                value = data.get('value')
            else:
                # Try simple ID:VALUE format
                parts = line.split(':')
                if len(parts) == 2:
                    sensor_id = int(parts[0])
                    value = float(parts[1])
                else:
                    return None
            
            if sensor_id in self.sensors:
                return sensor_id, value
            
        except Exception as e:
            print(f"⚠️ Parse error: {e} - Line: {line}")
        
        return None
    
    def update_sensor(self, sensor_id, value):
        """Update sensor data and check for alerts"""
        sensor = self.sensors[sensor_id]
        current_time = time.time()
        
        # Update value and status
        sensor['value'] = value
        sensor['status'] = 'active'
        sensor['last_update'] = current_time
        
        # Add to history
        sensor['history'].append({
            'timestamp': current_time,
            'value': value
        })
        
        # Check for alerts
        config = sensor['config']
        if config['alert_threshold']:
            min_val = config['alert_threshold']['min']
            max_val = config['alert_threshold']['max']
            sensor['alert'] = value < min_val or value > max_val
        else:
            sensor['alert'] = False
    
    def read_loop(self):
        """Main reading loop for sensor data"""
        while self.running:
            if not self.serial_connection or not self.serial_connection.is_open:
                if not self.connect():
                    time.sleep(5)
                    continue
            
            try:
                if self.serial_connection.in_waiting > 0:
                    line = self.serial_connection.readline().decode('utf-8', errors='ignore')
                    
                    result = self.parse_sensor_data(line)
                    if result:
                        sensor_id, value = result
                        self.update_sensor(sensor_id, value)
                
                # Check for disconnected sensors
                current_time = time.time()
                for sensor_id, sensor in self.sensors.items():
                    if sensor['status'] == 'active' and (current_time - sensor['last_update']) > 5:
                        sensor['status'] = 'disconnected'
                
                time.sleep(0.1)
                
            except serial.SerialException as e:
                print(f"❌ Serial error: {e}")
                self.serial_connection = None
                time.sleep(2)
            
            except Exception as e:
                print(f"⚠️ Error in read loop: {e}")
                time.sleep(1)
    
    def start(self):
        """Start the sensor manager thread"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self.read_loop, daemon=True)
            self.thread.start()
            print("✅ Sensor manager started")
    
    def stop(self):
        """Stop the sensor manager"""
        self.running = False
        if self.serial_connection:
            self.serial_connection.close()
        if self.thread:
            self.thread.join(timeout=2)
        print("✅ Sensor manager stopped")
    
    def get_sensor_data(self, sensor_id):
        """Get data for a specific sensor"""
        if sensor_id in self.sensors:
            sensor = self.sensors[sensor_id]
            return {
                'id': sensor['id'],
                'name': sensor['config']['name'],
                'type': sensor['config']['type'],
                'unit': sensor['config']['unit'],
                'icon': sensor['config']['icon'],
                'value': sensor['value'],
                'status': sensor['status'],
                'alert': sensor['alert'],
                'last_update': sensor['last_update'],
                'history': list(sensor['history'])
            }
        return None
    
    def get_all_sensor_data(self):
        """Get data for all sensors"""
        return {
            sensor_id: self.get_sensor_data(sensor_id)
            for sensor_id in self.sensors.keys()
        }

# ───────────────────────────────
# Test Function
# ───────────────────────────────
if __name__ == '__main__':
    """Test the sensor manager"""
    print("🧪 Testing Sensor Manager...")
    
    manager = SensorManager()
    manager.start()
    
    print("📊 Monitoring sensors for 30 seconds...")
    print("💡 Send data from Arduino in format: ID:VALUE")
    print("   Example: 1:72 (Heart rate 72 BPM)")
    print("   Example: 2:350 (Gas 350 PPM)")
    
    try:
        for i in range(30):
            time.sleep(1)
            data = manager.get_all_sensor_data()
            
            # Display active sensors
            active = [s for s in data.values() if s['status'] == 'active']
            if active:
                print(f"\n⏱️ {i+1}s - Active Sensors:")
                for sensor in active:
                    alert_icon = "🚨" if sensor['alert'] else "✅"
                    print(f"  {alert_icon} {sensor['icon']} {sensor['name']}: "
                          f"{sensor['value']} {sensor['unit']}")
    
    except KeyboardInterrupt:
        print("\n⚠️ Interrupted by user")
    
    finally:
        manager.stop()
        print("✅ Test complete")
