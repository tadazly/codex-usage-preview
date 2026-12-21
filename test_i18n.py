from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from excel import workbook
import i18n
import usage


class Languages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        env = patch.dict(os.environ, LOCALAPPDATA=folder.name, APPDATA=folder.name)
        env.start()
        self.addCleanup(env.stop)

    def test_preferences(self):
        with patch.object(i18n, "system_language", return_value="zh"):
            self.assertEqual(i18n.language(), "zh")
            i18n.save_preference("en")
            self.assertEqual(i18n.language(), "en")
        with patch.object(i18n, "system_language", return_value="en"):
            i18n.save_preference("zh")
            self.assertEqual(i18n.language(), "zh")
            i18n.save_preference("auto")
            self.assertEqual(i18n.language(), "en")
            with self.assertRaises(ValueError):
                i18n.save_preference("invalid")
            i18n.preference_file().write_text("invalid", encoding="utf8")
            self.assertEqual(i18n.language(), "en")

    def test_system_display_language(self):
        with patch.object(i18n.sys, "platform", "darwin"), patch.object(i18n.subprocess,"check_output") as defaults:
            defaults.return_value = b'(\n    "zh-Hans-CN",\n    "en-US"\n)'
            self.assertEqual(i18n.system_language(),"zh")
            defaults.return_value = b'(\n    "fr-FR",\n    "zh-Hans-CN"\n)'
            self.assertEqual(i18n.system_language(),"en")
        with patch.object(i18n.sys,"platform","win32"), patch("ctypes.windll",create=True) as win:
            for code,lang in [(0x0804,"zh"),(0x0404,"zh"),(0x0409,"en"),(0x0411,"en")]:
                win.kernel32.GetUserDefaultUILanguage.return_value = code
                self.assertEqual(i18n.system_language(),lang)

    def test_dashboard_and_export(self):
        template = Path(__file__).with_name("index.html").read_text("utf8")
        data = usage.query(self.home,key="all")
        for lang,header,tab in [("en","Assign usage","Overview"),("zh","历史归属","概览")]:
            html = i18n.render(template,lang,"auto").decode()
            self.assertNotIn("{{",html)
            self.assertIn(header,html)
            with ZipFile(BytesIO(workbook(data,lang))) as book:
                self.assertIn(tab,book.read("xl/workbook.xml").decode())
                self.assertNotIn("{overview}",book.read("xl/workbook.xml").decode())
                if lang=="en":
                    for sheet in ("sheet1","sheet2"):
                        self.assertNotRegex(book.read("xl/worksheets/"+sheet+".xml").decode(),r"[\u4e00-\u9fff]")
        self.assertEqual(data["names"]["all"],"全部记录")

    def test_language_does_not_rewrite_content(self):
        report = usage.query(self.home,key="all")
        report["threads"] = {"test":{"title":"示例项目","role":"工作会话"}}
        report["names"]["provider:demo"] = "服务商 · Example"
        report["names"]["local:demo"] = "中文别名"
        english = i18n.localized_report(report, "en")
        self.assertEqual(english["threads"]["test"],{"title":"示例项目","role":"Worker"})
        self.assertEqual(english["names"]["provider:demo"],"Provider · Example")
        self.assertEqual(english["names"]["local:demo"],"中文别名")
        self.assertEqual(report["threads"]["test"]["role"],"工作会话")
