"""The model in its own process. core/camera.py puts the pictures in shared memory and sends their sizes through a
pipe; this program runs the model on them and sends back the signs found.

Why: in the app's process the model shares one Python (one GIL) with the web pages, and a busy page made one model
call take seconds instead of ~10 ms. Here the model has a Python of its own.
The app starts it when a camera needs the model; it can also be started by hand:  python model_server.py
It stops by itself when the last app closes its connection.
"""
import math
import os
import threading
from multiprocessing import shared_memory
from multiprocessing.connection import Listener

import numpy as np

from core import model

detectors, clients, lock = {}, 0, threading.Lock()


def pictures(name, shapes, mem={}):
    """The app's pictures, read straight from the shared memory (no copy). mem: the blocks already opened."""
    if name not in mem:                                                       # a new (bigger) block from the app
        mem[name] = shared_memory.SharedMemory(name)
    out, at = [], 0
    for shape in shapes:
        out.append(np.ndarray(shape, np.uint8, mem[name].buf, at))
        at += math.prod(shape)
    return out


def serve(conn):
    """One app: (model file, shared memory name, picture sizes, confidence) in -> (detections per picture, ms) out."""
    global clients
    try:
        while True:
            try:
                path, name, shapes, conf = conn.recv()
            except (EOFError, OSError):                                       # the app has gone
                return
            try:
                with lock:
                    if path not in detectors:                                 # loaded once, on its first pictures
                        detectors[path] = model.YoloDetector(path)
                conn.send(model.run_batch(detectors[path], pictures(name, shapes), conf))   # all in ONE model call
            except Exception as e:                                            # tell the app, keep serving
                conn.send((None, f"{type(e).__name__}: {e}"))
    finally:
        conn.close()
        with lock:
            clients -= 1
            if clients == 0:
                print("model process: the last app has gone, stopping", flush=True)
                os._exit(0)


try:
    listener = Listener(model.PROCESS, authkey=model.process_key())
except OSError:
    raise SystemExit(f"model process: already running at {model.PROCESS}")
print(f"model process ready at {model.PROCESS} (pid {os.getpid()})", flush=True)
while True:
    try:
        conn = listener.accept()
    except Exception:                                                         # wrong password: ignore it
        continue
    with lock:
        clients += 1
    threading.Thread(target=serve, args=(conn,), daemon=True).start()
