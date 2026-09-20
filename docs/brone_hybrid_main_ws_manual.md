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
