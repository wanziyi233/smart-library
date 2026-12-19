"""业务异常定义。"""
from __future__ import annotations


class BusinessError(Exception):
    """可向用户直接展示的业务规则错误。"""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
