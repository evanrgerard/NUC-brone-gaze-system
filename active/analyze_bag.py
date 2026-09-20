#!/usr/bin/env python3
"""Analyze eksperimen_1 and eksperimen_2 rosbag data for comparison."""
import json
from rosbag2_py import SequentialReader, StorageOptions, ConverterOptions
from rclpy.serialization import deserialize_message
from std_msgs.msg import String
from sensor_msgs.msg import JointState

def analyze_bag(bag_path, label):
    reader = SequentialReader()
    storage_options = StorageOptions(uri=bag_path, storage_id='mcap')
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

    print(f"\n{'='*60}")
    print(f"  ANALISIS: {label} ({bag_path})")
    print(f"{'='*60}")
    
    # Gaze metrics analysis
    if gaze_data:
        fps_vals = [d.get('fps', 0) for d in gaze_data if d.get('fps')]
        latency_vals = [d.get('ai_latency_ms', 0) for d in gaze_data if d.get('ai_latency_ms')]
        cmd_pans = [d.get('command_pan', 0) for d in gaze_data if d.get('command_pan') is not None]
        cmd_tilts = [d.get('command_tilt', 0) for d in gaze_data if d.get('command_tilt') is not None]
        act_pans = [d.get('actual_pan', 0) for d in gaze_data if d.get('actual_pan') is not None]
        act_tilts = [d.get('actual_tilt', 0) for d in gaze_data if d.get('actual_tilt') is not None]
        errors = [d.get('error_px', 0) for d in gaze_data if d.get('error_px') is not None]
        on_target = [d.get('is_on_target', False) for d in gaze_data]
        shift_times = [d.get('gaze_shifting_time_ms') for d in gaze_data if d.get('gaze_shifting_time_ms') is not None]
        
        print(f"\n[GAZE METRICS] Total frames: {len(gaze_data)}")
        if fps_vals:
            print(f"  FPS       : min={min(fps_vals):.1f}, max={max(fps_vals):.1f}, avg={sum(fps_vals)/len(fps_vals):.1f}")
        if latency_vals:
            print(f"  Latency   : min={min(latency_vals):.1f}ms, max={max(latency_vals):.1f}ms, avg={sum(latency_vals)/len(latency_vals):.1f}ms")
        if errors:
            print(f"  Pixel Err : min={min(errors):.1f}, max={max(errors):.1f}, avg={sum(errors)/len(errors):.1f}")
        print(f"  On-Target : {sum(on_target)}/{len(on_target)} frames ({100*sum(on_target)/len(on_target):.1f}%)")
        if shift_times:
            print(f"  Shift Time: min={min(shift_times):.1f}ms, max={max(shift_times):.1f}ms, avg={sum(shift_times)/len(shift_times):.1f}ms")

        print(f"\n[COMMAND vs ACTUAL - PAN]")
        if cmd_pans:
            print(f"  Command Pan  : min={min(cmd_pans):.4f}, max={max(cmd_pans):.4f}, range={max(cmd_pans)-min(cmd_pans):.4f}")
        if act_pans:
            print(f"  Actual Pan   : min={min(act_pans):.4f}, max={max(act_pans):.4f}, range={max(act_pans)-min(act_pans):.4f}")
        
        print(f"\n[COMMAND vs ACTUAL - TILT]")
        if cmd_tilts:
            print(f"  Command Tilt : min={min(cmd_tilts):.4f}, max={max(cmd_tilts):.4f}, range={max(cmd_tilts)-min(cmd_tilts):.4f}")
        if act_tilts:
            print(f"  Actual Tilt  : min={min(act_tilts):.4f}, max={max(act_tilts):.4f}, range={max(act_tilts)-min(act_tilts):.4f}")
        
        # Check if tilt ever changed
        if act_tilts:
            tilt_unique = set([round(t, 4) for t in act_tilts])
            print(f"  Tilt Unique  : {len(tilt_unique)} distinct values -> {sorted(tilt_unique)[:10]}")
        if cmd_tilts:
            cmd_tilt_unique = set([round(t, 4) for t in cmd_tilts])
            print(f"  Cmd Tilt Uniq: {len(cmd_tilt_unique)} distinct values -> {sorted(cmd_tilt_unique)[:10]}")

    # Joint state analysis  
    if joint_data:
        pans = [j['pan'] for j in joint_data]
        tilts = [j['tilt'] for j in joint_data]
        print(f"\n[JOINT STATES] Total samples: {len(joint_data)}")
        print(f"  Motor Pan  : min={min(pans):.4f}, max={max(pans):.4f}, range={max(pans)-min(pans):.4f}")
        print(f"  Motor Tilt : min={min(tilts):.4f}, max={max(tilts):.4f}, range={max(tilts)-min(tilts):.4f}")
        
        tilt_changes = sum(1 for i in range(1, len(tilts)) if abs(tilts[i] - tilts[i-1]) > 0.001)
        print(f"  Tilt Changes (>0.001 rad): {tilt_changes}/{len(tilts)} samples")

    print()

# Run analysis
analyze_bag('eksperimen_1', 'EKSPERIMEN 1 (Settingan Awal)')
analyze_bag('eksperimen_2', 'EKSPERIMEN 2 (Settingan Optimal)')
