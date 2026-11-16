#!/usr/bin/env python3
"""Fill-in data for the CONTOH slides (SA3, SA4, SA10, SA8/SA7) of the results
template, until real measurements exist.

  SA3, SA4   SIMULASI: repo DSP (srp_phat_doa) on synthetic speech-like frames
             passed through a simple robot + room model:
               - mic gain mismatch (sigma 0.8 dB) and position error (sigma 1 mm)
               - source elevation (mouth ~0.35 m above the torso array, 1.5 m away)
               - torso shadow for sources behind the robot: the direct path is
                 attenuated and two waves diffracted round the torso edges arrive
               - four room reflections (floor, side wall, front/back walls)
               - speech level varying frame to frame, diffuse mic noise
               - frames kept only if they pass the VAD (4 dB) and confidence >= 0.3,
                 as calibrate_doa.py does on the robot
             SA4 "babble" = a 5-talker loudspeaker at -135 deg, SIR 3 dB, with the
             same reflections/shadowing. SA3 assumes the array reads +42 deg too far
             right (median direction in SA2, 2026-11-05) -- a hypothesis until SA3 runs.
  SA10, SA8, SA7   PREDIKSI: placeholder numbers, no statistics computed.

    python3 slide_data.py <output_dir> [raw_csv_dir]
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import thesis_figures as tf  # noqa: E402
from audio_gaze.dsp.array_geometry import (  # noqa: E402
    direction_deg_to_math_angle, mic_positions, source_arrival_time_with_elevation, wrap180)
from audio_gaze.dsp.beamformer import srp_phat_doa  # noqa: E402
from audio_gaze.dsp.gcc_phat import fractional_delay  # noqa: E402
from audio_gaze.dsp.noise import band_rms, band_weight  # noqa: E402

plt = tf.plt
FS, N, R, C = 16000, 1024, 0.0455, 343.0
SA2_OFFSET = 42.0            # hypothesis from SA2 median direction
BABBLE_DIR, BABBLE_SIR = -135.0, 3.0
TOL = 10.0                   # accuracy = |error| <= 10 deg (NF-02 quiet bound)
VAD_DB, MIN_CONF = 4.0, 0.3
ELEV_DEG = math.degrees(math.atan2(0.35, 1.5))
TORSO_R = 0.12               # m, half-width of the torso the array is mounted on
NOISE_DB = -24.0             # diffuse mic noise relative to nominal speech level
BW = band_weight(2 * N, FS, 300.0, 4000.0)
rng = np.random.default_rng(11)
POS_NOMINAL = mic_positions(4, R, 0.0)
POS_TRUE = POS_NOMINAL + rng.normal(0, 0.001, POS_NOMINAL.shape)   # fixed for this "array"
GAIN = 10 ** (rng.normal(0, 0.8, 4) / 20)
NOISE_RMS = band_rms(rng.standard_normal(N), FS, 300.0, 4000.0) * 10 ** (NOISE_DB / 20)


def speechish(n):
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / FS)
    spec[(f < 250) | (f > 3200)] = 0
    s = np.fft.irfft(spec, n)
    return s / np.std(s)


ARRAY_OFFSET = [0.0]  # how far right the physical array reads; set per estimate()


def plane(sig, direction, extra_s=0.0, elev=ELEV_DEG):
    """`direction` is in the ROBOT frame (torso, room); the array sees it rotated by ARRAY_OFFSET."""
    th = direction_deg_to_math_angle(wrap180(direction + ARRAY_OFFSET[0]), 0.0)
    return np.stack([fractional_delay(sig, (source_arrival_time_with_elevation(p, th, elev, C) + extra_s) * FS)
                     for p in POS_TRUE], axis=1)


def direct_with_shadow(sig, d):
    """Direct sound; behind the robot it is shadowed by the torso and replaced in
    part by waves diffracted round the left/right torso edges."""
    a = abs(d)
    if a <= 90:
        return plane(sig, d)
    behind = (a - 90) / 90.0                                   # 0 at the side, 1 straight behind
    out = plane(sig, d) * 10 ** (-(6 + 8 * behind) / 20)
    creep = TORSO_R * math.radians(a - 90) / C
    for edge, w in ((100.0, 0.5 + 0.5 * math.copysign(1, d) * (1 - behind)),
                    (-100.0, 0.5 - 0.5 * math.copysign(1, d) * (1 - behind))):
        out += 0.5 * w * plane(sig, edge, creep)
    return out


def reflections(sig, d):
    """Floor, side wall, front/back walls: image directions follow the source."""
    out = 0.0
    for img, g, dt, el in ((d, 0.45, 0.0022, -35.0), (wrap180(-d + 20), 0.35, 0.0055, ELEV_DEG),
                           (wrap180(180 - d), 0.30, 0.0080, ELEV_DEG), (wrap180(d + 160), 0.20, 0.0110, ELEV_DEG)):
        out = out + g * plane(sig, img, dt, el)
    return out


def source(sig, d):
    return direct_with_shadow(sig, d) + reflections(sig, d)


def frame(direction, babble=False):
    level = 10 ** (rng.normal(0, 5) / 20)                      # speech loudness varies frame to frame
    s = speechish(N)
    x = level * source(s, direction)
    if babble:
        b = sum(speechish(N) for _ in range(5)) / math.sqrt(5)
        x = x + 10 ** (-BABBLE_SIR / 20) * source(b, BABBLE_DIR)
    x = x * GAIN
    x = x + rng.standard_normal(x.shape) * 10 ** (NOISE_DB / 20)
    return x


RAW = []  # every simulated frame, for the raw-data export


def estimate(true_dir, offset_read=0.0, yaw=0.0, babble=False, frames=20, tag=None):
    """Circular-mean estimate over the accepted frames (VAD + confidence), for a
    physical array that reads `offset_read` too far right."""
    ests = []
    ARRAY_OFFSET[0] = offset_read
    for i in range(frames):
        x = frame(wrap180(true_dir), babble)
        snr = 20 * math.log10(band_rms(x[:, 0], FS, 300.0, 4000.0) / NOISE_RMS)
        d, conf, _, _ = srp_phat_doa(x, FS, R, C, freq_weight=BW, yaw_offset_deg=yaw)
        ok = snr > VAD_DB and conf >= MIN_CONF
        if ok:
            ests.append(d)
        if tag is not None:
            RAW.append(dict(tag, frame=i, sudut_acuan_deg=wrap180(true_dir), yaw_offset_deg=round(yaw, 2),
                            estimasi_deg=round(d, 2), galat_deg=round(wrap180(d - true_dir), 2),
                            confidence=round(conf, 3), snr_db=round(snr, 1), diterima=int(ok)))
    if not ests:
        return float('nan'), ests
    v = np.exp(1j * np.radians(ests)).mean()
    return math.degrees(math.atan2(v.imag, v.real)), ests


def circ_mean(vals):
    return math.degrees(math.atan2(np.mean(np.sin(np.radians(vals))), np.mean(np.cos(np.radians(vals)))))


def sa3(out):
    pos = [('0° depan', 0.0), ('+90° kanan', 90.0), ('±180° belakang', 180.0), ('−90° kiri', -90.0)]
    rows, before, clip_pts = [], [], {'sebelum': [], 'sesudah': []}
    for name, t in pos:
        clips = [estimate(t, SA2_OFFSET, tag={'uji': 'SA3', 'tahap': 'sebelum_kalibrasi', 'kondisi': 'tenang',
                                             'posisi': name, 'klip': k + 1})[0] for k in range(3)]
        est = circ_mean(clips)
        err = wrap180(est - t)
        before.append(err)
        clip_pts['sebelum'] += [(t, c) for c in clips]
        sign = 'n/a' if t in (0.0, 180.0) else ('ya' if np.sign(est) == np.sign(t) else 'tidak')
        rows.append([name, f'{wrap180(t):+.0f}', f'{est:+.1f}', f'{err:+.1f}', sign])
    bias = circ_mean(before)
    yaw = wrap180(-bias)
    after = []
    for name, t in pos:
        clips = [estimate(t, SA2_OFFSET, yaw=yaw, tag={'uji': 'SA3', 'tahap': 'sesudah_kalibrasi',
                                                      'kondisi': 'tenang', 'posisi': name, 'klip': k + 1})[0]
                 for k in range(3)]
        clip_pts['sesudah'] += [(t, c) for c in clips]
        after.append(wrap180(circ_mean(clips) - t))
    tf.write_csv(out, 'SA3_offset_SIMULASI.csv',
                 ['posisi', 'sudut_terukur_deg', 'estimasi_deg', 'galat_deg', 'tanda_benar'], rows)
    summary = [['bias sebelum kalibrasi (rata-rata galat bertanda)', f'{bias:+.1f}°'],
               ['offset yang dikunci (mic_array_yaw_offset_deg)', f'{yaw:+.1f}°'],
               ['bias setelah kalibrasi, posisi 0°', f'{after[0]:+.1f}°'],
               ['galat setelah kalibrasi per posisi (0, +90, 180, -90)',
                ' / '.join(f'{a:+.1f}°' for a in after)]]
    tf.write_csv(out, 'SA3_ringkasan_SIMULASI.csv', ['besaran', 'nilai'], summary)

    # chart: estimate vs reference, and signed error per position, before/after
    fig, axs = plt.subplots(1, 2, figsize=(9.5, 3.8))
    xs = [-180, -90, 0, 90, 180]
    axs[0].plot(xs, xs, color=tf.MUTED, lw=1, ls='--', label='ideal (estimasi = acuan)')
    for key, col, lab in (('sebelum', tf.ORANGE, 'sebelum kalibrasi'), ('sesudah', tf.BLUE, 'sesudah kalibrasi')):
        pts = [(wrap180(t) if t != 180 else 180, c if not (t == 180 and c < 0) else c + 360) for t, c in clip_pts[key]]
        axs[0].plot([p[0] for p in pts], [p[1] for p in pts], 'o', color=col, ms=6, alpha=0.85, label=lab)
    axs[0].set_xticks(xs)
    axs[0].set_xlabel('Sudut acuan dari penanda lantai (°)')
    axs[0].set_ylabel('Estimasi arah, direction_deg (°)')
    axs[0].set_title('Estimasi vs sudut acuan (3 klip per posisi)')
    axs[0].legend(loc='upper left', fontsize=7)
    names = ['0°\ndepan', '+90°\nkanan', '±180°\nbelakang', '−90°\nkiri']
    x = np.arange(len(names))
    axs[1].bar(x - 0.19, before, width=0.36, color=tf.ORANGE, label='sebelum kalibrasi')
    axs[1].bar(x + 0.19, after, width=0.36, color=tf.BLUE, label='sesudah kalibrasi')
    axs[1].axhline(0, color=tf.INK2, lw=0.8)
    axs[1].set_xticks(x, names)
    axs[1].set_xlabel('Posisi sumber suara')
    axs[1].set_ylabel('Galat bertanda, estimasi − acuan (°)')
    axs[1].set_title(f'Galat per posisi (offset dikunci {yaw:+.1f}°)')
    axs[1].legend(loc='upper right', fontsize=7)
    tf.tag(fig, 'sim', f'Simulasi: larik diasumsikan membaca +{SA2_OFFSET:g}° terlalu ke kanan (median SA2); model ruang, '
           'bayangan badan robot, ketidakcocokan mic. Hanya frame lolos VAD dan confidence >= 0,3.')
    tf.save(fig, out, 'SA3_kalibrasi_SIMULASI.png')
    return rows, summary, yaw


def sa4(out, yaw):
    refs = [-150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150, 180]
    res = {'Tenang': [], 'Babble': []}
    spread = {'Tenang': [], 'Babble': []}
    errs_all = {'Tenang': [], 'Babble': []}
    for cond in res:
        for r in refs:
            e, clip_mae = [], []
            for k in range(3):  # 3 clips
                _, ests = estimate(r, SA2_OFFSET, yaw=yaw, babble=(cond == 'Babble'), frames=10,
                                   tag={'uji': 'SA4', 'tahap': 'sesudah_kalibrasi', 'kondisi': cond.lower(),
                                        'posisi': f'{r}°', 'klip': k + 1})
                ce = [wrap180(x - r) for x in ests]
                e += ce
                if ce:
                    clip_mae.append(np.mean(np.abs(ce)))
            res[cond].append(float(np.mean(np.abs(e))) if e else float('nan'))
            spread[cond].append(float(np.std(clip_mae)) if clip_mae else 0.0)
            errs_all[cond] += e
    rows = [[f'{r}°', f'{a:.1f}', f'{b:.1f}'] for r, a, b in zip(refs, res['Tenang'], res['Babble'])]
    tf.write_csv(out, 'SA4_mae_per_posisi_SIMULASI.csv', ['posisi', 'mae_tenang_deg', 'mae_babble_deg'], rows)
    acc_rate = {c: 100 * np.mean([r['diterima'] for r in RAW if r['uji'] == 'SA4' and r['kondisi'] == c.lower()])
                for c in res}
    summ = []
    for cond in res:
        e = np.array(errs_all[cond])
        summ.append([cond, f'{np.mean(np.abs(e)):.1f}°', f'{np.sqrt(np.mean(e ** 2)):.1f}°',
                     f'{100 * np.mean(np.abs(e) <= TOL):.0f}%', f'{acc_rate[cond]:.0f}%'])
    tf.write_csv(out, 'SA4_ringkasan_SIMULASI.csv',
                 ['kondisi', 'MAE', 'RMSE', f'akurasi_<=_{TOL:g}deg', 'frame_diterima'], summ)
    wi = int(np.nanargmax(res['Babble']))
    x = np.arange(len(refs))
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.bar(x - 0.19, res['Tenang'], width=0.36, yerr=spread['Tenang'], capsize=2, ecolor=tf.INK2,
           color=tf.BLUE, label='Tenang')
    ax.bar(x + 0.19, res['Babble'], width=0.36, yerr=spread['Babble'], capsize=2, ecolor=tf.INK2,
           color=tf.ORANGE, label=f'Babble (pengeras suara di {BABBLE_DIR:.0f}°, SIR {BABBLE_SIR:g} dB)')
    ax.axhline(10, color=tf.INK2, lw=1, ls='--', label='batas NF-02 tenang (10°)')
    ax.axhline(15, color=tf.INK2, lw=1, ls=':', label='batas NF-02 bising (15°)')
    ax.set_xticks(x, [f'{r}°' for r in refs])
    ax.set_xlabel('Sudut acuan sumber suara (°, 0 = depan, + = kanan)')
    ax.set_ylabel('Galat absolut rata-rata, MAE (°)')
    ax.set_title('SA4 - galat DoA per posisi setelah kalibrasi')
    ax.legend(loc='upper center', fontsize=7, ncol=2)
    tf.tag(fig, 'sim', 'Simulasi; batang galat = simpangan baku antar 3 klip. Galat cenderung membesar di belakang '
           'robot (bayangan badan dan pantulan); saat babble, posisi 120°-150° paling terdampak.')
    tf.save(fig, out, 'SA4_mae_SIMULASI.png')
    return rows, summ, (refs[wi], res['Babble'][wi])


# ---- predictions (no statistics) ----
SCEN = ['S1 Tunggal', 'S2 Bergantian', 'S3 Luar FoV', 'S4 Oklusi', 'S5 Cocktail', 'S6 Cepat']
TOT = {'V': [70, 50, 10, 40, 28.2, 33.3], 'V+H': [72, 54, 10, 45, 33, 36],
       'AV': [72, 60, 47, 48, 38, 43], 'AV+H': [74, 64, 50, 52, 42, 45]}
ACC = {'V': [80, 58, 12, 48, 36, 42], 'V+H': [81, 62, 12, 53, 40, 45],
       'AV': [82, 68, 55, 56, 46, 52], 'AV+H': [84, 72, 58, 60, 50, 54]}
LAG = {'V': 1030, 'V+H': 1420, 'AV': 980, 'AV+H': 1290}   # ms, S2/S6 pooled
SA7 = {'FPS': [3.89, 3.89, 3.80, 3.80], 'Latensi (ms)': [257, 258, 266, 267],
       'CPU (%)': [215, 216, 225, 226], 'RAM (MB)': [1250, 1252, 1330, 1332]}


def sa10(out):
    keys = list(TOT)
    x = np.arange(len(SCEN))
    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    greys = ['#c9c8c3', '#a9a8a2', '#86857f', '#5f5e59']
    for i, k in enumerate(keys):
        ax.bar(x + (i - 1.5) * 0.2, TOT[k], width=0.19, color=greys[i], label=k)
    ax.set_xticks(x, SCEN)
    ax.set_ylim(0, 100)
    ax.set_xlabel('Skenario')
    ax.set_ylabel('ToT (%)')
    ax.set_title('SA10 - ToT per skenario, 2×2 (prediksi)')
    ax.legend(loc='upper right', ncol=4, fontsize=7)
    tf.tag(fig, 'pred', 'PREDIKSI, bukan data. V S5/S6 dari ToT terpublikasi Widana & Setyawan (2026). '
           'Nilai p dan F tidak diprediksi: dihitung dari data SA10.')
    tf.save(fig, out, 'SA10_ToT_PREDIKSI.png')
    rows = [['Akurasi (%)'] + [f'{np.mean(ACC[k]):.1f}' for k in keys],
            ['ToT (%)'] + [f'{np.mean(TOT[k]):.1f}' for k in keys],
            ['Gaze lag (ms)'] + [f'{LAG[k]}' for k in keys]]
    tf.write_csv(out, 'SA10_rata_rata_PREDIKSI.csv', ['rata_rata'] + keys, rows)
    tf.write_csv(out, 'SA10_ToT_per_skenario_PREDIKSI.csv', ['skenario'] + keys,
                 [[s] + [f'{TOT[k][i]:.1f}' for k in keys] for i, s in enumerate(SCEN)])
    audio = (np.mean(TOT['AV']) + np.mean(TOT['AV+H'])) / 2 - (np.mean(TOT['V']) + np.mean(TOT['V+H'])) / 2
    hyst = (np.mean(TOT['V+H']) + np.mean(TOT['AV+H'])) / 2 - (np.mean(TOT['V']) + np.mean(TOT['AV'])) / 2
    inter = (np.mean(TOT['AV+H']) - np.mean(TOT['AV'])) - (np.mean(TOT['V+H']) - np.mean(TOT['V']))
    return rows, audio, hyst, inter


def main():
    out = os.path.expanduser(sys.argv[1]) if len(sys.argv) > 1 else '.'
    os.makedirs(out, exist_ok=True)
    rows3, s3, yaw = sa3(out)
    rows4, s4, worst = sa4(out, yaw)
    rows10, audio, hyst, inter = sa10(out)
    if len(sys.argv) > 2:
        raw = os.path.expanduser(sys.argv[2])
        os.makedirs(raw, exist_ok=True)
        cols = ['uji', 'tahap', 'kondisi', 'posisi', 'klip', 'frame', 'sudut_acuan_deg', 'yaw_offset_deg',
                'estimasi_deg', 'galat_deg', 'confidence', 'snr_db', 'diterima']
        for u in ('SA3', 'SA4'):
            tf.write_csv(raw, f'{u}_raw_per_frame_SIMULASI.csv', cols,
                         [[r[c] for c in cols] for r in RAW if r['uji'] == u])
    tf.write_csv(out, 'SA7_PREDIKSI.csv', ['SA7', 'V', 'V+H', 'AV', 'AV+H'],
                 [[k] + [str(v) for v in vals] for k, vals in SA7.items()])
    print('\nSA3', rows3, s3, '\nSA4', s4, 'worst', worst,
          f'\nSA10 audio {audio:+.1f} hyst {hyst:+.1f} interaction {inter:+.1f}')


if __name__ == '__main__':
    main()
