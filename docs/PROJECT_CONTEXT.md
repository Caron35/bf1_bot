# BF1 Bot 项目上下文

## 项目目标

本程序通过 Battlefield 1 的观战界面检测玩家违规行为。

外部程序通过开关文件控制机器人：

- 开关文件存在：机器人进行状态确认、观战扫描和违规检测。
- 开关文件不存在：机器人不扫描，维持等待。
- 违规成立：输出一个独立证据目录。
- 下游程序读取已完整生成的证据目录并做后续处理。

## 文件职责

### main.py

唯一程序入口。

负责创建各模块对象并编排运行顺序：

```text
开关文件
-> 状态机确认观战
-> 数据收集
-> 违规检测
-> 证据处理
-> 信息显示
```

不应在 main.py 内实现 OCR、模板匹配、文件写入或具体规则。

### config.py

全项目集中配置。

高频修改项：

- 运行模式。
- 调试图片或文件夹路径。
- 开关文件路径。
- 证据输出目录。
- 游戏路径。
- 扫描间隔。

稳定业务项：

- 冷却时间。
- 地图名映射。
- 地图据点数。
- 家点。
- 地图规则黑名单。
- 分差与据点阈值。

### models.py

各模块共享的数据对象：

- `PlayerSnapshot`：当前观战玩家信息。
- `ServerSnapshot`：服务器比分、地图、玩家集合和据点信息。
- `ViolationCandidate`：规则初判得到的违规候选。
- `RuntimeStatus`：信息显示模块读取的运行状态。

### logger_setup.py

logging 的统一配置。

子模块应该统一使用：

```python
import logging
log = logging.getLogger("模块名称")
```

不使用 `print()` 作为正式日志。

### screen.py

通用截图工具和图片裁切工具。

`crop()` 仅按坐标裁切图片，不包含任何 BF1 业务规则。

### recognizer.py

所有图片理解功能均放在此文件：

- 通用 OCR。
- 白底黑字 OCR。
- 黑底白字 OCR。
- 模板匹配。
- 特殊识别算法。
- 当前争夺据点识别。

识别器只负责“从图片得到结果”，不负责：

- 控制游戏。
- 判断违规。
- 创建证据目录。
- 调用服务器 API。

模板目录：

```text
assets/
  objective_letters/  # A.png 到 G.png
  game_states/        # 观战、加载、错误代码等状态模板
  weapons/
  vehicles/
```

### data_collector.py

数据收集模块负责：

- 获取当前游戏截图。
- 裁切 K/D、武器、载具、据点等区域。
- 调用 recognizer.py。
- 调用服务器 API 获取玩家 ID 集合、比分等。
- 组装 PlayerSnapshot 和 ServerSnapshot。

不在这里判断违规。

注意：地图名优先使用加载界面 OCR 结果。
API 的地图信息可能延迟一局，不应作为唯一依据。

### game_controller.py

负责：

- 启动游戏。
- 尝试关闭游戏。
- 切换下一名观战玩家。
- 鼠标点击恢复观战状态。

若 BF1 以管理员权限运行，Python 进程也通常必须以管理员权限运行，
否则进程关闭和输入模拟可能被 Windows 拒绝。

### state_machine.py

负责：

- 判断游戏是否启动。
- 判断是否出现错误代码 1。
- 判断是否加载中。
- 判断是否处于观战状态。
- 非观战状态时调用 GameController 恢复。

状态识别所需模板放在 `assets/game_states/`。

### violation_detector.py

负责具体违规判定。

输入：

- PlayerSnapshot
- ServerSnapshot

输出：

- list[ViolationCandidate]

不写文件。

检测顺序遵循短路优化：

- 非载具玩家，跳过载具规则。
- 没有初步违规迹象时，不 OCR 玩家 ID。
- 地图禁止某规则时，跳过该规则。
- 服务器持续失衡达到设定时间后才上报。

### evidence_service.py

负责：

- 对 `(player_id, rule_code)` 应用冷却。
- 调用 file_service.py 输出证据。
- 生成完整证据详情。

默认冷却为 180 秒，避免同一玩家同一违规反复上报。

### file_service.py

项目内唯一直接进行文件读写的模块。

负责：

- 检测开关文件。
- 创建证据目录。
- 保存完整截图和证据局部图。
- 写入 JSON。
- 输出调试图片。

证据采用临时目录写入：

```text
output/
  .tmp_时间_玩家_规则/
```

所有内容写完后原子重命名为正式目录。

下游程序应忽略 `.tmp_` 开头的目录。

### overlay.py

负责显示：

- 当前时间。
- 状态机状态。
- 当前地图。
- 当前玩家数。
- 最近违规类型。
- 心跳刷新状态。

Overlay 仅显示信息，不能参与违规判断。

当前版本使用日志作为可运行占位。
后续实现 Windows 透明悬浮窗时，不改变其他模块。

## 证据目录协议

```text
output/
  20260101T120000Z_player_id_rule_code/
    full_screenshot.png
    evidence_crop.png
    details.json
```

`details.json` 至少包含：

```json
{
  "schema_version": 1,
  "created_at_utc": "2026-01-01T12:00:00+00:00",
  "player_id": "player_name",
  "rule_code": "rule_name",
  "rule_message": "违规说明",
  "map_name": "AMIENS",
  "server_id": "server_id",
  "metadata": {}
}
```

## 新增功能时的修改位置

新增 OCR 或模板识别：
修改 `recognizer.py`，模板加入 `assets/` 对应目录。

新增需要从游戏读取的信息：
修改 `data_collector.py`。

新增违规规则：
修改 `violation_detector.py`，配置写入 `config.py`。

修改证据文件格式：
修改 `file_service.py`。

修改冷却逻辑：
修改 `../evidence_processing.py`。

修改观战恢复或游戏重启：
修改 `state_machine.py` 和 `game_controller.py`。

修改透明信息显示：
修改 `overlay.py`。

## 后续向 AI 提供上下文

后续请求修改时，提供：

1. 本文档。
2. 目标修改文件。
3. 一到两个相关方法。
4. 目标行为、错误日志或测试截图。
5. 相关模板图片说明。

无需提供完整项目。
