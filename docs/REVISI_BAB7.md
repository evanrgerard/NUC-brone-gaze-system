# Catatan Revisi Bab 7 (Penutup)

*Disusun 30 November 2026. Pembanding: draf skripsi (PDF, Bab 1–7) dengan `docs/SYSTEM EVALUATION_DOCUMENTATION.md`, `docs/TEST_SCENARIOS.md`, kode di `active/`, dan data di `data/`.*

## 0. Masalah utama

Bab 7 meringkas angka-angka Bab 5–6 yang ditulis merah, misalnya ToT 44,5 → 69,6 %, galat DoA 4,7°, n = 34, dan uji TOST. **Tidak satu pun angka itu ada datanya di repo.** Kondisi per 30 November 2026:

| Yang dibutuhkan Bab 7 | Kondisi sebenarnya | Bukti |
|---|---|---|
| Data uji peserta (n = 34, 9 kelompok) | Bagian B belum dimulai; izin etik dan izin RoSAS masih menunggu | `data/questionnaire/` kosong; dok. evaluasi §4.3 |
| Akurasi DoA per sudut | SA3/SA4 belum dijalankan; `mic_array_yaw_offset_deg` masih placeholder | `data/calibration/` kosong |
| Perbandingan konfigurasi | Baru ada run S1 tanggal 24–25 Nov. Dua run V gagal; DoA median −46° s.d. −106° padahal arah benar 0° (indikasi urutan kanal terbalik) | `data/reports/20261125_S1/ringkasan.csv` |
| Hysteresis δ, τ_h | Sudah ada di kode (`TargetSelector`), tetapi **belum terpasang di NUC dan belum diuji di robot**. δ dan τ_h belum dikunci (SA8) | dok. evaluasi §2.2, §6 |
| Skenario S5, S6 | Timeline belum ada; S5 berstatus opsional | dok. evaluasi §2.3 |

Dokumentasi evaluasi sendiri menetapkan aturan: *"data hasil yang belum ada tidak boleh diisi angka karangan; tandai sebagai placeholder."* Bab 7 saat ini melanggar aturan itu. Jadi revisi Bab 7 punya dua lapis:

1. **Sekarang:** ganti setiap angka hasil dengan placeholder `[…]`, lalu perbaiki klaim desain yang tidak sesuai dengan sistem yang benar-benar berjalan (Bagian 1–3 di bawah).
2. **Setelah data ada:** isi placeholder dari keluaran `tools/analyze_runs.py` dan analisis RoSAS. Sesuaikan juga arah kesimpulannya bila hasilnya berbeda dari hipotesis (lihat Bagian 4).

---

## 1. Kesimpulan poin "Pertama" (rancangan dan implementasi)

| Kalimat di draf | Masalah | Perbaikan |
|---|---|---|
| "Mamdani FIS **empat masukan dengan 16 aturan**" | Robot menjalankan **FIS v1: 7 anteseden, 12 aturan**, sama di semua `audio_mode` (`create_fuzzy_controller()` di `brone_gaze_node.py`, baris 1190–1232). Audio hanya masuk sebagai bit `speech_status = visual OR audio`. Variabel "kesesuaian \|θ_v − θ_a\|" dengan himpunan Sesuai/Tidak sesuai tidak ada di kode; yang ada adalah pencocokan biner dengan toleransi 15° (`audio_match_tolerance_deg`). FIS v2 (8 masukan, 16 aturan, `audio_conf`) masih rancangan dan belum diterapkan | Tulis FIS yang benar-benar dipakai saat pengambilan data. Bila v1: "FIS Mamdani 7 masukan dan 12 aturan warisan baseline, dengan audio digabung ke masukan status bicara". Bila v2 diterapkan sebelum pengambilan data, tulis v2. Bab 3.4.3, Tabel 3.2, 5.2, 5.3, dan F-06 juga harus diubah (keputusan terbuka no. 12) |
| "hysteresis dengan **δ = 0,15 dan τ_h = 400 ms**" | Belum dikunci. Kisi usulan SA8 adalah δ ∈ {0,01; 0,02; 0,04} dan τ_h ∈ {0,3; 0,6; 1,0} s; nilai 0,15 bahkan berada di luar kisi. Tabel 5.4 juga berisi data karangan | `δ = [hasil SA8]`, `τ_h = [hasil SA8] s` |
| "Seluruh modul berjalan sebagai node ROS 2 pada Intel NUC" | Benar, tetapi arsitekturnya bukan tujuh node seperti Tabel 5.1. Yang ada: `real_mic_array_node` → `gcc_phat_node` (Python, bukan C++) → `brone_gaze_node.py`. Persepsi visual, FIS, pemilihan target, dan kendali kepala ada dalam **satu** node; servo dijalankan lewat `op3_manager` | Kalimatnya boleh dipertahankan. Perbaiki Bab 5.1/5.6 (Tabel 5.1, "GCC-PHAT dalam C++", paket `brone_msgs` dan sejenisnya) agar Bab 7 tidak merujuk arsitektur yang tidak ada. Sebut ROS 2 **Jazzy** dan Ubuntu 24.04 (mengisi placeholder "[distribusi]") |
| "Seluruh 11 kebutuhan fungsional berhasil dipenuhi" | Bagian E (hasil) semua SA di `TEST_SCENARIOS.md` masih kosong | `[x dari 11] kebutuhan fungsional terpenuhi`. Isi dari SA1–SA7 dan pemeriksaan fungsional (Lampiran C `TEST_SCENARIOS.md`) |
| "galat DoA sebesar 4,7° … dan 9,5° …" | Belum ada data kalibrasi. Run 25 Nov menunjukkan DoA belum valid (indikasi mirrored) | Pindahkan ke kesimpulan RM2 (Bagian 3). Isi dari SA4: MAE/RMSE per tingkat derau **N0–N3**, bukan hanya "tenang/bising" |
| "modul audio hanya menggunakan 6,3 % dari satu inti" | Angka karangan. Pengukuran awal (5 run AV/AV-NS S1, 25 Nov, rata-rata setelah 5 s pertama): `gcc_phat_node` ±3,5–5,1 %, `real_mic_array_node` ±2,6 %, RAM node DoA ±68 MB. Node gaze 117–373 % | Pakai hasil resmi SA7 (IDLE + 4 konfigurasi). Data awal di atas boleh dikutip sebagai indikasi bila SA7 belum selesai, dengan catatan sumbernya |

## 2. Kesimpulan poin "Kedua" (kinerja teknis)

| Kalimat di draf | Masalah | Perbaikan |
|---|---|---|
| "dibandingkan sistem **baseline** visual" dengan label B / V+H / AV | Desainnya sekarang **faktorial 2 × 2: V, V+H, AV, AV+H**. Baseline disebut **V**, bukan B. "AV" di draf sebenarnya AV+H | Ganti seluruh label: B → V, AV (lengkap) → AV+H, dan tambahkan kondisi AV (audio tanpa H). Ubah juga Bab 3.5, 4.6 (K-3 s.d. K-6), 5.1 (`mode:=B`), dan seluruh Bab 6 |
| "ToT 44,5 % → 69,6 %; akurasi 52,0 % → 77,9 %" | Tidak ada data | `ToT V = [..] %, AV+H = [..] %` dari SA10 (ANOVA berulang audio × hysteresis × skenario, koreksi Holm) |
| "peningkatan terbesar pada … **cocktail party**" | S5 opsional dan timeline-nya belum ada; S6 juga belum ada | Sebut hanya skenario yang benar-benar diuji. Bila S5 tidak dijalankan, hapus klaim cocktail party dan masukkan ke saran |
| "Perpindahan semu turun dari 6,4 menjadi 1,0 kali per menit" | Tidak ada data; H belum terpasang di robot | `[..] → [..] per menit` dari SA8/SA10 |
| "Latensi bertambah 13,2 ms … setara berdasarkan uji TOST" | Tidak ada data. Pengukuran awal run AV S1: FPS ±5,7–7,4, latensi ±136–176 ms (p95 ≤ 196 ms). Run V gagal sehingga belum ada pembanding | Isi dari SA7. Batas TOST (±20 ms di NF-01/K-5) harus diputuskan **sebelum** data diambil |
| "audio menjadi sumber utama peningkatan **ketepatan**, hysteresis sumber utama **kestabilan**" | Ini hipotesis, bukan temuan. Dengan desain 2 × 2, klaim ini dibuktikan lewat efek utama audio, efek utama H, dan interaksinya | Tulis sesuai hasil ANOVA. Lihat juga risiko di Bagian 4 |
| *(tidak disebut)* | Mode `fusion_search` **menimpa perintah pan** setelah tracking biasa (`pan_search_toward_audio`), sehingga kendali kepala kedua lengan eksperimen tidak identik. Dokumentasi menandai batasan ini **wajib dilaporkan** | Tambahkan sebagai batasan di kesimpulan atau di 6.6, dan buat saran perbaikannya (Bagian 5). Klaim Bab 3.4.5 dan 5.6 bahwa "modul kendali identik dengan baseline" juga harus dikoreksi |

## 3. Kesimpulan poin "Ketiga" (persepsi pengguna)

| Kalimat di draf | Masalah | Perbaikan |
|---|---|---|
| Godspeed (animacy, likeability, perceived intelligence) + kuesioner perilaku atensi Likert 7 poin | Instrumen sudah diganti menjadi **RoSAS saja**: Warmth, Competence, Discomfort, 6 item per subskala, skala 1–9 (Carpinella dkk., 2017). Godspeed dan TPS-HRI sudah dilepas | Ganti instrumen di Bab 2.2.9, 3.5, 3.6.2, 6.5, dan 7. Tambahkan Carpinella dkk. (2017) ke daftar pustaka (perhatikan aturan batas pustaka ≤ 2020: masuk sebagai instrumen, atau di daftar terpisah) |
| Pembanding B lawan AV | Uji peserta membandingkan **V+H (Kondisi A) lawan AV+H (Kondisi B)**. Efek yang diukur adalah efek audio pada kondisi yang sama-sama memakai H | Tulis "sistem dengan audio (AV+H) dibandingkan tanpa audio (V+H)" |
| "dinilai lebih baik pada seluruh aspek; 4,09 → 5,62; 3,24 → 3,97" | Tidak ada data; n = 34 belum direkrut | `Warmth [..] → [..], Competence [..] → [..], Discomfort [..] → [..]` (Wilcoxon + Holm untuk tiga subskala) |
| Kesimpulan persepsi diturunkan dari perbaikan teknis | Aturan analisis: **kenaikan metrik teknis tidak boleh disimpulkan sebagai kenaikan persepsi**; keduanya dilaporkan terpisah. Discomfort diuji dengan klaim "tidak lebih buruk" (TOST) | Pisahkan kalimat persepsi dari kalimat teknis. Untuk Discomfort, tulis "tidak lebih mengganggu" (bila TOST lolos), bukan "lebih baik" |
| Komentar terbuka "21 dari 34 partisipan …" | Tidak ada data; pertanyaan terbuka di debrief masih [opsional] | Hapus. Pakai hanya bila debrief benar-benar mengumpulkan jawaban terbuka |

## 4. Struktur: kesimpulan harus menjawab Rumusan Masalah

Saat ini tiga poin kesimpulan mengikuti **Tujuan** (rancang → kinerja → persepsi), bukan **Rumusan Masalah**. Rumusan Masalah di Bab 1.2 juga tidak sejalan dengan RQ di dokumentasi evaluasi:

| No | Bab 1.2 (draf) | RQ di dokumentasi evaluasi |
|---|---|---|
| 1 | Latensi penentuan atensi dan salah target, terutama di luar FoV | RQ1: apakah AV memperbaiki pemilihan target di kondisi ramai dan bising |
| 2 | Akurasi lokalisasi suara dan latensi pada berbagai tingkat bising | RQ2: akurasi dan kecepatan lokalisasi pada berbagai derau dan reverberasi |
| 3 | Perbedaan kinerja dan **biaya komputasi** | RQ3: apakah perbaikan teknis terbaca sebagai responsivitas, kompetensi, dan kepercayaan (**persepsi**) |

Akibatnya, poin kesimpulan "Ketiga" (persepsi) tidak menjawab rumusan masalah mana pun di Bab 1.2, sementara biaya komputasi (RM3 di draf) hanya disinggung sekilas. Subbab 6.6 juga menulis "menjawab rumusan masalah kedua dan ketiga", padahal isinya membahas RM1.

**Saran:** samakan dulu Bab 1.2 dengan RQ1–RQ3 (atau sebaliknya). Setelah itu tulis 7.1 sebagai satu paragraf per rumusan masalah, dengan urutan yang sama, dan setiap paragraf diawali jawabannya. Kolom RQ di tabel SA juga tidak cocok dengan definisinya (keputusan terbuka no. 6); rapikan sekalian.

**Risiko arah hasil yang perlu diantisipasi.** Analisis FIS v1 menemukan bahwa orang diam di tengah gambar mendapat skor 0,485, sedangkan pembicara di luar tengah hanya 0,433. Karena itu, target yang sedang ditatap hampir tidak bisa direbut pembicara lain di dalam FoV, dan **pada S2/S4 diprediksi tidak ada perpindahan target, baik di V maupun di AV**. Bila data mengonfirmasi prediksi ini, kesimpulan RQ1 bukan "AV lebih tepat di semua skenario", melainkan kira-kira: *"audio membantu menemukan pembicara di luar FoV (S3), tetapi pada FIS v1 tidak memperbaiki peralihan antarpembicara di dalam FoV karena struktur aturan."* Temuan seperti ini sah dan justru menjadi dasar saran FIS v2. Jangan dipaksakan sesuai hipotesis.

## 5. Saran (7.2)

| No | Saran di draf | Catatan |
|---|---|---|
| 1 | Lokalisasi multi-sumber | Pertahankan. Kaitkan dengan hasil SA11 (DoA dua sumber bersamaan) dan kasus FIS "dua orang dalam 15° dengan audio_conf identik", yang tidak bisa diselesaikan FIS dan harus ditangani di lapisan persepsi |
| 2 | Asosiasi suara–wajah temporal (Kalman/partikel) | Pertahankan |
| 3 | Mempercepat reorientasi | Pertahankan, tetapi sebut penyebab yang sebenarnya: gain tracking kecil (menoleh 70° bisa > 10 s sampai on-target), dan search berhenti bila jeda bicara > 0,5 s sehingga tracking menarik kepala kembali ke target lama (bolak-balik). Profil `motion_profile:=smooth` (eksperimental, `SERVO_CONTROL.md` §14) bisa disebut sebagai arah perbaikan |
| 4 | OpenVINO | Boleh. Sesuaikan dengan FPS terukur (±3–7 FPS), bukan 3,79 |
| 5 | Lingkungan yang lebih alami | Pertahankan |
| 6 | Integrasi respons verbal | Sudah ada rancangan mode `talkgaze` (`TALK_GAZE_INTEGRATION.md`, belum diuji di NUC). Saran bisa lebih spesifik: menguji gaze bersama talk mode, termasuk gating audio saat speaker robot bicara (AEC on-chip XVF3800 tidak meredam suara robot sendiri) |
| **baru** | Menerapkan FIS v2 | Masukan `audio_conf` bertingkat menggantikan bit OR, dan memperbaiki empat cacat v1: aturan 12 selalu menyala, aturan 4 dan 11 tidak berpengaruh, dan bukti tambahan bisa menurunkan skor. Relevan bila data diambil dengan v1 |
| **baru** | Menyamakan kendali kepala kedua lengan | Pisahkan search audio dari tracking agar `fusion_search` tidak menimpa perintah pan, sehingga perbandingan V lawan AV benar-benar setara |
| **baru** | Kalibrasi DoA–kamera yang lebih kokoh | Bila masalah urutan kanal/offset ternyata sensitif terhadap pemasangan mic (dudukan di badan belakang leher), sarankan prosedur kalibrasi otomatis atau dudukan tetap |

## 6. Kerangka 7.1 yang aman ditulis sekarang

Bagian yang sudah bisa ditulis tanpa data karangan; semua angka berupa placeholder.

> **7.1 Kesimpulan**
>
> 1. *(RM1: pemilihan target)* Sistem atensi audio-visual [meningkatkan / tidak meningkatkan] ketepatan pemilihan target dibandingkan sistem visual. ToT rata-rata kondisi V sebesar [..] % dan AV+H sebesar [..] % ([uji], p = [..]). Pada skenario pembicara di luar FoV (S3), robot berhasil menoleh ke pembicara pada [..] dari [..] percobaan dengan waktu sampai on-target [..] s. Pada skenario bergantian di dalam FoV (S2/S4), [hasil, termasuk bila sesuai prediksi FIS v1]. Mekanisme hysteresis [menurunkan / tidak menurunkan] perpindahan semu dari [..] menjadi [..] per menit, dengan gaze lag [..] ms.
> 2. *(RM2: lokalisasi suara)* Estimasi DoA berbasis GCC-PHAT/SRP-PHAT pada larik reSpeaker XVF3800 menghasilkan MAE [..]° pada N0, [..]° pada N1 (45 dBA), [..]° pada N2 (55 dBA), dan [..]° pada N3 (60 dBA), dengan latensi median [..] ms (P95 [..] ms). VAD mendeteksi [..] % frame bicara dengan positif palsu [..] % pada N0.
> 3. *(RM3: sesuai keputusan di Bagian 4: biaya komputasi atau persepsi)* Cabang audio menambah beban CPU [..] % satu inti dan RAM [..] MB; FPS berubah dari [..] menjadi [..] dan latensi per siklus dari [..] ms menjadi [..] ms. *(Bila persepsi:)* Pada uji dengan [..] peserta, skor RoSAS Competence [..] → [..] (p = [..]), Warmth [..] → [..] (p = [..]), dan Discomfort [tidak lebih tinggi / ..] (TOST, p = [..]).
>
> Batasan: dalam mode `fusion_search`, perintah pan dari pencarian audio menimpa perintah tracking, sehingga kendali kepala kedua kondisi tidak identik.

## 7. Bab lain yang ikut terdampak

Bab 7 hanya bisa konsisten bila bab-bab ini juga dibetulkan:

- **Bab 1.5 (Batasan):** isi [jumlah] dan [jarak]. Posisi uji sudah dikunci: P1–P5 pada −20°, 0°, +20°, −70°, +70°, jarak 1,5 m.
- **Bab 2.2.1:** sebut juga 18 servo Dynamixel (XM430-W350 / XM540-W270) dan OpenCR.
- **Bab 3.4.2 / 5.3:** pipeline audio yang berjalan memakai blok 1024 sampel (64 ms, ±15,6 Hz), bukan 512/256. Kisi SRP-PHAT 2°, bukan 1°. VAD SNR 4 dB di YAML (bukan "9 dB"). Pita 300–4000 Hz, bukan 300–3400 Hz. Ambang confidence 0,3. Radius larik 45,5 mm.
- **Bab 5.2:** HFOV yang dipakai kode 78° (ambang ±39°), bukan 77,2° / 38,6°. Nilai f_x dan c_x di draf adalah data karangan.
- **Bab 5.5 (Gambar 5.1):** reorientasi audio di kode dipicu ketika ada suara yang tidak cocok dengan orang yang terlihat (`fusion_search`), dan berhenti setelah jeda bicara > 0,5 s. Kode tidak memakai ambang "|θ_a| > FoV/2 selama 400 ms".
- **Bab 6:** semua teks merah adalah data karangan dan harus diganti dengan hasil SA1–SA11 serta Bagian B. Ganti juga kalimat pembukanya, "Bagian yang ditandai highlight merupakan data hasil penelitian".
