# Skenario dan Test Case Pengujian — BRONE Gaze (Bagian A)

*Diperbarui 30 November 2026*

Dokumen ini berisi **apa saja yang diuji di Bagian A** (uji sistem tanpa peserta), sampai level test case yang dapat diulang. Dokumentasi utama evaluasi, termasuk konteks penelitian, desain keseluruhan, **Bagian B (uji peserta)**, dan analisis, ada di `SYSTEM EVALUATION_DOCUMENTATION.md`. Tabel bersama (kondisi, skenario S1–S6, posisi, tingkat derau, metrik, dan daftar SA) **identik** di kedua dokumen. Kalau salah satu diubah, ubah juga yang lain.

Bagian **E. Hasil** di setiap SA dikosongkan dan diisi setelah pengujian. Nilai dalam kurung siku `[…]` adalah placeholder yang belum diputuskan; jangan diisi angka karangan.

Sumber aturan: `active/brone_core/scripts/brone_gaze_node.py` (FIS v1 yang berjalan: 7 input, 12 aturan), `real_audio_params.yaml`, dan skrip di `tools/`.

---

## 1. Bentuk dokumen pengujian

| Dokumen | Fungsi | Lokasi untuk BRONE |
|---|---|---|
| Test Plan | Rencana dan cakupan keseluruhan pengujian | Bagian 2 dokumen ini (Bagian A); desain keseluruhan di `SYSTEM EVALUATION_DOCUMENTATION.md` |
| Test Scenario | Situasi atau kondisi yang ingin diuji | Bagian 4 (SA1–SA11) |
| Test Case | Prosedur spesifik yang dapat diulang | Bagian 4 (TC-… di setiap SA) |
| Test Log / Test Report | Hasil aktual dan kesimpulan | Bagian E setiap SA + folder `data/runs/<RUN>/` |
| State Machine Diagram | State robot dan syarat perpindahannya | Lampiran A |
| Sequence Diagram | Urutan komunikasi antar modul | Lampiran B |

---

## 2. Test Plan Bagian A

### 2.1 Tujuan
Bagian A menguji sistem tanpa peserta untuk:
1. memastikan sistem stabil dan tahan terhadap masukan hilang (SA1, SA6);
2. mengukur deteksi bicara dan lokalisasi suara pada berbagai tingkat derau (SA2–SA4, SA11);
3. memastikan perilaku menoleh ke suara di luar FoV (SA5);
4. mengukur biaya komputasi (SA7);
5. mengunci parameter hysteresis dan menguji kering protokol Bagian B (SA8, SA9);
6. membandingkan keempat konfigurasi 2 × 2 pada S1–S6 (SA10).

### 2.2 Kondisi eksperimen (faktorial audio × hysteresis)

| Kode | Audio (`audio_mode`) | Hysteresis | Dipakai di |
|---|---|---|---|
| **V** | `off` | tidak | Bagian A |
| **V+H** | `off` | ya (δ, τ_h) | Bagian A, Bagian B (Kondisi A) |
| **AV** | `fusion_search` | tidak | Bagian A |
| **AV+H** | `fusion_search` | ya (δ, τ_h) | Bagian A, Bagian B (Kondisi B) |

- **Hysteresis (H):** target baru hanya diterima bila skornya melebihi skor target sekarang sebesar **δ** dan keunggulan itu bertahan selama **τ_h** detik. Nilainya dikunci di SA8.
- **Konfigurasi diagnostik (di luar desain 2 × 2):** **AV-NS** = `audio_mode:=fusion`. Audio hanya menandai orang yang terlihat sebagai pembicara, tanpa menoleh ke suara di luar FoV. Boleh dipakai untuk memisahkan efek fusi dari efek search.
- **Status implementasi (30 Nov 2026):** H sudah diimplementasikan sebagai `TargetSelector` (`active/brone_core/scripts/target_selector.py`), dengan parameter `hysteresis_enabled` (default `false` = perilaku lama), `hysteresis_delta` (δ, satuan skor FIS), dan `hysteresis_hold_sec` (τ_h). FIS tidak diubah. Unit test lulus; **belum terpasang di NUC dan belum diuji di robot**. Menjalankan: `brone_session.sh <V|AV> <Sx> <t> --hyst <δ> <τ_h>` atau `brone_auto.sh <Sx>.csv --conds "V V+H AV AV+H" --hyst <δ> <τ_h>`. Setiap baris `gaze_metrics` mencatat `hysteresis_enabled`, `hysteresis_delta`, `hysteresis_hold_sec`, `hyst_blocked`, `hyst_challenger_id`, dan `target_id`.

### 2.3 Skenario S1–S6 (dipakai bersama Bagian A dan Bagian B)

| Kode | Skenario | Posisi | Yang diukur | Timeline |
|---|---|---|---|---|
| S1 | Satu pembicara | P2 | ToT, gaze lag | `data/scenarios/S1.csv` |
| S2 | Bergantian di dalam FoV | P1, P3 | Ketepatan target, gaze lag, ToT | `S2.csv` |
| S3 | Pembicara di luar FoV | P2 diam, P4 atau P5 bicara | Keberhasilan menoleh, waktu sampai on-target | `S3.csv` (P5) |
| S4 | Bicara tumpang tindih | P1, P3 | Ketepatan target saat overlap, perpindahan semu | `S4.csv` |
| S5 | Cocktail party (opsional) | P1–P3 + LS babble | Ketepatan target | [belum ada] |
| S6 | Peralihan cepat, berbasis naskah | P1–P3 | Gaze lag, perpindahan semu per menit | [belum ada] |

Definisi S4 diambil dari timeline di repo (dua pembicara tumpang tindih). Cocokkan dengan Protokol Evaluasi sebelum dipakai.

### 2.4 Posisi P1–P5

| Posisi | Sudut (dari robot) | Jarak | Keterangan |
|---|---|---|---|
| P1 | −20° | 1,5 m | Di dalam FoV, kiri robot |
| P2 | 0° | 1,5 m | Di dalam FoV, depan |
| P3 | +20° | 1,5 m | Di dalam FoV, kanan robot |
| P4 | −70° | 1,5 m | Di luar FoV, kiri robot |
| P5 | +70° | 1,5 m | Di luar FoV, kanan robot |

Konvensi sudut dilihat dari robot: 0° = depan, negatif = **kiri robot**, positif = **kanan robot**. FoV kamera ±39° (HFOV 78°). Nilai dikunci 30 November 2026 (sama dengan timeline S1–S4 di repo); ditandai lakban sesuai Denah Lakban Uji.

### 2.5 Tingkat derau N0–N3

| Kode | Kondisi | Sumber | Level |
|---|---|---|---|
| N0 | Ruang tenang | — | Tanpa derau tambahan; diukur dan dicatat, [… dBA] |
| N1 | Derau ringan | LS babble | 45 dBA (SNR ≈ +15 dB) |
| N2 | Derau sedang | idem | 55 dBA (SNR ≈ +5 dB) |
| N3 | Derau berat | idem | 60 dBA (SNR ≈ 0 dB) |

Level derau diukur dengan dB meter (pembobotan A) di posisi kepala robot; SNR dihitung terhadap bicara ±60 dBA pada 1,5 m. Babble = rekaman keramaian (banyak orang bicara bersamaan); file derau [belum dipilih, mis. MUSAN atau NOISEX-92]. Semua level dicatat di `data/calibration/calibration_notes.txt`. LS derau diputar lewat `scenario_player.py --sink`, dan tidak boleh lewat speaker robot.

### 2.6 Lingkungan dan perangkat
- **Robot:** ROBOTIS OP3 (BRONE), kepala pan/tilt, Logitech BRIO (HFOV 78°), reSpeaker XVF3800 4 mic di badan belakang leher (`mic_mount:=body`).
- **Komputer:** NUC12WSHi7, Ubuntu 24.04, ROS 2 Jazzy; semua node di NUC. Jetson hanya untuk layar wajah dan tidak dibutuhkan di Bagian A.
- **Ruangan:** dalam ruangan, pencahayaan tetap (exposure manual 150).
- **Data per run:** `data/runs/<YYYYMMDD>_<KONDISI>_<SKENARIO>_t<N>/` berisi `info.txt`, `events.csv`, `resources.csv`, `bag/`, `csv/` (`gaze_metrics.csv`, `joint_states.csv`, `audio_cue.csv`, `rosout.csv`).

### 2.7 Definisi metrik

| Metrik | Definisi | Sumber |
|---|---|---|
| Galat sudut | Selalu melingkar: `((estimasi − acuan + 180) mod 360) − 180` | — |
| MAE / RMSE DoA | Rata-rata \|galat\| / akar rata-rata galat² per sudut dan tingkat derau | `audio_cue.csv` |
| Bias DoA | Rata-rata galat bertanda | idem |
| Akurasi ±8° / ±15° | % frame bicara dengan \|galat\| ≤ 8° / ≤ 15° | idem |
| Latensi DoA | Onset suara (`events.csv`) → frame pertama dengan `is_speech` dan \|galat\| ≤ 15°; dilaporkan median dan P95 | `audio_cue.csv` + `events.csv` |
| TPR / FPR VAD | % frame `is_speech` saat bicara / saat tidak bicara | `audio_cue.csv` |
| On target | Wajah target ≤ 16 px dari tengah gambar 320×240 (`is_on_target`) | `gaze_metrics.csv` |
| ToT | % siklus di jendela bicara seorang pembicara di mana target = pembicara itu **dan** on target | `gaze_metrics.csv` + `events.csv` |
| Ketepatan target | % siklus saat ada pembicara di mana target = pembicara | idem |
| Gaze lag | Onset bicara → target pertama kali = pembicara | idem |
| Waktu sampai on-target | Onset bicara → pertama kali on target pada pembicara | idem |
| Perpindahan semu | Pergantian target ke orang yang tidak sedang bicara, per menit | idem |
| Waktu mulai search | Onset bicara → `audio_search_active` pertama kali true | idem |
| Biaya komputasi | CPU (%) dan RAM (MB) per node, rata-rata setelah 5 s pertama | `resources.csv` |
| FPS / latensi gaze | `fps`, `ai_latency_ms` per siklus | `gaze_metrics.csv` |

Semua metrik di atas dihitung otomatis oleh `tools/analyze_runs.py <folder run>…` → `data/reports/runs_summary.csv` (satu baris per run, format panjang untuk ANOVA) dan `onsets.csv` (satu baris per giliran bicara). Target per siklus diambil dari kolom `target_id`; orang dipetakan ke pembicara (A, B, P1 …) bila `azimuth_deg`-nya ≤ 15° dari posisi pembicara di timeline (baris `pos`). Run sebelum 30 Nov tidak punya `target_id`; di sana dipakai orang dengan skor tertinggi (hanya tepat tanpa H).

### 2.8 Prosedur dasar menyalakan sistem (berlaku untuk semua SA yang memakai robot)

| Step | Action | Expected | Observation |
|---|---|---|---|
| 1 | Pastikan tidak ada node sisa (`pgrep -fa "op3_manager\|usb_cam\|brone_gaze\|gcc_phat\|state_machine"`) | Kosong | Terminal |
| 2 | `tools/brone_session.sh <KONDISI> <Sx> <t>` lalu `tmux attach -t brone` | Jendela per node, perintah terketik | — |
| 3 | `op3` | `Manager ready. Waiting for state_machine_node to trigger init...` | `op3` |
| 4 | `state`, lalu ketik **`init`** | `[BOOT] Sistem siap`, robot berdiri (action page 5) | Video |
| 5 | `cam`, `mic`, `doa` (konfigurasi AV) | `/image_raw`, `/audio/mic_array_raw`, `[AUDIO STATUS]` tanpa `GAGAL` | `ros2 topic hz` |
| 6 | `gaze` | `SUKSES: Head Module C++ Aktif.` dan `[AUDIO] audio_mode=…` | — |
| 7 | `res`, `rec`, `trig` | `>>> DATA RECORDING STARTED` | `rosout.csv` |

Tanpa `init`, op3_manager tidak menggerakkan servo walaupun gaze node melaporkan gerakan. Setelah `init`, CLI BOS tidak boleh disentuh sampai run selesai. Kondisi V ditulis `-p "audio_mode:='off'"` karena `off` tanpa kutip terbaca sebagai boolean. Alternatif otomatis: `tools/brone_auto.sh data/scenarios/<Sx>.csv --trials N --conds "…"`.

### 2.9 Urutan pelaksanaan dan status kesiapan

Urutan: SA1 → SA2 → SA3 → SA4 → SA11 → SA5 → SA6 → SA7 → **SA8 (kunci δ, τ_h)** → **SA9 (uji kering Bagian B)** → SA10.

| Butir | Status | Menghambat |
|---|---|---|
| Hysteresis (δ, τ_h) di kode | Sudah ada (default mati); belum terpasang di NUC | Semua konfigurasi +H, SA8, SA9, SA10 (sampai terpasang) |
| Timeline S5, S6 | Belum ada | SA8 (S6), SA10 |
| Level N1–N3 | Dikunci (45/55/60 dBA babble) | — |
| File derau babble dan LS kedua | Belum disiapkan | SA2, SA4, SA11, S5 |
| Kalibrasi DoA (yaw offset, urutan kanal) | Belum selesai | Semua konfigurasi AV |
| Sudut/jarak P1–P5 | Dikunci (±20°, 0°, ±70°, 1,5 m); lakban belum dipasang | — |

---

## 3. Daftar skenario Bagian A

| ID | Uji | Keluaran utama | Lulus | RQ |
|---|---|---|---|---|
| SA1 | Kestabilan runtime, 10 menit per konfigurasi | Node mati, error, tren RAM | Tidak ada node mati, RAM tidak naik terus | 3 |
| SA2 | VAD per tingkat derau (N0–N3): diam, bicara, bising non-bicara | % frame `is_speech`, TPR, FPR | N0: diam < 5%, bicara ≥ 70%, bising < 20% | 1 |
| SA3 | Kalibrasi offset, 7 sudut (−90° s.d. +90°) | Offset, status mirrored | Fit setelah kalibrasi ≈ +1·true + 0 | 1 |
| SA4 | Akurasi dan latensi DoA, 7 sudut × N0–N3 | MAE, RMSE, akurasi ±8°/±15°, bias, latensi (median, P95) | N0: \|galat\| ≤ 8°, RMSE ≤ 8° | 1 |
| SA5 | Menoleh ke suara di luar FoV (±70°) | Waktu mulai search, waktu on-target, bolak-balik | Search ≤ 1 s, arah ±15° | 1 |
| SA6 | Masukan hilang (mic dicabut 20 s, lensa ditutup 5 s) | Crash, perilaku, waktu pulih | Tidak crash, AV+H kembali seperti V+H | 3 |
| SA7 | Sumber daya komputasi (IDLE + 4 konfigurasi) | CPU, RAM, FPS, latensi, laju `/audio/cue` | FPS turun ≤ 10%, gaze ≥ 3 siklus/s | 3 |
| SA8 | Sapuan δ × τ_h pada S2 dan S6 | Perpindahan semu, waktu respons | Pasangan δ dan τ_h dikunci | 3 |
| SA9 | Uji kering Bagian B | Kelengkapan log, penanda giliran dan upaya ulang | Semua kolom terisi, sesi ≤ 75 menit | 2 |
| SA10 | Perbandingan 2 × 2 pada S1–S6 | ToT, ketepatan target, gaze lag, perpindahan semu | ANOVA berulang + Holm | 1, 3 |
| SA11 | DoA dua sumber bersamaan, N0 dan N3 | % frame ke tiap sumber, % arah "di antara" keduanya | Dilaporkan, tanpa batas lulus | 1 |

Kolom RQ mengikuti tabel SA asli. Nomornya **tidak cocok** dengan definisi RQ1–RQ3 di dokumen evaluasi; misalnya akurasi DoA (SA4) tertulis RQ1, padahal definisinya RQ2. Lihat "Keputusan terbuka" di `SYSTEM EVALUATION_DOCUMENTATION.md`.

---

## 4. Skenario pengujian

### SA1 — Kestabilan runtime

**A. Identitas**
| | |
|---|---|
| ID | SA1 |
| Tujuan | Membuktikan setiap konfigurasi berjalan 10 menit tanpa node mati, error, atau kebocoran memori |
| Modul | Semua node (op3, state, kamera, mic, DoA, gaze, rosbag) |
| Jenis | Integrasi, ketahanan |
| Prioritas | Tinggi (syarat SA lain) |

**B. Kondisi dan konfigurasi**
| | |
|---|---|
| Initial condition | Sistem menyala sesuai 2.8 |
| Environment | N0 |
| Test setup | Satu orang bergantian di P1–P3, bicara sesekali |
| Input | Gerak dan bicara bebas selama 10 menit |
| Precondition | Tidak ada node sisa dari run sebelumnya |
| Parameter | Durasi 600 s per konfigurasi; `resource_monitor.py` 1 s |

**Test case**: TC-SA1-V, TC-SA1-VH, TC-SA1-AV, TC-SA1-AVH.

**C. Prosedur**
| Step | Action | Expected | Observation |
|---|---|---|---|
| 1 | Nyalakan sistem (2.8), mulai `res` dan `rec` | Merekam | — |
| 2 | Biarkan berjalan 600 s dengan input bebas | Semua node tetap hidup | `pgrep` setiap 60 s |
| 3 | Hentikan rekaman, konversi `bag_to_csv.py` | `rosout.csv` terbentuk | — |

**D. Kriteria**
- Pass: tidak ada node mati; tidak ada baris `rosout` level ERROR/FATAL selain saat start; slope RAM per node ≈ 0 (naik < [5 MB/10 menit]).
- Failure: node keluar, `[… GAGAL]` berulang, atau RAM naik terus.
- Timeout: 600 s.

**E. Hasil**
| TC | Node mati | Error (x) | ΔRAM 10 menit (MB) | Status | Evidence |
|---|---|---|---|---|---|
| TC-SA1-V | | | | | |
| TC-SA1-VH | | | | | |
| TC-SA1-AV | | | | | |
| TC-SA1-AVH | | | | | |

---

### SA2 — VAD per tingkat derau

**A. Identitas**: SA2 · Deteksi bicara (`is_speech`) pada N0–N3 · `gcc_phat_node` · Fungsional, performa · Tinggi.

**B. Kondisi**: mic + DoA berjalan (gaze dan op3 tidak perlu); sumber bicara dan derau dari LS di P2, 1,5 m; `vad_snr_threshold_db` 4,0, `noise_floor_warmup_sec` 1,5.

**Test case** (3 masukan × 4 tingkat derau = 12)
| TC | Masukan | N |
|---|---|---|
| TC-SA2-Nk-DIAM | Tanpa bicara 20 s | N0–N3 |
| TC-SA2-Nk-BICARA | Rekaman bicara 20 s | N0–N3 |
| TC-SA2-Nk-BISING | Bising non-bicara (musik/kipas) 20 s | N0–N3 |

**C. Prosedur**: `ros2 bag record /audio/cue`; putar masukan dengan `scenario_player.py --sink`, yang mencatat onset/offset di `events.csv`; konversi dengan `bag_to_csv.py`; hitung TPR/FPR per TC.

**D. Kriteria**: Pass di N0: diam < 5%, bicara ≥ 70%, bising < 20% frame `is_speech`. N1–N3 dilaporkan sebagai kurva TPR/FPR terhadap derau, tanpa batas lulus.

**E. Hasil**
| N | Diam (% is_speech) | Bicara (TPR %) | Bising (FPR %) | Status |
|---|---|---|---|---|
| N0 | | | | |
| N1 | | | | — |
| N2 | | | | — |
| N3 | | | | — |

---

### SA3 — Kalibrasi offset DoA

**A. Identitas**
| | |
|---|---|
| ID | SA3 |
| Tujuan | Menentukan `mic_array_yaw_offset_deg` dan apakah urutan kanal terbalik (mirrored) |
| Modul | `real_mic_array_node`, `gcc_phat_node` |
| Jenis | Fungsional (kalibrasi) |
| Prioritas | Tinggi (syarat SA4, SA5, SA10–SA11 dan semua konfigurasi AV) |

**B. Kondisi dan konfigurasi**
| | |
|---|---|
| Initial condition | Mic dan DoA berjalan, gaze dan op3 tidak perlu |
| Environment | N0 |
| Test setup | LS memutar rekaman bicara, 1,5 m, setinggi kepala robot |
| Input | Bicara kontinu 12 s per sudut |
| Precondition | `real_audio_params.yaml` dicadangkan sebelum diubah |
| Parameter | `calibrate_doa.py --angles=-90,-60,-30,0,30,60,90 --secs 12 --min-conf 0.3` |

**Test case**: TC-SA3-01 … TC-SA3-07 = −90°, −60°, −30°, 0°, +30°, +60°, +90°.

**C. Prosedur**
| Step | Action | Expected | Observation |
|---|---|---|---|
| 1 | Jalankan `calibrate_doa.py … --current-yaw <nilai sekarang> --tag before` | Meminta sumber di −90° | — |
| 2 | Letakkan LS di sudut yang diminta (+90 = **kanan robot**), tekan Enter | `true X measured Y std Z conf C frames N` | `doa_calib_*_before.csv` |
| 3 | Ulangi untuk 7 sudut | Fit `measured = ±1·true + offset` | Terminal |
| 4 | Bila fit −1 (mirrored): set `raw_channel_indices: [0, 3, 2, 1]`, restart mic dan DoA, ulangi 1–3 | Fit menjadi +1 | — |
| 5 | Pasang offset yang diusulkan, restart `gcc_phat_node` | — | `real_audio_params.yaml` |
| 6 | Ulangi 1–3 dengan `--tag after` | Fit ≈ +1·true + 0 | `doa_calib_*_after.csv` |

**D. Kriteria**
- Pass: fit `after` = +1·true dengan \|offset\| ≤ [3°]; setiap sudut ≥ 30 frame valid.
- Failure: sudut dilewati (frame < 10), atau fit masih −1 setelah urutan kanal dibalik.

**E. Hasil**
| Tahap | Slope | Offset (°) | RMS residu (°) | Mirrored | Status | Evidence |
|---|---|---|---|---|---|---|
| before | | | | | | |
| after | | | | | | |

Catatan: run 25 Nov (`before`) dilakukan dengan label kiri/kanan tertukar. Data itu tidak dipakai, tapi menunjukkan indikasi mirrored.

---

### SA4 — Akurasi dan latensi DoA

**A. Identitas**: SA4 · Akurasi dan latensi DoA, 7 sudut × N0–N3 · `gcc_phat_node` · Performa · Tinggi.

**B. Kondisi**: SA3 Pass; LS bicara di 7 sudut (seperti SA3), derau N0–N3 dari LS kedua di [posisi]; tiap sel 12 s.

**Test case**: TC-SA4-Nk-θ untuk k = 0…3 dan θ ∈ {−90, −60, −30, 0, +30, +60, +90} (28 TC).

**C. Prosedur**: putar bicara dengan onset tercatat (`scenario_player.py`) supaya latensi bisa dihitung; rekam `/audio/cue`; hitung metrik 2.7 per sel.

**D. Kriteria**
- Pass (N0): \|galat\| ≤ 8° di setiap sudut dan RMSE ≤ 8°.
- N1–N3: MAE, RMSE, akurasi ±8°/±15°, bias, latensi median/P95 dilaporkan.
- Batas pakai gaze: \|galat\| ≤ 15° (`audio_match_tolerance_deg`).

**E. Hasil** (satu tabel per N)
| θ | MAE | RMSE | Akurasi ±8° | Akurasi ±15° | Bias | Latensi median (ms) | P95 (ms) |
|---|---|---|---|---|---|---|---|
| −90° … +90° | | | | | | | |

---

### SA5 — Menoleh ke suara di luar FoV

**A. Identitas**
| | |
|---|---|
| ID | SA5 |
| Tujuan | Membuktikan kepala menoleh ke pembicara di luar FoV (P4 −70°, P5 +70°) |
| Modul | Audio, FIS, motor (`pan_search_toward_audio`) |
| Jenis | Integrasi |
| Prioritas | Tinggi |

**B. Kondisi dan konfigurasi**
| | |
|---|---|
| Initial condition | Robot berdiri, kepala 0°, target P2 |
| Test setup | P2 diam (terlihat), pembicara di P4 atau P5 |
| Input | Memanggil 3× selama 6 s (`S3.csv`; versi P4 = sudut dicerminkan) |
| Precondition | SA3 Pass |
| Parameter | `audio_search_gain` 0,08, `audio_cue_timeout_sec` 0,5 s, batas pan ±1,4 rad |

**Test case**: TC-SA5-P4 dan TC-SA5-P5, masing-masing di AV dan AV+H; V dan V+H sebagai kontrol (tidak boleh menoleh).

**C. Prosedur**
| Step | Action | Expected | Observation |
|---|---|---|---|
| 1 | Trigger, P2 diam | Target P2 | — |
| 2 | Pembicara di P4/P5 mulai | AV: `[AUDIO SEARCH] Menoleh ke suara di ±70` | `audio_search_active`, `audio_direction_deg` |
| 3 | Kepala berputar sampai pembicara masuk FoV | Search berhenti, target pindah | Gaze lag |
| 4 | Panggilan berikutnya | Tidak ada search baru (pembicara sudah terlihat) | Jumlah search |

**D. Kriteria**
- Pass: search mulai ≤ 1 s setelah onset; `audio_direction_deg` dalam ±70 ± 15°; V/V+H: `command_pan` tetap dalam ±10° dari P2.
- Failure: tidak menoleh, menoleh ke arah salah (> 15°), atau bolak-balik > 2×.
- Timeout: 1 s (search), [5 s] (target), [20 s] (on-target).
- **Prediksi menurut aturan (FIS v1, tanpa H):** search ±0,1 s setelah onset, target berpindah ±2,4 s setelah onset, on-target ±15 s setelah onset karena gain tracking kecil pada ±3,5 siklus/s. Risiko yang sudah teramati di robot: jeda bicara > 0,5 s menghentikan search, lalu tracking menarik kepala kembali ke target lama.

**E. Hasil**
| TC | Konfigurasi | Search mulai (s) | Arah (°) | Target (s) | On-target (s) | Bolak-balik (x) | Status |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

---

### SA6 — Masukan hilang

**A. Identitas**: SA6 · Ketahanan terhadap mic dicabut dan kamera tertutup · semua node · Ketahanan · Tinggi.

**B. Kondisi**: AV+H (dan AV sampai H tersedia); P2 bicara periodik; parameter `no_audio_timeout_sec` 2,0 di mic node.

**Test case**
| TC | Gangguan | Expected (menurut kode) |
|---|---|---|
| TC-SA6-MIC | Kabel USB XVF3800 dicabut 20 s, lalu dipasang lagi | Tidak ada crash; `[MIC GAGAL]` di log; tanpa `/audio/cue` gaze berperilaku seperti V(+H); setelah dipasang, `[MIC OK]` dan audio aktif lagi (atau dicatat bila mic node harus di-restart) |
| TC-SA6-CAM | Lensa ditutup 5 s | Tidak ada crash; tidak ada deteksi → kepala diam di posisi terakhir (atau search bila ada suara di AV); tracking kembali setelah dibuka |

**C. Prosedur**: tandai mulai/selesai gangguan di jendela `mark`; rekam seperti biasa.

**D. Kriteria**: Pass bila tidak ada node yang mati, perilaku selama gangguan sesuai Expected, dan waktu pulih tercatat. Failure: crash, kepala bergerak liar, atau tidak pulih tanpa restart (dicatat sebagai temuan).

**E. Hasil**
| TC | Crash | Perilaku selama gangguan | Waktu pulih (s) | Perlu restart | Status |
|---|---|---|---|---|---|
| TC-SA6-MIC | | | | | |
| TC-SA6-CAM | | | | | |

---

### SA7 — Sumber daya komputasi

**A. Identitas**: SA7 · CPU, RAM, FPS, latensi, laju `/audio/cue` · Sistem · Performa · Tinggi.

**B. Kondisi**: NUC (spesifikasi di `data/system/nuc_env.txt`); `resource_monitor.py` 1 s; S1 60 s per konfigurasi.

**Test case**
| TC | Konfigurasi | Sumber data |
|---|---|---|
| TC-SA7-IDLE | Tanpa node BRONE, 5 menit | `data/baseline/idle_resources.csv` (`timeout -s INT 300 python3 tools/resource_monitor.py record --out …`) |
| TC-SA7-V / -VH / -AV / -AVH | Run S1 | `resources.csv`, `gaze_metrics.csv`, `audio_cue.csv` |

**D. Kriteria**
- Pass: FPS gaze turun ≤ 10% dari V ke AV(+H); gaze ≥ 3 siklus/s di semua konfigurasi; laju `/audio/cue` ≈ 15,6 Hz.
- Failure: gaze < 3 siklus/s; RAM naik terus.
- Tolerance: ±5% antar trial.

**E. Hasil**
| TC | CPU gaze (%) | CPU audio (%) | CPU total (%) | RAM (MB) | FPS | Latensi (ms) | `/audio/cue` (Hz) | Status |
|---|---|---|---|---|---|---|---|---|
| IDLE | | | | | — | — | — | |
| V | | | | | | | — | |
| V+H | | | | | | | — | |
| AV | | | | | | | | |
| AV+H | | | | | | | | |

Pengukuran 25 Nov (S1, AV, sebelum kalibrasi): ±3,5 keputusan gaze/s, latensi ±140 ms/frame, cue ±16 Hz.

---

### SA8 — Sapuan δ × τ_h

**A. Identitas**: SA8 · Memilih pasangan hysteresis untuk Bagian B · FIS + pemilih target · Kalibrasi parameter · Tinggi.

**B. Kondisi**: V+H dan AV+H; skenario S2 dan S6; kisi δ ∈ [0,01; 0,02; 0,04], τ_h ∈ [0,3; 0,6; 1,0 s] (placeholder); 3 trial per sel. Pembanding tanpa H (δ = 0, τ_h = 0) diambil dari run V dan AV di SA10. Perintah per sel: `brone_auto.sh data/scenarios/S2.csv --trials 3 --conds "V+H AV+H" --hyst <δ> <τ_h>`. Batas atas δ dipilih kecil karena output FIS v1 sempit: δ ≥ ±0,06 sudah menutup hampir semua perpindahan karena bicara.

**C. Prosedur**: jalankan setiap sel kisi; hitung perpindahan semu per menit dan gaze lag.

**D. Kriteria**: Pass bila satu pasangan dipilih yang meminimalkan perpindahan semu dengan gaze lag ≤ [batas], lalu dikunci dan dicatat untuk SA9, SA10, dan Bagian B.

**Catatan aturan FIS v1:** skor hanya berkisar ±0,38–0,51 untuk orang yang menghadap robot, dan pembicara di luar tengah gambar (0,433) kalah dari target di tengah (≈0,48). δ yang terlalu besar akan memperkuat efek "target tidak bisa direbut" ini.

**E. Hasil**
| δ \ τ_h | [0,3] | [0,6] | [1,0] |
|---|---|---|---|
| [0,01] | | | |
| [0,02] | | | |
| [0,04] | | | |

Isi tiap sel: perpindahan semu/menit · gaze lag (s). Pasangan terkunci: δ = [ ], τ_h = [ ].

---

### SA9 — Uji kering Bagian B

**A. Identitas**: SA9 · Menjalankan protokol Bagian B lengkap dengan rekan lab · Protokol, log · Prosedural · Tinggi.

**B. Kondisi**: Protokol, lembar log, dan peran sesuai `SYSTEM EVALUATION_DOCUMENTATION.md` (Bagian B); 3–4 rekan lab sebagai peserta; δ, τ_h dari SA8.

**C. Prosedur**: jalankan satu sesi kelompok penuh (brief → penempatan → Sesi 1 → kuesioner → Sesi 2 → kuesioner → debrief) dengan stopwatch per tahap.

**D. Kriteria**: Pass bila semua kolom lembar log terisi, setiap giliran bicara dan upaya ulang punya penanda di `events.csv`, setiap run punya folder data lengkap, dan total sesi ≤ 75 menit. Failure: kolom kosong, penanda hilang, atau sesi > 75 menit (protokol dipangkas lalu diulang).

**E. Hasil**
| Tahap | Rencana (menit) | Aktual (menit) | Masalah | Perbaikan protokol |
|---|---|---|---|---|
| | | | | |

---

### SA10 — Perbandingan 2 × 2 pada S1–S6

**A. Identitas**
| | |
|---|---|
| ID | SA10 |
| Tujuan | Mengukur efek audio, hysteresis, dan interaksinya terhadap atensi |
| Modul | Seluruh sistem |
| Jenis | Integrasi, eksperimen |
| Prioritas | Tinggi |

**B. Kondisi dan konfigurasi**
| | |
|---|---|
| Desain | 4 konfigurasi × S1–S6 × 3 trial per sel; urutan konfigurasi diputar per trial |
| Precondition | SA3 Pass, δ/τ_h terkunci (SA8), timeline S5/S6 tersedia |
| Pembicara | Rekan lab atau LS dengan rekaman (agar identik antar konfigurasi) |

**C. Prosedur**: per sel, nyalakan sistem (2.8) atau `brone_auto.sh data/scenarios/Sx.csv --trials 3 --conds "…"`, lalu konversi dengan `bag_to_csv.py`.

**D. Kriteria**
- Analisis: ANOVA berulang audio × hysteresis × skenario untuk ToT, ketepatan target, gaze lag, dan perpindahan semu, dengan koreksi Holm.
- Tidak ada batas lulus tunggal; hipotesisnya AV(+H) > V(+H) untuk ketepatan target dan ToT, dan +H < tanpa H untuk perpindahan semu.

**Perilaku yang diharapkan desain dan prediksi aturan (FIS v1, tanpa H)**
| S | Harapan desain | Prediksi menurut aturan |
|---|---|---|
| S1 | Stabil pada P2 di semua konfigurasi | On-target ±100% di semua konfigurasi |
| S2 | AV berpindah ke pembicara lebih cepat dan lebih sering dari V | Target **tetap pada pembicara pertama** di V dan AV: saat kepala menatap P1, P3 terlihat di pinggir gambar (`angle` ≈ 0,9) dengan skor 0,433, di bawah target di tengah (≈ 0,48) |
| S3 | Hanya AV menoleh ke P4/P5 | Hanya AV yang menoleh (lihat SA5) |
| S4 | Target tidak berkedip saat overlap; pindah ke pembicara tersisa | Target tetap pada pembicara pertama (alasan sama dengan S2) |
| S5, S6 | [setelah timeline ada] | [disimulasikan setelah timeline ada] |

Hasil yang sesuai prediksi aturan dicatat sebagai temuan tentang FIS v1, bukan kesalahan pengujian. Prediksi diperbarui bila FIS v2 diterapkan.

**E. Hasil**
| S | Konfigurasi | ToT (%) | Ketepatan target (%) | Gaze lag (s) | Perpindahan semu (/menit) | n trial |
|---|---|---|---|---|---|---|
| S1 … S6 | V / V+H / AV / AV+H | | | | | |

---

### SA11 — DoA dua sumber bersamaan

**A. Identitas**: SA11 · Perilaku DoA saat dua sumber aktif bersamaan · `gcc_phat_node` · Karakterisasi · Sedang.

**B. Kondisi**: dua LS memutar bicara berbeda secara bersamaan di [P1 dan P3] (dan pasangan [P2–P5]); N0 dan N3; 20 s per TC.

**Test case**: TC-SA11-N0-P1P3, TC-SA11-N3-P1P3, [TC-SA11-N0-P2P5, TC-SA11-N3-P2P5].

**C. Prosedur**: rekam `/audio/cue`; klasifikasikan setiap frame `is_speech` sebagai "sumber 1" (≤ 15° dari sumber 1), "sumber 2", "di antara" (di antara keduanya, > 15° dari masing-masing), atau "lain".

**D. Kriteria**: dilaporkan tanpa batas lulus. Hasil ini menjadi dasar asumsi perilaku S4/S5 (pada prediksi SA10, DoA saat overlap diasumsikan bergantian antar sumber).

**E. Hasil**
| TC | % sumber 1 | % sumber 2 | % di antara | % lain |
|---|---|---|---|---|
| | | | | |

---

## 5. Ringkasan hasil Bagian A (diisi setelah pengujian)

| ID | TC Pass | TC Fail | Inconclusive | Kesimpulan singkat |
|---|---|---|---|---|
| SA1 | | | | |
| SA2 | | | | |
| SA3 | | | | |
| SA4 | | | | |
| SA5 | | | | |
| SA6 | | | | |
| SA7 | | | | |
| SA8 | | | | δ = [ ], τ_h = [ ] |
| SA9 | | | | |
| SA10 | | | | |
| SA11 | | | | |

---

## Lampiran A — State machine gaze node (per siklus keputusan, FIS v1, tanpa H)

```mermaid
stateDiagram-v2
    [*] --> MENUNGGU_SYNC
    MENUNGGU_SYNC --> TRACKING: joint state valid + head module aktif
    TRACKING --> ON_TARGET: galat wajah ≤ 16 px
    ON_TARGET --> TRACKING: galat > 16 px
    ON_TARGET --> ANGGUK: stabil > 2 s dan belum mengangguk untuk target ini
    ANGGUK --> TRACKING: 1,0 s selesai (deteksi dilewati selama angguk)
    TRACKING --> TRACKING: skor orang lain > skor target (pindah target, reset angguk)
    TRACKING --> SEARCH: AV, ada suara, tidak cocok dengan orang terlihat
    ON_TARGET --> SEARCH: AV, ada suara, tidak cocok dengan orang terlihat
    SEARCH --> TRACKING: suara cocok dengan orang terlihat, atau cue > 0,5 s
    TRACKING --> DIAM: tidak ada orang terdeteksi
    DIAM --> TRACKING: orang terdeteksi
    DIAM --> SEARCH: AV, ada suara
```

Dengan H, transisi "pindah target" baru terjadi bila skor penantang > skor target + δ selama τ_h.

State machine robot (BOS, `state_machine_node.py`) di luar gaze: `BOOT → IDLE ("[BOOT] Sistem siap") → INIT (perintah init, berdiri, action page 5) → mode (talk / talkgaze / …) → STOP`.

## Lampiran B — Sequence diagram satu siklus (konfigurasi AV)

```mermaid
sequenceDiagram
    participant P as Pembicara
    participant MIC as real_mic_array_node
    participant DOA as gcc_phat_node
    participant CAM as usb_cam
    participant G as brone_gaze_node
    participant OP3 as op3_manager (head module)
    P->>MIC: suara
    MIC->>DOA: /audio/mic_array_raw (64 ms/frame)
    DOA->>G: /audio/cue (is_speech, direction_deg, confidence)
    CAM->>G: /image_raw
    G->>G: YOLO + MediaPipe, cocokkan arah suara ±15°
    G->>G: FIS (7 input, 12 aturan) → skor, EMA α 0,2, pilih target
    alt suara cocok dengan orang terlihat
        G->>OP3: /robotis/head_control/set_joint_states (tracking ke wajah target)
    else suara tidak cocok (AV)
        G->>OP3: set_joint_states (pan menuju arah suara, 8%/siklus)
    end
    OP3-->>G: /robotis/present_joint_states
    G->>G: publish /experiment/gaze_metrics (saat merekam)
```

## Lampiran C — Pemeriksaan fungsional pelengkap (di luar SA, opsional)

| Cek | Input | Expected menurut kode |
|---|---|---|
| Anggukan | Satu orang diam di tengah 10 s | Tepat 1 anggukan ±2 s setelah on-target; diulang hanya bila ID target berubah |
| Target hilang | Target keluar FoV, orang lain tetap | Target langsung pindah ke orang lain pada siklus berikutnya |
| Kamera kosong | Semua orang keluar FoV (V) | Kepala diam di posisi terakhir; tidak ada gerakan mencari |
