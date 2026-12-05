"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class DelegateContext(BaseModel):
    """代理办理时提供的身份与委托依据。"""
    agent_name: str | None = None
    agent_id: str | None = None
    delegation_code: str | None = None
    tract: str | None = None
    delivery_no: str | None = None
    remark: str | None = None

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "代理人": self.agent_name,
            "代理人工号": self.agent_id,
            "委托编号": self.delegation_code,
            "小班": self.tract,
            "送件号": self.delivery_no,
            "说明": self.remark,
        }


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 审批委托上下文：接办人本人身份、所代理的委托和小班、送件号。
    delegate: DelegateContext | None = None

    def context(self) -> dict[str, Any]:
        return self.delegate.model_dump() if self.delegate else {}


