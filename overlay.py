import copy
import logging
import queue
import threading
import tkinter as tk
from datetime import datetime

from models import RuntimeStatus
from ui.admin_panel import AdminPanelView
from ui.rules_contract import RulesBackend


log = logging.getLogger("信息显示")


class OverlayLogHandler(logging.Handler):
    """将程序日志转发到监控面板。"""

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
            pass

        except Exception:
            self.handleError(record)


class OverlayService:
    """管服监控面板服务，对外接口保持不变。"""

    def __init__(
        self,
        enabled: bool,
        width: int = 820,
        height: int = 680,
        rules_backend: RulesBackend | None = None,
    ) -> None:
        self._enabled = enabled
        self._width = width
        self._height = height
        self._rules_backend = rules_backend

        self._status_lock = threading.Lock()
        self._status = RuntimeStatus()

        self._log_queue: queue.Queue[str] = queue.Queue(
            maxsize=200
        )
        self._recent_logs: list[str] = []

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._started = False

        self._root: tk.Tk | None = None
        self._panel: AdminPanelView | None = None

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
        """启动监控面板。"""

        if not self._enabled:
            log.warning("监控面板已禁用")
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
        """关闭监控面板。"""

        if not self._enabled or not self._started:
            return

        log.info("关闭监控面板")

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
        """更新面板状态（主程序线程可调用）。"""

        if not self._enabled:
            return

        self.start()

        with self._status_lock:
            self._status = copy.deepcopy(status)

    def set_next_action(self, action: str) -> None:
        """设置下一步动作。"""

        with self._status_lock:
            self._status.next_action = action
            self._status.updated_at = datetime.now()

    def _run_window(self) -> None:
        """面板 UI 线程入口。"""

        try:
            self._root = tk.Tk()
            self._panel = AdminPanelView(
                self._root,
                width=self._width,
                height=self._height,
                rules_backend=self._rules_backend,
            )

            self._refresh_window()

            self._root.protocol(
                "WM_DELETE_WINDOW",
                self._on_window_close,
            )
            self._root.after(
                100,
                self._check_close_request,
            )

            self._root.mainloop()

        except Exception as error:
            log.exception(
                f"监控面板启动失败：{error}"
            )

        finally:
            self._root = None
            self._panel = None
            log.info("监控面板线程已退出")

    def _on_window_close(self) -> None:
        log.info("监控面板窗口已关闭")
        self._stop_event.set()

        if self._root is not None:
            self._root.destroy()

    def _refresh_window(self) -> None:
        if self._root is None or self._panel is None:
            return

        if self._stop_event.is_set():
            return

        with self._status_lock:
            status = copy.deepcopy(self._status)

        self._consume_logs()

        self._panel.render(
            status,
            list(self._recent_logs),
        )

        self._root.after(
            200,
            self._refresh_window,
        )

    def _check_close_request(self) -> None:
        if self._root is None:
            return

        if self._stop_event.is_set():
            try:
                self._root.destroy()
            except tk.TclError:
                pass
            return

        self._root.after(
            100,
            self._check_close_request,
        )

    def _consume_logs(self) -> None:
        while True:
            try:
                message = self._log_queue.get_nowait()
            except queue.Empty:
                break

            self._recent_logs.append(message)

        self._recent_logs = self._recent_logs[-80:]


def _run_overlay_preview() -> None:
    """本地预览：python overlay.py

    预览数据通过 ui.status_builder 构建，类型与真实 bot 一致：
    PlayerSnapshot / ServerSnapshot / ViolationCandidate -> RuntimeStatus
    """

    import time

    from ui.status_builder import build_preview_scenarios

    logging.basicConfig(
        level=logging.DEBUG,
        format=(
            "%(asctime)s | %(name)s | "
            "%(levelname)s | %(message)s"
        ),
        datefmt="%H:%M:%S",
    )

    preview_log = logging.getLogger("预览")

    overlay = OverlayService(enabled=True)
    overlay.start()
    time.sleep(0.5)

    scenarios = build_preview_scenarios()
    interval_seconds = 4.0
    index = 0

    preview_log.info(
        "预览模式：循环模拟数据输入（非真实 bot）。"
        "Ctrl+C 或关闭窗口退出。"
    )

    try:
        while not overlay._stop_event.is_set():
            status = scenarios[index % len(scenarios)]
            index += 1

            overlay.update(status)

            if status.has_violation:
                preview_log.error(
                    "场景 %d：%s",
                    index,
                    status.next_action,
                )
            else:
                preview_log.info(
                    "场景 %d：%s",
                    index,
                    status.next_action,
                )

            elapsed = 0.0
            while (
                elapsed < interval_seconds
                and not overlay._stop_event.is_set()
            ):
                time.sleep(0.2)
                elapsed += 0.2

    except KeyboardInterrupt:
        preview_log.info("收到退出信号，预览结束")
    finally:
        overlay.stop()
        time.sleep(0.3)


if __name__ == "__main__":
    _run_overlay_preview()
