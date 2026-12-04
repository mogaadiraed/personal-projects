"""Final demo:  ros2 launch lane_bot demo.launch.py host:=$WIN_HOST     (CoppeliaSim open, stopped)

sim_bridge loads the demo scene (scenes/lane_world_demo.ttt: crossing pedestrian, pedestrian beside the
lane, stop sign, chase camera) and the whole system runs in SIMULATION time. video_recorder writes the
side-by-side video; when `duration` simulation seconds are recorded, the launch ends by itself.

Arguments (all optional):
  host:=$WIN_HOST
  scene:=<.ttt>                default <project>/scenes/lane_world_demo.ttt
  record:=true|false           false = just run the demo (no video)
  out:=<.mp4>                  default <project>/demo/demo.mp4
  metrics_csv:=<.csv>          default <project>/demo/demo_metrics.csv (lane-following metrics)
  duration:=160                simulation seconds to record (0 = until Ctrl-C): 2 laps, 2 crossings
  model:=~/models/yolo26s.pt
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, RegisterEventHandler
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import EnvironmentVariable, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def project_root():
    """<workspace>/src/lane_bot is a symlink to <project>/ros2_ws/src/lane_bot (see README)."""
    share = get_package_share_directory("lane_bot")                 # <ws>/install/lane_bot/share/lane_bot
    src = os.path.realpath(os.path.join(share, "..", "..", "..", "..", "src", "lane_bot"))
    root = os.path.abspath(os.path.join(src, "..", "..", ".."))
    return root if os.path.isdir(os.path.join(root, "scenes")) else os.getcwd()


def generate_launch_description():
    arg = LaunchConfiguration
    root = project_root()
    args = [
        DeclareLaunchArgument("host", default_value=EnvironmentVariable("WIN_HOST", default_value="localhost")),
        DeclareLaunchArgument("scene", default_value=os.path.join(root, "scenes", "lane_world_demo.ttt")),
        DeclareLaunchArgument("record", default_value="true"),
        DeclareLaunchArgument("out", default_value=os.path.join(root, "demo", "demo.mp4")),
        DeclareLaunchArgument("metrics_csv", default_value=os.path.join(root, "demo", "demo_metrics.csv")),
        DeclareLaunchArgument("duration", default_value="160"),
        DeclareLaunchArgument("model", default_value=PathJoinSubstitution(
            [EnvironmentVariable("HOME"), "models", "yolo26s.pt"])),
    ]
    sim_time = {"use_sim_time": True}
    recorder = Node(package="lane_bot", executable="video_recorder", name="video_recorder", output="screen",
                    condition=IfCondition(arg("record")),
                    parameters=[{"out": arg("out"), "duration": ParameterValue(arg("duration"), value_type=float)}])
    nodes = [
        Node(package="lane_bot", executable="sim_bridge", name="sim_bridge", output="screen",
             parameters=[{"host": arg("host"), "scene": arg("scene"),
                          "chase_camera": "/PioneerP3DX/ChaseCam"}]),
        Node(package="lane_bot", executable="lane_detector", name="lane_detector", output="screen"),
        Node(package="lane_bot", executable="object_detector", name="object_detector", output="screen",
             parameters=[{"model": arg("model")}]),
        Node(package="lane_bot", executable="controller", name="controller", output="screen",
             parameters=[{**sim_time, "wait_for_detector": True}]),
        Node(package="lane_bot", executable="metrics", name="metrics", output="screen",
             condition=IfCondition(arg("record")),
             parameters=[{"csv": arg("metrics_csv")}]),
        recorder,
        # recording finished -> stop everything (sim_bridge stops the simulation on exit)
        RegisterEventHandler(OnProcessExit(target_action=recorder,
                                           on_exit=[EmitEvent(event=Shutdown(reason="recording finished"))])),
    ]
    return LaunchDescription(args + nodes)
