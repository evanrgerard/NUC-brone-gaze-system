# Integrasi Talk + Gaze-Audio (mode `talkgaze`)

Status: **draf, 24 Nov 2026 (diperbarui 27 Nov: bring-up satu perintah,
`robot/gaze/context`, evaluasi `--talk`). Belum diuji di NUC/robot.** Logika murni sudah
di-unit-test, dan node audio sudah di-smoke-test di laptop (ROS Humble +
PipeWire). Lihat bagian "Status verifikasi".

Tujuan: robot bercakap (brone-talk: STT → LLM → TTS) sambil kepalanya menatap
lawan bicara (brone_gaze_node + fusion audio). Ke depan, robot juga
**mendengarkan orang yang sedang ditatapnya**: beam mic diarahkan ke target
gaze dan menjadi input STT.

**Prinsip:** kode `brone-talk-nuc` **tidak diubah** (dikunci). Integrasi
memakai empat hal:
- telemetri MQTT yang sudah dikirim talk,
- variabel environment yang sudah dibaca talk (`BRONE_INPUT_*`), diatur lewat
  systemd drop-in,
- node PipeWire virtual,
- node ROS baru di repo ini.

## Arsitektur

```
XVF3800 (USB, 6 ch) ─ PipeWire ─┬─ brone-mic-xvf  (ch0, olahan chip) ──────────────┐ fallback
                                └─ brone-mic-raw4 (4 mic mentah)                    │
                                     │                                              │
                     real_mic_array_node → /audio/mic_array_raw                     │
                                     │                                              │
                     gcc_phat_node ─ /audio/cue (DoA + VAD) ─► brone_gaze_node      │
                         │   ▲                                  │   ▲    │          │
                         │   └── /gaze/target_bearing ──────────┘   │    └► kepala  │
                         ▼        (steer_source=target)             │               │
                     /audio/beamformed                              │               │
                         │                                          │               │
                     beam_to_pipewire_node (AGC, fallback ch0) ◄────┼───────────────┘
                         │ pacat                                    │
                     brone-beam-sink ─loopback─► brone-mic-beam     │
                                                     │              │
                     brone-talk (DIKUNCI) ◄──────────┘              │
                       (drop-in: BRONE_INPUT_PIPEWIRE_NODE)         │
                         │ MQTT robot/expression, robot/voice_stage │
                         ▼                                          │
                     talk_bridge_node ─ /brone/talk/speaking ───────┤ (gating echo)
                                      ─ /brone/talk/active ─────────┘ (kunci target)
```

## Komponen

| Komponen | Lokasi | Fungsi |
|---|---|---|
| `talk_bridge_node.py` (baru) | `active/brone_core/scripts/` | Satu-satunya penerjemah MQTT brone-talk → ROS. Menerbitkan `/brone/talk/speaking`, `/brone/talk/active` (Bool, heartbeat 5 Hz) dan `/brone/talk/state` (JSON mentah). |
| `brone_gaze_node.py` | `active/brone_core/scripts/` | `talk_sync` (default `false`): abaikan `/audio/cue` saat robot bicara; `talk_lock_target`: pertahankan lawan bicara saat percakapan aktif. Selalu menerbitkan `/gaze/target_bearing`. Metrik mendapat `talk_sync`, `talk_speaking`, `talk_active`. |
| `state_machine_node.py` | `active/brone_core/scripts/` | Command `talkgaze` (`TALK_GAZE_MODE`): start talk + `head_control_module`, tanpa FER Jetson. Nama unit bisa diganti lewat env `BRONE_TALK_SERVICE`. |
| `cli_command_node.py` | `active/brone_core/scripts/` | Menu dan validasi command `talkgaze`. |
| `gcc_phat_node.py` | `active/audio_gaze/audio_gaze/` | `steer_source` (default `doa`): `target` mengarahkan beam ke `/gaze/target_bearing` dan kembali ke DoA bila basi. `/audio/cue` tidak berubah. |
| `beam_to_pipewire_node.py` (baru) | `active/audio_gaze/audio_gaze/` | `/audio/beamformed` → AGC → `pacat` → `brone-beam-sink`. Saat beam hilang, meneruskan `brone-mic-xvf` (fallback). Menerbitkan `/audio/talk_input_source`. |
| `dsp/talk_input.py` (baru) | `active/audio_gaze/audio_gaze/dsp/` | Logika murni: `SampleFifo`, `Agc`, `SourceSelector` (dengan unit test). |
| `audio_talk_beam.launch.py` (baru) | `active/audio_gaze/launch/` | mic + gcc_phat + beam_to_pipewire; argumen `steer_source:=doa\|target`. |
| `20-brone-mic-beam.conf` (baru) | `docs/nuc_config/` | PipeWire: sink `brone-beam-sink` → source `brone-mic-beam`. |
| `brone-talk.service.d/*.conf` (baru) | `docs/nuc_config/` | Drop-in systemd talk: `10-talkgaze-mic.conf` (ch0), `20-talkgaze-beam.conf` (beam). |
| `gaze_mqtt_bridge_node.py` (baru) | `active/brone_core/scripts/` | ROS → MQTT `robot/gaze` `{"type": "gaze", "x"}` untuk pupil GUI wajah. Lihat "Kontrak GUI". |
| `brone_session.sh` | `tools/` | Opsi `--talk`, `--beam doa\|target`, `--eyes`, dan `--context`. |
| `brone_talkgaze.sh` (baru) | `tools/` | **Mode pakai, satu perintah**: pre-flight, menyalakan semua node berurutan, `talkgaze`, lalu memantau. Pengaman mic talk (drop-in beam hanya terpasang selama beam jalan). Lihat "Menjalankan sebagai satu sistem". |
| `brone_auto.sh` | `tools/` | Opsi `--talk`: evaluasi otomatis dengan talk menyala, `talk_sync:=true`, merekam `/brone/talk/*`. Run diberi tanda `+T`. |
| `session_report.py` | `tools/` | Run `+T` mendapat kolom echo (robot bicara %, audio/audio search saat robot bicara, kecepatan pan) dan area oranye di timeline. |
| `gaze_mqtt_bridge_node.py` `publish_context` | `active/brone_core/scripts/` | Opsional: ringkasan "siapa di depan robot" ke MQTT `robot/gaze/context` dari topic yang sudah ada, plus salinan file lokal `context_file` (`/run/user/1000/brone/gaze_context.json`) untuk pembaca di NUC tanpa broker. Gaze node tidak diubah. Kontrak: [GAZE_CONTEXT_CONTRACT.md](GAZE_CONTEXT_CONTRACT.md). |

### Sinyal talk yang dipakai (dari `brone_talk.py`, hanya dibaca)

| MQTT | Arti | Dipakai untuk |
|---|---|---|
| `robot/expression {"expression":"speaking","duration":N}` | dikirim tepat sebelum playback TTS | `speaking=true` sampai N + 1 s (pengaman) |
| `robot/voice_stage {"stage":"tts","state":"done"}` / `{"stage":"error","state":"tts"}` | playback selesai/gagal | `speaking=false` setelah ekor gema 0.3 s |
| `robot/expression {"expression":<lain>}` | ekspresi jawaban setelah playback | idem |
| `robot/voice_stage {"stage":"idle","state":"active"\|"standby"\|"stopped"}` | wake word / standby | `active` |

`speaking` tanpa `duration` (dikirim `set_face` di mode `expression` manual)
**diabaikan**, karena talk selalu mengirim `duration`.

## Kontrak GUI: posisi pupil (`robot/gaze`)

Sesuai brief rapat: audio/gaze **hanya** mengirim `x`. Offset pupil,
pencerminan, jangkauan, smoothing, dan mode display mana yang memakainya
ditangani tim GUI.

| | |
|---|---|
| Broker | MQTT Jetson `192.168.100.2:1883` (sama dengan topic `robot/*` lain) |
| Topic | `robot/gaze` (parameter `mqtt_topic`) |
| Payload | `{"type": "gaze", "x": -0.183}` (JSON; `type` selalu `"gaze"`, `x` 3 desimal) |
| Rentang | −1..1: −1 = tepi kiri gambar kamera, 0 = tengah, +1 = tepi kanan. **Sudut pandang kamera, tidak dicerminkan.** |
| Isi (`x_source:=target`, default) | posisi horizontal wajah target gaze di gambar (sudah di-smoothing di gaze node, `/ball_detector_node/circle_set`). Dengan kata lain, sisa offset yang belum dikejar kepala. Bernilai 0 bila tidak ada target; menggerakkan kepala manual tidak mengubahnya. |
| Isi (`x_source:=pan`) | sudut servo `head_pan` terukur (`/robotis/present_joint_states`), `x = −pan / 1.4` (`pan_limit_rad`). Kepala penuh ke kanan robot = +1, ke kiri = −1, tengah = 0; konvensi kiri/kanan sama dengan mode target. |
| Rate | 15 Hz terus-menerus, QoS 0, tidak di-retain |
| Tanpa target | `x = 0.0` setelah 0,5 s tanpa target (`target_timeout_sec`) |
| Bridge/NUC mati | tidak ada pesan. GUI sebaiknya punya timeout sendiri. |

Jalankan: `python3 active/brone_core/scripts/gaze_mqtt_bridge_node.py` (tambah `--ros-args -p x_source:=pan` untuk mode servo), atau `brone_session.sh … --eyes` / `--eyes-pan`.
Cek dari mesin mana pun yang bisa menjangkau broker:
`mosquitto_sub -h 192.168.100.2 -t robot/gaze -v`.

## Menjalankan sebagai satu sistem (`tools/brone_talkgaze.sh`)

Untuk demo atau pemakaian harian, bukan eksperimen (tidak merekam rosbag):

```bash
tools/brone_talkgaze.sh --check                 # pre-flight saja, tidak menyalakan apa pun
tools/brone_talkgaze.sh                         # talk (mic ch0) + gaze AV-NS
tools/brone_talkgaze.sh --eyes --context        # + pupil GUI + robot/gaze/context
tools/brone_talkgaze.sh --beam target           # talk mendengar orang yang ditatap (Fase 3)
```

Urutan: op3_manager → state machine → `init` → kamera → mic + gcc_phat →
[beam] → talk_bridge → gaze (`talk_sync:=true`) → [eye bridge] → `talkgaze` →
menunggu "Engine SIAP". Setelah itu skrip memantau dan mencetak `!!` untuk
`[... GAGAL]`, node mati, MQTT terputus, error talk, atau beam jatuh ke
fallback. Ctrl+C mengirim `stop` (talk mati) dan mematikan semua node.

Pre-flight menghentikan start kalau: unit talk tidak ada, paho-mqtt tidak ada,
broker Jetson tidak terjangkau, default sink = `brone-beam-sink`, gaze node di
`~/brone_main_ws` belum versi talk (tidak ada `talk_sync`), mic hening, node
sudah jalan, atau (dengan `--beam`) sink/source beam atau `pacat` tidak ada.

**Pengaman mic talk.** Talk membaca mic hanya saat start. Skrip menghentikan
talk dulu, lalu:
- dengan `--beam`: memasang `20-talkgaze-beam.conf` selama sesi dan
  melepasnya lagi saat keluar;
- tanpa `--beam`: melepas sisa `20-talkgaze-beam.conf` dari sesi lama.

Akibatnya talk tidak pernah tertinggal membaca `brone-mic-beam` yang hening.
`10-talkgaze-mic.conf` tidak disentuh skrip (keputusan Fase 0/1), hanya
diperingatkan kalau belum ada.

Log: `data/auto_logs/<waktu>_talkgaze.log` dan `..._talkgaze_nodes/<node>.log`.

## Evaluasi gabungan (`brone_auto.sh --talk`)

```bash
tools/brone_auto.sh data/scenarios/S1.csv --conds "AV-NS" --talk --trials 3
python3 tools/session_report.py data/reports/<nama> data/runs/<tanggal>_*+T_*
```

Talk dinyalakan langsung lewat systemd (bukan `talkgaze`, supaya
`head_center.sh` tetap bisa memusatkan kepala di antara run). Talk hanya
menjawab setelah wake word, jadi **timeline harus berisi wake word dan
pertanyaan**, kalau tidak, robot tidak pernah bicara dan tidak ada data echo.
Kolom echo di `ringkasan.csv`:

| Kolom | Ideal dengan `talk_sync` |
|---|---|
| Robot bicara (%) | > 0 (kalau 0, run tidak menguji echo) |
| Audio aktif saat robot bicara (%) | ~0 |
| Audio search saat robot bicara (%) | 0 |
| Kecepatan pan saat robot bicara vs diam (deg/s) | saat bicara tidak lebih besar |

## Langkah pemasangan di NUC

### Fase 0: Verifikasi (wajib, sebelum apa pun)
```bash
systemctl --user cat brone-talk.service brone-talk-v4.service   # mic mana yang dipakai sekarang?
pactl list sources short       # brone-mic-xvf, brone-mic-raw4 (brone-mic-clean TIDAK ada per 20 Nov)
pactl get-default-sink         # speaker CS202
python3 -c "import paho.mqtt; print('ok')"   # python sistem (talk_bridge_node)
```
Tentukan juga `mic_mount` (`body`/`head`). Untuk `body`, `/gaze/target_bearing`
sudah memperhitungkan arah kepala.

### Fase 1: Gating echo + mode `talkgaze` (talk tetap pakai ch0)
1. Deploy `brone_core` (termasuk `talk_bridge_node.py`) ke `~/brone_main_ws`,
   lalu `colcon build --packages-select brone_core`.
2. Deploy `audio_gaze` ke `~/robotis_ws` (lihat `NUC_MIGRATION_AUDIO_GAZE.md`;
   **NUC lebih baru untuk audio_gaze**, jadi diff dulu, jangan langsung menimpa).
3. Drop-in talk (lewati kalau Fase 0 menunjukkan mic lain sengaja dipakai):
   ```bash
   mkdir -p ~/.config/systemd/user/brone-talk.service.d
   cp docs/nuc_config/brone-talk.service.d/10-talkgaze-mic.conf ~/.config/systemd/user/brone-talk.service.d/
   systemctl --user daemon-reload
   ```
4. Sesi: `tools/brone_session.sh AV-NS S1 1 --talk`. Window `cli` → `talkgaze`.

### Fase 2: Talk mendengar beam (steering DoA)
1. `cp docs/nuc_config/20-brone-mic-beam.conf ~/.config/pipewire/pipewire.conf.d/`
   lalu `systemctl --user restart pipewire pipewire-pulse wireplumber`, kemudian
   `systemctl --user restart brone-talk.service` (lihat README, bagian "Fix").
2. **Cek `pactl get-default-sink` masih CS202.** Kalau berubah ke
   `brone-beam-sink`, TTS talk masuk ke sink virtual.
3. `sudo apt install pulseaudio-utils` bila `pacat`/`parec` belum ada.
4. `cp docs/nuc_config/brone-talk.service.d/20-talkgaze-beam.conf ~/.config/systemd/user/brone-talk.service.d/`
   lalu `systemctl --user daemon-reload`.
5. Sesi: `tools/brone_session.sh AV-NS S1 1 --talk --beam doa`.
6. A/B test STT: rekam akurasi wake word dan teks STT (`journalctl --user -u brone-talk`)
   dengan dan tanpa drop-in 20.

### Fase 3: Mendengar orang yang ditatap
`tools/brone_session.sh AV-NS S1 1 --talk --beam target`

## Verifikasi saat sesi berjalan
```bash
ros2 topic echo /brone/talk/speaking      # true selama robot bicara
ros2 topic echo /brone/talk/active        # true setelah "Halo Bron"
ros2 topic echo /gaze/target_bearing      # derajat, saat ada target
ros2 topic echo /audio/talk_input_source  # beam / fallback / silence
ros2 topic echo /audio/beamformed --field direction_deg
```
Uji echo: robot menjawab panjang, lalu lihat di rosbag apakah `head_azimuth_deg`
tidak bergerak ke arah speaker dan `audio_active=false` saat `talk_speaking=true`.

Log yang perlu muncul:
- `[TALK] talk_sync=True ...`
- `[TALK-BRIDGE] MQTT terhubung`
- `[BEAM] steering -> target`
- `[BEAM-OUT] sumber input talk: ... -> beam`

Peringatan `[TALK-SYNC GAGAL]` berarti bridge tidak jalan, dan gating echo
**tidak aktif**.

## Pertimbangan

- **Echo:** risiko terbesar. Speaker CS202 bukan referensi AEC chip, dan mic
  mentah tidak di-AEC sama sekali. Gating wajib di setiap fase. Barge-in baru
  mungkin setelah speaker dipindah ke jack reSpeaker.
- **MQTT di Jetson:** kalau Jetson atau broker mati, bridge mengirim `false`.
  Gating ikut mati (kepala bisa menoleh ke speaker), tapi tidak ada kebisuan
  permanen. Sinyal basi > 1 s juga dianggap `false`.
- **Talk bergantung pada ROS di Fase 2:** fallback ch0 hanya bekerja selama
  `beam_to_pipewire_node` hidup. Tanpa node itu `brone-mic-beam` hening, jadi
  drop-in 20 hanya dipasang bila node selalu dijalankan.
- **Kualitas beam:** delay-and-sum dengan 4 mic (r = 4.55 cm) memberi sekitar
  6 dB dan hampir tidak terarah di bawah ~1 kHz. Mic mentah tanpa NS juga
  membuat STT bisa lebih buruk dari ch0. AGC dibatasi 4× dan di-gate pada RMS
  0.015 (di atas noise floor mentah 0.008–0.010) supaya noise ruangan tidak
  dinaikkan melewati gate energi talk (0.030). Peningkatan berikutnya: MVDR/GEV
  atau steering beam on-chip XVF3800 (belum diverifikasi).
- **Latensi:** frame 64 ms + transport ROS + buffer pacat sekitar 60 ms. Pipe
  ke pacat dibatasi sekitar 4 blok supaya drift clock tidak menumpuk latensi.
- **CPU:** YOLO, MediaPipe, faster-whisper, dan Ollama berjalan bersamaan.
  Pantau `res` window.
- **Kompatibilitas eksperimen:** semua default lama tidak berubah
  (`talk_sync=false`, `steer_source=doa`). Metrik hanya mendapat 3 kolom baru.
- **Mode `talkgaze` tidak menyalakan FER Jetson,** supaya kepala hanya punya
  satu pengendali.

## Status verifikasi (24 Nov 2026)

| Item | Status |
|---|---|
| Unit test `TalkStateTracker` (9) dan `talk_input` (9), serta test DSP lama | lulus (laptop) |
| `gcc_phat_node` steering: DoA → target 37° → DoA saat basi | lulus (laptop, sim_mic_array_node) |
| `beam_to_pipewire_node`: fallback → beam → fallback → silence, stream kontinu | lulus (laptop, null-sink PipeWire sementara) |
| `brone_session.sh --talk --beam` | dry-run (tmux tiruan) |
| Unit test `EyeXTracker` / `pan_to_x` (9) | lulus (laptop) |
| `x_source:=pan` end-to-end (pan 0/±0.7/±1.4 → x 0/∓0.5/∓1.0) | lulus (laptop, broker lokal) |
| Bridge mode target di NUC → broker Jetson | lulus (dilihat dengan `mosquitto_sub`) |
| `talk_bridge_node` end-to-end (telemetri talk tiruan → `/brone/talk/*`) | lulus (laptop, broker lokal amqtt, paho 2.1.0) |
| `gaze_mqtt_bridge_node` end-to-end (`x`: 0 → −0.42 → 0 setelah timeout, 15 msg/s) | lulus (laptop, broker lokal, stub `op3_ball_detector_msgs`) |
| Kedua bridge dengan broker Mosquitto Jetson | **belum** |
| `20-brone-mic-beam.conf` di PipeWire NUC | **belum** |
| Mode `talkgaze` dengan op3_manager dan robot | **belum** |
| A/B STT ch0 vs beam | **belum** |
| `ContextRelay` unit test (5) | lulus (laptop) |
| `robot/gaze/context` end-to-end (tidak ada orang → target → robot bicara → hilang) | lulus (laptop, ROS Humble, broker lokal amqtt) |
| `brone_talkgaze.sh --check` | dijalankan di laptop: semua cek gagal sesuai harapan (bukan NUC) |
| `brone_talkgaze.sh` penuh, `brone_auto.sh --talk` | **belum** (butuh NUC + robot) |
| `session_report.py` kolom echo | lulus (run tiruan `+T` dari data 25 Nov), data lama tetap sama |

Catatan 25 Nov: header `gaze_metrics.csv` dari NUC tidak punya kolom `talk_*`,
artinya gaze node yang terpasang di `~/brone_main_ws` **belum versi talk**.
Deploy `brone_core` dulu (pre-flight kedua skrip mengecek ini).
