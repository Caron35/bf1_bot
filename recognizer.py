# recognizer.py

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np
import pytesseract

import config
from file_service import DebugImageWriter
from screen import crop


log = logging.getLogger("识别模块")


class OcrRecognizer:
    """OCR 识别器。

    该类不在模块导入时创建实例，
    由 main.py 统一创建后传给其他模块。
    """

    def __init__(
        self,
        tesseract_cmd: str | None = None,
    ) -> None:
        """初始化 OCR 引擎配置。"""

        command = tesseract_cmd or getattr(
            config,
            "TESSERACT_CMD",
            "",
        )

        if command:
            pytesseract.pytesseract.tesseract_cmd = command

        self._default_whitelist = getattr(
            config,
            "OCR_DEBUG_WHITELIST",
            "",
        )

    def recognize(
        self,
        image: np.ndarray,
        whitelist: str = "",
    ) -> str:
        """识别图片中的文字。"""

        if image is None or image.size == 0:
            return ""

        options = "--psm 7"

        whitelist = whitelist or self._default_whitelist

        if whitelist:
            options += (
                " -c tessedit_char_whitelist="
                f"{whitelist}"
            )

        try:
            return pytesseract.image_to_string(
                image,
                config=options,
            ).strip()

        except Exception as error:
            log.exception("OCR 识别失败：%s", error)
            return ""

    def dark_text_on_light(
        self,
        image: np.ndarray,
        whitelist: str = "",
    ) -> str:
        """识别浅色背景上的深色文字。"""

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        _, binary = cv2.threshold(
            gray,
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
        )
        return self.recognize(binary, whitelist)

    def light_text_on_dark(
        self,
        image: np.ndarray,
        whitelist: str = "",
    ) -> str:
        """识别深色背景上的浅色文字。"""

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        _, binary = cv2.threshold(
            gray,
            0,
            255,
            cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU,
        )
        return self.recognize(binary, whitelist)


class TemplateRecognizer:
    """模板匹配识别器。"""

    def find_best(
        self,
        image: np.ndarray,
        template_dir: Path,
        threshold: float = 0.80,
    ) -> tuple[str | None, float]:
        if image is None or image.size == 0:
            return None, 0.0

        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        best_name: str | None = None
        best_score = 0.0

        if not template_dir.is_dir():
            return None, 0.0

        for template_path in template_dir.glob("*.png"):
            template = cv2.imread(
                str(template_path),
                cv2.IMREAD_GRAYSCALE,
            )

            if template is None:
                continue

            if (
                template.shape[0] > gray.shape[0]
                or template.shape[1] > gray.shape[1]
            ):
                continue

            result = cv2.matchTemplate(
                gray,
                template,
                cv2.TM_CCOEFF_NORMED,
            )
            score = float(result.max())

            if score > best_score:
                best_name = template_path.stem
                best_score = score

        if best_score < threshold:
            return None, best_score

        return best_name, best_score
