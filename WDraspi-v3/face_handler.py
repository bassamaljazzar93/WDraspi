"""
WDraspi v2 — Face Recognition Handler (v2 — Non-blocking)
══════════════════════════════════════════════════════════

Architecture:
  ┌─────────────────┐    push_frame()    ┌──────────────────────┐
  │  Camera Thread  │ ─────────────────► │  FaceWorker Thread   │
  │  (MJPEG stream) │                    │  (recognition loop)  │
  └─────────────────┘ ◄───────────────── └──────────────────────┘
        │ latest_results (read-only,          │ runs detect + compare
        │  never blocks camera)               │ completely independent
        ▼                                     ▼
   Overlay drawn on                   results stored in
   each MJPEG frame                   thread-safe cache

Libraries (in order of preference):
  1. face_recognition (dlib) — recognition + identification
  2. OpenCV Haar cascade     — detection only, no identification

Known faces setup:
  known_faces/<Name>.jpg  →  displayed as "Name"
  known_faces/John_Doe.jpg → "John Doe"
"""

import cv2
import numpy as np
import os
import time
import logging
import threading
import queue

logger = logging.getLogger(__name__)

# ── Optional: face_recognition (dlib) ────────────────────────────────────────
try:
    import face_recognition as _fr
    _FR_AVAILABLE = True
    logger.info("✅ face_recognition (dlib) available")
    print("✅ face_recognition (dlib): available — identification enabled")
except ImportError:
    _fr = None
    _FR_AVAILABLE = False
    logger.warning("⚠️  face_recognition not installed — using OpenCV detection-only fallback")
    print("⚠️  face_recognition not installed — detection only (no identification)")
    print("    To enable identification: pip install face-recognition")


# ─────────────────────────────────────────────────────────────────────────────
#  FaceHandler  — Main class (camera thread only talks to this)
# ─────────────────────────────────────────────────────────────────────────────
class FaceHandler:
    """
    Non-blocking face detection + recognition.

    Camera thread calls:
        handler.push_frame(frame)       — fire and forget (never blocks)
        annotated = handler.draw_results(frame)  — reads cached results, no wait

    Background worker thread does all the heavy processing.
    """

    # ── Tuning ────────────────────────────────────────────────────────────────
    TOLERANCE      = 0.60    # face_distance threshold  (lower = stricter, 0.4-0.65)
    SCALE          = 0.5     # Downscale factor for detection speed
    MIN_FACE_PX    = 40      # Minimum face width/height in pixels (on scaled image)
    RESULT_TTL     = 3.0     # Seconds to keep results before clearing (person left frame)
    QUEUE_MAXSIZE  = 2       # Drop old frames if worker is busy (keeps latency low)

    # Status → BGR colour
    _COLORS = {
        'IDENTIFIED': (0,  230,  80),   # Green
        'UNKNOWN'   : (30,  50, 230),   # Red
        'DETECTED'  : (0,  220, 255),   # Cyan  (opencv fallback)
    }

    def __init__(self, known_faces_dir: str = 'known_faces'):
        self.known_faces_dir = known_faces_dir
        self._known_encodings: list = []
        self._known_names: list     = []
        self._lock = threading.Lock()

        os.makedirs(self.known_faces_dir, exist_ok=True)

        # OpenCV Haar cascade (always loaded as fallback)
        cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        self._cascade = cv2.CascadeClassifier(cascade_path)

        # Thread-safe results cache
        self._results: list      = []
        self._results_ts: float  = 0.0
        self._results_lock       = threading.Lock()

        # Frame queue → worker thread
        self._frame_q = queue.Queue(maxsize=self.QUEUE_MAXSIZE)

        # Load known faces
        if _FR_AVAILABLE:
            loaded = self._load_known_faces()
            print(f"  👤 Known faces loaded: {loaded}")
        else:
            print("  ℹ️  Skipping known faces load (face_recognition not available)")

        # Start background worker
        self._running = True
        self._worker_thread = threading.Thread(
            target=self._worker_loop,
            daemon=True,
            name="FaceRecognition"
        )
        self._worker_thread.start()
        print(f"  ✅ FaceHandler ready | mode={self.mode} | known={self.known_count}")

    # ── Known Faces I/O ───────────────────────────────────────────────────────

    def _load_known_faces(self) -> int:
        """Load + encode all images from known_faces/. Returns loaded count."""
        if not _FR_AVAILABLE:
            return 0

        new_encs  = []
        new_names = []
        skipped   = []

        for fn in sorted(os.listdir(self.known_faces_dir)):
            if not fn.lower().endswith(('.jpg', '.jpeg', '.png')):
                continue
            name = os.path.splitext(fn)[0].replace('_', ' ')
            path = os.path.join(self.known_faces_dir, fn)
            try:
                img = _fr.load_image_file(path)

                # Try detection with different parameters if default fails
                encs = _fr.face_encodings(img, num_jitters=2)
                if not encs:
                    # Retry on larger version of image
                    h, w = img.shape[:2]
                    big  = cv2.resize(img, (w * 2, h * 2))
                    encs = _fr.face_encodings(big, num_jitters=2)

                if encs:
                    new_encs.append(encs[0])
                    new_names.append(name)
                    print(f"    ✅ Loaded: {name} ({fn})")
                else:
                    skipped.append(fn)
                    print(f"    ⚠️  No face detected in '{fn}' — SKIPPED")
                    print(f"       Tip: Use a clear, front-facing, well-lit photo")
            except Exception as e:
                skipped.append(fn)
                print(f"    ❌ Error loading '{fn}': {e}")

        if skipped:
            print(f"  ⚠️  {len(skipped)} image(s) skipped: {skipped}")

        with self._lock:
            self._known_encodings = new_encs
            self._known_names     = new_names

        return len(new_names)

    def reload_known_faces(self) -> int:
        """Reload known faces from disk. Returns new count."""
        count = self._load_known_faces()
        logger.info(f"Reloaded — {count} known faces")
        return count

    def save_face(self, name: str, frame: np.ndarray) -> tuple:
        """
        Detect a face in frame and save it to known_faces/.
        Returns (success: bool, message: str).
        """
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        if _FR_AVAILABLE:
            locs = _fr.face_locations(rgb, model='hog')
            if not locs:
                return False, "No face detected in frame — please centre your face"
            top, right, bottom, left = locs[0]
            face_crop = frame[top:bottom, left:right]
        else:
            gray  = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self._cascade.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5,
                minSize=(self.MIN_FACE_PX, self.MIN_FACE_PX)
            )
            if len(faces) == 0:
                return False, "No face detected in frame"
            x, y, w, h = faces[0]
            face_crop   = frame[y:y+h, x:x+w]

        safe = name.strip().replace(' ', '_')
        path = os.path.join(self.known_faces_dir, f"{safe}.jpg")
        if cv2.imwrite(path, face_crop):
            self._load_known_faces()
            return True, f"Saved and registered: {name}"
        return False, "Failed to write image to disk"

    def list_known(self) -> list:
        with self._lock:
            return list(self._known_names)

    # ── Non-blocking Interface for Camera Thread ──────────────────────────────

    def push_frame(self, frame: np.ndarray) -> None:
        """
        Send a frame to the recognition worker.
        Non-blocking: if worker is busy, old queued frame is dropped.
        Camera thread never waits.
        """
        if frame is None:
            return
        try:
            # Discard old frame if queue is full (keep latency low)
            if self._frame_q.full():
                try:
                    self._frame_q.get_nowait()
                except queue.Empty:
                    pass
            self._frame_q.put_nowait(frame.copy())
        except queue.Full:
            pass  # silently drop

    def get_results(self) -> list:
        """
        Return latest recognition results (cached from worker thread).
        Never blocks. Returns [] if results are stale (person left frame).
        """
        with self._results_lock:
            # Clear results if TTL expired (nobody in frame for a while)
            if self._results and (time.time() - self._results_ts) > self.RESULT_TTL:
                self._results = []
            return list(self._results)

    def draw_results(self, frame: np.ndarray) -> np.ndarray:
        """Draw cached face results on frame. Never blocks."""
        results = self.get_results()
        if not results:
            return frame
        return _draw_face_overlay(frame, results, self._COLORS)

    # ── Background Worker ─────────────────────────────────────────────────────

    def _worker_loop(self):
        """
        Runs in its own daemon thread.
        Pulls frames from queue, runs detection, stores results.
        Completely independent from camera / MJPEG threads.
        """
        logger.info("FaceWorker thread started")
        while self._running:
            try:
                frame = self._frame_q.get(timeout=1.0)
            except queue.Empty:
                continue

            try:
                if _FR_AVAILABLE:
                    results = self._recognize_fr(frame)
                else:
                    results = self._detect_opencv(frame)

                with self._results_lock:
                    self._results    = results
                    self._results_ts = time.time()

            except Exception as e:
                logger.error(f"FaceWorker error: {e}")

    # ── Recognition Engines ───────────────────────────────────────────────────

    def _recognize_fr(self, frame: np.ndarray) -> list:
        """face_recognition (dlib): detect + identify known people."""
        rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        small = cv2.resize(rgb, (0, 0), fx=self.SCALE, fy=self.SCALE)
        inv   = int(1 / self.SCALE)

        # Detect face locations
        locs = _fr.face_locations(small, model='hog')
        if not locs:
            return []

        # Compute encodings
        encs = _fr.face_encodings(small, locs, num_jitters=1)

        results = []
        with self._lock:
            known_encs  = list(self._known_encodings)
            known_names = list(self._known_names)

        for (top, right, bottom, left), enc in zip(locs, encs):
            # Scale bbox back to original size
            top    *= inv;  right  *= inv
            bottom *= inv;  left   *= inv

            name       = 'UNKNOWN'
            confidence = 0.0
            status     = 'UNKNOWN'

            if known_encs:
                dists    = _fr.face_distance(known_encs, enc)
                best_idx = int(np.argmin(dists))
                best_d   = float(dists[best_idx])

                # Debug log — helps tune TOLERANCE
                logger.debug(
                    f"Face distance → best match: '{known_names[best_idx]}' "
                    f"d={best_d:.3f} (threshold={self.TOLERANCE})"
                )

                if best_d < self.TOLERANCE:
                    name       = known_names[best_idx]
                    confidence = round(1.0 - best_d, 2)
                    status     = 'IDENTIFIED'

            results.append({
                'name'      : name,
                'confidence': confidence,
                'bbox'      : [int(left), int(top), int(right), int(bottom)],
                'status'    : status,
                'timestamp' : time.time(),
            })

        return results

    def _detect_opencv(self, frame: np.ndarray) -> list:
        """OpenCV Haar cascade fallback — detection only (no identification)."""
        h, w   = frame.shape[:2]
        small  = cv2.resize(frame, (int(w * self.SCALE), int(h * self.SCALE)))
        gray   = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray   = cv2.equalizeHist(gray)
        inv    = int(1 / self.SCALE)

        faces = self._cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(self.MIN_FACE_PX, self.MIN_FACE_PX),
        )
        results = []
        for (x, y, fw, fh) in faces:
            results.append({
                'name'      : 'DETECTED',
                'confidence': 0.0,
                'bbox'      : [x * inv, y * inv, (x + fw) * inv, (y + fh) * inv],
                'status'    : 'DETECTED',
                'timestamp' : time.time(),
            })
        return results

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def stop(self):
        self._running = False
        self._worker_thread.join(timeout=3)

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def mode(self) -> str:
        return 'face_recognition' if _FR_AVAILABLE else 'opencv_detection_only'

    @property
    def known_count(self) -> int:
        with self._lock:
            return len(self._known_names)


# ─────────────────────────────────────────────────────────────────────────────
#  Drawing helper (standalone, reusable)
# ─────────────────────────────────────────────────────────────────────────────
def _draw_face_overlay(frame: np.ndarray, results: list, colors: dict) -> np.ndarray:
    """Draw tactical face boxes on frame. Pure function — no state."""
    out = frame  # draw in-place (caller already passed a copy if needed)

    for face in results:
        x1, y1, x2, y2 = face['bbox']
        status = face['status']
        name   = face['name']
        conf   = face['confidence']
        color  = colors.get(status, (0, 220, 255))

        # Bounding box
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)

        # Tactical corner accents
        clen = max(12, int((x2 - x1) * 0.15))
        for px, py, dx, dy in [
            (x1, y1,  1,  1), (x2, y1, -1,  1),
            (x1, y2,  1, -1), (x2, y2, -1, -1),
        ]:
            cv2.line(out, (px, py), (px + dx * clen, py), color, 3)
            cv2.line(out, (px, py), (px, py + dy * clen), color, 3)

        # Label background + text
        if status == 'IDENTIFIED':
            label = f"{name}  {conf:.0%}"
        else:
            label = status  # "UNKNOWN" or "DETECTED"

        font   = cv2.FONT_HERSHEY_SIMPLEX
        fscale = 0.48
        thick  = 1
        (tw, th), bl = cv2.getTextSize(label, font, fscale, thick)
        pad = 4
        cv2.rectangle(out,
            (x1, y1 - th - 2 * pad),
            (x1 + tw + 2 * pad, y1),
            color, -1)
        cv2.putText(out, label,
            (x1 + pad, y1 - pad),
            font, fscale, (0, 0, 0), thick, cv2.LINE_AA)

        # Confidence bar (identified only)
        if status == 'IDENTIFIED' and conf > 0:
            bw     = x2 - x1
            filled = int(bw * conf)
            bar_y  = y2 + 5
            cv2.rectangle(out, (x1, bar_y), (x2,            bar_y + 4), (30, 30, 30), -1)
            cv2.rectangle(out, (x1, bar_y), (x1 + filled,   bar_y + 4), color,        -1)

    return out
