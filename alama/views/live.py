"""Live drive - the tablet's main screen: 16:9 route view + alerts.

Picture sources: PC camera, ESP cam (ESP32-CAM on Wi-Fi) or Video file (uploaded in Settings); core/camera.py reads
them and runs the model. Speed for over speed: the browser's GPS (static/live.js), simulated for video files.
"""
import time
from html import escape

import streamlit as st

from core import camera, data, model, ui
from core.alerts import LEVEL_RANK, AlertEngine, level_of, nice, phrase, speed_of

SOURCES = {"PC camera": ":material/laptop:", "ESP cam": ":material/videocam:", "Video file": ":material/video_file:"}
HELP = {"PC camera": "The camera of the computer that runs the app", "ESP cam": "ESP32-CAM on Wi-Fi, address in Settings",
        "Video file": "A recorded drive, chosen in Settings"}
START = {"running": False, "trip": None, "t0": None, "engine": None, "limit": None, "limit_t": None, "alerts": [],
         "last_over": -1e9, "muted": False, "ended": None, "t": 0, "picture": None, "seen": 0,
         "kmh": None, "gps_t": None, "gps_at": 0, "gps_note": "waiting for the first fix"}
REFRESH = 0.3                                          # seconds between two refreshes of the video

user = data.current_user()
car = data.system(user["id"])
P, D = data.prefs(), data.detect_settings()
source = P["camera"] if P["camera"] in SOURCES else "PC camera"
L = st.session_state.setdefault("live", {})
for k, v in START.items():
    L.setdefault(k, v)
cam_source = {"PC camera": P["pc_cam"], "ESP cam": camera.esp_url(P["esp_url"]), "Video file": data.video_path(P["video"])}[source]
simulated = source == "Video file"                     # recordings: simulated speed; cameras: GPS
detector, fake, why = model.get_detector(model.car_model(car["model"]))
if fake:
    detector = None                                    # never invent signs on a real picture

head, pick = st.columns([1, 2.2], vertical_alignment="center")
head.html(ui.page_head("Live drive", f'{car["vehicle"]} · {car["plate"]} · {car["id"]}'))


# ---------------------------------------------------------------- actions
def switch_source(name):
    camera.stop(cam_source)
    data.set_pref("camera", name)
    L["seen"] = 0


def start():
    trip = data.start_trip(car["id"])
    L.update(running=True, trip=trip["id"], t0=time.time(), engine=AlertEngine(D["window"], D["need"], D["cooldown"]),
             limit=None, limit_t=None, alerts=[], last_over=-1e9, ended=None)


def stop():
    data.end_trip(L["trip"])
    L.update(running=False, ended={"trip": L["trip"], "secs": time.time() - L["t0"],
                                   "n": len([a for a in L["alerts"] if a["kind"] == "alert"])})


def toggle_mute():
    L["muted"] = not L["muted"]


def _alert(t, picture, **kw):
    """Save an alert (or missed-sign report) for this trip, with its picture as a JPEG."""
    rec = data.add_alert(system_id=car["id"], customer_id=car["customer_id"], trip_id=L["trip"],
                         snapshot=None if picture is None else camera.to_jpeg(picture), **kw)
    rec["t"] = t
    L["alerts"].append(rec)


def report_missed():
    _alert(L["t"], L["picture"], kind="missed", label=None, level="info")
    L["toast"] = "Saved. This moment will be labelled and used to retrain the model."


def speed_at(t):
    """km/h: simulated for videos, GPS otherwise (None = unknown)."""
    return data.gps_speed(int(t)) if simulated else L["kmh"]


def process(t, dets, picture):
    """One picture: confirm signs (3 of 5), save new alerts, keep the speed limit, check over speed."""
    L["t"], L["picture"] = t, picture
    for lab in L["engine"].update([d["label"] for d in dets], t):
        if lab not in P["classes"]:
            continue
        d = max((x for x in dets if x["label"] == lab), key=lambda x: x["conf"])
        box = {k: d[k] for k in ("cls_id", "label", "x1", "y1", "x2", "y2")}
        _alert(t, picture, label=lab, level=level_of(lab), conf=d["conf"], box=box)
        if speed_of(lab):
            L["limit"], L["limit_t"] = speed_of(lab), t
    v = speed_at(t)
    # 8 s to slow down for a new limit, then at most one warning every 20 s
    if v is not None and L["limit"] and v > L["limit"] + 5 and t - L["limit_t"] >= 8 and t - L["last_over"] >= 20:
        L["last_over"] = t
        _alert(t, picture, label="over speed", level="critical", speed=v, limit=L["limit"])


def look(cam, now):
    """The newest checked picture; during a trip each new one goes through the alert rules. None = no picture yet."""
    cam.detector, cam.conf = detector, D["conf"]
    result = cam.latest()
    if result is None:
        return None
    n, frame, dets, ms = result
    if L["running"] and n != L["seen"]:
        L["seen"] = n
        process(now - L["t0"], dets, frame)
    return {"frame": frame, "dets": dets, "ms": ms, "fps": cam.fps}


def read_gps(link):
    """The GPS report from static/live.js -> L["kmh"] and the status note."""
    g = link.gps or {}
    if g.get("t") != L["gps_t"]:
        L["gps_t"], L["gps_at"] = g.get("t"), time.time()
    if g.get("error"):
        L["kmh"], L["gps_note"] = None, g["error"]
    elif g.get("kmh") is None:
        L["kmh"], L["gps_note"] = None, "position found, no speed yet" if g else "waiting for the first fix"
    elif time.time() - L["gps_at"] > 6:
        L["kmh"], L["gps_note"] = None, "no fix for 6 s"
    else:
        L["kmh"], L["gps_note"] = g["kmh"], f'{g["kmh"]} km/h · ±{g["acc"]} m'


with pick, st.container(key="sources"):
    for col, (name, icon) in zip(st.columns(len(SOURCES), gap="small"), SOURCES.items()):
        col.button(name, icon=icon, key=f"src-{name.split()[0].lower()}", width="stretch", help=HELP[name],
                   type="primary" if name == source else "secondary", on_click=switch_source, args=(name,))


# ---------------------------------------------------------------- screen
def waiting_msg(cam):
    if source == "ESP cam":
        return f"Waiting for the ESP32-CAM at {cam.source}: {cam.status}. Its address is set in Settings."
    if source == "Video file":
        return f"Waiting for the video: {cam.status}."
    return f"Waiting for PC camera {cam.source}: {cam.status}."


def stage_html(now, cam, view, sound_on, voice_on):
    """The 16:9 video with boxes, banner, speed card and HUD chips drawn on top."""
    if not view:
        return ui.stage(None, pill="Waiting", speed_html=ui.speed_card(None, False), empty_msg=waiting_msg(cam), fullscreen=True)
    t = now - L["t0"] if L["running"] else 0
    url, dets = ui.data_url(camera.to_jpeg(view["frame"])), view["dets"]
    chips = [("fps", f'{view["fps"]:.1f}'), ("ms", f'{view["ms"]:.0f}' if detector else "–")]
    on = L["running"]
    trip_alerts = [a for a in L["alerts"] if a["kind"] == "alert"] if on else []
    recent = [a for a in trip_alerts if t - a["t"] < P["banner_s"]]
    top = min(recent, key=lambda a: (LEVEL_RANK[a["level"]], -a["t"])) if recent else None
    signals = "".join(ui.signal(a, phrase(a["label"], a.get("limit")), sound_on, voice_on, int(a["ts"].timestamp() * 1000))
                      for a in trip_alerts if t - a["t"] <= 2)
    return ui.stage(
        url, dets, live=on, pill="LIVE" if on else "Camera on", trip_clock=ui.clock(now - L["t0"]) if on else None, chips=chips,
        banner_html=ui.banner(top, fresh=t - top["t"] < REFRESH) if top else "",           # animate on the first refresh only
        speed_html=ui.speed_card(L["limit"], L["limit_t"] is not None and t - L["limit_t"] < REFRESH, speed_at(t),
                                 "simulated" if simulated else "GPS") if on else ui.speed_card(None, False),
        in_view=", ".join(f'{nice(d["label"])} {ui.pct(d["conf"])}' for d in dets) or "nothing", signals=signals, fullscreen=True)


def status_items(view, sound):
    """The status line under the video: (name, value, ok | warn | off)."""
    return [("Camera", f'{source} · {"live" if view else "waiting"}', "ok" if view else "warn"),
            ("Model", car["model"] if detector else "off · picture only", "ok" if detector else "warn"),
            ("Compute", f'{view["ms"]:.0f} ms a picture · {model.device()}' if view and detector else "–", "ok" if detector else "off"),
            ("GPS", "simulated", "warn") if simulated else ("GPS", L["gps_note"], "ok" if L["kmh"] is not None else "warn"),
            ("Sound", sound, "off" if L["muted"] else "ok")]


@st.fragment(run_every=REFRESH)
def live_panel():
    now = time.time()
    if L.get("toast"):
        st.toast(L.pop("toast"), icon=":material/flag:")
    read_gps(ui.live_link(gps=not simulated))
    cam = camera.get(cam_source)
    view = look(cam, now)
    if now - L.get("model_check", 0) > 3:                  # the admin gave this car another model: reload the page to use it
        L["model_check"] = now
        if data.system(user["id"])["model"] != car["model"]:
            st.rerun()
    sound_on, voice_on = P["sound"] and not L["muted"], P["voice"] and not L["muted"]
    sound = "muted" if L["muted"] else ("voice + beep" if voice_on else "beep" if sound_on else "off")
    col_stage, col_side = st.columns([3.2, 1.2], gap="medium")

    with col_stage:
        with st.container(key="stagebox"):                         # this box goes full screen (button on the video)
            st.html(stage_html(now, cam, view, sound_on, voice_on))
        st.html(ui.status_bar(status_items(view, sound)))
        if not detector:
            st.html(ui.note("<b>Sign detection is off: the camera picture is shown without boxes or alerts.</b> "
                            + (escape(why) if model.engine_available() else "The model engine is not installed in this Python. "
                               "Install it with <code>python -m pip install ultralytics</code> and restart the app."), "warn"))

    with col_side:
        with ui.panel("trip"):
            trip_alerts = [a for a in L["alerts"] if a["kind"] == "alert"]
            if L["running"]:
                ui.ph("This trip", L["trip"])
                secs = now - L["t0"]
            elif L["ended"]:
                ui.ph("Last trip", L["ended"]["trip"])
                secs = L["ended"]["secs"]
            else:
                ui.ph("No trip running")
                secs = 0
            st.html(f'<div class="trip"><div><b>{ui.clock(secs)[3:] if secs < 3600 else ui.clock(secs)}</b><span>duration</span></div>'
                    f'<div><b>{len(trip_alerts)}</b><span>alerts</span></div>'
                    f'<div><b>{len({a["label"] for a in trip_alerts if a["label"] != "over speed"})}</b><span>sign types</span></div></div>')
            with st.container(key="livectl"):
                if L["running"]:
                    st.button("End trip", on_click=stop, icon=":material/stop_circle:", width="stretch")
                else:
                    st.button("Start trip", type="primary", on_click=start, icon=":material/play_arrow:", width="stretch")
                c1, c2 = st.columns(2)
                c1.button("Unmute" if L["muted"] else "Mute", on_click=toggle_mute, width="stretch",
                          icon=":material/volume_up:" if L["muted"] else ":material/volume_off:")
                if c2.button("Day" if P["night"] else "Night", width="stretch",
                             icon=":material/light_mode:" if P["night"] else ":material/dark_mode:"):
                    data.set_pref("night", not P["night"])
                    st.rerun()
                st.button("Missed a sign?", on_click=report_missed, disabled=not L["running"], icon=":material/flag:",
                          width="stretch", help="Tap when the car passed a sign the system did not announce.")
        with ui.panel("feed"):
            ui.ph("Alerts on this trip", f"{len(trip_alerts)} total" if trip_alerts else "")
            st.html(ui.feed(list(reversed(L["alerts"]))[:6],
                            empty="Alerts will appear here as signs are confirmed." if L["running"] else "No trip running."))


live_panel()
