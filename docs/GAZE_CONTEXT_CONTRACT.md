# Kontrak `robot/gaze/context` (usulan untuk brone-talk)

Status: **usulan, 27 Nov 2026** (jalur file lokal ditambahkan 30 Nov 2026).
Sisi gaze sudah mengirim pesan ini (opsional).
brone-talk belum membacanya, dan kode brone-talk tidak diubah oleh repo ini.

## Untuk apa

brone-talk sekarang tidak tahu apa pun tentang orang di depan robot. Ia hanya
mendengar mic. Pesan ini memberi talk ringkasan dari sistem gaze, sehingga
pemilik talk bisa memakainya kalau mau, misalnya:

- memulai percakapan saat ada orang menatap robot, bukan hanya lewat wake word;
- tidak menanggapi suara kalau tidak ada orang di depan robot;
- menambahkan konteks ke prompt LLM, misalnya "lawan bicara di sebelah kiri".

Semua itu keputusan tim talk. Sisi gaze hanya menyediakan datanya.

## Kontrak

| | |
|---|---|
| Broker | MQTT Jetson `192.168.100.2:1883` (sama dengan `robot/*` lain) |
| Topic | `robot/gaze/context` |
| Pengirim | `gaze_mqtt_bridge_node` dengan `-p publish_context:=true` (NUC) |
| Rate | segera saat ada perubahan (paling cepat 0,1 s sekali), plus heartbeat 2 Hz |
| QoS | 0, tidak di-retain |

Isi yang sama juga tersedia sebagai **file lokal** di NUC, untuk penerima yang
tidak mau bergantung pada broker Jetson. Pilih salah satu jalur; isinya identik.

| | |
|---|---|
| File | `/run/user/1000/brone/gaze_context.json` (tmpfs, di RAM). Bisa diganti lewat `-p context_file:=...` atau env `CONTEXT_FILE` di skrip. |
| Pengirim | node yang sama, `-p publish_context:=true -p context_file:=<path>`. Skrip `--context` sudah mengisinya. |
| Waktu tulis | sama dengan MQTT (saat berubah plus heartbeat 2 Hz). Tetap ditulis walau MQTT mati. |
| Penulisan | atomik (file sementara lalu `rename`), jadi pembaca tidak pernah melihat file setengah jadi |
| Saat node berhenti normal | file dihapus. Kalau node crash, file terakhir tertinggal, jadi **tetap cek `ts`**. |

Contoh pembaca di talk (Python, tanpa library tambahan):

```python
import json, time
def gaze_context(path='/run/user/1000/brone/gaze_context.json', max_age=2.0):
    try:
        with open(path) as f:
            c = json.load(f)
    except (OSError, ValueError):
        return None                      # tidak ada gaze -> perilaku lama
    return c if time.time() - c.get('ts', 0) <= max_age else None
```

Payload (JSON):

```json
{
  "type": "gaze_context",
  "present": true,
  "n_people": null,
  "target": {"x": -0.4, "azimuth_deg": -20.0},
  "robot_speaking": false,
  "conversation_active": true,
  "human_speaking": false,
  "ts": 1795753082.528
}
```

| Field | Arti |
|---|---|
| `present` | `true` kalau gaze sedang melacak seseorang (target terlihat dalam 1,5 s terakhir) |
| `n_people` | jumlah orang terdeteksi. **Hanya terisi saat sesi evaluasi merekam** (`/experiment/gaze_metrics`); di luar itu `null`. Jangan dijadikan syarat wajib. |
| `target.x` | posisi wajah target di gambar, −1 (kiri) .. +1 (kanan), sudut pandang kamera robot. Sama dengan `robot/gaze` x. |
| `target.azimuth_deg` | arah target relatif terhadap badan robot, derajat. Negatif = kiri robot. `null` kalau belum ada. |
| `robot_speaking` | robot sedang mengeluarkan suara TTS (dari telemetri talk sendiri, lewat `talk_bridge_node`) |
| `conversation_active` | percakapan aktif (setelah wake word, dari telemetri talk) |
| `human_speaking` | mic array mendengar suara orang (VAD) **dan** robot sedang tidak bicara |
| `ts` | epoch detik saat dikirim. Abaikan pesan yang lebih tua dari ~2 s. |

Aturan untuk penerima:

- Tidak ada pesan (atau `ts` file lebih tua) selama lebih dari ~2 s berarti sistem gaze mati. Perlakukan
  sebagai "tidak tahu", bukan "tidak ada orang", supaya talk tetap bisa
  dipakai tanpa gaze.
- `robot_speaking` dan `conversation_active` berasal dari talk sendiri. Field
  ini disertakan hanya untuk memudahkan, bukan sumber kebenaran.

## Perubahan minimal yang diusulkan untuk brone-talk (bukan dikerjakan di sini)

Cukup satu langganan MQTT tambahan di klien telemetri yang sudah ada
(`robot/gaze/context`), **atau** membaca file lokal di atas sebelum keputusan
diambil (fungsi contoh di atas). Nilai terakhir disimpan, lalu dibaca oleh langkah yang
membutuhkannya (wake, filter VAD, prompt). Kalau field-nya tidak ada atau basi,
talk berjalan persis seperti sekarang.

## Uji dari mesin mana pun

```bash
mosquitto_sub -h 192.168.100.2 -t robot/gaze/context -v
watch -n 0.5 cat /run/user/1000/brone/gaze_context.json   # di NUC
```

Diuji 27 Nov 2026 di laptop (ROS Humble, broker lokal): tidak ada orang →
target muncul (`present=true`) → robot bicara (`robot_speaking=true`) → target
hilang (`present=false` setelah 1,5 s). Heartbeat sekitar 2 pesan/s, `robot/gaze`
tetap 15 Hz.

Jalur file diuji 30 Nov 2026 di laptop tanpa broker dan tanpa paho: file
berisi `present=false` → `present=true, robot_speaking=true` → `present=false`
sesuai input, tidak ada file sementara tertinggal, dan file terhapus saat node
dihentikan.
