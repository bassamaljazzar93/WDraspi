"""
╔══════════════════════════════════════════════════════════════╗
║  WDraspi v2 — Sensor Handler                                ║
║                                                              ║
║  Auto-detection protocol:                                    ║
║    Every Arduino Nano sends lines like:                      ║
║      ---                                                     ║
║      SENSOR_ID:SGP40                                         ║
║      SENSOR_TYPE:air_quality                                 ║
║      VOC_INDEX:123                                           ║
║      STATUS:OK                                               ║
║      ---                                                     ║
║                                                              ║
║    The handler reads the SENSOR_ID from the first block      ║
║    received on each port, then maps it to a known profile    ║
║    and starts parsing data automatically.                    ║
╚══════════════════════════════════════════════════════════════╝
"""

import serial
import serial.tools.list_ports
import threading
import time
import json
from collections import deque

# ═══════════════════════════════════════════════════════════════
#  SENSOR PROFILES
#  Key = SENSOR_ID string sent by Arduino firmware
#  These map each sensor ID → display config for the dashboard
# ═══════════════════════════════════════════════════════════════
SENSOR_PROFILES = {

    # ── SGP40 Air Quality ────────────────────────────────────
    "SGP40": {
        "name"            : "SGP40 Air Quality",
        "type"            : "air_quality",
        "unit"            : "VOC Index",
        "icon"            : "🌫️",
        "description"     : "Volatile Organic Compound (VOC) air quality index (0–500)",
        "alert_threshold" : {"min": 0, "max": 250},
        # Which field from the parsed block to use as primary value
        "primary_field"   : "VOC_INDEX",
        # Extra fields to store alongside the primary value
        "extra_fields"    : ["AQ_LEVEL"],
        "baud"            : 115200,
    },

    # ── Smoke Sensor ─────────────────────────────────────────
    "SMOKE": {
        "name"            : "MEMS Smoke Sensor",
        "type"            : "smoke",
        "unit"            : "ADC (0-1023)",
        "icon"            : "🚨",
        "description"     : "MEMS smoke / particle sensor — qualitative ADC level",
        "alert_threshold" : {"min": 0, "max": 300},
        "primary_field"   : "RAW_ADC",
        "extra_fields"    : ["SMOKE_LEVEL", "WARMED_UP"],
        "baud"            : 115200,
    },

    # ── MiCS-5524 Gas ────────────────────────────────────────
    "MICS5524": {
        "name"            : "MiCS-5524 Gas Sensor",
        "type"            : "gas",
        "unit"            : "PPM",
        "icon"            : "💨",
        "description"     : "Multi-gas sensor: CO, Ethanol, H₂, NH₃, CH₄",
        "alert_threshold" : None,           # alert comes from GAS_ALERT field
        "primary_field"   : "CO",           # show CO as primary value
        "extra_fields"    : ["C2H5OH", "H2", "NH3", "CH4", "GAS_ALERT"],
        "baud"            : 115200,
    },

    # ── C1001 mmWave Human Detection ─────────────────────────
    "C1001": {
        "name"            : "C1001 mmWave Human Detection",
        "type"            : "mmwave_human",
        "unit"            : "Presence",
        "icon"            : "📡",
        "description"     : "60 GHz mmWave radar — presence, movement, fall, vitals",
        "alert_threshold" : None,           # alert = FALL field
        "primary_field"   : "PRESENCE",
        "extra_fields"    : ["MOVEMENT", "BREATHE", "HEART_RATE", "FALL"],
        "baud"            : 115200,
    },

    # ── MAX30102 Heart Rate & Oximeter ───────────────────────
    "MAX30102": {
        "name"            : "MAX30102 Heart Rate & SpO₂",
        "type"            : "heart_rate",
        "unit"            : "BPM",
        "icon"            : "❤️",
        "description"     : "Optical heart rate and blood oxygen (SpO₂) sensor",
        "alert_threshold" : {"min": 50, "max": 130},
        "primary_field"   : "HEART_RATE",
        "extra_fields"    : ["SPO2", "BOARD_TEMP", "ALERT"],
        "baud"            : 115200,
    },
}

# Default built-in modules (pre-populated, not auto-detected)
DEFAULT_MODULES = {
    # Kept minimal — auto-detected sensors get added dynamically
}


# ═══════════════════════════════════════════════════════════════
#  SensorPort  — manages one serial port / one Arduino Nano
# ═══════════════════════════════════════════════════════════════
class SensorPort:
    """
    Handles reading from a single serial port.
    Detects the sensor type from the first SENSOR_ID line received,
    then parses all subsequent data blocks automatically.
    """

    DETECT_TIMEOUT = 15   # seconds to wait for SENSOR_ID identification

    def __init__(self, port: str, baudrate: int = 115200,
                 history_size: int = 60):
        self.port         = port
        self.baudrate     = baudrate
        self.history_size = history_size

        self.sensor_id    = None      # "SGP40", "SMOKE", etc.
        self.profile      = None      # dict from SENSOR_PROFILES
        self.detected     = False
        self.status       = "connecting"

        # Data storage
        self.value        = 0
        self.extras       = {}        # extra fields dict
        self.alert        = False
        self.last_update  = 0
        self.history      = deque(maxlen=history_size)

        self._conn        = None
        self._lock        = threading.Lock()
        self._running     = False
        self._thread      = None

    # ── Connection ───────────────────────────────────────────
    def _open(self) -> bool:
        try:
            self._conn = serial.Serial(
                port=self.port, baudrate=self.baudrate,
                timeout=2, write_timeout=1
            )
            time.sleep(1.5)           # let Arduino reset
            self.status = "detecting"
            return True
        except serial.SerialException as e:
            print(f"  [SensorPort] {self.port} open failed: {e}")
            return False

    # ── Block Parser ─────────────────────────────────────────
    def _parse_block(self, lines: list) -> dict:
        """Parse a '---' delimited block into a key-value dict."""
        data = {}
        for line in lines:
            line = line.strip()
            if not line or line == "---":
                continue
            if ":" in line:
                k, _, v = line.partition(":")
                data[k.strip()] = v.strip()
        return data

    # ── Detection ────────────────────────────────────────────
    def _identify_sensor(self, block: dict) -> bool:
        """
        Check block for SENSOR_ID and load matching profile.
        Called on EVERY block until sensor is identified —
        works whether the block is BOOTING, READY, or a data block.
        """
        sid = block.get("SENSOR_ID", "").upper()
        if not sid:
            return False

        if sid not in SENSOR_PROFILES:
            print(f"  ⚠️  [{self.port}] Unknown SENSOR_ID: '{sid}' — ignoring")
            return False

        with self._lock:
            self.sensor_id = sid
            self.profile   = SENSOR_PROFILES[sid]
            self.detected  = True
            # status stays 'detecting' until first OK data block arrives
            self.status    = "detecting"

        print(f"  ✅ [{self.port}] Identified: {sid} — {self.profile['name']}")

        # If this block already has data (STATUS:OK), process it now
        if block.get("STATUS", "") == "OK":
            self._update(block)

        return True

    # ── Data Update ──────────────────────────────────────────
    def _update(self, block: dict):
        """Extract primary value + extras from block and store."""
        with self._lock:
            profile = self.profile
            sid     = self.sensor_id
        if not profile:
            return

        # Skip non-data blocks (BOOTING, READY, WARMING_UP, ERROR…)
        status = block.get("STATUS", "OK")
        if status != "OK":
            return

        pf = profile["primary_field"]
        try:
            raw_val = block.get(pf, None)
            if raw_val is None:
                return
            value = float(raw_val)
        except (ValueError, TypeError):
            try:
                value = int(block.get(pf, 0))
            except Exception:
                return

        # ── Per-sensor invalid-value filtering ───────────────
        # C1001: library returns 255 when no valid vitals reading
        if sid == "C1001":
            breathe = block.get("BREATHE", "0")
            hr      = block.get("HEART_RATE", "0")
            if breathe == "255": block["BREATHE"]    = "--"
            if hr      == "255": block["HEART_RATE"] = "--"

        # MAX30102: 0 means finger not placed
        if sid == "MAX30102":
            if value == 0: block[pf] = "--"

        # Extras
        extras = {}
        for ef in (profile.get("extra_fields") or []):
            extras[ef] = block.get(ef, "--")

        # ── Alert logic ───────────────────────────────────────
        alert = False
        thr = profile.get("alert_threshold")
        if thr and isinstance(value, (int, float)) and value > 0:
            alert = value < thr["min"] or value > thr["max"]

        if sid == "MICS5524":
            gas_alert = extras.get("GAS_ALERT", "NONE")
            alert = (gas_alert not in ("NONE", "--"))
        elif sid == "C1001":
            alert = (extras.get("FALL", "0") == "1")
        elif sid == "MAX30102":
            dev_alert = extras.get("ALERT", "NONE")
            # NO_FINGER = sensor working, no reading yet → not a danger alert
            alert = (dev_alert not in ("NONE", "--", "NO_FINGER"))
        elif sid == "SMOKE":
            level = extras.get("SMOKE_LEVEL", "Low")
            alert = level in ("High", "Critical")

        now = time.time()
        with self._lock:
            self.value       = value
            self.extras      = extras
            self.alert       = alert
            self.last_update = now
            self.status      = "active"
            self.history.append({"timestamp": now, "value": value})

    # ── Read Loop ────────────────────────────────────────────
    def _read_loop(self):
        detect_start = None

        while self._running:
            # (Re)connect if needed
            if not self._conn or not self._conn.is_open:
                if not self._open():
                    self.status = "disconnected"
                    time.sleep(5)
                    continue
                detect_start = time.time()

            try:
                block_lines = []
                in_block    = False

                while self._running:
                    raw = self._conn.readline()
                    if not raw:
                        continue
                    try:
                        line = raw.decode("utf-8", errors="ignore").strip()
                    except Exception:
                        continue

                    if line == "---":
                        if in_block and block_lines:
                            # ── End of block: process it ──────────
                            block = self._parse_block(block_lines)

                            # Always try identification first (any block
                            # that carries SENSOR_ID can trigger it)
                            if not self.detected:
                                self._identify_sensor(block)
                            else:
                                # Already identified — just update data
                                self._update(block)

                            block_lines = []
                            in_block    = False
                        else:
                            # ── Start of new block ─────────────────
                            in_block    = True
                            block_lines = []
                    elif in_block:
                        block_lines.append(line)

                    # Detection timeout
                    if (not self.detected and detect_start and
                            time.time() - detect_start > self.DETECT_TIMEOUT):
                        print(f"  ⏱️  [{self.port}] Detection timeout")
                        self.status = "unknown_sensor"
                        detect_start = time.time()

                    # Stale-data check
                    if self.detected and self.last_update > 0:
                        if time.time() - self.last_update > 8:
                            with self._lock:
                                self.status = "stale"

            except serial.SerialException as e:
                print(f"  ❌ [{self.port}] Serial error: {e}")
                self._conn = None
                self.status = "disconnected"
                time.sleep(3)
            except Exception as e:
                print(f"  ⚠️  [{self.port}] Read error: {e}")
                time.sleep(1)

    # ── Lifecycle ─────────────────────────────────────────────
    def start(self):
        self._running = True
        self._thread  = threading.Thread(
            target=self._read_loop,
            daemon=True,
            name=f"SensorPort-{self.port}"
        )
        self._thread.start()

    def stop(self):
        self._running = False
        if self._conn:
            try: self._conn.close()
            except Exception: pass
        if self._thread:
            self._thread.join(timeout=3)

    # ── Data Export ──────────────────────────────────────────
    def get_data(self) -> dict:
        """Return a snapshot suitable for the dashboard API."""
        with self._lock:
            p = self.profile or {}
            return {
                "id"              : self.sensor_id or f"PORT:{self.port}",
                "name"            : p.get("name",        "Detecting..."),
                "type"            : p.get("type",        "unknown"),
                "unit"            : p.get("unit",        ""),
                "icon"            : p.get("icon",        "🔌"),
                "description"     : p.get("description", ""),
                "alert_threshold" : p.get("alert_threshold"),
                "value"           : self.value,
                "extras"          : dict(self.extras),
                "status"          : self.status,
                "alert"           : self.alert,
                "last_update"     : self.last_update,
                "port"            : self.port,
                "history"         : list(self.history)[-20:],
            }


# ═══════════════════════════════════════════════════════════════
#  SensorManager  — manages ALL ports simultaneously
# ═══════════════════════════════════════════════════════════════
class SensorManager:
    """
    Scans all available serial ports on startup.
    Opens each one and lets each SensorPort auto-detect its sensor.
    Also supports manually registered virtual modules (for API /add).
    """

    # Keywords that indicate a port belongs to an Arduino/compatible
    ARDUINO_KEYWORDS = [
        "arduino", "ch340", "cp210", "ftdi",
        "usb serial", "usb-serial", "seeed", "nano"
    ]

    def __init__(self, baudrate: int = 115200, history_size: int = 60,
                 scan_all: bool = True):
        self.baudrate     = baudrate
        self.history_size = history_size
        self.scan_all     = scan_all

        self._lock        = threading.Lock()
        self._ports       = {}    # port_path → SensorPort
        self._manual      = {}    # sensor_id → manual module dict
        self._running     = False
        self._scan_thread = None

        # Pre-load default manual modules if any
        for sid, cfg in DEFAULT_MODULES.items():
            self._manual[sid] = self._make_manual_slot(sid, cfg)

    # ── Port Discovery ────────────────────────────────────────
    def _find_arduino_ports(self) -> list:
        """Return list of serial port paths that look like Arduinos."""
        found = []
        for p in serial.tools.list_ports.comports():
            desc = (p.description or "").lower()
            mfr  = (p.manufacturer or "").lower()
            if any(k in desc or k in mfr for k in self.ARDUINO_KEYWORDS):
                found.append(p.device)

        # Fallback: try common paths even if description doesn't match
        if not found or self.scan_all:
            fallbacks = [
                "/dev/ttyUSB0", "/dev/ttyUSB1", "/dev/ttyUSB2",
                "/dev/ttyUSB3", "/dev/ttyACM0", "/dev/ttyACM1",
                "COM3", "COM4", "COM5", "COM6", "COM7", "COM8",
            ]
            for path in fallbacks:
                if path not in found:
                    try:
                        t = serial.Serial(path, self.baudrate, timeout=0.5)
                        t.close()
                        found.append(path)
                    except Exception:
                        pass

        return list(dict.fromkeys(found))   # deduplicate, preserve order

    # ── Port Scanner (background) ─────────────────────────────
    def _port_scanner(self):
        """Periodically scan for new ports and open SensorPorts for them."""
        while self._running:
            ports = self._find_arduino_ports()
            with self._lock:
                existing = set(self._ports.keys())

            for p in ports:
                if p not in existing:
                    print(f"  🔌 New port found: {p} — starting SensorPort")
                    sp = SensorPort(p, self.baudrate, self.history_size)
                    sp.start()
                    with self._lock:
                        self._ports[p] = sp

            # Clean up dead ports
            with self._lock:
                dead = [p for p, sp in self._ports.items()
                        if sp.status == "disconnected"
                        and not sp._running]
                for p in dead:
                    del self._ports[p]
                    print(f"  🗑️  Removed dead port: {p}")

            time.sleep(10)   # rescan every 10s

    # ── Lifecycle ─────────────────────────────────────────────
    def start(self):
        self._running     = True
        self._scan_thread = threading.Thread(
            target=self._port_scanner,
            daemon=True, name="SensorPortScanner"
        )
        self._scan_thread.start()
        print("✅ Sensor manager started — scanning for Arduino devices...")

    def stop(self):
        self._running = False
        with self._lock:
            for sp in self._ports.values():
                sp.stop()
        if self._scan_thread:
            self._scan_thread.join(timeout=3)
        print("✅ Sensor manager stopped")

    # ── Manual Module API (for /api/sensors/add) ─────────────
    def register_module(self, sensor_id: int, name: str, stype: str,
                        unit: str, icon: str = "🔌",
                        alert_min=None, alert_max=None,
                        description: str = "") -> tuple:
        sid = str(sensor_id)
        with self._lock:
            if sid in self._manual:
                return False, f"Module ID {sensor_id} already exists."
            thr = None
            if alert_min is not None and alert_max is not None:
                thr = {"min": float(alert_min), "max": float(alert_max)}
            self._manual[sid] = {
                "id"             : sensor_id,
                "name"           : name,
                "type"           : stype,
                "unit"           : unit,
                "icon"           : icon,
                "description"    : description,
                "alert_threshold": thr,
                "value"          : 0,
                "extras"         : {},
                "status"         : "disconnected",
                "alert"          : False,
                "last_update"    : 0,
                "port"           : "manual",
                "history"        : [],
            }
        print(f"✅ Manual module registered: [{sensor_id}] {name}")
        return True, f'Module {sensor_id} "{name}" registered successfully.'

    def remove_module(self, sensor_id: int) -> tuple:
        sid = str(sensor_id)
        with self._lock:
            if sid in self._manual:
                name = self._manual[sid]["name"]
                del self._manual[sid]
                return True, f'Module {sensor_id} "{name}" removed.'
        return False, f"Module ID {sensor_id} not found in manual modules."

    # ── Data Access ───────────────────────────────────────────
    def _make_manual_slot(self, sid, cfg) -> dict:
        return {
            "id"             : sid,
            "name"           : cfg.get("name",        "Unknown"),
            "type"           : cfg.get("type",        "unknown"),
            "unit"           : cfg.get("unit",        ""),
            "icon"           : cfg.get("icon",        "🔌"),
            "description"    : cfg.get("description", ""),
            "alert_threshold": cfg.get("alert_threshold"),
            "value"          : 0,
            "extras"         : {},
            "status"         : "disconnected",
            "alert"          : False,
            "last_update"    : 0,
            "port"           : "manual",
            "history"        : [],
        }

    def get_all_sensor_data(self) -> dict:
        """
        Returns a merged dict of all sensors:
        - Auto-detected sensors from serial ports
        - Manually registered modules
        Key = sensor_id string or port path.
        """
        result = {}

        # Auto-detected from ports
        with self._lock:
            ports_snapshot = dict(self._ports)

        for port, sp in ports_snapshot.items():
            data = sp.get_data()
            key  = data["id"] if data["id"] != f"PORT:{port}" else port
            result[key] = data

        # Manual modules
        with self._lock:
            manual_snapshot = dict(self._manual)
        for sid, data in manual_snapshot.items():
            if sid not in result:
                result[sid] = data

        return result

    def get_sensor_data(self, sensor_id: str) -> dict | None:
        all_data = self.get_all_sensor_data()
        return all_data.get(str(sensor_id))

    def list_detected_sensors(self) -> list:
        """Return list of sensor IDs that have been auto-detected."""
        with self._lock:
            return [sp.sensor_id for sp in self._ports.values()
                    if sp.detected and sp.sensor_id]


# ═══════════════════════════════════════════════════════════════
#  Quick self-test
# ═══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("🧪 Testing SensorManager auto-detection...")
    mgr = SensorManager()

    # Test manual registration
    ok, msg = mgr.register_module(
        99, "Test Sensor", "test", "units", "🧪",
        alert_min=0, alert_max=100, description="Self-test module"
    )
    print(f"  Manual register: {msg}")

    mgr.start()

    print("\n📡 Scanning for sensors for 30 seconds...")
    print("   Plug in any Arduino Nano running a WDraspi sensor sketch.\n")

    try:
        for i in range(30):
            time.sleep(1)
            detected = mgr.list_detected_sensors()
            if detected:
                print(f"\n[{i+1}s] Detected sensors: {detected}")
                for sid in detected:
                    d = mgr.get_sensor_data(sid)
                    if d:
                        icon = "🚨" if d["alert"] else "✅"
                        print(f"  {icon} {d['icon']} {d['name']}: "
                              f"{d['value']} {d['unit']} | {d['status']}")
    except KeyboardInterrupt:
        pass
    finally:
        mgr.stop()
        print("\n✅ Test complete")
