"""撤回误结研判 → 维修签收联动领域编排。

跨模块状态流转只在这里编排（路由层不做业务判断）：

1. 研判「撤回记录」把已签发结论与模型原始判断固化为不可变快照，研判本身置为「已撤回」；
2. 对同一诊断链上在途的维修签收做分流研判：
   - 无结论专用领用阻隔：原受理仍可签收，生成「维修签收的撤回复核回执」并进入复查；
   - 存在凭撤回研判领用的专用工具：原签收受阻，先「撤销领用」；
   - 领用已撤销：待补一轮新研判，新维修确认领取新研判，原签收关闭；
3. 撤回复核闭环后回执与维修确认一同生效，同一诊断链只允许一份生效维修确认；
4. 工具领用及其依据快照在撤销后仍可回查；先于撤回完成的维修签收保留当时快照。

所有跨模块写入都在 ``store.edit_modules`` 的同一事务内完成。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any

from app.store import store

LINK_MODULES = [
    "prediction",
    "review",
    "repair_log",
    "tool_issue",
    "withdrawal_receipt",
    "audit",
]

# 不与某一故障结论强绑定的通用工具类别：这类领用不阻断原签收进入复查。
GENERIC_TOOL_CATEGORIES = {"通用", "通用工具", "通用拆机工具", "拆机通用工具", "通用机具"}

WITHDRAWN = "已撤回"
REPAIR_REREVIEW = "复查中"
RECEIPT_PENDING = "待复核"
RECEIPT_DONE = "复核完成"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# 查找与快照
# ---------------------------------------------------------------------------

def _find_by_id(rows: list[dict[str, Any]], entry_id: Any) -> dict[str, Any] | None:
    try:
        target = int(entry_id)
    except (TypeError, ValueError):
        target = None
    for row in rows:
        if target is not None and row.get("id") == target:
            return row
    return None


def find_review(key: Any) -> dict[str, Any] | None:
    rows = store.rows("review")
    row = _find_by_id(rows, key)
    if row:
        return row
    text = str(key)
    return next((r for r in rows if str(r.get("研判编号", "")) == text), None)


def find_repair(key: Any) -> dict[str, Any] | None:
    rows = store.rows("repair_log")
    row = _find_by_id(rows, key)
    if row:
        return row
    text = str(key)
    return next((r for r in rows if str(r.get("记录编号", "")) == text), None)


def find_prediction(key: Any) -> dict[str, Any] | None:
    rows = store.rows("prediction")
    row = _find_by_id(rows, key)
    if row:
        return row
    text = str(key)
    return next((r for r in rows if str(r.get("预测编号", "")) == text), None)


def find_tool_issue(key: Any) -> dict[str, Any] | None:
    rows = store.rows("tool_issue")
    row = _find_by_id(rows, key)
    if row:
        return row
    text = str(key)
    return next((r for r in rows if str(r.get("领用编号", "")) == text), None)


def find_receipt(key: Any) -> dict[str, Any] | None:
    rows = store.rows("withdrawal_receipt")
    row = _find_by_id(rows, key)
    if row:
        return row
    text = str(key)
    return next((r for r in rows if str(r.get("回执编号", "")) == text), None)


def chain_key_of_prediction(pred: dict[str, Any] | None) -> str:
    if not pred:
        return ""
    return str(pred.get("预测编号") or f"PRED-ID-{pred.get('id')}")


def chain_key_of_repair(rep: dict[str, Any]) -> str:
    return str(rep.get("预测编号") or f"PRED-ID-{rep.get('prediction_id') or rep.get('id')}")


def resolve_prediction_for(*, review: dict[str, Any] | None = None,
                            repair: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """按显式 prediction_id / 预测编号 解析模型原始预测。"""
    holder = review or repair or {}
    pid = holder.get("prediction_id")
    if pid is not None:
        pred = store.find("prediction", int(pid)) if str(pid).isdigit() else None
        if pred:
            return pred
    code = holder.get("预测编号")
    if code:
        return find_prediction(code)
    return None


def snapshot_prediction(pred: dict[str, Any] | None) -> dict[str, Any] | None:
    """模型原始判断快照：结论、置信度、模型版本与证据，撤回后不改写。"""
    if not pred:
        return None
    return {
        "预测编号": pred.get("预测编号"),
        "设备编号": pred.get("设备编号"),
        "模型版本": pred.get("模型版本") or pred.get("model_version") or "本地分类模型",
        "预测故障": pred.get("预测故障"),
        "置信度值": pred.get("置信度值"),
        "证据": deepcopy(pred.get("证据") or pred.get("evidence") or []),
        "快照时间": now_text(),
    }


def snapshot_review_issued(rev: dict[str, Any]) -> dict[str, Any]:
    """已签发研判结论快照：撤回只改状态，结论字段原样留档。"""
    return {
        "研判编号": rev.get("研判编号"),
        "原预测项": rev.get("原预测项"),
        "研判意见": rev.get("研判意见"),
        "最终结论": rev.get("最终结论"),
        "负责人": rev.get("负责人"),
        "附注": rev.get("附注"),
        "签发时间": rev.get("签发时间") or rev.get("确认时间"),
        "签发时状态": rev.get("status"),
        "快照时间": now_text(),
    }


def snapshot_tool_issue(issue: dict[str, Any]) -> dict[str, Any]:
    return {
        "领用编号": issue.get("领用编号"),
        "维修记录编号": issue.get("维修记录编号"),
        "研判编号": issue.get("研判编号"),
        "预测编号": issue.get("预测编号"),
        "工具名称": issue.get("工具名称"),
        "工具类别": issue.get("工具类别"),
        "领用数量": issue.get("领用数量"),
        "领用人": issue.get("领用人"),
        "领用时间": issue.get("领用时间"),
        "领用依据": issue.get("领用依据"),
        "依据快照": deepcopy(issue.get("依据快照") or {}),
        "状态": issue.get("status"),
    }


def append_audit(audit_rows: list[dict[str, Any]], event: str, summary: str,
                 *, chain_key: str = "", model_version: str = "") -> dict[str, Any]:
    next_id = max((int(r.get("id", 0)) for r in audit_rows), default=0) + 1
    row = {
        "id": next_id,
        "status": "已确认",
        "pending": False,
        "abnormal": event in {"REVIEW_WITHDRAW", "SIGNOFF_BLOCKED", "TOOL_REVOKED"},
        "审计编号": f"AUDIT-LINK-{next_id:04d}",
        "诊断时间": now_text(),
        "模型版本": model_version or "联动编排",
        "诊断摘要": f"[{event}] {summary}",
        "负责人": "撤回复核联动",
        "附注": chain_key,
        "event": event,
        "chain_key": chain_key,
    }
    audit_rows.append(row)
    return row


# ---------------------------------------------------------------------------
# 分流研判（纯读取规则，事务内外均可调用）
# ---------------------------------------------------------------------------

def _linked_review(rep: dict[str, Any], reviews: list[dict[str, Any]]) -> dict[str, Any] | None:
    rid = rep.get("review_id")
    if rid is not None:
        row = _find_by_id(reviews, rid)
        if row:
            return row
    code = rep.get("研判编号")
    if code:
        return next((r for r in reviews if str(r.get("研判编号")) == str(code)), None)
    return None


def _same_repair(issue: dict[str, Any], rep: dict[str, Any]) -> bool:
    if issue.get("repair_id") is not None and rep.get("id") is not None:
        if int(issue["repair_id"]) == int(rep["id"]):
            return True
    return bool(issue.get("维修记录编号") and issue.get("维修记录编号") == rep.get("记录编号"))


def _issue_tied_to_review(issue: dict[str, Any], rev: dict[str, Any]) -> bool:
    if issue.get("review_id") is not None and rev.get("id") is not None:
        if int(issue["review_id"]) == int(rev["id"]):
            return True
    return bool(issue.get("研判编号") and issue.get("研判编号") == rev.get("研判编号"))


def _is_generic_category(issue: dict[str, Any]) -> bool:
    return str(issue.get("工具类别") or "").strip() in GENERIC_TOOL_CATEGORIES


def evaluate_gate(rep: dict[str, Any]) -> dict[str, Any]:
    """判断一条在途维修在关联研判撤回后应走哪条签收路径。"""
    reviews = store.rows("review")
    issues = store.rows("tool_issue")
    receipts = store.rows("withdrawal_receipt")

    if rep.get("status") == "已确认":
        return {
            "code": "SIGNED_EFFECTIVE", "branch": "DONE", "allowed": False,
            "state": "维修已签收生效",
            "message": "该维修已完成签收确认，当时使用的研判与模型结论已固化留档，无需重复签收。",
            "blocking_tool_issues": [],
        }
    if rep.get("status") == "已撤回":
        return {
            "code": "REPAIR_CLOSED", "branch": "CLOSED", "allowed": False,
            "state": "原维修已撤回关闭",
            "message": "该维修记录已撤回关闭；补复核完成后请以新的维修确认领取新一轮研判。",
            "blocking_tool_issues": [],
        }

    rev = _linked_review(rep, reviews)
    if rev is None or rev.get("status") != WITHDRAWN:
        return {
            "code": "NORMAL", "branch": "NORMAL", "allowed": True,
            "state": "关联研判有效，正常签收",
            "message": "关联研判处于有效签发状态，可直接提交维修签收并固化当时结论。",
            "blocking_tool_issues": [],
        }

    active_issues = [
        t for t in issues
        if _same_repair(t, rep) and t.get("status") == "已领用" and _issue_tied_to_review(t, rev)
    ]
    blocking = [t for t in active_issues if not _is_generic_category(t)]
    if blocking:
        codes = "、".join(str(t.get("领用编号")) for t in blocking)
        return {
            "code": "NEED_REVOKE_COLLECTION",
            "branch": "B_REVOKE_ISSUE_FIRST",
            "allowed": False,
            "state": "原签收受阻：先撤销工具领用",
            "message": (
                f"该维修已有 {len(blocking)} 笔凭撤回研判「{rev.get('最终结论')}」领用的专用工具"
                f"（{codes}）。原签收不能直接进入复查：请先撤销领用并回查领取依据，"
                "再补一轮研判复核后发起新的维修确认。"
            ),
            "blocking_tool_issues": [snapshot_tool_issue(t) for t in blocking],
        }

    revoked_issues = [
        t for t in issues
        if _same_repair(t, rep) and t.get("status") == "已撤销" and _issue_tied_to_review(t, rev)
    ]
    if revoked_issues:
        codes = "、".join(str(t.get("领用编号")) for t in revoked_issues)
        return {
            "code": "NEED_NEW_REVIEW_ROUND",
            "branch": "B_WAIT_NEW_ROUND",
            "allowed": False,
            "state": "领用已撤销：待补一轮复核",
            "message": (
                f"领用（{codes}）已撤销，领取记录与依据仍可回查。请先对同一预测发起并确认新一轮研判，"
                "再以新的维修确认领取新研判；原签收不再提交。"
            ),
            "blocking_tool_issues": [snapshot_tool_issue(t) for t in revoked_issues],
        }

    pending = next(
        (r for r in receipts
         if (r.get("repair_id") == rep.get("id") or r.get("维修记录编号") == rep.get("记录编号"))
         and r.get("status") == RECEIPT_PENDING),
        None,
    )
    if pending:
        return {
            "code": "REREVIEW_PENDING",
            "branch": "A_REREVIEW_PENDING",
            "allowed": False,
            "state": "已进入撤回复核复查",
            "message": f"原签收已生成撤回复核回执 {pending.get('回执编号')}，请完成撤回复核后维修确认生效。",
            "blocking_tool_issues": [],
            "receipt": pending,
        }

    # 撤回完成后才新发起的维修记录没有「撤回时在途」标记，不得领取原研判。
    if not rep.get("撤回时在途") and rep.get("status") != REPAIR_REREVIEW:
        return {
            "code": "WITHDRAWN_REVIEW_NOT_CLAIMABLE",
            "branch": "C_NEW_CLAIM_DENIED",
            "allowed": False,
            "state": "原研判已撤回，新维修确认不能领取",
            "message": (
                f"关联研判 {rev.get('研判编号')} 已撤回，撤回后新发起的维修确认不能再领取该原研判；"
                "请先对同一预测完成新一轮研判并确认，再将维修关联到新研判提交签收。"
            ),
            "blocking_tool_issues": [],
        }

    return {
        "code": "ALLOW_ORIGINAL_SIGNOFF",
        "branch": "A_SIGNOFF_INTO_REREVIEW",
        "allowed": True,
        "state": "原受理仍有效：签收并进入复查",
        "message": (
            "未发现凭撤回结论领用的专用工具阻隔，原受理仍允许签收；"
            "提交后将生成维修签收的撤回复核回执，维修转入复查，复核闭环后确认生效。"
        ),
        "blocking_tool_issues": [],
    }


# ---------------------------------------------------------------------------
# 研判撤回联动
# ---------------------------------------------------------------------------

def withdraw_review(review_id: Any, operator: str | None = None,
                    reason: str | None = None) -> dict[str, Any]:
    with store.edit_modules(LINK_MODULES) as bundles:
        reviews = bundles["review"]
        rev = _find_by_id(reviews, review_id)
        if rev is None:
            return {"ok": False, "message": f"研判 {review_id} 不存在或已归档"}

        if rev.get("status") == WITHDRAWN:
            return {
                "ok": True,
                "message": f"研判 {rev.get('研判编号')} 已撤回，签发快照与联动回执保持不变",
                "review": deepcopy(rev),
                "gate": None,
            }

        pred = resolve_prediction_for(review=rev)
        pred_snap = snapshot_prediction(pred)
        issued_snap = snapshot_review_issued(rev)
        stamp = {
            "撤回时间": now_text(),
            "撤回人": operator or rev.get("负责人") or "研判工程师",
            "撤回原因": reason or "撤回误结研判：签发结论与模型原始判断及证据不一致，启动维修签收联动复核",
            "撤回前状态": rev.get("status"),
            "签发快照": issued_snap,
            "模型原始判断快照": pred_snap,
        }
        rev["withdrawal"] = stamp
        rev["撤回时间"] = stamp["撤回时间"]
        rev["撤回人"] = stamp["撤回人"]
        rev["撤回原因"] = stamp["撤回原因"]
        rev["status"] = WITHDRAWN
        rev["pending"] = False
        rev["abnormal"] = True

        chain_key = chain_key_of_prediction(pred) or str(rev.get("预测编号") or rev.get("研判编号"))
        linked_repairs: list[dict[str, Any]] = []
        branch_counts = {"A_SIGNOFF_INTO_REREVIEW": 0, "B_REVOKE_ISSUE_FIRST": 0,
                         "B_WAIT_NEW_ROUND": 0, "DONE": 0, "NORMAL": 0}
        for rep in bundles["repair_log"]:
            same_chain = chain_key_of_repair(rep) == chain_key or (
                rev.get("研判编号") and rep.get("研判编号") == rev.get("研判编号")
            ) or (
                rep.get("review_id") is not None and rev.get("id") is not None
                and int(rep["review_id"]) == int(rev["id"])
            )
            if not same_chain:
                continue
            linked_repairs.append(rep)
            # 标记该维修是撤回发生时已存在的在途受理，区别于撤回后新发起的确认。
            if rep.get("status") not in ("已确认", "已撤回"):
                rep["撤回时在途"] = True
                rep["撤回时状态"] = rep.get("status")
            gate = evaluate_gate(rep)
            branch_counts[gate["branch"]] = branch_counts.get(gate["branch"], 0) + 1
            rep["撤回联动"] = {
                "研判编号": rev.get("研判编号"),
                "撤回时间": stamp["撤回时间"],
                "分流编码": gate["code"],
                "分流": gate["branch"],
                "分流状态": gate["state"],
                "分流说明": gate["message"],
                "blocking_tool_issues": [t.get("领用编号") for t in gate.get("blocking_tool_issues", [])],
                "评估时间": now_text(),
            }
            if rep.get("status") == "已确认":
                rep["link_state"] = "已签收-撤回后凭证留存"
                rep["撤回后通知"] = {
                    "撤回时间": stamp["撤回时间"],
                    "研判编号": rev.get("研判编号"),
                    "说明": "维修签收先于研判撤回，签收时固化的研判与模型结论快照继续有效、可核对",
                }
            elif rep.get("status") != REPAIR_REREVIEW:
                rep["link_state"] = gate["state"]

        summary = (
            f"研判 {rev.get('研判编号')} 已撤回（误结联动）：已签发结论「{rev.get('最终结论')}」"
            f"与模型原始判断「{(pred_snap or {}).get('预测故障', '未关联预测')}」及证据已固化可核对；"
            f"同链维修 {len(linked_repairs)} 条——"
            f"{branch_counts['B_REVOKE_ISSUE_FIRST']} 条需先撤销领用，"
            f"{branch_counts['A_SIGNOFF_INTO_REREVIEW']} 条可原签收进入复查，"
            f"{branch_counts['DONE']} 条已签收留存凭证。"
        )
        append_audit(
            bundles["audit"], "REVIEW_WITHDRAW", summary,
            chain_key=chain_key, model_version=(pred_snap or {}).get("模型版本", ""),
        )
        return {
            "ok": True,
            "message": summary,
            "review": deepcopy(rev),
            "chain_key": chain_key,
            "prediction_snapshot": pred_snap,
            "linked_repairs": [
                {"id": r.get("id"), "记录编号": r.get("记录编号"),
                 "status": r.get("status"), "link_state": r.get("link_state")}
                for r in linked_repairs
            ],
        }


# ---------------------------------------------------------------------------
# 工具领用
# ---------------------------------------------------------------------------

def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(r.get("id", 0)) for r in rows), default=0) + 1


def _basis_snapshot(values: dict[str, Any]) -> dict[str, Any]:
    rev = None
    pred = None
    if values.get("review_id") is not None:
        rev = store.find("review", int(values["review_id"])) if str(values["review_id"]).isdigit() else find_review(values["review_id"])
    elif values.get("研判编号"):
        rev = find_review(values["研判编号"])
    if values.get("prediction_id") is not None:
        pred = store.find("prediction", int(values["prediction_id"])) if str(values["prediction_id"]).isdigit() else find_prediction(values["prediction_id"])
    elif values.get("预测编号"):
        pred = find_prediction(values["预测编号"])
    if pred is None and rev is not None:
        pred = resolve_prediction_for(review=rev)
    return {
        "依据类型": "研判签发结论 + 模型原始预测",
        "研判编号": (rev or {}).get("研判编号") or values.get("研判编号"),
        "研判结论": (rev or {}).get("最终结论") or values.get("依据结论"),
        "研判意见": (rev or {}).get("研判意见"),
        "研判当时状态": (rev or {}).get("status"),
        "预测编号": (pred or {}).get("预测编号") or values.get("预测编号"),
        "模型判断": (pred or {}).get("预测故障"),
        "模型置信度": (pred or {}).get("置信度值"),
        "模型版本": (pred or {}).get("模型版本"),
        "预测证据": deepcopy((pred or {}).get("证据") or []),
        "拆机申请编号": values.get("拆机申请编号"),
        "固化时间": now_text(),
    }


def create_tool_issue(values: dict[str, Any], operator: str | None = None) -> dict[str, Any]:
    required = ["领用编号", "维修记录编号", "工具名称"]
    missing = [f for f in required if not str(values.get(f) or "").strip()]
    if missing:
        return {"ok": False, "message": f"缺少必填字段：{'、'.join(missing)}"}
    with store.edit_modules(["tool_issue", "repair_log", "audit"]) as bundles:
        issues = bundles["tool_issue"]
        if any(str(t.get("领用编号")) == str(values["领用编号"]) for t in issues):
            return {"ok": False, "message": f"领用编号 {values['领用编号']} 已存在"}
        rep = None
        if values.get("repair_id") is not None:
            rep = _find_by_id(bundles["repair_log"], values["repair_id"])
        if rep is None:
            rep = next((r for r in bundles["repair_log"]
                        if r.get("记录编号") == values.get("维修记录编号")), None)
        issue = {
            "id": _next_id(issues),
            "status": "已领用",
            "pending": False,
            "abnormal": False,
            "领用编号": str(values["领用编号"]).strip(),
            "维修记录编号": str(values.get("维修记录编号") or "").strip(),
            "研判编号": values.get("研判编号") or (rep or {}).get("研判编号") or "",
            "预测编号": values.get("预测编号") or (rep or {}).get("预测编号") or "",
            "工具名称": str(values["工具名称"]).strip(),
            "工具类别": values.get("工具类别") or "通用",
            "领用数量": values.get("领用数量") or "1",
            "领用人": values.get("领用人") or operator or (rep or {}).get("负责人") or "维修人员",
            "领用时间": values.get("领用时间") or now_text(),
            "领用依据": values.get("领用依据") or (
                f"凭拆机申请 {values.get('拆机申请编号') or (rep or {}).get('拆机申请编号') or '—'} "
                f"与研判 {values.get('研判编号') or (rep or {}).get('研判编号') or '—'} 领用"
            ),
            "负责人": values.get("负责人") or values.get("领用人") or operator or "维修人员",
            "附注": values.get("附注") or "",
            "repair_id": (rep or {}).get("id") or values.get("repair_id"),
            "review_id": values.get("review_id") or (rep or {}).get("review_id"),
            "prediction_id": values.get("prediction_id") or (rep or {}).get("prediction_id"),
            "拆机申请编号": values.get("拆机申请编号") or (rep or {}).get("拆机申请编号"),
        }
        issue["依据快照"] = _basis_snapshot(issue)
        issues.append(issue)
        append_audit(
            bundles["audit"], "TOOL_CLAIMED",
            f"工具领用 {issue['领用编号']}：{issue['工具名称']}（{issue['工具类别']}）"
            f"由 {issue['领用人']} 凭 {issue['领用依据']} 领取",
            chain_key=issue["预测编号"],
        )
        return {"ok": True, "message": f"工具领用 {issue['领用编号']} 已登记并固化领取依据",
                "issue": deepcopy(issue)}


def claim_tool_issue(issue_id: Any, operator: str | None = None) -> dict[str, Any]:
    with store.edit_modules(["tool_issue", "audit"]) as bundles:
        issue = _find_by_id(bundles["tool_issue"], issue_id)
        if issue is None:
            return {"ok": False, "message": f"工具领用记录 {issue_id} 不存在"}
        if issue.get("status") == "已领用":
            return {"ok": True, "message": f"领用 {issue.get('领用编号')} 已是已领用状态",
                    "issue": deepcopy(issue)}
        issue["status"] = "已领用"
        issue["pending"] = False
        issue["abnormal"] = False
        issue.setdefault("领用时间", now_text())
        if not issue.get("依据快照"):
            issue["依据快照"] = _basis_snapshot(issue)
        append_audit(bundles["audit"], "TOOL_CLAIMED",
                     f"工具领用 {issue.get('领用编号')} 确认出库：{issue.get('工具名称')}",
                     chain_key=str(issue.get("预测编号", "")))
        return {"ok": True, "message": f"工具领用 {issue.get('领用编号')} 已确认领取，依据已留档",
                "issue": deepcopy(issue)}


def revoke_tool_issue(issue_id: Any, operator: str | None = None,
                       reason: str | None = None) -> dict[str, Any]:
    with store.edit_modules(["tool_issue", "repair_log", "audit"]) as bundles:
        issue = _find_by_id(bundles["tool_issue"], issue_id)
        if issue is None:
            return {"ok": False, "message": f"工具领用记录 {issue_id} 不存在"}
        if issue.get("status") == "已撤销":
            return {"ok": True, "message": f"领用 {issue.get('领用编号')} 已撤销，领取记录与依据仍可回查",
                    "issue": deepcopy(issue), "gate": None}
        if issue.get("status") != "已领用":
            return {"ok": False,
                    "message": f"工具领用 {issue.get('领用编号')} 当前为「{issue.get('status')}」，仅已领用记录可撤销"}

        # 撤销前再次固化依据，确保撤销后仍能回查那次领取及其依据。
        issue["依据快照"] = issue.get("依据快照") or _basis_snapshot(issue)
        issue["撤销信息"] = {
            "撤销时间": now_text(),
            "撤销人": operator or issue.get("领用人") or "值班员",
            "撤销原因": reason or "关联研判已撤回，专用工具领用依据失效，撤销领用并退库",
            "撤销前状态": "已领用",
        }
        issue["status"] = "已撤销"
        issue["pending"] = False
        issue["abnormal"] = True

        rep = None
        if issue.get("repair_id") is not None:
            rep = _find_by_id(bundles["repair_log"], issue["repair_id"])
        if rep is None and issue.get("维修记录编号"):
            rep = next((r for r in bundles["repair_log"]
                        if r.get("记录编号") == issue.get("维修记录编号")), None)
        gate = None
        if rep is not None:
            gate = evaluate_gate(rep)
            rep["撤回联动"] = {
                "研判编号": issue.get("研判编号"),
                "分流编码": gate["code"],
                "分流": gate["branch"],
                "分流状态": gate["state"],
                "分流说明": gate["message"],
                "blocking_tool_issues": [],
                "评估时间": now_text(),
                "关联撤销领用": issue.get("领用编号"),
            }
            rep["link_state"] = gate["state"]

        append_audit(
            bundles["audit"], "TOOL_REVOKED",
            f"撤销工具领用 {issue.get('领用编号')}（{issue.get('工具名称')}）：{issue['撤销信息']['撤销原因']}",
            chain_key=str(issue.get("预测编号", "")),
        )
        return {
            "ok": True,
            "message": f"工具领用 {issue.get('领用编号')} 已撤销；领取记录与依据快照保留可回查。"
                       + (f"当前维修分流：{gate['state']}" if gate else ""),
            "issue": deepcopy(issue),
            "gate": gate,
        }


# ---------------------------------------------------------------------------
# 维修签收（含撤回后分流）
# ---------------------------------------------------------------------------

def _effective_conflict(bundles: dict[str, list[dict[str, Any]]], rep: dict[str, Any]) -> dict[str, Any] | None:
    key = chain_key_of_repair(rep)
    for other in bundles["repair_log"]:
        if other.get("id") == rep.get("id"):
            continue
        if chain_key_of_repair(other) != key:
            continue
        if other.get("status") == "已确认":
            return other
    return None


def _stamp_signoff_snapshot(rep: dict[str, Any], operator: str | None, remark: str | None,
                             bundles: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    rev = _linked_review(rep, bundles["review"])
    pred = resolve_prediction_for(review=rev, repair=rep)
    issues = [snapshot_tool_issue(t) for t in bundles["tool_issue"] if _same_repair(t, rep)]
    snapshot = {
        "签收时间": now_text(),
        "签收人": operator or rep.get("负责人") or "维修值班员",
        "签收处置": rep.get("处置状态"),
        "签收备注": remark or "",
        "研判快照": snapshot_review_issued(rev) if rev else None,
        "研判当时状态": (rev or {}).get("status"),
        "模型预测快照": snapshot_prediction(pred),
        "当时领用": issues,
    }
    rep["签收快照"] = snapshot
    rep["签收时间"] = snapshot["签收时间"]
    rep["签收人"] = snapshot["签收人"]
    return snapshot


def _create_receipt(bundles, rep: dict[str, Any], gate: dict[str, Any],
                    snapshot: dict[str, Any]) -> dict[str, Any]:
    receipts = bundles["withdrawal_receipt"]
    rev = _linked_review(rep, bundles["review"]) or {}
    pred = resolve_prediction_for(review=rev, repair=rep) or {}
    receipt_id = _next_id(receipts)
    stamp = rev.get("withdrawal") or {}
    receipt_code = f"RCPT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{receipt_id:03d}"
    receipt = {
        "id": receipt_id,
        "status": RECEIPT_PENDING,
        "pending": True,
        "abnormal": False,
        "回执编号": receipt_code,
        "研判编号": rep.get("研判编号") or rev.get("研判编号") or "",
        "预测编号": rep.get("预测编号") or pred.get("预测编号") or "",
        "维修记录编号": rep.get("记录编号"),
        "原研判结论": rev.get("最终结论") or stamp.get("签发快照", {}).get("最终结论") or "",
        "原模型判断": pred.get("预测故障") or stamp.get("模型原始判断快照", {}).get("预测故障") or "",
        "签收处置": rep.get("处置状态") or "",
        "签收人": snapshot["签收人"],
        "签收时间": snapshot["签收时间"],
        "复核结论": "",
        "负责人": snapshot["签收人"],
        "附注": "研判撤回后的维修签收撤回复核回执",
        "kind": "ORIGINAL_SIGNOFF_REREVIEW",
        "review_id": rep.get("review_id") or rev.get("id"),
        "prediction_id": rep.get("prediction_id") or pred.get("id"),
        "repair_id": rep["id"],
        "撤回信息": deepcopy(stamp),
        "预测证据": deepcopy(pred.get("证据") or stamp.get("模型原始判断快照", {}).get("证据") or []),
        "模型版本": pred.get("模型版本") or stamp.get("模型原始判断快照", {}).get("模型版本") or "",
        "研判意见": rev.get("研判意见") or stamp.get("签发快照", {}).get("研判意见") or "",
        "签收快照": deepcopy(snapshot),
        "分流编码": gate.get("code"),
    }
    receipts.append(receipt)
    rep["回执编号"] = receipt_code
    rep["receipt_id"] = receipt_id
    return receipt


def _create_new_round_receipt(
    bundles, rep: dict[str, Any], rev: dict[str, Any], pred: dict[str, Any],
    withdrawn_rev: dict[str, Any], snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Branch B 闭环凭证：撤销领用 + 补一轮研判后，新维修签收使用的撤回复核回执。

    回执直接随已确认的新一轮研判闭环，但仍关联原预测证据、原误结结论、
    当时（原受理）签收的处置以及被撤销的领用记录。
    """
    receipts = bundles["withdrawal_receipt"]
    key = chain_key_of_repair(rep)
    receipt_id = _next_id(receipts)
    receipt_code = f"RCPT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{receipt_id:03d}"
    stamp = withdrawn_rev.get("withdrawal") or {}
    original_rep = next(
        (r for r in bundles["repair_log"]
         if r.get("id") != rep.get("id") and chain_key_of_repair(r) == key and r.get("处置状态")),
        None,
    )
    revoked_issues = [
        snapshot_tool_issue(t) for t in bundles["tool_issue"]
        if t.get("预测编号") == key and t.get("status") == "已撤销"
    ]
    revoked_codes = "、".join(t.get("领用编号", "") for t in revoked_issues) or "无"
    final_conclusion = rev.get("最终结论") or pred.get("预测故障") or ""
    receipt = {
        "id": receipt_id,
        "status": RECEIPT_DONE,
        "pending": False,
        "abnormal": False,
        "回执编号": receipt_code,
        "研判编号": rev.get("研判编号") or "",
        "预测编号": key,
        "维修记录编号": rep.get("记录编号"),
        "原研判结论": withdrawn_rev.get("最终结论")
                      or stamp.get("签发快照", {}).get("最终结论") or "",
        "原模型判断": pred.get("预测故障")
                      or stamp.get("模型原始判断快照", {}).get("预测故障") or "",
        "签收处置": (original_rep or rep).get("处置状态") or "",
        "本次签收处置": rep.get("处置状态") or "",
        "签收人": snapshot["签收人"],
        "签收时间": snapshot["签收时间"],
        "复核结论": final_conclusion,
        "复核人": rev.get("负责人") or "撤回复核工程师",
        "复核时间": now_text(),
        "复核意见": (
            f"先撤销凭原误结研判领用的工具（{revoked_codes}，领取依据已回查留档），"
            f"再完成第 {rev.get('round') or 2} 轮研判 {rev.get('研判编号')} 并确认结论「{final_conclusion}」；"
            f"新维修 {rep.get('记录编号')} 据此签收，本回执关联原预测证据与原受理当时签收处置"
            f"「{(original_rep or rep).get('处置状态', '')}」。"
        ),
        "负责人": snapshot["签收人"],
        "附注": "撤销领用并补一轮复核后，新维修确认使用的撤回复核回执",
        "kind": "NEW_ROUND_AFTER_REVOCATION",
        "review_id": rev.get("id"),
        "prediction_id": pred.get("id"),
        "repair_id": rep["id"],
        "原始签收维修编号": (original_rep or {}).get("记录编号"),
        "撤销领用": revoked_issues,
        "撤回信息": deepcopy(stamp),
        "预测证据": deepcopy(pred.get("证据") or stamp.get("模型原始判断快照", {}).get("证据") or []),
        "模型版本": pred.get("模型版本") or stamp.get("模型原始判断快照", {}).get("模型版本") or "",
        "研判意见": rev.get("研判意见") or "",
        "原研判意见": withdrawn_rev.get("研判意见") or "",
        "签收快照": deepcopy(snapshot),
        "分流编码": "B_WAIT_NEW_ROUND",
    }
    receipts.append(receipt)
    rep["回执编号"] = receipt_code
    rep["receipt_id"] = receipt_id
    rep["复核结论"] = final_conclusion
    return receipt


def signoff_repair(repair_id: Any, operator: str | None = None,
                   remark: str | None = None) -> dict[str, Any]:
    with store.edit_modules(LINK_MODULES) as bundles:
        rep = _find_by_id(bundles["repair_log"], repair_id)
        if rep is None:
            return {"ok": False, "message": f"维修记录 {repair_id} 不存在或已归档"}

        if rep.get("status") == "已确认":
            return {
                "ok": True,
                "message": f"维修 {rep.get('记录编号')} 已签收确认，当时使用的研判与模型结论已固化，无需重复签收",
                "repair": deepcopy(rep),
                "gate": evaluate_gate(rep),
            }
        if rep.get("status") == "已撤回":
            gate = evaluate_gate(rep)
            return {"ok": False, "message": gate["message"], "repair": deepcopy(rep), "gate": gate}

        gate = evaluate_gate(rep)
        if not gate["allowed"]:
            rep["撤回联动"] = {
                "研判编号": rep.get("研判编号"),
                "分流编码": gate["code"], "分流": gate["branch"],
                "分流状态": gate["state"], "分流说明": gate["message"],
                "blocking_tool_issues": [t.get("领用编号") for t in gate.get("blocking_tool_issues", [])],
                "评估时间": now_text(),
            }
            rep["link_state"] = gate["state"]
            append_audit(
                bundles["audit"], "SIGNOFF_BLOCKED",
                f"维修 {rep.get('记录编号')} 提交原签收被分流拦截：{gate['state']}；{gate['message']}",
                chain_key=chain_key_of_repair(rep),
            )
            return {"ok": False, "message": gate["message"],
                    "repair": deepcopy(rep), "gate": gate}

        conflict = _effective_conflict(bundles, rep)
        if conflict is not None:
            msg = (f"同一故障 {chain_key_of_repair(rep)} 已有生效维修确认 "
                   f"{conflict.get('记录编号')}，不能产生两份互相冲突的维修确认")
            return {"ok": False, "message": msg, "repair": deepcopy(rep), "gate": gate}

        snapshot = _stamp_signoff_snapshot(rep, operator, remark, bundles)

        if gate["code"] == "ALLOW_ORIGINAL_SIGNOFF":
            receipt = _create_receipt(bundles, rep, gate, snapshot)
            rep["status"] = REPAIR_REREVIEW
            rep["pending"] = True
            rep["abnormal"] = False
            rep["link_state"] = "原签收已提交-撤回复核复查中"
            append_audit(
                bundles["audit"], "RECEIPT_ISSUED",
                f"维修 {rep.get('记录编号')} 原签收受理并转入复查，生成撤回复核回执 {receipt['回执编号']}"
                f"（关联 {receipt['原模型判断']} 证据与当时处置「{rep.get('处置状态')}」）",
                chain_key=chain_key_of_repair(rep),
                model_version=receipt.get("模型版本", ""),
            )
            return {
                "ok": True,
                "message": f"原签收已受理并进入撤回复核复查，回执 {receipt['回执编号']} 已生成；"
                           "复核闭环后该维修确认生效。",
                "repair": deepcopy(rep), "receipt": deepcopy(receipt), "gate": gate,
            }

        # NORMAL：关联研判仍有效（或本就没有撤回链），直接签收生效。
        rep["status"] = "已确认"
        rep["pending"] = False
        rep["abnormal"] = False
        rep["link_state"] = "维修签收生效"

        active_rev = _linked_review(rep, bundles["review"])
        active_pred = resolve_prediction_for(review=active_rev, repair=rep)
        chain_key = chain_key_of_repair(rep)
        withdrawn_rev = next(
            (r for r in bundles["review"]
             if r.get("status") == WITHDRAWN
             and (r.get("预测编号") == chain_key
                  or (rep.get("prediction_id") is not None
                      and r.get("prediction_id") == rep.get("prediction_id")))),
            None,
        )
        receipt = None
        if withdrawn_rev is not None and active_rev is not None and active_rev.get("status") != WITHDRAWN:
            # Branch B 闭环：本次签收领取的是补复核后的新一轮有效研判，
            # 但同一故障链上存在撤回记录，仍须出具使用撤回复核回执。
            receipt = _create_new_round_receipt(
                bundles, rep, active_rev, active_pred or {}, withdrawn_rev, snapshot
            )
            rep["link_state"] = "补一轮复核后签收-撤回复核回执闭环"
            append_audit(
                bundles["audit"], "REREVIEW_RECEIPT_CLOSED",
                f"维修 {rep.get('记录编号')} 领取第 {active_rev.get('round') or 1} 轮研判 "
                f"{active_rev.get('研判编号')} 签收，出具撤回复核回执 {receipt['回执编号']}，"
                f"关联原预测证据与原签收处置",
                chain_key=chain_key, model_version=receipt.get("模型版本", ""),
            )
        else:
            append_audit(
                bundles["audit"], "REPAIR_SIGNOFF",
                f"维修 {rep.get('记录编号')} 签收确认：处置「{rep.get('处置状态')}」；"
                f"依据研判 {rep.get('研判编号')} 与预测 {rep.get('预测编号')} 的快照已固化",
                chain_key=chain_key,
            )
        return {
            "ok": True,
            "message": f"维修 {rep.get('记录编号')} 已签收确认，当时使用的研判与模型结论已固化可核对"
                       + (f"；撤回复核回执 {receipt['回执编号']} 已闭环" if receipt else ""),
            "repair": deepcopy(rep), "receipt": deepcopy(receipt) if receipt else None, "gate": gate,
        }


def complete_receipt(receipt_id: Any, reviewer: str | None = None,
                     conclusion: str | None = None, opinion: str | None = None) -> dict[str, Any]:
    with store.edit_modules(LINK_MODULES) as bundles:
        receipt = _find_by_id(bundles["withdrawal_receipt"], receipt_id)
        if receipt is None:
            return {"ok": False, "message": f"撤回复核回执 {receipt_id} 不存在"}
        if receipt.get("status") == RECEIPT_DONE:
            return {"ok": True, "message": f"回执 {receipt.get('回执编号')} 已复核闭环",
                    "receipt": deepcopy(receipt)}
        if receipt.get("status") == "已作废":
            return {"ok": False, "message": f"回执 {receipt.get('回执编号')} 已作废，不能完成复核"}

        rep = _find_by_id(bundles["repair_log"], receipt.get("repair_id")) if receipt.get("repair_id") is not None else None
        if rep is None:
            rep = next((r for r in bundles["repair_log"]
                        if r.get("记录编号") == receipt.get("维修记录编号")), None)
        if rep is None:
            return {"ok": False, "message": "回执缺少关联维修记录，无法闭环"}

        key = str(receipt.get("预测编号") or chain_key_of_repair(rep))
        for other in bundles["repair_log"]:
            if other.get("id") == rep.get("id"):
                continue
            if chain_key_of_repair(other) == key and other.get("status") == "已确认":
                return {
                    "ok": False,
                    "message": f"同一故障已有生效维修确认 {other.get('记录编号')}，"
                               f"回执 {receipt.get('回执编号')} 不能再使 {rep.get('记录编号')} 生效",
                }

        final_conclusion = (conclusion or receipt.get("原模型判断") or "").strip()
        evidence = receipt.get("预测证据") or []
        default_opinion = (
            f"撤回复核：核对原模型预测证据 {len(evidence)} 项与被撤回签发结论「{receipt.get('原研判结论')}」，"
            f"确认按「{final_conclusion}」闭环；维修当时签收处置与领用依据已随回执留档。"
        )
        receipt["status"] = RECEIPT_DONE
        receipt["pending"] = False
        receipt["abnormal"] = False
        receipt["复核结论"] = final_conclusion
        receipt["复核人"] = reviewer or "撤回复核工程师"
        receipt["复核时间"] = now_text()
        receipt["复核意见"] = opinion or default_opinion

        rep["status"] = "已确认"
        rep["pending"] = False
        rep["abnormal"] = False
        rep["确认时间"] = receipt["复核时间"]
        rep["复核结论"] = final_conclusion
        rep["回执编号"] = receipt.get("回执编号")
        rep["link_state"] = "撤回复核完成-唯一维修确认生效"
        append_audit(
            bundles["audit"], "REREVIEW_COMPLETED",
            f"回执 {receipt.get('回执编号')} 复核完成，结论「{final_conclusion}」；"
            f"维修 {rep.get('记录编号')} 生效为同一故障唯一维修确认",
            chain_key=key, model_version=receipt.get("模型版本", ""),
        )
        return {
            "ok": True,
            "message": f"撤回复核回执 {receipt.get('回执编号')} 已闭环：维修 {rep.get('记录编号')} "
                       f"按复核结论「{final_conclusion}」签收生效，同一故障不存在冲突确认。",
            "receipt": deepcopy(receipt), "repair": deepcopy(rep),
        }


def create_review_round(values: dict[str, Any]) -> dict[str, Any]:
    """为同一预测发起补一轮研判（Branch B 撤销领用后的新研判）。"""
    required = ["研判编号", "原预测项", "研判意见"]
    missing = [f for f in required if not str(values.get(f) or "").strip()]
    if missing:
        return {"ok": False, "message": f"缺少必填字段：{'、'.join(missing)}"}
    with store.edit_modules(["review", "prediction", "audit"]) as bundles:
        reviews = bundles["review"]
        if any(r.get("研判编号") == str(values["研判编号"]) for r in reviews):
            return {"ok": False, "message": f"研判编号 {values['研判编号']} 已存在"}
        pred = None
        if values.get("prediction_id") is not None:
            pred = _find_by_id(bundles["prediction"], values["prediction_id"])
        if pred is None and values.get("预测编号"):
            pred = next((p for p in bundles["prediction"]
                         if p.get("预测编号") == values.get("预测编号")), None)
        round_no = int(values.get("round") or 0)
        if not round_no:
            existing = [r for r in reviews
                        if (pred and (r.get("prediction_id") == pred.get("id")
                                      or r.get("预测编号") == pred.get("预测编号")))
                        or r.get("预测编号") == values.get("预测编号")]
            round_no = len(existing) + 1
        rev = {
            "id": _next_id(reviews),
            "status": values.get("status") or "待确认",
            "pending": True,
            "abnormal": False,
            "研判编号": str(values["研判编号"]).strip(),
            "原预测项": str(values["原预测项"]).strip(),
            "研判意见": str(values["研判意见"]).strip(),
            "最终结论": values.get("最终结论") or (pred or {}).get("预测故障") or "",
            "负责人": values.get("负责人") or "研判工程师",
            "附注": values.get("附注") or "",
            "预测编号": values.get("预测编号") or (pred or {}).get("预测编号") or "",
            "prediction_id": values.get("prediction_id") or (pred or {}).get("id"),
            "round": round_no,
            "supersedes_withdrawn": values.get("supersedes_withdrawn") or "",
            "kind": "SUPPLEMENTARY_ROUND",
        }
        if rev["status"] == "已确认":
            rev["pending"] = False
            rev["签发时间"] = now_text()
        reviews.append(rev)
        append_audit(
            bundles["audit"], "REVIEW_ROUND_CREATED",
            f"针对预测 {rev['预测编号']} 发起第 {round_no} 轮补复核研判 {rev['研判编号']}："
            f"结论「{rev['最终结论']}」",
            chain_key=str(rev["预测编号"]), model_version=(pred or {}).get("模型版本", ""),
        )
        return {"ok": True, "message": f"补一轮研判 {rev['研判编号']} 已登记（第 {round_no} 轮），确认后可供新维修签收领取",
                "review": deepcopy(rev)}


# ---------------------------------------------------------------------------
# 链路查询（核对与工作台）
# ---------------------------------------------------------------------------

def _public_issue(t: dict[str, Any]) -> dict[str, Any]:
    return deepcopy(t)


def chain_view(key: str) -> dict[str, Any] | None:
    pred = find_prediction(key)
    if pred is None:
        # 也允许用研判/维修编号定位链
        rev = find_review(key)
        rep = find_repair(key)
        if rev is not None:
            pred = resolve_prediction_for(review=rev)
        elif rep is not None:
            pred = resolve_prediction_for(repair=rep)
    if pred is None:
        return None
    chain_key = chain_key_of_prediction(pred)
    reviews = [r for r in store.rows("review")
               if r.get("预测编号") == chain_key or r.get("prediction_id") == pred.get("id")]
    repairs = [r for r in store.rows("repair_log")
               if r.get("预测编号") == chain_key or r.get("prediction_id") == pred.get("id")]
    issues = [t for t in store.rows("tool_issue") if t.get("预测编号") == chain_key]
    receipts = [r for r in store.rows("withdrawal_receipt") if r.get("预测编号") == chain_key]
    events = [a for a in store.rows("audit") if a.get("chain_key") == chain_key]
    gate = None
    for rep in repairs:
        if rep.get("status") in ("待确认", REPAIR_REREVIEW, "草稿"):
            gate = evaluate_gate(rep)
            break
    return {
        "chain_key": chain_key,
        "prediction": deepcopy(pred),
        "prediction_snapshot": snapshot_prediction(pred),
        "reviews": [deepcopy(r) for r in sorted(reviews, key=lambda r: r.get("id", 0))],
        "repairs": [deepcopy(r) for r in sorted(repairs, key=lambda r: r.get("id", 0))],
        "tool_issues": [_public_issue(t) for t in sorted(issues, key=lambda t: t.get("id", 0))],
        "receipts": [deepcopy(r) for r in sorted(receipts, key=lambda r: r.get("id", 0))],
        "events": [deepcopy(a) for a in sorted(events, key=lambda a: a.get("id", 0))],
        "gate": gate,
    }


def list_chains() -> list[dict[str, Any]]:
    """列出含撤回复核联动内容的诊断链（剧情种子链 + 运行期产生撤回/领用/回执的链）。"""
    chain_keys: list[str] = []

    def add(key: str) -> None:
        if key and key not in chain_keys:
            chain_keys.append(key)

    for pred in store.rows("prediction"):
        if pred.get("联动场景"):
            add(chain_key_of_prediction(pred))
    for row in store.rows("review"):
        if row.get("withdrawal") and row.get("预测编号"):
            add(str(row["预测编号"]))
    for rcpt in store.rows("withdrawal_receipt"):
        add(str(rcpt.get("预测编号") or ""))
    for issue in store.rows("tool_issue"):
        add(str(issue.get("预测编号") or ""))
    chains = []
    for key in chain_keys:
        view = chain_view(key)
        if view:
            chains.append({
                "chain_key": view["chain_key"],
                "prediction_code": view["prediction"].get("预测编号"),
                "model_fault": view["prediction"].get("预测故障"),
                "confidence": view["prediction"].get("置信度值"),
                "device": view["prediction"].get("设备编号"),
                "review_count": len(view["reviews"]),
                "withdrawn": any(r.get("status") == WITHDRAWN for r in view["reviews"]),
                "repair_count": len(view["repairs"]),
                "issue_count": len(view["tool_issues"]),
                "active_issue_count": sum(1 for t in view["tool_issues"] if t.get("status") == "已领用"),
                "receipt_count": len(view["receipts"]),
                "gate_code": (view.get("gate") or {}).get("code"),
                "gate_state": (view.get("gate") or {}).get("state"),
            })
    return chains


def triage_repair(repair_id: Any) -> dict[str, Any] | None:
    rep = find_repair(repair_id)
    if rep is None:
        return None
    gate = evaluate_gate(rep)
    rev = _linked_review(rep, store.rows("review"))
    pred = resolve_prediction_for(review=rev, repair=rep)
    issues = [snapshot_tool_issue(t) for t in store.rows("tool_issue") if _same_repair(t, rep)]
    receipts = [deepcopy(r) for r in store.rows("withdrawal_receipt")
                if r.get("repair_id") == rep.get("id") or r.get("维修记录编号") == rep.get("记录编号")]
    return {
        "repair": deepcopy(rep),
        "review": deepcopy(rev) if rev else None,
        "prediction": deepcopy(pred) if pred else None,
        "prediction_snapshot": snapshot_prediction(pred),
        "gate": gate,
        "tool_issues": issues,
        "receipts": receipts,
    }
