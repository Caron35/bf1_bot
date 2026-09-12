# main.py

from __future__ import annotations

import logging

import config
from application import Application
from logger_setup import configure_logging


log = logging.getLogger("主程序")


def main() -> None:
    """程序入口。"""

    configure_logging(config.LOG_DIR)

    application: Application | None = None

    try:
        application = Application()
        application.start()
        application.run()

    except KeyboardInterrupt:
        log.warning(
            "收到停止信号，程序准备退出"
        )

    except Exception as error:
        log.exception(
            "程序运行过程中发生未处理异常：%s",
            error,
        )

    finally:
        if application is not None:
            application.close()

        log.info("程序已正常退出")


if __name__ == "__main__":
    main()
