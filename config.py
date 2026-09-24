# config.py

from enum import IntEnum
from pathlib import Path


TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


class RunMode(IntEnum):
    """程序运行模式。"""
    NORMAL = 0
    SINGLE_IMAGE = 1
    FOLDER = 2
    COLLECT_MAP_DATA = 3  # <--- 新增：地图数据收集模式

# ============================================================
# 高频修改配置
# ============================================================
# 只需要修改这里的数字即可切换运行模式：
# 0 = 正常运行模式
# 1 = 单图测试模式
# 2 = 文件夹图片测试模式
# 3 = 地图数据收集模式 (1P视角持续截图保存)
RUN_MODE: int = 0
# ============================================================

# ============================================================
# 地图数据收集模式配置 (Mode 3 专用)
# ============================================================
MAP_DATA_DIR = Path(r"D:\Python\bf1_bot\sample\map_data")
MAP_DATA_MAX_IMAGES = 1000

# ============================================================
# 测试与调试模式配置
# ============================================================
# 测试模式下，是否跳过游戏画面状态的识别（直接假定为可检测状态）。
DEBUG_SKIP_STATE_CHECK = True

if RUN_MODE not in {
    RunMode.NORMAL,
    RunMode.SINGLE_IMAGE,
    RunMode.FOLDER,
    RunMode.COLLECT_MAP_DATA,
}:
    raise ValueError(
        f"RUN_MODE 配置无效：{RUN_MODE!r}，只能使用 0、1、2 或 3"
    )


# SINGLE_IMAGE 时填写单张图片；
# FOLDER 时填写包含图片的目录。
DEBUG_TARGET_PATH = Path(
    r"D:\Python\bf1_bot\sample\weapon\full.jpg"
)


SIGNAL_FILE = Path(
    r"D:\Python\bf1_bot\runtime\bf1_detection.enabled"
)


EVIDENCE_OUTPUT_DIR = Path(
    r"D:\Python\bf1_bot\output"
)


LOG_DIR = Path("logs")
DEBUG_OUTPUT_DIR = Path("debug_output")


GAME_EXECUTABLE = Path(
    r"C:\Program Files\EA Games\Battlefield 1\bf1.exe"
)
GAME_PROCESS_NAME = "bf1.exe"


SCAN_INTERVAL_SECONDS = 0.2
STATE_RECHECK_SECONDS = 10.0
ENABLE_OVERLAY = True


# ============================================================
# 识别配置
# ============================================================

ASSETS_DIR = Path("assets")
OBJECTIVE_TEMPLATE_DIR = ASSETS_DIR / "objective_letters"

ENABLE_OCR_DEBUG_WINDOW = True
OCR_DEBUG_WHITELIST = ""


# ============================================================
# 状态机配置
# ============================================================

GAME_STATE_MATCH_THRESHOLD = 0.82
GAME_WINDOW_TITLE = "Battlefield™ 1"
SPECTATOR_MAX_WAIT_SECONDS = 300.0
SPECTATOR_POLL_SECONDS = 1.0
SPECTATOR_MAX_RECOVERIES = 20
GAME_TERMINATE_WAIT_SECONDS = 3.0
GAME_LAUNCH_WAIT_SECONDS = 10.0
KILL_EA_ON_ERROR = False

EA_PROCESS_NAMES = [
    "EADesktop.exe",
    "EALauncher.exe",
    "Origin.exe",
]

RECOVER_SPECTATOR_KEYS = (
    "esc",
)

NEXT_PLAYER_KEY = "e"

GAME_LAUNCH_COOLDOWN_SECONDS = 180.0
UNKNOWN_SCREENSHOT_COOLDOWN_SECONDS = 60.0


# JOINING 状态中的地图名称区域。
JOINING_MAP_NAME_REGION: tuple[int, int, int, int] = (
    36,
    40,
    422,
    63,
)

JOINING_SCREEN_GRID_ROWS: int = 3
JOINING_SCREEN_GRID_COLUMNS: int = 3
JOINING_SCREEN_COMPARE_INTERVAL_SECONDS: float = 0.5
JOINING_SCREEN_SIMILARITY_THRESHOLD: float = 0.97

# ============================================================
# 违规检测配置 (Violation Rules)
# ============================================================

# ----------------------------
# 1. 玩家个人违规
# ----------------------------
MAX_KILLS = 0           # 最大击杀数限制
KD_LIMIT = 4.0           # 最大 KD 限制
KD_MIN_KILLS = 40        # 击杀数达到多少后，才开始检测 KD 限制

VEHICLES_STAR_LIMIT=50
SINGLE_PLAYER_VEHICLES_SCORE_LIMIT=125
# ----------------------------
# 2. 偷家检测 (Home Objective Violation)
# ----------------------------
ENABLE_HOME_OBJECTIVE_VIOLATION = True

# 开局偷家阈值：当双方比分劣势方不超过该值时，认定为开局阶段。
# 在开局阶段进入敌方家点算作偷家。
STEAL_BASE_START_SCORE_LIMIT = 100

# 优势偷家阈值：当双方分差达到或超过该值时，领先方禁止进入劣势方家点。
STEAL_BASE_ADVANTAGE_SCORE_GAP = 100

# ----------------------------
# 3. 服务器不平衡检测 (Server Imbalance)
# ----------------------------
# 优势方分数不满该值时，以下三种服务器不平衡检测才生效。
SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE = 700

# ① 比分不平衡：双方分差达到或超过该值
SCORE_GAP_THRESHOLD = 200

# ② 占点不平衡：双方分差超过该值，且优势方点数达到 (总点数 - pressure_limit)
POINT_IMBALANCE_SCORE_GAP_THRESHOLD = 100
# 占点不平衡必须持续的时间（秒）: 1分半 = 90秒
SUSTAINED_IMBALANCE_SECONDS = 30.0

# ----------------------------
# 4. 武器与兵种组合违规 (Weapon Loadout Violation)
# ----------------------------
# 采用不区分大小写的包含匹配。例如 OCR 识别到 "重型机枪 M1917"，只要配置了 "机枪" 就能命中。
# 禁用的武器与载具配置
WEAPON_VIOLATION_RULES = (
    {
        "code": "banned_vehicle",
        "name": "禁用载具",
        # weapon_data.py 已经能直接推导出载具名称，直接封禁载具名即可
        "banned_vehicles": (
            "Heavy Strategic Bomber",   # 战略重型轰炸机
            "Heavy Demolition Bomber",  # 爆破重型轰炸机
            "Heavy Support Bomber",     # 支援重型轰炸机
            "Armored Mortar Truck",     # 迫击炮车
        ),
    },
    {
        "code": "scout_flash_flare",
        "name": "闪光信号弹",
        "required_classes": ("侦察兵",), # weapon_data.py 统一输出的中文兵种标准名
        "banned_gadgets": (
            "Flare Gun - Flash",        # 闪光信号弹的英文标准名
        ),
    },
    {
        "code": "support_airburst_mortar",
        "name": "空爆迫击炮",
        "required_classes": ("支援兵",),
        "banned_gadgets": (
            "Mortar - AIR",             # 空爆迫击炮的英文标准名
        ),
        # 补充：如果玩家正在使用迫击炮，主武器会变成迫击炮，为了保险起见把主副武器也查一下
        "banned_weapons": (
            "Airburst Mortar",
        ),
    }
)



# 玩家武器与配备
PRIMARY_WEAPON = (1234, 842, 1370, 856)
SECONDARY_WEAPON = (1376, 842, 1515, 856)
EQUIPMENT_ONE = (1518, 740, 1660, 767)
EQUIPMENT_TWO = (1518, 770, 1660, 797)

# 玩家昵称与战队
PLAYER_NAME = (1303, 674, 1694, 704)

# 阵营颜色检测点
TEAM_COLOR_CHECK_COORD = (1650, 700)

# 兵种图标
CLASS_ICON_BOX = (1811, 676, 1836, 701)

# ==========================================
# 地图与比分检测区域
# ==========================================

# JOINING 界面地图名称 (新增)
MAP_NAME_BOX_JOINING = (34, 38, 400, 70)

# 比分检测
SCORE_DIGIT_BOXES_TEAM1 = [(850 , 147, 865 , 168), (865 , 147, 880 , 168), (880 , 147, 895 , 168)]  # 百、十、个
SCORE_DIGIT_BOXES_TEAM2 = [(1045, 147, 1060, 168), (1060, 147, 1075, 168), (1075, 147, 1090, 168)] # 百、十、个

# 占点字母检测定位点
OBJECTIVE_COLOR_CHECK_POINTS = [
    (970, 228),  # 原有的检测点 (中心点附近)
    (999, 257),  # 新增检测点 2 (左上角附近)
    (969, 286),  # 新增检测点 3 (右上角附近)
    (941, 257)   # 新增检测点 4 (下方附近)
]
# 占点字母检测
ACTIVE_OBJECTIVE_BOX = (955, 240, 983, 273)

# 旗帜占领状态区域
FLAG_STATUS_REGION = (838, 173, 1105, 209)



# ==========================================
# KD 检测区域 (优化拆分)
# ==========================================

# 原始 KD 总区域 (备用)
# KD_BOX = (1230, 708, 1636, 736)

# 【新增】击杀区域：只包含红色的击杀数字 (坐标需根据实际游戏画面微调)
KD_KILL_BOX = (1286, 713, 1321, 730)
KILL_DIGIT_BOXES = [(1287, 714, 1298, 729), (1298, 714, 1309, 729), (1309, 714, 1320, 729)]
# 【新增】死亡区域：只包含白色的死亡数字 (坐标需根据实际游戏画面微调)
DEATH_DEATH_BOXES =[(1516, 714, 1527, 729), (1527, 714, 1538, 729), (1538, 714, 1549, 729)]





# OCR 结果与白名单候选的最低模糊匹配分数，范围 0~1。
# 初始建议 0.68；若 OCR 错字较多可以降低到 0.60~0.65。
EQUIPMENT_FUZZY_MATCH_THRESHOLD = 0.68

# 装备区域有效性检测参数。
# 当区域灰度标准差低于该值，且没有足够浅色文字像素时，认为区域过于一致。
EQUIPMENT_REGION_MIN_GRAY_STD = 12.0

# “浅色文字”像素的最低灰度值。
EQUIPMENT_REGION_LIGHT_PIXEL_THRESHOLD = 170

# 浅色文字像素至少占区域的比例；太少通常代表没有显示装备文字。
EQUIPMENT_REGION_MIN_LIGHT_RATIO = 0.003

# 黑色/深色背景像素的最高灰度值。
EQUIPMENT_REGION_DARK_PIXEL_THRESHOLD = 110

# 深色背景至少占区域的比例。
EQUIPMENT_REGION_MIN_DARK_RATIO = 0.15

# 用灰度第 90 百分位减第 10 百分位衡量对比度。
EQUIPMENT_REGION_MIN_CONTRAST = 35.0


# 1. 玩家数据证据 (超杀,超kd)
EVIDENCE_CROP_PLAYER = (1229, 671, 1636, 739)

# 2. 玩家武器证据 (违规武器)
EVIDENCE_CROP_WEAPON = (411, 223, 1664, 946)

# 2. 全局局势证据 (压家,分差过大)
EVIDENCE_CROP_GLOBAL = (684, 133, 1236, 215)

# 3. 偷家检测证据 (优势偷家,开局偷家)
EVIDENCE_CROP_STEALING = (684, 92, 1236, 380)

# 游戏内按 ESC 呼出菜单时的地图名称所在区域
INGAME_MAP_NAME_REGION = (1560, 30+16, 1880, 53+16)

EVIDENCE_CROP_MAPPINGS = {
    # --- 击杀/KD 违规 ---
    # 例如：你想截取包含整个右上角击杀/死亡面板的大区域
    "max_kill": EVIDENCE_CROP_PLAYER,
    "kd_limit": EVIDENCE_CROP_PLAYER,

    # --- 武器/载具/兵种 违规 ---
    # 例如：你想截取右下角包含主副武器和配备的大区域
    "banned_vehicle": EVIDENCE_CROP_WEAPON,
    "banned_weapon": EVIDENCE_CROP_WEAPON,
    # 针对某个特定兵种规则（假定 rule_code 叫这个）
    "scout_gadget_violation": EVIDENCE_CROP_WEAPON,

    # --- 偷家 违规 ---
    # 例如：截取正上方包含比分和占点旗帜的横条区域
    "home_objective_violation": EVIDENCE_CROP_STEALING ,

    # --- 服务器不平衡 违规 ---
    # 例如：截取正上方包含比分和占点旗帜的横条区域
    "map_imbalance": EVIDENCE_CROP_GLOBAL,
    "all_objectives": EVIDENCE_CROP_GLOBAL,
    "point_imbalance": EVIDENCE_CROP_GLOBAL,

    # --- 默认兜底区域 ---
    # 如果检测到一个违规没在上面定义，默认截取哪个区域？
    # 例如截取左下角的玩家名区域，或者 (0, 0, 1920, 1080) 截取全屏
    "default": EVIDENCE_CROP_WEAPON
}

# ============================================================
# 服务器 API 玩家池配置 (专属 seele#2 服务器)
# ============================================================

# Gametools 兜底用的服务器名字
SERVER_API_NAME = "seele#2"

# 优先使用的 Qeqe 玩家列表地址
SERVER_QEQE_URL = "https://www.qeqe.uk/bf1/servers/10970733230670/players"