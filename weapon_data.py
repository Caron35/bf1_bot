# weapon_data.py

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any

# ============================================================
# 常量
# ============================================================

PRIMARY_WEAPON = "primary_weapon"
SECONDARY_WEAPON = "secondary_weapon"
GADGET_1 = "gadget_1"
GADGET_2 = "gadget_2"

LOADOUT_FIELDS = (
    PRIMARY_WEAPON,
    SECONDARY_WEAPON,
    GADGET_1,
    GADGET_2,
)

MATCH_THRESHOLD = 0.45

# ============================================================
# 兵种名称
# ============================================================

CLASS_ALIASES: dict[str, str] = {
    # 突击兵
    "突击兵": "突击兵",
    "ASSAULT": "突击兵",
    "ASSAULT CLASS": "突击兵",

    # 支援兵
    "支援兵": "支援兵",
    "SUPPORT": "支援兵",
    "SUPPORT CLASS": "支援兵",

    # 医疗兵
    "医疗兵": "医疗兵",
    "MEDIC": "医疗兵",
    "MEDIC CLASS": "医疗兵",

    # 侦察兵
    "侦察兵": "侦察兵",
    "RECON": "侦察兵",
    "SCOUT": "侦察兵",
    "RECON CLASS": "侦察兵",

    # 驾驶员
    "驾驶员": "驾驶员",
    "TANKER": "驾驶员",
    "TANKER CLASS": "驾驶员",
    "DRIVER": "驾驶员",

    # 飞行员
    "飞行员": "飞行员",
    "PILOT": "飞行员",
    "PILOT CLASS": "飞行员",

    # 精英兵
    "精英兵": "精英兵",
    "ELITE": "精英兵",
    "ELITE CLASS": "精英兵",
    "喷火兵": "喷火兵",
    "骑兵": "骑兵",
    "入侵者": "入侵者",
    "哨兵": "哨兵",
    "战壕奇兵": "战壕奇兵",
    "坦克猎手": "坦克猎手",
}

INFANTRY_CLASSES = {
    "突击兵",
    "支援兵",
    "医疗兵",
    "侦察兵",
}

VEHICLE_CLASSES = {
    "驾驶员",
    "飞行员",
}

ELITE_CLASSES = {
    "精英兵",
    "喷火兵",
    "骑兵",
    "入侵者",
    "哨兵",
    "战壕奇兵",
    "坦克猎手",
}

# ============================================================
# 武器名称
# ============================================================

PLAYER_PRIMARY_WEAPONS = [
    # Shotguns
    "Model 10-A Slug",
    "Model 10-A Hunter",
    "Model 10-A Factory",
    "M97 Trench Gun Sweeper",
    "M97 Trench Gun Backbored",
    "M97 Trench Gun Hunter",
    "Hellfighter Trench Shotgun",
    "Sawed Off Shotgun",

    # SMGs
    "MP 18 Trench",
    "MP 18 Experimental",
    "MP 18 Optical",
    "Automatico M1918 Trench",
    "Automatico M1918 Storm",
    "Automatico M1918 Factory",
    "Hellriegel 1915 Factory",
    "Hellriegel 1915 Defensive",
    "SMG 08/18 Factory",
    "SMG 08/18 Optical",
    "Maschinenpistole M1912/P.16 Storm",
    "Maschinenpistole M1912/P.16 Experimental",
    "RSC SMG Factory",
    "RSC SMG Optical",
    "Annihilator Trench",
    "Annihilator Storm",
    "Frommer Stop Auto",

    # Automatic Rifles
    "12g Automatic Backbored",
    "12g Automatic Hunter",
    "12g Automatic Extended",
    "Sjogren Inertial Factory",
    "Sjogren Inertial Slug",
    "Ribeyrolles 1918 Factory",
    "Ribeyrolles 1918 Optical",
    "M1917 Trench Carbine",
    "M1917 Patrol Carbine",
    "Fedorov Avtomat Trench",
    "Fedorov Avtomat Optical",

    # Self-Loading Rifles
    "Cei-Rigotti Trench",
    "Cei-Rigotti Optical",
    "Cei-Rigotti Factory",
    "Selbstlader M1916 Marksman",
    "Selbstlader M1916 Optical",
    "Selbstlader M1916 Factory",
    "M1907 SL Trench",
    "M1907 SL Sweeper",
    "M1907 SL Factory",
    "Mondragon Optical",
    "Mondragon Storm",
    "Mondragon Sniper",
    "Autoloading 8.35 Factory",
    "Autoloading 8.35 Marksman",
    "Autoloading 8.25 Extended",
    "Selbstlader 1906 Factory",
    "Selbstlader 1906 Sniper",
    "RSC 1917 Optical",
    "RSC 1917 Factory",
    "General Liu Rifle Factory",
    "General Liu Rifle Storm",
    "Farquhar-Hill Optical",
    "Farquhar-Hill Storm",
    "Howell Automatic Factory",
    "Howell Automatic Sniper",

    # Light Machine Guns
    "Lewis Gun Suppressive",
    "Lewis Gun Optical",
    "Lewis Gun Low Weight",
    "M1909 Benét-Mercié Storm",
    "M1909 Benét-Mercié Optical",
    "M1909 Benét-Mercié Telescopic",
    "Madsen MG Trench",
    "Madsen MG Storm",
    "Madsen MG Low Weight",
    "MG15 n.A. Suppressive",
    "MG15 n.A. Storm",
    "MG15 n.A. Low Weight",
    "BAR M1918 Trench",
    "BAR M1918 Storm",
    "BAR M1918 Telescopic",
    "Huot Automatic Low Weight",
    "Huot Automatic Optical",
    "Chauchat Low Weight",
    "Chauchat Telescopic",
    "Parabellum MG14/17 Low Weight",
    "Parabellum MG14/17 Suppressive",
    "Perino Model 1908 Low Weight",
    "Perino Model 1908 Defensive",
    "M1917 MG Low Weight",
    "M1917 MG Telescopic",
    "IMG 08/18 Low Weight",
    "IMG 08/18 Suppressive",

    # Carbines and Other Primary Weapons
    "Burton LMR Trench",
    "Burton LMR Optical",
    "C96 Carbine",
    "P08 Artillerie",
    "Pieper M1893",
    "M1911 Extended",
    "Mle1903 Extended",
    "C93 Carbine",
    "Model 1900 Factory",
    "Model 1900 Slug",

    # Bolt-Action Rifles
    "Russian 1895 Trench",
    "Russian 1895 Sniper",
    "Russian 1895 Infantry",
    "Gewehr 98 Marksman",
    "Gewehr 98 Sniper",
    "Gewehr 98 Infantry",
    "SMLE MKIII Marksman",
    "SMLE MKIII Carbine",
    "SMLE MKIII Infantry",
    "Gewehr M.95 Marksman",
    "Gewehr M.95 Carbine",
    "Gewehr M.95 Infantry",
    "M1903 Marksman",
    "M1903 Sniper",
    "M1903 Experimental",
    "Martini-Henry Infantry",
    "Martini-Henry Sniper",
    "Lawrence of Arabia's SMLE",
    "Lebel Model 1886 Sniper",
    "Lebel Model 1886 Infantry",
    "Mosin-Nagant M91 Infantry",
    "Mosin-Nagant M91 Marksman",
    "Vetterli-Vitali M1870/87 Infantry",
    "Vetterli-Vitali M1870/87 Carbine",
    "Type 38 Arisaka Infantry",
    "Type 38 Arisaka Patrol",
    "Carcano M91 Carbine",
    "Carcano M91 Patrol Carbine",
    "Ross MkIII Infantry",
    "Ross MkIII Marksman",
    "M1917 Enfield Infantry",
    "M1917 Enfield Silenced",

    'Airburst Mortar',
]

PLAYER_SECONDARY_WEAPONS = [
    "M1911",
    "P08 Pistol",
    "Mle 1903",
    "C93",
    "No. 3 Revolver",
    "Kolibri",
    "Nagant Revolver",
    "Obrez Pistol",
    "Revolver Mk VI",
    "Gasser M1870",
    "Howdah Pistol",
    "1903 Hammerless",
    "Hellfighter M1911",
    "Red Baron's P08",
    "M1911 Silencer",
    "Auto Revolver",
    "C96",
    "Taschenpistole M1914",
    "Repetierpistole M1912",
    "Bull Dog Revolver",
    "Modello 1915",
    "Mars Automatic",
    "Bodeo 1889",
    "Frommer Stop",
    "50kg Demolition",
]

PLAYER_GADGETS = [
    "Dynamite",
    "Anti-Tank Grenade",
    "Anti-Tank Mine",
    "AT Rocket Gun",
    "AA Rocket Gun",
    "Medical Syringe",
    "Medical Crate",
    "Bandage Pouch",
    "Rifle Grenade - FRG",
    "Rifle Grenade - SMK",
    "Rifle Grenade - HE",
    "Ammo Crate",
    "Ammo Pouch",
    "Mortar - AIR",
    "Mortar - HE",
    "Repair Tool",
    "Limpet Charge",
    "Crossbow Launcher - FRG",
    "Crossbow Launcher - HE",
    "Flare Gun - Spot",
    "Flare Gun - Flash",
    "K Bullets",
    "Trench Periscope",
    "Sniper Shield",
    "Sniper Decoy",
    "Tripwire Bomb - HE",
    "Tripwire Bomb - GAS",
    "Tripwire Bomb - INC",
]

# ============================================================
# 载具和飞机
# ============================================================

VEHICLE_GROUPS: dict[str, list[str]] = {
    # --------------------------------------------------------
    # 地面载具
    # --------------------------------------------------------
    "LANDSHIP": [
        "Mortar Landship",
        "Tank Hunter Landship",
        "Squad Support Landship",
    ],
    "HEAVY TANK": [
        "Heavy Assault Tank",
        "Heavy Breakthrough Tank",
        "Heavy Flamethrower Tank",
    ],
    "LIGHT TANK": [
        "Light Close Support Tank",
        "Light Flanker Tank",
        "Light Howitzer Tank",
    ],
    "ARTILLERY TRUCK": [
        "Armored Artillery Truck",
        "Armored Anti-Aircraft Truck",
        "Armored Mortar Truck",
    ],
    "ASSAULT TANK": [
        "Field Assault Tank",
        "Gas Assault Tank",
        "Standoff Assault Tank",
    ],
    "ASSAULT TRUCK": [
        "Armored Assault Truck",
        "Armored Anti-Tank Truck",
        "Armored Reconnaissance Truck",
    ],

    # --------------------------------------------------------
    # 飞机
    # --------------------------------------------------------
    "ATTACK PLANE": [
        "Ground Support Attack Plane",
        "Tank Hunter Attack Plane",
        "Airship Buster Attack Plane",
    ],
    "BOMBER": [
        "Barrage Bomber",
        "Firestorm Bomber",
        "Torpedo Bomber",
    ],
    "FIGHTER": [
        "Dogfighter",
        "Bomber Killer",
        "Trench Fighter",
    ],
    "HEAVY BOMBER": [
        "Heavy Strategic Bomber",
        "Heavy Demolition Bomber",
        "Heavy Support Bomber",
    ],
}

VEHICLE_LOADOUTS: dict[str, dict[str, dict[str, list[str]]],] = {
    "LANDSHIP": {
        "Mortar Landship": {
            "primary_weapon": ['LMG'],
            "secondary_weapon": ['HE Mortar'],
            "gadget_1": ['Track Repair'],
            "gadget_2": ['Drop supplies'],
        },
        "Tank Hunter Landship": {
            "primary_weapon": ['Tankgewehr'],
            "secondary_weapon": [],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Gas Emitter'],
        },
        "Squad Support Landship": {
            "primary_weapon": ['HE Auto-Cannon'],
            "secondary_weapon": ['Rear-Firing LMG'],
            "gadget_1": ['Track Repair'],
            "gadget_2": ['Drop Supplies'],
        },
    },
    "HEAVY TANK": {
        "Heavy Assault Tank": {
            "primary_weapon": ['57mm Case Cannon'],
            "secondary_weapon": ['57mm HE Cannon'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Smoke Screen'],
        },
        "Heavy Breakthrough Tank": {
            "primary_weapon": ['57mm Case Cannon'],
            "secondary_weapon": ['57mm AT Cannon'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Drop Supplies'],
        },
        "Heavy Flamethrower Tank": {
            "primary_weapon": ['Flamethrower'],
            "secondary_weapon": ['57mm HE Cannon'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Gas Emitter'],
        },
    },
    "LIGHT TANK": {
        "Light Close Support Tank": {
            "primary_weapon": ['Coaxial LMG'],
            "secondary_weapon": ['37mm HE Cannon'],
            "gadget_1": ['Track Repair'],
            "gadget_2": ['Drop Supplies'],
        },
        "Light Flanker Tank": {
            "primary_weapon": ['Case Auto-Cannon'],
            "secondary_weapon": ['HE Auto-Cannon'],
            "gadget_1": ['Track Repair'],
            "gadget_2": ['Anti-Tank Mine'],
        },
        "Light Howitzer Tank": {
            "primary_weapon": ['75mm HE Howitzer'],
            "secondary_weapon": ['HMG'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Smoke Screen'],
        },
    },
    "ARTILLERY TRUCK": {
        "Armored Artillery Truck": {
            "primary_weapon": ['LMG'],
            "secondary_weapon": ['Anti-Tank Cannon'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Anti-Tank Mine'],
        },
        "Armored Anti-Aircraft Truck": {
            "primary_weapon": ['LMG'],
            "secondary_weapon": ['Anti-Aircraft Gun'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": ['Smoke Screen'],
        },
        "Armored Mortar Truck": {
            "primary_weapon": ['HMG'],
            "secondary_weapon": ['Airburst Mortar'],
            "gadget_1": ['Smoke Mortar'],
            "gadget_2": ['Gas Mortar'],
        },
    },
    "ASSAULT TANK": {
        "Field Assault Tank": {
            "primary_weapon": ['75MM HE Low Velocity'],
            "secondary_weapon": ['75mm Case Cannon'],
            "gadget_1": ['Pigeon Carrier Artillery'],
            "gadget_2": ['Emergency Repair'],
        },
        "Gas Assault Tank": {
            "primary_weapon": ['75MM Airburst Cannon'],
            "secondary_weapon": ['75MM Gas Cannon'],
            "gadget_1": ['Gas Emitter'],
            "gadget_2": ['Emergency Repair'],
        },
        "Standoff Assault Tank": {
            "primary_weapon": ['75MM HE High Velocity'],
            "secondary_weapon": ['HMG'],
            "gadget_1": ['spotting Searchlight'],
            "gadget_2": ['Smoke Screen'],
        },
    },
    "ASSAULT TRUCK": {
        "Armored Assault Truck": {
            "primary_weapon": ['HMG'],
            "secondary_weapon": ['76MM HE'],
            "gadget_1": ['Smoke Grenade'],
            "gadget_2": ['Drop Supplies'],
        },
        "Armored Anti-Tank Truck": {
            "primary_weapon": ['HMG'],
            "secondary_weapon": ['76MM AP'],
            "gadget_1": ['Anti-Tank Grenade'],
            "gadget_2": ['Emergency Repair'],
        },
        "Armored Reconnaissance Truck": {
            "primary_weapon": ['HMG'],
            "secondary_weapon": ['76MM Shrapnel'],
            "gadget_1": ['Spotting Flare'],
            "gadget_2": ['Anti-Tank Mine'],
        },
    },
    "ATTACK PLANE": {
        "Ground Support Attack Plane": {
            "primary_weapon": ['HE Auto-Cannon'],
            "secondary_weapon": ['10kg HE Bombs'],
            "gadget_1": ['Spotting Flare'],
            "gadget_2": [],
        },
        "Tank Hunter Attack Plane": {
            "primary_weapon": ['37mm Nose Cannon'],
            "secondary_weapon": ['50kg Bomb'],
            "gadget_1": ['Wing Emergency Repair'],
            "gadget_2": [],
        },
        "Airship Buster Attack Plane": {
            "primary_weapon": ['TuF HMG'],
            "secondary_weapon": ['8x Explosive Rockets'],
            "gadget_1": ['Speed Boost'],
            "gadget_2": [],
        },
    },
    "BOMBER": {
        "Barrage Bomber": {
            "primary_weapon": ['2x 250kg Demolition Bombs'],
            "secondary_weapon": ['4x 50kg HE Bombs'],
            "gadget_1": ['Spotting Camera'],
            "gadget_2": [],
        },
        "Firestorm Bomber": {
            "primary_weapon": ['9x Incendiary Bombs'],
            "secondary_weapon": ['10kg Fragmentation Bombs'],
            "gadget_1": ['Wing Emergency Repair'],
            "gadget_2": [],
        },
        "Torpedo Bomber": {
            "primary_weapon": ['Torpedo'],
            "secondary_weapon": ['2x 115kg Demolition Bombs'],
            "gadget_1": ['Wing Emergency Repair'],
            "gadget_2": [],
        },
    },
    "FIGHTER": {
        "Dogfighter": {
            "primary_weapon": ['Twin HMGs'],
            "secondary_weapon": ['Incendiary Ammo'],
            "gadget_1": ['Speed Boost'],
            "gadget_2": [],
        },
        "Bomber Killer": {
            "primary_weapon": ['Twin TuF HMGs'],
            "secondary_weapon": ['6x Explosive Rockets'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": [],
        },
        "Trench Fighter": {
            "primary_weapon": ['Twin HMGs'],
            "secondary_weapon": ['Explosive Darts'],
            "gadget_1": ['Spotting Flare'],
            "gadget_2": [],
        },
    },
    "HEAVY BOMBER": {
        "Heavy Strategic Bomber": {
            "primary_weapon": ['5x HE Cluster Bombs'],
            "secondary_weapon": ['HE Auto-Cannon'],
            "gadget_1": ['Spotting Camera'],
            "gadget_2": [],
        },
        "Heavy Demolition Bomber": {
            "primary_weapon": ['5x 50kg HE Bombs'],
            "secondary_weapon": ['2x 250kg Demolition Bombs'],
            "gadget_1": ['Emergency Repair'],
            "gadget_2": [],
        },
        "Heavy Support Bomber": {
            "primary_weapon": ['5x Incendiary Cluster Bombs'],
            "secondary_weapon": ['Gas Bomb'],
            "gadget_1": ['Ammo Crate'],
            "gadget_2": [],
        },
    },
}

# ============================================================
# 载具中英文映射（用于星数检测 API 对应）
# ============================================================
VEHICLE_CATEGORY_TRANSLATIONS = {
    "LANDSHIP": "巡航坦克",
    "HEAVY TANK": "重型坦克",
    "LIGHT TANK": "轻型坦克",
    "ARTILLERY TRUCK": "火炮装甲车",
    "ASSAULT TANK": "攻击坦克",     # 对应游戏内的圣沙蒙(St. Chamond)
    "ASSAULT TRUCK": "突击装甲车",   # 对应游戏内的普提洛夫(Putilov-Garford)
    "ATTACK PLANE": "攻击机",
    "BOMBER": "轰炸机",
    "FIGHTER": "战斗机",
    "HEAVY BOMBER": "重型轰炸机",
}



# ============================================================
# 名称清理和字典建立
# ============================================================

def _clean_text(value: Any) -> str:
    """清理 OCR 文本，用于极简字符串匹配。"""
    if value is None:
        return ""
    value = unicodedata.normalize("NFKC", str(value))
    value = value.strip().upper()
    value = value.replace("’", "'").replace("–", "-").replace("—", "-").replace("×", "X")
    # 彻底忽略空格、符号，使连续子串匹配能跨越空格
    return re.sub(r"[\s_\-'`\"/]+", "", value)


def _make_alias_index(names: list[str]) -> dict[str, str]:
    return {_clean_text(name): name for name in names if _clean_text(name)}


_PRIMARY_INDEX = _make_alias_index(PLAYER_PRIMARY_WEAPONS)
_SECONDARY_INDEX = _make_alias_index(PLAYER_SECONDARY_WEAPONS)
_GADGET_INDEX = _make_alias_index(PLAYER_GADGETS)

SKIP_REASON_ELITE = "elite"
SKIP_REASON_UNKNOWN_LOADOUT = "unknown_loadout"
SKIP_REASON_FIXED_WEAPON = "fixed_weapon_or_external_vehicle"


# ============================================================
# 【核心增强】：反离散匹配算法与拦截器
# ============================================================

def _calculate_anti_scatter_score(s1: str, s2: str) -> float:
    """
    反离散组合（Anti-Scatter）模糊匹配评分。
    通过结合 difflib 基础相似度、连续性惩罚 以及 Bigram 重合度，
    有效避免因“乱序共享多个字母”产生虚高分数。
    """
    matcher = difflib.SequenceMatcher(None, s1, s2)
    base_score = matcher.ratio()

    # 1. 获取最长的一段连续匹配
    match_block = matcher.find_longest_match(0, len(s1), 0, len(s2))
    max_contiguous = match_block.size

    # 2. 连续性惩罚：如果字符串较长，但连续匹配的字母很少，说明这是纯拼凑
    if len(s1) >= 5 and max_contiguous <= 2:
        base_score *= 0.5  # 砍掉一半分数

    # 3. Bigram (二元语法) 重合度计算
    # 比如 "FLARE" -> ["FL", "LA", "AR", "RE"]
    if len(s1) >= 2 and len(s2) >= 2:
        bg1 = [s1[i:i + 2] for i in range(len(s1) - 1)]
        bg2 = [s2[i:i + 2] for i in range(len(s2) - 1)]

        matches = 0
        bg2_copy = list(bg2)
        for b in bg1:
            if b in bg2_copy:
                matches += 1
                bg2_copy.remove(b)

        bigram_score = (2.0 * matches) / (len(bg1) + len(bg2))

        # 综合评分：Bigram 占 60% (强调连续关联性)，基础库占 40%
        return (bigram_score * 0.6) + (base_score * 0.4)

    return base_score


def _intercept_gadget(raw_text: str | None) -> str | None:
    """配备专属：疑罪从无防错拦截器"""
    if not raw_text:
        return None

    text_lower = raw_text.lower()
    clean_str = re.sub(r'[^a-z]', '', text_lower)

    # 信号弹系列
    if "flare" in clean_str or "flar" in clean_str:
        if "flash" in clean_str or "ash" in clean_str: return "Flare Gun - Flash"
        return "Flare Gun - Spot"

    # 绊线炸弹
    if "tripwire" in clean_str or "trip" in clean_str:
        if "gas" in clean_str: return "Tripwire Bomb - GAS"
        if "inc" in clean_str: return "Tripwire Bomb - INC"
        return "Tripwire Bomb - HE"

    # 迫击炮
    if "mortar" in clean_str or "ortar" in clean_str:
        if "air" in clean_str: return "Mortar - AIR"
        return "Mortar - HE"

    # 步枪榴弹
    if "riflegrenade" in clean_str or ("rifle" in clean_str and "grenade" in clean_str):
        if "smk" in clean_str: return "Rifle Grenade - SMK"
        if "he" in clean_str: return "Rifle Grenade - HE"
        return "Rifle Grenade - FRG"

    # 弩
    if "crossbow" in clean_str or "cross" in clean_str:
        if "he" in clean_str: return "Crossbow Launcher - HE"
        return "Crossbow Launcher - FRG"

    return None


def _do_match_single(clean_value: str, index: dict[str, str]) -> str | None:
    """主匹配流程：精确 -> 连续子串 -> 反离散模糊计算"""
    if not clean_value:
        return None

    # 1. 精确
    if clean_value in index:
        return index[clean_value]

    # 2. 连续子串 (容错：完整截断，例如 "250KGDEMOLITION" 匹配 "2X250KGDEMOLITIONBOMBS")
    substring_matches = []
    for clean_name, standard_name in index.items():
        if len(clean_value) >= 4 and clean_value in clean_name:
            substring_matches.append((len(clean_name), standard_name))
        elif len(clean_name) >= 4 and clean_name in clean_value:
            substring_matches.append((len(clean_name), standard_name))

    if substring_matches:
        substring_matches.sort(key=lambda x: -x[0])
        return substring_matches[0][1]

    # 3. 反离散模糊匹配 (已替换掉原有的滑动窗口算法)
    if len(clean_value) < 4:
        return None

    best_name, best_score = None, 0.0
    for clean_name, standard_name in index.items():
        score = _calculate_anti_scatter_score(clean_value, clean_name)
        if score > best_score:
            best_score = score
            best_name = standard_name

    # 取决于字符串长度动态设置及格线
    required_score = 0.60 if len(clean_value) <= 7 else 0.52
    if best_score >= required_score:
        return best_name

    return None


def _match_name_with_status(value: str | None, index: dict[str, str]) -> tuple[str | None, bool, bool]:
    """返回 (标准名, 是否有OCR文本, 是否匹配成功)"""

    # 针对配备(Gadget)执行安全拦截
    if index is _GADGET_INDEX:
        intercepted_name = _intercept_gadget(value)
        if intercepted_name:
            return intercepted_name, True, True

    clean_value = _clean_text(value)
    if not clean_value:
        return None, False, True

    if not index:
        return None, True, False

    matched_name = _do_match_single(clean_value, index)
    if matched_name:
        return matched_name, True, True
    return None, True, False


# ============================================================
# 外层调用接口
# ============================================================

def match_primary_weapon(ocr_result: str | None) -> str | None:
    return _match_name_with_status(ocr_result, _PRIMARY_INDEX)[0]


def match_secondary_weapon(ocr_result: str | None) -> str | None:
    return _match_name_with_status(ocr_result, _SECONDARY_INDEX)[0]


def match_gadget(ocr_result: str | None) -> str | None:
    return _match_name_with_status(ocr_result, _GADGET_INDEX)[0]


def normalize_class(class_name: str | None) -> str | None:
    if not class_name: return None
    clean_val = _clean_text(class_name)
    for alias, std in CLASS_ALIASES.items():
        if _clean_text(alias) == clean_val:
            return std
    return _do_match_single(clean_val, {_clean_text(k): v for k, v in CLASS_ALIASES.items()})


# ============================================================
# 反向推演载具逻辑
# ============================================================

def _infer_vehicle_by_loadout(class_name: str, ocr_dict: dict[str, str | None]) -> dict[str, Any] | None:
    if class_name == "驾驶员":
        allowed_types = ["LANDSHIP", "HEAVY TANK", "LIGHT TANK", "ARTILLERY TRUCK", "ASSAULT TANK", "ASSAULT TRUCK"]
    elif class_name == "飞行员":
        allowed_types = ["ATTACK PLANE", "BOMBER", "FIGHTER", "HEAVY BOMBER"]
    else:
        return None

    best_vehicle_type = None
    best_vehicle_name = None
    best_matched_loadout = {}
    best_match_count = -1

    for v_type in allowed_types:
        for v_name, loadout_def in VEHICLE_LOADOUTS[v_type].items():
            conflict = False
            match_count = 0
            current_matched = {}

            for field in LOADOUT_FIELDS:
                ocr_val = ocr_dict.get(field)
                clean_ocr = _clean_text(ocr_val)
                field_index = _make_alias_index(loadout_def.get(field, []))

                if not clean_ocr:
                    current_matched[field] = None
                    continue

                if not field_index:
                    conflict = True
                    break

                matched_name = _do_match_single(clean_ocr, field_index)
                if matched_name:
                    current_matched[field] = matched_name
                    match_count += 1
                else:
                    conflict = True
                    break

            if not conflict and match_count > 0:
                if match_count > best_match_count:
                    best_match_count = match_count
                    best_vehicle_type = v_type
                    best_vehicle_name = v_name
                    best_matched_loadout = current_matched

    if best_vehicle_name and best_match_count > 0:
        return {
            "vehicle_type": best_vehicle_type,
            "vehicle_name": best_vehicle_name,
            "loadout": best_matched_loadout,
            "configured_fields": {
                f: bool(VEHICLE_LOADOUTS[best_vehicle_type][best_vehicle_name].get(f, []))
                for f in LOADOUT_FIELDS
            }
        }
    return None


def recognize_loadout(
        class_name: str,
        primary_weapon_ocr: str | None = None,
        secondary_weapon_ocr: str | None = None,
        gadget_1_ocr: str | None = None,
        gadget_2_ocr: str | None = None,
) -> dict[str, Any]:
    normalized_class = normalize_class(class_name)
    if normalized_class is None:
        raise ValueError(f"无法识别兵种名称：{class_name!r}")

    if normalized_class in ELITE_CLASSES:
        return {
            "class_name": normalized_class, "is_elite": True, "is_infantry": False, "is_in_vehicle": False,
            "vehicle_name": None, "vehicle_type": None, "primary_weapon": None, "secondary_weapon": None,
            "gadget_1": None, "gadget_2": None, "ignored": True, "skip_check": True,
            "skip_reason": SKIP_REASON_ELITE, "unknown_fields": [],
        }

    ocr_dict = {
        PRIMARY_WEAPON: primary_weapon_ocr, SECONDARY_WEAPON: secondary_weapon_ocr,
        GADGET_1: gadget_1_ocr, GADGET_2: gadget_2_ocr
    }

    if normalized_class in INFANTRY_CLASSES:
        unknown_fields = []
        matched_dict = {}
        for field, index in [
            (PRIMARY_WEAPON, _PRIMARY_INDEX), (SECONDARY_WEAPON, _SECONDARY_INDEX),
            (GADGET_1, _GADGET_INDEX), (GADGET_2, _GADGET_INDEX)
        ]:
            matched, has_text, ok = _match_name_with_status(ocr_dict[field], index)
            matched_dict[field] = matched
            if has_text and not ok:
                unknown_fields.append(field)

        should_skip = bool(unknown_fields)
        return {
            "class_name": normalized_class, "is_elite": False, "is_infantry": True, "is_in_vehicle": False,
            "vehicle_name": None, "vehicle_type": None,
            "primary_weapon": matched_dict[PRIMARY_WEAPON], "secondary_weapon": matched_dict[SECONDARY_WEAPON],
            "gadget_1": matched_dict[GADGET_1], "gadget_2": matched_dict[GADGET_2],
            "ignored": False, "skip_check": should_skip,
            "skip_reason": SKIP_REASON_UNKNOWN_LOADOUT if should_skip else None,
            "unknown_fields": unknown_fields,
        }

    if normalized_class in VEHICLE_CLASSES:
        infer_result = _infer_vehicle_by_loadout(normalized_class, ocr_dict)

        if infer_result:
            return {
                "class_name": normalized_class, "is_elite": False, "is_infantry": False, "is_in_vehicle": True,
                "vehicle_name": infer_result["vehicle_name"], "vehicle_type": infer_result["vehicle_type"],
                "primary_weapon": infer_result["loadout"].get(PRIMARY_WEAPON),
                "secondary_weapon": infer_result["loadout"].get(SECONDARY_WEAPON),
                "gadget_1": infer_result["loadout"].get(GADGET_1),
                "gadget_2": infer_result["loadout"].get(GADGET_2),
                "configured_fields": infer_result["configured_fields"],
                "ignored": False, "skip_check": False, "skip_reason": None, "unknown_fields": []
            }
        else:
            return {
                "class_name": normalized_class, "is_elite": False, "is_infantry": False, "is_in_vehicle": True,
                "vehicle_name": None, "vehicle_type": None,
                "primary_weapon": None, "secondary_weapon": None, "gadget_1": None, "gadget_2": None,
                "ignored": False, "skip_check": True,
                "skip_reason": SKIP_REASON_FIXED_WEAPON, "unknown_fields": []
            }

    raise ValueError(f"不支持的兵种：{normalized_class}")


def validate_vehicle_config() -> None:
    expected_types = set(VEHICLE_GROUPS)
    actual_types = set(VEHICLE_LOADOUTS)
    if expected_types - actual_types: raise ValueError("载具配置缺少类别")
    if actual_types - expected_types: raise ValueError("载具配置存在未登记类别")
    for vehicle_type, expected_names in VEHICLE_GROUPS.items():
        expected_names_set = set(expected_names)
        actual_names_set = set(VEHICLE_LOADOUTS[vehicle_type])
        if expected_names_set - actual_names_set: raise ValueError(f"{vehicle_type} 缺少载具名称")
        if actual_names_set - expected_names_set: raise ValueError(f"{vehicle_type} 存在未登记载具")


validate_vehicle_config()
