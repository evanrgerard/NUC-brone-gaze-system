#!/usr/bin/env python3
"""SIMULATED walk-through of the 4-mic audio pipeline, for presenting how the
sound system picks a direction. Not a robot recording: the robot has not yet
recorded /audio/mic_array_raw. It runs the repo's real DSP and the same
per-frame logic as gcc_phat_node (VAD vs tracked noise floor, band + SNR
weighting, SRP-PHAT, confidence gate) on a synthetic speech-like source.

    python3 mic_array_process_figures.py <output_dir> [source_direction_deg]
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import thesis_figures as tf  # noqa: E402  (style, tags, table helper, repo DSP path)
from audio_gaze.dsp.array_geometry import (  # noqa: E402
    direction_deg_to_math_angle, math_angle_to_direction_deg, mic_positions,
    source_arrival_time, wrap180)
from audio_gaze.dsp.beamformer import srp_phat_doa  # noqa: E402
from audio_gaze.dsp.gcc_phat import fractional_delay, gcc_phat  # noqa: E402
from audio_gaze.dsp.noise import NoiseSpectrumTracker, band_rms, band_weight  # noqa: E402

plt = tf.plt
FS, N, R, C = 16000, 1024, 0.0455, 343.0
# gcc_phat_node parameters as on the NUC (real_audio_params.NUC.yaml)
VAD_DB, ALPHA, WARMUP, MIN_CONF, LOW, HIGH = 4.0, 0.95, 1.5, 0.3, 300.0, 4000.0
DUR, SPEECH = 12.0, [(2.0, 5.0), (7.0, 10.0)]
SNR_DB = 8.0  # speech vs uncorrelated mic noise
rng = np.random.default_rng(3)
MIC_COL = [tf.BLUE, tf.ORANGE, tf.AQUA, '#6250d6']


def speech_like(n):
    """Band-limited noise with a ~4 Hz syllable envelope inside SPEECH spans."""
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / FS)
    spec[(f < 250) | (f > 3200)] = 0
    s = np.fft.irfft(spec, n)
    t = np.arange(n) / FS
    env = np.zeros(n)
    for a, b in SPEECH:
        on = (t >= a) & (t < b)
        env[on] = 0.55 + 0.45 * np.sin(2 * math.pi * 4.0 * t[on]) ** 2
    return s / np.std(s) * env


def simulate(direction):
    n = int(DUR * FS)
    src = speech_like(n)
    pos = mic_positions(4, R, 0.0)
    theta = direction_deg_to_math_angle(direction, 0.0)
    delays = np.array([source_arrival_time(p, theta, C) for p in pos])  # s, rel. array centre
    chans = np.stack([fractional_delay(src, d * FS) for d in delays], axis=1)
    # one wall reflection (from -130 deg, 0.6x, 2.5 ms later) to mimic a real room
    th_r = direction_deg_to_math_angle(-130.0, 0.0)
    refl = np.array([source_arrival_time(p, th_r, C) for p in pos]) + 0.0025
    chans += 0.6 * np.stack([fractional_delay(src, d * FS) for d in refl], axis=1)
    chans *= 0.05
    chans += rng.standard_normal(chans.shape) * 0.05 / 10 ** (SNR_DB / 20)
    return chans, delays, pos


def run_node(chans):
    floor, tracker, last_dir, bw = 1e-3, NoiseSpectrumTracker(alpha=ALPHA), 0.0, None
    out = []
    for i in range(chans.shape[0] // N):
        frame = chans[i * N:(i + 1) * N]
        t = (i + 0.5) * N / FS
        rms = band_rms(frame[:, 0], FS, LOW, HIGH) + 1e-12
        snr = 20 * math.log10(rms / floor)
        speech = t >= WARMUP and snr > VAD_DB
        thr_db = 20 * math.log10(floor) + VAD_DB
        d, conf, held = 0.0, 0.0, False
        if speech:
            bw = band_weight(2 * N, FS, LOW, HIGH) if bw is None else bw
            d, conf, _, _ = srp_phat_doa(frame, FS, R, C, grid_step_deg=2.0,
                                         freq_weight=bw * tracker.weight(frame))
            if conf >= MIN_CONF:
                last_dir = d
            else:
                d, held = last_dir, True
        else:
            floor = ALPHA * floor + (1 - ALPHA) * rms
            tracker.update(frame)
        out.append((t, 20 * math.log10(rms), thr_db, speech, d, conf, held))
    return out


def main():
    out_dir = os.path.expanduser(sys.argv[1]) if len(sys.argv) > 1 else '.'
    direction = float(sys.argv[2]) if len(sys.argv) > 2 else 42.0
    os.makedirs(out_dir, exist_ok=True)
    chans, delays, pos = simulate(direction)
    res = run_node(chans)
    mic_dirs = [wrap180(math_angle_to_direction_deg(math.degrees(math.atan2(p[1], p[0])))) for p in pos]
    note = (f'Simulasi dengan kode DSP dan logika gcc_phat_node repositori (VAD {VAD_DB:g} dB, '
            f'min confidence {MIN_CONF:g}); sumber mirip ucapan dari {direction:+.0f}°, SNR {SNR_DB:g} dB + satu pantulan dinding dari −130°. '
            'Bukan rekaman robot.')

    # ---- fig07: the four channels, zoomed, showing the arrival offsets
    i0 = int(3.0 * FS)
    seg = slice(i0, i0 + int(0.002 * FS))
    up = 8  # band-limited interpolation, display only
    n_seg = seg.stop - seg.start
    t_ms = np.arange(n_seg * up) / (FS * up) * 1e3
    rel = (delays - delays[0]) * 1e6
    fig, axs = plt.subplots(4, 1, figsize=(7.5, 4.8), sharex=True)
    for m in range(4):
        y = np.fft.irfft(np.fft.rfft(chans[seg, m]), n_seg * up) * up
        axs[m].plot(t_ms, y, color=MIC_COL[m], lw=1.6)
        axs[m].set_ylabel(f'mic {m}', rotation=0, ha='right', va='center')
        axs[m].set_yticks([])
        axs[m].text(1.0, 0.85, f'arah model {mic_dirs[m]:+.0f}°   tiba {rel[m]:+.0f} µs vs mic 0',
                    transform=axs[m].transAxes, ha='right', fontsize=7, color=tf.INK2)
    axs[-1].set_xlabel('waktu (ms), cuplikan 2 ms di tengah ucapan (sumbu mendatar sama untuk keempat mic)')
    axs[0].set_title(f'Sinyal empat kanal larik mikrofon (sumber dari {direction:+.0f}°)')
    tf.tag(fig, 'sim', note)
    tf.save(fig, out_dir, 'fig07_mic_array_4kanal_SIMULASI.png')

    # ---- fig08: the per-frame pipeline over time
    t = np.array([r[0] for r in res])
    lvl = np.array([r[1] for r in res])
    thr = np.array([r[2] for r in res])
    sp = np.array([r[3] for r in res])
    d = np.array([r[4] for r in res])
    conf = np.array([r[5] for r in res])
    held = np.array([r[6] for r in res])
    fig, axs = plt.subplots(3, 1, figsize=(8, 6.2), sharex=True)
    for ax in axs:
        for k in np.where(sp)[0]:
            ax.axvspan(t[k] - N / FS / 2, t[k] + N / FS / 2, color='#eef4fc', lw=0)
        ax.axvspan(0, WARMUP, color='#f1f0ec', lw=0)
    axs[0].plot(t, lvl, color=tf.BLUE, lw=2, label='energi pita 300-4000 Hz (mic 0)')
    axs[0].plot(t, thr, color=tf.INK2, lw=1.2, ls='--', label=f'ambang VAD (derau + {VAD_DB:g} dB)')
    axs[0].set_ylabel('dBFS')
    axs[0].legend(loc='lower right', fontsize=7)
    axs[0].set_title('1) Deteksi suara (VAD) per frame 64 ms')
    axs[1].plot(t[sp], conf[sp], 'o', color=tf.BLUE, ms=3)
    axs[1].axhline(MIN_CONF, color=tf.INK2, lw=1.2, ls='--')
    axs[1].text(t[-1], MIN_CONF + 0.03, f'min confidence {MIN_CONF:g}', ha='right', fontsize=7, color=tf.INK2)
    axs[1].set_ylim(0, 1)
    axs[1].set_ylabel('confidence')
    axs[1].set_title('2) Keyakinan arah SRP-PHAT (koherensi)')
    ok = sp & ~held
    axs[2].plot(t[ok], d[ok], 'o', color=tf.BLUE, ms=3, label='arah diterima')
    axs[2].plot(t[sp & held], d[sp & held], 'o', color=tf.GREYS[1], ms=3, label='arah lama dipertahankan')
    axs[2].axhline(direction, color=tf.ORANGE, lw=1.2, ls='--', label='arah sebenarnya')
    axs[2].set_ylim(-180, 180)
    axs[2].set_yticks([-180, -90, 0, 90, 180])
    axs[2].set_ylabel('direction_deg')
    axs[2].set_xlabel('waktu (s); latar abu-abu = warmup 1,5 s, latar biru = is_speech')
    axs[2].legend(loc='lower right', fontsize=7)
    axs[2].set_title('3) Arah yang diterbitkan ke /audio/cue')
    tf.tag(fig, 'sim', note)
    tf.save(fig, out_dir, 'fig08_proses_audio_per_frame_SIMULASI.png')

    # ---- fig09: top view, mic layout + steered response + chosen direction
    mid = chans[int(3.5 * FS):int(3.5 * FS) + N]
    est, cf, grid, score = srp_phat_doa(mid, FS, R, C, grid_step_deg=1.0,
                                        freq_weight=band_weight(2 * N, FS, LOW, HIGH))
    fig = plt.figure(figsize=(5.2, 5.2))
    ax = fig.add_subplot(projection='polar')
    ax.set_theta_zero_location('N')
    ax.set_theta_direction(-1)  # clockwise, so + (right) is to the right on paper
    dirs = np.radians([math_angle_to_direction_deg(g) for g in grid])
    s = np.clip(score / score.max(), 0, None)
    order = np.argsort(dirs)
    ax.plot(dirs[order], s[order], color=tf.BLUE, lw=2, label='skor SRP-PHAT')
    for m, md in enumerate(mic_dirs):
        ax.plot([math.radians(md)], [0.18], 'o', color=MIC_COL[m], ms=9)
        ax.text(math.radians(md), 0.33, f'mic {m}', ha='center', va='center', fontsize=8, color=tf.INK)
    ax.annotate('', xy=(math.radians(direction), 1.05), xytext=(0, 0),
                arrowprops=dict(arrowstyle='->', color=tf.ORANGE, lw=2))
    ax.plot([math.radians(est)], [1.0], 'D', color=tf.INK, ms=6, label=f'arah terpilih {est:+.0f}°')
    ax.plot([], [], color=tf.ORANGE, lw=2, label=f'arah sumber {direction:+.0f}°')
    ax.set_yticklabels([])
    ax.set_ylim(0, 1.15)
    ax.set_title('Tampak atas: posisi mic dan pemilihan arah', pad=14)
    ax.legend(loc='lower center', bbox_to_anchor=(0.5, -0.13), fontsize=7, ncol=3)
    tf.tag(fig, 'sim', 'Posisi mic menurut model perangkat lunak (mic_start_angle_deg = 0, yaw = 0); '
           'posisi fisik dipastikan saat kalibrasi SA3. 0° = depan, searah jarum jam = kanan.')
    tf.save(fig, out_dir, 'fig09_mic_array_tampak_atas_SIMULASI.png')

    # ---- tab05: per-mic comparison
    sp_idx = np.concatenate([np.arange(int(a * FS), int(b * FS)) for a, b in SPEECH])
    rows = []
    for m in range(4):
        lag, _ = gcc_phat(chans[sp_idx[:8192], m], chans[sp_idx[:8192], 0], FS,
                          max_tau=2 * R / C * 1.2, interp=16)
        r_db = 20 * math.log10(np.sqrt(np.mean(chans[sp_idx, m] ** 2)))
        rows.append([f'mic {m}', f'{mic_dirs[m]:+.0f}', f'{r_db:.1f}', f'{rel[m]:+.1f}', f'{lag * 1e6:+.1f}'])
    tf.table_png(out_dir, 'tab05_per_mic_SIMULASI.png', 'sim',
                 f'Tabel - perbandingan empat mikrofon (sumber {direction:+.0f}°, simulasi)',
                 ['Mikrofon', 'Arah model (°)', 'RMS ucapan (dBFS)', 'Selisih tiba teori (µs)',
                  'Selisih tiba GCC-PHAT (µs)'], rows,
                 'Selisih tiba relatif terhadap mic 0; + = tiba lebih lambat. Energi keempat mic hampir sama '
                 '(medan jauh), jadi arah ditentukan oleh selisih waktu, bukan oleh mic terkeras.')
    tf.write_csv(out_dir, 'tab05_per_mic_SIMULASI.csv',
                 ['mic', 'arah_model_deg', 'rms_dbfs', 'tdoa_teori_us', 'tdoa_gccphat_us'], rows)

    n_sp = int(sp.sum())
    acc = np.abs([wrap180(x - direction) for x in d[sp & ~held]])
    summary = [['Frame total', f'{len(res)}'], ['Frame is_speech', f'{n_sp}'],
               ['Frame arah diterima (conf >= 0,3)', f'{int((sp & ~held).sum())}'],
               ['Frame arah lama dipertahankan', f'{int((sp & held).sum())}'],
               ['Confidence rata-rata saat bicara', f'{conf[sp].mean():.2f}'],
               ['Galat arah rata-rata frame diterima (°)', f'{acc.mean():.1f}' if acc.size else '-']]
    tf.table_png(out_dir, 'tab06_ringkasan_proses_SIMULASI.png', 'sim',
                 'Tabel - ringkasan proses per frame (simulasi)', ['Besaran', 'Nilai'], summary, note)
    tf.write_csv(out_dir, 'tab06_ringkasan_proses_SIMULASI.csv', ['besaran', 'nilai'], summary)


if __name__ == '__main__':
    main()
