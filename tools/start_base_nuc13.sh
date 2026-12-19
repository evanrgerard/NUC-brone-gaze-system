#!/usr/bin/env bash
# Nyalakan base system NUC13 SEKALI (op3_manager, filter_tilt.py, state_machine,
# usb_cam) lalu BIARKAN berjalan di background, supaya run_partA_auto_nuc13.sh
# bisa dipakai berkali-kali (SA1, SA5, SA6, SA7, S1) tanpa restart op3_manager
# tiap kali -- op3_manager sendiri makan waktu puluhan detik untuk boot.
#
#   start_base_nuc13.sh [--berdiri]
#     --berdiri   kirim "init" (robot BERDIRI, action page 5). Default: TIDAK
#                 (servo diam, aman) -- run_partA_auto_nuc13.sh/gaze node tetap
#                 bisa jalan tanpa ini, karena gaze mengaktifkan head module
#                 sendiri begitu ada joint state valid.
#
# PID base nodes disimpan di data/auto_logs/base_nuc13.pid supaya
# stop_base_nuc13.sh tahu apa yang harus dimatikan. Log tiap node di
# data/auto_logs/base_nuc13_nodes/.
#
# Setelah ini jalan ("base system NUC13 siap"), jalankan test Part A sebanyak
# yang kamu mau, lalu `stop_base_nuc13.sh` di akhir sesi.
set -euo pipefail

DO_INIT=0
for a in "$@"; do [[ "$a" == --berdiri ]] && DO_INIT=1; done

HOME_DIR="${HOME_DIR:-$HOME}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
BOS_WS="$HOME_DIR/brone/01_bos/bos_ws"
OP3_WS="$HOME_DIR/brone/02_motion_kinematics/op3_ws"
OP3_CFG="$OP3_WS/install/op3_manager/share/op3_manager/config"
ROBOT_FILE="$HOME_DIR/OP3_pan.robot"
FILTER_TILT_PY="$HOME_DIR/filter_tilt.py"
ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI,ROS_TYPE_DESCRIPTION_ENABLED"

BASE_LOGS="$REPO_DIR/data/auto_logs/base_nuc13_nodes"
PIDFILE="$REPO_DIR/data/auto_logs/base_nuc13.pid"
mkdir -p "$BASE_LOGS"

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { say "STOP: $*"; exit 1; }

if [[ -f "$PIDFILE" ]]; then die "base system sudah jalan (lihat $PIDFILE). Pakai stop_base_nuc13.sh dulu kalau mau restart."; fi
for p in op3_manager filter_tilt.py state_machine_node usb_cam_node_exe; do
  if pgrep -f "$p" >/dev/null; then die "'$p' sudah jalan di luar script ini. Matikan dulu (atau hapus $PIDFILE kalau nyangkut)."; fi
done
if [[ ! -f "$ROBOT_FILE" ]]; then die "robot file tidak ada: $ROBOT_FILE"; fi
if [[ ! -f "$FILTER_TILT_PY" ]]; then die "filter_tilt.py tidak ada: $FILTER_TILT_PY"; fi

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
set +u
source /opt/ros/jazzy/setup.bash
source "$BOS_WS/install/setup.bash"
source "$OP3_WS/install/setup.bash"
set -u

say "sudo password (sekali, untuk op3_manager):"
sudo -v || die "sudo failed"
( while true; do sudo -n -v 2>/dev/null; sleep 50; done ) &
SUDO_KEEP=$!

RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
start() { local var="$1" log="$2"; shift 2; setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 & printf -v "$var" '%s' "$!"; }
wait_topic() { local end=$(( SECONDS + $2 )); while (( SECONDS < end )); do timeout 5 ros2 topic echo --once --no-arr "$1" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
wait_log() { local i; for i in $(seq 1 $(( $3 * 2 ))); do grep -q -- "$2" "$1" 2>/dev/null && return 0; sleep 0.5; done; return 1; }

say "Starting op3_manager (OP3_pan.robot) ..."
sudo -n --preserve-env=$ROOT_ENV python3 -c "$RESET_INT" bash -c \
  "source /opt/ros/jazzy/setup.bash; source $OP3_WS/install/setup.bash; exec ros2 run op3_manager op3_manager --ros-args \
    -p angle_unit:=30.0 -p device_name:=/dev/ttyUSB0 \
    -p robot_file_path:=$ROBOT_FILE \
    -p init_file_path:=$OP3_CFG/dxl_init_OP3.yaml \
    -p offset_file_path:=$OP3_CFG/offset.yaml" \
  > "$BASE_LOGS/op3.log" 2>&1 &
OP3=$!
wait_topic /robotis/present_joint_states 90 || die "op3_manager: no joint states (see $BASE_LOGS/op3.log)"
say "  op3_manager up (pid $OP3)"

say "Starting filter_tilt.py ..."
start FILTER "$BASE_LOGS/filter_tilt.log" python3 "$FILTER_TILT_PY"
wait_topic /pan_saja/present_joint_states 30 || die "filter_tilt: no /pan_saja/present_joint_states (see $BASE_LOGS/filter_tilt.log)"
say "  filter_tilt up (pid $FILTER)"

say "Starting state_machine_node ..."
start STATE "$BASE_LOGS/state.log" ros2 run brone_core state_machine_node.py
wait_log "$BASE_LOGS/state.log" "Sistem siap" 90 || die "state machine did not boot (see $BASE_LOGS/state.log)"
say "  state machine ready (pid $STATE)"

if [[ "$DO_INIT" == 1 ]]; then
  say "Sending init: ROBOT BERDIRI SEKARANG, jauhkan tangan ..."
  for attempt in 1 2; do
    timeout 15 ros2 topic pub --once -w 1 /brone/command std_msgs/msg/String "{data: init}" >> "$BASE_LOGS/init_pub.log" 2>&1 || true
    if wait_log "$BASE_LOGS/state.log" "Robot sedang berdiri" 10; then break; fi
    if [[ "$attempt" == 2 ]]; then say "  WARNING: init tidak direspon, lanjut tanpa berdiri"; fi
  done
  wait_log "$BASE_LOGS/state.log" "Gerakan selesai" 30 && say "  robot standing" || say "  (belum ada movement_done, lanjut)"
else
  say "init TIDAK dikirim: robot tetap duduk (pakai --berdiri untuk berdiri)."
fi

say "Starting camera ..."
start CAM "$BASE_LOGS/cam.log" ros2 run usb_cam usb_cam_node_exe
wait_topic /image_raw 30 || die "no /image_raw (see $BASE_LOGS/cam.log)"
say "  camera up (pid $CAM)"

{
  echo "OP3=$OP3"
  echo "FILTER=$FILTER"
  echo "STATE=$STATE"
  echo "CAM=$CAM"
  echo "SUDO_KEEP=$SUDO_KEEP"
} > "$PIDFILE"

say "Base system NUC13 siap. PID disimpan di $PIDFILE."
say "Jalankan test Part A sekarang, mis.:"
say "  ./tools/run_partA_auto_nuc13.sh SA1 V 600"
say "Selesai semua test? jalankan: ./tools/stop_base_nuc13.sh"
