# Experiment data

All evaluation data for the thesis lives here, collected on the NUC with the
scripts in `tools/`. Raw rosbag payloads (`*.mcap`, `*.db3`) are git-ignored
because they are large; back them up separately (external disk / Drive).
Everything else (CSV, txt, yaml, md) is committed.

## Struktur folder

```
data/
├── system/          nuc_env.txt              spesifikasi hardware + software NUC
├── baseline/        idle_resources.csv       beban NUC tanpa node BRONE aktif
├── calibration/     doa_calib_*_<tag>.csv    hasil kalibrasi DoA per sesi
│                    calibration_notes.txt    catatan yaw offset, ruangan, jarak
│
├── runs/<RUN>/                               satu folder per run (brone_session.sh / audio_test.sh)
│   ├── info.txt                  kondisi, argumen node, commit repo, md5 gaze-node
│   ├── real_audio_params.yaml    parameter audio yang dipakai saat run
│   ├── events.csv                trigger + mark (epoch_sec,event)
│   ├── resources.csv             CPU%/RSS per proses setiap 1 s (resource_monitor.py)
│   ├── timeline.csv              jadwal klip SA2/SA4 (hanya run audio_test.sh)
│   ├── bag/                      rosbag: metadata.yaml di-commit, *.mcap di-ignore
│   ├── csv/
│   │   ├── gaze_metrics.csv      setiap frame keputusan gaze (flat)
│   │   ├── decisions.jsonl       frame yang sama dalam JSON nested (csv_to_decisions.py)
│   │   ├── joint_states.csv      posisi servo head_pan / head_tilt
│   │   ├── audio_cue.csv         DoA, confidence, is_speech dari /audio/cue
│   │   └── rosout.csv            log semua node
│   ├── explain.md                kronologi perubahan keputusan gaze (explain_run.py)
│   ├── logs/                     stdout bag_to_csv.py, explain_run.py
│   └── STATUS.md                 (hanya jika run tidak lengkap) — keterangan kenapa
│
├── reports/
│   ├── partA_summary.csv         ringkasan lintas run: FPS, latensi, CPU, RAM (satu baris/run)
│   ├── 20261125_S1/ringkasan.csv ringkasan skenario S1 Nov 2026
│   ├── audio_*_SA4N0_t1.md       laporan SA4 per sesi (vad_eval.py)
│   ├── audio_*_SA4N0_t1_runs.csv metrik per sudut SA4 (bias, MAE, RMSE, TPR, akurasi)
│   └── figures/20261130/         grafik otomatis dari sesi analisis Nov 2026
│
├── figures/                      grafik untuk skripsi (300 DPI PNG, gen_charts.py)
│   ├── fig01_fps.png             FPS V vs AV
│   ├── fig02_latency.png         Latensi gaze V vs AV
│   ├── fig03_cpu_ram.png         CPU & RAM SA1 baseline
│   ├── fig04_mae.png             MAE DoA per sudut (SA4 N0)
│   ├── fig05_rmse.png            RMSE DoA per sudut
│   ├── fig06_bias.png            Bias sistematis per sudut
│   ├── fig07_accuracy.png        Akurasi ±15° dan ±25°
│   ├── fig08_tpr.png             TPR VAD per sudut
│   ├── fig09_doa_combined.png    MAE + Bias (panel ganda, lebar penuh)
│   └── fig10_perf_combined.png   FPS + Latensi (panel ganda)
│
├── scenarios/       S1–S4.csv, voices/, noise/   timeline + klip uji
├── auto_logs/       log konsol brone_auto.sh dan audio_test.sh
├── recap/           ringkasan manual sesi SA7
└── questionnaire/   (kosong — belum ada responden)
```

## Status kelengkapan run

| Kondisi | Jumlah | Keterangan |
|---|---|---|
| bag + csv + decisions.jsonl + explain.md ✓ | 19 | Siap analisis penuh |
| bag + csv (tanpa gaze_metrics — audio-only) | 7 | SA4 N0, SA2-hening |
| bag tanpa csv (butuh ROS 2 Jazzy di NUC) | 1 | 20261207_AV_S1_t1.2 |
| Tanpa bag (gagal/dibatalkan/masih di NUC) | 29 | Lihat STATUS.md di masing-masing folder |

Run tanpa `gaze_metrics.csv` (audio-only SA4/SA2) menyimpan `audio_cue.csv` dan
laporan metriknya ada di `reports/audio_*`.

## Cara generate ulang decisions.jsonl + explain.md

```bash
# Tanpa ROS 2 (dari gaze_metrics.csv yang sudah ada):
python3 tools/csv_to_decisions.py data/runs/*/
python3 tools/explain_run.py data/runs/<RUN>

# Dari bag (butuh ROS 2 Jazzy + audio_gaze_msgs, jalankan di NUC):
source /opt/ros/jazzy/setup.bash && source ~/robotis_ws/install/setup.bash
python3 tools/bag_to_csv.py data/runs/<RUN>
python3 tools/explain_run.py data/runs/<RUN>
```

## Konvensi nama run

`YYYYMMDD_<COND>_<SKENARIO>_t<trial>`, contoh: `20261130_AV_SA1_t1`

- **COND**: `V` (hanya visual), `AV` (audio-visual), `AV-NS` (AV tanpa suara), `AV+D` (AV dengan derau)
- **SKENARIO**: `S1`–`S4`, `SA1`–`SA7`, `SA4N0-<sudut>deg`, `SA2_hening`

## Sinkronisasi waktu

Setiap CSV di `csv/` memiliki kolom `bag_epoch_sec` (Unix time) yang selaras
dengan `events.csv`, sehingga event mark ("A mulai bicara") dapat dicocokkan
dengan frame dan gerakan kepala di sekitarnya. `timestamp_sec` di
`gaze_metrics.csv` menghitung waktu sejak trigger ditekan.
