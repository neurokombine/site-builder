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
