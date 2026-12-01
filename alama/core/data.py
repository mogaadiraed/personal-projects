"""Data: accounts and sign-in, sample data, the SQLite database (data/alama.db), uploaded videos, retraining ZIP."""
import csv
import hashlib
import hmac
import io
import json
import math
import os
import random
import secrets
import sqlite3
import zipfile
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

from .alerts import CLASSES, level_of, nice, speed_of

BETA = Path(__file__).resolve().parent.parent
DEMO_DIR = BETA / "static" / "demo"
DB_PATH = Path(os.environ.get("ALAMA_DB") or BETA / "data" / "alama.db")
VIDEO_DIR = DB_PATH.parent / "videos"
ROLE_LABEL = {"admin": "Admin", "customer": "Customer", "car": "Car system"}
TABLE = {"admin": "admins", "customer": "customers", "car": "systems"}
PREFS = {"sound": True, "voice": True, "night": False, "banner_s": 4, "classes": list(CLASSES),     # per account
         "camera": "PC camera", "pc_cam": 0, "esp_url": "192.168.4.1", "video": ""}
DETECT = {"conf": 0.40, "cooldown": 10.0, "window": 5, "need": 3}                                  # every car
SCHEMA = """
CREATE TABLE IF NOT EXISTS admins    (id TEXT PRIMARY KEY, name TEXT, pw_hash TEXT, active INTEGER);
CREATE TABLE IF NOT EXISTS customers (id TEXT PRIMARY KEY, name TEXT, city TEXT, active INTEGER, created TEXT, pw_hash TEXT);
CREATE TABLE IF NOT EXISTS systems   (id TEXT PRIMARY KEY, customer_id TEXT, vehicle TEXT, plate TEXT, model TEXT,
                                      active INTEGER, online INTEGER, last_seen TEXT, created TEXT, pw_hash TEXT);
CREATE TABLE IF NOT EXISTS trips     (id TEXT PRIMARY KEY, system_id TEXT, customer_id TEXT, start TEXT, "end" TEXT);
CREATE TABLE IF NOT EXISTS alerts    (id INTEGER PRIMARY KEY, kind TEXT, ts TEXT, system_id TEXT, customer_id TEXT,
                                      trip_id TEXT, frame TEXT, box TEXT, label TEXT, level TEXT, conf REAL,
                                      speed INTEGER, "limit" INTEGER, feedback TEXT);
CREATE TABLE IF NOT EXISTS snapshots (alert_id INTEGER PRIMARY KEY, jpg BLOB);
CREATE TABLE IF NOT EXISTS settings  (owner TEXT, key TEXT, value TEXT, PRIMARY KEY (owner, key));
"""


# ---------------------------------------------------------------- database helpers
def _connect():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _read(row):
    """Row -> dict with dates, booleans and box dicts."""
    r = dict(row)
    for k in ("ts", "start", "end", "last_seen"):
        if r.get(k):
            r[k] = datetime.fromisoformat(r[k])
    if r.get("created"):
        r["created"] = date.fromisoformat(r["created"])
    for k in ("active", "online"):
        if k in r:
            r[k] = bool(r[k])
    if r.get("box"):
        r["box"] = json.loads(r["box"])
    return r


def _query(sql, *args):
    with closing(_connect()) as con:
        return [_read(r) for r in con.execute(sql, args)]


def _one(sql, *args):
    rows = _query(sql, *args)
    return rows[0] if rows else None


def _exec(sql, *args, con=None):
    """One change, saved. Returns the new row id."""
    if con:
        return con.execute(sql, args).lastrowid
    with closing(_connect()) as con, con:
        return con.execute(sql, args).lastrowid


def _insert(table, row, con=None):
    values = [json.dumps(v) if isinstance(v, dict) else v.isoformat() if isinstance(v, (date, datetime)) else v
              for v in row.values()]
    cols = ", ".join(f'"{k}"' for k in row)
    return _exec(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", *values, con=con)


# ---------------------------------------------------------------- IDs, passwords, sign-in
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no look-alikes (0/O, 1/l/I)


def customer_id(n):
    return f"CUS-{n:04d}"


def system_id(customer_no, car_no):
    return f"SYS-{customer_no:04d}-{car_no:02d}"


def role_of(aid):
    """ADMIN -> admin, CUS-... -> customer, SYS-... -> car, else None (aid in upper case)."""
    return "admin" if aid == "ADMIN" else {"CUS-": "customer", "SYS-": "car"}.get(aid[:4])


def new_password(n=10):
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def _pbkdf2(pw, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), rounds).hex()


def hash_password(pw, rounds=120_000):
    salt = secrets.token_hex(16)
    return f"pbkdf2_sha256${rounds}${salt}${_pbkdf2(pw, salt, rounds)}"


def verify_password(pw, stored):
    _, rounds, salt, h = stored.split("$")
    return hmac.compare_digest(_pbkdf2(pw, salt, int(rounds)), h)


def _table(aid):
    return TABLE[role_of(aid.upper())]


def _account(aid):
    return _one(f"SELECT * FROM {_table(aid)} WHERE id = ?", aid)


def login(account_id, password):
    """-> (user, None) or (None, error message)."""
    aid = (account_id or "").strip().upper()
    role = role_of(aid)
    if not role:
        return None, "Unknown ID. IDs look like CUS-0001 or SYS-0001-01."
    acc = _one(f"SELECT * FROM {TABLE[role]} WHERE upper(id) = ?", aid)
    if not acc or not verify_password(password or "", acc["pw_hash"]):
        return None, "Wrong ID or password."
    if not acc["active"]:
        return None, "This account is deactivated. Contact your provider."
    st.session_state.user = {"id": acc["id"], "role": role, "name": acc.get("name") or acc["vehicle"],
                             "customer_id": acc.get("customer_id") or (acc["id"] if role == "customer" else None)}
    return st.session_state.user, None


def current_user():
    user = st.session_state.get("user")
    if user and not _account(user["id"]):            # account gone (e.g. sample data reset): sign out
        logout()
        return None
    return user


def logout():
    for k in ("user", "live", "lab_result", "just_created", "hist_n"):
        st.session_state.pop(k, None)


# ---------------------------------------------------------------- sample data
DEMO_LOGINS = [
    {"role": "car", "id": "SYS-0001-01", "password": "demo-car", "what": "Car tablet: Live drive + Alerts"},
    {"role": "customer", "id": "CUS-0001", "password": "demo-fleet", "what": "Fleet owner: all their cars"},
    {"role": "admin", "id": "admin", "password": "admin-demo", "what": "You: customers, systems, Model lab"},
]
FLEET = [  # (customer, city, cars); car = (vehicle, plate, online, last seen minutes ago, active)
    ("Medina Fleet", "Tunis", [("Van 1", "214 TU 3381", True, 0, True), ("Van 2", "198 TU 5520", True, 1, True),
                               ("Sedan", "221 TU 1047", False, 2 * 1440 + 95, True)]),
    ("Carthage Rides", "Ariana", [("Taxi 7", "207 TU 8812", True, 3, True), ("Taxi 9", "215 TU 0430", False, 310, True)]),
    ("Olive Coast Logistics", "Sfax", [("Truck A", "176 TU 6609", False, 12 * 1440, False)]),
]


@st.cache_data
def demo_frames():
    """The 11 test frames and their labelled boxes (YOLO lines: class cx cy w h)."""
    frames = []
    for jpg in sorted(DEMO_DIR.glob("frame_*.jpg")):
        boxes = []
        for line in jpg.with_suffix(".txt").read_text().splitlines():
            c, cx, cy, w, h = map(float, line.split())
            boxes.append({"cls_id": int(c), "label": CLASSES[int(c)],
                          "x1": cx - w / 2, "y1": cy - h / 2, "x2": cx + w / 2, "y2": cy + h / 2})
        frames.append({"name": jpg.stem, "url": f"app/static/demo/{jpg.name}", "path": str(jpg), "boxes": boxes})
    return frames


def gps_speed(t):
    """Simulated km/h for video files."""
    return max(0, round(42 + 13 * math.sin(t / 9) + 5 * math.sin(t / 3.7)))


def seed():
    """3 customers, 6 cars, 7 days of trips and alerts (fixed random seed: always the same)."""
    rng, now = random.Random(42), datetime.now().replace(second=0, microsecond=0)
    pw = {d["id"]: d["password"] for d in DEMO_LOGINS}
    db = {"admins": [{"id": "admin", "name": "Admin", "pw_hash": hash_password(pw["admin"]), "active": True}],
          "customers": [], "systems": [], "trips": [], "alerts": []}
    for n, (name, city, cars) in enumerate(FLEET, 1):
        cid = customer_id(n)
        db["customers"].append({"id": cid, "name": name, "city": city, "active": True,
                                "created": (now - timedelta(days=120 - n * 25)).date(),
                                "pw_hash": hash_password(pw.get(cid) or new_password())})
        for k, (vehicle, plate, online, minutes_ago, active) in enumerate(cars, 1):
            sid = system_id(n, k)
            db["systems"].append({"id": sid, "customer_id": cid, "vehicle": vehicle, "plate": plate, "model": "v8s best",
                                  "active": active, "online": online, "last_seen": now - timedelta(minutes=minutes_ago),
                                  "created": (now - timedelta(days=100 - n * 20 - k)).date(),
                                  "pw_hash": hash_password(pw.get(sid) or new_password())})
    signs = [(f, b) for f in demo_frames() for b in f["boxes"]]
    speed_signs = [(f, b) for f, b in signs if "speed" in b["label"]]
    for s in (s for s in db["systems"] if s["active"]):
        for day in range(6, -1, -1):
            for _ in range(rng.choice([1, 1, 2])):
                start = (now - timedelta(days=day)).replace(hour=rng.randint(7, 18), minute=rng.randint(0, 59))
                end = start + timedelta(minutes=rng.randint(18, 75))
                if end > now - timedelta(minutes=20) or (not s["online"] and day == 0):
                    continue
                trip = {"id": f"TRIP-{len(db['trips']) + 1:05d}", "system_id": s["id"], "customer_id": s["customer_id"],
                        "start": start, "end": end}
                db["trips"].append(trip)
                events = [("alert", *rng.choice(signs)) for _ in range(rng.randint(2, 9))]
                if rng.random() < 0.35:
                    events.append(("over", *rng.choice(speed_signs)))
                if rng.random() < 0.12:
                    events.append(("missed", rng.choice(demo_frames()), None))
                span = (end - start).total_seconds()
                for kind, f, b in events:
                    r = rng.random()                                    # the driver's feedback
                    rec = {"id": len(db["alerts"]) + 1, "kind": "alert",
                           "ts": start + timedelta(seconds=rng.uniform(30, span - 30)),
                           "system_id": s["id"], "customer_id": s["customer_id"], "trip_id": trip["id"],
                           "frame": f["name"], "box": b, "conf": round(rng.uniform(0.58, 0.97), 3),
                           "feedback": "wrong" if r < 0.07 else "ok" if r < 0.35 else None,
                           "label": b["label"] if b else None, "speed": None, "limit": None}
                    if kind == "over":
                        limit = speed_of(b["label"])
                        rec.update(label="over speed", limit=limit, speed=limit + rng.randint(6, 19), box=None, feedback=None)
                    if kind == "missed":
                        rec.update(kind="missed", conf=None, feedback=None)
                    rec["level"] = level_of(rec["label"])
                    db["alerts"].append(rec)
    db["alerts"].sort(key=lambda a: a["ts"])
    return db


def _fill(db):
    with closing(_connect()) as con, con:                        # one transaction
        for table, rows in db.items():
            for row in rows:
                _insert(table, row, con)


@st.cache_resource
def _open(path):
    """Once per start: create the tables; a new database gets the sample data."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect()) as con:
        con.execute("PRAGMA journal_mode=WAL")                    # readers do not wait for a writer
        con.executescript(SCHEMA)
    if not _one("SELECT id FROM admins"):
        _fill(seed())
    return True


def ensure():
    _open(str(DB_PATH))


def reset_sample_data():
    with closing(_connect()) as con, con:
        for table in ("admins", "customers", "systems", "trips", "alerts", "snapshots", "settings"):
            con.execute(f"DELETE FROM {table}")
    snapshot.clear()
    _fill(seed())


# ---------------------------------------------------------------- settings (owner "*" = every car)
def _settings(owner, defaults):
    saved = {r["key"]: json.loads(r["value"]) for r in _query("SELECT key, value FROM settings WHERE owner = ?", owner)}
    return {k: saved.get(k, v) for k, v in defaults.items()}


def prefs():
    user = st.session_state.get("user")
    return _settings(user["id"] if user else "", PREFS)


def set_pref(key, value):
    if prefs()[key] != value:
        _exec("INSERT OR REPLACE INTO settings VALUES (?, ?, ?)", st.session_state.user["id"], key, json.dumps(value))


def detect_settings():
    return _settings("*", DETECT)


def set_detect(key, value):
    if detect_settings()[key] != value:
        _exec("INSERT OR REPLACE INTO settings VALUES ('*', ?, ?)", key, json.dumps(value))


# ---------------------------------------------------------------- accounts
def customers():
    return _query("SELECT * FROM customers ORDER BY rowid")


def customer(cid):
    return _one("SELECT * FROM customers WHERE id = ?", cid)


def system(sid):
    return _one("SELECT * FROM systems WHERE id = ?", sid)


def systems_of(cid=None):
    """Cars of one customer, or every car (cid None)."""
    if cid is None:
        return _query("SELECT * FROM systems ORDER BY rowid")
    return _query("SELECT * FROM systems WHERE customer_id = ? ORDER BY rowid", cid)


def visible_systems(user):
    return [system(user["id"])] if user["role"] == "car" else systems_of(user["customer_id"])


def _visible(table, user, order):
    ids = [s["id"] for s in visible_systems(user)]
    return _query(f"SELECT * FROM {table} WHERE system_id IN ({', '.join('?' * len(ids))}) ORDER BY {order}", *ids)


def alerts_for(user):
    return _visible("alerts", user, "ts, id")


def trips_for(user):
    return _visible("trips", user, "rowid")


def add_customer(name, city):
    """-> (id, password); the password is shown once."""
    cid = customer_id(max([int(c["id"].split("-")[1]) for c in customers()], default=0) + 1)
    pw = new_password()
    _insert("customers", {"id": cid, "name": name.strip(), "city": city.strip(), "active": True,
                          "created": date.today(), "pw_hash": hash_password(pw)})
    return cid, pw


def add_system(cid, vehicle, plate, model):
    """-> (id, password)"""
    car_no = max([int(s["id"].split("-")[2]) for s in systems_of(cid)], default=0) + 1
    sid, pw = system_id(int(cid.split("-")[1]), car_no), new_password()
    _insert("systems", {"id": sid, "customer_id": cid, "vehicle": vehicle.strip(), "plate": plate.strip(), "model": model,
                        "active": True, "online": False, "last_seen": None, "created": date.today(), "pw_hash": hash_password(pw)})
    return sid, pw


def reset_password(aid):
    pw = new_password()
    _exec(f"UPDATE {_table(aid)} SET pw_hash = ? WHERE id = ?", hash_password(pw), aid)
    return pw


def change_password(aid, old, new):
    if not verify_password(old, _account(aid)["pw_hash"]):
        return False
    _exec(f"UPDATE {_table(aid)} SET pw_hash = ? WHERE id = ?", hash_password(new), aid)
    return True


def set_active(aid, active):
    _exec(f"UPDATE {_table(aid)} SET active = ? WHERE id = ?", active, aid)


def set_model(sid, model):
    _exec("UPDATE systems SET model = ? WHERE id = ?", model, sid)


# ---------------------------------------------------------------- trips and alerts
def start_trip(sid):
    n = _one("SELECT count(*) AS n FROM trips")["n"] + 1
    trip = {"id": f"TRIP-{n:05d}", "system_id": sid, "customer_id": system(sid)["customer_id"], "start": datetime.now(), "end": None}
    _insert("trips", trip)
    _exec("UPDATE systems SET online = 1, last_seen = ? WHERE id = ?", datetime.now().isoformat(), sid)
    return trip


def end_trip(trip_id):
    _exec('UPDATE trips SET "end" = ? WHERE id = ? AND "end" IS NULL', datetime.now().isoformat(), trip_id)


def add_alert(snapshot=None, **rec):
    """Save an alert (+ its JPEG picture). Returns it with its id."""
    rec = {"kind": "alert", "ts": datetime.now(), "feedback": None, "speed": None, "limit": None, "conf": None,
           "box": None, "frame": None, **rec}
    rec["id"] = _insert("alerts", rec)
    if snapshot:
        _exec("INSERT INTO snapshots VALUES (?, ?)", rec["id"], snapshot)
    return rec


@st.cache_data(show_spinner=False, max_entries=500)
def snapshot(alert_id):
    """JPEG of an alert, or None (sample alerts use a demo frame)."""
    row = _one("SELECT jpg FROM snapshots WHERE alert_id = ?", alert_id)
    return row["jpg"] if row else None


def delete_alert(alert_id):
    """For ever: secure_delete overwrites the rows in the file. Shared demo frames stay."""
    with closing(_connect()) as con, con:
        con.execute("PRAGMA secure_delete = ON")
        con.execute("DELETE FROM snapshots WHERE alert_id = ?", (alert_id,))
        con.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
    snapshot.clear()                                              # ids can be reused


def set_feedback(alert_id, value):
    """Correct / Wrong; the same button again clears it."""
    old = _one("SELECT feedback FROM alerts WHERE id = ?", alert_id)["feedback"]
    _exec("UPDATE alerts SET feedback = ? WHERE id = ?", None if old == value else value, alert_id)


# ---------------------------------------------------------------- videos and retraining ZIP
def videos():
    """Uploaded videos, newest first."""
    files = VIDEO_DIR.glob("*") if VIDEO_DIR.exists() else []
    return [f.name for f in sorted(files, key=lambda f: -f.stat().st_mtime)]


def save_video(name, content):
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    path = VIDEO_DIR / Path(name).name                            # file name only, never a folder
    path.write_bytes(content)
    return path.name


def video_path(name):
    return str(VIDEO_DIR / name) if name and (VIDEO_DIR / name).exists() else ""


def to_relabel(alerts):
    """Pictures to label again: missed signs, and alerts marked Wrong (not over speed: no box)."""
    return [a for a in alerts if a["kind"] == "missed" or (a["feedback"] == "wrong" and a["label"] != "over speed")]


def retraining_zip(alerts):
    """YOLO dataset for Roboflow: images, empty label files, review.csv (what the model said), data.yaml."""
    table = io.StringIO()
    rows = csv.writer(table)
    rows.writerow(["image", "why", "model said", "confidence", "box (cx cy w h)", "car", "time", "trip"])
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w") as z:
        for a in to_relabel(alerts):
            jpg = (DEMO_DIR / f'{a["frame"]}.jpg').read_bytes() if a["frame"] else snapshot(a["id"])
            if not jpg:
                continue
            stem, b = f'alert_{a["id"]:06d}', a["box"]
            z.writestr(f"images/{stem}.jpg", jpg)
            z.writestr(f"labels/{stem}.txt", "")
            box = f'{(b["x1"] + b["x2"]) / 2:.4f} {(b["y1"] + b["y2"]) / 2:.4f} {b["x2"] - b["x1"]:.4f} {b["y2"] - b["y1"]:.4f}' if b else ""
            missed = a["kind"] == "missed"
            rows.writerow([f"{stem}.jpg", "missed sign" if missed else "wrong alert", "" if missed else nice(a["label"]),
                           a["conf"] or "", box, a["system_id"], a["ts"].strftime("%Y-%m-%d %H:%M:%S"), a["trip_id"]])
        z.writestr("review.csv", table.getvalue())
        z.writestr("data.yaml", "names: [" + ", ".join(json.dumps(c) for c in CLASSES) + f"]\nnc: {len(CLASSES)}\n")
        z.writestr("README.txt", "Pictures from Alama to label again: alerts marked Wrong and missed-sign reports.\n"
                                 "1. In Roboflow, upload this folder (images + labels + data.yaml).\n"
                                 "2. Draw the right boxes; review.csv says what the model wrongly saw on each picture.\n"
                                 "3. Add them to the training dataset and train the model again.\n")
    return mem.getvalue()
