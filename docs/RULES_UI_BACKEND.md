# 规则 UI 后端对接开发文档

本文档面向**后端/算法开发者**，说明监控面板规则 UI 的接口契约、持久化格式与 Live 对接步骤。

> **当前状态（2026-03）**  
> - UI 三期可视化已完成（含「规则一览」内武器/载具规则点击编辑）  
> - 默认 `MockRulesBackend`，数据写入 `data/ui_rules/*.json`  
> - `violation_detector.py` / `data_collector.py` / `recognizer.py` **尚未接入**  
> - `application.py` 启动时仍使用 `OverlayService(config.ENABLE_OVERLAY)`，**未注入 Live 后端**

---

## 0. 后端 Quick Start（5 步）

1. 阅读 `ui/rules_contract.py`（唯一权威类型定义）
2. 实现 `RulesBackend` Protocol → 建议文件 `ui/rules_live_backend.py`
3. 实现 `RulesRuntimeStore` → 建议文件 `rules/runtime_store.py`（读写 JSON + 应用到运行时）
4. 在 `application.py` 构造 `OverlayService` 时注入 `rules_backend=LiveRulesBackend(...)`
5. 在 `violation_detector.detect()` **末尾**追加自定义规则评估（见 §8）

本地仅测 UI（不接后端）：

```powershell
cd bf1_bot
python overlay.py
```

---

## 1. 架构

```
AdminPanelView (ui/admin_panel.py)
  ├─ BuiltinRulesPage   第一期：内置参数 + 武器/载具规则列表编辑
  └─ CustomRulesPage    第二/三期：组合规则 + 导入导出

        │ 仅调用 RulesBackend（ui/rules_contract.py）
        ▼
┌───────────────────┐     ┌────────────────────────────┐
│ MockRulesBackend  │     │ LiveRulesBackend（待实现）  │
│ ui/rules_mock_    │     │ ui/rules_live_backend.py   │
│   backend.py      │     └─────────────┬──────────────┘
└─────────┬─────────┘                   │
          │                             ▼
          ▼                   rules/runtime_store.py
 data/ui_rules/*.json         → config 内存 / violation_detector
```

**硬性原则**

- UI **不得** import `violation_detector`
- 所有规则读写经 `RulesBackend`
- Live 改动优先**新文件 + 最小 hook**，避免大改 Caron35 原有检测流程

---

## 2. 文件索引

| 路径 | 职责 |
|------|------|
| `ui/rules_contract.py` | 数据类 + `RulesBackend` Protocol（**对接以本文件为准**） |
| `ui/rules_mock_backend.py` | Mock 实现；含 JSON 序列化参考实现 |
| `ui/pages/builtin_rules_page.py` | 内置规则表单 + 武器/载具规则编辑器 |
| `ui/pages/custom_rules_page.py` | 自定义规则 CRUD、校验、模拟、导入导出 |
| `ui/admin_panel.py` | 无 backend 时默认 `MockRulesBackend()` |
| `overlay.py` | `OverlayService(..., rules_backend=...)` 已支持透传 |
| `application.py` | **待改**：创建 `OverlayService` 时注入 Live backend |
| `data/ui_rules/builtin_rules.json` | Mock 内置规则（首次保存后生成） |
| `data/ui_rules/custom_rules.json` | Mock 自定义规则 |

---

## 3. RulesBackend 接口一览

完整定义见 `ui/rules_contract.py`。下表说明 **UI 何时调用** 与 **后端应做什么**。

| 方法 | UI 触发时机 | 后端职责 |
|------|-------------|----------|
| `get_backend_mode()` | 页面加载、页眉/页脚 | 返回 `"mock"` / `"live"` 等，供状态展示 |
| `load_builtin_rules()` | 进入「规则一览」、点「重新加载」 | 返回当前生效的内置参数（含 `weapon_rules`） |
| `save_builtin_rules(config)` | 点「保存」 | 持久化；**不必**在此同步 detector（由热重载负责） |
| `reload_runtime_rules()` | 点「通知后端热重载」 | 将已保存配置应用到运行时（detector 可读对象） |
| `load_custom_rules()` | 进入「自定义规则」、导入后 | 返回自定义规则列表 |
| `save_custom_rules(rules)` | 点「保存全部」 | 持久化自定义规则 |
| `get_condition_catalog()` | 自定义规则页初始化 | 返回可选 signal 列表（见 §6） |
| `validate_custom_rule(rule)` | 点「校验规则」 | 校验语法；`ok=False` 时 UI 弹警告 |
| `preview_custom_rule(rule, ctx?)` | 点「模拟触发」 | 返回是否触发；Mock 用内置 sample context |
| `export_rules_bundle()` | 导出 JSON / 剪贴板 | 返回完整 `RulesBundle` |
| `import_rules_bundle(bundle)` | 导入 JSON | 写入存储并返回 `BackendResult` |

### 3.1 BackendResult 约定

```python
@dataclass
class BackendResult:
    ok: bool          # False → UI 弹 error/warning
    message: str = "" # 展示给用户
    data: Any = None  # 可选，如 preview 的 matched/context
```

- **不要抛异常**给 UI；错误用 `BackendResult(ok=False, message="...")`
- 耗时操作（>100ms）建议异步；完成后再通过 Tk `after()` 回调（见 §11）

---

## 4. 数据类型与 config.py 映射

### 4.1 BuiltinRulesConfig

| 字段 | Python 类型 | config.py | 说明 |
|------|-------------|-----------|------|
| `max_kills` | int | `MAX_KILLS` | `0` = 禁用超杀检测 |
| `kd_limit` | float | `KD_LIMIT` | |
| `kd_min_kills` | int | `KD_MIN_KILLS` | |
| `enable_home_objective_violation` | bool | `ENABLE_HOME_OBJECTIVE_VIOLATION` | |
| `steal_base_start_score_limit` | int | `STEAL_BASE_START_SCORE_LIMIT` | ⚠️ 见 §11 已知问题 |
| `steal_base_advantage_score_gap` | int | `STEAL_BASE_ADVANTAGE_SCORE_GAP` | |
| `score_imbalance_max_advantage_score` | int | `SCORE_IMBALANCE_MAX_ADVANTAGE_SCORE` | |
| `score_gap_threshold` | int | `SCORE_GAP_THRESHOLD` | |
| `point_imbalance_score_gap_threshold` | int | `POINT_IMBALANCE_SCORE_GAP_THRESHOLD` | |
| `sustained_imbalance_seconds` | float | `SUSTAINED_IMBALANCE_SECONDS` | |
| `weapon_rules` | `list[WeaponRuleConfig]` | `WEAPON_VIOLATION_RULES` | 见 §4.2 |
| `map_rule_overrides` | `dict[str, list[str]]` | `map_data.MAP_POLICIES`（第三期） | UI 预留，Live 未接 |

### 4.2 WeaponRuleConfig ↔ WEAPON_VIOLATION_RULES

UI「规则一览」中每条武器/载具规则对应一个 `WeaponRuleConfig`：

| 字段 | 类型 | 写入 config 时 |
|------|------|----------------|
| `code` | str | `rule["code"]` → 即 `ViolationCandidate.rule_code` |
| `name` | str | `rule["name"]`（仅展示） |
| `enabled` | bool | **`enabled=False` 的规则不要写入运行时 tuple** |
| `required_classes` | list[str] | `tuple(rule.required_classes)` 或省略 |
| `banned_vehicles` | list[str] | `tuple(...)` |
| `banned_gadgets` | list[str] | `tuple(...)` |
| `banned_weapons` | list[str] | `tuple(...)` |

**参考转换代码**（放在 `rules/runtime_store.py`）：

```python
def weapon_rules_to_config_tuple(rules: list[WeaponRuleConfig]) -> tuple[dict, ...]:
    items = []
    for rule in rules:
        if not rule.enabled:
            continue
        item: dict = {"code": rule.code, "name": rule.name}
        if rule.required_classes:
            item["required_classes"] = tuple(rule.required_classes)
        if rule.banned_vehicles:
            item["banned_vehicles"] = tuple(rule.banned_vehicles)
        if rule.banned_gadgets:
            item["banned_gadgets"] = tuple(rule.banned_gadgets)
        if rule.banned_weapons:
            item["banned_weapons"] = tuple(rule.banned_weapons)
        items.append(item)
    return tuple(items)
```

**应用到运行时**（二选一，推荐 B）：

- **A.** 写回 `config` 模块属性：`config.WEAPON_VIOLATION_RULES = ...`（需处理 tuple 不可变）
- **B.** 新建 `rules/runtime_config.py` 单例，detector 改为 `get_runtime_config().kd_limit`（侵入略大但线程安全更好）

### 4.3 CustomRule

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | str | UUID，持久化主键 |
| `name` | str | 显示名 |
| `enabled` | bool | Live 引擎应跳过 `False` |
| `scope` | `"player"` \| `"server"` | 评估时机参考 |
| `logic` | `"all"` \| `"any"` | `all`=AND（第二期）；`any`=OR（第三期，Mock 校验会拦） |
| `conditions` | list[RuleCondition] | 见下 |
| `report_as` | str | 写入 `ViolationCandidate.rule_code` |
| `message_template` | str | 支持 `{signal_id}` 占位符 |
| `phase` | int | 2 或 3，供后端区分能力 |
| `metadata` | dict | 扩展用 |

`RuleCondition`：`signal_id` + `operator` + `value`（`value` 可为 number / str / list）

---

## 5. JSON 持久化格式（与 Mock 一致）

Mock 序列化逻辑见 `ui/rules_mock_backend.py` 末尾 `_builtin_to_dict` / `_custom_to_dict`。Live 后端**建议复用相同 JSON 形状**，便于与 UI 导入导出互通。

### 5.1 `data/ui_rules/builtin_rules.json`

```json
{
  "max_kills": 0,
  "kd_limit": 4.0,
  "kd_min_kills": 30,
  "enable_home_objective_violation": true,
  "steal_base_start_score_limit": 100,
  "steal_base_advantage_score_gap": 100,
  "score_imbalance_max_advantage_score": 700,
  "score_gap_threshold": 200,
  "point_imbalance_score_gap_threshold": 100,
  "sustained_imbalance_seconds": 90.0,
  "weapon_rules": [
    {
      "code": "banned_vehicle",
      "name": "禁用载具",
      "required_classes": [],
      "banned_vehicles": [
        "Heavy Strategic Bomber",
        "Heavy Demolition Bomber",
        "Heavy Support Bomber",
        "Armored Mortar Truck"
      ],
      "banned_gadgets": [],
      "banned_weapons": [],
      "enabled": true
    },
    {
      "code": "scout_flash_flare",
      "name": "闪光信号弹",
      "required_classes": ["侦察兵"],
      "banned_vehicles": [],
      "banned_gadgets": ["Flare Gun - Flash"],
      "banned_weapons": [],
      "enabled": true
    }
  ],
  "map_rule_overrides": {}
}
```

### 5.2 `data/ui_rules/custom_rules.json`

JSON **数组**，每项：

```json
[
  {
    "id": "demo_score_vehicle",
    "name": "大比分时禁用重轰",
    "enabled": false,
    "scope": "player",
    "logic": "all",
    "conditions": [
      {"signal_id": "score_gap", "operator": ">=", "value": 200},
      {"signal_id": "vehicle_name", "operator": "in", "value": ["Heavy Strategic Bomber"]}
    ],
    "report_as": "custom_score_vehicle",
    "message_template": "大比分情况下使用禁用载具：{vehicle_name}",
    "phase": 2,
    "metadata": {}
  }
]
```

### 5.3 规则包（导入/导出）

```json
{
  "schema_version": 1,
  "builtin": { },
  "custom_rules": [ ]
}
```

- `schema_version` 当前固定为 `1`
- 导入时：先校验 → 写存储 → 可选自动 `reload_runtime_rules()`

---

## 6. 条件目录（Condition Catalog）

由 `get_condition_catalog()` 返回。Live 引擎**必须识别相同 `signal_id`**，否则 UI 校验应失败。

| signal_id | value_type | operators | scope | phase |
|-----------|------------|-----------|-------|-------|
| `score_gap` | number | `>= > <= < == !=` | server | 2 |
| `leading_score` | number | 同上 | server | 2 |
| `player_kills` | number | 同上 | player | 2 |
| `player_deaths` | number | 同上 | player | 2 |
| `player_kd` | number | 同上 | player | 2 |
| `class_name` | string_list | `in`, `not_in` | player | 2 |
| `vehicle_name` | string_list | `in`, `not_in` | player | 2 |
| `primary_weapon` | string_list | `in`, `not_in` | player | 2 |
| `gadget_name` | string_list | `in`, `not_in` | player | 2 |
| `active_objective` | string_list | `in`, `not_in`, `==` | player | 2 |
| `player_team` | string_list | `in`, `==` | player | 2 |
| `leading_obj_count` | number | 数值运算符 | server | 2 |
| `total_objectives` | number | 数值运算符 | server | 2 |
| `map_name_en` | string_list | `in`, `not_in`, `==` | server | 2 |
| `sustained_seconds` | number | 数值运算符 | server | 3 |
| `rule_disabled_on_map` | boolean | `==` | server | 3 |

### 6.1 评估 context（Live 引擎输入）

在 `detect()` 或独立评估器中组装：

```python
context = {
    # 服务器
    "score_gap": abs(left_score - right_score),
    "leading_score": max(left_score, right_score),
    "leading_obj_count": leading_obj_count,      # int
    "total_objectives": map_info.get("objective_count"),
    "map_name_en": en_map,                       # str | None

    # 玩家
    "player_kills": player.kills,
    "player_deaths": player.deaths,
    "player_kd": kd_float,                       # deaths==0 时按 kills 算
    "class_name": loadout.get("class_name"),
    "vehicle_name": loadout.get("vehicle_name"),
    "primary_weapon": loadout.get("primary_weapon"),
    "gadget_name": [loadout.get("gadget_1"), loadout.get("gadget_2")],
    "active_objective": player.active_objective,
    "player_team": team,                         # "TEAM1" | "TEAM2"
}
```

**运算符语义**（与 Mock `_evaluate_mock` 一致）：

- `in` / `not_in`：`value` 为 list；`gadget_name` 等 list 信号需约定匹配规则（元素 in 列表 或 字符串 in 列表）
- 数值比较：`actual is None` 时为 False

---

## 7. 接入 Application（必改一处）

当前代码（`application.py` 约第 64 行）：

```python
self._overlay = OverlayService(config.ENABLE_OVERLAY)
```

改为：

```python
from ui.rules_live_backend import LiveRulesBackend
from rules.runtime_store import RulesRuntimeStore

store = RulesRuntimeStore(base_dir=Path("data/ui_rules"))
self._rules_backend = LiveRulesBackend(
    store=store,
    detector=self._detector,  # 在 detector 创建之后注入
)
self._overlay = OverlayService(
    config.ENABLE_OVERLAY,
    rules_backend=self._rules_backend,
)
```

说明：

- `OverlayService` **已支持** `rules_backend` 参数（`overlay.py` → `AdminPanelView`）
- `AdminPanelView` 在 `rules_backend is None` 时自动用 `MockRulesBackend()`
- 预览 `python overlay.py` 不传 backend，仍为 Mock

---

## 8. 自定义规则引擎（推荐）

新建 `rules/engine.py`：

```python
def evaluate_custom_rules(
    context: dict,
    rules: list[CustomRule],
) -> list[ViolationCandidate]:
    hits = []
    for rule in rules:
        if not rule.enabled:
            continue
        if _matches(rule, context):
            hits.append(ViolationCandidate(
                rule_code=rule.report_as or rule.id,
                message=_render_message(rule, context),
                player_id=context.get("player_id"),
                confidence=1.0,
            ))
    return hits
```

在 `violation_detector.detect()` **return 之前**：

```python
custom_rules = runtime_store.load_custom_rules()
if custom_rules:
    ctx = build_context(...)  # §6.1
    candidates.extend(evaluate_custom_rules(ctx, custom_rules))
```

**不要**在第一期用自定义引擎替代内置 `max_kill` / `kd_limit` 等 hardcoded 流程。

---

## 9. 内置规则热重载（第一期）

`reload_runtime_rules()` 建议流程：

```
1. config_obj = store.load_builtin()
2. 写入 runtime 快照（线程安全对象）
3. violation_detector 读取快照而非 import-time config
4. 返回 BackendResult(ok=True, message="已热重载 N 条武器规则")
```

`save_builtin_rules()` **仅持久化**，不强制同步 detector，避免 UI 每次保存都影响运行中 OCR。

---

## 10. 证据系统（rule_code）

`report_as` / 内置 `code` 会进入：

- `ViolationCandidate.rule_code`
- 证据目录名：`{timestamp}_{player}_{rule_code}`
- `config.EVIDENCE_CROP_MAPPINGS[rule_code]` 决定截图区域

**后端需**：

1. 为新 `rule_code` 增加 `EVIDENCE_CROP_MAPPINGS` 条目，或
2. 引擎 fallback 到 `"default"`

内置 code 参考：`max_kill`, `kd_limit`, `banned_vehicle`, `scout_flash_flare`, `support_airburst_mortar`, `map_imbalance`, `point_imbalance`, `all_objectives`, `home_objective_violation`

---

## 11. 注意事项与已知问题

### 11.1 线程

| 线程 | 模块 | 说明 |
|------|------|------|
| Tk UI 线程 | `BuiltinRulesPage` / `CustomRulesPage` | **唯一**调用 `RulesBackend` 的线程 |
| OCR 分析线程 | `_analyze_loop` → `detector.detect()` | 读取 runtime 配置 |
| 主线程 | `_run_normal` 截图循环 | 不调用 RulesBackend |

热重载：使用 `threading.Lock` 或不可变配置快照替换，避免 detect 读到半更新状态。

### 11.2 UI 阻塞

`save_*` / `reload_*` 在 UI 线程同步调用。Live 若写盘慢，应：

```python
def save_builtin_rules(self, config):
    threading.Thread(target=self._save_async, args=(config,), daemon=True).start()
    return BackendResult(ok=True, message="正在保存…")
```

完成后用 `root.after(0, lambda: show_toast(...))` 通知（需持有 `tk.Tk` 引用或回调）。

### 11.3 已知 config / 代码不一致

| 项 | 说明 |
|----|------|
| `STEAL_BASE_START_SCORE_LIMIT` | config 有，`_check_home_steal` **未使用**；Live 对接时可补实现或 UI 只读 |
| `EVIDENCE_CROP_MAPPINGS` | 含 `scout_gadget_violation`，实际 rule_code 为 `scout_flash_flare`；新 code 注意对齐 |
| `map_rule_overrides` | UI 第三期预留，Mock 存 JSON，Live 需映射到 `map_data.MAP_POLICIES` |

### 11.4 与 Caron35 上游合并

- Live 代码放 `rules/`、`ui/rules_live_backend.py`
- `violation_detector` 仅增加：读 runtime 配置 + detect 末尾 evaluate custom
- 勿在 UI PR 中改动 OCR / 状态机逻辑

---

## 12. 三期功能对照

| 期 | UI 能力 | Mock | Live 待实现 |
|----|---------|------|-------------|
| 一 | 内置参数表单；武器/载具规则列表点击编辑 | `builtin_rules.json` | runtime 快照 + 热重载 |
| 二 | 自定义规则 AND、CRUD、校验、模拟 | `custom_rules.json` + `_evaluate_mock` | `rules/engine.py` |
| 三 | OR 逻辑 UI、导入导出、地图 override 占位 | OR 校验拒绝；JSON 文件对话框 | 真实 context 预览、MAP_POLICIES |

---

## 13. 验收清单

- [ ] `get_backend_mode()` 返回 `live`，页脚状态更新
- [ ] 修改 KD → 保存 → 热重载 → 下一帧 detect 使用新阈值
- [ ] 编辑武器规则 `banned_vehicles` → 保存 → 热重载 → `_check_weapon_rule` 生效
- [ ] 新建自定义规则 → 保存 → detect 末尾可触发
- [ ] 导出 JSON → 删本地 → 导入 → 配置恢复
- [ ] `enabled=false` 的武器规则 / 自定义规则不触发
- [ ] OCR 线程无配置读写竞态（压测 5 分钟）

---

## 14. 变更流程

1. 改接口 → 先改 `ui/rules_contract.py`
2. 改 JSON 形状 → 递增 `schema_version` 并写迁移
3. 同步更新 **本文档** 与 `ui/rules_mock_backend.py` 序列化

---

## 15. 参考：Mock 实现入口

```python
from ui.rules_mock_backend import MockRulesBackend

backend = MockRulesBackend()  # 默认 data/ui_rules/
backend.load_builtin_rules()
backend.get_condition_catalog()
```

Live 实现应保持相同方法签名与 JSON 兼容，UI 无需修改。
