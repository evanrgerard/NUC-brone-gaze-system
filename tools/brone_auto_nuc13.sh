#!/usr/bin/env bash
# Varian brone_auto.sh untuk NUC13 (mesin baru sejak 18 Des 2026):
#   - ID 20 (head_tilt) dan ID 1 (shoulder kanan) MATI karena rusak fisik.
#     op3_manager dijalankan dengan robot_file_path:=OP3_pan.robot (pan-only).
#   - filter_tilt.py WAJIB jalan sebelum gaze node: ia mensintesis head_tilt
#     palsu dan menerbitkan ulang joint state ke namespace /pan_saja/*.
#   - Node gaze yang dipakai production di mesin ini adalah package
#     `brone_gaze` (BUKAN `brone_core`), dengan remap present/set_joint_states
#     ke /pan_saja/*.
# Selain itu logikanya sama persis dengan brone_auto.sh (lihat file itu untuk
# penjelasan opsi lengkap).
#
# DEFAULT TANPA BERDIRI: "init" TIDAK dikirim kecuali --berdiri diberikan.
#
#   brone_auto_nuc13.sh <timeline.csv> [--trials N] [--conds "V AV-NS AV"] [--sink SINK]
#                 [--hyst DELTA HOLD_SEC] [--dwell SEC] [--sweep DEG] [--audio-conf C]
#                 [--eyes | --eyes-pan] [--talk] [--cooldown SEC] [--no-init] [--berdiri]
#                 [--audio-only]
#
# Urutan otomatis:
#   1. pre-flight (timeline ok, tidak ada yang sudah jalan, disk, mic tidak diam)
#   2. op3_manager (robot_file_path=OP3_pan.robot) -> filter_tilt.py ->
#      state_machine_node -> (opsional init) -> usb_cam (+ real_mic_array_node)
#   3. per trial/kondisi: head_center -> resource_monitor -> [gcc_phat_node] ->
#      brone_gaze_node (package brone_gaze, remap /pan_saja/*) -> bag record ->
#      trigger -> scenario_player.py (timeline cuma panduan) -> TUNGGU ENTER
#      operator untuk BERHENTI REKAM kombinasi ini -> bag_to_csv.py -> TUNGGU
#      ENTER operator lagi untuk MULAI kombinasi berikutnya (interaktif;
#      --cooldown SEC cuma dipakai sebagai fallback kalau tidak ada terminal
#      interaktif, misal dijalankan dari cron/background -- scenario_player
#      lalu mengikuti durasi timeline seperti biasa)
#   4. stop semua, ringkasan
# Ctrl+C kapan saja = stop semua (termasuk op3_manager) lalu keluar.
#
# Data: data/runs/<YYYYMMDD>_<COND>_<SCEN>_t<N>/, log konsol di data/auto_logs/.
# ROBOT BERGERAK SENDIRI: pastikan aman, jangan ada tangan dekat kepala.
set -euo pipefail

TIMELINE="${1:?usage: $0 <timeline.csv> [--trials N] [--conds \"V V+H AV AV+H\"] [--hyst DELTA HOLD_SEC] [--sink SINK] [--eyes|--eyes-pan]}"
shift
TRIALS=3
CONDS="V AV-NS AV"
SINK=""
EYES=0
TALK=0
COOLDOWN=10
DO_INIT=0   # default: robot TIDAK berdiri. Hanya --berdiri yang mengirim init.
HYST_DELTA=""
HYST_HOLD=""
DWELL=""
SWEEP=""
ACONF=""
AUDIO_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --trials)   TRIALS="${2:?}"; shift 2 ;;
    --conds)    CONDS="${2:?}"; shift 2 ;;
    --sink)     SINK="${2:?}"; shift 2 ;;
    --eyes)     EYES=1; shift ;;
    --eyes-pan) EYES=pan; shift ;;
    --talk)     TALK=1; shift ;;
    --cooldown) COOLDOWN="${2:?}"; shift 2 ;;
    --no-init)  DO_INIT=0; shift ;;
    --berdiri)  DO_INIT=1; shift ;;   # opt-in eksplisit: robot BERDIRI (action page 5)
    --audio-only) AUDIO_ONLY=1; shift ;;
    --audio-conf) ACONF="${2:?--audio-conf needs C}"; shift 2 ;;
    --dwell)    DWELL="${2:?--dwell needs SEC}"; shift 2 ;;
    --sweep)    SWEEP="${2:?--sweep needs DEG}"; shift 2 ;;
    --hyst)     HYST_DELTA="${2:?--hyst needs DELTA HOLD_SEC}"; HYST_HOLD="${3:?--hyst needs DELTA HOLD_SEC}"; shift 3 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
RUNS_DIR="${RUNS_DIR:-$REPO_DIR/data/runs}"
BRIDGE_DIR="$REPO_DIR/active/brone_core/scripts"
mkdir -p "$(dirname "$TIMELINE")"
TIMELINE="$(cd "$(dirname "$TIMELINE")" && pwd)/$(basename "$TIMELINE")"
SCEN="$(basename "$TIMELINE" .csv)"

# --- path NUC13 (lihat memory nuc13-new-layout) ---
BOS_WS="$HOME_DIR/brone/01_bos/bos_ws"
OP3_WS="$HOME_DIR/brone/02_motion_kinematics/op3_ws"
GAZE_WS="$HOME_DIR/brone/03_gaze/gaze_ws"
OP3_CFG="$OP3_WS/install/op3_manager/share/op3_manager/config"
ROBOT_FILE="$HOME_DIR/OP3_pan.robot"
FILTER_TILT_PY="$HOME_DIR/filter_tilt.py"
PARAMS="$GAZE_WS/src/audio_gaze/config/real_audio_params.yaml"
GAZE_PY="$GAZE_WS/install/brone_gaze/lib/brone_gaze/brone_gaze_node.py"

TOPICS="/experiment/gaze_metrics /pan_saja/present_joint_states /audio/cue /rosout"
TALK_SERVICE="${BRONE_TALK_SERVICE:-brone-talk.service}"
if [[ "$TALK" == 1 ]]; then TOPICS+=" /brone/talk/speaking /brone/talk/active /brone/talk/state /gaze/target_bearing"; fi
ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI,ROS_TYPE_DESCRIPTION_ENABLED"

mkdir -p "$REPO_DIR/data/auto_logs"
LOG="$REPO_DIR/data/auto_logs/$(date +%Y%m%d_%H%M%S)_${SCEN}.log"
exec > >(tee -a "$LOG") 2>&1

say()  { echo "[$(date +%H:%M:%S)] $*"; }
die()  {  # keep the message on screen: inside tmux the window would close at once
  say "STOP: $*"
  if [[ -t 0 ]]; then read -r -p "Tekan Enter untuk menutup." _ || true; fi
  exit 1
}

if [[ ! -f "$TIMELINE" ]]; then
  say "timeline $TIMELINE belum ada, dibuat dari template default ($TOOLS_DIR/scenario_template.csv) dan langsung dipakai."
  cp "$TOOLS_DIR/scenario_template.csv" "$TIMELINE"
  say "  (kalau posisi/waktunya perlu disesuaikan, edit $TIMELINE lalu jalankan ulang)."
fi

# ---------------------------------------------------------------- pre-flight
NEED_AUDIO=0
NEED_HYST=0
for c in $CONDS; do
  case "$c" in
    V|V+H) if [[ "$AUDIO_ONLY" == 1 ]]; then die "--audio-only tidak bisa dengan kondisi V (tanpa kamera dan tanpa audio tidak ada yang diputuskan); pakai --conds \"AV\" atau \"AV AV-NS\""; fi ;;
    AV|AV-NS|AV+H|AV-NS+H) NEED_AUDIO=1 ;;
    *) die "bad condition '$c' (V, AV-NS, AV, each optionally +H)" ;;
  esac
  if [[ "$c" == *+H ]]; then NEED_HYST=1; fi
done
if [[ "$NEED_HYST" == 1 ]]; then
  if [[ -z "$HYST_DELTA" ]]; then die "a +H condition needs --hyst DELTA HOLD_SEC (e.g. --hyst 0.02 1.0)"; fi
  for v in "$HYST_DELTA" "$HYST_HOLD"; do
    if ! [[ "$v" =~ ^[0-9]+([.][0-9]+)?$ ]]; then die "--hyst values must be numbers >= 0, got '$v'"; fi
  done
  if ! grep -q "TargetSelector" "$GAZE_PY" 2>/dev/null; then
    die "$GAZE_PY has no TargetSelector: hysteresis is not deployed on this machine (+H runs would be identical to no H)"
  fi
elif [[ -n "$HYST_DELTA" ]]; then
  say "note: --hyst given but no +H condition in --conds; it is ignored"
fi
if [[ -n "$ACONF" ]]; then
  if ! [[ "$ACONF" =~ ^[0-9]+([.][0-9]+)?$ ]]; then die "--audio-conf must be a number >= 0, got '$ACONF'"; fi
  grep -q "audio_min_confidence" "$GAZE_PY" 2>/dev/null || die "$GAZE_PY has no audio_min_confidence: --audio-conf is not deployed"
fi
if [[ -n "$DWELL" ]]; then
  if ! [[ "$DWELL" =~ ^[0-9]+([.][0-9]+)?$ ]]; then die "--dwell must be a number >= 0, got '$DWELL'"; fi
fi
if [[ -n "$SWEEP" ]]; then
  if ! [[ "$SWEEP" =~ ^[0-9]+([.][0-9]+)?$ ]]; then die "--sweep must be a number >= 0, got '$SWEEP'"; fi
fi
if [[ -n "$DWELL" || -n "$SWEEP" ]]; then
  if ! grep -q "AudioSearch" "$GAZE_PY" 2>/dev/null; then
    die "$GAZE_PY has no AudioSearch: --dwell/--sweep is not deployed on this machine"
  fi
fi
if [[ ! -f "$ROBOT_FILE" ]]; then die "robot file not found: $ROBOT_FILE (ID20/ID1 pan-only description)"; fi
if [[ ! -f "$FILTER_TILT_PY" ]]; then die "filter_tilt.py not found: $FILTER_TILT_PY (wajib untuk workaround tilt/shoulder mati)"; fi
say "Scenario $SCEN, $TRIALS trial(s) x [$CONDS], log: $LOG"
PLAN=$(python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events /dev/null --check) \
  || die "timeline $TIMELINE is not valid"
echo "$PLAN"
if grep -q "audio: yes" <<< "$PLAN" && [[ -z "$SINK" ]]; then
  die "the timeline plays audio clips: add --sink <name> (a loudspeaker pair, NOT the robot speaker). Sinks:
$(pactl list sinks short 2>/dev/null | cut -f2)"
fi
for p in op3_manager filter_tilt.py usb_cam_node_exe real_mic_array_node brone_gaze_node gcc_phat_node state_machine_node; do
  if pgrep -f "$p" >/dev/null; then die "'$p' is already running. Stop it (or tmux kill-session -t brone) first."; fi
done
if [[ "$TALK" == 1 ]]; then
  systemctl --user cat "$TALK_SERVICE" > /dev/null 2>&1 || die "--talk: unit $TALK_SERVICE not found (set BRONE_TALK_SERVICE)"
  if [[ -f "$HOME_DIR/.config/systemd/user/$TALK_SERVICE.d/20-talkgaze-beam.conf" ]]; then
    die "--talk: 20-talkgaze-beam.conf is installed but brone_auto runs no beam node -> talk would be deaf. Remove it (and systemctl --user daemon-reload)."
  fi
  python3 -c "import paho.mqtt" 2>/dev/null || die "--talk: system python3 has no paho-mqtt (talk_bridge_node)"
  python3 -c "import socket; socket.create_connection(('${BRONE_MQTT_BROKER:-192.168.100.2}',1883),2).close()" 2>/dev/null \
    || die "--talk: MQTT broker ${BRONE_MQTT_BROKER:-192.168.100.2}:1883 unreachable (echo gating would be off)"
  grep -q talk_sync "$GAZE_PY" 2>/dev/null || die "--talk: $GAZE_PY has no talk_sync: deploy brone_gaze first"
  if pgrep -f talk_bridge_node >/dev/null; then die "'talk_bridge_node' is already running"; fi
  if systemctl --user is-active -q "$TALK_SERVICE"; then
    say "--talk: $TALK_SERVICE is running; it is restarted so this session's logs are complete"
  fi
fi
avail_gb=$(df -BG --output=avail "$REPO_DIR" | tail -1 | tr -dc '0-9')
if (( avail_gb < 3 )); then die "only ${avail_gb} GB free disk"; fi
if [[ "$NEED_AUDIO" == 1 ]]; then
  bash "$TOOLS_DIR/fix_audio_profile.sh" || die "fix_audio_profile gagal: profil XVF atau node brone-mic-raw4 tidak bisa dipulihkan"
  rms=$(PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "import sounddevice as sd, numpy as np; d=sd.rec(16000,16000,4,device='pipewire'); sd.wait(); print(float(np.sqrt((d**2).mean())))" 2>/dev/null || echo 0)
  say "mic RMS: $rms"
  python3 -c "import sys; sys.exit(0 if float('$rms') > 1e-5 else 1)" \
    || die "the mic is silent (RMS 0). Check the XVF3800 USB port / PipeWire (brone-mic-raw4)."
fi

say "sudo password (asked once, needed for op3_manager):"
sudo -v || die "sudo failed"
( while true; do sudo -n -v 2>/dev/null; sleep 50; done ) &
SUDO_KEEP=$!

# node logs go to files: make ROS and Python write each line immediately,
# otherwise the "ready" lines this script waits for can sit in a buffer
export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
# [PERF] tanpa ini, numpy/OpenBLAS mencoba memakai SEMUA core untuk operasi
# array kecil (np.clip/np.max/astype di real_mic_array_node, 15.6x/detik) --
# terkonfirmasi di NUC13 (18 Des 2026): real_mic_array_node sendirian
# memakai ~450% CPU tanpa ini, 0% dengan ini. Berlaku untuk semua node
# Python yang dijalankan script ini (mic, gaze, resource_monitor, dll).
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1

set +u
source /opt/ros/jazzy/setup.bash
source "$BOS_WS/install/setup.bash"
source "$OP3_WS/install/setup.bash"
source "$GAZE_WS/install/setup.bash"
set -u

# ---------------------------------------------------------------- processes
# Background jobs of a non-interactive shell start with SIGINT ignored; the
# python exec wrapper restores it so every node can stop cleanly on SIGINT.
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
ALL=()
start() {  # VAR logfile command...
  local var="$1" log="$2"; shift 2
  setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 &
  ALL+=($!)
  printf -v "$var" '%s' "$!"
}
stop() {  # pid [name]
  local pid="$1" i
  if [[ -z "$pid" ]]; then return 0; fi
  kill -INT -- "-$pid" 2>/dev/null || kill -INT "$pid" 2>/dev/null || true
  for i in $(seq 1 40); do
    kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null || true; return 0; }
    sleep 0.5
  done
  say "  ${2:-pid $pid} did not stop on SIGINT, killing"
  kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
wait_log() {  # file pattern timeout
  local i
  for i in $(seq 1 $(( $3 * 2 ))); do
    grep -q -- "$2" "$1" 2>/dev/null && return 0
    sleep 0.5
  done
  return 1
}
wait_gaze() {  # gaze.log timeout: ready line, fail fast on GAGAL/crash, progress every 15 s
  local log="$1" end=$(( SECONDS + $2 )) next=$(( SECONDS + 15 )) pid_alive
  while (( SECONDS < end )); do
    if grep -q "SUKSES: Head Module" "$log" 2>/dev/null; then return 0; fi
    if grep -q "GAGAL\|Traceback" "$log" 2>/dev/null; then return 1; fi
    pid_alive=1; kill -0 "$gaze" 2>/dev/null || pid_alive=0
    if (( pid_alive == 0 )); then say "    gaze node exited"; return 1; fi
    if (( SECONDS >= next )); then
      say "    menunggu gaze node ($(( end - SECONDS )) s lagi) | $(tail -n 1 "$log" 2>/dev/null | cut -c1-110)"
      next=$(( SECONDS + 15 ))
    fi
    sleep 0.5
  done
  return 1
}
wait_topic() {  # topic timeout
  local end=$(( SECONDS + $2 ))
  while (( SECONDS < end )); do
    timeout 5 ros2 topic echo --once --no-arr "$1" > /dev/null 2>&1 && return 0
    sleep 1
  done
  return 1
}

OP3=""; FILTER=""; STATE=""; CAM=""; MIC=""; TB=""
BASE_LOGS="$REPO_DIR/data/auto_logs/$(basename "$LOG" .log)_nodes"
mkdir -p "$BASE_LOGS"
shutdown_all() {
  set +e
  for p in "${ALL[@]:-}"; do [[ -n "$p" ]] && kill -INT -- "-$p" 2>/dev/null; done
  sleep 3
  if [[ -n "$MIC" ]]; then stop "$MIC" mic; fi
  if [[ -n "$TB" ]]; then
    systemctl --user stop "$TALK_SERVICE" 2>/dev/null
    stop "$TB" talk_bridge
  fi
  if [[ -n "$CAM" ]]; then stop "$CAM" cam; fi
  if [[ -n "$STATE" ]]; then stop "$STATE" state; fi
  if [[ -n "$FILTER" ]]; then stop "$FILTER" filter_tilt; fi
  if [[ -n "$OP3" ]]; then
    kill -INT "$OP3" 2>/dev/null
    for _ in $(seq 1 30); do kill -0 "$OP3" 2>/dev/null || break; sleep 0.5; done
    if pgrep -f op3_manager >/dev/null; then
      sudo -n pkill -INT -f op3_manager 2>/dev/null; sleep 3
      sudo -n pkill -KILL -f op3_manager 2>/dev/null
    fi
    wait "$OP3" 2>/dev/null
    if pgrep -f op3_manager >/dev/null; then say "  WARNING: op3_manager still running: sudo pkill -f op3_manager"; fi
  fi
  kill "$SUDO_KEEP" 2>/dev/null
}
# HUP too: closing the tmux window or `tmux kill-session` sends SIGHUP; without it the
# nodes (own process groups) were left running and blocked the next start.
# PIPE ignored: after a HUP the tee behind stdout may already be gone.
on_interrupt() {
  trap "" PIPE
  say "Interrupted: stopping everything ..."
  # "$dir"/"$rec"/dkk adalah local milik run_one() -- kalau Ctrl+C terjadi di tengah
  # kombinasi, masih terlihat di sini (dynamic scope bash), jadi kombinasi itu tetap
  # dikonversi ke csv, bukan ditinggal jadi bag mentah (lihat analisis SA5 18-19 Des 2026).
  if [[ -n "${dir:-}" ]]; then
    [[ -n "${scen:-}" ]] && stop "$scen" scenario_player
    [[ -n "${rec:-}" ]] && stop "$rec" rec
    [[ -n "${res:-}" ]] && stop "$res" res
    [[ -n "${eye:-}" ]] && stop "$eye" eye
    [[ -n "${gaze:-}" ]] && stop "$gaze" gaze
    [[ -n "${doa:-}" ]] && stop "$doa" doa
    ALL=()
    if [[ -f "$dir/bag/metadata.yaml" ]]; then
      say "    converting bag to csv ..."
      python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 || say "    WARNING: bag_to_csv failed"
    fi
  fi
  shutdown_all
  exit 130
}
trap on_interrupt INT TERM HUP

# ---------------------------------------------------------------- base nodes
say "Starting op3_manager (OP3_pan.robot: ID20 tilt & ID1 shoulder kanan mati) ..."
# Not through start(): setsid would detach sudo from this terminal, and sudo's
# cached password is per terminal. The python wrapper runs as root inside sudo
# and restores SIGINT, so `kill -INT <sudo pid>` (relayed by sudo) stops it.
sudo -n --preserve-env=$ROOT_ENV python3 -c "$RESET_INT" bash -c \
  "source /opt/ros/jazzy/setup.bash; source $OP3_WS/install/setup.bash; exec ros2 run op3_manager op3_manager --ros-args \
    -p angle_unit:=30.0 -p device_name:=/dev/ttyUSB0 \
    -p robot_file_path:=$ROBOT_FILE \
    -p init_file_path:=$OP3_CFG/dxl_init_OP3.yaml \
    -p offset_file_path:=$OP3_CFG/offset.yaml" \
  > "$BASE_LOGS/op3.log" 2>&1 &
OP3=$!
wait_topic /robotis/present_joint_states 90 || { shutdown_all; die "op3_manager: no joint states (see $BASE_LOGS/op3.log)"; }
say "  op3_manager up"

say "Starting filter_tilt.py (sintesis head_tilt -> /pan_saja/*) ..."
start FILTER "$BASE_LOGS/filter_tilt.log" python3 "$FILTER_TILT_PY"
wait_topic /pan_saja/present_joint_states 30 || { shutdown_all; die "filter_tilt: no /pan_saja/present_joint_states (see $BASE_LOGS/filter_tilt.log)"; }
say "  filter_tilt up"

say "Starting state_machine_node ..."
start STATE "$BASE_LOGS/state.log" ros2 run brone_core state_machine_node.py
wait_log "$BASE_LOGS/state.log" "Sistem siap" 90 || { shutdown_all; die "state machine did not boot (see $BASE_LOGS/state.log)"; }
say "  state machine ready"

if [[ "$DO_INIT" == 1 ]]; then
  # Same as typing "init" by hand: op3_manager waits for it ("Waiting for
  # state_machine_node to trigger init") and moves no servo before it.
  # CATATAN: shoulder kanan (ID1) juga mati -> gerakan berdiri (action page 5)
  # bisa tidak simetris/tidak aman. Cek dulu secara manual kalau belum yakin.
  say "Sending init: ROBOT BERDIRI SEKARANG (action page 5), jauhkan tangan ..."
  for attempt in 1 2; do
    timeout 15 ros2 topic pub --once -w 1 /brone/command std_msgs/msg/String "{data: init}" >> "$BASE_LOGS/init_pub.log" 2>&1 || true
    if wait_log "$BASE_LOGS/state.log" "Robot sedang berdiri" 10; then break; fi
    if [[ "$attempt" == 2 ]]; then shutdown_all; die "state machine did not accept init (see $BASE_LOGS/state.log)"; fi
  done
  if wait_log "$BASE_LOGS/state.log" "Gerakan selesai" 30; then
    say "  robot standing"
  else
    say "  (no movement_done within 30 s, continuing)"
  fi
  sleep 2
else
  say "init TIDAK dikirim: robot tetap duduk, servo tidak digerakkan (pakai --berdiri untuk berdiri)."
fi

if [[ "$AUDIO_ONLY" == 1 ]]; then
  say "AUDIO-ONLY: kamera tidak dijalankan (vision_enabled:=false)."
else
say "Starting camera ..."
start CAM "$BASE_LOGS/cam.log" ros2 run usb_cam usb_cam_node_exe
wait_topic /image_raw 30 || { shutdown_all; die "no /image_raw (see $BASE_LOGS/cam.log)"; }
say "  camera up"
fi

if [[ "$NEED_AUDIO" == 1 ]]; then
  say "Starting microphone ..."
  start MIC "$BASE_LOGS/mic.log" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
  # wait for the topic itself (the deployed node may not print "[MIC OK]");
  # the pre-flight RMS check already proved the audio is not silent
  wait_topic /audio/mic_array_raw 45 || { shutdown_all; die "mic: no /audio/mic_array_raw (see $BASE_LOGS/mic.log)"; }
  say "  microphone up"
fi
if [[ "$TALK" == 1 ]]; then
  say "Starting talk_bridge_node + $TALK_SERVICE ..."
  start TB "$BASE_LOGS/talk_bridge.log" python3 "$BRIDGE_DIR/talk_bridge_node.py"
  wait_log "$BASE_LOGS/talk_bridge.log" "MQTT terhubung" 20 || { shutdown_all; die "talk_bridge_node: no MQTT (see $BASE_LOGS/talk_bridge.log)"; }
  systemctl --user restart "$TALK_SERVICE" || { shutdown_all; die "could not start $TALK_SERVICE"; }
  if wait_log "$BASE_LOGS/state.log" "Engine SIAP" 90; then say "  talk ready"
  else say "  WARNING: talk not ready after 90 s (journalctl --user -u $TALK_SERVICE)"; fi
fi
ALL=()  # base nodes are stopped explicitly by shutdown_all

# ---------------------------------------------------------------- one run
DONE=()
RUN_IDX=0
describe() {  # cond -> what it means, shown to the people in the room
  local h=""
  if [[ "$1" == *+H ]]; then h=" + HYSTERESIS (target ditahan: delta $HYST_DELTA, $HYST_HOLD s)"; fi
  case "${1%+H}" in
    V)     echo "${1} = Visual saja (audio MATI; robot tidak memakai suara)$h" ;;
    AV-NS) echo "${1} = Audio-Visual TANPA menoleh ke suara (fusion)$h" ;;
    AV)    echo "${1} = Audio-Visual + MENOLEH ke suara di luar kamera (fusion_search)$h" ;;
  esac
}
run_one() {  # cond trial
  local cond="$1" trial="$2" mode audio=0 hyst=0
  case "${cond%+H}" in V) mode=off ;; AV) mode=fusion_search; audio=1 ;; AV-NS) mode=fusion; audio=1 ;; esac
  if [[ "$cond" == *+H ]]; then hyst=1; fi
  local tag=""; [[ "$EYES" != 0 ]] && tag="+E"
  [[ ( -n "$DWELL" || -n "$SWEEP" ) && "$mode" == fusion_search ]] && tag+="+D"
  [[ "$TALK" == 1 ]] && tag+="+T"
  [[ "$AUDIO_ONLY" == 1 ]] && tag+="+AO"
  local run="$(date +%Y%m%d)_${cond}${tag}_${SCEN}_t${trial}"
  local dir="$RUNS_DIR/$run"
  if [[ -e "$dir/bag" ]]; then say "skip $run (already recorded)"; return 0; fi
  mkdir -p "$dir/logs"
  # remap wajib: gaze node (package brone_gaze) baca /pan_saja/* (disintesis filter_tilt),
  # bukan /robotis/* langsung -- lihat memory nuc13-new-layout untuk alasannya.
  local gaze_args=(--ros-args \
    -r /robotis/present_joint_states:=/pan_saja/present_joint_states \
    -r /robotis/set_joint_states:=/pan_saja/set_joint_states \
    -p "audio_mode:='$mode'" \
    -p camera_hfov_deg:=78.0 -p pan_limit_deg:=45)  # quoted mode: bare 'off' is parsed as bool False
  if [[ "$audio" == 1 ]]; then gaze_args+=(-p mic_mount:=body); fi
  if [[ "$TALK" == 1 ]]; then gaze_args+=(-p talk_sync:=true); fi
  if [[ "$AUDIO_ONLY" == 1 ]]; then gaze_args+=(-p vision_enabled:=false); fi
  gaze_args+=(-p "audio_min_confidence:=${ACONF:-0.3}")
  if [[ -n "$DWELL" && "$mode" == fusion_search ]]; then gaze_args+=(-p "audio_search_dwell_sec:=$DWELL"); fi
  if [[ -n "$SWEEP" && "$mode" == fusion_search ]]; then gaze_args+=(-p "audio_search_sweep_deg:=$SWEEP"); fi
  if [[ "$hyst" == 1 ]]; then
    gaze_args+=(-p hysteresis_enabled:=true -p "hysteresis_delta:=$HYST_DELTA" -p "hysteresis_hold_sec:=$HYST_HOLD")
  fi
  {
    echo "run: $run"
    echo "created: $(date -Iseconds)"
    echo "host: $(hostname)"
    echo "mode: LIVE, automatic (brone_auto_nuc13.sh), scenario timeline $(basename "$TIMELINE")"
    echo "condition: $cond  audio_mode: $mode  scenario: $SCEN  trial: $trial"
    echo "options: eyes=$EYES talk=$TALK sink='${SINK:-none}' hysteresis=$hyst delta=${HYST_DELTA:-none} hold_sec=${HYST_HOLD:-none} dwell=${DWELL:-off} sweep=${SWEEP:-off} audio_conf=${ACONF:-0.3} audio_only=$AUDIO_ONLY"
    echo "gaze_args: ${gaze_args[*]}"
    echo "topics: $TOPICS"
    echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
    echo "gaze_node: $GAZE_PY md5=$( [[ -f "$GAZE_PY" ]] && md5sum < "$GAZE_PY" | cut -c1-32 || echo missing)"
    echo "hardware: ID20 (head_tilt) & ID1 (shoulder kanan) mati; robot_file=$ROBOT_FILE; filter_tilt=$FILTER_TILT_PY"
  } > "$dir/info.txt"
  cp "$TIMELINE" "$dir/timeline.csv"
  if [[ -f "$PARAMS" ]]; then cp "$PARAMS" "$dir/real_audio_params.yaml"; fi
  echo "epoch_sec,event" > "$dir/events.csv"

  RUN_IDX=$(( RUN_IDX + 1 ))
  local label="RUN ${RUN_IDX}/$(( TRIALS * N )) | Skenario ${SCEN}, trial ${trial} dari ${TRIALS} | Kondisi $(describe "$cond")"
  say "=== $run"
  python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events /dev/null --setup-only --label "$label" || true
  say "    robot sedang bersiap (~20-30 s), ambil posisi sekarang ..."
  bash "$TOOLS_DIR/head_center.sh" 0.0 0.02 > "$dir/logs/head.log" 2>&1 || true
  grep measured "$dir/logs/head.log" | sed 's/^/    head /' || say "    head: could not centre (see logs/head.log)"

  local res="" doa="" gaze="" eye="" rec=""
  ALL=()
  start res "$dir/logs/res.log" python3 "$TOOLS_DIR/resource_monitor.py" record --out "$dir/resources.csv"
  if [[ "$audio" == 1 ]]; then start doa "$dir/logs/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"; fi
  start gaze "$dir/logs/gaze.log" ros2 run brone_gaze brone_gaze_node.py "${gaze_args[@]}"
  if ! wait_gaze "$dir/logs/gaze.log" 120; then
    say "    gaze node did not take the head, skipping this run. Last lines of $dir/logs/gaze.log:"
    tail -n 15 "$dir/logs/gaze.log" 2>/dev/null | sed 's/^/      | /'
    stop "$gaze" gaze; [[ -n "$doa" ]] && stop "$doa" doa; stop "$res" res
    return 1
  fi
  if [[ "$EYES" == 1 ]]; then start eye "$dir/logs/eye.log" python3 "$BRIDGE_DIR/gaze_mqtt_bridge_node.py"; fi
  if [[ "$EYES" == pan ]]; then start eye "$dir/logs/eye.log" python3 "$BRIDGE_DIR/gaze_mqtt_bridge_node.py" --ros-args -p x_source:=pan; fi
  sleep 3
  start rec "$dir/logs/rec.log" ros2 bag record -o "$dir/bag" $TOPICS
  sleep 3
  echo "$(date +%s.%N),trigger" >> "$dir/events.csv"
  ros2 topic pub -t 3 -r 2 /experiment/trigger std_msgs/msg/Bool "{data: true}" > "$dir/logs/trigger.log" 2>&1 || true
  wait_log "$dir/logs/gaze.log" "DATA RECORDING STARTED" 10 || say "    WARNING: gaze node did not confirm the trigger"

  say "    scenario running ... (timeline cuma panduan; OPERATOR yang menentukan kapan kombinasi ini selesai)"
  local sink_args=(); [[ -n "$SINK" ]] && sink_args=(--sink "$SINK")
  local scen=""
  start scen "$dir/logs/scenario.log" python3 "$TOOLS_DIR/scenario_player.py" "$TIMELINE" --events "$dir/events.csv" --label "$label" "${sink_args[@]}"
  if [[ -t 0 ]]; then
    read -r -p "    Tekan Enter kalau kombinasi ini SUDAH SELESAI (berhenti rekam sekarang) ..." _ || true
  else
    say "    tidak ada terminal interaktif: menunggu scenario_player selesai sendiri sesuai durasi timeline"
    wait "$scen" 2>/dev/null || true
  fi
  stop "$scen" scenario_player
  sleep 2
  stop "$rec" rec; stop "$res" res
  if [[ -n "$eye" ]]; then stop "$eye" eye; fi
  stop "$gaze" gaze
  if [[ -n "$doa" ]]; then stop "$doa" doa; fi
  ALL=()

  python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 \
    || say "    WARNING: CSV conversion failed (see logs/bag_to_csv.log)"
  grep -E "gaze_metrics frames|ToT|mean FPS" "$dir/logs/bag_to_csv.log" | sed 's/^/   /' || true
  python3 "$TOOLS_DIR/explain_run.py" "$dir" > "$dir/logs/explain.log" 2>&1 \
    && say "    narasi keputusan: $dir/explain.md" \
    || say "    WARNING: explain_run gagal (see logs/explain.log)"
  local fails
  fails=$(cat "$dir/logs/gaze.log" "$dir/logs/doa.log" 2>/dev/null | grep -c "berhenti\|NOL semua" || true)
  if [[ "$fails" -gt 0 ]]; then say "    WARNING: $fails stalled/zero-stream lines in logs/: check this run"; fi
  DONE+=("$run")
  if [[ -t 0 ]]; then
    read -r -p "    Data kombinasi ini sudah diproses. Tekan Enter kalau siap MULAI kombinasi berikutnya ..." _ || true
  else
    say "    tidak ada terminal interaktif, cooling down ${COOLDOWN}s otomatis"
    sleep "$COOLDOWN"
  fi
}

read -r -a CLIST <<< "$CONDS"
N=${#CLIST[@]}
for t in $(seq 1 "$TRIALS"); do
  for k in $(seq 0 $(( N - 1 ))); do
    run_one "${CLIST[$(( (k + t - 1) % N ))]}" "$t" || true
  done
done

say "All runs finished, stopping base nodes ..."
shutdown_all
trap - INT TERM HUP
say "Done. ${#DONE[@]} run(s):"
for r in "${DONE[@]:-}"; do [[ -n "$r" ]] && echo "   $RUNS_DIR/$r"; done
say "Next: cd $REPO_DIR && git add data/ && git commit -m 'Data $SCEN' && git push"
if [[ -t 0 ]]; then read -r -p "Tekan Enter untuk menutup." _ || true; fi
