"""回测工具的结构化错误。不回传原始样本行或连接密钥。"""

from __future__ import annotations

from typing import Any


class ToolError(Exception):
    """工具可预期的失败，供 HTTP 层转成 400 响应。"""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error_code": self.code,
            "message": self.message,
            "details": self.details,
        }
