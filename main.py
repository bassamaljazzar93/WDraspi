import cv2
import numpy as np
from ultralytics import YOLO
from flask import Flask, render_template, Response, jsonify
from flask_cors import CORS
import threading
import time
import json
from sensor_handler import SensorManager

# ───────────────────────────────
# Configuration
# ───────────────────────────────
MODEL_PATH = './Normal_Compressed/weights/best.pt'
CAMERAS = ["/dev/video0", "/dev/video2"]
DETECT_EVERY_N_FRAMES = 5
INFER_SIZE = 320
WEB_PORT = 5000

# ───────────────────────────────
# Initialize Flask App
# ───────────────────────────────
app = Flask(__name__)
CORS(app)

# ───────────────────────────────
# Global Variables
# ───────────────────────────────
merged_frame = None
frame_lock = threading.Lock()
detection_data = {
    'cam1_detections': [],
    'cam2_detections': [],
    'total_threats': 0,
    'last_update': time.time()
}
sensor_manager = None

# ───────────────────────────────
# Initialize YOLO
# ───────────────────────────────
print("🔄 Loading YOLO model...")
yolo_model = YOLO(MODEL_PATH)
yolo_model.overrides['imgsz'] = INFER_SIZE
print("✅ YOLO model loaded")

# ───────────────────────────────
# Initialize Cameras
# ───────────────────────────────
def init_cameras():
    caps = []
    for path in CAMERAS:
        cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
        if not cap.isOpened():
            print(f"❌ Cannot open {path}")
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 480)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 640)
        cap.set(cv2.CAP_PROP_FPS, 15)
        caps.append(cap)
    print("✅ Cameras initialized:", CAMERAS)
    return caps

# ───────────────────────────────
# Merge Two Frames Side by Side
# ───────────────────────────────
def merge_frames(frame1, frame2):
    """Merge two camera frames side by side"""
    if frame1 is None and frame2 is None:
        return None
    
    # Handle case where one frame is None
    if frame1 is None:
        frame1 = np.zeros_like(frame2)
    if frame2 is None:
        frame2 = np.zeros_like(frame1)
    
    # Ensure both frames have the same height
    h1, w1 = frame1.shape[:2]
    h2, w2 = frame2.shape[:2]
    
    if h1 != h2:
        # Resize to match heights
        target_height = min(h1, h2)
        frame1 = cv2.resize(frame1, (int(w1 * target_height / h1), target_height))
        frame2 = cv2.resize(frame2, (int(w2 * target_height / h2), target_height))
    
    # Add camera labels
    cv2.putText(frame1, "CAMERA 1", (10, 30), 
                cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    cv2.putText(frame2, "CAMERA 2", (10, 30), 
                cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    
    # Merge horizontally
    merged = np.hstack((frame1, frame2))
    
    # Add separator line
    h, w = merged.shape[:2]
    cv2.line(merged, (w // 2, 0), (w // 2, h), (0, 255, 255), 2)
    
    return merged

# ───────────────────────────────
# Process Detections
# ───────────────────────────────
def process_detections(frame, results, camera_idx):
    """Process YOLO results and draw on frame"""
    detections = []
    
    if not results:
        return detections
    
    scale_x = frame.shape[1] / INFER_SIZE
    scale_y = frame.shape[0] / INFER_SIZE
    
    for result in results:
        classes = result.names
        for box, conf, cls in zip(result.boxes.xyxy, result.boxes.conf, result.boxes.cls):
            if conf >= 0.5:
                x1, y1, x2, y2 = box.cpu().numpy()
                x1 = int(x1 * scale_x)
                y1 = int(y1 * scale_y)
                x2 = int(x2 * scale_x)
                y2 = int(y2 * scale_y)
                
                # Determine color based on confidence
                if conf >= 0.8:
                    color = (0, 0, 255)  # Red - High threat
                elif conf >= 0.65:
                    color = (0, 165, 255)  # Orange - Medium threat
                else:
                    color = (0, 255, 255)  # Yellow - Low threat
                
                label = f"{classes[int(cls)]} {conf:.2f}"
                
                # Draw rectangle and label
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                
                # Background for text
                text_size = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)[0]
                cv2.rectangle(frame, (x1, y1 - text_size[1] - 10), 
                             (x1 + text_size[0], y1), color, -1)
                
                cv2.putText(frame, label, (x1, y1 - 5),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
                
                # Store detection info
                detections.append({
                    'class': classes[int(cls)],
                    'confidence': float(conf),
                    'bbox': [int(x1), int(y1), int(x2), int(y2)],
                    'camera': camera_idx + 1
                })
    
    return detections

# ───────────────────────────────
# Camera Processing Thread
# ───────────────────────────────
def camera_thread():
    global merged_frame, detection_data
    
    caps = init_cameras()
    if caps is None:
        print("❌ Failed to initialize cameras")
        return
    
    frame_counter = 0
    results_cam1 = []
    results_cam2 = []
    
    while True:
        frames = []
        for cap in caps:
            ret, frame = cap.read()
            if not ret:
                frames.append(None)
            else:
                frames.append(frame)
        
        if all(f is None for f in frames):
            print("⚠️ No frames from cameras")
            time.sleep(0.1)
            continue
        
        frame_counter += 1
        cam_to_infer = frame_counter % 2
        
        cam1_detections = []
        cam2_detections = []
        frames[1] = cv2.rotate(frames[1], cv2.ROTATE_90_CLOCKWISE)
        frames[0] = cv2.rotate(frames[0], cv2.ROTATE_90_COUNTERCLOCKWISE)
        for i, frame in enumerate(frames):
            # print(i,frames[i],"frame data")
            #frames[1] = cv2.rotate(frames[1], cv2.ROTATE_90_COUNTERCLOCKWISE)
            #frames[0] = cv2.rotate(frames[0], cv2.ROTATE_90_CLOCKWISE)
            if frame is None:
                continue
            
            # Run YOLO every Nth frame
            if frame_counter % DETECT_EVERY_N_FRAMES == 0 and i == cam_to_infer:
                small = cv2.resize(frame, (INFER_SIZE, INFER_SIZE))
                results = yolo_model(small, verbose=False)
                if i == 0:
                    results_cam1 = results
                else:
                    results_cam2 = results
            
            # Process and draw detections
            active_results = results_cam1 if i == 0 else results_cam2
            detections = process_detections(frame, active_results, i)
            
            if i == 0:
                cam1_detections = detections
            else:
                cam2_detections = detections
        
        # Merge frames
        if frames[0] is not None or frames[1] is not None:
            merged = merge_frames(frames[0], frames[1])
            
            # Add timestamp and stats
            timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
            total_threats = len(cam1_detections) + len(cam2_detections)
            
            cv2.putText(merged, f"Time: {timestamp}", (10, merged.shape[0] - 40),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            cv2.putText(merged, f"Threats Detected: {total_threats}", (10, merged.shape[0] - 10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255) if total_threats > 0 else (0, 255, 0), 2)
            
            with frame_lock:
                merged_frame = merged.copy()
                detection_data = {
                    'cam1_detections': cam1_detections,
                    'cam2_detections': cam2_detections,
                    'total_threats': total_threats,
                    'last_update': time.time()
                }
    
    # Cleanup
    for cap in caps:
        cap.release()

# ───────────────────────────────
# Flask Routes
# ───────────────────────────────
@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('dashboard.html')

@app.route('/video_feed')
def video_feed():
    """Video streaming route"""
    def generate():
        while True:
            with frame_lock:
                if merged_frame is None:
                    continue
                
                # Encode frame as JPEG
                ret, buffer = cv2.imencode('.jpg', merged_frame, 
                                          [cv2.IMWRITE_JPEG_QUALITY, 85])
                frame_bytes = buffer.tobytes()
            
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
            
            time.sleep(0.033)  # ~30 FPS
    
    return Response(generate(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/detections')
def get_detections():
    """API endpoint for detection data"""
    with frame_lock:
        return jsonify(detection_data)

@app.route('/api/sensors')
def get_sensors():
    """API endpoint for sensor data"""
    if sensor_manager:
        return jsonify(sensor_manager.get_all_sensor_data())
    return jsonify({'error': 'Sensor manager not initialized'})

@app.route('/api/system_status')
def get_system_status():
    """API endpoint for system status"""
    import psutil
    
    return jsonify({
        'cpu_percent': psutil.cpu_percent(),
        'memory_percent': psutil.virtual_memory().percent,
        'temperature': get_cpu_temperature(),
        'uptime': time.time() - start_time
    })

def get_cpu_temperature():
    """Get Raspberry Pi CPU temperature"""
    try:
        with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
            temp = float(f.read()) / 1000.0
            return round(temp, 1)
    except:
        return 0

# ───────────────────────────────
# Main Entry Point
# ───────────────────────────────
if __name__ == '__main__':
    start_time = time.time()
    
    # Initialize sensor manager
    print("🔄 Initializing sensor manager...")
    sensor_manager = SensorManager()
    sensor_manager.start()
    
    # Start camera thread
    print("🔄 Starting camera thread...")
    camera_thread_obj = threading.Thread(target=camera_thread, daemon=True)
    camera_thread_obj.start()
    
    # Give cameras time to initialize
    time.sleep(2)
    
    # Start Flask server
    print(f"🚀 Starting web server on http://0.0.0.0:{WEB_PORT}")
    print(f"📱 Access dashboard at: http://<raspberry-pi-ip>:{WEB_PORT}")
    app.run(host='0.0.0.0', port=WEB_PORT, debug=False, threaded=True)
