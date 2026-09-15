"""规则 UI 与后端对接的数据契约（前后端共用类型定义）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal, Protocol


class RuleScope(str, Enum):
    PLAYER = "player"
    SERVER = "server"


class LogicMode(str, Enum):
    ALL = "all"  # AND（第二期）
    ANY = "any"  # OR（第三期预留）


@dataclass
class WeaponRuleConfig:
    code: str
    name: str
    required_classes: list[str] = field(default_factory=list)
    banned_vehicles: list[str] = field(default_factory=list)
    banned_gadgets: list[str] = field(default_factory=list)
    banned_weapons: list[str] = field(default_factory=list)
    enabled: bool = True


@dataclass
class BuiltinRulesConfig:
    """第一期：内置规则可调参数（对应 config.py 违规段）。"""

    max_kills: int = 0
    kd_limit: float = 4.0
    kd_min_kills: int = 30

    enable_home_objective_violation: bool = True
    steal_base_start_score_limit: int = 100
    steal_base_advantage_score_gap: int = 100

    score_imbalance_max_advantage_score: int = 700
    score_gap_threshold: int = 200
    point_imbalance_score_gap_threshold: int = 100
    sustained_imbalance_seconds: float = 90.0

    weapon_rules: list[WeaponRuleConfig] = field(default_factory=list)

    # 第三期预留：按地图禁用规则（UI 先展示，后端未接）
    map_rule_overrides: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class ConditionDefinition:
    """条件目录项：UI 用于渲染下拉框，后端用于校验。"""

    signal_id: str
    label: str
    value_type: Literal["number", "string", "string_list", "boolean"]
    operators: list[str]
    scope: RuleScope
    description: str = ""
    phase: int = 2  # 2=可用, 3=预留


@dataclass
class RuleCondition:
    """单条条件：signal + operator + value。"""

    signal_id: str
    operator: str
    value: Any


@dataclass
class CustomRule:
    """第二期/第三期：用户自定义组合规则。"""

    id: str
    name: str
    enabled: bool = True
    scope: RuleScope = RuleScope.PLAYER
    logic: LogicMode = LogicMode.ALL
    conditions: list[RuleCondition] = field(default_factory=list)
    report_as: str = ""
    message_template: str = ""
    phase: int = 2
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RulesBundle:
    """完整规则包（导入/导出）。"""

    schema_version: int = 1
    builtin: BuiltinRulesConfig | None = None
    custom_rules: list[CustomRule] = field(default_factory=list)


@dataclass
class BackendResult:
    ok: bool
    message: str = ""
    data: Any = None


class RulesBackend(Protocol):
    """后端需实现的规则接口。UI 只依赖此 Protocol，不直接访问 violation_detector。"""

    def get_backend_mode(self) -> str:
        """返回 'mock' | 'live' 等，供 UI 显示连接状态。"""
        ...

    def load_builtin_rules(self) -> BuiltinRulesConfig:
        ...

    def save_builtin_rules(
        self,
        config: BuiltinRulesConfig,
    ) -> BackendResult:
        ...

    def load_custom_rules(self) -> list[CustomRule]:
        ...

    def save_custom_rules(
        self,
        rules: list[CustomRule],
    ) -> BackendResult:
        ...

    def get_condition_catalog(self) -> list[ConditionDefinition]:
        ...

    def validate_custom_rule(
        self,
        rule: CustomRule,
    ) -> BackendResult:
        ...

    def reload_runtime_rules(self) -> BackendResult:
        """通知后端热重载（live 模式由 violation_detector 对接）。"""
        ...

    def export_rules_bundle(self) -> RulesBundle:
        ...

    def import_rules_bundle(
        self,
        bundle: RulesBundle,
    ) -> BackendResult:
        ...

    def preview_custom_rule(
        self,
        rule: CustomRule,
        sample_context: dict[str, Any] | None = None,
    ) -> BackendResult:
        """第三期：用样本 context 模拟规则是否触发。"""
