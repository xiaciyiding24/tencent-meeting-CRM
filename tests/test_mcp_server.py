#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mcp_server.py 测试（v5.0 新增）

两层：
1. 进程内规格一致性：TOOL_SPECS 与 HANDLERS 一一对应、schema 结构合法
2. 真实子进程 stdio 端到端（必须！只测进程内 handle_request 会漏掉
   Content-Length 帧发不出去这类致命协议 bug）：
   initialize/tools/list/tools/call、通知无回包、_silent 防 stdout 污染、
   删除确认与只读 SQL 守卫、--check 自检。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))

import mcp_server  # noqa: E402

SERVER_SCRIPT = str(SCRIPTS / "mcp_server.py")


# ── 帧协议工具（与真实 MCP 客户端同样的字节收发路径） ──────────────────────

def _frame(msg):
    body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return b"Content-Length: %d\r\n\r\n" % len(body) + body


def _read_frame(fp):
    headers = {}
    while True:
        line = fp.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            break
        key, _, val = line.decode("latin-1").partition(":")
        headers[key.strip().lower()] = val.strip()
    n = int(headers["content-length"])
    data = b""
    while len(data) < n:
        chunk = fp.read(n - len(data))
        if not chunk:
            return None
        data += chunk
    return json.loads(data.decode("utf-8"))


class McpClient:
    """子进程 MCP 客户端：requests 按 id 收集响应。"""

    def __init__(self, tmpdir):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env.pop("DEEPSEEK_API_KEY", None)  # AI 工具固定走降级分支
        self.dir = tmpdir
        self.proc = subprocess.Popen(
            [sys.executable, "-B", SERVER_SCRIPT,
             "--crm", os.path.join(tmpdir, "customers.json"),
             "--calendar", os.path.join(tmpdir, "calendar.json"),
             "--index-db", os.path.join(tmpdir, "sales_index.db")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=env, cwd=tmpdir)
        self.req_id = 0

    def call(self, method, /, params=None, notification=False):
        self.req_id += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notification:
            msg["id"] = self.req_id
            return self.req_id, self._roundtrip(msg)
        self.proc.stdin.write(_frame(msg))
        self.proc.stdin.flush()
        return None, None

    def tool(self, tool_name, /, **arguments):
        return self.call("tools/call", {"name": tool_name,
                                        "arguments": arguments})

    def _roundtrip(self, msg):
        self.proc.stdin.write(_frame(msg))
        self.proc.stdin.flush()
        resp = _read_frame(self.proc.stdout)
        assert resp is not None, "服务器未按帧协议返回"
        return resp

    def tool_payload(self, tool_name, /, **arguments):
        """调用工具并解析 result.content[0].text 为 JSON（isError 时返回 {'__error__': text}）。"""
        _, resp = self.tool(tool_name, **arguments)
        result = resp["result"]
        text = result["content"][0]["text"]
        if result.get("isError"):
            return {"__error__": text}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"__text__": text}

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.proc.wait(timeout=30)
        return self.proc.returncode, self.proc.stderr.read().decode("utf-8", "replace")


@pytest.fixture()
def client():
    with tempfile.TemporaryDirectory() as td:
        c = McpClient(td)
        c.dir = td
        yield c
        rc, _stderr = c.close()
        assert rc == 0, "MCP 服务子进程应干净退出"


# ============================================================================
# 1. 进程内规格一致性
# ============================================================================

class TestSpecConsistency:
    def test_names_match_handlers(self):
        spec_names = [t["name"] for t in mcp_server.TOOL_SPECS]
        assert len(spec_names) == len(set(spec_names)), "工具名重复"
        assert set(spec_names) == set(mcp_server.HANDLERS), \
            "TOOL_SPECS 与 HANDLERS 必须一一对应"

    def test_schema_shape(self):
        for t in mcp_server.TOOL_SPECS:
            assert t["description"].strip()
            s = t["inputSchema"]
            assert s["type"] == "object" and isinstance(s["properties"], dict)
            for req in s.get("required", []):
                assert req in s["properties"], "%s required 字段不在 properties" % t["name"]

    def test_handlers_callable(self):
        for name, fn in mcp_server.HANDLERS.items():
            assert callable(fn), name

    def test_handle_request_initialize(self):
        resp = mcp_server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05"}})
        assert resp["result"]["serverInfo"] == mcp_server.SERVER_INFO
        assert resp["result"]["protocolVersion"] == "2024-11-05"

    def test_unknown_protocol_falls_back(self):
        resp = mcp_server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "1999-01-01"}})
        assert resp["result"]["protocolVersion"] == mcp_server.PROTOCOL_FALLBACK

    def test_initialized_notification_no_reply(self):
        assert mcp_server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    def test_unknown_method_error(self):
        resp = mcp_server.handle_request(
            {"jsonrpc": "2.0", "id": 7, "method": "foo/bar"})
        assert resp["error"]["code"] == -32601

    def test_invalid_request(self):
        resp = mcp_server.handle_request({"jsonrpc": "2.0", "id": 8})
        assert resp["error"]["code"] == -32600


# ============================================================================
# 2. 子进程 stdio 端到端
# ============================================================================

class TestSubprocessE2E:
    def test_handshake_and_tools_list(self, client):
        _, init = client.call("initialize", {"protocolVersion": "2024-11-05"})
        assert init["result"]["serverInfo"]["name"] == "crm-sales-support"
        assert init["result"]["serverInfo"]["version"] == "5.3.0"
        client.call("notifications/initialized", notification=True)
        _, ping = client.call("ping")
        assert "result" in ping, "initialized 通知不应吃掉 ping 的回包"
        _, lst = client.call("tools/list")
        tools = lst["result"]["tools"]
        assert len(tools) == 35
        assert {t["name"] for t in tools} == set(mcp_server.HANDLERS)

    def test_crm_lifecycle_over_stdio(self, client):
        c = client.tool_payload("crm_add", name="王总", grade="A", company="ABC")
        assert c["name"] == "王总" and c["grade"] == "A"
        logged = client.tool_payload(
            "crm_log", name="王总", type="visit", summary="面谈",
            patch={"next_followup_date": "2020-01-01"})
        assert logged["timeline_len"] == 1
        overdue = client.tool_payload("crm_overdue")
        assert overdue["count"] == 1 and overdue["items"][0]["name"] == "王总"
        # 落盘验证：JSON 文件真的写了
        p = Path(client.dir) / "customers.json"
        store = json.loads(p.read_text(encoding="utf-8"))
        assert store["customers"][0]["name"] == "王总"
        assert (Path(client.dir) / "customers.json.bak").exists(), \
            "第二次保存应留下滚动 .bak"

    def test_duplicate_add_rejected(self, client):
        client.tool_payload("crm_add", name="李姐")
        r = client.tool_payload("crm_add", name="李姐")
        assert "已存在" in r["__error__"]

    def test_delete_requires_confirm(self, client):
        client.tool_payload("crm_add", name="要删的人")
        r = client.tool_payload("crm_delete", name="要删的人")
        assert "confirm" in r["__error__"]
        # 未确认时档案仍在
        assert client.tool_payload("crm_list")["count"] == 1
        ok = client.tool_payload("crm_delete", name="要删的人", confirm=True)
        assert ok["remaining"] == 0

    def test_calendar_conflict_strict(self, client):
        a = client.tool_payload("calendar_add", type="meeting_online",
                                title="演示会", date="2026-10-10", time="10:00",
                                duration=60)
        assert a["saved"] is True
        b = client.tool_payload("calendar_add", title="撞车会", date="2026-10-10",
                                time="10:30", duration=30, strict=True)
        assert b["saved"] is False and b["conflicts"]
        lst = client.tool_payload("calendar_list", date_from="2026-10-01",
                                  date_to="2026-10-31")
        assert lst["count"] == 1

    def test_calendar_import_followup_and_done(self, client):
        imp = client.tool_payload("calendar_import_followup", grade="A",
                                  meeting_date="2026-10-01", name="王总")
        assert imp["added"] >= 3
        first = imp["events"][0]
        done = client.tool_payload("calendar_done", id=first["id"])
        assert done["status"] == "done"

    def test_infer_and_score_and_plan(self, client):
        r = client.tool_payload("infer_customer", transcript_text=
                                "客户：这个稳赚吗\n销售：收益有保障，保本没问题",
                                format="json")
        assert r["redline_hits"], "保本/稳赚应命中红线"
        s = client.tool_payload("score_meeting", metrics={
            "salesperson": "张三", "pre": {"notice_hours": 30, "brief_done": True},
            "during": {"opening": 80}, "post": {"minutes_sent": True},
            "result": {"stage_advance": True}, "redline_violations": 0},
            format="report")
        assert "张三" in s["__text__"]
        plan = client.tool_payload("followup_plan", grade="a",
                                   meeting_date="2026-10-01", name="王总",
                                   product="投顾")
        assert "跟进计划" in plan["plan"]

    def test_ai_degrades_without_key(self, client):
        tpls = client.tool_payload("ai_list_templates")["templates"]
        assert len(tpls) == 7
        p = client.tool_payload("ai_build_prompt", template="minutes",
                                input_text="销售：方案如上，您看何时签约？")
        assert "## " in p["system"]
        g = client.tool_payload("ai_generate", template="minutes",
                                input_text="销售：方案如上")
        assert g["degraded"] is True and g["prompt"]["user"]

    def test_forecast_audit_and_daily_brief(self, client):
        c = client.tool_payload(
            "crm_add", name="预测客", grade="A", stage="决策",
            deal_amount=100000, expected_close="2026-10-30")
        assert c["deal_amount"] == 100000 and c["expected_close"] == "2026-10-30"
        fc = client.tool_payload("crm_forecast", now="2026-10-21")
        assert fc["pipeline_amount"] == 100000
        assert fc["weighted_amount"] == 75000
        assert fc["by_stage"][3]["stage"] == "决策" and fc["by_stage"][3]["weighted"] == 75000
        audit = client.tool_payload("crm_audit", now="2026-10-21")
        assert audit["health_score"] > 0 and "issues" in audit
        text_audit = client.tool_payload("crm_audit", now="2026-10-21", format="text")
        assert "健康分" in text_audit["__text__"]
        client.tool_payload("calendar_add", type="meeting_online", title="签约会",
                            date="2026-10-21", time="10:00", duration=60)
        brief = client.tool_payload("daily_brief", now="2026-10-21")
        assert brief["summary"]["active_customers"] == 1
        assert brief["summary"]["events_today"] == 1
        assert any(a["kind"] == "calendar_today" for a in brief["actions"])
        text_brief = client.tool_payload("daily_brief", now="2026-10-21",
                                         format="text")
        assert "每日作战简报" in text_brief["__text__"]

    def test_index_query_and_guards(self, client):
        client.tool_payload("crm_add", name="索引客", grade="B")
        r = client.tool_payload("index_query",
                                sql="SELECT name, grade FROM customers")
        assert r["rebuilt"] is True
        assert r["rows"] == [["索引客", "B"]]
        bad = client.tool_payload("index_query", sql="DROP TABLE customers")
        assert "SELECT/WITH" in bad["__error__"]
        stats = client.tool_payload("index_stats")
        assert stats["active_by_grade"].get("B") == 1
        # 源变化 → 自动重建
        client.tool_payload("crm_add", name="新客户2")
        r2 = client.tool_payload("index_query",
                                 sql="SELECT COUNT(*) FROM customers")
        assert r2["rebuilt"] is True and r2["rows"][0][0] == 2

    def test_unknown_tool_is_error_not_crash(self, client):
        r = client.tool_payload("no_such_tool")
        assert "未知工具" in r["__error__"]
        _, ping = client.call("ping")
        assert "result" in ping, "工具错误后服务必须继续可用"

    def test_handler_exception_captured_as_error(self, client):
        # crm_show 不存在的客户走 _err 分支；缺参数字段走异常捕获分支
        r = client.tool_payload("crm_show", name="不存在")
        assert "不存在" in r["__error__"]
        r2 = client.tool_payload("crm_show")  # KeyError: 'name'
        assert "KeyError" in r2["__error__"]

    def test_stdout_contains_only_valid_frames(self, client):
        """_silent 防污染：一次性批量发 3 个请求（不先读回包），
        全部响应都留在原始 stdout 里，逐字节校验帧结构。"""
        for i in range(3):
            client.req_id += 1
            client.proc.stdin.write(_frame({
                "jsonrpc": "2.0", "id": client.req_id, "method": "tools/call",
                "params": {"name": "index_stats", "arguments": {}}}))
        client.proc.stdin.flush()
        client.proc.stdin.close()
        raw = client.proc.stdout.read()
        client.proc.wait(timeout=30)
        pos = 0
        frames = 0
        while pos < len(raw):
            assert raw[pos:pos + 15] == b"Content-Length:", \
                "stdout 出现非协议字节（被 print 污染）"
            head, _, rest = raw[pos:].partition(b"\r\n\r\n")
            n = int(head.decode().split(":")[1])
            body = rest[:n]
            msg = json.loads(body.decode("utf-8"))
            assert msg["id"] in (1, 2, 3)
            pos += len(head) + 4 + n
            frames += 1
        assert frames == 3

    def test_check_mode_lists_tools(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-B", SERVER_SCRIPT, "--check"],
                           capture_output=True, text=True, encoding="utf-8",
                           env=env, timeout=60)
        assert r.returncode == 0
        data = json.loads(r.stdout)
        assert data["server"]["name"] == "crm-sales-support"
        assert data["server"]["version"] == "5.3.0"
        assert len(data["tools"]) == 35
