"""双击直接启动 Cloudflare 优选 IP 测速工具（无命令行黑框，出错自动弹窗提示）。"""

from __future__ import annotations

import os
import sys
import traceback

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    if BASE_DIR not in sys.path:
        sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)


def _show_error(title: str, text: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
            return
        except Exception:
            pass
    sys.stderr.write(f"{title}\n{text}\n")


if __name__ == "__main__":
    try:
        from gui import launch_gui

        launch_gui()
    except Exception:
        _show_error("CFST 启动失败", traceback.format_exc())
        sys.exit(1)
