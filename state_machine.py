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
        description="已经进入观战状态 (默认ORBIT视角)",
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
        description="已进入1P观战状态 (默认切出)",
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
        """计算两张图片的像素相似度。"""
        if previous_image is None or current_image is None: return 0.0
        if not isinstance(previous_image, np.ndarray) or not isinstance(current_image, np.ndarray): return 0.0
        if previous_image.size == 0 or current_image.size == 0: return 0.0

        if previous_image.shape != current_image.shape:
            current_height, current_width = current_image.shape[:2]
            previous_image = cv2.resize(previous_image, (current_width, current_height), interpolation=cv2.INTER_AREA)

        previous_gray = cv2.cvtColor(previous_image, cv2.COLOR_BGR2GRAY) if previous_image.ndim == 3 else previous_image
        current_gray = cv2.cvtColor(current_image, cv2.COLOR_BGR2GRAY) if current_image.ndim == 3 else current_image

        previous_gray = previous_gray.astype(np.float32)
        current_gray = current_gray.astype(np.float32)

        difference = cv2.absdiff(previous_gray, current_gray)
        mean_difference = float(np.mean(difference))
        similarity = 1.0 - (mean_difference / 255.0)

        return max(0.0, min(1.0, similarity))

    def _recognize_screenshot(
            self,
            screenshot: np.ndarray,
            image_test_mode: bool = False,
    ) -> GameState:
        """根据截图执行状态识别。"""

        states = sorted(
            (state for state in STATE_RULES if state != GameState.UNKNOWN),
            key=lambda state: (STATE_RULES[state].priority),
            reverse=True,
        )

        for state in states:
            rule = STATE_RULES[state]
            if image_test_mode and rule.check_type in {"window_missing", "focus_lost"}:
                continue

            try:
                matched = self._check_rule(state=state, rule=rule, screenshot=screenshot)
            except Exception as error:
                log.exception("状态检测失败：state=%s，错误：%s", state.value, error)
                matched = False

            if matched:
                self.last_state = state
                return state

        self.last_state = GameState.UNKNOWN
        return self.last_state

    def _check_rule(
            self,
            state: GameState,
            rule: StateRule,
            screenshot: np.ndarray,
    ) -> bool:
        if rule.check_type == "window_missing": return not self._window_exists()
        if rule.check_type == "focus_lost": return self._is_focus_lost()
        if rule.check_type == "black_screen": return self._is_black_screen(image=screenshot, min_black_ratio=(
        BLACK_SCREEN_CONFIG["min_black_ratio"]))
        if rule.check_type != "ocr": return False
        if rule.box is None or not rule.keywords: return False

        region = self._crop(screenshot, rule.box)
        text = self._ocr.recognize(region)
        normalized_text = self._normalize_text(text)

        for keyword in rule.keywords:
            normalized_keyword = self._normalize_text(keyword)
            if normalized_keyword in normalized_text:
                return True

        return False

    @staticmethod
    def _normalize_text(text: str) -> str:
        return "".join(str(text).upper().split())

    @staticmethod
    def _crop(image: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
        left, top, right, bottom = box
        height, width = image.shape[:2]
        left = max(0, min(left, width))
        right = max(0, min(right, width))
        top = max(0, min(top, height))
        bottom = max(0, min(bottom, height))
        return image[top:bottom, left:right].copy()

    @staticmethod
    def _is_black_screen(image: np.ndarray, min_black_ratio: float = 0.80) -> bool:
        if image is None or image.size == 0: return False
        if image.ndim == 3:
            pure_black_mask = np.all(image == 0, axis=2)
        elif image.ndim == 2:
            pure_black_mask = image == 0
        else:
            return False
        pure_black_ratio = float(np.mean(pure_black_mask))
        return pure_black_ratio >= min_black_ratio

    @staticmethod
    def _is_game_process_running() -> bool:
        process_name = str(config.GAME_PROCESS_NAME).lower()
        for process in psutil.process_iter(["name"]):
            try:
                name = process.info.get("name")
                if name and name.lower() == process_name: return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False

    @staticmethod
    def _window_exists() -> bool:
        try:
            import win32gui
            window_title = getattr(config, "GAME_WINDOW_TITLE", "Battlefield™ 1")
            return bool(win32gui.FindWindow(None, window_title))
        except ImportError:
            return True
        except Exception:
            return True

    @staticmethod
    def _is_focus_lost() -> bool:
        try:
            import win32gui
            window_title = getattr(config, "GAME_WINDOW_TITLE", "Battlefield™ 1")
            hwnd = win32gui.FindWindow(None, window_title)
            if not hwnd: return False
            return hwnd != win32gui.GetForegroundWindow()
        except ImportError:
            return False
        except Exception:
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
        self._observation_callback = observation_callback

        self._max_wait_seconds = max_wait_seconds if max_wait_seconds is not None else getattr(config,
                                                                                               "SPECTATOR_MAX_WAIT_SECONDS",
                                                                                               300.0)
        self._poll_seconds = poll_seconds if poll_seconds is not None else getattr(config, "SPECTATOR_POLL_SECONDS",
                                                                                   1.0)
        self._max_recoveries = max_recoveries if max_recoveries is not None else getattr(config,
                                                                                         "SPECTATOR_MAX_RECOVERIES",
                                                                                         100)

        self._game_launch_cooldown_until = 0.0
        self._last_unknown_screenshot_at = 0.0
        self._unknown_state_started_at = 0.0
        self.current_state = GameState.UNKNOWN
        self._unknown_screenshot_index = 0

    def _publish_state(self, state: GameState, message: str) -> None:
        if self._state_callback:
            try:
                self._state_callback(state, message)
            except Exception as error:
                log.exception("刷新状态显示失败：%s", error)

    def _publish_observation(self, state: GameState) -> None:
        if self._observation_callback:
            try:
                self._observation_callback(state, self._recognizer.last_screenshot)
            except Exception as error:
                log.exception("发布状态观察事件失败：%s", error)

    def ensure_spectating(self) -> GameState:
        """持续执行状态转换，直到进入观战或失败。"""
        started_at = time.monotonic()
        recovery_count = 0
        last_state = GameState.UNKNOWN

        # 动态读取当前是否处于地图收集模式
        run_mode = config.RunMode(getattr(config, "RUN_MODE", 0))

        while True:
            now = time.monotonic()
            if now - started_at >= self._max_wait_seconds:
                self._publish_state(last_state, f"进入观战超时：{last_state.value}")
                return last_state

            state = self._recognizer.recognize()
            self.current_state = state
            last_state = state

            self._publish_observation(state)
            log.info("当前游戏状态：%s", state.value)

            if state != GameState.UNKNOWN:
                self._last_unknown_screenshot_at = 0.0
                self._unknown_state_started_at = 0.0

            self._publish_state(state, f"当前游戏状态：{state.value}")

            if state == GameState.JOINING:
                self._publish_state(state, "正在进入服务器")
                self._handle_joining_state()
                continue

            # ==============================================================
            # 核心修改：劫持不同模式下的目标状态 (ORBIT vs 1P)
            # ==============================================================
            if state == GameState.SPECTATING:
                if run_mode == config.RunMode.COLLECT_MAP_DATA:
                    self._publish_state(state, "当前为ORBIT视角，需要切换至1P视角")
                    # 不要 return，让它掉落到下面去执行 rule action（会被我们动态修改）
                else:
                    self._publish_state(state, "已确认进入观战状态")
                    return state

            if state == GameState.SPECTATING_BUT_1P:
                if run_mode == config.RunMode.COLLECT_MAP_DATA:
                    self._publish_state(state, "已确认进入1P观战状态 (地图收集模式)")
                    return state  # 在收集模式下，这就是我们期望的目标状态，直接返回
                # 否则普通模式下不拦截，让它掉落下去执行切出 1P 的动作
            # ==============================================================

            if state == GameState.GAME_NOT_RUNNING:
                if not self._can_start_game():
                    self._sleep_poll()
                    continue
                if recovery_count >= self._max_recoveries:
                    return state
                recovery_count += 1
                self._start_game_if_allowed()
                self._sleep_poll()
                continue

            if state == GameState.UNKNOWN:
                self._handle_unknown_state()
                self._sleep_poll()
                continue

            if recovery_count >= self._max_recoveries:
                return state
            recovery_count += 1

            rule = STATE_RULES.get(state, StateRule(priority=0, action="none", description="无动作"))
            self._publish_state(state, f"{state.value}：{rule.description}")
            self._execute_action(state, rule)
            self._sleep_poll()

    def _handle_joining_state(self) -> None:
        """处理 JOINING 状态的加载画面。"""
        previous_full_image = self._recognizer.last_screenshot
        if previous_full_image is None: return
        try:
            previous_center_image = self._recognizer.crop_joining_center_region(previous_full_image)
        except Exception:
            return
        interval_seconds = max(0.05, float(getattr(config, "JOINING_SCREEN_COMPARE_INTERVAL_SECONDS", 0.5)))
        similarity_threshold = float(getattr(config, "JOINING_SCREEN_SIMILARITY_THRESHOLD", 0.97))

        while True:
            if self._stop_event is not None and self._stop_event.wait(interval_seconds):
                return
            elif self._stop_event is None:
                time.sleep(interval_seconds)

            current_full_image = self._recognizer.capture_image()
            if current_full_image is None: return

            try:
                current_center_image = self._recognizer.crop_joining_center_region(current_full_image)
                similarity = self._recognizer.calculate_image_similarity(previous_center_image, current_center_image)
            except Exception:
                return

            if similarity >= similarity_threshold:
                previous_center_image = current_center_image
                continue
            return

    def _can_start_game(self) -> bool:
        return time.monotonic() >= self._game_launch_cooldown_until

    def _start_game_if_allowed(self) -> bool:
        if not self._can_start_game(): return False
        try:
            launched = self._controller.launch_game()
        except Exception:
            return False
        if not launched: return False

        cooldown_seconds = max(0.0, float(getattr(config, "GAME_LAUNCH_COOLDOWN_SECONDS", 180.0)))
        self._game_launch_cooldown_until = time.monotonic() + cooldown_seconds
        return True

    def _handle_unknown_state(self) -> None:
        now = time.monotonic()
        if self._unknown_state_started_at == 0.0: self._unknown_state_started_at = now
        wait_threshold = max(0.0, float(getattr(config, "UNKNOWN_SCREENSHOT_WAIT_SECONDS", 60.0)))
        elapsed = now - self._unknown_state_started_at

        if elapsed < wait_threshold: return

        cooldown_seconds = max(0.0, float(getattr(config, "UNKNOWN_SCREENSHOT_COOLDOWN_SECONDS", 60.0)))
        if self._last_unknown_screenshot_at > 0 and (now - self._last_unknown_screenshot_at < cooldown_seconds): return

        if self._save_unknown_screenshot():
            self._last_unknown_screenshot_at = now

    def _execute_action(self, state: GameState, rule: StateRule) -> None:
        """根据状态规则请求 GameController 执行动作。"""
        action = rule.action
        args = dict(rule.action_args)

        # 动态读取当前是否处于地图收集模式
        run_mode = config.RunMode(getattr(config, "RUN_MODE", 0))

        # ==============================================================
        # 核心修改：动态替换动作指令
        # ==============================================================
        if run_mode == config.RunMode.COLLECT_MAP_DATA:
            if state == GameState.SPECTATING:
                # 原本处于 ORBIT 是对的(none)，但在收集模式下需要切入 1P
                action = "click"
                args = {"coords": config.SCREEN_POINTS["CHANGE_SPECTATOR_VIEW"], "delay": 1.0}
                log.info("地图数据收集模式：当前处于 ORBIT，正在点击切换至 1P 视角...")
            elif state == GameState.SPECTATING_BUT_1P:
                # 原本处于 1P 是错的(click)，但在收集模式下是对的(none)
                action = "none"
                log.info("地图数据收集模式：已处于 1P，保持视角。")
        # ==============================================================

        if action == "none": return
        if action == "wait":
            self._wait(rule.description, float(args.get("duration", 1.0)))
            return
        if action == "click":
            coords = args.get("coords")
            if isinstance(coords, (tuple, list)) and len(coords) == 2:
                self._controller.click_position(x=int(coords[0]), y=int(coords[1]))
            self._wait("等待点击动作生效", float(args.get("delay", 1.0)))
            return
        if action == "focus_window":
            self._controller.focus_game_window()
            self._wait("等待游戏窗口获得焦点", float(args.get("delay", 1.0)))
            return
        if action == "start_game":
            self._start_game_if_allowed()
            self._wait("等待游戏启动", float(args.get("delay", 0.0)))
            return
        if action == "restart_game":
            if self._can_start_game():
                self._controller.restart_game()
                self._game_launch_cooldown_until = time.monotonic() + max(0.0, float(
                    getattr(config, "GAME_LAUNCH_COOLDOWN_SECONDS", 180.0)))
            return

    def _save_unknown_screenshot(self) -> bool:
        image = self._recognizer.last_screenshot
        if image is None: return False
        try:
            output_dir = Path(getattr(config, "DEBUG_OUTPUT_DIR", "./debug_output"))
            output_dir.mkdir(parents=True, exist_ok=True)
            self._unknown_screenshot_index += 1
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            output_path = output_dir / f"unknown_{timestamp}_{self._unknown_screenshot_index}.png"
            return write_image(output_path, image)
        except Exception:
            return False

    @staticmethod
    def _wait(message: str, seconds: float) -> None:
        seconds = max(0.0, seconds)
        if seconds > 0: time.sleep(seconds)

    def _sleep_poll(self) -> None:
        time.sleep(max(0.05, float(self._poll_seconds)))