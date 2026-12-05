"""过火评估领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

复评确认入口接收恢复侧的代理签字依据：必须拿有效的代理委托来确认，
同一复评依据、同一审批环节只保留一份已生效结论；已经进入恢复审批下一步的
小班不能再被另一份委托重复确认。送件号可继续补交凭据，但送件本身只走一条路径。
"""
from __future__ import annotations

from typing import Any

from app.services import approval
from app.services.base import BaseModuleService
from app.store import store


class BurnAreaService(BaseModuleService):
    MODULE = "burn_area"
    ENTITY = "评估档案"
    OPERATION_TERM = "开始评估"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联火情", "过火面积", "林木损失", "经济损失", "生态影响", "评估人", "评估日期", "备注说明"]
    REQUIRED_FIELDS = ["关联火情", "过火面积", "林木损失"]
    STATUS_ORDER = ["待评估", "评估中", "已完成", "需复评"]
    ACTION_RULES = {
        "开始评估": "评估中",
        "完成评估": "已完成",
        "申请复评": "需复评",
        "复评确认": "待评估",
        "补交凭据": "需复评",
    }
    NEGATIVE_ACTIONS = []

    # ---- 复评确认 ----------------------------------------------------

    def run_action(self, entry_id: int, action: str,
                   context: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        if action == "复评确认":
            return self.confirm_review(entry_id, context or {})
        if action == "补交凭据":
            return self.resubmit(entry_id, context or {})
        return super().run_action(entry_id, action)

    def _context_for(self, entry: dict[str, Any],
                     context: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """定位评估对应的恢复方案与小班，并核对送件号是否属于本评估。"""
        plan = approval.linked_rehab_plan(entry, int(entry["id"]))
        if plan is None:
            return None, "该评估没有关联的恢复方案，无法接收恢复侧代理签字依据"
        tracts = approval.scope_list(plan.get("小班范围"))
        target = str(context.get("小班") or "").strip()
        if not target:
            if len(tracts) != 1:
                return None, (
                    "关联恢复方案包含多个小班（" + "、".join(tracts) +
                    "），请指明本次确认的小班"
                )
            target = tracts[0]
        if target not in tracts:
            return None, f"小班「{target}」不属于关联恢复方案「{plan.get('恢复区域')}」"

        code = str(context.get("送件号") or "").strip()
        if code:
            delivery = approval.find_delivery(code, int(entry["id"]), tract=target)
            if delivery is None:
                delivery = approval.find_delivery(code, int(entry["id"]))
            if delivery is None:
                return None, f"送件号 {code} 没有登记在本评估「{target}」小班的恢复环节"
            if delivery.get("小班") != target:
                return None, (
                    f"送件号 {code} 属于「{delivery.get('小班')}」，"
                    f"不能用来确认「{target}」"
                )

        stage = approval.REVIEW_STAGE
        plan_approval = approval.effective_rehab_approvals(int(plan["id"]), target)
        if plan_approval:
            done = plan_approval[0]
            return None, (
                f"「{target}」已由有权代理 {done.get('实际代理人')} 办理恢复审批"
                f"（委托 {done.get('委托编号')}），复评结论已生效，不能再重复确认"
            )
        if approval.effective_determinations(int(entry["id"]), stage, target):
            return None, (
                f"评估 {entry['id']} 在「{stage}」已有生效复评代理结论，"
                "同一复评依据同一审批环节只能保有一份"
            )
        return {
            "plan": plan, "tract": target, "delivery": code or None,
        }, None

    def confirm_review(self, entry_id: int,
                       context: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, approval.DETERMINATION_MODULE,
                        approval.DELIVERY_MODULE) as buffers:
            entries = buffers[self.MODULE]
            entry = next((row for row in entries if row["id"] == entry_id), None)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

            located, error = self._context_for(entry, context)
            if error:
                return None, error
            assert located is not None
            target, plan = located["tract"], located["plan"]

            delegation, error = approval.resolve_delegation(
                context, target, approval.REVIEW_STAGE)
            if error:
                return None, error
            if entry.get("status") != "需复评":
                return None, (
                    f"评估档案当前状态为「{entry.get('status')}」，"
                    "只有「需复评」的评估可以复评确认"
                )

            delivery = None
            if located["delivery"]:
                delivery = approval.find_delivery(located["delivery"], entry_id, tract=target)
                if delivery is None:
                    delivery = approval.find_delivery(located["delivery"], entry_id)
            if delivery is not None and self._delivery_settled(delivery["送件号"]):
                return None, (
                    f"送件号 {delivery['送件号']} 已作为生效结论的依据，"
                    "送件本身不能重复让两位经办人批准"
                )
            if delivery is not None and not approval.credentials_complete(delivery):
                return None, (
                    f"送件号 {delivery['送件号']} 的现场凭据尚未补齐，"
                    f"当前凭据状态为「{delivery.get('凭据状态')}」，请先补交"
                )

            determination = self._determination(delegation, target, plan, entry, delivery)
            determination["id"] = max(
                (int(row.get("id", 0)) for row in buffers[approval.DETERMINATION_MODULE]),
                default=0,
            ) + 1
            buffers[approval.DETERMINATION_MODULE].append(determination)

            if delivery is not None:
                if not approval.credentials_complete(delivery):
                    delivery["凭据状态"] = (
                        f"{delivery.get('凭据状态')}、已补齐"
                        if delivery.get("凭据状态") else "已补齐"
                    )
                delivery["结论编号"] = determination["结论编号"]
                delivery["办理状态"] = "已办理"

            entry["status"] = "待评估"
            entry["pending"] = True
            return entry, (
                f"复评已由代理 {delegation.get('代理人')} 确认："
                f"小班「{target}」，原落款 {delegation.get('委托人')}"
                f"（{delegation.get('委托岗位')}）保留，可进入恢复审批下一步"
            )

    @staticmethod
    def _determination(delegation: dict[str, Any], tract: str,
                       plan: dict[str, Any], entry: dict[str, Any],
                       delivery: dict[str, Any] | None) -> dict[str, Any]:
        code = (
            f"FY-{plan['id']:02d}-{len(store.rows(approval.DETERMINATION_MODULE)) + 1:02d}"
        )
        return {
            "结论编号": code,
            "关联评估": entry["id"],
            "关联方案": plan["id"],
            "关联火情": entry.get("关联火情"),
            "小班": tract,
            "环节": approval.REVIEW_STAGE,
            "原落款人": delegation.get("委托人"),
            "原落款岗位": delegation.get("委托岗位"),
            "原落款日期": approval.today(),
            "实际代理人": delegation.get("代理人"),
            "代理人工号": delegation.get("代理人工号"),
            "代理岗位": delegation.get("委托岗位"),
            "委托编号": delegation.get("委托编号"),
            "送件号": delivery.get("送件号") if delivery else None,
            "确认日期": approval.today(),
            "状态": approval.ACTIVE,
        }

    # ---- 补交凭据 ----------------------------------------------------

    def resubmit(self, entry_id: int,
                 context: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """送件号允许负责的代理继续补交凭据，但不产生第二份结论。"""
        code = str(context.get("送件号") or "").strip()
        if not code:
            return None, "补交凭据必须提供送件号"
        agent = str(context.get("代理人") or "").strip()
        if not agent:
            return None, "补交凭据须用补交人本人身份办理"
        with store.edit(self.MODULE, approval.DELIVERY_MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            delivery = approval.find_delivery(code, entry_id)
            if delivery is None:
                return None, f"送件号 {code} 没有登记在本评估的复评送件中"
            sender = str(delivery.get("送件人") or "").strip()
            if sender != agent:
                return None, (
                    f"送件号 {code} 的送件人是 {sender}，{agent} 不是该送件的经办人，"
                    "不能代其补交凭据"
                )
            if approval.credentials_complete(delivery):
                return None, f"送件号 {code} 的现场凭据已补齐，无需重复补交"
            used = str(delivery.get("结论编号") or "")
            delivery["凭据状态"] = (
                f"{delivery.get('凭据状态')}、已补齐"
                if delivery.get("凭据状态") else "已补齐"
            )
            return entry, (
                f"送件号 {code} 的现场凭据已由 {sender} 补齐；"
                f"委托 {delivery.get('委托编号')} 如已失效仍不能用于批准"
                + (f"（该送件已入卷结论 {used}，补交不改变生效结论）" if used else "")
            )

    @staticmethod
    def _delivery_settled(code: str) -> bool:
        for module in (approval.DETERMINATION_MODULE, approval.REHAB_APPROVAL_MODULE):
            for row in store.rows(module):
                if row.get("送件号") == code and row.get("状态") == approval.ACTIVE:
                    return True
        return False

    # ---- 办理视图 ----------------------------------------------------

    def review_view(self, entry_id: int, tract: str | None = None) -> dict[str, Any] | None:
        """复评侧核对：小班是否已由有权代理办理、谁此刻能确认、哪份结论有效。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        plan = approval.linked_rehab_plan(entry, entry_id)
        tracts = approval.scope_list(plan.get("小班范围")) if plan else []
        target = (tract or "").strip()
        if not target:
            target = tracts[0] if len(tracts) == 1 else ""
        result: dict[str, Any] = {
            "评估": entry_id,
            "状态": entry.get("status"),
            "关联方案": plan.get("id") if plan else None,
            "小班范围": tracts,
            "小班": target,
            "环节": approval.REVIEW_STAGE,
            "当前可办理": [],
            "已生效结论": [],
            "恢复审批进展": [],
            "送件记录": [],
        }
        if not target:
            result["提示"] = "关联方案含多个小班，请分别核对"
            return result
        result["当前可办理"] = approval.current_operators(target, approval.REVIEW_STAGE)
        result["已生效结论"] = [
            {
                "结论编号": row.get("结论编号"),
                "实际代理人": row.get("实际代理人"),
                "原落款人": row.get("原落款人"),
                "原落款岗位": row.get("原落款岗位"),
                "委托编号": row.get("委托编号"),
                "送件号": row.get("送件号"),
                "小班": row.get("小班"),
                "环节": row.get("环节"),
                "状态": row.get("状态"),
            }
            for row in approval.effective_determinations(entry_id, tract=target or None)
        ]
        if plan is not None:
            result["恢复审批进展"] = [
                {
                    "实际代理人": row.get("实际代理人"),
                    "原落款人": row.get("原落款人"),
                    "原落款岗位": row.get("原落款岗位"),
                    "委托编号": row.get("委托编号"),
                    "送件号": row.get("送件号"),
                    "环节": row.get("环节"),
                }
                for row in approval.effective_rehab_approvals(int(plan["id"]), target)
            ]
        result["送件记录"] = [
            approval.delivery_view(row)
            for row in store.rows(approval.DELIVERY_MODULE)
            if row.get("关联评估") == entry_id
        ]
        return result
