"""本地 Codex 用量。索引从不保存提示词、工具结果、响应正文或凭据。"""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, date
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
import sys
import tomllib
import uuid

# Standard，每百万 Token 的美元价，顺序为缓存读、30 分钟写、输出、普通输入。
RATES = {
    "gpt-6.2-sol": (.10, 2.50, 10, 2),
    "gpt-6.1-sol": (.10, 2.50, 10, 2),
    "gpt-6.1-terra": (.05, 1.25, 5, 1),
    "gpt-6.2-astra": (.40, 10, 40, 8),
    "gpt-6.3-astra": (.40, 10, 40, 8),
}
PARTS = ("read", "write", "out", "normal")
UNKNOWN = "unknown"
ALL = "all"
CHAT = "chatgpt"
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
 id TEXT PRIMARY KEY, pos INTEGER, stamp INTEGER, provider TEXT, role TEXT, skipped INTEGER);
CREATE TABLE IF NOT EXISTS calls(
 rid TEXT PRIMARY KEY, ts REAL, thread TEXT, model TEXT, read INTEGER,
 write INTEGER, out INTEGER, normal INTEGER);
CREATE INDEX IF NOT EXISTS calls_ts ON calls(ts);
CREATE INDEX IF NOT EXISTS calls_thread ON calls(thread);
CREATE TABLE IF NOT EXISTS contexts(thread TEXT, turn TEXT, model TEXT, PRIMARY KEY(thread,turn));
CREATE TABLE IF NOT EXISTS mode_positions(thread TEXT PRIMARY KEY, pos INTEGER);
CREATE TABLE IF NOT EXISTS turn_modes(thread TEXT, turn TEXT, effort TEXT, tier TEXT, PRIMARY KEY(thread,turn));
CREATE TABLE IF NOT EXISTS call_modes(rid TEXT PRIMARY KEY, turn TEXT, effort TEXT, tier TEXT);
CREATE TABLE IF NOT EXISTS log_modes(thread TEXT, turn TEXT, effort TEXT, tier TEXT, PRIMARY KEY(thread,turn));
CREATE TABLE IF NOT EXISTS names(id TEXT PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS periods(start REAL PRIMARY KEY, id TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS edits(
 id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT, source TEXT, first TEXT, last TEXT, count INTEGER);
CREATE TABLE IF NOT EXISTS assigned(edit INTEGER, rid TEXT, PRIMARY KEY(edit,rid));
CREATE INDEX IF NOT EXISTS assigned_rid ON assigned(rid,edit);
"""
def digest(data):
    return hashlib.sha256(data).hexdigest()[:24]


def storage(home):
    folder = "Library/Application Support" if sys.platform == "darwin" else ".local/share"
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()/folder)
    path = base / "CodexUsage" / digest(os.path.normcase(str(home.resolve())).encode())
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path / "usage.sqlite3"


def setting(db, key, default=""):
    row = db.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    return row[0] if row else default


def save(db, key, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, str(value)))


def identify(db, home):
    """只信任 Codex 已保存的登录。密文变更时重新确认登录模式，后续查询复用本机验证结果。"""
    cfg = home / "config.toml"
    config = cfg.read_text("utf-8-sig") if cfg.is_file() else ""
    mode = re.search(r'(?m)^\s*cli_auth_credentials_store\s*=\s*["\x27](\w+)', config)
    store = mode[1] if mode else "auto"
    enc = home / "secrets/codex_auth.age"
    auth = home / "auth.json"
    if store == "keyring" or (store == "auto" and enc.is_file()):
        if not enc.is_file():
            return UNKNOWN, time.time()
        key = digest(enc.read_bytes())
        known = db.execute("SELECT id FROM names WHERE id=?", (key,)).fetchone()
        if known:
            return key, enc.stat().st_mtime
        if setting(db, "chat_envelope") == key:
            return CHAT, enc.stat().st_mtime
        cli = shutil.which("codex.exe" if os.name == "nt" else "codex")
        if cli:
            try:
                check = subprocess.run([cli, "login", "status"], cwd=home,
                    env=dict(os.environ, CODEX_HOME=str(home)), timeout=12,
                    capture_output=True, stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                status = (check.stdout + check.stderr).lower()
                if check.returncode == 0 and b"api key" in status:
                    return key, enc.stat().st_mtime
                if check.returncode == 0 and b"chatgpt" in status:
                    save(db, "chat_envelope", key)
                    return CHAT, enc.stat().st_mtime
            except (OSError, subprocess.TimeoutExpired):
                pass
        return UNKNOWN, enc.stat().st_mtime
    if auth.is_file():
        data = json.loads(auth.read_bytes())
        stamp = auth.stat().st_mtime
        if data.get("auth_mode") == "chatgpt":
            return CHAT, stamp
        if data.get("OPENAI_API_KEY") and data.get("auth_mode") in (None, "apikey", "apiKey"):
            return digest(data["OPENAI_API_KEY"].encode()), stamp
    return UNKNOWN, time.time()


def observe(db, home):
    try:
        current, stamp = identify(db, home)
    except (ValueError, OSError, AttributeError):
        current, stamp = UNKNOWN, time.time()
    last = db.execute("SELECT start,id FROM periods ORDER BY start DESC LIMIT 1").fetchone()
    if current not in (UNKNOWN, CHAT):
        db.execute("INSERT OR IGNORE INTO names VALUES (?,?)", (current, "Key · " + current[:8]))
    if not last or last[1] != current:
        # 不能把新 Key 追溯到凭据变更前。发现无法识别的登录时停止旧归属。
        stamp = min(time.time(), stamp)
        if last:
            stamp = max(stamp, float(setting(db, "seen", last[0])), last[0]+.000001)
        db.execute("INSERT INTO periods VALUES (?,?)", (stamp, current))
    save(db, "seen", time.time())
    return current


def alias(value):
    name = value.strip() if isinstance(value,str) else ""
    if (not 1 <= len(name) <= 40 or re.search(r"(?i)sk-|[\x00-\x1f]", name)
            or name.lower() in ("未归属", CHAT, UNKNOWN, ALL, "全部记录", "all records", "unassigned")
            or name.lower().startswith(("服务商 · ", "provider · ", "provider:", "local:"))
            or re.fullmatch("[a-f0-9]{24}", name)):
        raise ValueError("请填写 1–40 字的本地别名，不要输入密钥")
    return name


def configure(db, current, name=None, since=None, fx=None):
    if fx is not None:
        if not 0.001 <= float(fx) <= 1000:
            raise ValueError("汇率超出范围")
        save(db, "fx", float(fx))
    if name is None and not since:
        return
    if current in (UNKNOWN, CHAT):
        raise ValueError("当前未检测到可命名的 API Key")
    if name is not None:
        name = alias(name)
        try:
            db.execute("UPDATE names SET name=? WHERE id=?", (name, current))
        except sqlite3.IntegrityError:
            raise ValueError("这个别名已被其他 Key 使用") from None
    if since:
        stamp = datetime.fromisoformat(since).timestamp()
        last = db.execute("SELECT start,id FROM periods ORDER BY start DESC LIMIT 2").fetchall()
        if not last or last[0][1] != current or stamp > time.time() or (len(last)>1 and stamp <= last[1][0]):
            raise ValueError("起点必须晚于上次切换且不晚于现在")
        db.execute("UPDATE periods SET start=? WHERE start=?", (stamp, last[0][0]))


def update_assignment(db, change, snapshot):
    """只修改快照中已有的请求，撤销后回到上一次归属。"""
    previous, selected = snapshot
    revision = int(setting(db, "revision", 0))
    if revision != previous["revision"]:
        raise ValueError("归属已经变化，请刷新后重试")
    if "undo" in change:
        edit = change["undo"]
        if not isinstance(edit, int) or not db.execute("DELETE FROM edits WHERE id=?", (edit,)).rowcount:
            raise ValueError("找不到这次修改")
        db.execute("DELETE FROM assigned WHERE edit=?", (edit,))
        target = ALL
    else:
        thread = change.get("thread")
        rids = selected.get(thread, []) if thread else [rid for ids in selected.values() for rid in ids]
        if not rids:
            raise ValueError("所选范围没有用量记录")
        target = change.get("target")
        if target == "new":
            target = "local:" + uuid.uuid4().hex
            try:
                db.execute("INSERT INTO names VALUES (?,?)", (target, alias(change.get("name"))))
            except sqlite3.IntegrityError:
                raise ValueError("别名已存在，请直接选择该账号") from None
        elif target != CHAT and not db.execute("SELECT 1 FROM names WHERE id=?", (target,)).fetchone():
            raise ValueError("请选择一个本机账号或新建别名")
        source = previous["names"][previous["key"]]
        if thread:
            source += " · " + thread[:8]
        edit = db.execute("INSERT INTO edits(target,source,first,last,count) VALUES (?,?,?,?,?)",
                          (target,source,previous["start"],previous["end"],len(rids))).lastrowid
        db.executemany("INSERT INTO assigned VALUES (?,?)", ((edit,rid) for rid in rids))
    save(db,"revision",revision+1)
    return target


def providers(db, home):
    """服务商是独立的统计来源。缺少日志标识时仅按同一个会话 ID 补全。"""
    missing = {t for t, in db.execute("SELECT id FROM files WHERE trim(coalesce(provider,''))=''")}
    fallback = {}
    if missing:
        try:
            files = [p for p in home.glob("state_*.sqlite") if p.stem[6:].isdigit()]
            if files:
                path = max(files, key=lambda p:int(p.stem[6:]))
                with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.2)) as state:
                    fallback = {t:p for t,p in state.execute("SELECT id,model_provider FROM threads")
                                if t in missing and p}
        except (sqlite3.Error, OSError):
            pass
    try:
        cfg = tomllib.loads((home/"config.toml").read_text("utf-8-sig")).get("model_providers",{})
    except (ValueError, OSError):
        cfg = {}
    def safe(s):
        return (isinstance(s,str) and re.fullmatch(r"[\w .()+-]{1,64}",s)
                and not re.search(r"(?i)sk-|[a-z\d]{32,}",s))
    labels = {raw:None for raw, in db.execute("SELECT DISTINCT provider FROM files")}
    labels.update(dict.fromkeys(fallback.values()))
    for raw in labels:
        pid = raw.strip() if isinstance(raw,str) else ""
        if not pid or pid.lower() in ("unknown","unset"):
            labels[raw] = (UNKNOWN,"未知")
        elif pid.lower() == "openai":
            labels[raw] = (None,"OpenAI")
        else:
            item = cfg.get(pid) if isinstance(cfg,dict) else None
            name = item.get("name") if isinstance(item,dict) else None
            code = digest(pid.encode())
            label = name.strip() if safe(name) and name.strip() else pid if safe(pid) else "自定义 "+code[:6]
            labels[raw] = ("provider:"+code, label)
    return fallback, labels


EFFORTS = {"none","minimal","low","medium","high","xhigh","max","ultra"}
TIERS = {"priority":"Fast", "fast":"Fast", "ultrafast":"Ultrafast",
         "default":"Standard", "standard":"Standard", "flex":"Flex"}


def modes(payload):
    effort = str(payload.get("effort") or payload.get("reasoning_effort") or "").lower()
    tier = str(payload.get("service_tier") or payload.get("serviceTier") or "").lower()
    return effort if effort in EFFORTS else None, TIERS.get(tier)


def index_log_modes(db, home):
    """仅从 Codex 的回合诊断标签提取档位，不保存日志正文或功能开关。"""
    try:
        files = [p for p in home.glob("logs_*.sqlite") if p.stem[5:].isdigit()]
        path = max(files, key=lambda p: int(p.stem[5:]), default=None)
        if not path:
            return
        key = "last_tag_id:" + path.name
        last = int(setting(db, key, 0))
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.2)) as logs:
            end = logs.execute("SELECT coalesce(max(id),0) FROM logs").fetchone()[0]
            if last > end:
                last = 0
            sql = """SELECT thread_id,feedback_log_body FROM logs WHERE id>? AND id<=?
                     AND target='feedback_tags' AND thread_id IS NOT NULL ORDER BY id"""
            for thread, body in logs.execute(sql, (last,end)):
                if not isinstance(body, str) or "service_tier" not in body:
                    continue
                turn = re.search(r'\bturn[_.]id="?([0-9a-fA-F-]{36})\b', body)
                tier = re.search(r'"service_tier"\s*:\s*"(\w+)"', body)
                if not turn or not tier:
                    continue
                effort = re.search(r'\breasoning_effort="?(\w+)', body)
                level, speed = modes(dict(effort=effort[1] if effort else "",service_tier=tier[1]))
                if speed:
                    db.execute("INSERT OR REPLACE INTO log_modes VALUES (?,?,?,?)",
                               (thread, turn[1], level, speed))
            save(db, key, end)
    except (OSError, sqlite3.Error):
        # 旧版 Codex 或已轮转的日志不影响独立的用量索引。
        pass


def index_file(db, path, thread, workers, dispatcher):
    stat = path.stat()
    row = db.execute("SELECT pos,stamp,provider,role,skipped FROM files WHERE id=?", (thread,)).fetchone()
    pos, stamp, provider, role, skipped = row or (0, 0, "", "会话", 0)
    mode_pos = db.execute("SELECT pos FROM mode_positions WHERE thread=?", (thread,)).fetchone()
    if pos == stat.st_size and stamp == stat.st_mtime_ns and mode_pos == (pos,):
        return
    if row and (stat.st_size < pos or stat.st_mtime_ns < stamp or
                (stat.st_size == pos and stamp != stat.st_mtime_ns)):
        db.execute("DELETE FROM call_modes WHERE rid IN (SELECT rid FROM calls WHERE thread=?)", (thread,))
        db.execute("DELETE FROM calls WHERE thread=?", (thread,))
        db.execute("DELETE FROM turn_modes WHERE thread=?", (thread,))
        pos = skipped = 0
    # 兼容旧版索引，按查询范围补齐历史档位，保留原有用量和登录时段。
    if mode_pos != (pos,):
        pos = skipped = 0
    batch = []
    requests, turns = [], {}
    contexts = dict(db.execute("SELECT turn,model FROM contexts WHERE thread=?", (thread,))) if pos else {}
    with path.open("rb") as fp:
        fp.seek(pos)
        while pos < stat.st_size:
            line = fp.readline()
            if not line.endswith(b"\n"):
                break  # 写入中的最后一条，下次从原位置继续
            pos += len(line)
            head = line[:128]
            if b'"token_usage_record"' not in head and b'"session_meta"' not in head and b'"turn_context"' not in head:
                continue
            try:
                rec = json.loads(line)
                p = rec["payload"]
                if rec["type"] == "turn_context":
                    if p.get("turn_id"):
                        turns[p["turn_id"]] = modes(p)
                    if p.get("turn_id") and p.get("model"):
                        model = p["model"]
                        if re.fullmatch(r"[\w.:-]{1,100}",model) and not model.startswith("sk-"):
                            contexts[p["turn_id"]] = model
                    continue
                if rec["type"] == "session_meta":
                    if p.get("id") != thread:
                        continue
                    provider = p.get("model_provider", "")
                    if thread == dispatcher:
                        role = "主会话"
                    elif thread in workers:
                        role = "工作会话"
                    elif p.get("parent_thread_id") or "subagent" in str(p.get("source", "")):
                        role = "子会话"
                    continue
                if rec["type"] != "token_usage_record" or p["thread_id"] != thread:
                    continue  # fork 前缀属于原线程
                u = p["usage"]
                read, write = u.get("cached_input_tokens", 0), u.get("cache_write_input_tokens", 0)
                normal = u["input_tokens"] - read - write
                output = u["output_tokens"]  # 已含推理
                if min(read, write, normal, output) < 0 or not p.get("response_id"):
                    raise ValueError
                model = p.get("model") or contexts.get(p.get("turn_id")) or "未知模型"
                if not re.fullmatch(r"[\w.:-]{1,100}", model) or model.startswith("sk-"):
                    raise ValueError
                rid = digest(p["response_id"].encode())
                batch.append((rid, datetime.fromisoformat(rec["timestamp"]).timestamp(),
                              thread, model, read, write, output, normal))
                requests.append((rid,p.get("turn_id"),*modes(p)))
            except (KeyError, ValueError, TypeError, AttributeError):
                skipped += 1
    db.executemany("INSERT OR IGNORE INTO calls VALUES (?,?,?,?,?,?,?,?)", batch)
    db.executemany("INSERT OR IGNORE INTO call_modes VALUES (?,?,?,?)", requests)
    db.executemany("INSERT OR REPLACE INTO turn_modes VALUES (?,?,?,?)",
                   ((thread, turn, *values) for turn, values in turns.items()))
    db.execute("INSERT OR REPLACE INTO mode_positions VALUES (?,?)", (thread, pos))
    db.executemany("INSERT OR REPLACE INTO contexts VALUES (?,?,?)",
                   ((thread, turn, model) for turn,model in contexts.items()))
    db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?)",
               (thread, pos, stat.st_mtime_ns, provider, role, skipped))


def scan(db, home, start):
    workers, dispatcher = set(), None
    state = Path(os.environ.get("APPDATA", Path.home()/".config")) / "mvp-agent/state.json"
    if state.is_file():
        try:
            mvp = json.loads(state.read_bytes())
            workers = {v["Task"].get("workerThreadId") for v in mvp["Tasks"].values()}
            dispatcher = mvp["Host"]["Dispatcher"]
        except (OSError, ValueError, TypeError, KeyError):
            pass
    errors = 0
    paths = {}
    # Windows 上持续写入的会话可能在句柄关闭前一直保留昨天的修改时间。
    included = {t for t, in db.execute("SELECT DISTINCT thread FROM calls WHERE ts>=?", (start,))}
    positions = dict(db.execute("SELECT id,pos FROM files"))
    for root in (home/"sessions", home/"archived_sessions"):
        for path in root.rglob("rollout-*.jsonl"):
            try:
                thread = str(uuid.UUID(path.stem[-36:]))
                paths[thread] = path
                stat = path.stat()
                if (stat.st_mtime < start and thread not in included
                        and positions.get(thread,stat.st_size) == stat.st_size):
                    continue
                index_file(db, path, thread, workers, dispatcher)
            except (OSError, ValueError):
                errors += 1
    return errors, paths


def price(model, parts, ttl):
    rates = RATES.get(model)
    if not rates:
        return None
    long = parts[0] + parts[1] + parts[3] > 272000
    factors = (2,2,1.5,2) if long else (1,1,1,1)
    result = [n * rate * multiplier for n,rate,multiplier in zip(parts,rates,factors)]
    if ttl == "12h":
        result[1] *= 2
    return [round(v * 10) for v in result]  # 单位为千万分之一美元


def interval(first,last):
    """界面包含首尾秒。数据库统一使用左闭右开区间，覆盖尾秒内的毫秒记录。"""
    today = date.today().isoformat()
    first = first or today
    last = last or first[:10]
    def parse(value, end):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", value):
            raise ValueError("日期格式为 YYYY-MM-DD，可附加 HH:MM:SS")
        if len(value)==10:
            value += "T23:59:59" if end else "T00:00:00"
        elif len(value)==16:
            value += ":00"
        return datetime.fromisoformat(value)
    a,b = parse(first,False),parse(last,True)
    if a>b or (b-a).days>3659:
        raise ValueError("时间顺序有误或跨度超过十年")
    return a,b


def session_tree(home, roles, paths):
    """只查询命中的会话和祖先。threads.title 可能是整条用户消息。"""
    if not roles:
        return {}
    info = {}
    aliases = {}

    def clean(value):
        if not isinstance(value, str):
            return ""
        text = " ".join(value.split())
        return re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]", "", text)[:512]

    def metadata(tid, row, edge):
        parent = edge
        nick, path = row.get("agent_nickname"), row.get("agent_path")
        # 部分系统子会话只有日志头记录了父会话。
        if tid in paths and (not row or (not parent and
                (roles.get(tid) == "子会话" or "subagent" in str(row.get("source"))))):
            try:
                with paths[tid].open("rb") as fp:
                    rec = json.loads(fp.readline(4 * 1024 * 1024))
                p = rec["payload"]
                if rec["type"] == "session_meta" and p["id"] == tid:
                    parent = p.get("parent_thread_id")
                    nick, path = nick or p.get("agent_nickname"), path or p.get("agent_path")
                    row.setdefault("source", p.get("source"))
            except (OSError, ValueError, KeyError, TypeError):
                pass
        source = row.get("source")
        if isinstance(source, str) and source.startswith("{"):
            try:
                source = json.loads(source)
            except ValueError:
                source = None
        if isinstance(source, dict) and isinstance(source.get("subagent"), dict):
            spawn = source["subagent"].get("thread_spawn")
            if isinstance(spawn, dict):
                parent = parent or spawn.get("parent_thread_id")
                nick = nick or spawn.get("agent_nickname")
                path = path or spawn.get("agent_path")
        try:
            parent = str(uuid.UUID(str(parent))) if parent else None
        except ValueError:
            parent = None
        if parent == tid:
            parent = None
        task = clean(path).rstrip("/").split("/")[-1]
        aliases[tid] = " · ".join(dict.fromkeys(filter(None, (clean(nick), task))))
        return dict(title=clean(row.get("name")), parent=parent,
                    role=roles.get(tid, "子会话" if parent else "会话"))

    state = None
    columns = []
    edges = {}
    try:
        files = [p for p in home.glob("state_*.sqlite") if p.stem[6:].isdigit()]
        path = max(files, key=lambda p: int(p.stem[6:]), default=None)
        if path:
            uri = path.resolve().as_uri() + "?mode=ro"
            state = sqlite3.connect(uri, uri=True, timeout=0.2)
            available = {r[1] for r in state.execute("PRAGMA table_info(threads)")}
            columns = [k for k in ("name","agent_nickname","agent_path","source") if k in available]
            edges = dict(state.execute("SELECT child_thread_id,parent_thread_id FROM thread_spawn_edges"))
    except (OSError, sqlite3.Error):
        pass
    try:
        pending = set(roles)
        while pending:
            ids, pending = list(pending), set()
            for i in range(0, len(ids), 500):
                batch = ids[i:i+500]
                rows = {}
                if columns:
                    marks = ",".join("?" for _ in batch)
                    sql = f"SELECT id,{','.join(columns)} FROM threads WHERE id IN ({marks})"
                    try:
                        rows = {tid:dict(zip(columns, values)) for tid,*values in state.execute(sql, batch)}
                    except sqlite3.Error:
                        columns = []
                for tid in batch:
                    info[tid] = metadata(tid, rows.get(tid, {}), edges.get(tid))
                    parent = info[tid]["parent"]
                    if parent and parent not in info:
                        pending.add(parent)
            pending.difference_update(info)
    finally:
        if state:
            state.close()
    missing = {tid for tid, item in info.items() if not item["title"]}
    if missing:
        try:
            with (home / "session_index.jsonl").open("rb") as index:
                for line in index:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item, dict):
                        continue
                    tid = item.get("id")
                    if isinstance(tid, str) and tid in missing:
                        info[tid]["title"] = clean(item.get("thread_name"))
        except OSError:
            pass
    for tid in missing:
        if not info[tid]["title"]:
            info[tid]["title"] = aliases[tid]
    # 损坏的循环关系不能导致整组用量消失。
    for tid in info:
        seen = {tid}
        while parent := info[tid]["parent"]:
            if parent in seen:
                info[tid]["parent"] = None
                break
            seen.add(parent)
            tid = parent
    return info


def report(db, current, a, b, key, ttl, errors, home, paths, capture=None):
    start = a.timestamp()
    end = b.timestamp()+1
    first,last = a.date().isoformat(),b.date().isoformat()
    span = (b-a).total_seconds()+1
    step = next((n for n in (1,5,10,30,60,300,600,1800,3600,7200,14400)
                 if span<=n*32), None)
    def stamp(dt):
        if step is None:
            return dt.date().isoformat()
        fmt = "%H:%M:%S" if step<60 or a.second else "%H:%M"
        return dt.strftime(fmt if first==last else "%m-%d "+fmt)
    if step:
        buckets = [stamp(a+timedelta(seconds=offset)) for offset in range(0,int(span),step)]
    else:
        buckets = [(a.date()+timedelta(days=i)).isoformat() for i in range((b.date()-a.date()).days+1)]
    names = {ALL:"全部记录", UNKNOWN:"未归属", CHAT:"ChatGPT", **dict(db.execute("SELECT id,name FROM names"))}
    fallback, labels = providers(db, home)
    accounts = [k for k in names if k not in (ALL,UNKNOWN)]
    for provider_id, label in sorted(labels.values(),key=lambda pair:pair[0] or ""):
        if provider_id and provider_id != UNKNOWN and provider_id not in names:
            name = "服务商 · " + label
            names[provider_id] = name if name not in names.values() else name+" "+provider_id[-6:]
    edits = [dict(id=i,source=s,target=names[k],start=f,end=l,count=n) for i,k,s,f,l,n
             in db.execute("SELECT id,target,source,first,last,count FROM edits ORDER BY id DESC")]
    if key not in names:
        matches = [k for k,n in names.items() if n == key]
        if not matches:
            raise ValueError("找不到该 Key 别名")
        key = matches[0]
    periods = db.execute("SELECT start,id FROM periods ORDER BY start").fetchall()
    active = UNKNOWN
    cursor = 0
    grouped = defaultdict(Counter)
    trend = defaultdict(Counter)
    total = Counter()
    missing = set()
    sql = """SELECT c.rid,ts,c.thread,role,provider,model,
                    coalesce(m.effort,t.effort,l.effort,''),coalesce(m.tier,t.tier,l.tier,''),
                    e.target,read,write,out,normal
             FROM calls c JOIN files ON c.thread=files.id
             LEFT JOIN call_modes m ON m.rid=c.rid
             LEFT JOIN turn_modes t ON t.thread=c.thread AND t.turn=m.turn
             LEFT JOIN log_modes l ON l.thread=c.thread AND l.turn=m.turn
             LEFT JOIN edits e ON e.id=(SELECT max(edit) FROM assigned WHERE rid=c.rid)
             WHERE ts>=? AND ts<? ORDER BY ts"""
    for rid,ts,thread,role,provider,model,effort,tier,override,*parts in db.execute(sql, (start,end)):
        while cursor < len(periods) and periods[cursor][0] <= ts:
            active = periods[cursor][1]
            cursor += 1
        provider_id, label = labels[fallback.get(thread,provider)]
        owner = override or provider_id or active
        if key != ALL and key != owner:
            continue
        if capture is not None:
            capture.setdefault(thread,[]).append(rid)
        origin = "手动指定" if override else "未归属" if owner == UNKNOWN else "服务商" if provider_id else "登录时段"
        local = datetime.fromtimestamp(ts)
        day = local.date().isoformat()
        bucket = buckets[int((local-a).total_seconds()//step)] if step else day
        costs = price(model, parts, ttl)
        item = dict(zip(PARTS, parts), count=1, tokens=sum(parts))
        if costs is None:
            missing.add(model)
            item["unpriced"] = 1
        else:
            item.update({"fee_"+k:v for k,v in zip(PARTS,costs)})
            item["fee"] = sum(costs)
        total.update(item)
        grouped[day, names[owner], role, thread, model, effort, tier, label, origin].update(item)
        trend[bucket].update(item)
    threads = session_tree(home, {t:r for _,_,r,t,*_ in grouped}, paths)
    rows = [dict(v, day=d, key=n, role=r, thread=t, model=m, title=threads[t]["title"], effort=e, tier=s,
                 provider=p, origin=o) for (d,n,r,t,m,e,s,p,o),v in grouped.items()]
    return dict(current=current, key=key, names=names, first=first, last=last, ttl=ttl,buckets=buckets,
                start=a.isoformat(timespec="seconds"), end=b.isoformat(timespec="seconds"),
                since=datetime.fromtimestamp(periods[-1][0]).isoformat(timespec="seconds"),
                at=datetime.now().isoformat(timespec="seconds"), fx=float(setting(db, "fx", "6.7087")),
                rows=rows, threads=threads, trend=trend, total=total, missing=sorted(missing), errors=errors,
                accounts=accounts, edits=edits, revision=int(setting(db,"revision",0)),
                skipped=db.execute("SELECT coalesce(sum(skipped),0) FROM files").fetchone()[0])


def query(home, first="", last="", key="", name=None, since=None, fx=None, ttl=None, expected=None,
          change=None, snapshot=None, capture=None):
    a,b = interval(first,last)
    with closing(sqlite3.connect(storage(home), timeout=180)) as db:
        db.executescript(SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = observe(db, home)
            if expected is not None and current != expected:
                raise ValueError("登录已变化，请刷新后再设置")
            configure(db, current, name, since, fx)
            if change is not None:
                if not snapshot or not isinstance(change,dict):
                    raise ValueError("快照已过期，请刷新后重试")
                key = update_assignment(db, change, snapshot)
            if ttl is not None:
                if ttl not in ("30m","12h"):
                    raise ValueError("未知缓存时长")
                save(db, "ttl", ttl)
            index_log_modes(db, home)
            errors, paths = scan(db, home, a.timestamp())
            return report(db, current, a, b, key or current, setting(db,"ttl","30m"), errors, home, paths, capture)
