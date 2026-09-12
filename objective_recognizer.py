# objective_recognizer.py

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

import config
from file_service import DebugImageWriter
from screen import crop

log = logging.getLogger("据点识别")


class ActiveObjectiveRecognizer:
    """识别当前正在争夺的据点字母 A-G。

    输入必须是 BGR 格式的 OpenCV 图片。
    """

    def __init__(
        self,
        debug_writer: DebugImageWriter,
    ) -> None:
        self._debug_writer = debug_writer

    def detect(
            self,
            screenshot: np.ndarray,
    ) -> str:
        """识别当前正在争夺的据点。"""

        if screenshot is None or screenshot.size == 0:
            return ""

        offset = self._find_matched_offset(screenshot)

        if offset is None:
            log.debug("当前争夺据点：颜色采样点未匹配")
            return ""

        left, top, right, bottom = (
            config.ACTIVE_OBJECTIVE_BOX
        )

        roi = crop(
            screenshot,
            (
                left + 3,
                top + offset + 3,
                right - 3,
                bottom + offset - 3,
            ),
        )
        # log.debug( f"{left},{top + offset},{right},{bottom + offset}")
        if roi.size == 0:
            return ""

        if not self._is_grayscale_like(roi):
            log.debug("当前争夺据点：ROI 彩色像素过多")
            return ""

        roi = crop(
            screenshot,
            (
                left ,
                top + offset ,
                right ,
                bottom + offset ,
            ),
        )
        binary = self._adaptive_binary(roi)

        if config.RunMode(config.RUN_MODE) == config.RunMode.SINGLE_IMAGE:
            self._debug_writer.write(
                "latest_active_objective_binary",
                binary,
            )

        letter, candidates = self._match_templates(binary)

        if not letter:
            return ""

        result = self._correct_ambiguous_letters(
            letter,
            candidates,
            binary,
        )

        log.debug(
            "当前争夺据点识别完成：result=%s，candidates=%s",
            result,
            candidates,
        )

        return result

    def _find_matched_offset(
            self,
            image: np.ndarray,
    ) -> int | None:
        """判断当前据点区域位于默认位置还是偏移位置。"""

        for offset in (0, 33):
            matched = all(
                self._is_red_or_blue(
                    image,
                    x,
                    y + offset,
                )
                for x, y in config.OBJECTIVE_COLOR_CHECK_POINTS
            )

            if matched:
                return offset

        return None

    @staticmethod
    def _is_red_or_blue(
            image: np.ndarray,
            x: int,
            y: int,
    ) -> bool:
        """判断像素附近是否存在红色或蓝色。"""

        height, width = image.shape[:2]

        x1 = max(0, x - 1)
        x2 = min(width, x + 2)
        y1 = max(0, y - 1)
        y2 = min(height, y + 2)

        if x1 >= x2 or y1 >= y2:
            return False

        region = image[y1:y2, x1:x2]
        hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)

        red_1 = cv2.inRange(
            hsv,
            np.array([0, 40, 40]),
            np.array([12, 255, 255]),
        )

        red_2 = cv2.inRange(
            hsv,
            np.array([158, 40, 40]),
            np.array([180, 255, 255]),
        )

        blue = cv2.inRange(
            hsv,
            np.array([90, 30, 40]),
            np.array([135, 255, 255]),
        )

        return cv2.countNonZero(
            red_1 | red_2 | blue
        ) > 0

    @staticmethod
    def _is_grayscale_like(
            roi: np.ndarray,
    ) -> bool:
        """判断 ROI 是否基本为灰度区域。"""

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        saturation = hsv[:, :, 1]

        colored_mask = cv2.inRange(
            saturation,
            15,
            255,
        )

        colored_count = cv2.countNonZero(
            colored_mask
        )

        total_pixels = roi.shape[0] * roi.shape[1]
        max_allowed = int(total_pixels * 0.005) + 10

        return colored_count <= max_allowed

    @staticmethod
    def _adaptive_binary(
            roi: np.ndarray,
    ) -> np.ndarray:
        """生成据点字母二值图。"""

        blue, green, _ = cv2.split(roi)
        gray_base = cv2.min(blue, green)

        binary = cv2.inRange(
            gray_base,
            130,
            255,
        )

        total_pixels = binary.size

        white_ratio = (
            cv2.countNonZero(binary) / total_pixels
            if total_pixels
            else 0.0
        )

        if not 0.18 <= white_ratio <= 0.45:
            candidates = [binary]

            if white_ratio > 0.45:
                maximum = int(np.max(gray_base))
                thresholds = np.linspace(
                    maximum - 4,
                    max(0, maximum - 50),
                    10,
                    dtype=int,
                )

                candidates.extend(
                    cv2.inRange(
                        gray_base,
                        int(low),
                        maximum,
                    )
                    for low in thresholds
                )

            else:
                thresholds = np.linspace(
                    130,
                    40,
                    9,
                    dtype=int,
                )

                candidates.extend(
                    cv2.inRange(
                        gray_base,
                        int(low),
                        255,
                    )
                    for low in thresholds
                )

                _, otsu = cv2.threshold(
                    gray_base,
                    0,
                    255,
                    cv2.THRESH_BINARY + cv2.THRESH_OTSU,
                )

                candidates.append(otsu)

            binary = min(
                candidates,
                key=lambda item: abs(
                    cv2.countNonZero(item) / item.size
                    - 0.30
                ),
            )

        binary = cv2.morphologyEx(
            binary,
            cv2.MORPH_CLOSE,
            cv2.getStructuringElement(
                cv2.MORPH_RECT,
                (3, 3),
            ),
        )

        return cv2.dilate(
            binary,
            cv2.getStructuringElement(
                cv2.MORPH_RECT,
                (2, 2),
            ),
            iterations=1,
        )

    @staticmethod
    def _f1_score(
            roi: np.ndarray,
            template: np.ndarray,
    ) -> tuple[float, float]:
        """计算模板和 ROI 的最佳 (F1分数, 召回率)。"""

        template_count = cv2.countNonZero(template)
        roi_count = cv2.countNonZero(roi)

        if not template_count or not roi_count:
            return 0.0, 0.0

        best_f1 = 0.0
        best_recall_for_f1 = 0.0

        for dx in range(-4, 5, 2):
            for dy in range(-4, 5, 2):
                matrix = np.float32(
                    [
                        [1, 0, dx],
                        [0, 1, dy],
                    ]
                )

                shifted = cv2.warpAffine(
                    template,
                    matrix,
                    (
                        template.shape[1],
                        template.shape[0],
                    ),
                )

                overlap = cv2.countNonZero(
                    cv2.bitwise_and(roi, shifted)
                )

                recall = overlap / template_count
                precision = overlap / roi_count

                if recall + precision:
                    score = (
                            2 * recall * precision
                            / (recall + precision)
                    )

                    if score > best_f1:
                        best_f1 = score
                        best_recall_for_f1 = recall

        return best_f1, best_recall_for_f1

    def _match_templates(
            self,
            binary: np.ndarray,
    ) -> tuple[
        str,
        list[tuple[str, float]],
    ]:
        scores: dict[str, float] = {}
        template_dir = config.OBJECTIVE_TEMPLATE_DIR

        if not template_dir.is_dir():
            log.warning(
                "据点模板目录不存在：%s",
                template_dir,
            )
            return "", []

        for template_path in template_dir.glob("*.png"):
            letter = template_path.stem[:1].upper()

            if letter not in "ABCDEFG":
                continue

            template = cv2.imread(
                str(template_path),
                cv2.IMREAD_GRAYSCALE,
            )

            if template is None:
                continue

            _, binary_template = cv2.threshold(
                template,
                127,
                255,
                cv2.THRESH_BINARY,
            )

            resized_roi = cv2.resize(
                binary,
                (
                    binary_template.shape[1],
                    binary_template.shape[0],
                ),
                interpolation=cv2.INTER_NEAREST,
            )

            template_count = cv2.countNonZero(
                binary_template
            )
            roi_count = cv2.countNonZero(
                resized_roi
            )

            if not template_count:
                continue

            pixel_ratio = roi_count / template_count

            if not 0.30 <= pixel_ratio <= 2.80:
                continue

            # 获取 F1 分数和对应的 Recall
            f1_score, recall = self._f1_score(
                resized_roi,
                binary_template,
            )

            # 还原旧代码的核心双条件判断！
            if f1_score > 0.60 or (recall > 0.45 and f1_score > 0.40):
                scores[letter] = max(
                    scores.get(letter, 0.0),
                    f1_score,
                )

        candidates = sorted(
            scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )

        return (
            candidates[0][0] if candidates else "",
            candidates,
        )

    def _save_correction_debug(
            self,
            correction_type: str,
            binary: np.ndarray,
            box: tuple[int, int, int, int],
            original_letter: str,
            candidates: list[tuple[str, float]],
            ratio: float,
            threshold: float,
            result: str,
    ) -> None:
        """仅在单图片测试模式下保存专项纠偏调试图和详细信息。"""

        # 只有 RUN_MODE = 1 时才允许输出。
        if config.RunMode(config.RUN_MODE) != config.RunMode.SINGLE_IMAGE:
            return

        debug_dir = getattr(
            config,
            "DEBUG_OUTPUT_DIR",
            Path("debug_output"),
        )

        try:
            debug_dir = Path(debug_dir)
            debug_dir.mkdir(parents=True, exist_ok=True)

            height, width = binary.shape[:2]
            x1, y1, x2, y2 = box

            # 限制边界，防止调整比例后出现非法切片。
            x1 = max(0, min(x1, width))
            x2 = max(0, min(x2, width))
            y1 = max(0, min(y1, height))
            y2 = max(0, min(y2, height))

            if x2 <= x1 or y2 <= y1:
                log.warning(
                    "[%s 纠偏] 检测区域无效：(%d, %d, %d, %d)",
                    correction_type,
                    x1,
                    y1,
                    x2,
                    y2,
                )
                return

            # 生成带红框的完整二值图。
            preview = cv2.cvtColor(
                binary,
                cv2.COLOR_GRAY2BGR,
            )

            cv2.rectangle(
                preview,
                (x1, y1),
                (x2 - 1, y2 - 1),
                (0, 0, 255),
                1,
            )

            # 固定文件名，每次单图测试都会覆盖旧文件。
            type_name = correction_type.lower()
            image_path = debug_dir / (
                f"objective_correction_{type_name}.png"
            )
            info_path = debug_dir / (
                f"objective_correction_{type_name}.txt"
            )

            image_saved = cv2.imwrite(
                str(image_path),
                preview,
            )

            candidate_text = ", ".join(
                f"{name}={score:.4f}"
                for name, score in candidates
            )

            info = (
                f"专项纠偏类型: {correction_type}\n"
                f"原始识别结果: {original_letter}\n"
                f"候选结果: {candidate_text or '无'}\n"
                f"检测区域: x={x1}:{x2}, y={y1}:{y2}\n"
                f"检测区域宽度: {x2 - x1}\n"
                f"检测区域高度: {y2 - y1}\n"
                f"白像素比例: {ratio:.6f} ({ratio * 100:.2f}%)\n"
                f"判定阈值: {threshold:.6f} ({threshold * 100:.2f}%)\n"
                f"纠偏结果: {result}\n"
                f"图片是否保存成功: {image_saved}\n"
                f"图片路径: {image_path}\n"
            )

            info_path.write_text(
                info,
                encoding="utf-8",
            )

            log.info(
                "[%s 纠偏] 原始结果=%s，候选=%s，"
                "区域=(x=%d:%d, y=%d:%d)，白像素比例=%.2f%%，"
                "阈值=%.2f%%，最终结果=%s，调试图=%s",
                correction_type,
                original_letter,
                candidate_text or "无",
                x1,
                x2,
                y1,
                y2,
                ratio * 100,
                threshold * 100,
                result,
                image_path,
            )

        except Exception as error:
            log.exception(
                "保存 %s 专项纠偏调试信息失败：%s",
                correction_type,
                error,
            )


    def _correct_ambiguous_letters(
            self,
            letter: str,
            candidates: list[tuple[str, float]],
            binary: np.ndarray,
    ) -> str:
        """对容易混淆的字母进行专项纠偏。"""

        top_two = {
            name
            for name, _ in candidates[:2]
        }

        height, width = binary.shape[:2]

        # ==================================================
        # E/F 专项纠偏
        # ==================================================
        if letter == "F" or {"E", "F"} <= top_two:
            y1 = int(height * 0.70)
            y2 = height
            x1 = int(width * 0.65)
            x2 = int(width * 0.88)

            bottom_area = binary[y1:y2, x1:x2]

            ratio = (
                cv2.countNonZero(bottom_area)
                / bottom_area.size
                if bottom_area.size
                else 0.0
            )

            threshold = 0.15
            result = "E" if ratio >= threshold else letter

            self._save_correction_debug(
                correction_type="EF",
                binary=binary,
                box=(x1, y1, x2, y2),
                original_letter=letter,
                candidates=candidates,
                ratio=ratio,
                threshold=threshold,
                result=result,
            )

            return result

        # ==================================================
        # C/G 专项纠偏
        # ==================================================
        if letter in {"C", "G"} or {"C", "G"} <= top_two:
            y1 = int(height * 0.45)
            y2 = int(height * 0.60)
            x1 = int(width * 0.50)
            x2 = int(width * 0.75)

            spur_area = binary[y1:y2, x1:x2]

            ratio = (
                cv2.countNonZero(spur_area)
                / spur_area.size
                if spur_area.size
                else 0.0
            )

            threshold = 0.12
            result = "G" if ratio >= threshold else "C"

            self._save_correction_debug(
                correction_type="CG",
                binary=binary,
                box=(x1, y1, x2, y2),
                original_letter=letter,
                candidates=candidates,
                ratio=ratio,
                threshold=threshold,
                result=result,
            )

            return result

        # ==================================================
        # B/D 专项纠偏
        # ==================================================
        if letter in {"B", "D"} or {"B", "D"} <= top_two:
            # 直接调整下面四个比例即可改变红框位置。
            y1 = int(height * 0.42)
            y2 = int(height * 0.62)
            x1 = int(width * 0.51)
            x2 = int(width * 0.75)

            middle_area = binary[y1:y2, x1:x2]

            ratio = (
                cv2.countNonZero(middle_area)
                / middle_area.size
                if middle_area.size
                else 0.0
            )

            threshold = 0.15
            result = "B" if ratio >= threshold else "D"

            self._save_correction_debug(
                correction_type="BD",
                binary=binary,
                box=(x1, y1, x2, y2),
                original_letter=letter,
                candidates=candidates,
                ratio=ratio,
                threshold=threshold,
                result=result,
            )

            return result

        return letter