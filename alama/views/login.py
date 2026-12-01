"""Sign-in screen (rendered by app.py while nobody is signed in)."""
import streamlit as st

from core import data, ui

HIDE_RAIL = "<style>[data-testid='stSidebar'],[data-testid='stSidebarCollapsedControl'],[data-testid='stExpandSidebarButton']{display:none !important}</style>"
DEMO_BUTTON = {"car": ("Car tablet", ":material/directions_car:"), "customer": ("Fleet owner", ":material/local_shipping:"),
               "admin": ("Admin (you)", ":material/badge:")}


def _go(account_id, password):
    """Try to sign in, keep the error message (or None) and reload the page."""
    _, st.session_state.login_error = data.login(account_id, password)
    st.rerun()


def render():
    st.html(HIDE_RAIL)
    st.space("medium")
    _, mid, _ = st.columns([0.06, 1, 0.06])
    left, right = mid.columns([1.05, 1], gap="large")
    left.html(f"""<div class="login-brand">{ui.brand("In-car road-sign alerts")}
      <div><h2>Every sign on the route,<br>read out before you reach it.</h2>
      <p>A camera on the windscreen, a tablet on the dashboard. Alama spots Tunisian road signs, confirms them over
      several frames and warns the driver by screen and voice.</p>
      <ul><li>Live route view in 16:9 with alerts</li><li>History of every alert, per car and per trip</li>
      <li>One ID and password per car system</li></ul></div></div>""")
    with right:
        st.html('<header class="page-head"><h1>Sign in</h1><p>Use the ID printed on your system card, '
                'for example <b>SYS-0001-01</b> for a car or <b>CUS-0001</b> for a fleet owner.</p></header>')
        with st.form("login", border=False):
            aid = st.text_input("System or customer ID", placeholder="SYS-0001-01")
            pw = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in", type="primary", width="stretch", icon=":material/login:"):
                _go(aid, pw)
        if st.session_state.get("login_error"):
            st.error(st.session_state.login_error, icon=":material/error:")

        with ui.panel("demo"):
            ui.ph("Demo accounts", "one tap to try each role")
            for d in data.DEMO_LOGINS:
                label, icon = DEMO_BUTTON[d["role"]]
                c1, c2 = st.columns([1, 1.5], vertical_alignment="center")
                if c1.button(label, key=f"demo-{d['role']}", width="stretch", icon=icon):
                    _go(d["id"], d["password"])
                c2.html(f'<div class="demo-acc"><code>{d["id"]}</code> / <code>{d["password"]}</code><br>{d["what"]}</div>')
