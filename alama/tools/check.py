"""Checks every page for every role, the database, the cameras and the exports (about 2 minutes), from the app folder:  python tools/check.py

Uses a throw-away database, a simulated ESP32-CAM streaming the demo frames, and a short video made from them.
The laptop camera is switched on for a few seconds. static/live.js (GPS, full screen) needs a real browser: not tested.
Ends with "ALL OK" or lists what failed.
"""
import csv
import io
import os
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the app folder
os.chdir(HERE)
sys.path.insert(0, HERE)
os.environ["ALAMA_DB"] = os.path.join(tempfile.mkdtemp(), "check.db")   # read by core/data.py

from streamlit.testing.v1 import AppTest  # noqa: E402

import cv2  # noqa: E402

from core import camera, data  # noqa: E402

APP = os.path.join(HERE, "app.py")
PAGES = {"car": ["views/live.py", "views/alerts.py", "views/settings.py"],
         "customer": ["views/fleet.py", "views/alerts.py", "views/settings.py"],
         "admin": ["views/admin.py", "views/alerts.py", "views/model_lab.py", "views/settings.py"]}
failed = []


def ok(at, what):
    errors = [e.value for e in at.exception]
    print(("  ok    " if not errors else "  FAIL  ") + what)
    for e in errors:
        print("        ", e)
    if errors:
        failed.append(what)


def need(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        failed.append(what)


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


class FakeESP(BaseHTTPRequestHandler):
    """Answers like an ESP32-CAM: /stream is an MJPEG stream of the demo frames (2 s each, from frame_04 on)."""
    def do_GET(self):
        frames = sorted(f for f in os.listdir("static/demo") if f.endswith(".jpg"))
        frames = frames[4:] + frames[:4]
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
        self.end_headers()
        try:
            for i in range(10_000):
                jpg = open(os.path.join("static/demo", frames[i // 10 % len(frames)]), "rb").read()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg) + jpg + b"\r\n")
                time.sleep(0.2)
        except OSError:
            pass                                  # the app closed the stream

    def log_message(self, *args):
        pass


esp = ThreadingHTTPServer(("127.0.0.1", 0), FakeESP)
threading.Thread(target=esp.serve_forever, daemon=True).start()
ESP = f"http://127.0.0.1:{esp.server_port}/stream"

at = AppTest.from_file(APP, default_timeout=90).run()
ok(at, "sign-in page")
need(os.path.exists(os.environ["ALAMA_DB"]), "database created and filled with the sample data")
CUSTOMER = {"role": "customer", "id": "CUS-0001", "customer_id": "CUS-0001"}
ADMIN = {"role": "admin", "id": "admin", "customer_id": None}

for role, pages in PAGES.items():
    at = AppTest.from_file(APP, default_timeout=90).run()
    at.button(key=f"demo-{role}").click().run()
    ok(at, f"{role}: sign in")
    for page in pages:
        at.switch_page(page).run()
        ok(at, f"{role}: {page}")
        if page == "views/alerts.py":
            dels = [b for b in at.button if (b.key or "").startswith("del")]
            need(bool(dels) == (role != "car"), f"{role}: Delete buttons " + ("hidden (a driver cannot erase alerts)" if role == "car" else "shown"))
            if role == "admin":
                aid, n0 = int(dels[0].key[3:]), len(data.alerts_for(ADMIN))
                dels[0].click().run()
                need(any("for ever?" in h.proto.body for h in at.get("html")), "admin: Delete asks to confirm first")
                at.button(key=f"no{aid}").click().run()
                need(len(data.alerts_for(ADMIN)) == n0, "admin: Cancel keeps the alert")
                at.button(key=f"del{aid}").click().run()
                at.button(key=f"yes{aid}").click().run(); ok(at, "admin: Delete for ever")
                left = {a["id"] for a in data.alerts_for(ADMIN)}
                need(len(left) == n0 - 1 and aid not in left, f"database: alert {aid} deleted for ever")
            at.segmented_control(key="hist_view").set_value("Table").run(); ok(at, f"{role}: alerts as table")
            zip_buttons = [b.proto.label for b in at.get("download_button") if "Retraining" in b.proto.label]
            need(bool(zip_buttons) == (role == "admin"), f"{role}: Retraining ZIP button {'shown' if role == 'admin' else 'hidden'}")
            if role == "admin":
                todo = data.to_relabel(data.alerts_for({"role": "admin", "id": "admin", "customer_id": None}))
                z = zipfile.ZipFile(io.BytesIO(data.retraining_zip(todo)))
                names = z.namelist()
                images = [n for n in names if n.startswith("images/")]
                review = list(csv.reader(io.StringIO(z.read("review.csv").decode())))
                need(len(images) == len(todo) == len(review) - 1 and len([n for n in names if n.startswith("labels/")]) == len(todo)
                     and "nc: 24" in z.read("data.yaml").decode(),
                     f"retraining ZIP: {len(images)} pictures (wrong + missed) with label files, review.csv, data.yaml")
        if page == "views/model_lab.py":
            click(at, "Run the model"); ok(at, "admin: run the model")
            r = at.session_state["lab_result"]
            print("        model:", "FAKE (ultralytics not installed)" if r["fake"] else "real", [(d.label, round(d.conf, 2)) for d in r["dets"]])
        if page == "views/admin.py":
            at.text_input[0].input("Test Customer"); at.text_input[1].input("Sousse")
            click(at, "Create customer"); ok(at, "admin: create customer")
            need(any(c["name"] == "Test Customer" for c in data.customers()), "database: new customer saved")

# ---------------------------------------------------------------- cameras (as the car)
at = AppTest.from_file(APP, default_timeout=90).run()
at.button(key="demo-car").click().run()
at.switch_page("views/settings.py").run()
esp_box = next(t for t in at.text_input if t.label == "ESP32-CAM address")
esp_box.input("127.0.0.1:9").run()                       # nothing answers there
click(at, "Test ESP cam")
need(any("No picture from the ESP32-CAM" in e.value for e in at.error), "ESP cam: no ESP yet -> the page says it is waiting")
esp_box = next(t for t in at.text_input if t.label == "ESP32-CAM address")
esp_box.input(ESP).run()
click(at, "Test ESP cam")
need(not at.error and len(at.get("image")) == 1, "ESP cam: simulated ESP32-CAM connected, picture received")

at.switch_page("views/live.py").run()
need([b.label for b in at.button if (b.key or "").startswith("src-")] == ["PC camera", "ESP cam", "Video file"],
     "Live drive: 3 sources (PC camera, ESP cam, Video file)")
click(at, "ESP cam"); ok(at, "car: ESP cam button")
before = len(data.alerts_for(CUSTOMER))
click(at, "Start trip")
for _ in range(40):                                        # about 3 pictures a second, like the real page
    time.sleep(0.3); at.run()
ok(at, "car: 12 s of ESP cam trip")
L = at.session_state["live"]
need(L["seen"] > 10, f'ESP cam: pictures go through the model ({camera.get(ESP).count} received, {camera.get(ESP).fps:.1f} checked a second)')
cam_alerts = [a["label"] for a in L["alerts"]]
print("        alerts from the ESP pictures:", cam_alerts or "none (sign detection is off without ultralytics)")
if L["alerts"]:
    need(data.snapshot(L["alerts"][0]["id"]) is not None, "database: camera alert saved with its snapshot")
need("over speed" not in cam_alerts, "ESP cam without GPS: no over-speed alert (the speed is unknown, never invented)")
need("speed limit 50" in cam_alerts and L["limit"] == 50, "ESP cam: speed limit 50 confirmed by the model and kept on screen")
for label in ("Missed a sign?", "Night", "End trip"):
    click(at, label); ok(at, f"car: {label}")
trip = at.session_state["live"]["alerts"]
need(len(data.alerts_for(CUSTOMER)) - before == len(trip), f"database: the trip's {len(trip)} alerts are saved and the fleet owner sees them")
if L["alerts"]:
    aid = L["alerts"][0]["id"]
    data.delete_alert(aid)
    need(data.snapshot(aid) is None and aid not in {a["id"] for a in data.alerts_for(ADMIN)},
         "database: deleting a camera alert deletes its picture too")

click(at, "PC camera"); ok(at, "car: PC camera button")
for _ in range(20):
    time.sleep(0.3); at.run()
pc = camera.get(0).latest()
print("  info  PC camera:", f'{pc[0]} pictures, {pc[1].shape[1]}x{pc[1].shape[0]}' if pc else "no picture (no camera found)")
ok(at, "car: PC camera page")

demo = sorted(f for f in os.listdir("static/demo") if f.endswith(".jpg"))
frames = [cv2.imread(os.path.join("static/demo", f)) for f in demo[4:] + demo[:4]]   # a 22 s video: each frame 2 s
data.VIDEO_DIR.mkdir(parents=True, exist_ok=True)
out = cv2.VideoWriter(str(data.VIDEO_DIR / "drive.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (1280, 720))
for f in frames:
    for _ in range(20):
        out.write(cv2.resize(f, (1280, 720)))
out.release()
at.switch_page("views/settings.py").run()
need(any(s.label == "Video played by the Video file button" and s.value == "drive.mp4" for s in at.selectbox),
     "Settings: the video is listed and chosen")
at.switch_page("views/live.py").run()
click(at, "Video file"); ok(at, "car: Video file button")
click(at, "Start trip")
for _ in range(40):
    time.sleep(0.3); at.run()
ok(at, "car: 12 s of video trip")
L = at.session_state["live"]
need(L["seen"] > 10, f'Video file: pictures go through the model ({camera.get(data.video_path("drive.mp4")).count} read at the video speed)')
print("        alerts from the video:", [a["label"] for a in L["alerts"]] or "none (sign detection is off without ultralytics)")
click(at, "End trip"); ok(at, "car: end the video trip")

print("\nALL OK" if not failed else f"\nFAILED ({len(failed)}): {failed}")
sys.exit(1 if failed else 0)
