"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。

动作请求可附带审批委托上下文（代理人、代理人工号、委托编号、小班、送件号），
供需要核对代理权限的模块（恢复方案审批、过火评估复评）使用。
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import approval, service_for

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


def approval_router() -> APIRouter:
    """审批委托相关的只读接口，供复评和恢复两个页面共用一份权限视图。"""
    api = APIRouter(prefix="/api/approval", tags=["审批委托"])

    @api.get("/operators")
    def operators(tract: str, stage: str) -> dict[str, Any]:
        return {"tract": tract, "stage": stage,
                "items": approval.current_operators(tract, stage)}

    @api.get("/delegations")
    def list_delegations(stage: str | None = None, tract: str | None = None,
                         status: str | None = None) -> dict[str, Any]:
        rows = approval.delegations(stage=stage, tract=tract, status=status)
        return {"items": [approval.delegation_view(row) for row in rows]}

    return api


@router.get("/{module}/approval")
def approval_overview(module: str, entry_id: int, tract: str | None = Query(default=None)):
    service = require_service(module)
    if module == "rehab_plan":
        view = service.approval_view(entry_id, tract)
    elif module == "burn_area":
        view = service.review_view(entry_id, tract)
    else:
        raise HTTPException(status_code=404, detail=f"{module} 不涉及代理审批核对")
    if view is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return view


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(
        entry_id, payload.action.strip(), payload.context())
    return ActionResult(ok=entry is not None, message=message, entry=entry)


approval_api = approval_router()
