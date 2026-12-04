"""Cloudflare 官方 IP 段与自定义 IP/CIDR 文件加载及采样模块。"""

from __future__ import annotations

import ipaddress
import random
from pathlib import Path

# Cloudflare 官方 IPv4 段 (https://www.cloudflare.com/ips-v4)
DEFAULT_CF_IPV4_CIDRS: list[str] = [
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
]

# Cloudflare 官方 IPv6 段 (https://www.cloudflare.com/ips-v6)
DEFAULT_CF_IPV6_CIDRS: list[str] = [
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
]

NetworkType = ipaddress.IPv4Network | ipaddress.IPv6Network


def _clean_ip_line(line: str) -> str:
    """清理单行 IP/CIDR 文本，支持去除 # 注释、端口、首尾空白等。"""
    text = line.strip()
    if not text or text.startswith("#") or text.startswith("//"):
        return ""
    # 去掉行内 # 备注（如 104.16.1.1:443#SIN）
    if "#" in text:
        text = text.split("#", 1)[0].strip()
    # 去掉逗号后其他列（兼容 CSV 首列）
    if "," in text:
        text = text.split(",", 1)[0].strip()
    # 去掉空格后的额外字段
    if " " in text or "\t" in text:
        text = text.split()[0].strip()
    # 处理 [IPv6]:port
    if text.startswith("[") and "]" in text:
        text = text[1 : text.index("]")]
    # 处理 IPv4:port（且不是 IPv6）
    elif text.count(":") == 1 and "/" not in text:
        host, maybe_port = text.rsplit(":", 1)
        if maybe_port.isdigit():
            text = host
    return text.strip()


def parse_ip_entries(lines: list[str]) -> tuple[list[str], list[NetworkType]]:
    """解析行列表为 (单 IP 列表, CIDR 网段列表)。"""
    single_ips: list[str] = []
    seen_ips: set[str] = set()
    networks: list[NetworkType] = []

    for raw in lines:
        cleaned = _clean_ip_line(raw)
        if not cleaned:
            continue
        try:
            if "/" in cleaned:
                net = ipaddress.ip_network(cleaned, strict=False)
                if net.num_addresses == 1:
                    ip_str = str(net.network_address)
                    if ip_str not in seen_ips:
                        seen_ips.add(ip_str)
                        single_ips.append(ip_str)
                else:
                    networks.append(net)
            else:
                addr = ipaddress.ip_address(cleaned)
                ip_str = str(addr)
                if ip_str not in seen_ips:
                    seen_ips.add(ip_str)
                    single_ips.append(ip_str)
        except ValueError:
            # 跳过表头或无法识别的行
            continue

    return single_ips, networks


def load_ip_file(file_path: str | Path) -> tuple[list[str], list[NetworkType]]:
    """从文本或 CSV 文件读取 IP 与 CIDR 段。"""
    path = Path(file_path)
    content = path.read_text(encoding="utf-8-sig", errors="ignore")
    return parse_ip_entries(content.splitlines())


def _sample_one_from_network(net: NetworkType, rng: random.Random) -> str:
    """在网段内随机采样一个合法主机 IP（不把整个网段展开到内存）。"""
    if isinstance(net, ipaddress.IPv4Network):
        start = int(net.network_address)
        total = net.num_addresses
        if total <= 2:
            offset = rng.randrange(0, total)
        else:
            # 避开每个 /24 的 .0 和 .255，优先采样常规主机地址
            offset = rng.randrange(1, total - 1)
            candidate = start + offset
            last_octet = candidate & 0xFF
            if last_octet == 0:
                candidate += 1
            elif last_octet == 255:
                candidate -= 1
            return str(ipaddress.IPv4Address(candidate))
        return str(ipaddress.IPv4Address(start + offset))
    else:
        start = int(net.network_address)
        total = net.num_addresses
        offset = rng.randrange(1, total) if total > 1 else 0
        return str(ipaddress.IPv6Address(start + offset))


def sample_ips(
    single_ips: list[str],
    networks: list[NetworkType],
    max_count: int = 300,
    seed: int | None = None,
) -> list[str]:
    """生成待测 IP 列表。

    策略：
    - 优先保留所有明确列出的单 IP（若 max_count > 0 则截断/随机打乱至上限）。
    - 对于 CIDR 网段，在各个网段之间轮询均匀采样（确保不同 Anycast 段都能覆盖，
      提升命中特定地区码如 SIN 的概率）。
    - 若 max_count <= 0：
      - 若只有单 IP 或小网段（总计 <= 4096），则展开全部 IP；
      - 否则每个 /24 子网采样 1 个 IP（IPv6 每个网段采样 64 个）。
    """
    rng = random.Random(seed)
    result: list[str] = []
    seen: set[str] = set()

    # 1. 先处理单 IP
    singles_copy = list(single_ips)
    if max_count > 0 and len(singles_copy) > max_count:
        rng.shuffle(singles_copy)
        singles_copy = singles_copy[:max_count]
    for ip in singles_copy:
        if ip not in seen:
            seen.add(ip)
            result.append(ip)

    if not networks:
        return result

    if max_count > 0 and len(result) >= max_count:
        return result[:max_count]

    # 2. 处理 CIDR 网段
    if max_count <= 0:
        # 检查所有网段总主机数是否较小
        total_hosts = sum(net.num_addresses for net in networks)
        if total_hosts <= 4096:
            for net in networks:
                hosts = list(net.hosts()) if net.num_addresses > 2 else list(net)
                for h in hosts:
                    s = str(h)
                    if s not in seen:
                        seen.add(s)
                        result.append(s)
            return result
        # 大网段：每个 IPv4 /24 采样 1 个，IPv6 每段采样 64 个
        for net in networks:
            if isinstance(net, ipaddress.IPv4Network):
                subnets_24 = max(1, net.num_addresses // 256)
                base = int(net.network_address)
                for idx in range(subnets_24):
                    if net.num_addresses >= 256:
                        host_byte = rng.randrange(1, 255)
                        ip_str = str(ipaddress.IPv4Address(base + idx * 256 + host_byte))
                    else:
                        ip_str = _sample_one_from_network(net, rng)
                    if ip_str not in seen:
                        seen.add(ip_str)
                        result.append(ip_str)
            else:
                for _ in range(64):
                    ip_str = _sample_one_from_network(net, rng)
                    if ip_str not in seen:
                        seen.add(ip_str)
                        result.append(ip_str)
        rng.shuffle(result)
        return result

    # 3. 指定 max_count > 0 时，跨所有网段按子网轮询采样，保证多样性
    remaining = max_count - len(result)
    net_order = list(networks)
    rng.shuffle(net_order)

    # 给每个网段分配基础配额（尽量覆盖所有 CIDR 段，同时大段权重稍高但不会垄断）
    attempts = 0
    max_attempts = max(remaining * 20, 2000)
    idx = 0
    while len(result) < max_count and attempts < max_attempts:
        net = net_order[idx % len(net_order)]
        idx += 1
        attempts += 1
        ip_str = _sample_one_from_network(net, rng)
        if ip_str not in seen:
            seen.add(ip_str)
            result.append(ip_str)

    rng.shuffle(result)
    return result


def get_builtin_ips(include_ipv6: bool = False, max_count: int = 300, seed: int | None = None) -> list[str]:
    """从内置 Cloudflare 官方网段采样待测 IP。"""
    cidrs = list(DEFAULT_CF_IPV4_CIDRS)
    if include_ipv6:
        cidrs.extend(DEFAULT_CF_IPV6_CIDRS)
    singles, networks = parse_ip_entries(cidrs)
    return sample_ips(singles, networks, max_count=max_count, seed=seed)
