from glob import glob

from setuptools import setup

package_name = "lane_bot"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="Raed Mogaadi",
    maintainer_email="you@example.com",
    description="Lane-following robot with object detection (CoppeliaSim + ROS 2)",
    license="MIT",
    entry_points={
        "console_scripts": [
            "sim_bridge = lane_bot.sim_bridge:main",
            "lane_detector = lane_bot.lane_detector:main",
            "object_detector = lane_bot.object_detector:main",
            "controller = lane_bot.controller:main",
            "frame_saver = lane_bot.frame_saver:main",
            "metrics = lane_bot.metrics:main",
            "video_recorder = lane_bot.video_recorder:main",
        ],
    },
)
