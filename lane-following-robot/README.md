# Lane-Following Robot with Object Detection (CoppeliaSim + ROS 2 + YOLO)

An autonomous mobile robot that follows a lane and reacts to traffic objects, built and tested entirely in simulation (a digital twin of the real kit).

- **Simulator:** CoppeliaSim Edu 4.10, running on Windows.
- **Software:** ROS 2 Jazzy, running in WSL2 (Ubuntu 24.04).
- **Detection:** YOLO26s (Ultralytics), pretrained on COCO, running on the CPU.

A Pioneer P3-DX with a forward camera drives a closed track on its own:

- it **follows the lane** with classic computer vision (OpenCV: Canny + Hough) and a P controller;
- it **stops 3 s at a stop sign**, then drives on;
- it **stops for a pedestrian crossing its path**, using YOLO26s plus the depth image of the simulated camera, and drives on once the path is clear;
- it **ignores a pedestrian standing beside the lane**.

**Demo video:** [`Demo_LaneFollowingRobot.mp4`](Demo_LaneFollowingRobot.mp4) (2 min 40 s, recorded in simulation time).
- left: 3D chase view;
- right: the robot camera with the detected lane lines, and with the YOLO detections;
- bottom: state, speed, lane error, obstacle distance and a mini-map.

**Authors:** Raed Mogaadi, Neder Ouni · **Advisor:** Mr. AOUINA Nourallah
Institute of Technological Studies of Bizerte (ISET Bizerte), Advanced Robotics and Artificial Intelligence, 2026/2027
**Maintainer:** Raed Mogaadi

---

## Contents

```
.
├── README.md                              this file: setup + run
├── Report_LaneFollowingRobot.pdf          project report
├── Presentation_LaneFollowingRobot.pptx   oral presentation (20 slides)
├── Demo_LaneFollowingRobot.mp4            demo video of the final simulation (2 min 40 s)
├── lane_bot_project/                      everything needed to run the simulation
│   ├── ros2_ws/src/lane_bot/              ROS 2 package: nodes + launch files
│   ├── scenes/                            lane_world.ttt (main track), lane_world_demo.ttt (final demo)
│   └── tools/                             connection check + helper scripts (WSL)
├── LICENSE
├── .gitignore
└── .gitattributes
```

## Results (simulation)

| | Measured |
|---|---|
| Lane following | mean deviation **0.36 cm**, max 1.98 cm over 3 laps; 9.6 laps / 209 m without leaving the lane |
| Lane detection | lane found in **100 %** of frames |
| YOLO26s (CPU) | **27 ms** per frame; stop sign seen from 3 m; pedestrian seen in 44/44 frames of the stop zone (4 outfits) |
| Stop sign | 3.0 s stop, 1.5–1.6 m before the sign, every lap; no false stops |
| Crossing pedestrian | stops 1.5–1.6 m from him, waits, drives on once he has crossed |
| Pedestrian beside the lane | no stop |

Full numbers and how they were measured: Chapter 3 of the [project report](Report_LaneFollowingRobot.pdf).

---

## How the pieces talk to each other

CoppeliaSim runs on **Windows**. ROS 2 runs in **WSL2** (Linux). They talk over the network through CoppeliaSim's **ZeroMQ remote API** (TCP port **23000**). On the ROS side, one node, `sim_bridge`, is the only client of that API. Every other node only talks ROS topics.

```mermaid
flowchart LR
  subgraph WIN[Windows]
    CS[(CoppeliaSim<br/>ZeroMQ remote API<br/>port 23000)]
  end
  subgraph WSL[WSL2 Ubuntu 24.04 + ROS 2 Jazzy]
    B[sim_bridge]
    L[lane_detector]
    O[object_detector<br/>YOLO26s]
    C[controller]
  end
  CS <-- "TCP 23000 via $WIN_HOST<br/>(Windows firewall rule)" --> B
  B -- /camera/image_raw --> L
  B -- /camera/image_raw --> O
  B -- /camera/depth --> C
  L -- /lane/error --> C
  O -- /objects --> C
  C -- /cmd_vel --> B
```

| Node | Role |
|---|---|
| `sim_bridge` | The "hardware driver". It steps the simulation (20 Hz) and publishes the camera image, the depth image, the wheel encoders, the true pose (for metrics) and `/clock`. It applies `/cmd_vel` to the wheels. On the real robot it is replaced by camera and motor drivers. |
| `lane_detector` | Grey → blur → Canny → region of interest → Hough lines → lane centre → `/lane/error` (+ `/lane/debug` image). |
| `object_detector` | YOLO26s at 5 Hz → `/objects` (JSON) + `/objects/debug` image with the boxes. |
| `controller` | P controller on the lane error plus the safety rules (stop sign, person in the path, depth obstacle). Publishes `/cmd_vel` and `/controller/state` (`DRIVE`, `STOP_SIGN`, `STOP_PERSON`, `STOP_OBSTACLE`, `LANE_LOST`). Runs in simulation time. |
| `metrics` | Lateral deviation from the lane centre → CSV + summary (demo recording only). |
| `video_recorder` | Builds the demo video (chase view + robot camera panels + status bar) in simulation time. |

**WSL networking:** WSL2 uses **NAT** networking by default. Inside WSL, `localhost` is the Linux VM, not Windows. The Windows host is the default gateway of WSL, so the project reads its IP into `$WIN_HOST` and connects there. Windows Defender Firewall blocks inbound connections from the WSL virtual adapter until you add a rule for port 23000 (step 5).

---

## Setup (once)

Tested on Windows 11 + WSL2, CoppeliaSim Edu 4.10.0, Ubuntu 24.04, ROS 2 Jazzy, Python 3.12, CPU only.

> Clone or copy this repository **on the Windows side** (e.g. `C:\Users\<you>\Documents\lane-following-robot`), in a path **without spaces**. CoppeliaSim (Windows) loads the scene files from there, and WSL reaches the same folder through `/mnt/c/...`. Below, `<repo>` means that folder seen from WSL, e.g. `/mnt/c/Users/<you>/Documents/lane-following-robot`.

### 1. CoppeliaSim (Windows)

Install **CoppeliaSim Edu 4.10** from coppeliarobotics.com. Its ZeroMQ remote API server starts with CoppeliaSim and listens on port 23000. You don't need to configure anything. You can check its console for a line like `ZMQ Remote API server starting (rpcPort=23000, ...)`.

### 2. WSL2 + Ubuntu 24.04 (Windows PowerShell as administrator)

```powershell
wsl --install -d Ubuntu-24.04
```

Reboot if asked, then open *Ubuntu 24.04* and create your Linux user. ROS 2 Jazzy needs Ubuntu **24.04**. If you have other distributions, always open this one with `wsl -d Ubuntu-24.04`.

### 3. ROS 2 Jazzy (in WSL)

Add the ROS 2 apt source as described in the official guide, [*Ubuntu (deb packages)* for Jazzy](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html) (section "Setup Sources"). Then:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ros-jazzy-desktop ros-jazzy-rqt-image-view \
                    python3-colcon-common-extensions python3-venv python3-pip ffmpeg
```

`ffmpeg` is only needed to record the demo video.

### 4. Python environment (in WSL)

ROS 2 Jazzy's `cv_bridge` is built against **NumPy 1.x**, so NumPy and OpenCV are pinned.

```bash
python3 -m venv ~/venvs/lanebot --system-site-packages
source ~/venvs/lanebot/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install "numpy<2" "opencv-python<4.12" ultralytics coppeliasim-zmqremoteapi-client

# YOLO weights: download once into ~/models (the launch files look for ~/models/yolo26s.pt)
mkdir -p ~/models && cd ~/models && python -c "from ultralytics import YOLO; YOLO('yolo26s.pt')"
```

### 5. Networking: let WSL reach CoppeliaSim

**a) The Windows IP, seen from WSL.** Add this line to `~/.bashrc` in WSL:

```bash
export WIN_HOST=$(ip route show default | awk '{print $3}')
```

The launch files use `$WIN_HOST` as the CoppeliaSim host by default.

**b) The firewall rule.** In **Windows PowerShell as administrator**, run this once:

```powershell
New-NetFirewallRule -DisplayName "CoppeliaSim ZMQ API from WSL" -Direction Inbound -Protocol TCP `
    -LocalPort 23000-23001 -InterfaceAlias "vEthernet (WSL (Hyper-V firewall))" -Action Allow
```

Check the adapter name with `Get-NetAdapter` if the command complains. Windows may recreate the WSL adapter, for example after a WSL update. If the connection then times out again, bind the rule to the new adapter:

```powershell
Set-NetFirewallRule -DisplayName "CoppeliaSim ZMQ API from WSL" -InterfaceAlias "vEthernet (WSL (Hyper-V firewall))"
```

> **Mirrored networking** (`networkingMode=mirrored` in `C:\Users\<you>\.wslconfig`) would let WSL use `localhost`, with `host:=localhost` on the launch files. It failed on the PC this project was built on, so the NAT setup above is the tested one.

### 6. ROS 2 workspace (in WSL)

Link the package from the repository into a workspace, so that edits made on Windows are built in WSL:

```bash
mkdir -p ~/lanebot_ws/src
ln -s <repo>/lane_bot_project/ros2_ws/src/lane_bot ~/lanebot_ws/src/lane_bot
cd ~/lanebot_ws && python -m colcon build
```

Use `python -m colcon` (with the venv active) so the nodes run with the venv's Python packages. Then add these lines to the end of `~/.bashrc`, after the `WIN_HOST` line, so every new terminal is ready:

```bash
source /opt/ros/jazzy/setup.bash
source ~/venvs/lanebot/bin/activate
source ~/lanebot_ws/install/setup.bash
```

If you move the repository later, run the `ln -sfn ...` command again with the new path, then rebuild.

### 7. Check the connection

Open CoppeliaSim on Windows, then in a new WSL terminal:

```bash
cd <repo>/lane_bot_project
python3 tools/check_connection.py
```

Expected output:

```
[1/3] TCP 172.x.x.1:23000 ... OK
[2/3] remote API call ... OK (CoppeliaSim 4.10.0)
[3/3] open scene: ... | simulation stopped
Connection OK: you can start the launch files.
```

If a step fails, the script says what to check. The most common fixes are in [Troubleshooting](#troubleshooting).

---

## Run

Pressing Play in CoppeliaSim alone does nothing: the robot's software runs in ROS 2, so the robot stays still. Always start it with a launch file. The launch file starts the simulation itself, and **Ctrl-C** stops it too.

### Final demo (stop sign + crossing pedestrian + pedestrian beside the lane)

Restart CoppeliaSim first. Any scene can be open, because the launch loads `scenes/lane_world_demo.ttt` itself.

```bash
ros2 launch lane_bot demo.launch.py record:=false     # runs until Ctrl-C, lap after lap
ros2 launch lane_bot demo.launch.py                   # records lane_bot_project/demo/demo.mp4 (160 s of simulation), then stops
```

### Main track (lane following + stop sign + pedestrian beside the lane)

Open `lane_bot_project/scenes/lane_world.ttt` in CoppeliaSim (File > Open scene), then:

```bash
ros2 launch lane_bot lane_bot.launch.py
```

Options: `detector:=false` (lane following only), `model:=~/models/yolo26n.pt`, `kp:=1.2`, `v_max:=0.25`, `sim_time:=false`, `host:=<ip>`.

### See what the robot sees

Run these in a second WSL terminal. The windows open on the Windows desktop through WSLg.

```bash
ros2 run rqt_image_view rqt_image_view /objects/debug    # camera + YOLO boxes
ros2 run rqt_image_view rqt_image_view /lane/debug       # camera + detected lane lines
```

### Helper scripts (`lane_bot_project/tools/`)

| Script | What it does |
|---|---|
| `check_connection.py` | Checks WSL → CoppeliaSim: port, remote API answer, open scene. |
| `env.sh` | Sourced by the scripts below: loads ROS 2, the venv and the workspace, and sets `$WIN_HOST`. |
| `build.sh` | Rebuilds `~/lanebot_ws`. |
| `run.sh '<command>'` | Runs one command with `env.sh` loaded. Handy from PowerShell. |
| `full_run.sh [launch args]` | `lane_bot.launch.py` + the two image viewers. Logs in `/tmp/full_run/`. |
| `stop_all.sh` | Stops the nodes and the viewers cleanly. The bridge stops the simulation. |

From **PowerShell**, in the `lane_bot_project` folder:

```powershell
wsl -d Ubuntu-24.04 --exec bash tools/full_run.sh      # start (CoppeliaSim open with scenes/lane_world.ttt)
wsl -d Ubuntu-24.04 --exec bash tools/stop_all.sh      # stop
wsl -d Ubuntu-24.04 --exec bash tools/run.sh 'ros2 launch lane_bot demo.launch.py record:=false'
```

Use `--exec` and single quotes. Without `--exec`, `$VARIABLES` are expanded too early.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `check_connection.py` step 1 fails, or the bridge times out | CoppeliaSim not open, the firewall rule missing or bound to an old adapter (step 5b), or `$WIN_HOST` empty (`echo $WIN_HOST`, open a new terminal after editing `~/.bashrc`). Don't use `localhost` with NAT networking. |
| Step 2 says "NO ANSWER", or CoppeliaSim stops answering after about 1 h | CoppeliaSim Edu's **Registration** dialog (or another dialog) is open and blocks the API. Close it, or restart CoppeliaSim before long runs. |
| `A module that was compiled using NumPy 1.x cannot be run in NumPy 2.x` | In the venv: `pip install "numpy<2" "opencv-python<4.12"`. |
| `Package 'lane_bot' not found` | `source ~/lanebot_ws/install/setup.bash`, or rebuild (step 6). After moving the repository, re-create the symlink with `ln -sfn`. |
| YOLO model not found | Download it into `~/models` (step 4) or pass `model:=/full/path/yolo26s.pt`. |
| `$'\r': command not found` when running a script | The file got Windows line endings. `.gitattributes` keeps LF. Re-checkout, or run `sed -i 's/\r$//' tools/*.sh`. |
| The image viewer opens blank | Close it, delete the `rqt_image_view__ImageView` keys in `~/.config/ros.org/rqt_gui.ini`, then reopen. |
| The simulation keeps running after Ctrl-C | Press Stop in CoppeliaSim. The bridge normally stops it. |

## Limitations

- Simulation only: thresholds that depend on the camera geometry must be recalibrated on the real robot.
- Pedestrians are scaled to 0.50 m so that the low (0.35 m), tilted camera sees a whole person at the stopping distance.
- YOLO is pretrained on real photos and not fine-tuned on simulator images.

## Credits and licences

- **Code in `lane_bot_project/`:** MIT, see [`LICENSE`](LICENSE).
- **CoppeliaSim Edu** (Coppelia Robotics): free for education. The Pioneer P3-DX and "Bill" models come from its model library.
- **Ultralytics YOLO26** (library and pretrained weights): AGPL-3.0. Using it in a closed product needs an Ultralytics licence.
- **ROS 2 Jazzy**, **OpenCV:** Apache-2.0.
