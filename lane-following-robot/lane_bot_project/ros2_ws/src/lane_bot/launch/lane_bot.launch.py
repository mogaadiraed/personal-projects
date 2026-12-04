"""Start the whole system:  ros2 launch lane_bot lane_bot.launch.py

Arguments (all optional):
  detector:=true|false     (false = lane following only, no YOLO)
  backend:=yolo|ssd        model:=~/models/yolo26s.pt (or yolo26n.pt, or /path/to/best.pt)
  flip_h:=false|true       kp:=1.2   v_max:=0.25
  host:=$WIN_HOST          (machine running CoppeliaSim; falls back to localhost)
  sim_time:=true|false     (controller timing in simulation time, from sim_bridge's /clock)
With the detector on, the robot waits for YOLO to be loaded before it moves.
The final demo (demo scene + video) is demo.launch.py.
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import EnvironmentVariable, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    arg = LaunchConfiguration
    args = [
        DeclareLaunchArgument("detector", default_value="true"),
        DeclareLaunchArgument("backend", default_value="yolo"),
        DeclareLaunchArgument("model", default_value=PathJoinSubstitution(
            [EnvironmentVariable("HOME"), "models", "yolo26s.pt"])),
        DeclareLaunchArgument("flip_h", default_value="false"),
        DeclareLaunchArgument("kp", default_value="1.2"),
        DeclareLaunchArgument("v_max", default_value="0.25"),
        # WSL with NAT networking: CoppeliaSim runs on the Windows host ($WIN_HOST, set in ~/.bashrc)
        DeclareLaunchArgument("host", default_value=EnvironmentVariable("WIN_HOST", default_value="localhost")),
        DeclareLaunchArgument("sim_time", default_value="true"),
    ]
    nodes = [
        Node(package="lane_bot", executable="sim_bridge", name="sim_bridge", output="screen",
             parameters=[{"flip_h": ParameterValue(arg("flip_h"), value_type=bool),
                          "host": arg("host")}]),
        Node(package="lane_bot", executable="lane_detector", name="lane_detector", output="screen"),
        Node(package="lane_bot", executable="object_detector", name="object_detector", output="screen",
             condition=IfCondition(arg("detector")),
             parameters=[{"backend": arg("backend"), "model": arg("model")}]),
        Node(package="lane_bot", executable="controller", name="controller", output="screen",
             parameters=[{"kp": ParameterValue(arg("kp"), value_type=float),
                          "v_max": ParameterValue(arg("v_max"), value_type=float),
                          "use_sim_time": ParameterValue(arg("sim_time"), value_type=bool),
                          "wait_for_detector": ParameterValue(arg("detector"), value_type=bool)}]),
    ]
    return LaunchDescription(args + nodes)
