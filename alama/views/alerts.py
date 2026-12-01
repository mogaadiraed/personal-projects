"""Alert history: every confirmed sign, over-speed warning and "missed sign" report, with its snapshot."""
from collections import Counter
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from core import data, ui
from core.alerts import nice

user = data.current_user()
role = user["role"]
systems = data.visible_systems(user)
sys_by = {s["id"]: s for s in systems}
customers = {c["id"]: c for c in data.customers()}
alerts = data.alerts_for(user)
trips = data.trips_for(user)
LEVEL_PILLS = ["Critical", "Warning", "Info", "Missed reports"]
CAN_DELETE = role != "car"      # a driver must not erase alerts (for example their own over-speed warnings)
if st.session_state.get("alert_toast"):
    st.toast(st.session_state.pop("alert_toast"), icon=":material/delete_forever:")

if role == "car":
    sub = f'Every alert of {sys_by[user["id"]]["vehicle"]} ({user["id"]}). Mark wrong ones so the model can be retrained.'
elif role == "customer":
    sub = f"All alerts of your {len(systems)} cars. Filter by car, day, sign or level."
else:
    sub = "All alerts of all customers."
st.html(ui.page_head("Alerts", sub))


def car_name(sid):
    """Text in the Car filter: 'Van 1 · SYS-0001-01' (+ the customer for the admin); '*' means every car."""
    if sid == "*":
        return "All cars"
    s = sys_by[sid]
    return f'{s["vehicle"]} · {sid}' + (f' ({customers[s["customer_id"]]["name"]})' if role == "admin" else "")


def car_label(a):
    s = sys_by.get(a["system_id"])
    return f'{s["vehicle"]} · {s["id"]}' if s else a["system_id"]


def ask_delete(alert_id):
    """Delete button: the card asks "Delete for ever?" (alert_id None = Cancel)."""
    st.session_state.confirm_delete = alert_id


def delete(alert_id):
    data.delete_alert(alert_id)
    st.session_state.confirm_delete = None
    st.session_state.alert_toast = "Deleted for ever: the alert and its picture."


def frame_url(a):
    """Sample alerts show their demo frame; camera alerts show the snapshot saved in the database."""
    if a["frame"]:
        return f'app/static/demo/{a["frame"]}.jpg'
    jpg = data.snapshot(a["id"])
    return ui.data_url(jpg) if jpg else ""


# ---------------------------------------------------------------- filters (one column each)
today = date.today()
with ui.panel("filters"):
    cols = iter(st.columns([1.1, 1.3, 1.9, 1.3] if role != "car" else [1.1, 1.9, 1.5]))
    rng = next(cols).date_input("Days", value=(today - timedelta(days=6), today), min_value=today - timedelta(days=60),
                                max_value=today, format="DD/MM/YYYY")
    pick_sys = "*"
    if role != "car":
        opts = sorted(sys_by, key=lambda x: (sys_by[x]["customer_id"], x)) if role == "admin" else list(sys_by)
        if st.session_state.get("f_car") not in ["*"] + opts:
            st.session_state.f_car = "*"
        pick_sys = next(cols).selectbox("Car", ["*"] + opts, format_func=car_name, key="f_car")
    levels = next(cols).pills("Level", LEVEL_PILLS, selection_mode="multi", default=LEVEL_PILLS) or []
    signs = next(cols).multiselect("Sign", sorted({a["label"] for a in alerts if a["label"]}, key=nice),
                                   format_func=nice, placeholder="All signs")

days = list(rng) if isinstance(rng, (list, tuple)) else [rng]   # while picking a range, Streamlit may return one day
d0, d1 = (days[0], days[-1]) if days else (today, today)
want = {lv.lower() for lv in levels}                            # e.g. {"critical", "info", "missed reports"}


def keep(a):
    if not d0 <= a["ts"].date() <= d1 or pick_sys not in ("*", a["system_id"]):
        return False
    if a["kind"] == "missed":
        return "missed reports" in want and not signs
    return a["level"] in want and (not signs or a["label"] in signs)


rows = sorted([a for a in alerts if keep(a)], key=lambda a: a["ts"], reverse=True)
trip_ids = {a["trip_id"] for a in rows}
real = [a for a in rows if a["kind"] == "alert"]
top = Counter(a["label"] for a in real if a["label"] != "over speed").most_common(1)

# ---------------------------------------------------------------- summary
st.html(ui.ktiles([
    (len(real), "alerts", f"{d0:%d %b} to {d1:%d %b}"),
    (sum(a["level"] == "critical" for a in real), "critical", "no entry + over speed"),
    (sum(a["label"] == "over speed" for a in real), "over-speed warnings"),
    (len(trip_ids), "trips"),
    (nice(top[0][0]) if top else "–", "most seen sign", f"{top[0][1]} times" if top else ""),
    (sum(a["feedback"] == "wrong" for a in real) + sum(a["kind"] == "missed" for a in rows), "to fix for retraining",
     "wrong + missed"),
]))
st.space("small")

# ---------------------------------------------------------------- results
df = pd.DataFrame([{
    "time": a["ts"].strftime("%Y-%m-%d %H:%M:%S"), "car": a["system_id"], "trip": a["trip_id"],
    "type": "missed sign report" if a["kind"] == "missed" else ("over speed" if a["label"] == "over speed" else "sign"),
    "sign": nice(a["label"]), "level": a["level"] if a["kind"] == "alert" else "",
    "confidence": a["conf"], "speed_kmh": a["speed"], "limit_kmh": a["limit"], "feedback": a["feedback"] or "",
} for a in rows])

h1, h2, h3, *h4 = st.columns([2.1, 1.2, 1, 1.3] if role == "admin" else [2.4, 1.2, 1], vertical_alignment="center")
h1.html(f'<div class="ph">{len(rows)} results <span></span></div>')
view = h2.segmented_control("View", ["Cards", "Table"], default="Cards", label_visibility="collapsed", key="hist_view")
h3.download_button("Export CSV", df.to_csv(index=False).encode(), file_name="alama_alerts.csv", mime="text/csv",
                   icon=":material/download:", width="stretch", disabled=df.empty)
if role == "admin":                  # the provider retrains the model: the pictures to label again, for Roboflow
    fix = data.to_relabel(rows)
    h4[0].download_button(f"Retraining ZIP ({len(fix)})", lambda: data.retraining_zip(fix), file_name="alama_retraining.zip",
                          mime="application/zip", icon=":material/model_training:", width="stretch", disabled=not fix,
                          help="Alerts marked Wrong and missed-sign reports in these filters: images + YOLO labels + review.csv")

if not rows:
    st.html(ui.note("No alerts match these filters. Try more days or fewer filters."))
elif view == "Table":
    st.dataframe(df, hide_index=True, width="stretch", height=520,
                 column_config={"confidence": st.column_config.ProgressColumn("confidence", min_value=0, max_value=1, format="percent")})
else:
    n = st.session_state.setdefault("hist_n", 12)          # cards shown; "Show more" adds 12
    grid = st.columns(3, gap="medium")
    for k, a in enumerate(rows[:n]):
        with grid[k % 3]:
            st.html(ui.alert_card(a, frame_url(a), car_label(a)))
            if st.session_state.get("confirm_delete") == a["id"]:          # second step: are you sure?
                st.html(ui.note("<b>Delete this alert and its picture for ever?</b> This cannot be undone.", "danger"))
                yes, no = st.columns(2)
                yes.button("Delete for ever", key=f"yes{a['id']}", type="primary", icon=":material/delete_forever:",
                           width="stretch", on_click=delete, args=(a["id"],))
                no.button("Cancel", key=f"no{a['id']}", width="stretch", on_click=ask_delete, args=(None,))
            elif a["kind"] == "alert" or CAN_DELETE:
                row = st.columns([1, 1, 0.55] if CAN_DELETE else [1, 1])
                if a["kind"] == "alert":                     # Correct / Wrong buttons, the chosen one is highlighted
                    for col, (text, value) in zip(row, [("Correct", "ok"), ("Wrong", "wrong")]):
                        on = a["feedback"] == value
                        col.button(text + (" ✓" if on else ""), key=f"{value}{a['id']}", width="stretch",
                                   type="primary" if on else "secondary", on_click=data.set_feedback, args=(a["id"], value))
                if CAN_DELETE:
                    row[-1].button(":material/delete:", key=f"del{a['id']}", width="stretch", on_click=ask_delete,
                                   args=(a["id"],), help="Delete this alert and its picture for ever")
            st.space("small")
    if n < len(rows) and st.columns(3)[1].button(f"Show more ({len(rows) - n} left)", width="stretch"):
        st.session_state.hist_n = n + 12
        st.rerun()

# ---------------------------------------------------------------- trips
with st.expander(f"Trips in this period ({len(trip_ids)})", icon=":material/route:"):
    tr = [t for t in trips if t["id"] in trip_ids or (d0 <= t["start"].date() <= d1 and pick_sys in ("*", t["system_id"]))]
    st.dataframe(pd.DataFrame([{
        "trip": t["id"], "car": t["system_id"], "start": t["start"].strftime("%a %d %b %H:%M"),
        "duration_min": round(((t["end"] or datetime.now()) - t["start"]).total_seconds() / 60),
        "alerts": sum(a["trip_id"] == t["id"] and a["kind"] == "alert" for a in alerts),
        "status": "driving" if not t["end"] else "done",
    } for t in sorted(tr, key=lambda t: t["start"], reverse=True)]), hide_index=True, width="stretch")
