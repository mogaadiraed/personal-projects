# Alama: in-car road-sign alerts

Alama watches the road through a camera and warns the driver about Tunisian road signs.
A YOLOv8s model trained on Tunisian road signs (16, or 24 with the v2 model) checks every picture on the GPU; confirmed signs become alerts on screen,
with a beep and a voice line, and every alert is kept with its picture for the fleet owner.

The app is built with Streamlit. This folder holds the app, the two trained models (`models/`) and the
ESP32-CAM firmware, so it works right after download.

## Overview

- **What it does:** a camera in the car (an ESP32-CAM, a PC camera or a recorded video) sends pictures; a YOLOv8s model
  checks them on the GPU; a sign seen in 3 of the last 5 pictures becomes an alert on the tablet, with a beep and a voice
  line. With GPS, driving more than 5 km/h over the confirmed speed limit is a critical alert.
- **Three kinds of accounts:** the **car tablet** (live drive and its alerts), the **fleet owner** (their cars, alerts
  and charts) and the **admin** (customers, cars, model lab, retraining export).
- **Built with:** Python 3.12, Streamlit, Ultralytics YOLOv8s on PyTorch (CUDA), OpenCV, SQLite; the camera firmware
  is C++ (Arduino core, PlatformIO).
- **Many cars, one GPU:** the newest picture of every camera goes to the model together, in one GPU call, in a separate
  model process (see `docs/pipeline_explained.pdf`).
- **Status:** working prototype, tested with a real ESP32-CAM (12.8 pictures a second) and up to 3 live tablets on one
  laptop (RTX 4060). See [Known limits](#known-limits).

## Quick start

```
python -m pip install -r requirements.txt     once (Python 3.12; GPU build of torch included)
run_app.bat                                   double-click, then open http://localhost:8501
python tools/check.py                         optional: tests everything in about 2 minutes, ends with ALL OK
```

Always start the app from this folder: Streamlit reads the theme from `.streamlit/config.toml` in the folder it starts in.
After changing code, close the app and start it again (Streamlit does not always reload `core/` and `static/`).

The first start creates the database `data/alama.db` with demo data (3 customers, 6 cars, 7 days of alerts).
**Admin > Customers > Add new > Reset sample data** puts it back.

### Demo accounts (one tap on the sign-in page)

| Role | ID | Password | Pages |
|---|---|---|---|
| Car tablet | `SYS-0001-01` | `demo-car` | Live drive, Alerts, Settings |
| Fleet owner | `CUS-0001` | `demo-fleet` | Fleet, Alerts, Settings |
| Admin | `admin` | `admin-demo` | Customers, Alerts, Model lab, Settings |

## Folder structure

```
./
  app.py               the app: theme, sign-in, which pages each role sees
  model_server.py      the model in its own process (the app starts it by itself)
  run_app.bat          starts the app
  requirements.txt     exact package versions
  views/               one file per screen: login, live, alerts, fleet, admin, model_lab, settings
  core/                the logic, used by the screens
    alerts.py          the 24 signs, their level, voice lines, 3-of-5 confirmation      <- edit alert rules here
    camera.py          picture sources (PC camera, ESP32-CAM, video file) and the batcher
    model.py           find, load and run the YOLO model files
    data.py            accounts, passwords, the SQLite database, demo data, videos, retraining ZIP
    ui.py              the look: video stage, banner, cards, sign icons, sidebar
  static/              theme CSS, fonts, icons, live.js (GPS, full screen), audio.js (beep, voice), demo/ (11 test frames)
  esp32cam/            ESP32-CAM firmware (esp32cam.ino) and its PlatformIO settings
  tools/               check.py (tests the whole app), detect.py (the model alone, in a window)
  models/              the trained models (best.pt, best_v2.pt) and saved test scores; extra .pt files go here
  docs/                PDF reports (see Documents)
  data/                made by the app, not in git: database, uploaded videos, model-process password
  .streamlit/          config.toml: colours, fonts, upload limit
```

## How it works

### Picture sources (buttons above the video on Live drive)

| Source | What it reads | Speed for over-speed alerts |
|---|---|---|
| **PC camera** | the camera of the computer running the app (number chosen in Settings) | GPS of the screen's device |
| **ESP cam** | the ESP32-CAM over its own Wi-Fi, address `192.168.4.1` (see ESP32-CAM) | GPS of the screen's device |
| **Video file** | a recorded drive uploaded in Settings > Camera, played in a loop | simulated |

### From picture to alert

1. Each camera has a reader thread that keeps only its newest picture.
2. One batcher thread takes the newest unchecked picture of every camera and sends them together (up to 16) to the
   **model process** (`model_server.py`). The pictures go through shared memory; a named pipe of this computer only,
   protected by a password (`data/model_process.key`), carries their sizes and the signs found.
3. The model process runs YOLO on the GPU in one call and has its own Python, so busy pages cannot slow it down.
   The app starts it with the first camera (the first picture takes about 8 s longer) and it stops with the app.
4. During a trip, each checked picture goes through the alert rules. The page shows the newest checked picture about 3 times a second.

A camera no screen has used for 10 s is switched off; a camera that does not answer is tried again every 3 s.

### Alert rules (`core/alerts.py`)

- **Levels:** critical (red): no entry, STOP, over speed. Warning (amber): speed limits, give way, crossing, road works,
  roundabout, turn right, no stopping. Info (blue): parking, truck and goods signs.
- A sign becomes an alert when it is seen in **3 of the last 5 pictures**, at most once per 10 s (cooldown).
- **Over speed:** more than 5 km/h over the confirmed limit, 8 s after a new limit, repeated at most every 20 s.
  With no GPS speed there is no over-speed alert: the app never guesses a speed.
- **Feedback:** the driver can report a **missed sign**; alerts can be marked **Correct / Wrong** in Alerts.
- **Delete:** the bin button deletes an alert and its picture for ever, after a confirmation. The fleet owner and the
  admin have it; the car tablet does not, so a driver cannot erase their own alerts.

### Database (`data/alama.db`, code in `core/data.py`)

| Table | Content |
|---|---|
| `admins`, `customers`, `systems` | the three kinds of accounts (passwords stored as salted PBKDF2-SHA256 hashes) |
| `trips` | one row per trip: car, start, end |
| `alerts` | every alert and missed-sign report: time, car, trip, sign, level, confidence, box, speed, feedback |
| `snapshots` | the camera picture of each alert |
| `settings` | each account's choices and the detection rules for every car |

The pages never write SQL; they call the functions in `core/data.py`. Moving to another database only changes that file.

### Retraining export (Admin > Alerts > Retraining ZIP)

Downloads the pictures to label again (alerts marked **Wrong** and **missed-sign** reports) in YOLO format:
`images/`, empty `labels/`, `review.csv` (what the model said), `data.yaml` (the 24 signs) and a README.
Upload it to Roboflow, draw the right boxes, add the pictures to the training dataset and train the model again.

## ESP32-CAM

The ESP makes its own Wi-Fi **Alama-Cam** (password `alama1234`, set in `esp32cam/esp32cam.ino`) and streams
1280x720 video at `http://192.168.4.1:81/stream`. The computer running the app joins that Wi-Fi; no router is needed.

1. Connect the ESP32-CAM (on its USB board) to the computer.
2. Flash it: `cd esp32cam`, then `python -m platformio run -t upload`. If it says "Failed to connect",
   hold the IO0/BOOT button while it starts. Set `UPSIDE_DOWN = true` first if the camera is mounted upside down.
3. On the computer, join the Wi-Fi **Alama-Cam** (it has no internet; use the Ethernet cable for internet).
4. In the app, as the car: **Settings > Camera > ESP32-CAM address** = `192.168.4.1`, tap **Test ESP cam**,
   then Live drive > **ESP cam**.

Measured with the real board: 12.8 pictures a second reach the app and 12.3 of them are checked by the model.
The JPEG quality is set to 10 (0-63, lower is better) because compression lowers the model's confidence on small signs:
on a demo frame, "speed limit 50" drops from 0.65 to 0.39 at JPEG quality 75, under the 0.40 threshold.

## The model

Two trained YOLOv8s models; the admin chooses one for each car (Admin > Customers):

| Car choice | File | Signs | Notes |
|---|---|---|---|
| **v8s best** | `models/best.pt` | 16 | best epoch (43) of an 83-epoch training run; the default |
| **v8s v2** | `models/best_v2.pt` | 24: adds STOP and speed limits 20, 40, 60, 70, 80, 90, 100 | fine-tuned from `best.pt` on a bigger dataset (dataset_v2) |

Same pictures for both (the 11 test and 21 validation pictures, the 16 signs both know; small sets, so the numbers are noisy):

| | v8s best | v8s v2 |
|---|---|---|
| test set mAP50 / mAP50-95 | 0.648 / 0.452 | 0.827 / 0.693 |
| validation set mAP50 / mAP50-95 | 0.872 / 0.645 | 0.843 / 0.647 |
| at confidence 0.40: signs found / wrong boxes | 22 of 39 / 4 | 25 of 39 / 8 |
| one picture on the RTX 4060 | about 10 ms | about 11 ms |

The 8 new signs have no test pictures here yet. Any other `.pt` file copied into `models/` is listed in the Model lab.

On the RTX 4060 one picture takes about 10 ms (about 240 ms on the CPU). The Model lab (admin) tests any model file on a
demo frame or an uploaded picture and shows the saved test scores. `python tools/detect.py` runs the model alone on a camera,
video, picture or the ESP stream.

## Known limits

- **Live tabs per app process:** up to 3 live tabs work well; with 5 or more the pages freeze, because one Python builds
  all the pages. The fix is several app processes sharing the one model process (not built).
- **GPS:** browsers give the position only on the computer running the app (`localhost`) or over HTTPS.
  A tablet opening the app over Wi-Fi gets no GPS, so no over-speed alerts.
- **Tablet setup not done:** where the app runs in the car (laptop, small box or server), adding it to the tablet's
  home screen, screen pinning and the firewall are still to decide and set up.
- **Accuracy:** on the 11 demo frames "v8s best" finds 7 of the 14 labelled signs at confidence 0.40 and "v8s v2" 9
  (for example "speed limit 30" on frame_04 is missed by both). More training pictures are the fix (Retraining export).
- **v8s v2:** it was trained with pictures flipped left-right, which can confuse "turn right" with a turn-left sign. Test it
  on real drives before making it the default.
- **ESP32-CAM:** not yet tested on real signs or in a car. It needs a steady 5 V, 2 A supply, or it restarts.
  `alama1234` is a weak Wi-Fi password: change it in `esp32cam.ino` (and on the computer) before real use.
- **Demo accounts:** their passwords are shown on the sign-in page. Replace them before real use.
- **Not tested automatically:** `static/live.js` (GPS, full screen) needs a real browser, so `tools/check.py` does not cover it.

## Documents (`docs/`)

| File | Content |
|---|---|
| `pipeline_explained.pdf` | how the ESP32-CAM, `app.py`, `core/camera.py` and `model_server.py` work together; the pipeline for one car and for 10 cars (9 pages) |
| `model_updates.pdf` | the two speed-ups, batching and the model process: before/after code and results (2 pages) |
| `batching_report.pdf` | 10 simulated cars measured before and after batching, with figures (7 pages) |
| `model_explained.pdf` | `core/model.py` explained block by block and line by line (10 pages) |

## Credits

- Training pictures and the 11 demo frames in `static/demo/`: the
  [bdd_traffic_sign_tunisia](https://universe.roboflow.com/youssefs-workspace-lplcm/bdd_traffic_sign_tunisia/dataset/1)
  dataset on Roboflow Universe (MIT license).
- Model: [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics) (AGPL-3.0), fine-tuned on that dataset.
- Fonts: Figtree and Bricolage Grotesque (SIL Open Font License).

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Raed Mogaadi.
