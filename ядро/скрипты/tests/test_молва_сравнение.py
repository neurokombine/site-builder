import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import молва_сравнение as мс  # noqa: E402

ДАННЫЕ = {"автор": {"имя": "Анна Петрова"},
          "сущность": {"написания": ["Anna Petrova"],
                       "организация": {"название": "Студия «Пример»", "написания": ["Primer"]}}}


def ответ(папка: Path, н: int, система: str, запрос: str, тело: str) -> None:
    папка.mkdir(parents=True, exist_ok=True)
    (папка / f"{н:02d}-{система}.txt").write_text(
        f"# кто такой · {система}\n# {запрос}\n# https://x\n\n{тело}", encoding="utf-8")


class Имена(unittest.TestCase):
    def test_все_имена_и_фамилия(self):
        имена = мс.имена_для_поиска(ДАННЫЕ)
        for и in ("анна петрова", "петрова", "anna petrova", "студия «пример»", "primer"):
            self.assertIn(и, имена)

    def test_короткие_не_ищем(self):
        self.assertNotIn("ип", мс.имена_для_поиска({"автор": {"имя": "ИП"}}))

    def test_пустой_профиль(self):
        self.assertEqual(мс.имена_для_поиска({}), [])


class Упоминание(unittest.TestCase):
    def test_имя_только_в_запросе_не_считается(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-10-04"
            ответ(п, 9, "google", "Кто такая Анна Петрова?",
                  "Вы сказали:\nКто такая Анна Петрова?\nНе нашёл такого человека.")
            self.assertEqual(мс.карта_замера(п, мс.имена_для_поиска(ДАННЫЕ))["09 google"], "—")

    def test_ё_и_неразрывный_пробел(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-10-04"
            ответ(п, 1, "yandex", "лучший фотограф", "Советуют: Анна ПЕТРОВА — фотограф.")
            self.assertEqual(мс.карта_замера(п, мс.имена_для_поиска(ДАННЫЕ))["01 yandex"], "✔")

    def test_ё_в_имени(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-10-04"
            ответ(п, 1, "yandex", "x", "Мастер Пётр Сёмин из Казани.")
            имена = мс.имена_для_поиска({"автор": {"имя": "Петр Семин"}})
            self.assertEqual(мс.карта_замера(п, имена)["01 yandex"], "✔")

    def test_не_снято_из_итога(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-10-04"
            ответ(п, 1, "yandex", "x", "ничего")
            (п / "итог.json").write_text(json.dumps({"не_снято": [{"н": 2, "система": "perplexity", "почему": "пусто"}]}),
                                         encoding="utf-8")
            карта = мс.карта_замера(п, ["петрова"])
            self.assertEqual(карта["02 perplexity"], "нет ответа")


class Сравнение(unittest.TestCase):
    def test_появились_пропали_держатся(self):
        было = {"01 google": "—", "02 google": "✔", "03 google": "✔", "04 google": "нет ответа"}
        стало = {"01 google": "✔", "02 google": "—", "03 google": "✔", "04 google": "✔"}
        итог = мс.сравнить(было, стало)
        self.assertEqual(итог["появились"], ["01 google"])
        self.assertEqual(итог["пропали"], ["02 google"])
        self.assertEqual(итог["держатся"], ["03 google"])
        self.assertEqual(итог["без_пары"], ["04 google"])

    def test_прошлый_замер(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т)
            for имя in ("2026-09-04", "2026-10-04", "2026-10-04-2"):
                (к / имя).mkdir()
                (к / имя / "итог.json").write_text("{}", encoding="utf-8")
            (к / "2026-09-20").mkdir()          # без итога — не замер
            self.assertEqual(мс.прошлый_замер(к, к / "2026-10-04-2"), к / "2026-09-04")   # повтор дня — тот же замер
            self.assertEqual(мс.прошлый_замер(к, к / "2026-10-04"), к / "2026-09-04")
            self.assertIsNone(мс.прошлый_замер(к, к / "2026-09-04"))

    def test_первый_замер_не_с_чем(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); п = к / "2026-10-04"
            ответ(п, 1, "yandex", "x", "Анна Петрова — фотограф")
            (п / "итог.json").write_text("{}", encoding="utf-8")
            путь, строка = мс.записать_сравнение(к, п, ДАННЫЕ)
            self.assertTrue(путь.is_file())
            self.assertIn("не с чем", путь.read_text(encoding="utf-8"))

    def test_два_замера_строка_и_отчёт(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); а = к / "2026-09-04"; б = к / "2026-10-04"
            ответ(а, 1, "yandex", "x", "ничего")
            ответ(б, 1, "yandex", "x", "Анна Петрова")
            for п in (а, б):
                (п / "итог.json").write_text("{}", encoding="utf-8")
            путь, строка = мс.записать_сравнение(к, б, ДАННЫЕ)
            self.assertIn("было 0 из 1", строка)
            self.assertIn("стало 1 из 1", строка)
            текст = путь.read_text(encoding="utf-8")
            self.assertIn("2026-09-04 → 2026-10-04", текст)
            self.assertIn("01 yandex", текст)
            self.assertIn("Реестра правок пока нет", текст)


class Правки(unittest.TestCase):
    ТАБЛИЦА = ("# Реестр правок\n\n| Утверждение | Статус | Ключ | Исправляющий факт | Где опубликовали | Проверка |\n"
               "|---|---|---|---|---|---|\n"
               "| Офис в Москва-Сити | выдумка | Москва-Сити | Работает в Казани | сайт, «О себе» | ждёт проверки |\n"
               "| Снимает с 2019 | верно | 2019 | — | — | — |\n")

    def test_чтение(self):
        with tempfile.TemporaryDirectory() as т:
            ф = Path(т) / "правки.md"; ф.write_text(self.ТАБЛИЦА, encoding="utf-8")
            правки = мс.прочитать_правки(ф)
            self.assertEqual(len(правки), 2)
            self.assertEqual(правки[0]["ключ"], "Москва-Сити")
            self.assertEqual(правки[0]["статус"], "выдумка")

    def test_нет_файла(self):
        self.assertEqual(мс.прочитать_правки(Path("/нет/такого/правки.md")), [])

    def test_всё_ещё_встречается(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-11-03"
            ответ(п, 9, "google", "кто такая", "У неё офис в Москва-Сити.")
            ответ(п, 9, "yandex", "кто такая", "Фотограф из Казани.")
            ф = Path(т) / "правки.md"; ф.write_text(self.ТАБЛИЦА, encoding="utf-8")
            итог = мс.проверить_правки(мс.прочитать_правки(ф), п)
            self.assertEqual(len(итог), 1)                     # «верно» не проверяем
            self.assertEqual([х["ответ"] for х in итог[0]["всё_ещё"]], ["09 google"])

    def test_в_отчёте_правки(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); п = к / "2026-11-03"
            ответ(п, 9, "google", "кто такая", "У неё офис в Москва-Сити.")
            (п / "итог.json").write_text("{}", encoding="utf-8")
            (к / "правки.md").write_text(self.ТАБЛИЦА, encoding="utf-8")
            путь, _ = мс.записать_сравнение(к, п, ДАННЫЕ)
            self.assertIn("Москва-Сити (выдумка): всё ещё —", путь.read_text(encoding="utf-8"))
            self.assertIn("09 google — «", путь.read_text(encoding="utf-8"))

    def test_фрагмент_и_ответ_без_имени(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); п = к / "2026-11-03"
            ответ(п, 9, "google", "x", "Про других: " + "очень длинный текст " * 8 + "офис в Москва-Сити у компании Ромашка.")
            ответ(п, 9, "yandex", "x", "Анна Петрова: офис в Москва-Сити, говорят.")
            (п / "итог.json").write_text("{}", encoding="utf-8")
            (к / "правки.md").write_text(self.ТАБЛИЦА, encoding="utf-8")
            текст = мс.записать_сравнение(к, п, ДАННЫЕ)[0].read_text(encoding="utf-8")
            строка_g = [с for с in текст.splitlines() if "09 google" in с][0]
            строка_y = [с for с in текст.splitlines() if "09 yandex" in с][0]
            self.assertIn("москва-сити", строка_g); self.assertIn("…", строка_g)
            self.assertLess(len(строка_g), 220)
            self.assertIn("(в ответе нет вашего имени — возможно, про других)", строка_g)
            self.assertNotIn("нет вашего имени", строка_y)

    def test_короткий_ключ_игнорируется(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); п = к / "2026-11-03"
            ответ(п, 1, "google", "x", "Был 2019 год, офис, ИП и всё такое.")
            (п / "итог.json").write_text("{}", encoding="utf-8")
            (к / "правки.md").write_text(
                "| Утверждение | Статус | Ключ |\n|---|---|---|\n| Лишнее | выдумка | ИП |\n", encoding="utf-8")
            итог = мс.проверить_правки(мс.прочитать_правки(к / "правки.md"), п)
            self.assertEqual(итог[0]["всё_ещё"], [])
            текст = мс.записать_сравнение(к, п, ДАННЫЕ)[0].read_text(encoding="utf-8")
            self.assertIn("ключ слишком короткий — уточните", текст)

    def test_статус_с_заглавной(self):
        with tempfile.TemporaryDirectory() as т:
            п = Path(т) / "2026-11-03"
            ответ(п, 9, "google", "x", "Офис в Москва-Сити.")
            правки = [{"утверждение": "а", "статус": "Выдумка", "ключ": "Москва-Сити"}]
            self.assertEqual(len(мс.проверить_правки(правки, п)[0]["всё_ещё"]), 1)


class ДеньОдинЗамер(unittest.TestCase):
    def _итог(self, п, не_снято=()):
        (п / "итог.json").write_text(json.dumps({"не_снято": list(не_снято)}), encoding="utf-8")

    def test_повтор_того_же_дня_дополняет_и_сравнивается_с_прошлой_датой(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т)
            а, б, в = к / "2026-09-04", к / "2026-10-04", к / "2026-10-04-2"
            for н in (1, 2, 3):
                ответ(а, н, "yandex", "x", "ничего")
            self._итог(а)
            ответ(б, 1, "yandex", "x", "Анна Петрова")           # 2 и 3 не снялись
            self._итог(б, [{"н": 2, "система": "yandex", "почему": "пусто"},
                           {"н": 3, "система": "yandex", "почему": "пусто"}])
            ответ(в, 2, "yandex", "x", "Анна Петрова тут")
            ответ(в, 3, "yandex", "x", "ничего")
            self._итог(в)
            путь, строка = мс.записать_сравнение(к, в, ДАННЫЕ)
            self.assertEqual(путь, в / "сравнение.md")
            self.assertIn("было 0 из 3", строка); self.assertIn("стало 2 из 3", строка)
            self.assertIn("2026-09-04 → 2026-10-04", путь.read_text(encoding="utf-8"))
            # и если указали первую папку дня — тот же замер, файл в новейшей
            путь2, _ = мс.записать_сравнение(к, б, ДАННЫЕ)
            self.assertEqual(путь2, в / "сравнение.md")

    def test_поздняя_папка_не_затирает_ответ_значком_нет_ответа(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т); а, б = к / "2026-10-04", к / "2026-10-04-2"
            ответ(а, 1, "yandex", "x", "Анна Петрова"); self._итог(а)
            б.mkdir(); self._итог(б, [{"н": 1, "система": "yandex", "почему": "пусто"}])
            self.assertEqual(мс.карта_дня([а, б], ["петрова"])["01 yandex"], "✔")

    def test_десятый_повтор_после_второго(self):
        with tempfile.TemporaryDirectory() as т:
            к = Path(т)
            for имя in ("2026-10-04", "2026-10-04-2", "2026-10-04-10"):
                (к / имя).mkdir(); self._итог(к / имя)
            self.assertEqual([п.name for п in мс.замеры(к)], ["2026-10-04", "2026-10-04-2", "2026-10-04-10"])
            self.assertEqual([п.name for п in мс.папки_даты(к, "2026-10-04")][-1], "2026-10-04-10")


if __name__ == "__main__":
    unittest.main()
