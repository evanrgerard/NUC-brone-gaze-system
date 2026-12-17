#!/usr/bin/env bash
# Part A (TEST_SCENARIOS.md) runs that need no people, on top of base nodes
# that are ALREADY running (op3_manager, state_machine after `init`, usb_cam).
# No sudo, no init: this script never touches op3 or the state machine.
#
#   run_partA_auto.sh <test> <cond> <seconds> [label] [--rekam-av]
#     test  SA1 | SA7 | any label for a behaviour run (SA5, SA10, ...)
#     cond  V | AV          (V: audio_mode 'off', no mic/DoA;  AV: fusion_search)
#     --rekam-av  also record what the robot sees and hears, in the run folder:
#                 video_gaze.mp4 (gaze overlay, real time), audio_mic.wav (XVF3800
#                 ch0 via PipeWire brone-mic-xvf, 16 kHz mono) and, in AV, the raw
#                 4-mic stream /audio/mic_array_raw in the bag. Costs CPU: do NOT use
#                 it for SA1/SA7 resource runs.
#   e.g. run_partA_auto.sh SA1 V 600
#        run_partA_auto.sh SA7 AV 70
#        run_partA_auto.sh SA5 AV 60 --rekam-av
#
# Per run: [mic -> wait /audio/mic_array_raw -> DoA] -> resource_monitor -> gaze
# -> wait "SUKSES: Head Module" -> rosbag -> trigger -> <seconds> -> stop all
# with SIGINT -> bag_to_csv.py -> summary (node deaths, ERROR lines, RAM trend,
# gaze cycles/s, /audio/cue rate) appended to data/reports/partA_summary.csv.
set -euo pipefail

REKAM_AV=0; POS=()
for a in "$@"; do if [[ "$a" == --rekam-av ]]; then REKAM_AV=1; else POS+=("$a"); fi; done
TEST="${POS[0]:?test SA1|SA7}"; COND="${POS[1]:?cond V|AV}"; SECS="${POS[2]:?seconds}"; LABEL="${POS[3]:-$TEST}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
PARAMS="$HOME/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
TOPICS="/experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout"
case "$COND" in
  V)  MODE=off; AUDIO=0 ;;
  AV) MODE=fusion_search; AUDIO=1 ;;
  *) echo "cond must be V or AV" >&2; exit 2 ;;
esac

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
# DDS settings of the NUC (~/.bashrc); a non-interactive ssh shell does not have
# them, and without them the nodes cannot see op3_manager or the camera.
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-30}" RMW_IMPLEMENTATION="${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}"
export FASTRTPS_DEFAULT_PROFILES_FILE="${FASTRTPS_DEFAULT_PROFILES_FILE:-$HOME/fastrtps_profile.xml}"
export ROS_TYPE_DESCRIPTION_ENABLED="${ROS_TYPE_DESCRIPTION_ENABLED:-0}" ROS_AUTOMATIC_DISCOVERY_RANGE="${ROS_AUTOMATIC_DISCOVERY_RANGE:-SUBNET}"
set +u
source /opt/ros/jazzy/setup.bash
source "$HOME/brone/02_motion_kinematics/op3_ws/install/setup.bash"
source "$HOME/brone/03_gaze/gaze_ws/install/local_setup.bash"
source "$HOME/brone/01_bos/bos_ws/install/local_setup.bash"
set -u

say() { echo "[$(date +%H:%M:%S)] $*"; }
for p in brone_gaze_node gcc_phat_node real_mic_array_node "ros2 bag record" resource_monitor; do
  if pgrep -f "$p" >/dev/null; then say "STOP: '$p' already running"; exit 3; fi
done
for p in op3_manager state_machine_node usb_cam_node_exe; do
  if ! pgrep -f "$p" >/dev/null; then say "STOP: base node '$p' is not running"; exit 3; fi
done

t=1; while [[ -e "$REPO_DIR/data/runs/$(date +%Y%m%d)_${COND}_${LABEL}_t$t" ]]; do t=$((t+1)); done
RUN="$(date +%Y%m%d)_${COND}_${LABEL}_t$t"
DIR="$REPO_DIR/data/runs/$RUN"
mkdir -p "$DIR/logs" "$REPO_DIR/data/reports"
if [[ "$REKAM_AV" == 1 && "$AUDIO" == 1 ]]; then TOPICS+=" /audio/mic_array_raw"; fi
GAZE_ARGS=(--ros-args -p "audio_mode:='$MODE'")
if [[ "$AUDIO" == 1 ]]; then GAZE_ARGS+=(-p mic_mount:=body); fi
{
  echo "run: $RUN"; echo "created: $(date -Iseconds)"; echo "host: $(hostname)"
  echo "mode: LIVE, run_partA_auto.sh (base nodes already running, no init)"
  echo "test: $TEST  condition: $COND  audio_mode: $MODE  duration_s: $SECS"
  echo "gaze_args: ${GAZE_ARGS[*]}"; echo "topics: $TOPICS"; echo "rekam_av: $REKAM_AV"
  echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD)"
} > "$DIR/info.txt"
cp "$PARAMS" "$DIR/real_audio_params.yaml"
echo "epoch_sec,event" > "$DIR/events.csv"

RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
ALL=()
start() { local var="$1" log="$2"; shift 2; setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 & ALL+=($!); printf -v "$var" '%s' "$!"; }
stop() {
  local pid="$1" i; [[ -z "$pid" ]] && return 0
  kill -INT -- "-$pid" 2>/dev/null || true
  for i in $(seq 1 40); do kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null || true; return 0; }; sleep 0.5; done
  kill -KILL -- "-$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true
}
cleanup() { for p in "${ALL[@]:-}"; do [[ -n "$p" ]] && kill -INT -- "-$p" 2>/dev/null; done; sleep 3; }
trap 'say "Interrupted"; cleanup; exit 130' INT TERM HUP
wait_log() { local i; for i in $(seq 1 $(( $3 * 2 ))); do grep -q -- "$2" "$1" 2>/dev/null && return 0; sleep 0.5; done; return 1; }
wait_topic() { local end=$(( SECONDS + $2 )); while (( SECONDS < end )); do timeout 5 ros2 topic echo --once --no-arr "$1" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }

say "=== $RUN ($SECS s)"
MIC=""; DOA=""; RES=""; GAZE=""; REC=""; AVR=""; WAV=""
if [[ "$AUDIO" == 1 ]]; then
  start MIC "$DIR/logs/mic.log" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
  wait_topic /audio/mic_array_raw 45 || { say "STOP: no /audio/mic_array_raw"; cleanup; exit 4; }
  start DOA "$DIR/logs/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"
fi
start RES "$DIR/logs/res.log" python3 "$TOOLS_DIR/resource_monitor.py" record --out "$DIR/resources.csv"
start GAZE "$DIR/logs/gaze.log" ros2 run brone_core brone_gaze_node.py "${GAZE_ARGS[@]}"
if ! wait_log "$DIR/logs/gaze.log" "SUKSES: Head Module" 120; then
  say "STOP: gaze node did not take the head"; tail -n 15 "$DIR/logs/gaze.log"; cleanup; exit 5
fi
say "  gaze ready"
if [[ "$REKAM_AV" == 1 ]]; then
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  start AVR "$DIR/logs/av_recorder.log" python3 "$TOOLS_DIR/av_recorder.py" --out "$DIR"
  echo "$(date +%s.%N),audio_wav_start" >> "$DIR/events.csv"
  start WAV "$DIR/logs/parecord.log" parecord --device=brone-mic-xvf --channels=1 --rate=16000 --file-format=wav "$DIR/audio_mic.wav"
  say "  rekam-av: video_gaze.mp4 + audio_mic.wav"
fi
sleep 3
start REC "$DIR/logs/rec.log" ros2 bag record -o "$DIR/bag" $TOPICS
sleep 3
echo "$(date +%s.%N),trigger" >> "$DIR/events.csv"
ros2 topic pub -t 3 -r 2 /experiment/trigger std_msgs/msg/Bool "{data: true}" > "$DIR/logs/trigger.log" 2>&1 || true
echo "$(date +%s.%N),scenario_start" >> "$DIR/events.csv"
say "  recording $SECS s ..."
DEAD=""
end=$(( SECONDS + SECS ))
while (( SECONDS < end )); do
  sleep 10
  for pair in "gaze:$GAZE" "res:$RES" "rec:$REC" ${MIC:+"mic:$MIC"} ${DOA:+"doa:$DOA"}; do
    n="${pair%%:*}"; p="${pair#*:}"
    if ! kill -0 "$p" 2>/dev/null && [[ "$DEAD" != *"$n"* ]]; then DEAD+="$n@$((SECS - (end - SECONDS)))s "; say "  WARNING: $n died"; fi
  done
  for p in op3_manager state_machine_node usb_cam_node_exe; do
    if ! pgrep -f "$p" >/dev/null && [[ "$DEAD" != *"$p"* ]]; then DEAD+="$p "; say "  WARNING: base node $p died"; fi
  done
done
echo "$(date +%s.%N),scenario_end" >> "$DIR/events.csv"
if [[ -n "$WAV" ]]; then stop "$WAV"; echo "$(date +%s.%N),audio_wav_end" >> "$DIR/events.csv"; fi
if [[ -n "$AVR" ]]; then stop "$AVR"; fi
stop "$REC"; stop "$RES"; stop "$GAZE"; [[ -n "$DOA" ]] && stop "$DOA"; [[ -n "$MIC" ]] && stop "$MIC"
ALL=()
python3 "$TOOLS_DIR/bag_to_csv.py" "$DIR" > "$DIR/logs/bag_to_csv.log" 2>&1 || say "  WARNING: bag_to_csv failed"

python3 - "$DIR" "$TEST" "$COND" "$SECS" "${DEAD:-none}" "$REPO_DIR/data/reports/partA_summary.csv" <<'EOF'
import csv, os, sys, statistics as st
d, test, cond, secs, dead, out = sys.argv[1:]
def rows(p):
    try: return list(csv.DictReader(open(p)))
    except FileNotFoundError: return []
res = rows(f'{d}/resources.csv'); gm = rows(f'{d}/csv/gaze_metrics.csv')
cue = rows(f'{d}/csv/audio_cue.csv'); ro = rows(f'{d}/csv/rosout.csv')
r = {'run': os.path.basename(d), 'test': test, 'cond': cond, 'secs': secs, 'dead': dead}
r['errors'] = sum(1 for x in ro if x.get('level') in ('ERROR', 'FATAL'))
if res:
    cols = [c for c in res[0] if (c.endswith('_cpu_pct') or c.endswith('_rss_mb') or c == 'sys_mem_used_mb')
            and any(float(x.get(c) or 0) for x in res)]
    body = res[5:] if len(res) > 10 else res
    for c in cols:
        v = [float(x[c]) for x in body if x.get(c) not in (None, '')]
        if v: r[c] = round(st.mean(v), 1)
    # RAM trend of the gaze node: last minute minus first minute after warm-up
    rk = next((c for c in res[0] if 'gaze' in c and c.endswith('rss_mb')), None)
    if rk and len(body) > 120:
        r['gaze_rss_delta_mb'] = round(st.mean(float(x[rk]) for x in body[-60:]) - st.mean(float(x[rk]) for x in body[:60]), 1)
if gm:
    t = [float(x['timestamp_sec']) for x in gm]
    r['gaze_cycles_per_s'] = round(len(gm) / max(1e-6, t[-1] - t[0]), 2)
    r['fps_median'] = round(st.median(float(x['fps']) for x in gm), 2)
    r['latency_ms_median'] = round(st.median(float(x['ai_latency_ms']) for x in gm), 1)
if cue:
    tt = [float(x['bag_time_sec']) for x in cue]
    r['cue_hz'] = round(len(cue) / max(1e-6, tt[-1] - tt[0]), 2)
new = not os.path.exists(out)
keys = sorted(set(r) | (set(next(csv.reader(open(out)))) if not new else set()), key=lambda k: (k not in ('run','test','cond','secs','dead','errors'), k))
old = rows(out) if not new else []
with open(out, 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(old + [r])
print('  summary:', {k: r[k] for k in r if k not in ('run',)})
EOF
say "  done: $DIR"
