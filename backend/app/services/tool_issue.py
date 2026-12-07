"""工具领用记录领域服务：领用/撤销动作接入撤回联动编排，依据快照不可变。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ToolIssueService(BaseModuleService):
    MODULE = "tool_issue"
    ENTITY = "工具领用"
    OPERATION_TERM = "工具领用"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "领用编号", "维修记录编号", "研判编号", "预测编号",
        "工具名称", "工具类别", "领用数量", "领用人", "领用时间", "领用依据",
    ]
    REQUIRED_FIELDS = ["领用编号", "维修记录编号", "工具名称"]
    EXTRA_FIELDS = [
        "repair_id", "review_id", "prediction_id", "拆机申请编号",
        "依据快照", "撤销信息", "联动场景",
    ]
    STATUS_ORDER = ["待领用", "已领用", "已撤销"]
    ACTION_RULES = {"领取工具": "已领用", "撤销领用": "已撤销"}
    NEGATIVE_ACTIONS = ["撤销领用"]

    def run_action(self, entry_id: int, action: str):
        # 撤销/领取都要维护依据快照与跨模块分流，交给联动编排统一事务处理。
        if action == "撤销领用":
            from app.services import linkage
            outcome = linkage.revoke_tool_issue(entry_id)
            return (outcome.get("issue") if outcome["ok"] else None), outcome["message"]
        if action == "领取工具":
            from app.services import linkage
            outcome = linkage.claim_tool_issue(entry_id)
            return (outcome.get("issue") if outcome["ok"] else None), outcome["message"]
        return super().run_action(entry_id, action)
