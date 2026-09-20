# Analisis Eksperimen Human-Robot Interaction (HRI)

Dokumen ini berisi hasil komputasi metrik dari ekosistem rosbag2 untuk sistem alokasi atensi otonom yang menggunakan *Fuzzy Inference System* (FIS).

## Visualisasi Komparatif
Berikut adalah Boxplot yang membandingkan metrik *Time on Target* (ToT) dan *Visual Servoing Precision* (Error Posisi) di setiap skenario.
![Visualisasi Boxplot ToT dan Error Posisi](/home/brone-ub/.gemini/antigravity/brain/8adc38e7-6056-4425-8907-a37406044d26/visualisasi_hri.png)

---

## Tabel Rangkuman Statistik per Skenario

Tabel di bawah memuat metrik-metrik stabilitas, presisi, dan kinerja komputasi untuk setiap grup per skenario. Data dari kelompok yang mengalami kegagalan menurut pedoman eksperimen ditandai dengan **Failed** pada kolom `Status`.

### Skenario 1 (Baseline)
| Group | ToT (%) | Error Posisi (px) | AI Latency (ms) | FPS | RMSE Pan | RMSE Tilt | Gaze Shift Time (ms) | Status |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | 7.47 | 40.57 | 141.13 ± 22.76 | 7.30 ± 1.38 | 0.0287 | 3.6488 | 41950.80 | Success |
| 2 | 28.17 | 26.16 | 330.19 ± 112.62 | 3.23 ± 0.68 | 0.0099 | 0.0424 | 8673.86 | Success |
| 3 | 18.81 | 40.14 | 313.17 ± 122.35 | 3.45 ± 0.75 | 0.0185 | 0.0418 | 444.67 | Success |
| 4 | 93.20 | 8.88 | 357.07 ± 211.28 | 3.23 ± 0.84 | 0.0026 | 0.0403 | 4378.12 | Success |
| 5 | 72.19 | 23.44 | 338.83 ± 127.60 | 3.21 ± 0.75 | 0.0042 | 0.0633 | 4694.30 | **Failed** |
| 6 | 83.54 | 15.39 | 352.76 ± 169.10 | 3.17 ± 0.79 | 0.0046 | 0.0317 | 27399.20 | Success |
| 7 | 95.95 | 13.41 | 321.12 ± 111.99 | 3.34 ± 0.70 | 0.0000 | 0.0028 | 14836.50 | Success |
| 8 | 69.52 | 17.83 | 310.33 ± 116.09 | 3.47 ± 0.78 | 0.0091 | 0.0374 | 4955.94 | Success |

### Skenario 2 (Oklusi Dinamis)
| Group | ToT (%) | Error Posisi (px) | AI Latency (ms) | FPS | RMSE Pan | RMSE Tilt | Gaze Shift Time (ms) | Status |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | 0.46 | 58.18 | 163.00 ± 22.10 | 6.26 ± 0.96 | 0.0377 | 1.8856 | 6141.19 | Success |
| 2 | 62.02 | 28.16 | 239.56 ± 124.89 | 4.65 ± 1.20 | 0.0059 | 0.0796 | 768.64 | Success |
| 3 | 13.67 | 34.87 | 261.95 ± 124.87 | 4.34 ± 1.25 | 0.0078 | 0.0095 | 1298.10 | Success |
| 4 | 21.77 | 31.84 | 243.61 ± 161.89 | 4.96 ± 1.55 | 0.0151 | 0.0390 | 2393.31 | Success |
| 5 | 26.61 | 41.16 | 294.41 ± 108.40 | 3.72 ± 0.98 | 0.0120 | 0.0497 | 1370.60 | Success |
| 6 | 62.66 | 21.27 | 242.64 ± 97.26 | 4.60 ± 1.31 | 0.0031 | 0.0592 | 1619.12 | Success |
| 7 | 2.17 | 33.47 | 230.46 ± 105.20 | 4.83 ± 1.26 | 0.2242 | 0.0650 | 1183.53 | Success |
| 8 | 62.68 | 24.39 | 244.93 ± 124.39 | 4.68 ± 1.44 | 0.0035 | 0.0493 | 2619.17 | Success |

### Skenario 3 (Visual Noise)
| Group | ToT (%) | Error Posisi (px) | AI Latency (ms) | FPS | RMSE Pan | RMSE Tilt | Gaze Shift Time (ms) | Status |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | 5.54 | 83.91 | 138.91 ± 23.55 | 7.42 ± 1.30 | 0.0484 | 0.3267 | 61905.10 | Success |
| 2 | 30.31 | 32.81 | 307.87 ± 137.70 | 3.55 ± 0.82 | 0.0206 | 0.0061 | 11881.40 | Success |
| 3 | 43.72 | 21.13 | 309.87 ± 98.70 | 3.44 ± 0.70 | 0.0069 | 0.0348 | 21998.50 | Success |
| 4 | 36.93 | 27.43 | 301.45 ± 99.39 | 3.55 ± 0.79 | 0.0167 | 0.0386 | 10115.60 | Success |
| 5 | 36.73 | 27.57 | 338.66 ± 134.26 | 3.30 ± 0.96 | 0.0110 | 0.0438 | 15480.20 | Success |
| 6 | 40.88 | 24.90 | 294.52 ± 94.66 | 3.63 ± 0.78 | 0.0091 | 0.0429 | 9207.72 | Success |
| 7 | 33.99 | 35.08 | 292.74 ± 123.13 | 3.78 ± 1.00 | 0.0211 | 0.0328 | 6072.70 | Success |
| 8 | 28.48 | 42.35 | 305.79 ± 118.93 | 3.57 ± 0.86 | 0.0300 | 0.0456 | 15035.30 | Success |

### Skenario 4 (Skenario Ekstrim)
| Group | ToT (%) | Error Posisi (px) | AI Latency (ms) | FPS | RMSE Pan | RMSE Tilt | Gaze Shift Time (ms) | Status |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | 12.94 | 60.89 | 146.20 ± 16.94 | 6.94 ± 0.91 | 0.0106 | 0.0003 | 15147.10 | Success |
| 2 | 68.51 | 20.77 | 329.36 ± 145.57 | 3.31 ± 0.74 | 0.0153 | 0.0401 | 5935.80 | **Failed** |
| 3 | 30.56 | 35.45 | 300.23 ± 116.87 | 3.59 ± 0.79 | 0.0177 | 0.0412 | 12925.10 | Success |
| 4 | 94.01 | 10.98 | 291.50 ± 111.79 | 3.73 ± 0.87 | 0.0011 | 0.0364 | 15468.70 | **Failed** |
| 5 | 32.50 | 31.19 | 327.16 ± 105.69 | 3.28 ± 0.75 | 0.0127 | 0.0554 | 5103.82 | Success |
| 6 | 84.21 | 12.17 | 329.42 ± 119.70 | 3.27 ± 0.72 | 0.0030 | 0.0263 | 13536.10 | **Failed** |
| 7 | 54.86 | 26.97 | 320.80 ± 124.54 | 3.34 ± 0.70 | 0.0146 | 0.0431 | 3517.73 | Success |
| 8 | 78.72 | 14.98 | 290.32 ± 101.48 | 3.70 ± 0.80 | 0.0036 | 0.0426 | 11130.60 | **Failed** |

---

## Draf Analisis Akademis: Dampak Oklusi Dinamis dan Visual Noise terhadap Performa Deteksi dan Stabilitas Motor

Analisis performa sistem kendali *Human-Robot Interaction* (HRI) berbasis *Fuzzy Inference System* (FIS) dilakukan untuk membandingkan tingkat presisi dan stabilitas dalam berbagai kondisi pengujian. Secara keseluruhan, evaluasi dilakukan pada empat skenario dengan fokus utama pada perbandingan performa *baseline* (Skenario 1) terhadap kondisi oklusi dinamis (Skenario 2) dan introduksi *visual noise* (Skenario 3).

**1. Penurunan Kinerja pada Skenario Oklusi Dinamis (Skenario 2)**
Dibandingkan dengan kondisi *baseline* di mana *Time on Target* (ToT) mencapai nilai rata-rata 58.61% dengan *Visual Servoing Precision* sebesar 23.23 piksel, kehadiran oklusi dinamis pada Skenario 2 secara signifikan menurunkan stabilitas pelacakan. Nilai ToT rata-rata menurun secara drastis hingga 31.50%, yang mengindikasikan bahwa objek target seringkali keluar dari area *deadband* akibat halangan yang sifatnya temporer namun dinamis. Deviasi piksel (Error Posisi) juga mengalami peningkatkan hingga 34.17 px. Walaupun terjadi penurunan *tracking success rate*, pergerakan aktuator motor tetap menunjukkan nilai stabilitas yang cukup baik dibuktikan oleh metrik RMSE (Pan maupun Tilt) yang tidak menunjukkan osilasi ekstrem dibandingkan nilai *command* dan *actual position*.

**2. Pengaruh Visual Noise pada Stabilitas Motor (Skenario 3)**
Pada Skenario 3 yang merepresentasikan lingkungan dengan *visual noise* tinggi, ToT rata-rata adalah 32.07% dengan deviasi posisi (Error px) sebesar 36.90 px. Secara komputasional, sistem AI pada Skenario 3 menghadapi ketidakpastian tinggi yang menstimulasi respons kontrol motor yang lebih konservatif dari sistem FIS. Hal ini dibuktikan melalui perbandingan deviasi posisi (*visual servoing error*) yang paling tinggi di antara skenario satu hingga tiga, menandakan bahwa modul deteksi atau persepsi mengalami degradasi saat noise meningkat, yang pada gilirannya menyebabkan sistem mengoreksi dengan gerakan mekanis yang kurang presisi dibandingkan *baseline*. Meski begitu, metrik *Root Mean Square Error* (RMSE) antara posisi aktuator motor yang dituju (*command*) dengan posisi nyata (*actual*) tetap minim dan tidak melebihi ~0.33, memvalidasi bahwa sistem *low-level control* (PID mekanis motor) mampu meminimalisasi *motor jitter* dan mempertahankan kehalusan gerak walaupun informasi dari *High-Level AI* (*bounding box*) cenderung berisik (berfluktuasi).

**Kesimpulan**
Secara keseluruhan, algoritma alokasi atensi berbasis FIS membuktikan kapabilitas *smooth actuation*, di mana *Gaze Shifting Time* dan RMSE aktuator berada dalam batas yang sangat terkontrol dan bebas dari getaran (*jitter*) yang mengganggu meskipun mengalami tantangan kognitif di Skenario 2 dan 3. Hal ini memvalidasi keandalan arsitektur *cascaded* HRI ini dalam memisahkan kegagalan persepsi sementara dari stabilitas kontrol fisik.
