"""核心模块单元测试与模拟协议流端到端测试。"""

from __future__ import annotations

import csv
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from cf_ips import get_builtin_ips, load_ip_file, parse_ip_entries, sample_ips
from colo_data import describe_filter, get_colo_label, parse_region_filter
from gui import CFSTApp
from settings_store import DEFAULT_SETTINGS, load_settings, reset_settings, save_settings
from tester import (
    CFSpeedTester,
    TestConfig,
    export_results_csv,
    export_results_txt,
    parse_trace_colo,
    probe_ip,
    test_download_speed,
)


class _FakeStreamSocket:
    """模拟 TCP/HTTP 响应流的内存 Socket，用于验证协议解析、地区筛选与测速逻辑。"""

    def __init__(self, ip: str, routes: dict[str, tuple[str, bytes]]) -> None:
        self.ip = ip
        self.routes = routes
        self.sent_data = bytearray()
        self.response_buf = b""
        self.cursor = 0
        self.closed = False

    def settimeout(self, timeout: float) -> None:
        pass

    def sendall(self, data: bytes) -> None:
        self.sent_data.extend(data)
        req_text = self.sent_data.decode("latin1", errors="ignore")
        first_line = req_text.splitlines()[0] if req_text else ""
        colo, payload = self.routes[self.ip]

        if "GET /cdn-cgi/trace " in first_line:
            body = (
                f"fl=21f123\n"
                f"h=speed.cloudflare.com\n"
                f"ip={self.ip}\n"
                f"ts=1700000000.000\n"
                f"visit_scheme=http\n"
                f"colo={colo}\n"
                f"loc=SG\n"
            ).encode("utf-8")
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: text/plain\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            self.response_buf = header + body
        elif "GET /__down" in first_line:
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: application/octet-stream\r\n"
                f"Content-Length: {len(payload)}\r\n\r\n"
            ).encode("ascii")
            self.response_buf = header + payload
        else:
            self.response_buf = b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"

    def recv(self, size: int) -> bytes:
        if self.cursor >= len(self.response_buf):
            return b""
        end = min(self.cursor + size, len(self.response_buf))
        chunk = self.response_buf[self.cursor : end]
        self.cursor = end
        return chunk

    def close(self) -> None:
        self.closed = True


class TestColoData(unittest.TestCase):
    def test_parse_chinese_country_and_iata(self) -> None:
        self.assertEqual(parse_region_filter("新加坡"), {"SIN"})
        self.assertEqual(parse_region_filter("SIN"), {"SIN"})
        self.assertEqual(parse_region_filter("sg"), {"SIN"})
        self.assertEqual(parse_region_filter("新加坡, 香港"), {"SIN", "HKG"})
        self.assertEqual(parse_region_filter("日本"), {"NRT", "HND", "KIX", "FUK", "OKA"})
        self.assertEqual(parse_region_filter("全部地区"), set())
        self.assertEqual(parse_region_filter(""), set())
        # 支持自定义未内置三字码
        self.assertEqual(parse_region_filter("XYZ"), {"XYZ"})

    def test_labels_and_descriptions(self) -> None:
        self.assertEqual(get_colo_label("SIN"), "新加坡")
        self.assertIn("东京", get_colo_label("NRT"))
        self.assertIn("SIN", describe_filter({"SIN"}))
        self.assertIn("不限制地区", describe_filter(set()))


class TestIPSampling(unittest.TestCase):
    def test_parse_and_sample_custom_lines(self) -> None:
        lines = [
            "# 注释行",
            "104.16.1.1:443#SIN",
            "104.16.1.2,HKG,20ms",
            "172.64.0.0/29",
            "invalid-line-header",
        ]
        singles, nets = parse_ip_entries(lines)
        self.assertEqual(singles, ["104.16.1.1", "104.16.1.2"])
        self.assertEqual(len(nets), 1)
        all_ips = sample_ips(singles, nets, max_count=0, seed=42)
        # 2 singles + 6 hosts in /29
        self.assertEqual(len(all_ips), 8)

    def test_builtin_sampling_diverse(self) -> None:
        ips = get_builtin_ips(include_ipv6=False, max_count=120, seed=123)
        self.assertEqual(len(ips), 120)
        self.assertEqual(len(set(ips)), 120)

    def test_load_example_file(self) -> None:
        example_path = Path(__file__).resolve().parent.parent / "ip.txt.example"
        singles, nets = load_ip_file(example_path)
        self.assertEqual(singles, [])
        self.assertGreaterEqual(len(nets), 4)


class TestTesterEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.payload_2mb = b"A" * (2 * 1024 * 1024)
        self.routes = {
            "104.16.1.10": ("SIN", self.payload_2mb),
            "104.16.1.20": ("HKG", self.payload_2mb),
            "104.16.1.30": ("NRT", self.payload_2mb),
        }
        self.latencies = {
            "104.16.1.10": 48.5,
            "104.16.1.20": 32.0,
            "104.16.1.30": 65.0,
        }

    def _fake_connect(self, ip: str, port: int, timeout: float):
        if ip not in self.routes:
            raise TimeoutError("simulated timeout")
        return _FakeStreamSocket(ip, self.routes), self.latencies[ip]

    def test_parse_trace_colo(self) -> None:
        raw = "HTTP/1.1 200 OK\r\n\r\nfl=1\ncolo=sin\nloc=SG\n"
        self.assertEqual(parse_trace_colo(raw), "SIN")

    def test_probe_matches_singapore_and_short_circuits_other_regions(self) -> None:
        with patch("tester._connect_tcp", side_effect=self._fake_connect):
            # 筛选新加坡 SIN -> 命中 SIN
            cfg_sin = TestConfig(
                port=80,
                ping_count=3,
                ping_timeout=1.5,
                target_colos=parse_region_filter("新加坡"),
                use_tls=False,
            )
            res_sin = probe_ip("104.16.1.10", cfg_sin)
            self.assertTrue(res_sin.matched_region)
            self.assertEqual(res_sin.colo, "SIN")
            self.assertEqual(res_sin.region_label, "新加坡")
            self.assertEqual(res_sin.sent, 3)
            self.assertEqual(res_sin.received, 3)
            self.assertEqual(res_sin.loss_rate, 0.0)
            self.assertAlmostEqual(res_sin.avg_latency_ms, 48.5)
            self.assertEqual(res_sin.status, "待测速")

            # HKG 节点在筛选新加坡时应在第 1 次探测即短路
            res_hkg = probe_ip("104.16.1.20", cfg_sin)
            self.assertFalse(res_hkg.matched_region)
            self.assertEqual(res_hkg.colo, "HKG")
            self.assertEqual(res_hkg.sent, 1)
            self.assertEqual(res_hkg.status, "地区不符")

    def test_full_pipeline_filters_only_singapore_and_exports(self) -> None:
        with patch("tester._connect_tcp", side_effect=self._fake_connect):
            cfg = TestConfig(
                port=80,
                ping_count=2,
                ping_timeout=1.5,
                max_latency_ms=300.0,
                concurrency=4,
                target_colos=parse_region_filter("新加坡"),
                download_url="http://speed.cloudflare.com/__down?bytes=2097152",
                download_count=5,
                download_duration=2.0,
                use_tls=False,
            )
            tester = CFSpeedTester(config=cfg)
            summary = tester.run(["104.16.1.10", "104.16.1.20", "104.16.1.30", "104.16.1.99"])

        self.assertFalse(summary.cancelled)
        # 三个有效地区的分布均应被统计
        self.assertEqual(summary.colo_counts["SIN"], 1)
        self.assertEqual(summary.colo_counts["HKG"], 1)
        self.assertEqual(summary.colo_counts["NRT"], 1)
        # 最终结果只保留新加坡 SIN
        self.assertEqual(len(summary.final_results), 1)
        best = summary.final_results[0]
        self.assertEqual(best.ip, "104.16.1.10")
        self.assertEqual(best.colo, "SIN")
        self.assertEqual(best.status, "已完成")
        self.assertIsNotNone(best.download_speed_mbs)
        self.assertGreater(best.download_speed_mbs or 0.0, 0.0)
        self.assertEqual(best.downloaded_bytes, 2 * 1024 * 1024)

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "out.csv"
            txt_path = Path(tmpdir) / "out.txt"
            export_results_csv(summary.final_results, csv_path)
            export_results_txt(summary.final_results, txt_path)

            with csv_path.open("r", encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[1][1], "104.16.1.10")
            self.assertEqual(rows[1][3], "SIN")

            txt_content = txt_path.read_text(encoding="utf-8").strip()
            self.assertTrue(txt_content.startswith("104.16.1.10:80#SIN-新加坡-"))

    def test_download_speed_direct(self) -> None:
        with patch("tester._connect_tcp", side_effect=self._fake_connect):
            speed, nbytes, err = test_download_speed(
                ip="104.16.1.10",
                port=80,
                download_url="http://speed.cloudflare.com/__down",
                duration=2.0,
            )
        self.assertEqual(err, "")
        self.assertEqual(nbytes, 2 * 1024 * 1024)
        self.assertGreater(speed, 0.0)


class TestSettingsStore(unittest.TestCase):
    def test_save_load_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            self.assertEqual(load_settings(cfg_path), DEFAULT_SETTINGS)

            custom = dict(DEFAULT_SETTINGS)
            custom["region"] = "HKG,SIN"
            custom["ip_source"] = "file"
            custom["custom_file"] = r"D:\my_ips.txt"
            custom["concurrency"] = "40"
            custom["skip_download"] = True
            self.assertTrue(save_settings(custom, cfg_path))

            loaded = load_settings(cfg_path)
            self.assertEqual(loaded["region"], "HKG,SIN")
            self.assertEqual(loaded["ip_source"], "file")
            self.assertEqual(loaded["custom_file"], r"D:\my_ips.txt")
            self.assertEqual(loaded["concurrency"], "40")
            self.assertTrue(loaded["skip_download"])

            # 损坏 JSON 时应自动回退默认值
            cfg_path.write_text("{broken json", encoding="utf-8")
            self.assertEqual(load_settings(cfg_path), DEFAULT_SETTINGS)

            # 恢复默认
            reset_settings(cfg_path)
            self.assertEqual(load_settings(cfg_path), DEFAULT_SETTINGS)


class TestGUISmoke(unittest.TestCase):
    def test_gui_initializes_and_preset_updates_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            root = tk.Tk()
            root.withdraw()
            try:
                app = CFSTApp(root, config_path=cfg_path)
                app._apply_preset("SIN")
                self.assertIn("SIN", app.region_preview_var.get())
                app._apply_preset("NRT,HND,KIX,FUK,OKA")
                self.assertIn("5 个地区码", app.region_preview_var.get())
                app._apply_preset("")
                self.assertIn("不限制地区", app.region_preview_var.get())
            finally:
                root.destroy()

    def test_gui_persists_settings_and_resets_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            sample_ip_file = str(Path(tmpdir) / "my_cidrs.txt")

            # 第一次打开：修改自定义文件与参数并保存
            root1 = tk.Tk()
            root1.withdraw()
            try:
                app1 = CFSTApp(root1, config_path=cfg_path)
                app1.ip_source_var.set("file")
                app1._toggle_ip_source()
                app1.custom_file_var.set(sample_ip_file)
                app1.region_var.set("香港, 新加坡")
                app1.concurrency_var.set("50")
                app1.max_latency_var.set("250")
                app1.skip_download_var.set(True)
                app1._save_settings_now()
            finally:
                root1.destroy()

            # 第二次重新打开：应自动恢复上次设置且文件选择控件处于启用状态
            root2 = tk.Tk()
            root2.withdraw()
            try:
                app2 = CFSTApp(root2, config_path=cfg_path)
                self.assertEqual(app2.ip_source_var.get(), "file")
                self.assertEqual(app2.custom_file_var.get(), sample_ip_file)
                self.assertEqual(app2.region_var.get(), "香港, 新加坡")
                self.assertEqual(app2.concurrency_var.get(), "50")
                self.assertEqual(app2.max_latency_var.get(), "250")
                self.assertTrue(app2.skip_download_var.get())
                self.assertEqual(str(app2.file_entry.cget("state")), "normal")
                self.assertEqual(str(app2.browse_btn.cget("state")), "normal")

                # 点击恢复默认设置
                self.assertTrue(app2.reset_to_defaults(confirm=False))
                self.assertEqual(app2.ip_source_var.get(), DEFAULT_SETTINGS["ip_source"])
                self.assertEqual(app2.custom_file_var.get(), "")
                self.assertEqual(app2.region_var.get(), DEFAULT_SETTINGS["region"])
                self.assertEqual(app2.concurrency_var.get(), DEFAULT_SETTINGS["concurrency"])
                self.assertFalse(app2.skip_download_var.get())
                self.assertEqual(str(app2.file_entry.cget("state")), "disabled")
                self.assertEqual(str(app2.browse_btn.cget("state")), "disabled")
            finally:
                root2.destroy()

            # 恢复默认后再次打开也保持默认
            self.assertEqual(load_settings(cfg_path), DEFAULT_SETTINGS)


if __name__ == "__main__":
    unittest.main()
