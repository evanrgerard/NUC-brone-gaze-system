# NUC-brone-gaze-system

A backup/mirror of the code that runs BRONE's gaze system on the lab's
Intel NUC. Development and AI-assisted work happens here, on a separate
laptop — the NUC itself runs the real robot and isn't used for that.

## System context

BRONE is a ROBOTIS OP3-based humanoid. Its control software is split across
two onboard machines, coordinated over a ZeroTier VPN with a researcher's PC:

- **Intel NUC** (`brone-ub@`, Ubuntu 24.04, ROS 2 Jazzy) — runs the AI gaze
  pipeline (camera, YOLO, mediapipe, the fuzzy-logic priority controller) and
  the robot's state machine/command orchestration.
- **Jetson** — drives the robot's face display and related vision workspace
  (`brone_vision_ws`); not covered by this repo.

The NUC actually runs **two separate colcon workspaces**, which is easy to
mix up:

- `~/robotis_ws` — the ROBOTIS OP3 stack plus the AI-gaze packages
  (`algo_gaze`, the audio-fusion packages, etc.). `brone_gaze_node.py`'s
  hardcoded YOLO model path and this repo's `docs/NUC_MIGRATION_AUDIO_GAZE.md`
  both target this workspace.
- `~/brone_main_ws` — `brone_core`, the higher-level state machine and
  command layer (`state_machine_node.py`, `brone_talk_monitor.py`,
  `cli_command_node.py`). See `docs/brone_hybrid_main_ws_manual.md`.

## Repo layout

- **`active/`** — current, in-use source. Mirrors what's deployed on the
  NUC (see `docs/NUC_INVENTORY.md` for the exact on-NUC paths).
  - `brone_core/` — the state machine / gaze node package. Note:
    `brone_gaze_node.py` here is being actively developed against — see
    "Working on this repo" below before editing it.
  - `audio_gaze/`, `audio_gaze_msgs/` — new audio-fusion packages (direction-
    of-arrival + speech detection), developed and simulation-tested on the
    laptop, staged here for migration to the NUC's `robotis_ws`.
  - `analyze_*.py` — experiment/log analysis scripts.
  - `walkthrough.md` — release notes for a past `brone_core` refactor (BOS v4.0).
- **`archive/`** — superseded code kept for reference (an earlier
  `gaze_project`/`gaze_ws`, and a prior `robotis_ws` snapshot with old
  experiment CSVs). Not deployed anywhere.
- **`config/`** — DDS/RMW config (`cyclonedds.xml`, `fastrtps_profile.xml`).
- **`docs/`** — setup guides, experiment analysis, and machine fingerprints:
  - `SIM_LAPTOP_SETUP.md` — running the gaze node against Webots on the
    laptop (no NUC involved).
  - `NUC_MIGRATION_AUDIO_GAZE.md` — deploying the audio-fusion packages to
    the NUC's `robotis_ws`.
  - `NUC_INVENTORY.md` — a snapshot of what's actually on the NUC's disk.
  - `compare/` — paired environment/code fingerprints (`nuc_*.txt` /
    `laptop_*.txt`, produced by `tools/env_fingerprint.sh` and
    `tools/code_map.py`) for diffing the two machines.
  - `brone_hybrid_main_ws_manual.md`, `analisis_eksperimen.md`,
    `gaze_v3_release_notes.md`, `README_IP_UPDATER.md`, `README_BOS_COMM.md`
    — operational guides and experiment notes.
- **`network_monitor/`** — ROS 2 network performance monitoring across the
  NUC/Jetson/researcher-PC VPN topology; see `network_monitor/README.md`.
- **`robotis_patch/`** — a patched `robotis_controller.cpp` for the ROBOTIS
  framework.
- **`tools/`**
  - `env_fingerprint.sh`, `code_map.py` — generate the fingerprints under
    `docs/compare/`, so the laptop and NUC environments/code can be diffed.
  - `run_sim_webots.sh`, `run_sim_mock_audio.sh`, `run_sim_brone_gaze.sh` —
    laptop-only scripts for running the gaze node against Webots (see
    `docs/SIM_LAPTOP_SETUP.md`).

## How to run

### On the NUC (real robot)

Full step-by-step (including shutdown order) is in
`docs/brone_hybrid_main_ws_manual.md`. Five terminals, in order:

```bash
# Terminal 1 (Jetson, via SSH) — face display
source /opt/ros/humble/setup.bash
source ~/brone_vision_ws/install/setup.bash
ros2 run brone_perception jetson_manager

# Terminal 2 (NUC, must be root) — OP3 neck motors
sudo bash
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 launch op3_manager op3_manager.launch.py
# wait for: "Manager ready. Waiting for state_machine_node..."

# Terminal 3 (NUC) — state machine (core BOS)
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core state_machine_node.py
# wait for: "[INIT] Sistem Berhasil Diinisialisasi."

# Terminal 4 (NUC) — Brio camera
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run usb_cam usb_cam_node_exe

# Terminal 5 (NUC) — the AI gaze node itself
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core brone_gaze_node.py
# the neck torques on immediately and starts following faces
```

Optionally monitor `/gaze_model/annotated_image` in `rqt` (Plugins →
Visualization → Image View). Shut down in **reverse** order (gaze → camera →
state machine → OP3 manager → Jetson) to avoid errors.

`brone_gaze_node.py` runs with all its NUC-behavior-preserving defaults
(`simulation_mode=False`, `audio_mode='off'`) unless overridden with
`--ros-args -p <name>:=<value>` — see the parameter list in
`active/brone_core/scripts/brone_gaze_node.py` for what's available.

### On the laptop (Webots simulation, no real robot involved)

See `docs/SIM_LAPTOP_SETUP.md` for the full explanation. Quick version —
three terminals:

```bash
# Terminal A — Webots + OP3 controller (must be run from your own
# interactive terminal, not an automated/background shell)
tools/run_sim_webots.sh

# Terminal B — mock audio node
tools/run_sim_mock_audio.sh

# Terminal C — the gaze node itself, in simulation mode
tools/run_sim_brone_gaze.sh
```

Then, to record metrics: `ros2 topic pub --once /experiment/trigger std_msgs/msg/Bool "{data: true}"`
and watch `/experiment/gaze_metrics`.

## Working on this repo

- `active/brone_core/scripts/brone_gaze_node.py` must stay deployable on the
  NUC as-is: every ROS parameter's **default value** must reproduce the
  original real-robot behavior exactly, and the fuzzy inference system
  (membership functions and rules) must never be changed. New capability
  (simulation mode, audio fusion) is added behind parameters that default to
  off.
- Secrets, build artifacts (`build/`, `install/`, `log/`), Python envs, and
  large binaries (`*.pt`, `*.onnx`, video files, etc.) are gitignored — see
  `.gitignore`. Don't commit a YOLO model file or similar into this repo.
