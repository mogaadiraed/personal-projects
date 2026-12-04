"""video_recorder: writes the demo video (MP4, 1280x720) in SIMULATION time.

Layout:  +-------------------------------+----------------------------+
         | 3D view: chase camera         | robot camera + lane lines  |
         | (/chase/image_raw, 800x600)   | (/lane/debug)              |
         |                               +----------------------------+
         +-------------------------------+ robot camera + YOLO boxes  |
         | state, caption, speed, error, | (/objects/debug)           |
         | path obstacle, sim time, map  |                            |
         +-------------------------------+----------------------------+

sim_bridge stamps every chase frame with the simulation time; the recorder writes one video frame per
1/fps of simulation time (repeating or skipping frames if needed). The video therefore plays at the
true speed of the simulation, even when the simulation runs slower than real time or the data stream
pauses (R15).

Parameters: out (.mp4 path), fps (20), start_state ("DRIVE": start when the controller first reports
this state; "" = at once), duration (simulation seconds, 0 = until stopped; then the node exits, which
ends demo.launch.py), h264 (true: re-encode with ffmpeg if installed, for browsers / slides).
"""
import math
import os
import shutil
import subprocess

import cv2
import numpy as np
import rclpy
from geometry_msgs.msg import PointStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String

from .img_utils import imgmsg_to_numpy

W, H = 1280, 720
CHASE = (800, 600)
PANEL = (448, 336)            # robot-camera panels (320x240 x1.4), each under a 24 px title strip
SLOT_H, TITLE_H = 360, 24
FONT = cv2.FONT_HERSHEY_SIMPLEX
BOLD = cv2.FONT_HERSHEY_DUPLEX
# state -> (BGR colour, caption)
STATES = {
    "DRIVE": ((70, 160, 40), "Following the lane: camera -> Canny + Hough -> P controller"),
    "STOP_SIGN": ((40, 40, 210), "Stop sign detected by YOLO: 3 s stop, then drive on"),
    "STOP_PERSON": ((0, 130, 245), "Pedestrian in the path (YOLO + depth): wait until the path is clear"),
    "STOP_OBSTACLE": ((150, 60, 150), "Obstacle in the path (depth camera): wait until it is clear"),
    "LANE_LOST": ((90, 90, 90), "Lane lost: stopped"),
    "WAIT_DETECTOR": ((90, 90, 90), "Loading the YOLO detector..."),
}
RESUME = {"STOP_SIGN": "Stopped 3 s at the stop sign: driving on",
          "STOP_PERSON": "Path clear for 2 s: driving on",
          "STOP_OBSTACLE": "Path clear for 2 s: driving on"}
# track centre line (stadium: straights y = +-2.5 from x = -1.5 to 1.5, turns of radius 2.5) and sign
STRAIGHT, RADIUS, SIGN = 3.0, 2.5, (1.2, -3.25)


def put(img, text, org, scale=0.55, colour=(235, 235, 235), font=FONT, thick=1):
    cv2.putText(img, text, org, font, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, font, scale, colour, thick, cv2.LINE_AA)


def label(img, text):
    """Dark strip with a title at the top of a panel."""
    strip = img[:26].astype(np.int16)
    img[:26] = (strip * 0.35).astype(np.uint8)
    put(img, text, (8, 18), 0.5)


def track_points():
    pts = [(-STRAIGHT / 2 + s, -RADIUS) for s in np.linspace(0, STRAIGHT, 10)]
    pts += [(STRAIGHT / 2 + RADIUS * math.cos(a), RADIUS * math.sin(a)) for a in np.linspace(-math.pi / 2, math.pi / 2, 30)]
    pts += [(STRAIGHT / 2 - s, RADIUS) for s in np.linspace(0, STRAIGHT, 10)]
    pts += [(-STRAIGHT / 2 + RADIUS * math.cos(a), RADIUS * math.sin(a)) for a in np.linspace(math.pi / 2, 1.5 * math.pi, 30)]
    return pts


class VideoRecorder(Node):
    def __init__(self):
        super().__init__("video_recorder")
        self.declare_parameters("", [("out", os.path.expanduser("~/lane_bot_demo.mp4")), ("fps", 20.0),
                                     ("start_state", "DRIVE"), ("duration", 0.0), ("h264", True)])
        gp = lambda n: self.get_parameter(n).value  # noqa: E731
        self.out, self.fps = os.path.abspath(os.path.expanduser(gp("out"))), float(gp("fps"))
        self.start_state, self.duration, self.h264 = gp("start_state"), float(gp("duration")), bool(gp("h264"))
        os.makedirs(os.path.dirname(self.out), exist_ok=True)
        self.raw = self.out[:-4] + "_mp4v.mp4" if self.h264 and shutil.which("ffmpeg") else self.out
        self.writer = None
        self.t0 = self.next_t = None
        self.frames = 0
        self.done = False

        self.lane = np.zeros((PANEL[1], PANEL[0], 3), np.uint8)
        self.objs = np.zeros((PANEL[1], PANEL[0], 3), np.uint8)
        self.state, self.fields = "", {}
        self.state_since = 0.0
        self.event, self.event_until = "", -1.0
        self.started = not self.start_state
        self.pos, self.trail = None, []
        self.t_sim = 0.0
        self.map_pts = track_points()

        self.create_subscription(Image, "/chase/image_raw", self.on_chase,
                                 QoSProfile(depth=30, reliability=ReliabilityPolicy.RELIABLE))
        self.create_subscription(Image, "/lane/debug", lambda m: self.on_panel(m, "lane"), qos_profile_sensor_data)
        self.create_subscription(Image, "/objects/debug", lambda m: self.on_panel(m, "objs"), qos_profile_sensor_data)
        self.create_subscription(String, "/controller/state", self.on_state, 10)
        self.create_subscription(PointStamped, "/sim/ground_truth", self.on_gt, 10)
        self.get_logger().info(f"Recording to {self.out} at {self.fps:g} fps (simulation time); "
                               f"start at state '{self.start_state or 'now'}', duration {self.duration or 'until stopped'} s")

    # ---------------------------------------------------------------- inputs
    def on_panel(self, msg, which):
        img = cv2.resize(imgmsg_to_numpy(msg)[..., ::-1], PANEL, interpolation=cv2.INTER_LINEAR)
        setattr(self, which, img)

    def on_gt(self, msg):
        self.pos = (msg.point.x, msg.point.y)
        if not self.trail or math.dist(self.trail[-1], self.pos) > 0.05:
            self.trail.append(self.pos)

    def on_state(self, msg):
        parts = msg.data.split()
        if not parts:
            return
        state = parts[0]
        self.fields = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
        if state != self.state:
            if state == "DRIVE" and self.state in RESUME:
                self.event, self.event_until = RESUME[self.state], self.t_sim + 3.0
            self.state, self.state_since = state, self.t_sim
            if not self.started and state == self.start_state:
                self.started = True
                self.get_logger().info(f"state {state}: recording starts")

    def on_chase(self, msg):
        self.t_sim = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        if not self.started or self.done:
            return
        frame = self.compose(cv2.resize(imgmsg_to_numpy(msg)[..., ::-1], CHASE, interpolation=cv2.INTER_AREA))
        if self.writer is None:
            self.writer = cv2.VideoWriter(self.raw, cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (W, H))
            if not self.writer.isOpened():
                raise RuntimeError(f"cannot open {self.raw} for writing")
            self.t0 = self.next_t = self.t_sim
        while self.next_t <= self.t_sim + 1e-6:          # one video frame per 1/fps of simulation time
            self.writer.write(frame)
            self.frames += 1
            self.next_t += 1.0 / self.fps
        if self.duration > 0 and self.t_sim - self.t0 >= self.duration:
            self.done = True

    # ---------------------------------------------------------------- drawing
    def compose(self, chase):
        img = np.zeros((H, W, 3), np.uint8)
        t_rec = 0.0 if self.t0 is None else self.t_sim - self.t0
        label(chase, f"Simulation (CoppeliaSim)   t = {t_rec:5.1f} s")
        img[:CHASE[1], :CHASE[0]] = chase
        mx = CHASE[0] + (W - CHASE[0] - PANEL[0]) // 2
        for k, (panel, title) in enumerate(((self.lane, "Robot camera: lane detection (OpenCV)"),
                                            (self.objs, "Robot camera: YOLO26s detections"))):
            y = k * SLOT_H
            img[y:y + SLOT_H, CHASE[0]:] = (32, 32, 32)
            put(img, title, (CHASE[0] + 10, y + 17), 0.5)
            img[y + TITLE_H:y + TITLE_H + PANEL[1], mx:mx + PANEL[0]] = panel
        cv2.line(img, (CHASE[0], 0), (CHASE[0], H), (60, 60, 60), 2)
        cv2.line(img, (CHASE[0], SLOT_H), (W, SLOT_H), (60, 60, 60), 2)
        self.draw_status(img[CHASE[1]:, :CHASE[0]])
        return img

    def draw_status(self, bar):
        bar[:] = (32, 32, 32)
        colour, caption = STATES.get(self.state, ((90, 90, 90), self.state))
        cv2.rectangle(bar, (14, 12), (262, 58), colour, -1)
        cv2.rectangle(bar, (14, 12), (262, 58), (230, 230, 230), 1)
        size = cv2.getTextSize(self.state or "-", BOLD, 0.8, 2)[0]
        put(bar, self.state or "-", (138 - size[0] // 2, 35 + size[1] // 2), 0.8, (255, 255, 255), BOLD, 2)
        f = self.fields
        if self.state.startswith("STOP"):
            put(bar, f"stopped for {max(0.0, self.t_sim - self.state_since):4.1f} s", (276, 30), 0.55, (120, 200, 255))
        else:
            put(bar, f"speed {f.get('v', '-')} m/s   turn {f.get('w', '-')} rad/s", (276, 30), 0.5)
        obs = f.get("obs", "clear")
        put(bar, f"lane error {f.get('e', '-')}   path obstacle {obs if obs == 'clear' else obs + ' m'}",
            (276, 54), 0.5)
        text = self.event if self.t_sim < self.event_until else caption
        put(bar, text, (16, 96), 0.55, (255, 255, 255))
        self.draw_map(bar)

    def draw_map(self, bar):
        x0, y0, w, h = 640, 8, 152, 104
        cv2.rectangle(bar, (x0, y0), (x0 + w, y0 + h), (55, 55, 55), -1)
        s = min((w - 12) / 8.0, (h - 12) / 7.0)
        to_px = lambda p: (int(x0 + w / 2 + p[0] * s), int(y0 + h / 2 - p[1] * s))  # noqa: E731
        cv2.polylines(bar, [np.array([to_px(p) for p in self.map_pts], np.int32)], True, (200, 200, 200), 1, cv2.LINE_AA)
        cv2.circle(bar, to_px(SIGN), 4, (40, 40, 220), -1, cv2.LINE_AA)
        if len(self.trail) > 1:
            cv2.polylines(bar, [np.array([to_px(p) for p in self.trail[-400:]], np.int32)], False, (70, 160, 40), 1, cv2.LINE_AA)
        if self.pos:
            cv2.circle(bar, to_px(self.pos), 5, (0, 215, 255), -1, cv2.LINE_AA)

    # ---------------------------------------------------------------- output
    def finish(self):
        if self.writer is None:
            self.get_logger().warn("no frame recorded")
            return
        self.writer.release()
        self.writer = None
        secs = self.frames / self.fps
        print(f"[video_recorder] {self.frames} frames = {secs:.1f} s of simulation -> {self.raw}", flush=True)
        if self.raw != self.out:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", self.raw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                   "-crf", "20", "-movflags", "+faststart", self.out]
            if subprocess.run(cmd).returncode == 0:
                os.remove(self.raw)
                print(f"[video_recorder] H.264 -> {self.out}", flush=True)


def main():
    rclpy.init()
    node = VideoRecorder()
    try:
        while rclpy.ok() and not node.done:
            rclpy.spin_once(node, timeout_sec=0.1)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.finish()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
