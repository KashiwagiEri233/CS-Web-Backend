"""全局日志脱敏 patcher（ER-57 纵深防御）。

在日志进入 sink 之前统一对 message 与 extra 做敏感信息掩码，避免任何调用方
（含第三方库日志、异常文本、绑定字段）意外把凭据写进控制台/文件日志。
仅脱敏展示层，不影响业务数据；命中规则宁可多掩码不可漏掩码。
"""

from __future__ import annotations

import re
from typing import Any

MASK = "***"

#: 字段名命中即整体掩码（extra / 嵌套 dict 的 key）
_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(password|passwd|pwd|secret|token|api[_-]?key|authorization|"
    r"cookie|credential|totp|private[_-]?key)"
)

#: message 文本中的 key=value / key: value（含 JSON 字段）
_KV_RE = re.compile(
    r"(?i)\b([a-z0-9_]*(?:password|passwd|pwd|secret|token|api[_-]?key|"
    r"authorization|cookie|credential|totp)[a-z0-9_]*)"
    r"(['\"]?)(\s*[:=]\s*)(['\"]?)((?:bearer\s+)?[^'\"\s,;&}\]]+)"
)

_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
)


def _mask_value(value: Any) -> Any:
    """递归遮蔽嵌套容器中的敏感字段。"""
    if isinstance(value, dict):
        return {
            k: MASK if _SENSITIVE_KEY_RE.search(str(k)) else _mask_value(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_mask_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_mask_value(v) for v in value)
    return value


def redact_text(text: str) -> str:
    """对文本中的 Bearer / JWT / 敏感 key-value 片段做掩码。"""
    text = _BEARER_RE.sub(r"\1 " + MASK, text)
    text = _JWT_RE.sub(MASK, text)
    text = _KV_RE.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}" f"{m.group(4)}{MASK}",
        text,
    )
    return text


def redact_record(record: dict) -> dict:
    """loguru patcher：就地脱敏一条日志记录并返回。"""
    message = record.get("message")
    if isinstance(message, str):
        record["message"] = redact_text(message)

    extra = record.get("extra")
    if isinstance(extra, dict):
        for key in list(extra):
            if _SENSITIVE_KEY_RE.search(str(key)):
                extra[key] = MASK
            else:
                extra[key] = _mask_value(extra[key])
    return record
