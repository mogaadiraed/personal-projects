#!/bin/bash
# rebuild the ROS workspace (~/lanebot_ws, whose src/lane_bot is a symlink to this repo)
D=$(dirname "$(readlink -f "$0")")
source <(tr -d '\r' < "$D/env.sh")
cd ~/lanebot_ws && python -m colcon build 2>&1 | tail -1
