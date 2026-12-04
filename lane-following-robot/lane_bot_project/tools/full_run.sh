#!/bin/bash
# Full system (lane following + YOLO + controller) + two image viewers on the Windows desktop (WSLg).
# Stop with: bash tools/stop_all.sh
set -m
D=$(dirname "$(readlink -f "$0")")
source <(tr -d '\r' < "$D/env.sh")
LOG=/tmp/full_run; rm -rf $LOG; mkdir -p $LOG
echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY WIN_HOST=$WIN_HOST"

ros2 launch lane_bot lane_bot.launch.py "$@" > $LOG/launch.log 2>&1 &
LPID=$!
for i in $(seq 1 60); do grep -q "Simulation started" $LOG/launch.log && break; sleep 1; done
grep -q "Simulation started" $LOG/launch.log && echo "simulation started" || { echo "bridge did not start"; tail -20 $LOG/launch.log; }

ros2 run rqt_image_view rqt_image_view /objects/debug > $LOG/view_objects.log 2>&1 &
ros2 run rqt_image_view rqt_image_view /lane/debug > $LOG/view_lane.log 2>&1 &
wait $LPID
echo "launch ended"; tail -5 $LOG/launch.log
