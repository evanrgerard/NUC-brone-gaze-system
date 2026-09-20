# BRONE IP Updater Script

Skrip ini (`change_ips.sh`) digunakan untuk mempermudah sinkronisasi alamat IP pada konfigurasi ROS 2 (CycloneDDS) di kedua perangkat: **Orange Pi** dan **Intel NUC**.

---

## 🚀 Cara Penggunaan

Jalankan skrip dari terminal Orange Pi dengan format:

```bash
./change_ips.sh <IP_ORANGE_PI> <IP_INTEL_NUC>
```

### Contoh Skenario:

#### 1. Menggunakan Jalur Wi-Fi
Jika kedua perangkat terhubung ke Wi-Fi yang sama:
```bash
./change_ips.sh 10.19.12.106 10.19.12.57
```

#### 2. Menggunakan Jalur Kabel LAN (Direct)
Jika menggunakan kabel LAN langsung antar perangkat:
```bash
./change_ips.sh 192.168.100.2 192.168.100.1
```

---

## 🛠️ Apa yang Dilakukan Skrip Ini?

Skrip ini melakukan otomatisasi langkah-langkah berikut:

1.  **Konfigurasi Lokal (Orange Pi)**:
    *   Memperbarui file `~/cyclonedds.xml` dengan IP lokal baru dan IP target (NUC).
    *   Memperbarui pesan informasi pada skrip `bos_talker.sh` dan `bos_listener.sh`.

2.  **Konfigurasi Remote (Intel NUC)**:
    *   Membuat file XML khusus untuk NUC secara sementara.
    *   Mengirimkan file tersebut ke NUC via `scp`.
    *   Menjalankan perintah remote via `ssh` untuk memperbarui skrip di sisi NUC.

---

## ⚠️ Catatan Penting

*   **Koneksi SSH**: Skrip ini membutuhkan akses SSH ke NUC. Pastikan Anda menjalankan skrip ini saat kedua perangkat masih bisa saling "melihat" (baik lewat Wi-Fi lama atau LAN baru).
*   **Restart Node**: Setelah menjalankan skrip ini, Anda **WAJIB** mematikan dan menjalankan ulang node ROS 2 Anda agar konfigurasi baru terbaca:
    ```bash
    # Contoh reset
    ros2 daemon stop
    ros2 daemon start
    ```
*   **Password**: Skrip menggunakan password standar NUC (`111111`) secara otomatis.

---

## Lokasi File
*   **Script**: `/home/orange/change_ips.sh`
*   **Dokumentasi**: `/home/orange/README_IP_UPDATER.md`
