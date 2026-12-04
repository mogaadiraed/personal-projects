"""object_detector: real-time object detection with YOLO (Ultralytics) or SSD-MobileNet (torchvision).

Subscribes /camera/image_raw
Publishes  /objects        (std_msgs/String, JSON: {"width","height","objects":[{label,conf,box}]})
           /objects/debug  (sensor_msgs/Image with boxes)

Parameters: backend = "yolo" | "ssd", model = "yolo26s.pt" (or yolo26n.pt, or your fine-tuned best.pt),
            conf, imgsz, rate (Hz), classes (list of labels to keep; empty = all), device.
"""
import json
import time

import cv2
import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String

from .img_utils import imgmsg_to_numpy, numpy_to_imgmsg


class YoloBackend:
    def __init__(self, model, conf, imgsz, device):
        from ultralytics import YOLO          # weights download automatically on first use
        self.model = YOLO(model)
        self.conf, self.imgsz, self.device = conf, imgsz, device

    def __call__(self, rgb):
        bgr = np.ascontiguousarray(rgb[..., ::-1])   # Ultralytics expects OpenCV (BGR) arrays
        r = self.model.predict(bgr, imgsz=self.imgsz, conf=self.conf, device=self.device,
                               verbose=False)[0]
        boxes = r.boxes.xyxy.cpu().numpy()
        confs = r.boxes.conf.cpu().numpy()
        cls = r.boxes.cls.cpu().numpy().astype(int)
        return [{"label": r.names[c], "conf": float(s), "box": [float(v) for v in b]}
                for b, s, c in zip(boxes, confs, cls)]


class SsdBackend:
    """SSDLite320 + MobileNetV3 pretrained on COCO (the 'SSD MobileNet' option of the project)."""

    def __init__(self, conf, device):
        import torch
        from torchvision.models.detection import (SSDLite320_MobileNet_V3_Large_Weights,
                                                  ssdlite320_mobilenet_v3_large)
        weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT
        self.torch = torch
        self.device = device
        self.model = ssdlite320_mobilenet_v3_large(weights=weights).eval().to(device)
        self.names = weights.meta["categories"]
        self.conf = conf

    def __call__(self, rgb):
        t = self.torch.from_numpy(rgb).permute(2, 0, 1).float().div(255.0).to(self.device)
        with self.torch.no_grad():
            out = self.model([t])[0]
        res = []
        for b, s, c in zip(out["boxes"].cpu().numpy(), out["scores"].cpu().numpy(),
                           out["labels"].cpu().numpy()):
            if s >= self.conf:
                res.append({"label": self.names[int(c)], "conf": float(s),
                            "box": [float(v) for v in b]})
        return res


class ObjectDetectorNode(Node):
    def __init__(self):
        super().__init__("object_detector")
        self.declare_parameters("", [
            ("backend", "yolo"),
            ("model", "yolo26s.pt"),
            ("conf", 0.35),
            ("imgsz", 320),
            ("rate", 5.0),
            ("device", "cpu"),
            ("classes", ["person", "stop sign", "car", "traffic light"]),
        ])
        gp = lambda n: self.get_parameter(n).value  # noqa: E731
        backend = gp("backend")
        if backend == "ssd":
            self.detect = SsdBackend(gp("conf"), gp("device"))
        else:
            self.detect = YoloBackend(gp("model"), gp("conf"), gp("imgsz"), gp("device"))
        self.keep = {c.lower() for c in gp("classes") if c}
        self.get_logger().info(f"Backend: {backend}, keeping classes: {sorted(self.keep) or 'all'}")

        self.latest = None
        self.create_subscription(Image, "/camera/image_raw", self.on_image, qos_profile_sensor_data)
        self.pub = self.create_publisher(String, "/objects", 10)
        self.pub_dbg = self.create_publisher(Image, "/objects/debug", qos_profile_sensor_data)
        self.create_timer(1.0 / gp("rate"), self.tick)

    def on_image(self, msg):
        self.latest = msg               # keep only the newest frame (no backlog)

    def tick(self):
        if self.latest is None:
            return
        msg, self.latest = self.latest, None
        rgb = imgmsg_to_numpy(msg)
        t0 = time.perf_counter()
        objs = self.detect(rgb)
        if self.keep:
            objs = [o for o in objs if o["label"].lower() in self.keep]
        dt_ms = (time.perf_counter() - t0) * 1000.0
        h, w = rgb.shape[:2]
        self.pub.publish(String(data=json.dumps(
            {"width": w, "height": h, "latency_ms": round(dt_ms, 1), "objects": objs})))

        dbg = rgb.copy()
        for o in objs:
            x1, y1, x2, y2 = map(int, o["box"])
            cv2.rectangle(dbg, (x1, y1), (x2, y2), (255, 200, 0), 2)
            cv2.putText(dbg, f"{o['label']} {o['conf']:.2f}", (x1, max(10, y1 - 3)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 200, 0), 1)
        cv2.putText(dbg, f"{dt_ms:.0f} ms", (5, h - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
        self.pub_dbg.publish(numpy_to_imgmsg(dbg, msg.header.stamp))


def main():
    rclpy.init()
    node = ObjectDetectorNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
