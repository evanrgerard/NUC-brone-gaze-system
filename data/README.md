# Experiment data

All evaluation data for the thesis lives here, collected on the NUC with the
scripts in `tools/`. Raw rosbag payloads (`*.mcap`, `*.db3`) are git-ignored
because they are large; back them up separately (external disk / Drive).
Everything else (CSV, txt, yaml) is committed.

```
data/
├── system/          nuc_env.txt              hardware + software of the NUC (env_fingerprint.sh)
├── baseline/        idle_resources.csv       NUC load with no BRONE node running
├── calibration/     doa_calib_*_<tag>.csv    DoA test: true angle vs measured (calibrate_doa.py)
│                    calibration_notes.txt    yaw offset chosen, room, distance, noise source
├── runs/<RUN>/                               one folder per run, made by brone_session.sh
│   ├── info.txt                  condition, node args, repo commit, gaze-node md5
│   ├── real_audio_params.yaml    audio parameters used in this run
│   ├── events.csv                trigger + events typed in the `mark` window (epoch_sec,event)
│   ├── resources.csv             CPU/RAM per node every second (resource_monitor.py)
│   ├── bag/                      rosbag: metadata.yaml committed, *.mcap ignored
│   └── csv/                      bag_to_csv.py: gaze_metrics, joint_states, audio_cue, rosout
├── sources/<SCEN>_take<N>/                   brone_source.sh: sensor input of one scenario
│   ├── info.txt · events.csv · real_audio_params.yaml
│   ├── bag/                      /image_raw /camera_info /audio/mic_array_raw /robotis/present_joint_states
│   └── csv/joint_states.csv      made by replay_batch.sh (used to align events)
├── scenarios/       S1.csv, S2.csv, voices/  timelines for brone_auto.sh / scenario_player.py
├── auto_logs/       <time>_<SCEN>.log        console of one brone_auto.sh call (+ _nodes/ base-node logs)
└── questionnaire/   rosas_responses.csv      RoSAS answers (Bagian B), entered by hand
```

Replay runs (`tools/replay_batch.sh`) are named `<date>_<COND>_R<SCEN>_take<N>_t<trial>`
and also carry `logs/` (stdout of every node). In a replay the camera images do
not follow the commanded head, so use them for compute cost, FPS/latency,
DoA/VAD, FIS choice and `command_pan`, not for `is_on_target`/ToT.

`<RUN>` = `YYYYMMDD_<V|AV|AV-NS>[+flags]_<scenario>_t<trial>`, e.g. `20261125_AV_S2_t1`.

Time alignment: every CSV in `csv/` has `bag_epoch_sec` (Unix time), the same
clock as `events.csv`, so "A mulai bicara" can be matched to the frames and
head motion around it. `timestamp_sec` in `gaze_metrics.csv` counts from the
trigger.
