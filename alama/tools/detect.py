"""Feature 4 on its own: real-time road-sign detection with the trained YOLOv8s model, without the app.

Run it from the app folder:
    python tools/detect.py                                  the PC camera
    python tools/detect.py 1                                another camera (1, 2, ...)
    python tools/detect.py drive.mp4                        a video file
    python tools/detect.py static/demo/frame_11.jpg         one picture
    python tools/detect.py http://192.168.4.1:81/stream    the ESP32-CAM (join its Wi-Fi Alama-Cam first)
A window shows the picture with the signs found. Press Q or Esc to stop.

Needs (once):
    python -m pip install torch==2.15.0+cu132 torchvision==0.29.2+cu132 --index-url https://download.pytorch.org/whl/cu132
    python -m pip install ultralytics opencv-python
The app does the same in model_server.py (the model in its own process: load + predict, using core/model.py) and
core/camera.py (_batcher: one thread sends the newest picture of every camera to it, all in one call).
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

MODEL = Path(__file__).resolve().parents[1] / "models/best.pt"   # the trained model (best epoch)
CONF = 0.40       # keep a sign from 40 % confidence (same as the app)
IMGSZ = 960       # the model looks at the picture 960 px wide (it was trained like that)
DEVICE = 0 if torch.cuda.is_available() else "cpu"    # 0 = the first NVIDIA GPU


def detect(model, frame):
    """-> (result, milliseconds). The result has the boxes, the sign names and the confidences."""
    t0 = time.perf_counter()
    result = model.predict(frame, conf=CONF, imgsz=IMGSZ, device=DEVICE, verbose=False)[0]
    return result, (time.perf_counter() - t0) * 1000


def signs(result):
    """'no stopping 0.94, speed limit 50 0.65' (best first)."""
    found = sorted(zip(result.boxes.conf.tolist(), result.boxes.cls.tolist()), reverse=True)
    return ", ".join(f"{result.names[int(k)]} {p:.2f}" for p, k in found)


def show(result, ms):
    """Draw the boxes and the time on the picture, show it. -> True when Q or Esc was pressed."""
    picture = result.plot()                                      # boxes + "sign conf" tags, drawn by ultralytics
    cv2.putText(picture, f"{ms:.0f} ms", (12, 36), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 220, 0), 2, cv2.LINE_AA)
    cv2.imshow("Alama - sign detection (Q to stop)", picture)
    return (cv2.waitKey(1) & 0xFF) in (ord("q"), 27)


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else "0"
    source = int(source) if source.isdigit() else source        # "0" -> camera 0
    model = YOLO(str(MODEL))
    model.predict(np.zeros((540, 960, 3), np.uint8), imgsz=IMGSZ, device=DEVICE, verbose=False)   # warm-up (~3 s once)
    where = f"GPU {torch.cuda.get_device_name(0)}" if DEVICE == 0 else "CPU"
    print(f"model {MODEL.relative_to(MODEL.parents[1])} on {where}, source {source}")

    if str(source).lower().endswith((".jpg", ".jpeg", ".png")):  # one picture: show it until a key is pressed
        result, ms = detect(model, cv2.imread(source))
        print(f"{ms:.0f} ms  {signs(result) or 'no sign'}")
        show(result, ms)
        cv2.waitKey(0)
        return

    cap = cv2.VideoCapture(source)                                # camera, video file or ESP stream
    if not cap.isOpened():
        sys.exit(f"cannot open {source}")
    last = None
    while True:
        ok, frame = cap.read()
        if not ok:                                                # end of the video, or the camera stopped
            break
        result, ms = detect(model, frame)
        found = signs(result)
        if found != last:                                         # print only when what is in view changes
            print(f"{ms:5.0f} ms  {found or '-'}")
            last = found
        if show(result, ms):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
