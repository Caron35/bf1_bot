# logger_setup.py

import logging
from pathlib import Path

import config


class ColorFormatter(logging.Formatter):
    """为控制台日志添加颜色。"""

    COLORS = {
        logging.DEBUG: "\033[36m",      # 青色
        logging.INFO: "\033[32m",       # 绿色
        logging.WARNING: "\033[33m",    # 黄色
        logging.ERROR: "\033[31m",      # 红色
        logging.CRITICAL: "\033[35m",   # 紫色
    }

    RESET = "\033[0m"

    def format(
        self,
        record: logging.LogRecord,
    ) -> str:
        message = super().format(record)
        color = self.COLORS.get(record.levelno)

        if color is None:
            return message

        return f"{color}{message}{self.RESET}"


def _get_application_log_level() -> int:
    """根据运行模式返回项目日志级别。

    NORMAL：
        使用 INFO，减少正常运行时的调试输出。

    SINGLE_IMAGE / FOLDER：
        使用 DEBUG，便于调试识别流程。
    """

    if config.RUN_MODE in {
        config.RunMode.SINGLE_IMAGE,
        config.RunMode.FOLDER,
    }:
        return logging.DEBUG

    return logging.INFO


def _configure_third_party_loggers() -> None:
    """降低第三方库日志级别，避免污染调试输出。"""

    # pytesseract 的命令行输出，例如：
    #
    # DEBUG | pytesseract |
    # ['C:\\Program Files\\...\\tesseract.exe', ...]
    #
    # 设置为 WARNING 后，DEBUG 和 INFO 日志都会被隐藏。
    logging.getLogger("pytesseract").setLevel(
        logging.WARNING
    )

    # 兼容部分版本或调用方式使用的 logger 名称。
    logging.getLogger(
        "pytesseract.pytesseract"
    ).setLevel(logging.WARNING)

    # Pillow 相关日志。
    logging.getLogger("PIL").setLevel(
        logging.WARNING
    )

    # OpenCV 的 Python logger，避免第三方 DEBUG 日志过多。
    logging.getLogger("cv2").setLevel(
        logging.WARNING
    )

    # 如果使用 urllib3、requests 等库，也避免其 DEBUG 日志污染输出。
    logging.getLogger("urllib3").setLevel(
        logging.WARNING
    )

    logging.getLogger("requests").setLevel(
        logging.WARNING
    )


def configure_logging(log_dir: Path) -> None:
    """配置全局日志。"""

    log_dir = Path(log_dir)
    log_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    format_string = (
        "%(asctime)s | "
        "%(levelname)-8s | "
        "%(name)s | "
        "%(message)s"
    )

    log_level = _get_application_log_level()

    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(
        ColorFormatter(format_string)
    )

    log_file = log_dir / "bf1_bot.log"

    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(
        logging.Formatter(format_string)
    )

    root_logger = logging.getLogger()

    # 如果重复调用 configure_logging()，
    # 先关闭并移除旧 Handler，避免日志重复输出。
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
        handler.close()

    # 根据运行模式设置项目根日志级别：
    #
    # SINGLE_IMAGE / FOLDER -> DEBUG
    # NORMAL                -> INFO
    root_logger.setLevel(log_level)

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # 配置第三方 logger。
    # 必须在 root logger 配置之后执行也可以，
    # 这里统一放在最后，逻辑更加清晰。
    _configure_third_party_loggers()

    logging.getLogger(__name__).debug(
        "日志系统初始化完成：level=%s，log_file=%s",
        logging.getLevelName(log_level),
        log_file,
    )
