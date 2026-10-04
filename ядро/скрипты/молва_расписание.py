"""Замер «Как о вас говорят» по расписанию: ежечасная проверка «пора ли», замок, уведомление.

Зачем. Замер идёт 45–60 минут и нужен раз в месяц. Помнить о нём человеку незачем: система
ставит себе задачу «каждый час проверить, не пора ли». Пора — когда режим включён, дата
`молва.следующий_замер` наступила (по Москве), в Москве уже 12:00 или позже, замер не идёт
и сегодня не снимали. Остальные запуски — молча «не пора» за долю секунды, браузер не трогается.

Что ставит. macOS — launchd (`~/Library/LaunchAgents/<метка>.plist`), Windows — планировщик
(`schtasks`), на Linux и прочем честно говорим, какую строку добавить в crontab самим.
Время всегда московское: решение «пора» берёт `сейчас` с зоной и переводит в МСК, часы
и пояс машины значения не имеют.

Замок. Файл `молва/.идёт` с номером процесса и временем старта: два запуска подряд не снимут
замер вдвоём. Замок мёртвого процесса или старше трёх часов считается устаревшим.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import глаза  # noqa: E402  (МСК)

ЧАС_ЗАПУСКА_МСК = 12
ЗАМОК = ".идёт"
ЗАМОК_УСТАРЕЛ_Ч = 3
ПОПЫТКА = ".попытка"   # {"дата", "код", "почему"}: сегодня уже пробовали и не вышло (код 1 или 2)
ЖУРНАЛ = "расписание.log"
МОЛЧАНИЕ_Ч = 2        # задача старше этого и ни одной строки в журнале за это время — подозрение
СТРОКА_ЖУРНАЛА = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2}) МСК · ")
ПРЕФИКС_МЕТКИ = "ru.sborshchik-saitov.molva."
ЗАГОЛОВОК = "Как о вас говорят"


def _pid_жив(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True                    # процесс есть, просто чужой
    except ProcessLookupError:
        return False
    except OSError:
        return True                    # Windows и прочее: не уверены — полагаемся на возраст замка
    except (TypeError, ValueError):
        return False


# ── замок ────────────────────────────────────────────────────────────────────
def _замок_держится(корень: Path, сейчас: datetime, pid_жив) -> bool:
    файл = корень / ЗАМОК
    if not файл.is_file():
        return False
    try:
        данные = json.loads(файл.read_text(encoding="utf-8"))
        с = datetime.fromisoformat(str(данные["с"]))
        if с.tzinfo is None:
            с = с.replace(tzinfo=глаза.МСК)
        if сейчас - с > timedelta(hours=ЗАМОК_УСТАРЕЛ_Ч):
            return False
        return bool(pid_жив(int(данные["pid"])))
    except (ValueError, KeyError, TypeError, OSError):
        return False                   # битый замок не держит


def взять_замок(корень: Path, сейчас: datetime, pid_жив=_pid_жив) -> bool:
    if _замок_держится(корень, сейчас, pid_жив):
        return False
    корень.mkdir(parents=True, exist_ok=True)
    (корень / ЗАМОК).write_text(json.dumps(
        {"pid": os.getpid(), "с": сейчас.astimezone(глаза.МСК).isoformat()}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return True


def отпустить_замок(корень: Path) -> None:
    try:
        (корень / ЗАМОК).unlink()
    except OSError:
        pass


def замок_держится(корень: Path, сейчас: datetime, pid_жив=_pid_жив) -> bool:
    return _замок_держится(корень, сейчас, pid_жив)


# ── журнал: по одной строке на каждую проверку, время московское на любой системе ──
def строка_журнала(сейчас: datetime, текст: str) -> str:
    return f"{сейчас.astimezone(глаза.МСК).strftime('%Y-%m-%d %H:%M')} МСК · {текст}"


def записать_в_журнал(корень: Path, сейчас: datetime, текст: str) -> None:
    try:
        корень.mkdir(parents=True, exist_ok=True)
        with (корень / ЖУРНАЛ).open("a", encoding="utf-8") as ф:
            ф.write(строка_журнала(сейчас, " ".join(str(текст).split())) + "\n")
    except OSError:
        pass                           # журнал не повод ронять замер


def последняя_строка_журнала(корень: Path) -> datetime | None:
    """Время последней нашей строки (с меткой МСК); строки launchd/traceback пропускаем."""
    try:
        строки = (корень / ЖУРНАЛ).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for с in reversed(строки):
        м = СТРОКА_ЖУРНАЛА.match(с)
        if м:
            try:
                return datetime.fromisoformat(f"{м.group(1)}T{м.group(2)}:{м.group(3)}:00").replace(tzinfo=глаза.МСК)
            except ValueError:
                continue
    return None


def запуски_молчат(plist_mtime: datetime | None, последняя_строка: datetime | None, сейчас: datetime) -> bool:
    """Задача стоит дольше двух часов, а в журнале за эти два часа нет ни строки — значит, не запускается
    (на macOS так бывает, когда система не пускает задачу в «Документы»)."""
    if plist_mtime is None:
        return False
    граница = timedelta(hours=МОЛЧАНИЕ_Ч)
    if сейчас - plist_mtime <= граница:
        return False
    return последняя_строка is None or сейчас - последняя_строка > граница


def текст_статуса(имя: str, корень_молвы: Path, сейчас: datetime, *, платформа: str = sys.platform,
                  запуск=subprocess.run, дом: Path | None = None) -> str:
    if not стоит_ли(имя, платформа=платформа, запуск=запуск, дом=дом):
        return "Расписание не поставлено — `молва.py --расписание вкл`."
    текст = "Расписание: стоит — раз в час система проверяет, не пора ли."
    if платформа == "darwin":
        try:
            m = datetime.fromtimestamp(_путь_plist(имя, дом or Path.home()).stat().st_mtime, глаза.МСК)
        except OSError:
            m = None
        if запуски_молчат(m, последняя_строка_журнала(корень_молвы), сейчас):
            текст += (" Внимание: задача стоит, но не запускалась больше двух часов: возможно, macOS не пускает её "
                      "к папке «Документы» — см. ЕСЛИ-СЛОМАЛОСЬ.md. Питон, которому нужно разрешение: "
                      f"{sys.executable}.")
    return текст


# ── пометка «сегодня пробовали» ───────────────────────────────────────────────
def записать_попытку(корень: Path, сегодня: str, код: int, почему: str) -> None:
    корень.mkdir(parents=True, exist_ok=True)
    (корень / ПОПЫТКА).write_text(json.dumps(
        {"дата": сегодня, "код": код, "почему": почему}, ensure_ascii=False) + "\n", encoding="utf-8")


def убрать_попытку(корень: Path) -> None:
    try:
        (корень / ПОПЫТКА).unlink()
    except OSError:
        pass


def _попытка_сегодня(корень: Path, сегодня: str) -> str | None:
    try:
        д = json.loads((корень / ПОПЫТКА).read_text(encoding="utf-8"))
        return str(д.get("почему") or "без причины") if д.get("дата") == сегодня else None
    except (OSError, ValueError, AttributeError):
        return None


# ── пора ли ──────────────────────────────────────────────────────────────────
def _снимали_сегодня(корень: Path, сегодня: str) -> bool:
    if not корень.is_dir():
        return False
    for п in корень.iterdir():
        если_наш = п.name == сегодня or (п.name.startswith(сегодня + "-") and п.name[len(сегодня) + 1:].isdigit())
        if если_наш and п.is_dir() and (п / "итог.json").is_file():
            return True
    return False


def пора_ли(данные: dict, сейчас: datetime, корень: Path, pid_жив=_pid_жив) -> tuple[bool, str]:
    молва = данные.get("молва") if isinstance(данные.get("молва"), dict) else {}
    if молва.get("режим") != "включён":
        return False, "режим не включён"
    м = сейчас.astimezone(глаза.МСК)
    сегодня = м.date().isoformat()
    следующий = str(молва.get("следующий_замер") or "")
    if следующий and следующий > сегодня:
        return False, f"следующий замер {следующий}"
    if м.hour < ЧАС_ЗАПУСКА_МСК:
        return False, f"ждём {ЧАС_ЗАПУСКА_МСК:02d}:00 по Москве"
    if _замок_держится(корень, сейчас, pid_жив):
        return False, "замер уже идёт"
    if _снимали_сегодня(корень, сегодня):
        return False, "сегодня уже снимали"
    почему = _попытка_сегодня(корень, сегодня)
    if почему is not None:
        return False, (f"сегодня уже пробовали — {почему}; следующая попытка завтра после "
                       f"{ЧАС_ЗАПУСКА_МСК}:00 по Москве (или запустите `молва.py --замер` руками)")
    return True, "пора"


# ── уведомление ──────────────────────────────────────────────────────────────
def уведомить(текст: str, платформа: str = sys.platform, запуск=subprocess.run) -> None:
    if платформа != "darwin":
        return
    безопасный = текст.replace("\\", "\\\\").replace('"', '\\"')
    try:
        запуск(["osascript", "-e", f'display notification "{безопасный}" with title "{ЗАГОЛОВОК}"'],
               capture_output=True, timeout=20)
    except Exception:
        pass                           # уведомление не повод ронять замер


# ── установка задачи ─────────────────────────────────────────────────────────
def метка(имя_профиля: str) -> str:
    return ПРЕФИКС_МЕТКИ + hashlib.sha1(имя_профиля.encode()).hexdigest()[:8]


def plist(метка: str, python, скрипт, имя: str, корень_репо, журнал) -> str:
    аргументы = [python, скрипт, "--профиль", имя, "--замер", "--если-пора"]
    строки = "\n".join(f"        <string>{escape(str(а))}</string>" for а in аргументы)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{escape(метка)}</string>
    <key>ProgramArguments</key>
    <array>
{строки}
    </array>
    <key>StartInterval</key>
    <integer>3600</integer>
    <key>RunAtLoad</key>
    <false/>
    <key>WorkingDirectory</key>
    <string>{escape(str(корень_репо))}</string>
    <key>StandardOutPath</key>
    <string>{escape(str(журнал))}</string>
    <key>StandardErrorPath</key>
    <string>{escape(str(журнал))}</string>
</dict>
</plist>
"""


def питон_без_окна(python) -> Path:
    """На Windows рядом с python.exe лежит pythonw.exe — он не мигает чёрным окном каждый час."""
    p = Path(python)
    w = p.with_name("pythonw.exe")
    return w if p.name.lower() == "python.exe" and w.is_file() else p


def команда_schtasks(метка: str, python, скрипт, имя: str) -> list[str]:
    python = питон_без_окна(python)
    return ["schtasks", "/Create", "/SC", "HOURLY", "/TN", метка, "/TR",
            f'"{python}" "{скрипт}" --профиль "{имя}" --замер --если-пора', "/F"]


def _путь_plist(имя: str, дом: Path) -> Path:
    return дом / "Library" / "LaunchAgents" / f"{метка(имя)}.plist"


def _скрипт() -> Path:
    return Path(__file__).resolve().with_name("молва.py")


def _корень_репо() -> Path:
    return Path(__file__).resolve().parents[2]


def включить(имя: str, данные: dict, корень_молвы: Path, *, платформа: str = sys.platform,
             запуск=subprocess.run, дом: Path | None = None) -> tuple[int, str]:
    молва = данные.get("молва") if isinstance(данные.get("молва"), dict) else {}
    if молва.get("режим") != "включён":
        return 1, "Сначала включите режим: в профиле молва.режим = включён (или скажите это агенту)."
    дом = дом or Path.home()
    python, скрипт, журнал = Path(sys.executable), _скрипт(), корень_молвы / ЖУРНАЛ
    м = метка(имя)
    if платформа == "darwin":
        файл = _путь_plist(имя, дом)
        файл.parent.mkdir(parents=True, exist_ok=True)
        журнал.parent.mkdir(parents=True, exist_ok=True)
        файл.write_text(plist(м, python, скрипт, имя, _корень_репо(), журнал), encoding="utf-8")
        uid = os.getuid()
        запуск(["launchctl", "bootout", f"gui/{uid}/{м}"], capture_output=True, text=True)   # ошибка — не беда
        ответ = запуск(["launchctl", "bootstrap", f"gui/{uid}", str(файл)], capture_output=True, text=True)
        if ответ.returncode != 0:
            return 1, (f"Не получилось поставить расписание: {(ответ.stderr or ответ.stdout or '').strip()}. "
                       f"Файл задачи лежит в {файл} — можно загрузить его вручную: "
                       f"launchctl bootstrap gui/{uid} \"{файл}\".")
        return 0, ("Расписание поставлено: раз в час система проверяет, не пора ли. "
                   f"Замер сам стартует в {ЧАС_ЗАПУСКА_МСК}:00 по Москве или позже, когда подойдёт дата. "
                   f"Журнал: {журнал}.")
    if платформа == "win32":
        ответ = запуск(команда_schtasks(м, python, скрипт, имя), capture_output=True, text=True)
        if ответ.returncode != 0:
            return 1, f"Не получилось поставить расписание: {(ответ.stderr or ответ.stdout or '').strip()}."
        return 0, ("Расписание поставлено: раз в час система проверяет, не пора ли. "
                   f"Замер сам стартует в {ЧАС_ЗАПУСКА_МСК}:00 по Москве или позже, когда подойдёт дата.")
    q = shlex.quote
    строка = (f"0 * * * * cd {q(str(_корень_репо()))} && {q(str(python))} {q(str(скрипт))} --профиль {q(имя)} "
              f"--замер --если-пора >> {q(str(журнал))} 2>&1")
    return 1, ("На этой системе расписание сам не ставлю. Добавьте в crontab (команда `crontab -e`) "
               f"одну строку:\n{строка}")


def выключить(имя: str, *, платформа: str = sys.platform, запуск=subprocess.run,
              дом: Path | None = None) -> tuple[int, str]:
    дом, м = дом or Path.home(), метка(имя)
    if платформа == "darwin":
        запуск(["launchctl", "bootout", f"gui/{os.getuid()}/{м}"], capture_output=True, text=True)
        try:
            _путь_plist(имя, дом).unlink()
        except OSError:
            pass
        return 0, "Расписание снято."
    if платформа == "win32":
        ответ = запуск(["schtasks", "/Delete", "/TN", м, "/F"], capture_output=True, text=True)
        return (0, "Расписание снято.") if ответ.returncode == 0 else (1, "Расписания и не было.")
    return 1, "Расписание на этой системе ставили вручную через crontab — уберите строку командой `crontab -e`."


def стоит_ли(имя: str, *, платформа: str = sys.platform, запуск=subprocess.run,
             дом: Path | None = None) -> bool:
    if платформа == "darwin":
        return _путь_plist(имя, дом or Path.home()).is_file()
    if платформа == "win32":
        try:
            return запуск(["schtasks", "/Query", "/TN", метка(имя)], capture_output=True, text=True).returncode == 0
        except Exception:
            return False
    return False
