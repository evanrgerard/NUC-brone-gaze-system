#!/home/brone/brone/07_shared/ros_venv/bin/python3

"""
=============================================================================
  BRONE CLI Command Node — BOS v4.0
=============================================================================
  Antarmuka terminal interaktif untuk mengirim perintah ke State Machine.
  Dirancang untuk dijalankan via SSH dari laptop eksternal.

  COMMAND SET v4.0:
  ─────────────────────────────────────────────────────────────────
  init        Berdirikan robot (Action Page 5) + wajah happy
  talk        Mode percakapan STT → LLM → TTS
  talkgaze    Percakapan + kepala menatap lawan bicara (gaze + audio)
  eyefollow   Mode pelacakan wajah (FER aktif di Jetson)
  fer         Mode cermin ekspresi wajah
  wave        Lambaian tangan manual (Action Page 6)
  expression  Mode ekspresi manual — ubah wajah Brone dari CLI
  anya        Civitas UB detection + auto wave satu kali
  010 / 011   Wave duduk 1 dan 2 (Action Page 10 / 11)
  page <n>    Jalankan Action Page sembarang nomor (0-255)
  ──────────────────────────────────────────
  stop        Hentikan semua program aktif (KECUALI posisi init)
  clear       Bersihkan layar & tampilkan menu ulang
  quit        Keluar dari terminal CLI
  ─────────────────────────────────────────────────────────────────

  CATATAN OPERASIONAL:
  - Gaze Node dijalankan secara MANUAL oleh operator di terminal terpisah,
    BUKAN melalui command CLI ini.
  - Urutan startup yang benar:
      1. ros2 launch op3_manager op3_manager.launch.py
      2. python3 brone_talk_monitor.py
      3. ros2 run brone_core state_machine_node.py
      4. ros2 run brone_core cli_command_node.py   ← (file ini)
=============================================================================
"""

import os
import sys
import time
import signal
import threading
from typing import Optional

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


# ─────────────────────────────────────────────────────────────────
#  UI CONSTANTS
# ─────────────────────────────────────────────────────────────────

BANNER = """
\033[1;36m╔══════════════════════════════════════════════════════════════╗
║              BRONE BOS — Command Terminal v4.0               ║
╠══════════════════════════════════════════════════════════════╣
║  \033[1;32minit\033[1;36m        Berdirikan robot + wajah happy                  ║
║  \033[1;32mtalk\033[1;36m        Mode percakapan STT → LLM → TTS                ║
║  \033[1;32mtalkgaze\033[1;36m    Percakapan + kepala menatap lawan bicara        ║
║  \033[1;32meyefollow\033[1;36m   Mode pelacakan wajah (FER aktif di Jetson)      ║
║  \033[1;32mfer\033[1;36m         Mode cermin ekspresi wajah                      ║
║  \033[1;32mwave\033[1;36m        Lambaian tangan manual                          ║
║  \033[1;32mexpression\033[1;36m  Ubah ekspresi wajah Brone secara manual         ║
║  \033[1;32manya\033[1;36m        Civitas UB detection + auto wave                ║
║  \033[1;32m010\033[1;36m / \033[1;32m011\033[1;36m   Wave duduk 1 dan 2                              ║
║  \033[1;32mpage <n>\033[1;36m    Jalankan Action Page nomor <n> (0-255)         ║
║  ────────────────────────────────────────────────────────   ║
║  \033[1;33mstop\033[1;36m        Hentikan semua program aktif                    ║
║  \033[1;33mclear\033[1;36m       Bersihkan layar & tampilkan menu                ║
║  \033[1;33mquit\033[1;36m        Keluar dari terminal                            ║
╚══════════════════════════════════════════════════════════════╝\033[0m
\033[2m  ⓘ  Gaze Node dijalankan manual di terminal terpisah.\033[0m"""

EXPR_BANNER = """
\033[1;35m╔══════════════════════════════════════════════════════════════╗
║           BRONE Expression Mode — Kontrol Manual             ║
╠══════════════════════════════════════════════════════════════╣
║  Ekspresi yang tersedia:                                      ║
║                                                              ║
║  \033[1;32mhappy\033[1;35m   · \033[1;32mhappier\033[1;35m · \033[1;32msad\033[1;35m     · \033[1;32mcry\033[1;35m                            ║
║  \033[1;32mshock\033[1;35m   · \033[1;32mshy\033[1;35m     · \033[1;32mspeaking\033[1;35m · \033[1;32midle\033[1;35m · \033[1;32mload\033[1;35m          ║
║                                                              ║
║  Ketik nama ekspresi lalu tekan Enter.                        ║
║  Ketik \033[1;33mback\033[1;35m untuk kembali ke menu utama.                    ║
╚══════════════════════════════════════════════════════════════╝\033[0m"""

MAIN_PROMPT = '\n\033[1;36m[BRONE]\033[0m > '
EXPR_PROMPT = '\033[1;35m[EXPR ]\033[0m > '


# ─────────────────────────────────────────────────────────────────
#  CLI COMMAND NODE
# ─────────────────────────────────────────────────────────────────

class CLICommandNode(Node):

    # Perintah yang dikirim ke State Machine
    VALID_COMMANDS: frozenset = frozenset([
        'init', 'talk', 'talkgaze', 'eyefollow', 'fer',
        'wave', 'expression', 'anya', 'stop',
    ])

    # Batas nomor Action Page yang diterima Action Editor
    PAGE_MIN, PAGE_MAX = 0, 255

    # Perintah yang ditangani CLI sendiri (tidak dikirim ke State Machine)
    _INTERNAL: frozenset = frozenset(['clear', 'quit', 'exit'])

    # Ekspresi yang valid untuk mode expression
    VALID_EXPRESSIONS: frozenset = frozenset([
        'happy', 'happier', 'sad', 'cry', 'shock', 'shy',
        'speaking', 'idle', 'load',
    ])

    def __init__(self):
        super().__init__('brone_cli_terminal')

        # Publisher ke State Machine
        self.cmd_pub = self.create_publisher(
            String, '/brone/command', 10)

        # Publisher ekspresi ke State Machine (untuk expression sub-mode)
        self.expr_pub = self.create_publisher(
            String, '/brone/set_expression', 10)

        self._shutdown_done = False

        # Jalankan input loop di thread terpisah agar rclpy.spin tidak terblokir
        self._input_thread = threading.Thread(
            target=self._main_input_loop,
            name='brone_cli_input',
            daemon=True,
        )
        self._input_thread.start()

    # ─── Kirim perintah ke State Machine ─────────────────────────

    def send_command(self, cmd: str) -> None:
        msg      = String()
        msg.data = cmd
        self.cmd_pub.publish(msg)
        print(f'  \033[1;32m✓\033[0m Perintah \033[1m"{cmd}"\033[0m dikirim ke State Machine.')

    def send_action_page(self, page_num: int) -> None:
        self.send_command(f'page:{page_num}')

    def _try_parse_page(self, raw: str) -> Optional[int]:
        """
        Kenali input sebagai permintaan Action Page.
        Menerima '010', '11', 'page 10', atau 'page10'.
        Kembalikan nomor page, atau None jika bukan perintah page.
        """
        token = raw
        if token.startswith('page'):
            token = token[4:].strip()

        if not token.isdigit():
            return None

        return int(token)

    def send_expression(self, expression: str) -> None:
        msg      = String()
        msg.data = expression
        self.expr_pub.publish(msg)
        print(f'  \033[1;35m✦\033[0m Ekspresi \033[1m"{expression}"\033[0m dikirim.')

    # ─── Shutdown ────────────────────────────────────────────────

    def _shutdown(self, reason: str = '') -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        if reason:
            print(f'\n\033[1;33m[SHUTDOWN]\033[0m {reason}')
        print('\033[1;33m[SHUTDOWN]\033[0m Mengirim STOP darurat ke State Machine...')
        if rclpy.ok():
            try:
                self.send_command('stop')
            except Exception:
                pass
        sys.stdout.flush()
        time.sleep(0.8)
        if rclpy.ok():
            rclpy.shutdown()

    # ─── Main Input Loop ─────────────────────────────────────────

    def _main_input_loop(self) -> None:
        """Loop utama CLI yang berjalan di thread terpisah."""
        print(BANNER)

        while rclpy.ok():
            # ─── Normal mode ──────────────────────────────────────
            try:
                raw = input(MAIN_PROMPT).strip().lower()

                if not raw:
                    continue

                if raw in ('quit', 'exit'):
                    self._shutdown('CLI dihentikan oleh user.')
                    break

                if raw == 'clear':
                    print('\033[H\033[J', end='')
                    print(BANNER)
                    continue

                if raw == 'expression':
                    self.send_command(raw)
                    self._expression_sub_loop()
                    continue

                if raw in self.VALID_COMMANDS:
                    self.send_command(raw)
                    continue

                page_num = self._try_parse_page(raw)
                if page_num is not None:
                    if self.PAGE_MIN <= page_num <= self.PAGE_MAX:
                        self.send_action_page(page_num)
                    else:
                        print(
                            f"  \033[1;31m✗\033[0m Page {page_num} di luar "
                            f"jangkauan ({self.PAGE_MIN}-{self.PAGE_MAX})."
                        )
                else:
                    print(
                        f"  \033[1;31m✗\033[0m '{raw}' tidak dikenal. "
                        "Ketik \033[1mclear\033[0m untuk melihat daftar perintah."
                    )

            except (KeyboardInterrupt, EOFError):
                self._shutdown('Terminasi paksa (Ctrl+C / EOF).')
                break

            except Exception as e:
                print(f'\n\033[1;31m[ERROR]\033[0m {e}')

        print('\n\033[2m[SYS] Input loop selesai.\033[0m')

    # ─── Expression Sub-Loop ─────────────────────────────────────

    def _expression_sub_loop(self) -> None:
        """
        Sub-loop interaktif untuk mode expression.
        User mengetik nama ekspresi → dikirim ke State Machine.
        Ketik 'back' untuk keluar.
        """
        print(EXPR_BANNER)

        while rclpy.ok():
            try:
                raw = input(EXPR_PROMPT).strip().lower()

                if not raw:
                    continue

                if raw == 'back':
                    # Minta State Machine kembali ke IDLE/STOP
                    self.send_command('stop')
                    print('\033[2m[EXPR] Kembali ke menu utama.\033[0m')
                    print(BANNER)
                    return

                if raw in self.VALID_EXPRESSIONS:
                    self.send_expression(raw)
                else:
                    available = ', '.join(sorted(self.VALID_EXPRESSIONS))
                    print(
                        f"  \033[1;31m✗\033[0m '{raw}' bukan ekspresi yang valid.\n"
                        f"  Tersedia: \033[1m{available}\033[0m"
                    )

            except (KeyboardInterrupt, EOFError):
                self._shutdown('Terminasi paksa (Ctrl+C) dalam expression mode.')
                break

            except Exception as e:
                print(f'\n\033[1;31m[ERROR]\033[0m {e}')


# ─────────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────────

def main(args=None) -> None:
    rclpy.init(args=args)
    stop_requested = False

    def _handle_sigterm(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _handle_sigterm)
    node = CLICommandNode()
    executor = rclpy.executors.SingleThreadedExecutor()
    executor.add_node(node)

    try:
        while not stop_requested and rclpy.ok():
            executor.spin_once(timeout_sec=0.2)
        if stop_requested:
            node._shutdown('CLI menerima SIGTERM.')
    except KeyboardInterrupt:
        node._shutdown('CLI dihentikan (Ctrl+C).')
    finally:
        try:
            executor.shutdown()
        except Exception:
            pass
        if rclpy.ok():
            try:
                node.destroy_node()
            except Exception:
                pass
            rclpy.shutdown()
        sys.stdout.flush()
        os._exit(0)


if __name__ == '__main__':
    main()