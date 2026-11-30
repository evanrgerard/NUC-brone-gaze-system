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
  (`brone_vision_ws`); not covered by this repo. It is not needed for the
  gaze experiments themselves.

Talk mode (STT → LLM → TTS) also runs **on the NUC**, as the user systemd
service `brone-talk.service` (`brone-talk-v4.service` is a variant). The state
machine starts it and reads its status over MQTT. Its code is not in this
repo. It reads the same XVF3800 microphone array as the audio-gaze pipeline,
via PipeWire (see "Microphone path on the NUC" below).

Talk and gaze can run together as the state-machine mode `talkgaze`. In that
mode the head looks at whoever the robot is talking to, audio cues are gated
while the robot's own speaker plays, and, optionally, talk hears a beam
steered at the gaze target. The talk code is left unchanged: the integration
uses `talk_bridge_node.py` (MQTT → `/brone/talk/*`), systemd drop-ins, and a
PipeWire virtual source. To run everything as one system with one command:
`tools/brone_talkgaze.sh` (`--check` for the pre-flight only). Evaluation with
talk on: `tools/brone_auto.sh ... --talk`. See `docs/TALK_GAZE_INTEGRATION.md`
(draft, not yet tested on the NUC).

The NUC actually runs **two separate colcon workspaces**, which is easy to
mix up (layout verified on the NUC, 2026-10-19):

- `~/robotis_ws` — the ROBOTIS OP3 stack plus `algo_gaze`, `brone_gaze`, and
  the audio-fusion packages `audio_gaze` / `audio_gaze_msgs`.
  `brone_gaze_node.py`'s hardcoded YOLO model path
  (`~/robotis_ws/src/algo_gaze/algo_gaze/models/yolo11s.pt`) and this repo's
  `docs/NUC_MIGRATION_AUDIO_GAZE.md` both target this workspace.
- `~/brone_main_ws` — `brone_core` (the higher-level state machine and
  command layer: `state_machine_node.py`, `brone_talk_monitor.py`,
  `cli_command_node.py`, and `brone_gaze_node.py`) plus `robotis_framework`.
  It does **not** contain `audio_gaze` / `audio_gaze_msgs`. See
  `docs/brone_hybrid_main_ws_manual.md`.

Because `brone_gaze_node.py` (in `brone_main_ws`) imports `AudioCue` from
`audio_gaze_msgs` (in `robotis_ws`), any terminal that runs it with audio must
source **both**, `robotis_ws` first and `brone_main_ws` last, so the patched
`op3_manager` in `brone_main_ws` wins the overlay. If `audio_gaze_msgs` is not
found, the node logs an error and silently forces `audio_mode` back to `off`.

## Repo layout

- **`active/brone_core/`** — gaze node and robot-control scripts for
  `~/brone_main_ws`. `brone_gaze_node.py` is actively developed against;
  preserve its NUC behavior as described in "Working on this repo".
- **`active/audio_gaze/`** and **`active/audio_gaze_msgs/`** — audio
  direction-finding pipeline and its ROS messages for `~/robotis_ws`.
- **`active/gaze_dashboard/`** — optional experiment dashboard and bag
  recording/metrics tools; not required to run the core gaze/audio pipeline.
- **`active/analyze_*.py`**, **`tools/`**, and
  **`docs/experiment_data/`** — experiment analysis, calibration/simulation
  helpers, and retained historical metric CSVs.
- **`config/`** — DDS/RMW config (`cyclonedds.xml`, `fastrtps_profile.xml`).
- **`docs/`** — NUC setup/migration guides, experiment analysis, and
  configuration snapshots:
  - `SIM_LAPTOP_SETUP.md` — running the gaze node against Webots on the
    laptop (no NUC involved).
  - `NUC_MIGRATION_AUDIO_GAZE.md` — deploying the audio-fusion packages to
    the NUC's `robotis_ws`.
  - `NUC_INVENTORY.md` — a snapshot of what's actually on the NUC's disk.
  - `nuc_config/` — snapshots of NUC-only config that isn't in a workspace:
    the live `real_audio_params.yaml` and the PipeWire XVF3800 loopback
    config (see "Reference: audio-fusion configuration" below).
  - `compare/` — paired environment/code fingerprints (`nuc_*.txt` /
    `laptop_*.txt`, produced by `tools/env_fingerprint.sh` and
    `tools/code_map.py`) for diffing the two machines.
  - `brone_hybrid_main_ws_manual.md` — operating the NUC workspace.
  - `TALK_GAZE_INTEGRATION.md` — talk + gaze-audio integration (`talkgaze`
    mode, echo gating, beam-to-talk mic path), install steps and status.
  - `GAZE_CONTEXT_CONTRACT.md` — proposed MQTT `robot/gaze/context` (who is in
    front of the robot) for brone-talk to read later.
  - `analisis_eksperimen.md` — current experiment analysis.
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
`docs/brone_hybrid_main_ws_manual.md`. Open a **new terminal for each step**,
and don't run them from a shell with a Python virtualenv active (`(.venv)` in
the prompt; `deactivate` first), which can shadow the system Python that
ROS 2 uses. Part A (gaze only, `audio_mode=off`) — always bring this up first
and confirm it works before adding audio. Five terminals, in order (the
Jetson terminal is only needed if you want the face display):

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

#### Part B — add the microphone array (audio fusion)

Do this only after Part A works. Two audio terminals, started **before** the
gaze terminal; the gaze terminal (5 above) is then replaced by the version
below, which sources both workspaces and sets `audio_mode`:

```bash
# Terminal 4a (NUC) — reads the mic array, publishes /audio/mic_array_raw
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze real_mic_array_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml

# Terminal 4b (NUC) — voice detection + direction, publishes /audio/cue
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze gcc_phat_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml

# Terminal 5 (replaces the Part A gaze terminal)
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core brone_gaze_node.py --ros-args -p audio_mode:=fusion -p mic_mount:=body
```

Check that `/audio/cue` is flowing (`ros2 topic echo /audio/cue`) and that the
gaze log shows `[AUDIO] audio_mode=fusion`, not "dipaksa 'off'". Use
`audio_mode:=fusion_search` only when the neck is safe to move on its own: it
turns the head toward sounds that match no visible person, and
`mic_start_angle_deg` / `mic_array_yaw_offset_deg` in
`real_audio_params.yaml` are still uncalibrated placeholders, so
`direction_deg` is not yet trustworthy. (`mic_array_radius_m` is measured.)

#### Microphone path on the NUC (PipeWire)

The XVF3800 is not opened directly. The NUC defines PipeWire loopback nodes in
`~/.config/pipewire/pipewire.conf.d/10-brone-xvf3800.conf` (this file lives
only on the NUC, not in this repo): `brone-mic-xvf` (processed channel 0, for
STT) and `brone-mic-raw4` (the four raw mics = XVF channels 2–5, for
`audio_gaze`). Both read the ALSA source
`alsa_input.usb-Seeed_Studio_reSpeaker_XVF3800_4-Mic_Array_…analog-surround-51`,
which requires the card profile `output:analog-stereo+input:analog-surround-51`.
`real_mic_array_node` reads `brone-mic-raw4` (`input_device_name: pipewire`,
`pipewire_node: brone-mic-raw4`, 4 channels), so `input_device` in the YAML is
ignored.

Known failure (seen 2026-10-19): WirePlumber did not create the ALSA source, so
both loopbacks ran but delivered **exact zeros**. `/audio/cue` kept publishing
with `is_speech: false`, `direction_deg: 0.0`, `confidence: 0.0`, and every
ROS node looked healthy. Check, in this order:

```bash
pactl list sources short          # needs an alsa_input...XVF3800...analog-surround-51 line
PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "
import sounddevice as sd, numpy as np
d = sd.rec(32000, 16000, 4, device='pipewire'); sd.wait()
print('rms per channel:', np.sqrt((d**2).mean(0)))"   # ~0.005-0.02; exact 0 = dead source
```

Fix: `systemctl --user restart pipewire pipewire-pulse wireplumber` (restarting
WirePlumber alone was not enough — the loopbacks stayed unlinked), then
`systemctl --user restart brone-talk.service` (or `-v4`), then restart 4a/4b.
Don't use a direct `hw:1,0` capture as a health check: it can succeed exactly
when PipeWire isn't holding the device, which is the broken state. The root
cause (why WirePlumber skipped the ALSA nodes) is not yet known; if it recurs
after a reboot, capture `journalctl --user -u wireplumber -b --no-pager`.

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

## Reference: audio-fusion configuration that ran on the NUC

Confirmed by the user on 2026-10-20/21: Part A + Part B above ran end to end
and the robot turned. Snapshots of the two NUC-only config files are in
`docs/nuc_config/` (`real_audio_params.NUC.yaml`, `10-brone-xvf3800.conf`).
Which `audio_mode` (`fusion` or `fusion_search`) was used for that run was not
recorded here — add it when you next log a run.

**Hardware / OS facts (NUC, 2026-10-19)**

| Item | Value |
|---|---|
| Mic | reSpeaker XVF3800 4-Mic Array, USB, 6-channel firmware @ 16 kHz |
| Channels | ch0–1 = on-chip processed audio, ch2–5 = 4 raw capsules |
| ALSA device | card 1, `hw:1,0` (sounddevice index 0 in that listing; indices shift on hotplug, don't rely on them) |
| ALSA source (PipeWire) | `alsa_input.usb-Seeed_Studio_reSpeaker_XVF3800_4-Mic_Array_114993701262200060-00.analog-surround-51` |
| Required card profile | `output:analog-stereo+input:analog-surround-51` (stored in `~/.local/state/wireplumber/default-profile`) |
| PipeWire nodes used | `brone-mic-xvf` (ch0, STT), `brone-mic-raw4` (ch2–5, `audio_gaze`) |
| Speaker | USB "Generic CS202" (default sink); on-chip AEC does not cancel the robot's own voice |
| Array geometry | square layout, opposite-mic diagonal 91 mm, adjacent spacing 63 mm |
| Python on NUC | system Python 3.12 for ROS; `sounddevice` needs `libportaudio2` |

**`real_mic_array_node` parameters**

| Parameter | Value | Note |
|---|---|---|
| `sample_rate` | 16000 | |
| `frame_size` | 1024 | ≈15.6 messages/s on `/audio/mic_array_raw` |
| `num_channels` | 4 | channels of `brone-mic-raw4` |
| `raw_channel_indices` | `[0, 1, 2, 3]` | raw4 ch0..3 = XVF ch2..5 (correlation 1.000, checked 2026-10-12) |
| `input_device_name` | `pipewire` | overrides `input_device` |
| `pipewire_node` | `brone-mic-raw4` | |

**`gcc_phat_node` parameters**

| Parameter | Value | Note |
|---|---|---|
| `mic_array_radius_m` | 0.0455 | measured 2026-10-11 |
| `mic_start_angle_deg` | 0.0 | **placeholder**, calibrate with a known-angle test |
| `mic_array_yaw_offset_deg` | 0.0 | **placeholder**, depends on how the array is mounted |
| `speed_of_sound_mps` | 343.0 | |
| `doa_grid_step_deg` | 2.0 | |
| `vad_snr_threshold_db` | 4.0 | lowered from 9.0 on 2026-10-19 while debugging; raise to ~6–7 if `is_speech` fires in a silent room |
| `noise_floor_alpha` | 0.95 | |
| `noise_floor_warmup_sec` | 1.5 | no `is_speech` during warmup |
| `band_low_hz` / `band_high_hz` | 300 / 4000 | speech-band VAD (`dsp/noise.py`) |
| `snr_weighting` | true | per-bin SNR weighting |
| `min_doa_confidence` | 0.3 | coherence 0..1 |
| `publish_beamformed_audio` | true | |

**`brone_gaze_node.py` audio parameters** (defaults reproduce the original
behavior): `audio_mode` (`off` default, `fusion`, `fusion_search`),
`mic_mount` (`body` default; `head` if the array is on the head — decides
whether the current pan is added to the visual azimuth before comparing with
the acoustic direction). Log line when audio is on:
`[AUDIO] audio_mode=…, mic_mount=body, hfov=78.0 deg, tol=15.0 deg`.

**`brone_gaze_node.py` head motion** (experimental): `motion_profile`
(`legacy` default = original behavior; `smooth` = vision sets a goal angle
and a 50 Hz profile turns the head fast with a soft landing, via
`set_joint_states_offset`). Tuning parameters (`smooth_*`) and the method:
[docs/SERVO_CONTROL.md §14](docs/SERVO_CONTROL.md). Needs
`colcon build --packages-select brone_core` once, to install `head_motion.py`.

**Healthy-system checks**

| Check | Expected |
|---|---|
| `pactl list sources short` | has the `alsa_input…analog-surround-51` source plus `brone-mic-xvf`, `brone-mic-raw4` |
| raw4 rms (command above), speaking | ≈0.005–0.025 per channel (measured 0.0137, 0.0122, 0.0236, 0.0130) |
| `ros2 topic hz /audio/mic_array_raw` | ≈15.6 Hz |
| `ros2 topic echo /audio/cue`, speaking after the 1.5 s warmup | `is_speech: true`, non-zero `confidence` |
| gaze log | `[AUDIO] audio_mode=fusion…`, not "dipaksa 'off'" |

**One-time / after-reboot notes**
- `pip install sounddevice` and `sudo apt install libportaudio2` are needed on
  the NUC for the real mic nodes (not declared in `audio_gaze/package.xml`).
- Never `pip install -U` during experiments; MediaPipe must stay at 0.10.21
  (`mp.solutions` was removed in later releases).
- The YOLO model must stay at
  `~/robotis_ws/src/algo_gaze/algo_gaze/models/yolo11s.pt`; don't move or
  clean `robotis_ws`.
- Harmless log noise: `Feedback manager requires a model with a single
  signature inference` (MediaPipe) and `tried to link on last rescan, not
  retrying` (WirePlumber, seen while the ALSA source was missing).

## Repo vs. what's on the NUC (read before deploying)

This repo is a backup, but for `audio_gaze` the NUC is currently **ahead of
it**. As of 2026-10-19 the NUC's `~/brone-gaze-repo` working tree has
uncommitted changes to `active/audio_gaze/` (`dsp/beamformer.py`,
`dsp/gcc_phat.py`, `gcc_phat_node.py`, `real_mic_array_node.py`,
`config/real_audio_params.yaml`) plus new `dsp/noise.py` and
`test/test_noise_dsp.py` (the DoA-safe noise filter), and the live
`~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml` carries the
PipeWire and noise-filter parameters that this repo's copy lacks. Copying
`active/audio_gaze` from this repo over `~/robotis_ws/src/` (as
`docs/NUC_MIGRATION_AUDIO_GAZE.md` describes) would overwrite that newer code.
Commit/push from the NUC and pull here first, then deploy.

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
