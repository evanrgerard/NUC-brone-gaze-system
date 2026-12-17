# Catatan Arsitektur NUC Baru & Verifikasi Anti-Regresi (Khusus Tim Gaze / OP3 / Audio)

Dokumen ini disiapkan di dalam NUC baru (`brone@10.101.143.249`) untuk menjawab kekhawatiran terkait penataan ulang folder/workspace terhadap potensi munculnya kembali bug-bug lama.

> Ringkasan keseluruhan folder `~/brone/` dapat dilihat di `~/brone/README.md`.

---

## 1. Apakah Kode "Digabung Campur" di NUC Baru?

**Tidak.** Setelah penataan final 8 Desember 2026:
1. **Tidak lagi 13 salinan `ROBOTIS-*` ganda:** Seluruh paket ROBOTIS-OP3 hanya ada **1 sumber tunggal** di `~/brone/02_motion_kinematics/op3_ws/src/`, termasuk `usb_cam` (`0.8.2`, dibutuhkan oleh `op3_camera_setting_tool` & `op3_ball_detector`) di `01_drivers_sdk/`.
2. **Kode BOS dan Gaze dipisah tegas:**
   - **BOS (`brone_core`)** hanya berisi `state_machine_node.py`, `cli_command_node.py`, `brone_talk_monitor.py` di `~/brone/01_bos/bos_ws/src/brone_core/`.
   - **Gaze (`brone_gaze`)** terpisah penuh di `~/brone/03_gaze/gaze_ws/src/brone_gaze/` bersama paket `audio_gaze`, `audio_gaze_msgs`, `algo_gaze`, dan `gaze_dashboard`.
   - **Dual-Gaze (Evan & Made) tidak saling menimpa:** Gaze aktif (`talkgaze` + `audio_gaze`) berjalan lewat `brone_gaze_node.py`, sementara Gaze BOS 4.0 Mas Made tersimpan terpisah sebagai executable `brone_gaze_made_node.py`.
   - Folder `~/brone/01_bos/bos_ws/src/brone_core/compat/` hanya berisi *forwarder* ringan (`os.execv`) ke `brone_gaze` sehingga skrip/kebiasaan lama `ros2 run brone_core <node_gaze>` tetap jalan **tanpa duplikasi kode**.
3. **Anti *Split-Brain* (`brone_gaze_tools/active/`):**
   - Tidak ada lagi dua versi file berbeda antara `brone-gaze-repo/active/` dan workspace yang di-build. Seluruh subfolder di `~/brone/03_gaze/brone_gaze_tools/active/` (`audio_gaze`, `audio_gaze_msgs`, `brone_gaze`, `gaze_dashboard`, `brone_core`) adalah **symlink langsung** ke folder `src/` aktif.

---

## 2. Daftar Pengecekan Bug Lama & Invarian Kritis

Berikut bukti hasil verifikasi langsung terhadap file sumber & hasil build di NUC baru:

| Potensi Bug / Masalah Lama | Status di NUC Baru | Bukti Teknis Terverifikasi |
| :--- | :--- | :--- |
| **Bug C++ `robotis_controller.cpp` (*aggressive jump to 0.0* saat module dinyalakan)** | **AMAN / PATCH UTUH** | Hanya ada **1 file** `robotis_controller.cpp` di `op3_ws/src/01_drivers_sdk/ROBOTIS-Framework/robotis_controller/src/robotis_controller/robotis_controller.cpp`. Hasil `diff -u` & `sha256sum` (`45209630...`) **identik 100% byte-for-byte** dengan `robotis_patch/robotis_controller.cpp` (patch `dxl->dxl_state_->goal_position_ = dxl->dxl_state_->present_position_` di baris `149`, `2198`, `2307` tetap terkompilasi). |
| **Kepala menunduk melewati batas (`tilt_range_down`)** | **AMAN / SESUAI NUC** | `brone_gaze_node.py` tetap memakai default parameter `tilt_range_down = 0.0` (berbeda dari `0.8` pada `brone_gaze_made_node.py` yang terpisah, dan tanpa tertimpa nilai simulasi `0.70`), serta guard `is_initialized` sebelum mengirim command kepala tetap utuh. |
| **Konflik nama node `algo_gaze` (`main.py` vs `brone_gaze_node.py` — Hard Rule 5)** | **AMAN / TERPISAH** | Keduanya tidak pernah dijalankan bersamaan oleh skrip `tools/brone_talkgaze.sh` / `brone_session.sh` / `brone_auto.sh` (`BRIDGE_DIR` & `GAZE_PY` mengarah ke `brone_gaze/scripts/brone_gaze_node.py`). |
| **Parameter kalibrasi array mic XVF3800 & Beam-to-PipeWire (`real_audio_params.yaml`)** | **AMAN & SYMLINKED** | `install/audio_gaze/share/audio_gaze/config/real_audio_params.yaml` adalah *symlink* ke `build/`/`src/` yang berisi `raw_channel_indices: [0, 3, 2, 1]`, `mic_array_yaw_offset_deg: 150.0`, `min_doa_confidence: 0.3`, `pipewire_node: brone-mic-raw4`, `fallback_source: brone-mic-xvf`. |
| **Bug USB XVF3800 mati permanen setelah kabel USB dicabut-pasang (*hotplug*)** | **DIPERBAIKI (menunggu uji fisik cutover)** | 1) `~/.config/wireplumber/main.lua.d/51-brone-audio.lua` (sintaks WirePlumber `0.4.17`) memaksa XVF3800 masuk profil `pro-audio` bernama `brone-XVF3800-hw` (`6ch 16000Hz`); 2) `10-brone-xvf3800.conf` memakai target dinamis tanpa objek ALSA statis; 3) `audio_gaze/real_mic_array_node.py` ditambah auto-reopen stream di `_watchdog()` (+ 2 unit test `test_mic_hotplug_recovery.py`). |
| **`ModuleNotFoundError` Python (`sounddevice`, `torch`, `flask`) saat `ros2 run` / `launch`** | **DIPERBAIKI** | `setup.cfg` paket `audio_gaze`, `algo_gaze`, dan `gaze_dashboard` ditambah `[build_scripts] executable = /home/brone/brone/07_shared/ros_venv/bin/python3` sehingga semua node Python langsung memakai `ros_venv`, tidak tergantung `/usr/bin/python3` sistem. |
| **Hardcode `/home/brone-ub` & `yolo11s.pt` saat path absolut dipakai di simulasi** | **AMAN & DIPERBAIKI** | Hardcode `/home/brone-ub` sudah dibersihkan; `brone_gaze_node.py` mencari `yolo11s.pt` lewat paket `algo_gaze` (atau `-p yolo_model_path:=/abs/...`), dan indentasi cabang `else:` pada blok parameter absolut sudah dirapikan agar tidak memicu `UnboundLocalError`. |
| **Komunikasi ROS 2 Jazzy (NUC) <-> Humble (Jetson) & sinkronisasi waktu** | **AMAN / SIAP** | `~/.bashrc` menyetel `ROS_TYPE_DESCRIPTION_ENABLED=0`, `ROS_DOMAIN_ID=30`, `RMW_IMPLEMENTATION=rmw_fastrtps_cpp`, `fastrtps_profile.xml` (`192.168.100.2`), serta `/etc/chrony/conf.d/brone-jetson.conf` mengizinkan NTP Jetson ke `192.168.100.1`. |
| **`brone_joint_limits`** | **AMAN** | Terpisah rapi di `02_motion_kinematics/op3_ws/src/03_safety_limits/brone_joint_limits`; `test/test_pipeline.py` lulus (`OK test_install_rejects_pose_outside`). |

---

## 3. Cara Cepat Mengecek Sendiri di NUC Baru
```bash
# 1. Cek environment ROS, DDS, FastRTPS, & PipeWire/WirePlumber
cek_env_brone.sh

# 2. Pastikan patch robotis_controller.cpp identik dengan arsip patch
sha256sum \
  ~/brone/03_gaze/brone_gaze_tools/robotis_patch/robotis_controller.cpp \
  ~/brone/02_motion_kinematics/op3_ws/src/01_drivers_sdk/ROBOTIS-Framework/robotis_controller/src/robotis_controller/robotis_controller.cpp

# 3. Jalankan pre-flight lengkap talkgaze & unit test Gaze + Audio (94 test non-linter)
brone_talkgaze.sh --check
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest \
  ~/brone/03_gaze/gaze_ws/src/brone_gaze/test \
  ~/brone/03_gaze/gaze_ws/src/audio_gaze/test \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/brone_gaze/test/test_copyright.py \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/brone_gaze/test/test_flake8.py \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/brone_gaze/test/test_pep257.py \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/audio_gaze/test/test_copyright.py \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/audio_gaze/test/test_flake8.py \
  --ignore=/home/brone/brone/03_gaze/gaze_ws/src/audio_gaze/test/test_pep257.py \
  -q
```

> **Status Cutover Hardware:** Kabel USB OpenCR/U2D2, XVF3800, Speaker CS202, Kamera Brio, dan Ethernet Jetson (`192.168.100.2`) belum dipindahkan secara fisik ke NUC baru — sehingga uji gerak servo nyata, kamera fisik, MQTT Jetson, dan uji fisik cabut-pasang USB XVF3800 dilakukan saat *cutover*. NUC lama (`brone-ub@10.101.143.111`) tetap utuh 100% sebagai cadangan.
