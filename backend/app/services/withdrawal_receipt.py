"""撤回复核回执领域服务：维修签收在研判撤回后的复核凭证。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class WithdrawalReceiptService(BaseModuleService):
    MODULE = "withdrawal_receipt"
    ENTITY = "撤回复核回执"
    OPERATION_TERM = "撤回复核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "回执编号", "研判编号", "预测编号", "维修记录编号",
        "原研判结论", "原模型判断", "签收处置", "签收人", "签收时间", "复核结论",
    ]
    REQUIRED_FIELDS = ["回执编号", "研判编号", "维修记录编号"]
    EXTRA_FIELDS = [
        "review_id", "prediction_id", "repair_id", "kind", "撤回信息",
        "预测证据", "模型版本", "研判意见", "签收快照", "分流编码",
        "复核人", "复核时间", "复核意见", "联动场景",
    ]
    STATUS_ORDER = ["待复核", "复核完成", "已作废"]
    ACTION_RULES = {"完成撤回复核": "复核完成", "作废回执": "已作废"}
    NEGATIVE_ACTIONS = ["作废回执"]

    def run_action(self, entry_id: int, action: str):
        if action == "完成撤回复核":
            from app.services import linkage
            # 通用动作入口不带复核意见，使用回执关联的模型原始判断作为默认复核结论。
            outcome = linkage.complete_receipt(entry_id)
            return (outcome.get("receipt") if outcome["ok"] else None), outcome["message"]
        if action == "作废回执":
            entry, message = super().run_action(entry_id, action)
            return entry, message
        return super().run_action(entry_id, action)
