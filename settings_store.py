"""GUI 用户配置持久化模块（读取、保存与恢复默认设置）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

if getattr(sys, "frozen", False):
    _APP_DIR = Path(sys.executable).resolve().parent
else:
    _APP_DIR = Path(__file__).resolve().parent

DEFAULT_CONFIG_PATH = _APP_DIR / "config.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "region": "SIN",
    "ip_source": "builtin",
    "custom_file": "",
    "include_ipv6": False,
    "port": "443",
    "sample_count": "300",
    "concurrency": "100",
    "ping_count": "4",
    "ping_timeout": "1.5",
    "max_latency": "300",
    "max_loss": "25",
    "download_count": "10",
    "download_duration": "8",
    "min_speed": "0",
    "skip_download": False,
    "download_url": "https://speed.cloudflare.com/__down?bytes=50000000",
    "trace_host": "speed.cloudflare.com",
}

_BOOL_KEYS = {"include_ipv6", "skip_download"}
_VALID_IP_SOURCES = {"builtin", "file"}


def load_settings(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """从 JSON 文件加载用户设置，缺失或损坏字段自动回退到默认值。"""
    result = dict(DEFAULT_SETTINGS)
    cfg_path = Path(path)
    if not cfg_path.is_file():
        return result

    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return result

    if not isinstance(raw, dict):
        return result

    for key, default_val in DEFAULT_SETTINGS.items():
        if key not in raw:
            continue
        val = raw[key]
        if key in _BOOL_KEYS:
            result[key] = bool(val)
        elif key == "ip_source":
            sval = str(val).strip()
            result[key] = sval if sval in _VALID_IP_SOURCES else default_val
        else:
            result[key] = "" if val is None else str(val)

    return result


def save_settings(settings: dict[str, Any], path: Path | str = DEFAULT_CONFIG_PATH) -> bool:
    """将用户设置持久化为 UTF-8 JSON 文件。"""
    cfg_path = Path(path)
    payload: dict[str, Any] = {}
    for key, default_val in DEFAULT_SETTINGS.items():
        val = settings.get(key, default_val)
        if key in _BOOL_KEYS:
            payload[key] = bool(val)
        elif key == "ip_source":
            sval = str(val).strip()
            payload[key] = sval if sval in _VALID_IP_SOURCES else default_val
        else:
            payload[key] = "" if val is None else str(val)

    try:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cfg_path.with_suffix(cfg_path.suffix + ".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp_path.replace(cfg_path)
        return True
    except Exception:
        return False


def reset_settings(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """恢复默认设置并同步写入配置文件。"""
    defaults = dict(DEFAULT_SETTINGS)
    save_settings(defaults, path=path)
    return defaults
