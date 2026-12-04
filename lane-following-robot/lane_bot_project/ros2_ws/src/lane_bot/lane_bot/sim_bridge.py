"""sim_bridge: the 'hardware driver' of the digital twin.

CoppeliaSim  <--ZeroMQ remote API-->  this node  <--ROS 2 topics-->  the rest of the system

Publishes  /camera/image_raw  (sensor_msgs/Image, rgb8)
           /camera/depth      (sensor_msgs/Image, 32FC1, metres along the optical axis; every
                               `depth_every` steps -> an RGB-D camera such as a RealSense)
           /joint_states      (sensor_msgs/JointState: wheel angles = encoders)
           /sim/ground_truth  (geometry_msgs/PointStamped: true robot position, for the report)
           /clock             (rosgraph_msgs/Clock: simulation time, for nodes run with use_sim_time)
           /chase/image_raw   (sensor_msgs/Image rgb8, stamped with SIMULATION time; only when
                               `chase_camera` is set: 3D view for the demo video)
Subscribes /cmd_vel           (geometry_msgs/Twist: linear.x [m/s], angular.z [rad/s])

`scene`: optional .ttt file loaded before the simulation starts (Windows path, or a /mnt/... path
from WSL, converted with wslpath).

On the real kit this node is replaced by a camera driver + an L298N/servo driver node;
every other node stays the same.
"""
import subprocess
import time

import numpy as np
import rclpy
from coppeliasim_zmqremoteapi_client import RemoteAPIClient
from geometry_msgs.msg import PointStamped, Twist
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Image, JointState

from .core import diff_drive_wheel_speeds
from .img_utils import depth_to_imgmsg, numpy_to_imgmsg


class SimBridge(Node):
    def __init__(self):
        super().__init__("sim_bridge")
        self.declare_parameters("", [
            ("host", "localhost"),
            ("robot", "/PioneerP3DX"),
            ("port", 23000),
            ("left_motor", "/PioneerP3DX/leftMotor"),
            ("right_motor", "/PioneerP3DX/rightMotor"),
            ("camera", "/PioneerP3DX/camera"),
            ("wheel_radius", 0.0975),       # m   (Pioneer P3-DX)
            ("wheel_separation", 0.331),    # m   (check it in your scene)
            ("max_wheel_speed", 8.0),       # rad/s
            ("flip_h", False),              # set true if test_camera.py says the image is mirrored
            ("cmd_timeout", 0.5),           # s without /cmd_vel -> stop (safety)
            ("stepping", True),             # simulation advances only when this node says so
            ("rate", 20.0),                 # Hz = 1 / simulation time step (default dt = 0.05 s)
            ("depth_every", 4),             # publish depth every N steps (4 -> 5 Hz); 0 = off
            ("scene", ""),                  # load this scene first ("" = use the open scene)
            ("chase_camera", ""),           # e.g. /PioneerP3DX/ChaseCam -> /chase/image_raw ("" = off)
            ("publish_clock", True),        # /clock = simulation time
        ])
        gp = lambda n: self.get_parameter(n).value  # noqa: E731
        self.r, self.L = gp("wheel_radius"), gp("wheel_separation")
        self.max_wheel = gp("max_wheel_speed")
        self.flip_h = bool(gp("flip_h"))
        self.cmd_timeout = gp("cmd_timeout")
        self.stepping = bool(gp("stepping"))
        self.depth_every = int(gp("depth_every"))
        self.n = 0

        self.host, self.port = gp("host"), gp("port")
        self.get_logger().info(f"Connecting to CoppeliaSim at {self.host}:{self.port} ...")
        self.client = RemoteAPIClient(host=self.host, port=self.port)
        self.sim = self.client.require("sim")
        sim = self.sim
        if sim.getSimulationState() != sim.simulation_stopped:
            sim.stopSimulation()
            while sim.getSimulationState() != sim.simulation_stopped:
                time.sleep(0.05)
        scene = gp("scene")
        if scene:
            if scene.startswith("/"):                      # WSL path -> Windows path for CoppeliaSim
                scene = subprocess.check_output(["wslpath", "-w", scene], text=True).strip()
            sim.loadScene(scene)
            self.get_logger().info(f"Scene loaded: {scene}")
        self.robot = sim.getObject(gp("robot"))
        self.lm = sim.getObject(gp("left_motor"))
        self.rm = sim.getObject(gp("right_motor"))
        self.cam = sim.getObject(gp("camera"))
        self.chase = sim.getObject(gp("chase_camera")) if gp("chase_camera") else None
        self.publish_clock = bool(gp("publish_clock"))

        sim.setStepping(self.stepping)
        sim.startSimulation()
        self.get_logger().info("Simulation started (stepping=%s)" % self.stepping)

        self.v = 0.0
        self.w = 0.0
        self.last_cmd = 0.0
        self.pub_img = self.create_publisher(Image, "/camera/image_raw", qos_profile_sensor_data)
        self.pub_depth = self.create_publisher(Image, "/camera/depth", qos_profile_sensor_data)
        self.pub_js = self.create_publisher(JointState, "/joint_states", 10)
        self.pub_gt = self.create_publisher(PointStamped, "/sim/ground_truth", 10)
        self.pub_clock = self.create_publisher(Clock, "/clock", 10)
        # every chase frame matters for the video -> reliable, with room for a slow consumer
        self.pub_chase = self.create_publisher(
            Image, "/chase/image_raw", QoSProfile(depth=30, reliability=ReliabilityPolicy.RELIABLE))
        self.create_subscription(Twist, "/cmd_vel", self.on_cmd, 10)
        self.timer = self.create_timer(1.0 / gp("rate"), self.tick)

    def on_cmd(self, msg: Twist):
        self.v, self.w = msg.linear.x, msg.angular.z
        self.last_cmd = time.monotonic()

    def tick(self):
        sim = self.sim
        # 1) actuators (watchdog: no recent command -> stop)
        v, w = (self.v, self.w) if time.monotonic() - self.last_cmd < self.cmd_timeout else (0.0, 0.0)
        wl, wr = diff_drive_wheel_speeds(v, w, self.r, self.L, self.max_wheel)
        sim.setJointTargetVelocity(self.lm, wl)
        sim.setJointTargetVelocity(self.rm, wr)

        # 2) advance the physics by one step
        if self.stepping:
            sim.step()
        if self.publish_clock or self.chase is not None:
            sim_stamp = Clock().clock
            sim_stamp.sec, sim_stamp.nanosec = divmod(int(round(float(sim.getSimulationTime()) * 1e9)), 10**9)
            if self.publish_clock:
                self.pub_clock.publish(Clock(clock=sim_stamp))
            if self.chase is not None:
                cbuf, cres = sim.getVisionSensorImg(self.chase)
                chase = np.flipud(np.frombuffer(cbuf, dtype=np.uint8).reshape(cres[1], cres[0], 3))
                self.pub_chase.publish(numpy_to_imgmsg(chase, sim_stamp))

        # 3) sensors: camera (rows come bottom-up from OpenGL -> flip) and wheel encoders
        buf, res = sim.getVisionSensorImg(self.cam)
        img = np.frombuffer(buf, dtype=np.uint8).reshape(res[1], res[0], 3)
        img = np.flipud(img)
        if self.flip_h:
            img = np.fliplr(img)
        stamp = self.get_clock().now().to_msg()
        self.pub_img.publish(numpy_to_imgmsg(img, stamp))
        self.n += 1
        if self.depth_every > 0 and self.n % self.depth_every == 0:
            dbuf, dres = sim.getVisionSensorDepth(self.cam, 1)          # option 1 = metres
            depth = np.flipud(np.frombuffer(dbuf, dtype=np.float32).reshape(dres[1], dres[0]))
            if self.flip_h:
                depth = np.fliplr(depth)
            self.pub_depth.publish(depth_to_imgmsg(depth, stamp))

        js = JointState()
        js.header.stamp = stamp
        js.name = ["left_wheel", "right_wheel"]
        js.position = [float(sim.getJointPosition(self.lm)), float(sim.getJointPosition(self.rm))]
        js.velocity = [float(sim.getJointVelocity(self.lm)), float(sim.getJointVelocity(self.rm))]
        self.pub_js.publish(js)

        m = sim.getObjectMatrix(self.robot)              # 12 values, position = m[3], m[7], m[11]
        gt = PointStamped()
        gt.header.stamp = stamp
        gt.header.frame_id = "world"
        gt.point.x, gt.point.y, gt.point.z = float(m[3]), float(m[7]), float(m[11])
        self.pub_gt.publish(gt)

    def stop_sim(self):
        """Stop the robot and the simulation through a NEW connection: Ctrl-C usually interrupts a
        request on the main connection half-way, and its ZeroMQ REQ socket then refuses every call
        ("Operation cannot be accomplished in current state"). Each call is attempted on its own,
        and a 3 s receive timeout avoids hanging if CoppeliaSim is already closed."""
        try:
            import zmq
            client = RemoteAPIClient(host=self.host, port=self.port)
            client.socket.setsockopt(zmq.RCVTIMEO, 3000)
            client.socket.setsockopt(zmq.LINGER, 0)
            sim = client.require("sim")
        except Exception as e:  # CoppeliaSim closed or unreachable
            print(f"[sim_bridge] could not reconnect to stop the simulation: {e}")
            return
        steps = [("stop left wheel", lambda: sim.setJointTargetVelocity(self.lm, 0.0)),
                 ("stop right wheel", lambda: sim.setJointTargetVelocity(self.rm, 0.0)),
                 ("stopSimulation", sim.stopSimulation),
                 ("setStepping(False)", lambda: sim.setStepping(False))]
        for name, call in steps:
            try:
                call()
            except Exception as e:  # CoppeliaSim may already be closed or in another state
                print(f"[sim_bridge] {name} failed: {e}")


def main():
    rclpy.init()
    node = SimBridge()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except Exception:
        if rclpy.ok():       # a real error; otherwise a callback raced the shutdown (SIGTERM): ignore
            raise
    finally:
        node.stop_sim()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
