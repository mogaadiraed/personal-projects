#!/bin/bash
# usage (from PowerShell):  wsl -d Ubuntu-24.04 --exec bash tools/run.sh '<command...>'
# runs a command in WSL with ROS 2 + the venv + the workspace loaded and $WIN_HOST set
D=$(dirname "$(readlink -f "$0")")
source <(tr -d '\r' < "$D/env.sh")
eval "$@"
