"""UI: the Alama look. HTML pieces (16:9 stage, banner, cards, sign pictograms), the theme and the sidebar.

The CSS (static/style.css, static/night.css) and the sound/voice script (static/audio.js) are read from files.
static/live.js is the browser side of the Live page (GPS speed, full screen), see live_link().
"""
import base64
from datetime import datetime
from html import escape
from functools import lru_cache
from pathlib import Path

import streamlit as st

from . import data
from .alerts import LEVELS, nice, speed_of

STATIC = Path(__file__).resolve().parent.parent / "static"
CSS, NIGHT_CSS, AUDIO_JS, LIVE_JS = ((STATIC / f).read_text(encoding="utf-8") for f in ("style.css", "night.css", "audio.js", "live.js"))
LIVE = st.components.v2.component("alama_live", js=LIVE_JS)   # registered once; mounted by live_link()
PAL = ["#2F6BFF", "#00A6C8", "#6C5CE7", "#0F9D6E", "#E8A31A", "#E5484D", "#0E7490", "#C2410C", "#4F46E5", "#0891B2"]  # box colours, as app.js
HUD_ZONES = [(0, 0, 0.37, 0.14), (0.66, 0, 1, 0.14)]   # where the top HUD chips sit: box tags avoid these


# =============================================================== small helpers
def pct(x):
    return f"{x * 100:.0f}%"


def data_url(jpg):
    """JPEG bytes -> a data: address an <img> can show (camera pictures and alert snapshots)."""
    return "data:image/jpeg;base64," + base64.b64encode(jpg).decode()


def _time(dt, fmt):
    return dt.strftime(fmt) if dt else "–"


def ago(dt):
    if not dt:
        return "never"
    s = (datetime.now() - dt).total_seconds()
    if s < 90:
        return "just now"
    if s < 3600:
        return f"{s // 60:.0f} min ago"
    return f"{s // 3600:.0f} h ago" if s < 86400 else f"{s // 86400:.0f} days ago"


def clock(seconds):
    s = int(max(0, seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def page_head(title, sub=""):
    return f'<header class="page-head"><h1>{escape(title)}</h1>{f"<p>{escape(sub)}</p>" if sub else ""}</header>'


def note(html, kind=""):
    return f'<div class="note {kind}">{html}</div>'


def level_pill(level):
    return f'<span class="lvl {level}">{LEVELS[level]["label"]}</span>'


def title_of(a):
    if a.get("kind") == "missed":
        return "Missed sign reported"
    if a["label"] == "over speed":
        return f"Over speed: {a['speed']} in a {a['limit']} zone" if a.get("speed") else "Over speed"
    return nice(a["label"])


# =============================================================== sign pictograms (simplified, 40x40 SVG)
RED, BLUE, INK = "#e0383f", "#1d5fd6", "#111"
RING = f'<circle cx="20" cy="20" r="16.5" fill="#fff" stroke="{RED}" stroke-width="5"/>'
TRI = f'<path d="M20 4.5L36.5 34h-33z" fill="#fff" stroke="{RED}" stroke-width="3.5" stroke-linejoin="round"/>'
TRUCK = (f'<rect x="9" y="15" width="14" height="9" rx="1" fill="{INK}"/><path d="M23 18h4.5l3 3v3H23z" fill="{INK}"/>'
         f'<circle cx="13.5" cy="25.5" r="2.3" fill="{INK}"/><circle cx="26.5" cy="25.5" r="2.3" fill="{INK}"/>')
NUM = '<text x="{x}" y="{y}" text-anchor="middle" font-family="Arial,Helvetica,sans-serif" font-weight="800" font-size="{fs}" fill="{c}">{t}</text>'
PARK = f'<rect x="3" y="3" width="34" height="34" rx="7" fill="{BLUE}"/>' + NUM.format(x=20, y=28.5, fs=22, c="#fff", t="P")
BLUE_RING = f'<circle cx="20" cy="20" r="16.5" fill="{BLUE}" stroke="{RED}" stroke-width="5"/>'
ICONS = {
    "STOP": f'<path d="M12.7 1.5h14.6L38.5 12.7v14.6L27.3 38.5H12.7L1.5 27.3V12.7z" fill="{RED}"/>'
        '<path d="M13.7 4.1h12.6l9.6 9.6v12.6l-9.6 9.6H13.7l-9.6-9.6V13.7z" fill="none" stroke="#fff" stroke-width="1.4"/>'
        + NUM.format(x=20, y=23.9, fs=10.5, c="#fff", t="STOP"),
    "give way": f'<path d="M4 8h32L20 35z" fill="#fff" stroke="{RED}" stroke-width="4" stroke-linejoin="round"/>',
    "no entry": f'<circle cx="20" cy="20" r="18" fill="{RED}"/><rect x="8" y="16.5" width="24" height="7" rx="1.5" fill="#fff"/>',
    "no parking": BLUE_RING + f'<path d="M9.5 9.5L30.5 30.5" stroke="{RED}" stroke-width="4.5"/>',
    "no stopping": BLUE_RING + f'<path d="M9.5 9.5L30.5 30.5M30.5 9.5L9.5 30.5" stroke="{RED}" stroke-width="4.5"/>',
    "no trucks": RING + TRUCK,
    "no vehicles carrying dangerous goods": RING + TRUCK + '<rect x="12.5" y="17" width="7" height="4.5" fill="#f08c00"/>',
    "no vehicles carrying explosives": RING + TRUCK + '<path d="M16 15.5l2.6 3.6-2.6 3.6-2.6-3.6z" fill="#f08c00"/>',
    "no vehicles carrying water pollutants": RING + TRUCK + '<path d="M16 15.8c1.8 2.4 2.6 3.6 2.6 4.6a2.6 2.6 0 0 1-5.2 0c0-1 .8-2.2 2.6-4.6z" fill="#38a3ff"/>',
    "parking zone": PARK,
    "pay parking zone": PARK + f'<circle cx="30" cy="10" r="4.5" fill="#ffd23f" stroke="{BLUE}" stroke-width="1.5"/>',
    "pedestrian crossing ahead": TRI + f'<circle cx="20.5" cy="14.5" r="2.1" fill="{INK}"/>'
        f'<path d="M20.3 17.3l-1.6 6M18.7 23.3l-2.6 4.6M18.7 23.3l3.4 4.2M20 18.6l3.4 2.6M19.8 18.8l-3 2.2" stroke="{INK}" stroke-width="1.9" stroke-linecap="round" fill="none"/>'
        f'<path d="M11 30.6h18" stroke="{INK}" stroke-width="1.6" stroke-dasharray="2.4 1.6"/>',
    "road works": TRI + f'<circle cx="17.2" cy="15" r="2" fill="{INK}"/>'
        f'<path d="M17 17.5l1.6 5.5-2.6 5M18.6 23l3.2 4.8M17.4 18.6l5.6 1.6 2.6 5.2" stroke="{INK}" stroke-width="1.9" stroke-linecap="round" fill="none"/>'
        f'<path d="M23.5 29.6q3.6-5 7.6 0z" fill="{INK}"/>',
    "roundabout": f'<circle cx="20" cy="20" r="18" fill="{BLUE}"/><circle cx="20" cy="20" r="8.5" fill="none" stroke="#fff" stroke-width="3"/>'
        + "".join(f'<path d="M20.5 7.3l-5.2 4.2 5.2 4.2z" fill="#fff" transform="rotate({a} 20 20)"/>' for a in (0, 120, 240)),
    "turn right": f'<circle cx="20" cy="20" r="18" fill="{BLUE}"/><path d="M14 31V21.5a5.5 5.5 0 0 1 5.5-5.5H25" stroke="#fff" stroke-width="3.6" fill="none" stroke-linecap="round"/>'
        '<path d="M24 10.5l7.5 5.5-7.5 5.5z" fill="#fff"/>',
}
LOGO = ('<rect x="1" y="1" width="42" height="42" rx="14" fill="#fff"/>'
        '<path d="M11.5 29.5A12.5 12.5 0 1 1 32.5 29.5" stroke="#0A1F4D" stroke-width="4.2" fill="none" stroke-linecap="round"/>'
        '<path d="M22 24.5L28.5 14" stroke="#2F6BFF" stroke-width="4.2" fill="none" stroke-linecap="round"/><circle cx="22" cy="25.5" r="3.4" fill="#2F6BFF"/>')


def svg_img(inner, size, box=40, cls="sg"):
    """st.html removes inline <svg>, so pictograms are sent as <img> with the SVG inside a data URI."""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {box} {box}" width="{size}" height="{size}">{inner}</svg>'
    return f'<img class="{cls}" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}" width="{size}" height="{size}" alt="">'


@lru_cache(maxsize=256)
def _speed_num(n):
    """The number inside a speed sign; 3 digits (100) get a smaller font so they fit in the ring."""
    small = len(str(n)) > 2
    return NUM.format(x=20, y=24.3 if small else 25.5, fs=11 if small else 15, c=INK, t=n)


def sign_icon(label, size=40, limit=None):
    if label == "over speed":    # speed sign with a red "!" badge
        inner = (RING + _speed_num(limit or "!")
                 + '<circle cx="32" cy="32" r="7" fill="#d8434b" stroke="#fff" stroke-width="2"/>' + NUM.format(x=32, y=35.6, fs=10, c="#fff", t="!"))
    elif label is None:          # missed-sign report
        inner = ('<circle cx="20" cy="20" r="17" fill="#fff0cf" stroke="#d98a00" stroke-width="2.5" stroke-dasharray="4 3"/>'
                 + NUM.format(x=20, y=27, fs=20, c="#8a5600", t="?"))
    elif speed_of(label):
        inner = RING + _speed_num(speed_of(label))
    else:
        inner = ICONS.get(label, RING + NUM.format(x=20, y=26, fs=16, c=INK, t="?"))
    return svg_img(inner, size)


# =============================================================== the 16:9 stage (live view)
def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _boxes_html(dets, pad=0.004):
    """Coloured boxes with a 'Sign 85%' tag. The tag goes above the box, or below it when it would hit the top edge,
    the HUD chips or another tag; near the right edge it grows to the left."""
    html, taken = "", list(HUD_ZONES)
    for d in dets:
        x1, y1, x2, y2 = max(0, d["x1"] - pad), max(0, d["y1"] - pad), min(1, d["x2"] + pad), min(1, d["y2"] + pad)
        text = escape(nice(d["label"])) + (f' {pct(d["conf"])}' if "conf" in d else "")
        w, h = len(text) * 0.0072 + 0.012, 0.045               # rough tag size, as a share of the stage
        right = x1 + w > 0.97
        lx = x2 - w if right else x1
        above = (lx, y1 - h, lx + w, y1)
        below = y1 - h < 0.02 or any(_overlap(above, t) for t in taken)
        taken.append((lx, y2, lx + w, y2 + h) if below else above)
        cls = ("below " if below else "") + ("r" if right else "")
        html += (f'<div class="bx" style="left:{x1 * 100:.2f}%;top:{y1 * 100:.2f}%;width:{(x2 - x1) * 100:.2f}%;height:{(y2 - y1) * 100:.2f}%;'
                 f'--c:{PAL[d["cls_id"] % len(PAL)]}"><span class="{cls.strip()}">{text}</span></div>')
    return html


def banner(alert, fresh):
    """The big alert on the video; `fresh` plays the drop-in animation."""
    lvl = alert["level"]
    sub = (f'Your speed {alert["speed"]} km/h · limit {alert["limit"]}' if alert["label"] == "over speed"
           else f'confirmed in 3 of 5 frames · {pct(alert["conf"])}')
    return (f'<div class="banner {lvl}{" enter" if fresh else ""}"><div class="bi">{sign_icon(alert["label"], 46, alert.get("limit"))}</div>'
            f'<div><div class="bt">{escape(title_of(alert))}</div><div class="bs">{LEVELS[lvl]["label"]} · {escape(sub)}</div></div></div>')


def speed_card(limit, fresh, speed=None, how="simulated"):
    """Round speed sign + text, bottom left of the video; turns red when the speed is over limit + 5.
    speed: km/h from the tablet's GPS (how="GPS") or the simulated drive (how="simulated"); None = not known yet."""
    gps = f'<div class="gps">Speed <b>{speed}</b> km/h <span>{how}</span></div>' if speed is not None else ""
    if not limit:
        return ('<div class="speedbox"><div class="sign none">–</div><div class="txt"><div class="big">No speed limit yet</div>'
                f'<div class="sub">Shown once a limit is seen in 3 of 5 frames</div>{gps}</div></div>')
    over = speed is not None and speed > limit + 5
    return (f'<div class="speedbox"><div class="sign{" pop" if fresh else ""}{" d3" if limit >= 100 else ""}">{limit}</div>'
            f'<div class="txt{" over" if over else ""}"><div class="big">Limit {limit} km/h</div>'
            f'<div class="sub">{"Slow down" if over else "Confirmed over several frames"}</div>{gps}</div></div>')


FULLSCREEN = ('<button type="button" class="fsbtn" data-alama-fs="1" title="Full screen" aria-label="Full screen">'
              + svg_img('<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" stroke="#fff" stroke-width="2.4" fill="none" '
                        'stroke-linecap="round" stroke-linejoin="round"/>', 20, box=24, cls="in")
              + svg_img('<path d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5" stroke="#fff" stroke-width="2.4" fill="none" '
                        'stroke-linecap="round" stroke-linejoin="round"/>', 20, box=24, cls="out") + "</button>")


def stage(frame_url=None, dets=(), *, live=False, pill="Standby", trip_clock=None, chips=(), banner_html="",
          speed_html="", in_view="", empty_msg="", signals="", fullscreen=False):
    """The 16:9 video with everything drawn on top: boxes, HUD chips, banner, speed card, 'In view'.
    fullscreen=True adds the full-screen button (static/live.js; the page puts the stage in st.container(key="stagebox"))."""
    img = f'<img class="frame" src="{frame_url}" alt="">' if frame_url else ""
    clock_chip = f'<span class="hudchip">Trip <b>{trip_clock}</b></span>' if trip_clock else ""
    chips_html = "".join(f'<span class="hudchip"><b>{escape(str(v))}</b> {escape(k)}</span>' for k, v in chips)
    view = f'<div class="hud hud-br"><span class="hudchip wide">In view: <b>{escape(in_view)}</b></span></div>' if in_view else ""
    empty = f'<div class="empty">{escape(empty_msg)}</div>' if empty_msg else ""
    return (f'<div class="monitor"><div class="stage{" live" if live else ""}">{img}{_boxes_html(dets)}'
            f'<div class="hud hud-tl"><span class="livepill"><i></i><em>{escape(pill)}</em></span>{clock_chip}</div>'
            f'<div class="hud hud-tr">{chips_html}{FULLSCREEN if fullscreen else ""}</div>{banner_html}<div class="hud hud-bl">{speed_html}</div>{view}{empty}{signals}</div></div>')


def signal(alert, say, sound, voice, ts_ms):
    """Invisible marker that static/audio.js watches: beep + voice once per alert id."""
    return (f'<span data-alama-alert="1" data-id="{alert["id"]}" data-level="{alert["level"]}" data-say="{escape(say)}" '
            f'data-sound="{1 if sound else 0}" data-voice="{1 if voice else 0}" data-ts="{ts_ms}" hidden></span>')


def _ignore():
    pass


def live_link(gps):
    """Mount static/live.js (hidden). gps: switch the GPS on or off. Returns .gps {kmh, acc, t} or {error}."""
    with st.container(key="livelink"):
        return LIVE(key="alama-live", data={"gps": gps}, on_gps_change=_ignore)


def status_bar(items):
    """items: (name, value, state) with state ok | warn | off"""
    return '<div class="statusbar">' + "".join(
        f'<span><i class="dot {state}"></i>{escape(n)} <b>{escape(v)}</b></span>' for n, v, state in items) + "</div>"


def feed(alerts, empty="No alerts yet on this trip."):
    """The alert list beside the video."""
    if not alerts:
        return f'<div class="feed"><div class="muted small">{escape(empty)}</div></div>'
    rows = ""
    for a in alerts:
        conf = f' · {pct(a["conf"])}' if a.get("conf") else ""
        rows += (f'<div class="it">{sign_icon(a["label"], 36, a.get("limit"))}<div><b>{escape(title_of(a))}</b>'
                 f'<div class="small muted">{level_pill(a["level"])} {_time(a["ts"], "%H:%M:%S")}{conf}</div></div></div>')
    return f'<div class="feed">{rows}</div>'


# =============================================================== cards and tiles (Alerts, Fleet, Admin, Model lab)
def ktiles(items):
    """items: (value, label) or (value, label, sub). Text values (e.g. a sign name) get a smaller font."""
    out = ""
    for v, k, *sub in items:
        is_text = isinstance(v, str) and not any(ch.isdigit() for ch in v) and v != "–"
        out += (f'<div class="kt"><b{" class=txt" if is_text else ""}>{escape(str(v))}</b><span>{escape(k)}</span>'
                f'{f"<small>{escape(sub[0])}</small>" if sub and sub[0] else ""}</div>')
    return f'<div class="ktiles">{out}</div>'


def _loupe(url, b):
    """Magnified view of the sign: the same photo as a background, zoomed and shifted onto the box."""
    cx, cy = (b["x1"] + b["x2"]) / 2, (b["y1"] + b["y2"]) / 2
    rw = min(0.5, max(0.03, max(b["x2"] - b["x1"], (b["y2"] - b["y1"]) * 9 / 16) / 0.55))   # zoom window width (0..1)
    rh = rw * 16 / 9
    px = min(1, max(0, (cx - rw / 2) / (1 - rw))) * 100
    py = min(1, max(0, (cy - rh / 2) / (1 - rh))) * 100
    return (f'<div class="loupe" style="background-image:url({url});background-size:{100 / rw:.1f}% {100 / rh:.1f}%;'
            f'background-position:{px:.1f}% {py:.1f}%"></div>')


def alert_card(a, frame_url, car_label):
    """One alert in the history: snapshot + zoom on the sign, title, level, time, car, feedback badge."""
    b, missed = a.get("box"), a.get("kind") == "missed"
    shot = f'<img src="{frame_url}" loading="lazy" alt="">' + (_boxes_html([b]) + _loupe(frame_url, b) if b else "")
    fb = ('<span class="badge missed">Needs labelling</span>' if missed else
          {"ok": '<span class="badge ok">Marked correct</span>', "wrong": '<span class="badge wrong">Marked wrong</span>'}.get(a.get("feedback"), ""))
    conf = f' · {pct(a["conf"])}' if a.get("conf") else ""
    return (f'<div class="acard lv-{a["level"]}"><div class="shot">{shot}</div><div class="meta">'
            f'<div class="row1">{sign_icon(a["label"], 34, a.get("limit"))}<div><b>{escape(title_of(a))}</b>'
            f'<div class="small">{"" if missed else level_pill(a["level"])}{conf}</div></div></div>'
            f'<div class="row2"><span>{_time(a["ts"], "%a %d %b")}, {_time(a["ts"], "%H:%M")}</span><span>{escape(car_label)}</span></div>'
            f'<div class="row3">{fb}<span class="muted">{escape(a.get("trip_id") or "")}</span></div></div></div>')


def car_card(s, n_today, last, trip_live):
    """One car on the Fleet page: status, alerts today, last seen, model, last alert."""
    if not s["active"]:
        state, txt = "off", "Deactivated"
    elif s["online"]:
        state, txt = "ok", "Driving" if trip_live else "Online"
    else:
        state, txt = "off", "Offline"
    last_html = (f'{sign_icon(last["label"], 26, last.get("limit"))}<span>{escape(title_of(last))}</span>'
                 f'<span class="muted">{ago(last["ts"])}</span>') if last else '<span class="muted">No alerts yet</span>'
    return (f'<div class="car"><div class="car-h"><div><b>{escape(s["vehicle"])}</b><span>{escape(s["plate"])} · {s["id"]}</span></div>'
            f'<span class="state {state}"><i class="dot {state}"></i>{txt}</span></div>'
            f'<div class="car-f"><div><small>Alerts today</small><b>{n_today}</b></div>'
            f'<div><small>Last seen</small><b>{"now" if s["online"] else ago(s["last_seen"])}</b></div>'
            f'<div><small>Model</small><b>{escape(s["model"])}</b></div></div><div class="car-last">{last_html}</div></div>')


# =============================================================== theme, sidebar, panels
def brand(sub="Tunisian road signs"):
    return f'<div class="brand">{svg_img(LOGO, 42, box=44, cls="logo")}<div><b>Alama</b><span>{escape(sub)}</span></div></div>'


def inject(night=False):
    """Theme CSS (+ night colours) and the sound/voice script, added on every page."""
    st.html(f"<style>{CSS}{NIGHT_CSS if night else ''}</style>")
    with st.container(key="alama-agent"):
        st.html(f"<script>{AUDIO_JS}</script>", unsafe_allow_javascript=True)


def sidebar(user, pages, current, account_line, model_line):
    """Navy rail: logo, the role's pages (current one highlighted), who is signed in, Sign out."""
    with st.sidebar:
        st.html(brand())
        for i, p in enumerate(pages):
            with st.container(key=f"nav{'on' if p.title == current.title else 'off'}{i}"):
                st.page_link(p, label=p.title, icon=p.icon, width="stretch")
        st.html(f'<div class="who"><span class="role">{data.ROLE_LABEL[user["role"]]}</span><b>{escape(user["id"])}</b>'
                f'<span>{escape(account_line)}</span><small>Model: {escape(model_line)}</small></div>')
        if st.button("Sign out", icon=":material/logout:", width="stretch", key="signout"):
            data.logout()
            st.rerun()
        st.html('<div class="rail-note">Beta · saved in data/alama.db</div>')


def panel(key):
    """A white rounded panel (CSS: [class*="st-key-panel"])."""
    return st.container(key=f"panel-{key}")


def ph(title, right=""):
    """Panel heading with an optional grey note on the right."""
    st.html(f'<div class="ph">{escape(title)}<span class="muted small">{escape(right)}</span></div>')
