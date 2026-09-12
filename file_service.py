# file_service.py

import json
import logging
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("文件服务")


def safe_filename_part(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "unknown"


class SignalFileService:
    def __init__(self, signal_file: Path) -> None:
        self._signal_file = signal_file

    def is_enabled(self) -> bool:
        return self._signal_file.is_file()


class DebugImageWriter:
    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir

    def write(self, name: str, image: np.ndarray) -> Path:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        path = self._output_dir / f"{safe_filename_part(name)}.png"
        cv2.imwrite(str(path), image)
        return path


class EvidenceFileService:
    """新版违规证据文件落地服务"""

    def __init__(self, output_dir: Path | str) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # 文件夹清理策略
        self.max_folders = 100
        self.max_days = 3

    def publish(
            self,
            player_id: str,
            rule_code: str,
            full_screenshot: np.ndarray | None,
            evidence_crop: np.ndarray | None,
            details: dict
    ) -> Path:

        # 1. 过滤非法字符，生成安全的文件夹名称
        safe_player_id = re.sub(r'[<>:"/\\|?*]', '_', player_id)
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")

        folder_name = f"{rule_code}_{timestamp_str}_{safe_player_id}"
        # 防止名字过长
        if len(folder_name) > 150:
            folder_name = folder_name[:150]

        target_dir = self.output_dir / folder_name

        # 如果极短时间内有同名，加微秒后缀
        if target_dir.exists():
            target_dir = self.output_dir / f"{folder_name}_{int(time.time() * 1000) % 1000}"

        target_dir.mkdir(parents=True, exist_ok=True)

        # 2. 写入详细信息的 JSON 文件
        json_path = target_dir / "data.json"
        try:
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(details, f, ensure_ascii=False, indent=4)
        except Exception as e:
            log.error("写入违规 JSON 失败: %s", e)

        # 3. 写入图片 (使用 cv2.imencode 支持包含中文路径的保存)
        def save_image(img: np.ndarray, filename: str):
            if img is not None and isinstance(img, np.ndarray):
                try:
                    success, buffer = cv2.imencode(".png", img)
                    if success:
                        buffer.tofile(str(target_dir / filename))
                except Exception as e:
                    log.error("保存图片 %s 失败: %s", filename, e)

        save_image(full_screenshot, "full_screenshot.png")
        if evidence_crop is not None:
            save_image(evidence_crop, "evidence.png")

        # 4. 触发老旧文件夹清理
        self._cleanup()

        return target_dir

    def _cleanup(self) -> None:
        """清理过量或过期的证据文件夹。"""
        try:
            folders = [d for d in self.output_dir.iterdir() if d.is_dir()]
            # 按修改时间从旧到新排序
            folders.sort(key=lambda x: x.stat().st_mtime)

            now = time.time()
            to_delete = []

            # 如果超过最大数量限制，标记最老的那些进行删除
            if len(folders) > self.max_folders:
                excess = len(folders) - self.max_folders
                to_delete.extend(folders[:excess])
                folders = folders[excess:]

            # 如果超过天数限制，也标记删除
            max_age_seconds = self.max_days * 24 * 3600
            for folder in folders:
                if now - folder.stat().st_mtime > max_age_seconds:
                    to_delete.append(folder)

            for folder in to_delete:
                shutil.rmtree(folder, ignore_errors=True)
                log.debug("已清理过期证据文件夹: %s", folder.name)

        except Exception as e:
            log.error("清理证据目录异常: %s", e)
