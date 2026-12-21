from datetime import datetime
from io import BytesIO
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import usage
from excel import workbook, NS


class TestMeter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, LOCALAPPDATA=tmp.name, APPDATA=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.thread = str(uuid.uuid4())
        self.path = self.home / "sessions" / f"rollout-{self.thread}.jsonl"
        self.path.parent.mkdir()
        self.login("one", "2026-01-01T00:00:00")
        self.append("session_meta", {"id":self.thread,"model_provider":"openai"})
        self.append("turn_context", {"turn_id":"turn","model":"gpt-6.2-sol"})

    def login(self, key, at):
        path = self.home/"auth.json"
        path.write_text(json.dumps({"OPENAI_API_KEY":key}))
        ts = datetime.fromisoformat(at).timestamp()
        os.utime(path, (ts,ts))

    def append(self, kind, payload, at="2026-01-02T00:00:00", complete=True):
        with self.path.open("ab") as f:
            f.write(json.dumps(dict(timestamp=at,type=kind,payload=payload)).encode())
            if complete:
                f.write(b"\n")

    def call(self, rid, at, complete=True, **extra):
        info = dict(input_tokens=100,cached_input_tokens=60,cache_write_input_tokens=30,
                    output_tokens=10,reasoning_output_tokens=5,total_tokens=110)
        payload = dict(turn_id="turn",thread_id=self.thread,usage=info,response_id=rid)
        payload.update(extra)
        self.append("token_usage_record",payload,at,complete)

    def read(self, **args):
        return usage.query(self.home, "2026-01-01","2026-01-03",**args)

    def test_cross_day_inclusive_seconds_and_context(self):
        for i,t in enumerate(["2026-01-01T23:59:58.999","2026-01-01T23:59:59",
                              "2026-01-02T00:00:00.999","2026-01-02T00:00:01"]):
            self.call(str(i), t)
        d = usage.query(self.home,"2026-01-01T23:59:59","2026-01-02T00:00:00")
        self.assertEqual(len(d["rows"]),2)
        self.assertEqual(len(d["trend"]),2)
        self.assertEqual(d["total"]["tokens"],220)
        self.assertEqual(d["total"]["fee"],4020)
        self.assertEqual(self.read()["total"]["tokens"],440)

    def test_key_intervals(self):
        self.call("a","2025-12-31T12:00:00")
        self.call("b","2026-01-01T12:00:00")
        self.call("c","2026-01-02T12:00:00")
        with patch.object(usage.time,"time",return_value=datetime(2026,1,1,18).timestamp()):
            self.read(name="设备一")
        self.login("two","2026-01-02T00:00:00")
        d = self.read(name="设备二")
        self.assertEqual(d["total"]["count"],1)
        self.assertEqual(self.read(key="设备一")["total"]["count"],1)
        self.assertEqual(usage.query(self.home,"2025-12-31",key="unknown")["total"]["count"],1)
        self.assertEqual(self.read(key="all")["total"]["count"],2)
        with self.assertRaises(ValueError):
            self.read(name="设备一")
        with self.assertRaises(ValueError):
            self.read(since="2025-01-01T00:00:00")

    def test_partial_tail_dedup_fork(self):
        self.call("one","2026-01-01T12:00:00")
        self.call("one","2026-01-01T12:00:00")
        self.call("foreign","2026-01-01T12:00:00",thread_id=str(uuid.uuid4()))
        self.call("two","2026-01-01T12:00:01",False)
        self.assertEqual(self.read()["total"]["count"],1)
        with self.path.open("ab") as f:
            f.write(b"\n")
        self.assertEqual(self.read()["total"]["count"],2)
        self.assertEqual(self.read()["total"]["count"],2)

    def test_long_input_and_ttl(self):
        self.assertEqual(usage.price("gpt-6.1-sol",[270000,2000,20,0],"30m"),[270000,50000,2000,0])
        self.assertEqual(usage.price("gpt-6.1-sol",[270001,2000,20,0],"12h"),[540002,200000,3000,0])

    def test_export_and_unknown_price(self):
        self.call("opaque","2026-01-02T12:00:00",model="unlisted")
        d = self.read(name="=SUM(1)")
        self.assertEqual(d["missing"],["unlisted"])
        with ZipFile(BytesIO(workbook(d))) as z:
            sheet = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
            self.assertIsNone(sheet.find(".//{*}f"))
            self.assertEqual(sheet.find(".//{*}c[@r='L2']/{*}v").text,"110")
            self.assertIn("=SUM(1)", "".join(sheet.itertext()))

    def test_display_name_and_rename(self):
        self.call("one","2026-01-02T12:00:00")
        self.assertEqual(self.read()["rows"][0]["title"], "")
        index = self.home/"session_index.jsonl"
        index.write_text("".join(json.dumps({"id":self.thread,"thread_name":s})+"\n"
                                 for s in ("旧名","索引名"))+'{"partial":')
        self.assertEqual(self.read()["rows"][0]["title"], "索引名")
        with closing(sqlite3.connect(self.home/"state_5.sqlite")) as db:
            db.execute("CREATE TABLE threads (id TEXT, name TEXT, title TEXT)")
            db.execute("INSERT INTO threads VALUES (?, ?, ?)",(self.thread,"=新名 & <示例>","消息正文"))
            db.commit()
            data = self.read()
            self.assertEqual(data["rows"][0]["title"], "=新名 & <示例>")
            with ZipFile(BytesIO(workbook(data))) as z:
                sheet = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
                self.assertIsNone(sheet.find(".//{*}f"))
                for col,val in [("D1","会话标题"),("D2","=新名 & <示例>"),("E2",self.thread)]:
                    self.assertEqual(sheet.find(f".//{{*}}c[@r='{col}']//{{*}}t").text,val)
            db.execute("UPDATE threads SET name=?",("再次改名",))
            db.commit()
            self.assertEqual(self.read()["rows"][0]["title"], "再次改名")
            index.unlink()
            db.execute("UPDATE threads SET name=NULL")
            db.commit()
            self.assertEqual(self.read()["rows"][0]["title"], "")
            db.execute("DROP TABLE threads")
            db.commit()
            self.assertEqual(self.read()["total"], data["total"])

    def test_thread_tree_and_filtered_parent(self):
        parent, root = str(uuid.uuid4()), str(uuid.uuid4())
        self.call("one","2026-01-02T12:00:00")
        with closing(sqlite3.connect(self.home/"state_5.sqlite")) as db:
            db.execute("CREATE TABLE threads (id TEXT, name TEXT, agent_nickname TEXT, agent_path TEXT)")
            db.execute("CREATE TABLE thread_spawn_edges (child_thread_id TEXT, parent_thread_id TEXT)")
            db.executemany("INSERT INTO threads VALUES (?,?,?,?)", [
                (self.thread,None,"Viewer","/root/task/check"),
                (parent,"检查任务","Worker","/root/task"),
                (root,"主调度",None,None)])
            db.executemany("INSERT INTO thread_spawn_edges VALUES (?,?)",[(self.thread,parent),(parent,root)])
            db.commit()
            data = self.read()
            self.assertEqual(len(data["rows"]),1)
            self.assertEqual(data["total"]["tokens"],110)
            self.assertEqual(data["rows"][0]["title"],"Viewer · check")
            self.assertEqual(data["threads"][self.thread]["parent"],parent)
            self.assertEqual(data["threads"][parent]["parent"],root)
            self.assertEqual(data["threads"][parent]["title"],"检查任务")
            with ZipFile(BytesIO(workbook(data))) as z:
                sheet = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
                self.assertEqual(sheet.find(".//{*}c[@r='M2']/{*}v").text,"0.6")
                self.assertEqual(sheet.find(".//{*}c[@r='Q2']//{*}t").text,"检查任务")
                self.assertEqual(sheet.find(".//{*}c[@r='R2']//{*}t").text,parent)
            db.execute("INSERT INTO thread_spawn_edges VALUES (?,?)",(root,self.thread))
            db.commit()
            self.assertEqual(sum(not t["parent"] for t in self.read()["threads"].values()),1)

    def test_log_parent_and_index_override(self):
        parent = str(uuid.uuid4())
        self.path.write_bytes(b"")
        self.append("session_meta",dict(id=self.thread,model_provider="openai",
                    parent_thread_id=parent,agent_nickname="Editor",agent_path="/root/edit"))
        self.call("one","2026-01-02T12:00:00",model="gpt-6.2-sol")
        d = self.read()
        self.assertEqual(d["threads"][self.thread]["parent"],parent)
        self.assertEqual(d["rows"][0]["title"],"Editor · edit")
        (self.home/"session_index.jsonl").write_text(json.dumps({"id":self.thread,"thread_name":"手动改名"}))
        self.assertEqual(self.read()["rows"][0]["title"],"手动改名")

    def test_modes_incremental_and_migration(self):
        self.append("turn_context",dict(turn_id="a",model="gpt-6.2-sol",effort="xhigh",service_tier="priority"))
        self.call("one","2026-01-02T11:00:00",turn_id="a")
        before = self.read(name="本机")
        self.assertEqual(before["rows"][0]["tier"],"Fast")
        with closing(sqlite3.connect(usage.storage(self.home))) as db:
            for table in ("mode_positions","call_modes","turn_modes","log_modes"):
                db.execute("DROP TABLE "+table)
            db.commit()
        after = self.read()
        self.assertEqual(before["rows"],after["rows"])
        self.assertEqual(before["total"],after["total"])
        self.call("two","2026-01-02T12:00:00",turn_id="a")
        self.append("turn_context",dict(turn_id="b",model="gpt-6.2-sol",effort="medium",service_tier="ultrafast"))
        self.call("three","2026-01-02T13:00:00",turn_id="b")
        self.call("four","2026-01-02T14:00:00",turn_id="b",service_tier="default")
        data = self.read()
        self.assertEqual([(r["effort"],r["tier"],r["count"]) for r in data["rows"]],
                         [("xhigh","Fast",2),("medium","Ultrafast",1),("medium","Standard",1)])
        self.assertEqual(data["total"]["tokens"],440)
        with ZipFile(BytesIO(workbook(data))) as z:
            sheet = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
            self.assertEqual(sheet.find(".//{*}c[@r='S2']//{*}t").text,"xhigh")
            self.assertEqual(sheet.find(".//{*}c[@r='T3']//{*}t").text,"Ultrafast")

    def test_log_modes_exact_turn_and_thread(self):
        turn = str(uuid.uuid4())
        self.append("turn_context",dict(turn_id=turn,model="gpt-6.2-sol",effort="max"))
        self.call("one","2026-01-02T11:00:00",turn_id=turn)
        with closing(sqlite3.connect(self.home/"logs_2.sqlite")) as logs:
            logs.execute("CREATE TABLE logs(id INTEGER PRIMARY KEY,thread_id TEXT,target TEXT,feedback_log_body TEXT)")
            def log(thread, tid, tier):
                msg = f'turn.id="{tid}" codex.turn.reasoning_effort=low tags_json=' + json.dumps(
                    {"feature.fast_mode":"true","feature.ultrafast_mode":"true","service_tier":tier})
                logs.execute("INSERT INTO logs(thread_id,target,feedback_log_body) VALUES (?,?,?)",
                             (thread,"feedback_tags",msg))
                logs.commit()
            log(str(uuid.uuid4()),turn,"priority")
            log(self.thread,str(uuid.uuid4()),"ultrafast")
            self.assertEqual(self.read()["rows"][0]["tier"],"")
            log(self.thread,turn,"priority")
            data = self.read()
            self.assertEqual(data["rows"][0]["tier"],"Fast")
            self.assertEqual(data["rows"][0]["effort"],"max")
        (self.home/"logs_2.sqlite").unlink()
        self.assertEqual(self.read()["rows"],data["rows"])

    def test_provider_pricing_and_local_filter(self):
        self.append("session_meta",{"id":self.thread,"model_provider":"relay"})
        self.call("one","2026-01-02T01:00:00",model="gpt-6.3-astra")
        (self.home/"config.toml").write_text('[model_providers.relay]\nname="测试中转"\n',encoding="utf8")
        d = self.read(key="all")
        row = d["rows"][0]
        self.assertEqual((row["provider"],row["origin"],row["key"]),("测试中转","服务商","服务商 · 测试中转"))
        self.assertEqual(d["total"]["fee"],8040)
        self.assertEqual(self.read(key=row["key"])["total"],d["total"])
        self.assertFalse(self.read(key="unknown")["rows"])
        self.assertFalse(self.read()["rows"])
        with ZipFile(BytesIO(workbook(d))) as z:
            sheet = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
            self.assertEqual(sheet.find(".//{*}c[@r='U2']//{*}t").text,"测试中转")
            self.assertEqual(sheet.find(".//{*}c[@r='V2']//{*}t").text,"服务商")

    def test_missing_provider_still_priced(self):
        self.append("session_meta",{"id":self.thread})
        self.call("one","2026-01-02T01:00:00",model="gpt-6.3-astra")
        (self.home/"auth.json").write_text("{")
        d = self.read(key="unknown")
        self.assertEqual(d["total"]["fee"],8040)
        self.assertEqual(d["rows"][0]["origin"],"未归属")
        with closing(sqlite3.connect(self.home/"state_5.sqlite")) as db:
            db.execute("CREATE TABLE threads(id TEXT,model_provider TEXT)")
            db.execute("INSERT INTO threads VALUES(?,?)",(self.thread,"local-relay"))
            db.commit()
        self.assertEqual(self.read(key="all")["rows"][0]["provider"],"local-relay")

    def test_assign_snapshot_and_undo(self):
        self.call("one","2026-01-02T01:00:00")
        self.call("two","2026-01-03T01:00:00")
        ids = {}
        d = usage.query(self.home,"2026-01-02",key="all",capture=ids)
        self.call("late","2026-01-02T01:00:01")
        with self.assertRaises(ValueError):
            self.read(snapshot=(d,ids),change=dict(target="new",name="sk-"+"invalid"))
        more = {}
        moved = self.read(snapshot=(d,ids),change=dict(target="new",name="归属测试",thread=self.thread),capture=more)
        self.assertEqual(moved["total"]["count"],1)
        self.assertEqual(moved["rows"][0]["origin"],"手动指定")
        self.assertEqual(self.read()["total"]["count"],2)
        self.assertEqual(self.read(key="all")["total"]["count"],3)
        with self.assertRaises(ValueError):
            self.read(snapshot=(d,ids),change=dict(target="chatgpt"))
        second = self.read(snapshot=(moved,more),change=dict(target="chatgpt"))
        self.assertEqual(second["total"]["count"],1)
        restored = self.read(snapshot=(second,{}),change=dict(undo=second["edits"][0]["id"]))
        self.assertEqual(self.read(key="归属测试")["total"]["count"],1)
        self.read(snapshot=(restored,{}),change=dict(undo=moved["edits"][0]["id"]))
        self.assertEqual(self.read()["total"]["count"],3)

    def test_bad_range(self):
        with self.assertRaises(ValueError):
            usage.interval("2026-01-01T12:00:01","2026-01-01T12:00:00")
