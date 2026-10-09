# Deploying gaze_dashboard to the NUC

Step-by-step for the NUC side (`brone-ub@` account, `~/robotis_ws`, ROS 2
Jazzy) to bring in the web dashboard, developed and tested on the laptop.
Same pattern as `docs/NUC_MIGRATION_AUDIO_GAZE.md` -- read that first if you
haven't deployed `audio_gaze` yet, since the dashboard's telemetry panel and
Experiments tab are only useful once `/audio/cue` and `/experiment/gaze_metrics`
actually have something publishing to them.

## Scope

Only `active/gaze_dashboard/` needs to go into `~/robotis_ws/src/`.

## What changed vs. the first version built against the laptop/Webots pipeline

The dashboard was originally built against `algo_gaze/main.py`'s topics
(`/gaze_model/telemetry`, degrees, `people`/`cues`). `brone_gaze_node.py` --
the NUC's own, separately-evolved gaze node -- publishes a differently-shaped
`/experiment/gaze_metrics` instead (radians, `participants`, only while an
experiment trigger is active). `dashboard_node.py` now subscribes to **both**
and normalizes them to the same internal shape, so the Video/Config/People
panels work unmodified against either pipeline.

New in this version:
- **Record button** (Experiments panel) -- starts/stops `ros2 bag record -s
  mcap` on `/experiment/gaze_metrics`, `/robotis/present_joint_states`,
  `/audio/cue`, and simultaneously publishes to `/experiment/trigger` (the
  same topic `brone_gaze_node.py` already listens on for its own
  `is_recording` flag) -- one button drives both.
- **Experiments list + metrics viewer** -- browses bags under `bags_dir`
  (ROS param, default `~/brone_experiments`) and summarizes each one
  (FPS/latency/pixel-error stats, time-on-target %, pan/tilt RMSE
  command-vs-actual, audio match %) via the new `gaze_dashboard/bag_metrics.py`
  module -- the same style of numbers `active/analyze_bag.py` and
  `active/analyze_exp3-5.py` already compute by hand per-scenario, now
  computed on demand for any bag instead of needing a new one-off script
  per experiment.

## 1. Copy into the real workspace

```bash
# local directory name on the NUC is ~/brone-gaze-repo (see
# NUC_MIGRATION_AUDIO_GAZE.md's note) -- adjust if yours differs.
cp -r ~/brone-gaze-repo/active/gaze_dashboard ~/robotis_ws/src/
```

## 2. Install the one new system dependency

`bag_metrics.py` uses `rosbag2_py` (declared in `package.xml`, comes with
the ROS install -- `rosdep install` should pick it up). Confirm the `mcap`
storage plugin is present (it's what the Record button and every
`analyze_*.py` script assume):

```bash
ros2 bag record -s not-a-real-id -o /tmp/x 2>&1 | grep -o "choose from.*"
# should list "mcap" among the choices -- if it doesn't:
sudo apt install ros-jazzy-rosbag2-storage-mcap
```

`flask`/`opencv-python` are only in `setup.py`'s `install_requires` (pip),
same pre-existing gap as `sounddevice` in `audio_gaze` -- `pip install flask
opencv-python` into `~/ros_venv` if they're not already there from the laptop
setup.

## 3. Build

```bash
cd ~/robotis_ws
colcon build --packages-select gaze_dashboard
source install/setup.bash
```

## 4. Run

```bash
ros2 run gaze_dashboard dashboard_node --ros-args \
  -p mode:=real -p audio_backend:=real_mic_array \
  -p bags_dir:=/home/brone-ub/brone_experiments
```

Then open `http://<NUC's IP>:8080` from any machine on the same network/VPN
(or `http://localhost:8080` directly on the NUC). Video feed and People panel
populate once `brone_gaze_node.py` and `usb_cam` are running (see
`docs/brone_hybrid_main_ws_manual.md`); the Experiments panel works
regardless, for browsing bags already on disk.

## This changes nothing about current robot behavior

Same as the `audio_gaze` migration: the dashboard is a passive subscriber
(and, for the Record button, something that publishes to the same
`/experiment/trigger` an operator could already publish to by hand). Nothing
about `brone_gaze_node.py`'s own defaults or behavior changes by deploying
this.
