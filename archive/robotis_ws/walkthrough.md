# BOS v4.0 — Update Report & Walkthrough

> **Status**: ✅ Build sukses · ✅ Syntax verified · ✅ Semua executable terdaftar

---

## Ringkasan Perubahan

BOS v4.0 adalah refactoring besar pada **dua node utama** di Intel NUC. Sisi Jetson tidak diubah karena `jetson_manager_node.py` sudah memiliki semua handler yang diperlukan.

### File yang Dimodifikasi

| File | Status | Keterangan |
|---|---|---|
| [state_machine_node.py](file:///home/brone-ub/brone_main_ws/src/brone_core/scripts/state_machine_node.py) | **REWRITE** | Otak BOS — command handler & fault tolerance |
| [cli_command_node.py](file:///home/brone-ub/brone_main_ws/src/brone_core/scripts/cli_command_node.py) | **REWRITE** | Antarmuka terminal dengan 8 command + expression sub-loop |
| [CMakeLists.txt](file:///home/brone-ub/brone_main_ws/src/brone_core/CMakeLists.txt) | **MINOR** | Tambah komentar dokumentasi untuk gaze node |

---

## Command Set v4.0

```
╔══════════════════════════════════════════════════════════════╗
║              BRONE BOS — Command Terminal v4.0               ║
╠══════════════════════════════════════════════════════════════╣
║  init        Berdirikan robot (Action Page 5) + wajah happy  ║
║  talk        Mode percakapan STT → LLM → TTS                 ║
║  eyefollow   Mode pelacakan wajah (FER aktif di Jetson)       ║
║  fer         Mode cermin ekspresi wajah                       ║
║  wave        Lambaian tangan manual (Action Page 6)           ║
║  expression  Ubah ekspresi wajah Brone secara manual          ║
║  anya        Civitas UB detection + auto wave satu kali       ║
║  ──────────────────────────────────────────────────────      ║
║  stop        Hentikan semua program aktif                     ║
║  clear       Bersihkan layar & tampilkan menu                 ║
║  quit        Keluar dari terminal                             ║
╚══════════════════════════════════════════════════════════════╝
  ⓘ  Gaze Node dijalankan manual di terminal terpisah.
```

---

## Arsitektur Fault Tolerance: `_cleanup_current_mode()`

Ini adalah perubahan terpenting di v4.0. **Setiap perpindahan mode** memanggil fungsi ini terlebih dahulu sebelum menjalankan program baru:

```
User ketik command → command_callback() → _cleanup_current_mode() → handler baru
```

### Peta Cleanup Per State

| State Aktif | Program yang Dihentikan |
|---|---|
| `TALK_MODE` | `stop_voice` di Jetson |
| `EYE_FOLLOW_MODE` | `stop_fer` di Jetson + reset ke `action_module` |
| `FER_MODE` | `stop_fer` di Jetson + reset ke `action_module` |
| `ANYA_MODE` | `stop_fer` + `stop_civitas` di Jetson, reset flag wave |
| `EXPRESSION_MODE` | Kirim sinyal `exit` ke CLI sub-prompt |
| `WAVE_MODE` | Cancel wave timer jika belum selesai |
| `IDLE` / `INIT` | — (tidak ada program aktif) |

Semua cleanup juga selalu me-reset display ke mode `default` dan ekspresi `happy`.

---

## Detail Perubahan Per Command

### `init` — Berdirikan Robot (BARU)
- Sebelumnya: Hanya reset state, robot **tidak bergerak**
- Sekarang: Cleanup mode aktif → aktifkan `action_module` → delay 0.5 detik → **play PAGE_INIT (page 5)**

### `talk` — Mode Percakapan (UPDATE)
- Cleanup mode aktif sebelum memulai
- Urutan: stop_fer → set module action_module → display mode conversation → start_voice

### `eyefollow` — Pelacakan Wajah (UPDATE)
- Cleanup mode aktif sebelum memulai
- **Gaze Node tidak dipanggil otomatis** — dijalankan manual oleh operator
- Urutan: stop_... → display mode eyefollow → start_fer → delay 4s → head_control_module

### `fer` — Cermin Ekspresi (UPDATE)
- Cleanup mode aktif sebelum memulai
- Display mode `mirror` alih-alih `eyefollow`

### `wave` — Lambaian Tangan (BARU)
- Command baru untuk lambaian manual
- Play PAGE_WAVE (page 6) — **placeholder, ganti nomor setelah setup di Action Editor**
- Otomatis kembali ke state INIT setelah 3 detik

### `expression` — Ekspresi Manual (BARU)
CLI masuk ke sub-prompt interaktif:
```
╔══════════════════════════════════════════════════════════════╗
║           BRONE Expression Mode — Kontrol Manual             ║
╠══════════════════════════════════════════════════════════════╣
║  happy   · happier · sad     · cry                           ║
║  shock   · shy     · speaking · idle · load                  ║
║  Ketik nama ekspresi lalu tekan Enter.                        ║
║  Ketik back untuk kembali ke menu utama.                      ║
╚══════════════════════════════════════════════════════════════╝
```
- State Machine menerima ekspresi via topik `/brone/set_expression`
- Ekspresi dikirim ke Jetson display via MQTT
- `back` → kirim `stop` → kembali ke menu utama

### `anya` — Civitas Detection (BARU)
- Jalankan FER + Civitas Node di Jetson
- Subscribe `/brone/perception/civitas` dari Jetson
- **Auto wave SATU KALI** saat civitas terdeteksi (confidence ≥ 0.7)
- Flag `_anya_has_waved` mencegah wave berulang dalam satu sesi

### `stop` — Hentikan Semua (UPDATE)
- Cleanup mode aktif (matikan program spesifik mode)
- Kirim `stop_all` ke Jetson (mematikan SEMUA proses di Jetson)
- Kirim `Twist(0)` ke OrangePi (hentikan roda)
- **Robot TIDAK direset ke posisi berdiri** — posisi terakhir dipertahankan

---

## Topik ROS 2 Baru

| Topik | Tipe | Arah | Fungsi |
|---|---|---|---|
| `/brone/set_expression` | `String` | CLI → State Machine | Kirim nama ekspresi dari sub-prompt |
| `/brone/expression_mode` | `String` | State Machine → CLI | Sinyal `enter`/`exit` mode ekspresi |
| `/brone/perception/civitas` | `String` (JSON) | Jetson → State Machine | Data hasil deteksi civitas |

---

## Panduan Startup Lengkap (via SSH)

### Terminal 1 — Robot Motor (op3_manager)
```bash
ssh brone-ub@<IP_NUC>
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
unset CYCLONEDDS_URI
ros2 launch op3_manager op3_manager.launch.py
```

### Terminal 2 — Talk Monitor (opsional, untuk debugging)
```bash
ssh brone-ub@<IP_NUC>
cd ~/brone_main_ws/src/brone_core/scripts/
python3 brone_talk_monitor.py
```

### Terminal 3 — State Machine (otak BOS)
```bash
ssh brone-ub@<IP_NUC>
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
unset CYCLONEDDS_URI
ros2 run brone_core state_machine_node.py
```

### Terminal 4 — CLI Command (antarmuka operator)
```bash
ssh brone-ub@<IP_NUC>
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
unset CYCLONEDDS_URI
ros2 run brone_core cli_command_node.py
```

### Terminal 5 — Gaze Node (MANUAL, jika diperlukan)
```bash
ssh brone-ub@<IP_NUC>
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
unset CYCLONEDDS_URI
ros2 run brone_core brone_gaze_node.py
```

---

## Action Pages yang Perlu Diperhatikan

| Konstanta | Nilai | Status |
|---|---|---|
| `PAGE_STOP` | `-1` | ✅ Sudah ada di Action Editor |
| `PAGE_INIT` | `5` | ✅ Digunakan saat command `init` |
| `PAGE_WAVE` | `6` | ⚠️ **Placeholder** — setup gerakan di Action Editor lalu konfirmasi nomor page |

---

## Build Result

```
Starting >>> brone_core
Finished <<< brone_core [0.40s]
Summary: 1 package finished [0.80s]
```

Executables terdaftar:
```
brone_core brone_gaze_node.py
brone_core cli_command_node.py
brone_core state_machine_node.py
```

> [!NOTE]
> `brone_talk_monitor.py` dijalankan langsung via `python3` (bukan `ros2 run`) karena merupakan script monitoring standalone yang tidak memerlukan `ament` entry point.

> [!WARNING]
> **PAGE_WAVE = 6 masih placeholder.** Setelah kamu menyelesaikan setup gerakan lambaian di ROBOTIS Action Editor, ubah nilai konstanta `PAGE_WAVE` di [state_machine_node.py](file:///home/brone-ub/brone_main_ws/src/brone_core/scripts/state_machine_node.py#L68) dan rebuild dengan `colcon build --packages-select brone_core`.
