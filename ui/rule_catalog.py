"""内置违规规则目录（只读展示，供监控面板使用）。"""

from __future__ import annotations

from typing import Any

import config


RULE_CODE_LABELS: dict[str, str] = {
    "max_kill": "超杀限制",
    "kd_limit": "KD 限制",
    "banned_vehicle": "禁用载具",
    "scout_flash_flare": "侦察兵闪光弹",
    "support_airburst_mortar": "支援兵空爆迫击炮",
    "map_imbalance": "比分不平衡",
    "point_imbalance": "占点不平衡（压家）",
    "all_objectives": "全据点占领（压家）",
    "home_objective_violation": "偷家",
}


def build_builtin_rules_summary() -> list[dict[str, str]]:
    """从 config 生成当前生效的内置规则摘要。"""

    rows: list[dict[str, str]] = []

    max_kills = getattr(config, "MAX_KILLS", 0)
    if max_kills > 0:
        rows.append({
            "code": "max_kill",
            "name": RULE_CODE_LABELS["max_kill"],
            "detail": f"击杀数 > {max_kills}",
        })
    else:
        rows.append({
            "code": "max_kill",
            "name": RULE_CODE_LABELS["max_kill"],
            "detail": "未启用（MAX_KILLS = 0）",
        })

    kd_limit = getattr(config, "KD_LIMIT", 0.0)
    kd_min = getattr(config, "KD_MIN_KILLS", 0)
    if kd_limit > 0:
        rows.append({
            "code": "kd_limit",
            "name": RULE_CODE_LABELS["kd_limit"],
            "detail": (
                f"击杀 ≥ {kd_min} 时，KD > {kd_limit}"
            ),
        })

    if getattr(config, "ENABLE_HOME_OBJECTIVE_VIOLATION", False):
        rows.append({
            "code": "home_objective_violation",
            "name": RULE_CODE_LABELS["home_objective_violation"],
            "detail": (
                f"开局 ≤ {getattr(config, 'STEAL_BASE_START_SCORE_LIMIT', 100)} 分"
                f" / 优势分差 ≥ "
                f"{getattr(config, 'STEAL_BASE_ADVANTAGE_SCORE_GAP', 100)}"
            ),
        })

    rows.append({
        "code": "map_imbalance",
        "name": RULE_CODE_LABELS["map_imbalance"],
        "detail": (
            f"分差 ≥ {getattr(config, 'SCORE_GAP_THRESHOLD', 200)}"
            f"（优势方 < "
            f"{getattr(config, 'SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE', 700)} 分）"
        ),
    })

    rows.append({
        "code": "point_imbalance",
        "name": RULE_CODE_LABELS["point_imbalance"],
        "detail": (
            f"分差 > {getattr(config, 'POINT_IMBALANCE_SCORE_GAP_THRESHOLD', 100)}"
            f" 且占点优势持续 "
            f"{getattr(config, 'SUSTAINED_IMBALANCE_SECONDS', 90):.0f} 秒"
        ),
    })

    rows.append({
        "code": "all_objectives",
        "name": RULE_CODE_LABELS["all_objectives"],
        "detail": "优势方占领全部据点",
    })

    weapon_rules = getattr(config, "WEAPON_VIOLATION_RULES", ()) or ()
    for rule in weapon_rules:
        code = str(rule.get("code", ""))
        rows.append({
            "code": code,
            "name": str(rule.get("name", RULE_CODE_LABELS.get(code, code))),
            "detail": _summarize_weapon_rule(rule),
        })

    return rows


def _summarize_weapon_rule(rule: dict[str, Any]) -> str:
    parts: list[str] = []

    req_classes = rule.get("required_classes")
    if req_classes:
        parts.append(f"兵种：{'、'.join(req_classes)}")

    banned = rule.get("banned_weapons") or rule.get("banned_gadgets") or rule.get("banned_vehicles")
    if banned:
        items = "、".join(str(x) for x in banned[:3])
        if len(banned) > 3:
            items += "…"
        parts.append(f"禁用：{items}")

    return "；".join(parts) if parts else "武器/载具组合限制"
