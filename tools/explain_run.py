#!/usr/bin/env python3
"""Tulis narasi keputusan gaze satu run: apa yang dilihat/didengar robot, bagaimana
FIS menilai tiap orang, siapa yang dipilih dan kenapa, dan apa yang dilakukan servo.

    python3 tools/explain_run.py data/runs/<RUN>            -> <RUN>/explain.md
    python3 tools/explain_run.py data/runs/<RUN> --stdout   (cetak saja)
    python3 tools/explain_run.py data/runs/*                (banyak run sekaligus)
    python3 tools/explain_run.py <RUN> --detail              (+ tabel FIS di tiap perpindahan target)

Input (dibuat brone_auto.sh / bag_to_csv.py):
    <RUN>/csv/decisions.jsonl   satu JSON per tick gaze ("decision": audio -> fis -> pilih -> aksi)
                                (run lama tanpa file ini: csv/gaze_metrics.csv, lebih sedikit detail)
    <RUN>/events.csv            scenario_start/_end, "A mulai"/"A selesai", trigger, mark
    <RUN>/info.txt, timeline.csv (posisi orang)

Hanya PERUBAHAN yang ditulis. Perubahan yang bertahan kurang dari --min-sec
(default 0,4 s) tidak dijadikan baris sendiri, tetapi dihitung sebagai "kedip"
di ringkasan, supaya bolak-balik tetap terlihat tanpa membanjiri narasi.
Waktu ditulis mm:ss.s sejak scenario_start (atau trigger / tick pertama).
"""
import argparse
import csv
import json
import os
import sys
from collections import Counter

CABANG_TXT = {
    'TRACK': 'TRACK: kepala mengejar wajah target',
    'DEADBAND': 'DIAM DI TARGET: wajah dalam deadband (±10%), servo tidak digerakkan',
    'TRACK_DITAHAN': 'TRACK DITAHAN: search sedang mengunci arah suara',
    'SEARCH': 'SEARCH: kepala menoleh ke arah suara',
    'SEARCH_SAMPAI': 'SEARCH: kepala sudah di arah suara, menahan',
    'NOD': 'MENGANGGUK: target stabil > 2 s',
    'DIAM': 'DIAM: tidak ada perintah servo',
}
AUDIO_TXT = {
    'audio_mati': 'audio mati (kondisi V)',
    'belum_ada_cue': 'belum ada /audio/cue',
    'tidak_bicara': 'hening (VAD: tidak bicara)',
    'cue_basi': 'cue basi (> timeout)',
    'conf_rendah': 'suara dibuang: confidence di bawah ambang',
    'robot_bicara': 'suara diabaikan: robot sendiri sedang bicara',
    'bicara': 'bicara',
}
SEARCH_EV_TXT = {
    'lock': 'arah suara DIKUNCI, kepala menoleh',
    'relock': 'suara lain di arah berbeda -> KUNCI ULANG',
    'speaker': 'pembicara sudah terlihat di kamera -> search dilepas',
    'arrive': 'kepala SAMPAI di arah kunci -> mulai menunggu / menyapu',
    'turn_timeout': 'belum sampai setelah batas waktu -> mulai menunggu',
    'found': 'orang DITEMUKAN -> kembali tracking',
    'timeout': 'tidak ada orang di arah itu -> mendengarkan lagi',
}
PILIH_TXT = {
    'skor_tertinggi': 'skor FIS tertinggi',
    'hysteresis': 'ditahan hysteresis',
    'talk_lock': 'dikunci percakapan (talk)',
    'tidak_ada_orang': 'tidak ada orang',
}


def read_csv(path):
    if not os.path.isfile(path):
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def load_ticks(run):
    p = os.path.join(run, 'csv', 'decisions.jsonl')
    if os.path.isfile(p):
        with open(p) as f:
            return [json.loads(l) for l in f if l.strip()], True
    rows = read_csv(os.path.join(run, 'csv', 'gaze_metrics.csv'))
    ticks = []
    for r in rows:
        d = {}
        for k, v in r.items():
            if v is None or v in ('', 'None'):
                d[k] = None
                continue
            if v in ('True', 'False'):
                d[k] = v == 'True'
                continue
            try:
                d[k] = json.loads(v)
            except ValueError:
                d[k] = v
        ticks.append(d)
    return ticks, False


def info(run):
    out = {}
    p = os.path.join(run, 'info.txt')
    if os.path.isfile(p):
        for line in open(p):
            if ':' in line:
                k, v = line.split(':', 1)
                out[k.strip()] = v.strip()
    return out


def positions(run):
    p = os.path.join(run, 'timeline.csv')
    pos = []
    if os.path.isfile(p):
        for line in open(p):
            parts = [x.strip() for x in line.strip().split(',')]
            if parts and parts[0] == 'pos' and len(parts) >= 3:
                pos.append((parts[1], parts[2], parts[4] if len(parts) > 4 else ''))
    return pos


def fmt_t(sec):
    sign = '-' if sec < 0 else ''
    sec = abs(sec)
    return f'{sign}{int(sec // 60):02d}:{sec % 60:04.1f}'


def deg(x):
    return '—' if x is None else f'{x:+.0f}°'


def pan_deg(rad):
    # pan positif (rad) = kepala ke KIRI robot = sudut negatif di konvensi BRONE
    return None if rad is None else -rad * 57.29578


def fis_of(d):
    """Per orang: id, skor, cues penting. Run baru: decision.fis; run lama: participants."""
    dec = d.get('decision') or {}
    if dec.get('fis') is not None:
        return dec['fis']
    out = []
    for p in d.get('participants') or []:
        out.append({'id': p.get('id'), 'skor_ema': p.get('score'), 'azimuth_deg': p.get('azimuth_deg'),
                    'cues': {'speech': int(bool(p.get('is_speaking'))),
                             'audio_speech': int(bool(p.get('audio_speech'))),
                             'visual_speech': int(bool(p.get('visual_speech')))}})
    return out


def person_txt(p, audio_on):
    c = p.get('cues') or {}
    bits = [f"skor {p.get('skor_ema', 0):.3f}"]
    if p.get('skor_mentah') is not None:
        bits[0] += f" (mentah {p['skor_mentah']:.3f})"
    bits.append(f"di {deg(p.get('azimuth_deg'))}")
    if c.get('speech'):
        src = '+'.join(s for s, k in (('suara', 'audio_speech'), ('bibir', 'visual_speech')) if c.get(k))
        bits.append(f'BICARA ({src or "?"})')
    else:
        bits.append('diam')
    if audio_on and p.get('audio_diff_deg') is not None:
        bits.append(f"selisih ke suara {p['audio_diff_deg']:.0f}°")
    for k, lbl in (('direct_gaze', 'menatap robot'), ('pointing', 'menunjuk'), ('waving', 'melambai')):
        if c.get(k):
            bits.append(lbl)
    if c.get('angle') is not None:
        bits.append(f"angle {c['angle']:.2f}")
    if c.get('proximity') is not None:
        bits.append(f"proximity {c['proximity']:.2f}")
    return f"id {p.get('id')}: " + ', '.join(bits)


def fis_table(people):
    keys = ['proximity', 'angle', 'speech', 'audio_speech', 'visual_speech', 'direct_gaze',
            'body_orientation', 'pointing', 'waving']
    head = '| id | az | ' + ' | '.join(keys) + ' | Δsuara | mentah | EMA |'
    lines = [head, '|' + '---|' * (len(keys) + 5)]
    for p in sorted(people, key=lambda q: -(q.get('skor_ema') or 0)):
        c = p.get('cues') or {}
        vals = [('' if c.get(k) is None else (f'{c[k]:.2f}' if isinstance(c[k], float) else str(c[k])))
                for k in keys]
        lines.append(f"| {p.get('id')} | {deg(p.get('azimuth_deg'))} | " + ' | '.join(vals)
                     + f" | {'' if p.get('audio_diff_deg') is None else round(p['audio_diff_deg'])} "
                     + f"| {'' if p.get('skor_mentah') is None else format(p['skor_mentah'], '.3f')} "
                     + f"| {(p.get('skor_ema') or 0):.3f} |")
    return lines


class Debounce:
    """Nilai baru baru 'resmi' bila bertahan >= min_sec. Yang lebih pendek dihitung kedip."""

    def __init__(self, min_sec):
        self.min_sec = min_sec
        self.value = object()
        self.cand = None
        self.cand_t = None
        self.cand_d = None
        self.blips = 0

    def feed(self, t, v, d):
        """Kembalikan (t_mulai, nilai, tick_saat_mulai) saat nilai resmi berubah."""
        if v == self.value:
            if self.cand is not None:
                self.blips += 1
            self.cand = None
            return None
        if self.cand is None or v != self.cand:
            if self.cand is not None:
                self.blips += 1
            self.cand, self.cand_t, self.cand_d = v, t, d
        if t - self.cand_t >= self.min_sec:
            self.value = self.cand
            out = (self.cand_t, self.cand, self.cand_d)
            self.cand = None
            return out
        return None


def explain(run, min_sec=0.4, detail=False):
    ticks, rich = load_ticks(run)
    inf = info(run)
    name = os.path.basename(run.rstrip('/'))
    L = [f'# Narasi keputusan: {name}', '']
    if inf:
        L.append(f"- **Kondisi:** {inf.get('condition', '?')}")
        if inf.get('options'):
            L.append(f"- **Opsi:** `{inf['options']}`")
    for who, d_, note in positions(run):
        L.append(f'- **Posisi {who}:** {float(d_):+.0f}° ({note})')
    if not ticks:
        L += ['', '_Tidak ada data gaze (csv/decisions.jsonl atau csv/gaze_metrics.csv). '
                  'Jalankan dulu `python3 tools/bag_to_csv.py <RUN>`._']
        return '\n'.join(L) + '\n'
    if not rich:
        L.append('- _Run lama (tanpa jejak `decision`): alasan FIS dan cabang servo tidak tersedia, '
                 'narasi disusun dari kolom gaze_metrics._')

    ev = read_csv(os.path.join(run, 'events.csv'))
    evs = []
    for r in ev:
        try:
            evs.append((float(r['epoch_sec']), r['event']))
        except (KeyError, TypeError, ValueError):
            pass
    ep = lambda d: d.get('bag_epoch_sec')
    t0 = next((e for e, n in evs if n == 'scenario_start'), None) \
        or next((e for e, n in evs if n == 'trigger'), None) or ep(ticks[0]) or 0.0
    t_end = next((e for e, n in evs if n == 'scenario_end'), None)
    L += [f'- **Tick gaze:** {len(ticks)} '
          f'({len(ticks) / max(1e-6, (ep(ticks[-1]) or 0) - (ep(ticks[0]) or 0)):.1f}/s)', '',
          '## Kronologi', '',
          '`mm:ss.s` sejak skenario mulai. ▶ = aba-aba skenario/operator; '
          f'perubahan < {min_sec:.1f} s tidak ditulis (dihitung kedip).', '']

    items = [(e, 0, f'▶ **{n}**') for e, n in evs
             if n not in ('trigger',) and not n.startswith('video_') and not n.startswith('audio_wav')]

    dbo_mode, dbo_tgt, dbo_aud, dbo_ppl, dbo_on = (Debounce(min_sec) for _ in range(5))
    stats = Counter()
    switches = 0
    last_tgt = None
    for d in ticks:
        e = ep(d)
        if e is None:
            continue
        dec = d.get('decision') or {}
        ppl = fis_of(d)
        aud = dec.get('audio') or {}
        audio_on = d.get('audio_mode') not in (None, 'off')
        # --- audio
        if rich:
            a_state = aud.get('status')
            a_key = (a_state, bool(aud.get('cocok_orang'))) if a_state == 'bicara' else (a_state,)
        else:
            a_key = ('bicara', bool(d.get('audio_matched_any'))) if d.get('audio_active') else ('tidak_bicara',)
        ch = dbo_aud.feed(e, a_key, d)
        if ch and audio_on:
            t, key, dd = ch
            dd_aud = (dd.get('decision') or {}).get('audio') or {}
            if key[0] == 'bicara':
                arah = dd_aud.get('arah_deg', dd.get('audio_direction_deg'))
                conf = dd_aud.get('conf')
                s = f"🔊 **SUARA** dari {deg(arah)}" + (f" (conf {conf:.2f})" if conf is not None else '')
                if key[1]:
                    near = [p for p in fis_of(dd) if (p.get('cues') or {}).get('audio_speech')]
                    s += ' → cocok dengan ' + ', '.join(f"id {p['id']} di {deg(p.get('azimuth_deg'))}" for p in near)
                else:
                    vis = fis_of(dd)
                    tol = dd_aud.get('toleransi_deg', 15)
                    s += (' → **tidak cocok** dengan orang terlihat'
                          + (' (' + ', '.join('id %s %s' % (p.get('id'), deg(p.get('azimuth_deg'))) for p in vis)
                             + f'; toleransi ±{tol:.0f}°)' if vis else ' (tidak ada orang di kamera)'))
            else:
                s = f"🔇 {AUDIO_TXT.get(key[0], key[0])}"
            items.append((t, 1, s))
        # --- orang terlihat
        ids = tuple(sorted(p.get('id') for p in ppl))
        ch = dbo_ppl.feed(e, ids, d)
        if ch:
            t, ids_, dd = ch
            if ids_:
                items.append((t, 2, '👁 terlihat: ' + '; '.join(person_txt(p, audio_on) for p in fis_of(dd))))
            else:
                items.append((t, 2, '👁 tidak ada orang di kamera'))
        # --- target
        pil = dec.get('pilih') or {}
        tgt = pil.get('target', d.get('target_id')) if ppl else None
        ch = dbo_tgt.feed(e, tgt, d)
        if ch:
            t, tgt_, dd = ch
            if tgt_ is not None:
                ps = fis_of(dd)
                pdd = (dd.get('decision') or {}).get('pilih') or {}
                why = PILIH_TXT.get(pdd.get('alasan'), pdd.get('alasan') or 'skor FIS tertinggi')
                if pdd.get('selisih_skor') is not None:
                    why += f", unggul {pdd['selisih_skor']:+.3f}"
                prev = f'id {last_tgt} → ' if last_tgt is not None and last_tgt != tgt_ else ''
                if last_tgt is not None and last_tgt != tgt_:
                    switches += 1
                s = f'🎯 **TARGET** {prev}id {tgt_} ({why})'
                for p in sorted(ps, key=lambda q: -(q.get('skor_ema') or 0)):
                    s += f"\n    - {person_txt(p, audio_on)}"
                if detail and rich:
                    s += '\n\n' + '\n'.join('    ' + x for x in fis_table(ps)) + '\n'
                items.append((t, 3, s))
                last_tgt = tgt_
        # --- cabang servo
        aksi = dec.get('aksi')
        if aksi:
            eff = aksi[-1]
            mode = eff.get('cabang')
            if mode in ('TRACK', 'DEADBAND'):
                mode = 'DEADBAND' if all(a.get('cabang') == 'DEADBAND' for a in aksi) else 'TRACK'
        else:
            ss = d.get('audio_search_state')
            mode = ('SEARCH' if d.get('audio_search_active') else
                    'TRACK' if d.get('participants') else 'DIAM')
            if ss and ss not in ('idle', None) and d.get('audio_search_active'):
                mode = f'SEARCH'
        stats[mode] += 1
        sstate = (dec.get('search') or {}).get('state', d.get('audio_search_state'))
        mkey = (mode, sstate if mode.startswith('SEARCH') or mode == 'TRACK_DITAHAN' else None)
        ch = dbo_mode.feed(e, mkey, d)
        if ch:
            t, (mode_, ss_), dd = ch
            eff = ((dd.get('decision') or {}).get('aksi') or [{}])[-1]
            s = f"🤖 **{CABANG_TXT.get(mode_, mode_)}**"
            if ss_ and ss_ != 'idle':
                s += f' [search: {ss_}]'
            if mode_ == 'TRACK' and eff.get('gain') is not None:
                s += f" — error {eff.get('error', 0):.2f}, gain {eff['gain']:.3f}"
            if mode_.startswith('SEARCH') and eff.get('arah_deg') is not None:
                s += f" — menuju {deg(eff['arah_deg'])}"
            s += f" · kepala {deg(pan_deg(dd.get('command_pan')))}"
            items.append((t, 4, s))
        # --- on target
        ch = dbo_on.feed(e, bool(d.get('is_on_target')), d)
        if ch and ch[1]:
            items.append((ch[0], 5, f"✅ on target (error {ch[2].get('error_px') or 0:.0f} px)"))
        elif ch and dbo_on.blips >= 0 and items and any(x[1] == 5 for x in items):
            ep_ = ch[2].get('error_px')
            items.append((ch[0], 5, '⭕ lepas target' + (f' (error {ep_:.0f} px)' if ep_ else '')))
        # --- search events: selalu
        for evn in (dec.get('search') or {}).get('events', d.get('audio_search_events') or []):
            lock = d.get('audio_search_lock_deg')
            items.append((e, 6, f"🔎 SEARCH: {SEARCH_EV_TXT.get(evn, evn)}"
                                + (f' ({deg(lock)})' if lock is not None else '')))
            stats['ev_' + evn] += 1

    items.sort(key=lambda x: (x[0], x[1]))
    for t, _, s in items:
        tag = fmt_t(t - t0)
        if t_end is not None and t > t_end + 1:
            tag += ' (setelah skenario)'
        L.append(f'- `{tag}` {s}')

    n = sum(v for k, v in stats.items() if not k.startswith('ev_')) or 1
    on = sum(1 for d in ticks if d.get('is_on_target'))
    L += ['', '## Ringkasan', '',
          f'- **Perpindahan target:** {switches}',
          f"- **Kedip** (perubahan < {min_sec:.1f} s): target {dbo_tgt.blips}, cabang servo {dbo_mode.blips}, "
          f'audio {dbo_aud.blips}',
          f'- **On target:** {100 * on / len(ticks):.0f}% tick',
          '- **Search:** ' + (', '.join(f"{k[3:]} {v}×" for k, v in sorted(stats.items()) if k.startswith('ev_'))
                             or 'tidak ada event'),
          '- **Cabang servo** (% tick): ' + ', '.join(
              f'{k} {100 * v / n:.0f}%' for k, v in stats.most_common() if not k.startswith('ev_'))]
    return '\n'.join(L) + '\n'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--min-sec', type=float, default=0.4)
    ap.add_argument('--detail', action='store_true', help='tabel FIS lengkap di tiap perpindahan target')
    ap.add_argument('--stdout', action='store_true')
    a = ap.parse_args()
    for run in a.runs:
        if not os.path.isdir(run):
            continue
        md = explain(run, a.min_sec, a.detail)
        if a.stdout:
            sys.stdout.write(md + '\n')
        else:
            out = os.path.join(run, 'explain.md')
            with open(out, 'w') as f:
                f.write(md)
            print(out)


if __name__ == '__main__':
    main()
