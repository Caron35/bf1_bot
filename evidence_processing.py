# evidence_processing.py

import json
import logging
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import numpy as np
import cv2

import config
from models import (
    PlayerSnapshot,
    ServerSnapshot,
    ViolationCandidate,
)

log = logging.getLogger("证据处理")

# 统一定义输出目录
OUTPUT_DIR = Path(getattr(config, "EVIDENCE_OUTPUT_DIR", r"D:\Python\bf1_bot\output"))


class EvidenceService:
    def __init__(self, files: Any = None) -> None:
        # files 变量保留兼容性，但不再依赖外部服务，内部直接管理文件
        self._cooldowns: dict[str, datetime] = {}
        # 默认冷却时间为 5 分钟 (300 秒)
        self.cooldown_seconds = getattr(config, "EVIDENCE_COOLDOWN_SECONDS", 300)

        # 确保输出目录存在
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    def handle(
            self,
            candidate: ViolationCandidate,
            player: PlayerSnapshot | None,
            server: ServerSnapshot | None,
    ) -> bool:

        # 【修改点】：将服务器事件标识统一为 "服务器"，对接后端的判断逻辑
        identity = candidate.player_id or "服务器"

        now = datetime.now(timezone.utc)
        cooldown_until = self._cooldowns.get(identity)

        # 冷却判定：如果该玩家/服务器在 5 分钟内已经报送过，则跳过
        if cooldown_until and now < cooldown_until:
            log.debug(
                "冷却中，跳过证据生成：[%s] 违规类型=%s",
                identity,
                candidate.rule_code,
            )
            return False

        # 更新冷却时间
        self._cooldowns[identity] = now + timedelta(seconds=self.cooldown_seconds)

        # 尝试获取全屏截图并使用独立坐标进行裁剪
        full_img = getattr(player, "full_screenshot", None)
        evidence_crop = self._generate_evidence_crop(full_img, candidate.rule_code)

        # ==========================================
        # 1. 创建独立的文件夹
        # ==========================================
        # 命名规则: 年月日_时分秒_玩家ID_违规代码
        safe_identity = "".join(c for c in identity if c.isalnum() or c in ('_', '-'))
        folder_name = f"{now.astimezone().strftime('%Y%m%d_%H%M%S')}_{safe_identity}_{candidate.rule_code}"
        evidence_dir = OUTPUT_DIR / folder_name
        evidence_dir.mkdir(parents=True, exist_ok=True)

        # ==========================================
        # 2. 保存截图 (全屏 + 局部证据)
        # ==========================================
        crop_filename = None
        full_filename = None

        # cv2.imencode 支持中文路径保存
        if full_img is not None:
            full_filename = "full.jpg"
            cv2.imencode(".jpg", full_img)[1].tofile(str(evidence_dir / full_filename))

        if evidence_crop is not None:
            crop_filename = "crop.jpg"
            cv2.imencode(".jpg", evidence_crop)[1].tofile(str(evidence_dir / crop_filename))

        # ==========================================
        # 3. 构建并保存 data.json
        # ==========================================
        details = {
            "notified": False,  # 【关键】前端识别标识
            "player_name": identity,
            "raw_player_name": identity,
            "rule_code": candidate.rule_code,
            "reason": candidate.message,
            "map": server.map_name if server else None,
            # 前端展示优先使用局部图，没有则用全屏图
            "image_path": crop_filename if crop_filename else full_filename,
            "full_image_path": full_filename,
            "details": {
                "team": getattr(player, "team", None),
                "class": getattr(player, "class_name", None),
                "kill": player.kills if player else None,
                "death": player.deaths if player else None,
                "objective": getattr(player, "active_objective", None),
            },
            "api_data": getattr(player, "api_data", None),
            "timestamp": now.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        }

        # 提取 API 匹配的状态供前端直接使用
        if player and hasattr(player, "api_data") and player.api_data:
            details["matched_player_name"] = player.api_data.get("name")
            details["status_code"] = player.api_data.get("status_code", 3)
            details["api_is_ok"] = player.api_data.get("api_is_ok", False)
            details["last_update_time"] = player.api_data.get("last_update_time", 0)

        with open(evidence_dir / "data.json", "w", encoding="utf-8") as f:
            json.dump(details, f, ensure_ascii=False, indent=4)

        log.warning("✅ 已生成违规证据文件夹：%s", evidence_dir.name)

        # ==========================================
        # 4. 执行目录清理策略 (≤100个文件夹，≤7天)
        # ==========================================
        self._cleanup_evidence_directory()

        return True

    def _cleanup_evidence_directory(self):
        """清理证据目录，确保文件夹不超过100个，且没有超过7天的记录"""
        try:
            # 获取所有子文件夹并按修改时间排序 (最旧的在前面)
            folders = [f for f in OUTPUT_DIR.iterdir() if f.is_dir()]
            folders.sort(key=lambda x: x.stat().st_mtime)

            now = time.time()
            seven_days_in_seconds = 7 * 24 * 3600

            # 1. 遍历删除超过 7 天的文件夹
            folders_to_keep = []
            for folder in folders:
                if now - folder.stat().st_mtime > seven_days_in_seconds:
                    try:
                        shutil.rmtree(folder)
                        log.info(f"🗑️ 已删除过期(>7天)的证据文件夹: {folder.name}")
                    except Exception as e:
                        log.error(f"删除文件夹失败 {folder.name}: {e}")
                else:
                    folders_to_keep.append(folder)

            # 2. 如果剩下还是超过 100 个，继续从最旧的开始删
            while len(folders_to_keep) > 100:
                oldest_folder = folders_to_keep.pop(0)
                try:
                    shutil.rmtree(oldest_folder)
                    log.info(f"🗑️ 已删除旧证据文件夹(>100个限制): {oldest_folder.name}")
                except Exception as e:
                    log.error(f"删除文件夹失败 {oldest_folder.name}: {e}")

        except Exception as e:
            log.error(f"清理证据目录时发生异常: {e}")

    def _generate_evidence_crop(self, image: np.ndarray | None, rule_code: str) -> np.ndarray | None:
        """根据 config 中预设的专门截图坐标直接进行截取。"""
        if image is None or not isinstance(image, np.ndarray):
            return None

        mappings = getattr(config, "EVIDENCE_CROP_MAPPINGS", {})
        box = mappings.get(rule_code)
        if box is None:
            box = mappings.get("default")

        if not box or not isinstance(box, (tuple, list)) or len(box) != 4:
            return None

        x1, y1, x2, y2 = box
        h, w = image.shape[:2]

        x1 = max(0, int(x1))
        y1 = max(0, int(y1))
        x2 = min(w, int(x2))
        y2 = min(h, int(y2))

        if x2 <= x1 or y2 <= y1:
            return None

        return image[y1:y2, x1:x2].copy()
