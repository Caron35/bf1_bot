"""规则 UI 的 Mock 后端：本地 JSON 持久化，不连接 violation_detector。"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import config

from ui.rule_catalog import RULE_CODE_LABELS, build_builtin_rules_summary
from ui.rules_contract import (
    BackendResult,
    BuiltinRulesConfig,
    ConditionDefinition,
    CustomRule,
    LogicMode,
    RuleCondition,
    RuleScope,
    RulesBundle,
    WeaponRuleConfig,
)


DEFAULT_STORE_DIR = Path("data/ui_rules")


def _default_builtin_from_config() -> BuiltinRulesConfig:
    weapon_rules: list[WeaponRuleConfig] = []
    for item in getattr(config, "WEAPON_VIOLATION_RULES", ()) or ():
        weapon_rules.append(
            WeaponRuleConfig(
                code=str(item.get("code", "")),
                name=str(item.get("name", "")),
                required_classes=list(item.get("required_classes") or []),
                banned_vehicles=list(item.get("banned_vehicles") or []),
                banned_gadgets=list(item.get("banned_gadgets") or []),
                banned_weapons=list(item.get("banned_weapons") or []),
                enabled=True,
            )
        )

    return BuiltinRulesConfig(
        max_kills=int(getattr(config, "MAX_KILLS", 0)),
        kd_limit=float(getattr(config, "KD_LIMIT", 4.0)),
        kd_min_kills=int(getattr(config, "KD_MIN_KILLS", 30)),
        enable_home_objective_violation=bool(
            getattr(config, "ENABLE_HOME_OBJECTIVE_VIOLATION", True)
        ),
        steal_base_start_score_limit=int(
            getattr(config, "STEAL_BASE_START_SCORE_LIMIT", 100)
        ),
        steal_base_advantage_score_gap=int(
            getattr(config, "STEAL_BASE_ADVANTAGE_SCORE_GAP", 100)
        ),
        score_imbalance_max_advantage_score=int(
            getattr(config, "SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE", 700)
        ),
        score_gap_threshold=int(
            getattr(config, "SCORE_GAP_THRESHOLD", 200)
        ),
        point_imbalance_score_gap_threshold=int(
            getattr(config, "POINT_IMBALANCE_SCORE_GAP_THRESHOLD", 100)
        ),
        sustained_imbalance_seconds=float(
            getattr(config, "SUSTAINED_IMBALANCE_SECONDS", 90.0)
        ),
        weapon_rules=weapon_rules,
        map_rule_overrides={},
    )


def _default_custom_rules() -> list[CustomRule]:
    return [
        CustomRule(
            id="demo_score_vehicle",
            name="示例：大比分时禁用重轰",
            enabled=False,
            scope=RuleScope.PLAYER,
            logic=LogicMode.ALL,
            conditions=[
                RuleCondition(
                    signal_id="score_gap",
                    operator=">=",
                    value=200,
                ),
                RuleCondition(
                    signal_id="vehicle_name",
                    operator="in",
                    value=["Heavy Strategic Bomber"],
                ),
            ],
            report_as="custom_score_vehicle",
            message_template="大比分情况下使用禁用载具：{vehicle_name}",
            phase=2,
        ),
    ]


def _condition_catalog() -> list[ConditionDefinition]:
    number_ops = [">=", ">", "<=", "<", "==", "!="]
    return [
        ConditionDefinition(
            "score_gap", "双方分差", "number", number_ops,
            RuleScope.SERVER, "left_score 与 right_score 之差的绝对值", 2,
        ),
        ConditionDefinition(
            "leading_score", "领先方分数", "number", number_ops,
            RuleScope.SERVER, "当前领先方得分", 2,
        ),
        ConditionDefinition(
            "player_kills", "玩家击杀数", "number", number_ops,
            RuleScope.PLAYER, "观战玩家 OCR 击杀", 2,
        ),
        ConditionDefinition(
            "player_deaths", "玩家死亡数", "number", number_ops,
            RuleScope.PLAYER, "观战玩家 OCR 死亡", 2,
        ),
        ConditionDefinition(
            "player_kd", "玩家 KD", "number", number_ops,
            RuleScope.PLAYER, "击杀/死亡（死亡为 0 时按击杀算）", 2,
        ),
        ConditionDefinition(
            "class_name", "兵种", "string_list", ["in", "not_in"],
            RuleScope.PLAYER, "如 侦察兵、支援兵、驾驶员", 2,
        ),
        ConditionDefinition(
            "vehicle_name", "载具名称", "string_list", ["in", "not_in"],
            RuleScope.PLAYER, "weapon_data 识别出的载具", 2,
        ),
        ConditionDefinition(
            "primary_weapon", "主武器", "string_list", ["in", "not_in"],
            RuleScope.PLAYER, "主武器标准名", 2,
        ),
        ConditionDefinition(
            "gadget_name", "配备", "string_list", ["in", "not_in"],
            RuleScope.PLAYER, "配备1/配备2 合并匹配", 2,
        ),
        ConditionDefinition(
            "active_objective", "争夺据点", "string_list", ["in", "not_in", "=="],
            RuleScope.PLAYER, "A-G 或家点", 2,
        ),
        ConditionDefinition(
            "player_team", "玩家阵营", "string_list", ["in", "=="],
            RuleScope.PLAYER, "TEAM1 / TEAM2", 2,
        ),
        ConditionDefinition(
            "leading_obj_count", "领先方占点数", "number", number_ops,
            RuleScope.SERVER, "优势方占据据点数量", 2,
        ),
        ConditionDefinition(
            "total_objectives", "地图总据点数", "number", number_ops,
            RuleScope.SERVER, "来自 map_data.objective_count", 2,
        ),
        ConditionDefinition(
            "map_name_en", "地图(英)", "string_list", ["in", "not_in", "=="],
            RuleScope.SERVER, "标准英文地图名", 2,
        ),
        ConditionDefinition(
            "sustained_seconds", "条件持续秒数", "number", number_ops,
            RuleScope.SERVER, "第三期：计时类规则", 3,
        ),
        ConditionDefinition(
            "rule_disabled_on_map", "地图禁用某内置规则", "boolean", ["=="],
            RuleScope.SERVER, "第三期：map_data.MAP_POLICIES", 3,
        ),
    ]


class MockRulesBackend:
    """前端开发/预览用后端。写入 data/ui_rules/*.json。"""

    def __init__(self, store_dir: Path | None = None) -> None:
        self._store_dir = store_dir or DEFAULT_STORE_DIR
        self._store_dir.mkdir(parents=True, exist_ok=True)
        self._builtin_path = self._store_dir / "builtin_rules.json"
        self._custom_path = self._store_dir / "custom_rules.json"

    def get_backend_mode(self) -> str:
        return "mock"

    def load_builtin_rules(self) -> BuiltinRulesConfig:
        if not self._builtin_path.exists():
            return _default_builtin_from_config()

        data = json.loads(
            self._builtin_path.read_text(encoding="utf-8")
        )
        return _dict_to_builtin(data)

    def save_builtin_rules(
        self,
        config_obj: BuiltinRulesConfig,
    ) -> BackendResult:
        self._builtin_path.write_text(
            json.dumps(
                _builtin_to_dict(config_obj),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return BackendResult(
            ok=True,
            message="已保存到 Mock 存储（未应用到 violation_detector）",
        )

    def load_custom_rules(self) -> list[CustomRule]:
        if not self._custom_path.exists():
            return _default_custom_rules()

        data = json.loads(
            self._custom_path.read_text(encoding="utf-8")
        )
        return [_dict_to_custom(item) for item in data]

    def save_custom_rules(
        self,
        rules: list[CustomRule],
    ) -> BackendResult:
        payload = [_custom_to_dict(rule) for rule in rules]
        self._custom_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return BackendResult(
            ok=True,
            message=f"已保存 {len(rules)} 条自定义规则（Mock）",
        )

    def get_condition_catalog(self) -> list[ConditionDefinition]:
        return _condition_catalog()

    def validate_custom_rule(
        self,
        rule: CustomRule,
    ) -> BackendResult:
        if not rule.name.strip():
            return BackendResult(ok=False, message="规则名称不能为空")

        if not rule.conditions:
            return BackendResult(ok=False, message="至少添加一个条件")

        catalog = {item.signal_id: item for item in _condition_catalog()}
        for index, cond in enumerate(rule.conditions, start=1):
            if cond.signal_id not in catalog:
                return BackendResult(
                    ok=False,
                    message=f"条件 {index}：未知 signal '{cond.signal_id}'",
                )
            if cond.operator not in catalog[cond.signal_id].operators:
                return BackendResult(
                    ok=False,
                    message=(
                        f"条件 {index}：运算符 "
                        f"'{cond.operator}' 不支持"
                    ),
                )

        if rule.logic == LogicMode.ANY and rule.phase < 3:
            return BackendResult(
                ok=False,
                message="OR 组合为第三期功能（UI 已预留）",
            )

        return BackendResult(ok=True, message="校验通过（Mock）")

    def reload_runtime_rules(self) -> BackendResult:
        summary = build_builtin_rules_summary()
        return BackendResult(
            ok=True,
            message=(
                "Mock 模式：未连接 violation_detector。"
                f"当前 config 只读摘要 {len(summary)} 条。"
            ),
            data=summary,
        )

    def export_rules_bundle(self) -> RulesBundle:
        return RulesBundle(
            schema_version=1,
            builtin=self.load_builtin_rules(),
            custom_rules=self.load_custom_rules(),
        )

    def import_rules_bundle(
        self,
        bundle: RulesBundle,
    ) -> BackendResult:
        if bundle.builtin is not None:
            self.save_builtin_rules(bundle.builtin)
        if bundle.custom_rules:
            self.save_custom_rules(bundle.custom_rules)
        return BackendResult(ok=True, message="规则包已导入（Mock）")

    def preview_custom_rule(
        self,
        rule: CustomRule,
        sample_context: dict[str, Any] | None = None,
    ) -> BackendResult:
        context = sample_context or {
            "score_gap": 220,
            "vehicle_name": "Heavy Strategic Bomber",
            "player_kills": 30,
            "class_name": "驾驶员",
        }

        validation = self.validate_custom_rule(rule)
        if not validation.ok:
            return validation

        matched = _evaluate_mock(rule, context)
        label = RULE_CODE_LABELS.get(rule.report_as, rule.name)
        if matched:
            msg = rule.message_template or f"触发规则：{label}"
            for key, value in context.items():
                msg = msg.replace(f"{{{key}}}", str(value))
            return BackendResult(
                ok=True,
                message=f"模拟结果：触发 ✓ — {msg}",
                data={"matched": True, "context": context},
            )

        return BackendResult(
            ok=True,
            message="模拟结果：未触发 ✗",
            data={"matched": False, "context": context},
        )


def _evaluate_mock(
    rule: CustomRule,
    context: dict[str, Any],
) -> bool:
    results: list[bool] = []

    for cond in rule.conditions:
        actual = context.get(cond.signal_id)
        expected = cond.value
        op = cond.operator

        if op == "in":
            items = expected if isinstance(expected, list) else [expected]
            ok = actual in items
        elif op == "not_in":
            items = expected if isinstance(expected, list) else [expected]
            ok = actual not in items
        elif op == ">=":
            ok = actual is not None and actual >= expected
        elif op == ">":
            ok = actual is not None and actual > expected
        elif op == "<=":
            ok = actual is not None and actual <= expected
        elif op == "<":
            ok = actual is not None and actual < expected
        elif op == "==":
            ok = actual == expected
        elif op == "!=":
            ok = actual != expected
        else:
            ok = False

        results.append(ok)

    if not results:
        return False

    if rule.logic == LogicMode.ANY:
        return any(results)
    return all(results)


def _builtin_to_dict(obj: BuiltinRulesConfig) -> dict[str, Any]:
    data = asdict(obj)
    data["weapon_rules"] = [asdict(w) for w in obj.weapon_rules]
    return data


def _dict_to_builtin(data: dict[str, Any]) -> BuiltinRulesConfig:
    weapons = [
        WeaponRuleConfig(**item)
        for item in data.get("weapon_rules", [])
    ]
    data = dict(data)
    data["weapon_rules"] = weapons
    return BuiltinRulesConfig(**data)


def _custom_to_dict(rule: CustomRule) -> dict[str, Any]:
    data = asdict(rule)
    data["scope"] = rule.scope.value
    data["logic"] = rule.logic.value
    data["conditions"] = [asdict(c) for c in rule.conditions]
    return data


def _dict_to_custom(data: dict[str, Any]) -> CustomRule:
    conditions = [
        RuleCondition(**item)
        for item in data.get("conditions", [])
    ]
    return CustomRule(
        id=data.get("id", str(uuid.uuid4())),
        name=data.get("name", "未命名"),
        enabled=bool(data.get("enabled", True)),
        scope=RuleScope(data.get("scope", "player")),
        logic=LogicMode(data.get("logic", "all")),
        conditions=conditions,
        report_as=data.get("report_as", ""),
        message_template=data.get("message_template", ""),
        phase=int(data.get("phase", 2)),
        metadata=data.get("metadata", {}),
    )
