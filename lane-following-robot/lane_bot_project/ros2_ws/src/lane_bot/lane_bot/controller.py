"""controller: P controller on the lane error + safety rules from the object detector and depth.

Subscribes /lane/error (Float32), /objects (String JSON), /camera/depth (Image 32FC1)
Publishes  /cmd_vel (Twist), /controller/state (String), /path/obstacle (Float32, m; inf = clear)

Timing uses the node clock: wall time by default, SIMULATION time with use_sim_time:=true (sim_bridge
publishes /clock). In sim time, stop durations and timeouts are exact even if the simulation runs
slower than real time or the data stream pauses (R15).
wait_for_detector:=true -> the robot does not move before the first /objects message (YOLO loaded).
"""
import json
import math

import rclpy
from geometry_msgs.msg import Twist
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import Float32, String

from .core import ControlParams, Driver, PathParams, hazards, path_obstacle
from .img_utils import imgmsg_to_depth


class ControllerNode(Node):
    def __init__(self):
        super().__init__("controller")
        defaults, pdefaults = ControlParams(), PathParams()
        for name, value in {**vars(defaults), **vars(pdefaults)}.items():
            self.declare_parameter(name, value)
        self.declare_parameters("", [("rate", 20.0), ("lane_timeout", 0.5), ("objects_timeout", 1.0),
                                     ("depth_timeout", 1.0), ("wait_for_detector", False)])
        self.wait_for_detector = bool(self.get_parameter("wait_for_detector").value)
        cp = ControlParams(**{k: self.get_parameter(k).value for k in vars(defaults)})
        self.pp = PathParams(**{k: self.get_parameter(k).value for k in vars(pdefaults)})
        self.driver = Driver(cp)
        self.cp = cp
        self.lane_timeout = self.get_parameter("lane_timeout").value
        self.objects_timeout = self.get_parameter("objects_timeout").value
        self.depth_timeout = self.get_parameter("depth_timeout").value

        self.err, self.err_t = float("nan"), 0.0
        self.objs, self.objs_t = None, 0.0
        self.obs, self.obs_t = math.inf, 0.0
        self.state = ""
        self.create_subscription(Float32, "/lane/error", self.on_err, 10)
        self.create_subscription(String, "/objects", self.on_objs, 10)
        self.create_subscription(Image, "/camera/depth", self.on_depth, qos_profile_sensor_data)
        self.pub = self.create_publisher(Twist, "/cmd_vel", 10)
        self.pub_state = self.create_publisher(String, "/controller/state", 10)
        self.pub_obs = self.create_publisher(Float32, "/path/obstacle", 10)
        self.create_timer(1.0 / self.get_parameter("rate").value, self.tick)

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_err(self, msg):
        self.err, self.err_t = msg.data, self.now()

    def on_objs(self, msg):
        self.objs, self.objs_t = json.loads(msg.data), self.now()

    def on_depth(self, msg):
        self.obs, self.obs_t = path_obstacle(imgmsg_to_depth(msg), self.pp), self.now()
        self.pub_obs.publish(Float32(data=float(self.obs)))

    def tick(self):
        now = self.now()
        err = self.err if now - self.err_t < self.lane_timeout else float("nan")
        person, stop = False, False
        if self.objs is not None and now - self.objs_t < self.objects_timeout:
            person, stop = hazards(self.objs["objects"], self.objs["width"], self.objs["height"], self.cp)
        obs = self.obs if now - self.obs_t < self.depth_timeout else math.inf
        if self.wait_for_detector and self.objs is None:
            state, v, w = "WAIT_DETECTOR", 0.0, 0.0
        else:
            state, v, w = self.driver.step(now, err, person, stop, obs)

        cmd = Twist()
        cmd.linear.x, cmd.angular.z = float(v), float(w)
        self.pub.publish(cmd)
        if state != self.state:
            self.get_logger().info(f"state -> {state}" + ("" if math.isinf(obs) else f" (path obstacle {obs:.2f} m)"))
            self.state = state
        e_txt = "nan" if math.isnan(err) else f"{err:+.2f}"
        o_txt = "clear" if math.isinf(obs) else f"{obs:.2f}"
        self.pub_state.publish(String(data=f"{state} e={e_txt} v={v:.2f} w={w:+.2f} obs={o_txt}"))


def main():
    rclpy.init()
    node = ControllerNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            node.pub.publish(Twist())       # stop the robot on exit
        except Exception:
            pass
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
