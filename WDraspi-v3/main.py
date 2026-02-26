import os
import cv2
import numpy as np
from ultralytics import YOLO
from flask import Flask, render_template, Response, jsonify, request
from flask_cors import CORS
from flask.json.provider import DefaultJSONProvider
import threading
import time
import json
import psutil
from collections import deque
from sensor_handler import SensorManager
from face_handler import FaceHandler

# ── Custom JSON encoder: handles deque, numpy types ─────
class ExtJSONProvider(DefaultJSONProvider):
    def default(self, o):
        if isinstance(o, deque):
            return list(o)
        # numpy scalar types (int32, int64, float32, float64, bool_…)
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.bool_):
            return bool(o)
        # numpy arrays
        if isinstance(o, np.ndarray):
            return o.tolist()
        return super().default(o)

# ═══════════════════════════════════════════════════════
#  WDraspi v2 — Smart Tactical Vest System
#  3 Cameras: CAM-L (rear left), CAM-R (rear right), CAM-F (front/face)
# ═══════════════════════════════════════════════════════

# ── Configuration ──────────────────────────────────────
MODEL_PATH        = './best_ncnn_model'   # NCNN — 2-3x faster on ARM/Raspberry Pi
CAM_REAR_LEFT     = "/dev/video0"   # Rear left  → weapon detection
CAM_REAR_RIGHT    = "/dev/video2"   # Rear right → weapon detection
CAM_FRONT         = "/dev/video1"   # Front      → face recognition (placeholder)
DETECT_EVERY_N    = 3               # Run YOLO every N frames (was 5)
INFER_SIZE        = 416             # YOLO input resolution (was 320 — bigger = finds small weapons)
CONF_THRESHOLD    = 0.35            # Detection confidence threshold (was 0.45)
FRAME_W, FRAME_H  = 480, 640
TARGET_FPS        = 15
WEB_PORT          = 5000
ESP32_CAM_URL     = ""  # فارغ = استخدم الويب كام المحلية (CAM_FRONT)
FACE_DETECT_N     = 5    # Run face recognition every N frames

# ── Flask ───────────────────────────────────────────────
app = Flask(__name__)
app.json_provider_class = ExtJSONProvider
app.json = ExtJSONProvider(app)
CORS(app)

# ── Global State ────────────────────────────────────────
frame_lock    = threading.Lock()
sensor_manager = None
start_time    = time.time()

state = {
    # Merged rear-camera MJPEG frame
    'rear_frame'   : None,
    # Front camera MJPEG frame
    'front_frame'  : None,
    # Camera availability flags
    'cam_status'   : {'rear_left': False, 'rear_right': False, 'front': False},
    # Detection results
    'detections'   : {
        'cam_left'     : [],
        'cam_right'    : [],
        'face_results' : [],
        'total_threats': 0,
        'last_update'  : 0,
    },
}

# ── Load YOLO ────────────────────────────────────────────
print("🔄 Loading YOLO model...")
try:
    yolo_model = YOLO(MODEL_PATH)
    yolo_model.overrides['imgsz'] = INFER_SIZE
    yolo_model.overrides['conf']  = CONF_THRESHOLD
    yolo_model.overrides['iou']   = 0.45    # NMS IOU threshold
    yolo_model.overrides['max_det'] = 20    # max detections per frame
    # Warm up the model with a dummy frame (removes first-frame latency)
    import numpy as _np
    _dummy = _np.zeros((INFER_SIZE, INFER_SIZE, 3), dtype=_np.uint8)
    yolo_model(_dummy, verbose=False)
    del _dummy, _np
    print(f"✅ YOLO model loaded | imgsz={INFER_SIZE} | conf={CONF_THRESHOLD}")
except Exception as e:
    print(f"❌ YOLO load failed: {e}")
    yolo_model = None

# ── Load Face Handler ──────────────────────────────────────
print("🔄 Loading face recognition handler...")
print(f"   known_faces dir: {os.path.abspath('known_faces')}")
try:
    face_handler = FaceHandler()
    if face_handler.known_count == 0:
        print("⚠️  No known faces loaded — check the diagnostics above.")
        print("   Make sure your photo has a clear, front-facing face.")
    else:
        print(f"✅ Face handler ready — mode={face_handler.mode} | known={face_handler.known_count}")
except Exception as e:
    print(f"❌ Face handler failed: {e}")
    face_handler = None

# ═══════════════════════════════════════════════════════
#  Camera Utilities
# ═══════════════════════════════════════════════════════

def try_open_camera(path, label):
    """Try to open a camera, return cap or None — never raises."""
    for backend in [cv2.CAP_V4L2, cv2.CAP_ANY]:
        try:
            cap = cv2.VideoCapture(path, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_W)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
                cap.set(cv2.CAP_PROP_FPS,          TARGET_FPS)
                print(f"✅ {label} opened on {path}")
                return cap
            cap.release()
        except Exception:
            pass
    # Try numeric index fallback (Windows / macOS)
    try:
        idx = int(path.replace('/dev/video', '').replace('video', ''))
        cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_W)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
            cap.set(cv2.CAP_PROP_FPS,          TARGET_FPS)
            print(f"✅ {label} opened via index {idx}")
            return cap
        cap.release()
    except Exception:
        pass
    print(f"⚠️  {label} not available — running in demo mode")
    return None


def safe_read(cap):
    """Read a frame safely, return None on failure."""
    if cap is None or not cap.isOpened():
        return None
    try:
        ret, frame = cap.read()
        return frame if ret else None
    except Exception:
        return None


def placeholder_frame(label, w=480, h=640, color=(20, 30, 48)):
    """Generate a branded 'no camera' placeholder frame."""
    frame = np.full((h, w, 3), color, dtype=np.uint8)
    # Grid lines
    for x in range(0, w, 60):
        cv2.line(frame, (x, 0), (x, h), (30, 50, 70), 1)
    for y in range(0, h, 60):
        cv2.line(frame, (0, y), (w, y), (30, 50, 70), 1)
    # Center crosshair
    cx, cy = w // 2, h // 2
    cv2.line(frame, (cx - 30, cy), (cx + 30, cy), (0, 200, 255), 1)
    cv2.line(frame, (cx, cy - 30), (cx, cy + 30), (0, 200, 255), 1)
    cv2.circle(frame, (cx, cy), 40, (0, 200, 255), 1)
    cv2.circle(frame, (cx, cy), 60, (0, 150, 200), 1)
    # Label
    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(frame, label,        (20, 40),  font, 0.7, (0, 200, 255), 2)
    cv2.putText(frame, "NO SIGNAL",  (cx-65,cy+80), font, 0.8, (0, 200, 255), 2)
    cv2.putText(frame, "STANDBY",    (cx-50,cy+110),font, 0.6, (100, 150, 200), 1)
    return frame


# ═══════════════════════════════════════════════════════
#  Detection Processing
# ═══════════════════════════════════════════════════════

def process_detections(frame, results, cam_label):
    """Draw YOLO boxes on frame and return detection list."""
    detections = []
    if not results or yolo_model is None:
        return detections

    h, w = frame.shape[:2]
    scale_x = w / INFER_SIZE
    scale_y = h / INFER_SIZE

    for result in results:
        classes = result.names
        for box, conf, cls in zip(result.boxes.xyxy,
                                   result.boxes.conf,
                                   result.boxes.cls):
            conf_val = float(conf)
            if conf_val < CONF_THRESHOLD:
                continue

            x1, y1, x2, y2 = box.cpu().numpy()
            x1 = int(x1 * scale_x); y1 = int(y1 * scale_y)
            x2 = int(x2 * scale_x); y2 = int(y2 * scale_y)

            # Color by threat level
            if conf_val >= 0.80:
                color = (0,   0, 255)   # Red
                level = "HIGH"
            elif conf_val >= 0.65:
                color = (0, 140, 255)   # Orange
                level = "MEDIUM"
            else:
                color = (0, 220, 220)   # Cyan
                level = "LOW"

            label = f"{classes[int(cls)]} {conf_val:.0%}"

            # Bounding box
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            # Corner accents (tactical look)
            clen = 12
            for px, py, dx, dy in [(x1,y1,1,1),(x2,y1,-1,1),(x1,y2,1,-1),(x2,y2,-1,-1)]:
                cv2.line(frame,(px,py),(px+dx*clen,py),color,3)
                cv2.line(frame,(px,py),(px,py+dy*clen),color,3)
            # Label background
            ts = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)[0]
            cv2.rectangle(frame, (x1, y1-ts[1]-8), (x1+ts[0]+4, y1), color, -1)
            cv2.putText(frame, label, (x1+2, y1-4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

            detections.append({
                'class'     : classes[int(cls)],
                'confidence': conf_val,
                'level'     : level,
                'bbox'      : [x1, y1, x2, y2],
                'camera'    : cam_label,
                'timestamp' : time.time(),
            })

    return detections

# ═══════════════════════════════════════════════════════
#  Rear Camera Thread (Weapon Detection)
# ═══════════════════════════════════════════════════════

def rear_camera_thread():
    """Continuously capture rear cameras, run YOLO, build merged frame."""
    cap_l = try_open_camera(CAM_REAR_LEFT,  "CAM-L (Rear Left)")
    cap_r = try_open_camera(CAM_REAR_RIGHT, "CAM-R (Rear Right)")

    with frame_lock:
        state['cam_status']['rear_left']  = cap_l is not None
        state['cam_status']['rear_right'] = cap_r is not None

    frame_counter = 0
    results_l, results_r = [], []

    while True:
        frame_counter += 1

        # Read frames (or placeholder)
        fl = safe_read(cap_l)
        fr = safe_read(cap_r)

        use_placeholder_l = fl is None
        use_placeholder_r = fr is None

        if use_placeholder_l:
            fl = placeholder_frame("CAM-L  REAR-LEFT",  FRAME_W, FRAME_H)
        if use_placeholder_r:
            fr = placeholder_frame("CAM-R  REAR-RIGHT", FRAME_W, FRAME_H)

        # Rotate physical cameras if needed
        if not use_placeholder_l:
            fl = cv2.rotate(fl, cv2.ROTATE_90_COUNTERCLOCKWISE)
        if not use_placeholder_r:
            fr = cv2.rotate(fr, cv2.ROTATE_90_CLOCKWISE)

        # YOLO inference — both cameras in one batched call (faster than alternating)
        if yolo_model and frame_counter % DETECT_EVERY_N == 0:
            batch = []
            batch_map = []   # track which slot → which camera

            if not use_placeholder_l:
                batch.append(cv2.resize(fl, (INFER_SIZE, INFER_SIZE)))
                batch_map.append('l')
            if not use_placeholder_r:
                batch.append(cv2.resize(fr, (INFER_SIZE, INFER_SIZE)))
                batch_map.append('r')

            if batch:
                # Single model call with a list → batch inference
                batch_results = yolo_model(batch, verbose=False)
                for res, cam_id in zip(batch_results, batch_map):
                    if cam_id == 'l':
                        results_l = [res]
                    else:
                        results_r = [res]

        # Draw detections
        det_l = process_detections(fl, results_l if not use_placeholder_l else [], "CAM-L")
        det_r = process_detections(fr, results_r if not use_placeholder_r else [], "CAM-R")

        # ── Merge side-by-side ───────────────────────────────
        h_l, w_l = fl.shape[:2]
        h_r, w_r = fr.shape[:2]
        if h_l != h_r:
            th = min(h_l, h_r)
            fl = cv2.resize(fl, (int(w_l * th / h_l), th))
            fr = cv2.resize(fr, (int(w_r * th / h_r), th))

        # Camera labels (tactical style)
        for frm, lbl, clr in [(fl, "◈ CAM-L  REAR-LEFT",  (0,220,255)),
                               (fr, "◈ CAM-R  REAR-RIGHT", (0,220,255))]:
            cv2.putText(frm, lbl, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, clr, 2)

        # Separator
        merged = np.hstack((fl, fr))
        mh, mw = merged.shape[:2]
        sep_x = mw // 2
        cv2.line(merged, (sep_x, 0), (sep_x, mh), (0, 220, 255), 2)

        # Timestamp + threat count overlay
        ts   = time.strftime("%H:%M:%S")
        date = time.strftime("%Y-%m-%d")
        tot  = len(det_l) + len(det_r)
        cv2.rectangle(merged, (0, mh-50), (mw, mh), (10,18,32), -1)
        cv2.putText(merged, f"⏱ {date}  {ts}",
                    (12, mh-28), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (150,180,220), 1)
        threat_color = (0,0,255) if tot > 0 else (0,220,120)
        cv2.putText(merged, f"THREATS: {tot}",
                    (mw-180, mh-28), cv2.FONT_HERSHEY_SIMPLEX, 0.55, threat_color, 2)

        with frame_lock:
            state['rear_frame'] = merged.copy()
            state['detections']['cam_left']      = det_l
            state['detections']['cam_right']     = det_r
            state['detections']['total_threats'] = tot
            state['detections']['last_update']   = time.time()

        time.sleep(1 / TARGET_FPS)


# ═══════════════════════════════════════════════════════
#  Front Camera Thread (ESP32-S3 IP Cam + Face Recognition)
# ═══════════════════════════════════════════════════════

def _try_open_esp32(url):
    """Try to open ESP32 MJPEG stream via OpenCV. Returns cap or None."""
    if not url:
        return None
    try:
        cap = cv2.VideoCapture(url)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            print(f"✅ ESP32 IP camera connected: {url}")
            return cap
        cap.release()
    except Exception as e:
        print(f"⚠️  ESP32 connection failed: {e}")
    return None


def _find_front_camera():
    """
    Auto-detect USB webcam for face recognition.
    Skips video indices already used by rear cameras.
    Returns (cap, index) or (None, -1).
    """
    # Collect indices used by rear cameras
    used_indices = set()
    for path in [CAM_REAR_LEFT, CAM_REAR_RIGHT]:
        try:
            idx = int(str(path).replace('/dev/video', ''))
            used_indices.add(idx)
        except (ValueError, AttributeError):
            pass

    print(f"🔍 Scanning for front camera (skipping indices {used_indices})...")

    for idx in range(10):
        if idx in used_indices:
            continue
        try:
            cap = cv2.VideoCapture(idx)
            if cap.isOpened():
                ret, frame = cap.read()
                if ret and frame is not None:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_W)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
                    cap.set(cv2.CAP_PROP_FPS,          TARGET_FPS)
                    print(f"✅ Front camera (USB webcam) found at index {idx}")
                    return cap, idx
                cap.release()
        except Exception:
            pass

    print("⚠️  No USB webcam found — front camera in standby")
    return None, -1


def front_camera_thread():
    """
    Capture front camera with face recognition.
    Priority: ESP32 IP cam → USB webcam (auto-scan) → CAM_FRONT path → placeholder.
    """
    # ── 1. Try ESP32 IP camera ───────────────────────────
    cap_f = _try_open_esp32(ESP32_CAM_URL)
    esp32_mode = cap_f is not None

    # ── 2. Auto-scan for USB webcam ──────────────────────
    if not esp32_mode:
        cap_f, found_idx = _find_front_camera()
        if cap_f is None:
            # 3. Last resort: try the configured CAM_FRONT path
            cap_f = try_open_camera(CAM_FRONT, "CAM-F (Front/Face)")

    with frame_lock:
        state['cam_status']['front'] = cap_f is not None

    frame_counter  = 0
    face_results   = []
    fail_count     = 0        # Consecutive read failures
    next_reconnect = 0.0      # Timestamp for next ESP32 reconnect

    while True:
        frame_counter += 1
        frame = safe_read(cap_f)

        # ── Handle read failures / reconnect ──────────────
        if frame is None:
            fail_count += 1
            # After 30 consecutive failures, try reconnecting to ESP32
            if fail_count > 30 and ESP32_CAM_URL and time.time() >= next_reconnect:
                print("⚠️  Front camera lost — attempting ESP32 reconnect...")
                if cap_f is not None:
                    try: cap_f.release()
                    except: pass
                cap_f = _try_open_esp32(ESP32_CAM_URL)
                if cap_f:
                    esp32_mode = True
                    fail_count = 0
                    with frame_lock:
                        state['cam_status']['front'] = True
                else:
                    # Try local camera
                    cap_f = try_open_camera(CAM_FRONT, "CAM-F (Front/Face)")
                    esp32_mode = False
                next_reconnect = time.time() + 10.0

            frame = placeholder_frame("CAM-F  FACE RECOG", FRAME_W, FRAME_H, (15, 20, 40))
        else:
            fail_count = 0

        # ── Face Recognition — non-blocking ──────────────
        # push_frame() fires the frame to the background worker thread
        # and returns immediately — never blocks the MJPEG loop.
        # The worker runs independently and caches results.
        if face_handler and frame_counter % FACE_DETECT_N == 0:
            face_handler.push_frame(frame)

        # ── Draw cached results (never blocks) ────────────
        annotated = frame.copy()
        if face_handler:
            annotated = face_handler.draw_results(annotated)
            face_results = face_handler.get_results()  # for API + overlay counters

        # ── Tactical overlay ──────────────────────────────
        h, w = annotated.shape[:2]
        font = cv2.FONT_HERSHEY_SIMPLEX

        cv2.putText(annotated, "◈ CAM-F  FACE RECOGNITION",
                    (10, 28), font, 0.55, (0, 220, 255), 2)

        # Source badge
        src_label = "ESP32-S3 AI CAM" if esp32_mode else "LOCAL CAM"
        src_color = (0, 200, 100) if esp32_mode else (0, 140, 255)
        cv2.putText(annotated, src_label, (10, h - 12), font, 0.4, src_color, 1)

        # Face summary (top-right)
        n_total   = len(face_results)
        n_known   = sum(1 for f in face_results if f['status'] == 'IDENTIFIED')
        n_unknown = n_total - n_known
        if n_unknown > 0:
            fc = (0, 60, 255)
        elif n_known > 0:
            fc = (0, 255, 80)
        else:
            fc = (0, 220, 255)

        summary = f"FACES: {n_total}  ID: {n_known}  UNK: {n_unknown}"
        cv2.putText(annotated, summary, (w - 260, 28), font, 0.45, fc, 1)

        # Scanning animation when no faces detected
        if n_total == 0:
            cx, cy   = w // 2, h // 2
            bw, bh   = 200, 240
            bx1, by1 = cx - bw // 2, cy - bh // 2
            bx2, by2 = cx + bw // 2, cy + bh // 2
            scan_y   = by1 + int((time.time() * 60) % bh)
            cv2.rectangle(annotated, (bx1, by1), (bx2, by2), (0, 220, 255), 1)
            cv2.line(annotated, (bx1, scan_y), (bx2, scan_y), (0, 255, 120), 1)
            cv2.putText(annotated, "SCANNING...", (bx1, by2 + 20),
                        font, 0.45, (0, 220, 255), 1)

        with frame_lock:
            state['front_frame'] = annotated.copy()
            state['detections']['face_results'] = [
                {k: v for k, v in f.items() if k != 'timestamp'}
                for f in face_results
            ]

        time.sleep(1 / TARGET_FPS)

# ═══════════════════════════════════════════════════════
#  MJPEG Generators
# ═══════════════════════════════════════════════════════

def _jpeg_stream(frame_key):
    while True:
        with frame_lock:
            f = state.get(frame_key)
        if f is None:
            time.sleep(0.05)
            continue
        ret, buf = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if ret:
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'
                   + buf.tobytes() + b'\r\n')
        time.sleep(0.033)

# ═══════════════════════════════════════════════════════
#  System Temperature
# ═══════════════════════════════════════════════════════

def get_cpu_temperature():
    try:
        temps = psutil.sensors_temperatures()
        for key in ('coretemp', 'cpu_thermal', 'k10temp'):
            if key in temps and temps[key]:
                return round(temps[key][0].current, 1)
    except Exception:
        pass
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as f:
            return round(float(f.read()) / 1000, 1)
    except Exception:
        pass
    return 0.0

# ═══════════════════════════════════════════════════════
#  Flask Routes
# ═══════════════════════════════════════════════════════

@app.route('/')
def index():
    return render_template('dashboard.html')

# --- Video Streams ---
@app.route('/video_feed/rear')
def video_feed_rear():
    return Response(_jpeg_stream('rear_frame'),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/video_feed/front')
def video_feed_front():
    return Response(_jpeg_stream('front_frame'),
                    mimetype='multipart/x-mixed-replace; boundary=frame')

# --- API: Detections ---
@app.route('/api/detections')
def api_detections():
    with frame_lock:
        return jsonify(state['detections'])

# --- API: Sensors ---
@app.route('/api/sensors')
def api_sensors():
    if sensor_manager:
        return jsonify(sensor_manager.get_all_sensor_data())
    return jsonify({'error': 'Sensor manager not initialized'})

# --- API: Add/Register a new sensor module ---
@app.route('/api/sensors/add', methods=['POST'])
def api_add_sensor():
    """
    Register a new sensor module at runtime.
    Body JSON:
    {
        "id"          : 9,
        "name"        : "UV Sensor",
        "type"        : "uv",
        "unit"        : "mW/cm²",
        "icon"        : "☀️",
        "alert_min"   : 0,
        "alert_max"   : 10,
        "description" : "Measures UV radiation level"
    }
    """
    data = request.get_json(silent=True)
    if not data:
        return jsonify({'success': False, 'error': 'No JSON body'}), 400

    required = ['id', 'name', 'type', 'unit']
    missing  = [k for k in required if k not in data]
    if missing:
        return jsonify({'success': False,
                        'error': f'Missing fields: {missing}'}), 400

    sensor_id = int(data['id'])
    if sensor_manager:
        ok, msg = sensor_manager.register_module(
            sensor_id   = sensor_id,
            name        = data['name'],
            stype       = data['type'],
            unit        = data['unit'],
            icon        = data.get('icon', '🔌'),
            alert_min   = data.get('alert_min'),
            alert_max   = data.get('alert_max'),
            description = data.get('description', ''),
        )
        return jsonify({'success': ok, 'message': msg})
    return jsonify({'success': False, 'error': 'Sensor manager offline'}), 503

# --- API: Remove a sensor module ---
@app.route('/api/sensors/remove/<int:sensor_id>', methods=['DELETE'])
def api_remove_sensor(sensor_id):
    if sensor_manager:
        ok, msg = sensor_manager.remove_module(sensor_id)
        return jsonify({'success': ok, 'message': msg})
    return jsonify({'success': False, 'error': 'Sensor manager offline'}), 503

# --- API: List auto-detected sensors ---
@app.route('/api/sensors/detected')
def api_sensors_detected():
    if sensor_manager:
        return jsonify({
            'detected': sensor_manager.list_detected_sensors(),
            'total'   : len(sensor_manager.get_all_sensor_data()),
        })
    return jsonify({'detected': [], 'total': 0})

# --- API: System Status ---
@app.route('/api/system_status')
def api_system_status():
    with frame_lock:
        cam_st = dict(state['cam_status'])
    return jsonify({
        'cpu_percent'   : psutil.cpu_percent(interval=None),
        'memory_percent': psutil.virtual_memory().percent,
        'temperature'   : get_cpu_temperature(),
        'uptime'        : round(time.time() - start_time),
        'camera_status' : cam_st,
        'yolo_ready'    : yolo_model is not None,
    })

# --- API: Face Results ---
@app.route('/api/faces')
def api_faces():
    """Return latest face detection results and handler info."""
    with frame_lock:
        results = list(state['detections']['face_results'])
    return jsonify({
        'results'     : results,
        'total'       : len(results),
        'identified'  : sum(1 for f in results if f.get('status') == 'IDENTIFIED'),
        'unknown'     : sum(1 for f in results if f.get('status') == 'UNKNOWN'),
        'mode'        : face_handler.mode        if face_handler else 'unavailable',
        'known_count' : face_handler.known_count if face_handler else 0,
        'known_names' : face_handler.list_known() if face_handler else [],
    })


# --- API: List known faces ---
@app.route('/api/faces/list')
def api_face_list():
    """List all registered face names."""
    if not face_handler:
        return jsonify({'success': False, 'error': 'Face handler unavailable'}), 503
    return jsonify({
        'names': face_handler.list_known(),
        'count': face_handler.known_count,
        'mode' : face_handler.mode,
    })


# --- API: Register a new face from current front frame ---
@app.route('/api/faces/register', methods=['POST'])
def api_face_register():
    """
    Register a new person from the current front camera frame.
    Body JSON: {"name": "John Doe"}
    Returns: {"success": bool, "message": str}
    """
    if not face_handler:
        return jsonify({'success': False, 'error': 'Face handler unavailable'}), 503

    data = request.get_json(silent=True)
    if not data or not data.get('name', '').strip():
        return jsonify({'success': False, 'error': 'Missing "name" field'}), 400

    name = data['name'].strip()

    with frame_lock:
        frame = state.get('front_frame')

    if frame is None:
        return jsonify({'success': False, 'error': 'No frame available yet'}), 503

    ok = face_handler.save_face(name, frame)
    if ok:
        return jsonify({'success': True,
                        'message': f'Face registered: {name}',
                        'known_count': face_handler.known_count})
    return jsonify({'success': False, 'error': 'No face detected in current frame'}), 400


# --- API: Reload known faces from disk ---
@app.route('/api/faces/reload', methods=['POST'])
def api_face_reload():
    """Force reload of all known faces from the known_faces/ directory."""
    if not face_handler:
        return jsonify({'success': False, 'error': 'Face handler unavailable'}), 503
    count = face_handler.reload_known_faces()
    return jsonify({'success': True, 'known_count': count,
                    'names': face_handler.list_known()})


# ═══════════════════════════════════════════════════════
#  Entry Point
# ═══════════════════════════════════════════════════════

if __name__ == '__main__':
    start_time = time.time()

    # Sensor manager
    print("🔄 Starting sensor manager...")
    sensor_manager = SensorManager()
    sensor_manager.start()

    # Camera threads
    print("🔄 Starting camera threads...")
    threading.Thread(target=rear_camera_thread,  daemon=True, name="RearCams").start()
    threading.Thread(target=front_camera_thread, daemon=True, name="FrontCam").start()

    time.sleep(1.5)

    face_mode = face_handler.mode if face_handler else 'unavailable'
    face_known = face_handler.known_count if face_handler else 0

    print(f"\n{'='*60}")
    print(f"  🚀  WDraspi v2  —  Smart Tactical Vest System")
    print(f"{'='*60}")
    print(f"  Dashboard   ➜  http://0.0.0.0:{WEB_PORT}")
    print(f"  Rear feed   ➜  /video_feed/rear")
    print(f"  Front feed  ➜  /video_feed/front")
    print(f"  ESP32 cam   ➜  {ESP32_CAM_URL}")
    print(f"  Face mode   ➜  {face_mode}  ({face_known} known faces)")
    print(f"{'='*60}")
    print(f"  Face API:")
    print(f"    GET  /api/faces             — current detections")
    print(f"    GET  /api/faces/list        — known person list")
    print(f"    POST /api/faces/register    — register new face")
    print(f"    POST /api/faces/reload      — reload from disk")
    print(f"{'='*60}\n")

    app.run(host='0.0.0.0', port=WEB_PORT, debug=False, threaded=True)
