# application.py

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

import numpy as np

import config
from corner_stop_monitor import CornerStopMonitor
from data_collector import GameDataCollector
from evidence_processing import EvidenceService
from file_service import (
    DebugImageWriter,
    EvidenceFileService,
    SignalFileService,
)
from game_controller import GameController
from image_utils import read_image
from models import (
    GameState,
    PlayerSnapshot,
    RuntimeStatus,
    ServerSnapshot,
    ViolationCandidate,
)
from objective_recognizer import ActiveObjectiveRecognizer
from overlay import OverlayService
from recognizer import (
    OcrRecognizer,
    TemplateRecognizer,
)
from state_machine import (
    STATE_RULES,
    GameStateRecognizer,
    SpectatorStateMachine,
)
from violation_detector import ViolationDetector

log = logging.getLogger("主程序")


class Application:
    def __init__(self) -> None:
        # ====================================================
        # 1. 停止事件和基础服务
        # ====================================================

        self._stop_event = threading.Event()

        self._corner_stop_monitor = CornerStopMonitor(
            stop_event=self._stop_event,
            corner_margin=5,
            check_interval=0.05,
        )

        self._signal_file = SignalFileService(
            config.SIGNAL_FILE
        )

        self._overlay = OverlayService(
            config.ENABLE_OVERLAY
        )

        self._status = RuntimeStatus()

        # ====================================================
        # 2. 基础识别器
        # ====================================================

        self._ocr = OcrRecognizer(
            tesseract_cmd=config.TESSERACT_CMD,
        )

        self._template_recognizer = TemplateRecognizer()

        self._objective_recognizer = (
            ActiveObjectiveRecognizer(
                DebugImageWriter(
                    config.DEBUG_OUTPUT_DIR
                )
            )
        )

        # ====================================================
        # 3. 游戏控制器
        # ====================================================

        self._controller = GameController(
            config.GAME_EXECUTABLE,
            config.GAME_PROCESS_NAME,
        )

        # ====================================================
        # 4. 状态识别器
        # ====================================================

        self._game_state_recognizer = (
            GameStateRecognizer(
                ocr_engine=self._ocr,
            )
        )

        # ====================================================
        # 5. 数据收集器
        # ====================================================

        self._collector = GameDataCollector(
            ocr_engine=self._ocr,
            template_recognizer=(
                self._template_recognizer
            ),
            objective_recognizer=(
                self._objective_recognizer
            ),
        )

        # ====================================================
        # 6. 业务服务
        # ====================================================

        self._detector = ViolationDetector(
            collector=self._collector
        )

        self._evidence = EvidenceService(
            EvidenceFileService(
                config.EVIDENCE_OUTPUT_DIR
            )
        )

        # ====================================================
        # 7. 状态机
        # ====================================================

        self._state_machine = SpectatorStateMachine(
            recognizer=self._game_state_recognizer,
            controller=self._controller,
            stop_event=self._stop_event,
            state_callback=(
                self._on_state_machine_update
            ),
            observation_callback=(
                self._on_state_observed
            ),
        )

    def start(self) -> None:
        """启动悬浮窗及鼠标四角停止监控。"""

        self._corner_stop_monitor.start()
        self._overlay.start()

        self._status.next_action = (
            "程序已启动，等待任务"
        )
        self._status.updated_at = datetime.now()

        self._overlay.update(self._status)

        run_mode = config.RunMode(
            config.RUN_MODE
        )

        log.info(
            "应用程序已启动，运行模式：%s",
            run_mode.name,
        )

        log.info(
            "安全停止已启用："
            "鼠标移动至屏幕任一角落即可退出"
        )

    def close(self) -> None:
        """关闭鼠标监控、悬浮窗和其他资源。"""

        log.info("程序正在退出")

        self._stop_event.set()
        self._corner_stop_monitor.stop()
        self._overlay.stop()

    def run(self) -> None:
        """根据配置选择运行模式。"""

        try:
            run_mode = config.RunMode(
                config.RUN_MODE
            )

        except ValueError as error:
            raise ValueError(
                f"运行模式无效：{config.RUN_MODE!r}"
            ) from error

        if run_mode == config.RunMode.SINGLE_IMAGE:
            self._run_single_image()
            return

        if run_mode == config.RunMode.FOLDER:
            self._run_folder()
            return

        self._run_normal()

    def _run_normal(self) -> None:
        """正常运行模式。"""

        log.info(
            "正常模式启动，等待开关文件：%s",
            config.SIGNAL_FILE,
        )

        last_state_check = 0.0
        last_known_state = GameState.UNKNOWN

        while not self._stop_event.is_set():
            # 开关文件不存在：暂停扫描。
            if not self._signal_file.is_enabled():
                self._reset_scan_status()

                self._status.next_action = (
                    "等待开关文件"
                )
                self._status.updated_at = datetime.now()

                self._overlay.update(self._status)

                self._stop_event.wait(1.0)
                continue

            # 状态检查。
            now = time.monotonic()

            should_check_state = (
                    now - last_state_check
                    >= config.STATE_RECHECK_SECONDS
            )

            if should_check_state:
                self._status.next_action = (
                    "正在确认游戏状态"
                )
                self._overlay.update(self._status)

                state = (
                    self._state_machine
                    .ensure_spectating()
                )

                last_known_state = state
                last_state_check = time.monotonic()

                self._status.game_state = state
                self._status.updated_at = datetime.now()

                # 非观战状态禁止进入数据采集。
                if state != GameState.SPECTATING:
                    self._status.next_action = (
                        "尚未进入观战状态："
                        f"{state.value}"
                    )

                    self._status.has_violation = False
                    self._status.violation_type = None
                    self._status.violation_message = ""

                    self._overlay.update(self._status)

                    self._stop_event.wait(
                        config.SCAN_INTERVAL_SECONDS
                    )
                    continue

            else:
                # 保留当前状态，避免悬浮窗状态被无意义覆盖。
                self._status.game_state = last_known_state

            # 只有 SPECTATING 才允许采集。
            if (
                    self._status.game_state
                    != GameState.SPECTATING
            ):
                self._status.next_action = (
                    "等待进入观战状态"
                )
                self._overlay.update(self._status)

                self._stop_event.wait(
                    config.SCAN_INTERVAL_SECONDS
                )
                continue

            # 获取截图与违规检测
            self._status.next_action = "正在获取游戏截图与检测违规"
            self._overlay.update(self._status)

            try:
                screenshot = self._game_state_recognizer.capture_image()
                if screenshot is None:
                    log.warning("无法获取当前截图，跳过本轮检测")
                    self._status.next_action = "当前截图获取失败"
                    self._status.updated_at = datetime.now()
                    self._overlay.update(self._status)
                    self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                    continue

                # ==========================================
                # 直接统一进行短路检测 (内部自动按需获取数据)
                # ==========================================
                candidates = self._detector.detect(screenshot)

            except Exception as error:
                log.exception("违规检测过程发生异常：%s", error)
                candidates = []

            if self._stop_event.is_set():
                return

            # ==========================================
            # 检测完成后，从 detector 取出缓存数据更新 UI
            # ==========================================
            if self._detector.last_player and self._detector.last_server:
                self._update_collected_data(
                    player=self._detector.last_player,
                    server=self._detector.last_server,
                )

            # 更新当前违规状态并在悬浮窗展示
            self._update_violation_status(candidates)

            # 保存证据
            if candidates:
                self._status.next_action = "正在保存违规证据"
                self._overlay.update(self._status)

                for candidate in candidates:
                    if self._stop_event.is_set():
                        return
                    try:
                        created = self._evidence.handle(
                            candidate=candidate,
                            player=self._detector.last_player,
                            server=self._detector.last_server,
                        )
                        if created:
                            self._status.last_violation = candidate.rule_code
                    except Exception as error:
                        log.exception("保存违规证据失败：%s", error)

                self._status.next_action = "违规证据处理完成"

            else:
                self._status.next_action = "当前玩家检测正常，准备下一次扫描"

            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

            # 执行下一次扫描
            self._status.next_action = "正在切换下一名观战玩家"
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

            switched = self._controller.select_next_player()
            if not switched:
                log.warning("切换下一名观战玩家失败。")

            self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)

    def _on_state_observed(
            self,
            state: GameState,
            screenshot: np.ndarray | None,
    ) -> None:
        """接收状态机识别结果，并调度数据采集。"""

        if state != GameState.JOINING:
            return

        if screenshot is None:
            log.warning(
                "识别到 JOINING，但没有可用截图，"
                "无法获取地图名称",
            )
            return

        map_name_en = self._collector.collect_map_name(
            screenshot
        )

        if map_name_en is None:
            self._status.next_action = (
                "正在进入服务器，地图识别失败"
            )
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

            log.warning(
                "JOINING 状态下地图名称识别失败"
            )
            return

        map_name_cn = (
            self._collector.get_current_map_name_cn()
        )

        display_map_name = (
                map_name_cn
                or map_name_en
                or "未识别"
        )

        self._status.map_name = display_map_name
        self._status.next_action = (
            "正在进入服务器，"
            f"当前地图：{display_map_name}"
        )
        self._status.updated_at = datetime.now()

        self._overlay.update(self._status)

        log.info(
            "JOINING 地图识别完成：英文名=%s，中文名=%s",
            map_name_en,
            map_name_cn or "未知",
        )

    def _on_state_machine_update(
            self,
            state: GameState,
            message: str,
    ) -> None:
        """接收状态机状态并刷新悬浮窗。"""

        self._status.game_state = state
        self._status.next_action = message
        self._status.updated_at = datetime.now()

        self._overlay.update(self._status)

    def _reset_scan_status(self) -> None:
        """暂停扫描时重置扫描状态。"""

        self._status.has_violation = False
        self._status.violation_type = None
        self._status.violation_message = ""
        self._status.last_violation = None

    def _update_collected_data(
            self,
            player: PlayerSnapshot,
            server: ServerSnapshot,
    ) -> None:
        """将采集到的数据转换为悬浮窗显示数据。"""

        self._status.map_name = server.map_name

        player_ids = getattr(
            server,
            "player_ids",
            [],
        )

        self._status.player_count = len(player_ids)

        self._status.data_values = {
            "击杀": player.kills,
            "死亡": player.deaths,
            "武器": player.weapon or "未知",
            "载具": player.vehicle or "无",
            "争夺据点": (
                    player.active_objective or "无"
            ),
        }

        self._status.data_values = {
            key: value
            for key, value in (
                self._status.data_values.items()
            )
            if value is not None
        }

    def _update_violation_status(
            self,
            candidates: list[ViolationCandidate],
    ) -> None:
        """更新当前违规状态。"""

        if not candidates:
            self._status.has_violation = False
            self._status.violation_type = None
            self._status.violation_message = ""
            return

        candidate = candidates[0]

        self._status.has_violation = True
        self._status.violation_type = candidate.rule_code
        self._status.violation_message = candidate.message

        log.warning(
            "检测到违规：类型=%s，说明=%s",
            candidate.rule_code,
            candidate.message,
        )

    def _run_single_image(self) -> None:
        """单张图片状态调试模式。
        测试模式下，会强制识别并全量获取数据，最后判断违规。
        """

        if self._stop_event.is_set():
            return

        image_path = config.DEBUG_TARGET_PATH

        self._status.next_action = (
            f"正在读取调试图片：{image_path}"
        )
        self._status.updated_at = datetime.now()
        self._overlay.update(self._status)

        log.debug("开始单图状态调试：image=%s", image_path)

        if not image_path.is_file():
            message = f"调试图片不存在：{image_path}"
            log.error(message)
            self._status.game_state = GameState.UNKNOWN
            self._status.next_action = message
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)
            return

        image = read_image(image_path)

        if image is None:
            message = f"无法读取调试图片：{image_path}"
            log.error(message)
            self._status.game_state = GameState.UNKNOWN
            self._status.next_action = message
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)
            return

        # ====================================================
        # 新增特性：判断是否跳过状态机检测
        # ====================================================
        if getattr(config, "DEBUG_SKIP_STATE_CHECK", False):
            log.debug("已开启 DEBUG_SKIP_STATE_CHECK，跳过状态机验证，直接进入违规检测...")
            state = GameState.SPECTATING
        else:
            state = self._game_state_recognizer.recognize_image_state(image)
            if state == GameState.JOINING:
                self._collector.collect_map_name(image)

        if self._stop_event.is_set():
            return

        # ====================================================
        # 调用违规检测（内部检测到测试模式会执行全量数据收集）
        # ====================================================
        candidates = self._detector.detect(image)

        if self._stop_event.is_set():
            return

        # 更新悬浮窗显示全量数据
        if self._detector.last_player and self._detector.last_server:
            self._update_collected_data(
                player=self._detector.last_player,
                server=self._detector.last_server,
            )

        self._update_violation_status(candidates)

        self._status.game_state = state

        if getattr(config, "DEBUG_SKIP_STATE_CHECK", False):
            self._status.data_values["图片状态"] = "已跳过状态识别"
        else:
            self._status.data_values["图片状态"] = state.value

        self._status.next_action = "单图测试完成，不执行任何操作"
        self._status.updated_at = datetime.now()
        self._overlay.update(self._status)

        log.info("单图测试完成。")

    def _run_folder(self) -> None:
        """文件夹批量状态调试模式。
        测试模式下，会强制识别并全量获取每张图片数据，最后判断违规。
        """

        if self._stop_event.is_set():
            return

        debug_target = config.DEBUG_TARGET_PATH

        # 文件夹模式下：
        # - 如果配置的是目录，直接遍历该目录；
        # - 如果配置的是图片，则自动遍历该图片所在的目录。
        if debug_target.is_file():
            folder = debug_target.parent
            log.info(
                "DEBUG_TARGET_PATH 是文件，文件夹测试将自动使用其所在目录：%s",
                folder,
            )
        elif debug_target.is_dir():
            folder = debug_target
        else:
            message = (
                f"调试目标不存在，既不是文件也不是目录："
                f"{debug_target}"
            )
            log.error(message)
            self._status.game_state = GameState.UNKNOWN
            self._status.next_action = message
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)
            return

        image_paths: list = []

        for pattern in (
                "*.png",
                "*.jpg",
                "*.jpeg",
                "*.bmp",
        ):
            image_paths.extend(folder.glob(pattern))

        image_paths = sorted(image_paths)
        total = len(image_paths)

        log.debug("批量状态调试开始：folder=%s，图片数量=%d", folder, total)

        if not image_paths:
            message = f"调试目录中没有找到图片：{folder}"
            log.warning(message)
            self._status.game_state = GameState.UNKNOWN
            self._status.next_action = message
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)
            return

        skip_state_check = getattr(config, "DEBUG_SKIP_STATE_CHECK", False)
        if skip_state_check:
            log.debug("已开启 DEBUG_SKIP_STATE_CHECK，将跳过文件夹内所有图片的状态机验证...")

        for index, image_path in enumerate(image_paths, start=1):
            if self._stop_event.is_set():
                log.info("检测到停止事件，终止文件夹图片处理")
                break

            self._status.next_action = f"正在处理第 {index}/{total} 张图片"
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

            log.debug("开始处理图片：index=%d/%d，image=%s", index, total, image_path)

            image = read_image(image_path)

            if image is None:
                log.warning("跳过无法读取的图片：%s", image_path)
                continue

            # ====================================================
            # 新增特性：判断是否跳过状态机检测
            # ====================================================
            if skip_state_check:
                state = GameState.SPECTATING
            else:
                state = self._game_state_recognizer.recognize_image_state(image)
                if state == GameState.JOINING:
                    self._collector.collect_map_name(image)

            if self._stop_event.is_set():
                break

            # ====================================================
            # 调用违规检测（内部检测到测试模式会执行全量数据收集）
            # ====================================================
            candidates = self._detector.detect(image)

            if self._stop_event.is_set():
                break

            # 更新悬浮窗显示全量数据
            if self._detector.last_player and self._detector.last_server:
                self._update_collected_data(
                    player=self._detector.last_player,
                    server=self._detector.last_server,
                )

            self._update_violation_status(candidates)

            self._status.game_state = state
            self._status.data_values["当前图片"] = image_path.name

            if skip_state_check:
                self._status.data_values["图片状态"] = "已跳过状态识别"
            else:
                self._status.data_values["图片状态"] = state.value

            self._status.next_action = "图片识别与检测完成，不执行任何操作"
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

            log.info("图片 %s 测试完成。", image_path.name)

        if self._stop_event.is_set():
            return

        self._status.next_action = "文件夹批量状态识别与测试完成"
        self._status.updated_at = datetime.now()
        self._overlay.update(self._status)

        log.debug("批量状态调试完成：folder=%s，图片数量=%d", folder, total)
