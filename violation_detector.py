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

        self.last_player: PlayerSnapshot | None = None
        self.last_server: ServerSnapshot | None = None

        self._current_en_map: str | None = None
        self._last_server_check_time = 0.0
        self._cached_team_scores: tuple[int, int] | None = None
        self._last_team_scores_time = 0.0

        # === 标记是否已经进入“对局中”状态 (分数 >= 50) ===
        self._round_in_progress = False

    def detect(self, screenshot: Any) -> list[ViolationCandidate]:
        total_start = time.time()
        log.info("========== 🔍 开始执行违规检测 ==========")

        candidates: list[ViolationCandidate] = []
        if screenshot is None:
            log.warning("传入的截图为空，跳过检测")
            return candidates

        self.last_player = PlayerSnapshot(
            kills=None, deaths=None, active_objective=None, weapon=None, vehicle=None,
        )
        self.last_player.full_screenshot = screenshot.copy()

        # 获取当前缓存的地图名称
        en_map = self._collector.get_current_map_name_en()
        cn_map = self._collector.get_current_map_name_cn() or en_map

        # =========================================================
        # 修复后的地图获取与重置逻辑：
        # 1. 换图检测：利用分数跌回 <50 作为“新开局”的唯一判定标准，用来清空旧图缓存。
        # 2. 获取权限：只要当前不知道地图（不论是刚进服、换图清空了、还是之前识别失败），
        #    都允许去按 ESC 拿地图 (application.py里有30秒冷却兜底)。
        # =========================================================
        scores = self._get_cached_team_scores(screenshot)
        if scores and scores[0] is not None and scores[1] is not None:
            min_score = min(scores[0], scores[1])
            if min_score < 50:
                # 只有从 >=50 的状态跌回 <50，才判定为新对局开始
                if self._round_in_progress:
                    log.info("[地图状态] 识别到任意一方分数小于50，判定为新对局开始！重置地图缓存。")
                    self._collector.clear_map_cache()
                    self._round_in_progress = False
                    en_map = None
                    cn_map = None
            else:
                # 双方分数都 >= 50，进入深度对局，打上进度标记
                self._round_in_progress = True

        # 【核心修改】：只要不知道地图，就允许去获取（无视分数）
        if not en_map:
            self._collector.is_map_fetch_allowed = True
        else:
            self._collector.is_map_fetch_allowed = False

        self._current_en_map = en_map
        self.last_server = ServerSnapshot(map_name=cn_map)

        is_test_mode = False
        if hasattr(config, "RunMode"):
            is_test_mode = getattr(config, "RUN_MODE", None) in (config.RunMode.SINGLE_IMAGE, config.RunMode.FOLDER)

        if is_test_mode:
            candidates = self._detect_test_mode(screenshot)
            total_elapsed = (time.time() - total_start) * 1000
            log.info(
                f"========== 🏁 测试模式检测结束 | 发现 {len(candidates)} 项违规 | 总耗时: {total_elapsed:.2f} ms ==========")
            return candidates

        player_candidates = self._detect_player_flow(screenshot)

        if player_candidates:
            id_start = time.time()
            # 检查在子流程中是否已经提取过 player_id (防止载具检测造成重复OCR)
            existing_id = next((c.player_id for c in player_candidates if c.player_id), None)
            if existing_id:
                player_id = existing_id
                id_elapsed = (time.time() - id_start) * 1000
            else:
                player_id = self._safe_collect("collect_player_id", screenshot)
                id_elapsed = (time.time() - id_start) * 1000

            if player_id:
                log.info(f"--- [性能] 步骤：OCR与API匹配ID | 耗时: {id_elapsed:.2f} ms | 最终ID: {player_id} ---")
            else:
                log.warning(f"--- [性能] 步骤：OCR与API匹配ID | 耗时: {id_elapsed:.2f} ms | ⚠️ 未能识别出玩家ID ---")

            verified_candidates = []
            for candidate in player_candidates:
                candidate.player_id = player_id

                # 若是玩家自身违规且无法识别ID，则丢弃
                if not player_id and candidate.rule_code not in ["map_imbalance", "all_objectives", "point_imbalance",
                                                                 "home_objective_violation"]:
                    log.warning(f"🛡️ 识别到个人违规 [{candidate.rule_code}]，但未能提取玩家ID，放弃本次判定。")
                    continue

                verified_candidates.append(candidate)

            player_candidates = verified_candidates

        if player_candidates:
            api_data = self._collector.get_last_matched_api_data()
            self.last_player.api_data = api_data
            candidates.extend(player_candidates)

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

        map_name_en = self._current_en_map
        map_name_cn = self.last_server.map_name

        loadout = self._safe_collect("collect_current_player_loadout", screenshot) or {}

        player_class = loadout.get("class_name")
        vehicle_name = loadout.get("vehicle_name")
        primary = loadout.get("primary_weapon")
        secondary = loadout.get("secondary_weapon")

        self.last_player.kills = kills
        self.last_player.deaths = deaths
        self.last_player.weapon = primary
        self.last_player.vehicle = vehicle_name
        self.last_player.active_objective = active_obj

        elapsed = (time.time() - start_ts) * 1000

        max_kills_limit = getattr(config, "MAX_KILLS", 0)
        if kills is not None and max_kills_limit > 0 and kills > max_kills_limit:
            reason = f"击杀超标 (击杀{kills}人, 超过{max_kills_limit}杀上限)"
            results.append(self._create_candidate("max_kill", reason))

        kd_limit = getattr(config, "KD_LIMIT", 0.0)
        kd_min_kills = getattr(config, "KD_MIN_KILLS", 20)
        if kills is not None and deaths is not None and kd_limit > 0.0:
            if kills >= kd_min_kills:
                kd = kills / deaths if deaths > 0 else float(kills)
                if kd > kd_limit:
                    reason = f"KD超标 (击杀{kills}人,死亡{deaths}次,kd为{kd:.1f},超过{kd_min_kills}杀起算{kd_limit}kd标准)"
                    results.append(self._create_candidate("kd_limit", reason))

        if not loadout.get("skip_check") and getattr(config, "WEAPON_VIOLATION_RULES", None):
            for rule in config.WEAPON_VIOLATION_RULES:
                is_violation, detail = self._check_weapon_rule(rule, loadout)
                if is_violation:
                    cn_detail = ITEM_TRANSLATIONS.get(detail, detail)
                    results.append(self._create_candidate(rule.get("code"), f"使用{cn_detail}"))
                    break

        # 【修改】传入 obj_counts 进行压制判定
        steal_res = self._check_home_steal(map_name_en, team_scores, player_team, active_obj, obj_counts)
        if steal_res: results.extend(steal_res)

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
            "loadout": {}, "player_team": None, "active_obj": None, "team_scores": None,
            "obj_counts": None  # 新增缓存项
        }

        cache["kills"] = self._safe_collect("collect_player_kills", screenshot)
        cache["deaths"] = self._safe_collect("collect_player_deaths", screenshot)

        kills = cache["kills"]
        deaths = cache["deaths"]

        max_kills_limit = getattr(config, "MAX_KILLS", 0)
        if kills is not None and max_kills_limit > 0 and kills > max_kills_limit:
            reason = f"击杀超标 (击杀{kills}人, 超过{max_kills_limit}杀上限)"
            candidates.append(self._create_candidate("max_kill", reason))
            violation_found = True

        kd_limit = getattr(config, "KD_LIMIT", 0.0)
        kd_min_kills = getattr(config, "KD_MIN_KILLS", 20)

        if not violation_found and kills is not None and deaths is not None and kd_limit > 0.0:
            if kills >= kd_min_kills:
                kd = kills / deaths if deaths > 0 else float(kills)
                if kd > kd_limit:
                    reason = f"KD超标 (击杀{kills}人,死亡{deaths}次,kd为{kd:.1f},超过{kd_min_kills}杀起算{kd_limit}kd标准)"
                    candidates.append(self._create_candidate("kd_limit", reason))
                    violation_found = True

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
                    for rule in config.WEAPON_VIOLATION_RULES:
                        is_violation, detail = self._check_weapon_rule(rule, loadout)
                        if is_violation:
                            cn_detail = ITEM_TRANSLATIONS.get(detail, detail)
                            candidates.append(
                                self._create_candidate(rule.get("code"), f"使用{cn_detail}"))
                            violation_found = True
                            break

        # === 高星载具限制判定 ===
        if not violation_found:
            vehicle_limit = getattr(config, "VEHICLES_STAR_LIMIT", 0)
            if vehicle_limit > 0:
                class_name = cache.get("class_name")
                if not class_name:
                    class_name = self._safe_collect("collect_player_class", screenshot)
                    cache["class_name"] = class_name

                if class_name in ("飞行员", "驾驶员"):
                    if not cache.get("loadout"):
                        cache["loadout"] = self._safe_collect("collect_current_player_loadout",
                                                              screenshot) or {}

                    vehicle_type = cache["loadout"].get("vehicle_type")
                    if vehicle_type:
                        from weapon_data import VEHICLE_CATEGORY_TRANSLATIONS
                        cn_vehicle_name = VEHICLE_CATEGORY_TRANSLATIONS.get(vehicle_type)

                        if cn_vehicle_name:
                            player_id_full = self._safe_collect("collect_player_id", screenshot)
                            api_data = self._collector.get_last_matched_api_data()
                            pure_name = api_data.get("name") if api_data else None

                            if pure_name:
                                from vehicle_scraper import check_vehicle_star_limit
                                is_violating, current_stars = check_vehicle_star_limit(
                                    pure_name, cn_vehicle_name, vehicle_limit
                                )
                                if is_violating:
                                    candidate = self._create_candidate(
                                        "vehicle_star_limit",
                                        f"载具超星(开{cn_vehicle_name}{current_stars}星超过{vehicle_limit}星限制)"
                                    )
                                    candidate.player_id = player_id_full
                                    candidates.append(candidate)
                                    violation_found = True
        # === 高星载具限制判定结束 ===

        # === 劣势单人载具判定 ===
        if not violation_found:
            sp_score_limit = getattr(config, "SINGLE_PLAYER_VEHICLES_SCORE_LIMIT", 0)
            if sp_score_limit > 0:
                class_name = cache.get("class_name")
                if not class_name:
                    class_name = self._safe_collect("collect_player_class", screenshot)
                    cache["class_name"] = class_name

                if class_name == "驾驶员":
                    if not cache.get("loadout"):
                        cache["loadout"] = self._safe_collect("collect_current_player_loadout",
                                                              screenshot) or {}

                    vehicle_type = cache["loadout"].get("vehicle_type")

                    # 仅针对轻型坦克和火炮装甲车
                    if vehicle_type in ("LIGHT TANK", "ARTILLERY TRUCK"):
                        if cache["team_scores"] is None:
                            cache["team_scores"] = self._get_cached_team_scores(screenshot)
                        if cache["player_team"] is None:
                            cache["player_team"] = self._safe_collect("collect_player_team", screenshot)

                        team_scores = cache["team_scores"]
                        player_team = cache["player_team"]

                        if team_scores and player_team:
                            left_score, right_score = team_scores
                            score_gap = abs(left_score - right_score)

                            # 如果分差达到设定的阈值
                            if score_gap >= sp_score_limit:
                                leading_team = "TEAM1" if left_score > right_score else (
                                    "TEAM2" if right_score > left_score else None)

                                # 如果当前存在优势方，且玩家不在优势方（即处于劣势方）
                                if leading_team and player_team != leading_team:
                                    from weapon_data import VEHICLE_CATEGORY_TRANSLATIONS
                                    cn_vehicle_name = VEHICLE_CATEGORY_TRANSLATIONS.get(vehicle_type,
                                                                                        "单人载具")

                                    candidates.append(
                                        self._create_candidate("disadvantage_single_vehicle",
                                                               f"劣势单载(分差{score_gap}开{cn_vehicle_name})")
                                    )
                                    violation_found = True
        # === 劣势单人载具判定结束 ===

        map_name_en = self._current_en_map
        if not violation_found and getattr(config, "ENABLE_HOME_OBJECTIVE_VIOLATION",
                                           False) and map_name_en and not is_rule_disabled(map_name_en,
                                                                                           "home_objective_violation"):
            cache["team_scores"] = self._get_cached_team_scores(screenshot)
            cache["player_team"] = self._safe_collect("collect_player_team", screenshot)
            cache["active_obj"] = self._safe_collect("collect_active_objective", screenshot)

            # 【修改】必须采集据点数量以供豁免判断
            cache["obj_counts"] = self._safe_collect("collect_team_objective_counts", screenshot)

            steal_res = self._check_home_steal(map_name_en, cache["team_scores"], cache["player_team"],
                                               cache["active_obj"], cache["obj_counts"])
            if steal_res:
                candidates.extend(steal_res)
                violation_found = True

        if violation_found:
            if not cache["loadout"]:
                cache["loadout"] = self._safe_collect("collect_current_player_loadout", screenshot) or {}
            if cache["active_obj"] is None:
                cache["active_obj"] = self._safe_collect("collect_active_objective", screenshot)

        self.last_player.kills = cache["kills"]
        self.last_player.deaths = cache["deaths"]
        self.last_player.weapon = cache["loadout"].get("primary_weapon")
        self.last_player.vehicle = cache["loadout"].get("vehicle_name")
        self.last_player.active_objective = cache["active_obj"]

        return candidates

    def _detect_server_flow(self, screenshot: Any) -> list[ViolationCandidate]:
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

        if not obj_counts or obj_counts[0] is None or obj_counts[1] is None:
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
            else:
                elapsed = time.monotonic() - self._condition_started_at["point_imbalance"]
                if elapsed >= getattr(config, "SUSTAINED_IMBALANCE_SECONDS", 90):
                    results.append(self._create_candidate("point_imbalance",
                                                          f"压家: 优势方占据 {leading_obj_count}/{total_objs} 点持续 {elapsed:.0f}秒"))
        else:
            self._reset_timer("point_imbalance")

        if total_objs > 0 and leading_obj_count == total_objs and not is_rule_disabled(map_name_en, "all_objectives"):
            results.append(self._create_candidate("all_objectives", f"压家: 优势方占领了全部 {total_objs} 个据点"))

        return results

    def _check_server_imbalance_test_mode(self, map_name_en: str | None, team_scores: tuple[int, int] | None,
                                          obj_counts: tuple[int, int] | None) -> list[ViolationCandidate]:
        results = []
        if not map_name_en or not team_scores or not obj_counts or obj_counts[0] is None or obj_counts[1] is None:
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

        if score_gap >= getattr(config, "SCORE_GAP_THRESHOLD", 300) and not is_rule_disabled(map_name_en,
                                                                                             "map_imbalance"):
            results.append(self._create_candidate("map_imbalance", f"比分不平衡 (分差 {score_gap})"))

        point_imbalance_condition = (
                score_gap > getattr(config, "POINT_IMBALANCE_SCORE_GAP_THRESHOLD", 200)
                and leading_obj_count >= required_leading_objs
                and total_objs > 0
        )
        if point_imbalance_condition and not is_rule_disabled(map_name_en, "point_imbalance"):
            results.append(self._create_candidate("point_imbalance",
                                                  f"测试模式压家触发: 优势方占据 {leading_obj_count}/{total_objs} 点"))

        if total_objs > 0 and leading_obj_count == total_objs and not is_rule_disabled(map_name_en, "all_objectives"):
            results.append(self._create_candidate("all_objectives", f"压家: 优势方占领了全部 {total_objs} 个据点"))

        return results

    def _get_cached_team_scores(self, screenshot: Any) -> tuple[int, int] | None:
        """
        获取队伍比分（带缓存）。
        """
        now = time.monotonic()
        if now - self._last_team_scores_time < 10.0:
            if self._cached_team_scores is not None:
                return self._cached_team_scores

        scores = self._safe_collect("collect_team_scores", screenshot)
        self._last_team_scores_time = now

        if scores and scores[0] is not None and scores[1] is not None:
            self._cached_team_scores = (int(scores[0]), int(scores[1]))
        else:
            self._cached_team_scores = None

        return self._cached_team_scores

    def _safe_collect(self, method_name: str, screenshot: Any) -> Any:
        method = getattr(self._collector, method_name, None)
        if not callable(method):
            return None
        try:
            res = method(screenshot)
            return res
        except Exception:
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

    def _check_home_steal(self, map_name_en, team_scores, player_team, active_obj, obj_counts) -> list[
        ViolationCandidate]:
        """
        【修改】接收 obj_counts，增加全线压制的合理进攻豁免
        """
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
                # ==== 新增：全线压制的豁免逻辑 ====
                if obj_counts and obj_counts[0] is not None and obj_counts[1] is not None:
                    total_objs = map_info.get("objective_count", 0)
                    if total_objs > 0:
                        left_obj_count, right_obj_count = obj_counts
                        leading_obj_count = left_obj_count if leading_team == "TEAM1" else right_obj_count

                        # 如果优势方已经占据了 总点数-1 个点，说明只剩下最后的点在打，这种推进属于合理进攻，不视为偷家
                        if leading_obj_count >= total_objs - 1:
                            log.debug(
                                f"[优势偷家豁免] 优势方已占据 {leading_obj_count}/{total_objs} 个点，触发全面压制豁免。")
                            return []
                # ===================================

                team1_home = map_info.get("team1_home_objective")
                team2_home = map_info.get("team2_home_objective")
                is_stealing = (player_team == "TEAM1" and active_obj == team2_home) or \
                              (player_team == "TEAM2" and active_obj == team1_home)
                if is_stealing:
                    return [self._create_candidate("home_objective_violation", f"优势偷家 (分差 {score_gap})")]
        return []

    def _reset_timer(self, rule_code: str) -> None:
        if self._condition_started_at.pop(rule_code, None) is not None:
            pass

    def _create_candidate(self, rule_code: str, message: str) -> ViolationCandidate:
        return ViolationCandidate(rule_code=rule_code, message=message, player_id=None, confidence=1.0, metadata={})
