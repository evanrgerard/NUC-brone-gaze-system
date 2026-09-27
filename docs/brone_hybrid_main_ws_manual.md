# 📘 Panduan Operasional BOS (Brone Main WS)

Sistem Anda kini telah sepenuhnya terbebas dari *bug* jaringan dan kompilasi! Seluruh kendali AI Gaze kini berjalan secara independen di **Intel NUC** menggunakan **`brone_main_ws`**. 

Berikut adalah **5 langkah mutlak** (sesuai urutan) yang harus Anda jalankan agar sistem menyala sempurna:

---

## 🖥️ BAGIAN 1: Menyalakan Layar Wajah (Jetson)
Langkah ini dilakukan di Jetson agar layar wajah Brone menyala dan siap menerima perintah emosi.

**Terminal 1 (SSH ke Jetson):**
```bash
source /opt/ros/humble/setup.bash
source ~/brone_vision_ws/install/setup.bash
ros2 run brone_perception jetson_manager
```

---

## 🧠 BAGIAN 2: Menyalakan Otak & Penggerak (Intel NUC)
Langkah-langkah ini dilakukan di Intel NUC. **Pastikan Anda membuka terminal baru untuk setiap langkah di bawah ini.**

*(Catatan: Anda tidak perlu lagi mengetik `export RMW_IMPLEMENTATION...` karena sudah saya tanamkan secara permanen di `.bashrc` NUC Anda!)*

### 1. Menyalakan OP3 Manager (Motor Leher)
**Terminal NUC 1 (Harus Root!):**
```bash
sudo bash
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 launch op3_manager op3_manager.launch.py
```
*Tunggu hingga muncul tulisan `Manager ready. Waiting for state_machine_node...`*

### 2. Menyalakan State Machine (Sistem Inti BOS)
**Terminal NUC 2:**
```bash
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core state_machine_node.py
```
*Tunggu hingga State Machine terhubung ke Jetson dan memunculkan tulisan `[INIT] Sistem Berhasil Diinisialisasi.`*

### 3. Menyalakan Kamera Brio
**Terminal NUC 3:**
```bash
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run usb_cam usb_cam_node_exe
```
*Ini adalah langkah terpenting yang tadi terlewat agar AI punya video untuk diolah.*

### 4. Menyalakan AI Gaze (Pelacak Wajah)
**Terminal NUC 4:**
```bash
source /opt/ros/jazzy/setup.bash
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core brone_gaze_node.py
```
*Leher robot akan langsung terkunci ("Torque ON") dan siap mengikuti pergerakan wajah Anda.*

### 5. Memantau Hasil Tangkapan (RQT)
**Terminal NUC 5:**
```bash
source /opt/ros/jazzy/setup.bash
rqt
```
*Di dalam jendela RQT yang terbuka, pilih menu `Plugins` -> `Visualization` -> `Image View`. Pada kolom topik, pilih `/gaze_model/annotated_image` untuk melihat hasil pelacakan wajah Anda.*

---

## 🛑 Cara Mematikan Sistem
Jika Anda sudah selesai melakukan eksperimen, matikan sistem dengan urutan terbalik untuk menghindari *error*:
1. Tekan `Ctrl+C` di Terminal NUC 4 (Gaze).
2. Tekan `Ctrl+C` di Terminal NUC 3 (Kamera).
3. Tekan `Ctrl+C` di Terminal NUC 2 (State Machine).
4. Tekan `Ctrl+C` di Terminal NUC 1 (OP3 Manager).
5. Tekan `Ctrl+C` di Terminal Jetson.

---

## 🎙️ BAGIAN 3 (Opsional): Mengaktifkan Fusi Audio

`brone_gaze_node.py` defaultnya berjalan dengan `audio_mode='off'` -- perilakunya
identik dengan Bagian 2 di atas, tidak ada yang berubah kalau bagian ini
dilewati. Bagian ini HANYA untuk saat Anda sudah memasang mic array
(ReSpeaker XVF3800, dipasang di **badan/torso** -> `mic_mount='body'`, sudah
jadi default) dan sudah menjalankan `docs/NUC_MIGRATION_AUDIO_GAZE.md`
(paket `audio_gaze`/`audio_gaze_msgs` ter-build di `~/robotis_ws`).

**Prasyarat**: `~/robotis_ws` sudah punya `audio_gaze`/`audio_gaze_msgs`
ter-build, dan `real_audio_params.yaml` sudah diisi geometri array yang
terukur (radius, start angle -- lihat catatan di file itu, JANGAN percaya
`direction_deg` selama nilainya masih placeholder).

### Terminal NUC 4 -- diganti (tambahan `source` + flag)
Langkah 4 di Bagian 2 di atas **harus diganti** dengan versi ini -- yang asli
tidak men-source `robotis_ws`, jadi `audio_gaze_msgs` tidak akan ketemu dan
`audio_mode` otomatis dipaksa balik ke `'off'` walau flagnya sudah dipasang:
```bash
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash      # << WAJIB, sumber audio_gaze_msgs
source ~/brone_main_ws/install/setup.bash
ros2 run brone_core brone_gaze_node.py --ros-args -p audio_mode:=fusion_search
```
(`audio_mode:=fusion` kalau hanya mau audio menguatkan target yang SUDAH
terlihat kamera, tanpa kepala menoleh ke suara di luar frame;
`fusion_search` juga menoleh ke suara yang tak cocok dengan siapa pun yang
terlihat.)

### Terminal NUC 4a & 4b -- sumber audionya
Buka SEBELUM Terminal NUC 4 di atas (audio harus sudah mengalir duluan):
```bash
# Terminal NUC 4a
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze real_mic_array_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml

# Terminal NUC 4b
source /opt/ros/jazzy/setup.bash
source ~/robotis_ws/install/setup.bash
ros2 run audio_gaze gcc_phat_node --ros-args --params-file ~/robotis_ws/src/audio_gaze/config/real_audio_params.yaml
```

### Urutan mematikan (menggantikan Bagian sebelumnya saat audio aktif)
1. Terminal NUC 4 (Gaze)
2. Terminal NUC 4b (gcc_phat_node), lalu 4a (real_mic_array_node)
3. Terminal NUC 3 (Kamera)
4. Terminal NUC 2 (State Machine)
5. Terminal NUC 1 (OP3 Manager)
6. Terminal Jetson
