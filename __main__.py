"""python . [--cli]"""
import argparse
import i18n
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import os
import secrets
import sys
import time
import webbrowser
import sqlite3

from excel import workbook
from usage import query


def serve(home, launch):
    index = Path(__file__).with_name("index.html").read_text("utf-8")
    prefix = "/" + secrets.token_urlsafe(24) + "/"
    snapshots = OrderedDict()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, mime="application/json", code=200, filename=None):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'; base-uri 'none'")
            if filename:
                self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def valid(self):
            return self.headers.get("Host")==host and self.headers.get("Origin",origin)==origin

        def do_GET(self):
            if not self.valid() or not self.path.startswith(prefix):
                return self.send(b"{}",code=404)
            route = self.path[len(prefix):]
            if not route:
                return self.send(i18n.render(index,i18n.language(),i18n.preference()),"text/html; charset=utf-8")
            if route in snapshots:
                data, _, lang = snapshots[route]
                return self.send(workbook(data,lang),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 filename=('Codex-'+data["start"]+'_'+data["end"]+'.xlsx').replace(':',''))
            self.send(b"{}",code=404)

        def do_POST(self):
            if not self.valid() or self.path not in (prefix+"query",prefix+"language") or self.headers.get("Content-Type")!="application/json":
                return self.send(b"{}",code=403)
            lang = i18n.language()
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 4096:
                    raise ValueError
                args = json.loads(self.rfile.read(size))
                if not isinstance(args,dict):
                    raise ValueError
                if self.path == prefix+"language":
                    i18n.save_preference(args.get("language"))
                    return self.send(b"{}")
                requested = args.pop("lang", None)
                if requested in ("en", "zh"):
                    lang = requested
                cached = snapshots.get(args.pop("token",None))
                snapshot = cached[:2] if cached else None
                selected = {}
                data = query(home, snapshot=snapshot, capture=selected, **args)
                token = secrets.token_hex(12)+".xlsx"
                snapshots[token] = (data,selected,lang)
                if len(snapshots)>8:
                    snapshots.popitem(last=False)
                data["export"] = token
                self.server.active = time.monotonic()
                self.send(json.dumps(i18n.localized_report(data,lang)).encode())
            except (ValueError,TypeError,OverflowError) as exc:
                message = str(exc) if isinstance(exc,ValueError) and str(exc) else "请检查日期和设置"
                self.send(json.dumps({"error":i18n.translate(message, lang)}).encode(),code=400)
            except (OSError,RuntimeError,sqlite3.Error) as exc:
                self.send(json.dumps({"error":type(exc).__name__ + " · " + i18n.translate("请检查本机 Codex 登录及目录权限",lang)}).encode(),code=500)

    with HTTPServer(("127.0.0.1",0), Handler) as server:
        host = "127.0.0.1:"+str(server.server_port)
        origin = "http://"+host
        url = origin+prefix
        if sys.stdout:
            print(url,flush=True)
        if launch:
            if not webbrowser.open(url):
                raise OSError("无法打开默认浏览器")
        server.timeout = 2
        server.active = time.monotonic()
        while time.monotonic()-server.active < 120:
            server.handle_request()


def main():
    lang = i18n.language()
    parser = argparse.ArgumentParser(description="CodexUsage — local usage dashboard" if lang == "en" else "Codex 本地用量。无参数打开查询页。")
    parser.add_argument("--cli",action="store_true",help="Print a summary" if lang == "en" else "在终端查询")
    parser.add_argument("--json",action="store_true",help="Print JSON (fee values in 1/10,000,000 USD)" if lang == "en" else "输出 JSON，fee 的单位是千万分之一美元")
    parser.add_argument("--no-browser",action="store_true",help="Serve locally without opening a browser" if lang == "en" else "只启动本机查询服务")
    parser.add_argument("--from",dest="first",default="",help="Start date or local datetime" if lang == "en" else "起点 YYYY-MM-DD 或 YYYY-MM-DDTHH:MM:SS，默认今天零点")
    parser.add_argument("--to",dest="last",default="",help="End date or local datetime, inclusive" if lang == "en" else "终点，包含该秒，默认至起始日结束")
    parser.add_argument("--key",default="",help="Account alias, all, unknown or chatgpt" if lang == "en" else "Key 别名，all、unknown 或 chatgpt，默认当前登录")
    parser.add_argument("--name",help="Local alias for the current key. Never enter a secret." if lang == "en" else "命名当前 Key，不要填写密钥")
    parser.add_argument("--since",help="Set the current login start time" if lang == "en" else "校正当前登录起点 YYYY-MM-DDTHH:MM:SS")
    parser.add_argument("--fx",type=float,help="CNY per USD" if lang == "en" else "设置人民币汇率")
    parser.add_argument("--ttl",choices=["30m","12h"],help="Assumed cache duration" if lang == "en" else "缓存写入时长假设")
    parser.add_argument("--export",type=Path,help="Write a new Excel file" if lang == "en" else "导出到新 .xlsx 文件")
    args = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
    if not home.is_dir():
        raise ValueError("未找到本机 Codex 目录，请先启动 Codex 并登录。")
    if args.no_browser or not any((args.cli,args.json,args.export,args.key,args.first,args.last,
                                   args.name,args.since,args.fx is not None,args.ttl)):
        serve(home, not args.no_browser)
        return
    if args.export and (args.export.exists() or args.export.suffix.lower()!=".xlsx"):
        parser.error(i18n.translate("请选择新的 .xlsx 文件名",lang))
    r = query(home,**{k:vars(args)[k] for k in ("first","last","key","name","since","fx","ttl")})
    if args.export:
        with args.export.open("xb") as fp:
            fp.write(workbook(r,lang))
    if not sys.stdout:
        return
    r = i18n.localized_report(r,lang)
    if args.json:
        print(json.dumps(r,ensure_ascii=False))
        return
    t = r["total"]
    usd = t.get("fee",0)/1e7
    separator = i18n.translate(" 至 ", lang)
    print(f'{r["start"]}{separator}{r["end"]}  {r["names"][r["key"]]}  {r["at"]}')
    if lang == "en":
        print(f'{t.get("count",0):,} requests  {t.get("tokens",0):,} tokens  Est. USD {usd:.4f} / CNY {usd*r["fx"]:.2f}')
        print("Local estimates only. ChatGPT usage is shown at API rates.")
    else:
        print(f'{t.get("count",0):,} 次请求  {t.get("tokens",0):,} Token  参考 USD {usd:.4f} / ¥{usd*r["fx"]:.2f}')
        print("以下为本地归属估算，ChatGPT 折算不代表 API 扣费")
    unknown = i18n.translate("未知",lang)
    for row in r["rows"]:
        print(f'{row["day"]}  {row["key"]}  {row["role"]} {row["thread"][:8]}  {row["title"]}  {row["model"]}'
              f'  {row["effort"] or unknown}  {row["tier"] or unknown}  {row["provider"]}  {row["origin"]}'
              f'  {row["tokens"]:,}  USD {row.get("fee",0)/1e7:.4f}')
    if r["missing"] or r["errors"] or r["skipped"]:
        if lang == "en":
            print("Unpriced models",r["missing"],"Read errors",r["errors"],"Skipped",r["skipped"])
        else:
            print("未计价模型",r["missing"],"读取失败",r["errors"],"索引跳过",r["skipped"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError,OSError,sqlite3.Error) as error:
        message = i18n.translate(str(error), i18n.language())
        if sys.stderr:
            print(message,file=sys.stderr)
        elif sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message, "CodexUsage", 16)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.run(["/usr/bin/osascript","-e",'on run argv','-e',
                            'display alert "CodexUsage" message (item 1 of argv)','-e','end run',message])
        sys.exit(1)
