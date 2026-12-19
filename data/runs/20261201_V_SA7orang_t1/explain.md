data/runs/20261201_V_SA7orang_t1/explain.md
- **Kondisi:** ?
- **Tick gaze:** 251 (6.1/s)

## Kronologi

`mm:ss.s` sejak skenario mulai. ▶ = aba-aba skenario/operator; perubahan < 0.4 s tidak ditulis (dihitung kedip).

- `-00:01.1` 👁 tidak ada orang di kamera
- `-00:01.1` 🤖 **DIAM: tidak ada perintah servo** · kepala -26°
- `00:00.0` ▶ **scenario_start**
- `00:08.2` 👁 terlihat: id 4: skor 0.225, di -59°, diam
- `00:08.2` 🤖 **TRACK: kepala mengejar wajah target** · kepala -26°
- `00:14.0` ✅ on target (error 11 px)
- `00:14.8` ⭕ lepas target (error 17 px)
- `00:18.6` ✅ on target (error 16 px)
- `00:21.8` ⭕ lepas target (error 70 px)
- `00:23.6` ✅ on target (error 14 px)
- `00:24.2` 👁 terlihat: id 4: skor 0.484, di -27°, diam; id 10: skor 0.229, di -60°, diam
- `00:26.1` 👁 terlihat: id 4: skor 0.389, di -31°, diam
- `00:26.3` ⭕ lepas target (error 24 px)
- `00:36.0` ✅ on target (error 15 px)
- `00:37.5` ⭕ lepas target (error 17 px)
- `00:40.3` ▶ **scenario_end**

## Ringkasan

- **Perpindahan target:** 0
- **Kedip** (perubahan < 0.4 s): target 0, cabang servo 0, audio 0
- **On target:** 17% tick
- **Search:** tidak ada event
- **Cabang servo** (% tick): TRACK 73%, DIAM 27%
