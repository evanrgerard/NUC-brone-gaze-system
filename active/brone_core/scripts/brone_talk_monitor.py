#!/home/brone/brone/07_shared/ros_venv/bin/python3
"""
╔══════════════════════════════════════════════════════════════╗
║   BRONE Talk Monitor CLI — Live Feed dari Jetson (Optimized) ║
║                                                              ║
║   Terminal di Intel NUC: menampilkan status real-time        ║
║   speaking/emotion/mode dari display Jetson via MQTT.        ║
╚══════════════════════════════════════════════════════════════╝
"""

import json
import time
import sys
import threading
import argparse
import paho.mqtt.client as mqtt

# ══════════════ WARNA TERMINAL ══════════════
class Color:
    G = '\033[0;32m'   # Green
    R = '\033[0;31m'   # Red
    Y = '\033[1;33m'   # Yellow
    C = '\033[0;36m'   # Cyan
    M = '\033[0;35m'   # Magenta
    B = '\033[1m'      # Bold
    D = '\033[2m'      # Dim
    N = '\033[0m'      # Reset

# ══════════════ KELAS MONITOR ══════════════
class BroneTalkMonitor:
    TOPICS = [
        ("robot/expression", 0),
        ("robot/fer_emotion", 0),
        ("robot/mode", 0),
        ("robot/vad_status", 0),
        ("robot/power", 0),
        ("robot/voice_status", 0),
        ("robot/voice_stage", 0),
    ]
    MAX_LOG = 12
    RENDER_FPS = 10  # Batas maksimal refresh rate terminal (Hz)

    def __init__(self, jetson_ip: str, mqtt_port: int):
        self.jetson_ip = jetson_ip
        self.mqtt_port = mqtt_port
        
        # State Internal
        self.state = {
            "mode": "unknown",
            "expression": "idle",
            "fer_emotion": "-",
            "fer_confidence": 0.0,
            "vad_status": "unknown",
            "vad_rms": 0,
            "power": "off",
            "voice_status": "unknown",
            "voice_detail": "",
            "stage": "-",
            "stage_state": "",
            "stage_since": 0.0,
            "heard": "",
            "t_listen": None,
            "t_stt": None,
            "t_ttft": None,
            "t_llm": None,
            "t_tts": None,
            "audio_s": None,
            "peak_rms": None
        }
        self.log = []
        
        # Threading & Control Flags
        self.is_running = threading.Event()
        self.needs_redraw = True
        
        # MQTT Setup
        self.client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect
        self.client.reconnect_delay_set(min_delay=1, max_delay=10)

    # --- UI & LOGIC ---

    def _add_log(self, msg: str):
        """Menambahkan log history secara aman (thread-safe logic)."""
        timestamp = time.strftime("%H:%M:%S")
        self.log.append(f"  {Color.D}{timestamp}{Color.N}  {msg}")
        if len(self.log) > self.MAX_LOG:
            self.log.pop(0)
        self.needs_redraw = True

    def _rms_bar(self, rms: float, max_rms: int = 2000, width: int = 20) -> str:
        """Render RMS audio sebagai bar visual."""
        ratio = min(rms / max_rms, 1.0)
        filled = int(ratio * width)
        empty = width - filled
        
        color = Color.G if ratio > 0.5 else Color.Y if ratio > 0.2 else Color.D
        return f"{color}{'█' * filled}{'░' * empty}{Color.N} ({rms:.0f})"

    def _draw_dashboard(self):
        """Render dashboard ke terminal (dipanggil oleh render thread)."""
        # ANSI Escape untuk membersihkan layar dan pindah ke kiri atas
        out = ["\033[H\033[J"]
        
        mode_color = Color.G if self.state["mode"] == "conversation" else Color.C if self.state["mode"] == "default" else Color.Y
        vs = self.state["voice_status"]
        voice_color = (Color.G if vs == "ready" else Color.Y if vs == "warming"
                       else Color.R if vs == "error" else Color.D)
        voice_icon = ("✅" if vs == "ready" else "🔥" if vs == "warming"
                      else "❌" if vs == "error" else "○")
        voice_detail = f" {Color.D}({self.state['voice_detail']}){Color.N}" if self.state["voice_detail"] else ""

        st = self.state["stage"]
        stage_icon = {"listening": "👂", "stt": "🎧", "llm": "🧠",
                      "tts": "🗣️", "idle": "💤", "error": "❌"}.get(st, "○")
        stage_running = self.state["stage_state"] == "start"
        stage_color = Color.Y if stage_running else Color.C
        elapsed = ""
        if stage_running and self.state["stage_since"]:
            elapsed = f" {Color.D}· {time.time() - self.state['stage_since']:.1f}s{Color.N}"

        def _ms(v):
            return f"{v/1000:.1f}s" if isinstance(v, (int, float)) else "—"
        timings = (f"listen {_ms(self.state['t_listen'])} · "
                   f"STT {_ms(self.state['t_stt'])} · "
                   f"LLM {_ms(self.state['t_llm'])} · "
                   f"TTS {_ms(self.state['t_tts'])}")
        heard = self.state["heard"] or "—"
        if len(heard) > 58:
            heard = heard[:55] + "..."
        vad_icon = "🎤" if self.state["vad_status"] == "speaking" else "🔇"
        vad_color = Color.G if self.state["vad_status"] == "speaking" else Color.D
        expr_color = Color.G if self.state["expression"] == "speaking" else Color.C
        power_icon = "🟢" if self.state["power"] == "on" else "🔴"
        
        out.append(f"{Color.B}{Color.C}══════════════════════════════════════════════════════════════{Color.N}")
        out.append(f"{Color.B}        BRONE TALK MONITOR — Live Feed dari Jetson{Color.N}")
        out.append(f"{Color.C}══════════════════════════════════════════════════════════════{Color.N}\n")
        
        out.append(f"  {Color.B}Display{Color.N}  : {power_icon} {self.state['power'].upper()}")
        out.append(f"  {Color.B}Voice{Color.N}    : {voice_color}{voice_icon} {vs.upper()}{Color.N}{voice_detail}")
        out.append(f"  {Color.B}Tahap{Color.N}    : {stage_color}{stage_icon} {st.upper()} {self.state['stage_state']}{Color.N}{elapsed}")
        out.append(f"  {Color.B}Timing{Color.N}   : {Color.D}{timings}{Color.N}")
        out.append(f"  {Color.B}Dengar{Color.N}   : {Color.M}\"{heard}\"{Color.N}")
        out.append(f"  {Color.B}Mode{Color.N}     : {mode_color}{self.state['mode'].upper()}{Color.N}")
        out.append(f"  {Color.B}Ekspresi{Color.N} : {expr_color}{self.state['expression']}{Color.N}")
        out.append(f"  {Color.B}FER{Color.N}      : {Color.M}{self.state['fer_emotion']} ({self.state['fer_confidence']:.0f}%){Color.N}")
        out.append(f"  {Color.B}VAD{Color.N}      : {vad_color}{vad_icon} {self.state['vad_status'].upper()}{Color.N}")
        out.append(f"  {Color.B}Mic RMS{Color.N}  : {self._rms_bar(self.state['vad_rms'])}\n")
        
        out.append(f"{Color.C}──────────────────────────── LOG ────────────────────────────{Color.N}")
        out.extend(self.log)
        out.append(f"\n{Color.C}──────────────────────────────────────────────────────────────{Color.N}")
        out.append(f"  {Color.D}[s] speaking  [i] idle  [h] happier  [d] sad  [p] power toggle  [q] quit{Color.N}")
        out.append("\n> ")
        
        # Print dalam satu I/O call untuk mencegah tearing
        print('\n'.join(out), end="", flush=True)

    def _render_loop(self):
        """Thread terpisah khusus untuk update layar (Anti-Flicker)."""
        sleep_time = 1.0 / self.RENDER_FPS
        while self.is_running.is_set():
            if self.needs_redraw:
                self._draw_dashboard()
                self.needs_redraw = False
            time.sleep(sleep_time)

    # --- MQTT CALLBACKS ---

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self._add_log(f"{Color.G}✓ MQTT terhubung ke {self.jetson_ip}{Color.N}")
            for topic, qos in self.TOPICS:
                client.subscribe(topic, qos)
        else:
            self._add_log(f"{Color.R}✗ MQTT gagal (rc={rc}){Color.N}")

    def _on_disconnect(self, client, userdata, rc, properties=None):
        self._add_log(f"{Color.R}⚠ MQTT terputus (rc={rc}). Mencoba reconnect...{Color.N}")

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            return

        topic = msg.topic
        if topic == "robot/expression":
            expr = payload.get("expression", "?")
            dur = payload.get("duration", 0)
            self.state["expression"] = expr
            icon = "🎤" if expr == "speaking" else "😊" if expr == "idle" else "🎭"
            self._add_log(f"{icon} Ekspresi: {Color.B}{expr}{Color.N}" + (f" ({dur}s)" if dur else ""))
            
        elif topic == "robot/fer_emotion":
            emotion = payload.get("emotion", payload.get("label", "?"))
            conf = payload.get("confidence", payload.get("score", 0))
            if isinstance(conf, float) and conf <= 1:
                conf *= 100
            self.state["fer_emotion"] = emotion
            self.state["fer_confidence"] = conf
            self._add_log(f"{Color.M}🧠 FER: {emotion} ({conf:.0f}%){Color.N}")
            
        elif topic == "robot/mode":
            mode = payload.get("mode", "?")
            self.state["mode"] = mode
            self._add_log(f"{Color.C}📺 Mode: {Color.B}{mode.upper()}{Color.N}")
            
        elif topic == "robot/vad_status":
            status = payload.get("status", "?")
            self.state["vad_status"] = status
            self.state["vad_rms"] = payload.get("rms", 0)
            if status == "stopped":
                self._add_log(f"{Color.R}⏹ VAD dihentikan{Color.N}")
            self.needs_redraw = True # RMS selalu berubah, perlu redraw
            
        elif topic == "robot/voice_stage":
            stg = payload.get("stage", "?")
            sstate = payload.get("state", "")
            self.state["stage"] = stg
            self.state["stage_state"] = sstate
            self.state["stage_since"] = time.time()

            if stg == "listening":
                if sstate == "speech":
                    self._add_log(f"{Color.G}🗣️ Suara terdeteksi (rms={payload.get('rms',0):.0f}){Color.N}")
                elif sstate == "done":
                    self.state["audio_s"] = payload.get("audio_s")
                    self.state["peak_rms"] = payload.get("peak_rms")
                    self.state["t_listen"] = (payload.get("audio_s") or 0) * 1000
                    self._add_log(f"{Color.C}🎤 Rekam {payload.get('audio_s')}s "
                                  f"(peak rms={payload.get('peak_rms',0):.0f}){Color.N}")
                elif sstate == "timeout":
                    pr = payload.get("peak_rms", 0) or 0
                    if pr < 1:
                        self._add_log(f"{Color.R}🔇 TIDAK ADA AUDIO (peak rms=0) "
                                      f"— cek mikrofon!{Color.N}")
                    else:
                        self._add_log(f"{Color.D}💤 Tidak ada suara (peak rms={pr:.0f}){Color.N}")
                elif sstate == "low_energy":
                    # ucapan terdeteksi VAD tapi energinya di bawah BRONE_MIN_UTTERANCE_RMS: dibuang
                    rms = payload.get("rms", 0) or 0
                    self._add_log(f"{Color.Y}🔉 Klip terlalu pelan (rms={rms:.4f}), dibuang{Color.N}")
                elif sstate == "too_short":
                    self._add_log(f"{Color.Y}⏱️ Klip terlalu pendek ({payload.get('audio_s')}s), dibuang{Color.N}")

            elif stg == "stt" and sstate == "done":
                self.state["t_stt"] = payload.get("ms")
                self.state["heard"] = payload.get("text", "")
                txt = payload.get("text") or "(kosong)"
                self._add_log(f"{Color.B}🎧 STT {payload.get('ms',0)/1000:.1f}s{Color.N}: {txt[:48]}")

            elif stg == "llm" and sstate == "done":
                # brone-talk v4+: tahap llm done membawa ms, route, backend (tanpa TTFT/token)
                self.state["t_ttft"] = payload.get("ttft_ms")
                self.state["t_llm"] = payload.get("ms")
                ms = payload.get("ms") or 0
                route = payload.get("route") or "-"
                backend = payload.get("backend") or ""
                tail = f" via {backend}" if backend else ""
                self._add_log(f"{Color.Y}🧠 Jawaban {route} {ms/1000:.2f}s{tail}{Color.N}")

            elif stg == "tts" and sstate == "done":
                self.state["t_tts"] = payload.get("ms")
                ok = payload.get("played")
                col = Color.G if ok else Color.R
                self._add_log(f"{col}🗣️ TTS {payload.get('ms',0)/1000:.1f}s "
                              f"audio {payload.get('audio_s')}s "
                              f"{'diputar' if ok else 'GAGAL DIPUTAR'}{Color.N}")

            elif stg == "error":
                self._add_log(f"{Color.R}❌ {payload.get('detail','error')}{Color.N}")

        elif topic == "robot/voice_status":
            status = payload.get("status", "?")
            detail = payload.get("detail", "")
            prev = self.state["voice_status"]
            self.state["voice_status"] = status
            self.state["voice_detail"] = detail
            if status == "warming":
                self._add_log(f"{Color.Y}🔥 Warmup: {detail}{Color.N}")
            elif status == "ready" and prev != "ready":
                self._add_log(f"{Color.G}✅ Voice engine SIAP ({detail}){Color.N}")
            elif status == "error":
                self._add_log(f"{Color.R}❌ Warmup gagal: {detail}{Color.N}")

        elif topic == "robot/power":
            power = payload.get("power", "?")
            self.state["power"] = power
            icon = "🟢" if power == "on" else "🔴"
            self._add_log(f"{icon} Power: {Color.B}{power.upper()}{Color.N}")
            
        # Jika bukan dari VAD (yang memicu redraw sendiri), set manual
        if topic != "robot/vad_status":
            self.needs_redraw = True

    # --- COMMAND SENDERS ---

    def _send_cmd(self, topic: str, payload_dict: dict, log_msg: str):
        self.client.publish(topic, json.dumps(payload_dict))
        self._add_log(f"{Color.Y}→ {log_msg}{Color.N}")

    def _input_loop(self):
        """Thread untuk menangani input keyboard dari operator."""
        while self.is_running.is_set():
            try:
                # Menggunakan sys.stdin.readline agar tidak blocking keras saat thread mati
                if sys.stdin in threading.enumerate():
                    pass # Safety check
                ch = input().strip().lower()
                
                if ch == 'q':
                    self.stop()
                    break
                elif ch == 's':
                    self._send_cmd("robot/expression", {"expression": "speaking", "duration": 3}, "Kirim: speaking")
                elif ch == 'i':
                    self._send_cmd("robot/expression", {"expression": "idle"}, "Kirim: idle")
                elif ch == 'h':
                    self._send_cmd("robot/expression", {"expression": "happier"}, "Kirim: happier")
                elif ch == 'd':
                    self._send_cmd("robot/expression", {"expression": "sad"}, "Kirim: sad")
                elif ch == 'p':
                    new_power = "off" if self.state["power"] == "on" else "on"
                    self.state["power"] = new_power
                    self._send_cmd("robot/power", {"power": new_power}, f"Kirim power: {new_power}")
                elif ch:
                    self._send_cmd("robot/expression", {"expression": ch}, f"Kirim: {ch}")
            except (EOFError, KeyboardInterrupt):
                self.stop()
                break

    # --- LIFECYCLE ---

    def start(self):
        self.is_running.set()
        self._add_log(f"{Color.Y}Menghubungkan ke MQTT {self.jetson_ip}:{self.mqtt_port}...{Color.N}")
        
        # Jalankan Rendering Engine
        render_thread = threading.Thread(target=self._render_loop, daemon=True)
        render_thread.start()

        # Connect MQTT (non-blocking loop)
        try:
            self.client.connect(self.jetson_ip, self.mqtt_port, 60)
            self.client.loop_start()
        except Exception as e:
            self._add_log(f"{Color.R}✗ Gagal terhubung: {e}{Color.N}")
            time.sleep(1)
            self.stop()
            return

        # Jalankan Input Handler
        input_thread = threading.Thread(target=self._input_loop, daemon=True)
        input_thread.start()

        # Jaga main thread tetap hidup untuk menangkap Ctrl+C
        try:
            while self.is_running.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop()

    def stop(self):
        if self.is_running.is_set():
            self.is_running.clear()
            print(f"\n{Color.Y}[SYS] Menutup koneksi dan keluar...{Color.N}")
            self.client.loop_stop()
            self.client.disconnect()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="BRONE Talk Monitor")
    parser.add_argument("--ip", type=str, default="192.168.100.2", help="IP Address Jetson")
    parser.add_argument("--port", type=int, default=1883, help="MQTT Port")
    args = parser.parse_args()
    
    monitor = BroneTalkMonitor(args.ip, args.port)
    monitor.start()