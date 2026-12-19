# Dokumentasi Evaluasi Sistem BRONE

*Diperbarui 30 November 2026 · dokumentasi utama evaluasi. Versi sebelumnya: "Rangkuman Dokumentasi BRONE — Serah Terima Akun" (24 November 2026, @Bery); isinya dipindah ke Lampiran.*

**Catatan desain (18 Des 2026) — disederhanakan menjadi uji validasi fungsional.** Karena keterbatasan waktu dan jumlah orang, pengujian perilaku kini dipecah menjadi **Testing 1 (solo, Evan sendiri)** dan **Testing 2 (kelompok, 4 peran: target, distraktor visual, distraktor audio, noise)**, satu skenario gabungan (`T2_combined.csv`) menggantikan seluruh S2–S6. Keduanya diposisikan sebagai **uji validasi** (sesuai paradigma DSR di Bagian 1) — membuktikan sistem berperilaku sesuai rancangannya — **bukan eksperimen statistik untuk generalisasi**. **Hysteresis (+H), SA8, SA9/SA10 versi lama (ANOVA 2×2), dan desain Bagian B multi-kelompok/Latin square tidak lagi dipakai**, bukan karena datanya kurang, tapi karena memang bukan itu tujuan evaluasi ini. Kondisi uji hanya **V** dan **AV**. Bagian 2 dan 4 di bawah sudah diperbarui mengikuti desain baru ini; bagian yang masih memuat isi lama ditandai **[ARSIP]**.

Dokumen ini adalah acuan utama evaluasi BRONE: konteks penelitian, desain evaluasi, ringkasan Bagian A, **Bagian B (uji peserta) secara lengkap**, analisis data, status implementasi, dan referensi sistem.

| Dokumen | Isi |
|---|---|
| `SYSTEM EVALUATION_DOCUMENTATION.md` (ini) | Dokumentasi utama: konteks, desain, ringkasan Bagian A, Bagian B lengkap, analisis, status, referensi sistem |
| `TEST_SCENARIOS.md` / `.tex` | Bagian A secara rinci: test case setiap SA, prosedur, kriteria lulus, dan tabel hasil |

Tabel bersama (kondisi, skenario S1–S6, posisi P1–P5, tingkat derau, metrik, dan daftar SA) **identik** di kedua dokumen. Kalau salah satu diubah, ubah juga yang lain. Nilai dalam kurung siku `[…]` adalah placeholder yang belum diputuskan; data hasil yang belum ada tidak boleh diisi angka karangan.

---

## 1. Konteks penelitian

Skripsi menambahkan cabang audio dan hysteresis ke sistem atensi visual BRONE milik Widana dan Setyawan (2026), lalu mengujinya dengan desain ablasi 2 × 2.

| Butir | Isi |
|---|---|
| Judul proposal | Penentuan Atensi Dinamis pada Robot Sosial Humanoid dalam Lingkungan Multi Manusia melalui Fusi Multimodal Visi dan Audio (Teknik Komputer, FILKOM UB) |
| Judul alternatif | Pengambilan Keputusan Atensi Dinamis Terhadap Kerumunan Manusia pada Robot Sosial Melalui Fusi Multimodal Visi dan Audio |
| Paradigma | Design Science Research, dengan evaluasi kuantitatif sebagai validasi utama |
| Baseline | Widana dan Setyawan (2026): visual saja (YOLO + MediaPipe + Mamdani FIS), ToT keseluruhan 46,09%, 3,89 FPS |
| Kontribusi | Cabang audio (VAD + DoA GCC-PHAT/SRP-PHAT pada reSpeaker XVF3800), fusi ke FIS, dan hysteresis untuk kestabilan target |
| Desain uji | **[Diperbarui 18 Des 2026]** V lawan AV saja (hysteresis dihentikan). Testing 1 solo (SA-series + S1) dan Testing 2 kelompok 4 peran (skenario gabungan T2) |
| Instrumen persepsi | RoSAS saja (Godspeed dan TPS-HRI sudah dilepas), diisi oleh 3 peserta non-target di Testing 2 |
| Batas pustaka | Bukti penelitian hanya terbitan ≤ 31 Desember 2020; yang lebih baru di daftar terpisah; dokumen teknis/manual sebagai bukti implementasi |

**Gap penelitian yang dipegang.** Baseline hanya memakai isyarat visual, sehingga tidak dapat menemukan pembicara di luar FoV dan tidak bisa membedakan siapa yang benar-benar berbicara di keramaian. Tinjauan atas makalah baseline juga mencatat tiga masalah: rumus Time-on-Target yang bermasalah, bukti yang tipis (4 peserta tanpa kondisi pembanding), dan spesifikasi FIS yang tidak dapat direproduksi. Skripsi ini menjawab celah itu dengan pembanding yang setara dan pengukuran persepsi yang terpisah dari metrik teknis.

**Pertanyaan penelitian.**

1. **RQ1:** apakah alokasi atensi audio-visual memperbaiki pemilihan target dibanding visual saja pada kondisi banyak orang dan bising?
2. **RQ2:** seberapa akurat dan cepat lokalisasi suara pada berbagai tingkat derau dan reverberasi?
3. **RQ3:** apakah perbaikan teknis terbaca sebagai responsivitas, kompetensi, dan kepercayaan yang lebih tinggi? (Ini tidak boleh diasumsikan.)

**Status bab.** Bab 3 (Metodologi) perlu ditulis ulang mengikuti desain 18 Des 2026: dua testing (solo + kelompok 4 peran) menggantikan enam kondisi uji S1–S6 dan desain faktorial audio × hysteresis. RQ3 (persepsi) kini diuji secara deskriptif dengan n=3 per kondisi (DV, DA, N), bukan ANOVA berulang/G*Power berdaya penuh; ini harus dilaporkan secara eksplisit sebagai keterbatasan metodologis, bukan disamarkan. Draf lama (Bab 1–7, desain 2×2+hysteresis) di Claude Doc "Writing - Multimodal robot attention system paper" sudah usang pada bagian metodologi dan harus direvisi ulang.

---

## 2. Desain evaluasi

### 2.1 Dua testing (desain 18 Des 2026)

| Testing | Isi | Pelaksana | Konfigurasi | Dokumen rinci |
|---|---|---|---|---|
| **1 — solo** | Stabilitas, audio (VAD, DoA), menoleh ke suara, masukan hilang, sumber daya (SA1–SA7), plus S1 (target tunggal) | Evan sendiri | V, AV | `TEST_SCENARIOS.md`, `SKENARIO_S1_S4.md` |
| **2 — kelompok** | Satu skenario gabungan (T2): target + distraktor visual + distraktor audio + noise, metrik teknis + kuesioner RoSAS (diisi 3 peserta non-target) | Evan + 3 orang | V, AV | `SKENARIO_S1_S4.md` bagian T2 |

Testing 2 bisa dimulai begitu kalibrasi DoA (SA3) selesai; tidak ada lagi prasyarat hysteresis/uji kering SA8–SA9.

**[ARSIP — desain lama, tidak dipakai]** Sebelumnya direncanakan Bagian A (uji sistem, faktorial V/V+H/AV/AV+H) dan Bagian B (uji peserta multi-kelompok, Kondisi A=V+H vs Kondisi B=AV+H, Latin square). Dihentikan 18 Des 2026 karena keterbatasan waktu dan jumlah orang.

### 2.2 Kondisi eksperimen (V vs AV, tanpa hysteresis)

| Kode | Audio (`audio_mode`) | Dipakai di |
|---|---|---|
| **V** | `off` | Testing 1, Testing 2 |
| **AV** | `fusion_search` | Testing 1, Testing 2 |

- **Hysteresis dihentikan (18 Des 2026):** `TargetSelector` (`active/brone_core/scripts/target_selector.py`) tetap ada di kode dengan `hysteresis_enabled` default `false`, tapi tidak dipakai dalam desain uji ini — tidak perlu `--hyst` di skrip otomasi.
- **Konfigurasi diagnostik (opsional, di luar V/AV):** **AV-NS** = `audio_mode:=fusion`. Audio hanya menandai orang yang terlihat sebagai pembicara, tanpa menoleh ke suara di luar FoV. Boleh dipakai untuk memisahkan efek fusi dari efek search.

### 2.3 Skenario (Testing 1 dan Testing 2)

| Kode | Skenario | Posisi | Yang diukur | Timeline | Dipakai di |
|---|---|---|---|---|---|
| S1 | Satu pembicara (target solo) | P2 | ToT, gaze lag | `data/scenarios/S1.csv` | Testing 1 |
| T2 | Gabungan: target + distraktor visual + distraktor audio + noise | T=P2, DV=P1, DA=P5, N=P4 | Ketepatan target, tertarik ke distraktor?, ToT, search salah arah | `data/scenarios/T2_combined.csv` | Testing 2 |

**[ARSIP]** S2 (bergantian), S3 (luar FoV), S4 (tumpang tindih), S5 (cocktail party), S6 (naskah cepat) digantikan oleh T2 — definisinya tetap di `docs/SKENARIO_S1_S4.md` sebagai referensi.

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

### 2.6 Definisi metrik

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

---

## 3. Testing 1 — solo (ringkasan)

Rincian setiap SA (identitas, kondisi, prosedur, kriteria, tabel hasil) ada di `TEST_SCENARIOS.md`.

| ID | Uji | Keluaran utama | Lulus | RQ |
|---|---|---|---|---|
| SA1 | Kestabilan runtime, 10 menit per konfigurasi (V, AV) | Node mati, error, tren RAM | Tidak ada node mati, RAM tidak naik terus | 3 |
| SA2 | VAD pada N0: diam, bicara, bising non-bicara | % frame `is_speech`, TPR, FPR | N0: diam < 5%, bicara ≥ 70%, bising < 20% | 1 |
| SA3 | Kalibrasi offset, 7 sudut (−90° s.d. +90°) | Offset, status mirrored | Fit setelah kalibrasi ≈ +1·true + 0 | 1 |
| SA4 | Akurasi dan latensi DoA, 7 sudut × N0 | MAE, RMSE, akurasi ±8°/±15°, bias, latensi (median, P95) | N0: \|galat\| ≤ 8°, RMSE ≤ 8° | 1 |
| SA5 | Menoleh ke suara di luar FoV (±70°) | Waktu mulai search, waktu on-target, bolak-balik | Search ≤ 1 s, arah ±15° | 1 |
| SA6 | Masukan hilang (mic dicabut 20 s, lensa ditutup 5 s) | Crash, perilaku, waktu pulih | Tidak crash, AV kembali seperti V | 3 |
| SA7 | Sumber daya komputasi (IDLE + V + AV) | CPU, RAM, FPS, latensi, laju `/audio/cue` | FPS turun ≤ 10%, gaze ≥ 3 siklus/s | 3 |
| S1 | Target tunggal (Evan sendiri), V vs AV | ToT, gaze lag, CPU/RAM | Dilaporkan, dasar Testing 2 | 1, 3 |

~~SA8 (sapuan δ×τ_h), SA9 (uji kering Bagian B lama), SA10 (2×2 pada S1–S6), SA11 (DoA dua sumber bersamaan)~~ **[DIHENTIKAN 18 Des 2026]** — SA8–SA10 digantikan oleh Testing 2; SA11 dihentikan karena tidak ada kriteria lulus/gagal dan tidak dirujuk di rumusan masalah/tujuan/K-1–K-6, dan alasan awalnya (dasar asumsi SA10) gugur bersama SA10. SA2 dan SA4 dipersempit ke N0 saja — N1–N3 dihentikan, dicatat sebagai saran penelitian lanjutan (Bab 7), bukan kriteria wajib.

Kolom RQ mengikuti tabel SA asli. Nomornya **tidak cocok** dengan definisi RQ1–RQ3 di dokumen evaluasi; misalnya akurasi DoA (SA4) tertulis RQ1, padahal definisinya RQ2. Lihat "Keputusan terbuka" di bawah.

**Urutan pelaksanaan:** SA1 → SA2 → SA3 → SA4 → SA5 → SA6 → SA7 → S1, lalu lanjut ke Testing 2.

**Penghambat saat ini:** file derau babble belum disiapkan, dan kalibrasi DoA belum selesai. Lihat Bagian 6.

---

## 4. Testing 2 — kelompok (4 peran)

*Desain 18 Des 2026, menggantikan Bagian B lama (multi-kelompok, V+H vs AV+H, Latin square). Isi lama diarsipkan di riwayat Git dokumen ini bila perlu dirujuk.*

### 4.1 Tujuan

**Testing 2 adalah uji validasi fungsional, bukan eksperimen statistik.** Sesuai paradigma Design Science Research (Bagian 1): tujuannya memverifikasi bahwa artefak (sistem AV) benar-benar mencapai tujuan rancangannya — memilih dan mempertahankan target yang tepat di tengah distraktor — bukan menguji hipotesis untuk digeneralisasi secara statistik ke populasi. Kriterianya adalah **lulus/gagal terhadap perilaku yang dirancang** (lihat 4.11), bukan nilai-p.

Dua hal yang divalidasi dengan kelompok 4 orang (Evan + 3):
1. apakah AV memilih dan menatap target lebih tepat daripada V, di tengah distraktor visual, distraktor audio di luar FoV, dan derau latar (validasi fungsional RQ1 — berhasil/gagal per kriteria di 4.11, dilaporkan juga sebagai angka deskriptif untuk konteks);
2. apakah perbedaan itu terbaca oleh peserta non-target sebagai robot yang lebih hangat, lebih kompeten, dan tidak lebih mengganggu (RoSAS, RQ3, n=3) — dilaporkan sebagai observasi awal yang mendukung atau tidak mendukung desain, bukan temuan yang digeneralisasi.

Kenaikan metrik teknis **tidak boleh** disimpulkan sebagai kenaikan persepsi atau kepercayaan; keduanya dilaporkan terpisah. RoSAS n=3 tidak diuji dengan Wilcoxon/TOST (itu untuk klaim statistik generalisasi, yang bukan tujuan Testing 2); skornya dilaporkan sebagai data pendukung validasi kualitatif.

### 4.2 Desain
- **Satu kelompok, dalam-kelompok (within-group):** kelompok yang sama menjalani Kondisi V dan Kondisi AV, pada skenario gabungan T2 (`data/scenarios/T2_combined.csv`).
- **Peran:** T (target, diisi Evan), DV (distraktor visual), DA (distraktor audio), N (noise). Lihat definisi lengkap di `docs/SKENARIO_S1_S4.md` bagian "T2 — Skenario gabungan".
- **Penyeimbangan urutan:** beberapa trial per kondisi; urutan kondisi diputar otomatis tiap trial oleh `brone_auto.sh --conds "V AV"` (sama seperti Testing 1).
- **Unit analisis:** peserta (DV, DA, N) untuk RoSAS, n=3 per kondisi; run (kondisi × trial) untuk metrik teknis.

### 4.3 Peserta
- **Jumlah:** 4 orang total: Evan (peran T) + 3 orang direkrut untuk DV, DA, N.
- **Kriteria inklusi:** usia ≥ 18 tahun, berbicara dan mendengar bahasa Indonesia tanpa hambatan.
- **Persetujuan:** informed consent tertulis, termasuk izin perekaman audio/video. Peserta boleh berhenti kapan saja tanpa alasan.
- **Izin:** izin etik FILKOM UB [menunggu]; izin pemakaian RoSAS [menunggu].

### 4.4 Ruang dan tata letak
- Posisi T=P2 (0°), DV=P1 (−20°, dalam kamera), DA=P5 (+70°, luar kamera), N=P4 (−70°) — sesuai `T2_combined.csv`, ditandai lakban sesuai Bagian 2.4.
- Tingkat derau ruang (N0, dBA) diukur di posisi robot setiap awal sesi dan dicatat di lembar log.
- Kamera dokumentasi eksternal (video) merekam untuk verifikasi; filenya disimpan terpisah dari data run.

### 4.5 Peran tim
- **Operator** (Evan, merangkap T): menyalakan sistem (Bagian 2.8 di `TEST_SCENARIOS.md`), menjalankan `brone_auto.sh`, dan berperan sebagai target dalam skenario.
- Dengan hanya 4 orang total, tidak ada fasilitator/pencatat terpisah — `scenario_player.py` memberi aba-aba otomatis dan mencatat `events.csv` sendiri.

### 4.6 Alur sesi (satu kelompok)

| Tahap | Isi |
|---|---|
| 0. Persiapan | Sistem dinyalakan; cek kamera, RMS mic, kalibrasi DoA (SA3 Pass); ukur N0 |
| 1. Brief dan persetujuan | Tujuan umum tanpa menyebut kondisi; consent; pembagian peran (DV, DA, N) dan posisi |
| 2. Latihan | Satu giliran latihan tanpa merekam, memastikan tiap peran paham aba-abanya (lihat instruksi per peran di `SKENARIO_S1_S4.md`) |
| 3. Run kondisi V | `brone_auto.sh data/scenarios/T2_combined.csv --trials 3 --conds "V AV"` menjalankan V dan AV bergantian otomatis |
| 4. Kuesioner setelah V | RoSAS oleh DV, DA, N |
| 5. Kuesioner setelah AV | RoSAS oleh DV, DA, N |
| 6. Debrief | Penjelasan kedua kondisi; pertanyaan terbuka [opsional] |

### 4.7 Skenario dan aba-aba giliran

Didefinisikan penuh di `docs/SKENARIO_S1_S4.md` bagian "T2 — Skenario gabungan". Timeline memakai label peran (T, DV, DA, N) sebagai nama "speaker" di `T2_combined.csv`, sehingga `events.csv` otomatis mencatat "T mulai", "DV mulai", dst.

### 4.8 Penanda dan upaya ulang

Sama seperti Testing 1/`brone_auto.sh`: `scenario_start`/`scenario_end` dan tiap giliran dicatat otomatis oleh `scenario_player.py` di `events.csv`. Trial gugur bila ada node yang mati atau interupsi dari luar; diulang sekali.

### 4.9 Lembar log sesi

Satu baris per run (kondisi × trial), diisi dari output `brone_auto.sh` dan folder `data/runs/<tanggal>_<V|AV>_T2_combined_t<N>/`.

### 4.10 Kuesioner RoSAS
- **Instrumen:** Robotic Social Attributes Scale (Carpinella dkk., 2017), 18 item dalam 3 subskala: Warmth, Competence, Discomfort (masing-masing 6 item), skala 1–9.
- **Waktu:** diisi oleh DV, DA, N setelah kondisi V dan setelah kondisi AV (n=3 per kondisi).
- **Bahasa:** terjemahan Indonesia [perlu diperiksa dan disetujui pembimbing; izin pemakaian menunggu].
- **Penyimpanan:** `data/questionnaire/rosas_responses.csv` dengan kolom `peserta_id, peran (DV/DA/N), kondisi, item_01 … item_18`.
- Godspeed dan TPS-HRI tidak dipakai lagi.
- **Catatan desain:** RoSAS di Testing 2 adalah instrumen validasi kualitatif (n=3), bukan instrumen uji hipotesis — dilaporkan sebagai rata-rata dan rentang per subskala untuk mendukung atau menantang desain, bukan untuk diuji signifikansinya.

### 4.11 Metrik dan kriteria validasi Testing 2

**Teknis (per run, definisi di Bagian 2.6):** ketepatan target (target = T?), ToT pada T, apakah kepala tertarik ke DV (distraksi visual) atau search salah arah ke DA, jumlah search yang dipicu DA.

**Kriteria lulus (validasi fungsional, bukan ambang statistik):**

| Perilaku yang divalidasi | Kriteria lulus | Kondisi |
|---|---|---|
| Target tidak tertarik ke distraktor visual (DV) murni isyarat gerak tanpa bicara | Target tetap = T selama DV melambai/menunjuk | V dan AV |
| AV tidak salah search ke distraktor audio (DA) di luar FoV saat T sudah di-engage | `audio_search_active` tidak terpicu signifikan oleh DA, atau pulih cepat ke T | AV |
| Sistem tahan terhadap derau latar (N) | VAD/FIS tidak mengambil keputusan salah akibat N, ToT pada T tidak runtuh | V dan AV |
| AV mengungguli V secara kualitatif | ToT dan ketepatan target pada AV ≥ V dalam skenario gabungan | Perbandingan V vs AV |

Hasil tiap kriteria dilaporkan **berhasil / gagal sebagian / gagal**, dengan angka pendukung (ToT %, jumlah search salah arah, dll.) sebagai bukti, bukan sebagai dasar uji signifikansi.

**Persepsi (per peserta per kondisi):** skor rata-rata subskala Warmth, Competence, dan Discomfort dari DV, DA, N — dilaporkan sebagai observasi pendukung (mendukung/tidak mendukung arah yang diharapkan), bukan hasil uji hipotesis.

### 4.12 Keselamatan dan privasi
- Kepala robot bergerak sendiri: peserta berdiri minimal [1 m] dari robot. Operator menghentikan gaze node (Ctrl+C) bila ada risiko; perintah `stop` mempertahankan pose terakhir.
- Data peserta memakai ID samaran; daftar nama dan formulir consent disimpan terpisah dari data run.
- Video dokumentasi hanya untuk verifikasi dan tidak dipublikasikan tanpa izin tertulis.

---

## 5. Analisis data

**Catatan paradigma (18 Des 2026):** Bagian 3 dan 4 adalah **uji validasi fungsional** (DSR), bukan eksperimen untuk generalisasi statistik. Analisis di bawah ini karenanya berbasis kriteria lulus/gagal terhadap perilaku yang dirancang (lihat 4.11), dengan angka deskriptif sebagai bukti pendukung — bukan uji hipotesis (ANOVA, Wilcoxon, TOST, G*Power), yang semuanya dihentikan dari desain 18 Des 2026 karena memang bukan itu tujuan evaluasinya.

- **Galat sudut** selalu dihitung melingkar: `((estimasi − acuan + 180) mod 360) − 180`.
- **Testing 1:** setiap SA dianalisis sesuai kriterianya di `TEST_SCENARIOS.md` — lulus/gagal per kriteria teknis (mis. MAE DoA ≤ 8°), dibandingkan V vs AV.
- **Testing 2, teknis:** dicocokkan terhadap kriteria validasi di 4.11 (target tidak tertarik distraktor, AV tidak salah search, tahan derau, AV ≥ V), dengan ToT/ketepatan target per trial sebagai bukti pendukung.
- **Testing 2, persepsi:** skor rata-rata dan rentang tiap subskala RoSAS per kondisi (n=3) dilaporkan sebagai observasi kualitatif yang mendukung atau menantang hasil validasi teknis — tidak diuji signifikansinya.
- **Ukuran sampel:** n=1 (Testing 1, solo) dan n=4/n=3 (Testing 2) adalah pilihan desain yang konsisten dengan tujuan validasi fungsional, bukan kekurangan yang perlu "ditambal" dengan uji statistik yang tidak didukung datanya. Tetap dicatat di laporan bahwa hasil ini tidak digeneralisasi ke populasi pengguna.
- **Aturan tafsir:** perbaikan metrik teknis dan perubahan skor RoSAS dilaporkan dan disimpulkan secara terpisah, keduanya sebagai bukti validasi fungsional/kualitatif, bukan bukti statistik.

---

## 6. Status implementasi dan temuan yang memengaruhi evaluasi

| Butir | Status | Dampak ke evaluasi |
|---|---|---|
| FIS | Robot menjalankan **FIS v1** (7 input, 12 aturan). FIS v2 (8 input, 16 aturan) masih rancangan dan belum diterapkan | Semua prediksi di `TEST_SCENARIOS.md` berbasis v1 dan diperbarui bila v2 diterapkan |
| Temuan FIS v1 | Orang diam di tengah gambar bernilai 0,485, pembicara di luar tengah (`angle` ≥ 0,3) bernilai 0,433. Target yang sedang ditatap hampir tidak bisa direbut pembicara lain di dalam FoV | Pada S2/S4 diprediksi tidak ada perpindahan target di V maupun AV. Konsisten dengan cacat v1 di Bagian 8.3 (aturan 12 selalu menyala, bukti tambahan bisa menurunkan skor) |
| Hysteresis (δ, τ_h) | Sudah diimplementasikan (`TargetSelector`, default mati, unit test lulus); **dihentikan dari desain uji 18 Des 2026** (keterbatasan waktu/orang), kode tetap ada tapi tidak dipakai | Tidak lagi menahan apa pun — V dan AV langsung dijalankan tanpa +H |
| Kalibrasi DoA | `mic_array_yaw_offset_deg` masih placeholder; run 25 Nov menunjukkan indikasi urutan kanal terbalik (mirrored) | Semua hasil AV belum valid sampai SA3 Pass |
| Gerak kepala | ±3,5 keputusan/s; gain tracking kecil, sehingga menoleh 70° ke pembicara bisa butuh > 10 s sampai on-target | Batas waktu on-target di SA5/SA10 perlu realistis |
| Search | Berhenti bila jeda bicara > 0,5 s; setelah itu tracking menarik kepala ke target lama | Risiko bolak-balik di S3 |
| Menjalankan sistem | `init` wajib dikirim setelah `[BOOT] Sistem siap` (tanpa itu servo tidak bergerak); V ditulis `-p "audio_mode:='off'"`; data run di `data/runs/` | Sudah tercantum di prosedur dasar (`TEST_SCENARIOS.md` 2.8) |
| Batasan kendali | Mode `fusion_search` menimpa perintah pan setelah tracking biasa, sehingga kendali kepala kedua lengan tidak identik | **Harus dilaporkan** |

---

## 7. Keputusan terbuka

| No | Keputusan | Pilihan / catatan |
|---|---|---|
| 1 | Jumlah peserta | **Diputuskan 18 Des 2026:** Testing 1 solo (Evan) + Testing 2 satu kelompok 4 orang. ~~[34] peserta, G*Power~~ dihentikan karena keterbatasan waktu/orang |
| 2 | Sudut dan jarak P1–P5 | **Diputuskan:** ±20°, 0°, ±70°, 1,5 m |
| 3 | Nilai δ, τ_h | ~~Dikunci di SA8~~ **[DIHENTIKAN]** — hysteresis tidak dipakai |
| 4 | Level N1–N3 dan file derau | **Level diputuskan:** N1 45, N2 55, N3 60 dBA babble. File derau belum dipilih |
| 5 | Definisi skenario perilaku | **Diputuskan 18 Des 2026:** S1 (Testing 1) + T2 gabungan (Testing 2), menggantikan S2–S6 |
| 6 | Penomoran RQ di tabel SA | Kolom RQ tabel SA tidak cocok dengan definisi RQ1–RQ3 di Bagian 1 (contoh: akurasi DoA tertulis RQ1, padahal definisinya RQ2) |
| 7 | Jumlah trial per sel | **Diputuskan:** 3 trial per kondisi, baik Testing 1 (S1) maupun Testing 2 (T2) |
| 8 | Node yang dijalankan ulang per run | `brone_auto.sh` menjalankan ulang gaze, DoA, dan perekaman tiap trial; op3/kamera tetap jalan — sudah berjalan seperti ini, tidak perlu diputuskan lagi |
| 9 | Urutan skenario antar kelompok | Tidak relevan lagi (hanya satu kelompok di Testing 2) |
| 10 | Penyamaran fasilitator | Tidak relevan lagi (tidak ada fasilitator terpisah) |
| 11 | Izin RoSAS dan izin etik FILKOM UB | Menunggu |
| 12 | Penerapan FIS v2 | Sebelum atau sesudah pengambilan data; menentukan versi FIS yang dilaporkan |

---

## 8. Referensi sistem

### 8.1 Peta sistem: node, paket, dan file

Cabang audio adalah satu-satunya jalur baru. `brone_gaze_node.py` dimodifikasi (8 baris diubah, 238 ditambahkan); selebihnya warisan. Diagram ditulis sebagai Mermaid agar ikut terbawa saat diekspor ke Markdown.

```mermaid
flowchart TD
  CAM["Logitech BRIO<br/>/dev/video0 640x480"] --> USBC["usb_cam_node_exe<br/>(warisan)"]
  MIC["reSpeaker XVF3800<br/>6 kanal @ 16 kHz"] --> PW["PipeWire 10-brone-xvf3800.conf"]
  PW -- "brone-mic-raw4 kanal 2-5" --> RMA["real_mic_array_node (baru)"]
  PW -- "brone-mic-xvf kanal 0" --> STT["brone-talk.service STT (warisan)"]
  RMA -- "/audio/mic_array_raw ~15,6 Hz" --> GCC["gcc_phat_node (baru)<br/>VAD adaptif + SRP-PHAT 2 derajat"]
  GCC -- "/audio/cue" --> GAZE["brone_gaze_node.py (dimodifikasi)<br/>YOLO11s + BoT-SORT, MediaPipe, FIS"]
  USBC -- "/image_raw" --> GAZE
  GAZE -- "/robotis/head_control/set_joint_states" --> OP3["op3_manager (warisan)"]
  OP3 -- "serial 2 Mbaud" --> SERVO["OpenCR + 18 servo Dynamixel"]
  OP3 -- "/robotis/present_joint_states" --> GAZE
  CLI["cli_command_node (BOS)"] --> SM["state_machine_node (BOS)"]
  SM -. "SetModule ke-1" .-> OP3
  GAZE -. "SetModule ke-2" .-> OP3
  GAZE -- "/experiment/gaze_metrics" --> BAG["rosbag2 (manual)"]
```

| Komponen | Lokasi | Status |
|---|---|---|
| `brone_gaze_node.py` | `brone_main_ws/src/brone_core/scripts/` | Dimodifikasi |
| `real_mic_array_node.py`, `gcc_phat_node.py` | `audio_gaze/` di `robotis_ws` | Baru |
| `AudioCue.msg` | `audio_gaze_msgs/msg/` | Baru |
| `10-brone-xvf3800.conf` | `~/.config/pipewire/pipewire.conf.d/` | Baru |
| `yolo11s.pt` | `robotis_ws/src/algo_gaze/algo_gaze/models/` (lintas-workspace) | Warisan |
| `state_machine_node.py`, `cli_command_node.py`, `brone_talk_monitor.py` | `brone_core/scripts/` | Warisan (BOS) |
| `op3_manager` | `brone_main_ws/install/op3_manager` (`robotis_controller.cpp` bertambalan) | Warisan |

**Catatan penting.**

- Service `set_present_ctrl_modules` dipanggil oleh dua node (state machine dan gaze).
- Mode `fusion_search` menimpa perintah pan setelah pelacakan biasa (fungsi `pan_search_toward_audio` di `brone_gaze_node.py`), sehingga kendali kepala kedua lengan eksperimen tidak identik. **Batasan ini harus dilaporkan.**
- Yang masih perlu dipastikan di robot: letak fisik BRIO, TTS di Jetson, dan isi `dxl_init_OP3.yaml`.

### 8.2 Flowchart alur kerja

Artefak "Alur Kerja BRONE" memuat empat diagram: arsitektur, logika per frame di `brone_gaze_node`, pipeline audio, dan alur eksperimen sampai data. Dua yang paling sering dipakai disalin di bawah.

#### Logika per frame (diringkas)

```mermaid
flowchart TD
  A(["Frame baru /image_raw"]) --> B{"Kepala siap, tidak mengangguk,<br/>giliran frame (skip 2)?"}
  B -- "tidak" --> X(["Abaikan frame"])
  B -- "ya" --> E["Resize 320x240, YOLO track person"]
  E --> F["Audio cue aktif: mode bukan off,<br/>is_speech, umur <= 0,5 s"]
  F --> H["MediaPipe per orang:<br/>proximity, angle, pointing, waving,<br/>body orientation, direct gaze"]
  H --> J["visual_speech (varians bibir)<br/>audio cocok bila selisih <= 15 derajat"]
  J --> L["FIS -> priority, EMA per ID (0,2)"]
  L --> M["Target = skor tertinggi"]
  M --> N["track_face_smooth -> set_joint_states"]
  N --> O{"Diam di deadband > 2 s?"}
  O -- "ya" --> P["Angguk sekali per target"] --> Q
  O -- "tidak" --> Q{"fusion_search, ada suara,<br/>tak ada orang cocok?"}
  Q -- "ya" --> R["pan_search_toward_audio"] --> S
  Q -- "tidak" --> S{"Trigger true?"}
  S -- "ya" --> T["Publish /experiment/gaze_metrics"]
```

#### Pipeline audio

Blok 1024 sampel × 4 kanal @ 16 kHz (64 ms, sekitar 15,6 Hz) → band RMS 300–4000 Hz kanal 0 → VAD (SNR > 4 dB di YAML, default kode 9 dB; warm-up 1,5 s) → SRP-PHAT grid 2° → bila confidence ≥ 0,3 pakai arah baru, selain itu arah terakhir → `/audio/cue`. Radius array 45,5 mm, c = 343 m/s. `mic_array_yaw_offset_deg` wajib dikalibrasi dengan `calibrate_doa.py`.

#### Alur eksperimen per run

`brone_session.sh KOND SKENARIO TRIAL` → `tmux attach -t brone` → cek `pactl` dan RMS per kanal (harus ≠ 0) → op3 (tunggu "Manager ready. Waiting for state_machine_node to trigger init...") → state (tunggu "[BOOT] Sistem siap", lalu ketik `init`; tanpa `init` servo tidak bergerak) → cam → mic + doa (AV, AV-NS) → gaze (tunggu "SUKSES: Head Module C++ Aktif.") → res → rec → trig → jalankan skenario → Ctrl+C di rec dan res, lalu `tmux kill-session -t brone` → `bag_to_csv.py data/runs/<RUN>` → `analyze_runs.py data/runs/<RUN>` (metrik) dan Run Analyzer (visual). Folder run: `data/runs/YYYYMMDD_KOND_S#_t#/` di repo (dulu `~/runs/`). Alternatif tanpa operator: `brone_auto.sh data/scenarios/S#.csv --conds "V V+H AV AV+H" --hyst <δ> <τ_h>`.

#### Parameter gerak kepala

Deadband |error| < 0,10 (±16 px); gain 0,03 + 0,17·|error| (maks 0,20); ramp 0,3 s setelah ganti target; EMA servo 0,30; batas pan ±1,4 rad; tilt naik 0,35 rad dan turun 0,8 rad dari posisi awal. On-target = wajah mentah ≤ 16 px dari tengah frame.

#### Celah yang tercatat di kode

**Hysteresis.** Sejak 30 Nov 2026 pemilihan target lewat `TargetSelector` (`target_selector.py`). Default mati: skor tertinggi langsung menang, identik dengan perilaku lama, dan peredam satu-satunya EMA α = 0,2. Bila `hysteresis_enabled:=true`, penantang harus unggul > δ selama τ_h detik; target yang hilang dari kamera tetap langsung diganti. `min_switch_delay = 1.0 s` masih dideklarasikan tetapi tidak dipakai.

### 8.3 FIS (Fuzzy Inference System)

FIS v2 adalah rancangan terbaru: 8 masukan, 16 aturan dalam 5 lapis, dengan mesin Mamdani yang sama dengan v1 (AND = min, OR = max, agregasi max, centroid). Semua angkanya berasal dari penyapuan ruang masukan, belum dari rosbag robot.

**FIS v1 (yang sekarang berjalan di robot).** 7 anteseden, 20 fungsi keanggotaan, 12 aturan, di `create_fuzzy_controller()` pada `brone_gaze_node.py`; identik di semua `audio_mode`. Ada empat cacat:

1. Aturan 12 (Far OR Close) selalu menyala dan menekan skor ke 0,067–0,635.
2. Aturan 4 dan 11 tidak pernah berpengaruh.
3. Menatap menyalakan Medium dan Low sekaligus, sehingga bukti tambahan bisa menurunkan skor sampai −0,229.
4. Audio hanya masuk sebagai bit `speech_status = visual OR audio`.

#### Masukan v2

| Masukan | Himpunan (segitiga) | Keterangan |
|---|---|---|
| proximity | Far [0,0,0.5], Mid [0,0.5,1], Close [0.5,1,1] | Luas bbox ÷ luas bbox terbesar |
| angle | Center [0,0,0.5], Mid [0,0.5,1], Edge [0.5,1,1] | \|x_tengah − 160\| ÷ 160 |
| audio_conf (baru) | None [0,0,0.35], Weak [0.2,0.5,0.8], Strong [0.6,1,1] | Keyakinan DoA bila selisih sudut ≤ toleransi, selain itu 0 |
| visual_speech, pointing_gesture, waving_gesture | No / Yes | Biner |
| body_orientation, direct_gaze | Away/Facing, Indirect/Direct | Biner |
| priority (keluaran) | Very_Low [0,0,0.20], Low [0.15,0.30,0.45], Medium [0.40,0.55,0.70], High [0.65,0.80,0.92], Very_High [0.88,1,1] | Digeser naik dari v1 |

#### Gerbang berlapis

- G2 = visual_speech No AND NOT audio_conf Strong
- G3 = G2 AND tanpa pointing dan waving
- G4 = G3 AND body Away AND gaze Indirect

Begitu lapis atas menyala, lapis di bawahnya padam.

| Lapis | Aturan | Keluaran |
|---|---|---|
| 1 — bicara terkonfirmasi | R1 visual_speech Yes; R2 audio_conf Strong | Very_High |
| 1 — demosi | R3 bicara AND Far; R4 bicara AND Edge; R5 bicara AND Away AND Indirect | High |
| 2 — bukti kuat tanpa bicara | R6 G2 AND Weak AND Direct; R7 G2 AND Weak AND Facing; R8 G2 AND pointing; R9 G2 AND waving | High |
| 3 — keterlibatan | R10 G3 AND Direct; R11 G3 AND Facing; R12 G3 AND Close AND Center | Medium |
| 4 — kehadiran | R13 G4 AND Close; R14 G4 AND Mid; R15 G4 AND Center | Low |
| 5 — nyaris tak relevan | R16 G4 AND Far | Very_Low |

#### Hasil verifikasi v1 → v2

| Metrik | v1 | v2 |
|---|---|---|
| Aturan tak berpengaruh | 2 | 0 |
| Tautologi | 1 | 0 |
| Pelanggaran monotonisitas | — | 0 dari 77.440 uji |
| Skor pembicara | 0,335–0,635 | 0,841–0,960 |
| Skor bukan pembicara | 0,067–0,560 | 0,067–0,790 (tidak lagi tumpang tindih, margin +0,051) |
| Delapan adu dua orang yang menentukan | 4/8 benar | 7/8 benar |

**Yang tetap tidak bisa diselesaikan FIS.** B7 (dua orang dalam 15°, audio_conf identik) dan keluarga D pada keyakinan penuh (DoA palsu dari pengeras suara). Penyelesaiannya ada di lapisan persepsi: toleransi lebih sempit, pemisahan sumber, atau klasifikasi sumber. Katalog Skenario menempatkan 31 dari 57 skenario di persepsi, 4 di pemilihan target, dan 6 di kendali kepala.

**Perubahan kode yang belum diterapkan.**

- `extract_cues()` menerbitkan `visual_speech` dan `audio_conf` secara terpisah.
- `create_fuzzy_controller()` menjadi 8 Antecedent, 16 Rule.
- CSV mengganti `Audio_Active` dengan `audio_conf`.
- Kondisi V dijalankan dengan memaksa `audio_conf = 0`.

---
## Lampiran B — Panduan Operasional (BRONE 1)

`BRONE_1_Panduan_Operasional.pdf` (sumber LaTeX .tex) menjawab "bagaimana menjalankannya". Versi terakhir v3.4, 23 halaman; nantinya akan digabung ke dokumen BOS utama. Disusun di percakapan "Main - BRONE operating system".

| Bagian | Isi |
|---|---|
| I — Orientasi | Cara kerja sistem secukupnya; dua pipeline sebagai dua lengan eksperimen; subbab BOS dan hubungannya dengan sistem audio-visual |
| II — Akses dan Pemeriksaan | SSH (X forwarding, tmux), urutan penyalaan perangkat keras, pemeriksaan sebelum trial: sensor, overlay workspace, tiga baris pembuka |
| III — Menjalankan | Pipeline A (Baseline) dan Pipeline B (Enhanced) sebagai dua prosedur terpisah, verifikasi (Bab 8), perekaman data, pematian |
| IV — Diagnostik | Diagnostik dan Bab 12 "Apa yang Diubah dari Sistem Warisan" (diwarisi/dimodifikasi/baru, termasuk perbaikan cacat kerangka koordinat) |
| Lampiran | Daftar perintah berguna |

**Aturan operasional yang wajib diingat.**

- Pipeline B ditulis dalam tiga langkah eksplisit. Tanpa publisher `/audio/cue`, sistem diam-diam tetap berjalan sebagai Baseline.
- Setelah `init`, CLI BOS tidak boleh disentuh sampai sesi selesai. Setiap perintah memicu `_cleanup_current_mode()`; bila terpaksa mengetik, trial ditandai gugur dan diulang.
- Node gaze di NUC dan `brone_perception` di Jetson sama-sama menerbitkan ke `/robotis/head_control/set_joint_states`. Pastikan hanya satu yang jalan, dan catat yang mana.
- `stop` tidak mengembalikan robot ke posisi berdiri; pose terakhir dipertahankan.

**Riwayat versi.** v3.0 (12 Okt 2026) memisahkan dokumentasi menjadi dua berkas; v3.2 menambah subbab BOS; v3.3 menambah konfigurasi PipeWire; v3.4 menghapus baris Peneliti, bab Peluncuran Satu Perintah, dan bab Deployment dari Repositori (25 → 23 halaman).

**Butir terbuka.**

- Jeda `TimerAction` 25 detik untuk masalah "Head module is not enable" masih berupa hipotesis.
- Lokasi paket `audio_gaze` (`~/brone_main_ws` atau `~/robotis_ws`) perlu dipastikan dengan `ros2 pkg prefix audio_gaze`.

## Lampiran C — Spesifikasi Sistem (BRONE 2)

`BRONE_2_Spesifikasi_Sistem.pdf` (sekitar 62 halaman, v3.0 dari 12 Oktober 2026) menjawab "apa dan mengapa". Isinya: konteks penelitian, rancangan eksperimen, metrik, analisis statistik, platform perangkat keras, arsitektur, seluruh parameter dan variabel, konvensi sudut dan satuan, status dan risiko (termasuk analisis risiko sim-to-real), glosarium, log revisi (Lampiran B), dan daftar pustaka. Rujukan dari Panduan Operasional ditulis sebagai teks bernama ("Spesifikasi Sistem, Lampiran B.2"), bukan `\ref`. **Versi 3.0 sudah tertinggal dari Panduan Operasional v3.4**, terutama soal PipeWire dan jumlah servo.

| Komponen | Spesifikasi terverifikasi |
|---|---|
| Komputasi | Intel NUC12WSHi7, Ubuntu 24.04, ROS 2 Jazzy. Jetson hanya untuk layar wajah, tidak dipakai untuk gaze |
| Kamera | Logitech BRIO, `/dev/video0`, 640×480, diminta 30 fps, tiap frame ke-2 diproses, terukur sekitar 3–7 FPS |
| Mikrofon | reSpeaker XVF3800 USB 4-mic, 6 kanal @ 16 kHz, dipasang di badan belakang leher (tetap, horizontal) |
| Jalur audio | PipeWire `10-brone-xvf3800.conf`: loopback `brone-mic-raw4` (kanal 2–5, untuk DoA) dan `brone-mic-xvf` (kanal 0, untuk STT `brone-talk.service`) |
| Aktuator | OpenCR (ID 200, `/dev/ttyUSB0` @ 2 Mbaud) + 18 servo Dynamixel ID 1–16, 19, 20 (XM430-W350 / XM540-W270) |
| Visi | YOLO11s + BoT-SORT, MediaPipe Holistic (NUC 0.10.21) |
| Audio | `real_mic_array_node` → `gcc_phat_node` (VAD adaptif + SRP-PHAT kisi 2°) → `/audio/cue` |
| Mode audio | `off` (V), `fusion` (audio hanya memperkuat `speech_status`), `fusion_search` (juga memutar kepala ke arah suara) |

Repositori cadangan kode NUC: `evanrgerard/NUC-brone-gaze-system` (private, deploy key). NUC adalah aset lab dan tidak boleh menjalankan AI; pekerjaan dilakukan dari laptop.

## Lampiran D — BRONE AV Head (STL)

Prototipe kepala audio-visual v2 adalah dudukan terpisah dari robot yang meniru leher dan torso OP3 (kerangka badan OP3, mm). Tinggi kamera dan mikrofonnya bisa diatur karena jarak kamera–mic pada BRONE asli belum diketahui. Pada posisi nol, jarak garis lurus kamera ke pusat mic adalah 128,5 mm. Berkas STL tersimpan di halaman artefak "BRONE AV Head Prototype" dan di percakapan "System - Hardware"; unduh semuanya sebelum pindah akun.

| Berkas STL | Cetak | Ukuran (mm) | Fungsi |
|---|---|---|---|
| torso_shell.stl | 1 | 110,5 × 119 × 95,5 | Garis luar torso OP3, lubang M3 untuk cradle servo dan rak |
| mic_shelf.stl | 1 | 163 × 112 × 59,5 | Rak mic, stasiun depan (x −87) dan belakang (x −127); cetak terbalik |
| mic_cradle.stl | 1 | Ø108 × 9,7 | Dudukan papan Ø100 XVF3800; bidang mic z 148,7 tanpa spacer |
| mic_spacer_5 / 10 / 20.stl | 1/1/2 | Ø108 × 5–20 | Cincin pengangkat mic 0–55 mm per 5 mm |
| cam_riser_5 / 10 / 20.stl | 1/1/2 | 34,1 × 80 × 7–22 | Blok pengangkat BRIO 0–55 mm per 5 mm |
| head_frame.stl | 1 | 34,1 × 80 × 26,2 | Tanpa riser = tinggi kamera OP3 standar |
| neck_yoke.stl, pan_servo_cradle.stl, base_riser.stl | 1 masing-masing | — | Sama dengan v1 |

**Geometri.** Kamera c(ψ,θ) = p_pan + R_z(ψ)·(t_tilt + R_y(−θ)·(14,25; 0; 49,75 + h_c)), dengan p_pan (−1; 0; 136,5) dan t_tilt (10; 0; 28,5) dari URDF OP3. Mic m = (x_m; 0; 148,7 + h_m). Mic individu berada di ±33 mm pada sumbu x dan y. Mengangkat kamera dan mic sama besar menjaga selisih vertikal 66,05 mm; memindah mic ke stasiun belakang menambah baseline horizontal 40 mm.

**Aturan pemakaian.**

- Stasiun depan hanya bisa dipakai tanpa spacer (satu spacer 5 mm sudah membuat cradle < 3 mm dari servo tilt).
- Baut M3 × 20 untuk tanpa spacer sampai M3 × 75 untuk tumpukan penuh.
- Catat h_c, h_m, dan stasiun pada setiap run untuk kalibrasi DoA ke kamera.
- Sebelum cetak: bandingkan tumpukan 0 mm dan 55 mm dengan suara uji yang sama, dan pastikan horn pan menonjol 4 mm dari badan servo.

**Artefak terkait.** "BRONE Camera Mount" adalah rakitan 3D bagian lama (Standhead, Neckbrone, Housing) dari berkas Fusion .f3d. Keputusan penempatan mic: XVF3800 dipasang di badan belakang leher (tetap, horizontal), BRIO di posisi kamera OP3 standar.

## Lampiran E — Glosarium, konteks proyek, dan checklist migrasi

**Glosarium DoA dan SSL.** Dokumen Project berisi 11 bagian: konsep inti (SSL, DoA, azimuth, far-field), geometri array (UCA, τ_max, spatial aliasing), isyarat spasial (TDOA, IPD, koherensi), metode (GCC-PHAT, SRP-PHAT, MVDR, MUSIC, interpolasi sub-sampel), kondisi akustik (RT60, DRR, ego-noise, cocktail-party), pemrosesan runtime (VAD, confidence, tf2), metrik (MAE, RMSE, galat wrap-around, ToT, gaze lag), rumus inti, contoh hitungan, dan tujuh jebakan umum. Salin berkas Markdown-nya utuh ke Project baru.

**Konteks yang perlu ditulis ulang di instruksi Project baru.**

- Peneliti: Evan Rayhandra Gerard (dipanggil Evan), Teknik Komputer FILKOM UB.
- Tulisan akademik formal berbahasa Indonesia; setiap pilihan metode dibenarkan dengan sitasi; minta bagian yang siap pakai, bukan kerangka.
- Kerangka struktur yang diberikan harus diikuti secara ketat.
- Pustaka bukti ≤ 31 Desember 2020; yang lebih baru di daftar terpisah.
- Data hasil yang belum ada tidak boleh diisi angka karangan; tandai sebagai placeholder.
- Kondisi baseline disebut "V", bukan "B".
