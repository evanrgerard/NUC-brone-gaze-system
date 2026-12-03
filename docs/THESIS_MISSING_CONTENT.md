# Konten Sistem yang Belum Tertulis di Laporan

Dokumen ini berisi detail implementasi yang sudah ada di kode/sistem BRONE
tetapi belum ditulis di draft skripsi (placeholder `[..]`).

---

## 1. ARSITEKTUR PERANGKAT LUNAK & NODE ROS 2

### 1.1 Daftar Node dan Topik ROS 2

| Node | Package | Topik Publish | Topik Subscribe |
|------|---------|--------------|-----------------|
| `algo_gaze_node` | `brone_core` | `/gaze_model/annotated_image`, `/experiment/gaze_metrics`, `/ball_detector_node/circle_set`, `/robotis/head_control/set_joint_states`, `/robotis/head_control/set_joint_states_offset`, `/robotis/set_joint_states`, `/gaze/target_bearing` | `/image_raw`, `/experiment/trigger`, `/robotis/present_joint_states`, `/audio/cue`, `/brone/talk/speaking`, `/brone/talk/active`, `/robotis/goal_joint_states` |
| `gcc_phat_node` | `audio_gaze` | `/audio/cue`, `/audio/beamformed` | `/audio/mic_array_raw`, `/gaze/target_bearing` |
| `real_mic_array_node` | `audio_gaze` | `/audio/mic_array_raw` | — (hardware audio via sounddevice) |

### 1.2 Pesan Kustom: AudioCue.msg

```
std_msgs/Header header
bool is_speech          # Voice Activity Detection result
float32 direction_deg   # Direction of Arrival, degrees. 0 = depan.
                         # Negatif = kiri robot, positif = kanan robot.
                         # Range: -180 to 180
float32 confidence      # 0.0-1.0, VAD/DOA confidence
```

### 1.3 Mode Operasi (`audio_mode`)

| Mode | Deskripsi |
|------|-----------|
| `'off'` | **Baseline**. Perilaku identik visual-only. |
| `'fusion'` | Audio DoA menandai orang terlihat sebagai berbicara (`audio_speech`). |
| `'fusion_search'` | Fusion + kepala menoleh ke arah suara yang tidak cocok orang terlihat (reorientasi). |

---

## 2. PERSEPSI VISUAL (YOLOv11 + MediaPipe)

### 2.1 Parameter Deteksi

| Parameter | Nilai |
|-----------|-------|
| Model YOLO | `yolo11s.pt` (YOLOv11 small) |
| Confidence threshold | 0.5 |
| Resolusi input | 320×240 piksel (resize dari kamera) |
| Frame skip | Proses setiap 2 frame (`process_every_n_frames=2`) |
| MediaPipe Holistic | `refine_face_landmarks=True`, `min_detection_confidence=0.5`, `min_tracking_confidence=0.5` |
| Kamera | Logitech BRIO, FOV horizontal = 78° |

### 2.2 Ekstraksi Cue (`extract_cues`)

**Body Orientation**: Bahu kiri dan kanan terdeteksi (visibility > 0.6) DAN selisih y < 0.15 → `body_orientation = 1` (menghadap).

**Direct Gaze**: Posisi x hidung (`face_landmarks[1]`) di antara 0.2 dan 0.8 → `direct_gaze = 1`.

**Visual Speech (MAR)**: Jarak bibir atas-bawah (`|face_landmarks[13].y - face_landmarks[14].y|`) dikumpulkan 10 frame terakhir. Variance > 0.00008 → `visual_speech = 1`.

**Pointing**: Jari telunjuk lurus ke atas (`landmark[8].y < landmark[6].y`) DAN jari tengah tertekuk (`landmark[12].y > landmark[10].y`).

**Waving**: Tangan di atas bahu (`landmark[0].y < shoulder.y`) DAN telunjuk + kelingking terentang (`landmark[8].y < landmark[6].y` dan `landmark[20].y < landmark[18].y`).

**Proximity**: Area bounding box YOLO dinormalisasi terhadap area terbesar di frame (`area / max_area`).

**Angle**: Jarak horizontal pusat bounding box ke pusat frame, dinormalisasi: `|center_x - frame_center| / (frame_width/2)`, di-clamp ke [0, 1].

### 2.3 Asosiasi Audio-Visual

Untuk setiap orang terdeteksi, azimuth orang dihitung dalam frame mikrofon:

```python
# camera_azimuth: posisi horizontal orang relatif pusat kamera
cam_deg = ((center_x - frame_width/2) / (frame_width/2)) * (hfov/2)

# body-mounted mic: tambahkan arah kepala (dari motor pan)
person_azimuth = head_azimuth + cam_deg   # mic_mount='body'
# head-mounted mic: langsung pakai camera frame
person_azimuth = cam_deg                   # mic_mount='head'
```

Selisih azimuth orang dengan `AudioCue.direction_deg` ≤ **15°** (`audio_match_tolerance_deg`) → `audio_speech = 1`.

**Fusi input FIS**:
```python
speech = 1 if (visual_speech OR audio_speech) else 0
```

---

## 3. FUZZY INFERENCE SYSTEM (FIS v2 Mamdani)

### 3.1 Variabel Input (8 variabel, 7 antecedent)

| Variabel | Universe | Fungsi Keanggotaan |
|----------|----------|--------------------|
| `proximity` | [0, 1] | Far: trimf [0, 0, 0.6]; Close: trimf [0.5, 1, 1] |
| `speech_status` | {0, 1} | Not_Speaking: trimf [0, 0, 1]; Speaking: trimf [0, 1, 1] |
| `pointing_gesture` | {0, 1} | Not_Pointing: trimf [0, 0, 1]; Pointing: trimf [0, 1, 1] |
| `waving_gesture` | {0, 1} | Not_Waving: trimf [0, 0, 1]; Waving: trimf [0, 1, 1] |
| `body_orientation` | {0, 1} | Away: trimf [0, 0, 1]; Facing: trimf [0, 1, 1] |
| `direct_gaze` | {0, 1} | Indirect: trimf [0, 0, 1]; Direct: trimf [0, 1, 1] |
| `angle` | [0, 1] | Center: trimf [0, 0, 0.3]; Mid: trimf [0.2, 0.5, 0.8]; Edge: trimf [0.7, 1, 1] |

### 3.2 Variabel Output

| Variabel | Universe | Fungsi Keanggotaan |
|----------|----------|--------------------|
| `priority` | [0, 1] | Very_Low: [0, 0, 0.2]; Low: [0.1, 0.3, 0.5]; Medium: [0.4, 0.6, 0.8]; High: [0.7, 0.85, 1]; Very_High: [0.9, 1, 1] |

### 3.3 Basis Aturan (12 aturan Mamdani)

| # | Antecedent | Consequent |
|---|-----------|------------|
| 1 | Close AND (Away OR Indirect) | Low |
| 2 | Direct | Medium |
| 3 | Speaking | Very_High |
| 4 | Speaking AND Close | Very_High |
| 5 | (Pointing OR Waving) AND Close | High |
| 6 | Close AND Direct AND Center | High |
| 7 | Pointing OR Waving | Medium |
| 8 | Close AND Facing | Medium |
| 9 | Direct OR Center | Low |
| 10 | Facing | Low |
| 11 | Far AND (Away OR Edge) | Very_Low |
| 12 | Far OR Close | Very_Low |

### 3.4 Pembobotan Skor (EMA)

```
smoothed_score = α × raw_score + (1 − α) × prev_score
α = 0.2 (alpha_score)
```

Rentang output FIS aktual: ~0.07 – 0.51.

---

## 4. MEKANISME HYSTERESIS (TargetSelector)

### 4.1 Parameter

| Parameter | Nilai Default | Deskripsi |
|-----------|--------------|-----------|
| `hysteresis_enabled` | `False` | Aktifkan/matikan hysteresis |
| `hysteresis_delta` (δ) | 0.0 | Margin skor FIS (rentang berguna: 0.01–0.05) |
| `hysteresis_hold_sec` (τ_h) | 0.0 | Durasi penantang harus unggul terus-menerus |

### 4.2 Algoritma

```
Jika penantang terbaik memiliki skor > skor_target_saat_ini + δ:
    Jika penantang SAMA dan sudah menantang selama ≥ τ_h detik:
        → Ganti target ke penantang
    Jika tidak:
        → Blokir, pertahankan target saat ini
Jika target saat ini tidak terlihat:
    → Langsung ambil orang terbaik yang terlihat
```

---

## 5. PERSEPSI AUDIO (GCC-PHAT / SRP-PHAT)

### 5.1 Pipeline Audio

```
XVF3800 (6ch USB) → PipeWire → brone-mic-raw4 (ch2-5, 4 mic mentah)
                              → brone-mic-xvf (ch0, olahan chip)
brone-mic-raw4 → real_mic_array_node → /audio/mic_array_raw (MicArrayFrame)
              → gcc_phat_node → /audio/cue (AudioCue)
                              → /audio/beamformed (BeamformedAudio)
```

### 5.2 Konfigurasi PipeWire (10-brone-xvf3800.conf)

XVF3800 dibaca **langsung dari** `hw:CARD=Array,DEV=0` (node `brone-xvf-hw`, format S16LE, 16 kHz, 6 channel posisi AUX0–AUX5) tanpa remap surround51.

Dua loopback module:
1. **`brone-mic-xvf`**: AUX0 → MONO (ch0 olahan chip: beamforming + AEC + NS + AGC)
2. **`brone-mic-raw4`**: AUX2, AUX3, AUX4, AUX5 → FL, FR, RL, RR (4 mic mentah, urutan 1:1)

Catatan: Profil kartu XVF3800 di WirePlumber diset `off` agar tidak bentrok.

### 5.3 Parameter Audio (real_audio_params.NUC.yaml)

**real_mic_array_node:**

| Parameter | Nilai | Keterangan |
|-----------|-------|------------|
| `sample_rate` | 16000 Hz | |
| `frame_size` | 1024 sampel | = 64 ms per frame |
| `num_channels` | 4 | 4 mic mentah via brone-mic-raw4 |
| `raw_channel_indices` | [0, 1, 2, 3] | Semua channel dipublish |
| `input_device_name` | `pipewire` | |
| `pipewire_node` | `brone-mic-raw4` | |
| `expected_device_substring` | `XVF3800` | Watchdog: cek device di PipeWire |

**gcc_phat_node:**

| Parameter | Nilai | Keterangan |
|-----------|-------|------------|
| `mic_array_radius_m` | 0.0455 m | Diukur: diagonal 91 mm / 2 |
| `mic_start_angle_deg` | 0.0° | Placeholder (belum dikalibrasi final) |
| `mic_array_yaw_offset_deg` | 0.0° → -75.9° | Dikalibrasi 2 Des 2026 |
| `speed_of_sound_mps` | 343.0 m/s | |
| `doa_grid_step_deg` | 2.0° | Resolusi grid SRP-PHAT |
| `vad_snr_threshold_db` | 4.0 dB | Diturunkan dari 9.0 dB |
| `noise_floor_alpha` | 0.95 | Smoothing noise floor adaptif |
| `band_low_hz` | 300 Hz | Batas bawah band bicara |
| `band_high_hz` | 4000 Hz | Batas atas band bicara |
| `snr_weighting` | `true` | Bobot SNR per bin frekuensi |
| `min_doa_confidence` | 0.3 | Ambang koherensi SRP-PHAT |
| `noise_floor_warmup_sec` | 1.5 s | Warm-up sebelum VAD aktif |

### 5.4 Geometri Mikrofon

Array melingkar 4 mikrofon (reSpeaker XVF3800):
- **Radius**: 45.5 mm (diagonal antar-mic berlawanan 91 mm)
- **Verifikasi**: jarak mic bersebelahan = 63 mm; 91/√2 = 64.3 mm ≈ 63 mm → konsisten layout persegi
- **Posisi**: `mic_positions(4, 0.0455, start_angle_deg)` → 4 mic berjajar 90° di lingkaran

### 5.5 Algoritma VAD (Voice Activity Detection)

```
1. Hitung RMS energi di band bicara (300–4000 Hz) pada channel referensi (ch0)
   menggunakan Parseval (FFT domain).
2. SNR = 20 × log10(RMS / noise_floor_rms)
3. Jika SNR > vad_snr_threshold_db (4.0 dB) DAN warmup selesai (> 1.5 s):
   → is_speech = True
4. Saat silence: update noise floor adaptif
   noise_floor = α × noise_floor + (1 − α) × RMS   (α = 0.95)
5. Update noise spectrum per-bin (untuk SNR weighting).
```

### 5.6 Algoritma SRP-PHAT DoA

```
1. Untuk setiap pasangan mic (m, 0):   // m = 1,2,3; 0 = referensi
   a. Hitung GCC-PHAT cross-correlation (dengan PHAT whitening)
   b. Terapkan bobot frekuensi: band_weight × snr_weight
2. Untuk setiap sudut kandidat θ pada grid (-180° s/d 180°, langkah 2°):
   a. Hitung predicted TDOA untuk tiap pasangan mic berdasarkan geometri
   b. Cari nilai GCC-PHAT pada lag yang diprediksi
   c. Jumlahkan score dari semua pasangan
3. DoA = sudut dengan score tertinggi
4. Confidence = peak_score / ideal_score (koherensi, 0–1)
   - ideal = skor sempurna jika 1 sumber koheren sempurna
5. Jika confidence < min_doa_confidence (0.3):
   → Gunakan arah terakhir yang valid (last-known-good)
```

### 5.7 Noise Filtering (DoA-safe)

Dua jenis bobot frekuensi (diterapkan IDENTIK ke semua pasangan mic → tidak merusak fase):

1. **Band weight**: 1.0 untuk bin di [300, 4000] Hz, 0.0 di luar → hilangkan rumble motor/fan di bawah 300 Hz
2. **SNR weight** (NoiseSpectrumTracker):
   - Noise PSD di-track saat silence: `noise_psd = α × noise_psd + (1−α) × frame_power`
   - Saat speech: `weight = clip(1 − 2 × noise_psd / frame_power, 0, 1)`
   - `over_subtraction = 2.0`: bin yang didominasi noise hampir selalu diberi bobot 0

### 5.8 Delay-and-Sum Beamforming

Sinyal mono yang di-enhance diarahkan ke:
- **`steer_source='doa'`**: arah DoA estimasi
- **`steer_source='target'`**: arah orang yang ditatap (dari `/gaze/target_bearing`), fallback ke DoA jika basi (> 0.5 s)

---

## 6. REORIENTASI AUDIO (Audio Search)

### 6.1 Mekanisme Dasar (`audio_search_dwell_sec = 0`)

```
Jika ada suara aktif DAN tidak cocok dengan orang terlihat:
  → Pan kepala ke arah suara dengan gain = 0.08 per frame
  → audio_search_active = True
Jika suara cocok dengan orang terlihat ATAU suara basi (> 0.5 s):
  → Kembali ke tracking normal
```

### 6.2 Mekanisme Lanjut: Dwell Mode (`audio_search_dwell_sec > 0`)

State machine 3 keadaan:

```
IDLE → suara tak cocok orang → TURNING (arah dikunci)
TURNING → kepala sampai (error ≤ 5°) → DWELL
        → timeout (10 s) → DWELL
DWELL → orang ditemukan (dalam ±15°) → IDLE (found)
      → waktu habis (dwell_sec) → IDLE (timeout)
```

Parameter:
- `audio_search_dwell_sec`: durasi menunggu orang setelah sampai (default 0)
- `audio_search_turn_timeout_sec`: batas waktu menoleh (default 10 s)
- `audio_search_arrive_tol_deg`: toleransi "sampai" (default 5°)

---

## 7. KONTROL KEPALA (HEAD MOTION)

### 7.1 Mode Legacy (default)

```
1. Error: posisi wajah relatif pusat frame (normalized -1..1)
2. Deadband 10%: jika magnitude error < 0.10 → tidak bergerak
3. Gain adaptif: MIN_GAIN=0.03, MAX_GAIN=0.20
   gain = MIN_GAIN + (error_magnitude × (MAX_GAIN − MIN_GAIN))
4. Ramp-up: 0.3 detik dari 20% ke 100%
5. Pan step = error_x × gain × pan_dir (−1)
   Tilt step = error_y × gain × tilt_dir (−1) × 1.5  // tilt 1.5× lebih responsif
6. EMA smoothing: α_servo = 0.30
   current = α × target + (1 − α) × current
7. Clamp: pan ±90° (1.57 rad), tilt center±0.35 (atas) / center±0.8 (bawah)
```

### 7.2 Mode Smooth (motion_profile=smooth)

Profil kecepatan per joint, diintegrasi pada 50 Hz:

```
e = goal − pos
v_des = sign(e) × min(v_max, sqrt(2 × a_dec × |e|), k_land × |e|)
```

Parameter default:

| Parameter | Nilai | Deskripsi |
|-----------|-------|-----------|
| `smooth_max_speed_dps` | 120 °/s | Kecepatan jelajah maksimum |
| `smooth_accel_dps2` | 600 °/s² | Akselerasi awal |
| `smooth_decel_dps2` | 250 °/s² | Pengereman (halus di akhir) |
| `smooth_brake_dps2` | 900 °/s² | Pengereman darurat saat goal berbalik |
| `smooth_landing_gain` | 8.0 s⁻¹ | Pendaratan eksponensial τ = 1/8 s |
| `smooth_goal_gain` | 0.9 | Undershoot sedikit, cegah overshoot |
| `smooth_coord_alpha` | 0.6 | EMA koordinat wajah (vs 0.15 di legacy) |
| `smooth_rate_hz` | 50 Hz | Timer update profil |

Konversi wajah → goal: `goal = pose_saat_capture + offset_angle(norm_face, FOV)`

Kompensasi latensi: menggunakan PoseHistory (maks 2 s) untuk pose kepala SAAT frame diambil, bukan saat diproses (~150 ms kemudian).

### 7.3 Anggukan (Nodding)

Dipicu setelah target stabil 2 detik di deadband:
- **Legacy**: tilt turun 0.6 rad (0.5 s), kembali (0.5 s)
- **Smooth**: tilt goal turun 0.6 rad, profil yang membuat gerakannya halus

---

## 8. KONFIGURASI KAMERA (Logitech BRIO)

Setup otomatis saat node start:
```
zoom_absolute=1       # Wide FOV
pan_absolute=0
tilt_absolute=0
focus_auto=0          # Manual focus
exposure_auto=1       # Manual exposure
exposure_absolute=150
backlight_compensation=0
```

| Parameter | Nilai |
|-----------|-------|
| Camera HFOV | 78° |
| Camera VFOV | Dihitung dari HFOV + rasio 4:3: `2×atan(tan(78°/2) × 240/320)` ≈ 61.9° |
| Resolusi proses | 320×240 |
| QoS kamera | BEST_EFFORT, KEEP_LAST, depth=1 |

---

## 9. KALIBRASI DoA

### 9.1 Riwayat Kalibrasi

| Tanggal | Hasil | Status |
|---------|-------|--------|
| 25 Nov 2026 | — | INVALID (path audio surround51 rusak, 1 kanal nol) |
| 1 Des 2026 T11:09 | channels [0,3,2,1] yaw 0 | ABORTED: ch4 XVF3800 baca nol |
| 1 Des 2026 T11:12 | Percobaan A_seadanya | Mic di dalam badan robot, 1 kapsul nol |
| 1 Des 2026 T11:44 | **FIX PATH AUDIO** | XVF3800 dibaca langsung dari hw:CARD=Array |
| 2 Des 2026 T11:26 | — | Dibatalkan (Ctrl+C) |
| 2 Des 2026 T11:30 | — | Dibatalkan |
| 2 Des 2026 T11:54 | **channels [0,1,2,3] yaw -75.9°** | Fit slope +1, RMS 79.9; verifikasi MAE 58.2° |

### 9.2 Perbaikan Jalur Audio (1 Des 2026)

**Masalah**: Profil PipeWire `analog-surround-51` memetakan ulang kanal → ch1 dan ch4 (mic mentah 3) menjadi nol digital.

**Solusi**: XVF3800 dibaca langsung dari `hw:CARD=Array` (node `brone-xvf-hw`, posisi AUX0–AUX5). Profil kartu di WirePlumber diset `off`.

**Verifikasi** (pw-record): raw4 RMS 0.0021–0.0025, nonzero 99.4–99.6%, korelasi antar-mic 0.93–0.96.

### 9.3 Hasil Kalibrasi Final

- **Channel order**: [0, 1, 2, 3] (urutan asli)
- **Yaw offset**: -75.9° (orientasi array terhadap sumbu depan robot)
- **Fit**: slope +1 (korelasi sudut positif)
- **Error verifikasi**: MAE = 58.2° (masih tinggi — kalibrasi perlu iterasi)

---

## 10. SINKRONISASI BRONE-TALK

Fitur opsional (`talk_sync=True`) untuk integrasi dengan modul percakapan:

| Parameter | Default | Deskripsi |
|-----------|---------|-----------|
| `talk_sync` | `False` | Aktifkan sinkronisasi |
| `talk_lock_target` | `True` | Pertahankan target selama percakapan aktif |
| `talk_signal_timeout_sec` | 1.0 s | Timeout sinyal basi |
| `publish_target_bearing` | `True` | Publish arah target ke gcc_phat_node |

Saat `talk_sync=True`:
- `/audio/cue` diabaikan selama `/brone/talk/speaking=true` (suara speaker robot sendiri)
- Target yang sedang ditatap dipertahankan selama percakapan aktif (`/brone/talk/active=true`)

---

## 11. WATCHDOG / HEALTH CHECK

Sistem watchdog di tiga node:

**brone_gaze_node** (timer 1 Hz):
- KAMERA: frame /image_raw berhenti → robot tidak bergerak
- KEPALA: /robotis/present_joint_states berhenti → gaze menunggu
- AUDIO: /audio/cue berhenti → robot hanya visual
- TALK-SYNC: /brone/talk/speaking basi → gating nonaktif

**gcc_phat_node** (timer 1 Hz):
- AUDIO-IN: frame mic berhenti/nol → /audio/cue tidak keluar
- Status periodik: jumlah frame, % speech, confidence rata-rata, arah terakhir

**real_mic_array_node** (timer 1 Hz):
- MIC: audio berhenti/nol → mic tidak tersambung
- PIPEWIRE: cek XDG_RUNTIME_DIR, pactl, device XVF3800, node brone-mic-raw4

---

## 12. ALAT UJI & EVALUASI

### 12.1 Alat yang Tersedia

| File | Fungsi |
|------|--------|
| `tools/brone_auto.sh` | Runner otomatis skenario uji |
| `tools/brone_session.sh` | Manajemen sesi tmux untuk menjalankan node |
| `tools/scenario_player.py` | Memutar skenario CSV (audio + visual cue) |
| `tools/bag_to_csv.py` | Konversi rosbag → CSV |
| `tools/analyze_runs.py` | Analisis hasil uji (ketepatan target, gaze lag, dll) |
| `tools/live_plot.py` | Plot real-time metrik gaze |
| `tools/calibrate_doa.py` | Kalibrasi DoA manual |
| `tools/doa_autocal.py` | Kalibrasi DoA otomatis |
| `tools/resource_monitor.py` | Monitor penggunaan CPU/RAM saat uji |
| `tools/thesis_figures.py` | Generator grafik untuk skripsi |
| `tools/plot_partA.py` | Plot grafik Bagian A evaluasi |
| `tools/session_report.py` | Laporan ringkasan per sesi |

### 12.2 Skenario Uji yang Tersedia

| File | Deskripsi |
|------|-----------|
| `S1.csv` | 1 orang (A) di 0°, 1.5 m, bicara dengan jeda |
| `S2.csv` | 2 orang |
| `S3.csv` | 3 orang |
| `S3_P4.csv` | 3 orang, posisi 4 |
| `S4.csv` | 4 orang |
| `SA2_speech.csv` | Skenario audio: speech di 0°, 1.5 m |
| `SA2_nonspeech.csv` | Skenario audio: non-speech |
| `SA4_*.csv` | Skenario audio arah: -90°, -60°, -30°, 0°, 30°, 60°, 90° |
| `SA11_P1P3.csv` | Skenario audio 2 posisi |

### 12.3 Data Eksperimen yang Ada

29 run tersedia (24 Nov – 2 Des 2026):

| Run | Kondisi | Skenario | Catatan |
|-----|---------|----------|---------|
| `20261124_AV_CAL_t1` | AV | Kalibrasi | |
| `20261124_AV_S1_t1` | AV | S1 | |
| `20261125_AV-NS_S1_t1/t2` | AV-NoSmooth | S1 | |
| `20261125_AV_S1_t1/t2/t3` | AV | S1 | |
| `20261125_V_S1_t1/t2` | V-only | S1 | Baseline |
| `20261130_AV_SA1_t1` | AV | SA1 | |
| `20261130_V_SA1_t1` | V-only | SA1 | |
| `20261130_AV_SA7_t1` | AV | SA7 | |
| `20261130_V_SA7_t1` | V-only | SA7 | |
| `20261201_AV_S3_t1` | AV | S3 | |
| `20261202_AV+D_SA1_t1` | AV+Dwell | SA1 | Dengan audio search dwell |
| `20261202_AV_S1solo_t1/t2` | AV | S1 solo | |
| `20261202_V_S1solo_t1/t2/t3` | V-only | S1 solo | |
| `20261202_SA2_hening_t1` | — | SA2 hening | Baseline keheningan |

Legenda: AV = audio-visual fusion, V = visual-only, AV-NS = AV tanpa smooth, AV+D = AV dengan dwell

---

## 13. METRIK PEREKAMAN DATA

Setiap frame saat recording aktif (topik `/experiment/gaze_metrics`):

```json
{
  "timestamp_sec": 1.234,
  "ai_latency_ms": 45.2,
  "fps": 22.1,
  "error_px": 12.5,
  "is_on_target": true,
  "gaze_shifting_time_ms": 350.0,
  "command_pan": 0.1234,
  "command_tilt": -0.0567,
  "actual_pan": 0.1230,
  "actual_tilt": -0.0560,
  "participants": [
    {"id": 1, "norm_x": 0.123, "score": 0.45,
     "is_speaking": true, "visual_speech": false,
     "audio_speech": true, "azimuth_deg": 15.3}
  ],
  "audio_mode": "fusion_search",
  "mic_mount": "body",
  "audio_active": true,
  "audio_direction_deg": 15.0,
  "audio_matched_any": true,
  "audio_n_matched": 1,
  "audio_search_active": false,
  "audio_search_state": "idle",
  "head_azimuth_deg": -7.1,
  "pan_limit_deg": 90.0,
  "motion_profile": "smooth",
  "target_id": 1,
  "hysteresis_enabled": true,
  "hysteresis_delta": 0.03,
  "hysteresis_hold_sec": 1.0,
  "hyst_blocked": false,
  "talk_sync": false,
  "talk_speaking": false,
  "talk_active": false
}
```

---

## 14. PARAMETER SERVO (Dynamixel)

| Parameter | Nilai |
|-----------|-------|
| Pan limit | ±90° (1.57 rad) |
| Tilt range up | 0.35 rad (~20°) dari center |
| Tilt range down | 0.8 rad (~46°) dari center |
| Pan direction | −1 (negatif = kanan) |
| Tilt direction | −1 (positif layar = menunduk) |
| Moving time C++ | 0.1 s (offset publisher) |
| Min switch delay | 1.0 s |

---

## 15. KONVENSI SUDUT

Seluruh sistem menggunakan konvensi AudioCue:
- **0°** = lurus depan (pusat kamera)
- **Negatif** = kiri robot
- **Positif** = kanan robot
- **Range**: -180° s/d 180°

Pan motor:
- **Negatif** = kepala menoleh kanan
- **Head azimuth**: `−degrees(actual_pan)`

---

## 16. DETAIL SKENARIO UJI (dari file CSV)

### 16.1 Skenario Interaksi Multiperson

| Skenario | Orang | Posisi (°) | Jarak (m) | Durasi (s) | Pola Bicara |
|----------|-------|-----------|-----------|------------|-------------|
| S1 | 1 (A) | 0 | 1.5 | 60 | A bicara 10 s, jeda 15 s, 3 giliran (t=5, 25, 45) |
| S2 | 2 (A, B) | A: −20, B: +20 | 1.5 | 60 | Bergantian 8 s per giliran (t=5, 18, 31, 44) |
| S3 | 2 (A, B) | A: 0 (dalam FOV), B: +70 (luar FOV) | 1.5 | 60 | B memanggil 6 s, 3 kali (t=5, 25, 45). A DIAM. |
| S4 | 2 (A, B) | A: −20, B: +20 | 1.5 | 60 | Cocktail party: overlap 5 s (A: t=5-15, B: t=10-20, B: t=30-40, A: t=35-45) |

**Catatan S3**: Hanya kondisi AV (fusion_search) yang seharusnya menoleh ke B; V dan AV-NS tidak bisa mendeteksi suara dari luar FOV kamera.

**Catatan S4**: Mengukur perilaku FIS saat 2 pembicara tumpang tindih dan perpindahan setelah overlap selesai.

### 16.2 Skenario Audio Bagian A

| Skenario | Deskripsi | Posisi S (°) | Durasi speech (s) | Durasi total (s) |
|----------|-----------|-------------|-------------------|-------------------|
| SA2_speech | Speaker + speech | 0 | 20 (t=2–22) | 24 |
| SA2_nonspeech | Speaker + non-speech | 0 | 20 | 24 |
| SA4_−90 | Arah −90° | −90 | 12 (t=2–14) | 16 |
| SA4_−60 | Arah −60° | −60 | 12 | 16 |
| SA4_−30 | Arah −30° | −30 | 12 | 16 |
| SA4_0 | Arah 0° | 0 | 12 | 16 |
| SA4_+30 | Arah +30° | +30 | 12 | 16 |
| SA4_+60 | Arah +60° | +60 | 12 | 16 |
| SA4_+90 | Arah +90° | +90 | 12 | 16 |
| SA11_P1P3 | 2 sumber bersamaan | A: −20, B: +20 | 20 (simultan) | 24 |

Semua skenario SA menggunakan file WAV (`voices/speech.wav`, `voices/speech2.wav`) diputar dari loudspeaker (LS) pada jarak 1.5 m.

### 16.3 Metrik Evaluasi (dari analyze_runs.py)

| Metrik | Definisi |
|--------|----------|
| `tot_pct` | % siklus di jendela bicara dimana target = pembicara DAN is_on_target |
| `target_acc_pct` | % siklus saat seseorang bicara dimana target = salah satu pembicara |
| `gaze_lag_s` | Waktu dari onset bicara → target pertama kali = pembicara |
| `on_target_s` | Waktu dari onset → target = pembicara DAN on_target |
| `spurious_per_min` | Perpindahan target ke orang yang TIDAK bicara per menit |
| `search_start_s` | Waktu dari onset → audio_search_active pertama (hanya onset dengan search) |
| `doa_mae` | Mean Absolute Error arah DoA vs posisi sebenarnya (°) |
| `doa_rmse` | Root Mean Square Error arah DoA (°) |
| `doa_bias` | Bias (mean signed error) arah DoA (°) |
| `doa_acc8_pct` | % frame speech dengan error DoA ≤ 8° |
| `doa_acc15_pct` | % frame speech dengan error DoA ≤ 15° |
| `vad_tpr_pct` | True Positive Rate VAD: % frame is_speech di dalam jendela bicara |
| `vad_fpr_pct` | False Positive Rate VAD: % frame is_speech di luar jendela bicara |
| `fps_mean` | Rata-rata FPS pemrosesan vision |
| `latency_ms_median` | Median latensi AI per frame (ms) |
| `decisions_per_s` | Jumlah keputusan gaze per detik |
| `hyst_blocked_pct` | % siklus dimana hysteresis memblokir perpindahan target |

---

## 17. DATA PENGGUNAAN SUMBER DAYA (dari resources.csv)

Data contoh dari run `20261202_AV_S1solo_t1` (steady state, t > 4 s):

| Proses | CPU (%) | RSS (MB) |
|--------|---------|----------|
| `algo_gaze_node` (gaze) | ~344–362 | ~1108–1134 |
| `real_mic_array_node` (mic) | ~2 | ~90.7 |
| `gcc_phat_node` (doa) | ~2–4 | ~67–68 |
| `usb_cam_node` (cam) | ~2–3 | ~91.5–91.7 |
| `op3_manager` (state) | ~0–1 | ~74.4–74.6 |
| `op3_manager` (op3) | ~15–16 | ~104.5–104.8 |
| PipeWire | ~4–6 | ~91.4 |
| **Total BRONE** | ~366–382 | ~1538–1563 |
| **Total sistem** | ~538–578 | ~4180–4278 |

Catatan: gaze_node CPU tinggi (~350%) karena YOLOv11 inference memanfaatkan multi-core NUC12WSHi7 (i7-12700H, 14 core).

---

## 18. DATA AKTUAL DARI GAZE_METRICS.CSV

Contoh nilai dari run `20261202_AV_S1solo_t1`:

| Metrik | Nilai Contoh |
|--------|-------------|
| `ai_latency_ms` | 150–215 ms (median ~155 ms) |
| `fps` | 4.65–6.65 FPS |
| `error_px` | 1.28–15.33 px |
| `score` (FIS) | 0.226–0.478 |
| `head_azimuth_deg` | −24° s/d −27° (tracking 1 orang) |
| `audio_search_state` | `idle` (saat tidak ada suara tak cocok) |
| Audio cue rate | ~15.6 Hz (1024 sampel / 16000 Hz ≈ 15.6 frame/s) |

---

## 19. DETAIL KALIBRASI DoA OTOMATIS (20261202_114710)

Dari log autocal:

| Parameter | Nilai |
|-----------|-------|
| Yaw awal (sebelum kalibrasi) | 129.7° |
| Sudut uji | −90°, −60°, −30°, 0°, +30°, +60°, +90° |
| Durasi per sudut | 8 detik |
| min_doa_confidence | 0.3 |
| Jarak sumber | ±1.5 m, setinggi mic |
| Sumber suara | HP memutar speech |

Hasil fit:
- **Slope**: +1 (normal, bukan terbalik)
- **RMS fit residual**: 79.9° (normal), 93.5° (terbalik) → pilih normal
- **Yaw offset baru**: −75.9°

Verifikasi per sudut:
| Sudut sebenarnya | Galat setelah kalibrasi |
|-----------------|------------------------|
| −60° | 98.1° |
| 0° | 65.9° |
| +60° | 10.5° |
| **Rata-rata (MAE)** | **58.2°** |
| Batas diterima | 10° |

**Kesimpulan**: Kalibrasi belum memadai (MAE 58.2° >> batas 10°). Kemungkinan penyebab: mic_start_angle_deg masih 0° (placeholder), geometri array belum presisi, atau kondisi ruangan (reverberasi).

---

## 20. FIRMWARE XVF3800 — DETAIL CHANNEL

| Channel | Konten | Keterangan |
|---------|--------|------------|
| ch0 (AUX0) | Output olahan chip | Beamforming + AEC + NS + AGC |
| ch1 (AUX1) | Output olahan kedua | Gain lebih kecil, NS lebih ringan |
| ch2 (AUX2) | Mic mentah 0 | → brone-mic-raw4 ch0 |
| ch3 (AUX3) | Mic mentah 1 | → brone-mic-raw4 ch1 |
| ch4 (AUX4) | Mic mentah 2 | → brone-mic-raw4 ch2 |
| ch5 (AUX5) | Mic mentah 3 | → brone-mic-raw4 ch3 |

Noise floor (diukur 5 Okt 2026):
- ch0: ~0.005 (olahan, paling bersih)
- ch1: ~0.012
- ch2–ch5: ~0.008–0.010

Verifikasi path audio (1 Des 2026, setelah fix):
- raw4 RMS: 0.0021–0.0025
- Nonzero: 99.4–99.6%
- Korelasi antar-mic: 0.93–0.96

---

## 21. PARAMETER GCC-PHAT INTERNAL

| Parameter | Nilai | Lokasi |
|-----------|-------|--------|
| Interpolasi (upsampling) | 16× | `gcc_phat.py:gcc_phat()` |
| Zero padding | 2× frame length | `gcc_phat.py` (n = sig + refsig) |
| PHAT threshold (denom clamp) | 1e-15 | `gcc_phat.py:36` |
| Noise tracker α | 0.95 | `noise.py:NoiseSpectrumTracker` |
| Over-subtraction | 2.0 | `noise.py:NoiseSpectrumTracker` |
| Zero-peak threshold | 1e-6 | `real_mic_array_node.py:ZERO_PEAK` |
| Max tau margin | 1.2× (2×radius/c) | `beamformer.py:srp_phat_doa()` |

---

## 22. ANGKA DARI HEAD MOTION PROFILE

| Parameter | Nilai | Satuan |
|-----------|-------|--------|
| Hold epsilon (deadband profil) | 0.005 | rad (~0.3°) |
| PoseHistory max age | 2.0 | detik |
| Nod depth | 0.6 | rad (~34°) |
| Nod phase 1 (turun) | 0.5 | detik |
| Nod phase 2 (naik) | 0.5 | detik |
| Smooth nod arrive tolerance | 0.05 | rad (~2.9°) |
| Smooth nod max duration | 2.0 | detik |
| FOV mapping | `atan(norm × tan(fov/2))` | Pinhole model |

---

## 23. DEPENDENSI SOFTWARE

Dari kode sumber:
- Python 3 (virtual env: `/home/brone-ub/ros_venv/bin/python3`)
- ROS 2 Jazzy
- `ultralytics` (YOLOv11)
- `mediapipe`
- `scikit-fuzzy` (skfuzzy)
- `numpy`
- `opencv-python` (cv2)
- `cv_bridge`
- `sounddevice`
- `ament_index_python`
- PipeWire + WirePlumber
- ROBOTIS OP3 framework (`robotis_controller_msgs`, `op3_ball_detector_msgs`)
