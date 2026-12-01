"""Settings: what each account may change (kept small on purpose). Every choice is saved in the database."""
import time
from datetime import datetime

import cv2
import streamlit as st

from core import camera, data, ui
from core.alerts import CLASSES, LEVELS, level_of, nice

user = data.current_user()
role = user["role"]
P, D = data.prefs(), data.detect_settings()
st.html(ui.page_head("Settings", {"car": "Camera, sound, screen and which signs this car announces.",
                                  "customer": "Your account and screen.",
                                  "admin": "Detection rules for every car, and your screen."}[role]))


def test_camera(source, name):
    """Wait up to 6 s for one picture from the camera; show it, or say why there is none."""
    cam = camera.get(source)
    for _ in range(60):
        result = cam.latest()
        if result:
            frame = result[1]
            st.image(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), width="stretch",
                     caption=f"{name} connected · {frame.shape[1]}×{frame.shape[0]} pixels")
            return
        time.sleep(0.1)
    st.error(f"No picture from {name}: {cam.status}.", icon=":material/videocam_off:")


left, right = st.columns(2, gap="large")

with left:
    with ui.panel("display"):
        ui.ph("Screen")
        night = st.toggle("Night driving mode (dark screen, less glare)", value=P["night"])
        if night != P["night"]:
            data.set_pref("night", night)
            st.rerun()
    st.space("small")

    if role == "car":
        with ui.panel("sound"):
            ui.ph("Alerts in the car")
            data.set_pref("sound", st.toggle("Beep on every alert", value=P["sound"]))
            data.set_pref("voice", st.toggle("Read alerts aloud (English)", value=P["voice"]))
            data.set_pref("banner_s", st.slider("Keep the alert banner on screen for", 2, 10, P["banner_s"], format="%d s"))
            if st.button("Play a test alert", icon=":material/volume_up:"):
                st.session_state.test_alert = int(time.time() * 1000)
            if st.session_state.get("test_alert"):
                t = st.session_state.test_alert
                st.html(ui.signal({"id": f"test{t}", "level": "warning"}, "Speed limit 50", P["sound"], P["voice"], t))
                st.caption("If you hear nothing: tap the page once, check the tablet volume, and that sound is not muted on the Live page.")
        st.space("small")
        with ui.panel("camera"):
            ui.ph("Camera", "for the picture-source buttons of Live drive")
            pc = st.selectbox("PC camera", [0, 1, 2, 3], index=P["pc_cam"],
                              format_func=lambda i: f"Camera {i}" + (" (built into the laptop)" if i == 0 else ""))
            data.set_pref("pc_cam", pc)
            esp = st.text_input("ESP32-CAM address", value=P["esp_url"], placeholder="192.168.4.1",
                                help="192.168.4.1 for the ESP's own Wi-Fi (Alama-Cam), "
                                     "or a full stream address such as http://192.168.4.1:81/stream").strip()
            data.set_pref("esp_url", esp)
            st.html(ui.note(f"The app reads the stream at <code>{camera.esp_url(esp)}</code>. Join the ESP's Wi-Fi "
                            "<b>Alama-Cam</b> (password <code>alama1234</code>) with this computer first. The firmware is in <code>esp32cam/</code>."))
            c1, c2 = st.columns(2)
            test_pc = c1.button("Test PC camera", icon=":material/laptop:", width="stretch")
            test_esp = c2.button("Test ESP cam", icon=":material/videocam:", width="stretch")
            if test_pc:
                test_camera(pc, f"PC camera {pc}")
            if test_esp:
                test_camera(camera.esp_url(esp), "the ESP32-CAM")

            up = st.file_uploader("Add a video of a drive (for the Video file button)", type=["mp4", "avi", "mov", "mkv"])
            if up is not None and st.session_state.get("video_saved") != up.file_id:     # save each upload once
                data.set_pref("video", data.save_video(up.name, up.getvalue()))
                st.session_state.video_saved = up.file_id
            vids = data.videos()
            if vids:
                chosen = data.prefs()["video"]
                video = st.selectbox("Video played by the Video file button", vids,
                                     index=vids.index(chosen) if chosen in vids else 0)
                data.set_pref("video", video)
                if st.button("Test video", icon=":material/video_file:"):
                    test_camera(data.video_path(video), f"the video {video}")
            else:
                st.caption("No video yet. Videos are kept in data/videos/.")

with right:
    if role == "car":
        with ui.panel("classes"):
            ui.ph("Signs this car announces", f'{len(P["classes"])} of {len(CLASSES)}')
            chosen = set()
            for lv in LEVELS:
                names = [c for c in CLASSES if level_of(c) == lv]
                chosen |= set(st.multiselect(f'{LEVELS[lv]["label"]} signs', names, default=[c for c in names if c in P["classes"]],
                                             format_func=nice, key=f"cls_{lv}"))
            data.set_pref("classes", [c for c in CLASSES if c in chosen])
            st.caption("Signs that are switched off are still drawn on the screen, but not announced.")
        st.space("small")
        s = data.system(user["id"])
        with ui.panel("me"):
            ui.ph("This system")
            st.html(f'<table class="tbl"><tr><td class="muted">System ID</td><td><b>{s["id"]}</b></td></tr>'
                    f'<tr><td class="muted">Vehicle</td><td>{s["vehicle"]} · {s["plate"]}</td></tr>'
                    f'<tr><td class="muted">Customer</td><td>{data.customer(s["customer_id"])["name"]}</td></tr>'
                    f'<tr><td class="muted">Model</td><td>{s["model"]} (chosen by your provider)</td></tr></table>')

    if role == "admin":
        with ui.panel("detect"):
            ui.ph("Detection rules", "apply to every car from its next trip")
            data.set_detect("conf", st.slider("Confidence threshold", 0.05, 0.95, D["conf"], 0.05,
                                              help="Boxes below this confidence are ignored."))
            data.set_detect("cooldown", st.slider("Do not repeat the same sign for", 0.0, 30.0, D["cooldown"], 1.0, format="%.0f s"))
            st.html(ui.note(f'A sign becomes an alert when it is seen in <b>{D["need"]} of the last {D["window"]} frames</b>. '
                            "This removes one-frame mistakes without delaying real alerts by more than a fraction of a second."))

    if role in ("customer", "admin"):
        st.space("small")
        with ui.panel("pw"):
            ui.ph("Change my password")
            with st.form("pw", clear_on_submit=True, border=False):
                old = st.text_input("Current password", type="password")
                n1 = st.text_input("New password (at least 8 characters)", type="password")
                n2 = st.text_input("Repeat new password", type="password")
                if st.form_submit_button("Change password", type="primary"):
                    if len(n1) < 8:
                        st.error("The new password is too short.")
                    elif n1 != n2:
                        st.error("The two new passwords are different.")
                    elif not data.change_password(user["id"], old, n1):
                        st.error("The current password is wrong.")
                    else:
                        st.success(f"Password changed ({datetime.now():%H:%M}).")
