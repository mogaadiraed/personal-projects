"""Admin console: customers and their car systems (ID + password for every new system)."""
from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from core import data, model, ui

customers, systems = data.customers(), data.systems_of()
MODELS = list(model.CAR_MODELS)
cname = {c["id"]: c["name"] for c in customers}


def cust_label(cid):
    return f"{cid} · {cname[cid]}"


st.html(ui.page_head("Customers & systems", "Each customer gets an ID (CUS-0001). Each car system you install gets its own ID "
                                            "(SYS-0001-02 = customer 0001, car 02) and a password for its tablet."))

today = date.today()
st.html(ui.ktiles([
    (len(customers), "customers"),
    (len(systems), "car systems"),
    (sum(s["active"] for s in systems), "active systems"),
    (sum(s["online"] and s["active"] for s in systems), "online now"),
    (sum(a["ts"].date() == today and a["kind"] == "alert" for a in data.alerts_for(data.current_user())), "alerts today (all)"),
]))
st.space("small")


# ---------------------------------------------------------------- credentials shown once
def show_once(title, account_id, password, extra=""):
    st.session_state.just_created = {"title": title, "id": account_id, "pw": password, "extra": extra}


jc = st.session_state.get("just_created")
if jc:
    with ui.panel("creds"):
        ui.ph(jc["title"], "shown only once")
        st.html(f'<div class="creds"><span class="muted">ID</span><code>{escape(jc["id"])}</code>'
                f'<span class="muted">Password</span><code>{escape(jc["pw"])}</code></div>'
                + ui.note("Write these on the system card now. The password is stored only as a hash, so it can never be shown again "
                          "(you can reset it). " + escape(jc["extra"]), "warn"))
        if st.button("Done, I saved it", type="primary", icon=":material/check:"):
            st.session_state.pop("just_created")
            st.rerun()

tab_c, tab_s, tab_new = st.tabs(["Customers", "Car systems", "Add new"])

# ---------------------------------------------------------------- customers
with tab_c:
    st.dataframe(pd.DataFrame([{
        "ID": c["id"], "Name": c["name"], "City": c["city"], "Car systems": sum(s["customer_id"] == c["id"] for s in systems),
        "Online": sum(s["customer_id"] == c["id"] and s["online"] and s["active"] for s in systems),
        "Customer since": c["created"].strftime("%d %b %Y"), "Status": "active" if c["active"] else "deactivated",
    } for c in customers]), hide_index=True, width="stretch")
    with ui.panel("cust-manage"):
        ui.ph("Manage a customer")
        c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
        cid = c1.selectbox("Customer", list(cname), format_func=cust_label, key="m_cust")
        if c2.button("Reset login password", width="stretch", icon=":material/key:"):
            show_once(f"New password for {cid}", cid, data.reset_password(cid), "The old password stops working now.")
            st.rerun()
        cur = data.customer(cid)
        if c3.button("Deactivate" if cur["active"] else "Activate", width="stretch",
                     icon=":material/block:" if cur["active"] else ":material/check_circle:"):
            data.set_active(cid, not cur["active"])
            st.rerun()

# ---------------------------------------------------------------- systems
with tab_s:
    f1, _ = st.columns([1.2, 2])
    only = f1.selectbox("Show", ["*", *cname], format_func=lambda x: "All customers" if x == "*" else cust_label(x))
    shown = [s for s in systems if only == "*" or s["customer_id"] == only]
    st.dataframe(pd.DataFrame([{
        "ID": s["id"], "Customer": cname[s["customer_id"]], "Vehicle": s["vehicle"], "Plate": s["plate"], "Model": s["model"],
        "Status": ("online" if s["online"] else "offline") if s["active"] else "deactivated",
        "Last seen": ui.ago(s["last_seen"]) if not s["online"] else "now",
        "Installed": s["created"].strftime("%d %b %Y"),
    } for s in shown]), hide_index=True, width="stretch")
    with ui.panel("sys-manage"):
        ui.ph("Manage a car system")
        c1, c2, c3, c4, c5 = st.columns([1.8, 1.2, 0.8, 1.2, 1], vertical_alignment="bottom")
        sys_label = {s["id"]: f'{s["id"]} · {s["vehicle"]}' for s in shown}
        sid = c1.selectbox("System", list(sys_label) or [None], format_func=lambda x: sys_label.get(x, "–"), key="m_sys")
        if sid:
            s = data.system(sid)
            pick = c2.selectbox("Model", MODELS, index=MODELS.index(s["model"]) if s["model"] in MODELS else 0, key=f"model_{sid}")
            if c3.button("Save", width="stretch", disabled=pick == s["model"]):
                data.set_model(sid, pick)
                st.toast(f"{sid} now uses {pick}. An open Live drive page switches within a few seconds.", icon=":material/check:")
                st.rerun()
            if c4.button("Reset password", width="stretch", icon=":material/key:"):
                show_once(f"New tablet password for {sid}", sid, data.reset_password(sid), "The tablet must sign in again.")
                st.rerun()
            if c5.button("Deactivate" if s["active"] else "Activate", width="stretch"):
                data.set_active(sid, not s["active"])
                st.rerun()

# ---------------------------------------------------------------- add new
with tab_new:
    a, b = st.columns(2, gap="large")
    with a, ui.panel("new-cust"):
        ui.ph("New customer", "gets the next CUS- number")
        with st.form("new_customer", clear_on_submit=True, border=False):
            name = st.text_input("Company or owner name", placeholder="e.g. Bizerte Delivery")
            city = st.text_input("City", placeholder="e.g. Bizerte")
            if st.form_submit_button("Create customer", type="primary", icon=":material/person_add:"):
                if not name.strip():
                    st.error("Enter a name.")
                else:
                    new_id, pw = data.add_customer(name, city)
                    show_once(f"Customer created: {name.strip()}", new_id, pw, "This login opens the Fleet page for all their cars.")
                    st.rerun()
    with b, ui.panel("new-sys"):
        ui.ph("New car system", "one per tablet + camera")
        with st.form("new_system", clear_on_submit=True, border=False):
            owner = st.selectbox("Customer", list(cname), format_func=cust_label)
            v1, v2 = st.columns(2)
            vehicle = v1.text_input("Vehicle name", placeholder="e.g. Van 4")
            plate = v2.text_input("Plate", placeholder="e.g. 230 TU 1234")
            pick = st.selectbox("Model", MODELS)
            if st.form_submit_button("Create system", type="primary", icon=":material/add_circle:"):
                if not vehicle.strip():
                    st.error("Enter a vehicle name.")
                else:
                    new_id, pw = data.add_system(owner, vehicle, plate, pick)
                    show_once(f"Car system created for {cname[owner]}", new_id, pw, "Sign in on the car's tablet with these.")
                    st.rerun()
    st.space("small")
    n1, n2 = st.columns([3, 1], vertical_alignment="center")
    n1.html(ui.note(f"Everything is saved in the SQLite database <code>{data.DB_PATH.name}</code> (data/), shared by "
                    "every screen. <b>Reset sample data</b> deletes all changes and puts back the demo accounts and history."))
    if n2.button("Reset sample data", icon=":material/restart_alt:", width="stretch"):
        data.reset_sample_data()
        st.session_state.pop("just_created", None)
        st.toast("Sample data loaded again.", icon=":material/check:")
        st.rerun()
