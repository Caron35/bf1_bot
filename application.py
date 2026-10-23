# application.py

from __future__ import annotations

import json
import logging
import threading
import queue
import time
from datetime import datetime
from pathlib import Path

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
from image_utils import read_image, write_image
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
        self._signal_file = SignalFileService(config.SIGNAL_FILE)
        self._overlay = OverlayService(config.ENABLE_OVERLAY)
        self._status = RuntimeStatus()
        self._status_lock = threading.Lock()  # 保护UI状态多线程写入

        # 截图处理队列 (最大缓存5张)
        self._image_queue = queue.Queue(maxsize=5)
        self._analyze_thread: threading.Thread | None = None

        # ====================================================
        # 2. 基础识别器
        # ====================================================
        self._ocr = OcrRecognizer(tesseract_cmd=config.TESSERACT_CMD)
        self._template_recognizer = TemplateRecognizer()
        self._objective_recognizer = ActiveObjectiveRecognizer(
            DebugImageWriter(config.DEBUG_OUTPUT_DIR)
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
        self._game_state_recognizer = GameStateRecognizer(ocr_engine=self._ocr)

        # ====================================================
        # 5. 数据收集器
        # ====================================================
        self._collector = GameDataCollector(
            ocr_engine=self._ocr,
            template_recognizer=self._template_recognizer,
            objective_recognizer=self._objective_recognizer,
        )

        # ====================================================
        # 6. 业务服务
        # ====================================================
        self._detector = ViolationDetector(collector=self._collector)
        self._evidence = EvidenceService(EvidenceFileService(config.EVIDENCE_OUTPUT_DIR))

        # ====================================================
        # 7. 状态机
        # ====================================================
        self._state_machine = SpectatorStateMachine(
            recognizer=self._game_state_recognizer,
            controller=self._controller,
            stop_event=self._stop_event,
            state_callback=self._on_state_machine_update,
            observation_callback=self._on_state_observed,
        )

        # 游戏内获取地图冷却时间，防止频繁按ESC
        self._last_map_retry_time = 0.0

    def _update_status(self, **kwargs) -> None:
        """线程安全的更新悬浮窗状态的方法"""
        with self._status_lock:
            for key, value in kwargs.items():
                setattr(self._status, key, value)
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

    def _clear_map_cache(self) -> None:
        """【新增】清除地图缓存，防止换图或掉线后保留上一局的地图数据"""
        with self._status_lock:
            # 不覆盖 "等待入局后获取..." 这种提示性文字
            if self._status.map_name != "等待入局后获取...":
                self._status.map_name = ""

        if hasattr(self._collector, "current_map_name_en"):
            self._collector.current_map_name_en = None
        if hasattr(self._collector, "current_map_name_cn"):
            self._collector.current_map_name_cn = None

    def start(self) -> None:
        """启动悬浮窗及鼠标四角停止监控。"""
        self._corner_stop_monitor.start()
        self._overlay.start()
        self._update_status(next_action="程序已启动，等待任务")

        run_mode = config.RunMode(config.RUN_MODE)
        log.info("应用程序已启动，运行模式：%s", run_mode.name)
        log.info("安全停止已启用：鼠标移动至屏幕任一角落即可退出")

    def close(self) -> None:
        """关闭鼠标监控、悬浮窗和其他资源。"""
        log.info("程序正在退出")
        self._stop_event.set()
        self._corner_stop_monitor.stop()
        self._overlay.stop()
        if self._analyze_thread and self._analyze_thread.is_alive():
            self._analyze_thread.join(timeout=2.0)

    def run(self) -> None:
        """根据配置选择运行模式。"""
        try:
            run_mode = config.RunMode(config.RUN_MODE)
        except ValueError as error:
            raise ValueError(f"运行模式无效：{config.RUN_MODE!r}") from error

        if run_mode == config.RunMode.SINGLE_IMAGE:
            self._run_single_image()
            return
        if run_mode == config.RunMode.FOLDER:
            self._run_folder()
            return
        if run_mode == config.RunMode.COLLECT_MAP_DATA:
            self._run_map_collection()
            return

        self._run_normal()

    # =========================================================================
    # 地图收集模式专用循环
    # =========================================================================
    def _run_map_collection(self) -> None:
        """专门用于在 1P 视角下挂机切人并疯狂截小地图的模式"""
        log.info("🗺️ 地图数据收集模式启动，等待开关文件：%s", config.SIGNAL_FILE)

        # 准备输出目录
        map_data_dir = getattr(config, "MAP_DATA_DIR", Path(r"D:\Python\bf1_bot\sample\map_data"))
        map_data_dir.mkdir(parents=True, exist_ok=True)
        json_path = map_data_dir / "progress.json"
        max_images = getattr(config, "MAP_DATA_MAX_IMAGES", 1000)

        def load_progress() -> dict:
            if not json_path.exists(): return {}
            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return {}

        def save_progress(data: dict):
            try:
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)
            except Exception as e:
                log.error("保存进度JSON失败: %s", e)

        last_state_check = 0.0
        last_known_state = GameState.UNKNOWN

        while not self._stop_event.is_set():
            if not self._signal_file.is_enabled():
                self._reset_scan_status()
                self._update_status(next_action="等待开关文件")
                self._stop_event.wait(1.0)
                continue

            now = time.monotonic()
            should_check_state = (now - last_state_check >= config.STATE_RECHECK_SECONDS)

            if should_check_state:
                self._update_status(next_action="正在确认游戏状态")
                # 因为在 state_machine 里做了处理，这里会试图达到 SPECTATING_BUT_1P
                state = self._state_machine.ensure_spectating()
                last_known_state = state
                last_state_check = time.monotonic()
                self._update_status(game_state=state)

                # 只有成功达到 1P 视角，才进行后续步骤
                if state != GameState.SPECTATING_BUT_1P:
                    self._update_status(next_action=f"等待进入1P视角，当前：{state.value}")
                    self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                    continue
            else:
                self._update_status(game_state=last_known_state)

            if last_known_state != GameState.SPECTATING_BUT_1P:
                self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                continue

            # ===============================================
            # 1. 保证当前地图已知 (与普通模式同样的 ESC 获取法)
            # ===============================================
            if self._collector.get_current_map_name_en() is None:
                current_time = time.monotonic()
                if current_time - self._last_map_retry_time > 30.0:
                    self._last_map_retry_time = current_time
                    self._update_status(next_action="地图未知，正在按 ESC 尝试获取地图...")

                    if self._controller.press_key("esc"):
                        self._stop_event.wait(1.5)
                        menu_screenshot = self._game_state_recognizer.capture_image()
                        if menu_screenshot is not None:
                            self._collector.collect_ingame_map_name(menu_screenshot)
                        self._controller.press_key("esc")
                        self._stop_event.wait(1.0)

            # 获取地图名称
            en_map = self._collector.get_current_map_name_en()
            if not en_map:
                self._update_status(next_action="无法获取地图名称，等待下一次重试...")
                self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                continue

            cn_map = self._collector.get_current_map_name_cn() or en_map
            self._update_status(map_name=cn_map)

            # ===============================================
            # 2. 判断限额，执行截图存储
            # ===============================================
            progress = load_progress()
            if cn_map not in progress:
                progress[cn_map] = {"count": 0, "completed": False}

            if progress[cn_map]["count"] >= max_images:
                self._update_status(next_action=f"[{cn_map}] 额度已满，正在疯狂切人中")
                progress[cn_map]["completed"] = True
                save_progress(progress)
            else:
                screenshot = self._game_state_recognizer.capture_image()
                if screenshot is not None:
                    map_folder = map_data_dir / cn_map
                    map_folder.mkdir(exist_ok=True)
                    img_name = f"{int(time.time() * 1000)}.png"

                    write_image(map_folder / img_name, screenshot)
                    progress[cn_map]["count"] += 1
                    if progress[cn_map]["count"] >= max_images:
                        progress[cn_map]["completed"] = True
                    save_progress(progress)

                    self._update_status(
                        next_action=f"💾 已保存 [{cn_map}] 第 {progress[cn_map]['count']}/{max_images} 张")
                else:
                    self._update_status(next_action="截图失败")

            # 不论是否截图成功、是否满额，都切下一个玩家刷新视角
            switched = self._controller.select_next_player()
            if not switched:
                log.warning("切换下一名观战玩家失败。")

            self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)

    # =========================================================================
    # 异步分析线程 (消费者) - 普通模式使用
    # =========================================================================
    def _analyze_loop(self) -> None:
        """后台专职线程：依次从队列取出截图进行深度 OCR 和违规判断"""
        log.info("后台 OCR 分析线程已启动。")
        while not self._stop_event.is_set():
            try:
                screenshot = self._image_queue.get(timeout=1.0)
            except queue.Empty:
                continue

            self._update_status(next_action=f"正在分析截图 (队列排队: {self._image_queue.qsize()}/5)")

            try:
                candidates = self._detector.detect(screenshot)
            except Exception as error:
                log.exception("违规检测过程发生异常：%s", error)
                candidates = []

            if self._stop_event.is_set():
                break

            # 提取缓存并更新主界面数据
            with self._status_lock:
                if self._detector.last_player and self._detector.last_server:
                    self._update_collected_data_unsafe(
                        player=self._detector.last_player,
                        server=self._detector.last_server,
                    )
                self._update_violation_status_unsafe(candidates)
                self._overlay.update(self._status)

            # 保存违规证据
            if candidates:
                self._update_status(next_action="正在保存违规证据")
                for candidate in candidates:
                    if self._stop_event.is_set():
                        break
                    try:
                        created = self._evidence.handle(
                            candidate=candidate,
                            player=self._detector.last_player,
                            server=self._detector.last_server,
                        )
                        if created:
                            self._update_status(last_violation=candidate.rule_code)
                    except Exception as error:
                        log.exception("保存违规证据失败：%s", error)

            self._image_queue.task_done()
        log.info("后台 OCR 分析线程已退出。")

    # =========================================================================
    # 主线程截图循环 (生产者) - 普通模式使用
    # =========================================================================
    def _run_normal(self) -> None:
        """正常运行模式：只负责截图和切人。"""
        log.info("正常模式启动，等待开关文件：%s", config.SIGNAL_FILE)

        # 启动后台分析线程
        self._analyze_thread = threading.Thread(target=self._analyze_loop, name="OCR_Analyze_Thread", daemon=True)
        self._analyze_thread.start()

        last_state_check = 0.0
        last_known_state = GameState.UNKNOWN

        while not self._stop_event.is_set():
            if not self._signal_file.is_enabled():
                self._reset_scan_status()
                self._update_status(next_action="等待开关文件")
                self._stop_event.wait(1.0)
                continue

            now = time.monotonic()
            should_check_state = (now - last_state_check >= config.STATE_RECHECK_SECONDS)

            if should_check_state:
                self._update_status(next_action="正在确认游戏状态")
                state = self._state_machine.ensure_spectating()
                last_known_state = state
                last_state_check = time.monotonic()

                self._update_status(game_state=state)

                if state != GameState.SPECTATING:
                    self._update_status(
                        next_action=f"尚未进入观战状态：{state.value}",
                        has_violation=False,
                        violation_type=None,
                        violation_message=""
                    )
                    self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                    continue
            else:
                self._update_status(game_state=last_known_state)

            if last_known_state != GameState.SPECTATING:
                self._update_status(next_action="等待进入观战状态")
                self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
                continue

            # ===============================================
            # 如果已在观战状态，但地图仍为未知，则按 ESC 呼出菜单重新识别
            # ===============================================
            if self._collector.get_current_map_name_en() is None and getattr(self._collector, "is_map_fetch_allowed",
                                                                             True):
                current_time = time.monotonic()
                if current_time - self._last_map_retry_time > 30.0:
                    self._last_map_retry_time = current_time
                    self._update_status(next_action="地图未知，正在按 ESC 尝试获取地图...")
                    log.info("当前观战地图未知，启动游戏内地图识别补救流程...")

                    if self._controller.press_key("esc"):
                        self._stop_event.wait(1.5)
                        menu_screenshot = self._game_state_recognizer.capture_image()
                        if menu_screenshot is not None:
                            self._collector.collect_ingame_map_name(menu_screenshot)
                        self._controller.press_key("esc")
                        self._stop_event.wait(1.0)

                        if self._collector.get_current_map_name_en() is not None:
                            map_cn = self._collector.get_current_map_name_cn() or "未知"
                            self._update_status(map_name=map_cn)
                        else:
                            log.warning("游戏内地图识别失败。你可以在 config.py 中调整 INGAME_MAP_NAME_REGION 坐标。")
                    else:
                        log.warning("按键 ESC 失败，无法进行游戏内地图识别。")

            # ===============================================
            # 队列检查：若队列大于等于 5，暂停截图并等待消费
            # ===============================================
            if self._image_queue.full():
                self._update_status(next_action="分析队列已满 (5/5)，暂停切人，等待后台处理...")
                self._stop_event.wait(1.0)
                continue

            self._update_status(next_action="正在获取游戏截图...")
            screenshot = self._game_state_recognizer.capture_image()

            if screenshot is not None:
                self._image_queue.put(screenshot)
                self._update_status(next_action=f"截图已加入队列 (当前 {self._image_queue.qsize()}/5)，正在切人")

                switched = self._controller.select_next_player()
                if not switched:
                    log.warning("切换下一名观战玩家失败。")

                self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)
            else:
                self._update_status(next_action="当前截图获取失败")
                self._stop_event.wait(config.SCAN_INTERVAL_SECONDS)

    def _on_state_observed(self, state: GameState, screenshot: np.ndarray | None) -> None:
        if state != GameState.JOINING:
            return

        self._update_status(
            map_name="等待入局后获取...",
            next_action="正在进入服务器，将等待部署完毕后获取地图"
        )
        log.info("JOINING 状态确认，已跳过加载界面地图识别，将等待进入战局后按 ESC 获取。")

    def _on_state_machine_update(self, state: GameState, message: str) -> None:
        self._update_status(game_state=state, next_action=message)

        # ==============================================================
        # 【新增逻辑】：脱离对局时自动清除地图缓存
        # ==============================================================
        # 只要状态属于下面这几个“安全状态”，地图就不会发生改变。
        safe_map_states = {
            GameState.SPECTATING,
            GameState.SPECTATING_BUT_1P,
            GameState.SPECTATING_BUT_NOBODY,
            GameState.SPECTATING_BUT_TABLE_TOP,
            GameState.UNKNOWN,  # UNKNOWN 可能是由于一瞬间截错图引起的，不作为地图失效的依据
            GameState.FOCUS_LOST  # 失去焦点地图也没变
        }

        # 如果状态属于 LOADING (黑屏)、JOINING、MAIN_MENU 等脱离了对局的状态
        if state not in safe_map_states:
            if self._collector.get_current_map_name_en() is not None:
                log.info("检测到游戏处于过渡或掉线状态 [%s]，自动清除上一局的地图缓存。", state.value)
                self._clear_map_cache()
        # ==============================================================

    def _reset_scan_status(self) -> None:
        self._status.has_violation = False
        self._status.violation_type = None
        self._status.violation_message = ""
        self._status.last_violation = None

    def _update_collected_data_unsafe(self, player: PlayerSnapshot, server: ServerSnapshot) -> None:
        """内部非线程安全方法，调用方必须加锁"""
        self._status.map_name = server.map_name
        player_ids = getattr(server, "player_ids", [])
        self._status.player_count = len(player_ids)

        self._status.data_values = {
            "击杀": player.kills,
            "死亡": player.deaths,
            "武器": player.weapon or "未知",
            "载具": player.vehicle or "无",
            "争夺据点": player.active_objective or "无",
        }
        self._status.data_values = {k: v for k, v in self._status.data_values.items() if v is not None}

    def _update_violation_status_unsafe(self, candidates: list[ViolationCandidate]) -> None:
        """内部非线程安全方法，调用方必须加锁"""
        if not candidates:
            self._status.has_violation = False
            self._status.violation_type = None
            self._status.violation_message = ""
            return

        candidate = candidates[0]
        self._status.has_violation = True
        self._status.violation_type = candidate.rule_code
        self._status.violation_message = candidate.message
        log.warning("检测到违规：类型=%s，说明=%s", candidate.rule_code, candidate.message)

    def _run_single_image(self) -> None:
        if self._stop_event.is_set(): return

        image_path = config.DEBUG_TARGET_PATH
        self._update_status(next_action=f"正在读取调试图片：{image_path}")
        if not image_path.is_file(): return

        image = read_image(image_path)
        if image is None: return

        if getattr(config, "DEBUG_SKIP_STATE_CHECK", False):
            state = GameState.SPECTATING
        else:
            state = self._game_state_recognizer.recognize_image_state(image)

        candidates = self._detector.detect(image)

        with self._status_lock:
            if self._detector.last_player and self._detector.last_server:
                self._update_collected_data_unsafe(self._detector.last_player, self._detector.last_server)
            self._update_violation_status_unsafe(candidates)
            self._status.game_state = state
            self._status.next_action = "单图测试完成，不执行任何操作"
            self._status.updated_at = datetime.now()
            self._overlay.update(self._status)

    def _run_folder(self) -> None:
        if self._stop_event.is_set(): return
        debug_target = config.DEBUG_TARGET_PATH
        folder = debug_target.parent if debug_target.is_file() else debug_target
        if not folder.is_dir(): return

        image_paths = sorted([p for ext in ("*.png", "*.jpg", "*.jpeg", "*.bmp") for p in folder.glob(ext)])
        skip_state_check = getattr(config, "DEBUG_SKIP_STATE_CHECK", False)

        for index, image_path in enumerate(image_paths, start=1):
            if self._stop_event.is_set(): break
            self._update_status(next_action=f"正在处理第 {index}/{len(image_paths)} 张图片")
            image = read_image(image_path)
            if image is None: continue

            state = GameState.SPECTATING if skip_state_check else self._game_state_recognizer.recognize_image_state(
                image)
            candidates = self._detector.detect(image)

            with self._status_lock:
                if self._detector.last_player and self._detector.last_server:
                    self._update_collected_data_unsafe(self._detector.last_player, self._detector.last_server)
                self._update_violation_status_unsafe(candidates)
                self._status.game_state = state
                self._status.data_values["当前图片"] = image_path.name
                self._status.next_action = "图片识别与检测完成"
                self._status.updated_at = datetime.now()
                self._overlay.update(self._status)
