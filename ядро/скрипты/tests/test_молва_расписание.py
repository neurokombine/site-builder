"""Замер по расписанию: «пора ли», замок, уведомление, установка задачи (команды подставные)."""
import json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import молва_расписание as мр  # noqa: E402

МСК = timezone(timedelta(hours=3))
ВКЛ = {"молва": {"режим": "включён", "следующий_замер": "2026-11-03"}}


class Пора(unittest.TestCase):
    def setUp(self):
        self.т = tempfile.TemporaryDirectory(); self.корень = Path(self.т.name)
    def tearDown(self):
        self.т.cleanup()

    def test_пора(self):
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 3, 13, 0, tzinfo=МСК), self.корень)
        self.assertTrue(ок, почему)

    def test_режим_не_включён(self):
        ок, почему = мр.пора_ли({"молва": {"режим": "", "следующий_замер": "2026-11-03"}},
                                datetime(2026, 11, 3, 13, 0, tzinfo=МСК), self.корень)
        self.assertFalse(ок); self.assertIn("не включён", почему)

    def test_рано_по_дате(self):
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 2, 20, 0, tzinfo=МСК), self.корень)
        self.assertFalse(ок); self.assertIn("2026-11-03", почему)

    def test_машина_в_другом_поясе_ждём_полудня_мск(self):
        # 23:30 UTC 2 ноября = 02:30 МСК 3 ноября: дата наступила, час ещё нет
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 2, 23, 30, tzinfo=timezone.utc), self.корень)
        self.assertFalse(ок); self.assertIn("12:00", почему)

    def test_сегодня_уже_снимали(self):
        (self.корень / "2026-11-03").mkdir()
        (self.корень / "2026-11-03" / "итог.json").write_text("{}", encoding="utf-8")
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 3, 13, 0, tzinfo=МСК), self.корень)
        self.assertFalse(ок); self.assertIn("уже", почему)

    def test_идёт_замер(self):
        сейчас = datetime(2026, 11, 3, 13, 0, tzinfo=МСК)
        self.assertTrue(мр.взять_замок(self.корень, сейчас, pid_жив=lambda pid: True))
        ок, почему = мр.пора_ли(ВКЛ, сейчас, self.корень, pid_жив=lambda pid: True)
        self.assertFalse(ок); self.assertIn("идёт", почему)


class Попытка(unittest.TestCase):
    def setUp(self):
        self.т = tempfile.TemporaryDirectory(); self.корень = Path(self.т.name)
        self.addCleanup(self.т.cleanup)

    def test_метка_сегодня_не_пора(self):
        мр.записать_попытку(self.корень, "2026-11-03", 2, "Chrome не нашёлся")
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 3, 13, 0, tzinfo=МСК), self.корень)
        self.assertFalse(ок); self.assertIn("уже пробовали", почему); self.assertIn("Chrome", почему)

    def test_метка_вчера_пора(self):
        мр.записать_попытку(self.корень, "2026-11-02", 2, "x")
        ок, почему = мр.пора_ли(ВКЛ, datetime(2026, 11, 3, 13, 0, tzinfo=МСК), self.корень)
        self.assertTrue(ок, почему)


class Замок(unittest.TestCase):
    def test_второй_не_берёт_пока_жив(self):
        with tempfile.TemporaryDirectory() as т:
            к, сейчас = Path(т), datetime(2026, 11, 3, 13, 0, tzinfo=МСК)
            self.assertTrue(мр.взять_замок(к, сейчас, pid_жив=lambda p: True))
            self.assertFalse(мр.взять_замок(к, сейчас, pid_жив=lambda p: True))

    def test_мёртвый_pid_не_держит(self):
        with tempfile.TemporaryDirectory() as т:
            к, сейчас = Path(т), datetime(2026, 11, 3, 13, 0, tzinfo=МСК)
            мр.взять_замок(к, сейчас, pid_жив=lambda p: True)
            self.assertTrue(мр.взять_замок(к, сейчас, pid_жив=lambda p: False))

    def test_старый_не_держит(self):
        with tempfile.TemporaryDirectory() as т:
            к, сейчас = Path(т), datetime(2026, 11, 3, 13, 0, tzinfo=МСК)
            мр.взять_замок(к, сейчас, pid_жив=lambda p: True)
            self.assertTrue(мр.взять_замок(к, сейчас + timedelta(hours=4), pid_жив=lambda p: True))

    def test_отпустить(self):
        with tempfile.TemporaryDirectory() as т:
            к, сейчас = Path(т), datetime(2026, 11, 3, 13, 0, tzinfo=МСК)
            мр.взять_замок(к, сейчас, pid_жив=lambda p: True); мр.отпустить_замок(к)
            self.assertFalse((к / мр.ЗАМОК).exists())

    def test_битый_замок_не_держит(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); (к / мр.ЗАМОК).write_text("{не json", encoding="utf-8")
            self.assertTrue(мр.взять_замок(к, datetime(2026, 11, 3, 13, 0, tzinfo=МСК)))


class Установка(unittest.TestCase):
    def test_метка_латиницей_и_стабильна(self):
        м = мр.метка("анна")
        self.assertRegex(м, r"^ru\.sborshchik-saitov\.molva\.[0-9a-f]{8}$")
        self.assertEqual(м, мр.метка("анна"))

    def test_plist(self):
        текст = мр.plist("ru.x", "/p/python", "/p/молва.py", "анна", "/p", "/p/log & co")
        for кусок in ("<string>--если-пора</string>", "<integer>3600</integer>",
                      "<string>анна</string>", "&amp; co", "<key>RunAtLoad</key>"):
            self.assertIn(кусок, текст)

    def test_schtasks(self):
        к = мр.команда_schtasks("ru.x", r"C:\p\python.exe", r"C:\p\молва.py", "анна")
        self.assertEqual(к[:5], ["schtasks", "/Create", "/SC", "HOURLY", "/TN"])
        self.assertIn("--если-пора", к[7])

    def test_не_ставим_без_режима(self):
        вызовы = []
        код, текст = мр.включить("анна", {"молва": {"режим": ""}}, Path("/tmp"), платформа="darwin",
                                 запуск=lambda *a, **к: вызовы.append(a), дом=Path(tempfile.mkdtemp()))
        self.assertEqual(код, 1); self.assertIn("включите режим", текст); self.assertEqual(вызовы, [])

    def test_mac_ставит_и_снимает(self):
        вызовы = []
        class Ответ: returncode = 0; stdout = ""; stderr = ""
        дом = Path(tempfile.mkdtemp())
        код, _ = мр.включить("анна", ВКЛ, дом / "молва", платформа="darwin",
                             запуск=lambda к, **_: (вызовы.append(к), Ответ())[1], дом=дом)
        self.assertEqual(код, 0)
        self.assertTrue(мр.стоит_ли("анна", платформа="darwin", запуск=None, дом=дом))
        self.assertTrue(any(к[:2] == ["launchctl", "bootstrap"] for к in вызовы))
        мр.выключить("анна", платформа="darwin", запуск=lambda к, **_: Ответ(), дом=дом)
        self.assertFalse(мр.стоит_ли("анна", платформа="darwin", запуск=None, дом=дом))

    def test_linux_честно(self):
        код, текст = мр.включить("анна", ВКЛ, Path("/tmp/м"), платформа="linux", запуск=None, дом=Path("/tmp"))
        self.assertEqual(код, 1); self.assertIn("crontab", текст)


class Уведомление(unittest.TestCase):
    def test_mac(self):
        вызовы = []
        мр.уведомить('Замер "снят"', платформа="darwin", запуск=lambda к, **_: вызовы.append(к))
        self.assertEqual(вызовы[0][0], "osascript")
        self.assertIn('\\"снят\\"', вызовы[0][2])

    def test_не_mac_молчит(self):
        вызовы = []
        мр.уведомить("x", платформа="win32", запуск=lambda к, **_: вызовы.append(к))
        self.assertEqual(вызовы, [])


if __name__ == "__main__":
    unittest.main()
