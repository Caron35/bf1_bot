# models.py

from datetime import datetime
from enum import Enum
from dataclasses import dataclass, field
from typing import Any
import numpy as np

class GameState(str, Enum):
    # 异常状态
    GAME_NOT_RUNNING = "game_not_running"
    CRASHED = "crashed"
    ERROR_CODE_1 = "error_code_1"
    EA_DISCONNECTED = "ea_disconnected"
    SERVER_DISCONNECTED = "server_disconnected"
    DISCONNECTED = "disconnected"
    FOCUS_LOST = "focus_lost"

    # 过渡状态
    LOADING = "loading"
    JOINING = "joining"
    CONNECTING = "connecting"

    # 菜单状态
    MAIN_MENU = "main_menu"
    MULTIPLAYER_MENU = "multiplayer_menu"
    SERVER_BROWSER = "server_browser"
    FAVORITE_SERVER = "favorite_server"
    SERVER_DETAIL = "server_detail"

    # 接近观战状态
    SPECTATING_BUT_NOBODY = "spectating_but_nobody"
    SPECTATING_BUT_TABLE_TOP = "spectating_but_table_top"
    SPECTATING_BUT_1P = "spectating_but_1p"

    # 目标状态
    SPECTATING = "spectating"

    # 兜底状态
    UNKNOWN = "unknown"


@dataclass
class PlayerSnapshot:
    player_id: str | None = None
    kills: int | None = None
    deaths: int | None = None
    weapon: str | None = None
    secondary_weapon: str | None = None
    gadget_1: str | None = None
    gadget_2: str | None = None
    active_objective: str | None = None
    vehicle: str | None = None

    full_screenshot: np.ndarray | None = field(default=None, repr=False)

    api_data: dict[str, Any] | None = field(default=None)
    evidence_crop: Any = None

    metadata: dict[str, Any] = field(
        default_factory=dict
    )


@dataclass
class ServerSnapshot:
    server_id: str | None = None
    map_name: str | None = None
    player_ids: set[str] = field(
        default_factory=set
    )
    team_scores: tuple[int, int] | None = None
    owned_objectives: dict[
        str,
        set[str],
    ] = field(default_factory=dict)


@dataclass
class ViolationCandidate:
    rule_code: str
    message: str
    player_id: str | None
    confidence: float = 1.0
    metadata: dict[str, Any] = field(
        default_factory=dict
    )


@dataclass
class RuntimeStatus:
    updated_at: datetime = field(
        default_factory=datetime.now
    )

    game_state: GameState = GameState.UNKNOWN
    map_name: str | None = None
    map_name_en: str | None = None
    player_count: int = 0

    data_values: dict[str, Any] = field(
        default_factory=dict
    )

    # 玩家监测数据
    player_id: str | None = None
    player_kills: int | None = None
    player_deaths: int | None = None
    player_kd: str | None = None
    primary_weapon: str | None = None
    secondary_weapon: str | None = None
    gadget_1: str | None = None
    gadget_2: str | None = None
    vehicle: str | None = None
    active_objective: str | None = None
    api_summary: str | None = None

    # 服务器监测数据
    server_id: str | None = None
    team_scores: str | None = None
    objective_summary: str | None = None

    # 程序运行态
    run_mode: str = "NORMAL"
    signal_enabled: bool = False
    queue_size: int = 0
    queue_capacity: int = 5

    has_violation: bool = False
    violation_type: str | None = None
    violation_message: str = ""
    violation_candidates: list[dict[str, Any]] = field(
        default_factory=list
    )

    next_action: str = "等待任务"

    # 兼容旧代码。
    last_violation: str | None = None
