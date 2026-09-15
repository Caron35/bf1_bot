"""BF1 管服管理员监控面板 UI（多页面）。"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from typing import Any

from models import RuntimeStatus
from ui import theme as T
from ui.pages.builtin_rules_page import BuiltinRulesPage
from ui.pages.custom_rules_page import CustomRulesPage
from ui.rule_catalog import RULE_CODE_LABELS
from ui.rules_contract import RulesBackend
from ui.rules_mock_backend import MockRulesBackend


PAGE_OVERVIEW = "overview"
PAGE_MONITOR = "monitor"
PAGE_RULES = "rules"
PAGE_CUSTOM = "custom"
PAGE_LOGS = "logs"

PAGE_LABELS: dict[str, str] = {
    PAGE_OVERVIEW: "总览",
    PAGE_MONITOR: "监测详情",
    PAGE_RULES: "规则一览",
    PAGE_CUSTOM: "自定义规则",
    PAGE_LOGS: "系统日志",
}


class AdminPanelView:
    """管服监控面板：支持页面切换，预留自定义规则页。"""

    def __init__(
        self,
        root: tk.Tk,
        width: int = 820,
        height: int = 680,
        rules_backend: RulesBackend | None = None,
    ) -> None:
        self._root = root
        self._width = width
        self._height = height
        self._rules_backend = rules_backend or MockRulesBackend()
        self._current_page = PAGE_OVERVIEW

        self._nav_buttons: dict[str, tk.Label] = {}
        self._page_frames: dict[str, tk.Frame] = {}

        # 总览页控件
        self._metric_values: dict[str, tk.Label] = {}
        self._player_values: dict[str, tk.Label] = {}
        self._alert_frame: tk.Frame | None = None
        self._alert_icon: tk.Label | None = None
        self._alert_title: tk.Label | None = None
        self._alert_detail: tk.Label | None = None
        self._task_label: tk.Label | None = None
        self._overview_log_text: tk.Text | None = None

        # 共享
        self._heartbeat_label: tk.Label | None = None
        self._clock_label: tk.Label | None = None
        self._updated_label: tk.Label | None = None
        self._log_text: tk.Text | None = None

        # 详情页
        self._monitor_text: tk.Text | None = None

        self._status_label: tk.Label | None = None

        self._build_window()
        self._build_shell()

    def _build_window(self) -> None:
        root = self._root
        root.title("BF1 管服监控面板")
        root.configure(bg=T.BG_ROOT)
        root.minsize(760, 600)
        root.geometry(f"{self._width}x{self._height}")

        screen_w = root.winfo_screenwidth()
        x = max(20, screen_w - self._width - 24)
        y = 24
        root.geometry(f"{self._width}x{self._height}+{x}+{y}")

    def _build_shell(self) -> None:
        root = self._root
        self._build_header(root)
        self._build_nav(root)

        self._content_host = tk.Frame(root, bg=T.BG_ROOT)
        self._content_host.pack(
            fill="both",
            expand=True,
            padx=12,
            pady=(0, 8),
        )

        self._build_overview_page()
        self._build_monitor_page()
        self._build_rules_page()
        self._build_custom_page()
        self._build_logs_page()
        self._build_footer(root)

        self.show_page(PAGE_OVERVIEW)

    def show_page(self, page_id: str) -> None:
        if page_id not in self._page_frames:
            return

        for frame in self._page_frames.values():
            frame.pack_forget()

        self._page_frames[page_id].pack(
            fill="both",
            expand=True,
        )
        self._current_page = page_id
        self._refresh_nav_styles()

    def _refresh_nav_styles(self) -> None:
        for page_id, button in self._nav_buttons.items():
            active = page_id == self._current_page
            button.configure(
                bg=T.BG_CARD_ALT if active else T.BG_HEADER,
                fg=T.FG_TITLE if active else T.FG_MUTED,
            )

    def _build_header(self, parent: tk.Misc) -> None:
        header = tk.Frame(
            parent,
            bg=T.BG_HEADER,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        header.pack(fill="x", padx=12, pady=(12, 6))

        left = tk.Frame(header, bg=T.BG_HEADER)
        left.pack(side="left", padx=14, pady=10)

        tk.Label(
            left,
            text="BF1 管服监控面板",
            bg=T.BG_HEADER,
            fg=T.FG_TITLE,
            font=T.FONT_TITLE,
            anchor="w",
        ).pack(anchor="w")

        tk.Label(
            left,
            text="观战违规检测 · 管理员监控视图",
            bg=T.BG_HEADER,
            fg=T.FG_MUTED,
            font=T.FONT_SUBTITLE,
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg=T.BG_HEADER)
        right.pack(side="right", padx=14, pady=10)

        self._heartbeat_label = tk.Label(
            right,
            text="● 实时监控中",
            bg=T.BG_HEADER,
            fg=T.COLOR_OK,
            font=T.FONT_EMPHASIS,
            anchor="e",
        )
        self._heartbeat_label.pack(anchor="e")

        self._clock_label = tk.Label(
            right,
            text="00:00:00",
            bg=T.BG_HEADER,
            fg=T.FG_TEXT,
            font=("Consolas", 11),
            anchor="e",
        )
        self._clock_label.pack(anchor="e", pady=(4, 0))

    def _build_nav(self, parent: tk.Misc) -> None:
        nav = tk.Frame(parent, bg=T.BG_ROOT)
        nav.pack(fill="x", padx=12, pady=(0, 6))

        for page_id, label in PAGE_LABELS.items():
            btn = tk.Label(
                nav,
                text=label,
                bg=T.BG_HEADER,
                fg=T.FG_MUTED,
                font=T.FONT_EMPHASIS,
                padx=14,
                pady=8,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 6))
            btn.bind(
                "<Button-1>",
                lambda _e, pid=page_id: self.show_page(pid),
            )
            self._nav_buttons[page_id] = btn

    def _build_overview_page(self) -> None:
        page = tk.Frame(self._content_host, bg=T.BG_ROOT)
        self._page_frames[PAGE_OVERVIEW] = page

        self._build_runtime_strip(page)
        self._build_metrics_row(page)
        self._build_player_section(page)
        self._build_alert_section(page)
        self._build_task_section(page)

        tk.Label(
            page,
            text="最近日志",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_CARD_TITLE,
            anchor="w",
        ).pack(fill="x", padx=2, pady=(4, 2))

        log_wrap = tk.Frame(
            page,
            bg=T.BG_INPUT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        log_wrap.pack(fill="both", expand=True)

        self._overview_log_text = tk.Text(
            log_wrap,
            height=5,
            bg=T.BG_INPUT,
            fg=T.FG_MUTED,
            font=T.FONT_LOG,
            relief="flat",
            highlightthickness=0,
            borderwidth=0,
            wrap="none",
            cursor="arrow",
        )
        self._overview_log_text.pack(
            fill="both",
            expand=True,
            padx=8,
            pady=8,
        )
        self._overview_log_text.configure(state="disabled")
        for tag, color in T.LOG_LEVEL_COLORS.items():
            self._overview_log_text.tag_configure(
                tag,
                foreground=color,
            )

    def _build_runtime_strip(self, parent: tk.Misc) -> None:
        strip = tk.Frame(
            parent,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        strip.pack(fill="x", pady=(0, 8))

        inner = tk.Frame(strip, bg=T.BG_CARD)
        inner.pack(fill="x", padx=12, pady=8)

        self._runtime_labels: dict[str, tk.Label] = {}
        keys = ("mode", "signal", "queue", "state")
        for index, key in enumerate(keys):
            cell = tk.Frame(inner, bg=T.BG_CARD)
            cell.grid(row=0, column=index, sticky="nsew", padx=4)
            inner.columnconfigure(index, weight=1)

            tk.Label(
                cell,
                text={
                    "mode": "运行模式",
                    "signal": "扫描开关",
                    "queue": "分析队列",
                    "state": "游戏状态",
                }[key],
                bg=T.BG_CARD,
                fg=T.FG_MUTED,
                font=T.FONT_METRIC_LABEL,
                anchor="w",
            ).pack(fill="x")

            value = tk.Label(
                cell,
                text="—",
                bg=T.BG_CARD,
                fg=T.FG_TEXT,
                font=T.FONT_BODY,
                anchor="w",
            )
            value.pack(fill="x", pady=(2, 0))
            self._runtime_labels[key] = value

    def _build_metrics_row(self, parent: tk.Misc) -> None:
        row = tk.Frame(parent, bg=T.BG_ROOT)
        row.pack(fill="x", pady=(0, 8))
        for col in range(3):
            row.columnconfigure(col, weight=1)

        cards = (
            ("state", "运行状态", "—"),
            ("map", "当前地图", "—"),
            ("players", "在线玩家", "—"),
        )
        for col, (key, title, default) in enumerate(cards):
            card, value_label = self._create_metric_card(
                row,
                title,
                default,
            )
            card.grid(
                row=0,
                column=col,
                sticky="nsew",
                padx=(0 if col == 0 else 4, 0 if col == 2 else 4),
            )
            self._metric_values[key] = value_label

    def _build_player_section(self, parent: tk.Misc) -> None:
        section = self._create_section(parent, "当前观战玩家")
        grid = tk.Frame(section, bg=T.BG_CARD)
        grid.pack(fill="x", padx=14, pady=(0, 12))

        fields = (
            ("player_id", "玩家 ID"),
            ("kills", "击杀"),
            ("deaths", "死亡"),
            ("kd", "KD"),
            ("weapon", "主武器"),
            ("secondary", "副武器"),
            ("gadget1", "配备 1"),
            ("gadget2", "配备 2"),
            ("vehicle", "载具"),
            ("objective", "争夺据点"),
        )

        for index, (key, title) in enumerate(fields):
            row = index // 5
            col = index % 5
            cell = tk.Frame(
                grid,
                bg=T.BG_CARD_ALT,
                padx=10,
                pady=8,
            )
            cell.grid(row=row, column=col, sticky="nsew", padx=3, pady=3)
            grid.columnconfigure(col, weight=1)

            tk.Label(
                cell,
                text=title,
                bg=T.BG_CARD_ALT,
                fg=T.FG_MUTED,
                font=T.FONT_METRIC_LABEL,
                anchor="w",
            ).pack(fill="x")

            value = tk.Label(
                cell,
                text="—",
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                font=T.FONT_BODY,
                anchor="w",
            )
            value.pack(fill="x", pady=(4, 0))
            self._player_values[key] = value

    def _build_alert_section(self, parent: tk.Misc) -> None:
        section = self._create_section(parent, "违规警报")

        self._alert_frame = tk.Frame(
            section,
            bg=T.BG_CARD_ALT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        self._alert_frame.pack(fill="x", padx=14, pady=(0, 8))

        content = tk.Frame(self._alert_frame, bg=T.BG_CARD_ALT)
        content.pack(fill="x", padx=16, pady=12)

        self._alert_icon = tk.Label(
            content,
            text="✓",
            bg=T.BG_CARD_ALT,
            fg=T.COLOR_OK,
            font=("Microsoft YaHei UI", 16, "bold"),
        )
        self._alert_icon.pack(side="left", padx=(0, 12))

        text_col = tk.Frame(content, bg=T.BG_CARD_ALT)
        text_col.pack(side="left", fill="x", expand=True)

        self._alert_title = tk.Label(
            text_col,
            text="系统正常",
            bg=T.BG_CARD_ALT,
            fg=T.COLOR_OK,
            font=T.FONT_ALERT,
            anchor="w",
        )
        self._alert_title.pack(fill="x")

        self._alert_detail = tk.Label(
            text_col,
            text="未检测到违规行为",
            bg=T.BG_CARD_ALT,
            fg=T.FG_MUTED,
            font=T.FONT_BODY,
            anchor="w",
        )
        self._alert_detail.pack(fill="x", pady=(4, 0))

    def _build_task_section(self, parent: tk.Misc) -> None:
        section = self._create_section(parent, "当前任务")
        card = tk.Frame(
            section,
            bg=T.BG_CARD_ALT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x", padx=14, pady=(0, 8))

        self._task_label = tk.Label(
            card,
            text="▶  等待任务",
            bg=T.BG_CARD_ALT,
            fg=T.COLOR_ACTION,
            font=T.FONT_EMPHASIS,
            anchor="w",
            padx=16,
            pady=10,
        )
        self._task_label.pack(fill="x")

    def _build_monitor_page(self) -> None:
        page = tk.Frame(self._content_host, bg=T.BG_ROOT)
        self._page_frames[PAGE_MONITOR] = page

        tk.Label(
            page,
            text="Bot 当前监测的全部数据字段",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_SUBTITLE,
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        wrap = tk.Frame(
            page,
            bg=T.BG_INPUT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        wrap.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(wrap)
        scrollbar.pack(side="right", fill="y")

        self._monitor_text = tk.Text(
            wrap,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            font=T.FONT_LOG,
            relief="flat",
            highlightthickness=0,
            borderwidth=0,
            wrap="word",
            cursor="arrow",
            yscrollcommand=scrollbar.set,
        )
        self._monitor_text.pack(
            side="left",
            fill="both",
            expand=True,
            padx=10,
            pady=10,
        )
        scrollbar.config(command=self._monitor_text.yview)
        self._monitor_text.configure(state="disabled")

        for tag, color in (
            ("section", T.COLOR_INFO),
            ("key", T.FG_MUTED),
            ("value", T.FG_TEXT),
        ):
            self._monitor_text.tag_configure(tag, foreground=color)

    def _build_rules_page(self) -> None:
        page = BuiltinRulesPage(
            self._content_host,
            backend=self._rules_backend,
            on_status=self._set_status_message,
        )
        self._page_frames[PAGE_RULES] = page

    def _build_custom_page(self) -> None:
        page = CustomRulesPage(
            self._content_host,
            backend=self._rules_backend,
            on_status=self._set_status_message,
        )
        self._page_frames[PAGE_CUSTOM] = page

    def _set_status_message(self, message: str) -> None:
        if self._status_label is not None:
            self._status_label.configure(text=message)

    def _build_logs_page(self) -> None:
        page = tk.Frame(self._content_host, bg=T.BG_ROOT)
        self._page_frames[PAGE_LOGS] = page

        wrap = tk.Frame(
            page,
            bg=T.BG_INPUT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        wrap.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(wrap)
        scrollbar.pack(side="right", fill="y")

        self._log_text = tk.Text(
            wrap,
            bg=T.BG_INPUT,
            fg=T.FG_MUTED,
            font=T.FONT_LOG,
            relief="flat",
            highlightthickness=0,
            borderwidth=0,
            wrap="none",
            cursor="arrow",
            yscrollcommand=scrollbar.set,
        )
        self._log_text.pack(
            side="left",
            fill="both",
            expand=True,
            padx=8,
            pady=8,
        )
        scrollbar.config(command=self._log_text.yview)
        self._log_text.configure(state="disabled")

        for tag, color in T.LOG_LEVEL_COLORS.items():
            self._log_text.tag_configure(tag, foreground=color)

    def _build_footer(self, parent: tk.Misc) -> None:
        footer = tk.Frame(parent, bg=T.BG_ROOT)
        footer.pack(fill="x", padx=16, pady=(0, 10))

        self._updated_label = tk.Label(
            footer,
            text="最后更新 —",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_FOOTER,
            anchor="w",
        )
        self._updated_label.pack(side="left")

        self._status_label = tk.Label(
            footer,
            text="规则后端：mock",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_FOOTER,
            anchor="center",
        )
        self._status_label.pack(side="left", padx=16)

        tk.Label(
            footer,
            text="BF1 Bot Admin Panel",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_FOOTER,
            anchor="e",
        ).pack(side="right")

    def _create_section(
        self,
        parent: tk.Misc,
        title: str,
    ) -> tk.Frame:
        wrap = tk.Frame(parent, bg=T.BG_ROOT)
        wrap.pack(fill="x", pady=(0, 4))

        tk.Label(
            wrap,
            text=title,
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_CARD_TITLE,
            anchor="w",
        ).pack(fill="x", padx=2, pady=(0, 4))

        card = tk.Frame(
            wrap,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        return card

    def _create_metric_card(
        self,
        parent: tk.Misc,
        title: str,
        default: str,
    ) -> tuple[tk.Frame, tk.Label]:
        card = tk.Frame(
            parent,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        inner = tk.Frame(card, bg=T.BG_CARD)
        inner.pack(fill="both", expand=True, padx=14, pady=12)

        tk.Label(
            inner,
            text=title,
            bg=T.BG_CARD,
            fg=T.FG_MUTED,
            font=T.FONT_METRIC_LABEL,
            anchor="w",
        ).pack(fill="x")

        value = tk.Label(
            inner,
            text=default,
            bg=T.BG_CARD,
            fg=T.FG_TITLE,
            font=T.FONT_METRIC_VALUE,
            anchor="w",
        )
        value.pack(fill="x", pady=(6, 0))
        return card, value

    def render(
        self,
        status: RuntimeStatus,
        recent_logs: list[str],
        now: datetime | None = None,
    ) -> None:
        now = now or datetime.now()

        heartbeat_text, heartbeat_color = T.heartbeat_style(
            status.updated_at,
            now,
        )
        self._heartbeat_label.configure(
            text=heartbeat_text,
            fg=heartbeat_color,
        )
        self._clock_label.configure(
            text=now.strftime("%H:%M:%S"),
        )
        self._updated_label.configure(
            text=(
                "最后更新 "
                f"{status.updated_at.strftime('%H:%M:%S')}"
            ),
        )

        self._render_overview(status)
        self._render_monitor(status)
        self._render_logs(recent_logs)

    def _render_overview(self, status: RuntimeStatus) -> None:
        state_key = (
            status.game_state.value
            if hasattr(status.game_state, "value")
            else str(status.game_state)
        )
        state_text = T.state_label(state_key)
        state_fg = T.state_color(state_key)

        signal_text = "已启用" if status.signal_enabled else "等待开关文件"
        signal_color = T.COLOR_OK if status.signal_enabled else T.COLOR_WARN

        self._runtime_labels["mode"].configure(
            text=status.run_mode,
        )
        self._runtime_labels["signal"].configure(
            text=signal_text,
            fg=signal_color,
        )
        self._runtime_labels["queue"].configure(
            text=f"{status.queue_size} / {status.queue_capacity}",
        )
        self._runtime_labels["state"].configure(
            text=state_text,
            fg=state_fg,
        )

        self._metric_values["state"].configure(
            text=state_text,
            fg=state_fg,
        )
        self._metric_values["map"].configure(
            text=status.map_name or "未知",
        )
        self._metric_values["players"].configure(
            text=str(status.player_count),
        )

        player_fields = {
            "player_id": status.player_id,
            "kills": status.player_kills,
            "deaths": status.player_deaths,
            "kd": status.player_kd,
            "weapon": status.primary_weapon,
            "secondary": status.secondary_weapon,
            "gadget1": status.gadget_1,
            "gadget2": status.gadget_2,
            "vehicle": status.vehicle,
            "objective": status.active_objective,
        }
        for key, value in player_fields.items():
            display = "—" if value is None else str(value)
            self._player_values[key].configure(text=display)

        self._render_alert(status)
        self._task_label.configure(
            text=f"▶  {status.next_action}",
        )

    def _render_alert(self, status: RuntimeStatus) -> None:
        if status.has_violation:
            title = RULE_CODE_LABELS.get(
                status.violation_type or "",
                status.violation_type or "违规",
            )
            detail_parts = [status.violation_message or "请查看证据目录"]
            if len(status.violation_candidates) > 1:
                detail_parts.append(
                    f"共 {len(status.violation_candidates)} 项违规"
                )

            self._alert_frame.configure(
                highlightbackground=T.COLOR_ERROR,
            )
            self._alert_icon.configure(text="⚠", fg=T.COLOR_ERROR)
            self._alert_title.configure(
                text=f"检测到违规 · {title}",
                fg=T.COLOR_ERROR,
            )
            self._alert_detail.configure(
                text=" · ".join(detail_parts),
                fg=T.FG_TEXT,
            )
        else:
            self._alert_frame.configure(
                highlightbackground=T.BORDER,
            )
            self._alert_icon.configure(text="✓", fg=T.COLOR_OK)
            self._alert_title.configure(
                text="系统正常",
                fg=T.COLOR_OK,
            )
            self._alert_detail.configure(
                text="未检测到违规行为",
                fg=T.FG_MUTED,
            )

    def _render_monitor(self, status: RuntimeStatus) -> None:
        if self._monitor_text is None:
            return

        sections = self._build_monitor_sections(status)

        self._monitor_text.configure(state="normal")
        self._monitor_text.delete("1.0", "end")

        for title, rows in sections:
            self._monitor_text.insert("end", f"{title}\n", ("section",))
            for key, value in rows:
                self._monitor_text.insert("end", f"  {key}: ", ("key",))
                self._monitor_text.insert(
                    "end",
                    f"{value}\n",
                    ("value",),
                )
            self._monitor_text.insert("end", "\n")

        self._monitor_text.configure(state="disabled")

    def _build_monitor_sections(
        self,
        status: RuntimeStatus,
    ) -> list[tuple[str, list[tuple[str, str]]]]:
        state_key = (
            status.game_state.value
            if hasattr(status.game_state, "value")
            else str(status.game_state)
        )

        sections: list[tuple[str, list[tuple[str, str]]]] = [
            (
                "▸ 程序运行",
                [
                    ("运行模式", status.run_mode),
                    ("扫描开关", "启用" if status.signal_enabled else "关闭"),
                    ("分析队列", f"{status.queue_size}/{status.queue_capacity}"),
                    ("当前任务", status.next_action),
                    ("游戏状态", T.state_label(state_key)),
                    ("最后更新", status.updated_at.strftime("%H:%M:%S")),
                ],
            ),
            (
                "▸ 服务器",
                [
                    ("地图(中)", status.map_name or "—"),
                    ("地图(英)", status.map_name_en or "—"),
                    ("服务器 ID", status.server_id or "—"),
                    ("在线玩家", str(status.player_count)),
                    ("比分", status.team_scores or "—"),
                    ("据点分布", status.objective_summary or "—"),
                ],
            ),
            (
                "▸ 观战玩家",
                [
                    ("玩家 ID", status.player_id or "—"),
                    ("击杀", self._fmt(status.player_kills)),
                    ("死亡", self._fmt(status.player_deaths)),
                    ("KD", status.player_kd or "—"),
                    ("主武器", status.primary_weapon or "—"),
                    ("副武器", status.secondary_weapon or "—"),
                    ("配备 1", status.gadget_1 or "—"),
                    ("配备 2", status.gadget_2 or "—"),
                    ("载具", status.vehicle or "—"),
                    ("争夺据点", status.active_objective or "—"),
                    ("API 摘要", status.api_summary or "—"),
                ],
            ),
        ]

        if status.violation_candidates:
            rows = []
            for index, item in enumerate(
                status.violation_candidates,
                start=1,
            ):
                code = item.get("rule_code", "")
                label = RULE_CODE_LABELS.get(code, code)
                rows.append(
                    (
                        f"违规 {index}",
                        (
                            f"{label} | "
                            f"{item.get('message', '')} | "
                            f"玩家={item.get('player_id') or '—'}"
                        ),
                    )
                )
            sections.append(("▸ 违规判定", rows))
        else:
            sections.append(
                (
                    "▸ 违规判定",
                    [("结果", "未检测到违规")],
                )
            )

        if status.data_values:
            extra_rows = [
                (str(key), self._fmt(value))
                for key, value in status.data_values.items()
            ]
            sections.append(("▸ 原始 data_values", extra_rows))

        if status.last_violation:
            sections.append(
                (
                    "▸ 历史",
                    [("最近违规类型", status.last_violation)],
                )
            )

        return sections

    def _render_logs(self, recent_logs: list[str]) -> None:
        targets = [
            widget
            for widget in (self._log_text, self._overview_log_text)
            if widget is not None
        ]

        overview_logs = recent_logs[-5:]
        full_logs = recent_logs

        for widget in targets:
            content = (
                full_logs
                if widget is self._log_text
                else overview_logs
            )
            self._fill_log_widget(widget, content)

    def _fill_log_widget(
        self,
        widget: tk.Text,
        lines: list[str],
    ) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")

        if not lines:
            widget.insert("end", "  等待日志输出…\n", ("default",))
        else:
            for line in lines:
                tag = self._log_level_tag(line)
                widget.insert("end", f"{line}\n", (tag,))

        widget.configure(state="disabled")
        widget.see("end")

    @staticmethod
    def _log_level_tag(line: str) -> str:
        for level in ("ERROR", "WARNING", "INFO", "DEBUG"):
            if f" | {level} | " in line:
                return level
        return "default"

    @staticmethod
    def _fmt(value: Any) -> str:
        if value is None:
            return "—"
        return str(value)
