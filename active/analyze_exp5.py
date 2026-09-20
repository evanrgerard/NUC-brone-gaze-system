#!/usr/bin/env python3
"""Analyze eksperimen_5: jittering pan + tilt direction analysis."""
import json
from rosbag2_py import SequentialReader, StorageOptions, ConverterOptions
from rclpy.serialization import deserialize_message
from std_msgs.msg import String
from sensor_msgs.msg import JointState

reader = SequentialReader()
storage_options = StorageOptions(uri='eksperimen_5', storage_id='mcap')
converter_options = ConverterOptions(input_serialization_format='cdr', output_serialization_format='cdr')
reader.open(storage_options, converter_options)

gaze_data = []
joint_data = []
joint_ts = []

while reader.has_next():
    topic, data, t = reader.read_next()
    if topic == '/experiment/gaze_metrics':
        msg = deserialize_message(data, String)
        try:
            gaze_data.append(json.loads(msg.data))
        except:
            pass
    elif topic == '/robotis/present_joint_states':
        msg = deserialize_message(data, JointState)
        if 'head_pan' in msg.name and 'head_tilt' in msg.name:
            idx_pan = msg.name.index('head_pan')
            idx_tilt = msg.name.index('head_tilt')
            joint_data.append({'pan': msg.position[idx_pan], 'tilt': msg.position[idx_tilt]})
            joint_ts.append(t / 1e9)

print("=" * 70)
print("  ANALISIS EKSPERIMEN 5 — JITTER PAN + TILT ARAH")
print("=" * 70)

if gaze_data:
    cmd_pans = [d.get('command_pan', 0) for d in gaze_data]
    cmd_tilts = [d.get('command_tilt', 0) for d in gaze_data]
    act_pans = [d.get('actual_pan', 0) for d in gaze_data]
    act_tilts = [d.get('actual_tilt', 0) for d in gaze_data]
    timestamps = [d.get('timestamp_sec', 0) for d in gaze_data]

    print(f"\n[UMUM] Frames: {len(gaze_data)}, Duration: {max(timestamps):.1f}s")
    
    # PAN jitter analysis
    print(f"\n[PAN JITTER ANALYSIS]")
    print(f"  Command Pan : min={min(cmd_pans):.4f}, max={max(cmd_pans):.4f}")
    print(f"  Actual Pan  : min={min(act_pans):.4f}, max={max(act_pans):.4f}")
    
    # Calculate frame-to-frame delta of actual pan to measure jitter
    pan_deltas = [abs(act_pans[i] - act_pans[i-1]) for i in range(1, len(act_pans))]
    if pan_deltas:
        print(f"  Frame-to-frame pan delta: avg={sum(pan_deltas)/len(pan_deltas):.4f}, max={max(pan_deltas):.4f}")
        reversals = sum(1 for i in range(2, len(act_pans)) if (act_pans[i]-act_pans[i-1]) * (act_pans[i-1]-act_pans[i-2]) < 0)
        print(f"  Pan direction reversals: {reversals}/{len(act_pans)-2} ({100*reversals/(len(act_pans)-2):.1f}%)")

    # TILT analysis 
    print(f"\n[TILT DIRECTION ANALYSIS]")
    print(f"  Command Tilt : min={min(cmd_tilts):.4f}, max={max(cmd_tilts):.4f}")
    print(f"  Actual Tilt  : min={min(act_tilts):.4f}, max={max(act_tilts):.4f}")
    
    # Timeline showing both command and actual
    print(f"\n[TIMELINE — Every 10 frames]")
    print(f"  {'Time':>7} | {'CmdPan':>8} | {'ActPan':>8} | {'PΔ':>8} | {'CmdTilt':>8} | {'ActTilt':>8} | {'TΔ':>8}")
    print(f"  {'-'*7}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}")
    for i in range(0, len(gaze_data), 10):
        d = gaze_data[i]
        cp = d.get('command_pan', 0)
        ap = d.get('actual_pan', 0)
        ct = d.get('command_tilt', 0)
        at = d.get('actual_tilt', 0)
        ts = d.get('timestamp_sec', 0)
        print(f"  {ts:>7.1f} | {cp:>8.4f} | {ap:>8.4f} | {cp-ap:>+8.4f} | {ct:>8.4f} | {at:>8.4f} | {ct-at:>+8.4f}")

    # Detailed look: first 30 frames for jitter pattern
    print(f"\n[PAN JITTER DETAIL — First 30 frames]")
    print(f"  {'#':>3} | {'CmdPan':>8} | {'ActPan':>8} | {'CmdΔ':>8} | {'ActΔ':>8}")
    print(f"  {'-'*3}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}")
    for i in range(min(30, len(gaze_data))):
        cp = gaze_data[i].get('command_pan', 0)
        ap = gaze_data[i].get('actual_pan', 0)
        cmd_d = cp - gaze_data[i-1].get('command_pan', cp) if i > 0 else 0
        act_d = ap - gaze_data[i-1].get('actual_pan', ap) if i > 0 else 0
        print(f"  {i:>3} | {cp:>8.4f} | {ap:>8.4f} | {cmd_d:>+8.4f} | {act_d:>+8.4f}")

# Motor raw
if joint_data:
    tilts = [j['tilt'] for j in joint_data]
    pans = [j['pan'] for j in joint_data]
    t0 = joint_ts[0]
    
    print(f"\n[MOTOR RAW]")
    print(f"  Pan  : min={min(pans):.4f}, max={max(pans):.4f}, range={max(pans)-min(pans):.4f}")
    print(f"  Tilt : min={min(tilts):.4f}, max={max(tilts):.4f}, range={max(tilts)-min(tilts):.4f}")
    
    # Pan jitter in motor data
    motor_pan_deltas = [abs(pans[i]-pans[i-1]) for i in range(1, len(pans))]
    motor_reversals = sum(1 for i in range(2, len(pans)) if (pans[i]-pans[i-1]) * (pans[i-1]-pans[i-2]) < 0)
    print(f"  Motor Pan reversals: {motor_reversals}/{len(pans)-2}")
    if motor_pan_deltas:
        big_jumps = sum(1 for d in motor_pan_deltas if d > 0.01)
        print(f"  Motor Pan big jumps (>0.01 rad): {big_jumps}/{len(motor_pan_deltas)}")
