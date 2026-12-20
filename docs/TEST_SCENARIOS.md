# Skenario dan Test Case Pengujian — BRONE Gaze (Bagian A)

*Diperbarui 30 November 2026; desain disederhanakan 18 Desember 2026 (lihat catatan di bawah)*

**Catatan desain (18 Des 2026) — uji validasi fungsional, bukan eksperimen statistik.** Karena keterbatasan waktu dan jumlah orang, pengujian perilaku dipecah menjadi **Testing 1 (solo, Evan sendiri)** dan **Testing 2 (kelompok, 4 peran: target, distraktor visual, distraktor audio, noise)** — lihat `docs/SKENARIO_S1_S4.md`. Keduanya memvalidasi bahwa sistem berperilaku sesuai rancangannya (kriteria lulus/gagal), bukan menguji hipotesis untuk digeneralisasi. Konsekuensinya untuk dokumen ini:
- **Hysteresis (+H), SA8 (sapuan δ×τ_h), dan SA9/SA10 versi lama (2×2 pada S1–S6) tidak lagi dipakai.** Kondisi uji hanya **V** dan **AV**.
- S2–S6 digantikan oleh satu skenario gabungan `T2_combined.csv` (Testing 2). S1 tetap dipakai, dijalankan solo (Testing 1).
- SA1–SA7 tetap berlaku apa adanya, dijalankan solo sebagai bagian Testing 1.
- **SA11 dihentikan (18 Des 2026):** tidak ada kriteria lulus/gagal, tidak dirujuk di rumusan masalah, tujuan, maupun K-1–K-6 di dokumen skripsi, dan alasan awalnya (dasar asumsi SA10) sudah gugur karena SA10 sendiri dihentikan.
- **SA2 dan SA4 dipersempit ke N0 saja (18 Des 2026):** kriteria keberhasilan (K-2, akurasi DoA) hanya mensyaratkan N0. Pengukuran N1–N3 berstatus saran penelitian lanjutan (Bab 7), bukan kriteria wajib, dan dihentikan untuk Testing 1 ini.
- Bagian isi SA8/SA9/SA10/SA11 di bawah dibiarkan sebagai arsip/referensi (ditandai **[DIHENTIKAN]**), bukan dihapus, karena memuat alasan teknis yang masih relevan.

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
Bagian A (kini **Testing 1**, dijalankan solo) menguji sistem tanpa peserta lain untuk:
1. memastikan sistem stabil dan tahan terhadap masukan hilang (SA1, SA6);
2. mengukur deteksi bicara dan lokalisasi suara pada kondisi tenang N0 (SA2–SA4);
3. memastikan perilaku menoleh ke suara di luar FoV (SA5);
4. mengukur biaya komputasi (SA7).

~~5. mengunci parameter hysteresis dan menguji kering protokol Bagian B (SA8, SA9);~~
~~6. membandingkan keempat konfigurasi 2 × 2 pada S1–S6 (SA10).~~
**[DIHENTIKAN 18 Des 2026]** — lihat catatan desain di atas. Perbandingan V vs AV sekarang dilakukan langsung di Testing 2 (skenario gabungan), tanpa hysteresis dan tanpa ANOVA 2×2 S1–S6.

### 2.2 Kondisi eksperimen (V vs AV, tanpa hysteresis)

| Kode | Audio (`audio_mode`) | Dipakai di |
|---|---|---|
| **V** | `off` | Testing 1, Testing 2 |
| **AV** | `fusion_search` | Testing 1, Testing 2 |

- **Hysteresis dihentikan (18 Des 2026):** kode `TargetSelector` (`active/brone_core/scripts/target_selector.py`) tetap ada di repo dengan `hysteresis_enabled` default `false`, tapi **tidak dipakai** dalam desain uji ini. Tidak perlu `--hyst` di `brone_auto.sh`/`brone_session.sh`.
- **Konfigurasi diagnostik (opsional, di luar V/AV):** **AV-NS** = `audio_mode:=fusion`. Audio hanya menandai orang yang terlihat sebagai pembicara, tanpa menoleh ke suara di luar FoV. Boleh dipakai untuk memisahkan efek fusi dari efek search.

### 2.3 Skenario (Testing 1 dan Testing 2, sejak 18 Des 2026)

| Kode | Skenario | Posisi | Yang diukur | Timeline | Dipakai di |
|---|---|---|---|---|---|
| S1 | Satu pembicara (target solo) | P2 | ToT, gaze lag | `data/scenarios/S1.csv` | Testing 1 (solo) |
| T2 | Gabungan: target + distraktor visual + distraktor audio + noise | T=P2, DV=P1, DA=P5, N=P4 | Ketepatan target, tertarik ke DV/DA?, ToT, search salah arah | `data/scenarios/T2_combined.csv` | Testing 2 (kelompok) |

~~S2 (bergantian), S3 (luar FoV), S4 (tumpang tindih), S5 (cocktail party), S6 (naskah cepat)~~ **[DIGANTIKAN 18 Des 2026]** oleh T2 — definisi lama tetap tersimpan di `docs/SKENARIO_S1_S4.md` sebagai referensi, isinya sudah tercakup dalam satu skenario gabungan T2 (distraktor visual ≈ S2/S4, distraktor audio di luar FoV ≈ S3, noise latar ≈ S5).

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

**Urutan (sejak 18 Des 2026):** Testing 1 solo — SA1 → SA2 → SA3 → SA4 → SA5 → SA6 → SA7 → S1 (target solo) — lalu Testing 2 kelompok — T2 (V, AV). ~~SA8, SA9, SA10, SA11~~ **[DIHENTIKAN]**.

| Butir | Status | Menghambat |
|---|---|---|
| Level N1–N3 | Dikunci (45/55/60 dBA babble), tapi tidak lagi dipakai untuk SA2/SA4 (dipersempit ke N0) | — |
| Kalibrasi DoA (yaw offset, urutan kanal) | Belum selesai | Semua konfigurasi AV, Testing 2 |
| Sudut/jarak P1–P5 | Dikunci (±20°, 0°, ±70°, 1,5 m); lakban belum dipasang | — |

---

## 3. Daftar skenario Bagian A

| ID | Uji | Keluaran utama | Lulus | RQ |
|---|---|---|---|---|
| SA1 | Kestabilan runtime, 10 menit per konfigurasi | Node mati, error, tren RAM | Tidak ada node mati, RAM tidak naik terus | 3 |
| SA2 | VAD pada N0: diam, bicara, bising non-bicara | % frame `is_speech`, TPR, FPR | N0: diam < 5%, bicara ≥ 70%, bising < 20% | 1 |
| SA3 | Kalibrasi offset, 7 sudut (−90° s.d. +90°) | Offset, status mirrored | Fit setelah kalibrasi ≈ +1·true + 0 | 1 |
| SA4 | Akurasi dan latensi DoA, 7 sudut × N0 | MAE, RMSE, akurasi ±8°/±15°, bias, latensi (median, P95) | N0: \|galat\| ≤ 8°, RMSE ≤ 8° | 1 |
| SA5 | Menoleh ke suara di luar FoV (±70°) | Waktu mulai search, waktu on-target, bolak-balik | Search ≤ 1 s, arah ±15° | 1 |
| SA6 | Masukan hilang (mic dicabut 20 s, lensa ditutup 5 s) | Crash, perilaku, waktu pulih | Tidak crash, AV+H kembali seperti V+H | 3 |
| SA7 | Sumber daya komputasi (IDLE + V + AV) | CPU, RAM, FPS, latensi, laju `/audio/cue` | FPS turun ≤ 10%, gaze ≥ 3 siklus/s | 3 |
| ~~SA8~~ | ~~Sapuan δ × τ_h pada S2 dan S6~~ | — | **[DIHENTIKAN 18 Des 2026]** — hysteresis tidak dipakai | — |
| ~~SA9~~ | ~~Uji kering Bagian B~~ | — | **[DIHENTIKAN]** — diganti uji kering Testing 2 (satu sesi kelompok, lihat `SKENARIO_S1_S4.md`) | — |
| ~~SA10~~ | ~~Perbandingan 2 × 2 pada S1–S6~~ | — | **[DIHENTIKAN]** — diganti perbandingan V vs AV pada T2 (deskriptif, bukan ANOVA) | — |
| ~~SA11~~ | ~~DoA dua sumber bersamaan, N0 dan N3~~ | — | **[DIHENTIKAN 18 Des 2026]** — tidak ada kriteria lulus/gagal, tidak dirujuk di rumusan masalah/tujuan/K-1–K-6; alasan awalnya (dasar asumsi SA10) gugur bersama dihentikannya SA10 | — |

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

**Test case**: TC-SA1-V, TC-SA1-AV. ~~TC-SA1-VH, TC-SA1-AVH~~ [DIHENTIKAN — hysteresis tidak dipakai].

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

**E. Hasil (20 Des 2026)**
| TC | Node mati | Error (x) | ΔRAM 10 menit (MB) | Status | Evidence |
|---|---|---|---|---|---|
| TC-SA1-V | 0 | 0 | ≈ -8 (flat) | Pass | `data/runs/20261220_V_SA1_t1` |
| TC-SA1-AV | 0 | 0 | ≈ +22 (flat) | Pass | `data/runs/20261220_AV_SA1_t6` |

Catatan: mic/DoA node memang tidak berjalan di TC-SA1-V (`audio_mode: off` — sesuai desain kondisi V), bukan node mati. 5 percobaan lain hari ini (`20261220_AV_SA1_t1` s/d `t5`) bukan run SA1 valid — itu uji manual tanda `pan_offset_deg` (0/-20/+20°) dengan `duration_s` salah ketik 6000 dan dihentikan dini, jadi tidak dihitung.

---

### SA2 — VAD pada N0

**A. Identitas**: SA2 · Deteksi bicara (`is_speech`) pada N0 · `gcc_phat_node` · Fungsional, performa · Tinggi.

**Catatan (18 Des 2026):** dipersempit ke N0 saja — K-2 (akurasi DoA/VAD) hanya mensyaratkan N0; N1–N3 dihentikan untuk Testing 1 ini dan dicatat sebagai saran penelitian lanjutan (Bab 7), bukan kriteria wajib.

**B. Kondisi**: mic + DoA berjalan (gaze dan op3 tidak perlu); sumber bicara dan derau dari LS di P2, 1,5 m; `vad_snr_threshold_db` 4,0, `noise_floor_warmup_sec` 1,5.

**Test case** (3 masukan, N0 saja)
| TC | Masukan | N |
|---|---|---|
| TC-SA2-N0-DIAM | Tanpa bicara 20 s | N0 |
| TC-SA2-N0-BICARA | Rekaman bicara 20 s | N0 |
| TC-SA2-N0-BISING | Bising non-bicara (musik/kipas) 20 s | N0 |

**C. Prosedur**: `ros2 bag record /audio/cue`; putar masukan dengan `scenario_player.py --sink`, yang mencatat onset/offset di `events.csv`; konversi dengan `bag_to_csv.py`; hitung TPR/FPR per TC.

**D. Kriteria**: Pass di N0: diam < 5%, bicara ≥ 70%, bising < 20% frame `is_speech`.

**E. Hasil**
| N | Diam (% is_speech) | Bicara (TPR %) | Bising (FPR %) | Status |
|---|---|---|---|---|
| N0 | | | | |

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

**A. Identitas**: SA4 · Akurasi dan latensi DoA, 7 sudut × N0 · `gcc_phat_node` · Performa · Tinggi.

**Catatan (18 Des 2026):** dipersempit ke N0 saja — K-2 hanya mensyaratkan N0; N1–N3 dihentikan untuk Testing 1 ini dan dicatat sebagai saran penelitian lanjutan (Bab 7), bukan kriteria wajib.

**B. Kondisi**: SA3 Pass; LS bicara di 7 sudut (seperti SA3), N0 (ruang tenang, tanpa derau tambahan); tiap sel 12 s.

**Test case**: TC-SA4-N0-θ untuk θ ∈ {−90, −60, −30, 0, +30, +60, +90} (7 TC).

**C. Prosedur**: putar bicara dengan onset tercatat (`scenario_player.py`) supaya latensi bisa dihitung; rekam `/audio/cue`; hitung metrik 2.7 per sel.

**D. Kriteria**
- Pass (N0): \|galat\| ≤ 8° di setiap sudut dan RMSE ≤ 8°.
- Batas pakai gaze: \|galat\| ≤ 15° (`audio_match_tolerance_deg`).

**E. Hasil** (N0)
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

**Test case**: TC-SA5-P4 dan TC-SA5-P5, di AV; V sebagai kontrol (tidak boleh menoleh).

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

**B. Kondisi**: AV; P2 bicara periodik; parameter `no_audio_timeout_sec` 2,0 di mic node.

**Test case**
| TC | Gangguan | Expected (menurut kode) |
|---|---|---|
| TC-SA6-MIC | Kabel USB XVF3800 dicabut 20 s, lalu dipasang lagi | Tidak ada crash; `[MIC GAGAL]` di log; tanpa `/audio/cue` gaze berperilaku seperti V; setelah dipasang, `[MIC OK]` dan audio aktif lagi (atau dicatat bila mic node harus di-restart) |
| TC-SA6-CAM | Lensa ditutup 5 s | Tidak ada crash; tidak ada deteksi → kepala diam di posisi terakhir (atau search bila ada suara di AV); tracking kembali setelah dibuka |

**C. Prosedur**: tandai mulai/selesai gangguan di jendela `mark`; rekam seperti biasa.

**D. Kriteria**: Pass bila tidak ada node yang mati, perilaku selama gangguan sesuai Expected, dan waktu pulih tercatat. Failure: crash, kepala bergerak liar, atau tidak pulih tanpa restart (dicatat sebagai temuan).

**E. Hasil**
| TC | Crash | Perilaku selama gangguan | Waktu pulih (s) | Perlu restart | Status |
|---|---|---|---|---|---|
| TC-SA6-MIC | Tidak | `[MIC GAGAL]` TIDAK PERNAH muncul di log (0 baris ERROR sepanjang run); bukannya diam seperti V, `/audio/cue` tetap keluar dengan speech% naik dari ~0-9% ke 30-53% tepat di jendela cabut-colok (20261219_AV_SA6_t1, lihat `csv/rosout.csv`) | Tidak pulih sendiri dalam run itu maupun run berikutnya (t2, speech 40-72% sejak detik pertama) | Ya — perlu restart PipeWire (`wireplumber`/`pipewire`/`pipewire-pulse`) manual | **Fail** |
| TC-SA6-CAM | | | | | belum diuji |

**Temuan (19 Des 2026):** watchdog `real_mic_array_node._watchdog()` hanya mendeteksi dua kondisi gagal: stream berhenti total (`stream.active == False`) atau frame masuk tapi isinya nol semua (`zeros`, dalam `no_audio_timeout_sec`). Saat USB mic dicabut fisik, PipeWire ternyata tidak selalu menghasilkan salah satu dari dua kondisi itu — ada indikasi ia tetap mengalirkan data non-zero (kemungkinan transien elektrik dari kabel terputus, atau PipeWire diam-diam fallback ke sumber lain) yang lolos dari kedua pemeriksaan, sehingga `[MIC GAGAL]` tidak pernah ter-log padahal mic sedang gagal secara substansi. Data noisy itu juga memicu ulang bug noise-floor-collapse di `gcc_phat_node` (lihat [[sa5-doa-search-nuc13-19des]] kalau ada, atau analisis sesi 19 Des) yang sudah di-clamp sebagian tapi tidak dirancang untuk kasus "nyambung tapi isinya sampah". **Rekomendasi:** tambah pemeriksaan tingkat-sinyal (mis. RMS mendadak di luar rentang wajar, bukan cuma nol) di watchdog `real_mic_array_node`, bukan hanya di `gcc_phat_node`.

---

### SA7 — Sumber daya komputasi

**A. Identitas**: SA7 · CPU, RAM, FPS, latensi, laju `/audio/cue` · Sistem · Performa · Tinggi.

**B. Kondisi**: NUC (spesifikasi di `data/system/nuc_env.txt`); `resource_monitor.py` 1 s; S1 60 s per konfigurasi.

**Test case**
| TC | Konfigurasi | Sumber data |
|---|---|---|
| TC-SA7-IDLE | Tanpa node BRONE, 5 menit | `data/baseline/idle_resources.csv` (`timeout -s INT 300 python3 tools/resource_monitor.py record --out …`) |
| TC-SA7-V / -AV | Run S1 | `resources.csv`, `gaze_metrics.csv`, `audio_cue.csv` |

**D. Kriteria**
- Pass: FPS gaze turun ≤ 10% dari V ke AV; gaze ≥ 3 siklus/s di semua konfigurasi; laju `/audio/cue` ≈ 15,6 Hz.
- Failure: gaze < 3 siklus/s; RAM naik terus.
- Tolerance: ±5% antar trial.

**E. Hasil**
| TC | CPU gaze (%) | CPU audio (%) | CPU total (%) | RAM (MB) | FPS | Latensi (ms) | `/audio/cue` (Hz) | Status |
|---|---|---|---|---|---|---|---|---|
| IDLE | | | | | — | — | — | |
| V | | | | | | | — | |
| AV | | | | | | | | |

Pengukuran 25 Nov (S1, AV, sebelum kalibrasi): ±3,5 keputusan gaze/s, latensi ±140 ms/frame, cue ±16 Hz.

---

### SA8 — Sapuan δ × τ_h [DIHENTIKAN 18 Des 2026 — hysteresis tidak dipakai; dibiarkan sebagai arsip]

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

### SA9 — Uji kering Bagian B [DIHENTIKAN 18 Des 2026 — diganti uji kering Testing 2; dibiarkan sebagai arsip]

**A. Identitas**: SA9 · Menjalankan protokol Bagian B lengkap dengan rekan lab · Protokol, log · Prosedural · Tinggi.

**B. Kondisi**: Protokol, lembar log, dan peran sesuai `SYSTEM EVALUATION_DOCUMENTATION.md` (Bagian B); 3–4 rekan lab sebagai peserta; δ, τ_h dari SA8.

**C. Prosedur**: jalankan satu sesi kelompok penuh (brief → penempatan → Sesi 1 → kuesioner → Sesi 2 → kuesioner → debrief) dengan stopwatch per tahap.

**D. Kriteria**: Pass bila semua kolom lembar log terisi, setiap giliran bicara dan upaya ulang punya penanda di `events.csv`, setiap run punya folder data lengkap, dan total sesi ≤ 75 menit. Failure: kolom kosong, penanda hilang, atau sesi > 75 menit (protokol dipangkas lalu diulang).

**E. Hasil**
| Tahap | Rencana (menit) | Aktual (menit) | Masalah | Perbaikan protokol |
|---|---|---|---|---|
| | | | | |

---

### SA10 — Perbandingan 2 × 2 pada S1–S6 [DIHENTIKAN 18 Des 2026 — diganti perbandingan V vs AV deskriptif pada T2; dibiarkan sebagai arsip]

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

### SA11 — DoA dua sumber bersamaan [DIHENTIKAN 18 Des 2026 — tidak ada kriteria lulus/gagal, tidak dirujuk di rumusan masalah/tujuan/K-1–K-6; dibiarkan sebagai arsip]

**A. Identitas**: SA11 · Perilaku DoA saat dua sumber aktif bersamaan · `gcc_phat_node` · Karakterisasi · Sedang.

**B. Kondisi**: dua LS memutar bicara berbeda secara bersamaan di [P1 dan P3] (dan pasangan [P2–P5]); N0 dan N3; 20 s per TC.

**Test case**: TC-SA11-N0-P1P3, TC-SA11-N3-P1P3, [TC-SA11-N0-P2P5, TC-SA11-N3-P2P5].

**C. Prosedur**: rekam `/audio/cue`; klasifikasikan setiap frame `is_speech` sebagai "sumber 1" (≤ 15° dari sumber 1), "sumber 2", "di antara" (di antara keduanya, > 15° dari masing-masing), atau "lain".

**D. Kriteria**: dilaporkan tanpa batas lulus. Alasan awalnya adalah dasar asumsi perilaku S4/S5 pada prediksi SA10 (DoA saat overlap diasumsikan bergantian antar sumber) — alasan ini gugur karena SA10 sendiri sudah dihentikan.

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
