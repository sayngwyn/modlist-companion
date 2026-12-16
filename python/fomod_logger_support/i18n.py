"""The window's and MO2-facing text in the language MO2 is set to.

Plain Python on purpose (json, os, pathlib, re, sys, typing only): no mobase, and Qt only inside the three small
readers that ask MO2's own settings where its ini is (imported there, never at module level), so the tests and MO2's
problem-check thread can use it freely. Nothing here ever raises to a caller: a missing entry, a bad translation file
or any error gives back the English source, so English users see exactly the text the code holds.

- ``tr(source, context="")``: the translation of an English source string, or the source.
- ``trf(source, context="", **values)``: the same, then ``str.format(**values)``; a translated template that fails to
  format falls back to the English one.
- trn uses the catalog's integer count forms. Russian uses one/few/many, Chinese, Japanese and Korean use
  other, the remaining translations use one/other. Brazilian Portuguese uses one for zero as well.
- set_language and language use the canonical codes in SUPPORTED. normalize accepts MO2 and system UI codes.
  A Chinese script takes precedence over its region. Bare Portuguese defaults to Brazilian Portuguese.
- fmt_number and fmt_date localize display values only. English keeps the original date format.
- ``N_(source)`` marks a literal in a table for the catalog; ``tr_known(value)`` translates such a value where shown.

The key of a translation is the exact English source (templates keep their {placeholders}) plus an optional context
that tells translators which "Open" is meant; the context never changes the English output. Every call must pass its
source and context as plain string literals so ``tests/python/i18n_catalog.py`` can list them for the translators
(a lint test enforces it). Code values (installer words, SQL, stored notes, hashes) never go through here: see the
translation-layer inventory.

Translations live in ``locale/<code>.json`` (a Chinese plural entry has the single
form "other", also used for 1; zh_CN and zh_TW never fall back to each other)::

    {"language": "ru", "messages": [
        {"source": "Open", "context": "menu", "translation": "Открыть"},
        {"source": "{n} mod", "plural": "{n} mods", "translation": {"one": "{n} мод", "few": "{n} мода", "many": "{n} модов"}}
    ]}
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable

LOCALE_DIR = Path(__file__).resolve().parent / "locale"
SUPPORTED = ("en", "ru", "zh_CN", "zh_TW", "es", "pt_BR", "de", "ja", "ko", "it")
_CHINESE = ("zh_CN", "zh_TW")
_SINGLE_FORM = (*_CHINESE, "ja", "ko")
_SCRIPTS = {"es": "latn", "it": "latn", "de": "latn", "pt": "latn", "ja": "jpan", "ko": "kore"}
_SEPARATORS = {"ru": "\u00a0", "es": "\u202f", "it": ".", "de": ".", "pt_BR": "."}
# Regions of a Chinese tag without a script that read Traditional (everything else is Simplified).
_TRADITIONAL_REGIONS = frozenset(
    {"AU", "BN", "GF", "PF", "HK", "ID", "MO", "PA", "PH", "SR", "TW", "TH", "GB", "US", "VN"})
_SCRIPT = re.compile(r"[a-z]{4}")
_REGION = re.compile(r"[a-z]{2}|[0-9]{3}")
# Read only by the tests and by a person who wants to force a language: it wins over MO2's setting.
OVERRIDE_VARIABLE = "MODLIST_COMPANION_LANGUAGE"

_language = "en"
# (context, source) -> a translation (text) or, for a plural entry, {"one": .., "few": .., "many": ..} (Russian) or
# {"other": ..} (Chinese, Japanese, Korean) or {"one": .., "other": ..}.
_catalog: dict[tuple[str, str], Any] = {}
# A test hook: (source, context, form) -> text or None. Wins over the file when set.
_hook: Callable[[str, str, str], str | None] | None = None


def normalize(code: object) -> str:
    """Return the supported code. Anything else, nonsense and
    None included, is "en". Case, "-" or "_", and a POSIX ".encoding" or "@modifier" tail do not matter, and the result
    maps to itself (normalizing twice changes nothing)."""

    try:
        if not isinstance(code, str):
            return "en"
        tokens = _code_tokens(code)
        return _language_of(tokens)
    except Exception:
        return "en"


def _code_tokens(code: str) -> list[str]:
    """``code`` lower-cased, cut at a POSIX ".encoding" or "@modifier", split at "-" and "_"."""

    text = re.split(r"[.@]", code.strip().lower(), maxsplit=1)[0]
    return re.split(r"[-_]", text)


def _language_of(tokens: list[str]) -> str:
    """The supported language of a split code. Chinese needs a valid tag: zh, an optional 4-letter script, an optional
    region (2 letters or 3 digits), nothing else. An explicit script (Hans / Hant) beats the region; an unsupported
    script gives English."""

    head, rest = tokens[0], tokens[1:]
    if head in ("en", "ru"):
        return head
    if head != "zh" and head not in _SCRIPTS:
        return "en"
    script = rest.pop(0) if rest and _SCRIPT.fullmatch(rest[0]) else ""
    region = rest.pop(0) if rest and _REGION.fullmatch(rest[0]) else ""
    if rest:
        return "en"
    if head in _SCRIPTS:
        if script and script != _SCRIPTS[head]:
            return "en"
        if head == "pt":
            return "pt_BR" if region in ("", "br") else "en"
        return head
    if script:
        return {"hans": "zh_CN", "hant": "zh_TW"}.get(script, "en")
    return "zh_TW" if region.upper() in _TRADITIONAL_REGIONS else "zh_CN"


def language() -> str:
    return _language


def set_language(code: object) -> str:
    """Switch to ``code`` (normalized) and load its file; returns the language now in use. Never raises."""

    global _language, _catalog
    try:
        wanted = normalize(code)
        _catalog = _load(wanted) if wanted != "en" else {}
        _language = wanted
    except Exception:
        _language, _catalog = "en", {}
    return _language


def use_translations(hook: Callable[[str, str, str], str | None] | None) -> None:
    """Tests only: answer every lookup with ``hook(source, context, form)`` (form is "" or a plural form name)."""

    global _hook
    _hook = hook


def _load(code: str) -> dict[tuple[str, str], Any]:
    try:
        data = json.loads((LOCALE_DIR / f"{code}.json").read_text(encoding="utf-8"))
        catalog: dict[tuple[str, str], Any] = {}
        for entry in data.get("messages", []):
            if not isinstance(entry, dict):
                continue
            source, translation = entry.get("source"), entry.get("translation")
            context = entry.get("context") or ""
            if not isinstance(source, str) or not isinstance(context, str):
                continue
            if isinstance(translation, str) and translation:
                catalog[(context, source)] = translation
            elif isinstance(translation, dict):
                forms = {key: value for key, value in translation.items()
                         if isinstance(key, str) and isinstance(value, str) and value}
                if forms:
                    catalog[(context, source)] = forms
        return catalog
    except Exception:
        return {}


def _lookup(source: str, context: str, form: str) -> str | None:
    if _language == "en":
        return None
    try:
        if _hook is not None:
            found = _hook(source, context, form)
            return found if isinstance(found, str) and found else None
        entry = _catalog.get((context, source))
        if isinstance(entry, str):
            return entry if not form else None
        if isinstance(entry, dict) and form:
            if _language in _SINGLE_FORM:
                value = entry.get("other")
            else:
                value = entry.get(form) or entry.get("many") or entry.get("other")
            return value if isinstance(value, str) else None
    except Exception:
        return None
    return None


def N_(source: str, context: str = "") -> str:
    """Mark a literal for the catalog where it is defined (a table of words) and give it back unchanged; translate it
    where it is shown with ``tr_known``."""

    return source


def tr_known(value: str, context: str = "") -> str:
    """``tr`` for a value that is not a literal here because it was marked with ``N_`` where it is defined. Never
    for data (names, stored notes, installer words): those have no entry and would come back unchanged anyway."""

    return tr(value, context)


def tr(source: str, context: str = "") -> str:
    """The translation of ``source`` (an English string), or ``source`` itself. "" stays "" (problem checks test it)."""

    if not source or _language == "en":
        return source
    try:
        return _lookup(source, context, "") or source
    except Exception:
        return source


class _Number(int):
    """Format grouped integers without changing process-wide locale settings."""

    def __format__(self, spec: str) -> str:
        text = int.__format__(int(self), spec)
        return text.replace(",", _SEPARATORS.get(_language, ",")) if "," in spec else text


def _values(values: dict[str, Any]) -> dict[str, Any]:
    if _language not in _SEPARATORS:
        return values
    return {key: _Number(value) if type(value) is int else value for key, value in values.items()}


def trf(source: str, context: str = "", /, **values: Any) -> str:
    """``tr(source, context)`` formatted with ``values``. A translation that doesn't format uses the English source."""

    if _language == "en":
        return source.format(**values)
    try:
        return tr(source, context).format(**_values(values))
    except Exception:
        return source.format(**values)


def plural_form(count: int | float) -> str:
    """The plural category of ``count`` in the current language: "one"/"other" (English), "one"/"few"/"many" (Russian),
    "other" only (Chinese, Japanese and Korean, also for 1)."""

    if _language in _SINGLE_FORM:
        return "other"

    try:
        n = abs(int(count))
    except Exception:
        return "many" if _language == "ru" else "other"
    if _language == "ru":
        if isinstance(count, float) and abs(count) != n:      # a fraction (1.5): Russian uses "many" for it
            return "many"
        if n % 10 == 1 and n % 100 != 11:
            return "one"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return "few"
        return "many"
    if _language == "en":
        return "one" if n == 1 else "other"
    if _language == "pt_BR" and n == 0:
        return "one"
    return "one" if abs(count) == 1 else "other"


def trn(count: int, one: str, other: str, context: str = "", /, **values: Any) -> str:
    """The form of ``one``/``other`` (English: ``one`` when count is 1) for ``count``, formatted with ``n=count`` and
    ``values``. In Russian the entry keyed by ``one`` gives one/few/many; in Chinese it gives its form "other" for every
    count (1 included), and an entry without it gives the English text."""

    english = one if count == 1 else other
    if _language == "en":
        return english.format(n=count, **values)
    try:
        template = _lookup(one, context, plural_form(count)) or english
        return template.format(**_values({"n": count, **values}))
    except Exception:
        return english.format(n=count, **values)


def fmt_number(value: int) -> str:
    """``value`` with thousands separators: "1,234" in English, "1 234" (no-break space) in Russian."""

    text = f"{value:,}"
    return text.replace(",", _SEPARATORS.get(_language, ","))


_RU_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря")
_RU_DAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


_ZH_DAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _whole(*values: Any) -> bool:
    return all(type(value) is int for value in values)


def _fmt_date_zh(moment: Any, style: str) -> str | None:
    """Chinese text for a datetime (zh_CN and zh_TW alike, no leading zero except in the clock): "clock" 14:05,
    "short" 1月5日, "date" 2026年1月5日, "day" the date, a space and 星期一 .. 星期日, "date_time" the date, a space and
    14:05. None for an unknown style or a value that is not a valid date/time."""

    try:
        if style == "clock":
            hour, minute = moment.hour, moment.minute
            if _whole(hour, minute) and 0 <= hour <= 23 and 0 <= minute <= 59:
                return f"{hour:02d}:{minute:02d}"
            return None
        if style not in ("short", "date", "day", "date_time"):
            return None
        year, month, day = moment.year, moment.month, moment.day
        if not (_whole(year, month, day) and 1 <= month <= 12 and 1 <= day <= 31):
            return None
        if style == "short":
            return f"{month}月{day}日"
        text = f"{year}年{month}月{day}日"
        if style == "date":
            return text
        if style == "day":
            return f"{text} {_ZH_DAYS[moment.weekday()]}"
        hour, minute = moment.hour, moment.minute
        if _whole(hour, minute) and 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{text} {hour:02d}:{minute:02d}"
        return None
    except Exception:
        return None


_WEEKDAYS = {
    "de": ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"),
    "es": ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"),
    "it": ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"),
    "pt_BR": ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"),
    "ja": tuple(ch + "曜日" for ch in "月火水木金土日"),
    "ko": tuple(ch + "요일" for ch in "월화수목금토일"),
}


def _fmt_local_date(moment: Any, style: str, code: str) -> str | None:
    try:
        if style in ("clock", "date_time"):
            h, minute = moment.hour, moment.minute
            if not (_whole(h, minute) and 0 <= h < 24 and 0 <= minute < 60):
                return None
            clock = f"{h:02d}:{minute:02d}"
            if style == "clock":
                return clock
        else:
            clock = ""
        if style not in ("short", "date", "day", "date_time"):
            return None
        y, m, day = moment.year, moment.month, moment.day
        if not (_whole(y, m, day) and 1 <= m <= 12 and 1 <= day <= 31):
            return None
        if code == "ja":
            short = f"{m}月{day}日"
            full = f"{y}年{short}"
        elif code == "ko":
            short = f"{m}월 {day}일"
            full = f"{y}년 {short}"
        elif code == "de":
            short = f"{day:02d}.{m:02d}."
            full = f"{short}{y:04d}"
        else:
            short = f"{day:02d}/{m:02d}"
            full = f"{short}/{y:04d}"
        if style == "short":
            return short
        if style == "day":
            name = _WEEKDAYS[code][moment.weekday()]
            return f"{full} ({name})" if code in ("ja", "ko") else f"{name}, {full}"
        return f"{full} {clock}" if clock else full
    except Exception:
        return None


def fmt_date(moment: Any, style: str) -> str | None:
    """Localized display text for a date or time. Return None in
    English mode (or for an unknown style or bad input) so the caller keeps
    its own English format. ``style``: "date" (5 января 2026 г.), "date_time" (5 января 2026 г., 14:05),
    "short" (5 января), "day" (понедельник, 5 января 2026 г.), "clock" (14:05)."""

    if _language in _WEEKDAYS:
        return _fmt_local_date(moment, style, _language)
    if _language in _CHINESE:
        return _fmt_date_zh(moment, style)
    if _language != "ru":
        return None
    try:
        day, month, year = moment.day, _RU_MONTHS[moment.month - 1], moment.year
        clock = f"{moment.hour}:{moment.minute:02d}" if style in ("clock", "date_time") else ""
        if style == "clock":
            return clock
        if style == "short":
            return f"{day} {month}"
        if style == "date":
            return f"{day} {month} {year} г."
        if style == "date_time":
            return f"{day} {month} {year} г., {clock}"
        if style == "day":
            return f"{_RU_DAYS[moment.weekday()]}, {day} {month} {year} г."
    except Exception:
        return None
    return None


# ---------- which language MO2 runs in ----------

def _decode_ini(raw: bytes) -> str:
    """The ini's text: UTF-16 with a BOM (strict: raises on bad bytes), otherwise UTF-8 with bad bytes replaced."""

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")         # the BOM picks the byte order and is dropped
    # No BOM: MO2 only needs the ASCII language value, so another part of the file in an ANSI code page (a path with
    # an accent) must not hide it; those bytes are replaced.
    return raw.decode("utf-8-sig", errors="replace")


def mo2_language_setting(base_path: object) -> str | None:
    """``[Settings] language=`` from ``<base_path>/ModOrganizer.ini`` ("" when the key is empty or missing), or None
    when the file can't be read. MO2 has no Python API for its language; this is the value its Settings dialog keeps."""

    try:
        return _ini_language_setting(Path(str(base_path)) / "ModOrganizer.ini")
    except Exception:
        return None


def _ini_language_setting(ini: Path) -> str | None:
    """The same for one ini file: its ``[Settings] language=`` ("" when empty or missing), None when it can't be read."""

    try:
        text = _decode_ini(ini.read_bytes())
    except Exception:
        return None       # unreadable or not text we can decode: we do not know, which is not the same as "empty"
    try:
        section = ""
        found = ""          # QSettings keeps the LAST of a repeated key (or of a repeated section), so keep scanning
        for raw in text.splitlines():
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if section != "settings" or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip().lower() == "language":
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1]
                found = value.strip()
        return found
    except Exception:
        return None


# How MO2 itself picks the ModOrganizer.ini it runs on (modorganizer/src/instancemanager.cpp, currentInstance):
#   1. ``portable.txt`` beside ModOrganizer.exe: the portable instance, whose ini sits beside the exe.
#   2. Otherwise the name in the user-wide setting QSettings("Mod Organizer Team", "Mod Organizer") "CurrentInstance"
#      (the registry on Windows): the instance folder is <AppLocalDataLocation>/<name>, i.e.
#      %LOCALAPPDATA%\ModOrganizer\<name>, and the ini is in it. The instance's base_directory, which is what
#      ``organizer.basePath()`` returns, can be anywhere else: the ini is not necessarily there.
#   3. An empty name with a ModOrganizer.ini beside the exe: the portable instance again.
# What this plugin does with that (``mo2_ini_candidates``): MO2 itself publishes the running instance's folder as
# the Qt application property "dataPath" (moapplication.cpp, set before plugins load; the portable instance's is the
# exe folder), and <dataPath>/ModOrganizer.ini is the ini MO2 runs on, however it was started (``-i``, a shortcut, the
# user-wide name). That is tried FIRST. Only when it isn't set (or has no ini) do the fallbacks apply, in this order:
# ``portable.txt``'s ini, the base folder's ini, then CurrentInstance's (the name finds an instance whose base_directory
# is elsewhere). The fallbacks' one blind spot, a custom base_directory with no ini there plus an ``-i`` start for an
# instance that isn't the current one, only exists where dataPath is missing.
_MO2_INI = "ModOrganizer.ini"
_MO2_GLOBAL_ORGANIZATION = "Mod Organizer Team"
_MO2_GLOBAL_APPLICATION = "Mod Organizer"


def _default_app_dir() -> str:
    """The folder of ModOrganizer.exe ("" before a Qt application exists or on any failure)."""

    try:
        from PyQt6.QtCore import QCoreApplication

        if QCoreApplication.instance() is None:
            return ""
        return str(QCoreApplication.applicationDirPath() or "")
    except Exception:
        return ""


def _default_data_path() -> str:
    """The running MO2 instance's folder, from the Qt application property "dataPath" that MO2 sets itself ("" when
    there is no Qt application, the property is missing or not text, or on any failure)."""

    try:
        from PyQt6.QtCore import QCoreApplication

        application = QCoreApplication.instance()
        if application is None:
            return ""
        value = application.property("dataPath")
        return value.strip() if isinstance(value, str) else ""
    except Exception:
        return ""


def _default_instance_name() -> str:
    """MO2's user-wide "CurrentInstance" ("" when none is set or it can't be read). Read through QSettings exactly as
    MO2 does (not winreg: MO2's bundled Python may not have it)."""

    try:
        from PyQt6.QtCore import QSettings

        value = QSettings(_MO2_GLOBAL_ORGANIZATION, _MO2_GLOBAL_APPLICATION).value("CurrentInstance", "")
        return str(value or "")
    except Exception:
        return ""


def _default_local_roots() -> list[str]:
    """Where MO2 keeps its non-portable instances: QStandardPaths' AppLocalDataLocation (as MO2 does), then
    %LOCALAPPDATA%\\ModOrganizer, which is the same folder in practice."""

    roots: list[str] = []
    try:
        from PyQt6.QtCore import QStandardPaths

        found = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if found:
            roots.append(str(found))
    except Exception:
        pass
    local = os.environ.get("LOCALAPPDATA", "").strip()
    if local:
        roots.append(str(Path(local) / "ModOrganizer"))
    return roots


def mo2_ini_candidates(
    base_path: object = None,
    profile_path: object = None,
    *,
    app_dir: object = None,
    instance_reader: Callable[[], object] | None = None,
    local_roots: object = None,
    data_path: object = None,
) -> list[Path]:
    """Every place MO2's ModOrganizer.ini may be, in the order MO2 itself would pick it, then the fallbacks. Never raises.

    0. ``<dataPath>/ModOrganizer.ini``: MO2's own answer, the folder of the running instance (the Qt property "dataPath"
       MO2 sets before plugins load), whatever way MO2 was started. Skipped when it isn't set.
    1. ``<app_dir>/ModOrganizer.ini`` when ``<app_dir>/portable.txt`` exists (the portable instance).
    2. ``<base_path>/ModOrganizer.ini``: the running instance's own folder in the default layout (what this plugin read
       before 1.0.7). It goes before the user-wide name, which names the last instance chosen, not necessarily this one
       (MO2 started with ``-i`` or a moshortcut never writes it). Skipped when the base folder has no ini.
    3. ``<local root>/<CurrentInstance>/ModOrganizer.ini`` for the user-wide instance name (a non-portable instance
       whose base folder is somewhere else).
    4. ``<app_dir>/ModOrganizer.ini`` (a portable instance with no name set).
    5. ``<profile_path>/../../ModOrganizer.ini`` (``base_path`` is the instance's base folder, profiles sit in it).

    ``data_path`` (None: MO2's "dataPath" property; "" for none), ``app_dir`` (None: Qt's application folder; "" for
    none), ``instance_reader`` (None: QSettings) and ``local_roots`` (None: AppLocalDataLocation and
    %LOCALAPPDATA%\\ModOrganizer) are for tests."""

    found: list[Path] = []

    def add(path: Path) -> None:
        if path not in found:
            found.append(path)

    try:
        data = str(data_path if data_path is not None else _default_data_path()).strip()
        if data:
            add(Path(data) / _MO2_INI)
    except Exception:
        pass

    try:
        application = str(app_dir if app_dir is not None else _default_app_dir()).strip()
    except Exception:
        application = ""
    app = Path(application) if application else None

    try:
        if app is not None and (app / "portable.txt").is_file():
            add(app / _MO2_INI)
    except Exception:
        pass
    try:
        # The running instance's own folder comes before the user-wide name: MO2 started for another instance
        # (``-i`` or a moshortcut) never writes CurrentInstance, which still names the last one chosen. In the default
        # layout the base folder is the instance folder; with a base folder elsewhere there is no ini in it, so
        # this candidate is skipped and the name below finds the ini under AppData.
        if base_path is not None and str(base_path).strip():
            add(Path(str(base_path)) / _MO2_INI)
    except Exception:
        pass
    try:
        name = str((instance_reader or _default_instance_name)() or "").strip()
        if name:
            roots = local_roots if local_roots is not None else _default_local_roots()
            for root in roots:  # type: ignore[union-attr]
                if str(root).strip():
                    add(Path(str(root)) / name / _MO2_INI)
    except Exception:
        pass
    try:
        if app is not None:
            add(app / _MO2_INI)
    except Exception:
        pass
    try:
        if profile_path is not None and str(profile_path).strip():
            add(Path(str(profile_path)).parent.parent / _MO2_INI)
    except Exception:
        pass
    return found


def find_mo2_ini(*args: Any, **kwargs: Any) -> Path | None:
    """The first of ``mo2_ini_candidates(...)`` that exists as a file, or None. Never raises."""

    try:
        for candidate in mo2_ini_candidates(*args, **kwargs):
            try:
                if candidate.is_file():
                    return candidate
            except Exception:
                continue
    except Exception:
        pass
    return None


def mo2_language_for_instance(*args: Any, **kwargs: Any) -> str | None:
    """MO2's language setting, found the way MO2 finds its ini (see ``mo2_ini_candidates``; same arguments).
    The text of ``[Settings] language=``; "" when there is no value to read: the key is empty or missing, or no
    ModOrganizer.ini exists anywhere (MO2 with no ini has no language setting and uses the system's UI language);
    None when an ini exists but can't be read or decoded (we do not know: English)."""

    try:
        ini = find_mo2_ini(*args, **kwargs)
        if ini is None:
            return ""
        return _ini_language_setting(ini)
    except Exception:
        return None


def resolve_language(setting: str | None, system_languages: object = ()) -> str:
    """The language to use: the env override first, then MO2's setting, then (when the setting is empty, as MO2
    does) the system's first UI language. ``setting`` None means an ini was found but could not be read: English.
    "No ini at all" is not None: ``mo2_language_for_instance`` hands it over as "" (the system's language).
    Default and failure: English."""

    try:
        forced = os.environ.get(OVERRIDE_VARIABLE, "").strip()
        if forced:
            return normalize(forced)
        if setting:
            return normalize(setting)
        if setting is None:
            return "en"
        first = next(iter(system_languages), "") if system_languages else ""  # type: ignore[arg-type]
        return normalize(first)
    except Exception:
        return "en"


def apply_mo2_language(
    base_path: object, system_languages: object = (), profile_path: object = None, **lookup: Any
) -> str:
    """Find MO2's ini (``mo2_ini_candidates``: MO2's own rules, then ``base_path`` and the profile's instance folder),
    read its language and switch to it (call on MO2's main thread only). No ini anywhere: the system's UI language,
    as MO2 does with no setting. An ini that can't be read: English. ``lookup`` is for tests."""

    try:
        setting = mo2_language_for_instance(base_path, profile_path, **lookup)
        return set_language(resolve_language(setting, system_languages))
    except Exception:
        return set_language("en")

