"""人工研判领域服务：字段、状态和动作来自业务配置，撤回动作接入维修签收联动。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "研判"
    OPERATION_TERM = "研判确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["研判编号", "原预测项", "研判意见", "最终结论", "负责人", "附注"]
    EXTRA_FIELDS = ["预测编号", "prediction_id", "round", "kind", "签发时间", "联动场景"]
    REQUIRED_FIELDS = ["研判编号", "原预测项", "研判意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"研判确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def run_action(self, entry_id: int, action: str):
        # 「撤回记录」是本次联动的起点：固化签发结论与模型原始判断，并驱动维修分流。
        if action == "撤回记录":
            from app.services import linkage
            outcome = linkage.withdraw_review(entry_id)
            return (outcome.get("review") if outcome["ok"] else None), outcome["message"]
        return super().run_action(entry_id, action)

    def after_action(self, entry, action):
        # 普通确认/提交时补一个签发时间，供后续快照核对。
        if action in ("研判确认", "提交确认") and not entry.get("签发时间"):
            from app.services.linkage import now_text
            entry["签发时间"] = now_text()
