"""
WDraspi v2 — Face Recognition Handler

Detects and identifies faces using:
  1. face_recognition library (dlib) — if installed (most accurate)
  2. OpenCV Haar cascade             — fallback (detection only, no ID)

Setup:
  pip install face-recognition          (requires cmake + dlib)
  -or- pip install face-recognition-models  (if dlib already installed)

Known faces:
  Place <Name>.jpg / <Name>.png files inside the  known_faces/  directory.
  Use one clear, front-facing photo per person.
  File name becomes the person's display name (underscores → spaces).
  Example:  known_faces/John_Doe.jpg  →  displayed as "John Doe"
"""

import cv2
import numpy as np
import os
import time
import logging

logger = logging.getLogger(__name__)

# ── Optional dependency ────────────────────────────────────────────────────────
try:
    import face_recognition as _fr
    _FR_AVAILABLE = True
    logger.info("face_recognition library: available")
except ImportError:
    _fr = None
    _FR_AVAILABLE = False
    logger.warning(
        "face_recognition not installed — using OpenCV fallback (detection only). "
        "Install with: pip install face-recognition"
    )


class FaceHandler:
    """
    Thread-safe face detection + recognition handler.

    Usage:
        handler = FaceHandler()
        results = handler.detect_and_recognize(frame)
        annotated = handler.draw_results(frame, results)

    Each result dict:
        {
            'name'      : str,      # Person name or 'UNKNOWN' / 'DETECTED'
            'confidence': float,    # 0.0-1.0 (0 if no recognition)
            'bbox'      : [x1,y1,x2,y2],
            'status'    : str,      # 'IDENTIFIED' | 'UNKNOWN' | 'DETECTED'
            'timestamp' : float,
        }
    """

    TOLERANCE   = 0.55    # Face match threshold — lower = stricter (0.4-0.6)
    SCALE       = 0.5     # Downscale for detection (speed vs. accuracy trade-off)
    MIN_SIZE    = (50, 50) # Minimum face size in pixels

    # Status → BGR color mapping
    _COLORS = {
        'IDENTIFIED': (0,  255,  80),   # Green
        'UNKNOWN'   : (0,   60, 255),   # Red
        'DETECTED'  : (0,  220, 255),   # Cyan
    }

    def __init__(self, known_faces_dir: str = 'known_faces'):
        self.known_faces_dir   = known_faces_dir
        self.known_encodings   = []
        self.known_names: list = []
        self._mode             = 'face_recognition' if _FR_AVAILABLE else 'opencv'

        os.makedirs(self.known_faces_dir, exist_ok=True)

        # Always load cascade as emergency fallback
        cascade = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        self._cascade = cv2.CascadeClassifier(cascade)

        if _FR_AVAILABLE:
            self._load_known_faces()

        logger.info(
            f"FaceHandler ready | mode={self._mode} "
            f"| known={len(self.known_names)} {self.known_names}"
        )

    # ── Known Faces I/O ────────────────────────────────────────────────────────

    def _load_known_faces(self) -> None:
        """Scan known_faces/ directory and encode all images."""
        if not _FR_AVAILABLE:
            return
        self.known_encodings.clear()
        self.known_names.clear()

        for fn in sorted(os.listdir(self.known_faces_dir)):
            if not fn.lower().endswith(('.jpg', '.jpeg', '.png')):
                continue
            name = os.path.splitext(fn)[0].replace('_', ' ')
            path = os.path.join(self.known_faces_dir, fn)
            try:
                img  = _fr.load_image_file(path)
                encs = _fr.face_encodings(img)
                if encs:
                    self.known_encodings.append(encs[0])
                    self.known_names.append(name)
                    logger.debug(f"Loaded face: {name}")
                else:
                    logger.warning(f"No face detected in {fn} — skipped")
            except Exception as exc:
                logger.error(f"Error loading {fn}: {exc}")

    def reload_known_faces(self) -> int:
        """Reload known faces from disk. Returns count."""
        self._load_known_faces()
        logger.info(f"Reloaded — {len(self.known_names)} known faces")
        return len(self.known_names)

    def save_face(self, name: str, frame: np.ndarray) -> bool:
        """
        Crop the first detected face from frame and save to known_faces/.
        Returns True on success.
        """
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        if _FR_AVAILABLE:
            locs = _fr.face_locations(rgb)
            if not locs:
                return False
            top, right, bottom, left = locs[0]
            face_img = frame[top:bottom, left:right]
        else:
            gray  = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self._cascade.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=self.MIN_SIZE
            )
            if len(faces) == 0:
                return False
            x, y, w, h = faces[0]
            face_img = frame[y:y+h, x:x+w]

        safe_name = name.strip().replace(' ', '_')
        path = os.path.join(self.known_faces_dir, f"{safe_name}.jpg")
        ok = cv2.imwrite(path, face_img)
        if ok:
            self._load_known_faces()
            logger.info(f"Saved face: {name} → {path}")
        return ok

    def list_known(self) -> list:
        return list(self.known_names)

    # ── Detection & Recognition ────────────────────────────────────────────────

    def detect_and_recognize(self, frame: np.ndarray) -> list:
        """
        Main entry point. Returns list of face result dicts.
        Call this every N frames for performance.
        """
        if _FR_AVAILABLE:
            return self._run_face_recognition(frame)
        return self._run_opencv(frame)

    def _run_face_recognition(self, frame: np.ndarray) -> list:
        """face_recognition library: detect + identify."""
        rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        small = cv2.resize(rgb, (0, 0), fx=self.SCALE, fy=self.SCALE)

        locs = _fr.face_locations(small, model='hog')
        if not locs:
            return []

        encs = _fr.face_encodings(small, locs)
        inv  = int(1 / self.SCALE)
        results = []

        for (top, right, bottom, left), enc in zip(locs, encs):
            top    *= inv;  right  *= inv
            bottom *= inv;  left   *= inv

            name       = 'UNKNOWN'
            confidence = 0.0

            if self.known_encodings:
                dists    = _fr.face_distance(self.known_encodings, enc)
                best_idx = int(np.argmin(dists))
                best_d   = float(dists[best_idx])
                if best_d < self.TOLERANCE:
                    name       = self.known_names[best_idx]
                    confidence = round(1.0 - best_d, 2)

            results.append({
                'name'      : name,
                'confidence': confidence,
                'bbox'      : [left, top, right, bottom],
                'status'    : 'IDENTIFIED' if name != 'UNKNOWN' else 'UNKNOWN',
                'timestamp' : time.time(),
            })

        return results

    def _run_opencv(self, frame: np.ndarray) -> list:
        """OpenCV Haar cascade fallback — detection only."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        faces = self._cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=self.MIN_SIZE
        )
        results = []
        for (x, y, w, h) in faces:
            results.append({
                'name'      : 'DETECTED',
                'confidence': 0.0,
                'bbox'      : [x, y, x + w, y + h],
                'status'    : 'DETECTED',
                'timestamp' : time.time(),
            })
        return results

    # ── Drawing ────────────────────────────────────────────────────────────────

    def draw_results(self, frame: np.ndarray, results: list) -> np.ndarray:
        """Overlay tactical face detection boxes and labels on frame."""
        for face in results:
            x1, y1, x2, y2 = face['bbox']
            status = face['status']
            name   = face['name']
            conf   = face['confidence']
            color  = self._COLORS.get(status, (0, 220, 255))

            # Main bounding box
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

            # Tactical corner accents
            clen = 18
            for px, py, dx, dy in [
                (x1, y1,  1,  1), (x2, y1, -1,  1),
                (x1, y2,  1, -1), (x2, y2, -1, -1),
            ]:
                cv2.line(frame, (px, py), (px + dx * clen, py), color, 3)
                cv2.line(frame, (px, py), (px, py + dy * clen), color, 3)

            # Label
            if status == 'IDENTIFIED':
                label = f"{name}  {conf:.0%}"
            else:
                label = status

            font    = cv2.FONT_HERSHEY_SIMPLEX
            fscale  = 0.5
            thick   = 1
            (tw, th), baseline = cv2.getTextSize(label, font, fscale, thick)
            pad = 5
            cv2.rectangle(
                frame,
                (x1, y1 - th - 2 * pad),
                (x1 + tw + 2 * pad, y1),
                color, -1
            )
            cv2.putText(
                frame, label,
                (x1 + pad, y1 - pad),
                font, fscale, (0, 0, 0), thick
            )

            # Confidence bar (only for identified)
            if status == 'IDENTIFIED' and conf > 0:
                bar_w  = x2 - x1
                filled = int(bar_w * conf)
                bar_y  = y2 + 6
                cv2.rectangle(frame, (x1, bar_y), (x2, bar_y + 4), (40, 40, 40), -1)
                cv2.rectangle(frame, (x1, bar_y), (x1 + filled, bar_y + 4), color, -1)

        return frame

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def known_count(self) -> int:
        return len(self.known_names)
