"""frame_saver: saves camera frames to disk to build a YOLO training set from the simulation.

ros2 run lane_bot frame_saver --ros-args -p out_dir:=$HOME/dataset/images -p period:=0.5
"""
import os
import time

import cv2
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

from .img_utils import imgmsg_to_numpy


class FrameSaver(Node):
    def __init__(self):
        super().__init__("frame_saver")
        self.declare_parameters("", [("out_dir", os.path.expanduser("~/dataset/images")),
                                     ("period", 0.5)])
        self.out = self.get_parameter("out_dir").value
        self.period = self.get_parameter("period").value
        os.makedirs(self.out, exist_ok=True)
        self.last, self.n = 0.0, 0
        self.create_subscription(Image, "/camera/image_raw", self.on_image, qos_profile_sensor_data)
        self.get_logger().info(f"Saving one frame every {self.period}s to {self.out}")

    def on_image(self, msg):
        now = time.monotonic()
        if now - self.last < self.period:
            return
        self.last = now
        rgb = imgmsg_to_numpy(msg)
        path = os.path.join(self.out, f"frame_{int(time.time()*1000)}.jpg")
        cv2.imwrite(path, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        self.n += 1
        if self.n % 20 == 0:
            self.get_logger().info(f"{self.n} frames saved")


def main():
    rclpy.init()
    node = FrameSaver()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
