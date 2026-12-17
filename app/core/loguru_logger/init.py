"""根据 Settings 一键初始化日志。"""

from __future__ import annotations

from datetime import timezone, tzinfo

from loguru import logger as loguru_logger

from .config import configure_logging, resolve_log_config
from .intercept import setup_uvicorn_logging, suppress_library_logging
from .redact import redact_record

try:
    # Python 3.9+ 标准库时区支持（跨平台，无需 time.tzset）
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore


def _apply_patchers(timezone_name: str) -> None:
    """安装全局 loguru patcher：时区换算 + 敏感信息脱敏（ER-57）。

    loguru 的 ``configure(patcher=...)`` 只接受单个函数，因此两件事合并为
    一个 patcher：每条日志记录先转换到指定时区，再统一做凭据掩码。

    Args:
        timezone_name: IANA 时区名（如 "Asia/Shanghai"、"UTC"）。无效则回退到 UTC。
    """
    tz: tzinfo = timezone.utc
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo(timezone_name)
        except Exception:
            tz = timezone.utc

    def _patcher(record):
        record["time"] = record["time"].astimezone(tz)
        return redact_record(record)

    loguru_logger.configure(patcher=_patcher)


def init_logging(settings) -> None:
    """根据 settings 一键初始化日志（run.py 与应用启动 lifespan 共用）。

    关键：uvicorn 开启 reload 时，server 在**子进程**里重新 import 应用，run.py 的 main()
    不会在该子进程执行——必须在 lifespan 启动时再调用一次，保证子进程也用统一格式，否则会
    回退到 loguru 默认格式。幂等：configure_logging 内部先 remove 再 add。

    Args:
        settings: 应用配置实例（含 LOG_* 字段）。以参数传入，避免本模块反向依赖 config。
    """
    _apply_patchers(getattr(settings, "TIMEZONE", "UTC"))

    log_config = resolve_log_config(
        profile=settings.LOG_PROFILE,
        level=settings.LOG_LEVEL,
        serialize=settings.LOG_SERIALIZE,
        backtrace=settings.LOG_BACKTRACE,
        enable_console=settings.LOG_ENABLE_CONSOLE,
        enable_file=settings.LOG_ENABLE_FILE,
        enable_error_file=settings.LOG_ENABLE_ERROR_FILE,
        enqueue=settings.LOG_ENQUEUE,
        log_dir=settings.LOG_DIR,
        rotation=settings.LOG_ROTATION,
        retention=settings.LOG_RETENTION,
    )
    configure_logging(**log_config)
    suppress_library_logging()
    setup_uvicorn_logging()


async def flush_logs() -> None:
    """排空 loguru 的异步日志队列（enqueue=True 时必需）。

    开启 enqueue 后日志由后台线程落盘；进程退出前若不等待队列排空，最后一批日志
    （往往正是关闭阶段最该保留的那几条）会直接丢失。``logger.complete()`` 会先同步
    join 队列，再返回可 await 的对象以兼容异步 sink，两种情况都覆盖。
    """
    await loguru_logger.complete()
