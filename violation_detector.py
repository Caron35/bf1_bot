# violation_detector.py

import logging
import time
from typing import Any

import config
from data_collector import GameDataCollector
from map_data import get_map_info, is_rule_disabled
from models import (
    PlayerSnapshot,
    ServerSnapshot,
    ViolationCandidate,
)

log = logging.getLogger("违规检测")

# ==========================================
# 装备/载具名称中文化映射字典
# 用于生成简短、精准的中文违规原因，完美对接 QQ 机器人的 AUTO_KICK_KEYWORDS
# ==========================================
ITEM_TRANSLATIONS = {
    "Heavy Strategic Bomber": "重轰",
    "Heavy Demolition Bomber": "重轰",
    "Heavy Support Bomber": "重轰",
    "Armored Mortar Truck": "迫击炮车",
    "Flare Gun - Flash": "闪光信号弹",
    "Mortar - AIR": "空爆迫击炮",
    "Mortar - HE": "高爆迫击炮",
    "Airburst Mortar": "空爆迫击炮"
}


class ViolationDetector:
    def __init__(self, collector: GameDataCollector):
        self._collector = collector
        self._condition_started_at: dict[str, float] = {}

        # UI快照缓存
        self.last_player: PlayerSnapshot | None = None
        self.last_server: ServerSnapshot | None = None

        # 内部缓存：保留英文地图名供底层判定逻辑使用
        self._current_en_map: str | None = None

        # 服务器状态检测节流阀（10秒一次）
        self._last_server_check_time = 0.0

        # 比分缓存机制 (降低 OCR 资源消耗)
        self._cached_team_scores: tuple[int, int] | None = None
        self._last_team_scores_time = 0.0

    def detect(self, screenshot: Any) -> list[ViolationCandidate]:
        """统一的检测入口：根据配置模式决定使用测试模式还是极速短路模式"""
        total_start = time.time()
        log.info("========== 🔍 开始执行违规检测 ==========")

        candidates: list[ViolationCandidate] = []
        if screenshot is None:
            log.warning("传入的截图为空，跳过检测")
            return candidates

        # 初始化本次的空快照，后续流程中按需填入，供 UI 更新使用
        # 初始化本次检测的玩家快照
        self.last_player = PlayerSnapshot(
            kills=None,
            deaths=None,
            active_objective=None,
            weapon=None,
            vehicle=None,
        )

        # 无论本次是玩家违规还是服务器违规，
        # 都要保存完整截图，供 EvidenceService 生成 full.jpg 和 crop.jpg。
        #
        # 之前这里没有保存截图，导致服务器不平衡违规时：
        # player.full_screenshot == None
        # 最终只能生成 data.json，无法生成图片。
        self.last_player.full_screenshot = screenshot.copy()
        # ==========================================
        # 【修改点】分离英文与中文地图名
        # 英文名留给内部规则字典查找，中文名打包进快照供前端输出
        # ==========================================
        en_map = self._collector.get_current_map_name_en()
        cn_map = self._collector.get_current_map_name_cn() or en_map

        self._current_en_map = en_map
        self.last_server = ServerSnapshot(map_name=cn_map)

        # 测试模式判断
        is_test_mode = False
        if hasattr(config, "RunMode"):
            is_test_mode = getattr(config, "RUN_MODE", None) in (config.RunMode.SINGLE_IMAGE, config.RunMode.FOLDER)

        if is_test_mode:
            candidates = self._detect_test_mode(screenshot)
            total_elapsed = (time.time() - total_start) * 1000
            log.info(
                f"========== 🏁 测试模式检测结束 | 发现 {len(candidates)} 项违规 | 总耗时: {total_elapsed:.2f} ms ==========")
            return candidates

        # ==========================================
        # 生产模式：带短路机制的玩家违规检测
        # ==========================================
        player_candidates = self._detect_player_flow(screenshot)

        if player_candidates:
            # 1. 采集玩家 ID
            id_start = time.time()
            player_id = self._safe_collect("collect_player_id", screenshot)
            id_elapsed = (time.time() - id_start) * 1000

            if player_id:
                log.info(f"--- [性能] 步骤：OCR与API匹配ID | 耗时: {id_elapsed:.2f} ms | 最终ID: {player_id} ---")
            else:
                log.warning(f"--- [性能] 步骤：OCR与API匹配ID | 耗时: {id_elapsed:.2f} ms | ⚠️ 未能识别出玩家ID ---")

            verified_candidates = []
            for candidate in player_candidates:
                candidate.player_id = player_id

                # 对于非全局类的违规，如果没有识别到ID，直接丢弃，防止生成无ID的幽灵违规
                if not player_id and candidate.rule_code not in ["map_imbalance", "all_objectives", "point_imbalance",
                                                                 "home_objective_violation"]:
                    log.warning(f"🛡️ 识别到个人违规 [{candidate.rule_code}]，但未能提取玩家ID，放弃本次判定。")
                    continue

                verified_candidates.append(candidate)

            player_candidates = verified_candidates

        # 3. 挂载数据生成快照
        if player_candidates:
            api_data = self._collector.get_last_matched_api_data()
            self.last_player.api_data = api_data
            candidates.extend(player_candidates)

        # ==========================================
        # 生产模式：服务器不平衡检测 (10秒执行一次)
        # ==========================================
        now = time.monotonic()
        if now - self._last_server_check_time >= 10.0:
            server_candidates = self._detect_server_flow(screenshot)
            if server_candidates:
                log.info(f"🚨 确认检测到 {len(server_candidates)} 项服务器违规 (压家/不平衡)")
            candidates.extend(server_candidates)
            self._last_server_check_time = now

        total_elapsed = (time.time() - total_start) * 1000
        if candidates:
            log.warning(
                f"========== 🏁 违规检测结束 | 共计发现 {len(candidates)} 项违规 | 总耗时: {total_elapsed:.2f} ms ==========")
        else:
            log.info(f"========== 🏁 违规检测结束 | 未发现任何违规 | 总耗时: {total_elapsed:.2f} ms ==========")

        return candidates

    def _detect_test_mode(self, screenshot: Any) -> list[ViolationCandidate]:
        results = []
        log.info("--- [开始] 🧪 测试模式全量数据采集 ---")
        start_ts = time.time()

        kills = self._safe_collect("collect_player_kills", screenshot)
        deaths = self._safe_collect("collect_player_deaths", screenshot)
        player_team = self._safe_collect("collect_player_team", screenshot)
        active_obj = self._safe_collect("collect_active_objective", screenshot)
        player_id = self._safe_collect("collect_player_id", screenshot)

        team_scores = self._get_cached_team_scores(screenshot)
        obj_counts = self._safe_collect("collect_team_objective_counts", screenshot)

        # 内部判断用英文，展示日志用中文
        map_name_en = self._current_en_map
        map_name_cn = self.last_server.map_name

        loadout = self._safe_collect("collect_current_player_loadout", screenshot) or {}

        player_class = loadout.get("class_name")
        vehicle_name = loadout.get("vehicle_name")
        primary = loadout.get("primary_weapon")
        secondary = loadout.get("secondary_weapon")
        g1 = loadout.get("gadget_1")
        g2 = loadout.get("gadget_2")

        self.last_player.kills = kills
        self.last_player.deaths = deaths
        self.last_player.weapon = primary
        self.last_player.vehicle = vehicle_name
        self.last_player.active_objective = active_obj

        elapsed = (time.time() - start_ts) * 1000
        log.info(f"========== [测试模式] 全量数据收集完毕 | 耗时: {elapsed:.2f} ms ==========")
        log.info(f"玩家 ID    : {player_id}")
        log.info(f"击杀 / 死亡: {kills} / {deaths}")
        log.info(f"阵营 / 兵种: {player_team} / {player_class}")
        if vehicle_name:
            log.info(f"驾驶载具   : {vehicle_name} ({loadout.get('vehicle_type')})")
        log.info(f"当前占点   : {active_obj}")
        log.info(f"地图名称   : {map_name_cn}")
        log.info(f"队伍比分   : {team_scores}")
        log.info(f"队伍据点   : {obj_counts}")
        log.info(f"跳过检测?  : {loadout.get('skip_check')} (原因: {loadout.get('skip_reason')})")
        log.info("==========================================================================")

        # 【击杀限制】
        max_kills_limit = getattr(config, "MAX_KILLS", 0)
        if kills is not None and max_kills_limit > 0 and kills > max_kills_limit:
            results.append(self._create_candidate("max_kill", f"击杀超标 ({kills})"))

        # 【KD限制】若限制为0则跳过，若MIN_KILLS为0则从一开始起算
        kd_limit = getattr(config, "KD_LIMIT", 0.0)
        kd_min_kills = getattr(config, "KD_MIN_KILLS", 20)
        if kills is not None and deaths is not None and kd_limit > 0.0:
            if kills >= kd_min_kills:
                kd = kills / deaths if deaths > 0 else float(kills)
                if kd > kd_limit:
                    results.append(self._create_candidate("kd_limit", f"KD超标 ({kd:.2f})"))

        # 【违规装备与载具】 (去除 "违规配置：" 前缀)
        if not loadout.get("skip_check") and getattr(config, "WEAPON_VIOLATION_RULES", None):
            for rule in config.WEAPON_VIOLATION_RULES:
                is_violation, detail = self._check_weapon_rule(rule, loadout)
                if is_violation:
                    cn_detail = ITEM_TRANSLATIONS.get(detail, detail)
                    results.append(self._create_candidate(rule.get("code"), f"{cn_detail}"))
                    break

        steal_res = self._check_home_steal(map_name_en, team_scores, player_team, active_obj)
        if steal_res: results.extend(steal_res)

        # 在测试模式下进行服务器不平衡判断
        server_res = self._check_server_imbalance_test_mode(map_name_en, team_scores, obj_counts)
        if server_res: results.extend(server_res)

        for res in results:
            if res.rule_code not in ["map_imbalance", "all_objectives", "point_imbalance"]:
                res.player_id = player_id

        return results

    def _detect_player_flow(self, screenshot: Any) -> list[ViolationCandidate]:
        log.info("--- [开始] 玩家违规检测流程 (带短路机制) ---")
        flow_start = time.time()

        candidates = []
        violation_found = False

        cache = {
            "kills": None, "deaths": None, "class_name": None,
            "loadout": {}, "player_team": None, "active_obj": None, "team_scores": None
        }

        # --- 步骤 1：短路检测 - 击杀与 KD ---
        step1_start = time.time()
        cache["kills"] = self._safe_collect("collect_player_kills", screenshot)
        cache["deaths"] = self._safe_collect("collect_player_deaths", screenshot)

        kills = cache["kills"]
        deaths = cache["deaths"]

        # 【击杀限制】若 MAX_KILLS = 0，跳过检测
        max_kills_limit = getattr(config, "MAX_KILLS", 0)
        if kills is not None and max_kills_limit > 0 and kills > max_kills_limit:
            candidates.append(self._create_candidate("max_kill", f"击杀超标 ({kills})"))
            violation_found = True

        # 【KD限制】若 KD_LIMIT 为 0，安全跳过；KD_MIN_KILLS 为 0 时直接起算
        kd_limit = getattr(config, "KD_LIMIT", 0.0)
        kd_min_kills = getattr(config, "KD_MIN_KILLS", 20)

        if not violation_found and kills is not None and deaths is not None and kd_limit > 0.0:
            if kills >= kd_min_kills:
                kd = kills / deaths if deaths > 0 else float(kills)
                if kd > kd_limit:
                    candidates.append(self._create_candidate("kd_limit", f"KD超标 ({kd:.2f})"))
                    violation_found = True

        log.info(
            f"--- [性能] 步骤 1 (击杀与KD检测) | 耗时: {(time.time() - step1_start) * 1000:.2f} ms | 是否触发: {violation_found} ---")

        # --- 步骤 2：短路检测 - 武器与载具 ---
        step2_start = time.time()
        if not violation_found and getattr(config, "WEAPON_VIOLATION_RULES", None):
            class_name = self._safe_collect("collect_player_class", screenshot)
            cache["class_name"] = class_name

            needs_weapon_check = False
            for rule in config.WEAPON_VIOLATION_RULES:
                req_classes = rule.get("required_classes")
                if not req_classes and class_name in ("飞行员", "驾驶员"):
                    needs_weapon_check = True
                    break
                elif req_classes and class_name in req_classes:
                    needs_weapon_check = True
                    break

            if needs_weapon_check:
                loadout = self._safe_collect("collect_current_player_loadout", screenshot) or {}
                cache["loadout"] = loadout

                if not loadout.get("skip_check"):
                    # 去除 "违规配置：" 前缀
                    for rule in config.WEAPON_VIOLATION_RULES:
                        is_violation, detail = self._check_weapon_rule(rule, loadout)
                        if is_violation:
                            cn_detail = ITEM_TRANSLATIONS.get(detail, detail)
                            candidates.append(
                                self._create_candidate(rule.get("code"), f"{cn_detail}"))
                            violation_found = True
                            break

        log.info(
            f"--- [性能] 步骤 2 (武器与载具检测) | 耗时: {(time.time() - step2_start) * 1000:.2f} ms | 是否触发: {violation_found} ---")

        # --- 步骤 3：短路检测 - 偷家 ---
        step3_start = time.time()
        map_name_en = self._current_en_map
        if not violation_found and getattr(config, "ENABLE_HOME_OBJECTIVE_VIOLATION",
                                           False) and map_name_en and not is_rule_disabled(map_name_en,
                                                                                           "home_objective_violation"):
            cache["team_scores"] = self._get_cached_team_scores(screenshot)
            cache["player_team"] = self._safe_collect("collect_player_team", screenshot)
            cache["active_obj"] = self._safe_collect("collect_active_objective", screenshot)

            steal_res = self._check_home_steal(map_name_en, cache["team_scores"], cache["player_team"],
                                               cache["active_obj"])
            if steal_res:
                candidates.extend(steal_res)
                violation_found = True

        log.info(
            f"--- [性能] 步骤 3 (优势方压家检测) | 耗时: {(time.time() - step3_start) * 1000:.2f} ms | 是否触发: {violation_found} ---")

        # ==========================================
        # 步骤 4：违规确认后的数据“终极补全”阶段
        # ==========================================
        step4_start = time.time()
        if violation_found:
            log.info("--- 检测到潜在违规，开始补全缺失的屏幕数据以供存证... ---")
            if not cache["loadout"]:
                cache["loadout"] = self._safe_collect("collect_current_player_loadout", screenshot) or {}
            if cache["active_obj"] is None:
                cache["active_obj"] = self._safe_collect("collect_active_objective", screenshot)

        self.last_player.kills = cache["kills"]
        self.last_player.deaths = cache["deaths"]
        self.last_player.weapon = cache["loadout"].get("primary_weapon")
        self.last_player.vehicle = cache["loadout"].get("vehicle_name")
        self.last_player.active_objective = cache["active_obj"]

        log.info(f"--- [性能] 步骤 4 (违规补全与快照更新) | 耗时: {(time.time() - step4_start) * 1000:.2f} ms ---")
        log.info(f"--- [结束] 玩家违规检测基础流程 | 模块总耗时: {(time.time() - flow_start) * 1000:.2f} ms ---")

        return candidates

    def _detect_server_flow(self, screenshot: Any) -> list[ViolationCandidate]:
        log.info("--- [开始] 服务器状态(压家/分差)检测流程 ---")
        flow_start = time.time()
        results = []
        map_name_en = self._current_en_map

        team_scores = self._get_cached_team_scores(screenshot)
        if not map_name_en or not team_scores:
            self._reset_timer("point_imbalance")
            return results

        left_score, right_score = team_scores
        leading_score = max(left_score, right_score)
        score_gap = abs(left_score - right_score)

        if leading_score >= getattr(config, "SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE", 900):
            self._reset_timer("point_imbalance")
            return results

        leading_team = "TEAM1" if left_score > right_score else "TEAM2"

        if score_gap >= getattr(config, "SCORE_GAP_THRESHOLD", 300) and not is_rule_disabled(map_name_en,
                                                                                             "map_imbalance"):
            results.append(self._create_candidate("map_imbalance", f"比分不平衡 (分差 {score_gap})"))

        map_info = get_map_info(map_name_en)
        if not map_info or not map_info.get("objective_count"):
            self._reset_timer("point_imbalance")
            return results

        obj_counts = self._safe_collect("collect_team_objective_counts", screenshot)
        if not obj_counts:
            self._reset_timer("point_imbalance")
            return results

        left_obj_count, right_obj_count = obj_counts
        leading_obj_count = left_obj_count if leading_team == "TEAM1" else right_obj_count

        total_objs = map_info.get("objective_count", 0)
        pressure_limit = map_info.get("pressure_limit", 1)
        required_leading_objs = max(0, total_objs - pressure_limit)

        point_imbalance_condition = (
                score_gap > getattr(config, "POINT_IMBALANCE_SCORE_GAP_THRESHOLD", 200)
                and leading_obj_count >= required_leading_objs
                and total_objs > 0
        )

        if point_imbalance_condition and not is_rule_disabled(map_name_en, "point_imbalance"):
            if "point_imbalance" not in self._condition_started_at:
                self._condition_started_at["point_imbalance"] = time.monotonic()
                log.info(
                    f"[压家计时器] 开始计算，当前优势方占点 {leading_obj_count}/{total_objs} (需维持不平衡以触发违规)")
            else:
                elapsed = time.monotonic() - self._condition_started_at["point_imbalance"]
                log.info(f"[压家计时器] 已维持不平衡状态 {elapsed:.0f} 秒")
                if elapsed >= getattr(config, "SUSTAINED_IMBALANCE_SECONDS", 90):
                    results.append(self._create_candidate("point_imbalance",
                                                          f"压家: 优势方占据 {leading_obj_count}/{total_objs} 点持续 {elapsed:.0f}秒"))
        else:
            self._reset_timer("point_imbalance")

        if total_objs > 0 and leading_obj_count == total_objs and not is_rule_disabled(map_name_en, "all_objectives"):
            results.append(self._create_candidate("all_objectives", f"压家: 优势方占领了全部 {total_objs} 个据点"))

        log.info(f"--- [结束] 服务器状态检测流程 | 模块总耗时: {(time.time() - flow_start) * 1000:.2f} ms ---")
        return results

    # ========================================================
    # 核心辅助判断逻辑
    # ========================================================

    def _check_server_imbalance_test_mode(self, map_name_en: str | None, team_scores: tuple[int, int] | None,
                                          obj_counts: tuple[int, int] | None) -> list[ViolationCandidate]:
        """测试模式专用的服务器不平衡检测：无视计时器，满足条件立即上报违规，用于单图快速验证测试"""
        results = []
        if not map_name_en or not team_scores or not obj_counts:
            return results

        left_score, right_score = team_scores
        leading_score = max(left_score, right_score)
        score_gap = abs(left_score - right_score)

        if leading_score >= getattr(config, "SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE", 900):
            return results

        leading_team = "TEAM1" if left_score > right_score else "TEAM2"
        left_obj_count, right_obj_count = obj_counts
        leading_obj_count = left_obj_count if leading_team == "TEAM1" else right_obj_count

        map_info = get_map_info(map_name_en)
        if not map_info:
            return results

        total_objs = map_info.get("objective_count", 0)
        pressure_limit = map_info.get("pressure_limit", 1)
        required_leading_objs = max(0, total_objs - pressure_limit)

        # 1. 检测分差
        if score_gap >= getattr(config, "SCORE_GAP_THRESHOLD", 300) and not is_rule_disabled(map_name_en,
                                                                                             "map_imbalance"):
            results.append(self._create_candidate("map_imbalance", f"比分不平衡 (分差 {score_gap})"))

        # 2. 检测压家 (测试模式不计时间)
        point_imbalance_condition = (
                score_gap > getattr(config, "POINT_IMBALANCE_SCORE_GAP_THRESHOLD", 200)
                and leading_obj_count >= required_leading_objs
                and total_objs > 0
        )
        if point_imbalance_condition and not is_rule_disabled(map_name_en, "point_imbalance"):
            results.append(self._create_candidate("point_imbalance",
                                                  f"测试模式压家触发: 优势方占据 {leading_obj_count}/{total_objs} 点"))

        # 3. 检测全占点
        if total_objs > 0 and leading_obj_count == total_objs and not is_rule_disabled(map_name_en, "all_objectives"):
            results.append(self._create_candidate("all_objectives", f"压家: 优势方占领了全部 {total_objs} 个据点"))

        return results

    def _get_cached_team_scores(self, screenshot: Any) -> Any:
        now = time.monotonic()

        if now - self._last_team_scores_time < 10.0:
            if self._cached_team_scores is not None:
                log.info(
                    f"  [数据采集] collect_team_scores           | 耗时:   0.00 ms | 结果: {self._cached_team_scores} (使用缓存)")
            return self._cached_team_scores

        scores = self._safe_collect("collect_team_scores", screenshot)

        self._last_team_scores_time = now

        if scores is not None:
            self._cached_team_scores = scores

        return self._cached_team_scores

    def _safe_collect(self, method_name: str, screenshot: Any) -> Any:
        method = getattr(self._collector, method_name, None)
        if not callable(method):
            log.warning(f"数据采集方法 {method_name} 未找到。")
            return None

        start_ts = time.time()
        try:
            res = method(screenshot)
            elapsed = (time.time() - start_ts) * 1000

            if method_name == "collect_current_player_loadout" and isinstance(res, dict):
                log.info(f"  [数据采集] {method_name:<30} | 耗时: {elapsed:>6.2f} ms | 结果解析如下:")
                log.info(f"      ├─ 兵种  : {res.get('class_name')}")
                if res.get('vehicle_name'):
                    log.info(f"      ├─ 载具  : {res.get('vehicle_name')} ({res.get('vehicle_type')})")
                log.info(f"      ├─ 主武器: {res.get('primary_weapon')}")
                log.info(f"      ├─ 副武器: {res.get('secondary_weapon')}")
                log.info(f"      ├─ 配备1 : {res.get('gadget_1')}")
                log.info(f"      └─ 配备2 : {res.get('gadget_2')}")
            else:
                short_res = str(res)
                if len(short_res) > 100: short_res = short_res[:100] + "..."
                log.info(f"  [数据采集] {method_name:<30} | 耗时: {elapsed:>6.2f} ms | 结果: {short_res}")

            return res
        except Exception as e:
            elapsed = (time.time() - start_ts) * 1000
            log.exception(f"  [数据采集失败] {method_name:<30} | 耗时: {elapsed:>6.2f} ms | 异常: {e}")
            return None

    def _check_weapon_rule(self, rule: dict, loadout: dict) -> tuple[bool, str]:
        req_classes = rule.get("required_classes")
        if req_classes and loadout.get("class_name") not in req_classes:
            return False, ""

        banned_vehicles = rule.get("banned_vehicles", [])
        vehicle_name = loadout.get("vehicle_name")
        if vehicle_name and vehicle_name in banned_vehicles:
            return True, vehicle_name

        banned_gadgets = rule.get("banned_gadgets", [])
        actual_gadgets = [loadout.get("gadget_1"), loadout.get("gadget_2")]
        for bg in banned_gadgets:
            if bg in actual_gadgets:
                return True, bg

        banned_weapons = rule.get("banned_weapons", [])
        actual_weapons = [loadout.get("primary_weapon"), loadout.get("secondary_weapon")]
        for bw in banned_weapons:
            if bw in actual_weapons:
                return True, bw

        return False, ""

    def _check_home_steal(self, map_name_en, team_scores, player_team, active_obj) -> list[ViolationCandidate]:
        if not (team_scores and active_obj and player_team):
            return []

        left_score, right_score = team_scores
        score_gap = abs(left_score - right_score)
        leading_team = "TEAM1" if left_score > right_score else ("TEAM2" if right_score > left_score else None)

        is_balanced = score_gap < getattr(config, "STEAL_BASE_ADVANTAGE_SCORE_GAP", 100)
        is_losing_or_tied = (player_team != leading_team)

        if not is_balanced and not is_losing_or_tied:
            map_info = get_map_info(map_name_en)
            if map_info:
                team1_home = map_info.get("team1_home_objective")
                team2_home = map_info.get("team2_home_objective")
                is_stealing = (player_team == "TEAM1" and active_obj == team2_home) or \
                              (player_team == "TEAM2" and active_obj == team1_home)
                if is_stealing:
                    return [self._create_candidate("home_objective_violation", f"优势偷家 (分差 {score_gap})")]
        return []

    def _reset_timer(self, rule_code: str) -> None:
        if self._condition_started_at.pop(rule_code, None) is not None:
            log.info(f"[计时器清零] {rule_code} 的维持条件中断，计时器已重置。")

    def _create_candidate(self, rule_code: str, message: str) -> ViolationCandidate:
        return ViolationCandidate(rule_code=rule_code, message=message, player_id=None, confidence=1.0, metadata={})
