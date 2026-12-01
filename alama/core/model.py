"""Model: find the YOLO .pt files, load one, run it, draw its boxes. Without `ultralytics` a fake detector is used.
Live drive runs the model in its own process (model_server.py); the Model lab runs it here."""
import hashlib
import importlib.util
import json
import os
import secrets
import threading
import time
from collections import namedtuple
from pathlib import Path

import cv2
import numpy as np
import streamlit as st

from .alerts import CLASSES

BETA = Path(__file__).resolve().parent.parent
MODEL_DIR = BETA / "models"                                       # the model files (.pt)
Det = namedtuple("Det", "cls_id label conf x1 y1 x2 y2")      # box corners are 0..1 of the picture size
KNOWN = {"models/best.pt": ("recommended", "best epoch (43) of the v8s run, which stopped early at epoch 83"),
         "models/best_v2.pt": ("ok", "v2: 24 signs (adds STOP and speed limits 20-100), fine-tuned from best.pt"),
         "models/yolov8s.pt": ("base", "pretrained COCO model, it does not know road signs")}
CAR_MODELS = {"v8s best": "models/best.pt", "v8s v2": "models/best_v2.pt"}
_gpu = threading.Lock()                                           # one model call at a time (a call can hold many pictures)
PROCESS = r"\\.\pipe\alama-model" if os.name == "nt" else ("127.0.0.1", 8590)   # where the model process (model_server.py) listens: this computer only


class YoloDetector:
    def __init__(self, path, imgsz=960):
        from ultralytics import YOLO
        self.model, self.imgsz, self.path = YOLO(str(path)), imgsz, str(path)   # path: tells the model process which model
        self.names = [self.model.names[i] for i in sorted(self.model.names)]

    def predict_batch(self, imgs, conf):
        """Several pictures in ONE model call -> one list of detections per picture, in the same order."""
        out = []
        for r in self.model.predict(imgs, conf=conf, imgsz=self.imgsz, verbose=False):
            b = r.boxes
            rows = zip(b.xyxyn.tolist(), b.conf.tolist(), b.cls.int().tolist()) if b is not None else []
            out.append(sorted((Det(k, self.names[k], c, *xyxy) for xyxy, c, k in rows), key=lambda d: -d.conf))
        return out

    def predict(self, img, conf):
        return self.predict_batch([img], conf)[0]


class MockDetector:
    """NOT a real model: 1-2 boxes made up from the pixels (same picture -> same result)."""

    def predict(self, img, conf):
        small = cv2.resize(img, (8, 8), interpolation=cv2.INTER_AREA)
        if small.mean() < 12:
            return []
        h, k = hashlib.md5(small.tobytes()).digest(), int(small[:, :, 2].mean()) % len(CLASSES)
        k2 = (k + 5) % len(CLASSES)
        dets = [Det(k, CLASSES[k], 0.55 + h[0] / 255 * 0.44, 0.55, 0.25, 0.70, 0.50)]
        if h[1] % 3 == 0:
            dets.append(Det(k2, CLASSES[k2], 0.45 + h[2] / 255 * 0.4, 0.15, 0.35, 0.27, 0.62))
        return sorted((d for d in dets if d.conf >= conf), key=lambda d: -d.conf)

    def predict_batch(self, imgs, conf):
        return [self.predict(img, conf) for img in imgs]


def engine_available():
    return importlib.util.find_spec("ultralytics") is not None


@st.cache_resource(show_spinner=False)
def device():
    try:
        import torch
        return "GPU" if torch.cuda.is_available() else "CPU"
    except ImportError:
        return "CPU"


def find_models():
    """Every .pt file in models/, best first: {path, rel, kind (recommended|ok|base), note, size_mb}."""
    found = []
    for p in sorted(MODEL_DIR.glob("*.pt")):
        rel = p.relative_to(BETA).as_posix()                       # e.g. models/best.pt
        kind, note = KNOWN.get(rel, ("ok", ""))
        found.append({"path": p, "rel": rel, "kind": kind, "note": note, "size_mb": round(p.stat().st_size / 1e6, 1)})
    order = ["recommended", "ok", "base"]
    return sorted(found, key=lambda m: order.index(m["kind"]))


def car_model(choice):
    """'v8s best' -> its model file, or None."""
    return next((m for m in find_models() if m["rel"] == CAR_MODELS.get(choice)), None)


@st.cache_resource(show_spinner="Loading model…")
def _load_yolo(path):
    return YoloDetector(path)


def get_detector(model):
    """-> (detector, is_fake, message)"""
    if not engine_available():
        return MockDetector(), True, "The model engine (ultralytics) is not installed in this Python, so these results are FAKE (demo detector)."
    if model is None:
        return MockDetector(), True, "The model file was not found."
    try:
        return _load_yolo(str(model["path"])), False, ""
    except Exception as e:
        return MockDetector(), True, f"Could not load {model['rel']}: {e}. Showing FAKE results."


def run_batch(detector, imgs, conf):
    """Several pictures, ONE model call -> (one list of detections per picture, milliseconds for the whole call)"""
    with _gpu:
        t0 = time.perf_counter()
        dets = detector.predict_batch(imgs, conf)
    return dets, (time.perf_counter() - t0) * 1000


def run(detector, img, conf):
    """One picture -> (detections, milliseconds). Used by the Model lab."""
    dets, ms = run_batch(detector, [img], conf)
    return dets[0], ms


def process_key():
    """Random password shared by the app and the model process (data/model_process.key): no other program can use it."""
    f = BETA / "data" / "model_process.key"
    if not f.exists():
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(secrets.token_bytes(32))
    return f.read_bytes()


def decode(jpg):
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


def class_color_bgr(cls_id):
    hsv = np.uint8([[[cls_id * 47 % 360 // 2, 190, 235]]])
    return tuple(int(v) for v in cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0])


def annotate(img, dets, truth=None):
    """Labelled boxes in white, the model's boxes in colour with a 'label conf' tag."""
    out = img.copy()
    H, W = out.shape[:2]
    for b in truth or []:
        cv2.rectangle(out, (int(b["x1"] * W) - 4, int(b["y1"] * H) - 4), (int(b["x2"] * W) + 4, int(b["y2"] * H) + 4),
                      (255, 255, 255), 2, cv2.LINE_AA)
    thick, font = max(2, round(W / 400)), max(0.5, W / 1100)
    for d in dets:
        p1, p2 = (int(d.x1 * W), int(d.y1 * H)), (int(d.x2 * W), int(d.y2 * H))
        color, text = class_color_bgr(d.cls_id), f"{d.label} {d.conf:.2f}"
        cv2.rectangle(out, p1, p2, color, thick)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, font, 1)
        x0, y0 = max(0, min(p1[0], W - tw - 8)), max(p1[1] - th - 8, 0)
        cv2.rectangle(out, (x0, y0), (x0 + tw + 8, y0 + th + 8), color, -1)
        cv2.putText(out, text, (x0 + 4, y0 + th + 2), cv2.FONT_HERSHEY_SIMPLEX, font, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def iou(a, b):
    w, h = max(0, min(a[2], b[2]) - max(a[0], b[0])), max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - w * h
    return w * h / union if union > 0 else 0


def match(dets, truth, thr=0.5):
    """-> (labelled signs found with the right class and IoU >= thr, extra boxes)"""
    used = set()
    for t in truth:
        tbox = (t["x1"], t["y1"], t["x2"], t["y2"])
        hit = next((i for i, d in enumerate(dets) if i not in used and d.label == t["label"] and iou(d[3:], tbox) >= thr), None)
        if hit is not None:
            used.add(hit)
    return len(used), len(dets) - len(used)


def saved_metrics():
    f = BETA / "models" / "best_v1.metrics.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
