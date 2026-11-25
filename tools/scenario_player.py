#!/usr/bin/env python3
"""Run one scenario timeline and log its events: the operator, automated.

    python3 scenario_player.py <timeline.csv> --events <run>/events.csv
                               [--sink <pipewire-sink>] [--check]

Timeline CSV (lines starting with # are comments; header optional):
    t_sec,dur_sec,speaker,file
    5,8,A,voices/A_1.wav
    18,8,B,voices/B_1.wav
    31,8,A,
t_sec    when the speaker starts, seconds after the scenario starts
dur_sec  how long they speak
speaker  A, B, C ... (label written to events.csv as "A mulai" / "A selesai")
file     optional WAV clip, relative to the timeline file. Rows WITH a file are
         played by the NUC through --sink: speaker A on the LEFT channel,
         B on the RIGHT, anything else on both (put one loudspeaker of a
         stereo pair at A's mark and the other at B's mark). The clip is cut
         at dur_sec. Rows WITHOUT a file are spoken by a person: a big
         "A: BICARA" / "A: STOP" prompt is shown on this terminal at the
         right moment.
An optional line "end,<sec>" sets the total length (default: last end + 5 s).

Events are written as "epoch_sec,event" (same format as mark_events.sh):
"scenario_start", "A mulai", "A selesai", ..., "scenario_end". For played
clips the times come from the timeline relative to the moment playback
started (output latency of ~0.05-0.1 s is not corrected). For prompted
rows they are the moment the prompt was shown (the person's reaction time
comes on top).

--check only parses the timeline, builds the audio and prints the plan.
"""
import argparse
import csv
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave

RATE = 48000


def parse_timeline(path):
    rows, end = [], None
    with open(path) as f:
        for raw in csv.reader(f):
            if not raw or not raw[0].strip() or raw[0].strip().startswith('#'):
                continue
            cells = [c.strip() for c in raw]
            if cells[0].lower() == 't_sec':
                continue
            if cells[0].lower() == 'end':
                end = float(cells[1])
                continue
            t, dur, spk = float(cells[0]), float(cells[1]), cells[2]
            clip = cells[3] if len(cells) > 3 and cells[3] else ''
            if clip and not os.path.isabs(clip):
                clip = os.path.join(os.path.dirname(os.path.abspath(path)), clip)
            rows.append({'t': t, 'dur': dur, 'spk': spk, 'file': clip})
    if not rows:
        raise SystemExit(f'{path}: no timeline rows')
    rows.sort(key=lambda r: r['t'])
    last = max(r['t'] + r['dur'] for r in rows)
    return rows, (end if end is not None else last + 5.0)


def read_wav_mono(path):
    import numpy as np
    with wave.open(path) as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        data = w.readframes(n)
    if sw != 2:
        raise SystemExit(f'{path}: only 16-bit PCM WAV is supported (convert with ffmpeg -i in.x -ar 48000 -ac 1 -sample_fmt s16 out.wav)')
    x = np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768.0
    x = x.reshape(-1, ch).mean(axis=1)
    if sr != RATE:  # linear resample, fine for speech playback
        t_old = np.arange(len(x)) / sr
        t_new = np.arange(int(len(x) * RATE / sr)) / RATE
        x = np.interp(t_new, t_old, x).astype(np.float32)
    return x


def build_audio(rows, total, out_path):
    """Stereo WAV of the whole scenario; returns rows with the real end time."""
    import numpy as np
    length = max(total, max(r['t'] + r['dur'] for r in rows))
    buf = np.zeros((int(length * RATE) + RATE, 2), dtype=np.float32)
    for r in rows:
        if not r['file']:
            continue
        x = read_wav_mono(r['file'])[: int(r['dur'] * RATE)]
        r['dur'] = len(x) / RATE  # a shorter clip ends earlier
        i = int(r['t'] * RATE)
        chans = {'A': [0], 'B': [1]}.get(r['spk'].upper(), [0, 1])
        for c in chans:
            buf[i:i + len(x), c] += x
    peak = float(np.max(np.abs(buf))) or 1.0
    if peak > 1.0:
        buf /= peak
    pcm = (buf * 32767).astype('<i2')
    with wave.open(out_path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def player_cmd(sink, path):
    if shutil.which('pw-play'):
        return ['pw-play', '--target', sink, path]
    if shutil.which('paplay'):
        return ['paplay', f'--device={sink}', path]
    raise SystemExit('neither pw-play nor paplay found')


def banner(text):
    line = '=' * 44
    print(f'\n\n{line}\n{line}\n      {text}\n{line}\n{line}\n', flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('timeline')
    ap.add_argument('--events', required=True)
    ap.add_argument('--sink', default='', help='PipeWire sink for the clips (pactl list sinks short)')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()

    rows, total = parse_timeline(a.timeline)
    has_audio = any(r['file'] for r in rows)
    if has_audio and not a.sink and not a.check:
        raise SystemExit('timeline has audio clips: pass --sink (NOT the robot speaker), '
                         'see `pactl list sinks short`')

    wav = None
    if has_audio:
        wav = os.path.join(tempfile.gettempdir(), f'brone_scenario_{os.getpid()}.wav')
        build_audio(rows, total, wav)
    total = max(total, max(r['t'] + r['dur'] for r in rows) + 1.0)

    events = sorted([(r['t'], f"{r['spk']} mulai", r) for r in rows]
                    + [(r['t'] + r['dur'], f"{r['spk']} selesai", r) for r in rows],
                    key=lambda e: e[0])
    if a.check:
        print(f'total {total:.1f} s, audio: {"yes -> " + wav if wav else "no (people, prompted)"}')
        for t, name, r in events:
            print(f'  {t:6.1f}  {name:12s} {"clip" if r["file"] else "prompt"}')
        if wav:
            os.remove(wav)
        return

    os.makedirs(os.path.dirname(os.path.abspath(a.events)) or '.', exist_ok=True)
    new = not os.path.isfile(a.events) or os.path.getsize(a.events) == 0
    log = open(a.events, 'a', newline='')
    w = csv.writer(log)
    if new:
        w.writerow(['epoch_sec', 'event'])

    def put(epoch, name):
        w.writerow([f'{epoch:.4f}', name])
        log.flush()

    prompted = [e for e in events if not e[2]['file']]
    if prompted:
        for k in (3, 2, 1):
            print(f'Skenario mulai dalam {k} ...', flush=True)
            time.sleep(1)

    player = None
    t0 = time.time()
    if wav:
        player = subprocess.Popen(player_cmd(a.sink, wav),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    put(t0, 'scenario_start')
    if wav:  # clip events are known from the timeline: log them up front
        for t, name, r in events:
            if r['file']:
                put(t0 + t, name)
    try:
        for t, name, r in events:
            if r['file']:
                continue
            delay = t0 + t - time.time()
            if delay > 0:
                time.sleep(delay)
            put(time.time(), name)
            spk = r['spk']
            banner(f'{spk}: BICARA' if name.endswith('mulai') else f'{spk}: STOP')
        delay = t0 + total - time.time()
        if delay > 0:
            time.sleep(delay)
    finally:
        if player:
            try:
                player.wait(timeout=5)
            except subprocess.TimeoutExpired:
                player.terminate()
            err = player.stderr.read().decode(errors='replace').strip()
            if player.returncode not in (0, None) or err:
                print(f'player: exit {player.returncode} {err}', file=sys.stderr)
            os.remove(wav)
        put(time.time(), 'scenario_end')
        log.close()
        with open(a.events) as f:  # clip events were written up front: re-sort by time
            body = list(csv.reader(f))
        with open(a.events, 'w', newline='') as f:
            csv.writer(f).writerows([body[0]] + sorted(body[1:], key=lambda r: float(r[0])))


if __name__ == '__main__':
    main()
