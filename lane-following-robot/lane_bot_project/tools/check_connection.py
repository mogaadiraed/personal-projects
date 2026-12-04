#!/usr/bin/env python3
"""Check that ROS 2 in WSL can talk to CoppeliaSim on Windows (ZeroMQ remote API).

Run it in WSL, with CoppeliaSim open on Windows:
    python3 tools/check_connection.py                 # host = $WIN_HOST (set in ~/.bashrc)
    python3 tools/check_connection.py --host 172.x.x.x

It checks, in order:
  1. the TCP port 23000 on the Windows host is reachable (CoppeliaSim running + firewall rule);
  2. CoppeliaSim answers remote API calls (no modal dialog blocking it);
  3. which scene is open and whether it contains the robot (/PioneerP3DX).
Nothing in the scene is changed.
"""
import argparse
import os
import socket
import sys
import threading


def tcp_reachable(host, port, timeout):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, ""
    except OSError as e:
        return False, str(e)


def query_sim(host, port, result):
    """Runs in a thread: a blocked CoppeliaSim would otherwise hang the script forever."""
    try:
        from coppeliasim_zmqremoteapi_client import RemoteAPIClient
        sim = RemoteAPIClient(host=host, port=port).require("sim")
        result["version"] = sim.getInt32Param(sim.intparam_program_version)
        result["state"] = sim.getSimulationState()
        result["stopped"] = sim.simulation_stopped
        result["scene"] = sim.getStringParam(sim.stringparam_scene_path_and_name)
        result["robot"] = sim.getObject("/PioneerP3DX", {"noError": True})
    except Exception as e:  # noqa: BLE001  (report any client error to the user)
        result["error"] = f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=os.environ.get("WIN_HOST", "localhost"),
                    help="machine running CoppeliaSim (default: $WIN_HOST, else localhost)")
    ap.add_argument("--port", type=int, default=23000, help="ZeroMQ remote API port (default 23000)")
    ap.add_argument("--timeout", type=float, default=5.0, help="seconds to wait at each step")
    a = ap.parse_args()

    print(f"[1/3] TCP {a.host}:{a.port} ...", end=" ", flush=True)
    ok, err = tcp_reachable(a.host, a.port, a.timeout)
    if not ok:
        print(f"FAILED ({err})")
        print("      -> Is CoppeliaSim open on Windows?")
        print("      -> Is $WIN_HOST the Windows IP?  echo $WIN_HOST ; ip route show default")
        print("      -> Is the Windows firewall rule for TCP 23000-23001 on the WSL adapter present? (README, step 5)")
        return 1
    print("OK")

    print("[2/3] remote API call ...", end=" ", flush=True)
    result = {}
    t = threading.Thread(target=query_sim, args=(a.host, a.port, result), daemon=True)
    t.start()
    t.join(a.timeout + 5)
    if t.is_alive():
        print("NO ANSWER")
        print("      -> The port is open but CoppeliaSim does not answer: a dialog (e.g. 'Registration')")
        print("         is probably open in CoppeliaSim. Close it, or restart CoppeliaSim.")
        return 2
    if "error" in result:
        print(f"FAILED ({result['error']})")
        print("      -> In the venv: pip install coppeliasim-zmqremoteapi-client")
        return 3
    v = result["version"]
    print(f"OK (CoppeliaSim {v // 10000}.{v // 100 % 100}.{v % 100})")

    state = "stopped" if result["state"] == result["stopped"] else "running"
    print(f"[3/3] open scene: {result['scene'] or '(new, unsaved scene)'}  |  simulation {state}")
    if result["robot"] == -1:
        print("      robot /PioneerP3DX not in this scene: fine for demo.launch.py (it loads its own scene);")
        print("      for lane_bot.launch.py, open lane_bot_project/scenes/lane_world.ttt first.")
    else:
        print("      robot /PioneerP3DX found.")
    print("Connection OK: you can start the launch files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
