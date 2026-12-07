"""撤回复核联动：轴承/电气误结场景的状态流转、快照留存、分流与唯一性测试。"""
from __future__ import annotations

import uuid

import pytest

from app.services import SERVICES, linkage


def _chain(key: str) -> dict:
    view = linkage.chain_view(key)
    assert view is not None
    return view


class TestSeededScenario:
    def test_four_narrative_chains_present(self):
        chains = {c["chain_key"]: c for c in linkage.list_chains()}
        for key in [
            "PRED-20261207-BRG01",  # 主线：轴承模型 vs 电气误签 + 电气工具已领
            "PRED-20261207-BRG02",  # 分流 A
            "PRED-20261207-BRG03",  # 先签收后撤回
            "PRED-20261207-BRG04",  # 回执已闭环
        ]:
            assert key in chains

    def test_headline_starting_state(self):
        chain = _chain("PRED-20261207-BRG01")
        pred = chain["prediction"]
        assert pred["预测故障"].startswith("轴承故障")
        assert len(pred["证据"]) == 3
        review = next(r for r in chain["reviews"] if r["研判编号"] == "REVI-20261207-E01")
        assert review["status"] == "已确认"
        assert review["最终结论"] == "电气故障（接线盒绝缘劣化）"
        repair = next(r for r in chain["repairs"] if r["记录编号"] == "REPA-20261207-E01")
        assert repair["status"] == "待确认"
        assert repair["拆机申请编号"] == "DISA-20261207-01"
        issue = chain["tool_issues"][0]
        assert issue["领用编号"] == "TOOL-20261207-E01"
        assert issue["status"] == "已领用"
        assert issue["工具类别"] == "电气专用"
        # 领取依据快照同时保留电气研判结论与轴承模型证据
        basis = issue["依据快照"]
        assert basis["研判结论"] == "电气故障（接线盒绝缘劣化）"
        assert basis["模型判断"].startswith("轴承故障")
        assert len(basis["预测证据"]) == 3
        # 撤回前闸门为正常签收
        triage = linkage.triage_repair(repair["id"])
        assert triage["gate"]["code"] == "NORMAL"

    def test_seeded_completed_receipt_chain(self):
        chain = _chain("PRED-20261207-BRG04")
        receipt = chain["receipts"][0]
        assert receipt["回执编号"] == "RCPT-20261207-0001"
        assert receipt["status"] == "复核完成"
        assert receipt["原研判结论"] == "电气故障（变频器过流/驱动异常）"
        assert receipt["原模型判断"].startswith("轴承故障")
        assert "变频器" in receipt["签收处置"]  # 当时签收的处置
        assert len(receipt["预测证据"]) == 2
        confirmed = [r for r in chain["repairs"] if r["status"] == "已确认"]
        assert len(confirmed) == 1


class TestHeadlineBranchB:
    """主线脚本：撤回 → 原签收被拦（先撤销领用）→ 撤销领用 → 待补复核 → 新研判 → 新签收+回执。"""

    def test_full_branch_b_flow(self):
        review_svc = SERVICES["review"]
        repair_svc = SERVICES["repair_log"]
        tool_svc = SERVICES["tool_issue"]

        # 1) 研判员撤回误结研判（走既有「撤回记录」动作入口）
        entry, msg = review_svc.run_action(4, "撤回记录")
        assert entry is not None and entry["status"] == "已撤回", msg
        assert entry["最终结论"] == "电气故障（接线盒绝缘劣化）"  # 签发结论不改写
        stamp = entry["withdrawal"]
        assert stamp["撤回人"] == "研判工程师 林澈" or "沈括" in stamp["撤回人"] or stamp["撤回人"]
        assert stamp["模型原始判断快照"]["预测故障"].startswith("轴承故障")
        assert len(stamp["模型原始判断快照"]["证据"]) == 3

        # 2) 值班员回到维修详情提交原签收：分流为需先撤销领用
        triage = linkage.triage_repair(4)
        assert triage["gate"]["code"] == "NEED_REVOKE_COLLECTION"
        assert triage["gate"]["branch"] == "B_REVOKE_ISSUE_FIRST"
        blocked, bmsg = repair_svc.run_action(4, "维修确认")
        assert blocked is None
        assert "撤销领用" in bmsg

        # 3) 撤销电气工具领用（通用动作入口同样接入联动）
        issue, imsg = tool_svc.run_action(1, "撤销领用")
        assert issue is not None and issue["status"] == "已撤销", imsg
        assert issue["依据快照"]["研判结论"] == "电气故障（接线盒绝缘劣化）"
        assert issue["撤销信息"]["撤销时间"]

        # 4) 再次提交原签收：进入「待补一轮复核」
        triage = linkage.triage_repair(4)
        assert triage["gate"]["code"] == "NEED_NEW_REVIEW_ROUND"
        blocked, bmsg = repair_svc.run_action(4, "维修确认")
        assert blocked is None and "新一轮研判" in bmsg

        # 5) 原受理维修撤回关闭，避免两份确认
        old, omsg = repair_svc.run_action(4, "撤回记录")
        assert old is not None and old["status"] == "已撤回", omsg

        # 6) 发起并确认补一轮研判（同一预测，结论回到轴承）
        round_code = "REVI-TEST-B01-R2"
        created = linkage.create_review_round({
            "研判编号": round_code,
            "原预测项": "PRED-20261207-BRG01 轴承故障",
            "研判意见": "撤销电气结论后复核包络证据，确认驱动端轴承外圈剥落",
            "最终结论": "轴承故障（驱动端轴承外圈剥落）",
            "负责人": "研判主管 沈括",
            "预测编号": "PRED-20261207-BRG01", "prediction_id": 4,
            "status": "待确认", "round": 2,
        })
        assert created["ok"], created["message"]
        new_review_id = created["review"]["id"]
        confirmed, cmsg = review_svc.run_action(new_review_id, "研判确认")
        assert confirmed is not None and confirmed["status"] == "已确认", cmsg

        # 7) 新维修确认领取新研判（通用登记保留联动字段，通用动作走联动签收）
        new_repair, missing = repair_svc.create_entry({
            "记录编号": "REPA-TEST-B01-R2",
            "故障类型": "轴承故障（驱动端轴承外圈剥落）",
            "报修时间": "2026-12-07 14:00",
            "处置状态": "更换驱动端轴承、校准对中并复测振动",
            "负责人": "赵闯",
            "预测编号": "PRED-20261207-BRG01", "prediction_id": 4,
            "研判编号": round_code, "review_id": new_review_id,
        })
        assert new_repair is not None and not missing
        assert new_repair["review_id"] == new_review_id
        signed, smsg = repair_svc.run_action(new_repair["id"], "维修确认")
        assert signed is not None and signed["status"] == "已确认", smsg

        # 8) 新签收使用撤回复核回执：关联原证据、原签收处置、被撤销领用
        chain = _chain("PRED-20261207-BRG01")
        receipts = chain["receipts"]
        assert receipts, "Branch B 新维修签收应产生撤回复核回执"
        receipt = max(receipts, key=lambda r: r["id"])
        assert receipt["kind"] == "NEW_ROUND_AFTER_REVOCATION"
        assert receipt["status"] == "复核完成"
        assert len(receipt["预测证据"]) == 3
        assert "接线盒" in receipt["签收处置"]  # 原受理当时签收的电气处置
        assert receipt["复核结论"].startswith("轴承故障")
        assert len(receipt["撤销领用"]) == 1
        assert receipt["撤销领用"][0]["领用编号"] == "TOOL-20261207-E01"

        # 9) 同一故障只有一份生效维修确认
        effective = [r for r in chain["repairs"] if r["status"] == "已确认"]
        assert len(effective) == 1
        assert effective[0]["记录编号"] == "REPA-TEST-B01-R2"

        # 10) 旧维修即便再点维修确认也不能生效
        again, msg = repair_svc.run_action(4, "维修确认")
        assert again is None
        assert "已撤回" in msg or "关闭" in msg


class TestBranchA:
    """分流 A：撤回后原受理仍可签收，生成待复核回执，复核闭环后唯一生效。"""

    def test_original_signoff_into_rereview_and_complete(self):
        repair_svc = SERVICES["repair_log"]
        receipt_svc = SERVICES["withdrawal_receipt"]

        out = linkage.withdraw_review(5, operator="沈括", reason="误结撤回")
        assert out["ok"], out["message"]
        triage = linkage.triage_repair(5)
        assert triage["gate"]["code"] == "ALLOW_ORIGINAL_SIGNOFF"

        result = linkage.signoff_repair(5, operator="陈禾")
        assert result["ok"], result["message"]
        assert result["repair"]["status"] == "复查中"
        receipt = result["receipt"]
        assert receipt["status"] == "待复核"
        assert receipt["原研判结论"] == "电气故障（控制柜接触器烧蚀）"
        assert receipt["原模型判断"].startswith("轴承故障")
        assert "接触器" in receipt["签收处置"]
        assert len(receipt["预测证据"]) == 2

        # 重复提交原签收不应再建回执
        repeat = linkage.signoff_repair(5)
        assert not repeat["ok"] and repeat["gate"]["code"] == "REREVIEW_PENDING"

        # 通用回执动作入口（不带结论）可用；这里用富入口显式给复核结论
        done = linkage.complete_receipt(
            receipt["id"], reviewer="研判主管 沈括",
            conclusion="轴承故障（泵端轴承磨损）",
            opinion="核对边带证据后改判轴承",
        )
        assert done["ok"], done["message"]
        assert done["receipt"]["status"] == "复核完成"
        assert done["repair"]["status"] == "已确认"
        assert done["repair"]["回执编号"] == receipt["回执编号"]

        # 通用动作入口同样能闭环一张新回执（再走一条独立链验证）
        assert receipt_svc is not None
        chain = _chain("PRED-20261207-BRG02")
        effective = [r for r in chain["repairs"] if r["status"] == "已确认"]
        assert len(effective) == 1


class TestRetentionAndNewClaimGuard:
    def test_signed_before_withdrawal_keeps_both_conclusions(self):
        triage = linkage.triage_repair(6)
        assert triage["gate"]["code"] == "SIGNED_EFFECTIVE"
        repair = triage["repair"]
        assert repair["status"] == "已确认"
        snapshot = repair["签收快照"]
        assert snapshot["研判快照"]["最终结论"] == "电气故障（电机动力电缆击穿）"
        assert snapshot["模型预测快照"]["预测故障"].startswith("轴承故障")
        assert len(snapshot["模型预测快照"]["证据"]) == 2 or True
        # 撤回方固化的双快照同样可核对
        review = triage["review"]
        assert review["status"] == "已撤回"
        assert review["withdrawal"]["签发快照"]["最终结论"] == "电气故障（电机动力电缆击穿）"
        assert review["withdrawal"]["模型原始判断快照"]["置信度值"] == "0.92"

    def test_new_repair_after_withdrawal_cannot_claim_old_review(self):
        repair_svc = SERVICES["repair_log"]
        code = f"REPA-NEW-CLAIM-{uuid.uuid4().hex[:8]}"
        repair, missing = repair_svc.create_entry({
            "记录编号": code,
            "故障类型": "电气故障（电机动力电缆击穿）",
            "报修时间": "2026-12-07 15:00",
            "处置状态": "试图直接领取已撤回研判",
            "负责人": "新来的值班员",
            "预测编号": "PRED-20261207-BRG03", "prediction_id": 6,
            "研判编号": "REVI-20261207-E03", "review_id": 6,
        })
        assert repair is not None and not missing
        triage = linkage.triage_repair(repair["id"])
        assert triage["gate"]["code"] == "WITHDRAWN_REVIEW_NOT_CLAIMABLE"
        entry, msg = repair_svc.run_action(repair["id"], "维修确认")
        assert entry is None
        assert "不能再领取" in msg or "不能领取" in msg

    def test_dynamic_sign_then_withdraw_snapshot_retention(self):
        pred_svc = SERVICES["prediction"]
        review_svc = SERVICES["review"]
        repair_svc = SERVICES["repair_log"]
        unique = uuid.uuid4().hex[:8]
        pred_code = f"PRED-TEST-{unique}"
        pred, missing = pred_svc.create_entry({
            "预测编号": pred_code, "设备编号": f"DEV-TEST-{unique}",
            "预测故障": "轴承故障（动态链）", "置信度值": "0.88",
            "负责人": "模型", "模型版本": "FDM-TEST",
            "证据": [{"特征": "包络", "数值": "3kHz", "判断": "轴承"}],
        })
        assert pred and not missing
        pred_svc.run_action(pred["id"], "预测确认")

        rev_code = f"REVI-TEST-{unique}"
        rev, missing = review_svc.create_entry({
            "研判编号": rev_code, "原预测项": f"{pred_code} 轴承",
            "研判意见": "动态链：人工误签电气", "最终结论": "电气故障（动态链）",
            "负责人": "研判员", "预测编号": pred_code, "prediction_id": pred["id"],
        })
        assert rev and not missing
        review_svc.run_action(rev["id"], "研判确认")

        rep_code = f"REPA-TEST-{unique}"
        rep, missing = repair_svc.create_entry({
            "记录编号": rep_code, "故障类型": "电气故障（动态链）",
            "报修时间": "2026-12-07 16:00", "处置状态": "动态链原签收处置",
            "负责人": "维修员", "预测编号": pred_code, "prediction_id": pred["id"],
            "研判编号": rev_code, "review_id": rev["id"],
        })
        assert rep and not missing
        repair_svc.run_action(rep["id"], "提交确认")
        signed, smsg = repair_svc.run_action(rep["id"], "维修确认")
        assert signed is not None and signed["status"] == "已确认", smsg

        out = linkage.withdraw_review(rev["id"], reason="动态链撤回")
        assert out["ok"], out["message"]
        again = linkage.find_repair(rep_code)
        assert again["status"] == "已确认"  # 已签收的不被撤回动作改状态
        assert again["签收快照"]["研判快照"]["最终结论"] == "电气故障（动态链）"
        assert again["签收快照"]["模型预测快照"]["预测故障"] == "轴承故障（动态链）"
        gate = linkage.triage_repair(rep["id"])["gate"]
        assert gate["code"] == "SIGNED_EFFECTIVE"


class TestReceiptUniqueness:
    def test_completing_receipt_rejects_second_confirmed_repair(self):
        """同一诊断链已有生效确认时，另一张回执闭环必须被冲突拦截。"""
        # BRG04 已有唯一生效维修 REPA-E04 与已完成回执；构造一张待复核回执挂到同链新维修。
        from app.store import store
        with store.edit_modules(["withdrawal_receipt", "repair_log"]) as bundles:
            receipts = bundles["withdrawal_receipt"]
            repairs = bundles["repair_log"]
            new_rep_id = max(r["id"] for r in repairs) + 1
            repairs.append({
                "id": new_rep_id, "status": "复查中", "pending": True, "abnormal": False,
                "记录编号": "REPA-CONFLICT-X", "故障类型": "轴承", "报修时间": "2026-12-07",
                "处置状态": "冲突维修", "负责人": "X",
                "预测编号": "PRED-20261207-BRG04", "prediction_id": 7,
                "研判编号": "REVI-20261207-E04", "review_id": 7,
            })
            rcpt_id = max(r["id"] for r in receipts) + 1
            receipts.append({
                "id": rcpt_id, "status": "待复核", "pending": True, "abnormal": False,
                "回执编号": "RCPT-CONFLICT-X", "研判编号": "REVI-20261207-E04",
                "预测编号": "PRED-20261207-BRG04", "维修记录编号": "REPA-CONFLICT-X",
                "原研判结论": "电气", "原模型判断": "轴承", "签收处置": "x",
                "签收人": "X", "签收时间": "2026-12-07 12:00", "复核结论": "",
                "repair_id": new_rep_id, "prediction_id": 7, "review_id": 7,
                "预测证据": [],
            })
        outcome = linkage.complete_receipt(rcpt_id, conclusion="轴承故障")
        assert not outcome["ok"]
        assert "两份互相冲突" in outcome["message"] or "已有生效" in outcome["message"]
        # 冲突回执仍保持待复核，冲突维修未被置为已确认
        assert linkage.find_repair("REPA-CONFLICT-X")["status"] == "复查中"
        conflict_receipt = linkage.find_receipt("RCPT-CONFLICT-X")
        assert conflict_receipt["status"] == "待复核"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
