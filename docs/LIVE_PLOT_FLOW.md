# Diagram alir `tools/live_plot.py`

`live_plot.py` menampilkan apa yang sedang dilakukan gaze node secara langsung
di desktop NUC. Isinya: kamera, tampak atas robot, dan 3 panel waktu (arah
kepala, wajah, DoA). Alat ini hanya membaca: ia tidak pernah menggerakkan robot
dan tidak mengirim apa pun.

Program berjalan di dua thread:

- **Thread ROS** (`MultiThreadedExecutor`, 2 thread, di latar belakang) menerima
  pesan dan menyimpannya ke buffer bergulir (`deque`) dengan kunci (`lock`).
- **Thread utama** (matplotlib) menggambar ulang setiap `1/--hz` detik dari
  salinan buffer (`snapshot`).

Kedua thread hanya bertemu di buffer itu, jadi tampilan yang lambat tidak
menahan penerimaan pesan.

```mermaid
flowchart TD
    A([Mulai]) --> B["Baca argumen<br/>--window 60 s, --hz 10, --camera"]
    B --> C["rclpy.init + node Collector 'live_plot'"]
    C --> D{"--camera = none?"}
    D -- tidak --> D1["Subscribe gambar kamera<br/>BEST_EFFORT, depth 1"]
    D -- ya --> E
    D1 --> E{"audio_gaze_msgs<br/>bisa di-import?"}
    E -- ya --> E1["Subscribe /audio/cue"]
    E -- tidak --> E2["Peringatan: panel DoA kosong"]
    E1 --> F
    E2 --> F["Subscribe /robotis/present_joint_states<br/>dan /experiment/gaze_metrics"]
    F --> G["Jalankan executor di thread latar"]
    G --> H["Susun jendela: kamera, tampak atas,<br/>teks arah, 3 panel waktu"]
    H --> I["FuncAnimation: update() tiap 1/hz s"]

    subgraph ROS["Thread ROS: callback mengisi buffer (dengan lock)"]
        direction TB
        R1["joint_states: head_pan<br/>→ head = −deg(pan)"]
        R2["gaze_metrics JSON<br/>→ face = ada participants?<br/>→ search: catat saat mulai"]
        R3["audio/cue<br/>→ speech = is_speech<br/>→ doa (hanya saat bicara, ±180°)"]
        R4["gambar: ubah ke RGB<br/>(bgr8/rgb8/mono8/yuyv),<br/>perkecil ke lebar ≤ 640"]
    end

    G -.-> ROS
    ROS -.-> BUF[("Buffer bergulir<br/>head, face, search,<br/>doa, speech, image")]

    I --> U0{"Dijeda?"}
    U0 -- ya --> I
    U0 -- tidak --> U1["snapshot(): salin buffer"]
    BUF -.-> U1
    U1 --> U2["Tampilkan gambar terbaru<br/>(jika ada)"]
    U2 --> U3["Jendela waktu:<br/>t0 = sekarang − window"]
    U3 --> U4["Tampak atas: panah dan baji<br/>kamera ±39° di arah kepala"]
    U4 --> U5{"DoA dalam 1 s terakhir?"}
    U5 -- ya --> U6["Gambar panah suara"]
    U5 -- tidak --> U7["Sembunyikan panah, 'suara: –'"]
    U6 --> U8
    U7 --> U8["Pita biru = selang bicara (VAD)"]
    U8 --> U9["Garis kepala, tangga wajah, titik DoA;<br/>titik hitam search di kurva kepala"]
    U9 --> U10["Atur sumbu dan baris status"]
    U10 --> I

    I --> K{"Tombol ditekan?"}
    K -- spasi --> K1["Jeda / lanjut"] --> I
    K -- s --> K2["Simpan PNG 300 dpi ke<br/>data/reports/live_waktu.png"] --> I
    K -- "q / tutup jendela" --> Z["Hentikan executor,<br/>hapus node, rclpy shutdown"]
    Z --> END([Selesai])
```

Catatan:

- `/experiment/gaze_metrics` baru terbit setelah trigger rekam, jadi panel
  wajah dan titik search kosong sebelum itu. Arah kepala dan DoA langsung
  tampil.
- Gambar di-subscribe BEST_EFFORT dengan depth 1. Subscriber RELIABLE sempat
  membuat publisher gambar gaze node tersendat saat pengujian.
- Versi TikZ untuk LaTeX: [tex/live_plot_flow.tikz.tex](tex/live_plot_flow.tikz.tex).
  Pakai dengan `\input{live_plot_flow.tikz.tex}`; butuh
  `\usetikzlibrary{arrows.meta,positioning,shapes.geometric}`. Hasil render
  siap pakai: [figures/live_plot_flow.pdf](figures/live_plot_flow.pdf) (vektor)
  dan [figures/live_plot_flow.png](figures/live_plot_flow.png) (200 dpi).
