# Head Servo Control: Methods and Parameters

How BRONE moves its head: the control chain from a camera frame to the Dynamixel motors, with the maths and tuning values at each stage.

Sources:
- [brone_gaze_node.py](../active/brone_core/scripts/brone_gaze_node.py): high-level control, in Python
- `op3_head_control_module/src/head_control_module.cpp`: trajectory generation, in C++
- `op3_manager/config/dxl_init_OP3.yaml` and `OP3.robot`: Dynamixel settings
- [state_machine_node.py](../active/brone_core/scripts/state_machine_node.py): which module owns the head

The C++ and config files were read from this machine's copy of ROBOTIS-OP3 (`~/BRONE-Project/BRONE_audio_gaze_project/ROBOTIS-OP3`). The NUC builds them from `/home/brone-ub/brone_main_ws/src/robotis_framework/ROBOTIS-OP3`. If you change one copy, check the other.

---

## 1. Overview

```
 camera frame (/image_raw)
      │  every 2nd frame (process_every_n_frames=2)
      ▼
 YOLO + MediaPipe + fuzzy priority ──► target face (nose landmark)
      │
      ▼
 [S1] coordinate filter      EMA, alpha_coord = 0.15             (Python)
 [S2] deadband               |e| < 0.10 → no command             (Python)
 [S3] gain-scheduled P step  gain 0.03…0.20, ramp 0.3 s          (Python)
 [S4] output filter          EMA, servo_alpha = 0.30             (Python)
 [S5] safety clamp           pan ±1.4 rad, tilt window           (Python)
      │  JointState [pan, tilt], absolute, rad
      ▼  /robotis/head_control/set_joint_states
 [S6] minimum-jerk trajectory  T = max(1.0 s, |Δ| / 30°/s)       (C++, 125 Hz)
 [S7] angle limits             pan ±85°, tilt −75°…+30°          (C++)
      │  goal position, sync-written every 8 ms
      ▼
 [S8] Dynamixel position loop  P only: KPP = 800/128, I = D = 0  (firmware)
      │
      ▼
 head_pan (XM540-W270, ID 19), head_tilt (XM430-W350, ID 20)
      │
      └──► /robotis/present_joint_states ──► actual_pan / actual_tilt
```

The camera sits on the head (eye-in-hand). When the head turns, the target moves toward the image centre, and that closes the loop. There is no separate position feedback loop in Python. The measured joint angles are used only for:
- the start-up sync
- converting angles between body and camera frames for audio
- the head-mounted audio search
- logging

Three behaviours write to the head:

| Behaviour | Function | Joints | When |
|---|---|---|---|
| Visual tracking | `track_face_smooth` | pan + tilt | A target face is detected and its error is outside the deadband |
| Acknowledgement nod | `process_nodding_animation` | tilt only (pan is held) | Target stays centred for more than 2 s, once per target |
| Audio search | `pan_search_toward_audio` | pan only (tilt is held) | `audio_mode=fusion_search` and speech matches no visible person |

---

## 2. Conventions and units

- All angles are in radians on the ROS topics. The audio direction of arrival (DoA) is in degrees.
- **Pan:** 0 is straight ahead. Negative pan turns the head to the **robot's right**. So the head azimuth is `−degrees(pan)`, in the audio convention where negative = left and positive = right.
- **Tilt:** negative tilt points the head **down**.
- **Image error:** the face position is normalised to [−1, 1]: `norm = (px / frame_size) · 2 − 1`, on a 320×240 frame. Positive x is right in the image. Positive y is down in the image.
- **Direction signs:** `pan_dir = −1` and `tilt_dir = −1`. They map image error to joint motion: a face right of centre gives a negative pan step (head turns right), and a face below centre gives a negative tilt step (head looks down).

---

## 3. Start-up synchronisation

Code: [brone_gaze_node.py:414-463](../active/brone_core/scripts/brone_gaze_node.py#L414-L463)

The node does not command the head until it knows where the head is. Without this step, the Robotis framework sends the head to a stale `goal_position_` of 0.0 the moment a module is enabled. That was the "aggressive jump to 0.0" bug in [gaze_v3_release_notes.md](gaze_v3_release_notes.md).

1. **Wait for a valid joint state.** Messages with `|pan| < 0.01` **and** `|tilt| < 0.01` are ignored, because they are treated as the publisher's empty start-up values. This is why [head_center.sh](../tools/head_center.sh) parks the head at tilt 0.02 rad, not 0.
2. **Seed the state.** `current_*`, `target_*` and `tilt_center` are all set to the measured pose. `tilt_center` is the reference for the tilt clamp (§4.5).
3. **Reset the framework.** In this order:
   1. `set_present_ctrl_modules('none')`
   2. Publish the measured pose directly on `/robotis/set_joint_states`, which overwrites the framework's goal memory.
   3. `set_present_ctrl_modules('head_control_module')`

   The framework patch in `robotis_controller.cpp` (`goal_position_ = present_position_`, lines 149 and 2302) is a second guard against the same bug.
4. **Retry activation.** If the service isn't ready yet, activation is retried every 2 s, up to 15 attempts (about 30 s). A rejection from the manager is logged as a hard error and not retried.

Until `is_initialized` is true, `image_callback` returns immediately and nothing moves. The `[KEPALA GAGAL]` health check reports this case.

In simulation (`simulation_mode=true`), steps 3 and 4 are skipped and a zero start pose is accepted.

---

## 4. Visual tracking (`track_face_smooth`)

Code: [brone_gaze_node.py:861-911](../active/brone_core/scripts/brone_gaze_node.py#L861-L911). This runs once per processed frame for the current target.

### 4.1 Aim point

The aim point is MediaPipe face landmark 1 (nose tip), mapped from the person crop back to the full frame. If the target has no face landmarks, the fallback is the YOLO box centre x, and y at 20% down from the top of the box.

### 4.2 Stage S1: coordinate filter (EMA)

```
x_s[k] = α_c · x_raw[k] + (1 − α_c) · x_s[k−1]        α_c = 0.15
y_s[k] = α_c · y_raw[k] + (1 − α_c) · y_s[k−1]
```

This first-order low-pass filter removes landmark jitter and detector noise. With α = 0.15 its time constant is about 6 processed frames: τ ≈ −1/ln(0.85) ≈ 6.2 frames. That's roughly 0.9 s at the measured ~7 processed frames/s (§7). The filter state is not reset when the target changes, so the first frames after a switch are a blend of the old and new target.

### 4.3 Stage S2: deadband

```
|e| = sqrt(x_s² + y_s²)
if |e| < 0.10: send nothing
```

A radius of 0.10 in normalised units is 16 px horizontally and 12 px vertically on the 320×240 frame. Inside it the head holds still, which stops hunting around the centre. The on-target metric uses a similar threshold on the *unfiltered* pixel error: `pixel_deadband = 0.10 · frame_center_x = 16 px`.

### 4.4 Stage S3: gain-scheduled proportional step

```
g_base = min(0.03 + |e| · (0.20 − 0.03), 0.20)            # MIN_GAIN=0.03, MAX_GAIN=0.20

ramp   = 0.2 + 0.8 · (t / 0.3)   if t < 0.3 s             # t = time since target switch
         1.0                      otherwise

g      = g_base · ramp

Δpan  = x_s · g · pan_dir
Δtilt = y_s · g · tilt_dir · 1.5                          # tilt gets 1.5× extra gain
```

- **Gain scheduling:** a small error gets a small gain, for fine and calm centring. A large error gets a large gain, for a fast catch-up. As a result the step grows faster than linearly with the error: `step ∝ e·(0.03 + 0.17·|e|)`.
- **Ramp:** the gain starts at 20% after a target switch and rises to full over 0.3 s. This softens the start of each gaze shift.
- **Tilt factor:** the 1.5× factor exists because the vertical half-frame is shorter (120 px vs 160 px) and the tilt felt sluggish without it.

### 4.5 Stages S4 and S5: output filter and clamp

```
target = current + Δ
current ← α_s · target + (1 − α_s) · current         α_s = servo_alpha = 0.30
        = current + α_s · Δ                          (same thing)

pan  ∈ [−1.4, +1.4] rad                          (±80.2°)
tilt ∈ [tilt_center − 0.8, tilt_center + 0.35]   (−45.8° … +20.1° around the start tilt)
```

`target_*` is rebuilt every frame as `current + Δ`. So this "second smoothing" collapses algebraically into a fixed gain of 0.30 on the step: it does **not** add any extra low-pass dynamics. The effective per-command step is:

| | Effective gain on error | Max step per command |
|---|---|---|
| Pan | `0.30 · g` → 0.009 … 0.06 | 0.06 rad (3.4°) |
| Tilt | `0.45 · g` → 0.0135 … 0.09 | 0.09 rad (5.2°) |

The release notes call this "double smoothing". In practice the only real low-pass stages are S1 (the coordinate EMA) and S6 (the C++ trajectory).

### 4.6 What kind of controller this is

The command is the previous command plus a term proportional to the image error. That is a **velocity-form proportional controller**: from the joint's point of view it is integral action on the image error (`cmd[k] = cmd[0] + Σ K·e`). This matches standard eye-in-hand visual servoing:
- The integration means the head keeps turning until the error is inside the deadband, so there is no steady-state offset for a still target. No explicit I term is needed.
- There is no D term. Damping comes from the EMA filters, the deadband and the C++ trajectory, not from a derivative.

Note that this is not a PID loop. The only "PID" in the system is the Dynamixel's internal position loop (§6), and that runs as P only.

---

## 5. C++ trajectory layer (`head_control_module`)

Source: `op3_head_control_module/src/head_control_module.cpp` (ROBOTIS, Apache-2.0). The module runs inside `op3_manager`. Its control cycle comes from `OP3.robot`: `control_cycle = 8 ms`, so **125 Hz**. The release notes say 100 Hz, which is not correct.

### 5.1 Command handling

The module listens on two topics:

| Topic | Target | Minimum move time | Speed basis | Used by BRONE |
|---|---|---|---|---|
| `/robotis/head_control/set_joint_states` | absolute angle | **1.0 s** | `angle_unit` | **yes**: gaze, nod, audio search, `head_center.sh` |
| `/robotis/head_control/set_joint_states_offset` | `goal + offset` | 0.1 s | `1.5 · angle_unit` | no: `head_offset_pub` is created but never published to |

Move time:

```
T = max(T_min, |goal − target| / angle_unit)          angle_unit = 30 °/s (op3_manager.launch.py)
```

The code default is 35 °/s; the launch file sets it to 30. The module prints its value at start-up as `Head control - angle unit : …`, so check that line on the NUC.

Gaze steps are small (≤ 3.4°), so in tracking T is always the 1.0 s minimum. A large move, such as a 60° audio turn, is limited to 30 °/s.

The comment at [brone_gaze_node.py:193](../active/brone_core/scripts/brone_gaze_node.py#L193) mentions `moving_time=0.1s`. That describes the offset topic, which the node does not use.

### 5.2 Minimum-jerk trajectory

For each joint, the module fits a quintic polynomial from the current state (the goal's position, velocity and acceleration) to the target with zero end velocity and acceleration:

```
q(t) = q0 + v0·t + ½·a0·t² + c3·t³ + c4·t⁴ + c5·t⁵,   0 ≤ t ≤ T
```

The coefficients c3…c5 solve the end conditions `q(T) = q_target` and `q̇(T) = q̈(T) = 0`. The trajectory is sampled every 8 ms and fed to the servos as successive goal positions.

**Re-planning:** every new message builds a new trajectory from the current goal position, velocity and acceleration. It does not wait for the previous trajectory to finish. Gaze commands arrive about every 140–175 ms (§7), so only the first ~15% of each 1.0 s trajectory is ever executed before it is replaced. Because velocity and acceleration carry over, the motion is continuous and very smooth. But it **lags the Python command considerably**: the C++ layer acts as the dominant low-pass filter in the chain. This lag explains most of the logged gap between `command_pan`/`command_tilt` (the Python value) and `actual_pan`/`actual_tilt` (the measured value).

### 5.3 Limits

`checkAngleLimit` clamps every target and every goal sample:
- pan: ±85°
- tilt: −75° … +30°

The Python clamps (§4.5) are tighter, so these limits normally never engage.

The module also has an unused random scan mode (`/robotis/head_control/scan_command`, at 60 °/s).

---

## 6. Dynamixel layer

From `dxl_init_OP3.yaml` and `OP3.robot`. Only the two head joints are enabled. All other joints are commented out of the init file.

| Joint | Model | ID | Mode | P gain | I | D |
|---|---|---|---|---|---|---|
| head_pan | XM540-W270 | 19 | 3 (position) | 800 | 0 | 0 |
| head_tilt | XM430-W350 | 20 | 3 (position) | 800 | 0 | 0 |

- **Bus:** `/dev/ttyUSB0` at 2 Mbps, Protocol 2.0. The goal position is sync-written each 8 ms cycle. `present_position` and the PID gains are bulk-read back.
- **Loop:** the internal position loop is P only. On the X series the gain in physical units is `KPP = P_register / 128 = 800 / 128 = 6.25`, per the ROBOTIS e-manual.
- **Why no I or D:** the 125 Hz minimum-jerk goal stream is already smooth, so the servo only has to follow it.
- **Profiles:** no profile velocity or acceleration is set in the init file, so the servo's own profile generator stays at its default.

---

## 7. Timing in practice

Python sends commands only from inside `image_callback`. Each processed frame blocks the callback for one YOLO + MediaPipe pass. The camera topic uses BEST_EFFORT QoS with depth 1, so frames that arrive in the meantime are dropped.

The S1 runs of 2026-11-25 ([ringkasan.csv](../data/reports/20261125_S1/ringkasan.csv)) measured:

| Metric | Value |
|---|---|
| Processed frames/s | 5.7 – 7.4 |
| AI latency | 136 – 176 ms (p95 up to 196 ms) |
| Command rate | **≈ 6–7 Hz** (one command per processed frame outside the deadband) |
| Max commanded pan speed | 0.06 rad × ~7 Hz ≈ 0.4 rad/s ≈ **24 °/s** (before the C++ lag) |
| Max commanded tilt speed | 0.09 rad × ~7 Hz ≈ 0.6 rad/s ≈ **36 °/s** |

The nod is the exception. It skips detection and frame skipping, so it sends a command on every camera frame.

---

## 8. Acknowledgement nod

Code: trigger at [brone_gaze_node.py:722-737](../active/brone_core/scripts/brone_gaze_node.py#L722-L737), animation at [brone_gaze_node.py:831-858](../active/brone_core/scripts/brone_gaze_node.py#L831-L858)

**Trigger:** the target's raw pixel error stays at 16 px or less for more than 2.0 s. It fires once per target. The "stable" timer resets when the face leaves the 16 px radius, and the once-per-target flag resets when the target changes.

**Profile:** a set-point step, smoothed with the same output EMA (α = 0.30):

```
0.0 – 0.5 s : target_tilt = base − 0.6 rad   (≈ 34° down)
0.5 – 1.0 s : target_tilt = base
> 1.0 s     : nod ends, normal tracking resumes
```

`current_tilt ← 0.30·target + 0.70·current`, then the tilt clamp applies, and `[current_pan, current_tilt]` is published. Pan is held.

While nodding:
- detection, tracking, audio search and metric publishing are all skipped, so `/experiment/gaze_metrics` has a gap during each nod
- each command restarts the 1.0 s C++ trajectory (§5.2)

**Two limits on how far the head really nods:**
- **Clamp:** the lower tilt clamp is `tilt_center − 0.8`. If the head is already more than 0.2 rad below `tilt_center` when the nod starts, the nod is cut short.
- **C++ lag:** the 1.0 s C++ trajectory probably attenuates the 0.5 s down-and-up motion, so the real nod is likely shallower than 0.6 rad. This has not been measured, and nod-time joint states are not logged (see above). Record `/robotis/present_joint_states` in a bag to measure it.

---

## 9. Audio search

Code: [brone_gaze_node.py:914-939](../active/brone_core/scripts/brone_gaze_node.py#L914-L939). Standalone test: [audio_only_pan_test.py](../active/brone_core/scripts/audio_only_pan_test.py).

**Conditions:** all of these must hold:
- `audio_mode = fusion_search`
- a speech cue is active: `is_speech` is set, it is younger than 0.5 s, and the robot itself is not speaking (talk-sync)
- the cue matches **no** visible person within ±15° (`audio_match_tolerance_deg`)

**Order:** it runs after visual tracking in the same frame, so in that frame it has the last word on pan.

**Set-point:**

```
mic_mount = body :  pan* = −rad(DoA)                  (absolute, body frame)
mic_mount = head :  pan* = actual_pan − rad(DoA)      (relative to the measured head)
pan* clamped to ±1.4 rad
```

**Control law:** a plain proportional step with a hold band:

```
e = pan* − current_pan
if |e| < 0.03 rad (≈1.7°): hold
current_pan += 0.08 · e            # audio_search_gain
clamp ±1.4 rad; tilt unchanged
```

This is a first-order approach: 8% of the remaining error per processed frame, so about 36 frames (≈ 5 s at 7 fps) to cover 95% of a turn (0.92³⁶ ≈ 0.05). The C++ layer adds its own lag, and caps big moves at 30 °/s.

Once the speaker becomes visible and matches, the search stops and visual tracking takes over.

**Frames:** for matching, a person's angle is converted to the mic's frame:
- body-mounted mic: `head_azimuth + camera_azimuth`, where `camera_azimuth = norm_x · HFOV/2` and HFOV is 78° by default
- head-mounted mic: `camera_azimuth` alone

---

## 10. Who owns the head

Gaze commands only move the servos while **`head_control_module`** is the active Robotis module. Otherwise the C++ module logs `Head module is not enable` and drops them.

The state machine switches modules on `/robotis/enable_ctrl_module`:

| State / command | Module |
|---|---|
| Boot, `init` (page 5), `wave` (page 6), `010`/`011`, `talk` | `action_module` |
| `talkgaze` | `head_control_module`, after 1.0 s |
| `eyefollow`, `fer` | `head_control_module`, after 4.0 s |
| Leaving `talkgaze` / `eyefollow` / `fer` | back to `action_module` |

The gaze node also activates `head_control_module` itself during start-up sync (§3). If it is started while the state machine is in an action mode, it takes over the head.

---

## 11. Talk-sync rules (head-related)

With `talk_sync:=true`:
- **Echo gate:** audio cues are ignored while `/brone/talk/speaking` is true, so the head doesn't turn toward its own loudspeaker.
- **Target lock:** with `talk_lock_target` on, while `/brone/talk/active` is true the current target is kept as long as it's visible, even if another person scores higher.
- **Stale signals:** a signal older than `talk_signal_timeout_sec` (1.0 s) counts as false.

---

## 12. Parameter reference

| Parameter | Value | Where | Effect |
|---|---|---|---|
| `alpha_coord` | 0.15 | gaze node, hard-coded | S1 face-coordinate EMA |
| `DEADBAND` | 0.10 (normalised) | `track_face_smooth` | no command inside this radius |
| `pixel_deadband` | 0.10 · 160 = 16 px | `image_callback` | on-target metric and nod trigger |
| `MIN_GAIN` / `MAX_GAIN` | 0.03 / 0.20 | `track_face_smooth` | gain schedule bounds |
| `ramp_duration` | 0.3 s | gaze node | gain ramp after a target switch |
| tilt factor | 1.5 | `track_face_smooth` | extra tilt gain |
| `servo_alpha` | 0.30 | gaze node | output EMA, effectively a ×0.3 gain |
| pan clamp | ±1.4 rad | gaze node | Python safety limit |
| `tilt_range_down` / `tilt_range_up` | 0.8 / 0.35 rad | gaze node | tilt window around `tilt_center` |
| `pan_dir` / `tilt_dir` | −1 / −1 | gaze node | maps image error to joint direction |
| `process_every_n_frames` | 2 (ROS param) | gaze node | frame skipping |
| nod hold / depth / duration | 2.0 s / 0.6 rad / 1.0 s | gaze node | nod behaviour |
| `audio_search_gain` | 0.08 (ROS param) | gaze node | audio pan P gain |
| audio hold band | 0.03 rad | `pan_search_toward_audio` | stops jitter near the set-point |
| `audio_match_tolerance_deg` | 15° (ROS param) | gaze node | person–DoA match |
| `audio_cue_timeout_sec` | 0.5 s (ROS param) | gaze node | cue freshness |
| `camera_hfov_deg` | 78° (ROS param) | gaze node | pixel-to-angle mapping |
| `angle_unit` | 30 °/s | `op3_manager.launch.py` | C++ speed basis |
| `T_min` (absolute) | 1.0 s | `head_control_module.cpp` | minimum trajectory time |
| `control_cycle` | 8 ms (125 Hz) | `OP3.robot` | trajectory sampling and bus write rate |
| C++ limits | pan ±85°, tilt −75…+30° | `head_control_module.cpp` | hard angle clamp |
| Dynamixel P / I / D | 800 / 0 / 0 | `dxl_init_OP3.yaml` | servo position loop |

---

## 13. Known issues and tuning notes

1. **The C++ lag dominates.** The 1.0 s minimum trajectory, restarted at ~7 Hz, makes the head trail the Python command. `motion_profile:=smooth` (§14) avoids it by commanding through `set_joint_states_offset` (0.1 s minimum). The other option is to lower the 1.0 s in the C++ module and rebuild.
2. **`servo_alpha` is not a filter.** Changing it only rescales the step gain (§4.5). To get real output smoothing, keep `target_*` as a persistent set-point instead of rebuilding it from `current_*` each frame.
3. **The command rate depends on AI load.** The loop gain per second scales with processed FPS. If the vision pipeline gets faster, the head gets proportionally faster and less damped, so re-check for overshoot after any profiling change.
4. **The coordinate EMA keeps old-target history** across target switches. Consider resetting `prev_norm_x`/`prev_norm_y` to the new target's raw position on a switch.
5. **The nod is unmeasured.** No metrics are published during the nod, so its real depth isn't logged.
6. **`head_offset_pub` is only used in smooth mode** (§14). In `legacy` it is still never published to.

---

## 14. Smooth motion profile (`motion_profile:=smooth`)

An experimental alternative to §4 and §5: the head turns fast, then lands softly. The default stays `legacy`, which is byte-for-byte the old behaviour, so the baseline experiments are unaffected.

Code: [head_motion.py](../active/brone_core/scripts/head_motion.py) (pure logic, tested in [test_head_motion.py](../active/brone_core/test/test_head_motion.py)), wired into [brone_gaze_node.py](../active/brone_core/scripts/brone_gaze_node.py) (search for `[SMOOTH]`).

```bash
ros2 run brone_core brone_gaze_node.py --ros-args -p motion_profile:=smooth
```

### 14.1 What changes

| | `legacy` | `smooth` |
|---|---|---|
| What vision outputs | a small P step per frame (≤ 3.4°) | the **goal angle** where the face is |
| Who sets the speed | the vision frame rate (~7 Hz) | a 50 Hz timer with a velocity profile |
| Output topic | `set_joint_states` (C++ ≥ 1.0 s trajectory) | `set_joint_states_offset` (C++ ≥ 0.1 s trajectory) |
| Face-coordinate EMA | 0.15 | 0.6 (`smooth_coord_alpha`) |
| Typical 30° turn | > 1.3 s, plus the C++ lag | ≈ 0.56 s to within 1°, stopped at 0.72 s (profile only) |

### 14.2 From face to goal

```
pan_goal  = pan_at_capture  + pan_dir  · atan(norm_x · tan(HFOV/2)) · smooth_goal_gain
tilt_goal = tilt_at_capture + tilt_dir · atan(norm_y · tan(VFOV/2)) · smooth_goal_gain
```

- **Pose at capture time:** `pan_at_capture` / `tilt_at_capture` come from a 2 s history of `/robotis/present_joint_states`, looked up at the image's `header.stamp`. Vision takes ~150 ms, so while the head is moving, the pose *now* is not the pose the camera saw. Using the current pose would make the goal overshoot. If the stamp is outside the history (a zero stamp or a replayed bag), the latest pose is used.
- **FOV:** VFOV defaults to the value derived from HFOV and the 4:3 frame: 78° → 62.5°. You can override it with `camera_vfov_deg`.
- **`smooth_goal_gain = 0.9`:** aims slightly short. Errors in the FOV and the camera offset are then corrected on the next frames from one side only, instead of oscillating.
- **Deadband:** inside the same 0.10 deadband as legacy, the goal is held, so the head finishes its landing and stays still.

### 14.3 The velocity profile (per joint, 50 Hz)

```
e     = goal − pos
v_des = sign(e) · min(v_max, sqrt(2·a_dec·|e|), k_land·|e|)
v    += clamp(v_des − v, ±a·dt)     a = a_acc when speeding up, a_brake when slowing or reversing
pos  += v·dt                        (never steps past the goal)
```

There are three regions, from far to near:
1. **Cruise:** speed capped at `v_max`.
2. **Braking:** `sqrt(2·a_dec·|e|)` is constant deceleration, timed to reach ~zero speed at the goal.
3. **Landing:** `k_land·|e|` makes the final degrees an exponential approach with τ = 1/k_land, so the speed fades out with no jerk at the stop.

The start is soft too, because the acceleration is limited to `a_acc`. Choosing `a_dec < a_acc` gives the requested feel: a quick start and a long, gentle stop.

Step response with the default parameters (simulated):

| Turn | Within 1° | Stopped | Peak speed |
|---|---|---|---|
| 10° | 0.32 s | 0.48 s | 60°/s |
| 30° | 0.56 s | 0.72 s | 103°/s |
| 60° | 0.82 s | 0.98 s | 120°/s |

The C++ module adds roughly 50–100 ms of lag on top of this. That is an estimate from the 0.1 s re-planned trajectory, not measured yet.

### 14.4 Output through the offset topic

The C++ module computes `target = goal_position_ + offset`, where `goal_position_` is the current sample of its own trajectory. Each tick therefore sends:

```
offset = profile_pos − goal_from(/robotis/goal_joint_states)
```

The offset is computed against the **real** C++ goal, not the previous command. If it were computed against the previous command, the unfinished part of every trajectory would be lost each tick and the head would drift short of the target.

- The leftover lead error is about `v · topic delay` (≈1° at full speed) and goes to zero as the head lands.
- Nothing is sent while the profile is still.
- Without `/robotis/goal_joint_states`, the node moves nothing and reports `[SMOOTH GAGAL]` in the log.
- `smooth_output:=absolute` uses the old topic instead. It is only useful if the C++ 1.0 s minimum is lowered.

### 14.5 Nod and audio search in smooth mode

- **Nod:** the tilt goal steps down `0.6` rad. When it is within 0.05 rad, or after 0.8 s, the goal steps back to the base tilt. The nod ends when the profile stops, or after 2.0 s. It goes through the same profile, so it looks slower and softer than legacy (about 1.2–1.4 s in total). If it feels too soft, raise `smooth_decel_dps2`.
- **Audio search:** the same set-point as §9 becomes the pan goal directly (with the same 0.03 rad hold band). The `audio_search_gain` step is not used.

### 14.6 Parameters

| Parameter | Default | Effect |
|---|---|---|
| `motion_profile` | `legacy` | `smooth` enables this section |
| `smooth_output` | `offset` | `absolute` = old topic (slow) |
| `smooth_rate_hz` | 50 | profile and command rate |
| `smooth_max_speed_dps` | 120 | cruise speed cap |
| `smooth_accel_dps2` | 600 | start acceleration (higher = snappier start) |
| `smooth_decel_dps2` | 250 | braking (lower = softer, longer stop) |
| `smooth_brake_dps2` | 900 | braking limit when the goal reverses |
| `smooth_landing_gain` | 8.0 | 1/s; final approach τ = 1/gain (lower = softer landing) |
| `smooth_goal_gain` | 0.9 | fraction of the measured face angle to aim for |
| `smooth_coord_alpha` | 0.6 | face-coordinate EMA in smooth mode |
| `camera_vfov_deg` | 0 → derived | vertical FOV for tilt goals |

`/experiment/gaze_metrics` gains three fields: `motion_profile`, `goal_pan` and `goal_tilt` (`null` in legacy). `command_pan`/`command_tilt` are the profile output.

### 14.7 First test on the robot

1. **Rebuild:** `colcon build --packages-select brone_core`. This installs `head_motion.py` next to the node; without it the node fails with `ImportError`.
2. **Start with a lower speed** to check directions and the offset path: `-p smooth_max_speed_dps:=40.0`.
3. **Check the start-up log:** it should show `[SMOOTH] motion_profile=smooth, output=offset, vfov=62.5 deg`. `[SMOOTH GAGAL]` must not appear.
4. **Compare runs:** record a bag and compare `goal_pan` / `command_pan` / `actual_pan` against a legacy run.
5. **If the head overshoots and swings back:** lower `smooth_goal_gain` (e.g. 0.8), or check `camera_hfov_deg`. A too-large HFOV produces goals that are too far.
