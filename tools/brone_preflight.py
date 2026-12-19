#!/usr/bin/env python3
"""
BRONE Preflight Check — verifikasi semua settingan sebelum sesi.

Hanya MEMBACA, tidak mengubah apa pun. Jalankan sebelum brone_session.sh:

    cd ~/BRONE-Project/NUC-brone-gaze-system
    python3 tools/brone_preflight.py

    # Hanya cek audio:
    python3 tools/brone_preflight.py --only audio

    # Hanya cek kamera:
    python3 tools/brone_preflight.py --only camera

Exit code 0 = semua PASS, 1 = ada FAIL.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
AUDIO_PARAMS = REPO / "active" / "audio_gaze" / "config" / "real_audio_params.yaml"

# ============================================================
# Expected values — sumber kebenaran tunggal
# ============================================================

EXPECTED = {
    # --- Audio device ---
    "mic_name_substring": "XVF3800",
    "mic_channels": 4,
    "mic_sample_rate": 16000,
    "pipewire_node": "brone-mic-raw4",

    # --- Audio params (real_audio_params.yaml) ---
    "num_channels": 4,
    "raw_channel_indices": [0, 3, 2, 1],
    "mic_array_radius_m": 0.0455,
    "mic_array_yaw_offset_deg": 175.6,
    "band_low_hz": 300.0,
    "band_high_hz": 2500.0,
    "min_doa_confidence": 0.3,
    "sample_rate": 16000,

    # --- Camera ---
    "camera_name_substring": "BRIO",
    "zoom_absolute": 1,

    # --- Servo (Dynamixel) ---
    "head_pan_center_raw": 2048,
    "head_pan_tolerance_raw": 50,

    # --- PipeWire ---
    "pw_expected_rate": 16000,
}

# ============================================================
# Helpers
# ============================================================

PASS = "\033[92m✅ PASS\033[0m"
FAIL = "\033[91m❌ FAIL\033[0m"
WARN = "\033[93m⚠️  WARN\033[0m"
SKIP = "\033[90m⏭️  SKIP\033[0m"

failures = []


def check(name, ok, actual, expected, severity="fail"):
    tag = PASS if ok else (FAIL if severity == "fail" else WARN)
    if not ok and severity == "fail":
        failures.append(name)
    if ok:
        print(f"  {tag}  {name}: {actual}")
    else:
        print(f"  {tag}  {name}: {actual}  (expected: {expected})")


def run(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip(), r.stderr.strip(), r.returncode
    except subprocess.TimeoutExpired:
        return "", "timeout", -1
    except Exception as e:
        return "", str(e), -1


def parse_yaml_value(yaml_text, key):
    """Very simple YAML value extractor (no dependency on pyyaml)."""
    for line in yaml_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if f"{key}:" in stripped:
            val = stripped.split(f"{key}:", 1)[1].strip()
            val = val.split("#")[0].strip()
            if val.startswith("[") and val.endswith("]"):
                return json.loads(val)
            try:
                return int(val)
            except ValueError:
                pass
            try:
                return float(val)
            except ValueError:
                pass
            return val
    return None


# ============================================================
# Check groups
# ============================================================

def check_audio_device():
    print("\n── Audio Device ──")
    try:
        import sounddevice as sd
        devices = sd.query_devices()
    except ImportError:
        print(f"  {SKIP}  sounddevice not installed")
        return
    except Exception as e:
        print(f"  {FAIL}  sounddevice error: {e}")
        failures.append("sounddevice")
        return

    xvf_found = None
    for i, dev in enumerate(devices):
        if EXPECTED["mic_name_substring"] in dev.get("name", ""):
            xvf_found = (i, dev)
            break

    check("XVF3800 detected",
          xvf_found is not None,
          f"index={xvf_found[0]}, name={xvf_found[1]['name']}" if xvf_found else "NOT FOUND",
          EXPECTED["mic_name_substring"])

    if xvf_found:
        dev = xvf_found[1]
        ch = dev.get("max_input_channels", 0)
        check("Mic input channels",
              ch >= EXPECTED["mic_channels"],
              ch, f">= {EXPECTED['mic_channels']}")

        sr = dev.get("default_samplerate", 0)
        check("Mic default sample rate",
              int(sr) == EXPECTED["mic_sample_rate"],
              int(sr), EXPECTED["mic_sample_rate"],
              severity="warn")


def check_audio_params():
    print("\n── Audio Parameters (real_audio_params.yaml) ──")
    if not AUDIO_PARAMS.exists():
        print(f"  {FAIL}  File not found: {AUDIO_PARAMS}")
        failures.append("audio_params_file")
        return

    yaml_text = AUDIO_PARAMS.read_text()

    params_to_check = [
        ("num_channels", "num_channels"),
        ("raw_channel_indices", "raw_channel_indices"),
        ("mic_array_radius_m", "mic_array_radius_m"),
        ("mic_array_yaw_offset_deg", "mic_array_yaw_offset_deg"),
        ("band_low_hz", "band_low_hz"),
        ("band_high_hz", "band_high_hz"),
        ("min_doa_confidence", "min_doa_confidence"),
        ("sample_rate", "sample_rate"),
    ]

    for yaml_key, exp_key in params_to_check:
        actual = parse_yaml_value(yaml_text, yaml_key)
        expected = EXPECTED[exp_key]
        check(yaml_key, actual == expected, actual, expected)


def check_pipewire():
    print("\n── PipeWire ──")

    if not shutil.which("pw-cli"):
        print(f"  {SKIP}  pw-cli not found (PipeWire not installed?)")
        return

    out, _, rc = run("pw-cli list-objects Node 2>/dev/null | grep -i 'brone-mic-raw4'")
    check("PipeWire node 'brone-mic-raw4'",
          bool(out), out or "NOT FOUND", EXPECTED["pipewire_node"])

    conf_path = Path.home() / ".config" / "pipewire" / "pipewire.conf.d" / "10-brone-xvf3800.conf"
    check("PipeWire config file",
          conf_path.exists(),
          str(conf_path) if conf_path.exists() else "NOT FOUND",
          str(conf_path))

    out, _, rc = run("LANG=C pactl info 2>/dev/null | grep 'Default Source'")
    if out:
        print(f"  ℹ️   Default source: {out.split(':',1)[-1].strip()}")


def check_alsa():
    print("\n── ALSA ──")

    out, _, rc = run("arecord -l 2>/dev/null")
    if rc != 0:
        print(f"  {SKIP}  arecord not found")
        return

    xvf_lines = [l for l in out.splitlines() if "XVF" in l or "xvf" in l.lower()]
    check("XVF3800 in ALSA devices",
          len(xvf_lines) > 0,
          xvf_lines[0].strip() if xvf_lines else "NOT FOUND",
          "XVF3800 listed")

    if xvf_lines:
        match = re.search(r'card (\d+)', xvf_lines[0])
        if match:
            card = match.group(1)
            hw_out, _, _ = run(f"arecord -D hw:{card},0 --dump-hw-params -d 0 2>&1 | head -30")
            rate_lines = [l for l in hw_out.splitlines() if "RATE" in l.upper()]
            ch_lines = [l for l in hw_out.splitlines() if "CHANNELS" in l.upper()]
            for l in rate_lines:
                print(f"  ℹ️   {l.strip()}")
            for l in ch_lines:
                print(f"  ℹ️   {l.strip()}")


def check_camera():
    print("\n── Camera (Logitech BRIO) ──")

    if not shutil.which("v4l2-ctl"):
        print(f"  {SKIP}  v4l2-ctl not found")
        return

    out, _, rc = run("v4l2-ctl --list-devices 2>/dev/null")
    if rc != 0:
        print(f"  {FAIL}  v4l2-ctl failed")
        failures.append("v4l2")
        return

    brio_found = False
    brio_dev = None
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if EXPECTED["camera_name_substring"] in line:
            brio_found = True
            for j in range(i + 1, min(i + 5, len(lines))):
                dev_match = re.search(r'(/dev/video\d+)', lines[j])
                if dev_match:
                    brio_dev = dev_match.group(1)
                    break
            break

    check("BRIO detected", brio_found,
          f"{brio_dev}" if brio_found else "NOT FOUND",
          EXPECTED["camera_name_substring"])

    if brio_dev:
        zoom_out, _, _ = run(f"v4l2-ctl -d {brio_dev} --get-ctrl zoom_absolute 2>/dev/null")
        if zoom_out:
            zoom_match = re.search(r'(\d+)', zoom_out)
            if zoom_match:
                zoom_val = int(zoom_match.group(1))
                check("Zoom absolute",
                      zoom_val == EXPECTED["zoom_absolute"],
                      zoom_val, EXPECTED["zoom_absolute"])

        res_out, _, _ = run(f"v4l2-ctl -d {brio_dev} --get-fmt-video 2>/dev/null")
        if res_out:
            res_match = re.search(r'(\d+)/(\d+)', res_out)
            if res_match:
                print(f"  ℹ️   Resolution: {res_match.group(0)}")


def check_servo():
    print("\n── Servo (Dynamixel) ──")

    dxl_config = Path.home() / "BRONE-Project" / "BRONE_audio_gaze_project" / "ROBOTIS-OP3" / "op3_manager" / "config" / "dxl_init_OP3.yaml"
    if not dxl_config.exists():
        for candidate in [
            REPO / "docs" / "compare" / "dxl_init_OP3.yaml",
            Path.home() / "brone" / "02_motion" / "src" / "op3_manager" / "config" / "dxl_init_OP3.yaml",
        ]:
            if candidate.exists():
                dxl_config = candidate
                break

    if dxl_config.exists():
        text = dxl_config.read_text()
        print(f"  ℹ️   Config: {dxl_config}")

        if "homing_offset" in text:
            check("Homing offset present", False,
                  "homing_offset found in config", "no homing_offset (horn offset is physical)",
                  severity="warn")
        else:
            check("No homing offset", True, "clean (offset is physical)", "")

        p_match = re.search(r'position_p_gain:\s*(\d+)', text)
        if p_match:
            print(f"  ℹ️   Position P gain: {p_match.group(1)}")
    else:
        print(f"  {SKIP}  dxl_init_OP3.yaml not found locally")

    print(f"  ℹ️   Horn offset: ~+31.5° (fisik, spline teeth). Verifikasi manual: "
          f"raw=2048 ± {EXPECTED['head_pan_tolerance_raw']} saat kepala lurus ke depan.")


def check_software():
    print("\n── Software Versions ──")

    for pkg, expected_present in [
        ("sounddevice", True),
        ("numpy", True),
        ("scipy", True),
        ("paho-mqtt", True),
        ("ultralytics", True),
        ("mediapipe", True),
        ("scikit-fuzzy", True),
    ]:
        try:
            import importlib.metadata as md
            ver = md.version(pkg)
            print(f"  ℹ️   {pkg:<20} {ver}")
        except Exception:
            if expected_present:
                check(pkg, False, "NOT INSTALLED", "installed")
            else:
                print(f"  ℹ️   {pkg:<20} not installed (optional)")


def check_ros():
    print("\n── ROS Environment ──")

    distro = os.environ.get("ROS_DISTRO", "")
    check("ROS_DISTRO", distro in ("humble", "jazzy"),
          distro or "<not sourced>", "humble or jazzy")

    domain = os.environ.get("ROS_DOMAIN_ID", "0")
    print(f"  ℹ️   ROS_DOMAIN_ID: {domain}")

    rmw = os.environ.get("RMW_IMPLEMENTATION", "<default>")
    print(f"  ℹ️   RMW_IMPLEMENTATION: {rmw}")


# ============================================================
# Main
# ============================================================

GROUPS = {
    "audio":    [check_audio_device, check_audio_params, check_pipewire, check_alsa],
    "camera":   [check_camera],
    "servo":    [check_servo],
    "software": [check_software],
    "ros":      [check_ros],
}


def main():
    parser = argparse.ArgumentParser(description="BRONE Preflight Check")
    parser.add_argument("--only", choices=list(GROUPS.keys()),
                        help="Hanya jalankan satu grup cek")
    args = parser.parse_args()

    print("=" * 50)
    print("  BRONE Preflight Check")
    print("=" * 50)

    if args.only:
        groups = {args.only: GROUPS[args.only]}
    else:
        groups = GROUPS

    for name, checks in groups.items():
        for fn in checks:
            fn()

    print("\n" + "=" * 50)
    if failures:
        print(f"  {FAIL}  {len(failures)} masalah ditemukan: {', '.join(failures)}")
        print("=" * 50)
        sys.exit(1)
    else:
        print(f"  {PASS}  Semua pengecekan berhasil.")
        print("=" * 50)
        sys.exit(0)


if __name__ == "__main__":
    main()
