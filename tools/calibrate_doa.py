#!/usr/bin/env python3
"""Calibrate the mic-array direction reference (mic_array_yaw_offset_deg).

Audio only: it needs /audio/cue (real_mic_array_node + gcc_phat_node running),
NOT the gaze node, op3_manager or servo power. Put a continuous sound source
(speech or pink noise from a phone/speaker, NOT the robot's own speaker) at
known angles around the robot and run:

    source /opt/ros/jazzy/setup.bash
    source ~/brone/03_gaze/gaze_ws/install/setup.bash
    python3 calibrate_doa.py --angles=-90,-60,-30,0,30,60,90 --secs 8

Angle convention (same as AudioCue.direction_deg): 0 = straight ahead of the
robot, negative = left, positive = right. For every angle the script collects
frames with is_speech == true and confidence >= --min-conf, then fits
    measured = slope * true + offset      (slope = +1, or -1 if mirrored)
and prints the mic_array_yaw_offset_deg to set. Run it with the CURRENT yaw
offset in the YAML and pass that value as --current-yaw.
"""
import argparse
import csv
import math
import os
import time


def ts():
    return time.strftime('[%H:%M:%S]')


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def circ_mean_deg(values):
    s = sum(math.sin(math.radians(v)) for v in values)
    c = sum(math.cos(math.radians(v)) for v in values)
    return math.degrees(math.atan2(s, c))


def circ_std_deg(values):
    m = circ_mean_deg(values)
    return math.sqrt(sum(wrap180(v - m) ** 2 for v in values) / len(values))


def fit_mapping(pairs):
    """pairs: [(true_deg, measured_deg)]. Returns dict for the better of
    slope +1 / -1: slope, offset (circular mean of measured - slope*true),
    rms (spread of the residual around that offset)."""
    best = None
    for slope in (1.0, -1.0):
        resid = [wrap180(m - slope * t) for t, m in pairs]
        off = circ_mean_deg(resid)
        rms = math.sqrt(sum(wrap180(r - off) ** 2 for r in resid) / len(resid))
        cand = {'slope': slope, 'offset': off, 'rms': rms}
        if best is None or cand['rms'] < best['rms']:
            best = cand
    return best


def recommend(current_yaw, fit):
    """direction = wrap180(yaw - theta_est), so the corrected yaw is
    current_yaw - offset (valid when slope == +1)."""
    return wrap180(current_yaw - fit['offset'])


def collect(node, secs, min_conf, rclpy, state):
    rows = []
    state['rows'] = rows
    deadline = time.time() + secs
    while time.time() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--angles', default='-90,-60,-30,0,30,60,90',
                    help="comma list; use --angles=-90,... because of the leading minus")
    ap.add_argument('--secs', type=float, default=8.0)
    ap.add_argument('--min-conf', type=float, default=0.3)
    ap.add_argument('--current-yaw', type=float, default=0.0,
                    help='mic_array_yaw_offset_deg currently in the YAML')
    ap.add_argument('--out-dir', default='~',
                    help='folder for the raw-frames CSV (default: home), e.g. data/calibration')
    ap.add_argument('--tag', default='',
                    help='added to the file name, e.g. before / after / noise')
    args = ap.parse_args()
    angles = [float(a) for a in args.angles.split(',')]

    import rclpy
    from audio_gaze_msgs.msg import AudioCue

    rclpy.init()
    node = rclpy.create_node('calibrate_doa')
    state = {'rows': []}

    def on_cue(msg):
        if msg.is_speech and msg.confidence >= args.min_conf:
            state['rows'].append((msg.direction_deg, msg.confidence))

    node.create_subscription(AudioCue, '/audio/cue', on_cue, 10)

    pairs, log = [], []
    for true_deg in angles:
        input(f'\n{ts()} Place the source at {true_deg:+.0f} deg (0=ahead, +right) and start '
              f'sound; press Enter to record {args.secs:.0f}s ... ')
        rows = collect(node, args.secs, args.min_conf, rclpy, state)
        if len(rows) < 5:
            print(f'{ts()}   only {len(rows)} usable frames -> skipped (louder source? '
                  f'closer? check is_speech/confidence)')
            continue
        dirs = [r[0] for r in rows]
        mean = circ_mean_deg(dirs)
        std = circ_std_deg(dirs)
        conf = sum(r[1] for r in rows) / len(rows)
        print(f'{ts()}   true {true_deg:+7.1f}  measured {mean:+7.1f}  std {std:5.1f}  '
              f'conf {conf:.2f}  frames {len(rows)}')
        pairs.append((true_deg, mean))
        log += [(true_deg, d, c) for d, c in rows]

    out_dir = os.path.expanduser(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    tag = f'_{args.tag}' if args.tag else ''
    path = os.path.join(out_dir, time.strftime(f'doa_calib_%Y%m%d_%H%M%S{tag}.csv'))
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['true_deg', 'direction_deg', 'confidence'])
        w.writerows(log)
    print(f'\n{ts()} raw frames saved to {path}')

    if len(pairs) < 3:
        print(f'{ts()} Not enough angles measured to fit a mapping.')
        return
    fit = fit_mapping(pairs)
    print(f"\n{ts()} best fit: measured = {fit['slope']:+.0f} * true {fit['offset']:+.1f} deg "
          f"(residual rms {fit['rms']:.1f} deg)")
    if fit['slope'] < 0:
        print(f'{ts()} Mirrored: the mics are numbered clockwise. Set raw_channel_indices: '
              '[0, 3, 2, 1] in real_audio_params.yaml, restart both audio nodes '
              'and run this again.')
    else:
        print(f"{ts()} Set mic_array_yaw_offset_deg: {recommend(args.current_yaw, fit):+.1f} "
              f"(was {args.current_yaw:+.1f}), keep mic_start_angle_deg: 0.0, restart "
              f"gcc_phat_node, then re-run to verify (|error| well under 8 deg).")
    if fit['rms'] > 15:
        print(f'{ts()} WARNING: residual spread is large; the mapping is not consistent '
              '(noise, reflections, or too few/poor angles).')


if __name__ == '__main__':
    main()
