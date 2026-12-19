#!/usr/bin/env python3
"""Convert one evaluation rosbag into CSV files plus a short summary.

    source /opt/ros/jazzy/setup.bash
    source ~/brone/03_gaze/gaze_ws/install/setup.bash     # needed for /audio/cue (audio_gaze_msgs)
    python3 bag_to_csv.py data/runs/<RUN>        # run folder made by brone_session.sh
    python3 bag_to_csv.py ~/runs/<old_bag_folder> # older layout: the bag folder itself

The bag is <RUN>/bag/ (new layout) or the folder itself (old layout).
Writes into <RUN>/csv/ (old layout: <bag_folder>/csv/) :
    gaze_metrics.csv   every /experiment/gaze_metrics JSON frame, one flat row
                       (nested values such as participants/switch_event are kept
                       as JSON text columns)
    joint_states.csv   head_pan / head_tilt from /robotis/present_joint_states
    audio_cue.csv      is_speech / direction_deg / confidence from /audio/cue
    rosout.csv         every log line of every node (level, node, message)
    decisions.jsonl    every gaze_metrics frame as one JSON line, nested values
                       intact (incl. "decision": audio -> FIS -> pilih -> aksi);
                       read by tools/explain_run.py
Every CSV has bag_time_sec (seconds since the first recorded message) and
bag_epoch_sec (wall-clock Unix time), which lines up with events.csv.
The summary printed at the end is only a quick sanity check (frame-based ToT,
mean FPS and latency, number of switch events); scenario-level metrics such as
target accuracy and gaze lag need the script/annotation and are done offline.
"""
import csv
import json
import os
import sys

import yaml


def read_bag(path):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    meta_path = os.path.join(path, 'metadata.yaml')
    with open(meta_path) as f:
        meta = yaml.safe_load(f)['rosbag2_bagfile_information']
    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=path, storage_id=meta['storage_identifier']),
                rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in reader.get_all_topics_and_types()}
    msg_cls = {}
    for name, typ in types.items():
        try:
            msg_cls[name] = get_message(typ)
        except Exception as exc:  # e.g. audio_gaze_msgs not sourced
            print(f'  skipping {name}: cannot load type {typ} ({exc})', file=sys.stderr)
    t0 = None
    while reader.has_next():
        topic, data, t_ns = reader.read_next()
        if topic not in msg_cls:
            continue
        if t0 is None:
            t0 = t_ns
        yield topic, deserialize_message(data, msg_cls[topic]), (t_ns - t0) / 1e9, t_ns / 1e9


LEVELS = {10: 'DEBUG', 20: 'INFO', 30: 'WARN', 40: 'ERROR', 50: 'FATAL'}


def flat(value):
    return json.dumps(value) if isinstance(value, (dict, list)) else value


def write_csv(path, header, rows):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = os.path.expanduser(sys.argv[1]).rstrip('/')
    bag = os.path.join(root, 'bag')
    if not os.path.isfile(os.path.join(bag, 'metadata.yaml')):
        bag = root  # old layout: the argument is the bag folder itself
    out = os.path.join(root, 'csv')
    os.makedirs(out, exist_ok=True)

    metrics, joints, cues, logs = [], [], [], []
    for topic, msg, t, ep in read_bag(bag):
        if topic == '/experiment/gaze_metrics':
            try:
                d = json.loads(msg.data)
            except ValueError:
                continue
            d['bag_time_sec'] = round(t, 4)
            d['bag_epoch_sec'] = round(ep, 4)
            metrics.append(d)
        elif topic in ('/robotis/present_joint_states', '/pan_saja/present_joint_states'):
            if 'head_pan' in msg.name and 'head_tilt' in msg.name:
                joints.append((round(t, 4), round(ep, 4), msg.position[msg.name.index('head_pan')],
                               msg.position[msg.name.index('head_tilt')]))
        elif topic == '/audio/cue':
            cues.append((round(t, 4), round(ep, 4), bool(msg.is_speech), msg.direction_deg,
                         msg.confidence))
        elif topic == '/rosout':
            logs.append((round(t, 4), round(ep, 4), LEVELS.get(msg.level, msg.level),
                         msg.name, msg.msg))

    if metrics:
        cols = []
        for d in metrics:
            for k in d:
                if k not in cols:
                    cols.append(k)
        write_csv(os.path.join(out, 'gaze_metrics.csv'), cols,
                  [[flat(d.get(k)) for k in cols] for d in metrics])
        with open(os.path.join(out, 'decisions.jsonl'), 'w') as f:
            for d in metrics:
                f.write(json.dumps(d, ensure_ascii=False) + '\n')
    write_csv(os.path.join(out, 'joint_states.csv'),
              ['bag_time_sec', 'bag_epoch_sec', 'head_pan', 'head_tilt'], joints)
    write_csv(os.path.join(out, 'audio_cue.csv'),
              ['bag_time_sec', 'bag_epoch_sec', 'is_speech', 'direction_deg', 'confidence'], cues)
    write_csv(os.path.join(out, 'rosout.csv'),
              ['bag_time_sec', 'bag_epoch_sec', 'level', 'node', 'message'], logs)

    print(f'\n{bag}\n  gaze_metrics frames: {len(metrics)}  joint_states: {len(joints)}  '
          f'audio_cue: {len(cues)}  rosout: {len(logs)}\n  CSV in {out}')
    if metrics:
        n = len(metrics)
        on = sum(1 for d in metrics if d.get('is_on_target'))
        fps = [d['fps'] for d in metrics if d.get('fps') is not None]
        lat = [d['ai_latency_ms'] for d in metrics if d.get('ai_latency_ms') is not None]
        sw = sum(1 for d in metrics if d.get('switch_event'))
        print(f"  condition(s): {sorted({str(d.get('condition')) for d in metrics})}")
        print(f'  ToT (frame fraction, rough): {on / n:.2%}')
        if fps:
            print(f'  mean FPS: {sum(fps) / len(fps):.2f}   mean latency: {sum(lat) / len(lat):.1f} ms')
        print(f'  frames with a switch_event: {sw}')
    else:
        print('  WARNING: no /experiment/gaze_metrics frames. Was the trigger sent before '
              'the scenario (and recording already running)?')
    speech = sum(1 for c in cues if c[2])
    if cues:
        print(f'  /audio/cue: {speech}/{len(cues)} frames with is_speech')


if __name__ == '__main__':
    main()
