"""Model lab: test a trained model on images, compare with the labels, and see its measured quality."""
from html import escape

import cv2
import pandas as pd
import streamlit as st

from core import data, model, ui
from core.alerts import nice

st.html(ui.page_head("Model lab", "Try a trained model on a road image before it goes into the cars. "
                                  "Demo frames come with their labels, so you can see what the model found and what it missed."))

found = model.find_models()
engine = model.engine_available()
if not engine:
    st.html(ui.note("<b>Model engine not installed in this Python.</b> The lab works, but results come from the demo detector and "
                    "are FAKE. To test the real model, install it in the Python that runs this app: "
                    "<code>pip install ultralytics</code> (plus a CUDA build of torch for the GPU), then restart. See README.md.",
                    "warn"))
    st.space("small")

left, right = st.columns([1, 2.1], gap="large")
with left, ui.panel("lab-ctl"):
    ui.ph("Test setup")
    if not found:
        st.error("No .pt file found in models/.")
        st.stop()
    idx = st.selectbox("Model file", range(len(found)), format_func=lambda i: found[i]["rel"], key="lab_model")
    m = found[idx]
    kind_note = {"recommended": ("Recommended", ""), "base": ("Not trained on signs", "warn"),
                 "ok": ("Trained model", "")}[m["kind"]]
    st.html(ui.note(f'<b>{kind_note[0]}.</b> {escape(m["note"] or "Trained weights.")} · {m["size_mb"]} MB', kind_note[1]))
    st.caption("Testing only: this does not change any car. To give a car this model: **Customers > Manage a car system "
               "> Model > Save**.")
    conf = st.slider("Confidence threshold", 0.05, 0.95, data.detect_settings()["conf"], 0.05,
                     help="Boxes below this confidence are dropped. Same setting as in the car.")
    src = st.segmented_control("Image", ["Demo frames", "Upload"], default="Demo frames", key="lab_src")
    frames = data.demo_frames()
    img = truth = None
    name = ""
    if src == "Upload":
        up = st.file_uploader("Road image (JPG or PNG)", type=["jpg", "jpeg", "png"])
        if up:
            img, name = model.decode(up.getvalue()), up.name
    else:
        first = next((i for i, f in enumerate(frames) if f["name"] == "frame_04"), 0)   # speed limit 30 + crossing
        fi = st.selectbox("Demo frame", range(len(frames)), index=first, key="lab_frame",
                          format_func=lambda i: f'{frames[i]["name"]}: ' + (", ".join(nice(b["label"]) for b in frames[i]["boxes"]) or "no sign"))
        f = frames[fi]
        img, truth, name = cv2.imread(f["path"]), f["boxes"], f["name"]
    show_truth = st.toggle("Draw the labelled boxes (thin white)", value=True, disabled=truth is None)
    run = st.button("Run the model", type="primary", icon=":material/play_arrow:", width="stretch", disabled=img is None)

if run and img is not None:
    det, fake, msg = model.get_detector(m)
    dets, ms = model.run(det, img, conf)
    st.session_state.lab_result = {"name": name, "model": m["rel"], "fake": fake, "msg": msg, "ms": ms, "conf": conf,
                                   "dets": dets, "img": img, "truth": truth}

with right:
    r = st.session_state.get("lab_result")
    if not r:
        st.html(ui.stage(None, pill="Model lab", empty_msg="Choose a model and an image, then “Run the model”."))
    else:
        if r["fake"] and engine:          # engine installed but the file failed to load: say why
            st.html(ui.note(escape(r["msg"]), "danger"))
        truth = r["truth"] or []
        shown = model.annotate(r["img"], r["dets"], truth if show_truth else None)
        st.image(cv2.cvtColor(shown, cv2.COLOR_BGR2RGB), width="stretch")
        hit, extra = model.match(r["dets"], truth) if truth else (None, None)
        tiles = [(len(r["dets"]), "boxes found", f'threshold {r["conf"]:.2f}'), (f'{r["ms"]:.0f} ms', "processing time")]
        if truth:
            tiles += [(f"{hit} / {len(truth)}", "labelled signs found", "right class, IoU ≥ 0.5"),
                      (extra, "extra boxes", "not in the labels")]
        st.html(ui.ktiles(tiles))
        st.space("small")
        if r["dets"]:
            st.dataframe(pd.DataFrame([{"sign": nice(d.label), "confidence": d.conf, "x1": round(d.x1, 3), "y1": round(d.y1, 3),
                                        "x2": round(d.x2, 3), "y2": round(d.y2, 3)} for d in r["dets"]]),
                         hide_index=True, width="stretch",
                         column_config={"confidence": st.column_config.ProgressColumn("confidence", min_value=0, max_value=1, format="percent")})
        st.caption(f'{r["name"]} · {r["model"]}' + (" · FAKE results" if r["fake"] else ""))

# ---------------------------------------------------------------- measured quality
mm = model.saved_metrics()
if mm:
    st.space("small")
    with ui.panel("metrics"):
        ui.ph(f'Saved test results of {mm["model"]} (models/best_v1.metrics.json)', f'{mm["split"]} set')
        o = mm["overall"]
        st.html(ui.ktiles([(f'{o["precision"]:.2f}', "precision", "boxes drawn that were right"),
                           (f'{o["recall"]:.2f}', "recall", "real signs that were found"),
                           (f'{o["map50"]:.2f}', "mAP50", "main accuracy score"),
                           (f'{o["map50_95"]:.2f}', "mAP50-95", "strict box accuracy")]))

        def bar(v):
            cls = "bad" if v < .3 else "low" if v < .6 else ""
            return f'<div class="mbar"><i class="{cls}" style="width:{v * 100:.0f}%"></i></div>'
        few = ' <span class="badge missed">too few</span>'
        rows = "".join(f'<tr><td>{escape(nice(c["name"]))}</td><td>{c["instances"]}{few if c["instances"] < 5 else ""}</td>'
                       f'<td>{c["precision"]:.2f}</td><td>{c["recall"]:.2f}</td><td>{c["map50"]:.2f}</td><td>{bar(c["map50"])}</td></tr>'
                       for c in sorted(mm["classes"], key=lambda c: -c["map50"]))
        missing = [n for n in mm["class_names"] if n not in {c["name"] for c in mm["classes"]}]
        st.html(f'<table class="tbl"><thead><tr><th>Sign</th><th>Signs in test set</th><th>Precision</th><th>Recall</th><th>mAP50</th><th></th></tr></thead>'
                f'<tbody>{rows}</tbody></table>'
                + ui.note(escape(mm["note"]) + (f'<br><b>Not evaluated</b> (no example in the test set): {escape(", ".join(nice(n) for n in missing))}.' if missing else "")))
