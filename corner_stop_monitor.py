# corner_stop_monitor.py

from __future__ import annotations

import _thread
import ctypes
import logging
import threading


log = logging.getLogger("鼠标停止监控")


class CornerStopMonitor:
    """监控鼠标位置；鼠标移动到任一屏幕角落时停止程序。

    使用 Windows 虚拟桌面坐标，因此多显示器环境下，
    检测的是所有显示器组成的完整桌面区域的四个最外侧角落。
    """

    SM_XVIRTUALSCREEN = 76
    SM_YVIRTUALSCREEN = 77
    SM_CXVIRTUALSCREEN = 78
    SM_CYVIRTUALSCREEN = 79

    def __init__(
        self,
        stop_event: threading.Event,
        corner_margin: int = 5,
        check_interval: float = 0.05,
    ) -> None:
        self._stop_event = stop_event
        self._corner_margin = max(0, int(corner_margin))
        self._check_interval = max(
            0.01,
            float(check_interval),
        )

        self._thread: threading.Thread | None = None
        self._triggered = False
        self._trigger_lock = threading.Lock()

    def start(self) -> None:
        """启动后台鼠标角落监控。"""

        if (
            self._thread is not None
            and self._thread.is_alive()
        ):
            return

        # 支持同一个实例停止后再次启动。
        self._triggered = False

        self._thread = threading.Thread(
            target=self._monitor,
            name="CornerStopMonitor",
            daemon=True,
        )
        self._thread.start()

        log.debug(
            "鼠标四角停止监控已启动："
            "角落范围=%d 像素，检测间隔=%.2f 秒",
            self._corner_margin,
            self._check_interval,
        )

    def stop(self) -> None:
        """通知监控线程停止。"""

        self._stop_event.set()

        thread = self._thread

        if (
            thread is not None
            and thread.is_alive()
            and thread is not threading.current_thread()
        ):
            thread.join(timeout=1.0)

        self._thread = None

    def _monitor(self) -> None:
        """持续读取鼠标位置。"""

        try:
            left, top, width, height = (
                self._get_virtual_screen_bounds()
            )

            right = left + width - 1
            bottom = top + height - 1

            log.debug(
                "虚拟桌面范围：left=%d，top=%d，"
                "right=%d，bottom=%d",
                left,
                top,
                right,
                bottom,
            )

            while not self._stop_event.is_set():
                x, y = self._get_mouse_position()

                if self._is_in_corner(
                    x=x,
                    y=y,
                    left=left,
                    top=top,
                    right=right,
                    bottom=bottom,
                ):
                    self._trigger_stop(x, y)
                    return

                self._stop_event.wait(
                    self._check_interval
                )

        except Exception as error:
            log.exception(
                "鼠标四角停止监控发生异常：%s",
                error,
            )

    def _get_virtual_screen_bounds(
        self,
    ) -> tuple[int, int, int, int]:
        """获取 Windows 虚拟桌面范围。"""

        user32 = ctypes.windll.user32

        left = user32.GetSystemMetrics(
            self.SM_XVIRTUALSCREEN
        )
        top = user32.GetSystemMetrics(
            self.SM_YVIRTUALSCREEN
        )
        width = user32.GetSystemMetrics(
            self.SM_CXVIRTUALSCREEN
        )
        height = user32.GetSystemMetrics(
            self.SM_CYVIRTUALSCREEN
        )

        if width <= 0 or height <= 0:
            raise RuntimeError(
                "无法取得 Windows 虚拟桌面尺寸"
            )

        return left, top, width, height

    @staticmethod
    def _get_mouse_position() -> tuple[int, int]:
        """获取当前鼠标的 Windows 屏幕坐标。"""

        class Point(ctypes.Structure):
            _fields_ = [
                ("x", ctypes.c_long),
                ("y", ctypes.c_long),
            ]

        point = Point()

        success = ctypes.windll.user32.GetCursorPos(
            ctypes.byref(point)
        )

        if not success:
            raise ctypes.WinError()

        return int(point.x), int(point.y)

    def _is_in_corner(
        self,
        x: int,
        y: int,
        left: int,
        top: int,
        right: int,
        bottom: int,
    ) -> bool:
        """判断坐标是否位于虚拟桌面的四个角。"""

        margin = self._corner_margin

        in_left = x <= left + margin
        in_right = x >= right - margin
        in_top = y <= top + margin
        in_bottom = y >= bottom - margin

        return (
            (in_left and in_top)
            or (in_right and in_top)
            or (in_left and in_bottom)
            or (in_right and in_bottom)
        )

    def _trigger_stop(
        self,
        x: int,
        y: int,
    ) -> None:
        """设置停止事件，并中断主线程。"""

        with self._trigger_lock:
            if self._triggered:
                return

            self._triggered = True

        log.warning(
            "检测到鼠标位于屏幕角落：x=%d，y=%d；"
            "程序将立即停止。",
            x,
            y,
        )

        self._stop_event.set()

        # 让主线程进入 KeyboardInterrupt，
        # 由 main.py 统一执行清理。
        _thread.interrupt_main()
