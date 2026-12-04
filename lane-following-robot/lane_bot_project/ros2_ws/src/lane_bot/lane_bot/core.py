"""ROS-independent algorithms: lane detection, robot kinematics and the driving decision.

Keeping them here (pure Python + OpenCV + NumPy) means they can be unit-tested without
ROS, and reused unchanged on the real robot.
"""
from dataclasses import dataclass, field
import math

import cv2
import numpy as np


# --------------------------------------------------------------------------------------
# 1. Lane detection: grey -> blur -> Canny -> region of interest -> Hough -> lane centre
# --------------------------------------------------------------------------------------
@dataclass
class LaneParams:
    roi_top: float = 0.45        # ignore everything above this fraction of the image height
    canny_low: int = 50
    canny_high: int = 150
    hough_threshold: int = 20    # votes needed for a line
    min_line_length: int = 15    # px
    max_line_gap: int = 15       # px
    min_abs_slope: float = 0.3   # reject almost-horizontal segments
    eval_row: float = 0.75       # look-ahead row (fraction of height) where the centre is measured
    lane_width_init: float = 0.9  # first guess of the lane width at eval_row (fraction of width)


@dataclass
class LaneResult:
    error: float                 # (lane centre - image centre) / (width/2); NaN if no lane
    left_x: float                # x of the left line at eval_row (NaN if not seen)
    right_x: float
    centre_x: float
    segments_left: list = field(default_factory=list)
    segments_right: list = field(default_factory=list)


class LaneDetector:
    """Classic lane detector. error > 0 means the lane centre is to the RIGHT of the image
    centre, so the robot must turn right (negative angular velocity in ROS)."""

    def __init__(self, params: LaneParams = None):
        self.p = params or LaneParams()
        self.lane_px = None      # remembered lane width (px) at eval_row

    def edges(self, rgb):
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blur, self.p.canny_low, self.p.canny_high)
        y0 = int(self.p.roi_top * edges.shape[0])
        edges[:y0, :] = 0
        return edges

    def process(self, rgb) -> LaneResult:
        h, w = rgb.shape[:2]
        p = self.p
        if self.lane_px is None:
            self.lane_px = p.lane_width_init * w
        edges = self.edges(rgb)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, p.hough_threshold,
                                minLineLength=p.min_line_length, maxLineGap=p.max_line_gap)
        left, right = [], []
        if lines is not None:
            for x1, y1, x2, y2 in lines.reshape(-1, 4).tolist():
                if x1 == x2:                      # vertical: decide by position
                    (left if x1 < w / 2 else right).append((x1, y1, x2, y2))
                    continue
                slope = (y2 - y1) / (x2 - x1)     # image y axis points DOWN
                if abs(slope) < p.min_abs_slope:
                    continue
                # left boundary rises to the right (negative slope), right boundary the opposite
                (left if slope < 0 else right).append((x1, y1, x2, y2))

        y_eval = p.eval_row * h
        xl = self._fit_x(left, y_eval)
        xr = self._fit_x(right, y_eval)

        if not math.isnan(xl) and not math.isnan(xr) and xr > xl:
            width = xr - xl
            if 0.3 * w < width < 2.5 * w:         # plausible -> slowly update memory
                self.lane_px = 0.8 * self.lane_px + 0.2 * width
            centre = 0.5 * (xl + xr)
        elif not math.isnan(xl):
            centre = xl + self.lane_px / 2
        elif not math.isnan(xr):
            centre = xr - self.lane_px / 2
        else:
            return LaneResult(float("nan"), xl, xr, float("nan"), left, right)

        error = float(np.clip((centre - w / 2) / (w / 2), -1.5, 1.5))
        return LaneResult(error, xl, xr, centre, left, right)

    @staticmethod
    def _fit_x(segments, y_eval):
        """Fit x = a*y + b through all segment end points and evaluate at y_eval."""
        if not segments:
            return float("nan")
        pts = np.array(segments, dtype=float).reshape(-1, 2)   # (x, y) pairs
        if np.ptp(pts[:, 1]) < 1e-6:
            return float("nan")
        a, b = np.polyfit(pts[:, 1], pts[:, 0], 1)
        return float(a * y_eval + b)

    def draw(self, rgb, res: LaneResult):
        """Return a debug image (RGB) with the detected segments and the lane centre."""
        out = rgb.copy()
        h, w = out.shape[:2]
        y0 = int(self.p.roi_top * h)
        ye = int(self.p.eval_row * h)
        cv2.line(out, (0, y0), (w - 1, y0), (255, 255, 0), 1)
        for x1, y1, x2, y2 in res.segments_left:
            cv2.line(out, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2)
        for x1, y1, x2, y2 in res.segments_right:
            cv2.line(out, (int(x1), int(y1)), (int(x2), int(y2)), (255, 0, 0), 2)
        cv2.line(out, (w // 2, ye - 8), (w // 2, ye + 8), (255, 255, 255), 1)
        if not math.isnan(res.centre_x):
            cv2.circle(out, (int(res.centre_x), ye), 5, (0, 255, 0), -1)
        txt = "LANE LOST" if math.isnan(res.error) else f"e={res.error:+.2f}"
        cv2.putText(out, txt, (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        return out


# --------------------------------------------------------------------------------------
# 2. Kinematics
# --------------------------------------------------------------------------------------
def diff_drive_wheel_speeds(v, w, wheel_radius, wheel_separation, max_wheel=None):
    """(v [m/s], w [rad/s]) -> (left, right) wheel speeds [rad/s] for a differential drive."""
    wl = (v - w * wheel_separation / 2.0) / wheel_radius
    wr = (v + w * wheel_separation / 2.0) / wheel_radius
    if max_wheel:
        k = max(abs(wl), abs(wr)) / max_wheel
        if k > 1.0:                 # scale both, keeps the turning radius
            wl, wr = wl / k, wr / k
    return wl, wr


def ackermann_steering_angle(v, w, wheelbase, max_angle=math.radians(30)):
    """(v, w) -> front steering angle [rad] for a car-like robot (servo steering, as on the kit)."""
    if abs(v) < 1e-6:
        return 0.0
    return float(np.clip(math.atan(w * wheelbase / v), -max_angle, max_angle))


# --------------------------------------------------------------------------------------
# 3. Driving decision (P controller + rules from the object detector)
# --------------------------------------------------------------------------------------
@dataclass
class ControlParams:
    v_max: float = 0.25            # m/s on a straight lane
    v_min: float = 0.08            # m/s in sharp corrections
    kp: float = 1.2                # rad/s per unit of lane error  (P controller)
    w_max: float = 1.0             # rad/s
    slow_k: float = 0.6            # how much to slow down with |error|
    person_min_bottom: float = 0.40  # feet (box bottom) lower than this fraction of the image
                                     # height = person closer than ~1.5 m on flat ground
    corridor: float = 0.5          # central fraction of the image width = "in our path"
    stop_sign_min_h: float = 0.18  # stop-sign box taller than this fraction = closer than ~1.5 m
    stop_sign_min_aspect: float = 0.7  # a stop sign is an octagon: its box is ~square (w/h 0.9-1.1).
    stop_sign_max_aspect: float = 1.4  # yolo26s sometimes calls the curved inner lane line at the image
                                       # edge a "stop sign" (thin box, w/h ~0.3) -> rejected
    stop_sign_edge_px: float = 2.0     # a stop-sign box touching the left/right image border is ignored
    stop_time: float = 3.0         # s to wait at a stop sign
    stop_cooldown: float = 6.0     # s during which the same stop sign is ignored
    clear_time: float = 2.0        # s the path must stay clear before driving on after a person/obstacle
                                   # stop (YOLO alone flickers: without this hold the robot creeps)
    obstacle_stop_dist: float = 0.9  # m ahead of the camera: anything in the path closer -> stop (depth).
                                     # Safety net: normally YOLO stops the robot first (~1.5 m); depth
                                     # catches what YOLO misses (unknown obstacle, missed frames)
    hold_dist: float = 2.0         # m: while stopped, anything still in the path within this range keeps
                                   # the stop (the pedestrian stays "seen" even when YOLO loses him).
                                   # Must stay < ~2.4 m: on the curves the straight corridor reaches
                                   # outside the lane beyond that (Bill beside the lane seen at 2.45 m)


def hazards(objects, img_w, img_h, cp: ControlParams):
    """objects: list of dicts {label, conf, box:[x1,y1,x2,y2]} -> (person_in_path, stop_sign_close).
    A stop sign counts when its box is tall enough (close) AND plausibly shaped (stop_sign_shape_ok)."""
    person, stop = False, False
    for o in objects:
        x1, y1, x2, y2 = o["box"]
        hb = (y2 - y1) / img_h
        cx = 0.5 * (x1 + x2)
        label = o["label"].lower()
        if label == "person" and abs(cx - img_w / 2) < cp.corridor * img_w / 2 \
                and y2 / img_h > cp.person_min_bottom:
            person = True
        elif "stop" in label and hb > cp.stop_sign_min_h and stop_sign_shape_ok(o["box"], img_w, cp):
            stop = True
    return person, stop


def stop_sign_shape_ok(box, img_w, cp: ControlParams):
    """Plausibility of a stop-sign box: roughly square and fully inside the image (left/right)."""
    x1, y1, x2, y2 = box
    aspect = (x2 - x1) / max(1.0, y2 - y1)
    inside = x1 > cp.stop_sign_edge_px and x2 < img_w - cp.stop_sign_edge_px
    return cp.stop_sign_min_aspect <= aspect <= cp.stop_sign_max_aspect and inside


@dataclass
class PathParams:
    """Depth camera geometry + the robot's path corridor (used to range obstacles in front)."""
    cam_height: float = 0.35       # m above the floor (setup_scene.py: 0.35; measured 0.346)
    cam_pitch_deg: float = 20.0    # camera tilted down
    cam_fov_deg: float = 80.0      # CoppeliaSim perspective angle = field of view of the LARGER image side
    corridor_half: float = 0.30    # m: robot half-width (0.19) + margin
    min_height: float = 0.12       # m: lower points are floor (lane paint, small pitch of the robot)
    max_height: float = 2.0        # m
    max_range: float = 3.0         # m ahead of the camera
    min_pixels: int = 40           # fewer obstacle pixels than this = noise


def path_obstacle(depth, pp: PathParams = None):
    """Distance (m, ahead of the camera, along the floor) of the nearest thing standing up in the
    robot's path, or inf if the path is clear.

    depth: HxW float32 array, metres along the optical axis (sim.getVisionSensorDepth option 1),
           row 0 = top of the image (same orientation as the RGB image).
    Every pixel is back-projected to a 3D point in the robot frame; a point is an obstacle when it
    is inside the corridor |lateral| < corridor_half and between min_height and max_height above
    the floor."""
    pp = pp or PathParams()
    h, w = depth.shape
    f = (max(w, h) / 2.0) / math.tan(math.radians(pp.cam_fov_deg) / 2.0)
    a = (np.arange(w) - (w - 1) / 2.0) / f            # x / z  (image right)
    b = (np.arange(h) - (h - 1) / 2.0) / f            # y / z  (image down)
    th = math.radians(pp.cam_pitch_deg)
    z = np.asarray(depth, dtype=np.float32)
    fwd = z * (math.cos(th) - b * math.sin(th))[:, None]          # along the floor, ahead of the camera
    up = pp.cam_height - z * (math.sin(th) + b * math.cos(th))[:, None]
    lateral = z * a[None, :]
    m = ((np.abs(lateral) < pp.corridor_half) & (up > pp.min_height) & (up < pp.max_height)
         & (fwd > 0.0) & (fwd < pp.max_range))
    if int(m.sum()) < pp.min_pixels:
        return math.inf
    return float(np.percentile(fwd[m], 5))


class Driver:
    """State machine: DRIVE / STOP_PERSON / STOP_OBSTACLE / STOP_SIGN / LANE_LOST.

    Person / obstacle stop: triggered by YOLO (person in the corridor, feet low in the image) OR by
    the depth camera (anything in the path closer than obstacle_stop_dist). While stopped, anything
    still in the path within hold_dist keeps the stop; the robot drives on once the path has been
    clear for clear_time. The stop is labelled STOP_PERSON as soon as YOLO confirms a person."""

    def __init__(self, cp: ControlParams = None):
        self.cp = cp or ControlParams()
        self.stop_until = -math.inf
        self.cooldown_until = -math.inf
        self.block_until = -math.inf
        self.block_state = "STOP_OBSTACLE"

    def step(self, t, lane_error, person_in_path, stop_sign_close, obstacle_dist=math.inf):
        cp = self.cp
        if stop_sign_close and t > self.cooldown_until:
            self.stop_until = t + cp.stop_time
            self.cooldown_until = self.stop_until + cp.stop_cooldown
        blocked = t < self.block_until
        if person_in_path or obstacle_dist < cp.obstacle_stop_dist or (blocked and obstacle_dist < cp.hold_dist):
            if not blocked:
                self.block_state = "STOP_OBSTACLE"
            if person_in_path:
                self.block_state = "STOP_PERSON"
            self.block_until = t + cp.clear_time
        if t < self.block_until:
            return self.block_state, 0.0, 0.0
        if t < self.stop_until:
            return "STOP_SIGN", 0.0, 0.0
        if lane_error is None or math.isnan(lane_error):
            return "LANE_LOST", 0.0, 0.0
        w = float(np.clip(-cp.kp * lane_error, -cp.w_max, cp.w_max))
        v = max(cp.v_min, cp.v_max * (1.0 - cp.slow_k * min(1.0, abs(lane_error))))
        return "DRIVE", v, w
