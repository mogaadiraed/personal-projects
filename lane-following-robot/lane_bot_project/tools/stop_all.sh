#!/bin/bash
# Stop the whole system cleanly: launch (the bridge stops the simulation) + image viewers.
pkill -INT -f "ros2 launch lane_bot"
for i in $(seq 1 15); do pgrep -f "lane_bot/(sim_bridge|controller|lane_detector|object_detector)" > /dev/null || break; sleep 1; done
pgrep -fa "lane_bot/(sim_bridge|controller|lane_detector|object_detector)" || echo "all lane_bot nodes stopped"
# rqt_image_view ignores SIGTERM -> SIGKILL after 3 s (harmless for a viewer)
V='lib/rqt_image_view/rqt_image_view'
pgrep -f "$V" > /dev/null && { pkill -f "$V"; sleep 3; }
pgrep -f "$V" > /dev/null && pkill -9 -f "$V"
pgrep -f "$V" > /dev/null && echo "viewers still open" || echo "viewers closed"
