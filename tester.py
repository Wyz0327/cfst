"""Cloudflare 优选 IP 核心测速引擎：延迟/丢包探测、Colo 地区码识别、地区过滤与下载测速。"""

from __future__ import annotations

import csv
import ipaddress
import re
import socket
import ssl
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from colo_data import get_colo_label, get_colo_short_name

COLO_PATTERN = re.compile(r"(?:^|\r?\n)colo=([A-Za-z0-9]{3,5})(?:\r?\n|$)")
HTTP_STATUS_PATTERN = re.compile(r"^HTTP/\d\.\d\s+(\d{3})")


@dataclass
class TestConfig:
    port: int = 443
    ping_count: int = 4
    ping_timeout: float = 1.5
    max_latency_ms: float = 300.0
    max_loss_rate: float = 0.25
    concurrency: int = 100
    target_colos: set[str] = field(default_factory=set)
    trace_host: str = "speed.cloudflare.com"
    download_url: str = "https://speed.cloudflare.com/__down?bytes=50000000"
    download_count: int = 10
    download_duration: float = 8.0
    min_speed_mbs: float = 0.0
    skip_download: bool = False
    use_tls: bool = True


@dataclass
class IPTestResult:
    ip: str
    port: int
    colo: str = ""
    region_label: str = "未知"
    avg_latency_ms: float = 0.0
    min_latency_ms: float = 0.0
    max_latency_ms: float = 0.0
    sent: int = 0
    received: int = 0
    loss_rate: float = 1.0
    download_speed_mbs: float | None = None
    downloaded_bytes: int = 0
    status: str = ""
    matched_region: bool = False
    error: str = ""

    def format_node_line(self) -> str:
        """导出为常见节点格式：IP:Port#SIN-新加坡-12.34MB/s。"""
        host = f"[{self.ip}]" if ":" in self.ip else self.ip
        short_region = get_colo_short_name(self.colo)
        colo_tag = self.colo or "UNK"
        if self.download_speed_mbs is not None:
            speed_part = f"{self.download_speed_mbs:.2f}MB/s"
        else:
            speed_part = f"{self.avg_latency_ms:.0f}ms"
        return f"{host}:{self.port}#{colo_tag}-{short_region}-{speed_part}"


def _build_ssl_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _connect_tcp(ip: str, port: int, timeout: float) -> tuple[socket.socket, float]:
    """建立 TCP 连接并返回 (socket, TCP握手耗时ms)。"""
    addr_obj = ipaddress.ip_address(ip)
    family = socket.AF_INET6 if addr_obj.version == 6 else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    t0 = time.perf_counter()
    try:
        if family == socket.AF_INET6:
            sock.connect((ip, port, 0, 0))
        else:
            sock.connect((ip, port))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return sock, elapsed_ms
    except Exception:
        sock.close()
        raise


def parse_trace_colo(response_text: str) -> str:
    """从 /cdn-cgi/trace HTTP 响应中提取三字地区码（如 SIN、HKG）。"""
    match = COLO_PATTERN.search(response_text)
    if match:
        return match.group(1).upper()
    return ""


def probe_trace_once(
    ip: str,
    port: int,
    host: str,
    timeout: float,
    use_tls: bool = True,
    ssl_ctx: ssl.SSLContext | None = None,
) -> tuple[float | None, str, str]:
    """执行一次 TCP + (TLS) + /cdn-cgi/trace 探测。

    返回: (tcp_rtt_ms 或 None, colo 地区码, 错误信息)
    """
    sock: socket.socket | None = None
    conn: socket.socket | ssl.SSLSocket | None = None
    try:
        sock, tcp_ms = _connect_tcp(ip, port, timeout)
        if use_tls:
            ctx = ssl_ctx or _build_ssl_context()
            conn = ctx.wrap_socket(sock, server_hostname=host)
            conn.settimeout(timeout)
        else:
            conn = sock

        req = (
            f"GET /cdn-cgi/trace HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"User-Agent: CFST-GUI/1.0\r\n"
            f"Accept: */*\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        conn.sendall(req)

        chunks: list[bytes] = []
        total = 0
        while total < 8192:
            data = conn.recv(4096)
            if not data:
                break
            chunks.append(data)
            total += len(data)
            text_so_far = b"".join(chunks).decode("utf-8", errors="ignore")
            colo = parse_trace_colo(text_so_far)
            if colo:
                return tcp_ms, colo, ""

        full_text = b"".join(chunks).decode("utf-8", errors="ignore")
        colo = parse_trace_colo(full_text)
        if not colo:
            return None, "", "响应中未找到 colo 地区码"
        return tcp_ms, colo, ""
    except Exception as exc:
        return None, "", str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        elif sock is not None:
            try:
                sock.close()
            except Exception:
                pass


def tcp_ping_once(ip: str, port: int, timeout: float) -> float | None:
    """执行单次 TCP 连接延迟探测，返回 RTT(ms) 或 None。"""
    try:
        sock, tcp_ms = _connect_tcp(ip, port, timeout)
        sock.close()
        return tcp_ms
    except Exception:
        return None


def probe_ip(
    ip: str,
    config: TestConfig,
    stop_event: threading.Event | None = None,
    ssl_ctx: ssl.SSLContext | None = None,
) -> IPTestResult:
    """对单个 IP 执行延迟、丢包率与地区码探测，支持地区不匹配和丢包超标提前短路。"""
    ping_count = max(1, config.ping_count)
    rtts: list[float] = []
    colo = ""
    sent = 0
    failed = 0
    last_error = ""

    for _ in range(ping_count):
        if stop_event and stop_event.is_set():
            break

        sent += 1
        if not colo:
            rtt, detected_colo, err = probe_trace_once(
                ip=ip,
                port=config.port,
                host=config.trace_host,
                timeout=config.ping_timeout,
                use_tls=config.use_tls,
                ssl_ctx=ssl_ctx,
            )
            if rtt is not None and detected_colo:
                colo = detected_colo
                rtts.append(rtt)
                # 如果设置了地区码筛选且不命中，立刻短路，无需继续剩余 ping
                if config.target_colos and colo not in config.target_colos:
                    return IPTestResult(
                        ip=ip,
                        port=config.port,
                        colo=colo,
                        region_label=get_colo_label(colo),
                        avg_latency_ms=rtt,
                        min_latency_ms=rtt,
                        max_latency_ms=rtt,
                        sent=sent,
                        received=len(rtts),
                        loss_rate=(sent - len(rtts)) / sent,
                        status="地区不符",
                        matched_region=False,
                    )
            else:
                failed += 1
                last_error = err
        else:
            rtt = tcp_ping_once(ip, config.port, config.ping_timeout)
            if rtt is not None:
                rtts.append(rtt)
            else:
                failed += 1

        # 提前短路：即使后续全部成功，丢包率也必然超过 max_loss_rate
        if (failed / ping_count) > config.max_loss_rate:
            break

    received = len(rtts)
    loss_rate = (sent - received) / sent if sent > 0 else 1.0

    if not colo or received == 0:
        return IPTestResult(
            ip=ip,
            port=config.port,
            colo=colo,
            region_label=get_colo_label(colo) if colo else "未知",
            sent=sent,
            received=received,
            loss_rate=loss_rate,
            status="连接失败",
            matched_region=False,
            error=last_error or "连接超时",
        )

    avg_ms = sum(rtts) / received
    min_ms = min(rtts)
    max_ms = max(rtts)
    matched = (not config.target_colos) or (colo in config.target_colos)

    if not matched:
        status = "地区不符"
    elif loss_rate > config.max_loss_rate:
        status = "丢包过高"
    elif config.max_latency_ms > 0 and avg_ms > config.max_latency_ms:
        status = "延迟过高"
    else:
        status = "待测速" if not config.skip_download else "仅测延迟"

    return IPTestResult(
        ip=ip,
        port=config.port,
        colo=colo,
        region_label=get_colo_label(colo),
        avg_latency_ms=avg_ms,
        min_latency_ms=min_ms,
        max_latency_ms=max_ms,
        sent=sent,
        received=received,
        loss_rate=loss_rate,
        status=status,
        matched_region=matched,
    )


def test_download_speed(
    ip: str,
    port: int,
    download_url: str,
    duration: float = 8.0,
    connect_timeout: float = 3.0,
    stop_event: threading.Event | None = None,
    on_progress: Callable[[float, int, float], None] | None = None,
    ssl_ctx: ssl.SSLContext | None = None,
) -> tuple[float, int, str]:
    """通过指定 IP 直连测速 URL 进行单线程下载测速。

    返回: (速度 MB/s, 已下载字节数, 错误信息)
    """
    parsed = urlparse(download_url.strip())
    if not parsed.hostname:
        return 0.0, 0, "无效的测速 URL"

    scheme = (parsed.scheme or "https").lower()
    use_tls = scheme == "https"
    host = parsed.hostname
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    sock: socket.socket | None = None
    conn: socket.socket | ssl.SSLSocket | None = None
    try:
        sock, _ = _connect_tcp(ip, port, connect_timeout)
        if use_tls:
            ctx = ssl_ctx or _build_ssl_context()
            conn = ctx.wrap_socket(sock, server_hostname=host)
        else:
            conn = sock
        conn.settimeout(min(max(connect_timeout, 2.0), 5.0))

        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"User-Agent: CFST-GUI/1.0\r\n"
            f"Accept: */*\r\n"
            f"Accept-Encoding: identity\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        conn.sendall(req)

        # 读取 HTTP 响应头
        header_buf = b""
        while b"\r\n\r\n" not in header_buf:
            if stop_event and stop_event.is_set():
                return 0.0, 0, "已取消"
            chunk = conn.recv(4096)
            if not chunk:
                return 0.0, 0, "服务器提前断开连接"
            header_buf += chunk
            if len(header_buf) > 32768:
                return 0.0, 0, "HTTP 响应头异常过长"

        header_raw, body_initial = header_buf.split(b"\r\n\r\n", 1)
        header_text = header_raw.decode("latin1", errors="ignore")
        first_line = header_text.splitlines()[0] if header_text else ""
        status_match = HTTP_STATUS_PATTERN.match(first_line)
        status_code = int(status_match.group(1)) if status_match else 0
        if status_code not in {200, 206}:
            return 0.0, 0, f"HTTP 状态异常: {status_code or first_line}"

        content_length: int | None = None
        for line in header_text.splitlines()[1:]:
            if line.lower().startswith("content-length:"):
                val = line.split(":", 1)[1].strip()
                if val.isdigit():
                    content_length = int(val)
                break

        # 开始计时读取响应体
        t_start = time.perf_counter()
        last_report = t_start
        total_bytes = len(body_initial)
        conn.settimeout(2.0)

        while True:
            if stop_event and stop_event.is_set():
                break
            now = time.perf_counter()
            elapsed = now - t_start
            if elapsed >= duration:
                break
            if content_length is not None and total_bytes >= content_length:
                break
            try:
                data = conn.recv(65536)
            except socket.timeout:
                if (time.perf_counter() - t_start) >= duration:
                    break
                continue
            if not data:
                break
            total_bytes += len(data)
            now = time.perf_counter()
            if on_progress and (now - last_report) >= 0.25:
                cur_elapsed = max(now - t_start, 0.001)
                cur_speed = total_bytes / cur_elapsed / (1024 * 1024)
                on_progress(cur_speed, total_bytes, cur_elapsed)
                last_report = now

        total_elapsed = max(time.perf_counter() - t_start, 0.001)
        speed_mbs = total_bytes / total_elapsed / (1024 * 1024)
        if on_progress:
            on_progress(speed_mbs, total_bytes, total_elapsed)
        return speed_mbs, total_bytes, ""
    except Exception as exc:
        return 0.0, 0, str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        elif sock is not None:
            try:
                sock.close()
            except Exception:
                pass


@dataclass
class RunSummary:
    final_results: list[IPTestResult]
    all_reachable: list[IPTestResult]
    colo_counts: Counter[str]
    total_scanned: int
    cancelled: bool


class CFSpeedTester:
    """统筹两阶段测试：1. 并发延迟/丢包/Colo探测与地区筛选 -> 2. 串行下载测速。"""

    def __init__(
        self,
        config: TestConfig,
        stop_event: threading.Event | None = None,
        on_log: Callable[[str], None] | None = None,
        on_stage: Callable[[str], None] | None = None,
        on_probe_progress: Callable[[int, int, IPTestResult, Counter[str], int], None] | None = None,
        on_download_start: Callable[[int, int, IPTestResult], None] | None = None,
        on_download_progress: Callable[[IPTestResult, float, int, float], None] | None = None,
        on_download_done: Callable[[int, int, IPTestResult], None] | None = None,
    ) -> None:
        self.config = config
        self.stop_event = stop_event or threading.Event()
        self.on_log = on_log
        self.on_stage = on_stage
        self.on_probe_progress = on_probe_progress
        self.on_download_start = on_download_start
        self.on_download_progress = on_download_progress
        self.on_download_done = on_download_done

    def _log(self, msg: str) -> None:
        if self.on_log:
            self.on_log(msg)

    def _stage(self, stage: str) -> None:
        if self.on_stage:
            self.on_stage(stage)

    def run(self, ips: list[str]) -> RunSummary:
        total = len(ips)
        colo_counts: Counter[str] = Counter()
        all_reachable: list[IPTestResult] = []
        candidates: list[IPTestResult] = []
        ssl_ctx = _build_ssl_context()

        if total == 0:
            self._log("待测 IP 列表为空，请检查 IP 来源配置。")
            return RunSummary([], [], colo_counts, 0, False)

        self._stage(f"阶段 1/2：并发探测延迟、丢包与地区码 (共 {total} 个 IP)")
        self._log(
            f"开始探测 {total} 个 IP（端口 {self.config.port}，并发 {self.config.concurrency}，"
            f"地区筛选: {sorted(self.config.target_colos) if self.config.target_colos else '全部'}）"
        )

        scanned = 0
        workers = max(1, min(self.config.concurrency, total))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {
                executor.submit(probe_ip, ip, self.config, self.stop_event, ssl_ctx): ip
                for ip in ips
            }
            for future in as_completed(future_map):
                if self.stop_event.is_set():
                    for f in future_map:
                        f.cancel()
                    break
                try:
                    res = future.result()
                except Exception as exc:
                    res = IPTestResult(
                        ip=future_map[future],
                        port=self.config.port,
                        status="探测异常",
                        error=str(exc),
                    )
                scanned += 1
                if res.colo:
                    colo_counts[res.colo] += 1
                    all_reachable.append(res)
                if res.status in {"待测速", "仅测延迟"}:
                    candidates.append(res)
                if self.on_probe_progress:
                    self.on_probe_progress(scanned, total, res, colo_counts, len(candidates))

        # 按丢包率升序、平均延迟升序排序候选节点
        candidates.sort(key=lambda r: (r.loss_rate, r.avg_latency_ms))
        self._log(
            f"第一阶段完成：已扫描 {scanned}/{total} 个 IP，有效响应 {len(all_reachable)} 个，"
            f"命中地区且符合延迟/丢包条件 {len(candidates)} 个。"
        )

        if self.stop_event.is_set():
            self._log("测速已被用户中止。")
            return RunSummary(candidates, all_reachable, colo_counts, scanned, True)

        if not candidates:
            if self.config.target_colos and colo_counts:
                top_regions = ", ".join(f"{k}({v})" for k, v in colo_counts.most_common(8))
                self._log(
                    f"未命中目标地区 {sorted(self.config.target_colos)}。"
                    f"当前网络探测到的地区分布：{top_regions}。可尝试增加采样数或更换筛选地区。"
                )
            return RunSummary([], all_reachable, colo_counts, scanned, False)

        if self.config.skip_download or self.config.download_count <= 0:
            self._stage("完成（已跳过下载测速）")
            return RunSummary(candidates, all_reachable, colo_counts, scanned, False)

        # 阶段 2：对筛选出的低延迟候选 IP 进行串行下载测速
        to_speedtest = candidates[: self.config.download_count]
        total_dl = len(to_speedtest)
        self._stage(f"阶段 2/2：对筛选出的前 {total_dl} 个低延迟 IP 进行下载测速")
        self._log(f"开始下载测速（共 {total_dl} 个 IP，单 IP 时长 {self.config.download_duration:.1f}s）")

        final_results: list[IPTestResult] = []
        for idx, item in enumerate(to_speedtest, start=1):
            if self.stop_event.is_set():
                break
            item.status = "测速中..."
            if self.on_download_start:
                self.on_download_start(idx, total_dl, item)

            def _dl_cb(speed: float, nbytes: int, elapsed: float, target: IPTestResult = item) -> None:
                if self.on_download_progress:
                    self.on_download_progress(target, speed, nbytes, elapsed)

            speed_mbs, nbytes, err = test_download_speed(
                ip=item.ip,
                port=item.port,
                download_url=self.config.download_url,
                duration=self.config.download_duration,
                connect_timeout=max(self.config.ping_timeout, 2.5),
                stop_event=self.stop_event,
                on_progress=_dl_cb,
                ssl_ctx=ssl_ctx,
            )
            item.download_speed_mbs = speed_mbs
            item.downloaded_bytes = nbytes
            if err:
                item.status = f"测速失败({err[:18]})"
                item.error = err
            elif self.config.min_speed_mbs > 0 and speed_mbs < self.config.min_speed_mbs:
                item.status = "速度不足"
            else:
                item.status = "已完成"

            if self.on_download_done:
                self.on_download_done(idx, total_dl, item)

            if item.status == "已完成":
                final_results.append(item)

        # 如果所有测速 IP 都低于 min_speed_mbs，也保留已测速列表供查看，按下载速度降序、延迟升序排序
        tested_list = final_results if final_results else to_speedtest
        tested_list.sort(
            key=lambda r: (-(r.download_speed_mbs or 0.0), r.loss_rate, r.avg_latency_ms)
        )
        cancelled = self.stop_event.is_set()
        self._stage("测速已中止" if cancelled else f"测速完成（优选结果 {len(tested_list)} 条）")
        return RunSummary(tested_list, all_reachable, colo_counts, scanned, cancelled)


def export_results_csv(results: list[IPTestResult], file_path: str | Path) -> None:
    """导出为带 BOM 的 UTF-8 CSV，确保 Windows Excel 直接双击不乱码。"""
    path = Path(file_path)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "排名",
            "IP地址",
            "端口",
            "地区码(Colo)",
            "地区名称",
            "平均延迟(ms)",
            "最小延迟(ms)",
            "最大延迟(ms)",
            "丢包率(%)",
            "下载速度(MB/s)",
            "已下载(MB)",
            "状态",
        ])
        for idx, r in enumerate(results, start=1):
            writer.writerow([
                idx,
                r.ip,
                r.port,
                r.colo,
                r.region_label,
                f"{r.avg_latency_ms:.1f}",
                f"{r.min_latency_ms:.1f}",
                f"{r.max_latency_ms:.1f}",
                f"{r.loss_rate * 100:.1f}",
                f"{r.download_speed_mbs:.2f}" if r.download_speed_mbs is not None else "-",
                f"{r.downloaded_bytes / (1024 * 1024):.2f}",
                r.status,
            ])


def export_results_txt(results: list[IPTestResult], file_path: str | Path) -> None:
    """导出为 IP:Port#Colo-地区-速度 节点清单文本。"""
    path = Path(file_path)
    lines = [r.format_node_line() for r in results]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
