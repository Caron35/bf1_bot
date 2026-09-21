# state_machine.py

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
import psutil

import config
from game_controller import GameController
from image_utils import write_image
from models import GameState
from screen import ScreenCapture

log = logging.getLogger("状态机")


# ============================================================
# 状态规则数据结构
# ============================================================

@dataclass(frozen=True)
class StateRule:
    """单个游戏状态的识别和处理规则。"""

    priority: int

    # OCR 检测区域：
    # (left, top, right, bottom)
    box: tuple[int, int, int, int] | None = None

    # OCR 关键词。
    keywords: tuple[str, ...] = ()

    # 检测类型：
    # ocr
    # black_screen
    # window_missing
    # focus_lost
    check_type: str = "ocr"

    # 执行动作：
    # none
    # wait
    # click
    # focus_window
    # start_game
    # restart_game
    action: str = "none"

    # 动作参数。
    action_args: dict[str, Any] = field(
        default_factory=dict
    )

    # 状态说明。
    description: str = ""


# ============================================================
# 集中配置区域
# ============================================================


# ------------------------------------------------------------
# 1. 屏幕点击坐标
# ------------------------------------------------------------
#
# 坐标格式：
# (x, y)
#
# 修改游戏按钮点击位置时，优先修改这里。
#

SCREEN_POINTS: dict[str, tuple[int, int]] = {
    # EA 掉线弹窗确认按钮。
    "EA_DISCONNECTED_CONFIRM": (960, 615),

    # 服务器掉线弹窗确认按钮。
    "SERVER_DISCONNECTED_CONFIRM": (954, 598),

    # Go Online 按钮。
    "GO_ONLINE": (957, 613),

    # 服务器详情页面的加入按钮。
    "SERVER_DETAIL_JOIN": (621, 348),

    # 收藏服务器列表中的 Noobonly 服务器。
    "FAVORITE_SERVER_NOOBONLY": (685, 252),

    # 服务器浏览器页面入口。
    "SERVER_BROWSER_ENTRY": (256, 155),

    # 多人游戏菜单入口。
    "MULTIPLAYER_ENTRY": (995, 401),

    # 主菜单中的多人模式入口。
    "MAIN_MENU_MULTIPLAYER": (317, 70),

    # 退出顶部观战视角。
    "EXIT_TABLE_TOP_VIEW": (1056, 934),

    # 切换观战视角。
    "CHANGE_SPECTATOR_VIEW": (1124, 1000),
}

# ------------------------------------------------------------
# 2. OCR 检测区域
# ------------------------------------------------------------
#
# 区域格式：
# (left, top, right, bottom)
#
# 修改 OCR 检测位置时，优先修改这里。
#

SCREEN_REGIONS: dict[
    str,
    tuple[int, int, int, int],
] = {
    # 错误代码。
    "ERROR_CODE": (1039, 504, 1143, 523),

    # EA 掉线弹窗。
    "EA_DISCONNECTED": (1243, 449, 1390, 485),

    # 服务器掉线弹窗。
    "SERVER_DISCONNECTED": (797, 444, 1124, 477),

    # Go Online 按钮所在区域。
    "GO_ONLINE": (895, 601, 1020, 626),

    # 正在加入服务器。
    "JOINING": (17, 84, 439, 147),

    # 正在连接服务器。
    "CONNECTING": (829, 533, 1086, 572),

    # 服务器详情页面。
    # "SERVER_DETAIL": (491, 729, 696, 749),
    "SERVER_DETAIL": (127, 70, 407, 116),

    # 收藏服务器列表中的 Noobonly。
    "FAVORITE_SERVER": (300, 238, 501, 259),

    # 服务器浏览器页面。
    "SERVER_BROWSER": (1434, 145, 1516, 163),

    # 多人游戏菜单。
    "MULTIPLAYER_MENU": (838, 507, 1085, 543),

    # 服务器人数不足。
    "PLAYERS_NEEDED": (753, 147, 1175, 168),

    # 顶部观战视角。
    "TABLE_TOP": (818, 913, 1006, 953),

    # 已经进入观战状态。
    "SPECTATING": (1735, 1023, 1790, 1042),

    # 观战时的 1P 标识。
    "SPECTATING_1P": (800, 1025, 812, 1041),

    # 主菜单。
    "MAIN_MENU": (520, 620, 674, 643),
}

# ------------------------------------------------------------
# 3. OCR 关键词
# ------------------------------------------------------------
#
# 修改 OCR 识别文字时，优先修改这里。
#

STATE_KEYWORDS: dict[
    str,
    tuple[str, ...],
] = {
    "ERROR_CODE": (
        "ERROR CODE",
        "ERRORCODE",
        "CODE",
    ),

    "EA_DISCONNECTED": (
        "SERVERS",
    ),

    "SERVER_DISCONNECTED": (
        "SERVER DISCONNECTED",
    ),

    "GO_ONLINE": (
        "GO ONLINE",
    ),

    "JOINING": (
        "CAPTURE AND",
    ),

    "CONNECTING": (
        "CONNECTING",
    ),

    "SERVER_DETAIL": (
        "STANDARD ISSUE RIFLES",
        'SERVER INFO'
    ),

    "FAVORITE_SERVER": (
        "NOOBONLY",
        "10970733230670"
    ),

    "SERVER_BROWSER": (
        "REFRESH",
    ),

    "MULTIPLAYER_MENU": (
        "SERVER BROWSER",
    ),

    "PLAYERS_NEEDED": (
        "PLAYERS NEEDED TO START ROUND",
    ),

    "TABLE_TOP": (
        "TABLE TOP",
    ),

    "SPECTATING": (
        "ORBIT",
    ),

    "SPECTATING_1P": (
        "P",
    ),

    "MAIN_MENU": (
        "STORM THE DOOR",
    ),
}

# ------------------------------------------------------------
# 4. 黑屏检测配置
# ------------------------------------------------------------
#
# 当前规则：
# 只有 BGR 三个通道全部等于 0 的像素，
# 才会被判定为纯黑像素。
#
# 当纯黑像素占整张截图的 80% 或以上时，
# 判断当前处于黑屏或加载状态。
#

BLACK_SCREEN_CONFIG: dict[str, float] = {
    "min_black_ratio": 0.80,
}

# ------------------------------------------------------------
# 5. 所有状态规则
# ------------------------------------------------------------
#
# 每个状态的完整定义都集中在这里：
#
# priority      状态优先级
# box           OCR 检测区域
# keywords      OCR 关键词
# check_type    检测类型
# action        检测到状态后的动作
# action_args   动作参数
# description   状态说明
#

STATE_RULES: dict[GameState, StateRule] = {
    GameState.ERROR_CODE_1: StateRule(
        priority=102,
        box=SCREEN_REGIONS["ERROR_CODE"],
        keywords=STATE_KEYWORDS["ERROR_CODE"],
        action="restart_game",
        description="错误代码，重启游戏",
    ),

    GameState.EA_DISCONNECTED: StateRule(
        priority=100,
        box=SCREEN_REGIONS["EA_DISCONNECTED"],
        keywords=STATE_KEYWORDS["EA_DISCONNECTED"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "EA_DISCONNECTED_CONFIRM"
            ],
            "delay": 3.0,
        },
        description="确认 EA 掉线弹窗",
    ),

    GameState.CRASHED: StateRule(
        priority=99,
        check_type="window_missing",
        action="start_game",
        action_args={
            "delay": 15.0,
        },
        description="游戏进程存在但窗口不存在",
    ),

    GameState.FOCUS_LOST: StateRule(
        priority=98,
        check_type="focus_lost",
        action="focus_window",
        action_args={
            "delay": 1.0,
        },
        description="游戏窗口不在前台",
    ),

    GameState.SERVER_DISCONNECTED: StateRule(
        priority=97,
        box=SCREEN_REGIONS[
            "SERVER_DISCONNECTED"
        ],
        keywords=STATE_KEYWORDS[
            "SERVER_DISCONNECTED"
        ],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "SERVER_DISCONNECTED_CONFIRM"
            ],
            "delay": 3.0,
        },
        description="确认服务器掉线弹窗",
    ),

    GameState.DISCONNECTED: StateRule(
        priority=96,
        box=SCREEN_REGIONS["GO_ONLINE"],
        keywords=STATE_KEYWORDS["GO_ONLINE"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS["GO_ONLINE"],
            "delay": 3.0,
        },
        description="重新连接服务器",
    ),

    GameState.LOADING: StateRule(
        priority=80,
        check_type="black_screen",
        action="wait",
        action_args={
            "duration": 5.0,
        },
        description="纯黑像素达到 80%，判断为黑屏或加载中",
    ),

    GameState.JOINING: StateRule(
        priority=70,
        box=SCREEN_REGIONS["JOINING"],
        keywords=STATE_KEYWORDS["JOINING"],
        action="wait",
        action_args={
            "duration": 3.0,
        },
        description="正在加入服务器",
    ),

    GameState.CONNECTING: StateRule(
        priority=65,
        box=SCREEN_REGIONS["CONNECTING"],
        keywords=STATE_KEYWORDS["CONNECTING"],
        action="wait",
        action_args={
            "duration": 10.0,
        },
        description="正在连接服务器",
    ),

    GameState.SERVER_DETAIL: StateRule(
        priority=50,
        box=SCREEN_REGIONS["SERVER_DETAIL"],
        keywords=STATE_KEYWORDS["SERVER_DETAIL"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "SERVER_DETAIL_JOIN"
            ],
            "delay": 5.0,
        },
        description="点击加入服务器",
    ),

    GameState.FAVORITE_SERVER: StateRule(
        priority=45,
        box=SCREEN_REGIONS["FAVORITE_SERVER"],
        keywords=STATE_KEYWORDS[
            "FAVORITE_SERVER"
        ],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "FAVORITE_SERVER_NOOBONLY"
            ],
            "delay": 2.0,
        },
        description="检测到 Noobonly，进入服务器",
    ),

    GameState.SERVER_BROWSER: StateRule(
        priority=40,
        box=SCREEN_REGIONS["SERVER_BROWSER"],
        keywords=STATE_KEYWORDS[
            "SERVER_BROWSER"
        ],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "SERVER_BROWSER_ENTRY"
            ],
            "delay": 2.0,
        },
        description="进入收藏服务器列表",
    ),

    GameState.MULTIPLAYER_MENU: StateRule(
        priority=35,
        box=SCREEN_REGIONS["MULTIPLAYER_MENU"],
        keywords=STATE_KEYWORDS[
            "MULTIPLAYER_MENU"
        ],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "MULTIPLAYER_ENTRY"
            ],
            "delay": 2.0,
        },
        description="进入服务器浏览器",
    ),

    GameState.MAIN_MENU: StateRule(
        priority=30,
        box=SCREEN_REGIONS["MAIN_MENU"],
        keywords=STATE_KEYWORDS["MAIN_MENU"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "MAIN_MENU_MULTIPLAYER"
            ],
            "delay": 3.0,
        },
        description="进入多人模式菜单",
    ),

    GameState.SPECTATING_BUT_NOBODY: StateRule(
        priority=25,
        box=SCREEN_REGIONS["PLAYERS_NEEDED"],
        keywords=STATE_KEYWORDS[
            "PLAYERS_NEEDED"
        ],
        action="wait",
        action_args={
            "duration": 180.0,
        },
        description="服务器人数不足",
    ),

    GameState.SPECTATING_BUT_TABLE_TOP: StateRule(
        priority=24,
        box=SCREEN_REGIONS["TABLE_TOP"],
        keywords=STATE_KEYWORDS["TABLE_TOP"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "EXIT_TABLE_TOP_VIEW"
            ],
            "delay": 1.0,
        },
        description="退出顶部观战视角",
    ),

    GameState.SPECTATING: StateRule(
        priority=10,
        box=SCREEN_REGIONS["SPECTATING"],
        keywords=STATE_KEYWORDS["SPECTATING"],
        action="none",
        description="已经进入观战状态",
    ),

    GameState.SPECTATING_BUT_1P: StateRule(
        priority=8,
        box=SCREEN_REGIONS["SPECTATING_1P"],
        keywords=STATE_KEYWORDS["SPECTATING_1P"],
        action="click",
        action_args={
            "coords": SCREEN_POINTS[
                "CHANGE_SPECTATOR_VIEW"
            ],
            "delay": 1.0,
        },
        description="切换观战视角",
    ),

    GameState.UNKNOWN: StateRule(
        priority=0,
        action="none",
        description="未知状态，只截图并等待",
    ),
}


# ============================================================
# 游戏状态识别器
# ============================================================

class GameStateRecognizer:
    """游戏状态识别器。

    只负责：

    - 检测游戏进程、窗口和焦点；
    - 读取截图；
    - 根据截图识别 GameState。

    OCR 引擎由 main.py 创建后注入。
    """

    def __init__(
            self,
            ocr_engine: Any,
            capture: ScreenCapture | None = None,

    ) -> None:
        self._capture = capture or ScreenCapture()
        self._ocr = ocr_engine

        if self._ocr is None:
            raise ValueError(
                "GameStateRecognizer 必须传入 ocr_engine"
            )

        self.last_screenshot: np.ndarray | None = None
        self.last_state = GameState.UNKNOWN

    def recognize(self) -> GameState:
        """正常运行模式识别。

        正常模式会执行：
        1. 游戏进程检测。
        2. 游戏窗口检测。
        3. 前台窗口检测。
        4. 截图。
        5. OCR 和图像识别。
        """

        if not self._is_game_process_running():
            self.last_state = GameState.GAME_NOT_RUNNING

            log.warning("未检测到游戏进程。")

            return self.last_state

        if not self._window_exists():
            self.last_state = GameState.CRASHED

            log.warning(
                "检测到游戏进程，但游戏窗口不存在。"
            )

            return self.last_state

        if self._is_focus_lost():
            log.warning(
                "游戏窗口当前不在前台。"
            )

            self.last_state = GameState.FOCUS_LOST
            return self.last_state

        try:
            screenshot = self._capture.capture()
            self.last_screenshot = screenshot

        except Exception as error:
            log.exception(
                "截取游戏画面失败：%s",
                error,
            )

            self.last_state = GameState.UNKNOWN

            return self.last_state

        return self._recognize_screenshot(
            screenshot,
            image_test_mode=False,
        )

    def recognize_image(
            self,
            image: np.ndarray,
    ) -> str:
        """对指定图片执行 OCR。"""

        result = self._ocr.recognize(image)

        return str(result or "")

    def recognize_image_state(
            self,
            image: np.ndarray,
    ) -> GameState:
        """识别指定图片对应的游戏状态。

        该方法专门用于单图和多图调试模式。

        与正常模式相比：
        1. 不检查游戏进程。
        2. 不检查游戏窗口。
        3. 不检查窗口焦点。
        4. 不进行点击、启动、重启等操作。
        5. 仍然使用正常状态机的优先级、OCR 区域、
           OCR 关键词和黑屏判断逻辑。
        """

        if image is None:
            log.error("调试图片为空。")

            self.last_state = GameState.UNKNOWN

            return self.last_state

        if not isinstance(image, np.ndarray):
            log.error(
                "调试图片类型无效：%s",
                type(image),
            )

            self.last_state = GameState.UNKNOWN

            return self.last_state

        if image.size == 0:
            log.error("调试图片尺寸为空。")

            self.last_state = GameState.UNKNOWN

            return self.last_state

        self.last_screenshot = image

        log.debug(
            "开始进行图片状态识别：shape=%s，dtype=%s",
            image.shape,
            image.dtype,
        )

        state = self._recognize_screenshot(
            image,
            image_test_mode=True,
        )

        log.debug(
            "图片状态识别完成：state=%s",
            state.value,
        )

        return state

    def capture_image(
            self,
    ) -> np.ndarray | None:
        """直接截取当前屏幕画面。

        该方法用于 JOINING 子状态内部比较画面，
        不会执行 OCR，也不会执行状态判断。
        """

        try:
            image = self._capture.capture()
            self.last_screenshot = image

            return image

        except Exception as error:
            log.exception(
                "JOINING 子状态截取画面失败：%s",
                error,
            )

            return None

    @staticmethod
    def crop_joining_center_region(
            image: np.ndarray,
    ) -> np.ndarray:
        """截取画面九宫格正中间的区域。"""

        if image is None or image.size == 0:
            raise ValueError(
                "无法截取中心区域：画面为空"
            )

        if image.ndim < 2:
            raise ValueError(
                f"无法截取中心区域：画面维度无效："
                f"{image.ndim}"
            )

        height, width = image.shape[:2]

        rows = config.JOINING_SCREEN_GRID_ROWS
        columns = config.JOINING_SCREEN_GRID_COLUMNS

        if rows <= 0 or columns <= 0:
            raise ValueError(
                "JOINING 九宫格行列数必须大于 0"
            )

        # 取正中间的一格。
        row_index = rows // 2
        column_index = columns // 2

        left = width * column_index // columns
        right = width * (column_index + 1) // columns

        top = height * row_index // rows
        bottom = height * (row_index + 1) // rows

        if right <= left or bottom <= top:
            raise ValueError(
                "JOINING 中心区域尺寸无效"
            )

        return image[top:bottom, left:right].copy()

    @staticmethod
    def calculate_image_similarity(
            previous_image: np.ndarray,
            current_image: np.ndarray,
    ) -> float:
        """计算两张图片的像素相似度。

        返回值范围为 0.0 到 1.0。

        计算方式：

            similarity =
                1 - 平均像素差 / 255

        例如：

            0.97 表示相似度为 97%。
        """

        if previous_image is None:
            return 0.0

        if current_image is None:
            return 0.0

        if (
                not isinstance(previous_image, np.ndarray)
                or not isinstance(current_image, np.ndarray)
        ):
            return 0.0

        if (
                previous_image.size == 0
                or current_image.size == 0
        ):
            return 0.0

        # 两次截图尺寸正常情况下应该一致。
        # 如果尺寸不同，统一缩放到当前截图大小。
        if previous_image.shape != current_image.shape:
            current_height, current_width = (
                current_image.shape[:2]
            )

            previous_image = cv2.resize(
                previous_image,
                (current_width, current_height),
                interpolation=cv2.INTER_AREA,
            )

        if previous_image.ndim == 3:
            previous_gray = cv2.cvtColor(
                previous_image,
                cv2.COLOR_BGR2GRAY,
            )
        else:
            previous_gray = previous_image

        if current_image.ndim == 3:
            current_gray = cv2.cvtColor(
                current_image,
                cv2.COLOR_BGR2GRAY,
            )
        else:
            current_gray = current_image

        previous_gray = previous_gray.astype(
            np.float32
        )
        current_gray = current_gray.astype(
            np.float32
        )

        difference = cv2.absdiff(
            previous_gray,
            current_gray,
        )

        mean_difference = float(
            np.mean(difference)
        )

        similarity = 1.0 - (
                mean_difference / 255.0
        )

        return max(
            0.0,
            min(1.0, similarity),
        )

    def _recognize_screenshot(
            self,
            screenshot: np.ndarray,
            image_test_mode: bool = False,
    ) -> GameState:
        """根据截图执行状态识别。

        image_test_mode=True 时，只执行可以基于图片完成的检测，
        不执行窗口缺失和前台窗口检测。
        """

        states = sorted(
            (
                state
                for state in STATE_RULES
                if state != GameState.UNKNOWN
            ),
            key=lambda state: (
                STATE_RULES[state].priority
            ),
            reverse=True,
        )

        for state in states:
            rule = STATE_RULES[state]

            # 图片调试模式没有真实窗口环境，
            # 因此跳过只能依赖真实游戏窗口的检测。
            if image_test_mode and rule.check_type in {
                "window_missing",
                "focus_lost",
            }:
                log.debug(
                    "图片模式跳过非图片检测：state=%s，"
                    "check_type=%s",
                    state.value,
                    rule.check_type,
                )
                continue

            try:
                matched = self._check_rule(
                    state=state,
                    rule=rule,
                    screenshot=screenshot,
                )

            except Exception as error:
                log.exception(
                    "状态检测失败：state=%s，错误：%s",
                    state.value,
                    error,
                )
                matched = False

            if matched:
                self.last_state = state

                log.debug(
                    "识别到状态：state=%s，说明=%s，"
                    "当前地图=%s",
                    state.value,
                    rule.description,
                    "未识别",
                )

                return state

        self.last_state = GameState.UNKNOWN

        log.debug("未识别到明确游戏状态。")

        return self.last_state

    def _check_rule(
            self,
            state: GameState,
            rule: StateRule,
            screenshot: np.ndarray,
    ) -> bool:
        if rule.check_type == "window_missing":
            return not self._window_exists()

        if rule.check_type == "focus_lost":
            return self._is_focus_lost()

        if rule.check_type == "black_screen":
            return self._is_black_screen(
                image=screenshot,
                min_black_ratio=(
                    BLACK_SCREEN_CONFIG[
                        "min_black_ratio"
                    ]
                ),
            )

        if rule.check_type != "ocr":
            return False

        if rule.box is None:
            return False

        if not rule.keywords:
            return False

        region = self._crop(
            screenshot,
            rule.box,
        )

        text = self._ocr.recognize(region)
        normalized_text = self._normalize_text(text)

        log.debug(
            "OCR 状态检测：state=%s，text=%r，box=%s",
            state.value,
            text,
            rule.box,
        )

        for keyword in rule.keywords:
            normalized_keyword = (
                self._normalize_text(keyword)
            )

            if normalized_keyword in normalized_text:
                log.debug(
                    "命中关键词：state=%s，keyword=%s",
                    state.value,
                    keyword,
                )

                return True

        return False

    @staticmethod
    def _normalize_text(
            text: str,
    ) -> str:
        return "".join(
            str(text).upper().split()
        )

    @staticmethod
    def _crop(
            image: np.ndarray,
            box: tuple[int, int, int, int],
    ) -> np.ndarray:
        left, top, right, bottom = box

        if image is None or image.size == 0:
            raise ValueError("截图为空")

        if right <= left or bottom <= top:
            raise ValueError(
                f"无效坐标区域：{box}"
            )

        height, width = image.shape[:2]

        left = max(0, min(left, width))
        right = max(0, min(right, width))
        top = max(0, min(top, height))
        bottom = max(0, min(bottom, height))

        if right <= left or bottom <= top:
            raise ValueError(
                f"裁剪区域为空：{box}"
            )

        return image[top:bottom, left:right].copy()

    @staticmethod
    def _is_black_screen(
            image: np.ndarray,
            min_black_ratio: float = 0.80,
    ) -> bool:
        """判断画面是否为黑屏。

        只有三个通道全部等于 0 的像素，
        才会被判定为纯黑像素。

        当纯黑像素占整张截图的比例达到
        min_black_ratio 时，判断为黑屏。
        """

        if image is None or image.size == 0:
            return False

        if not 0.0 <= min_black_ratio <= 1.0:
            raise ValueError(
                "min_black_ratio 必须在 0.0 到 1.0 之间"
            )

        if image.ndim == 3:
            # 彩色图像格式：
            # height x width x channels
            #
            # 对 BGR 图像来说，只有 B=0、G=0、R=0
            # 时才是纯黑色。
            pure_black_mask = np.all(
                image == 0,
                axis=2,
            )

        elif image.ndim == 2:
            # 灰度图像格式：
            # height x width
            pure_black_mask = image == 0

        else:
            log.warning(
                "不支持的截图维度：%s",
                image.ndim,
            )

            return False

        pure_black_ratio = float(
            np.mean(pure_black_mask)
        )

        log.debug(
            "纯黑像素比例：%.2f%%，"
            "黑屏判断阈值：%.2f%%",
            pure_black_ratio * 100,
            min_black_ratio * 100,
        )

        return pure_black_ratio >= min_black_ratio

    @staticmethod
    def _is_game_process_running() -> bool:
        process_name = str(
            config.GAME_PROCESS_NAME
        ).lower()

        for process in psutil.process_iter(
                ["name"]
        ):
            try:
                name = process.info.get("name")

                if (
                        name
                        and name.lower() == process_name
                ):
                    return True

            except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
            ):
                continue

        return False

    @staticmethod
    def _window_exists() -> bool:
        try:
            import win32gui

            window_title = getattr(
                config,
                "GAME_WINDOW_TITLE",
                "Battlefield™ 1",
            )

            hwnd = win32gui.FindWindow(
                None,
                window_title,
            )

            return bool(hwnd)

        except ImportError:
            log.warning(
                "未安装 pywin32，跳过窗口存在性检测。"
            )

            return True

        except Exception as error:
            log.warning(
                "检测游戏窗口失败：%s",
                error,
            )

            return True

    @staticmethod
    def _is_focus_lost() -> bool:
        try:
            import win32gui

            window_title = getattr(
                config,
                "GAME_WINDOW_TITLE",
                "Battlefield™ 1",
            )

            hwnd = win32gui.FindWindow(
                None,
                window_title,
            )

            if not hwnd:
                return False

            foreground_hwnd = (
                win32gui.GetForegroundWindow()
            )

            return hwnd != foreground_hwnd

        except ImportError:
            return False

        except Exception as error:
            log.warning(
                "检测游戏前台状态失败：%s",
                error,
            )

            return False


# ============================================================
# 观战状态机
# ============================================================

class SpectatorStateMachine:
    def __init__(
            self,
            recognizer: GameStateRecognizer,
            controller: GameController,
            stop_event: threading.Event | None = None,
            max_wait_seconds: float | None = None,
            poll_seconds: float | None = None,
            max_recoveries: int | None = None,
            state_callback: (
                    Callable[[GameState, str], None]
                    | None
            ) = None,
            observation_callback: (
                    Callable[
                        [GameState, np.ndarray | None],
                        None,
                    ]
                    | None
            ) = None,
    ) -> None:
        self._recognizer = recognizer
        self._controller = controller
        self._stop_event = stop_event
        self._state_callback = state_callback
        self._observation_callback = (
            observation_callback
        )
        self._max_wait_seconds = (
            max_wait_seconds
            if max_wait_seconds is not None
            else getattr(
                config,
                "SPECTATOR_MAX_WAIT_SECONDS",
                300.0,
            )
        )

        self._poll_seconds = (
            poll_seconds
            if poll_seconds is not None
            else getattr(
                config,
                "SPECTATOR_POLL_SECONDS",
                1.0,
            )
        )

        self._max_recoveries = (
            max_recoveries
            if max_recoveries is not None
            else getattr(
                config,
                "SPECTATOR_MAX_RECOVERIES",
                100,
            )
        )

        self._game_launch_cooldown_until = 0.0

        # 冷却控制与持续时间控制
        self._last_unknown_screenshot_at = 0.0
        self._unknown_state_started_at = 0.0

        self.current_state = GameState.UNKNOWN
        self._unknown_screenshot_index = 0

    def _publish_state(
            self,
            state: GameState,
            message: str,
    ) -> None:
        """将状态机状态同步到悬浮窗。"""

        if self._state_callback is None:
            return

        try:
            self._state_callback(
                state,
                message,
            )

        except Exception as error:
            log.exception(
                "刷新状态显示失败：%s",
                error,
            )

    def _publish_observation(
            self,
            state: GameState,
    ) -> None:
        """将当前识别状态和对应截图通知 main。"""

        if self._observation_callback is None:
            return

        screenshot = self._recognizer.last_screenshot

        try:
            self._observation_callback(
                state,
                screenshot,
            )

        except Exception as error:
            log.exception(
                "发布状态观察事件失败：%s",
                error,
            )

    def ensure_spectating(self) -> GameState:
        """持续执行状态转换，直到进入观战或失败。"""

        started_at = time.monotonic()
        recovery_count = 0
        last_state = GameState.UNKNOWN

        while True:
            now = time.monotonic()
            elapsed = now - started_at

            if elapsed >= self._max_wait_seconds:
                self._publish_state(
                    last_state,
                    f"进入观战超时：{last_state.value}",
                )

                log.error(
                    "进入观战超时：最后状态=%s，恢复次数=%d",
                    last_state.value,
                    recovery_count,
                )

                return last_state

            state = self._recognizer.recognize()

            self.current_state = state
            last_state = state

            # 状态机只发布识别结果，不负责采集地图。
            # main.py 收到 JOINING 事件后，
            # 再调用 GameDataCollector.collect_map_name().
            self._publish_observation(state)

            log.info(
                "当前游戏状态：%s",
                state.value,
            )

            # UNKNOWN 冷却和持续时间只针对连续 UNKNOWN 状态。
            # 只要识别到其他状态，就重置。
            if state != GameState.UNKNOWN:
                self._last_unknown_screenshot_at = 0.0
                self._unknown_state_started_at = 0.0

                log.debug(
                    "检测到非 UNKNOWN 状态，"
                    "已重置 UNKNOWN 截图冷却和等待时间。"
                )

            self._publish_state(
                state,
                f"当前游戏状态：{state.value}",
            )
            if state == GameState.JOINING:
                # 地图识别已经通过 observation_callback
                # 交给 main.py 调度。
                #
                # 这里状态机只负责状态转换，
                # 不直接读取或管理地图名称。
                self._publish_state(
                    state,
                    "正在进入服务器",
                )

                self._handle_joining_state()

                # JOINING 子状态结束后，
                # 立即进行下一次状态判定。
                continue
            if state == GameState.SPECTATING:
                self._publish_state(
                    state,
                    "已确认进入观战状态",
                )

                log.info("已确认进入观战状态。")

                return state

            if state == GameState.GAME_NOT_RUNNING:
                if not self._can_start_game():
                    remaining = (
                            self._game_launch_cooldown_until
                            - time.monotonic()
                    )

                    self._publish_state(
                        state,
                        (
                            "游戏尚未运行，"
                            f"启动冷却剩余 "
                            f"{max(0.0, remaining):.1f} 秒"
                        ),
                    )

                    log.warning(
                        "游戏进程仍不存在，但处于启动冷却期，"
                        "剩余 %.1f 秒，本次不重复启动。",
                        max(0.0, remaining),
                    )

                    self._sleep_poll()

                    continue

                if recovery_count >= self._max_recoveries:
                    self._publish_state(
                        state,
                        "游戏启动次数达到上限",
                    )

                    log.error(
                        "游戏启动次数达到上限：%d",
                        self._max_recoveries,
                    )

                    return state

                recovery_count += 1

                self._publish_state(
                    state,
                    "游戏进程不存在，正在启动游戏",
                )

                log.warning(
                    "游戏进程不存在，调用 launch_game()。"
                )

                launched = (
                    self._start_game_if_allowed()
                )

                if not launched:
                    self._publish_state(
                        state,
                        "启动游戏失败",
                    )

                    log.error(
                        "调用 launch_game() 失败。"
                    )

                self._sleep_poll()

                continue

            if state == GameState.UNKNOWN:
                self._publish_state(
                    state,
                    "状态未知，正在判断是否保存截图",
                )

                self._handle_unknown_state()
                self._sleep_poll()

                continue

            if recovery_count >= self._max_recoveries:
                self._publish_state(
                    state,
                    "状态恢复次数达到上限",
                )

                log.error(
                    "状态恢复次数达到上限：%d",
                    self._max_recoveries,
                )

                return state

            recovery_count += 1

            rule = STATE_RULES.get(
                state,
                StateRule(
                    priority=0,
                    action="none",
                    description="无动作",
                ),
            )

            self._publish_state(
                state,
                f"{state.value}：{rule.description}",
            )

            self._execute_action(
                state,
                rule,
            )

            self._sleep_poll()

    def _handle_joining_state(self) -> None:
        """处理 JOINING 状态的加载画面。

        流程：

        1. 使用当前状态识别时保存的截图作为基准画面。
        2. 截取基准画面的九宫格中心区域。
        3. 每隔指定时间重新截图。
        4. 比较中心区域相似度。
        5. 相似度达到阈值，继续等待。
        6. 相似度低于阈值，结束 JOINING 子状态。
        7. 返回 ensure_spectating() 后重新判定状态。
        """

        previous_full_image = (
            self._recognizer.last_screenshot
        )

        if previous_full_image is None:
            log.warning(
                "JOINING 状态没有当前截图，"
                "跳过画面稳定性等待。"
            )
            return

        try:
            previous_center_image = (
                self._recognizer
                .crop_joining_center_region(
                    previous_full_image
                )
            )

        except Exception as error:
            log.exception(
                "截取 JOINING 初始中心区域失败：%s",
                error,
            )
            return

        interval_seconds = max(
            0.05,
            float(
                getattr(
                    config,
                    "JOINING_SCREEN_COMPARE_INTERVAL_SECONDS",
                    0.5,
                )
            ),
        )

        similarity_threshold = float(
            getattr(
                config,
                "JOINING_SCREEN_SIMILARITY_THRESHOLD",
                0.97,
            )
        )

        if not 0.0 <= similarity_threshold <= 1.0:
            log.warning(
                "JOINING 相似度阈值无效：%s，"
                "将使用 0.97",
                similarity_threshold,
            )

            similarity_threshold = 0.97

        log.info(
            "进入 JOINING 子状态："
            "每 %.2f 秒比较一次中心区域，"
            "相似度阈值为 %.2f",
            interval_seconds,
            similarity_threshold,
        )

        while True:
            if self._stop_event is not None:
                stopped = self._stop_event.wait(
                    interval_seconds
                )

                if stopped:
                    log.info(
                        "JOINING 子状态检测到停止事件"
                    )
                    return
            else:
                time.sleep(interval_seconds)

            current_full_image = (
                self._recognizer.capture_image()
            )

            if current_full_image is None:
                log.warning(
                    "JOINING 子状态无法取得新截图，"
                    "结束等待并进行下一次状态判定。"
                )
                return

            try:
                current_center_image = (
                    self._recognizer
                    .crop_joining_center_region(
                        current_full_image
                    )
                )

                similarity = (
                    self._recognizer
                    .calculate_image_similarity(
                        previous_center_image,
                        current_center_image,
                    )
                )

            except Exception as error:
                log.exception(
                    "JOINING 画面比较失败：%s",
                    error,
                )
                return

            log.debug(
                "JOINING 画面比较：相似度=%.4f，"
                "阈值=%.4f",
                similarity,
                similarity_threshold,
            )

            if similarity >= similarity_threshold:
                # 画面仍然基本没有变化。
                # 更新基准截图，继续等待下一次截图。
                previous_center_image = (
                    current_center_image
                )

                continue

            log.info(
                "JOINING 画面发生变化："
                "相似度 %.4f 低于阈值 %.4f，"
                "进入下一次状态判定。",
                similarity,
                similarity_threshold,
            )

            return

    def _can_start_game(self) -> bool:
        """判断当前是否允许启动游戏。"""

        return (
                time.monotonic()
                >= self._game_launch_cooldown_until
        )

    def _start_game_if_allowed(self) -> bool:
        """在不违反启动冷却的情况下启动游戏。"""

        if not self._can_start_game():
            remaining = (
                    self._game_launch_cooldown_until
                    - time.monotonic()
            )

            log.warning(
                "游戏启动仍处于冷却期，"
                "剩余 %.1f 秒，跳过启动。",
                max(0.0, remaining),
            )

            return False

        try:
            launched = self._controller.launch_game()

        except Exception as error:
            log.exception(
                "启动游戏失败：%s",
                error,
            )

            return False

        if not launched:
            return False

        cooldown_seconds = max(
            0.0,
            float(
                getattr(
                    config,
                    "GAME_LAUNCH_COOLDOWN_SECONDS",
                    180.0,
                )
            ),
        )

        self._game_launch_cooldown_until = (
                time.monotonic()
                + cooldown_seconds
        )

        log.warning(
            "游戏已启动，进入 %.1f 秒启动冷却期。",
            cooldown_seconds,
        )

        return True

    def _handle_unknown_state(self) -> None:
        """处理 UNKNOWN 状态。持续 60 秒后才截图。"""

        now = time.monotonic()

        # 记录首次进入 UNKNOWN 状态的时间
        if self._unknown_state_started_at == 0.0:
            self._unknown_state_started_at = now

        # 定义触发截图的持续等待时间
        wait_threshold = max(
            0.0,
            float(
                getattr(
                    config,
                    "UNKNOWN_SCREENSHOT_WAIT_SECONDS",
                    60.0,
                )
            ),
        )

        elapsed_since_unknown = now - self._unknown_state_started_at

        # 还没达到 60 秒（或用户配置的时长），不截图，打印日志返回
        if elapsed_since_unknown < wait_threshold:
            remaining_wait = wait_threshold - elapsed_since_unknown
            log.info(
                "当前状态未知，已持续 %.1f 秒，"
                "满 %.1f 秒后将保存截图 (剩余 %.1f 秒)。",
                elapsed_since_unknown,
                wait_threshold,
                remaining_wait
            )
            return

        cooldown_seconds = max(
            0.0,
            float(
                getattr(
                    config,
                    "UNKNOWN_SCREENSHOT_COOLDOWN_SECONDS",
                    60.0,
                )
            ),
        )

        # 已经满 60 秒，检查是否还在截图冷却期（影响后续的连续截图）
        if (
                self._last_unknown_screenshot_at > 0
                and (
                now
                - self._last_unknown_screenshot_at
                < cooldown_seconds
        )
        ):
            remaining_cd = (
                    cooldown_seconds
                    - (
                            now
                            - self._last_unknown_screenshot_at
                    )
            )

            log.warning(
                "当前状态未知，截图处于冷却期，"
                "剩余 %.1f 秒；继续正常检测。",
                remaining_cd,
            )

            return

        saved = self._save_unknown_screenshot()

        if saved:
            self._last_unknown_screenshot_at = now

            log.warning(
                "持续 UNKNOWN 状态达到条件，截图已保存。"
                "下一次截图冷却 %.1f 秒，"
                "不影响状态检测循环。",
                cooldown_seconds,
            )

    def _execute_action(
            self,
            state: GameState,
            rule: StateRule,
    ) -> None:
        """根据状态规则请求 GameController 执行动作。

        状态机只负责决定应该执行哪个动作，
        具体的点击、启动、重启由 GameController 完成。
        """

        action = rule.action
        args = rule.action_args

        log.info(
            "状态机请求执行动作：state=%s，action=%s，说明=%s",
            state.value,
            action,
            rule.description,
        )

        if action == "none":
            return

        if action == "wait":
            self._wait(
                rule.description,
                float(args.get("duration", 1.0)),
            )
            return

        if action == "click":
            coords = args.get("coords")

            if (
                    not isinstance(coords, (tuple, list))
                    or len(coords) != 2
            ):
                log.error("点击坐标无效：%s", coords)
                return

            clicked = self._controller.click_position(
                x=int(coords[0]),
                y=int(coords[1]),
            )

            if not clicked:
                log.error("游戏控制器点击失败：%s", coords)

            self._wait(
                "等待点击动作生效",
                float(args.get("delay", 1.0)),
            )
            return

        if action == "focus_window":
            focused = self._controller.focus_game_window()

            if not focused:
                log.error("游戏窗口置前失败")

            self._wait(
                "等待游戏窗口获得焦点",
                float(args.get("delay", 1.0)),
            )
            return

        if action == "start_game":
            launched = self._start_game_if_allowed()

            if not launched:
                log.error("游戏启动失败或处于冷却期")
                return

            self._wait(
                "等待游戏启动",
                float(args.get("delay", 0.0)),
            )
            return

        if action == "restart_game":
            if not self._can_start_game():
                remaining = (
                        self._game_launch_cooldown_until
                        - time.monotonic()
                )

                log.warning(
                    "游戏仍处于启动冷却期，"
                    "剩余 %.1f 秒，跳过重启",
                    max(0.0, remaining),
                )
                return

            restarted = self._controller.restart_game()

            if not restarted:
                log.error("游戏重启失败")
                return

            cooldown_seconds = max(
                0.0,
                float(
                    getattr(
                        config,
                        "GAME_LAUNCH_COOLDOWN_SECONDS",
                        180.0,
                    )
                ),
            )

            self._game_launch_cooldown_until = (
                    time.monotonic()
                    + cooldown_seconds
            )

            return

        log.warning("未知动作：%s", action)

    def _save_unknown_screenshot(self) -> bool:
        """保存 UNKNOWN 状态截图。"""

        image = self._recognizer.last_screenshot

        if image is None:
            log.warning(
                "UNKNOWN 状态没有可保存的截图。"
            )

            return False

        try:
            output_dir = Path(
                getattr(
                    config,
                    "DEBUG_OUTPUT_DIR",
                    "./debug_output",
                )
            )

            output_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            self._unknown_screenshot_index += 1

            timestamp = datetime.now().strftime(
                "%Y%m%d_%H%M%S_%f"
            )

            filename = (
                f"unknown_{timestamp}_"
                f"{self._unknown_screenshot_index}.png"
            )

            output_path = output_dir / filename

            saved = write_image(
                output_path,
                image,
            )

            if not saved:
                log.error(
                    "UNKNOWN 状态截图保存失败：%s",
                    output_path,
                )

                return False

            log.warning(
                "UNKNOWN 状态截图已保存：%s",
                output_path,
            )

            return True

        except Exception as error:
            log.exception(
                "保存 UNKNOWN 状态截图失败：%s",
                error,
            )

            return False

    @staticmethod
    def _crop(
            image: np.ndarray,
            box: tuple[int, int, int, int],
    ) -> np.ndarray:
        left, top, right, bottom = box

        if image is None or image.size == 0:
            raise ValueError("截图为空")

        if right <= left or bottom <= top:
            raise ValueError(
                f"无效坐标区域：{box}"
            )

        height, width = image.shape[:2]

        left = max(0, min(left, width))
        right = max(0, min(right, width))
        top = max(0, min(top, height))
        bottom = max(0, min(bottom, height))

        if right <= left or bottom <= top:
            raise ValueError(
                f"裁剪区域为空：{box}"
            )

        return image[top:bottom, left:right].copy()

    @staticmethod
    def _wait(
            message: str,
            seconds: float,
    ) -> None:
        seconds = max(0.0, seconds)

        log.info(
            "%s：等待 %.1f 秒",
            message,
            seconds,
        )

        if seconds > 0:
            time.sleep(seconds)

    def _sleep_poll(self) -> None:
        time.sleep(
            max(
                0.05,
                float(self._poll_seconds),
            )
        )
