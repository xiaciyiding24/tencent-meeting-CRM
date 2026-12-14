#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.3 新增能力测试：成交闭环 / 业绩目标看板 / 统计口径 / 打包规范。

覆盖重点：
- close：金额落档、预计金额兜底、0 元拒绝、幂等、清空下次跟进、时间线 deal_won
- lose：原因必填、清空成交字段、幂等、时间线 deal_lost
- schema v2→v3 迁移与加载修复
- forecast 已成交改用 won_amount；audit 新增 won_missing_* 提示
- quota_board：目标读写、达成率/缺口/日均需求/状态阈值、临时目标、跨月归属
- weekly_review：成交按 won_date 归属（缺失才退回 updated_at 并标近似）
- MCP：35 工具、新 handler、版本一致性
- 打包：白名单出包 + zip 复验通过、SKILL.md 声明与实际一致
"""
import datetime
import json
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.path.insert(0, str(SKILL_DIR / "tools"))

import customer_tracker   # noqa: E402
import mcp_server         # noqa: E402
import quota_board        # noqa: E402
import weekly_review      # noqa: E402
import build_skill        # noqa: E402
import validate_skill     # noqa: E402


def _customer(name="王总", **kw):
    base = {
        "id": "cus-%s" % name, "name": name, "company": "ABC科技",
        "phone": "13800000000", "channel": "微信", "source": "老客户推荐",
        "disc": {"main": "D"}, "stage": "决策", "grade": "A", "status": "active",
        "next_followup_date": "2026-12-03", "deal_amount": 180000.0,
        "expected_close": "2026-12-20",
        "won_amount": 0.0, "won_date": "", "lost_reason": "", "lost_date": "",
        "created_at": "2026-12-01T09:00:00", "updated_at": "2026-12-01T09:00:00",
        "timeline": [],
    }
    base.update(kw)
    return base


def _store(*customers):
    return {"schema_version": customer_tracker.CURRENT_SCHEMA,
            "customers": list(customers)}


# ── 成交登记 ────────────────────────────────────────────────────────────────

class TestCloseDeal:

    def test_close_writes_amount_date_and_timeline(self):
        store = _store(_customer())
        c, err = customer_tracker.close_deal(
            store, "王总", amount=180000, date="2026-12-02", note="签三年")
        assert err is None
        assert c["status"] == "won"
        assert c["won_amount"] == 180000.0
        assert c["won_date"] == "2026-12-02"
        assert c["next_followup_date"] == "", "成交后不应再进超期清单"
        assert c["timeline"][-1]["type"] == "deal_won"
        assert "180,000" in c["timeline"][-1]["summary"]

    def test_close_falls_back_to_deal_amount(self):
        store = _store(_customer(deal_amount=96000.0))
        c, err = customer_tracker.close_deal(store, "王总", date="2026-12-02")
        assert err is None and c["won_amount"] == 96000.0

    def test_close_rejects_zero_amount(self):
        store = _store(_customer(deal_amount=0.0))
        c, err = customer_tracker.close_deal(store, "王总")
        assert c is None and "成交金额必须大于 0" in err
        assert store["customers"][0]["status"] == "active"

    def test_close_missing_customer(self):
        store = _store()
        c, err = customer_tracker.close_deal(store, "查无此人", amount=1)
        assert c is None and "找不到客户" in err

    def test_close_is_idempotent(self):
        store = _store(_customer())
        customer_tracker.close_deal(store, "王总", amount=180000, date="2026-12-02")
        n = len(store["customers"][0]["timeline"])
        customer_tracker.close_deal(store, "王总", amount=180000, date="2026-12-02")
        assert len(store["customers"][0]["timeline"]) == n, "重复登记不应重复记账"

    def test_close_clears_lost_fields(self):
        store = _store(_customer(status="lost", lost_reason="预算冻结",
                                 lost_date="2026-11-01"))
        c, err = customer_tracker.close_deal(store, "王总", amount=1000,
                                            date="2026-12-02")
        assert err is None
        assert c["lost_reason"] == "" and c["lost_date"] == ""


class TestLoseDeal:

    def test_lose_requires_reason(self):
        store = _store(_customer())
        c, err = customer_tracker.lose_deal(store, "王总", "  ")
        assert c is None and "流失原因必填" in err

    def test_lose_writes_fields_and_clears_won(self):
        store = _store(_customer(status="won", won_amount=1000.0,
                                 won_date="2026-11-30"))
        c, err = customer_tracker.lose_deal(store, "王总", "选了竞品", "2026-12-02")
        assert err is None
        assert c["status"] == "lost"
        assert c["lost_reason"] == "选了竞品" and c["lost_date"] == "2026-12-02"
        assert c["won_amount"] == 0.0 and c["won_date"] == ""
        assert c["next_followup_date"] == ""
        assert c["timeline"][-1]["type"] == "deal_lost"

    def test_lose_idempotent(self):
        store = _store(_customer())
        customer_tracker.lose_deal(store, "王总", "预算冻结", "2026-12-02")
        n = len(store["customers"][0]["timeline"])
        customer_tracker.lose_deal(store, "王总", "预算冻结", "2026-12-02")
        assert len(store["customers"][0]["timeline"]) == n


# ── schema 迁移与口径 ───────────────────────────────────────────────────────

class TestSchemaV3:

    def test_migrate_v2_to_v3(self, tmp_path):
        p = tmp_path / "customers.json"
        p.write_text(json.dumps({"schema_version": 2, "customers": [
            {"name": "王总", "deal_amount": 100, "expected_close": ""}]},
            ensure_ascii=False), encoding="utf-8")
        store, err = customer_tracker._load_or_migrate(str(p))
        assert err is None
        assert store["schema_version"] == customer_tracker.CURRENT_SCHEMA == 3
        c = store["customers"][0]
        assert c["won_amount"] == 0.0 and c["won_date"] == ""
        assert c["lost_reason"] == "" and c["lost_date"] == ""
        assert list(tmp_path.glob("customers.json.bak.*")), "迁移前应留备份"

    def test_forecast_uses_won_amount(self):
        store = _store(_customer(status="won", deal_amount=180000.0,
                                 won_amount=150000.0, won_date="2026-12-02"))
        payload = customer_tracker.forecast(store,
                                            datetime.datetime(2026, 12, 2))
        assert payload["won_amount"] == 150000.0, "已成交应按实际成交额统计"
        assert payload["won_count"] == 1

    def test_audit_flags_missing_won_fields(self):
        # 只改了 status（没走 close），金额与成交日都缺
        store = _store(_customer(status="won", deal_amount=0.0))
        payload = customer_tracker.audit_customers(
            store, datetime.datetime(2026, 12, 2))
        codes = {x["code"] for x in payload["issues"]}
        assert "won_missing_amount" in codes
        assert "won_missing_date" in codes


# ── 业绩目标看板 ────────────────────────────────────────────────────────────

class TestQuotaBoard:

    def test_set_and_load_target(self, tmp_path):
        quota_path = tmp_path / "quota.json"
        quota_board.set_target(str(quota_path), "2026-12", 500000)
        data = quota_board.load_quota(str(quota_path))
        assert data["targets"]["2026-12"] == 500000.0
        assert data["schema_version"] == quota_board.QUOTA_SCHEMA

    def test_set_rejects_negative_and_bad_month(self, tmp_path):
        quota_path = tmp_path / "quota.json"
        with pytest.raises(ValueError):
            quota_board.set_target(str(quota_path), "2026-12", -1)
        with pytest.raises(ValueError):
            quota_board.set_target(str(quota_path), "2026/12", 100)

    def test_missing_config_is_empty(self, tmp_path):
        data = quota_board.load_quota(str(tmp_path / "nope.json"))
        assert data["targets"] == {}

    def test_board_math(self):
        store = _store(
            _customer("已成交", status="won", deal_amount=100000.0,
                      won_amount=96000.0, won_date="2026-12-01"),
            _customer("在谈", grade="A", stage="决策", deal_amount=180000.0,
                      expected_close="2026-12-20"),
            _customer("上月的", status="won", deal_amount=50000.0,
                      won_amount=50000.0, won_date="2026-11-20"),
        )
        quota = {"schema_version": 1, "targets": {"2026-12": 400000}}
        payload = quota_board.build_board(store, quota,
                                          datetime.datetime(2026, 12, 2))
        assert payload["target"] == 400000
        assert payload["achieved"] == 96000, "只统计目标月成交"
        assert payload["win_count"] == 1
        assert payload["weighted"] == 135000.0  # 决策 75%
        assert payload["projected"] == 231000.0
        assert payload["gap"] == 304000.0
        assert payload["period"]["days_left"] == 30
        assert payload["daily_needed"] == pytest.approx(304000 / 30, rel=1e-6)
        assert payload["status"] == "behind"
        assert payload["unscheduled_active"] == 0

    def test_board_no_target_and_override(self):
        store = _store(_customer())
        now = datetime.datetime(2026, 12, 2)
        payload = quota_board.build_board(store, {"targets": {}}, now)
        assert payload["status"] == "no_target" and payload["target"] == 0
        override = quota_board.build_board(store, {"targets": {}}, now,
                                           target_override=100000)
        assert override["target"] == 100000
        assert override["status"] == "no_target" or override["attainment"] == 0

    def test_board_approximate_date_flag(self):
        store = _store(_customer(status="won", deal_amount=90000.0,
                                 won_amount=0.0, won_date="",
                                 updated_at="2026-12-02T10:00:00"))
        payload = quota_board.build_board(store, {"targets": {"2026-12": 90000}},
                                          datetime.datetime(2026, 12, 2))
        assert payload["achieved"] == 90000.0
        assert payload["approximate_deals"] == 1
        assert "近似" in quota_board.format_board(payload)

    def test_cli_json_output(self, tmp_path, capsys):
        crm = tmp_path / "customers.json"
        crm.write_text(json.dumps({"schema_version": 3, "customers": [
            _customer(status="won", deal_amount=96000.0, won_amount=96000.0,
                      won_date="2026-12-01")]}, ensure_ascii=False),
            encoding="utf-8")
        quota = tmp_path / "quota.json"
        quota.write_text(json.dumps({"schema_version": 1,
                                     "targets": {"2026-12": 200000}}),
                         encoding="utf-8")
        rc = quota_board.main(["--crm", str(crm), "--quota", str(quota),
                               "--now", "2026-12-02", "--json"])
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["achieved"] == 96000.0
        assert payload["target"] == 200000.0


# ── 周报归属口径 ────────────────────────────────────────────────────────────

class TestWeeklyAttribution:

    def test_won_uses_won_date_not_updated_at(self):
        store = _store(_customer(
            status="won", won_amount=96000.0, won_date="2026-11-10",
            updated_at="2026-12-02T09:00:00"))
        cal = {"schema_version": 1, "events": []}
        payload = weekly_review.build_review(
            store, cal, datetime.datetime(2026, 12, 2), 7)
        assert payload["summary"]["won"] == 0, "成交归属看真实成交日，不看更新时间"
        wider = weekly_review.build_review(
            store, cal, datetime.datetime(2026, 12, 2), 30)
        assert wider["summary"]["won"] == 1
        assert wider["won_list"][0]["date_source"] == "won_date"

    def test_fallback_marks_approximate(self):
        store = _store(_customer(status="won", deal_amount=5000.0,
                                 won_amount=0.0, won_date="",
                                 updated_at="2026-12-02T09:00:00"))
        payload = weekly_review.build_review(
            store, {"schema_version": 1, "events": []},
            datetime.datetime(2026, 12, 2), 7)
        assert payload["won_list"][0]["date_source"] == "updated_at"
        assert "近似" in weekly_review.format_markdown(payload)


# ── MCP 扩展 ────────────────────────────────────────────────────────────────

class TestMcpV530:

    def test_tool_count_and_new_handlers(self):
        names = [s["name"] for s in mcp_server.TOOL_SPECS]
        assert len(names) == len(set(names)) == 35
        assert set(names) == set(mcp_server.HANDLERS)
        for name in ("crm_close", "crm_lose", "quota_board"):
            assert name in names

    def test_crm_close_over_protocol(self, tmp_path):
        crm = tmp_path / "customers.json"
        crm.write_text(json.dumps({"schema_version": 3, "customers": [
            _customer()]}, ensure_ascii=False), encoding="utf-8")
        resp = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "crm_close", "arguments": {
                "crm_path": str(crm), "name": "王总", "amount": 180000,
                "date": "2026-12-02"}}}, "2025-06-18")
        text = resp["result"]["content"][0]["text"]
        data = json.loads(text)
        assert data["status"] == "won" and data["won_amount"] == 180000.0

    def test_crm_lose_requires_reason_over_protocol(self, tmp_path):
        crm = tmp_path / "customers.json"
        crm.write_text(json.dumps({"schema_version": 3, "customers": [
            _customer()]}, ensure_ascii=False), encoding="utf-8")
        resp = mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "crm_lose", "arguments": {
                "crm_path": str(crm), "name": "王总"}}}, "2025-06-18")
        assert resp["result"].get("isError") is True

    def test_quota_board_handler_text(self, tmp_path):
        crm = tmp_path / "customers.json"
        crm.write_text(json.dumps({"schema_version": 3, "customers": [
            _customer(status="won", deal_amount=96000.0, won_amount=96000.0,
                      won_date="2026-12-01")]}, ensure_ascii=False),
            encoding="utf-8")
        out = mcp_server.h_quota_board({
            "crm_path": str(crm), "quota_path": str(tmp_path / "q.json"),
            "now": "2026-12-02", "target": 200000, "format": "text"})
        assert "业绩看板" in out and "已成交" in out


# ── 打包规范 ────────────────────────────────────────────────────────────────

def _clean_package_copy(tmp_path):
    """复制一份干净的包目录（排除 __pycache__/.pytest_cache 等运行期产物）。"""
    import shutil
    dest = tmp_path / "pkg"
    dest.mkdir()
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", "*.pyo")
    for name in ("SKILL.md", "README.md"):
        shutil.copy2(SKILL_DIR / name, dest / name)
    for sub in ("references", "scripts", "templates"):
        shutil.copytree(SKILL_DIR / sub, dest / sub, ignore=ignore)
    return dest


class TestPackaging:

    def test_validate_passes(self, tmp_path):
        rep, fm, _ = validate_skill.validate(_clean_package_copy(tmp_path))
        assert rep.errors == []
        assert fm["version"] == "5.3.0"

    def test_examples_over_three_rejected(self, tmp_path):
        """平台硬限制：examples_zh/examples_en 最多 3 条，第 4 条会让上传解析失败。"""
        pkg = _clean_package_copy(tmp_path)
        path = pkg / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        text = text.replace("examples_zh:\n", "examples_zh:\n  - \"第四条示例\"\n", 1)
        path.write_text(text, encoding="utf-8")
        rep, _fm, _ = validate_skill.validate(pkg)
        assert any("最多 3 个示例" in e for e in rep.errors)

    def test_current_examples_within_limit(self):
        fm = validate_skill.parse_frontmatter(
            (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"))[0]
        assert len(fm["examples_zh"]) == 3
        assert len(fm["examples_en"]) == 3

    def test_packable_files_whitelist(self):
        tops = {rel.parts[0] for rel, _ in build_skill._iter_packable(SKILL_DIR)}
        assert tops <= {"SKILL.md", "references", "scripts", "templates"}
        assert "tests" not in tops and "tools" not in tops and "README.md" not in tops

    def test_build_and_verify_zip(self, tmp_path, monkeypatch):
        import zipfile
        pkg = _clean_package_copy(tmp_path)
        monkeypatch.setattr(build_skill, "ROOT", pkg)
        out_dir = tmp_path / "dist"
        rc = build_skill.main(["--out-dir", str(out_dir), "--json"])
        assert rc == 0

        folder_zip = out_dir / "crm-sales-support-v5.3.0.zip"
        flat_zip = out_dir / "crm-sales-support-v5.3.0-flat.zip"
        assert folder_zip.is_file() and flat_zip.is_file(), "应同时产出两种布局"

        for zp, layout in ((folder_zip, "folder"), (flat_zip, "flat")):
            ok, problems, _count = build_skill.verify_zip(zp, "crm-sales-support", layout)
            assert ok, problems

        with zipfile.ZipFile(flat_zip) as zf:
            flat_names = zf.namelist()
            assert b"\r\n" not in zf.read("SKILL.md"), "包内文本应统一 LF"
        assert "SKILL.md" in flat_names
        assert any(n.startswith("scripts/") for n in flat_names)
        assert not any(n.startswith("tests/") for n in flat_names)
        assert not any(n.startswith("tools/") for n in flat_names)

        with zipfile.ZipFile(folder_zip) as zf:
            names = zf.namelist()
        assert "crm-sales-support/SKILL.md" in names
        assert any(n.startswith("crm-sales-support/references/") for n in names)

        unpacked = out_dir / "crm-sales-support"
        assert (unpacked / "SKILL.md").is_file()
        assert (unpacked / "references").is_dir()

    def test_references_are_flat(self):
        refs = SKILL_DIR / "references"
        subs = [p for p in refs.iterdir() if p.is_dir()]
        assert subs == [], "references/ 下不应再有子目录（两级目录约束）"

    def test_docs_mention_v530(self):
        skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        readme = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
        assert "version: 5.3.0" in skill
        assert "v5.3.0 更新日志" in skill
        assert "close" in skill and "quota_board" in skill
        assert "v5.3.0" in readme
        assert (SKILL_DIR / "references" / "deal-closing.md").is_file()
