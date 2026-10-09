# Deploying audio_gaze + audio_gaze_msgs to the NUC

This is a step-by-step for the NUC side (`brone-ub@` account, `~/robotis_ws`,
ROS 2 Jazzy) to bring in the two new audio-fusion packages that were
developed and tested (in simulation) on the laptop. No AI assistance is
assumed here — every step is a plain command to run yourself.

## Scope

Only `active/audio_gaze/` and `active/audio_gaze_msgs/` from this repo need
to go into the NUC's real workspace (`~/robotis_ws/src/`). Nothing else in
this repo needs to be copied there:

- `active/brone_core/scripts/brone_gaze_node.py` — already lives in
  `~/robotis_ws/src/algo_gaze/` (or wherever the NUC's real copy is) and gets
  updated/reviewed separately, not part of this migration doc.
- `tools/run_sim_*.sh`, `docs/SIM_LAPTOP_SETUP.md`, `docs/compare/laptop_*.txt`
  — laptop/Webots-only, not relevant to the NUC at all.
- Nothing from `~/Documents/BRONE_audio_gaze_project`'s stock ROBOTIS-OP3
  packages or Webots/simulation packages should move here — the NUC already
  has its own working copies of those, and the NUC runs the real robot, not
  a simulation.

## 1. Pull the backup repo

```bash
# NOTE: the local directory name of this backup repo on the NUC is
# ~/brone-gaze-repo, NOT ~/NUC-brone-gaze-system -- that's only the GitHub
# repo's name; the NUC's own clone was made under a different local folder
# name. Adjust below if yours differs.
cd ~/brone-gaze-repo
git pull
```

Review what changed before copying anything further (`git log -p` /
`git diff` against whatever you last pulled), same as you'd do for any repo
update — this backup repo is not the live workspace, so pulling it alone
changes nothing on the robot yet.

## 2. Copy the two new packages into the real workspace

```bash
cp -r ~/brone-gaze-repo/active/audio_gaze      ~/robotis_ws/src/
cp -r ~/brone-gaze-repo/active/audio_gaze_msgs ~/robotis_ws/src/
```

(`cp -r` rather than a symlink, so the live workspace isn't tied to the
backup repo's working tree — matches how `brone_core` etc. already live
there as independent copies.)

## 3. Build

```bash
cd ~/robotis_ws
colcon build --packages-up-to audio_gaze
```

`--packages-up-to audio_gaze` builds `audio_gaze_msgs` first automatically
(it's a declared dependency), then `audio_gaze`. No other packages are
touched.

## 4. Source and sanity-check

```bash
source ~/robotis_ws/install/setup.bash
ros2 pkg list | grep audio_gaze
ros2 interface show audio_gaze_msgs/msg/AudioCue
ros2 run audio_gaze mock_audio_node   # Ctrl-C after confirming it starts; pure software, touches no hardware
```

## Known gap — real microphone nodes are not ready yet

`real_mono_mic_node` and `real_mic_array_node` (in `audio_gaze`) depend on
the `sounddevice` Python package, which is **not** declared in
`audio_gaze/package.xml` (only in `setup.py`'s `install_requires` — a gap
carried over from the laptop project). `colcon build` above will succeed
regardless, since `mock_audio_node`, `gcc_phat_node`, and `sim_mic_array_node`
don't need it. But `real_mono_mic_node`/`real_mic_array_node` will fail with
`ModuleNotFoundError` if run before `sounddevice` (and its system dependency,
`libportaudio2`) is installed on the NUC. Not needed now — you're keeping
`audio_mode=off` — just don't be surprised by it later when the real mic
hardware is ready.

## This changes nothing about current robot behavior

Building and sourcing these two packages makes `audio_gaze_msgs/msg/AudioCue`
and the `audio_gaze` executables *available*, but nothing on the NUC invokes
them automatically. `brone_gaze_node.py`'s `audio_mode` parameter still
defaults to `'off'`, and nothing changes about how the gaze node runs unless
someone explicitly launches it with `-p audio_mode:=fusion` (or
`fusion_search`) and points a real audio source at `/audio/cue`. Until that's
done deliberately, this step is purely additive — new packages sitting in the
workspace, robot behavior unchanged.
