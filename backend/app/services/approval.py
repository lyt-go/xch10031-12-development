"""委托审批公共逻辑：委托范围、代理权限、送件号和唯一生效结论的核对。

恢复方案审批和过火评估复评都从同一份委托台账取授权依据，避免两边各自
解释「谁可以办」。台账记录存放于 store 的独立 ledger 表，和业务模块同事务。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.store import store

REHAB_STAGE = "灾后恢复-审批通过"
REVIEW_STAGE = "过火评估-复评确认"

DELEGATION_MODULE = "approval_delegations"
DELIVERY_MODULE = "review_deliveries"
DETERMINATION_MODULE = "review_determinations"
REHAB_APPROVAL_MODULE = "rehab_approvals"

ACTIVE = "已生效"
EXPIRED = "已失效"


def today() -> str:
    return date.today().isoformat()


def scope_list(value: Any) -> list[str]:
    """把「、／，／,」分隔的小班范围拆成规范列表。"""
    if isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        parts = str(value or "").replace("，", "、").replace(",", "、").split("、")
    return [part.strip() for part in parts if part.strip()]


def covers(delegation: dict[str, Any], tract: str) -> bool:
    return tract in scope_list(delegation.get("小班范围"))


def delegation_in_window(row: dict[str, Any], on: str | None = None) -> bool:
    """状态为已生效且办理日期落在生效／失效区间内。"""
    if row.get("状态") != ACTIVE:
        return False
    on = on or today()
    start = str(row.get("生效日期") or "").strip()
    end = str(row.get("失效日期") or "").strip()
    if start and on < start:
        return False
    if end and on > end:
        return False
    return True


def stage_slips(delegation: dict[str, Any], stage: str) -> bool:
    return stage in scope_list(delegation.get("代签环节"))


def delegations(stage: str | None = None, tract: str | None = None,
                status: str | None = None) -> list[dict[str, Any]]:
    result = []
    for row in store.rows(DELEGATION_MODULE):
        if stage is not None and not stage_slips(row, stage):
            continue
        if tract is not None and not covers(row, tract):
            continue
        if status is not None and row.get("状态") != status:
            continue
        result.append(row)
    return result


def find_delegation(code: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(DELEGATION_MODULE)
         if str(row.get("委托编号")) == code),
        None,
    )


def delegation_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "委托编号": row.get("委托编号"),
        "委托人": row.get("委托人"),
        "委托岗位": row.get("委托岗位"),
        "代理人": row.get("代理人"),
        "代理人工号": row.get("代理人工号"),
        "小班范围": scope_list(row.get("小班范围")),
        "代签环节": scope_list(row.get("代签环节")),
        "状态": row.get("状态"),
        "生效日期": row.get("生效日期"),
        "失效日期": row.get("失效日期"),
    }


def resolve_delegation(
    context: dict[str, Any] | None,
    tract: str,
    stage: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """按委托编号或代理人身份核对权限，返回（委托, 错误说明）。

    只认当前「已生效」且代签环节、小班范围都覆盖本次办理的委托。
    """
    ctx = context or {}
    code = str(ctx.get("委托编号") or "").strip()
    agent = str(ctx.get("代理人") or "").strip()
    employee = str(ctx.get("代理人工号") or "").strip()

    if not agent:
        return None, "必须用代理人本人身份办理，请提供代理人姓名和代理人工号"

    if code:
        found = find_delegation(code)
        if found is None:
            return None, f"委托编号 {code} 不存在，无法核对代理权限"
        if not delegation_in_window(found):
            return None, (
                f"委托 {code} 当前状态为「{found.get('状态')}」，"
                f"不能代理审批{tract}"
            )
        if not stage_slips(found, stage):
            return None, f"委托 {code} 未授权代签「{stage}」环节"
        if not covers(found, tract):
            allowed = "、".join(scope_list(found.get("小班范围"))) or "无"
            return None, (
                f"委托 {code} 的小班范围是「{allowed}」，"
                f"不包含「{tract}」，不能跨小班审批"
            )
        if agent != str(found.get("代理人") or ""):
            return None, (
                f"代理人 {agent} 与委托 {code} 登记的代理人 "
                f"{found.get('代理人')} 不一致，须用本人身份承办"
            )
        if employee and employee != str(found.get("代理人工号") or ""):
            return None, f"代理人工号 {employee} 与委托 {code} 登记信息不一致"
        return found, None

    candidates = [
        row for row in delegations(stage=stage, tract=tract, status=ACTIVE)
        if delegation_in_window(row)
    ]
    if agent:
        candidates = [row for row in candidates if str(row.get("代理人")) == agent]
    if employee:
        candidates = [
            row for row in candidates if str(row.get("代理人工号")) == employee
        ]
    if not candidates:
        expired = delegations(stage=stage, tract=tract, status=EXPIRED)
        hint = ""
        if expired:
            hint = "；旧委托 " + "、".join(
                str(row.get("委托编号")) for row in expired
            ) + " 已失效，只能补交凭据，不能批准"
        return None, f"「{tract}」在「{stage}」没有可用的生效委托{hint}"
    if len(candidates) == 1:
        return candidates[0], None
    codes = "、".join(str(row.get("委托编号")) for row in candidates)
    return None, f"「{tract}」存在多份生效委托（{codes}），请指定委托编号"


def current_operators(tract: str, stage: str) -> list[dict[str, Any]]:
    return [
        {
            "委托编号": row.get("委托编号"),
            "代理人": row.get("代理人"),
            "代理人工号": row.get("代理人工号"),
            "委托岗位": row.get("委托岗位"),
            "委托人": row.get("委托人"),
            "小班范围": scope_list(row.get("小班范围")),
        }
        for row in delegations(stage=stage, tract=tract, status=ACTIVE)
    ]


def delivery_stages(row: dict[str, Any]) -> list[str]:
    return scope_list(row.get("环节"))


def find_delivery(code: str, assessment_id: int, stage: str | None = None,
                  tract: str | None = None) -> dict[str, Any] | None:
    for row in store.rows(DELIVERY_MODULE):
        if str(row.get("送件号")) != code:
            continue
        if row.get("关联评估") != assessment_id:
            continue
        if stage is not None and stage not in delivery_stages(row):
            continue
        if tract is not None and row.get("小班") != tract:
            continue
        return row
    return None


def delivery_for_plan(code: str, plan_id: int, stage: str | None = None,
                      tract: str | None = None) -> dict[str, Any] | None:
    for row in store.rows(DELIVERY_MODULE):
        if str(row.get("送件号")) != code:
            continue
        if row.get("关联方案") != plan_id:
            continue
        if stage is not None and stage not in delivery_stages(row):
            continue
        if tract is not None and row.get("小班") != tract:
            continue
        return row
    return None


def credentials_complete(row: dict[str, Any]) -> bool:
    return "已补齐" in scope_list(row.get("凭据状态"))


def delivery_view(row: dict[str, Any]) -> dict[str, Any]:
    """一条送件的办理口径：谁负责补件、凭据是否齐、是否已产生生效结论。"""
    complete = credentials_complete(row)
    return {
        "送件号": row.get("送件号"),
        "环节": scope_list(row.get("环节")),
        "小班": row.get("小班"),
        "送件人": row.get("送件人"),
        "代理人工号": row.get("代理人工号"),
        "委托编号": row.get("委托编号"),
        "回执状态": row.get("回执状态"),
        "凭据状态": row.get("凭据状态"),
        "凭据摘要": row.get("凭据摘要"),
        "可补交人": None if complete else row.get("送件人"),
        "是否可补交": not complete,
        "结论编号": row.get("结论编号"),
        "送件是否能再用于批准": bool(complete) and not row.get("结论编号")
        and not delivery_in_force(row.get("送件号")),
    }


def delivery_in_force(code: str | None) -> bool:
    """该送件是否已经作为某份生效结论的依据。"""
    if not code:
        return False
    for module in (DETERMINATION_MODULE, REHAB_APPROVAL_MODULE):
        for row in store.rows(module):
            if row.get("送件号") == code and row.get("状态") == ACTIVE:
                return True
    return False


def effective_determinations(assessment_id: int, stage: str = REVIEW_STAGE,
                             tract: str | None = None) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(DETERMINATION_MODULE)
        if row.get("关联评估") == assessment_id
        and row.get("环节") == stage
        and row.get("状态") == ACTIVE
        and (tract is None or row.get("小班") == tract)
    ]


def effective_rehab_approvals(plan_id: int, tract: str,
                              stage: str = REHAB_STAGE) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(REHAB_APPROVAL_MODULE)
        if row.get("关联方案") == plan_id
        and row.get("小班") == tract
        and row.get("环节") == stage
        and row.get("状态") == ACTIVE
    ]


def linked_rehab_plan(assessment: dict[str, Any], assessment_id: int) -> dict[str, Any] | None:
    """评估档案对应的恢复方案：先看跨模块引用，再按关联火情兜底。"""
    refs = assessment.get("_cross_refs") or {}
    for plan_id in refs.get("rehab_plan", []):
        found = store.find("rehab_plan", plan_id)
        if found is not None:
            return found
    fire = str(assessment.get("关联火情") or "").strip()
    if fire:
        for row in store.rows("rehab_plan"):
            if str(row.get("关联火情") or "").strip() == fire:
                return row
    return None


def approval_conclusion(delegation: dict[str, Any], tract: str) -> dict[str, Any]:
    """代理审批生效后的落款：保留原主审批岗位，同时记下实际代理人。"""
    return {
        "环节": REHAB_STAGE,
        "小班": tract,
        "原落款人": delegation.get("委托人"),
        "原落款岗位": delegation.get("委托岗位"),
        "原落款日期": today(),
        "实际代理人": delegation.get("代理人"),
        "代理人工号": delegation.get("代理人工号"),
        "代理岗位": delegation.get("委托岗位"),
        "委托编号": delegation.get("委托编号"),
        "批准日期": today(),
        "状态": ACTIVE,
    }
