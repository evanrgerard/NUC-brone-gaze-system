#!/usr/bin/env python3
"""Live RMS per channel — ketuk satu capsule, lihat channel mana yang naik.

Jalankan di NUC:
    PIPEWIRE_NODE=brone-mic-raw4 python3 ~/brone/03_gaze/brone_gaze_tools/tools/mic_identify.py

Tekan Ctrl+C untuk berhenti.
"""
import sys
import numpy as np
import sounddevice as sd

FS = 16000
BLOCK = 1600  # 100 ms
CHANNELS = 4
BAR_WIDTH = 40

def callback(indata, frames, time_info, status):
    if status:
        print(status, file=sys.stderr)
    rms = np.sqrt((indata ** 2).mean(axis=0))
    parts = []
    for i in range(CHANNELS):
        level = min(rms[i] / 0.05, 1.0)
        bar = '#' * int(level * BAR_WIDTH)
        parts.append(f'ch{i} {rms[i]:.4f} |{bar:<{BAR_WIDTH}}|')
    print('  '.join(parts), end='\r', flush=True)

print('Ketuk capsule satu per satu — lihat channel mana yang naik.')
print('Catat posisi tiap capsule: depan / kanan / belakang / kiri robot.')
print('Ctrl+C untuk berhenti.\n')

try:
    with sd.InputStream(samplerate=FS, channels=CHANNELS, blocksize=BLOCK,
                        device='pipewire', callback=callback):
        while True:
            sd.sleep(100)
except KeyboardInterrupt:
    print('\nSelesai.')
