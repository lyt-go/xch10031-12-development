"""灾后恢复领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

恢复方案审批不只改状态，还要核对主审批人离岗时的委托：代理人须用本人身份、
在所受托的小班范围内承接待办，且同一方案同一审批环节只保留一份已生效结论。
"""
from __future__ import annotations

from typing import Any

from app.services import approval
from app.services.base import BaseModuleService
from app.store import store


class RehabPlanService(BaseModuleService):
    MODULE = "rehab_plan"
    ENTITY = "恢复方案"
    OPERATION_TERM = "制定方案"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联火情", "小班范围", "恢复区域", "恢复措施", "恢复周期", "投入资金", "负责人", "制定日期", "备注说明"]
    REQUIRED_FIELDS = ["关联火情", "小班范围", "恢复区域", "恢复措施"]
    STATUS_ORDER = ["待制定", "已制定", "实施中", "已完成", "已评估"]
    ACTION_RULES = {"制定方案": "已制定", "审批通过": "实施中", "开始实施": "已完成", "完成评估": "已评估"}
    NEGATIVE_ACTIONS = []

    # ---- 审批与委托 --------------------------------------------------

    def run_action(self, entry_id: int, action: str,
                   context: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        if action == "审批通过":
            return self.approve(entry_id, context or {})
        return super().run_action(entry_id, action)

    def approve(self, entry_id: int,
                context: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """按委托核对后批准恢复方案；返回方案与办理说明。"""
        with store.edit(self.MODULE, approval.REHAB_APPROVAL_MODULE) as buffers:
            plans = buffers[self.MODULE]
            entry = next((row for row in plans if row["id"] == entry_id), None)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

            tracts = approval.scope_list(entry.get("小班范围"))
            if not tracts:
                return None, "恢复方案未标明小班范围，无法核对代理权限"
            target = str(context.get("小班") or "").strip()
            if not target:
                if len(tracts) != 1:
                    return None, (
                        "该方案包含多个小班（" + "、".join(tracts) +
                        "），请指明本次审批的小班"
                    )
                target = tracts[0]
            if target not in tracts:
                return None, f"小班「{target}」不属于本恢复方案"

            delegation, error = approval.resolve_delegation(
                context, target, approval.REHAB_STAGE)
            if error:
                return None, error
            if entry.get("status") != "已制定":
                return None, (
                    f"恢复方案当前状态为「{entry.get('status')}」，"
                    "只有「已制定」的方案可以审批通过"
                )

            existing = approval.effective_rehab_approvals(entry_id, target)
            if existing:
                done = existing[0]
                return None, (
                    f"「{target}」在「{approval.REHAB_STAGE}」已有生效代理结论"
                    f"（委托 {done.get('委托编号')}，代理人 {done.get('实际代理人')}），"
                    "同一审批环节只能保有一份已生效结论"
                )

            delivery_code = str(context.get("送件号") or "").strip()
            if delivery_code:
                error = self._check_delivery(delivery_code, entry_id, target)
                if error:
                    return None, error

            conclusion = approval.approval_conclusion(delegation, target)
            conclusion["id"] = max(
                (int(row.get("id", 0)) for row in buffers[approval.REHAB_APPROVAL_MODULE]),
                default=0,
            ) + 1
            conclusion["关联方案"] = entry_id
            conclusion["关联火情"] = entry.get("关联火情")
            conclusion["送件号"] = delivery_code or None
            buffers[approval.REHAB_APPROVAL_MODULE].append(conclusion)

            entry["status"] = "实施中"
            entry["pending"] = False
            entry["代理审批"] = (
                f"{conclusion['实际代理人']}（代 {conclusion['原落款岗位']}）"
            )
            return entry, (
                f"恢复方案已审批通过：{conclusion['实际代理人']} 以本人身份代理 "
                f"{conclusion['原落款人']}（{conclusion['原落款岗位']}）批准，"
                f"小班「{target}」，原落款保留"
            )

    def _check_delivery(self, code: str, plan_id: int, tract: str) -> str | None:
        delivery = approval.delivery_for_plan(code, plan_id, approval.REHAB_STAGE, tract)
        if delivery is None:
            return f"送件号 {code} 未登记在本方案「{tract}」的「{approval.REHAB_STAGE}」环节"
        if self._delivery_used(code):
            return f"送件号 {code} 已作为生效结论的依据，送件本身不能重复让两位经办人批准"
        return None

    @staticmethod
    def _delivery_used(code: str) -> bool:
        for row in store.rows(approval.REHAB_APPROVAL_MODULE):
            if row.get("送件号") == code and row.get("状态") == approval.ACTIVE:
                return True
        for row in store.rows(approval.DETERMINATION_MODULE):
            if row.get("送件号") == code and row.get("状态") == approval.ACTIVE:
                return True
        return False

    @staticmethod
    def _linked_assessment_id(plan_id: int) -> int:
        for row in store.rows("burn_area"):
            if plan_id in (row.get("_cross_refs") or {}).get("rehab_plan", []):
                return int(row["id"])
        plan = store.find("rehab_plan", plan_id)
        fire = str(plan.get("关联火情") or "").strip() if plan else ""
        for row in store.rows("burn_area"):
            if fire and str(row.get("关联火情") or "").strip() == fire:
                return int(row["id"])
        return 0

    # ---- 办理视图 ----------------------------------------------------

    def approval_view(self, entry_id: int, tract: str | None = None) -> dict[str, Any] | None:
        """谁能补件、谁能审批、哪一份代理结论此刻有效，旧代理和接班人都看同一份。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        tracts = approval.scope_list(entry.get("小班范围"))
        target = (tract or "").strip()
        if not target:
            target = tracts[0] if len(tracts) == 1 else ""
        result: dict[str, Any] = {
            "方案": entry_id,
            "关联火情": entry.get("关联火情"),
            "小班范围": tracts,
            "小班": target,
            "环节": approval.REHAB_STAGE,
            "当前可办理": [],
            "旧委托": [],
            "送件记录": [],
            "已生效结论": [],
        }
        if not target:
            result["提示"] = "方案含多个小班，请分别核对"
            return result
        result["当前可办理"] = approval.current_operators(target, approval.REHAB_STAGE)
        result["旧委托"] = [
            approval.delegation_view(row)
            for row in approval.delegations(stage=approval.REHAB_STAGE, tract=target,
                                            status=approval.EXPIRED)
        ] + [
            approval.delegation_view(row)
            for row in approval.delegations(stage=approval.REHAB_STAGE, tract=target,
                                            status=approval.ACTIVE)
            if not approval.delegation_in_window(row)
        ]
        result["送件记录"] = [
            approval.delivery_view(row)
            for row in store.rows(approval.DELIVERY_MODULE)
            if row.get("关联方案") == entry_id and row.get("小班") == target
        ]
        for row in approval.effective_rehab_approvals(entry_id, target):
            result["已生效结论"].append({
                "委托编号": row.get("委托编号"),
                "实际代理人": row.get("实际代理人"),
                "原落款人": row.get("原落款人"),
                "原落款岗位": row.get("原落款岗位"),
                "原落款日期": row.get("原落款日期"),
                "批准日期": row.get("批准日期"),
                "小班": row.get("小班"),
                "环节": row.get("环节"),
                "状态": row.get("状态"),
            })
        return result
