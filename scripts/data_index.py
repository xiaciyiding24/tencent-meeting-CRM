# -*- coding: utf-8 -*-
"""销售数据索引分析层（data_index.py）v5.0 新增

定位：JSON 仍是唯一事实源（crm/customers.json、sales-calendar/calendar.json），
本脚本把两份库**单向构建**为一份 SQLite 派生索引（默认 crm/sales_index.db），
用于跨库关联查询与销售漏斗统计——就像 ICS 之于日历：只导出、不回写。

设计约束（与 references/customer-tracking.md 的"存储选 JSON"决定兼容）：
- 索引库是纯派生物：随时可删可重建，源数据零依赖它；
- 索引文件在运行期目录（crm/），永不进 skill 交付包（上传禁二进制）；
- 只读查询：query 子命令强制 SELECT/WITH 开头 + 连接以 mode=ro 打开；
- 源文件 mtime 变化自动触发重建（ensure_index），避免陈旧索引误导分析。

用法：
  python data_index.py rebuild                 # 强制重建索引
  python data_index.py stats                   # 漏斗/分级/日历概况（JSON 可 --json）
  python data_index.py query --sql "SELECT name, grade FROM customers WHERE grade='A'"
  python data_index.py tables                  # 列出表结构与行数
  python data_index.py --demo                  # 用内置样例演示（不落盘）

数据表：
  customers(id, name, company, phone, channel, source, grade, stage,
             disc_main, status, next_followup_date, notes, created_at, updated_at,
             deal_amount, expected_close, won_amount, won_date)  # 后两列 v5.3
  timeline_events(customer_id, seq, date, type, summary, details_json)
  calendar_events(id, type, title, customer, date, time, duration, location,
                  channel, stage, note, status, created_at, done_at)
  meta(key, value)  # source 路径/mtime/构建时间
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from customer_tracker import (DEFAULT_CRM, STAGES, win_probability,
                              load_store as load_crm_store)
from sales_calendar import DEFAULT_DB, load_store as load_cal_store

DEFAULT_INDEX_DB = os.path.join("crm", "sales_index.db")
INDEX_SCHEMA = 3


# ── 构建 ─────────────────────────────────────────────────────────────────────

def _connect_rw(db_path):
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    if os.path.exists(db_path):
        broken = False
        probe = None
        try:
            probe = sqlite3.connect(db_path)
            probe.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.Error:
            broken = True  # 损坏的派生索引：删掉重建（索引本就允许丢弃）
        finally:
            if probe is not None:
                try:
                    probe.close()
                except sqlite3.Error:
                    pass
        if broken:
            try:
                os.remove(db_path)
            except OSError:
                pass
    return sqlite3.connect(db_path)


def _connect_ro(db_path):
    """只读连接：即使 SQL 有写意图也会被 SQLite 拒绝。"""
    uri = "file:%s?mode=ro" % str(db_path).replace("\\", "/")
    return sqlite3.connect(uri, uri=True)


def _init_schema(conn):
    conn.executescript("""
        DROP TABLE IF EXISTS customers;
        DROP TABLE IF EXISTS timeline_events;
        DROP TABLE IF EXISTS calendar_events;
        DROP TABLE IF EXISTS meta;
        CREATE TABLE customers (
            id TEXT PRIMARY KEY, name TEXT, company TEXT, phone TEXT,
            channel TEXT, source TEXT, grade TEXT, stage TEXT,
            disc_main TEXT, status TEXT, next_followup_date TEXT,
            notes TEXT, created_at TEXT, updated_at TEXT,
            deal_amount REAL DEFAULT 0, expected_close TEXT,
            won_amount REAL DEFAULT 0, won_date TEXT
        );
        CREATE TABLE timeline_events (
            customer_id TEXT, seq INTEGER, date TEXT, type TEXT,
            summary TEXT, details_json TEXT,
            PRIMARY KEY (customer_id, seq)
        );
        CREATE TABLE calendar_events (
            id TEXT PRIMARY KEY, type TEXT, title TEXT, customer TEXT,
            date TEXT, time TEXT, duration INTEGER, location TEXT,
            channel TEXT, stage TEXT, note TEXT, status TEXT,
            created_at TEXT, done_at TEXT
        );
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE INDEX idx_tl_customer ON timeline_events(customer_id);
        CREATE INDEX idx_tl_date ON timeline_events(date);
        CREATE INDEX idx_cal_date ON calendar_events(date);
        CREATE INDEX idx_cal_customer ON calendar_events(customer);
    """)


def _amount(value):
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def build_index(db_path, crm_path, cal_path):
    """从两份 JSON 库全量重建 SQLite 索引。返回统计信息 dict。

    源库损坏（ValueError）时抛 ValueError，由调用方决定降级展示。
    """
    crm = load_crm_store(crm_path)
    cal = load_cal_store(cal_path)
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn = _connect_rw(db_path)
    try:
        _init_schema(conn)
        for idx, c in enumerate(crm.get("customers", [])):
            if not isinstance(c, dict):
                continue
            # 缺 id 的记录用序号兜底，避免主键冲突导致后续同名行被静默覆盖
            cid = c.get("id") or "cus-anon-%d" % idx
            disc = c.get("disc") or {}
            conn.execute(
                "INSERT OR REPLACE INTO customers VALUES "
                "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, c.get("name", ""), c.get("company", ""),
                 c.get("phone", ""), c.get("channel", ""), c.get("source", ""),
                 c.get("grade", ""), c.get("stage", ""),
                 disc.get("main", "") if isinstance(disc, dict) else "",
                 c.get("status", "active"), c.get("next_followup_date", ""),
                 c.get("notes", ""), c.get("created_at", ""), c.get("updated_at", ""),
                 _amount(c.get("deal_amount")), c.get("expected_close", ""),
                 _amount(c.get("won_amount")), c.get("won_date", "")))
            for i, ev in enumerate(c.get("timeline", []) or []):
                if not isinstance(ev, dict):
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO timeline_events VALUES (?,?,?,?,?,?)",
                    (cid, i, ev.get("date", ""), ev.get("type", ""),
                     ev.get("summary", ""),
                     json.dumps(ev.get("details"), ensure_ascii=False)
                     if ev.get("details") else ""))
        for ev in cal.get("events", []):
            if not isinstance(ev, dict):
                continue
            try:
                duration = int(ev.get("duration", 30))
            except (TypeError, ValueError):
                duration = 30
            conn.execute(
                "INSERT OR REPLACE INTO calendar_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ev.get("id", ""), ev.get("type", ""), ev.get("title", ""),
                 ev.get("customer", ""), ev.get("date", ""), ev.get("time", ""),
                 duration, ev.get("location", ""), ev.get("channel", ""),
                 ev.get("stage", ""), ev.get("note", ""),
                 ev.get("status", "open"), ev.get("created_at", ""),
                 ev.get("done_at") or ""))
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('index_schema', ?)",
                     (str(INDEX_SCHEMA),))
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('built_at', ?)", (now,))
        for key, p in (("crm_source", crm_path), ("calendar_source", cal_path)):
            if os.path.exists(p):
                st = os.stat(p)
                # mtime_ns + size：同一秒内的连续写入也能被识别为变化
                value = "%s|%d|%d" % (p, st.st_mtime_ns, st.st_size)
            else:
                value = "%s|-1|-1" % p
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                         (key, value))
        conn.commit()
    finally:
        conn.close()
    return {
        "db_path": db_path,
        "customers": len(crm.get("customers", [])),
        "timeline_events": sum(len(c.get("timeline", []) or [])
                               for c in crm.get("customers", []) if isinstance(c, dict)),
        "calendar_events": len(cal.get("events", [])),
        "built_at": now,
    }


def _source_stale(db_path, crm_path, cal_path):
    """索引中记录的源 mtime 与当前不一致（或索引缺表）→ True。"""
    if not os.path.exists(db_path):
        return True
    try:
        conn = _connect_ro(db_path)
    except sqlite3.Error:
        return True
    try:
        rows = dict(conn.execute("SELECT key, value FROM meta"))
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    for key, p in (("crm_source", crm_path), ("calendar_source", cal_path)):
        recorded = rows.get(key, "").split("|")
        # 新格式 path|mtime_ns|size；旧 int 秒格式记录长度不足视为过期（触发一次重建升级）
        if len(recorded) < 3:
            return True
        if os.path.exists(p):
            st = os.stat(p)
            stamp = (str(st.st_mtime_ns), str(st.st_size))
        else:
            stamp = ("-1", "-1")
        if (recorded[-2], recorded[-1]) != stamp:
            return True
    return False


def ensure_index(db_path, crm_path, cal_path):
    """索引不存在或源已变化时自动重建。返回 (db_path, rebuilt: bool)。"""
    if _source_stale(db_path, crm_path, cal_path):
        build_index(db_path, crm_path, cal_path)
        return db_path, True
    return db_path, False


# ── 查询 ─────────────────────────────────────────────────────────────────────

def run_query(db_path, sql, limit=500):
    """执行只读 SQL（仅 SELECT/WITH 开头）。返回 {columns, rows, truncated}。"""
    stripped = (sql or "").strip().rstrip(";").strip()
    lowered = stripped.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValueError("仅允许 SELECT/WITH 查询，且单条语句")
    if ";" in stripped:
        raise ValueError("禁止多语句拼接")
    try:
        limit = max(1, min(int(limit), 5000))
    except (TypeError, ValueError):
        limit = 500
    conn = _connect_ro(db_path)
    try:
        cur = conn.execute(stripped)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(limit + 1)
        truncated = len(rows) > limit
        rows = rows[:limit]
        return {"columns": columns, "rows": [list(r) for r in rows],
                "row_count": len(rows), "truncated": truncated}
    finally:
        conn.close()


def stats(db_path, now=None):
    """漏斗/分级/日历概况 + 超期联查。全部为聚合 SELECT，只读。"""
    now = now or datetime.datetime.now()
    today = now.date().isoformat()
    conn = _connect_ro(db_path)
    try:
        def _all(sql, params=()):
            try:
                return conn.execute(sql, params).fetchall()
            except sqlite3.Error:
                return []
        grade = dict(_all(
            "SELECT grade, COUNT(*) FROM customers WHERE status='active' "
            "GROUP BY grade"))
        stage = dict(_all(
            "SELECT stage, COUNT(*) FROM customers WHERE status='active' "
            "GROUP BY stage"))
        status = dict(_all("SELECT status, COUNT(*) FROM customers GROUP BY status"))
        overdue = _all(
            "SELECT name, grade, next_followup_date FROM customers "
            "WHERE status='active' AND next_followup_date != '' "
            "AND next_followup_date < ? ORDER BY next_followup_date", (today,))
        cal_by_type = dict(_all(
            "SELECT type, COUNT(*) FROM calendar_events "
            "WHERE date >= ? AND status != 'cancelled' GROUP BY type",
            ((now - datetime.timedelta(days=7)).date().isoformat(),)))
        cal_done_week = _all(
            "SELECT status, COUNT(*) FROM calendar_events WHERE date >= ? GROUP BY status",
            ((now - datetime.timedelta(days=7)).date().isoformat(),))
        recent_touches = dict(_all(
            "SELECT type, COUNT(*) FROM timeline_events "
            "WHERE date >= ? GROUP BY type",
            ((now - datetime.timedelta(days=7)).date().isoformat(),)))
        top_customers = _all(
            "SELECT c.name, COUNT(t.seq) FROM customers c "
            "JOIN timeline_events t ON t.customer_id = c.id "
            "WHERE t.date >= ? GROUP BY c.id ORDER BY COUNT(t.seq) DESC LIMIT 5",
            ((now - datetime.timedelta(days=7)).date().isoformat(),))
        active_rows = _all(
            "SELECT name, grade, stage, deal_amount, expected_close "
            "FROM customers WHERE status='active'")
        pipeline_count = 0
        pipeline_amount = 0.0
        weighted_amount = 0.0
        stage_buckets = {}
        month_buckets = {}
        for _name, _grade, _stage, _amount_value, _close in active_rows:
            amount = _amount(_amount_value)
            if amount <= 0:
                continue
            probability = win_probability({"status": "active", "stage": _stage,
                                           "grade": _grade})
            weighted = round(amount * probability / 100.0, 2)
            pipeline_count += 1
            pipeline_amount += amount
            weighted_amount += weighted
            stage_key = _stage if _stage in STAGES else "未判定"
            slot = stage_buckets.setdefault(
                stage_key, {"stage": stage_key, "count": 0,
                            "amount": 0.0, "weighted": 0.0})
            slot["count"] += 1
            slot["amount"] = round(slot["amount"] + amount, 2)
            slot["weighted"] = round(slot["weighted"] + weighted, 2)
            month = (str(_close or "").strip()[:7] or "未填")
            slot = month_buckets.setdefault(
                month, {"month": month, "count": 0,
                        "amount": 0.0, "weighted": 0.0})
            slot["count"] += 1
            slot["amount"] = round(slot["amount"] + amount, 2)
            slot["weighted"] = round(slot["weighted"] + weighted, 2)
        stage_order = [s for s in list(STAGES) + ["未判定"] if s in stage_buckets]
        month_order = sorted(m for m in month_buckets if m not in ("未填", "日期异常"))
        month_order += [m for m in ("未填", "日期异常") if m in month_buckets]
        # v5.3：已成交按真实 won_date 分月（缺失退回 updated_at，标近似）
        won_rows = _all(
            "SELECT won_amount, won_date, deal_amount, updated_at "
            "FROM customers WHERE status='won'")
        won_total = 0.0
        won_buckets = {}
        approx_won = 0
        for _wamt, _wdate, _damt, _updated in won_rows:
            value = _amount(_wamt) or _amount(_damt)
            won_total += value
            month = str(_wdate or "").strip()[:7]
            if not month:
                month = str(_updated or "").strip()[:7] or "未记录"
                approx_won += 1
            slot = won_buckets.setdefault(month, {"month": month, "count": 0,
                                                  "amount": 0.0})
            slot["count"] += 1
            slot["amount"] = round(slot["amount"] + value, 2)
        won_months = sorted(m for m in won_buckets if m != "未记录")
        if "未记录" in won_buckets:
            won_months.append("未记录")
        return {
            "generated_at": now.strftime("%Y-%m-%dT%H:%M:%S"),
            "customers_total": sum(status.values()) or _scalar(conn, "SELECT COUNT(*) FROM customers"),
            "active_by_grade": {k or "未分级": v for k, v in grade.items()},
            "active_by_stage": {k or "未判定": v for k, v in stage.items()},
            "status_counts": dict(status),
            "pipeline_customers": pipeline_count,
            "pipeline_amount": round(pipeline_amount, 2),
            "weighted_amount": round(weighted_amount, 2),
            "coverage": (round(pipeline_count * 100.0 / len(active_rows), 1)
                         if active_rows else 0.0),
            "pipeline_by_stage": [stage_buckets[k] for k in stage_order],
            "forecast_by_month": [month_buckets[k] for k in month_order],
            "won_count": len(won_rows),
            "won_amount": round(won_total, 2),
            "won_by_month": [won_buckets[k] for k in won_months],
            "won_approximate": approx_won,
            "overdue_customers": [{"name": n, "grade": g or "—",
                                   "next_followup_date": d} for n, g, d in overdue],
            "calendar_last7d_by_type": {k: v for k, v in cal_by_type.items()},
            "calendar_last7d_by_status": {k: v for k, v in cal_done_week},
            "timeline_last7d_by_type": dict(recent_touches),
            "most_touched_customers": [[n, c] for n, c in top_customers],
        }
    finally:
        conn.close()


def _scalar(conn, sql):
    try:
        return conn.execute(sql).fetchone()[0]
    except sqlite3.Error:
        return 0


def table_info(db_path):
    conn = _connect_ro(db_path)
    try:
        out = []
        for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            count = conn.execute("SELECT COUNT(*) FROM %s" % name).fetchone()[0]
            cols = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % name)]
            out.append({"table": name, "rows": count, "columns": cols})
        return out
    finally:
        conn.close()


# ── CLI ──────────────────────────────────────────────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="销售数据 SQLite 派生索引（JSON 为事实源，索引可随时重建，只读查询）")
    ap.add_argument("--crm", default=DEFAULT_CRM, help="客户库 JSON 路径")
    ap.add_argument("--calendar", default=DEFAULT_DB, help="销售日历库 JSON 路径")
    ap.add_argument("--db", default=DEFAULT_INDEX_DB, help="索引库路径（默认 crm/sales_index.db）")
    sub = ap.add_subparsers(dest="command")

    sub.add_parser("rebuild", help="强制重建索引")
    sub.add_parser("tables", help="列出索引表结构与行数")
    p_q = sub.add_parser("query", help="只读 SQL 查询（SELECT/WITH）")
    p_q.add_argument("--sql", required=True)
    p_q.add_argument("--limit", type=int, default=500)
    p_q.add_argument("--json", action="store_true", help="机读 JSON 输出")
    p_s = sub.add_parser("stats", help="漏斗/分级/日历概况统计")
    p_s.add_argument("--now", help="模拟当前时间 YYYY-MM-DD [HH:MM]（测试用）")
    p_s.add_argument("--json", action="store_true", help="机读 JSON 输出")

    ap.add_argument("--demo", action="store_true", help="内置样例演示（不落盘）")
    args = ap.parse_args(argv)

    if args.demo:
        return _demo()
    if not args.command:
        ap.print_help()
        return 0

    try:
        if args.command == "rebuild":
            info = build_index(args.db, args.crm, args.calendar)
            print("索引已重建: %s（客户 %s / 时间线 %s / 日历 %s）" % (
                info["db_path"], info["customers"],
                info["timeline_events"], info["calendar_events"]))
            return 0
        db, rebuilt = ensure_index(args.db, args.crm, args.calendar)
        if rebuilt:
            print("索引已自动重建（源数据有更新）: %s" % db, file=sys.stderr)
        if args.command == "tables":
            for t in table_info(db):
                print("%-16s %4d 行  列: %s" % (t["table"], t["rows"],
                                                 ", ".join(t["columns"])))
            return 0
        if args.command == "query":
            try:
                result = run_query(db, args.sql, args.limit)
            except ValueError as e:
                print("错误: %s" % e, file=sys.stderr)
                return 2
            except sqlite3.Error as e:
                print("SQL 错误: %s" % e, file=sys.stderr)
                return 2
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(" | ".join(result["columns"]))
                for row in result["rows"]:
                    print(" | ".join("" if v is None else str(v) for v in row))
                print("(%d 行%s)" % (result["row_count"],
                                     "，已截断" if result["truncated"] else ""))
            return 0
        if args.command == "stats":
            now = None
            if args.now:
                for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
                    try:
                        now = datetime.datetime.strptime(args.now, fmt)
                        break
                    except ValueError:
                        continue
                if now is None:
                    print("错误: --now 应为 YYYY-MM-DD [HH:MM]", file=sys.stderr)
                    return 2
            out = stats(db, now)
            if args.json:
                print(json.dumps(out, ensure_ascii=False, indent=2))
            else:
                print("════════ 销售数据概况 @ %s ════════" % out["generated_at"])
                print("客户总数: %d | 状态: %s" % (
                    out["customers_total"],
                    "、".join("%s %s" % (k, v) for k, v in out["status_counts"].items())))
                print("活跃分级: %s" % ("、".join("%s:%s" % (k, v)
                      for k, v in out["active_by_grade"].items()) or "无"))
                print("活跃阶段漏斗: %s" % (" → ".join("%s:%s" % (k, v)
                      for k, v in sorted(out["active_by_stage"].items())) or "无"))
                print("管道金额: ¥%s | 加权预测: ¥%s | 有金额客户: %d 位（覆盖率 %.1f%%）" % (
                    format(out["pipeline_amount"], ","),
                    format(out["weighted_amount"], ","),
                    out["pipeline_customers"], out["coverage"]))
                print("已成交: ¥%s | %d 单%s" % (
                    format(out.get("won_amount", 0), ","), out.get("won_count", 0),
                    "（其中 %d 单缺成交日，按更新时间近似）" % out["won_approximate"]
                    if out.get("won_approximate") else ""))
                for s in out["pipeline_by_stage"]:
                    print("  %s: %d 位 | 金额 ¥%s | 加权 ¥%s" % (
                        s["stage"], s["count"], format(s["amount"], ","),
                        format(s["weighted"], ",")))
                for m in out["forecast_by_month"]:
                    print("  预计 %s: %d 位 | 金额 ¥%s | 加权 ¥%s" % (
                        m["month"], m["count"], format(m["amount"], ","),
                        format(m["weighted"], ",")))
                print("超期未跟进: %d 位" % len(out["overdue_customers"]))
                for o in out["overdue_customers"]:
                    print("  - %s（%s 级，约定 %s）" % (
                        o["name"], o["grade"], o["next_followup_date"]))
                print("近 7 天日历事件: %s | 完成情况: %s" % (
                    out["calendar_last7d_by_type"], out["calendar_last7d_by_status"]))
                print("近 7 天触达: %s" % (out["timeline_last7d_by_type"] or "无"))
            return 0
    except ValueError as e:
        print("错误: %s" % e, file=sys.stderr)
        return 2
    return 0


def _demo():
    """样例构建走内存 + 临时文件，不落运行期目录。"""
    import tempfile
    crm = {"schema_version": 2, "customers": [
        {"id": "cus-demo0001", "name": "王总", "company": "ABC科技", "grade": "A",
         "stage": "决策", "disc": {"main": "D"}, "status": "active",
         "next_followup_date": "2026-09-12",
         "deal_amount": 180000, "expected_close": "2026-09-30",
         "timeline": [{"date": "2026-09-08", "type": "meeting_online",
                       "summary": "首次演示"},
                      {"date": "2026-09-10", "type": "analysis",
                       "summary": "DISC 主型 D"}]},
        {"id": "cus-demo0002", "name": "李姐", "company": "某某贸易", "grade": "B",
         "stage": "比较", "status": "active", "next_followup_date": "2026-10-01",
         "deal_amount": 96000, "expected_close": "2026-10-15",
         "timeline": [{"date": "2026-09-05", "type": "visit",
                       "summary": "上门拜访"}]},
    ]}
    cal = {"schema_version": 1, "events": [
        {"id": "evt-demo0001", "type": "meeting_offline", "title": "签约面谈",
         "customer": "李姐", "date": "2026-09-13", "time": "10:00",
         "duration": 90, "status": "done"},
        {"id": "evt-demo0002", "type": "followup", "title": "[T+2] 王总 发方案",
         "customer": "王总", "date": "2026-09-14", "status": "open"},
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        crm_p, cal_p, db_p = (os.path.join(tmp, "crm.json"),
                              os.path.join(tmp, "cal.json"),
                              os.path.join(tmp, "idx.db"))
        for p, store in ((crm_p, crm), (cal_p, cal)):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(store, f, ensure_ascii=False)
        info = build_index(db_p, crm_p, cal_p)
        print("════════ 索引演示（临时目录，不落盘） ════════")
        print("构建: %d 客户 / %d 时间线 / %d 日历事件" % (
            info["customers"], info["timeline_events"], info["calendar_events"]))
        result = run_query(db_p,
                           "SELECT c.name, c.grade, COUNT(t.seq) AS touches "
                           "FROM customers c LEFT JOIN timeline_events t "
                           "ON t.customer_id = c.id GROUP BY c.id")
        print("跨表查询 客户-触达次数: %s" % result["rows"])
        s = stats(db_p, datetime.datetime(2026, 9, 15, 12, 0))
        print("超期客户: %s" % [o["name"] for o in s["overdue_customers"]])
        print("活跃分级: %s" % s["active_by_grade"])
        print("管道金额: %s | 加权预测: %s" % (s["pipeline_amount"],
                                               s["weighted_amount"]))
        print("已成交: %s | %s 单 | 分月 %s" % (
            s["won_amount"], s["won_count"], s["won_by_month"]))
        print("阶段加权: %s" % [(x["stage"], x["weighted"])
                                for x in s["pipeline_by_stage"]])


if __name__ == "__main__":
    sys.exit(main())
