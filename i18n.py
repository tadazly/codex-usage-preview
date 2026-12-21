"""Interface strings. Only application labels are translated, never user content."""
import html
import json
import locale
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

EN = {
    "Token": "Tokens",
    "Codex 用量": "CodexUsage",
    "正在读取": "Loading…",
    "立即刷新": "Refresh",
    "设置": "Settings",
    "语言": "Language",
    "跟随系统": "System",
    "无法保存语言设置": "Could not save the language preference",
    "选择账号或服务商": "Select account or provider",
    "全部记录": "All records",
    "设置当前 Key 别名": "Edit the current key alias",
    "今天": "Today",
    "昨天": "Yesterday",
    "近7天": "Last 7 days",
    "本月": "This month",
    "开始时间": "Start time",
    "结束时间": "End time",
    "导出 Excel": "Export Excel",
    "预估费用": "Est. cost",
    "总 Token": "Total tokens",
    "请求次数": "Requests",
    "缓存命中率": "Cache hit rate",
    "用量趋势": "Usage over time",
    "费用": "Cost",
    "用量趋势图": "Usage chart",
    "用量明细": "Usage details",
    "按会话": "Sessions",
    "按日期": "Dates",
    "按模型": "Models",
    "历史归属": "Assign usage",
    "首次扫描可能需要一些时间…": "The first scan may take a moment…",
    "统计设置": "Settings",
    "当前 Key 的本地别名": "Local alias for the current key",
    "当前登录起点": "Current login start",
    "只填别名，不要粘贴密钥。调整时间会重新划分相邻两个登录时段的归属。": "Enter an alias only. Never paste a key. Changing the start time adjusts the previous login period too.",
    "1 美元折合人民币": "CNY per US dollar",
    "缓存写入时长": "Cache duration",
    "30 分钟（默认）": "30 minutes (default)",
    "12 小时": "12 hours",
    "使用本机时区及 Standard 参考价。平台账单可能包含其他费用、折扣和税费。": "Uses local time and Standard rates. Actual charges may include other fees, discounts and taxes.",
    "取消": "Cancel",
    "保存": "Save",
    "会话范围": "Sessions to include",
    "归属账号": "Assign to",
    "本地账号别名": "Local account alias",
    "只填别名，请勿输入密钥": "Alias only. Never enter a key.",
    "仅修改本机用量统计，不更改 Codex 登录。新增请求不受影响。调整日期或账号筛选后，可重新打开此窗口。": "Only the local records shown here will change. Your Codex login and future requests are unaffected. To change the range, close this dialog and adjust the filters.",
    "关闭": "Close",
    "确认归属": "Assign",
    "修改记录": "History",
    "缓存读取": "Cache read",
    "缓存写入": "Cache write",
    "输出": "Output",
    "普通输入": "Other input",
    "请选择有效区间，结束时间不能早于开始时间": "Choose a valid interval. The end must not precede the start.",
    "查询失败": "Query failed",
    "自动刷新 · ": "Updated · ",
    "（当前）": " (current)",
    "API 折算": "API equivalent",
    "（部分）": " (partial)",
    "未计价": "Unpriced",
    "未计入费用的模型 ": "No rate for ",
    "、": ", ",
    "读取失败 ": "Unreadable files: ",
    " 个文件，索引跳过 ": ". Invalid records skipped: ",
    " 条异常记录": "",
    "未归属": "Unassigned",
    "部分请求无法确认账号，可在「历史归属」中指定。已知模型仍按参考价折算。": "Some requests have no account. Use Assign usage to group them. Known models still have cost estimates.",
    "。": ". ",
    "ⓘ  每 10 秒刷新，区间包含首尾秒。": "Refreshes every 10 seconds. Both endpoints are included. ",
    "本机当前登录时段始于 ": "Current login period starts ",
    "按 OpenAI Standard 和 ": "Estimates use OpenAI Standard rates and ",
    "30 分钟": "30 minutes",
    "缓存写入折算，订阅和第三方实际扣费可能不同。": " of cache retention. Subscription and provider charges may differ.",
    "本地服务连接中断，请重新打开 Codex 用量。": "Local connection lost. Reopen CodexUsage.",
    "刷新失败": "Refresh failed",
    "。下方保留上次结果。": " The previous results are still shown.",
    "未知": "Unknown",
    "未知模型": "Unknown model",
    "收起": "Collapse",
    "展开": "Expand",
    "收起并合计所有子会话": "Collapse and include all child sessions",
    "展开查看每个会话的独立用量": "Expand to see individual usage",
    "仅自身": "Own usage",
    "含 ": "Incl. ",
    " 个子会话": " nested",
    " 个": " ",
    "子会话": "Child",
    "会话": "Session",
    "模型": "Model",
    "账号": "Account",
    "此区间无自身用量": "No direct usage in this period",
    "多种推理": "Mixed effort",
    "推理等级：": "Reasoning effort: ",
    "速度档位：": "Speed: ",
    "服务商：": "Provider: ",
    "归属依据：": "Attribution: ",
    "日期": "Date",
    "请求": "Requests",
    "缓存读取 ÷ 全部输入，按当前行的 Token 计算": "Cached input divided by total input tokens for this row",
    "所选时段没有用量记录": "No usage in this period",
    " 条": " rows",
    "当前筛选的所有会话": "All filtered sessions",
    " 次": " requests",
    "请选择归属账号": "Select an account",
    "＋ 新建本地别名": "+ New local alias",
    " 至 ": " to ",
    " 次请求": " requests",
    " · 仅该会话自身": " · This session only",
    "确认归属 ": "Assign ",
    "修改记录（": "History (",
    "）": ")",
    "撤销": "Undo",
    "主会话": "Main",
    "工作会话": "Worker",
    "手动指定": "Manual",
    "服务商": "Provider",
    "登录时段": "Login period",
    "请填写 1–40 字的本地别名，不要输入密钥": "Use a local alias of 1–40 characters. Never paste a key.",
    "汇率超出范围": "Exchange rate out of range",
    "当前未检测到可命名的 API Key": "No API key is available to name",
    "这个别名已被其他 Key 使用": "This alias is already in use",
    "起点必须晚于上次切换且不晚于现在": "Choose a time after the previous switch and no later than now",
    "归属已经变化，请刷新后重试": "Assignment changed. Refresh and try again.",
    "找不到这次修改": "This change no longer exists",
    "所选范围没有用量记录": "No usage in the selected range",
    "别名已存在，请直接选择该账号": "This alias exists. Choose the existing account.",
    "请选择一个本机账号或新建别名": "Select a local account or create an alias",
    "日期格式为 YYYY-MM-DD，可附加 HH:MM:SS": "Use YYYY-MM-DD with optional HH:MM:SS",
    "时间顺序有误或跨度超过十年": "Invalid range or span over ten years",
    "找不到该 Key 别名": "Key alias not found",
    "登录已变化，请刷新后再设置": "Login changed. Refresh before editing.",
    "快照已过期，请刷新后重试": "Snapshot expired. Refresh and try again.",
    "未知缓存时长": "Unknown cache duration",
    "请检查日期和设置": "Check dates and settings",
    "请检查本机 Codex 登录及目录权限": "Check local Codex login and directory permissions",
    "未找到本机 Codex 目录，请先启动 Codex 并登录。": "Codex directory not found. Launch Codex and sign in first.",
    "无法打开默认浏览器": "Could not open the default browser",
    "请选择新的 .xlsx 文件名": "Choose a new .xlsx filename",
    "参考美元": "Est. USD",
    "参考人民币": "Est. CNY",
    "未计价请求": "Unpriced requests",
    "本地估算": "Local estimate",
    "筛选": "Filter",
    "本机时间区间": "Local time range",
    "（含首尾秒）": " (inclusive)",
    "生成时间": "Generated at",
    "美元兑人民币": "CNY per USD",
    "说明": "Notes",
    "按已知模型的 OpenAI Standard 参考价折算，第三方及订阅实际扣费可能不同。": "Uses reference rates for known models. Provider and subscription costs may differ.",
    "索引警告": "Index warnings",
    "账号或服务商": "Account or provider",
    "会话类型": "Session type",
    "会话标题": "Session title",
    "会话 ID": "Session ID",
    "父会话标题": "Parent title",
    "父会话 ID": "Parent ID",
    "推理等级": "Reasoning effort",
    "速度档位": "Speed",
    "归属依据": "Attribution",
    "概览": "Overview",
}


def system_language():
    """Read the OS display language even when launched outside a terminal."""
    try:
        if sys.platform == "win32":
            import ctypes
            lang = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "zh" if lang & 0x3ff == 4 else "en"
        if sys.platform == "darwin":
            data = subprocess.check_output(["/usr/bin/defaults", "read", "-g", "AppleLanguages"],
                                           stderr=subprocess.DEVNULL, timeout=3)
            languages = re.findall(r"[a-zA-Z]+", data.decode())
            if languages:
                return "zh" if languages[0].lower().startswith("zh") else "en"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return "zh" if (locale.getlocale()[0] or "").lower().startswith(("zh", "chinese")) else "en"


def preference_file():
    base = Path(os.environ.get("LOCALAPPDATA") or
                (Path.home() / ("Library/Application Support" if sys.platform == "darwin" else ".config")))
    return base / "CodexUsage" / "language.txt"


def preference():
    try:
        value = preference_file().read_text("utf-8").strip()
        if value in ("en", "zh"):
            return value
    except (ValueError, OSError):
        pass
    return "auto"


def save_preference(value):
    if value not in ("en", "zh", "auto"):
        raise ValueError("无法保存语言设置")
    path = preference_file()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(value.encode("ascii"))
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def language():
    pref = preference()
    return system_language() if pref == "auto" else pref


def translate(text, lang):
    return EN.get(text, text) if lang == "en" else text


def render(template, lang, pref):
    # Only static interface strings from the package enter HTML or script source.
    def substitute(match, script=False):
        key = match[1]
        value = EN[key] if lang == "en" else key
        if script:
            return json.dumps(value, ensure_ascii=False)[1:-1].replace("'", r"\u0027").replace("<", r"\u003c")
        return html.escape(value)
    markup, script = template.split("<script>", 1)
    token = re.compile(r"\{\{([^{}]+)\}\}")
    page = token.sub(substitute, markup) + "<script>" + token.sub(lambda m: substitute(m, True), script)
    return page.replace("__LANG__", "zh-CN" if lang == "zh" else "en").replace("__PREF__", pref).encode()


def localized_report(data, lang):
    """Translate generated labels without touching user-defined names or the stored snapshot."""
    if lang != "en":
        return data
    def label(text):
        if text.startswith("服务商 · "):
            return "Provider · " + text[6:].replace("自定义 ", "Custom ", 1)
        return EN.get(text, text) if text in ("全部记录", "未归属") else text

    def fields(row):
        provider = row["provider"]
        if provider.startswith("自定义 "):
            provider = "Custom " + provider[4:]
        return dict(row, role=translate(row["role"], lang), origin=translate(row["origin"], lang),
                    provider=translate(provider, lang), key=label(row["key"]), model=translate(row["model"], lang))

    edits = []
    for edit in data["edits"]:
        source = edit["source"]
        for old in ("全部记录", "未归属", "服务商"):
            if source == old or source.startswith(old+" · "):
                source = EN[old] + source[len(old):]
                break
        edits.append(dict(edit, source=source))
    return dict(data, names={k:label(v) for k,v in data["names"].items()},
                threads={k:dict(t, role=translate(t["role"],lang)) for k,t in data["threads"].items()},
                missing=[translate(m, lang) for m in data["missing"]],
                rows=[fields(r) for r in data["rows"]], edits=edits)
