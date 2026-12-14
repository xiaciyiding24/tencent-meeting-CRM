#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-CRM v5.1 升级测试（test_v510.py）

覆盖：
- 客户库 schema v2 迁移与金额/成交日字段
- 加权销售预测（概率优先级/仅 active/未填金额/成交月）
- 客户数据质量审计（问题码/严重度/健康分/重复候选）
- 每日作战简报（优先级排序/今日日程/数据异常/只读）
- SQLite 索引管道统计
- 文档版本链与 v5.1 交付物
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ai_insight_engine  # noqa: E402
import customer_tracker  # noqa: E402
import daily_brief  # noqa: E402
import data_index  # noqa: E402
import followup_plan  # noqa: E402

NOW = datetime.datetime(2026, 10, 21, 9, 0)


def _run(script, argv):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("DEEPSEEK_API_KEY", None)
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / script)] + argv,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=120)


def _customer(name, **overrides):
    data = {
        "name": name, "status": "active", "stage": "", "grade": "",
        "deal_amount": 0.0, "expected_close": "",
        "next_followup_date": "", "phone": "", "channel": "",
        "created_at": "2026-10-01T09:00:00", "timeline": [],
    }
    data.update(overrides)
    return data


# ============================================================================
# 1. 概率口径
# ============================================================================

class TestProbability:
    @pytest.mark.parametrize("stage,grade,expected", [
        ("认知", "A", 10), ("兴趣", "A", 25), ("比较", "", 50),
        ("决策", "D", 75), ("行动", "", 90),
        ("", "A", 70), ("", "B", 40), ("", "C", 20), ("", "D", 5),
        ("", "", 10), ("未知阶段", "B", 40),
    ])
    def test_stage_first_grade_fallback(self, stage, grade, expected):
        c = _customer("客户", stage=stage, grade=grade)
        assert customer_tracker.win_probability(c) == expected

    def test_won_lost_archived(self):
        assert customer_tracker.win_probability(_customer("x", status="won")) == 100
        assert customer_tracker.win_probability(_customer("x", status="lost")) == 0
        assert customer_tracker.win_probability(_customer("x", status="archived")) == 0


# ============================================================================
# 2. 加权预测
# ============================================================================

class TestForecast:
    def _store(self):
        return {"schema_version": 2, "customers": [
            _customer("王总", grade="B", stage="决策", deal_amount=100000,
                      expected_close="2026-11-15"),
            _customer("李姐", grade="B", stage="", deal_amount=50000),
            _customer("陈总", grade="D", stage="兴趣", deal_amount=0,
                      expected_close="2026-10-30"),
            _customer("已成交", status="won", stage="行动", deal_amount=80000),
            _customer("已流失", status="lost", deal_amount=20000),
        ]}

    def test_active_only_and_weighted_amounts(self):
        p = customer_tracker.forecast(self._store(), NOW)
        assert p["active_customers"] == 3
        assert p["pipeline_customers"] == 2
        assert p["pipeline_amount"] == 150000
        # 王总 决策75% + 李姐 B级40%
        assert p["weighted_amount"] == 75000 + 20000
        assert p["coverage"] == pytest.approx(66.7)
        assert p["won_amount"] == 80000
        assert p["lost_amount"] == 20000
        assert [x["name"] for x in p["unforecasted"]] == ["陈总"]
        assert p["top_customers"][0]["name"] == "王总"
        assert p["top_customers"][0]["probability"] == 75

    def test_by_stage_grade_and_month(self):
        p = customer_tracker.forecast(self._store(), NOW)
        by_stage = {s["stage"]: s for s in p["by_stage"]}
        assert by_stage["决策"]["count"] == 1
        assert by_stage["决策"]["weighted"] == 75000
        assert by_stage["未判定"]["count"] == 1
        by_month = {m["month"]: m for m in p["by_month"]}
        assert by_month["2026-11"]["amount"] == 100000
        assert by_month["未填"]["amount"] == 50000
        assert "阶段概率优先" in p["method"]

    def test_invalid_close_date_bucket(self):
        store = {"schema_version": 2, "customers": [
            _customer("日期坏", stage="兴趣", deal_amount=10000,
                      expected_close="2026-99-99")]}
        p = customer_tracker.forecast(store, NOW)
        assert p["by_month"][0]["month"] == "日期异常"
        assert p["weighted_amount"] == 2500

    def test_forecast_does_not_mutate(self):
        store = self._store()
        before = copy.deepcopy(store)
        customer_tracker.forecast(store, NOW)
        assert store == before

    def test_format_forecast_discloses_method(self):
        text = customer_tracker.format_forecast(
            customer_tracker.forecast(self._store(), NOW))
        assert "加权预测" in text and "未填金额" in text
        assert "预测不是承诺" in text


# ============================================================================
# 3. 数据质量审计
# ============================================================================

class TestAudit:
    def _store(self):
        return {"schema_version": 2, "customers": [
            # A 级：无联系方式、无下次跟进、无金额、40 天静默
            _customer("王总", grade="A", phone="", channel="",
                      created_at="2026-09-01T09:00:00",
                      timeline=[{"date": "2026-09-01", "type": "call",
                                 "summary": "首次沟通"}]),
            # B 级：跟进超期
            _customer("李姐", grade="B", deal_amount=96000,
                      next_followup_date="2026-10-10",
                      created_at="2026-10-15T09:00:00"),
            # 非法日期
            _customer("张总", grade="C", next_followup_date="2026-13-40",
                      expected_close="不是日期", deal_amount=10000,
                      created_at="2026-10-15T09:00:00"),
            # 重复候选（名称包含 + 同电话）
            _customer("赵总", grade="B", deal_amount=50000, phone="13800000000",
                      channel="微信", created_at="2026-10-15T09:00:00"),
            _customer("赵总-ABC", grade="C", phone="13800000000", channel="微信",
                      created_at="2026-10-15T09:00:00"),
            # 非 active 不审计
            _customer("已流失", status="lost", grade="",
                      created_at="2020-01-01T09:00:00"),
        ]}

    def test_issue_codes_and_severity(self):
        p = customer_tracker.audit_customers(self._store(), NOW)
        codes = {x["code"] for x in p["issues"]}
        assert {"missing_contact", "missing_next_followup", "missing_amount",
                "stale_contact", "overdue_followup", "invalid_next_followup",
                "invalid_expected_close", "duplicate_candidate"} <= codes
        by_code = p["by_code"]
        assert by_code["missing_next_followup"] >= 1
        assert by_code["duplicate_candidate"] == 1
        assert all(x["customer"] != "已流失" for x in p["issues"])

    def test_health_score_formula(self):
        p = customer_tracker.audit_customers(self._store(), NOW)
        expected = max(0, 100 - p["by_severity"]["high"] * 8
                       - p["by_severity"]["medium"] * 4
                       - p["by_severity"]["low"] * 1)
        assert p["health_score"] == expected

    def test_duplicate_suggestion_is_merge(self):
        p = customer_tracker.audit_customers(self._store(), NOW)
        dup = p["duplicate_candidates"][0]
        assert "merge" in dup["suggested"]
        assert "电话相同" in dup["reasons"] or "名称包含" in dup["reasons"]

    def test_stale_days_threshold(self):
        p30 = customer_tracker.audit_customers(self._store(), NOW, stale_days=30)
        p60 = customer_tracker.audit_customers(self._store(), NOW, stale_days=60)
        assert p30["by_code"].get("stale_contact", 0) >= 1
        assert p60["by_code"].get("stale_contact", 0) == 0

    def test_audit_read_only(self):
        store = self._store()
        before = copy.deepcopy(store)
        customer_tracker.audit_customers(store, NOW)
        assert store == before

    def test_format_audit_states_no_auto_change(self):
        text = customer_tracker.format_audit(
            customer_tracker.audit_customers(self._store(), NOW))
        assert "健康分" in text and "不自动修改" in text


# ============================================================================
# 4. 每日作战简报
# ============================================================================

class TestDailyBrief:
    def _data(self):
        crm = {"schema_version": 2, "customers": [
            _customer("王总", grade="A", stage="决策", deal_amount=180000,
                      next_followup_date="2026-10-21",
                      timeline=[{"date": "2026-10-20", "type": "call",
                                 "summary": "确认议程"}]),
            _customer("李姐", grade="B", stage="比较", deal_amount=96000,
                      next_followup_date="2026-10-18",
                      timeline=[{"date": "2026-10-10", "type": "visit",
                                 "summary": "上门拜访"}]),
            _customer("赵总", grade="A", stage="兴趣", deal_amount=50000,
                      timeline=[{"date": "2026-10-15", "type": "note",
                                 "summary": "待约定"}]),
            _customer("陈经理", grade="C", stage="兴趣",
                      timeline=[{"date": "2026-10-20", "type": "note",
                                 "summary": "普通跟进"}]),
        ]}
        cal = {"schema_version": 1, "events": [
            {"id": "e1", "type": "meeting_online", "title": "王总方案评审",
             "customer": "王总", "date": "2026-10-21", "time": "10:30",
             "status": "open"},
            {"id": "e2", "type": "todo", "title": "补齐李姐预算",
             "customer": "李姐", "date": "2026-10-19", "status": "open"},
            {"id": "e3", "type": "followup", "title": "陈经理二次触达",
             "customer": "陈经理", "date": "2026-10-23", "status": "open"},
            {"id": "e4", "type": "meeting_online", "title": "已完成会议",
             "customer": "王总", "date": "2026-10-21", "status": "done"},
            {"id": "e5", "type": "todo", "title": "日期写错",
             "date": "2026-02-30", "status": "open"},
        ]}
        return crm, cal

    def test_priority_and_kinds(self):
        crm, cal = self._data()
        p = daily_brief.build_brief(crm, cal, NOW, days=3)
        kinds = {a["kind"] for a in p["actions"]}
        assert {"overdue_followup", "followup_today", "calendar_today",
                "calendar_overdue", "event_soon", "missing_next_followup"} <= kinds
        priorities = [daily_brief.PRIORITY_ORDER[a["priority"]]
                      for a in p["actions"]]
        assert priorities == sorted(priorities)
        assert p["actions"][0]["priority"] == "high"

    def test_today_and_overdue_events(self):
        crm, cal = self._data()
        p = daily_brief.build_brief(crm, cal, NOW, days=3)
        assert [e["id"] for e in p["today_events"]] == ["e1"]
        assert [e["id"] for e in p["overdue_events"]] == ["e2"]
        assert [e["id"] for e in p["upcoming_events"]] == ["e3"]
        assert p["summary"]["events_today"] == 1
        assert p["summary"]["overdue_events"] == 1

    def test_data_issues_and_summary(self):
        crm, cal = self._data()
        p = daily_brief.build_brief(crm, cal, NOW, days=3)
        assert len(p["data_issues"]) == 1 and "日期非法" in p["data_issues"][0]
        s = p["summary"]
        assert s["active_customers"] == 4
        assert s["pipeline_amount"] == 326000
        assert s["weighted_amount"] == 180000 * 0.75 + 96000 * 0.5 + 50000 * 0.25
        assert s["health_score"] <= 100

    def test_brief_read_only(self):
        crm, cal = self._data()
        crm_before, cal_before = copy.deepcopy(crm), copy.deepcopy(cal)
        daily_brief.build_brief(crm, cal, NOW, days=3)
        assert crm == crm_before and cal == cal_before

    def test_format_no_duplicate_customer_name(self):
        crm, cal = self._data()
        text = daily_brief.format_brief(daily_brief.build_brief(crm, cal, NOW, 3))
        assert "每日作战简报" in text
        assert "李姐｜李姐" not in text
        assert "不修改客户或日历数据" in text

    def test_cli_json_and_demo(self, tmp_path):
        crm, cal = self._data()
        crm_path, cal_path = tmp_path / "crm.json", tmp_path / "cal.json"
        crm_path.write_text(json.dumps(crm, ensure_ascii=False), encoding="utf-8")
        cal_path.write_text(json.dumps(cal, ensure_ascii=False), encoding="utf-8")
        r = _run("daily_brief.py", ["--crm", str(crm_path), "--calendar",
                                    str(cal_path), "--now", "2026-10-21",
                                    "--json"])
        assert r.returncode == 0
        payload = json.loads(r.stdout)
        assert payload["summary"]["events_today"] == 1
        demo = _run("daily_brief.py", ["--demo"])
        assert demo.returncode == 0 and "每日作战简报" in demo.stdout


# ============================================================================
# 5. schema v2 迁移与 CLI 金额维护
# ============================================================================

class TestSchemaV2:
    def test_v1_store_migrates_to_v2(self, tmp_path):
        p = tmp_path / "customers.json"
        p.write_text(json.dumps({"schema_version": 1, "customers": [
            {"name": "王总", "grade": "A", "timeline": []}]},
            ensure_ascii=False), encoding="utf-8")
        store, err = customer_tracker._load_or_migrate(str(p))
        assert err is None
        assert store["schema_version"] == customer_tracker.CURRENT_SCHEMA == 3
        c = store["customers"][0]
        assert c["deal_amount"] == 0.0 and c["expected_close"] == ""
        assert list(tmp_path.glob("customers.json.bak.*")), "迁移前应留备份"

    def test_invalid_amount_and_date_rejected(self):
        with pytest.raises(ValueError):
            customer_tracker._normalize_amount(-1)
        with pytest.raises(ValueError):
            customer_tracker._normalize_amount("很多钱")
        with pytest.raises(ValueError):
            customer_tracker._normalize_expected_close("2026-13-01")
        assert customer_tracker._normalize_amount("") == 0.0
        assert customer_tracker._normalize_expected_close("") == ""

    def test_cli_amount_update_and_clear(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        assert customer_tracker.main([
            "add", "--name", "王总", "--grade", "A", "--amount", "180000",
            "--expected-close", "2026-10-30", "--crm", crm]) == 0
        store = customer_tracker.load_store(crm)
        c = store["customers"][0]
        assert c["deal_amount"] == 180000.0
        assert c["expected_close"] == "2026-10-30"
        assert customer_tracker.main([
            "update", "--name", "王总", "--amount", "0", "--crm", crm]) == 0
        assert customer_tracker.load_store(crm)["customers"][0]["deal_amount"] == 0.0
        # 负数金额拒绝
        assert customer_tracker.main([
            "update", "--name", "王总", "--amount", "-5", "--crm", crm]) == 2

    def test_cli_forecast_and_audit_json(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main([
            "add", "--name", "王总", "--grade", "A", "--stage", "决策",
            "--amount", "100000", "--expected-close", "2026-11-01",
            "--next-followup", "2026-01-01", "--crm", crm])
        r = _run("customer_tracker.py", ["forecast", "--json", "--now",
                                         "2026-10-21", "--crm", crm])
        assert r.returncode == 0
        p = json.loads(r.stdout)
        assert p["pipeline_amount"] == 100000 and p["weighted_amount"] == 75000
        r = _run("customer_tracker.py", ["audit", "--json", "--now",
                                         "2026-10-21", "--crm", crm])
        assert r.returncode == 0
        a = json.loads(r.stdout)
        assert a["by_code"].get("overdue_followup") == 1
        assert a["health_score"] < 100


# ============================================================================
# 6. 派生索引管道统计
# ============================================================================

class TestIndexPipeline:
    def test_stats_pipeline(self, tmp_path):
        crm = tmp_path / "crm.json"
        cal = tmp_path / "cal.json"
        crm.write_text(json.dumps({"schema_version": 2, "customers": [
            _customer("王总", grade="A", stage="决策", deal_amount=100000,
                      expected_close="2026-11-01"),
            _customer("李姐", grade="B", stage="", deal_amount=50000),
            _customer("无金额", grade="C", stage="兴趣"),
        ]}, ensure_ascii=False), encoding="utf-8")
        cal.write_text(json.dumps({"schema_version": 1, "events": []}),
                       encoding="utf-8")
        db = str(tmp_path / "i.db")
        data_index.build_index(db, str(crm), str(cal))
        s = data_index.stats(db, NOW)
        assert s["pipeline_customers"] == 2
        assert s["pipeline_amount"] == 150000
        assert s["weighted_amount"] == 75000 + 20000
        assert s["coverage"] == pytest.approx(66.7)
        by_stage = {x["stage"]: x for x in s["pipeline_by_stage"]}
        assert by_stage["决策"]["weighted"] == 75000
        by_month = {x["month"]: x for x in s["forecast_by_month"]}
        assert by_month["2026-11"]["amount"] == 100000
        assert by_month["未填"]["amount"] == 50000


# ============================================================================
# 7. 演示模式零落盘
# ============================================================================

class TestDemoHygiene:
    def test_followup_demo_writes_nothing(self, tmp_path, monkeypatch):
        """--demo 只打印示例，不得在 cwd 留 followups/ 计划文件。"""
        monkeypatch.chdir(tmp_path)
        assert followup_plan.main(["--demo"]) == 0
        assert list(tmp_path.iterdir()) == []


# ============================================================================
# 8. AI 模板与交付守卫
# ============================================================================

class TestTemplatesAndDelivery:
    def test_new_ai_templates(self):
        ids = {t["id"] for t in ai_insight_engine.list_templates()}
        assert len(ids) == 7
        assert {"lost-review", "expansion-plan"} <= ids

    def test_new_template_prompts_have_discipline(self):
        for tid in ("lost-review", "expansion-plan"):
            p = ai_insight_engine.build_prompt(tid, "客户选择了竞品，价格更低")
            assert p["system"].strip() and p["user"].strip()
            assert "编造" in p["system"]

    def test_docs_and_files_present(self):
        skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        readme = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
        deploy = (SKILL_DIR / "references" / "deployment.md").read_text(encoding="utf-8")
        tracking = (SKILL_DIR / "references" / "customer-tracking.md").read_text(
            encoding="utf-8")
        forecast_doc = SKILL_DIR / "references" / "pipeline-forecast.md"
        assert forecast_doc.is_file()
        doc = forecast_doc.read_text(encoding="utf-8")
        assert "阶段概率优先" in doc and "健康分" in doc and "每日作战简报" in doc
        for text, words in (
                (skill, ("version: 5.3.0", "crm_forecast", "daily_brief",
                         "v5.1.0 更新日志")),
                (readme, ("v5.1.0", "35 工具", "7 类", "经营决策")),
                (deploy, ("35 工具", "经营决策")),
                (tracking, ("deal_amount", "forecast", "audit"))):
            for word in words:
                assert word in text, "%r 未在文档中出现" % word
        assert (SKILL_DIR / "scripts" / "daily_brief.py").is_file()

    def test_mcp_declares_35_tools(self):
        import mcp_server
        assert len(mcp_server.TOOL_SPECS) == 35
        assert {"crm_forecast", "crm_audit", "daily_brief",
                "followup_sync", "weekly_review", "crm_backup"} <= set(
            mcp_server.HANDLERS)
