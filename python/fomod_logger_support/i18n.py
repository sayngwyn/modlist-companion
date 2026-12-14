"""The window's and MO2-facing text in the language MO2 is set to (English or Russian).

Plain Python on purpose (json, os, pathlib, re, sys, typing only): no Qt, no mobase, so the tests and MO2's
problem-check thread can use it freely. Nothing here ever raises to a caller: a missing entry, a bad translation file
or any error gives back the English source, so English users see exactly the text the code holds.

- ``tr(source, context="")``: the translation of an English source string, or the source.
- ``trf(source, context="", **values)``: the same, then ``str.format(**values)``; a translated template that fails to
  format falls back to the English one.
- ``trn(count, one, other, context="", **values)``: the plural form for ``count`` (English one/other; Russian
  one/few/many), formatted with ``n=count`` and ``values``.
- ``set_language(code)`` / ``language()``: "ru" for any Russian code ("ru", "ru_RU", "ru-RU"), else "en".
- ``fmt_number`` and ``fmt_date``: Russian number and date forms in Russian mode only.
- ``N_(source)`` marks a literal in a table for the catalog; ``tr_known(value)`` translates such a value where shown.

The key of a translation is the exact English source (templates keep their {placeholders}) plus an optional context
that tells translators which "Open" is meant; the context never changes the English output. Every call must pass its
source and context as plain string literals so ``tests/python/i18n_catalog.py`` can list them for the translators
(a lint test enforces it). Code values (installer words, SQL, stored notes, hashes) never go through here: see the
translation-layer inventory.

Translations live in ``locale/<language>.json``::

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
SUPPORTED = ("en", "ru")
# Read only by the tests and by a person who wants to force a language: it wins over MO2's setting.
OVERRIDE_VARIABLE = "MODLIST_COMPANION_LANGUAGE"

_language = "en"
# (context, source) -> a translation (text) or, for a plural entry, {"one": .., "few": .., "many": ..}.
_catalog: dict[tuple[str, str], Any] = {}
# A test hook: (source, context, form) -> text or None. Wins over the file when set.
_hook: Callable[[str, str, str], str | None] | None = None


def normalize(code: object) -> str:
    """ "ru", "ru_RU", "ru-RU", "RU" -> "ru"; anything else (English, other languages, nonsense, None) -> "en"."""

    try:
        if not isinstance(code, str):
            return "en"
        head = re.split(r"[-_.@]", code.strip().lower(), maxsplit=1)[0]
        return head if head in SUPPORTED else "en"
    except Exception:
        return "en"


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
    """An int that writes its {n:,} thousands separator the Russian way (a no-break space) in Russian mode."""

    def __format__(self, spec: str) -> str:
        text = int.__format__(int(self), spec)
        return text.replace(",", " ") if "," in spec else text


def _values(values: dict[str, Any]) -> dict[str, Any]:
    if _language == "en":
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
    """The plural category of ``count`` in the current language: "one"/"other" (English), "one"/"few"/"many"."""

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
    return "one" if n == 1 else "other"


def trn(count: int, one: str, other: str, context: str = "", /, **values: Any) -> str:
    """The form of ``one``/``other`` (English: ``one`` when count is 1) for ``count``, formatted with ``n=count`` and
    ``values``. In Russian the entry keyed by ``one`` gives one/few/many."""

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
    return text.replace(",", " ") if _language == "ru" else text


_RU_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря")
_RU_DAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


def fmt_date(moment: Any, style: str) -> str | None:
    """Russian text for a datetime (24-hour clock, genitive month names), or None in English mode so the caller keeps
    its own English format. ``style``: "date" (5 января 2026 г.), "date_time" (5 января 2026 г., 14:05),
    "short" (5 января), "day" (понедельник, 5 января 2026 г.), "clock" (14:05)."""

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
        text = _decode_ini((Path(str(base_path)) / "ModOrganizer.ini").read_bytes())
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


def resolve_language(setting: str | None, system_languages: object = ()) -> str:
    """The language to use: the env override first, then MO2's setting, then (when the setting is empty, as MO2
    does) the system's first UI language. Default and failure: English."""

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


def apply_mo2_language(base_path: object, system_languages: object = ()) -> str:
    """Read MO2's language for the instance at ``base_path`` and switch to it (call on MO2's main thread only)."""

    try:
        return set_language(resolve_language(mo2_language_setting(base_path), system_languages))
    except Exception:
        return set_language("en")

