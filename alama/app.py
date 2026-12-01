"""Alama - in-car road-sign alerts. Start from this folder: python -m streamlit run app.py (or run_app.bat)."""
from pathlib import Path

import streamlit as st

from core import data, ui
from views import login

HERE = Path(__file__).resolve().parent
st.set_page_config(page_title="Alama", page_icon=str(HERE / "static" / "icon.png"), layout="wide",
                   initial_sidebar_state="auto")
data.ensure()
ui.inject(night=data.prefs()["night"])

PAGES = {
    "live": st.Page("views/live.py", title="Live drive", icon=":material/videocam:", url_path="live", default=True),
    "fleet": st.Page("views/fleet.py", title="Fleet", icon=":material/local_shipping:", url_path="fleet"),
    "alerts": st.Page("views/alerts.py", title="Alerts", icon=":material/notifications:", url_path="alerts"),
    "admin": st.Page("views/admin.py", title="Customers", icon=":material/badge:", url_path="admin"),
    "lab": st.Page("views/model_lab.py", title="Model lab", icon=":material/science:", url_path="model-lab"),
    "settings": st.Page("views/settings.py", title="Settings", icon=":material/tune:", url_path="settings"),
}
ROLE_PAGES = {  # pages of each kind of account
    "car": ["live", "alerts", "settings"],
    "customer": ["fleet", "alerts", "settings"],
    "admin": ["admin", "alerts", "lab", "settings"],
}

pg = st.navigation(list(PAGES.values()), position="hidden")   # access is checked below
user = data.current_user()
if not user:
    login.render()
    st.stop()

allowed = [PAGES[k] for k in ROLE_PAGES[user["role"]]]
if pg.title not in [p.title for p in allowed]:
    st.switch_page(allowed[0])

if user["role"] == "car":
    s = data.system(user["id"])
    account, model = f'{s["vehicle"]} · {s["plate"]}', s["model"]
elif user["role"] == "customer":
    account, model = data.customer(user["customer_id"])["name"], "per car"
else:
    account, model = "Provider console", "see Model lab"
ui.sidebar(user, allowed, pg, account, model)
pg.run()
