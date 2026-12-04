"""lane_detector: Canny + Hough lane detection.

Subscribes /camera/image_raw
Publishes  /lane/error (std_msgs/Float32, NaN when no lane is seen)
           /lane/debug (sensor_msgs/Image with the detected lines drawn)
"""
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import Float32

from .core import LaneDetector, LaneParams
from .img_utils import imgmsg_to_numpy, numpy_to_imgmsg


class LaneDetectorNode(Node):
    def __init__(self):
        super().__init__("lane_detector")
        defaults = LaneParams()
        for name, value in vars(defaults).items():          # every LaneParams field is a ROS param
            self.declare_parameter(name, value)
        self.declare_parameter("publish_debug", True)
        params = LaneParams(**{k: self.get_parameter(k).value for k in vars(defaults)})
        self.detector = LaneDetector(params)
        self.publish_debug = self.get_parameter("publish_debug").value

        self.pub_err = self.create_publisher(Float32, "/lane/error", 10)
        self.pub_dbg = self.create_publisher(Image, "/lane/debug", qos_profile_sensor_data)
        self.create_subscription(Image, "/camera/image_raw", self.on_image, qos_profile_sensor_data)

    def on_image(self, msg: Image):
        rgb = imgmsg_to_numpy(msg)
        res = self.detector.process(rgb)
        self.pub_err.publish(Float32(data=float(res.error)))
        if self.publish_debug:
            self.pub_dbg.publish(numpy_to_imgmsg(self.detector.draw(rgb, res), msg.header.stamp))


def main():
    rclpy.init()
    node = LaneDetectorNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
