"""数据质量检查域请求模型。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class DqVoidReq(BaseModel):
    """按检查口径整批作废/修复。"""
    reason: str | None = Field(None, max_length=200, description="原因备注（可选）")


class DqCloseReq(BaseModel):
    """隔离区记录批量结案。ids 为空表示结案全部 OPEN 记录。"""
    resolution: str | None = Field(None, max_length=200, description="结案说明（可选）")
    ids: list[int] | None = Field(None, description="指定隔离记录 ID（可选，空=全部）")
