#!/usr/bin/env bash
# DEFAULT TANPA BERDIRI (3 Des 2026): "init" TIDAK dikirim kecuali --berdiri diberikan.
#   Tanpa init op3_manager tidak menggerakkan servo: kepala diam, robot tetap duduk.
# ONE command to run BRONE as one system: talk (brone-talk.service) + gaze.
# This is the USE mode (demo / daily run). For evaluation runs use
# brone_session.sh or brone_auto.sh; they record rosbags, this does not.
#
#   brone_talkgaze.sh [--mode fusion|fusion_search|off] [--beam doa|target]
#                     [--eyes | --eyes-pan] [--context] [--no-init] [--check]
#   e.g. brone_talkgaze.sh                       talk hears XVF3800 ch0, gaze AV-NS
#        brone_talkgaze.sh --eyes --context      + pupils on the GUI + robot/gaze/context
#        brone_talkgaze.sh --beam target         talk hears the person being looked at
#        brone_talkgaze.sh --check               pre-flight only, starts nothing
#
#   --mode     gaze audio_mode (default fusion = AV-NS: audio helps pick the
#              speaker but the head does not turn to off-camera sound)
#   --beam     run beam_to_pipewire_node; gcc_phat steers the beam at the DoA
#              or at the gaze target, and brone-talk reads brone-mic-beam
#   --eyes     gaze_mqtt_bridge_node: target x -> MQTT robot/gaze (face GUI)
#   --eyes-pan same, x from the measured head_pan servo angle
#   --context  also publish robot/gaze/context (docs/GAZE_CONTEXT_CONTRACT.md)
#              and write the same JSON to $CONTEXT_FILE (local file, default
#              /run/user/<uid>/brone/gaze_context.json); starts the eye bridge too
#   --no-init  do not send "init" (robot already standing)
#
# brone-talk-nuc's CODE IS NOT TOUCHED. The script only:
#   * starts/stops the talk unit through the state machine (`talkgaze`/`stop`)
#   * MIC GUARD: installs the 20-talkgaze-beam.conf drop-in only while the beam
#     node runs (--beam), and removes it again on exit. Without --beam a
#     leftover copy is removed first, so talk never reads a silent
#     brone-mic-beam. Talk is stopped before the change so the new mic applies.
#
# Start order (each one waits until the previous is up):
#   op3_manager -> state_machine -> init -> camera -> [mic -> gcc_phat] -> [beam]
#   -> talk_bridge -> gaze (talk_sync) -> [eye bridge] -> `talkgaze` -> talk ready
# Then it watches the system and prints a line on every problem
# ([TALK-SYNC GAGAL], node died, MQTT lost, talk error).
# Ctrl+C = `stop` (talk off), stop all nodes, remove the beam drop-in.
# THE ROBOT MOVES: make sure it stands safely and nobody is within reach.
set -euo pipefail

MODE=fusion
BEAM=""
EYES=0
CONTEXT=0
CONTEXT_FILE="${CONTEXT_FILE:-/run/user/$(id -u)/brone/gaze_context.json}"
DO_INIT=0   # default: robot TIDAK berdiri. Hanya --berdiri yang mengirim init.
CHECK_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)     MODE="${2:?}"; shift 2
                [[ "$MODE" =~ ^(fusion|fusion_search|off)$ ]] || { echo "--mode: fusion, fusion_search or off" >&2; exit 2; } ;;
    --beam)     BEAM="${2:?--beam needs doa or target}"; shift 2
                [[ "$BEAM" == doa || "$BEAM" == target ]] || { echo "--beam must be doa or target" >&2; exit 2; } ;;
    --eyes)     EYES=1; shift ;;
    --eyes-pan) EYES=pan; shift ;;
    --context)  CONTEXT=1; shift ;;
    --no-init)  DO_INIT=0; shift ;;
    --berdiri)  DO_INIT=1; shift ;;   # opt-in eksplisit: robot BERDIRI (action page 5)
    --check)    CHECK_ONLY=1; shift ;;
    -h|--help)  sed -n '2,40p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
AUDIO=1; [[ "$MODE" == off ]] && AUDIO=0
if [[ -n "$BEAM" && "$AUDIO" != 1 ]]; then echo "--beam needs the mic pipeline (not --mode off)" >&2; exit 2; fi

HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
BRIDGE_DIR="$REPO_DIR/active/brone_gaze/scripts"
NUC_CONF="$REPO_DIR/docs/nuc_config"
PARAMS="$HOME_DIR/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
GAZE_PY="$HOME_DIR/brone/03_gaze/gaze_ws/src/brone_gaze/scripts/brone_gaze_node.py"
TALK_SERVICE="${BRONE_TALK_SERVICE:-brone-talk.service}"
DROPIN_DIR="$HOME_DIR/.config/systemd/user/$TALK_SERVICE.d"
BEAM_DROPIN="$DROPIN_DIR/20-talkgaze-beam.conf"
BROKER="${BRONE_MQTT_BROKER:-192.168.100.2}"
ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI"

mkdir -p "$REPO_DIR/data/auto_logs"
STAMP="$(date +%Y%m%d_%H%M%S)"
LOG="$REPO_DIR/data/auto_logs/${STAMP}_talkgaze.log"
LOGS="$REPO_DIR/data/auto_logs/${STAMP}_talkgaze_nodes"
exec > >(tee -a "$LOG") 2>&1

say()  { echo "[$(date +%H:%M:%S)] $*"; }
warn() { echo "[$(date +%H:%M:%S)] !! $*"; }
die()  {
  say "STOP: $*"
  if [[ -t 0 ]]; then read -r -p "Tekan Enter untuk menutup." _ || true; fi
  exit 1
}

# ---------------------------------------------------------------- pre-flight
# Read-only. Problems that make the run pointless stop here; the rest warn.
say "talkgaze: mode=$MODE beam=${BEAM:-off} eyes=$EYES context=$CONTEXT, log: $LOG"
FAIL=0
bad()  { warn "$*"; FAIL=1; }

if ! systemctl --user cat "$TALK_SERVICE" > /dev/null 2>&1; then
  bad "unit $TALK_SERVICE tidak ada (set BRONE_TALK_SERVICE kalau namanya lain)"
else
  say "  talk unit: $TALK_SERVICE ($(systemctl --user is-active "$TALK_SERVICE" 2>/dev/null || true))"
  TALK_ENV=$(systemctl --user show "$TALK_SERVICE" -p Environment | tr ' ' '\n' | grep -E 'BRONE_(AUDIO_INPUT|INPUT_)' || true)
  echo "$TALK_ENV" | sed 's/^/      /'
  if [[ ! -f "$DROPIN_DIR/10-talkgaze-mic.conf" ]]; then
    warn "10-talkgaze-mic.conf belum dipasang: talk memakai mic bawaan unit-nya (lihat Fase 0/1 di docs/TALK_GAZE_INTEGRATION.md)"
  fi
fi
python3 -c "import paho.mqtt" 2>/dev/null || bad "python3 sistem tidak punya paho-mqtt (bridge butuh): pip install paho-mqtt"
if python3 -c "import socket,sys; socket.create_connection(('$BROKER',1883),2).close()" 2>/dev/null; then
  say "  MQTT broker $BROKER:1883 terjangkau"
else
  bad "MQTT broker $BROKER:1883 tidak terjangkau (Jetson mati / mosquitto?): gating echo tidak akan bekerja"
fi
SINK=$(pactl get-default-sink 2>/dev/null || echo '?')
say "  default sink: $SINK"
[[ "$SINK" == brone-beam-sink ]] && bad "default sink = brone-beam-sink: TTS talk akan masuk ke sink virtual. pactl set-default-sink <speaker CS202>"
if [[ -f "$GAZE_PY" ]]; then
  grep -q "talk_sync" "$GAZE_PY" || bad "$GAZE_PY belum versi talk (tidak ada talk_sync): deploy brone_core dulu"
else
  bad "$GAZE_PY tidak ada"
fi
if [[ "$AUDIO" == 1 ]]; then
  rms=$(PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "import sounddevice as sd, numpy as np; d=sd.rec(16000,16000,4,device='pipewire'); sd.wait(); print(float(np.sqrt((d**2).mean())))" 2>/dev/null || echo 0)
  say "  mic RMS (brone-mic-raw4): $rms"
  python3 -c "import sys; sys.exit(0 if float('$rms') > 1e-5 else 1)" || bad "mic hening (RMS 0): cek USB XVF3800 / PipeWire"
fi
if [[ -n "$BEAM" ]]; then
  pactl list sinks short 2>/dev/null | grep -q brone-beam-sink || bad "brone-beam-sink tidak ada: pasang docs/nuc_config/20-brone-mic-beam.conf (Fase 2)"
  pactl list sources short 2>/dev/null | grep -q brone-mic-beam || bad "brone-mic-beam tidak ada (Fase 2)"
  command -v pacat > /dev/null || bad "pacat tidak ada: sudo apt install pulseaudio-utils"
fi
for p in op3_manager usb_cam_node_exe real_mic_array_node brone_gaze_node gcc_phat_node state_machine_node talk_bridge_node gaze_mqtt_bridge_node beam_to_pipewire_node; do
  if pgrep -f "$p" > /dev/null; then bad "'$p' sudah jalan (tmux kill-session -t brone ?)"; fi
done

if [[ "$FAIL" == 1 ]]; then die "pre-flight gagal (lihat !! di atas)"; fi
say "Pre-flight OK."
if [[ "$CHECK_ONLY" == 1 ]]; then exit 0; fi

# ---------------------------------------------------------------- mic guard
# Talk reads its mic only at start, so stop it before changing the drop-in.
BEAM_DROPIN_OURS=0
set_talk_mic() {
  if [[ -n "$BEAM" ]]; then
    mkdir -p "$DROPIN_DIR"
    if ! cmp -s "$NUC_CONF/brone-talk.service.d/20-talkgaze-beam.conf" "$BEAM_DROPIN"; then
      cp "$NUC_CONF/brone-talk.service.d/20-talkgaze-beam.conf" "$BEAM_DROPIN"
      BEAM_DROPIN_OURS=1
    fi
    say "  talk mic -> brone-mic-beam (drop-in 20 dipasang selama sesi ini)"
  elif [[ -f "$BEAM_DROPIN" ]]; then
    rm -f "$BEAM_DROPIN"
    say "  drop-in 20 sisa sesi lama dilepas: talk kembali ke mic ch0"
  fi
  systemctl --user daemon-reload
}
restore_talk_mic() {
  if [[ -n "$BEAM" && -f "$BEAM_DROPIN" ]]; then
    # the beam node is gone: never leave talk on a silent brone-mic-beam
    rm -f "$BEAM_DROPIN"; systemctl --user daemon-reload
    say "  drop-in 20 dilepas: talk berikutnya memakai mic ch0"
  fi
}
if systemctl --user is-active -q "$TALK_SERVICE"; then
  say "Menghentikan $TALK_SERVICE dulu (mic-nya baru berlaku saat start) ..."
  systemctl --user stop "$TALK_SERVICE" || true
fi
set_talk_mic

# ---------------------------------------------------------------- processes
say "sudo password (sekali, untuk op3_manager):"
sudo -v || { restore_talk_mic; die "sudo gagal"; }
( while true; do sudo -n -v 2>/dev/null; sleep 50; done ) &
SUDO_KEEP=$!

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
set +u
source /opt/ros/jazzy/setup.bash
source "$HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash"
source "$HOME_DIR/brone/03_gaze/gaze_ws/install/local_setup.bash"
source "$HOME_DIR/brone/01_bos/bos_ws/install/local_setup.bash"
set -u
mkdir -p "$LOGS"

# same process handling as brone_auto.sh: own process group, SIGINT restored
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
declare -A PIDS=()
ORDER=()
start() {  # name command...
  local name="$1"; shift
  setsid python3 -c "$RESET_INT" "$@" > "$LOGS/$name.log" 2>&1 &
  PIDS[$name]=$!
  ORDER+=("$name")
}
stop_pid() {  # pid name
  local pid="$1" i
  kill -INT -- "-$pid" 2>/dev/null || kill -INT "$pid" 2>/dev/null || true
  for i in $(seq 1 30); do
    kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null || true; return 0; }
    sleep 0.5
  done
  say "  $2 tidak berhenti dengan SIGINT, di-kill"
  kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
wait_log() {  # name pattern timeout
  local i
  for i in $(seq 1 $(( $3 * 2 ))); do
    grep -q -- "$2" "$LOGS/$1.log" 2>/dev/null && return 0
    kill -0 "${PIDS[$1]}" 2>/dev/null || return 1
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
send_cmd() { timeout 15 ros2 topic pub --once -w 1 /brone/command std_msgs/msg/String "{data: $1}" >> "$LOGS/cmd.log" 2>&1 || true; }

OP3=""
SHUTTING=0
shutdown_all() {
  (( SHUTTING )) && return; SHUTTING=1
  set +e
  if [[ -n "${PIDS[state]:-}" ]] && kill -0 "${PIDS[state]}" 2>/dev/null; then
    say "stop: talk dimatikan lewat state machine ..."
    send_cmd stop; sleep 2
  fi
  systemctl --user stop "$TALK_SERVICE" 2>/dev/null
  local i
  for (( i=${#ORDER[@]}-1; i>=0; i-- )); do stop_pid "${PIDS[${ORDER[$i]}]}" "${ORDER[$i]}"; done
  if [[ -n "$OP3" ]]; then
    kill -INT "$OP3" 2>/dev/null
    for _ in $(seq 1 30); do kill -0 "$OP3" 2>/dev/null || break; sleep 0.5; done
    if pgrep -f op3_manager > /dev/null; then
      sudo -n pkill -INT -f op3_manager 2>/dev/null; sleep 3
      sudo -n pkill -KILL -f op3_manager 2>/dev/null
    fi
    wait "$OP3" 2>/dev/null
  fi
  restore_talk_mic
  kill "$SUDO_KEEP" 2>/dev/null
  say "Semua berhenti. Log node: $LOGS"
}
fail() { shutdown_all; die "$*"; }
trap 'trap "" PIPE; say "Dihentikan: mematikan semuanya ..."; shutdown_all; exit 130' INT TERM HUP

say "op3_manager ..."
sudo -n --preserve-env=$ROOT_ENV python3 -c "$RESET_INT" bash -c \
  "source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash; exec ros2 launch op3_manager op3_manager.launch.py" \
  > "$LOGS/op3.log" 2>&1 &
OP3=$!
wait_topic /robotis/present_joint_states 90 || fail "op3_manager: tidak ada joint states (lihat $LOGS/op3.log)"

say "state_machine_node ..."
start state ros2 run brone_core state_machine_node.py
wait_log state "Sistem siap" 90 || fail "state machine tidak boot (lihat $LOGS/state.log)"

if [[ "$DO_INIT" == 1 ]]; then
  say "init: ROBOT BERDIRI SEKARANG, jauhkan tangan ..."
  for attempt in 1 2; do
    send_cmd init
    if wait_log state "Robot sedang berdiri" 10; then break; fi
    [[ "$attempt" == 2 ]] && fail "state machine tidak menerima init"
  done
  wait_log state "Gerakan selesai" 30 || say "  (tidak ada movement_done dalam 30 s, lanjut)"
  sleep 2
fi

say "kamera ..."
start cam ros2 run usb_cam usb_cam_node_exe
wait_topic /image_raw 30 || fail "tidak ada /image_raw (lihat $LOGS/cam.log)"

if [[ "$AUDIO" == 1 ]]; then
  say "mic + gcc_phat ..."
  start mic ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
  wait_topic /audio/mic_array_raw 45 || fail "mic: tidak ada /audio/mic_array_raw"
  DOA_ARGS=(--ros-args --params-file "$PARAMS")
  [[ -n "$BEAM" ]] && DOA_ARGS+=(-p publish_beamformed_audio:=true -p "steer_source:=$BEAM")
  start doa ros2 run audio_gaze gcc_phat_node "${DOA_ARGS[@]}"
  wait_topic /audio/cue 30 || fail "gcc_phat: tidak ada /audio/cue"
fi
if [[ -n "$BEAM" ]]; then
  say "beam -> PipeWire ..."
  start beam ros2 run audio_gaze beam_to_pipewire_node --ros-args --params-file "$PARAMS"
  wait_topic /audio/talk_input_source 30 || fail "beam_to_pipewire_node tidak jalan (lihat $LOGS/beam.log)"
fi

say "talk_bridge ..."
start tb python3 "$BRIDGE_DIR/talk_bridge_node.py"
wait_log tb "MQTT terhubung" 20 || warn "talk_bridge belum terhubung ke MQTT: gating echo MATI sampai terhubung"

say "gaze node (talk_sync) ..."
GAZE_ARGS=(--ros-args -p "audio_mode:='$MODE'" -p talk_sync:=true)
[[ "$AUDIO" == 1 ]] && GAZE_ARGS+=(-p mic_mount:=body)
start gaze ros2 run brone_core brone_gaze_node.py "${GAZE_ARGS[@]}"
wait_log gaze "SUKSES: Head Module" 120 || fail "gaze node tidak mengambil kepala (lihat $LOGS/gaze.log)"

if [[ "$EYES" != 0 || "$CONTEXT" == 1 ]]; then
  EYE_ARGS=(--ros-args)
  [[ "$EYES" == pan ]] && EYE_ARGS+=(-p x_source:=pan)
  [[ "$CONTEXT" == 1 ]] && EYE_ARGS+=(-p publish_context:=true -p "context_file:=$CONTEXT_FILE")
  say "gaze -> MQTT (robot/gaze$([[ "$CONTEXT" == 1 ]] && echo ', robot/gaze/context')) ..."
  start eye python3 "$BRIDGE_DIR/gaze_mqtt_bridge_node.py" "${EYE_ARGS[@]}"
fi

say "talkgaze: talk dinyalakan ..."
send_cmd talkgaze
if wait_log state "Engine SIAP" 90; then
  say "TALK SIAP. Ucapkan wake word untuk mulai bicara."
else
  warn "talk belum siap dalam 90 s: journalctl --user -u $TALK_SERVICE -n 50"
fi

# ---------------------------------------------------------------- watch
say "Sistem berjalan. Ctrl+C untuk berhenti. Masalah akan muncul sebagai '!!'."
declare -A SEEN=()
next_status=$(( SECONDS + 60 ))
while true; do
  for n in "${ORDER[@]}"; do
    if [[ -z "${SEEN[dead_$n]:-}" ]] && ! kill -0 "${PIDS[$n]}" 2>/dev/null; then
      warn "node '$n' berhenti. Terakhir:"; tail -n 5 "$LOGS/$n.log" | sed 's/^/      | /'
      SEEN[dead_$n]=1
    fi
  done
  if [[ -n "$OP3" && -z "${SEEN[dead_op3]:-}" ]] && ! kill -0 "$OP3" 2>/dev/null; then
    warn "op3_manager berhenti: kepala tidak bergerak lagi"; SEEN[dead_op3]=1
  fi
  # new problem lines since the last look (count-based, cheap)
  for pat in "gaze:GAGAL" "tb:MQTT terputus" "state:\[TALK\] Engine error" \
             "state:\[TALK\] TIDAK ADA AUDIO" "beam:-> fallback" "beam:gagal" "eye:MQTT disconnected"; do
    n="${pat%%:*}"; p="${pat#*:}"
    [[ -f "$LOGS/$n.log" ]] || continue
    c=$(grep -c -- "$p" "$LOGS/$n.log" 2>/dev/null || true)
    if (( c > ${SEEN[$pat]:-0} )); then
      warn "$n: $(grep -- "$p" "$LOGS/$n.log" | tail -n 1 | cut -c1-150)"
      SEEN[$pat]=$c
    fi
  done
  if (( SECONDS >= next_status )); then
    spk=$(grep -c "speaking=True" "$LOGS/tb.log" 2>/dev/null || true)
    say "status: talk $(systemctl --user is-active "$TALK_SERVICE" 2>/dev/null), robot bicara ${spk}x, gaze $(tail -n 1 "$LOGS/gaze.log" 2>/dev/null | cut -c1-80)"
    next_status=$(( SECONDS + 60 ))
  fi
  sleep 2
done
