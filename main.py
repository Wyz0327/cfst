"""Cloudflare 优选 IP 测速工具入口（默认启动桌面 GUI，支持 --cli 命令行模式）。"""

from __future__ import annotations

import argparse
import sys

from cf_ips import get_builtin_ips, load_ip_file, sample_ips
from colo_data import describe_filter, parse_region_filter
from tester import (
    CFSpeedTester,
    TestConfig,
    export_results_csv,
    export_results_txt,
)


def run_cli(args: argparse.Namespace) -> int:
    target_colos = parse_region_filter(args.colo or "")
    print(f"地区筛选: {describe_filter(target_colos)}")

    if args.file:
        singles, networks = load_ip_file(args.file)
        ips = sample_ips(singles, networks, max_count=args.samples)
    else:
        ips = get_builtin_ips(include_ipv6=args.ipv6, max_count=args.samples)

    cfg = TestConfig(
        port=args.port,
        ping_count=args.ping_count,
        ping_timeout=args.timeout,
        max_latency_ms=args.max_latency,
        max_loss_rate=args.max_loss / 100.0,
        concurrency=args.concurrency,
        target_colos=target_colos,
        trace_host=args.trace_host,
        download_url=args.url,
        download_count=args.download_count,
        download_duration=args.duration,
        min_speed_mbs=args.min_speed,
        skip_download=args.skip_download,
        use_tls=(args.port != 80),
    )

    tester = CFSpeedTester(
        config=cfg,
        on_log=lambda m: print(m, flush=True),
    )
    summary = tester.run(ips)

    print("\n=== 测速结果 ===")
    if not summary.final_results:
        print("未找到符合条件的优选 IP。")
    else:
        header = f"{'排名':<4} {'IP地址':<18} {'地区码':<6} {'地区名称':<14} {'延迟(ms)':>9} {'丢包率':>7} {'速度(MB/s)':>11}"
        print(header)
        print("-" * len(header))
        for idx, r in enumerate(summary.final_results, start=1):
            speed_s = f"{r.download_speed_mbs:.2f}" if r.download_speed_mbs is not None else "-"
            print(
                f"{idx:<4} {r.ip:<18} {r.colo:<6} {r.region_label:<14} "
                f"{r.avg_latency_ms:>9.1f} {r.loss_rate * 100:>6.0f}% {speed_s:>11}"
            )

    if args.output_csv and summary.final_results:
        export_results_csv(summary.final_results, args.output_csv)
        print(f"\n已导出 CSV: {args.output_csv}")
    if args.output_txt and summary.final_results:
        export_results_txt(summary.final_results, args.output_txt)
        print(f"已导出 TXT: {args.output_txt}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Cloudflare 优选 IP 测速工具（默认启动图形界面，传入 --cli 使用命令行模式）"
    )
    parser.add_argument("--cli", action="store_true", help="以命令行模式运行")
    parser.add_argument("-c", "--colo", default="", help="地区筛选条件，如 SIN、新加坡、HKG,NRT、日本")
    parser.add_argument("-f", "--file", default="", help="自定义 IP / CIDR 文件路径")
    parser.add_argument("--ipv6", action="store_true", help="使用内置段时包含 IPv6")
    parser.add_argument("-p", "--port", type=int, default=443, help="测速端口（默认 443）")
    parser.add_argument("-n", "--samples", type=int, default=300, help="采样 IP 数量（0 表示全部）")
    parser.add_argument("-t", "--concurrency", type=int, default=100, help="并发探测线程数")
    parser.add_argument("--ping-count", type=int, default=4, help="每个 IP 延迟探测次数")
    parser.add_argument("--timeout", type=float, default=1.5, help="单次探测超时（秒）")
    parser.add_argument("--max-latency", type=float, default=300.0, help="平均延迟上限（ms）")
    parser.add_argument("--max-loss", type=float, default=25.0, help="最大丢包率百分比（0-100）")
    parser.add_argument("-dn", "--download-count", type=int, default=10, help="下载测速节点数量")
    parser.add_argument("-dt", "--duration", type=float, default=8.0, help="单 IP 下载测速时长（秒）")
    parser.add_argument("-sl", "--min-speed", type=float, default=0.0, help="最低下载速度（MB/s）")
    parser.add_argument("--skip-download", action="store_true", help="仅测延迟与地区码，跳过下载测速")
    parser.add_argument("--trace-host", default="speed.cloudflare.com", help="/cdn-cgi/trace 请求 Host")
    parser.add_argument(
        "--url",
        default="https://speed.cloudflare.com/__down?bytes=50000000",
        help="下载测速 URL",
    )
    parser.add_argument("-o", "--output-csv", default="", help="导出 CSV 文件路径")
    parser.add_argument("--output-txt", default="", help="导出节点 TXT 文件路径")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.cli:
        return run_cli(args)

    from gui import launch_gui

    launch_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
