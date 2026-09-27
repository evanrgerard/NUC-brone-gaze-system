# Running the BRONE gaze node in Webots on this laptop

This documents the working setup for running `brone_gaze_node.py` (this repo's
NUC-backup gaze node, now merged with `[AUDIO]`/`[SIM]` support) against the
Webots simulation in `~/Documents/BRONE_audio_gaze_project`, without touching
that project's own `main.py`.

## Why two folders are needed

This repo (`NUC-brone-gaze-system`) is a backup/mirror of the NUC's code, not
a runnable workspace on this laptop:

- `active/brone_core/` has a `package.xml`/`CMakeLists.txt` but they're an
  empty `ament_cmake` shell — nothing here is built or registered with ROS
  (`ros2 pkg prefix brone_core` → not found).
- It ships no `.pt` model weights and no Webots world files.
- The custom message packages the node imports unconditionally
  (`op3_ball_detector_msgs`, `robotis_controller_msgs`) and the optional one
  (`audio_gaze_msgs`) are only built in
  `~/Documents/BRONE_audio_gaze_project/install/`.

So the simulation setup runs the script that lives in this repo, but sourced
against and pointed at the other project's built workspace, world, and model
file. On the real NUC this isn't needed — the NUC has its own complete
`robotis_ws` workspace.

## Versions on this laptop (as measured, 2026-09-22)

| package | this laptop | NUC (target for parity) |
|---|---|---|
| mediapipe | 0.10.5 | 0.10.21 |
| ultralytics | 8.4.19 | 8.3.220 |
| scikit-fuzzy | 0.5.0 | 0.5.0 |
| numpy | 1.26.4 | 1.26.4 |

mediapipe 0.10.5 is well under the 0.10.31 line where `mp.solutions` was
removed, so it works correctly with this node; it's just not the exact NUC
version. ultralytics is newer than the NUC's. Neither was changed — per
project rules, package installs/upgrades/downgrades need explicit approval
first. Revisit if sim behavior needs to match the NUC exactly for a specific
experiment.

## The merged node

`active/brone_core/scripts/brone_gaze_node.py` now includes the `[AUDIO]` and
`[SIM]` additions (previously this file was still the pre-audio-visual
baseline — see git history). All new parameters default to the values that
reproduce the original NUC-only behavior exactly:

- `simulation_mode` (default `false`) — `true` skips the Brio v4l2 setup,
  accepts a zero start pose from `/robotis/present_joint_states`, and mirrors
  every head command to `/robotis_op3/head_pan_position/command` /
  `/robotis_op3/head_tilt_position/command` (`Float64`), which is exactly
  what Webots' `op3_extern_controller` subscribes to.
- `audio_mode` (default `off`) — `fusion` lets an `/audio/cue` (`AudioCue`)
  match a visible person as speaking; `fusion_search` additionally pans
  toward unmatched off-camera speech.
- `mic_mount` (default `body`), `yolo_conf_threshold` (default `0.5`, same
  value the original hardcoded), plus the other audio-geometry parameters
  (`camera_hfov_deg`, `audio_match_tolerance_deg`, `audio_cue_timeout_sec`,
  `audio_search_gain`).
- The FIS (`create_fuzzy_controller`) is untouched.
- `/experiment/gaze_metrics` gained additive fields (`simulation_mode`,
  `audio_mode`, `audio_active`, `audio_direction_deg`, `audio_matched_any`,
  `audio_n_matched`, `audio_search_active`, `head_azimuth_deg`) — the schema
  is a superset of the NUC baseline's.

## Running it

Three separate terminals, each sourcing:
```bash
source /opt/ros/humble/setup.bash
source ~/Documents/BRONE_audio_gaze_project/install/setup.bash
```

**Terminal A — Webots + OP3 controller only (must be started from your own
interactive terminal — see gotcha below):**
```bash
tools/run_sim_webots.sh
```
Runs `ros2 launch op3_webots_ros2 robot_launch.py`. Does **not** start
`main.py` — Hard Rule: never run `main.py` and `brone_gaze_node.py` at the
same time, they share the ROS node name `algo_gaze_node`.

**Terminal B — mock audio node:**
```bash
tools/run_sim_mock_audio.sh
```
Publishes `AudioCue` on `/audio/cue`. Trigger a fake speech event any time
with:
```bash
ros2 topic pub --once /audio/mock_trigger std_msgs/msg/Float32 "{data: -25.0}"
```

**Terminal C — the merged node, in sim mode:**
```bash
tools/run_sim_brone_gaze.sh
```
Runs `brone_gaze_node.py` via plain `python3` (bypassing its NUC-only
shebang) with:
```
-p simulation_mode:=true
-p audio_mode:=fusion
-p yolo_model_path:=/home/evan/Documents/BRONE_audio_gaze_project/algo_gaze/algo_gaze/models/yolo11s.pt
-p yolo_conf_threshold:=0.3
-r /image_raw:=/robotis_op3/camera/image_raw
-r /robotis/present_joint_states:=/robotis_op3/joint_states
```
The topic remaps match what `op3_extern_controller` actually publishes
(`/robotis_op3/camera/image_raw`, `/robotis_op3/joint_states`); the head
command publishers need no remap since `simulation_mode` already targets the
controller's real topic names directly. `yolo_conf_threshold:=0.3` matches
what the project's own `algo_gaze_launch.py` uses for Webots' CGI pedestrians
(lower than the real-robot default of 0.5).

## Known gotcha: Webots must be launched from your own terminal

Launching `tools/run_sim_webots.sh` through an automated/background shell
(e.g. an agent's tool-call shell) starts `webots-bin` successfully as a
process, but its window/OpenGL init never completes — it sits idle (near-zero
CPU, flat memory) and never creates its `/tmp/webots/<user>/` IPC directory,
so `op3_extern_controller` times out after 65s and exits
(`Cannot open directory /tmp/webots/evan, retrying... Giving up.`). Several
stale `/tmp/tmp*_world_with_URDF_robot.wbt` files were already present from
earlier attempts before this was diagnosed, suggesting this has happened
before.

**Fix:** run `tools/run_sim_webots.sh` (or the raw `ros2 launch` command)
from a terminal you opened yourself. It then works immediately — the Webots
console shows:
```
INFO: 'ROBOTIS OP3' extern controller: Waiting for local or remote connection on port 1234 targeting robot named 'ROBOTIS OP3' (ROBOTIS%20OP3).
INFO: 'ROBOTIS OP3' extern controller: connected.
```
Terminals B and C are headless ROS nodes and start fine from either kind of
shell.

## Verified working (2026-09-22)

Startup log lines from Terminal C, in order:
```
[AUDIO] audio_mode=fusion, mic_mount=body, hfov=78.0 deg, tol=15.0 deg
[SIM] SIMULATION MODE aktif: perintah kepala juga dikirim ke Webots.
[SIM] SYNC OK: Pan=-0.00, Tilt=-0.00
```

`/robotis_op3/camera/image_raw` publishing at ~18 Hz.

After `ros2 topic pub --once /experiment/trigger std_msgs/msg/Bool "{data: true}"`,
`/experiment/gaze_metrics` publishes JSON including:
```json
{"simulation_mode": true, "audio_mode": "fusion", "mic_mount": "body",
 "audio_active": false, "participants": [], ...}
```

After a mock audio trigger (`/audio/mock_trigger` → `-25.0`), the next
`/experiment/gaze_metrics` message correctly showed
`"audio_active": true, "audio_direction_deg": -25.0` — the audio-fusion path
is wired correctly end to end.

`participants: []` at the time of this test is expected, not a bug: the
robot's head was at its zero start pose and no pedestrian happened to be in
the camera's FOV from that pose — not a broken detection pipeline (camera and
YOLO/mediapipe are both running; `error_px`/`is_on_target` will populate once
someone is in frame).

## Not yet done / follow-ups

- mediapipe/ultralytics version alignment with the NUC (table above) —
  deferred pending your go-ahead to touch installed packages.
- Full visual gaze-tracking behavior (nodding, target switching, audio
  search) wasn't exercised beyond confirming the pipeline is live — worth a
  longer run with a pedestrian actually in frame.
