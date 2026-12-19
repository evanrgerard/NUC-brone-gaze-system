# Skenario uji perilaku BRONE — Testing 1 & Testing 2

**Catatan desain (18 Des 2026).** Karena keterbatasan waktu dan jumlah orang, pengujian perilaku disederhanakan menjadi **dua testing**, menggantikan rencana S1–S6 + hysteresis (+H) sebelumnya:

| | Testing 1 — solo | Testing 2 — kelompok |
|---|---|---|
| Pelaksana | Evan sendiri | Evan + 3 orang (4 peran) |
| Isi | SA-series (SA1, SA2, SA3, SA4, SA5, SA6, SA7) + Evan sebagai target tunggal (menggantikan S1) | Satu skenario gabungan (`T2_combined.csv`), menggantikan S2–S6 |
| Kondisi | V, AV (tanpa hysteresis) | V, AV (tanpa hysteresis) |
| Tujuan | Karakterisasi sistem (validasi fungsional per SA) | Validasi fungsional: sistem berperilaku sesuai rancangan (kriteria lulus/gagal), bukan eksperimen statistik |
| Kuesioner | — | RoSAS diisi oleh 3 peserta non-target (DV, DA, N) |

Hysteresis (+H), SA8 (sapuan δ×τ_h), SA9/SA10 versi lama (2×2 pada S1–S6), dan desain Bagian B multi-kelompok **tidak lagi dipakai**. Isi di bawah ini (S1–S4 lama) tetap relevan sebagai referensi definisi skenario, tapi hanya S1 yang masih dipakai apa adanya (Testing 1); S2–S4 digantikan oleh skenario gabungan Testing 2 di bagian bawah dokumen ini.

Panduan singkat untuk operator dan dua pemeran (A dan B). Setiap run berlangsung 60 detik. Aba-aba "A: BICARA" / "A: STOP" muncul di layar NUC, dan waktunya otomatis tercatat di `events.csv`.

## Aturan umum

- **Konvensi sudut** (dilihat dari robot): 0° = depan robot, **−** = kiri robot (kananmu bila berhadapan dengan robot), **+** = kanan robot.
- **Jarak** semua posisi 1,5 m dari robot. Tandai dengan lakban di **0°, −20°, +20°, +70°**.
- **Kamera** melihat ±39° dari arah kepala. Posisi +70° berada di luar pandangan kamera saat robot menghadap depan.
- **Saat BICARA:** menghadap robot, bicara jelas dan sedikit keras (VAD baru menangkap ±23% bicara pelan), isi bebas (misalnya bercerita atau menghitung).
- **Saat STOP:** diam, tidak bergerak, tetap menghadap robot.
- **Orang yang tidak dipakai** di suatu skenario berdiri di belakang robot dan diam.
- **Robot tetap duduk.** Semua skrip uji tidak lagi mengirim `init` (sejak 3 Des 2026), jadi op3_manager tidak menggerakkan servo dan kepala diam. Robot hanya berdiri bila `--berdiri` ditulis secara eksplisit.

### Akibat robot duduk (tanpa `init`)

Kepala tidak menoleh, sehingga gerak kepala, waktu sampai on target, dan anggukan **tidak bisa diukur**. Yang tetap terukur dari `gaze_metrics.csv`:

- deteksi orang dan wajah per frame;
- skor FIS tiap orang dan **target yang dipilih** (apakah pembicara?);
- VAD, arah DoA, dan apakah suara cocok dengan orang terlihat;
- state search (`audio_search_active`, `audio_search_state`) dan arah yang *akan* dituju kepala (`command_pan`);
- laju keputusan, latensi, CPU/RAM.

Kolom "Perkiraan" di bawah menjelaskan perilaku bila kepala bisa bergerak; saat robot duduk, bandingkan hanya bagian target dan search.

## Kondisi

| Kondisi | Arti |
|---|---|
| **V** | Hanya visual. Mic dan DoA mati (`audio_mode 'off'`). |
| **AV** | Visual + audio (`fusion_search`). Suara yang cocok dengan orang terlihat menambah skornya, dan suara dari luar kamera membuat kepala menoleh mencari. |
| **AV+D** | AV dengan search terkunci (`--dwell 1.5`): arah suara dikunci, kepala menuju ke sana, lalu menunggu 1,5 s untuk menemukan orang. |

Tiap kondisi dijalankan 3 trial. Urutan kondisi diputar otomatis tiap trial.

---

## S1 — Satu pembicara (dipakai di Testing 1, solo)

| | |
|---|---|
| **Posisi** | A di 0° (depan robot). B di belakang robot. |
| **Timeline** | A bicara 5–15 s, 25–35 s, 45–55 s |
| **Tujuan** | Kestabilan tatapan pada satu orang: Time on Target (ToT) dasar, anggukan, beban komputasi. |
| **Yang diukur** | `is_on_target`, jumlah anggukan, laju keputusan gaze, CPU/RAM |
| **Perkiraan** | Kepala langsung di A, mengangguk sekali ±2 s setelah stabil. V dan AV seharusnya hampir sama karena A sudah terlihat dan di tengah. |

**Testing 1 (solo):** Evan berperan sebagai A sendiri, tidak perlu B (posisi B diabaikan atau dibiarkan kosong di belakang robot). Jalankan dengan `--conds "V AV"` (tanpa `+H`).

```
           [A]  0°
            |
         (robot)
```

---

## S2 — Dua pembicara bergantian (referensi; digantikan Testing 2)

| | |
|---|---|
| **Posisi** | A di −20° (kiri robot), B di +20° (kanan robot). Keduanya di dalam pandangan kamera. |
| **Timeline** | A 5–13 s → B 18–26 s → A 31–39 s → B 44–52 s (yang tidak bicara diam) |
| **Tujuan** | Apakah robot memindahkan tatapan ke orang yang sedang bicara. |
| **Yang diukur** | Ketepatan target (target = pembicara?), waktu dari "B mulai" sampai target pindah dan kepala on target, ToT |
| **Perkiraan** | Dengan FIS v1 sekarang, target kemungkinan **tetap di A** (orang diam di tengah bernilai 0,485, pembicara di pinggir 0,433). Saat kepala menghadap A, B berada ±35° dari arah kepala, di tepi gambar. Kalau target pindah, kepala butuh ±10 s untuk menoleh 40°. |

```
    [A] −20°        [B] +20°
          \          /
           (robot)
```

---

## S3 — Pembicara di luar kamera (referensi; digantikan Testing 2)

| | |
|---|---|
| **Posisi** | A di 0°, **diam sepanjang run**. B di **+70°** (kanan robot, di luar kamera) dan memanggil robot. |
| **Timeline** | B bicara 5–11 s, 25–31 s, 45–51 s |
| **Tujuan** | Perilaku menoleh ke suara dari luar pandangan kamera (SA5). Inilah perbedaan utama V dan AV. |
| **Yang diukur** | Apakah kepala menoleh ke B, waktu mulai search, waktu sampai B terlihat dan on target, bolak-balik |
| **Perkiraan** | **V:** tetap menatap A, tidak pernah melihat B. **AV:** menoleh ke arah suara, B masuk kamera ±1,6 s setelah search mulai, lalu kepala cenderung **bolak-balik** di tepi pandangan karena tracking menarik kembali ke A. **AV+D:** kepala dikunci ke +70°, sampai ±6 s kemudian, B ditemukan, target pindah ke B. |
| **Variasi** | `S3_P4.csv` sama, tetapi B di −70° (kiri robot). |

```
           [A] 0° (diam)
            |
         (robot) ───────── [B] +70° (memanggil)
```

---

## S4 — Bicara tumpang tindih (referensi; digantikan Testing 2)

| | |
|---|---|
| **Posisi** | A di −20°, B di +20° (sama dengan S2). |
| **Timeline** | A 5–15 s, B 10–20 s (tumpang tindih 10–15 s); B 30–40 s, A 35–45 s (tumpang tindih 35–40 s) |
| **Tujuan** | Siapa yang dipilih saat dua orang bicara bersamaan, dan apakah tatapan pindah ke pembicara yang tersisa setelah overlap selesai. |
| **Yang diukur** | Ketepatan target saat overlap, jumlah perpindahan semu, jeda "A selesai" → target B |
| **Perkiraan** | Desain: target lama bertahan selama overlap, lalu pindah ±1 s setelah ia berhenti. Dengan FIS v1 sekarang: target kemungkinan **tetap di A**. DoA hanya memberi satu arah saat dua orang bicara. |

```
    A: ▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░          ░░░░░▓▓▓▓▓▓▓▓▓▓
    B:      ░░░░░▓▓▓▓▓▓▓▓▓▓     ▓▓▓▓▓▓▓▓▓▓
       5   10   15   20    30   35   40   45  (detik)
```

---

## T2 — Skenario gabungan (Testing 2, kelompok 4 peran)

| | |
|---|---|
| **Posisi** | T (target) di 0°; DV (distraktor visual) di −20°, di dalam kamera; DA (distraktor audio) di +70°, di luar kamera; N (noise) di −70°, derau latar |
| **Timeline** | N: obrolan pelan 0–90 s (terus-menerus). T bicara 5–20 s, 45–60 s, 75–90 s. DV melambai/menunjuk **tanpa bersuara** 25–35 s, 65–75 s. DA memanggil dari luar kamera 38–44 s, 62–68 s |
| **Tujuan** | Satu stress-test gabungan: apakah target tetap ditatap meski ada distraktor visual di dalam FoV, distraktor audio di luar FoV, dan derau latar bersamaan |
| **Yang diukur** | Ketepatan target (target = T?), apakah kepala tertarik ke DV (visual) atau DA (search salah arah), ToT pada T, jumlah search yang dipicu DA |
| **File** | `data/scenarios/T2_combined.csv` |

**Peran dan instruksi:**
- **T (target):** menghadap robot, bicara jelas sesuai aba-aba "T: BICARA" — sama seperti A di S1.
- **DV (distraktor visual):** saat "DV: BICARA", lambaikan tangan/menunjuk ke arah robot **tanpa bersuara**; saat "DV: STOP", diam. Tujuannya menggoda FIS lewat isyarat visual (pointing/waving) saja.
- **DA (distraktor audio):** berdiri di luar kamera (+70°), dan saat "DA: BICARA" panggil/bicara ke arah robot seolah ingin diperhatikan; saat "DA: STOP", diam. Tujuannya menguji apakah AV salah menoleh menjauh dari T yang sudah ditatap.
- **N (noise):** berdiri di −70° (atau bebas di sekitar ruangan), ngobrol pelan terus-menerus dari "N: BICARA" sampai "N: STOP" (seluruh durasi), tidak menghadap robot dan tidak memanggilnya — murni menaikkan derau latar.

**Kondisi:** V dan AV saja (tanpa hysteresis). Jalankan beberapa trial untuk tiap kondisi; ini uji validasi fungsional (kriteria lulus/gagal terhadap perilaku yang dirancang — lihat `SYSTEM EVALUATION_DOCUMENTATION.md` 4.11), bukan eksperimen untuk generalisasi statistik.

**Perintah:**
```bash
cd ~/brone-gaze-repo
tools/brone_auto.sh data/scenarios/T2_combined.csv --trials 3 --conds "V AV"
```

**RoSAS:** setelah kondisi V dan setelah kondisi AV selesai, DV, DA, dan N (bukan T) mengisi kuesioner RoSAS tentang robot.

```
                 [DV] −20°        [DA] +70°
                       \                /
      [N] −70° ·····   (robot) ──────── 
                       |
                     [T] 0°
```

---

## Ringkasan peran

| Skenario | A | B | Operator |
|---|---|---|---|
| S1 | 0°, bicara 3 × 10 s | belakang robot | awasi robot, live plot |
| S2 | −20°, bergantian | +20°, bergantian | awasi |
| S3 | 0°, **diam** | +70°, memanggil 3 × 6 s | awasi |
| S4 | −20°, tumpang tindih | +20°, tumpang tindih | awasi |

## Perintah (di desktop NUC)

**Testing 1 (solo, Evan sendiri):**
```bash
cd ~/brone-gaze-repo
tools/brone_auto.sh data/scenarios/S1.csv --trials 3 --conds "V AV"
```

**Testing 2 (kelompok, 4 peran):**
```bash
tools/brone_auto.sh data/scenarios/T2_combined.csv --trials 3 --conds "V AV"
```

Data tersimpan di `data/runs/<tanggal>_<V|AV>_S1_t#/` (Testing 1) dan `data/runs/<tanggal>_<V|AV>_T2_combined_t#/` (Testing 2).

S2, S3, S4 di atas disimpan sebagai referensi definisi skenario tapi tidak lagi dijalankan terpisah — isinya sudah tercakup dalam skenario gabungan T2.

### Narasi keputusan (`explain.md`, sejak 6 Des 2026)

Setiap run kini juga menghasilkan:

- `csv/decisions.jsonl`: satu JSON per tick gaze, termasuk `decision` = audio (status, arah, cocok) → FIS (7 input, skor mentah dan EMA per orang) → pilih (target, alasan, selisih skor) → aksi (cabang servo: TRACK / DEADBAND / SEARCH / NOD, gain, pan sebelum dan sesudah) → search (state, event).
- `explain.md`: kronologi yang hanya mencatat perubahan, disisipi aba-aba skenario, plus ringkasan (perpindahan target, kedip, on target, event search).

Untuk run lama atau tabel FIS lengkap: `python3 tools/explain_run.py data/runs/<RUN> --detail`.

### Suara saja (`--audio-only`, sejak 4 Des 2026)

Kamera dan YOLO tidak dijalankan (`vision_enabled:=false`). Loop keputusan gaze tetap berjalan 10 Hz dari `/audio/cue` saja: VAD, arah DoA, state search, dan `command_pan`. Hanya berarti untuk kondisi **AV** (AV-NS tidak berbuat apa-apa tanpa orang terlihat; V ditolak). Run diberi tag `+AO`.

```bash
tools/brone_auto.sh data/scenarios/S3.csv --trials 1 --conds "AV" --audio-only
tools/brone_auto.sh data/scenarios/S3.csv --trials 1 --conds "AV" --audio-only --sweep 30
~/ros_venv/bin/python3 tools/live_plot.py --camera none     # terminal lain
```

## Catatan keterbatasan saat uji

- **DoA belum valid** (mic di dalam badan robot, galat rata-rata ±58°). Pada AV kepala bisa menoleh ke arah yang salah. Tetap direkam sebagai bukti kondisi sistem sekarang.
- **Sudut kepala** diduga bergeser ±23°. Pastikan kepala menghadap lurus sebelum uji (servo mati, putar manual) dan cek live plot terbaca ≈0°.
- **S3 saat robot duduk:** B di +70° tidak akan pernah masuk kamera karena kepala tidak menoleh. Yang dinilai hanya apakah search aktif dan `command_pan` menunjuk ke arah B.
- Trace perilaku tiap skenario bisa dilihat di artefak [BRONE Execution Trace](https://claude.ai/artifact/XoA4mYjVurDurerm7TQc2E).
