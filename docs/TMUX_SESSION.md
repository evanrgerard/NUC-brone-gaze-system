# Ringkasan tmux `brone_session.sh`

## Apa yang dilakukan script ini

Script ini membuat satu sesi tmux (nama: `brone`) berisi satu jendela per node. Di setiap jendela, script otomatis menjalankan `source` ROS dan **mengetik perintahnya tanpa menekan Enter**. Jadi tidak ada node yang jalan dan tidak ada servo yang bergerak sampai kamu sendiri menekan Enter. Pengecualiannya hanya dua jendela yang tidak menggerakkan apa pun: `check` (pre-flight audio) dan `mark` (pencatat kejadian). Keduanya langsung jalan otomatis.

Semua jendela (kecuali `op3`) memakai source yang sama:

```bash
source /opt/ros/jazzy/setup.bash; source ~/robotis_ws/install/setup.bash; source ~/brone_main_ws/install/setup.bash
```

## Cara memanggil

```bash
deactivate 2>/dev/null
~/brone-gaze-repo/tools/brone_session.sh <KONDISI> <SKENARIO> <TRIAL> [opsi...]
tmux attach -t brone
```

|Argumen|Isi|Fungsi|
|---|---|---|
|`KONDISI`|`V` / `AV` / `AV-NS`|Kondisi eksperimen (lihat tabel di bawah)|
|`SKENARIO`|misalnya `S1`, `S2`|Label skenario, masuk ke nama run|
|`TRIAL`|misalnya `1`, `2`|Nomor percobaan, masuk ke nama run|

|Opsi|Fungsi|Jendela tambahan|
|---|---|---|
|`--hyst D H`|Hysteresis pemilihan target: target baru harus unggul skor `D` selama `H` detik. Script berhenti (exit 3) kalau gaze node di mesin ini belum punya `TargetSelector`.|—|
|`--dwell S`|Khusus AV. Pencarian suara mengunci arah suara, menoleh ke sana (jeda bicara dan suara baru diabaikan), lalu menunggu orang selama `S` detik. Ada orang → tracking biasa; waktu habis → mendengarkan lagi. Exit 3 kalau gaze node belum punya `AudioSearch`.|—|
|`--sweep D`|Khusus AV. Seperti `--dwell` tapi berbasis sudut: setelah sampai, kepala menyapu ±`D` derajat di sekitar arah suara sambil mencari orang. Bisa digabung dengan `--dwell` (sweep yang berlaku). Exit 3 kalau belum ter-deploy.|—|
|`--audio-conf C`|AV/AV-NS. Gaze node mengabaikan cue suara dengan confidence < `C` (`audio_min_confidence`). Untuk frame seperti itu `gcc_phat_node` mengirim ulang arah terakhir yang baik, bukan arah frame itu. Pakai `0.3` (= `min_doa_confidence`). Exit 3 kalau belum ter-deploy.|—|
|`--gui`|Menyalakan GUI wajah (`brone_face_ascar`) lewat SSH, **sekaligus** eye bridge (sama dengan `--eyes`)|`gui`, `eye`|
|`--eyes` / `--eyes-pan`|Pupil di GUI wajah mengikuti target (MQTT `robot/gaze`). `--eyes-pan`: x diambil dari sudut servo kepala. Bisa digabung dengan `--gui`.|`eye`|
|`--context`|Eye bridge juga mengirim `robot/gaze/context` dan menulis `gaze_context.json`|`eye`|
|`--talk`|Mode talkgaze: gaze dengan `talk_sync:=true`, merekam `/brone/talk/*`. Di `cli`, ketik `talkgaze`.|`tb`, `cli`|
|`--beam doa\|target`|Beam ke arah suara / ke orang yang ditatap (hanya AV/AV-NS)|`beam`|
|`--rekam-av`|Merekam video overlay gaze (`video_gaze.mp4`) dan audio mic (`audio_mic.wav`). Memakan CPU, jangan dipakai di run SA1/SA7 (pengukuran resource).|`av`, `wav`|

|Kondisi|`audio_mode`|Jendela mic dan doa|Arti|
|---|---|---|---|
|`V`|`off`|tidak dibuat|Hanya vision (baseline)|
|`AV`|`fusion_search`|dibuat|Audio dan vision, **kepala menoleh ke suara di luar FoV**|
|`AV-NS`|`fusion`|dibuat|Audio dan vision tanpa search: audio hanya memilih orang yang terlihat|

Nama run otomatis berformat `YYYYMMDD_<KONDISI><TAG>_<SKENARIO>_t<TRIAL>`, contohnya `20261118_AV_S2_t1`. `<TAG>` berisi `+H` (hysteresis), `+D` (pencarian suara terkunci), `+T` (talk), dan `+Bd` / `+Bt` (beam), contohnya `20261118_AV-NS+T+Bt_S1_t1`.

Contoh:

```bash
brone_session.sh AV S2 1
brone_session.sh V S1 3 --gui
brone_session.sh AV-NS S1 1 --talk --gui --eyes-pan
brone_session.sh AV S2 1 --hyst 0.02 1.0
```

## Lokasi hasil

Semua hasil satu run masuk ke **satu folder di dalam repo**: `data/runs/<RUN>/`. Lokasinya bisa diganti dengan `RUNS_DIR=/folder/lain`.

|File|Isi|
|---|---|
|`info.txt`|Kondisi, argumen node, opsi (termasuk `gui`), commit repo, md5 gaze node|
|`real_audio_params.yaml`|Salinan parameter audio yang dipakai|
|`events.csv`|Waktu `trig` dan teks yang kamu ketik di `mark` (epoch)|
|`resources.csv`|CPU/RAM per node dari `res`|
|`bag/`|Rosbag dari `rec` (`.mcap` tidak masuk git)|
|`csv/`|Dibuat setelahnya dengan `tools/bag_to_csv.py`|
|`video_gaze.mp4`, `audio_mic.wav`|Hanya dengan `--rekam-av`|

Script menolak jalan (exit 5) kalau `data/runs/<RUN>/bag` sudah ada. Pakai nomor trial lain.

## Jendela dan urutan menjalankan

Tekan Enter di setiap jendela **sesuai urutan ini**, dan tunggu tandanya muncul sebelum lanjut. Jendela bertanda [opsi] hanya dibuat kalau opsinya dipakai, jadi nomor jendela di tmux ikut bergeser. Pindah jendela pakai nama (`Ctrl+B` lalu `W`) lebih aman daripada nomor.

|Jendela|Dibuat kalau|Perintah yang diketik|Fungsi|Tunggu sampai|
|---|---|---|---|---|
|`check`|selalu|`pactl list sources short`, ditambah tes RMS 4 kanal (AV/AV-NS) dan cek mic talk (`--talk`)|Pre-flight audio, **jalan otomatis**|Ada `XVF3800`, `brone-mic-raw4`; RMS sekitar 0.005–0.02, bukan 0|
|`op3`|selalu|`sudo --preserve-env=… bash -c '…; ros2 launch op3_manager op3_manager.launch.py'`|Motor leher (root). Minta password sudo.|`Manager ready. Waiting for state_machine_node...`|
|`state`|selalu|`ros2 run brone_core state_machine_node.py`|State machine (BOS)|`[BOOT] Sistem siap...`|
|`gui`|`--gui`|`ssh -t brone@192.168.100.2 'cd brone_face_ascar && DISPLAY=<auto> WEBKIT_DISABLE_DMABUF_RENDERER=1 GDK_BACKEND=x11 ./src-tauri/target/release/brone-gui'`|GUI wajah di layar robot. Tidak menggerakkan servo.|Jendela GUI muncul di layar wajah|
|`cam`|selalu|`ros2 run usb_cam usb_cam_node_exe`|Kamera Brio → `/image_raw`|Kamera aktif tanpa error|
|`mic`|AV/AV-NS|`ros2 run audio_gaze real_mic_array_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml`|Membaca mic array → `/audio/mic_array_raw`|`[MIC OK] Audio diterima dari brone-mic-raw4`|
|`doa`|AV/AV-NS|`ros2 run audio_gaze gcc_phat_node --ros-args --params-file …/real_audio_params.yaml [-p publish_beamformed_audio:=true -p steer_source:=…]`|VAD dan arah suara → `/audio/cue`|`[AUDIO STATUS] …` tiap 10 detik, tanpa `GAGAL`|
|`beam`|`--beam`|`ros2 run audio_gaze beam_to_pipewire_node --ros-args --params-file …`|Audio beam → PipeWire `brone-mic-beam`|Node jalan tanpa error|
|`tb`|`--talk`|`python3 active/brone_core/scripts/talk_bridge_node.py`|Status talk → `/brone/talk/*`|Node jalan tanpa error|
|`gaze`|selalu|`ros2 run brone_core brone_gaze_node.py --ros-args -p "audio_mode:='<mode>'" [-p mic_mount:=body] [-p talk_sync:=true] [hysteresis]`|YOLO, MediaPipe, fuzzy, dan gerak leher|`SUKSES: Head Module C++ Aktif.` dan `[AUDIO] audio_mode=…`|
|`eye`|`--eyes`, `--eyes-pan`, `--context`, `--gui`|`python3 active/brone_core/scripts/gaze_mqtt_bridge_node.py [--ros-args -p x_source:=pan …]`|Posisi target → MQTT `robot/gaze` (pupil GUI)|Pesan di `mosquitto_sub -h 192.168.100.2 -t robot/gaze -v`|
|`av`|`--rekam-av`|`python3 tools/av_recorder.py --out data/runs/<RUN>`|Video overlay gaze|Mulai merekam|
|`wav`|`--rekam-av`|`parecord --device=brone-mic-xvf … data/runs/<RUN>/audio_mic.wav`|Audio mic 16 kHz mono|Mulai merekam|
|`res`|selalu|`python3 tools/resource_monitor.py record --out data/runs/<RUN>/resources.csv`|Mencatat CPU/RAM per node|Mulai mencatat|
|`rec`|selalu|`ros2 bag record -o data/runs/<RUN>/bag /experiment/gaze_metrics /robotis/present_joint_states /audio/cue /rosout […]`|Merekam data eksperimen. Topik bertambah dengan `--talk`, `--beam`, `--rekam-av`.|`Recording...`|
|`trig`|selalu|`ros2 topic pub --once /experiment/trigger std_msgs/msg/Bool "{data: true}"`|Penanda mulai trial (juga dicatat ke `events.csv`)|Sekali kirim|
|`mark`|selalu|`bash tools/mark_events.sh data/runs/<RUN>/events.csv`|Ketik teks + Enter untuk mencatat kejadian. **Jalan otomatis.**|—|
|`cli`|`--talk`|`ros2 run brone_core cli_command_node.py`|Ketik `talkgaze`|Menu CLI muncul|

**Selesai trial:** Ctrl+C di `rec` dan `res` (serta `av` dan `wav` kalau ada). Matikan node lain dengan **urutan terbalik**: eye → gaze → tb → beam → doa → mic → cam → gui → state → op3. Ctrl+C di `gui` menutup GUI di Jetson juga.

## GUI wajah (`--gui`)

`--gui` menjalankan aplikasi Tauri milik tim GUI lewat SSH dari NUC. Defaultnya bisa diganti dengan variabel lingkungan:

|Variabel|Default|Kapan diganti|
|---|---|---|
|`GUI_HOST`|`brone@192.168.100.2` (Jetson)|GUI ada di mesin lain. `GUI_HOST=local` = jalankan di NUC sendiri|
|`GUI_DIR`|`brone_face_ascar` (dari home user tersebut)|Folder GUI ada di tempat lain|
|`GUI_DISPLAY`|`auto` (display milik user yang login di layar itu, dibaca dari `who`; `:0` kalau tidak ada)|Memaksa nomor tertentu, misalnya `GUI_DISPLAY=:1`|

Contoh: `GUI_HOST=local ~/brone-gaze-repo/tools/brone_session.sh V S1 1 --gui`

Arti kedua variabel di perintah GUI: `WEBKIT_DISABLE_DMABUF_RENDERER=1` mencegah jendela putih/kosong pada GPU NVIDIA, dan `GDK_BACKEND=x11` memaksa GTK memakai X11, bukan Wayland.

Syarat:

1. Harus ada sesi desktop yang login di layar wajah. Kalau tidak, muncul error "cannot open display".
2. NUC perlu SSH key ke `GUI_HOST` (`ssh-copy-id brone@192.168.100.2` sekali dari NUC). Kalau belum ada, jendela `gui` meminta password.
3. File `src-tauri/target/release/brone-gui` harus sudah di-build.

## Tombol tmux

| Tombol                       | Fungsi                                                                       |
| ---------------------------- | ---------------------------------------------------------------------------- |
| `tmux attach -t brone`       | Masuk ke sesi                                                                |
| `Ctrl+B` lalu `N` / `P`      | Pindah ke jendela berikutnya / sebelumnya                                    |
| `Ctrl+B` lalu `0`–`9`        | Langsung ke jendela nomor tertentu                                           |
| `Ctrl+B` lalu `W`            | Daftar semua jendela untuk dipilih                                           |
| `Ctrl+B` lalu `[`            | Mode scroll untuk membaca log ke atas (keluar dengan `q`)                    |
| `Ctrl+B` lalu `D`            | Keluar dari sesi, tapi node tetap jalan                                      |
| `tmux kill-session -t brone` | Menghapus sesi. Wajib sebelum menjalankan script lagi (kalau tidak, exit 4). |

Variabel lingkungan opsional: `SESSION=nama` (nama sesi), `HOME_DIR=/path` (lokasi home), `RUNS_DIR=/path` (lokasi hasil), `GUI_HOST` / `GUI_DIR` / `GUI_DISPLAY` (lihat bagian GUI), `CONTEXT_FILE` (lokasi `gaze_context.json`).

## Parameter gaze node (`-p nama:=nilai`)

|Parameter|Default|Fungsi|
|---|---|---|
|`audio_mode`|`off`|`off` / `fusion` / `fusion_search` (lihat tabel kondisi). Tulis dengan kutip: `-p "audio_mode:='off'"`, karena `off` tanpa kutip terbaca sebagai boolean.|
|`mic_mount`|`body`|Posisi mic: `body` (diam) atau `head` (ikut berputar dengan kepala). Menentukan cara arah suara dikonversi.|
|`camera_hfov_deg`|`78.0`|FOV horizontal kamera, untuk memutuskan apakah suara ada di dalam atau di luar kamera|
|`audio_match_tolerance_deg`|`15.0`|Selisih sudut maksimal agar suara dianggap "cocok" dengan orang yang terlihat|
|`audio_cue_timeout_sec`|`0.5`|Cue audio yang lebih tua dari ini diabaikan|
|`audio_search_gain`|`0.08`|Kecepatan kepala menoleh ke suara (makin besar, makin cepat)|
|`hysteresis_enabled`|`False`|Hysteresis pemilihan target (diisi otomatis oleh `--hyst`)|
|`hysteresis_delta`, `hysteresis_hold_sec`|`0.0`|Selisih skor dan lama keunggulan yang dibutuhkan target baru|
|`audio_search_dwell_sec`|`0.0`|Lama menunggu orang di arah suara (diisi oleh `--dwell`). `0` = perilaku lama: kepala mengikuti cue tiap frame dan berhenti saat cue basi > 0,5 s|
|`audio_search_sweep_deg`|`0.0`|Sudut sapuan ± di sekitar arah suara (diisi oleh `--sweep`). `0` = pakai dwell berbasis waktu. Kalau > 0, kepala menyapu lock−sweep → lock+sweep → lock sambil mencari orang. Kalau `--dwell` juga diisi, kepala berhenti sekian detik di setiap titik sapuan (contoh `--sweep 40 --dwell 1.5`)|
|`audio_search_turn_timeout_sec`, `audio_search_arrive_tol_deg`|`10.0`, `5.0`|Batas waktu menoleh dan toleransi "sudah sampai" saat pencarian terkunci|
|`audio_search_interrupt_speaker`|`True`|Lepas kunci kalau ada orang TERLIHAT yang suaranya cocok dan letaknya jauh dari lock|
|`audio_search_relock_deg`, `audio_search_relock_sec`|`30.0`, `0.5`|Suara baru dari arah > relock_deg dari lock yang bertahan relock_sec → kunci arah baru|
|`audio_search_lock_confirm_sec`|`0.0` (mati)|> 0: suara harus terdengar selama ini sebelum arahnya dikunci, dan arah kunci = median cue selama itu (juga untuk kunci ulang). Disarankan `0.3` selama DoA masih bergalat besar|
|`audio_search_found_any_visible`|`false`|`true`: setelah sampai di arah kunci, siapa pun yang terlihat kamera dianggap ketemu, lalu tracking biasa mengambil alih (tidak harus ≤ `audio_match_tolerance_deg` dari arah kunci)|
|`audio_min_confidence`|`0.0`|Cue suara dengan confidence di bawah nilai ini diabaikan (diisi oleh `--audio-conf`). `0` = perilaku lama|
|`talk_sync`|`False`|Sinkron dengan talk (diisi otomatis oleh `--talk`)|
|`yolo_conf_threshold`|`0.5`|Ambang confidence deteksi orang|
|`process_every_n_frames`|`2`|Memproses 1 dari setiap N frame (beban CPU)|
|`mediapipe_refine_landmarks`|`True`|Landmark wajah detail (lebih berat)|
|`viz_brightness`|`60`|Kecerahan gambar `/gaze_model/annotated_image` di rqt|
|`yolo_model_path`|`yolo11s.pt`|Path model; di NUC otomatis memakai lokasi `algo_gaze`|
|`simulation_mode`|`False`|Khusus Webots di laptop. **Jangan dipakai di robot.**|

## Parameter audio penting (di `real_audio_params.yaml`)

|Node|Parameter|Fungsi|
|---|---|---|
|mic|`pipewire_node: brone-mic-raw4`, `num_channels: 4`|Sumber 4 mic mentah XVF3800 lewat PipeWire|
|mic|`no_audio_timeout_sec` (2.0), `expected_device_substring` (`XVF3800`)|Watchdog: memunculkan `[MIC GAGAL]` kalau mic tidak terdeteksi atau datanya diam/nol|
|doa|`mic_array_yaw_offset_deg`, `mic_start_angle_deg`|Kalibrasi arah, diisi dari hasil `calibrate_doa.py`|
|doa|`vad_snr_threshold_db`|Kepekaan deteksi suara (NUC: 4.0). Makin kecil, makin peka.|
|doa|`min_doa_confidence` (0.3)|Arah suara dengan confidence di bawah nilai ini diabaikan|
|doa|`band_low_hz` / `band_high_hz` (300–4000)|Rentang frekuensi suara manusia yang diproses|
|doa|`status_period_sec` (10)|Interval log `[AUDIO STATUS]` (0 = mati)|

## Catatan jendela `op3`

Jendela `op3` sekarang memakai `sudo --preserve-env=ROS_DOMAIN_ID,RMW_IMPLEMENTATION,FASTRTPS_DEFAULT_PROFILES_FILE,…`, jadi pengaturan DDS dari `~/.bashrc` (domain 30, profil FastRTPS) ikut terbawa ke root. Jendela ini juga hanya me-source `brone_main_ws`. Kalau `robotis_ws` ikut di-source, yang terpakai adalah `op3_manager` versi lama yang belum di-patch, dan itu crash dengan "stack smashing detected".

Kalau state machine tetap tidak menemukan op3, cara manual sebagai cadangan: di jendela `op3` hapus perintah yang sudah terketik (Ctrl+U), lalu ketik `sudo bash`, `source /opt/ros/jazzy/setup.bash; source ~/brone_main_ws/install/setup.bash`, dan `ros2 launch op3_manager op3_manager.launch.py`.

---

## 1. Evaluasi manual — `brone_session.sh` (paling teruji)

Setiap node punya jendela sendiri. Perintahnya sudah diketik, kamu tinggal menekan Enter satu per satu.

```bash
tmux kill-server 2>/dev/null; deactivate 2>/dev/null
~/brone-gaze-repo/tools/brone_session.sh V S1 1          # vision saja
~/brone-gaze-repo/tools/brone_session.sh AV-NS S2 1      # fusion
~/brone-gaze-repo/tools/brone_session.sh AV S3 1         # fusion_search
~/brone-gaze-repo/tools/brone_session.sh AV S3 1 --gui   # + GUI wajah dan pupil
tmux attach -t brone
```

|Opsi|Fungsi|
|---|---|
|`--gui`|GUI wajah di layar robot + pupil mengikuti target (sudah termasuk `--eyes`)|
|`--eyes` / `--eyes-pan`|Pupil di GUI wajah mengikuti target (MQTT `robot/gaze`). Pakai ini saja kalau GUI dibuka dengan cara lain.|
|`--talk`|Mode talkgaze: jendela `tb` + `cli`, ketik `talkgaze`|
|`--beam doa\|target`|Talk mendengar beam ke arah suara / ke orang yang ditatap|
|`--context`|Juga mengirim `robot/gaze/context` (belum di NUC)|
|`--rekam-av`|Rekam video overlay dan audio mic ke folder run|
|`--hyst D H`|Hysteresis pemilihan target, misalnya `--hyst 0.02 1.0`|
|`--dwell S`|Pencarian suara terkunci dengan waktu tunggu `S` detik (hanya AV), misalnya `--dwell 1.5`|
|`--sweep D`|Sapuan ±`D` derajat di sekitar arah suara (hanya AV), misalnya `--sweep 20`|

Urutan menekan Enter: `op3` → `state` (lalu ketik **`init`**) → [`gui`] → `cam` → [`mic` → `doa`] → [`beam`] → [`tb`] → `gaze` → [`eye`] → [`av`, `wav`] → `res` → `rec` → `trig` → [`cli`: `talkgaze`]. Jendela `mark` dipakai untuk mencatat kejadian: ketik teks, lalu Enter. Hasilnya tersimpan di `data/runs/<tanggal>_<KONDISI>_<SKENARIO>_t<N>/`.

## 2. Evaluasi otomatis — `brone_auto.sh` (satu perintah per skenario)

Robot **berdiri sendiri**. Layar menunjukkan posisi berdiri dan aba-aba BICARA/STOP.

```bash
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S1.csv --trials 5"
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S2.csv --trials 5"
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S3.csv --trials 5"
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S4.csv --trials 5"
# uji coba dulu: 1 run kondisi V
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S1.csv --trials 1 --conds V"
# dengan hysteresis: kondisi +H butuh --hyst
tmux new -A -s auto "~/brone-gaze-repo/tools/brone_auto.sh ~/brone-gaze-repo/data/scenarios/S2.csv --trials 3 --conds 'V V+H AV AV+H' --hyst 0.02 1.0"
```

|Opsi|Fungsi|
|---|---|
|`--trials N`|Jumlah ulangan (default 3)|
|`--conds "V AV-NS AV"`|Pilih kondisi. Tiap kondisi bisa diberi `+H` (`V+H`, `AV+H`, `AV-NS+H`).|
|`--hyst D H`|Nilai hysteresis untuk kondisi `+H` (wajib kalau ada kondisi `+H`)|
|`--dwell S`|Pencarian suara terkunci untuk kondisi AV/AV+H (run diberi tag `+D`)|
|`--sweep D`|Sapuan ±D derajat (berbasis sudut, bukan detik) untuk AV/AV+H (tag `+D`)|
|`--sink <nama>`|Putar rekaman suara lewat speaker (kalau timeline berisi file WAV)|
|`--eyes` / `--eyes-pan`|Pupil di GUI. `brone_auto.sh` **tidak** punya `--gui`, jadi buka GUI wajah sendiri dulu (lihat bagian GUI wajah).|
|`--cooldown 10`|Jeda antar run (detik)|
|`--no-init`|Jangan kirim `init` (robot sudah berdiri)|
|`--talk`|Talk + gaze sekaligus (belum di NUC)|

## 3. Pakai harian / demo — `brone_talkgaze.sh` (tanpa rekaman, belum di NUC)

```bash
tmux new -A -s talk "~/brone-gaze-repo/tools/brone_talkgaze.sh"                    # talk + gaze AV-NS
tmux new -A -s talk "~/brone-gaze-repo/tools/brone_talkgaze.sh --eyes --context"
tmux new -A -s talk "~/brone-gaze-repo/tools/brone_talkgaze.sh --mode fusion_search --beam target"
~/brone-gaze-repo/tools/brone_talkgaze.sh --check                                  # cek saja, tidak menjalankan apa pun
```

Script ini juga tidak punya `--gui`. Buka GUI wajah sendiri dulu kalau pupilnya mau terlihat.

## 4. Rekam input sensor untuk replay — `brone_source.sh`

Kepala diam dan gaze node tidak dijalankan. Yang direkam hanya kamera, mic mentah, dan posisi joint.

```bash
~/brone-gaze-repo/tools/brone_source.sh S2 1
tmux attach -t brone
```

Urutan Enter: `op3` → `state` → `cam` → `mic` → `head` (pan 0, tilt 0.02) → `rec`, lalu mainkan skenario dan catat kejadian di `mark`. Hasil: `data/sources/<SKENARIO>_take<N>/`.

Replay-nya bukan tmux. Jalankan langsung setelah semua node mati:

```bash
~/brone-gaze-repo/tools/replay_batch.sh ~/brone-gaze-repo/data/sources/S2_take1 --trials 5
```

## 5. Kalibrasi DoA (manual, 3 jendela)

```bash
tmux new -s doa
# window 0
source /opt/ros/jazzy/setup.bash && source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze real_mic_array_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml
# Ctrl+b c → window 1
source /opt/ros/jazzy/setup.bash && source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze gcc_phat_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml
# Ctrl+b c → window 2
source /opt/ros/jazzy/setup.bash && source ~/robotis_ws/install/setup.bash
python3 ~/brone-gaze-repo/tools/calibrate_doa.py --angles=-90,-60,-30,0,30,60,90 --secs 12 \
  --current-yaw 0 --out-dir ~/brone-gaze-repo/data/calibration --tag before
```

Sudut dilihat dari robot: +90 = kanan robot.

## 6. Mengelola sesi

|Perintah / tombol|Fungsi|
|---|---|
|`tmux ls`|Daftar sesi yang hidup|
|`tmux attach -t brone` (atau `auto`, `talk`, `doa`)|Masuk ke sesi|
|`Ctrl+b` lalu `d`|Keluar dari sesi, node tetap jalan|
|`Ctrl+b` lalu `n` / `p` / `0`–`9` / `w`|Pindah jendela|
|`Ctrl+b` lalu `[`|Scroll log (keluar dengan `q`)|
|`Ctrl+b` lalu `c`|Buat jendela baru|
|`tmux kill-session -t brone`|Tutup satu sesi|
|`tmux kill-server`|Tutup semua sesi|

**Bersihkan semua node** kalau masih ada yang tersisa:

```bash
tmux kill-server 2>/dev/null
pkill -INT -f "brone_gaze_node|gcc_phat_node|real_mic_array_node|usb_cam_node_exe|state_machine_node|ros2 bag|resource_monitor|scenario_player|gaze_mqtt_bridge|talk_bridge|beam_to_pipewire|av_recorder|parecord"
sudo pkill -INT -f op3_manager; sleep 5
ssh brone@192.168.100.2 'pkill -INT -f brone-gui' 2>/dev/null   # GUI wajah di Jetson, kalau masih terbuka
ros2 daemon stop
pgrep -fa "op3_manager|usb_cam|real_mic|brone_gaze|gcc_phat|state_machine" || echo bersih
```

**Gaze node manual tanpa skrip:**

```bash
ros2 run brone_core brone_gaze_node.py --ros-args -p "audio_mode:='off'"                            # V
ros2 run brone_core brone_gaze_node.py --ros-args -p audio_mode:=fusion -p mic_mount:=body          # AV-NS
ros2 run brone_core brone_gaze_node.py --ros-args -p audio_mode:=fusion_search -p mic_mount:=body   # AV
```
