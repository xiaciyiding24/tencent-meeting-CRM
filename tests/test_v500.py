#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-CRM v5.0 升级测试（test_v500.py）

覆盖：
- v5.0 审查修复的回归测试（原子存储 / 加载即修复 / 边界崩溃类）
- ai_insight_engine.py（模板/降级/截断/CLI）
- data_index.py（建索引/只读守卫/自动重建/统计/CLI demo 不落盘）
- 交付守卫（v5.0 新文件存在 + 文档版本一致）
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import ai_insight_engine  # noqa: E402
import atomic_json  # noqa: E402
import customer_tracker  # noqa: E402
import data_index  # noqa: E402
import export_reports  # noqa: E402
import generate_materials  # noqa: E402
import infer_customer  # noqa: E402
import sales_calendar  # noqa: E402
import score_meeting  # noqa: E402


def _run(script, argv, cwd=None):
    """以 -B + 禁写字节码方式跑 CLI，返回 CompletedProcess（text 模式）。

    固定剔除 DEEPSEEK_API_KEY：AI 相关 CLI 测试必须走无 key 的降级分支，
    绝不允许在测试中发起真实 API 调用。
    """
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("DEEPSEEK_API_KEY", None)
    return subprocess.run(
        [sys.executable, "-B", str(SKILL_DIR / "scripts" / script)] + argv,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=cwd, env=env, timeout=120)


# ============================================================================
# atomic_json（v5.0 存储加固）
# ============================================================================

class TestAtomicJson:
    def test_save_and_read_back(self, tmp_path):
        p = tmp_path / "a" / "b" / "data.json"
        atomic_json.save_json_atomic(str(p), {"名": "王总", "n": 1})
        assert json.loads(p.read_text(encoding="utf-8"))["名"] == "王总"

    def test_creates_missing_parent_dirs(self, tmp_path):
        p = tmp_path / "deep" / "nest" / "x.json"
        atomic_json.save_json_atomic(str(p), {"ok": True})
        assert p.exists()

    def test_rolling_bak_keeps_previous_content(self, tmp_path):
        p = tmp_path / "data.json"
        atomic_json.save_json_atomic(str(p), {"v": 1})
        atomic_json.save_json_atomic(str(p), {"v": 2})
        bak = json.loads((tmp_path / "data.json.bak").read_text(encoding="utf-8"))
        assert bak == {"v": 1}
        assert json.loads(p.read_text(encoding="utf-8")) == {"v": 2}

    def test_no_leftover_tmp_files(self, tmp_path):
        p = tmp_path / "data.json"
        atomic_json.save_json_atomic(str(p), {"v": 1})
        atomic_json.save_json_atomic(str(p), {"v": 2})
        leftovers = [f.name for f in tmp_path.iterdir()
                     if f.name.startswith(".tmp-") or f.name.startswith("tmp")]
        assert leftovers == []

    def test_unicode_not_escaped(self, tmp_path):
        p = tmp_path / "data.json"
        atomic_json.save_json_atomic(str(p), {"客户": "王总"})
        raw = p.read_text(encoding="utf-8")
        assert "王总" in raw and "\\u" not in raw

    def test_no_backup_when_disabled(self, tmp_path):
        p = tmp_path / "data.json"
        atomic_json.save_json_atomic(str(p), {"v": 1})
        atomic_json.save_json_atomic(str(p), {"v": 2}, backup=False)
        assert not (tmp_path / "data.json.bak").exists()

    def test_file_lock_context_manager_usable(self, tmp_path):
        p = tmp_path / "data.json"
        with atomic_json.FileLock(str(p)):
            atomic_json.save_json_atomic(str(p), {"inside": "lock"})
        assert json.loads(p.read_text(encoding="utf-8"))["inside"] == "lock"


# ============================================================================
# customer_tracker 加固回归
# ============================================================================

class TestCustomerTrackerHardening:
    def test_migrate_backup_keeps_original_file(self, tmp_path):
        """旧版迁移用 os.replace 改名会删掉原始文件，v5.0 起 copyfile 保留。"""
        p = tmp_path / "customers.json"
        p.write_text(json.dumps([{"name": "王总"}]), encoding="utf-8")
        store, err = customer_tracker._load_or_migrate(str(p))
        assert err is None
        assert p.exists(), "原始库文件不应被迁移流程删除"
        assert store["schema_version"] == customer_tracker.CURRENT_SCHEMA
        backups = list(tmp_path.glob("customers.json.bak.*"))
        assert backups, "迁移应留下 .bak.<时间戳> 文本副本"

    def test_load_repairs_half_broken_record(self, tmp_path):
        """缺字段记录加载即修复，后续 c["name"]/c["timeline"] 不再 KeyError。"""
        p = tmp_path / "customers.json"
        p.write_text(json.dumps({"schema_version": 1,
                                 "customers": [{"name": "只给了名字"}]}),
                     encoding="utf-8")
        store, err = customer_tracker._load_or_migrate(str(p))
        assert err is None
        c = store["customers"][0]
        assert c["timeline"] == [] and c["status"] == "active"

    def test_schema_version_string_coerced(self, tmp_path):
        p = tmp_path / "customers.json"
        p.write_text(json.dumps({"schema_version": "1", "customers": []}),
                     encoding="utf-8")
        store = customer_tracker.load_store(str(p))
        assert store["schema_version"] == 1

    def test_append_event_auto_create_prints_to_stderr(self, tmp_path, capfd):
        store = {"schema_version": 1, "customers": []}
        c = customer_tracker.append_event(
            store, "新客户", {"type": "note", "summary": "第一次接触"})
        _out, err = capfd.readouterr()
        assert c["name"] == "新客户" and "自动建档" in err

    def test_save_store_creates_bak_on_second_write(self, tmp_path):
        p = tmp_path / "customers.json"
        store = {"schema_version": 1, "customers": []}
        customer_tracker.save_store(str(p), store)
        store["customers"].append(customer_tracker.new_customer("王总"))
        customer_tracker.save_store(str(p), store)
        assert (tmp_path / "customers.json.bak").exists()


# ============================================================================
# sales_calendar 加固回归
# ============================================================================

class TestSalesCalendarHardening:
    def test_repair_event_fills_defaults(self):
        ev = {"id": "evt-1", "date": "2026-10-01", "title": "只有三个字段"}
        sales_calendar._repair_event(ev)
        for key in ("type", "customer", "time", "duration", "location",
                    "channel", "stage", "note", "status", "created_at"):
            assert key in ev

    def test_load_or_fail_repairs_events(self, tmp_path):
        p = tmp_path / "calendar.json"
        p.write_text(json.dumps({"schema_version": 1,
                                 "events": [{"date": "2026-10-01"}]}),
                     encoding="utf-8")
        store = sales_calendar._load_or_fail(str(p))
        assert store is not None
        ev = store["events"][0]
        assert ev["status"] == "open" and ev["duration"] == 30

    def test_event_start_minutes_supports_hms_and_bad_values(self):
        assert sales_calendar._event_start_minutes({"time": "09:30:15"}) == 570
        assert sales_calendar._event_start_minutes({"time": "瞎写的"}) is None
        assert sales_calendar._event_start_minutes({}) is None

    def test_event_end_minutes_bad_duration_falls_back(self):
        end = sales_calendar._event_end_minutes(
            {"time": "10:00", "duration": "不是数字"})
        assert end == 600 + 30

    def test_overdue_events_skips_bad_dates(self):
        store = {"events": [
            {"id": "e1", "date": "瞎写的", "status": "open"},
            {"id": "e2", "date": (datetime.date.today()
                                   - datetime.timedelta(days=3)).isoformat(),
             "status": "open"},
            {"id": "e3"},
        ]}
        out = sales_calendar.overdue_events(store, datetime.datetime.now())
        assert [e["id"] for e in out] == ["e2"]

    def test_followup_events_grade_case_insensitive(self):
        evs = sales_calendar.followup_events("a", datetime.date(2026, 10, 1),
                                             "王总", "投顾")
        assert evs and all(e["type"] == "followup" for e in evs)

    def test_followup_events_unknown_grade_raises(self):
        with pytest.raises(ValueError):
            sales_calendar.followup_events("X", datetime.date(2026, 10, 1),
                                           "王总", "投顾")


# ============================================================================
# 其余脚本加固回归
# ============================================================================

class TestOtherHardening:
    def test_format_card_short_suggestions_no_indexerror(self):
        """自定义词库 suggestions 为字符串/单条时不得 IndexError（v5.0 修复）。"""
        res = {
            "disc": {"counts": {}, "total_hits": 0, "main": None,
                     "secondary": None, "mixed": False, "percentages": {}},
            "stage": {"current": None, "matched_signals": []},
            "objections": [
                {"type": "价格", "example": "太贵了", "suggestions": "就一句话建议"},
                {"type": "信任", "example": "不确定", "suggestions": []},
                {"type": "时间", "example": "再考虑", "suggestions": ["一", "二", "三",
                                                              "四", "五", "六"]},
            ],
            "buying_signals": [], "churn_signals": [], "redline_hits": [],
            "next_action": "继续挖需求",
        }
        card = infer_customer.format_card(res)
        assert "就一句话建议" in card and "建议6 六" in card

    def test_format_team_empty_guard(self):
        assert score_meeting.format_team([]) == "（无可排名数据）"

    def test_generate_materials_missing_fields_returns_error_dict(self):
        """_safe_build 把缺字段/坏类型异常转为 error（不抛异常契约）。"""
        def boom(data, out_path):
            raise KeyError("solution")
        with tempfile.TemporaryDirectory() as td:
            r = generate_materials._safe_build(boom, {}, os.path.join(td, "x.docx"))
            assert "error" in r and "solution" in r["error"]
            # 最小可用数据不得抛异常，且返回 results 列表
            ok = generate_materials.generate("proposal",
                                             {"customer_name": "王总"}, td)
            assert "results" in ok and ok["count"] >= 1

    def test_generate_materials_non_dict_data(self):
        with tempfile.TemporaryDirectory() as td:
            r = generate_materials.generate("proposal", ["不是dict"], td)
            assert "error" in r

    def test_generate_materials_unknown_type(self):
        with tempfile.TemporaryDirectory() as td:
            assert "error" in generate_materials.generate("nope", {}, td)

    def test_parse_hint_card_warning_sections(self):
        text = ("══════ 会中实时提示卡 ══════\n"
                "【购买阶段】决策 —— 推进成交窗口！\n"
                "销售发言命中红线: 「保本」(1 次) —— 立即更正\n"
                "→ 策略: 直接给结论\n")
        sections = export_reports._parse_hint_card(text)
        types = [s["type"] for s in sections]
        assert "warning" in types and "heading" in types and "sub" in types

    def test_parse_score_passthrough_evaluated_json(self, tmp_path):
        """v5.0 修复：输入已是 evaluate() 结果时不得二次评估。"""
        metrics = {"salesperson": "张三", "meeting_date": "2026-10-01",
                   "product": "X", "pre": {}, "during": {}, "post": {},
                   "result": {}, "redline_hits": []}
        evaluated = score_meeting.evaluate(metrics, score_meeting.DEFAULT_WEIGHTS)
        f = tmp_path / "score.json"
        f.write_text(json.dumps(evaluated, ensure_ascii=False), encoding="utf-8")
        out = export_reports._parse_score_to_metrics("", False, str(f))
        assert out["total"] == evaluated["total"]
        assert out["dimensions"] == evaluated["dimensions"]


# ============================================================================
# ai_insight_engine（v5.0 新增）
# ============================================================================

class TestAiInsightEngine:
    def test_list_templates_seven(self):
        ts = ai_insight_engine.list_templates()
        assert len(ts) == 7
        for t in ts:
            assert t["id"] and t["title"] and t["phase"] and t["description"]

    def test_build_prompt_contains_input_and_rules(self):
        p = ai_insight_engine.build_prompt(
            "objection-response", "客户：太贵了", context="基金投顾")
        assert "客户：太贵了" in p["user"]
        assert "基金投顾" in p["user"]
        for word in ("保本", "编造"):
            assert word in p["system"]

    def test_build_prompt_empty_input_raises(self):
        with pytest.raises(ValueError):
            ai_insight_engine.build_prompt("minutes", "   ")

    def test_build_prompt_unknown_template_raises(self):
        with pytest.raises(KeyError):
            ai_insight_engine.build_prompt("no-such", "内容")

    def test_build_prompt_truncates_overlong_input(self):
        p = ai_insight_engine.build_prompt("minutes", "长" * (
            ai_insight_engine.MAX_INPUT_CHARS + 100))
        assert "截断" in p["user"]
        assert len(p["user"]) < ai_insight_engine.MAX_INPUT_CHARS + 5000

    def test_api_unavailable_without_key(self, monkeypatch):
        monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
        assert ai_insight_engine.api_available() is False
        r = ai_insight_engine.call_deepseek({"system": "s", "user": "u"})
        assert r["ok"] is False and "DEEPSEEK_API_KEY" in r["error"]

    def test_api_blank_key_also_degrades(self, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "   ")
        assert ai_insight_engine.api_available() is False

    def test_cli_json_prompt_mode(self):
        r = _run("ai_insight_engine.py",
                 ["--template", "week-review", "--text", "本周会议 3 场", "--json"])
        assert r.returncode == 0
        data = json.loads(r.stdout)
        assert data["degraded"] is False and data["content"] is None
        assert "USER" in data["prompt"]["user"] or data["prompt"]["user"]

    def test_cli_run_without_key_degrades_cleanly(self, tmp_path):
        """--run 无 key：stdout 仍是可解析 JSON（降级信息走 stderr）。"""
        env_script = _run("ai_insight_engine.py",
                          ["--template", "minutes", "--text", "销售：方案如上", "--run",
                           "--json"])
        data = json.loads(env_script.stdout)
        assert data["degraded"] is True
        assert "prompt" in data and "降级" in env_script.stderr


# ============================================================================
# data_index（v5.0 新增）
# ============================================================================

def _seed(tmp_path):
    crm = tmp_path / "customers.json"
    crm.write_text(json.dumps({"schema_version": 1, "customers": [
        {"id": "cus-1", "name": "王总", "company": "ABC", "grade": "A",
         "stage": "决策", "status": "active",
         "next_followup_date": "2020-01-01",
         "timeline": [{"date": "2026-09-30", "type": "visit", "summary": "面谈"},
                      {"date": "2026-10-01", "type": "call", "summary": "回访"}]},
        {"id": "cus-2", "name": "李姐", "company": "", "grade": "B",
         "stage": "", "status": "active", "next_followup_date": "",
         "timeline": [{"date": "2026-10-02", "type": "note", "summary": "备注"}]},
    ]}, ensure_ascii=False), encoding="utf-8")
    cal = tmp_path / "calendar.json"
    cal.write_text(json.dumps({"schema_version": 1, "events": [
        {"id": "evt-1", "type": "followup", "title": "触点", "customer": "王总",
         "date": "2026-10-05", "status": "open"},
        {"id": "evt-2", "type": "meeting_offline", "title": "拜访", "customer": "李姐",
         "date": "2026-10-06", "status": "open"},
    ]}, ensure_ascii=False), encoding="utf-8")
    return str(crm), str(cal)


class TestDataIndex:
    def test_build_index_counts(self, tmp_path):
        crm, cal = _seed(tmp_path)
        info = data_index.build_index(str(tmp_path / "i.db"), crm, cal)
        assert info["customers"] == 2
        assert info["timeline_events"] == 3
        assert info["calendar_events"] == 2

    def test_table_info_three_tables(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        names = {t["table"] for t in data_index.table_info(db)}
        assert {"customers", "timeline_events", "calendar_events", "meta"} <= names

    def test_run_query_cross_table(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        r = data_index.run_query(
            db, "SELECT c.name, COUNT(t.seq) AS n FROM customers c "
                "LEFT JOIN timeline_events t ON t.customer_id=c.id "
                "GROUP BY c.name ORDER BY c.name")
        assert [tuple(x) for x in r["rows"]] == [("李姐", 1), ("王总", 2)]

    def test_run_query_rejects_writes(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        for bad in ("DELETE FROM customers", "DROP TABLE meta",
                    "UPDATE customers SET grade='D'", "PRAGMA integrity_check"):
            with pytest.raises(ValueError):
                data_index.run_query(db, bad)

    def test_run_query_rejects_multi_statement(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        with pytest.raises(ValueError):
            data_index.run_query(db, "SELECT 1; DROP TABLE meta")

    def test_run_query_limit_truncation(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        r = data_index.run_query(db, "SELECT seq FROM timeline_events", limit=2)
        assert r["row_count"] == 2 and r["truncated"] is True

    def test_ensure_index_rebuilds_on_source_change(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        _, rebuilt = data_index.ensure_index(db, crm, cal)
        assert rebuilt is True
        _, rebuilt = data_index.ensure_index(db, crm, cal)
        assert rebuilt is False
        # 源文件更新（追加客户 + 推后 mtime）→ 自动重建
        store = json.loads(Path(crm).read_text(encoding="utf-8"))
        store["customers"].append({"id": "cus-3", "name": "新客户", "timeline": []})
        Path(crm).write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
        st = os.stat(crm)
        os.utime(crm, (st.st_atime, st.st_mtime + 10))
        _, rebuilt = data_index.ensure_index(db, crm, cal)
        assert rebuilt is True
        r = data_index.run_query(db, "SELECT COUNT(*) FROM customers")
        assert r["rows"][0][0] == 3

    def test_corrupt_index_auto_rebuilds(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = tmp_path / "i.db"
        data_index.build_index(str(db), crm, cal)
        db.write_bytes(b"not-a-sqlite-file-at-all")
        _, rebuilt = data_index.ensure_index(str(db), crm, cal)
        assert rebuilt is True
        assert data_index.run_query(str(db), "SELECT COUNT(*) FROM customers")["rows"][0][0] == 2

    def test_stats_snapshot(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        s = data_index.stats(db, datetime.datetime(2026, 10, 4, 12, 0))
        assert s["active_by_grade"].get("A") == 1
        assert s["status_counts"]["active"] == 2
        assert any(o["name"] == "王总" for o in s["overdue_customers"])
        assert s["most_touched_customers"][0][0] == "王总"

    def test_read_only_connection_rejects_insert(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        data_index.build_index(db, crm, cal)
        conn = data_index._connect_ro(db)
        try:
            import sqlite3 as _sq
            with pytest.raises(_sq.Error):
                conn.execute("INSERT INTO customers VALUES (1)")
        finally:
            conn.close()

    def test_cli_rebuild_query_stats(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        common = ["--crm", crm, "--calendar", cal, "--db", db]
        r = _run("data_index.py", common + ["rebuild"])
        assert r.returncode == 0 and "索引已重建" in r.stdout
        r = _run("data_index.py", common + ["query", "--sql",
                                            "SELECT name FROM customers", "--json"])
        assert json.loads(r.stdout)["row_count"] == 2
        r = _run("data_index.py", common + ["stats", "--json",
                                            "--now", "2026-10-04"])
        assert "王总" in r.stdout

    def test_cli_query_rejects_write(self, tmp_path):
        crm, cal = _seed(tmp_path)
        db = str(tmp_path / "i.db")
        _run("data_index.py", ["--crm", crm, "--calendar", cal, "--db", db,
                               "rebuild"])
        r = _run("data_index.py", ["--crm", crm, "--calendar", cal, "--db", db,
                                   "query", "--sql", "DELETE FROM customers"])
        assert r.returncode == 2 and "SELECT/WITH" in r.stderr

    def test_cli_demo_writes_nothing_to_cwd(self, tmp_path):
        """--demo 用临时库演示，当前目录不得出现 crm/ 或 .db 文件。"""
        work = tmp_path / "work"
        work.mkdir()
        r = _run("data_index.py", ["--demo"], cwd=str(work))
        assert r.returncode == 0
        assert list(work.iterdir()) == [], "demo 不应在工作目录留下任何文件"


# ============================================================================
# 交付守卫（v5.0 文档/文件一致性）
# ============================================================================

class TestDeliveryGuard:
    NEW_FILES = ("scripts/atomic_json.py", "scripts/ai_insight_engine.py",
                 "scripts/data_index.py", "scripts/mcp_server.py")

    def test_new_files_present(self):
        for rel in self.NEW_FILES:
            assert (SKILL_DIR / rel).is_file(), "缺少 %s" % rel

    def test_skill_frontmatter_v5(self):
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert "name: crm-sales-support" in text
        assert "version: 5.3.0" in text
        assert "v5.0.0 更新日志" in text

    def test_readme_mentions_v5_capabilities(self):
        text = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
        for word in ("MCP", "AI 洞察", "SQLite 派生索引", "v5.0.0", "v5.1.0"):
            assert word in text

    def test_no_binaries_in_package(self):
        # 注：.pytest_cache 由本次 pytest 运行自身产生，run_tests.py 负责事后清理，
        # 此处只守卫"包内容零二进制"（.pyc/.db/office 文档与缓存目录不得入库）
        bad_ext = (".pyc", ".db", ".sqlite", ".docx", ".pdf", ".pptx", ".xlsx")
        offenders = [str(p) for p in SKILL_DIR.rglob("*")
                     if p.is_file() and p.suffix.lower() in bad_ext]
        assert offenders == []
        caches = [str(p) for p in SKILL_DIR.rglob("*")
                  if p.name == "__pycache__"]
        assert caches == []
