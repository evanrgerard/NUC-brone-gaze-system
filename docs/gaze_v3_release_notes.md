# 🚀 Dokumentasi Rilis: BRONE Gaze System v3.0

Selamat! Pembaruan ini menandai titik balik paling stabil dari arsitektur *Gaze Tracking* (Sistem Pelacakan Wajah) Robot BRONE. Versi 3.0 telah memecahkan masalah mendasar yang membayangi robot sejak awal pengembangannya, baik dari sisi algoritma Python maupun *bug* bawaan kerangka kerja (framework) C++.

Berikut adalah rekapitulasi komprehensif dari semua modifikasi, perbaikan, dan peningkatan sistem pada Gaze v3.0.

---

## 1. Pembantaian Bug "Loncatan Agresif ke 0.0" (Root Cause Fixed!)
Selama ini, setiap kali program Gaze menyala, leher robot akan meloncat liar dengan kecepatan maksimal menuju kordinat 0.0 (titik tengah). 

* **Penyebab Asli:** Ini bukan bug Python! Penelusuran membuktikan adanya kelemahan fatal pada C++ `robotis_controller.cpp`. Ketika pengguna menggerakkan kepala robot ke bawah, *hardware* (motor) mencatat posisi baru (misal: `-2.88`), namun variabel *software* `goal_position_` tertinggal di angka `0.0`. Saat modul kendali (seperti `head_control_module`) dihidupkan, C++ seketika menembakkan instruksi untuk kembali ke memori `0.0` tersebut.
* **Solusi Mutlak:** Saya memodifikasi *source code* C++ OP3 dan menambahkan perintah: 
  `dxl->dxl_state_->goal_position_ = dxl->dxl_state_->present_position_;`
  tepat sebelum modul kendali mengambil alih. Dengan ini, *software* dipaksa menyamakan diri dengan posisi aktual *hardware* motor.
* **Hasil:** Setelah di-*build* ulang (`colcon build`), seluruh pergerakan robot saat program dihidupkan menjadi 100% stabil, tenang, dan *stateless*.

## 2. Arsitektur Trajektori "Buttery Smooth"
Setelah bereksperimen dengan modul trajektori Python, Gaze v3.0 kembali menggunakan `head_control_module` C++ namun dengan paradigma kontrol hibrida yang jauh lebih efisien:
* **Penggunaan Mode Absolut:** Python kini hanya bertugas menentukan kordinat akhir wajah (*Target Position*) dan membuangnya ke topik `/robotis/head_control/set_joint_states`.
* **Double Smoothing:** Kordinat target dari Python disaring melalui *Exponential Filter* (`servo_alpha = 0.30`) agar perubahan target yang kasar menjadi bertahap. Kordinat yang sudah dihaluskan ini kemudian ditelan oleh C++ *Minimum Jerk Generator* yang mengeksekusinya menjadi kurva gerakan fisik yang sangat alami (100Hz tanpa *jitter*).

## 3. Sistem Anggukan (Nodding) Dinamis
Animasi anggukan saat mendeteksi wajah dirombak total agar terasa lebih hidup dan natural:
* **Penyelarasan Arah:** Perbaikan logika sumbu Tilt. Gerakan anggukan kini dipastikan menunduk ke bawah (nilai negatif `-0.6`) terlebih dahulu.
* **Amplitude Tinggi:** Anggukan dibuat jauh lebih kentara/dalam (~35 derajat dari posisi normal).
* **Integrasi Eksponensial:** Alih-alih mengirim instruksi paksa yang patah-patah, animasi anggukan kini dilewatkan ke dalam pipa *Exponential Filter* yang sama dengan Gaze, menjadikan pergerakannya persis sehalus saat kepala sedang mengincar wajah.

## 4. Adaptasi Pencahayaan Lensa Cerdas (Anti-Harsh & Anti-Backlight)
Sistem Gaze kini mengambil alih penuh kendali tingkat rendah (*low-level*) perangkat keras kamera Logitech Brio pada saat permulaan program (`setup_logitech_brio_fov`):
* **Mode Manual Exposure:** Fitur *Auto-Exposure* dimatikan (karena sering menyebabkan silau terang/harsh saat mendeteksi latar belakang putih) dan dikunci ke `exposure_auto=1`.
* **Exposure Absolute:** Kecerahan dipatok di nilai manual `150` untuk visibilitas wajah yang optimal tanpa silau.
* **Backlight Compensation:** Dinonaktifkan (`0`) agar wajah tidak menjadi gelap gulita saat ada jendela terang di belakang objek.
* **Zoom & Focus:** Kamera dipaksa menggunakan FOV terluas (zoom 1) dan *Auto-Focus* dimatikan agar pencarian target cepat tanpa *hunting*.

---
> [!TIP]
> **Catatan Pemeliharaan Masa Depan**
> Jika ruangan terasa terlalu gelap, buka `brone_gaze_node.py` dan ubah angka `exposure_absolute=150` menjadi 200 atau 300. Sebaliknya, jika lingkungan sangat terang, turunkan ke angka 50 atau 100.
> Jangan lakukan *update library/source code* Robotis OP3 ke versi publik GitHub tanpa mencadangkan `robotis_controller.cpp`, karena *bugfix hardware-to-software sync* yang kita temukan belum ada di sistem resmi Robotis!
