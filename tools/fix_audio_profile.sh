#!/usr/bin/env bash
# Pastikan XVF3800 pakai profil Pro Audio dan default source = brone-mic-raw4.
#
# Tim lain kadang mengubah profil sound card XVF di pavucontrol (Configuration)
# ke Analog Stereo / Surround 5.1, yang membunuh node brone-mic-raw4 (loopback
# dari ch2-5). Script ini memaksa kembali ke Pro Audio dan menunggu sampai
# brone-mic-raw4 muncul.
#
# Dipanggil otomatis oleh brone_session.sh / brone_auto.sh sebelum node mic
# dibuka. Bisa juga dijalankan manual:
#   bash ~/brone/03_gaze/brone_gaze_tools/tools/fix_audio_profile.sh
#
# Exit 0 = sukses, exit 1 = gagal (mic tidak terdeteksi / node tidak muncul).
set -euo pipefail

CARD_MATCH="${1:-XVF3800}"
PROFILE="${2:-pro-audio}"
EXPECTED_NODE="${3:-brone-mic-raw4}"
TIMEOUT=10

say() { echo "[fix_audio] $*"; }

# --- 6 Des 2026: jalur hw langsung (brone-xvf-hw, 10-brone-xvf3800.conf sejak 1 Des) ---
# Bila adapter hw:CARD=Array sudah ada dan brone-mic-raw4 sudah muncul, profil sound
# card TIDAK disentuh: mengganti profil saat adapter berjalan bisa merebut perangkat
# ALSA yang sama. Cukup jadikan brone-mic-raw4 default source.
if pactl list sources short 2>/dev/null | grep -qE "brone-XVF3800-hw|brone-xvf-hw|reSpeaker_XVF3800.*\.pro-input" \
   && pactl list sources short 2>/dev/null | grep -q "$EXPECTED_NODE"; then
  say "Jalur XVF3800 (pro-audio/hw) aktif dan $EXPECTED_NODE ada: profil card tidak diubah."
  pactl set-default-source "$EXPECTED_NODE" 2>/dev/null || true
  exit 0
fi

# --- cari card ---
CARD=""
while IFS=$'\t' read -r idx name driver; do
  if [[ "$name" == *"$CARD_MATCH"* ]]; then
    CARD="$idx"
    say "Card ditemukan: #$idx $name"
    break
  fi
done < <(pactl list cards short 2>/dev/null)

if [[ -z "$CARD" ]]; then
  say "GAGAL: card $CARD_MATCH tidak terdeteksi (pactl list cards short). Cek USB."
  exit 1
fi

# --- set profil ---
CURRENT=$(pactl list cards 2>/dev/null | awk -v c="Card #$CARD" '
  $0 ~ c {found=1} found && /Active Profile:/ {print $NF; exit}')
if [[ "$CURRENT" == "$PROFILE" ]]; then
  say "Profil sudah benar: $PROFILE"
else
  say "Profil sekarang: $CURRENT -> mengganti ke $PROFILE"
  pactl set-card-profile "$CARD" "$PROFILE"
  sleep 1
fi

# --- tunggu node loopback ---
for i in $(seq 1 $TIMEOUT); do
  if pactl list sources short 2>/dev/null | grep -q "$EXPECTED_NODE"; then
    say "Node $EXPECTED_NODE aktif."
    # set sebagai default source supaya aplikasi lain juga pakai ini
    pactl set-default-source "$EXPECTED_NODE" 2>/dev/null || true
    exit 0
  fi
  sleep 1
done

say "GAGAL: node $EXPECTED_NODE tidak muncul setelah $TIMEOUT detik."
say "Cek ~/.config/pipewire/pipewire.conf.d/10-brone-xvf3800.conf lalu:"
say "  systemctl --user restart pipewire pipewire-pulse wireplumber"
exit 1
