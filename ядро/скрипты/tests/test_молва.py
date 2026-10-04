"""Режим «Как о вас говорят»: запросы, адреса, оценка ответа, даты по Москве, статус."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import молва  # noqa: E402

ДВЕНАДЦАТЬ = ([{"тип": "прямой", "запрос": f"кто делает свадебную съёмку {н}"} for н in range(4)]
              + [{"тип": "сравнение", "запрос": f"студия или частный фотограф {н}"} for н in range(2)]
              + [{"тип": "лучший", "запрос": f"лучший свадебный фотограф {н}"} for н in range(2)]
              + [{"тип": "кто такой", "запрос": f"кто такая Анна Петрова {н}"} for н in range(4)])


class Запросы(unittest.TestCase):
    def test_хорошие_без_замечаний(self):
        self.assertEqual(молва.проверить_запросы(ДВЕНАДЦАТЬ), [])

    def test_мало(self):
        self.assertTrue(any("8" in п for п in молва.проверить_запросы(ДВЕНАДЦАТЬ[:5])))

    def test_нет_типа(self):
        без_лучших = [з for з in ДВЕНАДЦАТЬ if з["тип"] != "лучший"]
        self.assertTrue(any("лучший" in п for п in молва.проверить_запросы(без_лучших)))

    def test_чужой_тип_и_пустой_и_повтор(self):
        плохие = ДВЕНАДЦАТЬ[:-3] + [{"тип": "про цены", "запрос": "x"}, {"тип": "прямой", "запрос": " "},
                                     dict(ДВЕНАДЦАТЬ[0])]
        проблемы = " ".join(молва.проверить_запросы(плохие))
        self.assertIn("про цены", проблемы)
        self.assertIn("пуст", проблемы)
        self.assertIn("повтор", проблемы)

    def test_прочитать_нет_файла(self):
        with tempfile.TemporaryDirectory() as т:
            self.assertEqual(молва.прочитать_запросы(Path(т)), [])

    def test_прочитать_файл(self):
        with tempfile.TemporaryDirectory() as т:
            (Path(т) / "запросы.json").write_text(json.dumps(ДВЕНАДЦАТЬ, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(len(молва.прочитать_запросы(Path(т))), 12)


class Адреса(unittest.TestCase):
    def test_яндекс_москва(self):
        адрес = молва.адрес_запроса("yandex", "кто такая Анна Петрова?")
        self.assertTrue(адрес.startswith("https://ya.ru/search/?text="))
        self.assertIn("lr=213", адрес)
        self.assertNotIn(" ", адрес)

    def test_google_режим_ии(self):
        self.assertIn("udm=50", молва.адрес_запроса("google", "x"))

    def test_четыре_системы_без_gemini(self):
        self.assertEqual(set(молва.СИСТЕМЫ), {"chatgpt", "perplexity", "google", "yandex"})


class ОценкаОтвета(unittest.TestCase):
    def test_капча(self):
        self.assertEqual(молва.оценить_ответ("Подтвердите, что запросы отправляли вы, а не робот " * 50), "капча")

    def test_пусто(self):
        self.assertEqual(молва.оценить_ответ("Войдите\nНовое\nПроекты"), "пусто")

    def test_ок(self):
        self.assertEqual(молва.оценить_ответ("Анна Петрова — свадебный фотограф. " * 80), "ок")


class Даты(unittest.TestCase):
    def test_сегодня_по_москве_а_не_по_машине(self):
        # 23:30 UTC 3 ноября — в Москве уже 4 ноября
        self.assertEqual(молва.сегодня_мск(datetime(2026, 11, 3, 23, 30, tzinfo=timezone.utc)), "2026-11-04")

    def test_следующий_через_30_дней(self):
        self.assertEqual(молва.следующий_замер("2026-10-04"), "2026-11-03")


class Статус(unittest.TestCase):
    def test_не_спрашивали(self):
        self.assertIn("не включён", молва.статус({}, "2026-10-04"))

    def test_просрочен(self):
        с = молва.статус({"молва": {"режим": "включён", "следующий_замер": "2026-10-01"}}, "2026-10-04")
        self.assertIn("пора", с)

    def test_ждёт(self):
        с = молва.статус({"молва": {"режим": "включён", "следующий_замер": "2026-11-03"}}, "2026-10-04")
        self.assertIn("2026-11-03", с)


class СтатусРазбора(unittest.TestCase):
    def test_ждёт_разбора(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); (к / "2026-10-04").mkdir(); (к / "2026-10-04" / "итог.json").write_text("{}", encoding="utf-8")
            с = молва.статус({"молва": {"режим": "включён", "следующий_замер": "2026-11-03"}}, "2026-10-05", к, True)
            self.assertIn("ждёт разбора", с); self.assertIn("Расписание: стоит", с)

    def test_разобран(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); п = к / "2026-10-04"; п.mkdir()
            (п / "итог.json").write_text("{}", encoding="utf-8"); (п / "разбор.md").write_text("x", encoding="utf-8")
            self.assertNotIn("ждёт разбора", молва.статус({}, "2026-10-05", к))

    def test_не_поставлено(self):
        с = молва.статус({}, "2026-10-05", None, False)
        self.assertIn("не поставлено", с)


class СтатусЗамок(unittest.TestCase):
    def test_замер_идёт_вместо_пора(self):
        import молва_расписание as мр
        with tempfile.TemporaryDirectory() as т:
            к = Path(т)
            сейчас = datetime(2026, 11, 3, 13, 0, tzinfo=timezone.utc)
            мр.взять_замок(к, сейчас, pid_жив=lambda p: True)
            с = молва.статус({"молва": {"режим": "включён", "следующий_замер": "2026-11-03"}},
                             "2026-11-03", к, None, сейчас, lambda p: True)
            self.assertIn("Замер идёт прямо сейчас", с); self.assertNotIn("пора снимать", с)

    def test_повтор_дня_с_разбором_в_первой_папке(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т)
            for н in ("2026-10-04", "2026-10-04-2"):
                (к / н).mkdir(); (к / н / "итог.json").write_text("{}", encoding="utf-8")
            (к / "2026-10-04" / "разбор.md").write_text("x", encoding="utf-8")
            self.assertEqual(молва._ждёт_разбора(к), "")
            (к / "2026-10-04" / "разбор.md").unlink()
            self.assertEqual(молва._ждёт_разбора(к), "2026-10-04-2")


class ЕслиПора(unittest.TestCase):
    def setUp(self):
        self._т = tempfile.TemporaryDirectory()
        self.addCleanup(self._т.cleanup)
        self.профили = Path(self._т.name)
        (self.профили / "анна" / "молва").mkdir(parents=True)
        self.файл = self.профили / "анна" / "profile.json"
        self.файл.write_text('{"молва": {"режим": "", "следующий_замер": "2026-11-03"}}', encoding="utf-8")
        (self.профили / "анна" / "молва" / "запросы.json").write_text(
            json.dumps(ДВЕНАДЦАТЬ, ensure_ascii=False), encoding="utf-8")
        for имя in ("ПРОФИЛИ", "снять"):
            self.addCleanup(setattr, молва, имя, getattr(молва, имя))
        молва.ПРОФИЛИ = self.профили
        import молва_расписание as мр
        self.мр = мр
        self.addCleanup(setattr, мр, "уведомить", мр.уведомить)
        self.увед = []
        мр.уведомить = lambda текст, *а, **к: self.увед.append(текст)
        import кисть
        self.addCleanup(setattr, кисть, "найти_chrome", кисть.найти_chrome)
        кисть.найти_chrome = lambda *а, **к: "/нет/chrome"

    def запустить(self, *доп):
        вывод = []
        код = молва.main(["--профиль", "анна", "--замер", "--если-пора", *доп], печать=вывод.append)
        return код, " ".join(вывод)

    def test_не_пора_браузер_не_трогается(self):
        def нельзя(*а, **к):
            raise AssertionError("браузер не должен трогаться")
        молва.снять = нельзя
        код, текст = self.запустить()
        self.assertEqual(код, 0)
        self.assertIn("Не пора", текст); self.assertIn("не включён", текст)
        self.assertEqual(self.увед, [])

    def test_пора_снимает_уведомляет_и_отпускает_замок(self):
        self.файл.write_text('{"молва": {"режим": "включён", "следующий_замер": "2000-01-01"}}', encoding="utf-8")
        self.мр.ЧАС_ЗАПУСКА_МСК, старый = 0, self.мр.ЧАС_ЗАПУСКА_МСК
        self.addCleanup(setattr, self.мр, "ЧАС_ЗАПУСКА_МСК", старый)
        молва.снять = lambda *а, **к: []
        код, текст = self.запустить()
        self.assertEqual(код, 0, текст)
        self.assertEqual(len(self.увед), 1); self.assertIn("Замер снят", self.увед[0])
        self.assertFalse((self.профили / "анна" / "молва" / self.мр.ЗАМОК).exists())

    def test_замок_отпускается_даже_при_падении(self):
        self.файл.write_text('{"молва": {"режим": "включён", "следующий_замер": "2000-01-01"}}', encoding="utf-8")
        self.мр.ЧАС_ЗАПУСКА_МСК, старый = 0, self.мр.ЧАС_ЗАПУСКА_МСК
        self.addCleanup(setattr, self.мр, "ЧАС_ЗАПУСКА_МСК", старый)
        def упал(*а, **к):
            raise ValueError("x")
        молва.снять = упал
        код, _ = self.запустить()
        self.assertEqual(код, 2)
        self.assertFalse((self.профили / "анна" / "молва" / self.мр.ЗАМОК).exists())
        self.assertIn("не снялся", self.увед[0])

    def _по_расписанию(self):
        self.файл.write_text('{"молва": {"режим": "включён", "следующий_замер": "2000-01-01"}}', encoding="utf-8")
        self.мр.ЧАС_ЗАПУСКА_МСК, старый = 0, self.мр.ЧАС_ЗАПУСКА_МСК
        self.addCleanup(setattr, self.мр, "ЧАС_ЗАПУСКА_МСК", старый)
        self.метка = self.профили / "анна" / "молва" / self.мр.ПОПЫТКА

    def test_сбой_два_раза_подряд_браузер_один_раз(self):
        self._по_расписанию()
        вызовов = []
        def упал(*а, **к):
            вызовов.append(1)
            raise ValueError("x")
        молва.снять = упал
        код, _ = self.запустить()
        self.assertEqual(код, 2); self.assertTrue(self.метка.is_file())
        код, текст = self.запустить()
        self.assertEqual(код, 0); self.assertIn("Не пора", текст); self.assertIn("уже пробовали", текст)
        self.assertEqual(len(вызовов), 1); self.assertEqual(len(self.увед), 1)

    def test_ручной_замер_метку_игнорирует(self):
        self._по_расписанию()
        self.мр.записать_попытку(self.метка.parent, молва.сегодня_мск(), 2, "x")
        молва.снять = lambda *а, **к: []
        вывод = []
        код = молва.main(["--профиль", "анна", "--замер"], печать=вывод.append)
        self.assertEqual(код, 0)

    def test_без_запросов_код_1_одно_уведомление_и_метка(self):
        self._по_расписанию()
        (self.профили / "анна" / "молва" / "запросы.json").unlink()
        код, _ = self.запустить()
        self.assertEqual(код, 1)
        self.assertEqual(len(self.увед), 1); self.assertIn("не начался", self.увед[0])
        self.assertTrue(self.метка.is_file())
        self.запустить()
        self.assertEqual(len(self.увед), 1)

    def test_успех_убирает_метку(self):
        self._по_расписанию()
        self.мр.записать_попытку(self.метка.parent, "2000-01-01", 2, "x")
        молва.снять = lambda *а, **к: []
        код, _ = self.запустить()
        self.assertEqual(код, 0); self.assertFalse(self.метка.exists())

    def test_журнал_не_пора_строка_с_мск(self):
        молва.снять = lambda *а, **к: []
        self.запустить()
        журнал = (self.профили / "анна" / "молва" / "расписание.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(журнал), 1)
        self.assertRegex(журнал[0], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} МСК · не пора: режим не включён$")

    def test_журнал_пора_с_кодом_и_итогом(self):
        self._по_расписанию()
        молва.снять = lambda *а, **к: []
        self.запустить()
        журнал = (self.профили / "анна" / "молва" / "расписание.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(журнал), 1)
        self.assertRegex(журнал[0], r" МСК · пора → код 0 · Сравнение:")

    def test_неожиданное_падение_код_2_метка_одно_уведомление(self):
        self._по_расписанию()
        старый = молва._замер
        self.addCleanup(setattr, молва, "_замер", старый)
        def упал(*а, **к):
            raise KeyError("x")
        молва._замер = упал
        код, текст = self.запустить()
        self.assertEqual(код, 2)
        self.assertIn("KeyError", текст)
        self.assertTrue(self.метка.is_file()); self.assertEqual(len(self.увед), 1)
        self.assertFalse((self.профили / "анна" / "молва" / self.мр.ЗАМОК).exists())
        журнал = (self.профили / "анна" / "молва" / "расписание.log").read_text(encoding="utf-8")
        self.assertIn("пора → код 2", журнал)

    def test_ручной_замер_при_замке_не_стартует(self):
        молва.снять = lambda *а, **к: self.fail("браузер не должен трогаться")
        корень = self.профили / "анна" / "молва"
        self.мр.взять_замок(корень, datetime.now(timezone.utc), pid_жив=lambda p: True)
        код = молва.main(["--профиль", "анна", "--замер"], печать=(вывод := []).append)
        self.assertEqual(код, 0); self.assertIn("Замер уже идёт", " ".join(вывод))
        self.assertTrue((корень / self.мр.ЗАМОК).exists())     # чужой замок не тронут

    def test_ручной_замер_берёт_и_отпускает_замок(self):
        корень = self.профили / "анна" / "молва"
        видели = []
        молва.снять = lambda *а, **к: (видели.append((корень / self.мр.ЗАМОК).exists()), [])[1]
        код = молва.main(["--профиль", "анна", "--замер"], печать=lambda *_: None)
        self.assertEqual(код, 0); self.assertEqual(видели, [True])
        self.assertFalse((корень / self.мр.ЗАМОК).exists())

    def test_расписание_статус_не_падает(self):
        вывод = []
        код = молва.main(["--профиль", "анна", "--расписание", "статус"], печать=вывод.append)
        self.assertEqual(код, 0)
        self.assertIn("Расписание", " ".join(вывод))


class БезЗапросов(unittest.TestCase):
    def test_замер_без_запросов_код_1_и_подсказка(self):
        with tempfile.TemporaryDirectory() as т:
            профили = Path(т)
            (профили / "анна").mkdir()
            (профили / "анна" / "profile.json").write_text('{"автор": {"имя": "Анна Петрова"}}', encoding="utf-8")
            старые = молва.ПРОФИЛИ
            self.addCleanup(setattr, молва, "ПРОФИЛИ", старые)
            молва.ПРОФИЛИ = профили
            вывод = []
            код = молва.main(["--профиль", "анна", "--замер"], печать=вывод.append)
            self.assertEqual(код, 1)
            self.assertIn("запросы.json", " ".join(вывод))


class Замер(unittest.TestCase):
    """main(--замер) с подставным `снять`: ни браузер, ни Chrome не трогаются."""

    def setUp(self):
        self._т = tempfile.TemporaryDirectory()
        self.addCleanup(self._т.cleanup)
        self.профили = Path(self._т.name)
        (self.профили / "анна").mkdir()
        self.файл = self.профили / "анна" / "profile.json"
        self.файл.write_text('{"автор": {"имя": "Анна Петрова"}}', encoding="utf-8")
        (self.профили / "анна" / "молва").mkdir()
        (self.профили / "анна" / "молва" / "запросы.json").write_text(
            json.dumps(ДВЕНАДЦАТЬ, ensure_ascii=False), encoding="utf-8")
        for имя, значение in (("ПРОФИЛИ", self.профили), ("снять", None)):
            старое = getattr(молва, имя)
            self.addCleanup(setattr, молва, имя, старое)
        молва.ПРОФИЛИ = self.профили
        import кисть
        старый = кисть.найти_chrome
        self.addCleanup(setattr, кисть, "найти_chrome", старый)
        кисть.найти_chrome = lambda *а, **к: "/нет/такого/chrome"

    def запустить(self, *доп):
        вывод = []
        код = молва.main(["--профиль", "анна", "--замер", *доп], печать=вывод.append)
        return код, " ".join(вывод)

    def test_дата_следующего_замера_пишется_и_без_режима(self):
        молва.снять = lambda *а, **к: []
        код, _ = self.запустить()
        self.assertEqual(код, 0)
        данные = json.loads(self.файл.read_text(encoding="utf-8"))
        self.assertEqual(данные["молва"]["следующий_замер"], молва.следующий_замер(молва.сегодня_мск()))
        self.assertEqual(данные["молва"]["режим"], "")

    def test_режим_не_трогаем(self):
        молва.снять = lambda *а, **к: []
        self.файл.write_text('{"молва": {"режим": "выключен"}}', encoding="utf-8")
        self.запустить()
        данные = json.loads(self.файл.read_text(encoding="utf-8"))
        self.assertEqual(данные["молва"]["режим"], "выключен")
        self.assertTrue(данные["молва"]["следующий_замер"])

    def test_итог_пишется_после_каждого_ответа_и_с_номерами(self):
        папки = []

        def подставной(запросы, системы, папка, chrome, печать=print, номера=None, после_ответа=None):
            папки.append(папка)
            папка.mkdir(parents=True, exist_ok=True)
            после_ответа([])
            self.assertTrue((папка / "итог.json").is_file())   # файл есть ещё до конца замера
            return []
        молва.снять = подставной
        self.запустить("--только", "1,9")
        итог = json.loads((папки[0] / "итог.json").read_text(encoding="utf-8"))
        self.assertEqual(итог["номера"], [1, 9])

    def test_сломанный_profile_json_код_1_без_traceback(self):
        self.файл.write_text("{не json", encoding="utf-8")
        код, текст = self.запустить()
        self.assertEqual(код, 1)
        self.assertIn("повреждён", текст)

    def test_после_замера_пишется_сравнение(self):
        молва.снять = lambda *а, **к: []
        код, текст = self.запустить()
        self.assertEqual(код, 0)
        self.assertIn("Сравнение:", текст)

    def test_ошибка_сравнения_не_роняет_замер(self):
        молва.снять = lambda *а, **к: []
        старая = молва.молва_сравнение.записать_сравнение
        self.addCleanup(setattr, молва.молва_сравнение, "записать_сравнение", старая)
        def упало(*а, **к):
            raise ValueError("x")
        молва.молва_сравнение.записать_сравнение = упало
        код, текст = self.запустить()
        self.assertEqual(код, 0)
        self.assertIn("Сравнение не получилось: ValueError", текст)

    def test_сравнить_без_замеров_код_1(self):
        вывод = []
        код = молва.main(["--профиль", "анна", "--сравнить"], печать=вывод.append)
        self.assertEqual(код, 1)
        self.assertIn("Замеров ещё нет", " ".join(вывод))

    def test_сравнить_последний_замер(self):
        папка = self.профили / "анна" / "молва" / "2026-10-04"
        папка.mkdir()
        (папка / "итог.json").write_text("{}", encoding="utf-8")
        вывод = []
        код = молва.main(["--профиль", "анна", "--сравнить"], печать=вывод.append)
        self.assertEqual(код, 0)
        self.assertTrue((папка / "сравнение.md").is_file())

    def test_любая_беда_снятия_код_2_и_пустая_папка_убрана(self):
        def упал(запросы, системы, папка, chrome, печать=print, номера=None, после_ответа=None):
            папка.mkdir(parents=True, exist_ok=True)
            raise ValueError("что-то странное")
        молва.снять = упал
        код, текст = self.запустить()
        self.assertEqual(код, 2)
        self.assertIn("ValueError", текст)
        self.assertIn("--канал", текст)
        self.assertEqual(list((self.профили / "анна" / "молва").glob("20*")), [])
