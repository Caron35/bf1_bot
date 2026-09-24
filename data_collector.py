# data_collector.py

from __future__ import annotations

import logging
import re
import time
import difflib
import requests
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import cv2
import numpy as np

import config
import weapon_data
from map_data import get_map_name_cn, get_map_name_en
from models import PlayerSnapshot, ServerSnapshot
from objective_recognizer import ActiveObjectiveRecognizer

log = logging.getLogger("数据收集")


class GameDataCollector:
    """游戏数据收集器。"""

    def __init__(
            self,
            ocr_engine: Any,
            template_recognizer: Any | None = None,
            objective_recognizer: ActiveObjectiveRecognizer | None = None,
    ) -> None:
        self._ocr = ocr_engine
        self._template_recognizer = template_recognizer
        self._objective_recognizer = objective_recognizer

        if self._ocr is None:
            raise ValueError("GameDataCollector 必须传入 ocr_engine")

        self.current_map_name_en: str | None = None
        self.current_map_name_cn: str | None = None

        self.assets_dir = getattr(config, "ASSETS_DIR", Path("assets"))

        self.class_templates = self._load_templates("classes", "兵种")
        self.bracket_templates = self._load_templates("brackets", "括号")
        self.flag_templates = self._load_templates("flags", "旗帜")
        self.kill_digit_templates = self._load_templates("kill_digits", "击杀数字")
        self.death_digit_templates = self._load_templates("death_digits", "死亡数字")
        self.score_digit_templates = self._load_templates("score_digits", "比分数字")

        self.player_pool_cache: dict[str, dict] = {}
        self.last_pool_update_time: float = 0.0
        self.last_api_success: bool = False
        self._current_matched_api_data: dict | None = None

        # === 新增：是否允许按 ESC 获取地图的开关 ===
        self.is_map_fetch_allowed: bool = True

    def _is_test_mode(self) -> bool:
        if hasattr(config, "RunMode"):
            return getattr(config, "RUN_MODE", None) in (config.RunMode.SINGLE_IMAGE, config.RunMode.FOLDER)
        return False

    def _load_templates(self, sub_folder: str, type_name: str) -> dict[str, np.ndarray]:
        templates = {}
        target_dir = self.assets_dir / sub_folder

        if not target_dir.exists():
            log.warning(f"模板目录不存在: {target_dir}")
            return templates

        for filepath in target_dir.glob("*.[pP][nN][gG]"):
            name = filepath.stem
            try:
                img_array = np.fromfile(str(filepath), dtype=np.uint8)
                img = cv2.imdecode(img_array, cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    templates[name] = img
            except Exception as e:
                log.warning(f"加载模板失败: {filepath.name}, 错误: {e}")

        log.debug(f"已加载 {len(templates)} 个 {type_name} 模板")
        return templates

    @staticmethod
    def _validate_screenshot(screenshot: np.ndarray | None) -> bool:
        if screenshot is None:
            log.warning("截图为空")
            return False
        if not isinstance(screenshot, np.ndarray):
            log.warning("截图类型无效：%s", type(screenshot))
            return False
        if screenshot.size == 0:
            log.warning("截图内容为空")
            return False
        return True

    @staticmethod
    def _crop(image: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
        left, top, right, bottom = box
        if image is None or image.size == 0:
            raise ValueError("截图为空")
        if right <= left or bottom <= top:
            raise ValueError(f"无效坐标区域：{box}")

        height, width = image.shape[:2]
        left = max(0, min(left, width))
        right = max(0, min(right, width))
        top = max(0, min(top, height))
        bottom = max(0, min(bottom, height))

        if right <= left or bottom <= top:
            raise ValueError(f"裁剪区域为空：{box}")

        return image[top:bottom, left:right].copy()

    def _match_digit_templates(self, binary_img: np.ndarray, templates: dict[str, np.ndarray],
                               allowed_digits: list[str]) -> str | None:
        best_match = None
        max_val = 0.0
        for name, template in templates.items():
            if not name: continue
            digit = name[0]
            if digit not in allowed_digits: continue
            _, template_bin = cv2.threshold(template, 127, 255, cv2.THRESH_BINARY)
            if template_bin.shape[0] > binary_img.shape[0] or template_bin.shape[1] > binary_img.shape[1]: continue
            res = cv2.matchTemplate(binary_img, template_bin, cv2.TM_CCOEFF_NORMED)
            _, val, _, _ = cv2.minMaxLoc(res)
            if val > 0.65 and val > max_val:
                max_val = val
                best_match = digit
        return best_match

    @staticmethod
    def _is_equipment_region_visible(region: np.ndarray) -> bool:
        if region is None or region.size == 0: return False
        if len(region.shape) == 3:
            gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        else:
            gray = region

        gray_std = float(np.std(gray))
        low_value = float(np.percentile(gray, 10))
        high_value = float(np.percentile(gray, 90))
        contrast = high_value - low_value

        light_threshold = int(getattr(config, "EQUIPMENT_REGION_LIGHT_PIXEL_THRESHOLD", 170))
        dark_threshold = int(getattr(config, "EQUIPMENT_REGION_DARK_PIXEL_THRESHOLD", 110))

        light_ratio = float(np.count_nonzero(gray >= light_threshold)) / gray.size
        dark_ratio = float(np.count_nonzero(gray <= dark_threshold)) / gray.size

        min_std = float(getattr(config, "EQUIPMENT_REGION_MIN_GRAY_STD", 12.0))
        min_contrast = float(getattr(config, "EQUIPMENT_REGION_MIN_CONTRAST", 35.0))
        min_light_ratio = float(getattr(config, "EQUIPMENT_REGION_MIN_LIGHT_RATIO", 0.003))
        min_dark_ratio = float(getattr(config, "EQUIPMENT_REGION_MIN_DARK_RATIO", 0.15))

        if gray_std < min_std and contrast < min_contrast and light_ratio < min_light_ratio:
            return False
        return (light_ratio >= min_light_ratio and dark_ratio >= min_dark_ratio and contrast >= min_contrast)

    def _ocr_equipment_text(self, screenshot: np.ndarray, box: tuple[int, int, int, int] | None,
                            equipment_type: str) -> str | None:
        if not box: return None
        try:
            region = self._crop(screenshot, box)
        except Exception:
            return None

        if not self._is_equipment_region_visible(region): return None

        try:
            enlarged = cv2.resize(region, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY) if len(enlarged.shape) == 3 else enlarged
            gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
            sharpen_kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float32)
            gray = cv2.filter2D(gray, -1, sharpen_kernel)
            raw_text = self._ocr.recognize(gray)
        except Exception:
            return None

        text = str(raw_text or "").strip()
        if not text: return None
        text = re.sub(r"[\r\n\t]+", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    # ========================================================
    # 地图数据接口
    # ========================================================
    def collect_map_name(self, screenshot: np.ndarray) -> str | None:
        if not self._validate_screenshot(screenshot):
            return None
        try:
            region = self._crop(screenshot, config.JOINING_MAP_NAME_REGION)
            raw_text = self._ocr.recognize(region)
            raw_text = str(raw_text or "").strip()
        except Exception as error:
            log.exception("地图名称 OCR 失败：%s", error)
            return None

        if not raw_text:
            log.warning("[详情] 地图名称 OCR 结果为空")
            return None

        map_text = self._clean_loading_map_text(raw_text)
        if not map_text:
            return None

        map_name_en = get_map_name_en(map_text)
        if map_name_en is None:
            log.warning("[详情] 无法匹配地图名称：OCR 原文=%r，清洗后=%r", raw_text, map_text)
            return None

        self.current_map_name_en = map_name_en
        self.current_map_name_cn = get_map_name_cn(map_name_en)

        log.info(
            f"[详情] 地图识别成功: 英文名='{self.current_map_name_en}', 中文名='{self.current_map_name_cn}' (OCR原文: '{raw_text}')")
        return self.current_map_name_en

    def collect_map_name_cn(self, screenshot: np.ndarray) -> str | None:
        if self.collect_map_name(screenshot) is None:
            return None
        return self.current_map_name_cn

    # def collect_ingame_map_name(self, screenshot: np.ndarray) -> str | None:
    #     """【新增】读取游戏内按 ESC 呼出的暂停菜单中的地图名称"""
    #     if not self._validate_screenshot(screenshot):
    #         return None
    #
    #     # 默认给一个大概在屏幕右上角或中上方的缺省坐标，你可以在 config.py 中覆盖它
    #     # 这里缺省值 (100, 50, 600, 150) 仅作占位，请根据你的分辨率实际调整
    #     box = getattr(config, "INGAME_MAP_NAME_REGION", (100, 50, 600, 150))
    #
    #     try:
    #         region = self._crop(screenshot, box)
    #
    #         # 对游戏内菜单截图可适当做放大处理以提高识别率
    #         enlarged = cv2.resize(region, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    #         gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY) if len(enlarged.shape) == 3 else enlarged
    #
    #         raw_text = self._ocr.recognize(gray)
    #         raw_text = str(raw_text or "").strip()
    #     except Exception as error:
    #         log.exception("游戏内暂停菜单地图名称 OCR 失败：%s", error)
    #         return None
    #
    #     if not raw_text:
    #         log.warning("[详情] 游戏内 ESC 菜单地图 OCR 结果为空")
    #         return None
    #
    #     map_text = self._clean_loading_map_text(raw_text)
    #     if not map_text:
    #         return None
    #
    #     map_name_en = get_map_name_en(map_text)
    #     if map_name_en is None:
    #         log.warning("[详情] 无法匹配游戏内地图名称：OCR 原文=%r，清洗后=%r", raw_text, map_text)
    #         return None
    #
    #     self.current_map_name_en = map_name_en
    #     self.current_map_name_cn = get_map_name_cn(map_name_en)
    #
    #     log.info(
    #         f"[详情] 游戏内 ESC 地图补救识别成功: 英文名='{self.current_map_name_en}', 中文名='{self.current_map_name_cn}'")
    #     return self.current_map_name_en

    def collect_ingame_map_name(self, screenshot: np.ndarray) -> str | None:
        """【新增】读取游戏内按 ESC 呼出的暂停菜单中的地图名称 (附带调试与强制终止)"""
        if not self._validate_screenshot(screenshot):
            return None

        # 默认给一个大概在屏幕右上角或中上方的缺省坐标，你可以在 config.py 中覆盖它
        box = getattr(config, "INGAME_MAP_NAME_REGION", (1560, 30, 1880, 53))

        try:
            region = self._crop(screenshot, box)

            # ==========================================
            # 🚀 高阶 OCR 图像预处理流水线
            # ==========================================
            enlarged = cv2.resize(region, None, fx=3.5, fy=3.5, interpolation=cv2.INTER_CUBIC)
            gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY) if len(enlarged.shape) == 3 else enlarged
            gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
            sharpen_kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float32)
            sharpened = cv2.filter2D(gray, -1, sharpen_kernel)
            _, processed_img = cv2.threshold(sharpened, 160, 255, cv2.THRESH_BINARY_INV)

            # # ==========================================
            # # 🛑 调试专用：保存截图并立刻终止程序
            # # ==========================================
            # import os  # 这里只导入 os 即可，cv2 文件开头已经有了
            #
            # # 1. 保存原图切片 (用来检查坐标是否正确)
            # cv2.imwrite("debug_map_name_original.png", region)
            # # 2. 保存处理后的切片 (用来检查 OCR 能否看清)
            # cv2.imwrite("debug_map_name_processed.png", processed_img)
            #
            # print("\n" + "=" * 60)
            # print("🛑 [调试中断] 已经截取地图名称区域并强制停止程序！")
            # print(f"当前使用的坐标 (INGAME_MAP_NAME_REGION) 为: {box}")
            # print("请去程序主目录下查看以下两张图片：")
            # print("  1. debug_map_name_original.png  (你实际切下来的位置)")
            # print("  2. debug_map_name_processed.png (经过黑白强化后喂给OCR的图)")
            # print("=" * 60 + "\n")
            #
            # # os._exit(0) 会无视任何 try-except，瞬间杀掉当前进程和所有线程
            # os._exit(0)
            # # ==========================================

            raw_text = self._ocr.recognize(processed_img)
            raw_text = str(raw_text or "").strip()

        except Exception as error:
            log.exception("游戏内暂停菜单地图名称 OCR 失败：%s", error)
            return None

        if not raw_text:
            log.warning("[详情] 游戏内 ESC 菜单地图 OCR 结果为空")
            return None

        map_text = self._clean_loading_map_text(raw_text)
        if not map_text:
            return None

        map_name_en = get_map_name_en(map_text)
        if map_name_en is None:
            log.warning("[详情] 无法匹配游戏内地图名称：OCR 原文=%r，清洗后=%r", raw_text, map_text)
            return None

        self.current_map_name_en = map_name_en
        self.current_map_name_cn = get_map_name_cn(map_name_en)

        log.info(
            f"[详情] 游戏内 ESC 地图补救识别成功: 英文名='{self.current_map_name_en}', 中文名='{self.current_map_name_cn}' (OCR原文: '{raw_text}')")
        return self.current_map_name_en

    @staticmethod
    def _clean_loading_map_text(raw_text: str) -> str:
        text = str(raw_text or "").strip()
        if not text: return ""
        text = text.replace("｜", "|").replace("丨", "|").replace("¦", "|")
        if "|" in text:
            text = text.split("|", 1)[0]
        else:
            text = re.split(r"\bCONQUEST\b", text, maxsplit=1, flags=re.IGNORECASE)[0]
        text = re.sub(r"[\r\n\t]+", " ", text)
        text = text.strip(" |｜丨:：-—_")
        return re.sub(r"\s+", " ", text).strip()

    def get_current_map_name_en(self) -> str | None:
        return self.current_map_name_en

    def get_current_map_name_cn(self) -> str | None:
        return self.current_map_name_cn

    def get_current_map_info(self) -> dict[str, str | None]:
        return {"map_name_en": self.current_map_name_en, "map_name_cn": self.current_map_name_cn}

    def clear_map_cache(self) -> None:
        """清空当前的地图缓存"""
        self.current_map_name_en = None
        self.current_map_name_cn = None
        log.info("[数据收集] 地图缓存已清除，等待下一次获取。")


    # ========================================================
    # 玩家数据接口
    # ========================================================
    def collect_player_kills(self, screenshot: np.ndarray) -> int | None:
        if not self._validate_screenshot(screenshot): return None
        digit_boxes = getattr(config, "KILL_DIGIT_BOXES", [])
        if not digit_boxes: return None

        active_slots = []
        slot_data = []
        for i, box in enumerate(digit_boxes):
            try:
                slot_img = self._crop(screenshot, box)
                slot_img_scaled = cv2.resize(slot_img, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
                hsv = cv2.cvtColor(slot_img_scaled, cv2.COLOR_BGR2HSV)
                mask_red = cv2.bitwise_or(
                    cv2.inRange(hsv, np.array([0, 110, 110]), np.array([10, 255, 255])),
                    cv2.inRange(hsv, np.array([170, 110, 110]), np.array([180, 255, 255]))
                )
                kernel = np.ones((2, 2), np.uint8)
                mask_red = cv2.morphologyEx(mask_red, cv2.MORPH_OPEN, kernel)
                red_pixels = cv2.countNonZero(mask_red)
                slot_data.append({'img': mask_red, 'count': red_pixels})
                if red_pixels > 50: active_slots.append(i)
            except Exception:
                slot_data.append(None)

        result_str = ""
        num_active = len(active_slots)
        for i in active_slots:
            data = slot_data[i]
            candidates = list("0123456789")
            if num_active == 3 and i == 0: candidates = ['1']
            best_match = self._match_digit_templates(data['img'], self.kill_digit_templates, candidates)
            if best_match: result_str += best_match

        if result_str.isdigit():
            kills = int(result_str)
            final_kills = 0 if kills > 199 else kills
            log.info(f"[详情] 击杀数识别: 原始拼凑='{result_str}', 最终输出={final_kills} (激活槽位: {active_slots})")
            return final_kills
        return None

    def collect_player_deaths(self, screenshot: np.ndarray) -> int | None:
        if not self._validate_screenshot(screenshot): return None
        digit_boxes = getattr(config, "DEATH_DEATH_BOXES", [])
        if not digit_boxes: return None

        active_slots = []
        slot_data = []
        for i, box in enumerate(digit_boxes):
            try:
                slot_img = self._crop(screenshot, box)
                slot_img_scaled = cv2.resize(slot_img, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
                hsv = cv2.cvtColor(slot_img_scaled, cv2.COLOR_BGR2HSV)
                mask_white = cv2.inRange(hsv, np.array([0, 0, 180]), np.array([180, 50, 255]))
                kernel = np.ones((2, 2), np.uint8)
                mask_white = cv2.morphologyEx(mask_white, cv2.MORPH_OPEN, kernel)
                white_pixels = cv2.countNonZero(mask_white)
                slot_data.append({'img': mask_white, 'count': white_pixels})
                if white_pixels > 25: active_slots.append(i)
            except Exception:
                slot_data.append(None)

        forced_align = False
        if active_slots and max(active_slots) > 0:
            for j in range(max(active_slots)):
                if j not in active_slots:
                    active_slots.append(j)
                    forced_align = True
            active_slots.sort()

        result_str = ""
        for i in active_slots:
            candidates = list("0123456789")
            if i == 0 and len(active_slots) > 1 and slot_data[i] is not None and slot_data[i]['count'] <= 25:
                candidates = ['1']
            elif len(active_slots) == 3 and i == 0:
                candidates = ['1']
            best_match = None
            if slot_data[i] is not None:
                best_match = self._match_digit_templates(slot_data[i]['img'], self.death_digit_templates, candidates)
            if best_match:
                result_str += best_match
            elif i == 0 and len(active_slots) > 1:
                result_str += '1'

        if result_str.isdigit():
            deaths = int(result_str)
            log.info(
                f"[详情] 死亡数识别: 原始拼凑='{result_str}', 最终输出={deaths} (激活槽位: {active_slots}, 修补: {forced_align})")
            return deaths
        return None

    def collect_primary_weapon(self, screenshot: np.ndarray) -> str | None:
        raw_text = self._ocr_equipment_text(screenshot, getattr(config, "PRIMARY_WEAPON", None), "主武器")
        matched = weapon_data.match_primary_weapon(raw_text)
        if raw_text or matched: log.info(f"[详情] 主武器识别: OCR原文='{raw_text}' -> 匹配结果='{matched}'")
        return matched

    def collect_secondary_weapon(self, screenshot: np.ndarray) -> str | None:
        raw_text = self._ocr_equipment_text(screenshot, getattr(config, "SECONDARY_WEAPON", None), "副武器")
        matched = weapon_data.match_secondary_weapon(raw_text)
        if raw_text or matched: log.info(f"[详情] 副武器识别: OCR原文='{raw_text}' -> 匹配结果='{matched}'")
        return matched

    def collect_gadget_1(self, screenshot: np.ndarray) -> str | None:
        raw_text = self._ocr_equipment_text(screenshot, getattr(config, "EQUIPMENT_ONE", None), "配备 1")
        matched = weapon_data.match_gadget(raw_text)
        if raw_text or matched: log.info(f"[详情] 配备1识别: OCR原文='{raw_text}' -> 匹配结果='{matched}'")
        return matched

    def collect_gadget_2(self, screenshot: np.ndarray) -> str | None:
        raw_text = self._ocr_equipment_text(screenshot, getattr(config, "EQUIPMENT_TWO", None), "配备 2")
        matched = weapon_data.match_gadget(raw_text)
        if raw_text or matched: log.info(f"[详情] 配备2识别: OCR原文='{raw_text}' -> 匹配结果='{matched}'")
        return matched

    def _collect_equipment_ocr_values(self, screenshot: np.ndarray) -> dict[str, str | None]:
        return {
            weapon_data.PRIMARY_WEAPON: self._ocr_equipment_text(screenshot, getattr(config, "PRIMARY_WEAPON", None),
                                                                 "主武器"),
            weapon_data.SECONDARY_WEAPON: self._ocr_equipment_text(screenshot,
                                                                   getattr(config, "SECONDARY_WEAPON", None), "副武器"),
            weapon_data.GADGET_1: self._ocr_equipment_text(screenshot, getattr(config, "EQUIPMENT_ONE", None),
                                                           "配备 1"),
            weapon_data.GADGET_2: self._ocr_equipment_text(screenshot, getattr(config, "EQUIPMENT_TWO", None),
                                                           "配备 2"),
        }

    def collect_current_player_loadout(self, screenshot: np.ndarray) -> dict[str, Any]:
        if not self._validate_screenshot(screenshot): return {"skip_check": True, "skip_reason": "invalid_screenshot"}
        class_name = self.collect_player_class(screenshot)
        if not class_name: return {"skip_check": True, "skip_reason": "unknown_class"}
        equip_ocr = self._collect_equipment_ocr_values(screenshot)
        result = weapon_data.recognize_loadout(
            class_name=class_name, primary_weapon_ocr=equip_ocr[weapon_data.PRIMARY_WEAPON],
            secondary_weapon_ocr=equip_ocr[weapon_data.SECONDARY_WEAPON],
            gadget_1_ocr=equip_ocr[weapon_data.GADGET_1], gadget_2_ocr=equip_ocr[weapon_data.GADGET_2],
        )
        result["ocr"] = equip_ocr
        return result

    def collect_player_class(self, screenshot: np.ndarray) -> str | None:
        if not self._validate_screenshot(screenshot): return None
        box = getattr(config, "CLASS_ICON_BOX", None)
        if not box: return None
        try:
            crop_area = self._crop(screenshot, box)
            gray = cv2.cvtColor(crop_area, cv2.COLOR_BGR2GRAY)
            _, processed_crop = cv2.threshold(gray, 220, 255, cv2.THRESH_BINARY)
            if not self.class_templates: return None
            best_match = None
            max_val = 0.0
            for class_name, template in self.class_templates.items():
                if template.shape[0] > processed_crop.shape[0] or template.shape[1] > processed_crop.shape[1]: continue
                res = cv2.matchTemplate(processed_crop, template, cv2.TM_CCOEFF_NORMED)
                _, val, _, _ = cv2.minMaxLoc(res)
                if val > 0.6 and val > max_val:
                    max_val = val
                    best_match = class_name
            if best_match: log.info(f"[详情] 兵种识别成功: '{best_match}'")
            return best_match
        except Exception as e:
            log.warning(f"获取兵种失败: {e}")
            return None

    def collect_player_id(self, screenshot: np.ndarray) -> str | None:
        if not self._validate_screenshot(screenshot): return None
        box = getattr(config, "PLAYER_NAME", None)
        if not box: return None
        self._current_matched_api_data = None
        ocr_player_name = ""
        ocr_clan_tag = ""

        def clean_clan_text(text: str) -> str:
            text = str(text or "").strip()
            text = text.strip(" []【】（）(){}<>《》")
            text = re.sub(r"[^a-zA-Z0-9_-]", "", text)
            return text.strip()

        def clean_player_name(text: str) -> str:
            text = str(text or "").strip()
            text = re.sub(r"\[[^\]]*\]", "", text)
            text = re.sub(r"【[^】]*】", "", text)
            text = re.sub(r"（[^）]*）", "", text)
            text = re.sub(r"\([^)]*\)", "", text)
            text = re.sub(r"\s+", "", text)
            text = re.sub(r"[^a-zA-Z0-9_-]", "", text)
            return text.strip()

        def normalize_ocr_text(text: str) -> str:
            text = str(text or "")
            text = text.replace("【", "[").replace("】", "]").replace("（", "(").replace("）", ")").replace("｜",
                                                                                                        "|").replace(
                "丨", "|")
            text = re.sub(r"[\r\n\t]+", " ", text)
            return re.sub(r"\s+", " ", text).strip()

        def parse_full_text(raw_text: str) -> tuple[str, str]:
            text = normalize_ocr_text(raw_text)
            if not text: return "", ""
            bracket_match = re.search(r"\[\s*([^\]]+?)\s*\]\s*(.+)$", text)
            if bracket_match: return clean_clan_text(bracket_match.group(1)), clean_player_name(bracket_match.group(2))
            return "", clean_player_name(text)

        try:
            crop_name_area = self._crop(screenshot, box)
            gray = cv2.cvtColor(crop_name_area, cv2.COLOR_BGR2GRAY)
            raw_full_text = self._ocr.recognize(gray) or ""
            raw_full_text = normalize_ocr_text(raw_full_text)
            if raw_full_text:
                ocr_clan_tag, ocr_player_name = parse_full_text(raw_full_text)
        except Exception:
            pass

        if not ocr_player_name:
            try:
                crop_name_area = self._crop(screenshot, box)
                gray = cv2.cvtColor(crop_name_area, cv2.COLOR_BGR2GRAY)
                height, width = gray.shape
                left_bracket = self.bracket_templates.get("left")
                right_bracket = self.bracket_templates.get("right")
                left_x, left_width, right_x, right_width = None, 0, None, 0

                if left_bracket is not None and left_bracket.shape[0] <= height and left_bracket.shape[1] <= width:
                    result_left = cv2.matchTemplate(gray, left_bracket, cv2.TM_CCOEFF_NORMED)
                    _, left_score, _, left_location = cv2.minMaxLoc(result_left)
                    if left_score >= 0.75:
                        left_x, left_width = int(left_location[0]), int(left_bracket.shape[1])

                if left_x is not None and right_bracket is not None:
                    search_start = left_x + left_width + 1
                    search_end = min(width, left_x + 180)
                    if search_end > search_start and right_bracket.shape[0] <= height and right_bracket.shape[1] <= (
                            search_end - search_start):
                        search_area = gray[:, search_start:search_end]
                        result_right = cv2.matchTemplate(search_area, right_bracket, cv2.TM_CCOEFF_NORMED)
                        _, right_score, _, right_location = cv2.minMaxLoc(result_right)
                        if right_score >= 0.70:
                            right_x, right_width = search_start + int(right_location[0]), int(right_bracket.shape[1])

                if left_x is not None and right_x is not None and right_x > left_x:
                    clan_start, clan_end = left_x + left_width, right_x
                    if clan_end > clan_start:
                        clan_crop = gray[:, clan_start:clan_end]
                        player_crop = gray[:, right_x + right_width:width]
                        ocr_clan_tag = clean_clan_text(self._ocr.recognize(clan_crop) or "")
                        ocr_player_name = clean_player_name(self._ocr.recognize(player_crop) or "")
                elif left_x is not None:
                    fallback_crop = gray[:, left_x:width]
                    fallback_text = normalize_ocr_text(self._ocr.recognize(fallback_crop) or "")
                    fallback_clan, fallback_player = parse_full_text(fallback_text)
                    if fallback_clan: ocr_clan_tag = fallback_clan
                    if fallback_player: ocr_player_name = fallback_player
            except Exception:
                pass

        ocr_clan_tag = clean_clan_text(ocr_clan_tag)
        ocr_player_name = clean_player_name(ocr_player_name)

        if not ocr_player_name: return None

        if self._is_test_mode():
            self._current_matched_api_data = {
                "ocr_raw_name": ocr_player_name, "ocr_raw_clan": ocr_clan_tag, "match_status": "测试模式跳过API",
                "status_code": 3, "api_is_ok": False, "last_update_time": 0,
            }
            return f"[{ocr_clan_tag}] {ocr_player_name}" if ocr_clan_tag else ocr_player_name

        self._update_player_pool_if_needed()
        match_info = self._get_matched_player_name(ocr_player_name)
        api_payload = {
            "ocr_raw_name": ocr_player_name, "ocr_raw_clan": ocr_clan_tag, "match_status": match_info["status"],
            "status_code": match_info["status_code"], "api_is_ok": match_info["api_is_ok"],
            "last_update_time": match_info["last_update_time"],
        }

        if match_info["status_code"] in (1, 2):
            best_match = match_info.get("best_match")
            if best_match:
                api_player_dict = self.player_pool_cache.get(best_match.lower(), {})
                final_name = api_player_dict.get("name", best_match)
                final_clan = api_player_dict.get("platoon", "")
                api_payload.update(api_player_dict)
                self._current_matched_api_data = api_payload
                return f"[{final_clan}] {final_name}" if final_clan else final_name

        self._current_matched_api_data = api_payload
        return f"[{ocr_clan_tag}] {ocr_player_name}" if ocr_clan_tag else ocr_player_name

    def collect_player_team(self, screenshot: np.ndarray) -> str | None:
        if not self._validate_screenshot(screenshot): return None
        coord = getattr(config, "TEAM_COLOR_CHECK_COORD", None)
        if not coord: return None
        team = "UNKNOWN"
        try:
            x, y = coord
            b, g, r = screenshot[y, x]
            if b > 150 and b > r + 20:
                team = "TEAM1"
            elif r > 150 and r > b + 20:
                team = "TEAM2"
        except Exception:
            pass
        return team

    def collect_active_objective(self, screenshot: np.ndarray) -> str | None:
        if not self._validate_screenshot(screenshot): return None
        if self._objective_recognizer is None: return None
        try:
            objective = self._objective_recognizer.detect(screenshot) or None
            return objective
        except Exception as error:
            return None

    # ========================================================
    # 服务器数据接口
    # ========================================================
    def collect_team_scores(self, screenshot: np.ndarray) -> tuple[int | None, int | None]:
        if not self._validate_screenshot(screenshot): return None, None
        team1_boxes = getattr(config, "SCORE_DIGIT_BOXES_TEAM1", [])
        team2_boxes = getattr(config, "SCORE_DIGIT_BOXES_TEAM2", [])
        score1 = self._parse_score_digits(screenshot, team1_boxes)
        score2 = self._parse_score_digits(screenshot, team2_boxes)
        return score1, score2

    def _parse_score_digits(self, screenshot: np.ndarray, digit_boxes: list) -> int | None:
        if not digit_boxes: return None
        active_slots = []
        slot_data = []
        for i, box in enumerate(digit_boxes):
            try:
                slot_img = self._crop(screenshot, box)
                slot_img_scaled = cv2.resize(slot_img, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
                hsv = cv2.cvtColor(slot_img_scaled, cv2.COLOR_BGR2HSV)
                mask_white = cv2.inRange(hsv, np.array([0, 0, 180]), np.array([180, 50, 255]))
                kernel = np.ones((2, 2), np.uint8)
                mask_white = cv2.morphologyEx(mask_white, cv2.MORPH_OPEN, kernel)
                white_pixels = cv2.countNonZero(mask_white)
                slot_data.append({'img': mask_white, 'count': white_pixels})
                if white_pixels > 50: active_slots.append(i)
            except Exception:
                slot_data.append(None)

        result_str = ""
        for i in active_slots:
            best_match = self._match_digit_templates(slot_data[i]['img'], self.score_digit_templates,
                                                     list("0123456789"))
            if best_match: result_str += best_match

        if result_str.isdigit(): return int(result_str)
        return None

    def collect_team_objective_counts(self, screenshot: np.ndarray) -> tuple[int | None, int | None]:
        if not self._validate_screenshot(screenshot): return None, None
        box = getattr(config, "FLAG_STATUS_REGION", None)
        if not box: return None, None
        try:
            crop = self._crop(screenshot, box)
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            s_channel = hsv[:, :, 1]
            _, binary = cv2.threshold(s_channel, 50, 255, cv2.THRESH_BINARY)
            blue_template = self.flag_templates.get("blue_circle")
            red_template = self.flag_templates.get("red_diamond")

            def count_matches(binary_img, template):
                if template is None: return 0
                if template.shape[0] > binary_img.shape[0] or template.shape[1] > binary_img.shape[1]: return 0
                res = cv2.matchTemplate(binary_img, template, cv2.TM_CCOEFF_NORMED)
                loc = np.where(res >= 0.7)
                matches = [(pt[0], pt[1]) for pt in zip(*loc[::-1])]
                if not matches: return 0
                matches.sort(key=lambda m: m[0])
                filtered_count = 0
                last_x = -100
                min_dist = template.shape[1] // 2
                for (x, y) in matches:
                    if x - last_x > min_dist:
                        filtered_count += 1
                        last_x = x
                return filtered_count

            blue_count = count_matches(binary, blue_template)
            red_count = count_matches(binary, red_template)
            return blue_count, red_count
        except Exception as e:
            return None, None

    # ========================================================
    # API 玩家池抓取与模糊匹配
    # ========================================================
    def _update_player_pool_if_needed(self):
        now = time.time()
        if now - self.last_pool_update_time < 60: return
        server_api_name = getattr(config, "SERVER_API_NAME", None)
        qeqe_url = getattr(config, "SERVER_QEQE_URL", None)
        if not server_api_name and not qeqe_url: return

        new_pool = {}
        success = False

        if qeqe_url:
            headers = {'User-Agent': 'Mozilla/5.0 Chrome/120.0.0.0 Safari/537.36'}
            try:
                resp = requests.get(qeqe_url, headers=headers, timeout=5)
                if resp.status_code == 200:
                    html_text = resp.text.replace('\\"', '"')
                    for match in re.finditer(r'/bf1/players/([^"\\]+)', html_text):
                        name = unquote(match.group(1).strip())
                        if name and name.lower() not in new_pool:
                            new_pool[name.lower()] = {
                                "name": name, "platoon": "", "kills": 0, "deaths": 0,
                                "score": 0, "rank": 0, "ping": 0
                            }
                    if new_pool:
                        success = True
            except Exception:
                pass

        if not success and server_api_name:
            url = "https://api.gametools.network/bf1/players/"
            try:
                resp = requests.get(url, params={'name': server_api_name}, headers={'accept': 'application/json'},
                                    timeout=5)
                if resp.status_code == 200:
                    data = resp.json()
                    for team in data.get('teams', []):
                        for p in team.get('players', []):
                            name = p.get('name')
                            if name:
                                new_pool[name.lower()] = {
                                    "name": name, "platoon": p.get("platoon", ""), "kills": p.get("kills", 0),
                                    "deaths": p.get("deaths", 0), "score": p.get("score", 0), "rank": p.get("rank", 0),
                                    "ping": p.get("ping", 0)
                                }
                    if new_pool: success = True
            except Exception:
                pass

        self.last_api_success = success
        if success:
            self.player_pool_cache = new_pool
            self.last_pool_update_time = now

    def _get_matched_player_name(self, ocr_name: str) -> dict:
        result = {
            "name": ocr_name, "raw": ocr_name, "best_match": None,
            "status": "未匹配", "status_code": 3, "last_update_time": self.last_pool_update_time,
            "api_is_ok": self.last_api_success
        }
        if not ocr_name:
            result["status"] = "OCR结果为空"
            return result
        cache_keys = list(self.player_pool_cache.keys())
        if not cache_keys:
            result["status"] = "缓存为空"
            return result

        ocr_name_lower = ocr_name.lower()
        for name_lower in cache_keys:
            if name_lower == ocr_name_lower:
                real_name = self.player_pool_cache[name_lower]["name"]
                val = self.player_pool_cache.pop(name_lower)
                self.player_pool_cache[name_lower] = val
                result["name"] = real_name
                result["best_match"] = real_name
                result["status"] = "完全匹配"
                result["status_code"] = 1
                return result

        matches = difflib.get_close_matches(ocr_name_lower, cache_keys, n=5, cutoff=0.6)
        if not matches:
            result["status"] = "未找到相似ID"
            return result

        best_match_lower = matches[0]
        real_best_match = self.player_pool_cache[best_match_lower]["name"]
        score1 = difflib.SequenceMatcher(None, ocr_name_lower, best_match_lower).ratio()

        result["best_match"] = real_best_match

        if score1 > 0.9:
            result["name"] = real_best_match
            result["status"] = f"匹配成功(相似度{score1:.2f})"
            result["status_code"] = 2
            return result

        score2 = 0.0
        if len(matches) > 1:
            score2 = difflib.SequenceMatcher(None, ocr_name_lower, matches[1]).ratio()

        if (score1 - score2) > 0.1 or score2 < 0.6:
            result["name"] = real_best_match
            result["status"] = f"匹配成功(唯一候选)"
            result["status_code"] = 2
            return result

        result["status"] = "匹配歧义"
        return result

    def get_last_matched_api_data(self) -> dict | None:
        return self._current_matched_api_data

    def collect_server_map_name(self, screenshot: np.ndarray) -> str | None:
        return self.collect_map_name(screenshot)

    def collect_current_player(self, screenshot: np.ndarray) -> PlayerSnapshot:
        return PlayerSnapshot(
            kills=self.collect_player_kills(screenshot), deaths=self.collect_player_deaths(screenshot),
            weapon=self.collect_primary_weapon(screenshot), secondary_weapon=self.collect_secondary_weapon(screenshot),
            gadget_1=self.collect_gadget_1(screenshot), gadget_2=self.collect_gadget_2(screenshot),
            active_objective=self.collect_active_objective(screenshot),
        )

    def collect_server(self, screenshot: np.ndarray) -> ServerSnapshot:
        map_name = self.current_map_name_en
        return ServerSnapshot(map_name=map_name)

