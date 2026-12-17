"""全局日志脱敏 patcher 测试（ER-57）。"""

from __future__ import annotations

from loguru import logger as loguru_logger

from app.core.loguru_logger.init import _apply_patchers
from app.core.loguru_logger.redact import MASK, redact_record, redact_text


def test_redact_text_masks_key_value_forms():
    assert redact_text("password=hunter2") == f"password={MASK}"
    assert redact_text('"api_key": "sk-123456"') == f'"api_key": "{MASK}"'
    assert redact_text("refresh_token: abc.def") == f"refresh_token: {MASK}"
    assert redact_text("normal message 123") == "normal message 123"


def test_redact_text_masks_bearer_and_jwt():
    assert redact_text("Authorization: Bearer abc.def.ghi") == (
        f"Authorization: {MASK}"
    )
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturepart123"
    assert jwt not in redact_text(f"token received {jwt}")


def test_redact_record_masks_extra_and_nested_dict():
    record = {
        "message": "login ok",
        "extra": {
            "user_id": 7,
            "password": "plain",
            "nested": {"access_token": "t-1", "keep": "ok"},
            "items": [{"secret_key": "s-1"}],
        },
    }
    result = redact_record(record)
    assert result["extra"]["user_id"] == 7
    assert result["extra"]["password"] == MASK
    assert result["extra"]["nested"]["access_token"] == MASK
    assert result["extra"]["nested"]["keep"] == "ok"
    assert result["extra"]["items"][0]["secret_key"] == MASK


def test_global_patcher_redacts_logged_messages():
    records = []
    sink_id = loguru_logger.add(lambda message: records.append(message.record))
    try:
        _apply_patchers("UTC")
        loguru_logger.info("login password=plain-token ok")
    finally:
        loguru_logger.remove(sink_id)
        loguru_logger.configure(patcher=None)

    assert records, "应为日志记录至少捕获一条"
    assert "plain-token" not in records[-1]["message"]
    assert MASK in records[-1]["message"]
