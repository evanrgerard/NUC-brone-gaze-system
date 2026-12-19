data/runs/20261130_AV_SA7_t1/explain.md
- **Kondisi:** ?
- **Tick gaze:** 520 (7.4/s)

## Kronologi

`mm:ss.s` sejak skenario mulai. ▶ = aba-aba skenario/operator; perubahan < 0.4 s tidak ditulis (dihitung kedip).

- `-00:01.1` 🔇 None
- `-00:01.1` 👁 tidak ada orang di kamera
- `-00:01.1` 🤖 **DIAM: tidak ada perintah servo** · kepala -35°
- `00:00.0` ▶ **scenario_start**
- `00:37.4` 🤖 **SEARCH: kepala menoleh ke arah suara** · kepala -36°
- `00:39.9` 🤖 **DIAM: tidak ada perintah servo** · kepala -70°
- `01:04.7` 👁 terlihat: id 1: skor 0.377, di -77°, diam
- `01:04.7` 🤖 **TRACK: kepala mengejar wajah target** · kepala -70°
- `01:07.1` ✅ on target (error 14 px)
- `01:08.3` 👁 terlihat: id 1: skor 0.377, di -72°, diam; id 3: skor 0.377, di -102°, diam
- `01:10.5` ▶ **scenario_end**

## Ringkasan

- **Perpindahan target:** 0
- **Kedip** (perubahan < 0.4 s): target 0, cabang servo 1, audio 0
- **On target:** 2% tick
- **Search:** tidak ada event
- **Cabang servo** (% tick): DIAM 91%, TRACK 5%, SEARCH 4%
