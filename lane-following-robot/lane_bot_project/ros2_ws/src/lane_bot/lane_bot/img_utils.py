"""sensor_msgs/Image <-> NumPy without cv_bridge (avoids NumPy/OpenCV version clashes)."""
import array

import numpy as np
from sensor_msgs.msg import Image


def numpy_to_imgmsg(rgb, stamp, frame_id="camera"):
    """HxWx3 uint8 RGB array -> sensor_msgs/Image (rgb8)."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    msg = Image()
    msg.header.stamp = stamp
    msg.header.frame_id = frame_id
    msg.height, msg.width = int(rgb.shape[0]), int(rgb.shape[1])
    msg.encoding = "rgb8"
    msg.is_bigendian = 0
    msg.step = msg.width * 3
    msg.data = array.array("B", rgb.tobytes())
    return msg


def imgmsg_to_numpy(msg):
    """sensor_msgs/Image (rgb8 or bgr8) -> HxWx3 uint8 RGB array (a copy, writable)."""
    if msg.encoding not in ("rgb8", "bgr8"):
        raise ValueError(f"unsupported encoding {msg.encoding}")
    buf = np.frombuffer(msg.data, dtype=np.uint8)
    img = buf.reshape(msg.height, msg.step)[:, : msg.width * 3].reshape(msg.height, msg.width, 3)
    if msg.encoding == "bgr8":
        img = img[..., ::-1]
    return img.copy()


def depth_to_imgmsg(depth, stamp, frame_id="camera"):
    """HxW float32 array (metres) -> sensor_msgs/Image (32FC1, little-endian)."""
    depth = np.ascontiguousarray(depth, dtype="<f4")
    msg = Image()
    msg.header.stamp = stamp
    msg.header.frame_id = frame_id
    msg.height, msg.width = int(depth.shape[0]), int(depth.shape[1])
    msg.encoding = "32FC1"
    msg.is_bigendian = 0
    msg.step = msg.width * 4
    msg.data = array.array("B", depth.tobytes())
    return msg


def imgmsg_to_depth(msg):
    """sensor_msgs/Image (32FC1) -> HxW float32 array (metres)."""
    if msg.encoding != "32FC1":
        raise ValueError(f"unsupported encoding {msg.encoding}")
    dt = ">f4" if msg.is_bigendian else "<f4"
    buf = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)[:, : msg.width * 4]
    return buf.copy().view(dt).reshape(msg.height, msg.width).astype(np.float32)
