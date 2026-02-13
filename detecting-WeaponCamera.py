import cv2
import numpy as np
from ultralytics import YOLO
import time

# ───────────────────────────────
# Configuration
# ───────────────────────────────
MODEL_PATH = './Normal_Compressed/weights/best.pt'  # your trained model
CAMERAS = ["/dev/video0", "/dev/video2"]
DETECT_EVERY_N_FRAMES = 5       # run YOLO once every N frames
INFER_SIZE = 320                 # smaller = faster, 320 recommended

# ───────────────────────────────
# Initialize YOLO
# ───────────────────────────────
yolo_model = YOLO(MODEL_PATH)
yolo_model.overrides['imgsz'] = INFER_SIZE

# ───────────────────────────────
# Initialize Cameras
# ───────────────────────────────
caps = []
for path in CAMERAS:
    cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
    if not cap.isOpened():
        print(f"❌ Cannot open {path}")
        exit(1)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 15)
    caps.append(cap)

print("✅ Cameras initialized:", CAMERAS)

# ───────────────────────────────
# Main loop
# ───────────────────────────────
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
        print("⚠️ No frames from cameras — exiting.")
        break

    frame_counter += 1

    # alternate which camera runs YOLO
    cam_to_infer = frame_counter % 2

    for i, frame in enumerate(frames):
        if frame is None:
            continue

        # run YOLO only every Nth frame
        if frame_counter % DETECT_EVERY_N_FRAMES == 0 and i == cam_to_infer:
            small = cv2.resize(frame, (INFER_SIZE, INFER_SIZE))
            results = yolo_model(small, verbose=False)
            if i == 0:
                results_cam1 = results
            else:
                results_cam2 = results

        # pick last results for drawing
        active_results = results_cam1 if i == 0 else results_cam2

        # draw boxes if we have them
        if active_results:
            scale_x = frame.shape[1] / INFER_SIZE
            scale_y = frame.shape[0] / INFER_SIZE
            for result in active_results:
                classes = result.names
                for box, conf, cls in zip(result.boxes.xyxy, result.boxes.conf, result.boxes.cls):
                    if conf >= 0.5:
                        x1, y1, x2, y2 = box
                        x1 = int(x1 * scale_x)
                        y1 = int(y1 * scale_y)
                        x2 = int(x2 * scale_x)
                        y2 = int(y2 * scale_y)
                        color = (0, 255, 0)
                        label = f"{classes[int(cls)]} {conf:.2f}"
                        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                        cv2.putText(frame, label, (x1, y1 - 10),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)

        # show each camera
        cv2.imshow(f'Camera {i+1}: {CAMERAS[i]}', frame)

    # handle keys
    key = cv2.waitKey(1) & 0xFF
    if key == ord('q'):
        break

# ───────────────────────────────
# Cleanup
# ───────────────────────────────
for cap in caps:
    cap.release()
cv2.destroyAllWindows()
print("✅ Finished cleanly.")
