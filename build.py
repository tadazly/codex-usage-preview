"""Build and smoke-test native CodexUsage artifacts on a supported host."""
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import uuid
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
WORK = ROOT / "build"


def png(size):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))

    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            a, b = (x+.5)*32/size, (y+.5)*32/size
            corner = max(abs(a-16)-10, 0)**2 + max(abs(b-16)-10, 0)**2 > 36
            bar = any(abs(a-i) <= 2 and 6 <= b <= j for i,j in ((9,15),(16,20),(23,26)))
            pixels.extend((255,255,255,255) if bar else (0,99,72,0 if corner else 255))
    header = struct.pack(">IIBBBBB",size,size,8,6,0,0,0)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",zlib.compress(pixels))+chunk(b"IEND",b"")


def icon(mac):
    path = WORK / ("icon.icns" if mac else "icon.ico")
    if mac:
        records = bytearray()
        for kind, n in [(b"icp4",16),(b"icp5",32),(b"icp6",64),(b"ic07",128),
                        (b"ic08",256),(b"ic09",512),(b"ic10",1024)]:
            image = png(n)
            records.extend(struct.pack(">4sI", kind, len(image)+8)+image)
        path.write_bytes(struct.pack(">4sI",b"icns",len(records)+8)+records)
    else:
        sizes = [16,32,48,64,128,256]
        directory = struct.pack("<HHH",0,1,len(sizes))
        payload = bytearray()
        for size in sizes:
            image = png(size)
            offset = 6 + 16*len(sizes) + len(payload)
            directory += struct.pack("<BBBBHHII",size%256,size%256,0,0,1,32,len(image),offset)
            payload.extend(image)
        path.write_bytes(directory+payload)
    return path


def smoke(executable):
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        sessions = home / "sessions"
        sessions.mkdir()
        tid = str(uuid.uuid4())
        events = [
            {"type":"session_meta","payload":{"id":tid,"model_provider":"relay"}},
            {"type":"token_usage_record","timestamp":"2026-01-01T12:00:00",
             "payload":{"thread_id":tid,"response_id":"sample","model":"gpt-6.2-sol",
                        "usage":{"input_tokens":123,"output_tokens":7}}},
        ]
        (sessions/f"rollout-{tid}.jsonl").write_text(
            "".join(json.dumps(event)+"\n" for event in events), encoding="utf-8")
        env = dict(os.environ,CODEX_HOME=temp,LOCALAPPDATA=temp,APPDATA=temp)
        pref = home / "CodexUsage" / "language.txt"
        pref.parent.mkdir()
        for lang, title in [("en","Overview"),("zh","概览")]:
            pref.write_text(lang, encoding="utf-8")
            dest = home / (lang+".xlsx")
            subprocess.run([executable,"--from","2026-01-01","--key","all","--export",dest],
                           cwd=home,env=env,check=True,timeout=90)
            with ZipFile(dest) as book:
                if title.encode() not in book.read("xl/workbook.xml") or b"<v>130</v>" not in book.read("xl/worksheets/sheet2.xml"):
                    raise RuntimeError("Packaged Excel smoke test failed")


def build():
    os.chdir(ROOT)
    mac = sys.platform == "darwin" and platform.machine().lower() == "arm64"
    win = sys.platform == "win32" and platform.machine().lower() in {"amd64","x86_64"}
    if not (mac or win) or struct.calcsize("P") != 8:
        raise SystemExit("Use native Windows x64 or macOS arm64 Python.")
    WORK.mkdir(exist_ok=True)
    options = ["--onedir","--target-arch","arm64","--osx-bundle-identifier","app.codexusage.preview"] if mac else ["--onefile"]
    subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","--windowed","--noupx",
                    "--name","CodexUsage","--icon",icon(mac),"--specpath",WORK,
                    "--add-data",str(ROOT/"index.html")+os.pathsep+".",*options,ROOT/"__main__.py"],check=True)
    if win:
        exe = DIST/"CodexUsage.exe"
        with exe.open("rb") as fp:
            fp.seek(60)
            fp.seek(struct.unpack("<I",fp.read(4))[0])
            if fp.read(6) != b"PE\0\0\x64\x86":
                raise RuntimeError("Expected x86-64 PE")
        smoke(exe)
    else:
        app = DIST/"CodexUsage.app"
        exe = app/"Contents/MacOS/CodexUsage"
        if subprocess.check_output(["lipo","-archs",exe],text=True).strip() != "arm64":
            raise RuntimeError("Expected Apple silicon executable")
        if not (app/"Contents/Resources/index.html").is_file():
            raise RuntimeError("Missing dashboard")
        subprocess.run(["codesign","--verify","--deep","--strict",app],check=True)
        smoke(exe)
        subprocess.run(["ditto","-c","-k","--sequesterRsrc","--keepParent",app,
                        DIST/"CodexUsage-macOS-arm64.zip"],check=True)


if __name__ == "__main__":
    build()
