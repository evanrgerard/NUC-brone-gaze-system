# BRONE Operating System (BOS) - ROS 2 Communication Bridge

Dokumentasi ini menjelaskan setup komunikasi ROS 2 antara **Orange Pi (Motor Cortex)** dan **Intel NUC (Main Cerebrum)** menggunakan **CycloneDDS** dalam mode Unicast. Setup ini dirancang khusus untuk menjembatani perbedaan versi ROS 2 (Humble & Jazzy).

---

## 1. Arsitektur Jaringan

Sistem mendukung dua mode koneksi:

### A. Mode Wi-Fi (Aktif Saat Ini)
*   **Orange Pi (ROS 2 Humble)**: `10.19.12.106` (Interface: `wlan0`)
*   **Intel NUC (ROS 2 Jazzy)**: `10.19.12.57` (Interface: `wlx2887baafa67b`)

### B. Mode LAN (Point-to-Point)
*   **Orange Pi**: `192.168.100.2` (Interface: `enP4p65s0`)
*   **Intel NUC**: `192.168.100.1` (Interface: `enp114s0`)

---

## 2. Konfigurasi Middleware (CycloneDDS)

Konfigurasi disimpan dalam file `~/cyclonedds.xml` di masing-masing mesin.

### Fitur Utama:
- **Unicast Discovery**: Discovery langsung ke IP target (tanpa multicast).
- **Interface Binding**: Terkunci pada interface yang ditentukan agar data tidak "nyasar".
- **Max Message Size**: Diatur ke `1472B` untuk optimasi MTU Ethernet/Wi-Fi.

---

## 3. Standar Operasional BOS

Untuk menjamin kompatibilitas antara **ROS 2 Humble** dan **Jazzy**, environment variable berikut wajib diatur:

| Variable | Nilai | Fungsi |
|----------|-------|--------|
| `ROS_DOMAIN_ID` | `30` | Identitas jaringan robot BRONE |
| `RMW_IMPLEMENTATION` | `rmw_cyclonedds_cpp` | Middleware wajib |
| `ROS_DISABLE_LOANED_MESSAGES` | `1` | Mematikan Zero-Copy (Fix Jazzy-Humble) |
| `RMW_CYCLONEDDS_ENABLE_TYPE_DISCOVERY` | `0` | Mematikan Type Hash (Fix Jazzy-Humble) |

---

## 4. Penggunaan (Usage)

Gunakan skrip otomatis yang tersedia di direktori home (`~/`):

### Di Orange Pi:
```bash
# Menjadi Listener (Menerima data dari NUC)
./bos_listener.sh

# Menjadi Talker (Mengirim data ke NUC)
./bos_talker.sh
```

### Di Intel NUC:
```bash
# Menjadi Listener (Menerima data dari Orange Pi)
./bos_listener.sh

# Menjadi Talker (Mengirim data ke Orange Pi)
./bos_talker.sh
```

---

## 5. Troubleshooting

### Q: Node tidak saling mendeteksi?
*   **Cek IP**: Pastikan IP kedua perangkat masih sesuai dengan isi file `~/cyclonedds.xml`.
*   **Ping Test**: Pastikan kedua mesin bisa saling ping (`ping <ip_target>`).
*   **Restart Daemon**:
    ```bash
    ros2 daemon stop
    ros2 daemon start
    ```

### Q: Muncul error "Failed to create domain"?
*   **Penyebab**: Nama interface di XML tidak cocok dengan hardware atau interface sedang DOWN.
*   **Solusi**: Pastikan Wi-Fi aktif atau kabel LAN tercolok (Carrier detected).

### Q: Muncul Warning "Failed to parse type hash" atau "not null-terminated"?
*   **Abaikan**: Ini adalah efek normal dari perbedaan internal antara ROS 2 Humble dan Jazzy. Data tetap terkirim dengan aman.

---

## 6. Lokasi File Penting
- **Orange Pi**: `/home/orange/cyclonedds.xml`
- **Intel NUC**: `/home/brone-ub/cyclonedds.xml`
- **Scripts**: `~/bos_talker.sh`, `~/bos_listener.sh`
