#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tencent-meeting-OCR v3.0 升级测试（test_v300.py）

覆盖：
- sales_calendar.py：存储/冲突检测/过滤/超期/ICS/import-followup/CLI/迁移
- customer_tracker.py：CRUD/时间线/合并去重/超期告警/import-meeting/delete/迁移
- 工作流联动：infer_customer / followup_plan / score_meeting / generate_materials 的 --save-customer
- 线下拜访场景：profile/模板/样例数据
- 交付守卫：零二进制残留 + 运行期目录零残留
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

import customer_tracker  # noqa: E402
import followup_plan  # noqa: E402
import infer_customer  # noqa: E402
import sales_calendar  # noqa: E402
import score_meeting  # noqa: E402


# ============================================================================
# sales_calendar.py — 存储与冲突检测
# ============================================================================


class TestSalesCalendarStore:

    def test_load_missing_returns_empty(self, tmp_path):
        store = sales_calendar.load_store(str(tmp_path / "cal.json"))
        assert store["schema_version"] == 1
        assert store["events"] == []

    def test_add_and_reload(self, tmp_path):
        path = str(tmp_path / "cal.json")
        store = sales_calendar.load_store(path)
        ev = sales_calendar.new_event("meeting_offline", "拜访王总", "2026-09-12",
                                      customer="王总", time_str="14:00", duration=90)
        saved, conflicts, _ = sales_calendar.add_event(store, ev)
        assert saved and not conflicts
        sales_calendar.save_store(path, store)
        store2 = sales_calendar.load_store(path)
        assert len(store2["events"]) == 1
        assert store2["events"][0]["customer"] == "王总"

    def test_add_conflict_warns_but_saves_by_default(self, tmp_path):
        store = {"schema_version": 1, "events": []}
        ev1 = sales_calendar.new_event("meeting_online", "会A", "2026-09-12",
                                       time_str="14:00", duration=60)
        ev2 = sales_calendar.new_event("meeting_online", "会B", "2026-09-12", time_str="14:30")
        sales_calendar.add_event(store, ev1)
        saved, conflicts, _ = sales_calendar.add_event(store, ev2)
        assert saved, "默认模式冲突仅警告，应保存"
        assert len(conflicts) == 1

    def test_add_adjacent_no_conflict(self):
        """14:00-14:30 与 15:00 开始的事件相切不重叠，strict 也应保存。"""
        store = {"schema_version": 1, "events": []}
        ev1 = sales_calendar.new_event("meeting_online", "会A", "2026-09-12", time_str="14:00")
        ev2 = sales_calendar.new_event("meeting_online", "会B", "2026-09-12", time_str="15:00",
                                       duration=120)
        sales_calendar.add_event(store, ev1)
        saved, conflicts, _ = sales_calendar.add_event(store, ev2, strict=True)
        assert saved, "14:30 结束与 15:00 开始相切，不应判为冲突"
        assert conflicts == []

    def test_add_conflict_strict_rejects_overlap(self):
        store = {"schema_version": 1, "events": []}
        ev1 = sales_calendar.new_event("meeting_online", "会A", "2026-09-12", time_str="14:00",
                                       duration=90)
        ev2 = sales_calendar.new_event("meeting_online", "会B", "2026-09-12", time_str="15:00",
                                       duration=60)
        sales_calendar.add_event(store, ev1)
        saved, conflicts, _ = sales_calendar.add_event(store, ev2, strict=True)
        assert not saved, "14:00-15:30 与 15:00-16:00 重叠，strict 应拒绝"
        assert len(conflicts) == 1
        assert len(store["events"]) == 1, "被拒事件不应入库"

    def test_allday_same_day_is_warning_not_conflict(self):
        store = {"schema_version": 1, "events": []}
        ev1 = sales_calendar.new_event("todo", "全天待办", "2026-09-12")
        ev2 = sales_calendar.new_event("meeting_online", "定时会", "2026-09-12", time_str="14:00")
        sales_calendar.add_event(store, ev1)
        saved, conflicts, warnings = sales_calendar.add_event(store, ev2, strict=True)
        assert saved, "全天事件与定时事件不算冲突"
        assert conflicts == []
        assert len(warnings) == 1

    def test_cancelled_event_not_conflict(self):
        store = {"schema_version": 1, "events": []}
        ev1 = sales_calendar.new_event("meeting_online", "已取消会", "2026-09-12", time_str="14:00")
        ev1["status"] = "cancelled"
        sales_calendar.add_event(store, ev1)
        ev2 = sales_calendar.new_event("meeting_online", "新会", "2026-09-12", time_str="14:00")
        saved, conflicts, _ = sales_calendar.add_event(store, ev2, strict=True)
        assert saved and conflicts == []

    def test_invalid_json_raises(self, tmp_path):
        path = tmp_path / "cal.json"
        path.write_text("{bad json", encoding="utf-8")
        with pytest.raises(ValueError):
            sales_calendar.load_store(str(path))

    def test_chinese_type_alias_resolved(self):
        """中文类型名（如「线下拜访」）应反查为枚举键。"""
        assert sales_calendar.TYPE_LABEL["线下拜访"] == "meeting_offline"


# ============================================================================
# sales_calendar.py — 过滤与超期
# ============================================================================


class TestSalesCalendarFilterAndOverdue:

    @pytest.fixture()
    def events(self):
        return [
            sales_calendar.new_event("meeting_online", "线上会", "2026-09-10",
                                     customer="王总", time_str="14:00", duration=60),
            sales_calendar.new_event("meeting_offline", "拜访李姐", "2026-09-12",
                                     customer="李姐", time_str="10:00"),
            sales_calendar.new_event("followup", "[A2] 王总", "2026-09-11", customer="王总"),
        ]

    def test_filter_by_customer(self, events):
        result = sales_calendar.filter_events(events, customer="王总")
        assert len(result) == 2

    def test_filter_by_type_and_range(self, events):
        result = sales_calendar.filter_events(events, event_type="meeting_offline",
                                              date_from="2026-09-01", date_to="2026-09-30")
        assert len(result) == 1
        assert result[0]["customer"] == "李姐"

    def test_filter_by_status(self, events):
        events[0]["status"] = "done"
        result = sales_calendar.filter_events(events, status="open")
        assert len(result) == 2

    def test_overdue_past_date(self, events):
        now = datetime.datetime(2026, 9, 13, 9, 0)
        overdue = sales_calendar.overdue_events({"events": events}, now)
        titles = [e["title"] for e in overdue]
        assert "线上会" in titles and "[A2] 王总" in titles

    def test_overdue_today_ended_event(self, events):
        """今天 15:30 检查：14:00-15:00 的会已结束 → 超期。"""
        now = datetime.datetime(2026, 9, 10, 15, 30)
        overdue = sales_calendar.overdue_events({"events": events}, now)
        assert any(e["title"] == "线上会" for e in overdue)

    def test_today_ongoing_not_overdue(self, events):
        """今天 14:30 检查：14:00-15:00 的会仍在进行 → 不超期。"""
        now = datetime.datetime(2026, 9, 10, 14, 30)
        overdue = sales_calendar.overdue_events({"events": events}, now)
        assert not any(e["title"] == "线上会" for e in overdue)

    def test_done_not_overdue(self, events):
        events[0]["status"] = "done"
        now = datetime.datetime(2026, 9, 13, 9, 0)
        overdue = sales_calendar.overdue_events({"events": events}, now)
        assert not any(e["title"] == "线上会" for e in overdue)

    def test_future_not_overdue(self, events):
        now = datetime.datetime(2026, 9, 9, 9, 0)
        overdue = sales_calendar.overdue_events({"events": events}, now)
        assert overdue == []


# ============================================================================
# sales_calendar.py — ICS 导出
# ============================================================================


class TestSalesCalendarIcs:

    def test_ics_structure_and_folding(self):
        events = [
            sales_calendar.new_event("meeting_online", "与王总演示方案,议程;多 items", "2026-09-12",
                                     customer="王总", time_str="14:00", duration=45,
                                     location="腾讯会议 123-456-789"),
            sales_calendar.new_event("followup", "[A2] 王总 - 递方案", "2026-09-13", customer="王总"),
        ]
        ics = sales_calendar.build_ics(events)
        lines = ics.split("\r\n")
        assert lines[0] == "BEGIN:VCALENDAR"
        assert lines[-2] == "END:VCALENDAR"  # 末元素是尾随 CRLF 的空串
        # RFC 5545 §3.1：每行（含续行）≤ 75 octets
        for line in lines:
            if line:
                assert len(line.encode("utf-8")) <= 75, "行超 75 octets: %r" % line
        # UID 唯一
        uids = [l for l in ics.replace("\r\n ", "").split("\r\n") if l.startswith("UID:")]
        assert len(uids) == len(set(uids)) == 2
        assert "TRIGGER:-PT60M" in ics

    def test_ics_timed_and_allday_formats(self):
        timed = sales_calendar.new_event("meeting_offline", "拜访", "2026-09-12", time_str="14:00")
        allday = sales_calendar.new_event("todo", "待办", "2026-09-13")
        ics = sales_calendar.build_ics([timed, allday]).replace("\r\n ", "")
        assert "DTSTART:20260912T140000" in ics
        assert "DTEND:20260912T143000" in ics
        assert "DTSTART;VALUE=DATE:20260913" in ics

    def test_ics_escapes_special_chars(self):
        ev = sales_calendar.new_event("todo", "含分号;逗号,反斜杠\\的标题", "2026-09-13")
        ics = sales_calendar.build_ics([ev])
        assert "\\;" in ics and "\\," in ics and "\\\\" in ics

    def test_ics_custom_alarm(self):
        ev = sales_calendar.new_event("todo", "待办", "2026-09-13")
        ics = sales_calendar.build_ics([ev], alarm_minutes=1440)
        assert "TRIGGER:-PT1440M" in ics


# ============================================================================
# sales_calendar.py — import-followup 与 CLI
# ============================================================================


class TestSalesCalendarImportFollowup:

    def test_grade_a_generates_5_touchpoints(self):
        events = sales_calendar.followup_events("A", datetime.date(2026, 9, 10),
                                                "王总", "产品X")
        assert len(events) == 5
        assert all(e["type"] == "followup" for e in events)
        assert events[0]["date"] == "2026-09-10"  # A1 = T+0
        titles = [e["title"] for e in events]
        assert any(t.startswith("[A1]") for t in titles)
        assert any(t.startswith("[A5]") for t in titles)

    def test_grade_c_monthly_note_marks_first(self):
        events = sales_calendar.followup_events("C", datetime.date(2026, 9, 10),
                                                "李姐", "产品Y")
        assert len(events) == 4
        monthly = [e for e in events if "[C4]" in e["title"]][0]
        assert "每月循环" in monthly["note"]

    def test_cli_import_followup(self, tmp_path):
        db = str(tmp_path / "cal.json")
        rc = sales_calendar.main([
            "import-followup", "--grade", "A", "--name", "王总", "--date", "2026-09-10",
            "--db", db])
        assert rc == 0
        store = sales_calendar.load_store(db)
        assert len(store["events"]) == 5

    def test_followup_plan_syncs_calendar(self, tmp_path):
        """followup_plan --calendar 双入口联动。"""
        db = str(tmp_path / "cal.json")
        plan_out = str(tmp_path / "王总-plan.md")
        rc = followup_plan.main([
            "--grade", "B", "--name", "王总", "--product", "产品X", "--date", "2026-09-10",
            "--out", plan_out, "--calendar", db])
        assert rc == 0
        store = sales_calendar.load_store(db)
        assert len(store["events"]) == 5  # B 级 5 触点
        assert all(e["type"] == "followup" for e in store["events"])


class TestSalesCalendarCli:

    def test_demo_returns_0(self):
        assert sales_calendar.main(["--demo"]) == 0

    def test_add_list_done_check_flow(self, tmp_path):
        db = str(tmp_path / "cal.json")
        rc = sales_calendar.main([
            "add", "--type", "meeting_offline", "--title", "拜访王总",
            "--date", "2026-09-12", "--time", "14:00", "--customer", "王总",
            "--db", db])
        assert rc == 0
        store = sales_calendar.load_store(db)
        ev_id = store["events"][0]["id"]
        # list
        rc = sales_calendar.main(["list", "--customer", "王总", "--db", db])
        assert rc == 0
        # done
        rc = sales_calendar.main(["done", "--id", ev_id, "--db", db])
        assert rc == 0
        store = sales_calendar.load_store(db)
        assert store["events"][0]["status"] == "done"
        # done 幂等
        rc = sales_calendar.main(["done", "--id", ev_id, "--db", db])
        assert rc == 0
        # done 不存在 id
        assert sales_calendar.main(["done", "--id", "evt-nothing", "--db", db]) == 2

    def test_add_strict_conflict_returns_2(self, tmp_path):
        db = str(tmp_path / "cal.json")
        rc = sales_calendar.main([
            "add", "--type", "meeting_online", "--title", "会A",
            "--date", "2026-09-12", "--time", "14:00", "--duration", "90", "--db", db])
        assert rc == 0
        rc = sales_calendar.main([
            "add", "--type", "meeting_online", "--title", "会B",
            "--date", "2026-09-12", "--time", "15:00", "--strict", "--db", db])
        assert rc == 2
        store = sales_calendar.load_store(db)
        assert len(store["events"]) == 1, "被拒事件不应入库"

    def test_add_invalid_type_returns_2(self, tmp_path):
        rc = sales_calendar.main([
            "add", "--type", "unknown", "--title", "x", "--date", "2026-09-12",
            "--db", str(tmp_path / "cal.json")])
        assert rc == 2

    def test_add_chinese_type_alias(self, tmp_path):
        """回归：双向 TYPE_LABEL 不能把英文键误映射成中文标签（v3.0 修复）。"""
        db = str(tmp_path / "cal.json")
        assert sales_calendar.main([
            "add", "--type", "线下拜访", "--title", "拜访王总", "--date", "2026-09-12",
            "--db", db]) == 0
        store = sales_calendar.load_store(db)
        assert store["events"][0]["type"] == "meeting_offline"
        # 英文枚举同样可用
        assert sales_calendar.main([
            "add", "--type", "meeting_offline", "--title", "拜访李姐",
            "--date", "2026-09-13", "--db", db]) == 0

    def test_check_json_output(self, tmp_path):
        db = str(tmp_path / "cal.json")
        sales_calendar.main(["add", "--type", "todo", "--title", "旧待办",
                             "--date", "2026-09-01", "--db", db])
        rc = sales_calendar.main(["check", "--now", "2026-09-10 09:00",
                                  "--json", "--db", db])
        assert rc == 0
        # stdout 校验由 capsys 完成（见下）
        # 结构校验：
        store = sales_calendar.load_store(db)
        overdue = sales_calendar.overdue_events(store, datetime.datetime(2026, 9, 10, 9, 0))
        assert len(overdue) == 1

    def test_check_json_payload(self, tmp_path, capsys):
        db = str(tmp_path / "cal.json")
        sales_calendar.main(["add", "--type", "todo", "--title", "旧待办",
                             "--date", "2026-09-01", "--db", db])
        capsys.readouterr()  # 清空 add 的输出，只校验 check 的 JSON
        sales_calendar.main(["check", "--now", "2026-09-10 09:00", "--json", "--db", db])
        payload = json.loads(capsys.readouterr().out)
        assert payload["count"] == 1
        assert payload["events"][0]["title"] == "旧待办"

    def test_cli_subprocess_demo(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SKILL_DIR / "scripts" / "sales_calendar.py"), "--demo"],
            capture_output=True, text=True, cwd=str(SKILL_DIR),
        )
        assert r.returncode == 0
        assert "销售日历" in r.stdout

    def test_no_version_file_loads_as_v1(self, tmp_path):
        """无 schema_version 的旧文件能正常加载（向后兼容）。"""
        path = tmp_path / "cal.json"
        path.write_text(json.dumps({"events": []}, ensure_ascii=False), encoding="utf-8")
        store = sales_calendar.load_store(str(path))
        assert store["schema_version"] == 1


# ============================================================================
# customer_tracker.py — CRUD 与时间线
# ============================================================================


class TestCustomerTrackerCrud:

    def test_add_show_list(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        assert customer_tracker.main([
            "add", "--name", "王总", "--company", "ABC科技", "--grade", "A",
            "--stage", "决策", "--disc", "D", "--next-followup", "2026-09-12",
            "--crm", crm]) == 0
        # 同名拒绝
        assert customer_tracker.main(["add", "--name", "王总", "--crm", crm]) == 2
        # show
        assert customer_tracker.main(["show", "--name", "王总", "--crm", crm]) == 0
        assert customer_tracker.main(["show", "--name", "不存在", "--crm", crm]) == 2
        # list 过滤
        customer_tracker.main(["add", "--name", "李姐", "--grade", "C", "--crm", crm])
        assert customer_tracker.main(["list", "--grade", "A", "--crm", crm]) == 0
        store = customer_tracker.load_store(crm)
        a_grade = [c for c in store["customers"] if c["grade"] == "A"]
        assert len(a_grade) == 1 and a_grade[0]["name"] == "王总"

    def test_update_fields(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        rc = customer_tracker.main([
            "update", "--name", "王总", "--grade", "B", "--stage", "比较",
            "--next-followup", "2026-09-20", "--status", "won", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = store["customers"][0]
        assert c["grade"] == "B" and c["stage"] == "比较"
        assert c["next_followup_date"] == "2026-09-20" and c["status"] == "won"

    def test_update_invalid_grade_returns_2(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        assert customer_tracker.main([
            "update", "--name", "王总", "--grade", "S", "--crm", crm]) == 2

    def test_log_autocreate_and_next_followup(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        rc = customer_tracker.main([
            "log", "--name", "李姐", "--type", "visit", "--summary", "现场签约面谈",
            "--date", "2026-09-10", "--next-followup", "2026-09-15", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "李姐")
        assert c is not None, "log 应自动建档"
        assert len(c["timeline"]) == 1
        assert c["timeline"][0]["type"] == "visit"
        assert c["next_followup_date"] == "2026-09-15"

    def test_log_invalid_type_returns_2(self, tmp_path):
        assert customer_tracker.main([
            "log", "--name", "李姐", "--type", "invalid", "--summary", "x",
            "--crm", str(tmp_path / "crm.json")]) == 2

    def test_log_chinese_type_alias(self, tmp_path):
        """回归：双向 TIMELINE_LABEL 不能把英文键误映射成中文标签（v3.0 修复）。"""
        crm = str(tmp_path / "crm.json")
        assert customer_tracker.main([
            "log", "--name", "李姐", "--type", "线下拜访", "--summary", "现场沟通",
            "--date", "2026-09-10", "--crm", crm]) == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "李姐")
        assert c["timeline"][0]["type"] == "visit"


# ============================================================================
# customer_tracker.py — 合并去重 / 超期 / 迁移 / 导入 / 删除
# ============================================================================


class TestCustomerTrackerMerge:

    def test_merge_timeline_and_fields(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--grade", "A",
                               "--next-followup", "2026-09-15", "--crm", crm])
        customer_tracker.main(["add", "--name", "王总-ABC", "--company", "ABC科技",
                               "--next-followup", "2026-09-12", "--crm", crm])
        customer_tracker.main(["log", "--name", "王总-ABC", "--type", "call",
                               "--summary", "电话沟通", "--date", "2026-09-09", "--crm", crm])
        rc = customer_tracker.main([
            "merge", "--primary", "王总", "--secondary", "王总-ABC", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        assert len(store["customers"]) == 1
        c = store["customers"][0]
        assert c["company"] == "ABC科技", "primary 空字段应吸收 secondary 值"
        assert c["next_followup_date"] == "2026-09-12", "下次跟进取较早者"
        assert len(c["timeline"]) == 1 and c["timeline"][0]["type"] == "call"

    def test_merge_missing_secondary_returns_2(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        assert customer_tracker.main([
            "merge", "--primary", "王总", "--secondary", "无此人", "--crm", crm]) == 2

    def test_merge_same_customer_error(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        store, _ = customer_tracker._load_or_migrate(crm)
        merged, err = customer_tracker.merge_customers(store, "王总", "王总")
        assert merged is None and err


class TestCustomerTrackerOverdue:

    def test_overdue_active_only(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王A", "--next-followup", "2026-09-01",
                               "--crm", crm])
        customer_tracker.main(["add", "--name", "王B", "--next-followup", "2026-09-01",
                               "--status", "won", "--crm", crm])
        customer_tracker.main(["add", "--name", "王C", "--next-followup", "2026-09-20",
                               "--crm", crm])
        store = customer_tracker.load_store(crm)
        items = customer_tracker.overdue_customers(store, datetime.datetime(2026, 9, 10, 9, 0))
        names = [c["name"] for c, _ in items]
        assert names == ["王A"], "won 客户与未到期客户不应告警"
        assert items[0][1] == 9, "超期天数应为 9 天"

    def test_check_overdue_json(self, tmp_path, capsys):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王A", "--grade", "A",
                               "--next-followup", "2026-09-01", "--crm", crm])
        capsys.readouterr()  # 清空 add 的输出，只校验 check-overdue 的 JSON
        rc = customer_tracker.main([
            "check-overdue", "--now", "2026-09-10", "--json", "--crm", crm])
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["count"] == 1
        assert payload["customers"][0]["name"] == "王A"

    def test_list_overdue_filter(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王A", "--next-followup", "2026-09-01",
                               "--crm", crm])
        customer_tracker.main(["add", "--name", "王C", "--next-followup", "2026-09-20",
                               "--crm", crm])
        rc = customer_tracker.main([
            "list", "--overdue", "--now", "2026-09-10", "--json", "--crm", crm])
        assert rc == 0
        # 由 overdue_customers 直接验证
        store = customer_tracker.load_store(crm)
        items = customer_tracker.overdue_customers(store, datetime.datetime(2026, 9, 10))
        assert len(items) == 1


class TestCustomerTrackerMigration:

    def test_v0_top_level_array_migrated(self, tmp_path):
        """v0 旧格式（顶层数组）加载时自动迁移到当前 schema 并备份。"""
        crm = tmp_path / "crm.json"
        legacy = [{"name": "王总", "timeline": [{"date": "2026-09-01", "type": "call",
                                                 "summary": "旧记录"}]}]
        crm.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        store, err = customer_tracker._load_or_migrate(str(crm))
        assert err is None
        assert store["schema_version"] == customer_tracker.CURRENT_SCHEMA == 3
        c = store["customers"][0]
        for field in ("id", "company", "grade", "status", "created_at"):
            assert field in c, "v0→v1 迁移应补齐字段 %s" % field
        assert c["deal_amount"] == 0.0 and c["expected_close"] == "", \
            "v1→v2 迁移应补齐金额与预计成交日"
        assert c["timeline"][0]["summary"] == "旧记录"
        # 备份文件（文本 .bak.<ts>）应存在
        baks = list(tmp_path.glob("crm.json.bak.*"))
        assert len(baks) == 1

    def test_corrupt_json_returns_2(self, tmp_path):
        crm = tmp_path / "crm.json"
        crm.write_text("{bad", encoding="utf-8")
        assert customer_tracker.main(["list", "--crm", str(crm)]) == 2

    def test_migration_chain_applies_in_order(self, monkeypatch):
        """迁移链钩子：注入 1→2 迁移函数并抬升 CURRENT_SCHEMA，验证链式应用。"""
        store = {"schema_version": 0, "customers": [{"name": "王总"}]}
        calls = []

        def fake_1_to_2(s):
            calls.append("1→2")
            s["v2_flag"] = True

        monkeypatch.setattr(customer_tracker, "_MIGRATIONS",
                            {0: customer_tracker._migrate_0_to_1, 1: fake_1_to_2})
        monkeypatch.setattr(customer_tracker, "CURRENT_SCHEMA", 2)
        changed = customer_tracker.migrate(store)
        assert changed is True
        assert calls == ["1→2"]
        assert store["schema_version"] == 2
        assert store.get("v2_flag") is True
        assert store["customers"][0].get("id"), "v0→v1 迁移应已先行补齐字段"


class TestCustomerTrackerImportMeeting:

    def _write_state(self, tmp_path, platform="tencent-meeting"):
        state = {
            "meeting_id": "王总-2026-09-10",
            "current_phase": "D",
            "profile_industry": "b2b-saas",
            "profile_platform": platform,
            "customer_name": "王总",
            "meeting_date": "2026-09-10",
            "phase_b": {"disc_main": "D", "stage": "决策", "redline_count": 0},
            "phase_c": {"grade": "A", "followup_plan_path": "followups/王总-plan.md"},
            "phase_d": {"score": 78.0, "grade": "B"},
        }
        d = tmp_path / "sales-meetings" / "王总-2026-09-10"
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        return str(tmp_path / "sales-meetings")

    def test_import_online_state(self, tmp_path):
        meetings_dir = self._write_state(tmp_path)
        crm = str(tmp_path / "crm.json")
        rc = customer_tracker.main([
            "import-meeting", "--meeting-id", "王总-2026-09-10",
            "--sales-meetings-dir", meetings_dir, "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "王总")
        assert c["disc"]["main"] == "D"
        assert c["stage"] == "决策" and c["grade"] == "A"
        assert c["timeline"][0]["type"] == "meeting_online"
        assert "考核 78.0" in c["timeline"][0]["summary"]

    def test_import_offline_state_uses_offline_type(self, tmp_path):
        meetings_dir = self._write_state(tmp_path, platform="offline-visit")
        crm = str(tmp_path / "crm.json")
        customer_tracker.main([
            "import-meeting", "--meeting-id", "王总-2026-09-10",
            "--sales-meetings-dir", meetings_dir, "--crm", crm])
        store = customer_tracker.load_store(crm)
        assert store["customers"][0]["timeline"][0]["type"] == "meeting_offline"

    def test_import_missing_returns_2(self, tmp_path):
        assert customer_tracker.main([
            "import-meeting", "--meeting-id", "不存在",
            "--sales-meetings-dir", str(tmp_path), "--crm",
            str(tmp_path / "crm.json")]) == 2


class TestCustomerTrackerDelete:

    def test_delete_requires_yes(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        assert customer_tracker.main(["delete", "--name", "王总", "--crm", crm]) == 2
        store = customer_tracker.load_store(crm)
        assert len(store["customers"]) == 1, "无 --yes 不应删除"

    def test_delete_with_yes(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        customer_tracker.main(["add", "--name", "王总", "--crm", crm])
        assert customer_tracker.main(["delete", "--name", "王总", "--yes", "--crm", crm]) == 0
        store = customer_tracker.load_store(crm)
        assert store["customers"] == []


class TestCustomerTrackerCli:

    def test_demo_returns_0(self):
        assert customer_tracker.main(["--demo"]) == 0

    def test_cli_subprocess_demo(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SKILL_DIR / "scripts" / "customer_tracker.py"), "--demo"],
            capture_output=True, text=True, cwd=str(SKILL_DIR),
        )
        assert r.returncode == 0
        assert "客户档案" in r.stdout

    def test_upsert_event_patch_whitelist(self, tmp_path):
        """patch 只允许白名单字段，防误写任意键。"""
        crm = str(tmp_path / "crm.json")
        customer, err = customer_tracker.upsert_event(crm, "王总", {
            "type": "note", "summary": "测试"}, patch={"grade": "A", "hacked": True})
        assert err is None
        assert "hacked" not in customer


# ============================================================================
# 工作流联动（Phase B/C/D/E → 客户档案自动沉淀）
# ============================================================================


class TestWorkflowIntegration:

    def test_infer_customer_save(self, tmp_path, capsys):
        transcript = tmp_path / "notes.txt"
        transcript.write_text(
            "客户：你们这个产品具体是做什么的？多少钱？\n"
            "销售：我们帮您把线索管起来。\n"
            "客户：太贵了吧，能不能便宜点？和别家有什么区别？\n"
            "销售：我帮您算笔账。\n"
            "客户：如果定的话，怎么付款？\n", encoding="utf-8")
        crm = str(tmp_path / "crm.json")
        rc = infer_customer.main([str(transcript), "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "王总")
        assert c is not None, "--save-customer 应自动建档"
        assert c["disc"]["main"] in ("D", "I", "S", "C")
        assert c["stage"] in ("认知", "兴趣", "比较", "决策", "行动")
        assert any(e["type"] == "analysis" for e in c["timeline"])
        assert "异议" in c["timeline"][-1]["summary"]

    def test_infer_customer_demo_no_write(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        rc = infer_customer.main(["--demo", "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        assert not os.path.exists(crm), "--demo 不应写客户档案"

    def test_followup_plan_save_customer(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        meeting_date = datetime.date.today()
        expected_next = followup_plan.touchpoint_date(meeting_date, 0).isoformat()
        rc = followup_plan.main([
            "--grade", "A", "--name", "王总", "--product", "产品X",
            "--out", str(tmp_path / "plan.md"), "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "王总")
        assert c["grade"] == "A"
        assert c["next_followup_date"] == expected_next, "下次跟进应为首个触点日期"
        assert any(e["type"] == "followup_plan" for e in c["timeline"])

    def test_followup_plan_demo_no_write(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        rc = followup_plan.main(["--demo", "--save-customer", "王总", "--crm", crm,
                                 "--calendar", str(tmp_path / "cal.json")])
        assert rc == 0
        assert not os.path.exists(crm)
        assert not os.path.exists(str(tmp_path / "cal.json"))

    def test_score_meeting_save(self, tmp_path):
        metrics = tmp_path / "m.json"
        metrics.write_text(json.dumps({
            "salesperson": "张三", "meeting_date": "2026-09-10", "product": "产品X",
            "pre": {"notice_lead_hours": 24, "materials_ready": True, "customer_warmup": True},
            "during": {"on_time": True, "planned_minutes": 45, "actual_minutes": 45,
                       "open_questions": 5, "objections_raised": 2, "objections_resolved": 2,
                       "customer_talk_ratio": 0.4, "camera_ok": True, "hint_card_used": True},
            "post": {"minutes_sent_hours": 1, "followups_planned": 4, "followups_done": 4,
                     "crm_complete": True},
            "result": {"outcome": "下单", "order_amount": 10000},
            "redline_violations": 0,
        }, ensure_ascii=False), encoding="utf-8")
        crm = str(tmp_path / "crm.json")
        rc = score_meeting.main(["--metrics", str(metrics), "--save-customer", "王总",
                                 "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "王总")
        scoring = [e for e in c["timeline"] if e["type"] == "scoring"]
        assert len(scoring) == 1
        assert "考核评分" in scoring[0]["summary"]
        assert "grade" not in scoring[0], "考核不覆盖客户分级"
        # 客户分级字段不应被考核写入
        assert c.get("grade", "") in ("", "A", "B", "C", "D")

    def test_score_meeting_demo_no_write(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        rc = score_meeting.main(["--demo", "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        assert not os.path.exists(crm)

    def test_generate_materials_save(self, tmp_path):
        pytest.importorskip("docx")
        data = {
            "customer_name": "王总", "product_name": "产品X",
            "pain_points": ["痛点"], "solution": [{"name": "模块", "desc": "描述", "value": "价值"}],
            "implementation": [{"phase": "第1周", "task": "任务"}],
            "pricing": [{"plan": "标准版", "seats": "10席", "price": "¥1000", "support": "在线"}],
        }
        data_path = tmp_path / "data.json"
        data_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        crm = str(tmp_path / "crm.json")
        import generate_materials
        rc = generate_materials.main([
            "--type", "proposal", "--input", str(data_path),
            "--output", str(tmp_path / "out"), "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        store = customer_tracker.load_store(crm)
        c = customer_tracker.find_customer(store, "王总")
        materials = [e for e in c["timeline"] if e["type"] == "materials"]
        assert len(materials) == 1
        assert materials[0]["details"]["material_type"] == "proposal"
        assert len(materials[0]["details"]["files"]) >= 1

    def test_generate_materials_demo_no_write(self, tmp_path):
        crm = str(tmp_path / "crm.json")
        import generate_materials
        rc = generate_materials.main([
            "--type", "proposal", "--demo", "--output", str(tmp_path / "out"),
            "--save-customer", "王总", "--crm", crm])
        assert rc == 0
        assert not os.path.exists(crm), "--demo 不应写客户档案"


# ============================================================================
# 线下拜访场景（v3.0）
# ============================================================================


class TestOfflineScenario:

    def test_platform_profile_exists(self):
        p = SKILL_DIR / "references" / "platform-offline-visit.md"
        assert p.exists()
        text = p.read_text(encoding="utf-8")
        assert "线下拜访" in text
        assert "meeting_offline" in text
        assert "双录" in text, "线下合规应含保险双录要求"

    def test_visit_templates_exist(self):
        notice = SKILL_DIR / "templates" / "visit-notice.md"
        minutes = SKILL_DIR / "templates" / "visit-minutes.md"
        assert notice.exists() and minutes.exists()
        assert "录音" in notice.read_text(encoding="utf-8"), "拜访通知应含录音同意告知"
        assert "现场观察" in minutes.read_text(encoding="utf-8"), "拜访纪要应含线下观察维度"

    def test_samples_valid_json(self):
        cal = json.loads((SKILL_DIR / "references" / "sample_calendar.json")
                         .read_text(encoding="utf-8"))
        assert cal["schema_version"] == 1
        types = {e["type"] for e in cal["events"]}
        assert {"pre_invite", "meeting_online", "meeting_offline", "followup", "todo"} <= types
        crm = json.loads((SKILL_DIR / "references" / "sample_customers.json")
                         .read_text(encoding="utf-8"))
        assert crm["schema_version"] == customer_tracker.CURRENT_SCHEMA
        assert any(c["name"] == "李姐" for c in crm["customers"])
        assert all("deal_amount" in c and "expected_close" in c
                   for c in crm["customers"])

    def test_offline_transcript_reuses_infer(self, tmp_path):
        """线下速记无 OCR，直接走 infer_customer 分析（场景复用验证）。"""
        notes = tmp_path / "visit_notes.txt"
        notes.write_text(
            "客户：稳定吗？出问题怎么办？售后有保障吗？\n"
            "销售：我们有完整的售后政策。\n"
            "客户：我和家里人商量一下，不着急。\n", encoding="utf-8")
        res = infer_customer.analyze(notes.read_text(encoding="utf-8").splitlines(), 30)
        assert res["disc"]["main"] == "S", "稳健型关键词应命中 S"
        assert res["stage"]["current"] is None or res["stage"]["current"] in (
            "认知", "兴趣", "比较", "决策", "行动")


# ============================================================================
# 交付守卫（零二进制残留 + 运行期目录零残留）
# ============================================================================


class TestDeliverableGuard:

    BINARY_EXTS = {".pyc", ".pyo", ".docx", ".doc", ".pdf", ".pptx", ".xlsx",
                   ".xls", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
                   ".ico", ".zip", ".exe", ".dll", ".db"}

    def test_no_binary_files_in_skill_dir(self):
        """WorkBuddy 上传规范：纯文本、无二进制残留（__pycache__ 除外，由 run_tests 清理）。"""
        offenders = []
        for p in SKILL_DIR.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(SKILL_DIR)
            if "__pycache__" in rel.parts:
                continue  # 运行期缓存由 run_tests.py 兜底清理
            if rel.as_posix() == "assets/cover.png":
                continue  # README 功能配图：唯一豁免的文档资产
            if p.suffix.lower() in self.BINARY_EXTS:
                offenders.append(str(rel))
        assert offenders == [], "发现二进制残留（上传会被拒）: %s" % offenders

    def test_no_runtime_data_dirs_in_skill_dir(self):
        """crm/ 与 sales-calendar/ 运行期数据目录不应存在于 skill 目录。"""
        assert not (SKILL_DIR / "crm").exists(), "crm/ 运行期目录残留"
        assert not (SKILL_DIR / "sales-calendar").exists(), "sales-calendar/ 运行期目录残留"
        # followups/ 允许存在示例文件，但不应有运行期 JSON/ICS
        followups = SKILL_DIR / "followups"
        if followups.exists():
            for f in followups.iterdir():
                assert f.suffix not in (".json", ".ics"), "followups/ 运行期产物残留: %s" % f.name

    def test_scripts_directory_depth_within_two_levels(self):
        """WorkBuddy 两级目录约束：各包内目录下不应再有子目录（__pycache__ 运行期缓存除外）。"""
        for sub in ("scripts", "templates", "references"):
            d = SKILL_DIR / sub
            if not d.exists():
                continue
            for child in d.iterdir():
                if child.name == "__pycache__":
                    continue  # 运行期缓存由 run_tests.py 兜底清理
                assert child.is_file(), "%s 下不允许三级嵌套目录: %s" % (sub, child.name)


# ============================================================================
# 品牌守卫（v4.0 定位迁移：OCR → CRM）
# ============================================================================


class TestBrandGuard:
    """v4.0 品牌迁移守卫：name 已改为 crm-sales-support，OCR 降级为可选录入手段。"""

    def test_skill_frontmatter_name_is_crm(self):
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        # 只校验 frontmatter（首个 --- 到第二个 --- 之间），正文中历史日志允许出现旧名
        fm = text.split("---", 2)[1]
        assert "name: crm-sales-support" in fm
        assert "name: ocr-sales-support" not in fm

    def test_skill_description_is_crm_oriented(self):
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert "CRM 销售支持与客户管理系统" in text
        # OCR 应以「可选录入手段」定位出现，而非核心卖点
        assert "可选录入手段" in text or "可选手段" in text

    def test_readme_title_is_crm(self):
        text = (SKILL_DIR / "README.md").read_text(encoding="utf-8")
        assert "CRM 销售支持与客户管理系统" in text

    def test_export_reports_brand_string(self):
        """export_reports.py 的 PPT 结尾与 CLI description 已迁移为 CRM 品牌。"""
        src = (SKILL_DIR / "scripts" / "export_reports.py").read_text(encoding="utf-8")
        assert "CRM 销售支持" in src
        assert "腾讯会议销售支持" not in src

    def test_ocr_scripts_positioned_as_optional(self):
        """ocr_capture/ocr_enhance docstring 已标注「可选录入手段之一」定位。"""
        for name in ("ocr_capture.py", "ocr_enhance.py"):
            src = (SKILL_DIR / "scripts" / name).read_text(encoding="utf-8")
            assert "可选录入手段之一" in src, "%s 缺少可选录入手段定位" % name


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
