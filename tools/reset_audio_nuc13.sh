#!/usr/bin/env bash
# Restart bersih untuk mic/PipeWire NUC13, kalau audio/DoA kedengaran aneh
# (banyak "suara" terdeteksi padahal diam, kepala tidak menoleh ke suara).
# Lihat analisis SA5 19 Des 2026: reconfigurasi sink/service (stop
# brone-talk.service, ganti --sink/--hp buat SA4) pernah bikin capture mic
# jadi tidak stabil dan memicu bug noise-floor-collapse di gcc_phat_node
# (sudah di-clamp di kode, tapi restart bersih tetap cara teraman kalau
# gejalanya muncul lagi -- mic/PipeWire ada di luar kendali node ROS).
#
#   reset_audio_nuc13.sh            -- stop semua node BRONE, restart
#                                       PipeWire+WirePlumber, cek source mic
#   reset_audio_nuc13.sh --cek-rms  -- sekalian baca RMS mentah 10s
#                                       (diam dulu, lalu bicara, bandingkan)
set -uo pipefail
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
say() { echo "[$(date +%H:%M:%S)] $*"; }

say "1) Matikan semua node BRONE dulu ..."
"$TOOLS_DIR/stop_base_nuc13.sh" 2>/dev/null
for p in gcc_phat_node real_mic_array_node "ros2 bag record" brone_gaze_node.py resource_monitor.py scenario_player.py calibrate_doa.py; do
  pkill -INT -f "$p" 2>/dev/null
done
sleep 1
LEFT="$(pgrep -fa "op3_manager|filter_tilt.py|state_machine_node|usb_cam_node_exe|brone_gaze_node.py|gcc_phat_node|real_mic_array_node|resource_monitor.py|ros2 bag record|scenario_player.py|calibrate_doa.py")"
if [[ -n "$LEFT" ]]; then
  say "   WARNING: masih ada proses nyangkut, cek manual:"
  echo "$LEFT"
else
  say "   (kosong -- bersih)"
fi

say "2) Restart PipeWire + WirePlumber ..."
systemctl --user restart wireplumber pipewire pipewire-pulse
sleep 2
systemctl --user is-active pipewire pipewire-pulse wireplumber \
  | paste -sd' ' - | xargs -I{} say "   status: {}"

say "3) Source mic sekarang:"
pactl list sources short | grep -i brone-mic || say "   WARNING: tidak ada source brone-mic-* -- cek PipeWire graph manual"

if [[ "${1:-}" == "--cek-rms" ]]; then
  say "4) Baca RMS mentah 10 detik (diam dulu) ..."
  PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "
import sounddevice as sd, numpy as np
d = sd.rec(32000, 16000, 4, device='pipewire')
sd.wait()
print('rms per channel (diam):', np.sqrt((d**2).mean(0)))
"
  say "   Sekarang bicara, baca 10 detik lagi ..."
  PIPEWIRE_NODE=brone-mic-raw4 timeout 10 python3 -c "
import sounddevice as sd, numpy as np
d = sd.rec(32000, 16000, 4, device='pipewire')
sd.wait()
print('rms per channel (bicara):', np.sqrt((d**2).mean(0)))
"
fi

say "Selesai. Lanjut: ./tools/start_base_nuc13.sh lalu test seperti biasa."
