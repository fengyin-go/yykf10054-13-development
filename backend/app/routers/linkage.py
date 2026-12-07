"""撤回误结研判联动接口：链路核对、分流研判、领用撤销、原签收与回执闭环。

路由层只做参数收发，业务规则全部在 ``app.services.linkage`` 与各模块服务中。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas import (
    LinkageActionPayload,
    ReceiptCompletePayload,
    ReviewRoundPayload,
    ToolIssueCreatePayload,
)
from app.services import linkage

router = APIRouter(prefix="/api/linkage", tags=["撤回复核联动"])


@router.get("/chains")
def list_chains() -> dict[str, object]:
    """列出所有含撤回联动内容的诊断链（轴承/电气样例链与运行期新建链）。"""
    chains = linkage.list_chains()
    return {"items": chains, "total": len(chains)}


@router.get("/chains/{key}")
def get_chain(key: str) -> dict[str, object]:
    """按预测编号（或研判/维修编号）回查整条链路：模型证据、各轮研判、维修、领用、回执、事件。"""
    view = linkage.chain_view(key)
    if view is None:
        raise HTTPException(status_code=404, detail=f"未找到诊断链：{key}")
    return view


@router.get("/repairs/{repair_id}/triage")
def repair_triage(repair_id: int) -> dict[str, object]:
    """维修详情的撤回分流研判：区分可签收进入复查 / 先撤销领用 / 待补一轮复核。"""
    view = linkage.triage_repair(repair_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"维修记录 {repair_id} 不存在")
    return view


@router.post("/reviews/{review_id}/withdraw")
def withdraw_review(review_id: int, payload: LinkageActionPayload) -> dict[str, object]:
    """撤回误结研判并触发维修签收联动（与通用动作「撤回记录」同一领域入口）。"""
    outcome = linkage.withdraw_review(review_id, payload.operator, payload.reason)
    if not outcome["ok"]:
        raise HTTPException(status_code=404, detail=outcome["message"])
    return outcome


@router.post("/tool-issues")
def create_tool_issue(payload: ToolIssueCreatePayload) -> dict[str, object]:
    """登记一笔工具领用并自动固化研判/模型依据快照（现场已领取场景）。"""
    outcome = linkage.create_tool_issue(payload.values, payload.operator)
    if not outcome["ok"]:
        return outcome
    return outcome


@router.post("/tool-issues/{issue_id}/claim")
def claim_tool_issue(issue_id: int, payload: LinkageActionPayload | None = None) -> dict[str, object]:
    """确认工具领取出库。"""
    operator = payload.operator if payload else None
    outcome = linkage.claim_tool_issue(issue_id, operator)
    return outcome


@router.post("/tool-issues/{issue_id}/revoke")
def revoke_tool_issue(issue_id: int, payload: LinkageActionPayload) -> dict[str, object]:
    """撤销工具领用；领取记录与依据快照保留，可供两种分流情况下回查。"""
    outcome = linkage.revoke_tool_issue(issue_id, payload.operator, payload.reason)
    if not outcome["ok"]:
        raise HTTPException(status_code=400, detail=outcome["message"])
    return outcome


@router.post("/repairs/{repair_id}/signoff")
def signoff_repair(repair_id: int, payload: LinkageActionPayload) -> dict[str, object]:
    """值班员继续提交原签收：按分流规则放行进入复查回执，或返回阻断闸门。"""
    return linkage.signoff_repair(repair_id, payload.operator, payload.remark)


@router.post("/receipts/{receipt_id}/complete")
def complete_receipt(receipt_id: int, payload: ReceiptCompletePayload) -> dict[str, object]:
    """工程师完成维修签收的撤回复核，回执闭环且唯一维修确认生效。"""
    outcome = linkage.complete_receipt(
        receipt_id, payload.reviewer, payload.conclusion, payload.opinion
    )
    if not outcome["ok"]:
        raise HTTPException(status_code=409, detail=outcome["message"])
    return outcome


@router.post("/review-rounds")
def create_review_round(payload: ReviewRoundPayload) -> dict[str, object]:
    """撤销领用后为同一预测发起补一轮研判。"""
    outcome = linkage.create_review_round(payload.values)
    if not outcome["ok"]:
        return outcome
    return outcome
