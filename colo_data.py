"""Cloudflare 数据中心 IATA 三字码 (Colo) 与地区中文名称/国家分组映射。"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ColoInfo:
    code: str
    city_zh: str
    region_zh: str
    country_code: str


# 常见 Cloudflare 全球节点 IATA 三字码映射表
COLO_MAP: dict[str, ColoInfo] = {
    # 新加坡 & 东南亚
    "SIN": ColoInfo("SIN", "新加坡", "新加坡", "SG"),
    "KUL": ColoInfo("KUL", "吉隆坡", "马来西亚", "MY"),
    "JHB": ColoInfo("JHB", "新山", "马来西亚", "MY"),
    "BKK": ColoInfo("BKK", "曼谷", "泰国", "TH"),
    "CNX": ColoInfo("CNX", "清迈", "泰国", "TH"),
    "CGK": ColoInfo("CGK", "雅加达", "印度尼西亚", "ID"),
    "DPS": ColoInfo("DPS", "巴厘岛", "印度尼西亚", "ID"),
    "MNL": ColoInfo("MNL", "马尼拉", "菲律宾", "PH"),
    "CEB": ColoInfo("CEB", "宿务", "菲律宾", "PH"),
    "SGN": ColoInfo("SGN", "胡志明市", "越南", "VN"),
    "HAN": ColoInfo("HAN", "河内", "越南", "VN"),
    "DAD": ColoInfo("DAD", "岘港", "越南", "VN"),
    "PNH": ColoInfo("PNH", "金边", "柬埔寨", "KH"),
    "BWN": ColoInfo("BWN", "斯里巴加湾", "文莱", "BN"),
    "VTE": ColoInfo("VTE", "万象", "老挝", "LA"),
    "RGN": ColoInfo("RGN", "仰光", "缅甸", "MM"),

    # 港澳台
    "HKG": ColoInfo("HKG", "香港", "中国香港", "HK"),
    "MFM": ColoInfo("MFM", "澳门", "中国澳门", "MO"),
    "TPE": ColoInfo("TPE", "台北", "中国台湾", "TW"),
    "KHH": ColoInfo("KHH", "高雄", "中国台湾", "TW"),

    # 日韩
    "NRT": ColoInfo("NRT", "东京(成田)", "日本", "JP"),
    "HND": ColoInfo("HND", "东京(羽田)", "日本", "JP"),
    "KIX": ColoInfo("KIX", "大阪", "日本", "JP"),
    "FUK": ColoInfo("FUK", "福冈", "日本", "JP"),
    "OKA": ColoInfo("OKA", "冲绳", "日本", "JP"),
    "ICN": ColoInfo("ICN", "首尔", "韩国", "KR"),

    # 美国
    "LAX": ColoInfo("LAX", "洛杉矶", "美国", "US"),
    "SJC": ColoInfo("SJC", "圣何塞", "美国", "US"),
    "SFO": ColoInfo("SFO", "旧金山", "美国", "US"),
    "SEA": ColoInfo("SEA", "西雅图", "美国", "US"),
    "PDX": ColoInfo("PDX", "波特兰", "美国", "US"),
    "SAN": ColoInfo("SAN", "圣地亚哥", "美国", "US"),
    "SMF": ColoInfo("SMF", "萨克拉门托", "美国", "US"),
    "LAS": ColoInfo("LAS", "拉斯维加斯", "美国", "US"),
    "PHX": ColoInfo("PHX", "菲尼克斯", "美国", "US"),
    "SLC": ColoInfo("SLC", "盐湖城", "美国", "US"),
    "DEN": ColoInfo("DEN", "丹佛", "美国", "US"),
    "DFW": ColoInfo("DFW", "达拉斯", "美国", "US"),
    "IAH": ColoInfo("IAH", "休斯顿", "美国", "US"),
    "AUS": ColoInfo("AUS", "奥斯汀", "美国", "US"),
    "ORD": ColoInfo("ORD", "芝加哥", "美国", "US"),
    "MSP": ColoInfo("MSP", "明尼阿波利斯", "美国", "US"),
    "DTW": ColoInfo("DTW", "底特律", "美国", "US"),
    "MCI": ColoInfo("MCI", "堪萨斯城", "美国", "US"),
    "STL": ColoInfo("STL", "圣路易斯", "美国", "US"),
    "EWR": ColoInfo("EWR", "纽瓦克", "美国", "US"),
    "JFK": ColoInfo("JFK", "纽约", "美国", "US"),
    "BOS": ColoInfo("BOS", "波士顿", "美国", "US"),
    "PHL": ColoInfo("PHL", "费城", "美国", "US"),
    "IAD": ColoInfo("IAD", "阿什本", "美国", "US"),
    "ATL": ColoInfo("ATL", "亚特兰大", "美国", "US"),
    "MIA": ColoInfo("MIA", "迈阿密", "美国", "US"),
    "TPA": ColoInfo("TPA", "坦帕", "美国", "US"),
    "CLT": ColoInfo("CLT", "夏洛特", "美国", "US"),
    "BNA": ColoInfo("BNA", "纳什维尔", "美国", "US"),
    "HNL": ColoInfo("HNL", "檀香山", "美国", "US"),
    "ANC": ColoInfo("ANC", "安克雷奇", "美国", "US"),
    "GUM": ColoInfo("GUM", "关岛", "美国", "US"),

    # 加拿大
    "YYZ": ColoInfo("YYZ", "多伦多", "加拿大", "CA"),
    "YVR": ColoInfo("YVR", "温哥华", "加拿大", "CA"),
    "YUL": ColoInfo("YUL", "蒙特利尔", "加拿大", "CA"),
    "YYC": ColoInfo("YYC", "卡尔加里", "加拿大", "CA"),
    "YOW": ColoInfo("YOW", "渥太华", "加拿大", "CA"),
    "YWG": ColoInfo("YWG", "温尼伯", "加拿大", "CA"),

    # 欧洲
    "FRA": ColoInfo("FRA", "法兰克福", "德国", "DE"),
    "DUS": ColoInfo("DUS", "杜塞尔多夫", "德国", "DE"),
    "MUC": ColoInfo("MUC", "慕尼黑", "德国", "DE"),
    "HAM": ColoInfo("HAM", "汉堡", "德国", "DE"),
    "TXL": ColoInfo("TXL", "柏林", "德国", "DE"),
    "BER": ColoInfo("BER", "柏林", "德国", "DE"),
    "STR": ColoInfo("STR", "斯图加特", "德国", "DE"),
    "LHR": ColoInfo("LHR", "伦敦", "英国", "GB"),
    "MAN": ColoInfo("MAN", "曼彻斯特", "英国", "GB"),
    "EDI": ColoInfo("EDI", "爱丁堡", "英国", "GB"),
    "AMS": ColoInfo("AMS", "阿姆斯特丹", "荷兰", "NL"),
    "CDG": ColoInfo("CDG", "巴黎", "法国", "FR"),
    "MRS": ColoInfo("MRS", "马赛", "法国", "FR"),
    "LYS": ColoInfo("LYS", "里昂", "法国", "FR"),
    "MAD": ColoInfo("MAD", "马德里", "西班牙", "ES"),
    "BCN": ColoInfo("BCN", "巴塞罗那", "西班牙", "ES"),
    "MXP": ColoInfo("MXP", "米兰", "意大利", "IT"),
    "FCO": ColoInfo("FCO", "罗马", "意大利", "IT"),
    "ZRH": ColoInfo("ZRH", "苏黎世", "瑞士", "CH"),
    "GVA": ColoInfo("GVA", "日内瓦", "瑞士", "CH"),
    "ARN": ColoInfo("ARN", "斯德哥尔摩", "瑞典", "SE"),
    "GOT": ColoInfo("GOT", "哥德堡", "瑞典", "SE"),
    "CPH": ColoInfo("CPH", "哥本哈根", "丹麦", "DK"),
    "OSL": ColoInfo("OSL", "奥斯陆", "挪威", "NO"),
    "HEL": ColoInfo("HEL", "赫尔辛基", "芬兰", "FI"),
    "WAW": ColoInfo("WAW", "华沙", "波兰", "PL"),
    "VIE": ColoInfo("VIE", "维也纳", "奥地利", "AT"),
    "PRG": ColoInfo("PRG", "布拉格", "捷克", "CZ"),
    "BRU": ColoInfo("BRU", "布鲁塞尔", "比利时", "BE"),
    "DUB": ColoInfo("DUB", "都柏林", "爱尔兰", "IE"),
    "LIS": ColoInfo("LIS", "里斯本", "葡萄牙", "PT"),
    "ATH": ColoInfo("ATH", "雅典", "希腊", "GR"),
    "IST": ColoInfo("IST", "伊斯坦布尔", "土耳其", "TR"),
    "OTP": ColoInfo("OTP", "布加勒斯特", "罗马尼亚", "RO"),
    "SOF": ColoInfo("SOF", "索非亚", "保加利亚", "BG"),
    "BUD": ColoInfo("BUD", "布达佩斯", "匈牙利", "HU"),
    "LUX": ColoInfo("LUX", "卢森堡", "卢森堡", "LU"),
    "DME": ColoInfo("DME", "莫斯科", "俄罗斯", "RU"),
    "LED": ColoInfo("LED", "圣彼得堡", "俄罗斯", "RU"),

    # 大洋洲
    "SYD": ColoInfo("SYD", "悉尼", "澳大利亚", "AU"),
    "MEL": ColoInfo("MEL", "墨尔本", "澳大利亚", "AU"),
    "BNE": ColoInfo("BNE", "布里斯班", "澳大利亚", "AU"),
    "PER": ColoInfo("PER", "珀斯", "澳大利亚", "AU"),
    "ADL": ColoInfo("ADL", "阿德莱德", "澳大利亚", "AU"),
    "AKL": ColoInfo("AKL", "奥克兰", "新西兰", "NZ"),

    # 南亚 & 中东 & 南美 & 非洲
    "BOM": ColoInfo("BOM", "孟买", "印度", "IN"),
    "DEL": ColoInfo("DEL", "新德里", "印度", "IN"),
    "MAA": ColoInfo("MAA", "金奈", "印度", "IN"),
    "BLR": ColoInfo("BLR", "班加罗尔", "印度", "IN"),
    "HYD": ColoInfo("HYD", "海得拉巴", "印度", "IN"),
    "CCU": ColoInfo("CCU", "加尔各答", "印度", "IN"),
    "DXB": ColoInfo("DXB", "迪拜", "阿联酋", "AE"),
    "DOH": ColoInfo("DOH", "多哈", "卡塔尔", "QA"),
    "RUH": ColoInfo("RUH", "利雅得", "沙特", "SA"),
    "GRU": ColoInfo("GRU", "圣保罗", "巴西", "BR"),
    "GIG": ColoInfo("GIG", "里约热内卢", "巴西", "BR"),
    "EZE": ColoInfo("EZE", "布宜诺斯艾利斯", "阿根廷", "AR"),
    "SCL": ColoInfo("SCL", "圣地亚哥", "智利", "CL"),
    "BOG": ColoInfo("BOG", "波哥大", "哥伦比亚", "CO"),
    "MEX": ColoInfo("MEX", "墨西哥城", "墨西哥", "MX"),
    "JNB": ColoInfo("JNB", "约翰内斯堡", "南非", "ZA"),
    "CPT": ColoInfo("CPT", "开普敦", "南非", "ZA"),
}


# 快捷地区预设（用于 GUI 一键按钮）
REGION_PRESETS: list[tuple[str, str]] = [
    ("全部地区", ""),
    ("新加坡", "SIN"),
    ("香港", "HKG"),
    ("日本", "NRT,HND,KIX,FUK,OKA"),
    ("台湾", "TPE,KHH"),
    ("韩国", "ICN"),
    ("美西", "LAX,SJC,SFO,SEA,PDX,SAN"),
    ("美国", "US"),
    ("欧洲", "FRA,AMS,LHR,CDG,ZRH,MUC,MAD,MXP,ARN"),
    ("东南亚", "SIN,KUL,BKK,CGK,MNL,SGN,HAN"),
]


# 中文/英文别名 -> IATA 三字码列表
REGION_ALIASES: dict[str, list[str]] = {
    "新加坡": ["SIN"],
    "狮城": ["SIN"],
    "SINGAPORE": ["SIN"],
    "SG": ["SIN"],

    "香港": ["HKG"],
    "中国香港": ["HKG"],
    "HONGKONG": ["HKG"],
    "HK": ["HKG"],

    "澳门": ["MFM"],
    "中国澳门": ["MFM"],
    "MO": ["MFM"],

    "台湾": ["TPE", "KHH"],
    "中国台湾": ["TPE", "KHH"],
    "TAIWAN": ["TPE", "KHH"],
    "TW": ["TPE", "KHH"],
    "台北": ["TPE"],
    "高雄": ["KHH"],

    "日本": ["NRT", "HND", "KIX", "FUK", "OKA"],
    "JAPAN": ["NRT", "HND", "KIX", "FUK", "OKA"],
    "JP": ["NRT", "HND", "KIX", "FUK", "OKA"],
    "东京": ["NRT", "HND"],
    "大阪": ["KIX"],
    "福冈": ["FUK"],
    "冲绳": ["OKA"],

    "韩国": ["ICN"],
    "KOREA": ["ICN"],
    "KR": ["ICN"],
    "首尔": ["ICN"],

    "美西": ["LAX", "SJC", "SFO", "SEA", "PDX", "SAN"],
    "美国西海岸": ["LAX", "SJC", "SFO", "SEA", "PDX", "SAN"],
    "洛杉矶": ["LAX"],
    "圣何塞": ["SJC"],
    "旧金山": ["SFO"],
    "西雅图": ["SEA"],
    "纽约": ["EWR", "JFK"],
    "芝加哥": ["ORD"],
    "达拉斯": ["DFW"],
    "阿什本": ["IAD"],
    "迈阿密": ["MIA"],

    "德国": ["FRA", "DUS", "MUC", "HAM", "TXL", "BER", "STR"],
    "法兰克福": ["FRA"],
    "英国": ["LHR", "MAN", "EDI"],
    "伦敦": ["LHR"],
    "荷兰": ["AMS"],
    "阿姆斯特丹": ["AMS"],
    "法国": ["CDG", "MRS", "LYS"],
    "巴黎": ["CDG"],
    "澳大利亚": ["SYD", "MEL", "BNE", "PER", "ADL"],
    "澳洲": ["SYD", "MEL", "BNE", "PER", "ADL"],
    "悉尼": ["SYD"],
    "东南亚": ["SIN", "KUL", "JHB", "BKK", "CGK", "MNL", "SGN", "HAN"],
    "欧洲": [
        "FRA", "DUS", "MUC", "HAM", "TXL", "BER",
        "LHR", "MAN", "EDI", "AMS", "CDG", "MRS",
        "MAD", "BCN", "MXP", "FCO", "ZRH", "GVA",
        "ARN", "CPH", "OSL", "HEL", "WAW", "VIE", "PRG",
    ],
    "亚太": [
        "SIN", "HKG", "MFM", "TPE", "KHH",
        "NRT", "HND", "KIX", "FUK", "OKA", "ICN",
        "KUL", "BKK", "CGK", "MNL", "SGN", "HAN",
        "SYD", "MEL",
    ],
}


def get_colo_label(colo: str) -> str:
    """将三字码转换为友好的中文展示名，例如 '新加坡' 或 '日本 · 东京(成田)'。"""
    code = (colo or "").strip().upper()
    if not code:
        return "未知"
    info = COLO_MAP.get(code)
    if not info:
        return f"未知 ({code})"
    if info.city_zh == info.region_zh:
        return info.city_zh
    return f"{info.region_zh} · {info.city_zh}"


def get_colo_short_name(colo: str) -> str:
    """用于导出节点备注的简短地区名。"""
    code = (colo or "").strip().upper()
    info = COLO_MAP.get(code)
    if not info:
        return code or "UNK"
    return info.city_zh


def parse_region_filter(raw_text: str) -> set[str]:
    """将用户输入解析为大写 IATA 三字码集合。

    支持：
    - IATA 三字码：SIN, HKG, NRT
    - 国家二字码：SG, JP, US, DE
    - 中文地区/城市名：新加坡、香港、日本、美西、法兰克福
    - 多种分隔符：中英文逗号、空格、分号、斜杠、竖线
    留空或输入“全部”则返回空集合（表示不限地区）。
    """
    text = (raw_text or "").strip()
    if not text or text in {"全部", "全部地区", "ALL", "all", "*"}:
        return set()

    tokens = [t.strip() for t in re.split(r"[,，;；/|\s]+", text) if t.strip()]
    result: set[str] = set()

    # 构建按国家二字码、中文国家名、中文城市名反查索引
    by_country: dict[str, list[str]] = {}
    by_region_zh: dict[str, list[str]] = {}
    by_city_zh: dict[str, list[str]] = {}
    for code, info in COLO_MAP.items():
        by_country.setdefault(info.country_code.upper(), []).append(code)
        by_region_zh.setdefault(info.region_zh, []).append(code)
        by_city_zh.setdefault(info.city_zh, []).append(code)

    for token in tokens:
        upper = token.upper()
        if upper in {"ALL", "全部", "全部地区"}:
            return set()

        if token in REGION_ALIASES:
            result.update(REGION_ALIASES[token])
        elif upper in REGION_ALIASES:
            result.update(REGION_ALIASES[upper])
        elif upper in by_country:
            result.update(by_country[upper])
        elif token in by_region_zh:
            result.update(by_region_zh[token])
        elif token in by_city_zh:
            result.update(by_city_zh[token])
        elif re.fullmatch(r"[A-Za-z]{3}", token):
            # 允许用户直接输入未收录的合法三字 IATA 码
            result.add(upper)
        else:
            # 模糊匹配中文城市或国家名（例如输入“东京”或“印度”）
            matched = False
            for code, info in COLO_MAP.items():
                if token in info.city_zh or token in info.region_zh:
                    result.add(code)
                    matched = True
            if not matched and upper.isascii():
                result.add(upper)

    return result


def describe_filter(codes: set[str]) -> str:
    """生成地区筛选条件的可读摘要。"""
    if not codes:
        return "不限制地区（保留全部节点）"
    sorted_codes = sorted(codes)
    if len(sorted_codes) <= 6:
        parts = [f"{c}({get_colo_short_name(c)})" for c in sorted_codes]
        return f"仅筛选 {len(sorted_codes)} 个地区码: " + ", ".join(parts)
    preview = ", ".join(sorted_codes[:6])
    return f"仅筛选 {len(sorted_codes)} 个地区码: {preview} 等"
