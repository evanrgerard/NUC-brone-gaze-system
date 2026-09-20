#!/usr/bin/env python3
"""Deep analysis of eksperimen_3 tilt behavior."""
import json
from rosbag2_py import SequentialReader, StorageOptions, ConverterOptions
from rclpy.serialization import deserialize_message
from std_msgs.msg import String
from sensor_msgs.msg import JointState

reader = SequentialReader()
storage_options = StorageOptions(uri='eksperimen_3', storage_id='mcap')
converter_options = ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr')
reader.open(storage_options, converter_options)

gaze_data = []
joint_data = []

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

print("=" * 70)
print("  ANALISIS MENDALAM EKSPERIMEN 3 — FOKUS TILT")
print("=" * 70)

# --- GAZE METRICS ---
if gaze_data:
    fps_vals = [d.get('fps', 0) for d in gaze_data if d.get('fps')]
    cmd_pans = [d.get('command_pan', 0) for d in gaze_data]
    cmd_tilts = [d.get('command_tilt', 0) for d in gaze_data]
    act_pans = [d.get('actual_pan', 0) for d in gaze_data]
    act_tilts = [d.get('actual_tilt', 0) for d in gaze_data]
    errors = [d.get('error_px') for d in gaze_data if d.get('error_px') is not None]
    on_target = [d.get('is_on_target', False) for d in gaze_data]

    print(f"\n[PERFORMA UMUM] Total frames: {len(gaze_data)}")
    if fps_vals:
        print(f"  FPS       : min={min(fps_vals):.1f}, max={max(fps_vals):.1f}, avg={sum(fps_vals)/len(fps_vals):.1f}")
    print(f"  On-Target : {sum(on_target)}/{len(on_target)} ({100*sum(on_target)/len(on_target):.1f}%)")

    print(f"\n[PAN — Command vs Actual]")
    print(f"  Command : min={min(cmd_pans):.4f}, max={max(cmd_pans):.4f}, range={max(cmd_pans)-min(cmd_pans):.4f}")
    print(f"  Actual  : min={min(act_pans):.4f}, max={max(act_pans):.4f}, range={max(act_pans)-min(act_pans):.4f}")
    pan_deltas = [abs(c - a) for c, a in zip(cmd_pans, act_pans)]
    print(f"  Delta   : avg={sum(pan_deltas)/len(pan_deltas):.4f}, max={max(pan_deltas):.4f}")

    print(f"\n[TILT — Command vs Actual] *** FOKUS INVESTIGASI ***")
    print(f"  Command : min={min(cmd_tilts):.4f}, max={max(cmd_tilts):.4f}, range={max(cmd_tilts)-min(cmd_tilts):.4f}")
    print(f"  Actual  : min={min(act_tilts):.4f}, max={max(act_tilts):.4f}, range={max(act_tilts)-min(act_tilts):.4f}")
    tilt_deltas = [abs(c - a) for c, a in zip(cmd_tilts, act_tilts)]
    print(f"  Delta   : avg={sum(tilt_deltas)/len(tilt_deltas):.4f}, max={max(tilt_deltas):.4f}")
    
    # Print first 20 samples to see the trajectory
    print(f"\n[TILT TRAJECTORY — 20 sample pertama]")
    print(f"  {'Frame':>5} | {'Cmd Tilt':>10} | {'Act Tilt':>10} | {'Delta':>10} | {'Cmd Pan':>10} | {'Act Pan':>10}")
    print(f"  {'-'*5}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}")
    for i, d in enumerate(gaze_data[:20]):
        ct = d.get('command_tilt', 0)
        at = d.get('actual_tilt', 0)
        cp = d.get('command_pan', 0)
        ap = d.get('actual_pan', 0)
        print(f"  {i:>5} | {ct:>10.4f} | {at:>10.4f} | {abs(ct-at):>10.4f} | {cp:>10.4f} | {ap:>10.4f}")
    
    # Print last 20 samples
    print(f"\n[TILT TRAJECTORY — 20 sample terakhir]")
    print(f"  {'Frame':>5} | {'Cmd Tilt':>10} | {'Act Tilt':>10} | {'Delta':>10}")
    print(f"  {'-'*5}-+-{'-'*10}-+-{'-'*10}-+-{'-'*10}")
    for i, d in enumerate(gaze_data[-20:]):
        ct = d.get('command_tilt', 0)
        at = d.get('actual_tilt', 0)
        print(f"  {len(gaze_data)-20+i:>5} | {ct:>10.4f} | {at:>10.4f} | {abs(ct-at):>10.4f}")

# --- MOTOR JOINT STATES ---
if joint_data:
    tilts = [j['tilt'] for j in joint_data]
    pans = [j['pan'] for j in joint_data]
    print(f"\n[MOTOR HARDWARE — RAW JOINT STATES]")
    print(f"  Motor Pan  : min={min(pans):.4f}, max={max(pans):.4f}, range={max(pans)-min(pans):.4f}")
    print(f"  Motor Tilt : min={min(tilts):.4f}, max={max(tilts):.4f}, range={max(tilts)-min(tilts):.4f}")
    
    tilt_changes = sum(1 for i in range(1, len(tilts)) if abs(tilts[i] - tilts[i-1]) > 0.001)
    pan_changes = sum(1 for i in range(1, len(pans)) if abs(pans[i] - pans[i-1]) > 0.001)
    print(f"  Pan Changes  (>0.001 rad): {pan_changes}/{len(pans)}")
    print(f"  Tilt Changes (>0.001 rad): {tilt_changes}/{len(tilts)}")
    
    # Check if tilt is stuck at one value
    tilt_unique = sorted(set([round(t, 3) for t in tilts]))
    print(f"  Tilt Unique Values: {len(tilt_unique)} -> {tilt_unique[:15]}...")
