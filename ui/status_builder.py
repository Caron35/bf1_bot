"""RuntimeStatus 构建逻辑（application 与 UI 预览共用）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from models import (
    GameState,
    PlayerSnapshot,
    RuntimeStatus,
    ServerSnapshot,
    ViolationCandidate,
)


def format_api_summary(api_data: dict[str, Any]) -> str:
    if not api_data:
        return "无"

    preferred_keys = (
        "name",
        "playerName",
        "displayName",
        "rank",
        "score",
        "team",
    )
    parts: list[str] = []
    for key in preferred_keys:
        value = api_data.get(key)
        if value is not None:
            parts.append(f"{key}={value}")

    if parts:
        return " | ".join(parts)

    preview = ", ".join(
        f"{key}={value}"
        for key, value in list(api_data.items())[:4]
    )
    return preview or "有 API 数据"


def format_objective_summary(
    server: ServerSnapshot,
) -> str | None:
    owned = getattr(server, "owned_objectives", None)
    if not owned:
        return None

    parts: list[str] = []
    for team, objectives in owned.items():
        if objectives:
            joined = "、".join(sorted(objectives))
            parts.append(f"{team}: {joined}")

    return " | ".join(parts) if parts else None


def apply_collected_data(
    status: RuntimeStatus,
    player: PlayerSnapshot,
    server: ServerSnapshot,
) -> None:
    """与 Application._update_collected_data_unsafe 保持一致。"""

    status.map_name = server.map_name
    player_ids = getattr(server, "player_ids", [])
    status.player_count = len(player_ids)

    status.player_id = player.player_id
    status.player_kills = player.kills
    status.player_deaths = player.deaths
    status.primary_weapon = player.weapon
    status.secondary_weapon = player.secondary_weapon
    status.gadget_1 = player.gadget_1
    status.gadget_2 = player.gadget_2
    status.vehicle = player.vehicle
    status.active_objective = player.active_objective
    status.server_id = server.server_id
    status.api_summary = (
        format_api_summary(player.api_data)
        if player.api_data
        else None
    )
    status.objective_summary = format_objective_summary(server)

    if server.team_scores:
        left, right = server.team_scores
        status.team_scores = f"{left} : {right}"

    if player.kills is not None and player.deaths is not None:
        if player.deaths > 0:
            kd_value = player.kills / player.deaths
            status.player_kd = f"{kd_value:.2f}"
        else:
            status.player_kd = str(float(player.kills))
    else:
        status.player_kd = None

    status.data_values = {
        "玩家ID": player.player_id,
        "击杀": player.kills,
        "死亡": player.deaths,
        "KD": status.player_kd,
        "主武器": player.weapon or "未知",
        "副武器": player.secondary_weapon,
        "配备1": player.gadget_1,
        "配备2": player.gadget_2,
        "载具": player.vehicle or "无",
        "争夺据点": player.active_objective or "无",
        "地图(英)": status.map_name_en,
        "比分": status.team_scores,
        "据点": status.objective_summary,
        "API": status.api_summary,
    }
    status.data_values = {
        key: value
        for key, value in status.data_values.items()
        if value is not None
    }


def apply_violation_status(
    status: RuntimeStatus,
    candidates: list[ViolationCandidate],
) -> None:
    """与 Application._update_violation_status_unsafe 保持一致。"""

    status.violation_candidates = [
        {
            "rule_code": candidate.rule_code,
            "message": candidate.message,
            "player_id": candidate.player_id,
            "confidence": candidate.confidence,
        }
        for candidate in candidates
    ]

    if not candidates:
        status.has_violation = False
        status.violation_type = None
        status.violation_message = ""
        return

    candidate = candidates[0]
    status.has_violation = True
    status.violation_type = candidate.rule_code
    status.violation_message = candidate.message

    if candidate.player_id and not status.player_id:
        status.player_id = candidate.player_id


def apply_runtime_context(
    status: RuntimeStatus,
    *,
    run_mode: str,
    signal_enabled: bool,
    queue_size: int,
    queue_capacity: int,
    map_name_en: str | None = None,
    cached_team_scores: tuple[int, int] | None = None,
) -> None:
    """与 Application._sync_runtime_context_unsafe 保持一致。"""

    status.run_mode = run_mode
    status.signal_enabled = signal_enabled
    status.queue_size = queue_size
    status.queue_capacity = queue_capacity
    status.map_name_en = map_name_en

    if cached_team_scores:
        status.team_scores = (
            f"{cached_team_scores[0]} : {cached_team_scores[1]}"
        )


def build_runtime_status(
    *,
    game_state: GameState,
    next_action: str,
    player: PlayerSnapshot | None = None,
    server: ServerSnapshot | None = None,
    candidates: list[ViolationCandidate] | None = None,
    run_mode: str = "NORMAL",
    signal_enabled: bool = False,
    queue_size: int = 0,
    queue_capacity: int = 5,
    map_name_en: str | None = None,
    cached_team_scores: tuple[int, int] | None = None,
    data_values_extra: dict[str, Any] | None = None,
    last_violation: str | None = None,
) -> RuntimeStatus:
    """按真实程序相同顺序构建 RuntimeStatus。"""

    status = RuntimeStatus(
        game_state=game_state,
        next_action=next_action,
        last_violation=last_violation,
    )

    # 与 application 主循环一致：data_values["地图(英)"]
    # 使用的是上一轮 sync 后保留在 status 上的 map_name_en。
    if map_name_en is not None:
        status.map_name_en = map_name_en

    if player is not None and server is not None:
        apply_collected_data(status, player, server)

    apply_violation_status(status, candidates or [])

    apply_runtime_context(
        status,
        run_mode=run_mode,
        signal_enabled=signal_enabled,
        queue_size=queue_size,
        queue_capacity=queue_capacity,
        map_name_en=map_name_en,
        cached_team_scores=cached_team_scores,
    )

    if data_values_extra:
        status.data_values.update(data_values_extra)
        status.data_values = {
            key: value
            for key, value in status.data_values.items()
            if value is not None
        }

    status.updated_at = datetime.now()
    return status


def build_preview_scenarios() -> list[RuntimeStatus]:
    """预览场景：输入类型与真实 bot 完全一致。"""

    normal_player = PlayerSnapshot(
        player_id="ExamplePlayer",
        kills=12,
        deaths=5,
        weapon="M1903",
        secondary_weapon="M1911",
        gadget_1="医疗箱",
        gadget_2="绷带",
        vehicle=None,
        active_objective="A",
        api_data={
            "name": "ExamplePlayer",
            "rank": 120,
            "score": 15200,
        },
    )
    normal_server = ServerSnapshot(
        map_name="亚眠",
        server_id="srv-001",
        player_ids={f"player_{index}" for index in range(64)},
        team_scores=(312, 280),
        owned_objectives={
            "TEAM1": {"A", "B"},
            "TEAM2": {"C"},
        },
    )

    violation_player = PlayerSnapshot(
        player_id="SuspiciousPlayer",
        kills=45,
        deaths=2,
        weapon="Hellriegel 1915",
        secondary_weapon=None,
        gadget_1=None,
        gadget_2=None,
        vehicle=None,
        active_objective="C",
        api_data={"name": "SuspiciousPlayer"},
    )
    violation_server = ServerSnapshot(
        map_name="亚眠",
        player_ids={f"player_{index}" for index in range(58)},
        team_scores=(450, 120),
    )
    violation_candidates = [
        ViolationCandidate(
            rule_code="max_kill",
            message="击杀超标 (击杀45人, 超过0杀上限)",
            player_id="SuspiciousPlayer",
            confidence=1.0,
        )
    ]

    return [
        build_runtime_status(
            game_state=GameState.SPECTATING,
            next_action="等待下一次检测",
            player=normal_player,
            server=normal_server,
            run_mode="NORMAL",
            signal_enabled=True,
            queue_size=2,
            queue_capacity=5,
            map_name_en="AMIENS",
            cached_team_scores=(312, 280),
        ),
        build_runtime_status(
            game_state=GameState.LOADING,
            next_action="正在加载地图…",
            run_mode="NORMAL",
            signal_enabled=True,
            queue_size=0,
            map_name_en="ST. QUENTIN SCAR",
            data_values_extra={"图片状态": "loading"},
        ),
        build_runtime_status(
            game_state=GameState.SPECTATING,
            next_action="正在保存违规证据",
            player=violation_player,
            server=violation_server,
            candidates=violation_candidates,
            run_mode="NORMAL",
            signal_enabled=True,
            queue_size=5,
            queue_capacity=5,
            map_name_en="AMIENS",
            cached_team_scores=(450, 120),
            last_violation="max_kill",
        ),
        build_runtime_status(
            game_state=GameState.ERROR_CODE_1,
            next_action="尝试恢复观战状态",
            run_mode="NORMAL",
            signal_enabled=False,
            queue_size=0,
        ),
    ]
