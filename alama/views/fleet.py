"""Fleet overview for a customer: their cars, what is happening now, and the last 7 days."""
from collections import Counter
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from core import data, ui
from core.alerts import nice

user = data.current_user()
cust = data.customer(user["customer_id"])
cars = data.systems_of(cust["id"])
alerts = [a for a in data.alerts_for(user) if a["kind"] == "alert"]
trips = data.trips_for(user)
night = data.prefs()["night"]
INK, GRID = ("#93a6d3", "#1f3468") if night else ("#5e6e94", "#e6ecfa")

st.html(ui.page_head("Fleet", f'{cust["name"]} · {cust["id"]} · {len(cars)} car systems'))

today = date.today()
week = [today - timedelta(days=i) for i in range(6, -1, -1)]
a_today = [a for a in alerts if a["ts"].date() == today]
a_week = [a for a in alerts if a["ts"].date() >= week[0]]
top = Counter(a["label"] for a in a_week if a["label"] != "over speed").most_common(1)
active = [c for c in cars if c["active"]]
st.html(ui.ktiles([
    (f'{sum(c["online"] for c in active)} / {len(active)}', "cars online now"),
    (len(a_today), "alerts today"),
    (sum(a["level"] == "critical" for a in a_today), "critical today", "no entry + over speed"),
    (sum(t["start"].date() >= week[0] for t in trips), "trips in 7 days"),
    (nice(top[0][0]) if top else "–", "most seen sign (7 days)"),
]))
st.space("small")

# ---------------------------------------------------------------- one card per car
grid = st.columns(3, gap="medium")
for k, c in enumerate(cars):
    mine = [a for a in alerts if a["system_id"] == c["id"]]
    last = max(mine, key=lambda a: a["ts"]) if mine else None
    live = any(t["system_id"] == c["id"] and not t["end"] for t in trips)
    with grid[k % 3]:
        st.html(ui.car_card(c, sum(a["ts"].date() == today for a in mine), last, live))
        if st.button("See alerts", key=f"see{c['id']}", icon=":material/notifications:", width="stretch"):
            st.session_state.f_car = c["id"]
            st.switch_page("views/alerts.py")
        st.space("small")

# ---------------------------------------------------------------- last 7 days
def axis(**kw):
    return alt.Axis(labelColor=INK, titleColor=INK, gridColor=GRID, domain=False, ticks=False, labelFont="Figtree", **kw)


def show(chart):
    """Draw a chart in the page style: 230 px high, transparent, no frame."""
    st.altair_chart(chart.properties(height=230, background="transparent").configure_view(stroke=None), theme=None, width="stretch")


c1, c2 = st.columns([1.15, 1], gap="medium")
with c1, ui.panel("perday"):
    ui.ph("Alerts per day", "last 7 days · all cars")
    per_day = pd.DataFrame({"Day": [d.strftime("%a %d") for d in week], "Alerts": [sum(a["ts"].date() == d for a in alerts) for d in week]})
    show(alt.Chart(per_day).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=28, color="#2f6bff").encode(
        x=alt.X("Day:N", sort=None, title=None, axis=axis(labelAngle=0, grid=False)),
        y=alt.Y("Alerts:Q", title=None, axis=axis(tickMinStep=1, grid=True, tickCount=4)), tooltip=["Day:N", "Alerts:Q"]))
with c2, ui.panel("topsigns"):
    ui.ph("Signs seen most", "last 7 days")
    top_df = pd.DataFrame(Counter(nice(a["label"]) for a in a_week).most_common(7), columns=["Sign", "Alerts"])
    show(alt.Chart(top_df).mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, size=16, color="#2f6bff").encode(
        y=alt.Y("Sign:N", sort="-x", title=None, axis=axis(grid=False, labelLimit=170)),
        x=alt.X("Alerts:Q", title=None, axis=axis(tickMinStep=1, grid=True, tickCount=4)), tooltip=["Sign:N", "Alerts:Q"]))
