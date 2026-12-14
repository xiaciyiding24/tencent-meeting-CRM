#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.2 新增能力测试：跟进同步 / 销售周报 / 数据备份恢复 / MCP 扩展 / 上传自检。

覆盖重点：
- followup_sync 幂等（同客户同日不重复建）、超期改今天、窗口过滤、非法日期、CLI 落盘
- weekly_review 口径（触达/会议/成交近似归属/管道快照）、七章 Markdown、空数据
- crm_backup manifest+SHA256、往返恢复、必须 --yes、zip-slip 与哈希篡改拒绝、只覆盖不删
- MCP 32 工具规格一致、新 handler 可调用
- 工具链 frontmatter 必填项与版本一致性
"""
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import crm_backup         # noqa: E402
import customer_tracker   # noqa: E402
import followup_sync      # noqa: E402
import mcp_server         # noqa: E402
import sales_calendar     # noqa: E402
import weekly_review      # noqa: E402


# ── 测试夹具 ────────────────────────────────────────────────────────────────

def _customer(name="王总", **kw):
    base = {
        "id": "cus-%s" % name, "name": name, "company": "ABC科技",
        "phone": "13800000000", "channel": "微信", "source": "老客户推荐",
        "disc": {"main": "D"}, "stage": "决策", "grade": "A", "status": "active",
        "next_followup_date": "2026-12-03", "deal_amount": 180000.0,
        "expected_close": "2026-12-20", "created_at": "2026-12-01T09:00:00",
        "updated_at": "2026-12-01T09:00:00", "timeline": [],
    }
    base.update(kw)
    return base


def _crm(*customers):
    return {"schema_version": customer_tracker.CURRENT_SCHEMA,
            "customers": list(customers)}


def _event(customer="王总", date="2026-12-03", etype="followup",
           status="open", note="", time_str=""):
    return {"id": "evt-%s-%s" % (customer, date), "type": etype, "title": "跟进",
            "customer": customer, "date": date, "time": time_str,
            "duration": 30, "note": note, "status": status}


def _cal(*events):
    return {"schema_version": 1, "events": list(events)}


NOW = customer_tracker.datetime.datetime(2026, 12, 2, 9, 0)


# ============================================================
# 1. 跟进同步
# ============================================================

class TestFollowupSync:
    def test_create_in_window(self):
        plan = followup_sync.build_plan(_crm(_customer()), _cal(), NOW, days=7)
        assert plan["summary"]["create"] == 1
        item = plan["items"][0]
        assert item["status"] == "create"
        assert item["date"] == "2026-12-03"
        assert item["title"] == "跟进 王总"

    def test_skip_existing_same_day(self):
        plan = followup_sync.build_plan(
            _crm(_customer()), _cal(_event(date="2026-12-03")), NOW, days=7)
        assert plan["summary"]["create"] == 0
        assert plan["items"][0]["status"] == "exists"

    def test_overdue_moves_to_today(self):
        plan = followup_sync.build_plan(
            _crm(_customer(next_followup_date="2026-11-20")), _cal(), NOW,
            days=0, only_overdue=True)
        item = plan["items"][0]
        assert item["status"] == "create"
        assert item["date"] == "2026-12-02"
        assert item["due_date"] == "2026-11-20"
        assert item["overdue_days"] == 12
        assert "原定 2026-11-20" in item["note"]

    def test_only_overdue_ignores_future(self):
        crm = _crm(_customer(next_followup_date="2026-12-05"))
        plan = followup_sync.build_plan(crm, _cal(), NOW, days=7, only_overdue=True)
        assert plan["summary"]["create"] == 0
        assert plan["items"][0]["status"] == "out_of_window"

    def test_invalid_date_reported(self):
        plan = followup_sync.build_plan(
            _crm(_customer(next_followup_date="2026-13-01")), _cal(), NOW)
        assert plan["summary"]["invalid_date"] == 1
        assert "非法" in plan["items"][0]["reason"]

    def test_out_of_window(self):
        plan = followup_sync.build_plan(
            _crm(_customer(next_followup_date="2026-12-20")), _cal(), NOW, days=7)
        assert plan["summary"]["create"] == 0
        assert plan["items"][0]["status"] == "out_of_window"

    def test_won_customer_ignored(self):
        plan = followup_sync.build_plan(
            _crm(_customer(status="won")), _cal(), NOW)
        assert plan["items"] == []

    def test_apply_is_idempotent(self):
        crm = _crm(_customer())
        cal = _cal()
        plan = followup_sync.build_plan(crm, cal, NOW, days=7)
        created, skipped = followup_sync.apply_plan(plan, cal)
        assert len(created) == 1 and not skipped
        assert len(cal["events"]) == 1
        plan2 = followup_sync.build_plan(crm, cal, NOW, days=7)
        assert plan2["summary"]["exists"] == 1
        assert plan2["summary"]["create"] == 0

    def test_overdue_apply_is_idempotent(self):
        crm = _crm(_customer(next_followup_date="2026-11-20"))
        cal = _cal()
        plan = followup_sync.build_plan(crm, cal, NOW, days=0, only_overdue=True)
        followup_sync.apply_plan(plan, cal)
        plan2 = followup_sync.build_plan(crm, cal, NOW, days=0, only_overdue=True)
        assert plan2["summary"]["exists"] == 1
        assert plan2["summary"]["create"] == 0

    def test_same_day_conflict_warns_but_saves(self):
        crm = _crm(_customer())
        cal = _cal(_event(etype="meeting_online", time_str="10:00"))
        plan = followup_sync.build_plan(crm, cal, NOW, days=7)
        created, skipped = followup_sync.apply_plan(plan, cal)
        assert len(created) == 1
        assert created[0]["conflict_warnings"] == 1

    def test_cli_dry_run_does_not_write(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "crm").mkdir()
        (tmp_path / "crm" / "customers.json").write_text(
            json.dumps(_crm(_customer(next_followup_date="2026-11-20")), ensure_ascii=False),
            encoding="utf-8")
        before = (tmp_path / "crm" / "customers.json").read_text(encoding="utf-8")
        rc = followup_sync.main(["--now", "2026-12-02", "--only-overdue", "--dry-run"])
        assert rc == 0
        assert not (tmp_path / "sales-calendar" / "calendar.json").exists()
        assert (tmp_path / "crm" / "customers.json").read_text(encoding="utf-8") == before
        assert "预演模式" in capsys.readouterr().out

    def test_cli_writes_then_idempotent(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "crm").mkdir()
        (tmp_path / "crm" / "customers.json").write_text(
            json.dumps(_crm(_customer()), ensure_ascii=False), encoding="utf-8")
        assert followup_sync.main(["--now", "2026-12-02"]) == 0
        cal = json.loads((tmp_path / "sales-calendar" / "calendar.json")
                         .read_text(encoding="utf-8"))
        assert len(cal["events"]) == 1
        assert followup_sync.main(["--now", "2026-12-02"]) == 0
        cal = json.loads((tmp_path / "sales-calendar" / "calendar.json")
                         .read_text(encoding="utf-8"))
        assert len(cal["events"]) == 1


# ============================================================
# 2. 销售周报
# ============================================================

class TestWeeklyReview:
    def _payload(self):
        crm = _crm(
            _customer(
                name="王总", timeline=[
                    {"date": "2026-11-30", "type": "meeting_online", "summary": "方案评审"},
                    {"date": "2026-12-01", "type": "message", "summary": "发报价"},
                ],
            ),
            _customer(
                name="李姐", status="won", grade="B", stage="行动",
                deal_amount=60000.0, updated_at="2026-12-01T18:00:00",
                next_followup_date="2026-12-06", timeline=[],
            ),
            _customer(
                name="赵经理", status="lost", grade="C", stage="比较",
                deal_amount=30000.0, updated_at="2026-11-29T10:00:00",
                next_followup_date="", timeline=[],
            ),
        )
        cal = _cal(
            _event("王总", "2026-11-30", etype="meeting_online", status="done"),
            _event("李姐", "2026-12-05", etype="meeting_offline", status="open"),
        )
        return weekly_review.build_review(crm, cal, NOW, days=7)

    def test_summary_counts(self):
        payload = self._payload()
        s = payload["summary"]
        assert s["active_customers"] == 1       # won/lost 不计入在跟
        assert s["new_customers"] == 3          # 三人 created_at 均在窗口内
        assert s["touches"] == 2
        assert s["meetings"] == 1               # 12-05 的会议在未来窗口，不计入本周
        assert s["won"] == 1 and s["lost"] == 1
        assert s["calendar_events"] == 1
        assert s["calendar_done"] == 1
        assert s["completion_rate"] == 100.0

    def test_period_and_next_week(self):
        payload = self._payload()
        assert payload["period"]["start"] == "2026-11-26"
        assert payload["period"]["end"] == "2026-12-02"
        names = [x["customer"] for x in payload["next_week"]["followups"]]
        assert names == ["王总"]                 # 只排 active 客户，won 不再跟进

    def test_touch_and_touched_ranking(self):
        payload = self._payload()
        types = {row["type"]: row["count"] for row in payload["touches_by_type"]}
        assert types == {"meeting_online": 1, "message": 1}
        assert payload["top_touched"][0]["name"] == "王总"

    def test_markdown_has_all_sections(self):
        md = weekly_review.format_markdown(self._payload())
        for heading in ("## 一、本周概览", "## 二、客户触达", "## 三、会议与拜访",
                        "## 四、成单与流失", "## 五、风险与数据质量",
                        "## 六、下周计划", "## 七、建议动作"):
            assert heading in md

    def test_empty_data_safe(self):
        payload = weekly_review.build_review(_crm(), _cal(), NOW, days=7)
        assert payload["summary"]["touches"] == 0
        assert payload["summary"]["completion_rate"] == 0.0
        assert payload["suggestions"]
        md = weekly_review.format_markdown(payload)
        assert "本周没有记录任何沟通触达" in md

    def test_overdue_suggestion(self):
        crm = _crm(_customer(next_followup_date="2026-11-01"))
        payload = weekly_review.build_review(crm, _cal(), NOW, days=7)
        assert any("超期" in s for s in payload["suggestions"])

    def test_json_serializable(self):
        json.dumps(self._payload(), ensure_ascii=False)

    def test_cli_out_file(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "crm").mkdir()
        (tmp_path / "crm" / "customers.json").write_text(
            json.dumps(_crm(_customer()), ensure_ascii=False), encoding="utf-8")
        out = tmp_path / "exports" / "week.md"
        rc = weekly_review.main(["--now", "2026-12-02", "--out", str(out)])
        assert rc == 0
        text = out.read_text(encoding="utf-8")
        assert "# 销售周报" in text and "## 七、建议动作" in text


# ============================================================
# 3. 备份与恢复
# ============================================================

def _seed_workspace(tmp_path):
    (tmp_path / "crm").mkdir()
    (tmp_path / "sales-calendar").mkdir()
    crm_data = _crm(_customer())
    (tmp_path / "crm" / "customers.json").write_text(
        json.dumps(crm_data, ensure_ascii=False, indent=2), encoding="utf-8")
    (tmp_path / "sales-calendar" / "calendar.json").write_text(
        json.dumps(_cal(_event()), ensure_ascii=False, indent=2), encoding="utf-8")
    return crm_data


class TestBackup:
    def test_create_manifest_and_entries(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        assert info["count"] == 2
        with zipfile.ZipFile(info["path"]) as zf:
            names = set(zf.namelist())
            assert {"manifest.json", "crm/customers.json",
                    "sales-calendar/calendar.json"} <= names
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["schema"] == crm_backup.BACKUP_SCHEMA
        assert len(manifest["files"]) == 2
        assert all(len(f["sha256"]) == 64 for f in manifest["files"])

    def test_list_backups(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        items = crm_backup.list_backups("backups")
        assert len(items) == 1
        assert items[0]["valid"] is True
        assert items[0]["count"] == 2
        assert Path(items[0]["path"]).resolve() == Path(info["path"]).resolve()

    def test_restore_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        crm_file = tmp_path / "crm" / "customers.json"
        crm_file.write_text(json.dumps({"schema_version": customer_tracker.CURRENT_SCHEMA,
                                        "customers": []}), encoding="utf-8")
        result = crm_backup.restore_backup(info["path"], yes=True)
        assert result["count"] == 2
        restored = json.loads(crm_file.read_text(encoding="utf-8"))
        assert restored["customers"][0]["name"] == "王总"
        assert result["safety_backup"]["count"] >= 1

    def test_restore_requires_yes(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        with pytest.raises(ValueError, match="--yes"):
            crm_backup.restore_backup(info["path"])

    def test_restore_dry_run_does_not_write(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        crm_file = tmp_path / "crm" / "customers.json"
        crm_file.write_text(json.dumps({"schema_version": customer_tracker.CURRENT_SCHEMA,
                                        "customers": []}), encoding="utf-8")
        result = crm_backup.restore_backup(info["path"], dry_run=True)
        assert result["dry_run"] and result["count"] == 2
        assert json.loads(crm_file.read_text(encoding="utf-8"))["customers"] == []

    def test_restore_keeps_files_not_in_backup(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        extra = tmp_path / "crm" / "manual_note.md"
        extra.write_text("keep me", encoding="utf-8")
        crm_backup.restore_backup(info["path"], yes=True, safety_backup=False)
        assert extra.exists()

    def test_zip_slip_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        evil = tmp_path / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../escape.txt", b"x")
        with pytest.raises(ValueError, match="穿越|绝对路径"):
            crm_backup.inspect_backup(str(evil))

    def test_hash_mismatch_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        info = crm_backup.create_backup()
        tampered = tmp_path / "tampered.zip"
        with zipfile.ZipFile(info["path"]) as zin:
            items = {n: zin.read(n) for n in zin.namelist()}
        items["crm/customers.json"] = b'{"schema_version":2,"customers":[]}'
        with zipfile.ZipFile(tampered, "w") as zout:
            for name, data in items.items():
                zout.writestr(name, data)
        with pytest.raises(ValueError, match="哈希校验失败|大小校验失败"):
            crm_backup.inspect_backup(str(tampered))

    def test_missing_manifest_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        bad = tmp_path / "nomanifest.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("crm/customers.json", b"{}")
        with pytest.raises(ValueError, match="manifest"):
            crm_backup.inspect_backup(str(bad))

    def test_whitelist_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        bad = tmp_path / "other.zip"
        manifest = {"schema": 1, "files": [{"path": "other/x.json", "size": 2,
                                            "sha256": crm_backup._sha256_bytes(b"{}")}]}
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("other/x.json", b"{}")
            zf.writestr("manifest.json", json.dumps(manifest).encode("utf-8"))
        with pytest.raises(ValueError, match="不允许恢复的目录"):
            crm_backup.inspect_backup(str(bad))

    def test_empty_workspace_rejected(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        with pytest.raises(ValueError, match="没有可备份"):
            crm_backup.create_backup()


# ============================================================
# 4. MCP 扩展与上传自检
# ============================================================

class TestMcpExtension:
    def test_tool_specs_handlers_consistent(self):
        names = [spec["name"] for spec in mcp_server.TOOL_SPECS]
        assert len(names) == len(set(names)) == 35
        assert set(names) == set(mcp_server.HANDLERS)
        for name in ("followup_sync", "weekly_review", "crm_backup"):
            assert name in names

    def test_server_version_matches_skill(self):
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        assert 'version: 5.3.0' in text
        assert mcp_server.SERVER_INFO["version"] == "5.3.0"

    def test_handler_followup_sync_dry_run(self, tmp_path):
        crm_file = tmp_path / "customers.json"
        crm_file.write_text(json.dumps(_crm(_customer()), ensure_ascii=False),
                            encoding="utf-8")
        cal_file = tmp_path / "calendar.json"
        result = mcp_server.h_followup_sync({
            "crm_path": str(crm_file), "calendar_path": str(cal_file),
            "now": "2026-12-02", "days": 7, "dry_run": True,
        })
        assert result["summary"]["create"] == 1
        assert not cal_file.exists()

    def test_handler_weekly_review_json(self, tmp_path):
        crm_file = tmp_path / "customers.json"
        crm_file.write_text(json.dumps(_crm(_customer()), ensure_ascii=False),
                            encoding="utf-8")
        result = mcp_server.h_weekly_review({
            "crm_path": str(crm_file), "calendar_path": str(tmp_path / "c.json"),
            "now": "2026-12-02",
        })
        assert "summary" in result and "suggestions" in result

    def test_handler_backup_requires_confirm(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        _seed_workspace(tmp_path)
        created = mcp_server.h_crm_backup({"action": "create"})
        err = mcp_server.h_crm_backup({"action": "restore", "file": created["path"]})
        assert err.get("isError") is True


class TestUploadTooling:
    def test_frontmatter_required_fields(self):
        sys.path.insert(0, str(SKILL_DIR / "tools"))
        import validate_skill
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        fm, _ = validate_skill.parse_frontmatter(text)
        for field in ("name", "display_name", "display_name_en", "description",
                      "description_zh", "description_en", "version", "author"):
            assert fm.get(field), field
        assert len(fm["examples_zh"]) == 3, "平台限制最多 3 个示例"
        assert len(fm["examples_en"]) == 3, "平台限制最多 3 个示例"

    def test_no_binary_artifacts_in_scripts(self):
        banned = (".pyc", ".db", ".zip", ".docx", ".pdf", ".pptx", ".xlsx")
        found = [p.name for p in (SKILL_DIR / "scripts").rglob("*")
                 if p.is_file() and p.name.lower().endswith(banned)]
        assert not found, found
