"""管服监控面板视觉主题。"""

from typing import Any

# 背景与边框
BG_ROOT = "#0f0f14"
BG_HEADER = "#16161e"
BG_CARD = "#1a1a24"
BG_CARD_ALT = "#22222f"
BG_INPUT = "#12121a"
BORDER = "#2a2a3a"
BORDER_ACTIVE = "#3d3d52"

# 文字
FG_TITLE = "#e8e8f0"
FG_TEXT = "#c8c8d4"
FG_MUTED = "#6c6c80"
FG_ACCENT = "#5b9cf5"

# 语义色
COLOR_OK = "#3dd68c"
COLOR_WARN = "#f5a623"
COLOR_ERROR = "#f5555c"
COLOR_INFO = "#5b9cf5"
COLOR_ACTION = "#c678dd"

# 字体
FONT_TITLE = ("Microsoft YaHei UI", 14, "bold")
FONT_SUBTITLE = ("Microsoft YaHei UI", 10)
FONT_CARD_TITLE = ("Microsoft YaHei UI", 9)
FONT_METRIC_VALUE = ("Microsoft YaHei UI", 18, "bold")
FONT_METRIC_LABEL = ("Microsoft YaHei UI", 9)
FONT_BODY = ("Microsoft YaHei UI", 10)
FONT_EMPHASIS = ("Microsoft YaHei UI", 10, "bold")
FONT_ALERT = ("Microsoft YaHei UI", 12, "bold")
FONT_LOG = ("Consolas", 9)
FONT_FOOTER = ("Microsoft YaHei UI", 8)

STATE_LABELS: dict[str, str] = {
    "spectating": "观战中",
    "loading": "加载中",
    "joining": "加入中",
    "connecting": "连接中",
    "game_not_running": "游戏未运行",
    "crashed": "游戏崩溃",
    "error_code_1": "错误代码 1",
    "ea_disconnected": "EA 断开",
    "server_disconnected": "服务器断开",
    "disconnected": "已断开",
    "focus_lost": "失去焦点",
    "main_menu": "主菜单",
    "multiplayer_menu": "多人菜单",
    "server_browser": "服务器浏览器",
    "favorite_server": "收藏服务器",
    "server_detail": "服务器详情",
    "spectating_but_nobody": "观战（无玩家）",
    "spectating_but_table_top": "观战（计分板）",
    "spectating_but_1p": "观战（第一人称）",
    "unknown": "未知",
}

STATE_COLORS: dict[str, str] = {
    "spectating": COLOR_OK,
    "loading": COLOR_WARN,
    "joining": COLOR_WARN,
    "connecting": COLOR_WARN,
    "game_not_running": COLOR_ERROR,
    "crashed": COLOR_ERROR,
    "error_code_1": COLOR_ERROR,
    "ea_disconnected": COLOR_ERROR,
    "server_disconnected": COLOR_ERROR,
    "disconnected": COLOR_ERROR,
    "focus_lost": COLOR_WARN,
    "unknown": FG_MUTED,
}

LOG_LEVEL_COLORS: dict[str, str] = {
    "INFO": COLOR_OK,
    "WARNING": COLOR_WARN,
    "ERROR": COLOR_ERROR,
    "DEBUG": COLOR_INFO,
    "default": FG_MUTED,
}


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, state)


def state_color(state: str) -> str:
    return STATE_COLORS.get(state, FG_TEXT)


def heartbeat_style(
    updated_at: Any,
    now: Any,
) -> tuple[str, str]:
    age = (now - updated_at).total_seconds()

    if age < 2.0:
        return "● 实时监控中", COLOR_OK
    if age < 5.0:
        return "◐ 数据延迟", COLOR_WARN
    return "○ 待机", FG_MUTED
