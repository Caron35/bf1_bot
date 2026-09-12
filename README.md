# BF1 Violation Bot

Battlefield 1 观战违规检测机器人。

## 快速开始

```bash
pip install -r requirements.txt
python main.py
```

## 高频配置

编辑 `config.py`：

- `RUN_MODE`
- `DEBUG_TARGET_PATH`
- `SIGNAL_FILE`
- `EVIDENCE_OUTPUT_DIR`
- `GAME_EXECUTABLE`

## 启动信号

正常模式下，`SIGNAL_FILE` 存在时机器人扫描；
文件不存在时机器人等待。

## 项目说明

详细职责说明见 `docs/PROJECT_CONTEXT.md`。
