"""Cloudflare 优选 IP 测速工具 — Tkinter 桌面图形界面。"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import time
import tkinter as tk
from collections import Counter
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from cf_ips import get_builtin_ips, load_ip_file, sample_ips
from colo_data import (
    REGION_PRESETS,
    describe_filter,
    get_colo_short_name,
    parse_region_filter,
)
from settings_store import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_SETTINGS,
    load_settings,
    reset_settings,
    save_settings,
)
from tester import (
    CFSpeedTester,
    IPTestResult,
    RunSummary,
    TestConfig,
    export_results_csv,
    export_results_txt,
    test_download_speed,
)


def _enable_windows_dpi_awareness() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


class CFSTApp:
    """桌面版 Cloudflare 优选 IP 测速应用。"""

    def __init__(self, root: tk.Tk, config_path: Path | None = None) -> None:
        self.root = root
        self.config_path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
        self._save_after_id: str | None = None
        self._loading_settings = True

        self.root.title("Cloudflare 优选 IP 测速工具（支持地区码筛选）")
        self.root.geometry("1120x780")
        self.root.minsize(960, 660)

        self.ui_queue: queue.Queue[tuple] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker_thread: threading.Thread | None = None
        self.is_running = False

        # 当前结果状态
        self.displayed_results: list[IPTestResult] = []
        self.all_reachable_results: list[IPTestResult] = []
        self.last_colo_counts: Counter[str] = Counter()
        self.row_by_ip: dict[str, str] = {}
        self.result_by_iid: dict[str, IPTestResult] = {}
        self.sort_state: dict[str, bool] = {}

        # 从本地配置文件读取上次保存的参数（不存在则使用默认值）
        has_saved_config = self.config_path.is_file()
        saved = load_settings(self.config_path)

        # Tkinter 变量
        self.region_var = tk.StringVar(value=saved["region"])
        self.region_preview_var = tk.StringVar()

        self.ip_source_var = tk.StringVar(value=saved["ip_source"])
        self.custom_file_var = tk.StringVar(value=saved["custom_file"])
        self.include_ipv6_var = tk.BooleanVar(value=saved["include_ipv6"])

        self.port_var = tk.StringVar(value=saved["port"])
        self.sample_count_var = tk.StringVar(value=saved["sample_count"])
        self.concurrency_var = tk.StringVar(value=saved["concurrency"])
        self.ping_count_var = tk.StringVar(value=saved["ping_count"])
        self.ping_timeout_var = tk.StringVar(value=saved["ping_timeout"])
        self.max_latency_var = tk.StringVar(value=saved["max_latency"])
        self.max_loss_var = tk.StringVar(value=saved["max_loss"])
        self.download_count_var = tk.StringVar(value=saved["download_count"])
        self.download_duration_var = tk.StringVar(value=saved["download_duration"])
        self.min_speed_var = tk.StringVar(value=saved["min_speed"])
        self.skip_download_var = tk.BooleanVar(value=saved["skip_download"])
        self.download_url_var = tk.StringVar(value=saved["download_url"])
        self.trace_host_var = tk.StringVar(value=saved["trace_host"])

        self._setting_vars: dict[str, tk.Variable] = {
            "region": self.region_var,
            "ip_source": self.ip_source_var,
            "custom_file": self.custom_file_var,
            "include_ipv6": self.include_ipv6_var,
            "port": self.port_var,
            "sample_count": self.sample_count_var,
            "concurrency": self.concurrency_var,
            "ping_count": self.ping_count_var,
            "ping_timeout": self.ping_timeout_var,
            "max_latency": self.max_latency_var,
            "max_loss": self.max_loss_var,
            "download_count": self.download_count_var,
            "download_duration": self.download_duration_var,
            "min_speed": self.min_speed_var,
            "skip_download": self.skip_download_var,
            "download_url": self.download_url_var,
            "trace_host": self.trace_host_var,
        }

        self.stage_var = tk.StringVar(value="就绪：请选择地区码并点击“开始测速”")
        self.colo_dist_var = tk.StringVar(value="本次探测到的地区分布：尚无数据")
        self.progress_var = tk.DoubleVar(value=0.0)

        self._setup_styles()
        self._build_ui()
        self._toggle_ip_source()
        self._update_region_preview()

        self._loading_settings = False
        self.region_var.trace_add("write", lambda *_: self._update_region_preview())
        for var in self._setting_vars.values():
            var.trace_add("write", lambda *_: self._schedule_save_settings())

        if has_saved_config:
            self._append_log("已自动加载上次保存的设置（点击“恢复默认设置”可一键重置）。")

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._poll_queue)

    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "vista" in available:
            style.theme_use("vista")
        elif "clam" in available:
            style.theme_use("clam")

        base_font = ("Microsoft YaHei UI", 9) if sys.platform == "win32" else ("TkDefaultFont", 10)
        bold_font = ("Microsoft YaHei UI", 9, "bold") if sys.platform == "win32" else ("TkDefaultFont", 10, "bold")

        style.configure(".", font=base_font)
        style.configure("TLabelframe.Label", font=bold_font, foreground="#1d4ed8")
        style.configure("Accent.TButton", font=bold_font)
        style.configure("Preset.TButton", padding=(6, 2))
        style.configure("Treeview", rowheight=25, font=base_font)
        style.configure("Treeview.Heading", font=bold_font)

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=10)
        container.pack(fill=tk.BOTH, expand=True)

        # 1. 地区码筛选区域
        region_frame = ttk.LabelFrame(container, text="1. 地区码筛选（支持中文地区名 / 国家码 / IATA 三字码）", padding=(10, 8))
        region_frame.pack(fill=tk.X, pady=(0, 8))

        preset_row = ttk.Frame(region_frame)
        preset_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(preset_row, text="快捷选择：").pack(side=tk.LEFT, padx=(0, 4))
        for label, value in REGION_PRESETS:
            btn = ttk.Button(
                preset_row,
                text=label,
                style="Preset.TButton",
                command=lambda v=value: self._apply_preset(v),
            )
            btn.pack(side=tk.LEFT, padx=2)

        input_row = ttk.Frame(region_frame)
        input_row.pack(fill=tk.X)
        ttk.Label(input_row, text="地区筛选条件：").pack(side=tk.LEFT)
        region_entry = ttk.Entry(input_row, textvariable=self.region_var, width=38)
        region_entry.pack(side=tk.LEFT, padx=(4, 10))
        ttk.Label(
            input_row,
            textvariable=self.region_preview_var,
            foreground="#0f766e",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # 2. IP 来源与测速参数
        config_frame = ttk.LabelFrame(container, text="2. IP 来源与测速参数", padding=(10, 8))
        config_frame.pack(fill=tk.X, pady=(0, 8))

        # IP 来源行
        src_row = ttk.Frame(config_frame)
        src_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(src_row, text="IP 来源：").pack(side=tk.LEFT)
        ttk.Radiobutton(
            src_row,
            text="内置 Cloudflare 官方段",
            variable=self.ip_source_var,
            value="builtin",
            command=self._toggle_ip_source,
        ).pack(side=tk.LEFT, padx=(4, 8))
        ttk.Checkbutton(
            src_row,
            text="包含 IPv6",
            variable=self.include_ipv6_var,
        ).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(
            src_row,
            text="自定义 IP/CIDR 文件",
            variable=self.ip_source_var,
            value="file",
            command=self._toggle_ip_source,
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.file_entry = ttk.Entry(src_row, textvariable=self.custom_file_var, width=32, state="disabled")
        self.file_entry.pack(side=tk.LEFT, padx=(0, 4), fill=tk.X, expand=True)
        self.browse_btn = ttk.Button(src_row, text="选择文件...", command=self._browse_ip_file, state="disabled")
        self.browse_btn.pack(side=tk.LEFT)

        # 参数网格
        grid = ttk.Frame(config_frame)
        grid.pack(fill=tk.X, pady=(2, 4))

        params_row1 = [
            ("端口:", self.port_var, 7),
            ("采样 IP 数 (0=全部):", self.sample_count_var, 7),
            ("并发线程:", self.concurrency_var, 7),
            ("延迟探测次数:", self.ping_count_var, 6),
            ("单次超时(s):", self.ping_timeout_var, 6),
            ("延迟上限(ms):", self.max_latency_var, 7),
        ]
        for col, (lbl, var, width) in enumerate(params_row1):
            ttk.Label(grid, text=lbl).grid(row=0, column=col * 2, sticky=tk.W, padx=(0 if col == 0 else 10, 3), pady=2)
            ttk.Entry(grid, textvariable=var, width=width).grid(row=0, column=col * 2 + 1, sticky=tk.W, pady=2)

        params_row2 = [
            ("最大丢包(%):", self.max_loss_var, 7),
            ("下载测速数:", self.download_count_var, 7),
            ("单IP测速(s):", self.download_duration_var, 7),
            ("最低速度(MB/s):", self.min_speed_var, 6),
        ]
        for col, (lbl, var, width) in enumerate(params_row2):
            ttk.Label(grid, text=lbl).grid(row=1, column=col * 2, sticky=tk.W, padx=(0 if col == 0 else 10, 3), pady=2)
            ttk.Entry(grid, textvariable=var, width=width).grid(row=1, column=col * 2 + 1, sticky=tk.W, pady=2)

        ttk.Checkbutton(
            grid,
            text="仅测延迟与地区码（跳过下载测速）",
            variable=self.skip_download_var,
        ).grid(row=1, column=8, columnspan=4, sticky=tk.W, padx=(12, 0), pady=2)

        url_row = ttk.Frame(config_frame)
        url_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(url_row, text="测速 URL：").pack(side=tk.LEFT)
        ttk.Entry(url_row, textvariable=self.download_url_var, width=54).pack(side=tk.LEFT, padx=(4, 12), fill=tk.X, expand=True)
        ttk.Label(url_row, text="Trace Host：").pack(side=tk.LEFT)
        ttk.Entry(url_row, textvariable=self.trace_host_var, width=24).pack(side=tk.LEFT, padx=(4, 0))

        # 3. 操作栏与进度条
        action_frame = ttk.Frame(container)
        action_frame.pack(fill=tk.X, pady=(0, 6))

        self.start_btn = ttk.Button(action_frame, text="▶ 开始测速", style="Accent.TButton", command=self._start_test)
        self.start_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.stop_btn = ttk.Button(action_frame, text="■ 停止", command=self._stop_test, state="disabled")
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 12))

        self.refilter_btn = ttk.Button(action_frame, text="按当前地区过滤已有结果", command=self._refilter_existing)
        self.refilter_btn.pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(action_frame, text="导出 CSV", command=self._export_csv).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_frame, text="导出 TXT (节点格式)", command=self._export_txt).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_frame, text="复制选中 IP", command=self._copy_selected_ip).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(action_frame, text="恢复默认设置", command=self.reset_to_defaults).pack(side=tk.RIGHT)

        status_frame = ttk.Frame(container)
        status_frame.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(status_frame, textvariable=self.stage_var).pack(side=tk.TOP, anchor=tk.W)
        self.progressbar = ttk.Progressbar(
            status_frame,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.progressbar.pack(fill=tk.X, pady=(3, 3))
        ttk.Label(
            status_frame,
            textvariable=self.colo_dist_var,
            foreground="#475569",
        ).pack(side=tk.TOP, anchor=tk.W)

        # 4. 可拖拽分隔的结果表格与日志区
        paned = ttk.PanedWindow(container, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)

        # 结果表
        table_frame = ttk.Frame(paned)
        columns = ("rank", "ip", "port", "colo", "region", "latency", "loss", "speed", "status")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="extended")

        headers = [
            ("rank", "排名", 52, tk.CENTER),
            ("ip", "IP 地址", 160, tk.W),
            ("port", "端口", 60, tk.CENTER),
            ("colo", "地区码", 74, tk.CENTER),
            ("region", "地区名称", 150, tk.W),
            ("latency", "平均延迟 (ms)", 110, tk.E),
            ("loss", "丢包率", 76, tk.E),
            ("speed", "下载速度 (MB/s)", 125, tk.E),
            ("status", "状态", 140, tk.W),
        ]
        for col_id, title, width, anchor in headers:
            self.tree.heading(col_id, text=title, command=lambda c=col_id: self._sort_by_column(c))
            self.tree.column(col_id, width=width, anchor=anchor, stretch=(col_id in {"ip", "region", "status"}))

        self.tree.tag_configure("fast", background="#ecfdf5")
        self.tree.tag_configure("testing", background="#eff6ff")
        self.tree.tag_configure("warn", background="#fff7ed")
        self.tree.tag_configure("even", background="#f8fafc")

        vsb = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        vsb.grid(row=0, column=1, sticky=tk.NS)
        hsb.grid(row=1, column=0, sticky=tk.EW)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        # 右键菜单
        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="复制 IP", command=self._copy_selected_ip)
        self.context_menu.add_command(label="复制节点格式 (IP:端口#地区-速度)", command=self._copy_selected_nodes)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="仅筛选此行地区码", command=self._filter_by_selected_colo)
        self.context_menu.add_command(label="对该 IP 单独重新测速", command=self._retest_selected_ip)
        self.tree.bind("<Button-3>", self._show_context_menu)

        paned.add(table_frame, weight=4)

        # 日志区
        log_frame = ttk.LabelFrame(paned, text="运行日志", padding=4)
        self.log_text = tk.Text(log_frame, height=6, state="disabled", wrap=tk.WORD, bg="#0f172a", fg="#e2e8f0", font=("Consolas", 9))
        log_vsb = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_vsb.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_vsb.pack(side=tk.RIGHT, fill=tk.Y)
        paned.add(log_frame, weight=1)

    # ---- 配置持久化与恢复默认 ----

    def _collect_settings(self) -> dict:
        return {key: var.get() for key, var in self._setting_vars.items()}

    def _save_settings_now(self) -> None:
        if self._save_after_id is not None:
            try:
                self.root.after_cancel(self._save_after_id)
            except Exception:
                pass
            self._save_after_id = None
        save_settings(self._collect_settings(), path=self.config_path)

    def _schedule_save_settings(self) -> None:
        if self._loading_settings:
            return
        if self._save_after_id is not None:
            try:
                self.root.after_cancel(self._save_after_id)
            except Exception:
                pass
        self._save_after_id = self.root.after(350, self._save_settings_now)

    def reset_to_defaults(self, confirm: bool = True) -> bool:
        """恢复所有参数和 IP 来源为默认值并立即保存。"""
        if confirm:
            ok = messagebox.askyesno(
                "恢复默认设置",
                "确定要将地区筛选、IP 来源和所有测速参数恢复为默认值吗？",
            )
            if not ok:
                return False

        defaults = reset_settings(path=self.config_path)
        self._loading_settings = True
        try:
            for key, var in self._setting_vars.items():
                var.set(defaults[key])
            self._toggle_ip_source()
            self._update_region_preview()
        finally:
            self._loading_settings = False

        self._save_settings_now()
        self._append_log("已恢复全部设置为默认值。")
        return True

    # ---- 地区与参数辅助 ----

    def _apply_preset(self, value: str) -> None:
        self.region_var.set(value)
        self._save_settings_now()

    def _update_region_preview(self) -> None:
        codes = parse_region_filter(self.region_var.get())
        self.region_preview_var.set(describe_filter(codes))

    def _toggle_ip_source(self) -> None:
        is_file = self.ip_source_var.get() == "file"
        state = "normal" if is_file else "disabled"
        self.file_entry.configure(state=state)
        self.browse_btn.configure(state=state)
        if not self._loading_settings:
            self._save_settings_now()

    def _browse_ip_file(self) -> None:
        current = self.custom_file_var.get().strip()
        initial_dir: str | None = None
        if current:
            parent = Path(current).parent
            if parent.is_dir():
                initial_dir = str(parent)
        path = filedialog.askopenfilename(
            title="选择自定义 IP / CIDR 文件",
            initialdir=initial_dir,
            filetypes=[("文本 / CSV 文件", "*.txt *.csv"), ("所有文件", "*.*")],
        )
        if path:
            self.custom_file_var.set(path)
            self._save_settings_now()
            self._append_log(f"已选择并记住自定义 IP 文件：{path}")

    def _append_log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, f"[{ts}] {message}\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def _parse_config_and_ips(self) -> tuple[TestConfig, list[str]] | None:
        try:
            port = int(self.port_var.get().strip())
            sample_count = int(self.sample_count_var.get().strip())
            concurrency = int(self.concurrency_var.get().strip())
            ping_count = int(self.ping_count_var.get().strip())
            ping_timeout = float(self.ping_timeout_var.get().strip())
            max_latency = float(self.max_latency_var.get().strip())
            max_loss_pct = float(self.max_loss_var.get().strip())
            download_count = int(self.download_count_var.get().strip())
            download_duration = float(self.download_duration_var.get().strip())
            min_speed = float(self.min_speed_var.get().strip())
        except ValueError:
            messagebox.showerror("参数错误", "请确认端口、采样数、线程数、延迟、丢包率、时长等均为有效数字。")
            return None

        if not (1 <= port <= 65535):
            messagebox.showerror("参数错误", "端口范围应为 1 ~ 65535。")
            return None
        if concurrency < 1 or ping_count < 1 or ping_timeout <= 0:
            messagebox.showerror("参数错误", "并发线程数、延迟测试次数与超时时间必须大于 0。")
            return None
        if not (0 <= max_loss_pct <= 100):
            messagebox.showerror("参数错误", "最大丢包率应在 0 ~ 100 之间。")
            return None

        target_colos = parse_region_filter(self.region_var.get())
        download_url = self.download_url_var.get().strip()
        trace_host = self.trace_host_var.get().strip() or "speed.cloudflare.com"

        # 加载 IP 列表
        if self.ip_source_var.get() == "file":
            file_path = self.custom_file_var.get().strip()
            if not file_path or not Path(file_path).is_file():
                messagebox.showerror("文件无效", "请先选择一个有效的自定义 IP / CIDR 文件。")
                return None
            singles, networks = load_ip_file(file_path)
            ips = sample_ips(singles, networks, max_count=sample_count)
            if not ips:
                messagebox.showerror("文件为空", "未从所选文件中解析到任何有效的 IP 或 CIDR 网段。")
                return None
        else:
            ips = get_builtin_ips(
                include_ipv6=self.include_ipv6_var.get(),
                max_count=sample_count,
            )

        cfg = TestConfig(
            port=port,
            ping_count=ping_count,
            ping_timeout=ping_timeout,
            max_latency_ms=max_latency,
            max_loss_rate=max_loss_pct / 100.0,
            concurrency=concurrency,
            target_colos=target_colos,
            trace_host=trace_host,
            download_url=download_url,
            download_count=download_count,
            download_duration=download_duration,
            min_speed_mbs=min_speed,
            skip_download=self.skip_download_var.get(),
            use_tls=(port != 80),
        )
        return cfg, ips

    # ---- 测速控制 ----

    def _start_test(self) -> None:
        if self.is_running:
            return
        parsed = self._parse_config_and_ips()
        if parsed is None:
            return
        self._save_settings_now()
        cfg, ips = parsed

        self.is_running = True
        self.stop_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.refilter_btn.configure(state="disabled")
        self.progress_var.set(0.0)
        self.colo_dist_var.set("本次探测到的地区分布：扫描中...")

        self._clear_table()
        self.displayed_results = []
        self.all_reachable_results = []
        self.last_colo_counts = Counter()

        self._append_log(
            f"准备就绪：共生成 {len(ips)} 个待测 IP，筛选条件 -> {describe_filter(cfg.target_colos)}"
        )

        self.worker_thread = threading.Thread(
            target=self._run_worker,
            args=(cfg, ips),
            daemon=True,
        )
        self.worker_thread.start()

    def _stop_test(self) -> None:
        if self.is_running:
            self.stop_event.set()
            self.stage_var.set("正在停止测速，请稍候...")
            self._append_log("收到停止指令，正在安全结束任务...")

    def _run_worker(self, cfg: TestConfig, ips: list[str]) -> None:
        def on_log(msg: str) -> None:
            self.ui_queue.put(("log", msg))

        def on_stage(stage: str) -> None:
            self.ui_queue.put(("stage", stage))

        def on_probe(scanned: int, total: int, res: IPTestResult, counts: Counter[str], matched_cnt: int) -> None:
            self.ui_queue.put(("probe", scanned, total, res, counts.copy(), matched_cnt))

        def on_dl_start(idx: int, total_dl: int, item: IPTestResult) -> None:
            self.ui_queue.put(("dl_start", idx, total_dl, item))

        def on_dl_progress(item: IPTestResult, speed: float, nbytes: int, elapsed: float) -> None:
            self.ui_queue.put(("dl_progress", item, speed, nbytes, elapsed))

        def on_dl_done(idx: int, total_dl: int, item: IPTestResult) -> None:
            self.ui_queue.put(("dl_done", idx, total_dl, item))

        try:
            tester = CFSpeedTester(
                config=cfg,
                stop_event=self.stop_event,
                on_log=on_log,
                on_stage=on_stage,
                on_probe_progress=on_probe,
                on_download_start=on_dl_start,
                on_download_progress=on_dl_progress,
                on_download_done=on_dl_done,
            )
            summary = tester.run(ips)
            self.ui_queue.put(("done", summary))
        except Exception as exc:
            self.ui_queue.put(("error", str(exc)))

    def _poll_queue(self) -> None:
        processed = 0
        try:
            while processed < 80:
                event = self.ui_queue.get_nowait()
                processed += 1
                kind = event[0]

                if kind == "log":
                    self._append_log(event[1])

                elif kind == "stage":
                    self.stage_var.set(event[1])

                elif kind == "probe":
                    _, scanned, total, res, counts, matched_cnt = event
                    pct = (scanned / max(total, 1)) * 100.0
                    self.progress_var.set(pct)
                    self.last_colo_counts = counts
                    self.stage_var.set(
                        f"阶段 1/2：探测延迟与地区码 {scanned}/{total} ({pct:.0f}%) | 命中合格节点: {matched_cnt} 个"
                    )
                    self._render_colo_dist(counts)
                    if res.status in {"待测速", "仅测延迟"}:
                        self.displayed_results.append(res)
                        self._upsert_row(res, rank=len(self.displayed_results))

                elif kind == "dl_start":
                    _, idx, total_dl, item = event
                    self.progress_var.set(((idx - 1) / max(total_dl, 1)) * 100.0)
                    self.stage_var.set(
                        f"阶段 2/2：下载测速 ({idx}/{total_dl}) 正在测速 {item.ip} [{item.colo} {get_colo_short_name(item.colo)}]"
                    )
                    self._upsert_row(item, tag="testing")

                elif kind == "dl_progress":
                    _, item, speed, _nbytes, elapsed = event
                    item.download_speed_mbs = speed
                    item.status = f"测速中 ({elapsed:.1f}s)"
                    self._upsert_row(item, tag="testing")

                elif kind == "dl_done":
                    _, idx, total_dl, item = event
                    self.progress_var.set((idx / max(total_dl, 1)) * 100.0)
                    self._upsert_row(item)
                    speed_str = f"{item.download_speed_mbs:.2f} MB/s" if item.download_speed_mbs is not None else "-"
                    self._append_log(
                        f"[{idx}/{total_dl}] {item.ip} ({item.colo} {get_colo_short_name(item.colo)}) "
                        f"延迟 {item.avg_latency_ms:.1f}ms | 丢包 {item.loss_rate * 100:.0f}% | 速度 {speed_str} | {item.status}"
                    )

                elif kind == "done":
                    summary: RunSummary = event[1]
                    self._handle_run_complete(summary)

                elif kind == "single_retest_done":
                    _, item = event
                    self._upsert_row(item)
                    self._append_log(
                        f"单 IP 测速完成：{item.ip} ({item.colo}) -> "
                        f"{item.download_speed_mbs:.2f} MB/s ({item.status})"
                    )

                elif kind == "error":
                    self._append_log(f"发生错误：{event[1]}")
                    self._finish_running_state()
                    messagebox.showerror("运行出错", event[1])
        except queue.Empty:
            pass

        self.root.after(80, self._poll_queue)

    def _render_colo_dist(self, counts: Counter[str]) -> None:
        if not counts:
            self.colo_dist_var.set("本次探测到的地区分布：尚无有效响应")
            return
        top_items = counts.most_common(12)
        parts = [f"{code}({get_colo_short_name(code)}): {cnt}" for code, cnt in top_items]
        extra = f" 等共 {len(counts)} 个地区" if len(counts) > 12 else ""
        self.colo_dist_var.set("本次探测到的地区分布：" + "  ·  ".join(parts) + extra)

    def _handle_run_complete(self, summary: RunSummary) -> None:
        self.all_reachable_results = summary.all_reachable
        self.last_colo_counts = summary.colo_counts
        self._render_colo_dist(summary.colo_counts)
        self.displayed_results = list(summary.final_results)
        self._rebuild_table(self.displayed_results)
        self.progress_var.set(100.0 if not summary.cancelled else self.progress_var.get())
        self._finish_running_state()

        if summary.final_results:
            best = summary.final_results[0]
            best_speed = f"{best.download_speed_mbs:.2f} MB/s" if best.download_speed_mbs is not None else "未测速"
            self._append_log(
                f"任务结束！优选榜首：{best.ip} [{best.colo} {best.region_label}] "
                f"延迟 {best.avg_latency_ms:.1f}ms，速度 {best_speed}。"
            )
        elif not summary.cancelled:
            self._append_log("任务结束，未找到符合全部条件的节点。")

    def _finish_running_state(self) -> None:
        self.is_running = False
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.refilter_btn.configure(state="normal")

    # ---- 表格渲染与二次筛选 ----

    def _clear_table(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.row_by_ip.clear()
        self.result_by_iid.clear()

    def _row_values(self, rank: int, r: IPTestResult) -> tuple:
        speed_text = f"{r.download_speed_mbs:.2f}" if r.download_speed_mbs is not None else "-"
        return (
            rank,
            r.ip,
            r.port,
            r.colo or "-",
            r.region_label,
            f"{r.avg_latency_ms:.1f}",
            f"{r.loss_rate * 100:.0f}%",
            speed_text,
            r.status,
        )

    def _pick_tag(self, r: IPTestResult, rank: int, override: str | None = None) -> tuple[str, ...]:
        if override:
            return (override,)
        if r.download_speed_mbs is not None and r.download_speed_mbs >= 10.0 and r.status == "已完成":
            return ("fast",)
        if "失败" in r.status or "不足" in r.status or "过高" in r.status:
            return ("warn",)
        return ("even",) if rank % 2 == 0 else ()

    def _upsert_row(self, r: IPTestResult, rank: int | None = None, tag: str | None = None) -> None:
        existing_iid = self.row_by_ip.get(r.ip)
        if existing_iid and self.tree.exists(existing_iid):
            cur_vals = self.tree.item(existing_iid, "values")
            cur_rank = int(cur_vals[0]) if cur_vals and str(cur_vals[0]).isdigit() else 1
            use_rank = rank if rank is not None else cur_rank
            self.tree.item(existing_iid, values=self._row_values(use_rank, r), tags=self._pick_tag(r, use_rank, tag))
            self.result_by_iid[existing_iid] = r
        else:
            use_rank = rank if rank is not None else len(self.tree.get_children()) + 1
            iid = self.tree.insert("", tk.END, values=self._row_values(use_rank, r), tags=self._pick_tag(r, use_rank, tag))
            self.row_by_ip[r.ip] = iid
            self.result_by_iid[iid] = r

    def _rebuild_table(self, results: list[IPTestResult]) -> None:
        self._clear_table()
        for idx, r in enumerate(results, start=1):
            self._upsert_row(r, rank=idx)

    def _refilter_existing(self) -> None:
        if not self.all_reachable_results:
            messagebox.showinfo("提示", "当前还没有已探测的结果，请先点击“开始测速”。")
            return
        target_colos = parse_region_filter(self.region_var.get())
        if target_colos:
            filtered = [r for r in self.all_reachable_results if r.colo in target_colos]
        else:
            filtered = list(self.all_reachable_results)
        filtered.sort(
            key=lambda r: (
                -(r.download_speed_mbs if r.download_speed_mbs is not None else -1.0),
                r.loss_rate,
                r.avg_latency_ms,
            )
        )
        self.displayed_results = filtered
        self._rebuild_table(filtered)
        self._append_log(
            f"本地二次筛选完成：{describe_filter(target_colos)} -> 共显示 {len(filtered)} 条记录。"
        )

    def _sort_by_column(self, col: str) -> None:
        if not self.displayed_results:
            return
        desc = self.sort_state.get(col, False)
        self.sort_state[col] = not desc

        key_map = {
            "rank": lambda r: (-(r.download_speed_mbs or -1.0), r.avg_latency_ms),
            "ip": lambda r: r.ip,
            "port": lambda r: r.port,
            "colo": lambda r: r.colo,
            "region": lambda r: r.region_label,
            "latency": lambda r: r.avg_latency_ms,
            "loss": lambda r: r.loss_rate,
            "speed": lambda r: r.download_speed_mbs if r.download_speed_mbs is not None else -1.0,
            "status": lambda r: r.status,
        }
        self.displayed_results.sort(key=key_map[col], reverse=desc)
        self._rebuild_table(self.displayed_results)

    # ---- 右键菜单与导出 ----

    def _show_context_menu(self, event: tk.Event) -> None:
        iid = self.tree.identify_row(event.y)
        if iid:
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.context_menu.tk_popup(event.x_root, event.y_root)

    def _selected_results(self) -> list[IPTestResult]:
        return [
            self.result_by_iid[iid]
            for iid in self.tree.selection()
            if iid in self.result_by_iid
        ]

    def _copy_selected_ip(self) -> None:
        selected = self._selected_results()
        if not selected:
            if self.displayed_results:
                selected = [self.displayed_results[0]]
            else:
                return
        text = "\n".join(r.ip for r in selected)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._append_log(f"已复制 {len(selected)} 个 IP 到剪贴板。")

    def _copy_selected_nodes(self) -> None:
        selected = self._selected_results()
        if not selected:
            return
        text = "\n".join(r.format_node_line() for r in selected)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._append_log(f"已复制 {len(selected)} 条节点格式记录到剪贴板。")

    def _filter_by_selected_colo(self) -> None:
        selected = self._selected_results()
        if not selected or not selected[0].colo:
            return
        self.region_var.set(selected[0].colo)
        if not self.is_running and self.all_reachable_results:
            self._refilter_existing()

    def _retest_selected_ip(self) -> None:
        if self.is_running:
            messagebox.showinfo("提示", "批量测速正在运行中，请等待结束后再单独测速。")
            return
        selected = self._selected_results()
        if not selected:
            return
        item = selected[0]
        download_url = self.download_url_var.get().strip()
        try:
            duration = float(self.download_duration_var.get().strip())
        except ValueError:
            duration = 8.0

        item.status = "单独测速中..."
        self._upsert_row(item, tag="testing")
        self._append_log(f"开始对 {item.ip} ({item.colo}) 单独下载测速...")

        def _worker() -> None:
            def _prog(speed: float, nbytes: int, elapsed: float) -> None:
                self.ui_queue.put(("dl_progress", item, speed, nbytes, elapsed))

            speed, nbytes, err = test_download_speed(
                ip=item.ip,
                port=item.port,
                download_url=download_url,
                duration=duration,
                on_progress=_prog,
            )
            item.download_speed_mbs = speed
            item.downloaded_bytes = nbytes
            item.status = f"测速失败({err[:16]})" if err else "已完成"
            self.ui_queue.put(("single_retest_done", item))

        threading.Thread(target=_worker, daemon=True).start()

    def _export_csv(self) -> None:
        if not self.displayed_results:
            messagebox.showinfo("提示", "暂无可导出的结果。")
            return
        codes = sorted(parse_region_filter(self.region_var.get()))
        suffix = "_".join(codes[:3]) if codes else "ALL"
        default_name = f"cfst_{suffix}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        path = filedialog.asksaveasfilename(
            title="导出 CSV 结果",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV 文件", "*.csv")],
        )
        if path:
            export_results_csv(self.displayed_results, path)
            self._append_log(f"已导出 CSV：{path}")
            messagebox.showinfo("导出成功", f"已保存 {len(self.displayed_results)} 条结果到：\n{path}")

    def _export_txt(self) -> None:
        if not self.displayed_results:
            messagebox.showinfo("提示", "暂无可导出的结果。")
            return
        codes = sorted(parse_region_filter(self.region_var.get()))
        suffix = "_".join(codes[:3]) if codes else "ALL"
        default_name = f"cfst_{suffix}_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        path = filedialog.asksaveasfilename(
            title="导出节点格式 TXT",
            defaultextension=".txt",
            initialfile=default_name,
            filetypes=[("文本文件", "*.txt")],
        )
        if path:
            export_results_txt(self.displayed_results, path)
            self._append_log(f"已导出 TXT：{path}")
            messagebox.showinfo("导出成功", f"已保存 {len(self.displayed_results)} 条节点到：\n{path}")

    def _on_close(self) -> None:
        self._save_settings_now()
        if self.is_running:
            self.stop_event.set()
        self.root.destroy()


def launch_gui() -> None:
    _enable_windows_dpi_awareness()
    root = tk.Tk()
    CFSTApp(root)
    root.mainloop()


if __name__ == "__main__":
    launch_gui()
