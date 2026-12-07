"""维修记录领域服务：维修签收受研判撤回联动闸门约束，回执闭环后才唯一生效。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RepairLogService(BaseModuleService):
    MODULE = "repair_log"
    ENTITY = "维修记录"
    OPERATION_TERM = "维修确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "故障类型", "报修时间", "处置状态", "负责人", "附注"]
    EXTRA_FIELDS = [
        "预测编号", "prediction_id", "研判编号", "review_id", "报修设备",
        "拆机申请编号", "受理状态", "受理时间", "受理人", "签收状态",
        "签收时间", "签收人", "回执编号", "receipt_id", "复核结论",
        "link_state", "联动场景",
    ]
    REQUIRED_FIELDS = ["记录编号", "故障类型", "报修时间"]
    # 「复查中」是研判撤回后原签收进入撤回复核的中间态，回执复核完成后转「已确认」。
    STATUS_ORDER = ["草稿", "待确认", "复查中", "已确认", "已撤回"]
    ACTION_RULES = {
        "维修确认": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(self, entry_id: int, action: str):
        # 最终维修签收走联动闸门：撤回研判下可能转入复查回执或被要求先撤销领用/补复核。
        if action == "维修确认":
            from app.services import linkage
            outcome = linkage.signoff_repair(entry_id)
            return (outcome.get("repair") if outcome["ok"] else None), outcome["message"]
        return super().run_action(entry_id, action)

    def after_action(self, entry, action):
        if action == "撤回记录":
            from app.services.linkage import now_text
            entry["撤回信息"] = {
                "撤回时间": now_text(),
                "原因": entry.get("撤回原因") or "值班员关闭原维修签收/原受理记录",
            }
            entry["link_state"] = "原维修记录已撤回关闭"
        if action == "提交确认" and not entry.get("受理时间"):
            from app.services.linkage import now_text
            entry["受理时间"] = now_text()
