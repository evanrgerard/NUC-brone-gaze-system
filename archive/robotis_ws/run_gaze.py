import subprocess
import os
import sys

# Path to your venv python
venv_python = "/home/brone-ub/robotis_ws/.venv/bin/python3"
# Path to the actual script in your install folder
script_path = "/home/brone-ub/robotis_ws/install/algo_gaze/lib/algo_gaze/algo_gaze"

# Ensure isolation
env = os.environ.copy()
env["PYTHONNOUSERSITE"] = "1"

# Run it!
subprocess.run([venv_python, script_path] + sys.argv[1:], env=env)
