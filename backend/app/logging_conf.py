"""日志配置：访问日志 / 错误日志 / 应用操作日志，含轮转与保留期限。

- access.log、error.log 由 RotatingFileHandler 按大小轮转，保留 N 份
- 应用关键操作另落数据库 operation_log（见 routers 中 audit()）
"""
import logging
from logging.handlers import RotatingFileHandler

from .config import settings

MAX_BYTES = 5 * 1024 * 1024  # 单文件 5MB
BACKUP_COUNT = 7  # 保留 7 份轮转文件（约 35MB 上限）


def setup_logging() -> None:
    settings.log_abs_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    def add_file_handler(logger: logging.Logger, filename: str) -> None:
        handler = RotatingFileHandler(
            settings.log_abs_dir / filename,
            maxBytes=MAX_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(fmt)
        handler.setLevel(level)
        logger.addHandler(handler)

    # 根日志：控制台 + 错误日志
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler)
               for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    add_file_handler(root, "error.log")
    root.handlers[-1].setLevel(logging.WARNING)  # error.log 只记 warning 及以上

    # 访问日志单独文件
    access = logging.getLogger("access")
    access.setLevel(level)
    access.propagate = False
    add_file_handler(access, "access.log")

    # 应用操作日志（落文件，数据库另记）
    app_logger = logging.getLogger("audit")
    app_logger.setLevel(level)
    add_file_handler(app_logger, "app.log")


def audit(action: str, detail: str = "", user_id: int | None = None, ip: str = "") -> None:
    """记录一条应用关键操作到日志（数据库留痕由调用方写 operation_log）。"""
    logging.getLogger("audit").info(
        "action=%s user=%s ip=%s detail=%s", action, user_id, ip, detail
    )
