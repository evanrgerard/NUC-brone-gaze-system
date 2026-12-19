#!/usr/bin/env python3
"""Buat klip uji audio untuk SA2 / SA4 (jalankan di NUC, butuh Piper dari brone-talk).

    python3 tools/make_test_clips.py            # tulis ketiga klip
    python3 tools/make_test_clips.py --force    # timpa yang sudah ada

Menulis (16-bit mono):
  data/scenarios/voices/speech.wav    bicara kontinu ±35 s, Piper id_ID-news_tts-medium
                                      (bukan suara robot), kalimat netral tanpa kata bangun
  data/scenarios/noise/nonspeech.wav  25 s bising NON-bicara sintetis: 12 s "kipas"
                                      (derau coklat + dengung 100 Hz) lalu 13 s "musik"
                                      (akor harmonik + ketukan), seed tetap
  data/scenarios/noise/babble.wav     60 s babble: 6 aliran TTS (2 suara) tumpang tindih,
                                      untuk derau N1-N3 (level diatur di loudspeaker)
Ketiganya dinormalkan ke RMS yang sama (-23 dBFS) supaya volume loudspeaker yang
sama memberi kekerasan yang sebanding. Label "kapan bicara" per frame TIDAK
disimpan di sini: vad_eval.py menghitungnya dari speech.wav itu sendiri.
"""
import argparse
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SCEN = os.path.join(HERE, '..', 'data', 'scenarios')
PIPER = os.path.expanduser('~/brone/04_talk/brone_talk/.venv/bin/piper')
MODELS = os.path.expanduser('~/brone/04_talk/brone_talk/models/voices')
VOICE_MAIN = 'id_ID-news_tts-medium.onnx'
VOICE_ALT = 'id_ID-brone_D21-medium.onnx'
RATE = 22050
TARGET_DBFS = -23.0

TEXTS = [
    'Pagi ini cuaca di kota cukup cerah. Matahari bersinar sejak pukul enam, dan angin bertiup pelan dari arah timur. '
    'Banyak orang memilih berjalan kaki ke pasar untuk membeli sayur, buah, dan ikan segar.',
    'Perpustakaan kampus buka setiap hari kerja dari pukul delapan sampai pukul empat sore. '
    'Mahasiswa dapat meminjam paling banyak lima buku selama dua minggu, dan perpanjangan bisa dilakukan satu kali.',
    'Untuk membuat teh yang enak, rebus air sampai mendidih, lalu diamkan sebentar. '
    'Masukkan daun teh, tunggu tiga sampai lima menit, kemudian saring dan tambahkan gula secukupnya.',
    'Kereta pagi berangkat tepat waktu dari stasiun pusat. Para penumpang duduk dengan tenang, '
    'sebagian membaca, sebagian lagi melihat sawah hijau yang terbentang di sepanjang jalan.',
    'Taman di tengah kota baru saja diperbaiki. Kini ada jalur sepeda, bangku kayu, '
    'dan lampu taman yang menyala otomatis ketika hari mulai gelap.',
    'Rapat warga minggu depan akan membahas jadwal kerja bakti, perbaikan saluran air, '
    'serta rencana lomba untuk anak-anak pada hari kemerdekaan.',
]


def piper(text, model, out):
    if not os.path.isfile(PIPER):
        sys.exit(f'Piper tidak ditemukan di {PIPER} (jalankan di NUC)')
    subprocess.run([PIPER, '--model', os.path.join(MODELS, model), '--output_file', out],
                   input=text.encode(), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return read_wav(out)


def read_wav(path):
    with wave.open(path) as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), '<i2').astype(np.float32) / 32768.0
    x = x.reshape(-1, ch).mean(axis=1)
    if sr != RATE:
        x = np.interp(np.arange(int(len(x) * RATE / sr)) * sr / RATE, np.arange(len(x)), x).astype(np.float32)
    return x


def write_wav(path, x):
    rms = float(np.sqrt(np.mean(x ** 2))) or 1.0
    x = x * (10 ** (TARGET_DBFS / 20) / rms)
    peak = float(np.max(np.abs(x)))
    if peak > 0.98:
        x = x * (0.98 / peak)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((x * 32767).astype('<i2').tobytes())
    print(f'{path}: {len(x) / RATE:.1f} s, RMS {TARGET_DBFS:.0f} dBFS')


def gap(sec):
    return np.zeros(int(sec * RATE), np.float32)


def make_speech(tmp):
    parts = []
    for i, t in enumerate(TEXTS[:3]):
        parts += [piper(t, VOICE_MAIN, os.path.join(tmp, f's{i}.wav')), gap(0.4)]
    return np.concatenate(parts)


def make_nonspeech():
    rng = np.random.default_rng(7)
    # kipas: derau coklat (integrasi derau putih), difilter, + dengung motor 100 Hz
    n = int(12 * RATE)
    brown = np.cumsum(rng.standard_normal(n)); brown -= np.convolve(brown, np.ones(2000) / 2000, 'same')
    t = np.arange(n) / RATE
    fan = brown / np.max(np.abs(brown)) + 0.15 * np.sin(2 * np.pi * 100 * t) + 0.05 * rng.standard_normal(n)
    # musik: akor harmonik 4 ketukan per akor + ketukan perkusi derau
    chords = [[261.6, 329.6, 392.0], [220.0, 261.6, 329.6], [174.6, 220.0, 261.6], [196.0, 246.9, 293.7]]
    beat = 0.5
    music = []
    for k in range(int(13 / beat)):
        tt = np.arange(int(beat * RATE)) / RATE
        env = np.exp(-tt * 3.0)
        tone = sum(sum(np.sin(2 * np.pi * f * h * tt) / h for h in (1, 2, 3)) for f in chords[(k // 4) % 4])
        hit = rng.standard_normal(len(tt)) * np.exp(-tt * 40.0) * (0.8 if k % 2 == 0 else 0.4)
        music.append(0.3 * tone * env + hit)
    music = np.concatenate(music)
    fan = fan / np.sqrt(np.mean(fan ** 2)); music = music / np.sqrt(np.mean(music ** 2))
    return np.concatenate([fan, gap(0.0), music]).astype(np.float32)


def make_babble(tmp, total=60.0):
    rng = np.random.default_rng(11)
    voices = [piper(t, VOICE_MAIN if i % 2 == 0 else VOICE_ALT, os.path.join(tmp, f'b{i}.wav'))
              for i, t in enumerate(TEXTS)]
    n = int(total * RATE)
    out = np.zeros(n, np.float32)
    for v in voices:
        v = v / (np.sqrt(np.mean(v ** 2)) or 1.0)
        start = int(rng.uniform(0, len(v)))
        loop = np.tile(np.concatenate([v, gap(0.3)]), int(np.ceil(n / len(v))) + 2)
        out += loop[start:start + n]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--out', default=SCEN, help='folder tujuan (default data/scenarios)')
    a = ap.parse_args()
    jobs = [('voices/speech.wav', 'speech'),
            ('noise/nonspeech.wav', 'nonspeech'), ('noise/babble.wav', 'babble')]
    with tempfile.TemporaryDirectory() as tmp:
        for rel, kind in jobs:
            path = os.path.abspath(os.path.join(a.out, rel))
            if os.path.exists(path) and not a.force:
                print(f'{path}: sudah ada (pakai --force untuk menimpa)')
                continue
            x = {'speech': lambda: make_speech(tmp),
                 'nonspeech': make_nonspeech, 'babble': lambda: make_babble(tmp)}[kind]()
            write_wav(path, x)


if __name__ == '__main__':
    main()
