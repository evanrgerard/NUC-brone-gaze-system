# Bab: Pengambilan Data Eksperimen

## 1. Gambaran Umum

Pengambilan data dilakukan dalam rentang **24 November – 6 Desember 2026** di lingkungan laboratorium menggunakan robot ROBOTIS OP3 (BRONE) yang terhubung ke Intel NUC12WSHi7 (Ubuntu 24.04, ROS 2 Jazzy). Seluruh data tersimpan di `data/runs/<YYYYMMDD>_<KONDISI>_<SKENARIO>_t<N>/` dengan penamaan yang mencerminkan tanggal, kondisi eksperimen, skenario, dan nomor trial.

Pengambilan data terbagi menjadi dua fase:
1. **Fase eksplorasi** (24–25 November): uji awal S1 untuk memvalidasi pipeline rekaman dan mengidentifikasi masalah.
2. **Fase pengujian sistematis** (30 November – 6 Desember): uji Bagian A (SA1, SA7, dan skenario perilaku S1–S3) dengan prosedur otomatis (`brone_auto.sh`).

---

## 2. Kondisi Eksperimen

Setiap run dijalankan pada salah satu kondisi berikut:

| Kode | `audio_mode` | Deskripsi |
|---|---|---|
| **V** | `off` | Baseline visual saja. Mic dan DoA tidak dijalankan. |
| **AV** | `fusion_search` | Audio-visual: suara yang cocok menambah skor FIS, suara tak cocok memicu pencarian kepala. |
| **AV+D** | `fusion_search` + `--dwell 1.5` | AV dengan search terkunci: arah dikunci, kepala menuju ke sana, menunggu 1,5 s. |
| **AV-NS** | `fusion` | Diagnostik: audio hanya menandai pembicara terlihat, tanpa search ke luar FoV. |

Kondisi robot selama pengujian: **duduk** (tanpa `init`). Kepala tidak bergerak secara fisik, sehingga yang diukur adalah keputusan (target yang dipilih, `command_pan`, state search), bukan gerak kepala aktual.

---

## 3. Skenario yang Diuji

### 3.1. Skenario Perilaku (S1–S4)

| Skenario | Deskripsi | Posisi | Durasi | Timeline |
|---|---|---|---|---|
| **S1** | Satu pembicara di depan robot | A di 0° | 60 s | A bicara 5–15 s, 25–35 s, 45–55 s |
| **S2** | Dua pembicara bergantian di dalam FoV | A di −20°, B di +20° | 60 s | A 5–13 s → B 18–26 s → A 31–39 s → B 44–52 s |
| **S3** | Pembicara di luar kamera | A di 0° (diam), B di +70° | 60 s | B bicara 5–11 s, 25–31 s, 45–51 s |
| **S4** | Bicara tumpang tindih | A di −20°, B di +20° | 60 s | A 5–15 s, B 10–20 s (overlap 10–15 s); B 30–40 s, A 35–45 s (overlap 35–40 s) |

Jarak semua posisi: **1,5 m** dari robot. FoV kamera: **±39°** (HFoV 78°). Posisi +70° berada di luar pandangan kamera saat robot menghadap depan.

### 3.2. Skenario Uji Sistem (SA)

| Skenario | Tujuan | Status |
|---|---|---|
| **SA1** | Stabilitas jangka panjang (10 menit, tidak ada crash/error) | Dijalankan 30 Nov (V, AV), 2 Des (AV+D), 3 Des (AV+D) |
| **SA2** | Deteksi bicara (VAD) — speech vs. nonspeech | Dijalankan 2 Des (hening) |
| **SA4** | Akurasi DoA pada berbagai sudut (0°, ±30°, ±60°, ±90°) | Skenario CSV disiapkan, belum dijalankan lengkap |
| **SA7** | Biaya komputasi V vs. AV | Dijalankan 1 Des (5 run, lengkap dengan recap) |
| **SA11** | Cocktail party (2 LS bersamaan, P1+P3) | Skenario CSV disiapkan |

---

## 4. Inventaris Run Lengkap

### 4.1. Fase Eksplorasi (24–25 November 2026)

| Run | Kondisi | Skenario | Data Tersedia | Catatan |
|---|---|---|---|---|
| `20261124_AV_CAL_t1` | AV | Kalibrasi | events | Uji kalibrasi awal |
| `20261124_AV_S1_t1` | AV | S1 | events | Percobaan pertama, belum ada gaze_metrics |
| `20261125_V_S1_t1` | V | S1 | events, resources | Tanpa gaze_metrics CSV |
| `20261125_V_S1_t2` | V | S1 | events, resources, timeline | Tanpa gaze_metrics CSV |
| `20261125_AV_S1_t1` | AV | S1 | **gaze (227)**, events, resources, bag | Trial 1 dengan data lengkap |
| `20261125_AV_S1_t2` | AV | S1 | **gaze (177)**, events, resources, bag | Trial 2 |
| `20261125_AV_S1_t3` | AV | S1 | **gaze (139)**, events, resources, bag | Trial 3 |
| `20261125_AV-NS_S1_t1` | AV-NS | S1 | **gaze (260)**, events, resources, bag | Fusion tanpa search |
| `20261125_AV-NS_S1_t2` | AV-NS | S1 | **gaze (368)**, events, resources, bag | Fusion tanpa search |

**Jumlah baris gaze_metrics** (dalam kurung) menunjukkan jumlah siklus keputusan yang terekam.

### 4.2. Uji Stabilitas SA1 (30 November 2026)

| Run | Kondisi | Durasi | gaze_metrics | resources | bag | Catatan |
|---|---|---|---|---|---|---|
| `20261130_V_SA1_t1` | V | 600 s (10 menit) | **4.536 baris** | Ya | Ya | Stabil, 0 error, 0 node mati |
| `20261130_AV_SA1_t1` | AV | 600 s (10 menit) | **3.495 baris** | Ya | Ya | Stabil, 0 error, 0 node mati |
| `20261130_AV_SA1manual_t1` | AV | — | — | Ya | Ya | Manual test |

**Hasil SA1:** Kedua kondisi berjalan 10 menit tanpa crash. Node BRONE tidak ada yang mati. Ini memenuhi kriteria SA1 (stabilitas jangka panjang).

### 4.3. Uji Biaya Komputasi SA7 (30 November – 1 Desember 2026)

| Run | Kondisi | Durasi | Adegan | gaze_metrics | Catatan |
|---|---|---|---|---|---|
| `20261130_V_SA7_t1` | V | 70 s | Tanpa orang | **539 baris** | 7,53 siklus/s |
| `20261130_AV_SA7_t1` | AV | 70 s | Tanpa orang | **521 baris** | 7,39 siklus/s |
| `20261201_V_SA7duduk_t1` | V | 70 s | Tanpa orang | **537 baris** | — |
| `20261201_AV_SA7duduk_t1` | AV | 70 s | Ada orang | **428 baris** | 5,97 siklus/s |
| `20261201_V_SA7orang_t1` | V | 35 s | Ada orang | **252 baris** | 6,08 siklus/s |
| `20261201_V_SA7tutup_t1` | V | 300 s (5 menit) | Kamera tertutup | **2.235 baris** | 7,38 siklus/s |
| `20261201_AV_SA7tutup_t1` | AV | 300 s (5 menit) | Kamera tertutup | **2.226 baris** | 7,35 siklus/s |

**Hasil SA7 (ringkasan):**

| Metrik | V | AV | Selisih |
|---|---|---|---|
| CPU BRONE (kamera tertutup) | 410,4% | 420,2% | +9,8 poin (+2,4%) |
| RAM BRONE | 1.353 MB | 1.518 MB | +165 MB |
| Latensi median | 116,3 ms | 118,0 ms | +1,7 ms |
| FPS median | 8,60 | 8,47 | −1,5% |
| Laju gaze (ada orang) | 6,08 siklus/s | 5,97 siklus/s | −1,8% |

**Kesimpulan SA7:** Audio murah (mic + DoA hanya 5,3–5,9% CPU). Beban utama ada di visi (YOLO + MediaPipe ≈ 350–400% CPU ≈ 4 core). Kehadiran orang lebih berpengaruh (−19%) dibanding penambahan audio (−1,8%).

### 4.4. Uji Skenario S1 — Satu Pembicara (2 Desember 2026)

Run solo (satu orang di depan robot, bicara sungguhan):

| Run | Kondisi | gaze_metrics | bag | Catatan |
|---|---|---|---|---|
| `20261202_V_S1solo_t1` | V | **427 baris** | Ya | — |
| `20261202_V_S1solo_t2` | V | **370 baris** | Ya | — |
| `20261202_V_S1solo_t3` | V | **414 baris** | Ya | — |
| `20261202_AV_S1solo_t1` | AV | **422 baris** | Ya | — |
| `20261202_AV_S1solo_t2` | AV | **392 baris** | Ya | — |
| `20261202_AV_S1solo_t3_DIBATALKAN` | AV | — | — | Dibatalkan (hanya events + resources) |

**3 trial V + 2 trial AV** berhasil direkam dengan data lengkap untuk S1.

### 4.5. Uji Skenario S3 — Pembicara di Luar Kamera (1–4 Desember 2026)

| Run | Kondisi | Data | Catatan |
|---|---|---|---|
| `20261201_AV_S3_t1` | AV | events saja | Percobaan awal |
| `20261203_AV_S3_t1` | AV | events saja | — |
| `20261203_AV_S3_t3` | AV | events saja | — |
| `20261203_AV_S3_t4` | AV | events, resources, bag | Trial dengan data lebih lengkap |
| `20261204_AV_S3_t1` | AV | events, resources, bag | — |
| `20261204_AV_S3_t1.1` | AV | events, resources, bag | Pengulangan |
| `20261204_AV+D_S3_t1` | AV+D | events, resources, bag | Dengan dwell |
| `20261204_AV+D_S3_t1.1` | AV+D | events, resources, bag | Pengulangan dengan dwell |
| `20261204_AV_S3_t--gui` | AV | events saja | Uji GUI |

**Catatan penting S3:** Tidak ada run S3 yang memiliki `gaze_metrics.csv` yang dikonversi ke CSV. Data perilaku (VAD, DoA, search state, command_pan) ada di dalam bag (.mcap) tetapi belum diekstrak. Robot duduk sehingga kepala tidak menoleh; yang bisa dinilai hanya apakah `audio_search_active` aktif dan `command_pan` menunjuk ke arah B (+70°).

### 4.6. Uji Lainnya

| Run | Kondisi | Catatan |
|---|---|---|
| `20261202_V_BASE_t1` | V | Baseline tanpa orang |
| `20261202_SA2_hening_t1` | — | Uji VAD: keheningan (bag tersedia) |
| `20261202_AV+D_SA1_t1` | AV+D | Uji stabilitas SA1 dengan dwell |
| `20261203_AV+D_SA1_t1` | AV+D | Uji stabilitas SA1 dengan dwell (ulang) |
| `20261203_AV_S1_t1` | AV | S1 (events saja) |
| `20261203_AV_S1_t3` | AV | S1 (events saja) |
| `20261206_AV_S1_t1.1` | AV | S1 terbaru (belum ada events/CSV) |

### 4.7. Data Pendukung

| Lokasi | Isi |
|---|---|
| `data/baseline/idle_resources.csv` | CPU/RAM sistem tanpa node BRONE (baseline idle, 296 s) |
| `data/reports/partA_summary.csv` | Ringkasan komputasi SA1 dan SA7 (1 baris per run) |
| `data/reports/20261125_S1/` | Laporan S1 fase eksplorasi |
| `data/reports/figures/` | Figur hasil |
| `data/recap/20261201_recap_SA7.md` | Rekap lengkap SA7 dengan tabel perbandingan |
| `data/auto_logs/` | Log otomatisasi (`brone_auto.sh`) semua run |
| `data/scenarios/` | Definisi skenario CSV (S1–S4, SA2, SA4, SA11) |
| `data/scenarios/voices/` | Klip WAV untuk loudspeaker (uji SA dengan LS) |
| `data/scenarios/noise/` | Klip derau untuk SA2 |

---

## 5. Format Data per Run

Setiap run yang lengkap menghasilkan struktur berikut:

```
data/runs/<YYYYMMDD>_<KONDISI>_<SKENARIO>_t<N>/
├── events.csv              # Timestamp aba-aba skenario (epoch_sec, event)
├── real_audio_params.yaml  # Snapshot parameter audio saat run
├── csv/
│   ├── gaze_metrics.csv    # 1 baris JSON per siklus gaze (36+ kolom)
│   ├── resources.csv       # CPU/RAM per detik per node
│   ├── decisions.jsonl     # (sejak 6 Des) narasi keputusan per tick
│   └── [audio_cue.csv]     # (dari bag) DoA, VAD, confidence per frame audio
├── bag/
│   └── *.mcap              # ROS 2 bag (semua topik)
└── explain.md              # (sejak 6 Des) kronologi perubahan keputusan
```

### 5.1. Kolom `gaze_metrics.csv`

| Kolom | Satuan | Keterangan |
|---|---|---|
| `timestamp_sec` | detik | Sejak rekaman mulai |
| `ai_latency_ms` | milidetik | Waktu proses 1 siklus gaze |
| `fps` | frame/detik | Laju pemrosesan |
| `error_px` | piksel | Jarak wajah target ke pusat frame (320×240) |
| `is_on_target` | bool | Wajah target ≤ 16 px dari pusat frame |
| `gaze_shifting_time_ms` | milidetik | Waktu ganti target → stabil di pusat |
| `command_pan` / `command_tilt` | radian | Perintah posisi servo |
| `actual_pan` / `actual_tilt` | radian | Posisi servo terukur |
| `participants` | JSON array | Per orang: id, norm_x, score, is_speaking, visual_speech, audio_speech, azimuth_deg |
| `audio_mode` | string | `off` / `fusion` / `fusion_search` |
| `audio_active` | bool | Ada cue bicara yang valid pada frame ini |
| `audio_direction_deg` | derajat | Arah DoA sumber suara |
| `audio_matched_any` | bool | Suara cocok dengan orang terlihat |
| `audio_n_matched` | integer | Jumlah orang yang cocok |
| `audio_search_active` | bool | Pencarian suara sedang aktif |
| `audio_search_state` | string | `idle` / `turning` / `dwell` |
| `audio_search_lock_deg` | derajat | Arah yang dikunci search |
| `head_azimuth_deg` | derajat | Arah kepala (frame badan) |
| `target_id` | integer | YOLO track ID target yang ditatap |
| `hysteresis_enabled` | bool | Hysteresis aktif |
| `hyst_blocked` | bool | Target terbaik ditahan oleh hysteresis |
| `talk_speaking` / `talk_active` | bool | Status dialog robot |

---

## 6. Ringkasan Kuantitatif Data yang Terkumpul

### 6.1. Total Run

| Kategori | Jumlah Run | Dengan gaze_metrics | Dengan bag (.mcap) |
|---|---|---|---|
| Fase eksplorasi (24–25 Nov) | 9 | 5 | 5 |
| SA1 — Stabilitas (30 Nov) | 3 | 2 | 2 |
| SA7 — Komputasi (30 Nov – 1 Des) | 7 | 7 | 5 |
| S1 — Satu pembicara (2 Des) | 6 | 5 | 5 |
| S3 — Luar kamera (1–4 Des) | 9 | 0 | 5 |
| Lainnya (SA2, AV+D, baseline) | 9 | 0 | 1 |
| **Total** | **43** | **19** | **23** |

### 6.2. Total Siklus Keputusan Terekam

| Fase/Skenario | Kondisi | Jumlah Trial | Total Baris gaze_metrics |
|---|---|---|---|
| Eksplorasi S1 | AV | 3 | 543 |
| Eksplorasi S1 | AV-NS | 2 | 628 |
| SA1 Stabilitas | V | 1 | 4.536 |
| SA1 Stabilitas | AV | 1 | 3.495 |
| SA7 Komputasi | V | 4 | 3.563 |
| SA7 Komputasi | AV | 3 | 3.175 |
| S1 Solo | V | 3 | 1.211 |
| S1 Solo | AV | 2 | 814 |
| **Total** | | **19** | **17.965** |

### 6.3. Data per Kondisi

| Kondisi | Run dengan gaze_metrics | Total siklus | Skenario yang tercakup |
|---|---|---|---|
| **V** | 8 | 9.310 | SA1, SA7, S1 |
| **AV** | 9 | 8.027 | SA1, SA7, S1 |
| **AV-NS** | 2 | 628 | S1 |
| **AV+D** | 0 | 0 | S3 (data di bag, belum diekstrak) |

---

## 7. Keterbatasan Data yang Diambil

1. **Robot duduk:** Semua run dijalankan tanpa `init`, sehingga servo tidak bergerak. Metrik gerak fisik (ToT sebenarnya, waktu sampai on-target, anggukan) **tidak dapat dihitung**. Yang terukur adalah keputusan algoritma (`target_id`, `command_pan`, skor FIS, state search).

2. **DoA belum terkalibrasi penuh:** Mic berada di dalam badan robot. Galat rata-rata DoA ±58° pada pengujian awal. Parameter `mic_array_yaw_offset_deg` disesuaikan bertahap (180 → 170 → 150), dan `band_high_hz` diturunkan dari 4000 ke 2500 Hz untuk menghindari aliasing spasial. Pada run AV, arah suara bisa salah sehingga search menoleh ke arah yang keliru.

3. **S3 tanpa gaze_metrics CSV:** Semua 9 run S3 hanya memiliki events.csv dan sebagian bag. Data perilaku audio search ada di bag tetapi belum diekstrak ke CSV. Analisis S3 memerlukan `bag_to_csv.py` atau `explain_run.py`.

4. **S2 dan S4 belum dijalankan:** Skenario dua pembicara bergantian (S2) dan tumpang tindih (S4) belum ada run-nya di `data/runs/`. Skenario CSV (`S2.csv`, `S4.csv`) sudah disiapkan.

5. **S5 dan S6 belum ada:** Cocktail party (S5) dan peralihan cepat (S6) belum didefinisikan dalam file skenario.

6. **Hysteresis belum diuji di robot:** `TargetSelector` sudah diimplementasikan dan lulus unit test, tetapi belum ada run dengan `hysteresis_enabled=true`. SA8 (kalibrasi δ dan τ_h) belum dijalankan.

7. **Bagian B (uji peserta) belum dimulai:** Membutuhkan SA1–SA9 Pass terlebih dahulu.

8. **Uji derau (SA4 pada N1–N3) belum dijalankan:** Skenario CSV untuk berbagai sudut sudah ada, tetapi belum ada run dengan loudspeaker babble.

---

## 8. Konfigurasi Sistem Saat Pengambilan Data

Konfigurasi kunci yang berlaku selama pengambilan data:

| Parameter | Nilai | Lokasi |
|---|---|---|
| Kamera | Logitech Brio, HFoV 78°, 320×240, exposure manual 150 | `brone_gaze_node.py` |
| Model deteksi | YOLO11s, confidence 0,4 | `brone_gaze_node.py` |
| Pose estimation | MediaPipe Holistic, refine landmarks | `brone_gaze_node.py` |
| Frame skip | Proses setiap 2 frame | `process_every_n_frames` |
| Mic array | ReSpeaker XVF3800, 4 mic, radius 45,5 mm | `real_audio_params.yaml` |
| Sample rate | 16.000 Hz, frame 1.024 sampel | `real_audio_params.yaml` |
| Speech band | 300–2.500 Hz (diturunkan dari 4.000 untuk anti-aliasing) | `band_low_hz`, `band_high_hz` |
| VAD threshold | 4 dB di atas noise floor | `vad_snr_threshold_db` |
| Min DoA confidence | 0,5 | `min_doa_confidence` |
| Audio match tolerance | 15° | `audio_match_tolerance_deg` |
| Pan limit | ±70° | `pan_limit_deg` |
| EMA skor FIS | α = 0,2 | `alpha_score` |
| Hysteresis | Nonaktif (default) | `hysteresis_enabled` |

---

## 9. Kronologi Pengambilan Data

| Tanggal | Kegiatan | Jumlah Run |
|---|---|---|
| **24 Nov** | Uji coba pertama: kalibrasi dan S1 dengan AV. Pipeline rekaman divalidasi. | 2 |
| **25 Nov** | S1 secara sistematis: 3× AV, 2× V, 2× AV-NS. Pertama kali gaze_metrics terekam lengkap. | 7 |
| **30 Nov** | SA1 (stabilitas 10 menit: V dan AV) dan SA7 (biaya komputasi: V dan AV). Prosedur otomatis `run_partA_auto.sh`. | 5 |
| **1 Des** | SA7 lanjutan: 5 run dengan variasi adegan (duduk/orang/kamera tertutup). Percobaan pertama S3 (AV). Rekap SA7 ditulis. | 7 |
| **2 Des** | S1 solo (3× V, 2× AV); uji SA2 keheningan; percobaan AV+D untuk SA1. | 9 |
| **3 Des** | S3 (3× AV); SA1 AV+D ulang; S1 AV. Skrip uji tidak lagi mengirim `init` (robot tetap duduk). | 6 |
| **4 Des** | S3 (2× AV, 2× AV+D) dengan bag dan resources. Fitur `--audio-only` ditambahkan. | 5 |
| **6 Des** | S1 AV terbaru. Fitur `explain.md` dan `decisions.jsonl` ditambahkan. | 1 |

**Total: 43 run** dalam 8 hari pengambilan data.

---

## 10. Kesimpulan Status Data

**Data yang sudah cukup untuk analisis:**
- **SA1 (stabilitas):** V dan AV masing-masing 10 menit, 0 crash → **Pass**.
- **SA7 (komputasi):** 7 run dengan perbandingan V vs. AV pada adegan sama → **Pass** (audio hanya +2,4% CPU, +165 MB RAM, −1,8% laju gaze).
- **S1 (satu pembicara):** 3 trial V + 2 trial AV (+ 3 AV eksplorasi) → cukup untuk perbandingan awal.

**Data yang masih perlu diekstrak/dilengkapi:**
- **S3 (luar kamera):** 9 run ada tetapi gaze_metrics belum diekstrak dari bag. Perlu `bag_to_csv.py`.
- **S2 dan S4:** Belum ada run sama sekali.
- **SA4 (akurasi DoA):** Skenario CSV siap, belum dijalankan.
- **SA8 (kalibrasi hysteresis):** Belum dijalankan.
- **Uji derau (N1–N3):** Belum dijalankan.
- **Bagian B (uji peserta):** Belum dimulai.
