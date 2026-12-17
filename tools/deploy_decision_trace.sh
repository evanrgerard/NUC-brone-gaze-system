#!/usr/bin/env bash
# Kirim jejak keputusan (6 Des 2026) ke NUC. Dijalankan dari laptop, root repo.
# Mempertahankan perbedaan khusus NUC: tilt_range_down = 0.0 dan fix_audio_profile dilewati.
set -euo pipefail
NUC=brone-ub@10.101.143.111
cd "$(dirname "$0")/.."
TMP=$(mktemp -d)
sed 's/        self.tilt_range_down = 0.70  # ~41/        self.tilt_range_down = 0.0  # ~41/' \
  active/brone_gaze/scripts/brone_gaze_node.py > "$TMP/brone_gaze_node.py"
grep -q "tilt_range_down = 0.0" "$TMP/brone_gaze_node.py"
sed 's|^  bash "\$TOOLS_DIR/fix_audio_profile.sh" .*|  : # fix_audio_profile.sh dilewati di NUC: memaksa pro-audio bentrok dengan adapter brone-xvf-hw (1 Des)|' \
  tools/brone_auto.sh > "$TMP/brone_auto.sh"
! grep -q 'bash "$TOOLS_DIR/fix_audio_profile.sh"' "$TMP/brone_auto.sh"
bash -n "$TMP/brone_auto.sh"
# brone_session.sh: di NUC baris fix_audio_profile juga dilewati
sed 's|^  tmux send-keys -t "\$SESSION:check" "bash \$TOOLS_DIR/fix_audio_profile.sh" C-m|  : # fix_audio_profile.sh dilewati di NUC (bentrok dengan adapter brone-xvf-hw, 1 Des)|' \
  tools/brone_session.sh > "$TMP/brone_session.sh"
! grep -q 'bash $TOOLS_DIR/fix_audio_profile.sh' "$TMP/brone_session.sh"
bash -n "$TMP/brone_session.sh"
ssh "$NUC" 'S=~/brone_main_ws/src/brone_core/scripts; T=~/brone/03_gaze/brone_gaze_tools/tools;
  cp $S/brone_gaze_node.py $S/brone_gaze_node.py.bak_20261206; cp $T/brone_auto.sh $T/brone_auto.sh.bak_20261206;
  cp $T/bag_to_csv.py $T/bag_to_csv.py.bak_20261206; cp $T/brone_session.sh $T/brone_session.sh.bak_20261206'
scp -q "$TMP/brone_gaze_node.py" "$NUC:brone_main_ws/src/brone_core/scripts/brone_gaze_node.py"
scp -q "$TMP/brone_auto.sh" "$TMP/brone_session.sh" tools/bag_to_csv.py tools/explain_run.py "$NUC:brone/03_gaze/brone_gaze_tools/tools/"
scp -q docs/SKENARIO_S1_S4.md "$NUC:brone/03_gaze/brone_gaze_tools/docs/"
ssh "$NUC" 'chmod +x ~/brone/03_gaze/brone_gaze_tools/tools/brone_auto.sh ~/brone/03_gaze/brone_gaze_tools/tools/brone_session.sh ~/brone/03_gaze/brone_gaze_tools/tools/explain_run.py;
  python3 -m py_compile ~/brone_main_ws/src/brone_core/scripts/brone_gaze_node.py ~/brone/03_gaze/brone_gaze_tools/tools/explain_run.py ~/brone/03_gaze/brone_gaze_tools/tools/bag_to_csv.py && echo "NUC: compile ok"'
md5sum "$TMP/brone_gaze_node.py" "$TMP/brone_auto.sh" "$TMP/brone_session.sh" tools/bag_to_csv.py tools/explain_run.py | cut -c1-12
ssh "$NUC" 'md5sum ~/brone_main_ws/src/brone_core/scripts/brone_gaze_node.py ~/brone/03_gaze/brone_gaze_tools/tools/{brone_auto.sh,brone_session.sh,bag_to_csv.py,explain_run.py} | cut -c1-12'
