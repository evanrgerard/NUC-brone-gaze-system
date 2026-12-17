#!/usr/bin/env bash
# Prepare a tmux session for one evaluation run on the NUC.
#
#   brone_session.sh <V|AV|AV-NS|A> <scenario> <trial> [--hyst DELTA HOLD_SEC] [--dwell SEC] [--sweep DEG]
#                    [--audio-conf C] [--talk] [--beam doa|target] [--eyes | --eyes-pan] [--context] [--rekam-av] [--gui]
#   e.g. brone_session.sh AV S2 1
#        brone_session.sh AV-NS S1 1 --talk                (talkgaze, talk pakai ch0)
#        brone_session.sh AV-NS S1 1 --talk --beam target  (talk dengar beam ke target)
#
# --dwell SEC  AV only: audio search locks the sound direction, turns there,
#         then waits SEC s for a person (audio_search_dwell_sec). Found ->
#         normal tracking; time up -> listens again. Run name gets +D.
# --sweep DEG  AV only: like --dwell but angle-based: after arriving the head
#         sweeps ±DEG degrees around the locked direction looking for a person.
#         Found -> normal tracking; sweep done -> listens again. Uses
#         audio_search_sweep_deg. Combined with --dwell, the head stops SEC
#         seconds at each sweep point (longer search). Run name gets +D.
# --audio-conf C  AV/AV-NS: the gaze node ignores /audio/cue frames whose
#         confidence < C (audio_min_confidence; gcc_phat_node re-sends the last
#         good direction for those). Use 0.3 = min_doa_confidence.
# --talk  mode talkgaze (docs/TALK_GAZE_INTEGRATION.md): adds `tb`
#         (talk_bridge_node) and `cli` windows, runs the gaze node with
#         talk_sync:=true, records /brone/talk/*. In `cli`, type `talkgaze`.
# --beam  also runs beam_to_pipewire_node (`beam` window) and steers the
#         beam at the DoA or the gaze target. brone-talk only HEARS the beam if
#         the 20-talkgaze-beam.conf drop-in is installed (the check window
#         prints which PipeWire node the talk unit reads).
# --eyes  adds `eye` (gaze_mqtt_bridge_node): the gaze target's x (-1..1)
#         goes to the face GUI as MQTT robot/gaze {"type": "gaze", "x": ...}.
# --eyes-pan  same, but x comes from the measured head_pan servo angle
#         (x = -pan / 1.4) instead of the target's position in the image.
# --context  the eye bridge also publishes MQTT robot/gaze/context (who is in
#         front of the robot; docs/GAZE_CONTEXT_CONTRACT.md) and writes the
#         same JSON to $CONTEXT_FILE (default /run/user/<uid>/brone/
#         gaze_context.json). Adds `eye` if --eyes was not given.
# --rekam-av  adds `av` (tools/av_recorder.py -> video_gaze.mp4, the gaze overlay in
#         real time) and `wav` (parecord of brone-mic-xvf -> audio_mic.wav, 16 kHz
#         mono) to the run folder, and in AV/AV-NS records /audio/mic_array_raw in
#         the bag. Start both right after `gaze`, stop them with Ctrl+C with `rec`.
#         Costs CPU: not for SA1/SA7 resource runs.
# --gui   adds `gui`: starts the face GUI (Tauri app brone_face_ascar) on the
#         machine that drives the face screen, over SSH from the NUC:
#           ssh -t $GUI_HOST 'cd $GUI_DIR && DISPLAY=$GUI_DISPLAY \
#             WEBKIT_DISABLE_DMABUF_RENDERER=1 GDK_BACKEND=x11 ./src-tauri/target/release/brone-gui'
#         Defaults: GUI_HOST=brone@192.168.100.2 (Jetson), GUI_DIR=brone_face_ascar
#         (relative to that user's home), GUI_DISPLAY=auto: the X display of the
#         user logged in on that screen, read from `who` there (:0 or :1 depending
#         on how the login happened; :0 if nobody is found); set GUI_DISPLAY=:N to
#         force one. GUI_HOST=local runs it on
#         this machine instead. Ctrl+C in `gui` closes the GUI. Needs someone logged
#         in on that screen, and an SSH key NUC -> GUI_HOST (ssh-copy-id) or it asks
#         for the password in the window. Moves no servo.
#         --gui implies --eyes (the pupils need robot/gaze); add --eyes-pan to
#         take x from the servo angle instead.
#
# It only CREATES the windows and TYPES each command without pressing Enter,
# so nothing starts (and no servo moves) until you press Enter in a window.
# The `check` window runs the read-only audio pre-flight automatically.
# Start order (wait for the signal in each window before the next one):
#   op3 -> state -> [gui] -> cam -> [mic -> doa  (AV / AV-NS only)] -> [beam] -> [tb] -> gaze
#       -> [eye] -> res -> rec -> trig -> [cli: talkgaze]
#   A (audio-only): op3 -> state -> mic -> doa -> gaze (manual_audio_only_pan.py)
#       -> res -> rec
#   after the run: Ctrl+C rec + res, then Enter in `post`
# Everything for one run lands in ONE folder inside this repo:
#   data/runs/<RUN>/info.txt                 condition, node args, repo commit, gaze-node md5
#   data/runs/<RUN>/real_audio_params.yaml   snapshot of the audio params used
#   data/runs/<RUN>/events.csv               `trig` + what you type in `mark` (epoch time)
#   data/runs/<RUN>/resources.csv            `res`: CPU/RAM per node (Ctrl+C it with rec)
#   data/runs/<RUN>/bag/                     `rec`: rosbag (the .mcap is git-ignored)
#   data/runs/<RUN>/csv/                     `post` (Enter after stopping rec): bag_to_csv.py,
#                                            incl. csv/decisions.jsonl (decision trace per tick)
#   data/runs/<RUN>/explain.md               `post`: narasi keputusan (tools/explain_run.py)
# Override the location with RUNS_DIR=/some/dir.
#
# Re-running it with a session already open does nothing; kill it first with
#   tmux kill-session -t brone
set -euo pipefail

COND="${1:?usage: $0 <V|AV|AV-NS|A> <scenario> <trial> [--hyst DELTA HOLD_SEC] [--dwell SEC] [--talk] [--beam doa|target] [--eyes | --eyes-pan] [--context] [--rekam-av] [--gui]}"
SCEN="${2:?scenario, e.g. S2}"
TRIAL="${3:?trial number}"
shift 3
HYST=""
DWELL=""
SWEEP=""
ACONF=""
TALK=0
BEAM=""
EYES=0
CONTEXT=0
REKAM_AV=0
GUI=0
GUI_HOST="${GUI_HOST:-brone@192.168.100.2}"
GUI_DIR="${GUI_DIR:-brone_face_ascar}"
GUI_DISPLAY="${GUI_DISPLAY:-auto}"
CONTEXT_FILE="${CONTEXT_FILE:-/run/user/$(id -u)/brone/gaze_context.json}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --hyst) HYST=" -p hysteresis_enabled:=true -p hysteresis_delta:=${2:?delta} -p hysteresis_hold_sec:=${3:?hold_sec}"; shift 3 ;;
    --dwell) DWELL="${2:?--dwell needs SEC}"; shift 2
             [[ "$DWELL" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "--dwell must be a number >= 0" >&2; exit 2; } ;;
    --sweep) SWEEP="${2:?--sweep needs DEG}"; shift 2
             [[ "$SWEEP" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "--sweep must be a number >= 0" >&2; exit 2; } ;;
    --audio-conf) ACONF="${2:?--audio-conf needs C}"; shift 2
             [[ "$ACONF" =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "--audio-conf must be a number >= 0" >&2; exit 2; } ;;
    --talk) TALK=1; shift ;;
    --eyes) EYES=1; shift ;;
    --eyes-pan) EYES=pan; shift ;;
    --context) CONTEXT=1; shift ;;
    --rekam-av) REKAM_AV=1; shift ;;
    --gui) GUI=1; shift ;;
    --beam) BEAM="${2:?--beam needs doa or target}"; shift 2
            [[ "$BEAM" == doa || "$BEAM" == target ]] || { echo "--beam must be doa or target" >&2; exit 2; } ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
# the GUI's pupils follow robot/gaze, so --gui brings the eye bridge along
[[ "$GUI" == 1 && "$EYES" == 0 ]] && EYES=1

SESSION="${SESSION:-brone}"
HOME_DIR="${HOME_DIR:-$HOME}"
GAZE_PY="$HOME_DIR/brone/03_gaze/gaze_ws/src/brone_gaze/scripts/brone_gaze_node.py"
PARAMS="$HOME_DIR/brone/03_gaze/gaze_ws/src/audio_gaze/config/real_audio_params.yaml"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
RUNS_DIR="${RUNS_DIR:-$REPO_DIR/data/runs}"
# The bridge nodes run straight from this repo (python3 <path>), so nothing
# has to be copied into or rebuilt in ~/brone_main_ws.
BRIDGE_DIR="$(cd "$TOOLS_DIR/../active/brone_gaze/scripts" && pwd)"

case "$COND" in
  V)     MODE="off";           AUDIO=0; AUDIO_ONLY=0 ;;
  AV)    MODE="fusion_search"; AUDIO=1; AUDIO_ONLY=0 ;;
  AV-NS) MODE="fusion";        AUDIO=1; AUDIO_ONLY=0 ;;
  A)     MODE="audio_only";    AUDIO=1; AUDIO_ONLY=1 ;;
  *) echo "condition must be V, AV, AV-NS or A" >&2; exit 2 ;;
esac
HYTAG=""; [[ -n "$HYST" ]] && HYTAG="+H"
[[ -n "$DWELL" || -n "$SWEEP" ]] && HYTAG+="+D"
[[ "$TALK" == 1 ]] && HYTAG+="+T"
[[ -n "$BEAM" ]] && HYTAG+="+B${BEAM:0:1}"
RUN="$(date +%Y%m%d)_${COND}${HYTAG}_${SCEN}_t${TRIAL}"
RUN_DIR="$RUNS_DIR/$RUN"
TALK_SERVICE="${BRONE_TALK_SERVICE:-brone-talk.service}"

if [[ -n "$BEAM" && "$AUDIO" != 1 ]]; then
  echo "--beam needs the mic pipeline: use condition AV or AV-NS" >&2; exit 2
fi
if [[ "$TALK" == 1 && "$AUDIO" != 1 ]]; then
  echo "NOTE: --talk with V: no /audio/cue, so the echo gate has nothing to gate (talk still runs)." >&2
fi

if [[ -n "$HYST" ]] && ! grep -q "TargetSelector" "$GAZE_PY" 2>/dev/null; then
  echo "WARNING: $GAZE_PY has no TargetSelector -> hysteresis is NOT deployed on this machine." >&2
  echo "         The +H parameters would be rejected or ignored. Aborting." >&2
  exit 3
fi

if [[ -n "$DWELL" && "$MODE" != fusion_search ]]; then
  echo "--dwell only acts on audio search: use condition AV" >&2; exit 2
fi
if [[ -n "$SWEEP" && "$MODE" != fusion_search ]]; then
  echo "--sweep only acts on audio search: use condition AV" >&2; exit 2
fi
if [[ -n "$ACONF" ]] && ! grep -q "audio_min_confidence" "$GAZE_PY" 2>/dev/null; then
  echo "WARNING: $GAZE_PY has no audio_min_confidence -> --audio-conf is NOT deployed. Aborting." >&2
  exit 3
fi
if [[ ( -n "$DWELL" || -n "$SWEEP" ) ]] && ! grep -q "AudioSearch" "$GAZE_PY" 2>/dev/null; then
  echo "WARNING: $GAZE_PY has no AudioSearch -> --dwell/--sweep is NOT deployed on this machine. Aborting." >&2
  exit 3
fi

if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "tmux session '$SESSION' already exists: tmux attach -t $SESSION (or kill it first)" >&2
  exit 4
fi

SRC="source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash; source $HOME_DIR/brone/03_gaze/gaze_ws/install/local_setup.bash; source $HOME_DIR/brone/01_bos/bos_ws/install/local_setup.bash"
if [[ "$AUDIO_ONLY" == 1 ]]; then
  TOPICS="/robotis/present_joint_states /audio/cue /rosout"
else
  TOPICS="/experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout"
fi
[[ "$TALK" == 1 ]] && TOPICS+=" /brone/talk/speaking /brone/talk/active /brone/talk/state /gaze/target_bearing"
[[ -n "$BEAM" ]] && TOPICS+=" /audio/talk_input_source"
if [[ "$REKAM_AV" == 1 && "$AUDIO" == 1 ]]; then TOPICS+=" /audio/mic_array_raw"; fi
GAZE_ARGS="--ros-args -p \"audio_mode:='${MODE}'\""  # quoted: bare 'off' is parsed as bool False
[[ "$AUDIO" == 1 ]] && GAZE_ARGS+=" -p mic_mount:=body"
[[ "$TALK" == 1 ]] && GAZE_ARGS+=" -p talk_sync:=true"
GAZE_ARGS+="$HYST"
[[ -n "$DWELL" ]] && GAZE_ARGS+=" -p audio_search_dwell_sec:=$DWELL"
[[ -n "$SWEEP" ]] && GAZE_ARGS+=" -p audio_search_sweep_deg:=$SWEEP"
[[ -n "$ACONF" ]] && GAZE_ARGS+=" -p audio_min_confidence:=$ACONF"
DOA_ARGS="--ros-args --params-file $PARAMS"
[[ -n "$BEAM" ]] && DOA_ARGS+=" -p publish_beamformed_audio:=true -p steer_source:=$BEAM"

if [[ -e "$RUN_DIR/bag" ]]; then
  echo "$RUN_DIR/bag already exists (this run was recorded before)." >&2
  echo "Use another trial number, or move that folder away first." >&2
  exit 5
fi
mkdir -p "$RUN_DIR"
{
  echo "run: $RUN"
  echo "created: $(date -Iseconds)"
  echo "host: $(hostname)"
  echo "condition: $COND  audio_mode: $MODE  scenario: $SCEN  trial: $TRIAL"
  echo "options: hyst='${HYST:-none}' dwell='${DWELL:-off}' sweep='${SWEEP:-off}' audio_conf='${ACONF:-0}' talk=$TALK beam='${BEAM:-off}' eyes=$EYES context=$CONTEXT rekam_av=$REKAM_AV gui=$GUI"
  [[ "$GUI" == 1 ]] && echo "gui: $GUI_HOST:$GUI_DIR display=$GUI_DISPLAY"
  echo "gaze_args: $GAZE_ARGS"
  echo "doa_args: $DOA_ARGS"
  echo "topics: $TOPICS"
  echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')" \
       "($(git -C "$REPO_DIR" status --porcelain 2>/dev/null | wc -l) uncommitted files)"
  echo "gaze_node: $GAZE_PY md5=$( [[ -f "$GAZE_PY" ]] && md5sum < "$GAZE_PY" | cut -c1-32 || echo missing)"
} > "$RUN_DIR/info.txt"
[[ -f "$PARAMS" ]] && cp "$PARAMS" "$RUN_DIR/real_audio_params.yaml"
[[ -f "$RUN_DIR/events.csv" ]] || echo "epoch_sec,event" > "$RUN_DIR/events.csv"

# window helper: create window, run the source line (harmless), then TYPE the command
mk() {  # name  command  [autorun]
  local name="$1" cmd="$2" auto="${3:-0}"
  tmux new-window -t "$SESSION" -n "$name"
  tmux send-keys -t "$SESSION:$name" "$SRC" C-m
  if [[ "$auto" == 1 ]]; then tmux send-keys -t "$SESSION:$name" "$cmd" C-m
  else tmux send-keys -t "$SESSION:$name" "$cmd"; fi
}

tmux new-session -d -s "$SESSION" -n check
tmux send-keys -t "$SESSION:check" "$SRC" C-m
tmux send-keys -t "$SESSION:check" "echo RUN=$RUN; echo COND=$COND mode=$MODE hyst='${HYST:-none}' talk=$TALK beam='${BEAM:-off}'; pactl list sources short | cut -c1-110" C-m
if [[ "$TALK" == 1 ]]; then
  # Which PipeWire node will brone-talk read, and is the speaker still the default sink?
  tmux send-keys -t "$SESSION:check" "systemctl --user show $TALK_SERVICE -p Environment | tr ' ' '\\n' | grep -E 'BRONE_(AUDIO_INPUT|INPUT_)'; echo default-sink: \$(pactl get-default-sink)" C-m
fi
if [[ "$AUDIO" == 1 ]]; then
  tmux send-keys -t "$SESSION:check" "bash $TOOLS_DIR/fix_audio_profile.sh" C-m
  tmux send-keys -t "$SESSION:check" "PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c \"import sounddevice as sd, numpy as np; d=sd.rec(32000,16000,4,device='pipewire'); sd.wait(); print('rms per channel:', np.sqrt((d**2).mean(0)))\"" C-m
fi

# root window: sudo bash -c with explicit paths (HOME is not trusted under sudo).
# Source ONLY brone_main_ws, as in the manual T2: sourcing robotis_ws too made
# ros2 launch pick robotis_ws's unpatched op3_manager, which then crashed with
# "stack smashing detected". --preserve-env carries the DDS settings from
# ~/.bashrc (ROS_DOMAIN_ID=30, FastRTPS profile) into the root shell; a
# non-interactive `sudo bash -c` would otherwise drop them.
ROOT_ENV="ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,ROS_AUTOMATIC_DISCOVERY_RANGE,ROS_LOCALHOST_ONLY,CYCLONEDDS_URI"
tmux new-window -t "$SESSION" -n op3
tmux send-keys -t "$SESSION:op3" "sudo --preserve-env=$ROOT_ENV bash -c 'source /opt/ros/jazzy/setup.bash; source $HOME_DIR/brone/02_motion_kinematics/op3_ws/install/setup.bash; ros2 pkg prefix op3_manager; ros2 launch op3_manager op3_manager.launch.py'"

mk state "ros2 run brone_core state_machine_node.py"
if [[ "$GUI" == 1 ]]; then
  if [[ "$GUI_DISPLAY" == auto ]]; then
    # evaluated on the GUI machine (inside the ssh quotes): display of the logged-in user
    GUI_DISP='D=$(who | awk "\$2 ~ /^:[0-9]+\$/ {print \$2; exit}"); D=${D:-:0}; echo "[gui] DISPLAY=$D"; '
  else
    GUI_DISP="D=$GUI_DISPLAY; "
  fi
  GUI_RUN="${GUI_DISP}DISPLAY=\$D WEBKIT_DISABLE_DMABUF_RENDERER=1 GDK_BACKEND=x11 ./src-tauri/target/release/brone-gui"
  if [[ "$GUI_HOST" == local ]]; then
    [[ "$GUI_DIR" == /* ]] || GUI_DIR="$HOME/$GUI_DIR"
    mk gui "cd $GUI_DIR && $GUI_RUN"
  else
    # -t: Ctrl+C / closing the window hangs up the remote side, so the GUI closes too
    mk gui "ssh -t $GUI_HOST 'cd $GUI_DIR && $GUI_RUN'"
  fi
fi
if [[ "$AUDIO_ONLY" != 1 ]]; then
  mk cam  "ros2 run usb_cam usb_cam_node_exe"
fi
if [[ "$AUDIO" == 1 ]]; then
  mk mic "ros2 run audio_gaze real_mic_array_node --ros-args --params-file $PARAMS"
  mk doa "ros2 run audio_gaze gcc_phat_node $DOA_ARGS"
fi
[[ -n "$BEAM" ]] && mk beam "ros2 run audio_gaze beam_to_pipewire_node --ros-args --params-file $PARAMS"
[[ "$TALK" == 1 ]] && mk tb "python3 $BRIDGE_DIR/talk_bridge_node.py"
if [[ "$AUDIO_ONLY" == 1 ]]; then
  mk gaze "python3 $BRIDGE_DIR/../test/manual_audio_only_pan.py"
else
  mk gaze "ros2 run brone_core brone_gaze_node.py $GAZE_ARGS"
fi
EYE_ARGS=""
[[ "$EYES" == pan ]] && EYE_ARGS+=" -p x_source:=pan"
[[ "$CONTEXT" == 1 ]] && EYE_ARGS+=" -p publish_context:=true -p context_file:=$CONTEXT_FILE"
if [[ "$EYES" != 0 || "$CONTEXT" == 1 ]]; then
  mk eye "python3 $BRIDGE_DIR/gaze_mqtt_bridge_node.py${EYE_ARGS:+ --ros-args$EYE_ARGS}"
fi
if [[ "$REKAM_AV" == 1 ]]; then
  mk av  "python3 $TOOLS_DIR/av_recorder.py --out $RUN_DIR"
  mk wav "echo \"\$(date +%s.%N),audio_wav_start\" >> $RUN_DIR/events.csv; parecord --device=brone-mic-xvf --channels=1 --rate=16000 --file-format=wav $RUN_DIR/audio_mic.wav"
fi
mk res  "python3 $TOOLS_DIR/resource_monitor.py record --out $RUN_DIR/resources.csv"
mk rec  "ros2 bag record -o $RUN_DIR/bag $TOPICS"
mk trig "echo \"\$(date +%s.%N),trigger\" >> $RUN_DIR/events.csv; ros2 topic pub --once /experiment/trigger std_msgs/msg/Bool \"{data: true}\""
# event logger: waits for typed lines only, moves nothing -> started right away
mk mark "bash $TOOLS_DIR/mark_events.sh $RUN_DIR/events.csv" 1
[[ "$TALK" == 1 ]] && mk cli "ros2 run brone_core cli_command_node.py   # lalu ketik: talkgaze"
# [DEC] Enter SETELAH rec (dan res) di-Ctrl+C: bag -> csv/ + decisions.jsonl -> explain.md
mk post "python3 $TOOLS_DIR/bag_to_csv.py $RUN_DIR && python3 $TOOLS_DIR/explain_run.py $RUN_DIR && less $RUN_DIR/explain.md"

tmux select-window -t "$SESSION:check"
echo "Session '$SESSION' ready for run $RUN."
echo "Attach: tmux attach -t $SESSION   (Ctrl+B N/P to switch windows, Ctrl+B D to detach)"
