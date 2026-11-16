# Active BRONE gaze-system source

This directory contains the ROS packages and experiment helpers maintained
for the thesis project.

- `brone_core/` — gaze node, state machine, and operator command/monitor
  scripts for `~/brone_main_ws`.
- `audio_gaze/` and `audio_gaze_msgs/` — microphone-array processing,
  direction-of-arrival estimation, and messages for `~/robotis_ws`.
- `gaze_dashboard/` — optional experiment recording and metrics dashboard;
  it is not required by the core runtime.
- `analyze_*.py` — offline experiment and rosbag analysis helpers.

See the repository [README](../README.md) for run instructions and
[`../docs/`](../docs/) for deployment and experiment guides.