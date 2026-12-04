"""metrics: measures how well the robot follows the lane, for the report.

Uses the TRUE robot position from the simulator (/sim/ground_truth) and the known track
geometry to compute the lateral deviation from the lane centre. Writes a CSV when you stop it.

ros2 run lane_bot metrics --ros-args -p csv:=$HOME/run1.csv
"""
import csv
import math
import os

import rclpy
from geometry_msgs.msg import PointStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import String


def lateral_deviation(x, y, straight=3.0, radius=2.5):
    """Signed distance (m) from the centre line of the stadium track (+ = outside of the oval)."""
    half = straight / 2
    if -half <= x <= half:
        return abs(y) - radius
    cx = half if x > half else -half
    return math.hypot(x - cx, y) - radius


class Metrics(Node):
    def __init__(self):
        super().__init__("metrics")
        self.declare_parameters("", [("straight", 3.0), ("radius", 2.5),
                                     ("csv", os.path.expanduser("~/lane_metrics.csv"))])
        self.straight = self.get_parameter("straight").value
        self.radius = self.get_parameter("radius").value
        self.csv = self.get_parameter("csv").value
        self.rows, self.state, self.dist, self.prev = [], "", 0.0, None
        self.create_subscription(PointStamped, "/sim/ground_truth", self.on_gt, 10)
        self.create_subscription(String, "/controller/state", self.on_state, 10)

    def on_state(self, msg):
        self.state = msg.data.split()[0] if msg.data else ""

    def on_gt(self, msg):
        x, y = msg.point.x, msg.point.y
        if self.prev is not None:
            self.dist += math.hypot(x - self.prev[0], y - self.prev[1])
        self.prev = (x, y)
        t = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        d = lateral_deviation(x, y, self.straight, self.radius)
        self.rows.append((t, x, y, d, self.dist, self.state))

    def summary(self):
        if not self.rows:
            print("[metrics] no data received")
            return
        devs = [abs(r[3]) for r in self.rows]
        rms = math.sqrt(sum(d * d for d in devs) / len(devs))
        print(f"[metrics] samples={len(devs)} distance={self.dist:.1f} m  "
              f"mean|dev|={100 * sum(devs) / len(devs):.1f} cm  rms={100 * rms:.1f} cm  "
              f"max|dev|={100 * max(devs):.1f} cm")
        os.makedirs(os.path.dirname(os.path.abspath(self.csv)), exist_ok=True)
        with open(self.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t", "x", "y", "lateral_dev_m", "distance_m", "state"])
            w.writerows(self.rows)
        print(f"[metrics] CSV written to {self.csv}")


def main():
    rclpy.init()
    node = Metrics()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.summary()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
