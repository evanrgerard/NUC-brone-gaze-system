#!/usr/bin/env bash
# Varian NUC13 dari audio_test.sh (path baru: ~/brone/03_gaze/gaze_ws, numpy
# dibatasi 1 thread -- lihat brone_auto_nuc13.sh untuk alasannya).
#
# Uji audio SA2 (VAD) dan SA4 (DoA) dengan robot TETAP DUDUK: hanya mic + DoA yang jalan
# (op3_manager, state machine, kamera, gaze TIDAK disentuh; servo tidak bergerak).
#
#   audio_test_nuc13.sh SA2 [--n N0] [--trial 1] [--sink SINK] [--only "diam bicara bising"]
#   audio_test_nuc13.sh SA4 [--n N0] [--trial 1] [--sink SINK] [--angles "-90 -60 -30 0 30 60 90"]
#   audio_test_nuc13.sh eval <run_dir>...            # hanya hitung ulang metrik
#
# SA2: 3 masukan di loudspeaker P2 (0 deg, 1,5 m): diam 20 s (tidak ada yang diputar),
#      bicara 20 s (voices/speech.wav), bising non-bicara 20 s (noise/nonspeech.wav).
# SA4: klip bicara 12 s dari tiap sudut; skrip berhenti sebelum tiap sudut supaya
#      loudspeaker dipindah ke tanda lakban berikutnya (+ = kanan robot).
# --n  label tingkat derau (N0..N3). Derau N1-N3 diputar TERPISAH (noise/babble.wav
#      dari perangkat lain, level diukur dB meter di kepala robot); skrip ini hanya
#      mencatat labelnya.
# --hp  klip diputar MANUAL dari HP (speech.wav / nonspeech.wav disalin ke HP dulu).
#       Skrip menghitung mundur "3 2 1 PUTAR", lalu merekam sepanjang klip + 8 s;
#       vad_eval mencari sendiri jeda reaksi (hingga 7 s) dengan korelasi energi.
# --sink  loudspeaker uji (pactl list sinks short); default = default sink. JANGAN
#         speaker robot.
#
# Satu folder per masukan/sudut: data/runs/<YYYYMMDD>_AV_<SA2|SA4><N>-<masukan>_t<k>/
#   info.txt  events.csv  real_audio_params.yaml  timeline.csv  bag/ (/audio/cue,
#   /audio/mic_array_raw, /rosout)  csv/ (bag_to_csv)  logs/
# Lalu vad_eval.py menghitung patokan (docs/KONFIGURASI.md, TEST_SCENARIOS.md SA2/SA4)
# dan grid VAD offline -> data/reports/audio_<YYYYMMDD_HHMMSS>_<SA2|SA4><N>_t<k>.md
set -euo pipefail

TEST="${1:?usage: $0 SA2|SA4|eval [opsi]}"; shift
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$TOOLS_DIR/.." && pwd)"
SCEN_DIR="$REPO_DIR/data/scenarios"
RUNS_DIR="${RUNS_DIR:-$REPO_DIR/data/runs}"
GAZE_WS="$HOME/brone/03_gaze/gaze_ws"
PARAMS="$GAZE_WS/src/audio_gaze/config/real_audio_params.yaml"
PY_EVAL=python3   # ros_venv sudah aktif otomatis lewat .bashrc di NUC13

N=N0; TRIAL=1; SINK=""; HP=0; ONLY="diam bicara bising"; ANGLES="-90 -60 -30 0 30 60 90"
EVAL_DIRS=()
if [[ "$TEST" == eval ]]; then EVAL_DIRS=("$@"); set --; fi
while [[ $# -gt 0 ]]; do
  case "$1" in
    --n)      N="${2:?}"; shift 2 ;;
    --trial)  TRIAL="${2:?}"; shift 2 ;;
    --sink)   SINK="${2:?}"; shift 2 ;;
    --hp)     HP=1; shift ;;
    --only)   ONLY="${2:?}"; shift 2 ;;
    --angles) ANGLES="${2:?}"; shift 2 ;;
    *) echo "opsi tidak dikenal: $1" >&2; exit 2 ;;
  esac
done

export RCUTILS_LOGGING_BUFFERED_STREAM=0 PYTHONUNBUFFERED=1
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
# [PERF] lihat brone_auto_nuc13.sh: tanpa ini numpy/OpenBLAS bisa memakai
# semua core untuk operasi array kecil di real_mic_array_node (~450% CPU
# tanpa ini, 0% dengan ini, NUC13 18 Des 2026).
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
set +u; source /opt/ros/jazzy/setup.bash; source "$GAZE_WS/install/setup.bash"; set -u

say() { echo "[$(date +%H:%M:%S)] $*"; }
die() { say "STOP: $*"; exit 3; }

if [[ "$TEST" == eval ]]; then
  [[ ${#EVAL_DIRS[@]} -gt 0 ]] || die "eval butuh folder run"
  exec "$PY_EVAL" "$TOOLS_DIR/vad_eval.py" "${EVAL_DIRS[@]}"
fi
[[ "$TEST" == SA2 || "$TEST" == SA4 ]] || die "tes harus SA2 atau SA4"
[[ "$N" =~ ^N[0-3]$ ]] || die "--n harus N0..N3"

# ---- pre-flight
for p in gcc_phat_node real_mic_array_node "ros2 bag record" brone_gaze_node; do
  if pgrep -f "$p" >/dev/null; then die "'$p' masih jalan (mic hanya boleh dipakai satu program). Matikan session brone dulu."; fi
done
if systemctl --user is-active --quiet brone-talk.service 2>/dev/null; then
  die "brone-talk.service aktif (memakai mic dan speaker). systemctl --user stop brone-talk.service"
fi
[[ -f "$PARAMS" ]] || die "tidak ada $PARAMS"
need_clip() { [[ -f "$SCEN_DIR/$1" ]] || die "klip $1 belum ada (python3 tools/make_test_clips.py)"; }
if [[ "$TEST" == SA2 ]]; then
  [[ " $ONLY " == *" bicara "* ]] && need_clip voices/speech.wav
  [[ " $ONLY " == *" bising "* ]] && need_clip noise/nonspeech.wav
else
  need_clip voices/speech.wav
  for a in $ANGLES; do [[ -f "$SCEN_DIR/SA4_$a.csv" ]] || die "tidak ada data/scenarios/SA4_$a.csv"; done
fi
if [[ $HP == 1 ]]; then
  SINK="HP (manual)"
else
  [[ -n "$SINK" ]] || SINK="$(pactl get-default-sink 2>/dev/null || true)"
  [[ -n "$SINK" ]] || die "tidak ada sink; beri --sink (pactl list sinks short), atau --hp untuk memutar dari HP"
  if [[ "$SINK" == *XVF3800* ]]; then die "sink $SINK adalah speaker robot (XVF3800); pakai loudspeaker uji atau --hp"; fi
fi
bash "$TOOLS_DIR/fix_audio_profile.sh" || die "mic XVF3800 tidak siap (fix_audio_profile)"
say "pemutar klip: $SINK"

# ---- mic + DoA, sekali untuk seluruh sesi (derau dasar VAD sempat menyesuaikan)
LOGS="$REPO_DIR/data/auto_logs/audio_$(date +%Y%m%d_%H%M%S)_${TEST}${N}"
mkdir -p "$LOGS"
RESET_INT='import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execvp(sys.argv[1], sys.argv[1:])'
PIDS=()
start() { local log="$1"; shift; setsid python3 -c "$RESET_INT" "$@" > "$log" 2>&1 & PIDS+=($!); }
stop_all() {
  for p in "${PIDS[@]}"; do kill -INT -- "-$p" 2>/dev/null || true; done; sleep 3
  for p in "${PIDS[@]}"; do kill -KILL -- "-$p" 2>/dev/null || true; done; PIDS=()
}
on_interrupt() {
  say "dihentikan"
  # "$rec" / "$dir" adalah local milik one() -- kalau Ctrl+C terjadi di tengah
  # rekaman item, masih terlihat di sini (dynamic scope bash), jadi item itu tetap
  # dikonversi ke csv, bukan ditinggal jadi bag mentah (lihat analisis SA5 18-19 Des 2026).
  if [[ -n "${rec:-}" ]]; then
    kill -INT -- "-$rec" 2>/dev/null || true
    wait "$rec" 2>/dev/null || true
    [[ -n "${dir:-}" ]] && echo "$(date +%s.%N),scenario_end" >> "$dir/events.csv" 2>/dev/null
    if [[ -n "${dir:-}" && -f "$dir/bag/metadata.yaml" ]]; then
      say "    converting bag to csv ..."
      python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 || say "    WARNING: bag_to_csv gagal"
    fi
  fi
  stop_all
  exit 130
}
trap on_interrupt INT TERM HUP
start "$LOGS/mic.log" ros2 run audio_gaze real_mic_array_node --ros-args --params-file "$PARAMS"
for _ in $(seq 1 45); do timeout 5 ros2 topic echo --once --no-arr /audio/mic_array_raw >/dev/null 2>&1 && break; sleep 1; done
timeout 5 ros2 topic echo --once --no-arr /audio/mic_array_raw >/dev/null 2>&1 || { stop_all; die "mic: tidak ada /audio/mic_array_raw (lihat $LOGS/mic.log)"; }
start "$LOGS/doa.log" ros2 run audio_gaze gcc_phat_node --ros-args --params-file "$PARAMS"
say "mic + DoA jalan; menunggu 8 s supaya derau dasar VAD menyesuaikan dengan ruangan (jangan bicara) ..."
sleep 8

DIRS=()
one() {  # item timeline(or "-") prompt
  local item="$1" timeline="$2" prompt="$3"
  local run="$(date +%Y%m%d)_AV_${TEST}${N}-${item}_t${TRIAL}"
  local dir="$RUNS_DIR/$run"
  if [[ -e "$dir/bag" ]]; then say "lewati $run (sudah ada; ganti --trial)"; return 0; fi
  mkdir -p "$dir/logs"
  echo
  say "=== $run"
  read -r -p "    $prompt  [Enter = mulai, s = lewati] " ans </dev/tty || true
  if [[ "$ans" == s ]]; then rm -rf "$dir"; return 0; fi
  {
    echo "run: $run"
    echo "created: $(date -Iseconds)"
    echo "host: $(hostname)"
    echo "test: $TEST $N $item (audio_test.sh), robot duduk tanpa init"
    echo "condition: AV  scenario: ${TEST}${N}-${item}  trial: $TRIAL"
    echo "noise_level: $N"
    echo "sink: $SINK"
    echo "timeline: ${timeline:-none (diam)}"
    echo "repo_commit: $(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
    echo "gcc_phat_node md5: $(md5sum < "$GAZE_WS/src/audio_gaze/audio_gaze/gcc_phat_node.py" 2>/dev/null | cut -c1-12 || echo '?')"
  } > "$dir/info.txt"
  cp "$PARAMS" "$dir/real_audio_params.yaml"
  local clipfile="" clipdur=0
  if [[ "$timeline" != - && $HP == 1 ]]; then
    # HP memutar file utuh: tulis timeline sesuai panjang file sebenarnya
    clipfile="$(awk -F, '$1 ~ /^[0-9.]+$/ {print $4; exit}' "$timeline")"
    clipdur="$(python3 -c "import wave,sys; w=wave.open(sys.argv[1]); print(round(w.getnframes()/w.getframerate(),2))" "$SCEN_DIR/$clipfile")"
    { grep '^pos,' "$timeline" || true; echo "t_sec,dur_sec,speaker,file"; echo "0,$clipdur,S,$clipfile"; echo "end,$clipdur"; } > "$dir/timeline.csv"
  elif [[ "$timeline" != - ]]; then
    cp "$timeline" "$dir/timeline.csv"
  fi
  echo "epoch_sec,event" > "$dir/events.csv"
  setsid python3 -c "$RESET_INT" ros2 bag record -o "$dir/bag" /audio/cue /audio/mic_array_raw /rosout \
    > "$dir/logs/rec.log" 2>&1 &
  local rec=$!
  sleep 3
  if [[ "$timeline" == - ]]; then
    echo "$(date +%s.%N),scenario_start" >> "$dir/events.csv"
    say "    merekam hening 20 s ..."; sleep 20
    echo "$(date +%s.%N),scenario_end" >> "$dir/events.csv"
  elif [[ $HP == 1 ]]; then
    echo "$(date +%s.%N),scenario_start" >> "$dir/events.csv"
    echo "$(date +%s.%N),playback_hp" >> "$dir/events.csv"
    say "    siapkan $(basename "$clipfile") di HP, jari di tombol play ..."
    for c in 3 2 1; do echo "    $c"; sleep 1; done
    echo "$(date +%s.%N),S mulai" >> "$dir/events.csv"
    say "    >>> PUTAR SEKARANG <<<  (merekam $(python3 -c "print(round($clipdur + 8))") s, biarkan klip habis sendiri)"
    sleep "$(python3 -c "print($clipdur + 8)")"
    echo "$(date +%s.%N),S selesai" >> "$dir/events.csv"
    echo "$(date +%s.%N),scenario_end" >> "$dir/events.csv"
  else
    python3 "$TOOLS_DIR/scenario_player.py" "$timeline" --events "$dir/events.csv" --sink "$SINK" \
      --label "$TEST $N $item" > "$dir/logs/player.log" 2>&1 || say "    WARNING: scenario_player gagal (logs/player.log)"
  fi
  sleep 1
  kill -INT -- "-$rec" 2>/dev/null || true; wait "$rec" 2>/dev/null || true
  python3 "$TOOLS_DIR/bag_to_csv.py" "$dir" > "$dir/logs/bag_to_csv.log" 2>&1 || say "    WARNING: bag_to_csv gagal"
  local n_cue; n_cue=$(($(wc -l < "$dir/csv/audio_cue.csv" 2>/dev/null || echo 1) - 1))
  say "    selesai: $n_cue /audio/cue"
  DIRS+=("$dir")
}

if [[ "$TEST" == SA2 ]]; then
  for item in $ONLY; do
    case "$item" in
      diam)   one diam   -                               "Ruangan HENING, tidak ada yang bicara/bergerak (20 s)." ;;
      bicara) one bicara "$SCEN_DIR/SA2_speech.csv"     "Loudspeaker di 0 deg, 1,5 m. Klip bicara akan diputar." ;;
      bising) one bising "$SCEN_DIR/SA2_nonspeech.csv"  "Loudspeaker di 0 deg, 1,5 m. Klip bising (kipas + musik) akan diputar." ;;
      *) say "masukan tidak dikenal: $item (diam|bicara|bising)" ;;
    esac
  done
else
  for a in $ANGLES; do
    one "${a}deg" "$SCEN_DIR/SA4_$a.csv" "Pindahkan loudspeaker ke ${a} deg (+ = KANAN robot), 1,5 m, setinggi kepala."
  done
fi

stop_all
trap - INT TERM HUP
[[ ${#DIRS[@]} -gt 0 ]] || { say "tidak ada run baru"; exit 0; }
REPORT="$REPO_DIR/data/reports/audio_$(date +%Y%m%d_%H%M%S)_${TEST}${N}_t${TRIAL}"
mkdir -p "$REPO_DIR/data/reports"
say "menghitung metrik + grid VAD offline ..."
"$PY_EVAL" "$TOOLS_DIR/vad_eval.py" "${DIRS[@]}" --out "$REPORT" || die "vad_eval gagal"
say "laporan: $REPORT.md"
