# Cloudflare 优选 IP 测速工具（支持地区码筛选）

[![CI](https://github.com/Wyz0327/cfst/actions/workflows/ci.yml/badge.svg)](https://github.com/Wyz0327/cfst/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

基于 Python 标准库（`tkinter` + `ssl` + `socket`）开发的桌面图形界面优选 IP 测速程序，**零第三方依赖**，双击即用。

## 核心功能

1. **精准地区码识别与筛选（Colo 过滤）**
   - 通过向节点直连请求 `/cdn-cgi/trace` 获取 Cloudflare 真实数据中心 IATA 三字码（如 `SIN`、`HKG`、`NRT`、`LAX`）。
   - 支持一键快捷选择：**新加坡 (`SIN`)、香港 (`HKG`)、日本 (`NRT/HND/KIX/FUK/OKA`)、台湾 (`TPE/KHH`)、韩国 (`ICN`)、美西、美国、欧洲、东南亚、全部地区**。
   - 支持自由输入中文地区名、国家二字码或三字码组合（如 `新加坡, 香港`、`SIN,HKG`、`JP`）。
   - **智能短路加速**：第一包识别到非目标地区码时立刻跳过剩余 ping，大幅缩短筛选耗时；同时在界面实时展示本次扫描探测到的全部地区分布，方便了解当前宽带线路路由。
2. **完整测速流程**
   - 阶段 1：高并发探测 TCP 延迟、丢包率与真实地区码，按地区码、延迟上限、最大丢包率过滤。
   - 阶段 2：对筛选出的低延迟目标地区节点逐一进行单线程下载测速（实时显示 MB/s），支持勾选“跳过下载测速”。
3. **灵活的 IP 来源与导出**
   - 内置 Cloudflare 官方全部 IPv4 / IPv6 网段，跨段均匀采样。
   - 支持加载自定义 IP / CIDR 文件（参见 `ip.txt.example`，兼容 `#备注`、`IP:端口`、CSV 首列）。
   - **自动保存配置与一键恢复默认**：你选择的自定义 IP 文件路径、地区码筛选及所有测速参数会自动保存到程序同目录的 `config.json`，下次打开自动加载；界面右侧提供 **“恢复默认设置”** 按钮一键重置。
   - 支持导出 **CSV**（UTF-8 BOM，Excel 双击不乱码）与 **TXT 节点格式**（`IP:端口#地区码-地区名-速度MB/s`）。
   - 结果表格支持点击表头排序、右键复制 IP / 节点格式、右键单独重新测速、按当前地区对已有结果二次筛选。

## 获取与启动

### 方式一：Windows 免安装 `.exe`（推荐，无需安装 Python）

前往 [Releases 页面](https://github.com/Wyz0327/cfst/releases/latest) 下载 `cfst-windows-x64.exe`（或 `cfst-windows-x64.zip` 便携压缩包），双击即可直接运行。

### 方式二：源码运行

环境要求：**Python 3.10+**（无需 `pip install` 任何第三方依赖）。

1. 获取源码：
   ```bash
   git clone https://github.com/Wyz0327/cfst.git
   cd cfst
   ```
   也可以直接点击仓库页面右上角 **Code -> Download ZIP** 下载并解压。

2. 启动程序：
   - **图形界面**：Windows 用户直接双击 `启动测速工具.bat` 或 `cfst_gui.pyw`，或在终端运行：
     ```bash
     python main.py
     ```
   - **命令行模式（可选）**：
     ```bash
     # 仅筛选新加坡 (SIN) 节点，采样 300 个 IP，取延迟最低的前 10 个测速并导出
     python main.py --cli --colo 新加坡 -n 300 -dn 10 -o result_sin.csv --output-txt result_sin.txt

     # 同时筛选新加坡与香港，跳过下载测速
     python main.py --cli --colo SIN,HKG --skip-download

     # 查看全部命令行参数
     python main.py --help
     ```

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `启动测速工具.bat` | Windows 双击启动脚本（无命令行窗口） |
| `cfst_gui.pyw` | Windows 直接双击启动的 Python GUI 入口 |
| `main.py` | 主入口（默认启动 GUI，加 `--cli` 切换命令行模式） |
| `gui.py` | Tkinter 桌面图形界面 |
| `settings_store.py` | 本地配置自动保存与恢复默认（持久化到 `config.json`） |
| `tester.py` | 核心测速引擎（延迟/丢包/Colo 探测、下载测速、CSV/TXT 导出） |
| `colo_data.py` | 全球 Cloudflare IATA 三字码与中文地区/国家别名映射 |
| `cf_ips.py` | 内置 Cloudflare 官方 IP 段与自定义 IP/CIDR 解析采样 |
| `ip.txt.example` | 自定义 IP/CIDR 文件示例 |
| `tests/test_core.py` | 单元测试与模拟端到端测试 |
| `LICENSE` | MIT 开源许可证 |

## 使用建议

- Cloudflare 使用 Anycast 路由，不同地区、不同宽带运营商（电信/联通/移动）能路由到的数据中心不同。如果筛选 `SIN`（新加坡）命中数量较少，可观察界面下方的 **“本次探测到的地区分布”**，适当调大 **采样 IP 数**（如 `500`~`1000`）或导入社区整理的自定义 IP 段文件。
- 测速时建议关闭代理软件的全局/TUN 模式，以保证测出的是本地直连 Cloudflare 节点的真实延迟与带宽。

## 开发与测试

运行全部单元测试（含模拟协议流与 GUI 冒烟测试）：

```bash
python -m unittest discover -s tests -v
```

## 开源协议与声明

- 本项目基于 [MIT License](LICENSE) 开源。
- 本工具仅用于网络连通性、Anycast 路由分析与延迟测速研究，请在遵守当地法律法规及服务提供商条款的前提下合理使用。
