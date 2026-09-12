import logging
import queue
import threading
import tkinter as tk
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from models import RuntimeStatus


log = logging.getLogger("信息显示")


@dataclass
class OverlaySnapshot:
    state: str = "unknown"
    map_name: str = "未知"
    player_count: int = 0

    data_values: dict[str, Any] = field(
        default_factory=dict
    )

    violation: bool = False
    violation_type: str = "无"
    violation_message: str = ""

    next_action: str = "等待任务"

    updated_at: datetime = field(
        default_factory=datetime.now
    )


class OverlayLogHandler(logging.Handler):
    """将程序日志转发到悬浮窗。"""

    def __init__(
        self,
        message_queue: queue.Queue[str],
    ) -> None:
        super().__init__()
        self._message_queue = message_queue

    def emit(
        self,
        record: logging.LogRecord,
    ) -> None:
        try:
            message = self.format(record)
            self._message_queue.put_nowait(message)

        except queue.Full:
            # 悬浮窗日志队列满时丢弃旧日志，
            # 不影响主程序运行。
            pass

        except Exception:
            self.handleError(record)


class OverlayService:
    def __init__(
        self,
        enabled: bool,
        width: int = 520,
        height: int = 340,
    ) -> None:
        self._enabled = enabled
        self._width = width
        self._height = height

        self._snapshot_lock = threading.Lock()
        self._snapshot = OverlaySnapshot()

        self._log_queue: queue.Queue[str] = queue.Queue(
            maxsize=100
        )
        self._recent_logs: list[str] = []

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._started = False

        self._root: tk.Tk | None = None
        self._labels: dict[str, tk.Label] = {}

        self._log_handler = OverlayLogHandler(
            self._log_queue
        )
        self._log_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(name)s | "
                "%(levelname)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )

        if self._enabled:
            self._install_log_handler()

    def _install_log_handler(self) -> None:
        root_logger = logging.getLogger()

        if self._log_handler not in root_logger.handlers:
            root_logger.addHandler(self._log_handler)

    def start(self) -> None:
        """启动悬浮窗。"""

        if not self._enabled:
            log.warning("悬浮窗功能已禁用")
            return

        if self._started:
            return

        self._stop_event.clear()
        self._started = True

        self._thread = threading.Thread(
            target=self._run_window,
            name="overlay-window",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """关闭悬浮窗。"""

        if not self._enabled or not self._started:
            return

        log.info("关闭悬浮窗")

        self._stop_event.set()

        if self._thread is not None:
            if self._thread.is_alive():
                self._thread.join(timeout=3.0)

        root_logger = logging.getLogger()

        if self._log_handler in root_logger.handlers:
            root_logger.removeHandler(self._log_handler)

        self._thread = None
        self._started = False

    def update(self, status: RuntimeStatus) -> None:
        """更新悬浮窗状态。

        该方法可以由主程序线程调用。
        Tkinter 控件实际只在悬浮窗线程更新。
        """

        if not self._enabled:
            return

        self.start()

        snapshot = self._snapshot_from_status(status)

        with self._snapshot_lock:
            self._snapshot = snapshot

    def set_next_action(self, action: str) -> None:
        """设置下一步动作。"""

        with self._snapshot_lock:
            self._snapshot.next_action = action
            self._snapshot.updated_at = datetime.now()

    def _snapshot_from_status(
        self,
        status: RuntimeStatus,
    ) -> OverlaySnapshot:
        """从 RuntimeStatus 生成显示快照。"""

        game_state = getattr(
            status,
            "game_state",
            "unknown",
        )

        state_text = (
            game_state.value
            if hasattr(game_state, "value")
            else str(game_state)
        )

        data_values = getattr(
            status,
            "data_values",
            None,
        )

        if data_values is None:
            data_values = getattr(
                status,
                "collected_data",
                {},
            )

        if not isinstance(data_values, dict):
            data_values = {}

        violation_type = getattr(
            status,
            "violation_type",
            None,
        )

        if not violation_type:
            violation_type = getattr(
                status,
                "last_violation",
                None,
            )

        violation_message = getattr(
            status,
            "violation_message",
            "",
        )

        has_violation = bool(
            getattr(
                status,
                "has_violation",
                False,
            )
            or violation_type
        )

        map_name = getattr(
            status,
            "map_name",
            None,
        ) or "未知"

        player_count_value = getattr(
            status,
            "player_count",
            0,
        ) or 0

        try:
            player_count = int(player_count_value)
        except (TypeError, ValueError):
            player_count = 0

        next_action = getattr(
            status,
            "next_action",
            "等待下一次检测",
        ) or "等待下一次检测"

        return OverlaySnapshot(
            state=state_text,
            map_name=map_name,
            player_count=player_count,
            data_values=dict(data_values),
            violation=has_violation,
            violation_type=violation_type or "无",
            violation_message=violation_message or "",
            next_action=next_action,
            updated_at=datetime.now(),
        )

    def _run_window(self) -> None:
        """悬浮窗线程入口。"""

        try:
            self._root = tk.Tk()

            self._configure_window()
            self._create_widgets()
            self._refresh_window()

            self._root.after(
                100,
                self._check_close_request,
            )

            self._root.mainloop()

        except Exception as error:
            log.exception(
                f"悬浮窗启动失败：{error}"
            )

        finally:
            self._root = None
            log.info("悬浮窗线程已退出")

    def _configure_window(self) -> None:
        """配置透明、置顶和无边框窗口。"""

        if self._root is None:
            return

        root = self._root

        # 这个颜色只用于窗口透明处理。
        # 控件也使用相同背景色，因此控件背景会透明，
        # 但文字本身仍会正常绘制。
        transparent_color = "#010101"

        root.title("BF1 Detection Status")
        root.overrideredirect(True)

        # 强制置顶。
        root.attributes(
            "-topmost",
            True,
        )

        # 使用颜色透明，不使用 -alpha。
        root.configure(
            bg=transparent_color,
        )

        root.wm_attributes(
            "-transparentcolor",
            transparent_color,
        )

        screen_height = root.winfo_screenheight()

        x = 20
        y = screen_height - self._height - 20

        root.geometry(
            f"{self._width}x{self._height}+{x}+{y}"
        )

        root.update_idletasks()
        root.deiconify()
        root.lift()

        # 保持已经验证正常的鼠标穿透方式。
        self._enable_click_through(root)

    @staticmethod
    def _enable_click_through(
        root: tk.Tk,
    ) -> None:
        """在 Windows 下设置鼠标穿透。"""

        try:
            import ctypes

            user32 = ctypes.windll.user32

            hwnd = root.winfo_id()
            style_index = -20

            get_window_long_ptr = (
                user32.GetWindowLongPtrW
            )
            set_window_long_ptr = (
                user32.SetWindowLongPtrW
            )

            get_window_long_ptr.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
            ]
            get_window_long_ptr.restype = (
                ctypes.c_ssize_t
            )

            set_window_long_ptr.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_ssize_t,
            ]
            set_window_long_ptr.restype = (
                ctypes.c_ssize_t
            )

            # GWL_EXSTYLE。
            ex_style = get_window_long_ptr(
                hwnd,
                style_index,
            )

            # WS_EX_TRANSPARENT：
            # 鼠标事件可以穿透到后方窗口。
            ws_ex_transparent = 0x00000020

            # WS_EX_TOOLWINDOW：
            # 不在 Alt+Tab 任务列表中显示。
            ws_ex_toolwindow = 0x00000080

            new_style = (
                ex_style
                | ws_ex_transparent
                | ws_ex_toolwindow
            )

            set_window_long_ptr(
                hwnd,
                style_index,
                new_style,
            )

        except Exception as error:
            log.warning(
                f"设置鼠标穿透失败：{error}"
            )

    @staticmethod
    def _get_cursor_position() -> tuple[int, int] | None:
        """获取当前鼠标在屏幕上的坐标。"""

        try:
            import ctypes
            from ctypes import wintypes

            point = wintypes.POINT()

            result = ctypes.windll.user32.GetCursorPos(
                ctypes.byref(point)
            )

            if not result:
                return None

            return int(point.x), int(point.y)

        except Exception as error:
            log.debug(
                "获取鼠标坐标失败：%s",
                error,
            )
            return None

    def _create_widgets(self) -> None:
        """创建文字控件。"""

        if self._root is None:
            return

        root = self._root

        # 必须和 -transparentcolor 完全一致。
        transparent_color = "#010101"

        title_font = (
            "Microsoft YaHei UI",
            11,
            "bold",
        )

        normal_font = (
            "Microsoft YaHei UI",
            10,
        )

        log_font = (
            "Consolas",
            8,
        )

        self._labels["title"] = tk.Label(
            root,
            text="BF1 违规检测状态",
            bg=transparent_color,
            fg="#66D9EF",
            anchor="w",
            font=title_font,
        )
        self._labels["title"].pack(
            fill="x",
            padx=8,
            pady=(6, 2),
        )

        self._labels["time"] = (
            self._create_label(normal_font)
        )

        self._labels["cursor"] = (
            self._create_label(normal_font)
        )

        self._labels["state"] = (
            self._create_label(normal_font)
        )

        self._labels["server"] = (
            self._create_label(normal_font)
        )

        self._labels["data"] = (
            self._create_label(normal_font)
        )

        self._labels["violation"] = (
            self._create_label(normal_font)
        )

        self._labels["next_action"] = (
            self._create_label(normal_font)
        )

        self._labels["logs"] = tk.Label(
            root,
            text="日志：暂无",
            bg=transparent_color,
            fg="#BDBDBD",
            anchor="nw",
            justify="left",
            font=log_font,
        )
        self._labels["logs"].pack(
            fill="both",
            expand=True,
            padx=8,
            pady=(4, 6),
        )

    def _create_label(
        self,
        font: tuple[Any, ...],
    ) -> tk.Label:
        if self._root is None:
            raise RuntimeError(
                "悬浮窗根窗口尚未创建"
            )

        label = tk.Label(
            self._root,
            text="",
            bg="#010101",
            fg="#FFFFFF",
            anchor="w",
            justify="left",
            font=font,
        )

        label.pack(
            fill="x",
            padx=8,
            pady=1,
        )

        return label

    def _refresh_window(self) -> None:
        """刷新悬浮窗内容。"""

        if self._root is None:
            return

        if self._stop_event.is_set():
            return

        with self._snapshot_lock:
            snapshot = OverlaySnapshot(
                state=self._snapshot.state,
                map_name=self._snapshot.map_name,
                player_count=self._snapshot.player_count,
                data_values=dict(
                    self._snapshot.data_values
                ),
                violation=self._snapshot.violation,
                violation_type=(
                    self._snapshot.violation_type
                ),
                violation_message=(
                    self._snapshot.violation_message
                ),
                next_action=(
                    self._snapshot.next_action
                ),
                updated_at=self._snapshot.updated_at,
            )

        self._consume_logs()

        now_text = datetime.now().strftime(
            "%H:%M:%S"
        )

        cursor_position = (
            self._get_cursor_position()
        )

        if cursor_position is None:
            cursor_text = "鼠标坐标：不可用"
        else:
            cursor_x, cursor_y = cursor_position
            cursor_text = (
                f"鼠标坐标：({cursor_x}, {cursor_y})"
            )

        data_text = self._format_data_values(
            snapshot.data_values
        )

        if snapshot.violation:
            violation_text = (
                f"违规：是 | "
                f"类型：{snapshot.violation_type}"
            )

            if snapshot.violation_message:
                violation_text += (
                    f" | "
                    f"{snapshot.violation_message}"
                )

            violation_color = "#FF5555"

        else:
            violation_text = "违规：否"
            violation_color = "#66FF66"

        self._labels["time"].configure(
            text=f"当前时间：{now_text}",
            fg="#FFFFFF",
        )

        self._labels["cursor"].configure(
            text=cursor_text,
            fg="#66D9EF",
        )

        self._labels["state"].configure(
            text=f"运行状态：{snapshot.state}",
            fg="#FFFFFF",
        )

        self._labels["server"].configure(
            text=(
                f"地图：{snapshot.map_name} | "
                f"玩家数：{snapshot.player_count}"
            ),
            fg="#FFFFFF",
        )

        self._labels["data"].configure(
            text=f"当前数据：{data_text}",
            fg="#FFFFFF",
        )

        self._labels["violation"].configure(
            text=violation_text,
            fg=violation_color,
        )

        self._labels["next_action"].configure(
            text=(
                f"下一步："
                f"{snapshot.next_action}"
            ),
            fg="#FFD866",
        )

        self._labels["logs"].configure(
            text=self._format_logs(),
        )

        # 每次刷新时重新确认置顶。
        self._root.attributes(
            "-topmost",
            True,
        )
        self._root.lift()

        # 每 100 毫秒刷新一次，
        # 让鼠标坐标能够实时更新。
        self._root.after(
            100,
            self._refresh_window,
        )

    def _check_close_request(self) -> None:
        """在 Tkinter 线程中执行关闭操作。"""

        if self._root is None:
            return

        if self._stop_event.is_set():
            self._root.destroy()
            return

        self._root.after(
            100,
            self._check_close_request,
        )

    def _consume_logs(self) -> None:
        """读取新的日志内容。"""

        while True:
            try:
                message = (
                    self._log_queue.get_nowait()
                )
            except queue.Empty:
                break

            self._recent_logs.append(message)

        self._recent_logs = self._recent_logs[-8:]

    def _format_logs(self) -> str:
        if not self._recent_logs:
            return "日志：暂无"

        return (
            "最近日志：\n"
            + "\n".join(self._recent_logs)
        )

    @staticmethod
    def _format_data_values(
        values: dict[str, Any],
    ) -> str:
        if not values:
            return "暂无"

        parts = [
            f"{key}={value}"
            for key, value in values.items()
        ]

        return " | ".join(parts)
