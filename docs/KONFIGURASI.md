# Konfigurasi BRONE: nilai sekarang, tempat mengubah, dan akibatnya

Nilai di bawah ini sesuai commit `9b1f727` (9 Des 2026). Setiap kali nilai diubah, perbarui juga baris di dokumen ini.

## Cara mengubah dan menerapkan

| Jenis | File di repo (laptop) | Salinan yang dijalankan NUC | Berlaku setelah |
|---|---|---|---|
| Audio (mic, VAD, DoA) | `active/audio_gaze/config/real_audio_params.yaml` | `~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml` | Node mic dan DoA di-restart |
| Parameter gaze (`declare_parameter`) | default di `active/brone_core/scripts/brone_gaze_node.py` | `~/brone_main_ws/src/brone_core/scripts/brone_gaze_node.py` | Gaze node di-restart |
| Override satu run | `-p nama:=nilai` di argumen gaze (`brone_auto.sh`, `brone_session.sh`) | sama | Run itu saja |
| Konstanta tracking (bukan parameter) | ditulis langsung di `brone_gaze_node.py` | sama | Gaze node di-restart |

Alur ke NUC: ubah di laptop → commit dan push → `git pull` di `~/brone-gaze-repo` → `cp` YAML dan gaze node ke dua lokasi di kolom ketiga. Jangan mengedit salinan di NUC dengan tangan, karena akan tertimpa pada `cp` berikutnya.

Cek nilai yang sedang berjalan: `ros2 param get /algo_gaze_node <nama>` atau `ros2 param get /gcc_phat_node <nama>`.

---

## 1. Mic (`real_mic_array_node`, YAML)

| Parameter | Nilai | Akibat bila diubah |
|---|---|---|
| `sample_rate` | 16000 | Harus sama dengan perangkat dan `beam_to_pipewire_node`. Jangan diubah. |
| `frame_size` | 1024 (64 ms) | Lebih besar: DoA lebih stabil, tapi cue lebih jarang dan latensi naik. Lebih kecil: kebalikannya. Laju cue sekarang 15,6/s. |
| `num_channels` | 4 | 4 kapsul mentah XVF3800 (ch2–5). |
| `raw_channel_indices` | `[0, 3, 2, 1]` | Urutan kanal. Kalau kalibrasi menghasilkan slope −1 (arah terbalik kiri/kanan), tukar dengan `[0, 1, 2, 3]`. `doa_autocal.py` melakukannya otomatis. |
| `pipewire_node` | `brone-mic-raw4` | Sumber PipeWire. Rantainya: `hw:CARD=Array` → `brone-xvf-hw` → `brone-mic-raw4` (`~/.config/pipewire/pipewire.conf.d/10-brone-xvf3800.conf`). |

## 2. VAD dan DoA (`gcc_phat_node`, YAML)

| Parameter | Nilai | Akibat bila diubah |
|---|---|---|
| `mic_array_radius_m` | 0.0455 | Hasil ukur (diagonal 91 mm / 2). Jangan diubah kecuali mic diganti. |
| `mic_start_angle_deg` | 0.0 | Sudut kapsul ch0. Cukup biarkan 0 dan koreksi lewat yaw. |
| `mic_array_yaw_offset_deg` | **150.0** | Memutar semua arah DoA. Kalau semua arah meleset ke satu sisi dengan besar yang sama, ubah nilai ini. Hasil SA3 (`doa_autocal.py`) menggantinya. Riwayat: 180 → 170 (koreksi drift) → 150. |
| `band_high_hz` | **2500** | Batas atas frekuensi VAD dan DoA. **Jangan di atas ±2.670 Hz**: di atas itu terjadi aliasing spasial (arah bayangan, drift ke kanan; lihat commit `64d47c9`). Lebih rendah: aliasing aman, tapi informasi arah berkurang. |
| `band_low_hz` | 300 | Lebih tinggi: dengung atau kipas frekuensi rendah lebih tersaring, tapi suara bicara pria ikut melemah. |
| `vad_snr_threshold_db` | 4.0 | Ambang bicara (dB di atas derau). **Lebih rendah: lebih banyak bicara tertangkap (TPR naik), tapi lebih banyak derau dianggap bicara.** Lebih tinggi: sebaliknya. TPR terakhir ±23%. |
| `noise_floor_alpha` | 0.95 | Kecepatan adaptasi derau dasar. Mendekati 1: adaptasi lambat dan stabil. Lebih kecil: cepat menyesuaikan, tapi bicara panjang bisa "terserap" ke derau. |
| `noise_floor_warmup_sec` | 1.5 | Detik awal tanpa deteksi bicara. |
| `min_doa_confidence` | 0.3 | Di bawah nilai ini arah **tidak diperbarui**: dikirim arah bagus terakhir ("warisan", lingkaran biru muda di live plot). Lebih tinggi: arah lebih bisa dipercaya tapi lebih sering basi (pada 0,5 hanya 8–15% frame segar). Lebih rendah: lebih sering segar tapi lebih berisik. |
| `doa_fov_deg` | 110 (default kode) | Arah di luar ±110° dibuang (`is_speech` = false). |
| `snr_weighting` | true | Bobot per frekuensi menurut SNR. Bantu di ruang berderau. |
| `doa_grid_step_deg` | 2.0 | Resolusi pencarian arah. Lebih kecil: lebih halus tapi lebih berat. |
| `steer_source` | doa | Arah beam untuk mic talk: `doa`, atau `target` (orang yang ditatap). |

## 3. Gaze node: input audio (parameter ROS)

| Parameter | Nilai | Akibat bila diubah |
|---|---|---|
| `audio_mode` | `off` (default); `fusion` = AV-NS; `fusion_search` = AV | Dipilih per kondisi oleh `--conds`. |
| `mic_mount` | body | `head` hanya bila mic ikut berputar dengan kepala. |
| `audio_match_tolerance_deg` | **25** | Batas selisih arah suara dan orang untuk dianggap "dia yang bicara". Lebih besar: lebih mudah cocok (DoA kasar tetap terpakai), tapi pembicara bisa tertukar dengan orang di sebelahnya. Lebih kecil: lebih ketat, dan lebih sering "tidak cocok" sehingga memicu search. |
| `audio_min_confidence` | 0.0 (opsi `--audio-conf`) | > 0: cue dengan conf di bawahnya dibuang (titik abu-abu di live plot). Samakan dengan `min_doa_confidence` (0.3) untuk membuang arah warisan. |
| `audio_cue_timeout_sec` | 0.5 | Cue lebih tua dari ini dianggap tidak ada. |
| `camera_hfov_deg` | 78 | Untuk mengubah posisi piksel jadi sudut. Hanya diubah bila kamera diganti. |

## 4. Gaze node: pencarian suara (`fusion_search`)

| Parameter | Nilai | Akibat bila diubah |
|---|---|---|
| `audio_search_lock_only` | **True** | Arah suara dikunci (state turning → dwell), bukan mengikuti cue tiap frame. |
| `audio_search_lock_confirm_sec` | **0.5** | Suara harus terdengar selama ini sebelum dikunci; arah kunci = median. Lebih besar: ketukan atau DoA sesaat tidak membuat menoleh, tapi reaksi lebih lambat. 0 = langsung. |
| `audio_search_dwell_sec` | 0.0 (opsi `--dwell`) | Lama menunggu orang setelah sampai di arah kunci. |
| `audio_search_sweep_deg` | 0.0 (opsi `--sweep`) | Setelah sampai, kepala menyapu ±nilai ini. |
| `audio_search_turn_timeout_sec` | 10 | Batas waktu menoleh sebelum mulai menunggu. |
| `audio_search_arrive_tol_deg` | 5 | Kapan kepala dianggap sampai. |
| `audio_search_found_any_visible` | **True** | Setelah sampai, siapa pun yang terlihat dianggap ketemu. Cocok selama DoA belum akurat. False: harus dalam toleransi dari arah kunci. |
| `audio_search_interrupt_speaker` | True | Kalau pembicara ternyata sudah terlihat di kamera, search dilepas. |
| `audio_search_relock_deg` / `_sec` | 30 / 0.5 | Suara dari arah lain (> 30°) selama 0,5 s mengunci arah baru. 0 = mati. |
| `audio_search_gain` | 0.2 | Kecepatan menoleh saat search. Gain naik dari 0,03 sampai nilai ini sesuai besar error, dengan ramp 0,3 s. Lebih besar: lebih cepat, risiko overshoot. |
| `pan_limit_deg` | **70** | Batas menoleh kiri/kanan. Suara di +90° hanya dikejar sampai 70°. Modul C++ memotong di 90°. |

## 5. Gaze node: penglihatan dan gerak kepala

| Parameter / konstanta | Nilai | Akibat bila diubah |
|---|---|---|
| `yolo_conf_threshold` | 0.4 | Lebih rendah: orang jauh atau gelap lebih terdeteksi, tapi lebih banyak deteksi palsu. |
| `process_every_n_frames` | 2 | Proses 1 dari 2 frame (±5 keputusan/s). 1 = semua frame, CPU naik. |
| `vision_enabled` | True | False = mode suara saja (`--audio-only`). |
| `audio_only_rate_hz` | 10 | Laju keputusan di mode suara saja. |
| `tilt_range_down` | **0.0** | Kepala tidak menunduk, jadi anggukan tidak terlihat. Simulasi memakai 0.70. |
| `tilt_range_up` (konstanta) | 0.20 rad (±11°) | Batas mendongak. |
| Deadband (konstanta) | 10% setengah lebar gambar (±4,6°) | Lebih besar: kepala lebih tenang, tapi kurang tepat. Lebih kecil: lebih tepat tapi lebih sering bergetar. Juga batas `is_on_target`. |
| Gain tracking (konstanta) | 0.03 + 0.17·\|error\|, maks 0.20; ramp 0,3 s | Lebih besar: lebih cepat mengejar wajah, risiko overshoot. |
| Tilt (konstanta) | gain × 1,5 | Tilt lebih responsif dari pan. |
| `servo_alpha` (konstanta) | 0.30 | Penghalus perintah servo. Lebih kecil: lebih halus tapi lebih lambat. |
| `alpha_coord` (konstanta) | 0.15 | Penghalus posisi wajah. |
| `alpha_score` (konstanta) | 0.2 | Penghalus skor FIS. Lebih kecil: target lebih jarang berkedip tapi lambat pindah. Kedipnya terlihat di `explain.md`. |
| Bicara visual (konstanta) | varians bukaan bibir > 0,00008 dalam 10 frame | Ambang gerak bibir. |
| Anggukan (konstanta) | setelah stabil 2 s; tunduk 0,6 rad selama 0,5 s | Tidak terlihat selama `tilt_range_down` = 0. |
| Hysteresis | mati | Sengaja tidak dipakai. |

## 6. Opsi skrip run (`brone_auto.sh`)

| Opsi | Akibat |
|---|---|
| `--conds "V AV-NS AV"` | Kondisi: `audio_mode` off / fusion / fusion_search. |
| `--dwell SEC`, `--sweep DEG` | Search terkunci dengan waktu tunggu atau sapuan. Tag `+D`. |
| `--audio-conf C` | `audio_min_confidence`. |
| `--audio-only` | Tanpa kamera dan YOLO. Tag `+AO`. Hanya untuk AV. |
| `--talk`, `--eyes`, `--eyes-pan` | Integrasi talk dan mata. Tag `+T`, `+E`. |
| `--berdiri` | **Robot berdiri.** Hanya dipakai bila robot benar-benar siap; default tetap duduk. |

---

## 7. Alat uji audio (`tools/`)

| Skrip | Fungsi |
|---|---|
| `audio_test.sh SA2` | Uji VAD: putar diam / bicara / bising dari loudspeaker 0°, rekam bag, hitung metrik. |
| `audio_test.sh SA4` | Uji DoA: klip bicara 12 s dari tiap sudut (default −90…+90°), loudspeaker dipindah manual. |
| `audio_test.sh eval <dir>` | Hitung ulang metrik dari bag yang sudah ada. |
| `vad_eval.py` | Evaluasi offline: grid pencarian parameter VAD, laporan `.md` di `data/reports/`. |
| `make_test_clips.py` | Buat klip uji (speech, nonspeech, babble) dari file sumber. |

Opsi umum `audio_test.sh`: `--n N0..N3` (label derau), `--trial T` (nomor ulangan), `--sink SINK` (loudspeaker PipeWire), `--hp` (klip diputar manual dari HP, bukan lewat PipeWire).

---

## Yang belum terkalibrasi atau masih ditebak

- `mic_array_yaw_offset_deg` = 150: koreksi kira-kira, belum diuji SA3.
- `vad_snr_threshold_db` = 4.0: TPR VAD masih rendah, perlu SA2.
- Offset sudut kepala ±23°: belum dicek ulang.
