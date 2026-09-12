# map_data.py

from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from typing import Any


log = logging.getLogger("地图配置")


# ============================================================
# 规则名称
# ============================================================
RULE_HOME_OBJECTIVE_VIOLATION = "home_objective_violation"
RULE_MAP_IMBALANCE = "map_imbalance"
RULE_POINT_IMBALANCE = "point_imbalance"    # 新增：占点不平衡
RULE_ALL_OBJECTIVES = "all_objectives"      # 新增：压家


# ============================================================
# 模糊匹配配置
# ============================================================

# OCR 文本与地图名称的相似度达到该值时才认为匹配成功。
#
# 数值越低，越容易匹配成功，但误匹配概率也越高。
# 数值越高，匹配越严格，但 OCR 少量错误可能匹配失败。
MAP_FUZZY_MATCH_THRESHOLD = 0.45


# ============================================================
# 地图标准名称和中文名称
# ============================================================

# 键为地图标准英文名，值为官方中文名。
MAP_NAMES: dict[str, str] = {
    "ACHI BABA": "阿奇巴巴",
    "ALBION": "阿尔比恩",
    "AMIENS": "亚眠",
    "ARGONNE FOREST": "阿尔贡森林",
    "BALLROOM BLITZ": "流血宴厅",
    "BRUSILOV KEEP": "伯鲁希洛夫关口",
    "CAPE HELLES": "海丽斯岬",
    "CAPORETTO": "卡波雷托",
    "EMPIRE'S EDGE": "帝国边境",
    "FAO FORTRESS": "法欧堡",
    "FORT DE VAUX": "法乌克斯要塞",
    "GALICIA": "加利西亚",
    "GIANT'S SHADOW": "庞然暗影",
    "HELIGOLAND BIGHT": "黑尔戈兰湾",
    "ŁUPKÓW PASS": "武璞库山口",
    "MONTE GRAPPA": "格拉巴山",
    "NIVELLE NIGHTS": "尼维尔之夜",
    "PASSCHENDAELE": "帕斯尚尔",
    "PRISE DE TAHURE": "攻占托尔",
    "RIVER SOMME": "索姆河",
    "RUPTURE": "决裂",
    "SINAI DESERT": "西奈沙漠",
    "SOISSONS": "苏瓦松",
    "ST QUENTIN SCAR": "圣康坦的伤痕",
    "SUEZ": "苏伊士",
    "TSARITSYN": "察里津",
    "VERDUN HEIGHTS": "凡尔登高地",
    "VOLGA RIVER": "窝瓦河",
    "ZEEBRUGGE": "泽布吕赫",
}


# 兼容的地图别名。
#
# 最终值统一为 MAP_NAMES 中的标准英文名称。
MAP_ALIASES: dict[str, str] = {}

for _map_name, _map_cn_name in MAP_NAMES.items():
    MAP_ALIASES[_map_name] = _map_name
    MAP_ALIASES[_map_cn_name] = _map_name

# ŁUPKÓW PASS 的无重音写法。
MAP_ALIASES["LUPKOW PASS"] = "ŁUPKÓW PASS"

# 其他常见 OCR 或输入兼容写法。
MAP_ALIASES["LUPKOWPASS"] = "ŁUPKÓW PASS"
MAP_ALIASES["ST QUENTIN'S SCAR"] = (
    "ST QUENTIN SCAR"
)
MAP_ALIASES["STQUENTINSCAR"] = (
    "ST QUENTIN SCAR"
)


# ============================================================
# 白名单
# ============================================================

# 如下地图不检测偷家。
STEAL_BASE_WHITELIST_STR = """
海丽斯岬
卡波雷托
法乌克斯要塞
黑尔戈兰湾
尼维尔之夜
索姆河
泽布吕赫
攻占托尔
察里津
"""


# 如下地图不检测比分不平衡。
SCORE_IMBALANCE_WHITELIST_STR = """
海丽斯岬
卡波雷托
索姆河
黑尔戈兰湾
泽布吕赫
察里津
"""


# ============================================================
# 地图名称处理
# ============================================================


def _clean_map_text(value: str) -> str:
    """清理地图名称文本，便于精确和模糊匹配。"""

    value = unicodedata.normalize(
        "NFKC",
        str(value),
    )

    value = value.strip().upper()

    # 去除空格、下划线、连字符、引号等。
    value = re.sub(
        r"[\s_\-—–'’`\"]+",
        "",
        value,
    )

    return value


def _build_clean_aliases() -> dict[str, str]:
    """构造清洗后的地图别名索引。"""

    clean_aliases: dict[str, str] = {}

    for alias, map_name in MAP_ALIASES.items():
        clean_alias = _clean_map_text(alias)

        if clean_alias:
            clean_aliases[clean_alias] = map_name

    return clean_aliases


_CLEAN_MAP_ALIASES = _build_clean_aliases()


def normalize_map_name(
    map_name: str | None,
) -> str | None:
    """将中文或英文地图名转换为标准英文名。

    处理顺序：

    1. 原始文本精确匹配。
    2. 清理大小写、空格、标点后精确匹配。
    3. 使用相似度进行模糊匹配。

    无法达到最低相似度时返回 None。
    """

    if map_name is None:
        return None

    value = str(map_name).strip()

    if not value:
        return None

    # 第一层：原始文本精确匹配。
    if value in MAP_ALIASES:
        return MAP_ALIASES[value]

    # 第二层：清理后的精确匹配。
    clean_value = _clean_map_text(value)

    if clean_value in _CLEAN_MAP_ALIASES:
        return _CLEAN_MAP_ALIASES[clean_value]

    # 第三层：模糊匹配。
    best_map_name: str | None = None
    best_score = 0.0

    for alias, map_name_value in _CLEAN_MAP_ALIASES.items():
        score = difflib.SequenceMatcher(
            None,
            clean_value,
            alias,
        ).ratio()

        if score > best_score:
            best_score = score
            best_map_name = map_name_value

    if (
        best_map_name is None
        or best_score < MAP_FUZZY_MATCH_THRESHOLD
    ):
        log.warning(
            "无法识别地图名称：输入=%r，最高相似度=%.3f",
            map_name,
            best_score,
        )
        return None

    log.info(
        "地图名称模糊匹配：输入=%r，匹配=%s，"
        "中文名=%s，相似度=%.3f",
        map_name,
        best_map_name,
        MAP_NAMES[best_map_name],
        best_score,
    )

    return best_map_name


def get_map_name_en(
    map_name: str | None,
) -> str | None:
    """返回最接近的标准英文地图名。

    参数可以是中文名、英文名或 OCR 识别结果。

    示例：

        get_map_name_en("亚眠")
        # "AMIENS"

        get_map_name_en("AMIEN")
        # "AMIENS"
    """

    return normalize_map_name(map_name)


def get_map_name_cn(
    map_name: str | None,
) -> str | None:
    """返回最接近的标准中文地图名。

    参数可以是中文名、英文名或 OCR 识别结果。

    示例：

        get_map_name_cn("AMIENS")
        # "亚眠"

        get_map_name_cn("亚眠")
        # "亚眠"
    """

    normalized_name = normalize_map_name(map_name)

    if normalized_name is None:
        return None

    return MAP_NAMES.get(normalized_name)


# 以下两个别名方法用于兼容不同调用习惯。
find_map_name_en = get_map_name_en
find_map_name_cn = get_map_name_cn


# ============================================================
# 白名单处理
# ============================================================


def _parse_whitelist(
    whitelist_text: str,
) -> set[str]:
    """将白名单文本转换为标准英文地图名集合。"""

    result: set[str] = set()

    for line in whitelist_text.splitlines():
        map_name = line.strip()

        if not map_name:
            continue

        normalized_name = normalize_map_name(map_name)

        if normalized_name is None:
            raise ValueError(
                f"白名单中的地图无法识别：{map_name}"
            )

        result.add(normalized_name)

    return result


STEAL_BASE_WHITELIST: set[str] = _parse_whitelist(
    STEAL_BASE_WHITELIST_STR
)

SCORE_IMBALANCE_WHITELIST: set[str] = _parse_whitelist(
    SCORE_IMBALANCE_WHITELIST_STR
)


# ============================================================
# 地图策略构造函数
# ============================================================


def _get_default_team2_home(
    objective_count: int,
) -> str | None:
    """取得默认第二阵营家点。

    规则：

    - 3 个点时返回 C。
    - 5 个点时返回 E。
    - 6 个点时返回 F。
    - 7 个点时返回 G。
    """

    if objective_count <= 0:
        return None

    return chr(
        ord("A") + objective_count - 1
    )


def _create_map_policy(
    objective_count: int,
    pressure_limit: int | None,
    *,
    team2_home_override: str | None = None,
    disabled_rules: set[str] | None = None,
) -> dict[str, Any]:
    """创建一张地图的策略配置。"""

    if objective_count > 0:
        team1_home_objective = "A"

        if team2_home_override is not None:
            team2_home_objective = (
                team2_home_override.upper()
            )
        else:
            team2_home_objective = (
                _get_default_team2_home(
                    objective_count
                )
            )
    else:
        team1_home_objective = None
        team2_home_objective = None

    home_objectives = {
        objective
        for objective in (
            team1_home_objective,
            team2_home_objective,
        )
        if objective is not None
    }

    return {
        "objective_count": objective_count,
        "pressure_limit": pressure_limit,
        "team1_home_objective": (
            team1_home_objective
        ),
        "team2_home_objective": (
            team2_home_objective
        ),
        "home_objectives": home_objectives,
        "disabled_rules": set(
            disabled_rules or set()
        ),
    }


# ============================================================
# 地图策略
# ============================================================

MAP_POLICIES: dict[str, dict[str, Any]] = {
    "ACHI BABA": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "ALBION": _create_map_policy(
        objective_count=7,
        pressure_limit=1,
    ),

    "AMIENS": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),

    "ARGONNE FOREST": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "BALLROOM BLITZ": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "BRUSILOV KEEP": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "CAPE HELLES": _create_map_policy(
        objective_count=0,
        pressure_limit=None,
    ),

    "CAPORETTO": _create_map_policy(
        objective_count=0,
        pressure_limit=None,
    ),

    "EMPIRE'S EDGE": _create_map_policy(
        objective_count=7,
        pressure_limit=2,
    ),

    "FAO FORTRESS": _create_map_policy(
        objective_count=0,
        pressure_limit=None,
    ),

    "FORT DE VAUX": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "GALICIA": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "GIANT'S SHADOW": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),

    "HELIGOLAND BIGHT": _create_map_policy(
        objective_count=7,
        pressure_limit=2,
    ),

    "ŁUPKÓW PASS": _create_map_policy(
        objective_count=7,
        pressure_limit=2,
    ),

    "MONTE GRAPPA": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "NIVELLE NIGHTS": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),

    "PASSCHENDAELE": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "PRISE DE TAHURE": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "RIVER SOMME": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),

    "RUPTURE": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "SINAI DESERT": _create_map_policy(
        objective_count=7,
        pressure_limit=2,
        team2_home_override="F",
    ),

    "SOISSONS": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "ST QUENTIN SCAR": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),

    "SUEZ": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "TSARITSYN": _create_map_policy(
        objective_count=3,
        pressure_limit=0,
    ),

    "VERDUN HEIGHTS": _create_map_policy(
        objective_count=5,
        pressure_limit=1,
    ),

    "VOLGA RIVER": _create_map_policy(
        objective_count=7,
        pressure_limit=1,
    ),

    "ZEEBRUGGE": _create_map_policy(
        objective_count=6,
        pressure_limit=1,
    ),
}


# ============================================================
# 根据白名单自动设置禁用规则
# ============================================================

for _map_name in STEAL_BASE_WHITELIST:
    if _map_name not in MAP_POLICIES:
        log.warning(
            "偷家白名单中的地图没有策略配置：%s",
            _map_name,
        )
        continue

    MAP_POLICIES[_map_name]["disabled_rules"].add(
        RULE_HOME_OBJECTIVE_VIOLATION
    )


for _map_name in SCORE_IMBALANCE_WHITELIST:
    if _map_name not in MAP_POLICIES:
        log.warning(
            "比分不平衡白名单中的地图没有策略配置：%s",
            _map_name,
        )
        continue

    MAP_POLICIES[_map_name]["disabled_rules"].add(
        RULE_MAP_IMBALANCE
    )


# ============================================================
# 地图配置查询方法
# ============================================================


def get_map_policy(
    map_name: str | None,
) -> dict[str, Any] | None:
    """根据中文名、英文名或 OCR 文本取得地图策略。"""

    normalized_name = normalize_map_name(map_name)

    if normalized_name is None:
        return None

    return MAP_POLICIES.get(normalized_name)


def get_map_info(
    map_name: str | None,
) -> dict[str, Any] | None:
    """返回地图完整信息。

    返回示例：

        {
            "map_name_en": "AMIENS",
            "map_name_cn": "亚眠",
            "objective_count": 6,
            "pressure_limit": 1,
            "team1_home_objective": "A",
            "team2_home_objective": "F",
            "home_objectives": {"A", "F"},
            "detect_home_objective_violation": True,
            "detect_map_imbalance": True,
            "disabled_rules": set(),
        }

    返回的是新字典，调用方修改它不会直接修改全局配置。
    """

    normalized_name = normalize_map_name(map_name)

    if normalized_name is None:
        return None

    policy = MAP_POLICIES.get(normalized_name)

    if policy is None:
        return None

    disabled_rules = set(
        policy.get(
            "disabled_rules",
            set(),
        )
    )

    return {
        "map_name_en": normalized_name,
        "map_name_cn": MAP_NAMES[normalized_name],
        "objective_count": policy.get(
            "objective_count"
        ),
        "pressure_limit": policy.get(
            "pressure_limit"
        ),
        "team1_home_objective": policy.get(
            "team1_home_objective"
        ),
        "team2_home_objective": policy.get(
            "team2_home_objective"
        ),
        "home_objectives": set(
            policy.get(
                "home_objectives",
                set(),
            )
        ),
        "detect_home_objective_violation": (
            RULE_HOME_OBJECTIVE_VIOLATION
            not in disabled_rules
        ),
        "detect_map_imbalance": (
            RULE_MAP_IMBALANCE
            not in disabled_rules
        ),
        "disabled_rules": disabled_rules,
    }


def is_rule_disabled(
    map_name: str | None,
    rule_name: str,
) -> bool:
    """判断地图是否禁用指定规则。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return False

    disabled_rules = policy.get(
        "disabled_rules",
        set(),
    )

    return rule_name in disabled_rules


def is_rule_enabled(
    map_name: str | None,
    rule_name: str,
) -> bool:
    """判断地图是否启用指定规则。"""

    return not is_rule_disabled(
        map_name,
        rule_name,
    )


def should_check_home_objective_violation(
    map_name: str | None,
) -> bool:
    """判断是否检测偷家。"""

    return is_rule_enabled(
        map_name,
        RULE_HOME_OBJECTIVE_VIOLATION,
    )


def should_check_map_imbalance(
    map_name: str | None,
) -> bool:
    """判断是否检测比分不平衡。"""

    return is_rule_enabled(
        map_name,
        RULE_MAP_IMBALANCE,
    )


def get_objective_count(
    map_name: str | None,
) -> int | None:
    """返回地图总点位数量。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return None

    return policy.get("objective_count")


def get_pressure_limit(
    map_name: str | None,
) -> int | None:
    """返回劣势方压家判定阈值。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return None

    return policy.get("pressure_limit")


def get_team1_home_objective(
    map_name: str | None,
) -> str | None:
    """返回第一阵营家点。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return None

    return policy.get("team1_home_objective")


def get_team2_home_objective(
    map_name: str | None,
) -> str | None:
    """返回第二阵营家点。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return None

    return policy.get("team2_home_objective")


def get_home_objectives(
    map_name: str | None,
) -> set[str]:
    """返回地图所有家点。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return set()

    return set(
        policy.get(
            "home_objectives",
            set(),
        )
    )


def get_disabled_rules(
    map_name: str | None,
) -> set[str]:
    """返回地图禁用的规则集合。"""

    policy = get_map_policy(map_name)

    if policy is None:
        return set()

    return set(
        policy.get(
            "disabled_rules",
            set(),
        )
    )


def get_map_names() -> dict[str, str]:
    """返回所有地图的英文名到中文名映射副本。"""

    return dict(MAP_NAMES)


# ============================================================
# 配置校验
# ============================================================


def validate_map_config() -> None:
    """校验地图配置是否完整。"""

    policy_names = set(MAP_POLICIES)
    map_names = set(MAP_NAMES)

    missing_policies = map_names - policy_names
    extra_policies = policy_names - map_names

    if missing_policies:
        raise ValueError(
            "以下地图缺少 MAP_POLICIES 配置："
            f"{sorted(missing_policies)}"
        )

    if extra_policies:
        raise ValueError(
            "MAP_POLICIES 中存在未配置名称："
            f"{sorted(extra_policies)}"
        )

    for map_name, policy in MAP_POLICIES.items():
        objective_count = policy.get(
            "objective_count"
        )

        if not isinstance(objective_count, int):
            raise TypeError(
                f"objective_count 必须是整数："
                f"{map_name}={objective_count!r}"
            )

        if objective_count < 0:
            raise ValueError(
                f"objective_count 不能小于 0："
                f"{map_name}={objective_count}"
            )

        pressure_limit = policy.get(
            "pressure_limit"
        )

        if (
            pressure_limit is not None
            and not isinstance(pressure_limit, int)
        ):
            raise TypeError(
                f"pressure_limit 必须是整数或 None："
                f"{map_name}={pressure_limit!r}"
            )

        team1_home = policy.get(
            "team1_home_objective"
        )
        team2_home = policy.get(
            "team2_home_objective"
        )

        if objective_count == 0:
            if team1_home is not None:
                raise ValueError(
                    f"无点位地图不应有第一阵营家点："
                    f"{map_name}"
                )

            if team2_home is not None:
                raise ValueError(
                    f"无点位地图不应有第二阵营家点："
                    f"{map_name}"
                )

        else:
            if team1_home != "A":
                raise ValueError(
                    f"第一阵营默认家点必须为 A："
                    f"{map_name}={team1_home!r}"
                )

            if not isinstance(team2_home, str):
                raise ValueError(
                    f"第二阵营家点配置无效："
                    f"{map_name}={team2_home!r}"
                )

        expected_home_objectives = {
            objective
            for objective in (
                team1_home,
                team2_home,
            )
            if objective is not None
        }

        actual_home_objectives = policy.get(
            "home_objectives"
        )

        if actual_home_objectives != (
            expected_home_objectives
        ):
            raise ValueError(
                f"home_objectives 与阵营家点不一致："
                f"{map_name}"
            )

        disabled_rules = policy.get(
            "disabled_rules"
        )

        if not isinstance(disabled_rules, set):
            raise TypeError(
                f"disabled_rules 必须是 set："
                f"{map_name}={disabled_rules!r}"
            )

        for rule_name in disabled_rules:
            if rule_name not in {
                RULE_HOME_OBJECTIVE_VIOLATION,
                RULE_MAP_IMBALANCE,
                RULE_POINT_IMBALANCE,
                RULE_ALL_OBJECTIVES,
            }:
                raise ValueError(
                    f"存在未知规则名称："
                    f"{map_name}={rule_name!r}"
                )


validate_map_config()
