# sourced by the other WSL helper scripts
source /opt/ros/jazzy/setup.bash
source ~/venvs/lanebot/bin/activate
source ~/lanebot_ws/install/setup.bash
export WIN_HOST=$(ip route show default | awk '{print $3}')
