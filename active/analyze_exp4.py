#!/usr/bin/env python3
"""Deep analysis eksperimen_4: forced tilt + motor stall detection."""
import json
from rosbag2_py import SequentialReader, StorageOptions, ConverterOptions
from rclpy.serialization import deserialize_message
from std_msgs.msg import String
from sensor_msgs.msg import JointState

reader = SequentialReader()
storage_options = StorageOptions(uri='eksperimen_4', storage_id='mcap')
converter_options = ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr')
reader.open(storage_options, converter_options)

gaze_data = []
joint_data = []
joint_timestamps = []

while reader.has_next():
    topic, data, t = reader.read_next()
    if topic == '/experiment/gaze_metrics':
        msg = deserialize_message(data, String)
        try:
            d = json.loads(msg.data)
            gaze_data.append(d)
        except:
            pass
    elif topic == '/robotis/present_joint_states':
        msg = deserialize_message(data, JointState)
        if 'head_pan' in msg.name and 'head_tilt' in msg.name:
            idx_pan = msg.name.index('head_pan')
            idx_tilt = msg.name.index('head_tilt')
            joint_data.append({
                'pan': msg.position[idx_pan],
                'tilt': msg.position[idx_tilt]
            })
            joint_timestamps.append(t / 1e9)  # nanosec to sec

print("=" * 70)
print("  ANALISIS MENDALAM EKSPERIMEN 4 — TILT PAKSA + MOTOR STALL")
print("=" * 70)

if gaze_data:
    fps_vals = [d.get('fps', 0) for d in gaze_data if d.get('fps')]
    cmd_tilts = [d.get('command_tilt', 0) for d in gaze_data]
    act_tilts = [d.get('actual_tilt', 0) for d in gaze_data]
    cmd_pans = [d.get('command_pan', 0) for d in gaze_data]
    act_pans = [d.get('actual_pan', 0) for d in gaze_data]
    on_target = [d.get('is_on_target', False) for d in gaze_data]
    timestamps = [d.get('timestamp_sec', 0) for d in gaze_data]

    print(f"\n[PERFORMA UMUM] Total frames: {len(gaze_data)}, Duration: {max(timestamps):.1f}s")
    if fps_vals:
        print(f"  FPS       : min={min(fps_vals):.1f}, max={max(fps_vals):.1f}, avg={sum(fps_vals)/len(fps_vals):.1f}")
    print(f"  On-Target : {sum(on_target)}/{len(on_target)} ({100*sum(on_target)/len(on_target):.1f}%)")

    print(f"\n[PAN — Command vs Actual]")
    print(f"  Command : min={min(cmd_pans):.4f}, max={max(cmd_pans):.4f}, range={max(cmd_pans)-min(cmd_pans):.4f}")
    print(f"  Actual  : min={min(act_pans):.4f}, max={max(act_pans):.4f}, range={max(act_pans)-min(act_pans):.4f}")

    print(f"\n[TILT — Command vs Actual]")
    print(f"  Command : min={min(cmd_tilts):.4f}, max={max(cmd_tilts):.4f}, range={max(cmd_tilts)-min(cmd_tilts):.4f}")
    print(f"  Actual  : min={min(act_tilts):.4f}, max={max(act_tilts):.4f}, range={max(act_tilts)-min(act_tilts):.4f}")
    
    tilt_deltas = [abs(c - a) for c, a in zip(cmd_tilts, act_tilts)]
    print(f"  Delta   : avg={sum(tilt_deltas)/len(tilt_deltas):.4f}, max={max(tilt_deltas):.4f}")

    # Segment analysis: find when tilt command changes significantly
    print(f"\n[TILT TIMELINE — Sampled every 20 frames]")
    print(f"  {'Time':>8} | {'Cmd Tilt':>10} | {'Act Tilt':>10} | {'Delta':>10} | {'Following?':>10}")
    print(f"  {'-'*8}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}")
    for i in range(0, len(gaze_data), 20):
        d = gaze_data[i]
        ct = d.get('command_tilt', 0)
        at = d.get('actual_tilt', 0)
        ts = d.get('timestamp_sec', 0)
        delta = abs(ct - at)
        following = "YES" if delta < 0.1 else ("PARTIAL" if delta < 0.3 else "STALLED")
        print(f"  {ts:>8.1f} | {ct:>10.4f} | {at:>10.4f} | {delta:>10.4f} | {following:>10}")

    # Find stall events: when command is changing but actual is stuck
    print(f"\n[DETEKSI STALL — Momen saat motor berhenti merespons]")
    stall_events = []
    window = 10
    for i in range(window, len(gaze_data)):
        ct_now = gaze_data[i].get('command_tilt', 0)
        ct_prev = gaze_data[i-window].get('command_tilt', 0)
        at_now = gaze_data[i].get('actual_tilt', 0)
        at_prev = gaze_data[i-window].get('actual_tilt', 0)
        cmd_change = abs(ct_now - ct_prev)
        act_change = abs(at_now - at_prev)
        if cmd_change > 0.05 and act_change < 0.005:
            stall_events.append({
                'frame': i,
                'time': gaze_data[i].get('timestamp_sec', 0),
                'cmd': ct_now,
                'act': at_now,
                'delta': abs(ct_now - at_now)
            })
    
    if stall_events:
        print(f"  Total stall events: {len(stall_events)}")
        # Group by time
        seen_times = set()
        for e in stall_events:
            t_rounded = round(e['time'], 0)
            if t_rounded not in seen_times:
                seen_times.add(t_rounded)
                print(f"  t={e['time']:>7.1f}s | Cmd={e['cmd']:>8.4f} | Act={e['act']:>8.4f} | Delta={e['delta']:>6.4f}")
    else:
        print("  Tidak ada stall terdeteksi!")

# Motor hardware raw analysis
if joint_data:
    tilts = [j['tilt'] for j in joint_data]
    pans = [j['pan'] for j in joint_data]
    
    print(f"\n[MOTOR HARDWARE — RAW]")
    print(f"  Pan  : min={min(pans):.4f}, max={max(pans):.4f}, range={max(pans)-min(pans):.4f}")
    print(f"  Tilt : min={min(tilts):.4f}, max={max(tilts):.4f}, range={max(tilts)-min(tilts):.4f}")
    
    # Find if tilt ever gets "stuck" at extreme position
    tilt_min_val = min(tilts)
    tilt_max_val = max(tilts)
    stuck_at_min = sum(1 for t in tilts if abs(t - tilt_min_val) < 0.005)
    stuck_at_max = sum(1 for t in tilts if abs(t - tilt_max_val) < 0.005)
    print(f"  Samples stuck at min ({tilt_min_val:.4f}): {stuck_at_min}/{len(tilts)} ({100*stuck_at_min/len(tilts):.1f}%)")
    print(f"  Samples stuck at max ({tilt_max_val:.4f}): {stuck_at_max}/{len(tilts)} ({100*stuck_at_max/len(tilts):.1f}%)")
    
    # Tilt position over time (sampled)
    print(f"\n[MOTOR TILT POSITION OVER TIME — Sampled every 500 samples]")
    t0 = joint_timestamps[0]
    for i in range(0, len(tilts), 500):
        elapsed = joint_timestamps[i] - t0
        print(f"  t={elapsed:>7.1f}s | Tilt={tilts[i]:>8.4f} | Pan={pans[i]:>8.4f}")
