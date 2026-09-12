# screen.py

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Box:
    left: int
    top: int
    right: int
    bottom: int


def crop(
    image: np.ndarray,
    box: tuple[int, int, int, int],
) -> np.ndarray:
    """从 BGR 图片裁切区域。"""

    left, top, right, bottom = box

    if right <= left or bottom <= top:
        raise ValueError(f"无效裁切区域：{box}")

    height, width = image.shape[:2]

    left = max(0, min(left, width))
    right = max(0, min(right, width))
    top = max(0, min(top, height))
    bottom = max(0, min(bottom, height))

    if right <= left or bottom <= top:
        raise ValueError(f"裁切区域超出图片范围：{box}")

    return image[top:bottom, left:right].copy()


class ScreenCapture:
    def capture(self) -> np.ndarray:
        """截取主显示器，返回 BGR OpenCV 图片。"""

        try:
            import cv2
            import mss
        except ImportError as error:
            raise RuntimeError(
                "请先安装 mss 和 opencv-python。"
            ) from error

        with mss.mss() as screenshot_tool:
            monitor = screenshot_tool.monitors[1]
            raw = screenshot_tool.grab(monitor)

            return cv2.cvtColor(
                np.array(raw),
                cv2.COLOR_BGRA2BGR,
            )

    def capture_box(
        self,
        box: tuple[int, int, int, int],
    ) -> np.ndarray:
        """按唯一显示器的 Windows 全局坐标截取区域。

        当前约定：
        - 主显示器分辨率为 1920x1080。
        - 坐标原点为主显示器左上角。
        - box 为 left, top, right, bottom。
        """

        try:
            import cv2
            import mss
        except ImportError as error:
            raise RuntimeError(
                "请先安装 mss 和 opencv-python。"
            ) from error

        left, top, right, bottom = box

        if right <= left or bottom <= top:
            raise ValueError(f"无效截图区域：{box}")

        monitor = {
            "left": left,
            "top": top,
            "width": right - left,
            "height": bottom - top,
        }

        with mss.mss() as screenshot_tool:
            raw = screenshot_tool.grab(monitor)

            return cv2.cvtColor(
                np.array(raw),
                cv2.COLOR_BGRA2BGR,
            )
