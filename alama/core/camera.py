"""Cameras for Live drive: PC camera (0, 1, ...), ESP32-CAM ("http://..." MJPEG stream) or a video file (its path).

Each camera runs 1 thread that keeps its newest picture. ONE shared thread (the batcher) takes the newest unchecked
picture of every camera and sends them all, in one call, to the model process (model_server.py, started here when
needed), then gives each camera its own result. The model has its own process (its own Python), so busy pages
cannot slow it down. A camera that fails is retried every 3 s; one that no page asked for in 10 s is switched off.
"""
import os
import subprocess
import sys
import threading
import time
import urllib.request
from multiprocessing import shared_memory
from multiprocessing.connection import Client

import cv2
import numpy as np

from . import model

RETRY_S, IDLE_S, MAX_BATCH = 3, 10, 16
_cams, _lock = {}, threading.Lock()
_conn = _shm = None                                       # connection to the model process; shared memory for the pictures


def esp_url(address):
    """'192.168.1.50' -> 'http://192.168.1.50:81/stream'; 'host:8080' -> 'http://host:8080/stream'; http://... kept."""
    address = (address or "").strip().rstrip("/")
    if address.startswith("http"):
        return address
    return f"http://{address}/stream" if ":" in address else f"http://{address}:81/stream"


def to_jpeg(img, width=960, quality=80):
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


class Camera:
    def __init__(self, source):
        self.source, self.frame, self.count, self.done = source, None, 0, 0     # done: number of the last checked picture
        self.detector, self.conf = None, 0.4                    # set by the Live page; None = picture only
        self.result, self.fps, self.status, self.asked = None, 0.0, "connecting…", time.time()
        self.last = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def latest(self):
        """(number, picture, detections, ms) of the newest checked picture, or None. Keeps the camera on."""
        self.asked = time.time()
        return self.result if self.frame is not None else None

    def idle(self):
        return time.time() - self.asked > IDLE_S

    def _run(self):
        read = self._read_pc if isinstance(self.source, int) else self._read_esp if self.source.startswith("http") else self._read_video
        while not self.idle():
            try:
                for frame in read():
                    self.frame, self.count, self.status = frame, self.count + 1, "live"
                    if self.idle():
                        break
            except Exception as e:
                self.frame, self.status = None, f"no picture yet ({getattr(e, 'reason', e)}), trying again every {RETRY_S} s"
                time.sleep(RETRY_S)
        with _lock:
            if _cams.get(self.source) is self:
                del _cams[self.source]

    def give(self, n, frame, dets, ms):
        """Store the result of picture number n."""
        now = time.time()
        self.fps = 0.7 * self.fps + 0.3 / max(now - self.last, 0.001)            # checks a second, smoothed
        self.result, self.done, self.last = (n, frame, [d._asdict() for d in dets], ms), n, now

    def _read_pc(self):
        cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        try:
            if not cap.isOpened():
                raise IOError(f"no camera number {self.source} on this computer")
            while True:
                ok, frame = cap.read()
                if not ok:
                    raise IOError("the camera stopped sending pictures")
                yield frame
        finally:
            cap.release()

    def _read_esp(self):
        with urllib.request.urlopen(self.source, timeout=5) as stream:
            if stream.headers.get_content_type() == "image/jpeg":            # /capture: one picture per request
                yield model.decode(stream.read())
                return
            buf = b""
            while True:
                chunk = stream.read1(65536)
                if not chunk:
                    raise IOError("the ESP32-CAM closed the stream")
                buf = (buf + chunk)[-2_000_000:]
                end = buf.rfind(b"\xff\xd9")                                  # newest complete JPEG
                start = buf.rfind(b"\xff\xd8", 0, end)
                if start >= 0 and end > start:
                    frame, buf = model.decode(buf[start:end + 2]), buf[end + 2:]
                    if frame is not None:
                        yield frame

    def _read_video(self):
        if not self.source or not os.path.exists(self.source):
            raise IOError("no video chosen yet: upload one in Settings > Camera")
        cap = cv2.VideoCapture(self.source)
        try:
            step, due = 1 / (cap.get(cv2.CAP_PROP_FPS) or 25), time.time()
            while True:
                ok, frame = cap.read()
                if not ok:                                                    # end: start again
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    ok, frame = cap.read()
                    if not ok:
                        raise IOError(f"cannot read the video {os.path.basename(self.source)}")
                yield frame
                due = max(due + step, time.time() - 1)                        # real speed, at most 1 s behind
                time.sleep(max(0, due - time.time()))
        finally:
            cap.release()


def _model_process():
    """Connection to the model process (model_server.py); starts it if it is not running yet."""
    for i in range(60):
        try:
            return Client(model.PROCESS, authkey=model.process_key())
        except (ConnectionRefusedError, FileNotFoundError):                  # not running yet
            if i == 0:
                subprocess.Popen([sys.executable, "model_server.py"], cwd=model.BETA)
            time.sleep(1)
    raise IOError("the model process did not start in 60 s")


def _check(detector, imgs, conf):
    """Pictures -> model process -> (one list of detections per picture, milliseconds of the model call).
    The pictures are copied once into memory both processes share; only their sizes go through the pipe."""
    global _conn, _shm
    size = sum(i.nbytes for i in imgs)
    if _shm is None or _shm.size < size:                                       # first call, or bigger pictures
        _shm = shared_memory.SharedMemory(create=True, size=size)
    np.concatenate([i.reshape(-1) for i in imgs], out=np.ndarray(size, np.uint8, _shm.buf))
    try:
        if _conn is None:
            _conn = _model_process()
        _conn.send((detector.path, _shm.name, [i.shape for i in imgs], conf))
        dets, ms = _conn.recv()
    except (OSError, EOFError):
        _conn = None                                                          # it stopped: started again next call
        raise
    if dets is None:
        raise RuntimeError(ms)                                                # it could not run the model: ms = why
    return dets, ms


def _batcher():
    """One thread for all cameras: pictures with the same model, confidence and size go to the model process together
    (at most 16 a call)."""
    while True:
        groups = {}
        for cam in list(_cams.values()):
            n, frame = cam.count, cam.frame
            if frame is None or n == cam.done:
                continue
            if cam.detector is None:                                          # picture only, no model
                cam.give(n, frame, [], 0)
            else:
                groups.setdefault((cam.detector, cam.conf, frame.shape), []).append((cam, n, frame))
        if not groups:
            time.sleep(0.005)
        for (detector, conf, _), todo in groups.items():
            for i in range(0, len(todo), MAX_BATCH):
                part = todo[i:i + MAX_BATCH]
                try:
                    dets, ms = _check(detector, [frame for _, _, frame in part], conf)
                except Exception as e:                                        # one bad call must not stop every car
                    print("model error:", e)
                    time.sleep(1)
                    continue
                for (cam, n, frame), d in zip(part, dets):
                    cam.give(n, frame, d, ms)


threading.Thread(target=_batcher, daemon=True).start()


def get(source):
    with _lock:
        if source not in _cams:
            _cams[source] = Camera(source)
        return _cams[source]


def stop(source):
    cam = _cams.get(source)
    if cam:
        cam.asked = 0
