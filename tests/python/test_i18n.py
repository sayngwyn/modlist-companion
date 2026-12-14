"""The translation layer: lookups, plurals, MO2's language setting, and the lints that keep it safe."""

from __future__ import annotations

import ast
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
SUPPORT = SOURCE / "python" / "fomod_logger_support"
sys.path.insert(0, str(SOURCE / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fomod_logger_support import i18n  # noqa: E402
import i18n_catalog  # noqa: E402

# Logic and data only: these never import the translation layer (if they need words, their caller passes a callable).
NO_I18N = [SUPPORT / "core", SUPPORT / "archive", SUPPORT / "plus", SUPPORT / "executor.py",
           SUPPORT / "history_tracker.py", SUPPORT / "scan.py"]


@pytest.fixture(autouse=True)
def _english_after():
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def _files(paths):
    for path in paths:
        yield from ([path] if path.is_file() else sorted(path.rglob("*.py")))


def _i18n_imports(text: str) -> list[int]:
    lines = []
    for node in ast.walk(ast.parse(text)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [alias.name for alias in node.names]
        elif isinstance(node, ast.Call) and _dynamic_import(node):
            names = [part.value for part in ast.walk(node)
                     if isinstance(part, ast.Constant) and isinstance(part.value, str)]
        if any("i18n" in name for name in names):
            lines.append(getattr(node, "lineno", 0))
    return lines


def _dynamic_import(node: ast.Call) -> bool:
    """``importlib.import_module(...)``, ``import_module(...)`` or ``__import__(...)``: an import written as a call."""

    func = node.func
    if isinstance(func, ast.Name):
        return func.id in {"__import__", "import_module"}
    return isinstance(func, ast.Attribute) and func.attr in {"import_module", "__import__"}


def test_logic_and_data_modules_never_import_the_translation_layer():
    offenders = [f"{path.relative_to(SOURCE)}:{line}" for path in _files(NO_I18N)
                 for line in _i18n_imports(path.read_text(encoding="utf-8"))]
    assert not offenders


def test_the_import_lint_sees_every_spelling():
    for text in ("from ..i18n import tr\n", "from .. import i18n\n", "import fomod_logger_support.i18n\n",
                 "def f():\n    from fomod_logger_support.i18n import trn\n",
                 "import importlib\nm = importlib.import_module('fomod_logger_support.i18n')\n",
                 "from importlib import import_module\nm = import_module('..i18n', __package__)\n",
                 "m = __import__('fomod_logger_support.i18n')\n",
                 "import importlib as il\nm = il.import_module('fomod_logger_support' + '.i18n')\n",
                 "from ..i18n import tr as t\n"):
        assert _i18n_imports(text), text
    assert not _i18n_imports("from ..core import history\n")
    assert not _i18n_imports("import importlib\nm = importlib.import_module('json')\nn = __import__('os')\n")


def test_every_translation_call_uses_plain_string_literals():
    _calls, problems = i18n_catalog.scan()
    assert problems == []


def test_the_literal_lint_catches_f_strings_and_concatenation(tmp_path):
    folder = tmp_path / "python"
    folder.mkdir()
    (folder / "bad.py").write_text(
        "from i18n import tr, trn\nname = 'x'\n"
        "a = tr(f'Hello {name}')\nb = tr('Hello ' + name)\nc = trn(2, 'one', name)\nd = tr('ok', context=name)\n"
        "e = tr('fine', 'menu')\n", encoding="utf-8")
    original = i18n_catalog.PYTHON
    i18n_catalog.PYTHON = folder
    try:
        calls, problems = i18n_catalog.scan(folder)
    finally:
        i18n_catalog.PYTHON = original
    assert len(problems) == 4
    assert [(call["source"], call["context"]) for call in calls] == [("fine", "menu")]


def test_the_literal_lint_follows_renamed_imports(tmp_path, monkeypatch):
    folder = tmp_path / "python"
    folder.mkdir()
    (folder / "renamed.py").write_text(
        "from fomod_logger_support.i18n import tr as t, trn as n, trf as f\n"
        "from .. import i18n as words\nimport fomod_logger_support.i18n as other\nname = 'x'\n"
        "a = t(f'Hello {name}')\nb = n(2, 'one', name)\nc = t('fine', 'menu')\nd = n(1, '{n} x', '{n} xs')\n"
        "e = words.tr('via module')\ng = words.tr(name)\nh = other.trf('via dotted {v}', v=1)\ni = other.tr('Hello ' + name)\n"
        "j = f('renamed trf {v}', v=2)\nk = unrelated.tr(name)\n", encoding="utf-8")
    monkeypatch.setattr(i18n_catalog, "PYTHON", folder)
    calls, problems = i18n_catalog.scan(folder)
    assert len(problems) == 4, problems          # a, b, g and i
    assert sorted((call["source"], call["context"]) for call in calls) == sorted([
        ("fine", "menu"), ("{n} x", ""), ("via module", ""), ("via dotted {v}", ""), ("renamed trf {v}", "")])


def test_the_catalog_file_is_up_to_date():
    expected = i18n_catalog.render()
    assert i18n_catalog.CATALOG.read_text(encoding="utf-8") == expected, (
        "rebuild it: python -B tests/python/i18n_catalog.py")


def test_in_english_every_catalog_source_is_itself():
    catalog = json.loads(i18n_catalog.CATALOG.read_text(encoding="utf-8"))
    assert catalog["count"] == len(catalog["messages"]) > 0
    i18n.set_language("en")
    for entry in catalog["messages"]:
        context = entry.get("context", "")
        assert i18n.tr(entry["source"], context) == entry["source"]
        if "plural" in entry:
            assert i18n.trn(1, entry["source"], entry["plural"], context, **_dummy(entry)) == \
                entry["source"].format(n=1, **_dummy(entry))
            assert i18n.trn(5, entry["source"], entry["plural"], context, **_dummy(entry)) == \
                entry["plural"].format(n=5, **_dummy(entry))


def _dummy(entry) -> dict:
    names = {item.strip("{}").split(":")[0].split("!")[0] for item in entry.get("placeholders", [])}
    return {name: 7 for name in names if name and name != "n"}


def test_the_russian_file_is_well_formed_and_every_entry_is_in_the_catalog():
    data = json.loads((SUPPORT / "locale" / "ru.json").read_text(encoding="utf-8"))
    catalog = json.loads(i18n_catalog.CATALOG.read_text(encoding="utf-8"))
    keys = {(entry.get("context", ""), entry["source"]): entry for entry in catalog["messages"]}
    assert data["language"] == "ru" and data["messages"]
    for message in data["messages"]:
        key = (message.get("context", ""), message["source"])
        assert key in keys, key
        translation = message["translation"]
        if "plural" in keys[key]:
            assert set(translation) == {"one", "few", "many"}
            forms = list(translation.values())
        else:
            assert isinstance(translation, str)
            forms = [translation]
        for form in forms:
            assert i18n_catalog.placeholders(form) == keys[key].get("placeholders", []) or \
                set(i18n_catalog.placeholders(form)) <= set(keys[key].get("placeholders", [])), (key, form)


def test_language_codes():
    for code in ("ru", "ru_RU", "ru-RU", "RU", " ru "):
        assert i18n.normalize(code) == "ru"
    for code in ("", "en", "en_US", "de", "uk", "zh_TW", None, 3, "rus"):
        assert i18n.normalize(code) == "en"


def test_russian_lookups_and_fallbacks():
    assert i18n.set_language("ru_RU") == "ru" and i18n.language() == "ru"
    error = "Modlist Companion encountered a runtime error"
    assert i18n.tr(error) == "В работе Modlist Companion произошла ошибка"
    assert i18n.tr("{names} and {last}", "a list of names") == "{names} и {last}"
    assert i18n.tr("{names} and {last}") == "{names} and {last}"     # the context is part of the key
    assert i18n.tr("No such text at all") == "No such text at all"
    assert i18n.tr("") == ""
    assert i18n.set_language("de") == "en"
    assert i18n.tr(error) == error


def test_english_plurals_and_formatting_are_unchanged():
    assert i18n.trn(1, "{n} mod", "{n} mods") == "1 mod"
    assert i18n.trn(0, "{n} mod", "{n} mods") == "0 mods"
    assert i18n.trn(1234, "{n:,} mod", "{n:,} mods") == "1,234 mods"
    assert i18n.trf("Showing {shown:,} of {count:,}", shown=1500, count=2000) == "Showing 1,500 of 2,000"
    assert i18n.fmt_number(12345) == "12,345"
    assert i18n.fmt_date(datetime(2026, 1, 5, 14, 5), "date") is None


def test_russian_plural_forms():
    i18n.set_language("ru")
    forms = {1: "one", 2: "few", 4: "few", 5: "many", 11: "many", 12: "many", 14: "many", 21: "one", 22: "few",
             25: "many", 101: "one", 111: "many", 0: "many"}
    for count, form in forms.items():
        assert i18n.plural_form(count) == form, count
    i18n.use_translations(lambda source, context, form: {"one": "{n} мод", "few": "{n} мода", "many": "{n} модов"}
                          .get(form))
    assert i18n.trn(1, "{n} mod", "{n} mods") == "1 мод"
    assert i18n.trn(3, "{n} mod", "{n} mods") == "3 мода"
    assert i18n.trn(11, "{n} mod", "{n} mods") == "11 модов"
    i18n.use_translations(lambda source, context, form: "{n:,} \u043c\u043e\u0434\u043e\u0432")
    assert i18n.trn(1500, "{n:,} mod", "{n:,} mods") == "1 500 модов"


def test_a_broken_translation_never_raises():
    i18n.set_language("ru")
    i18n.use_translations(lambda source, context, form: "{missing} {")
    assert i18n.trf("Hello {name}", name="A") == "Hello A"
    assert i18n.trn(2, "{n} mod", "{n} mods") == "2 mods"
    i18n.use_translations(lambda source, context, form: 1 / 0)  # type: ignore[arg-type, return-value]
    error = "Modlist Companion encountered a runtime error"
    assert i18n.tr(error) == error


def test_a_bad_translation_file_gives_english(tmp_path, monkeypatch):
    (tmp_path / "ru.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(i18n, "LOCALE_DIR", tmp_path)
    assert i18n.set_language("ru") == "ru"
    error = "Modlist Companion encountered a runtime error"
    assert i18n.tr(error) == error


def test_russian_dates_and_numbers():
    i18n.set_language("ru")
    moment = datetime(2026, 1, 5, 14, 5)
    assert i18n.fmt_date(moment, "date") == "5 января 2026 г."
    assert i18n.fmt_date(moment, "date_time") == "5 января 2026 г., 14:05"
    assert i18n.fmt_date(moment, "clock") == "14:05"
    assert i18n.fmt_date(moment, "day") == "понедельник, 5 января 2026 г."
    assert i18n.fmt_number(12345) == "12 345"


def _ini(folder: Path, text: str) -> Path:
    (folder / "ModOrganizer.ini").write_text(text, encoding="utf-8")
    return folder


def test_mo2_language_setting_is_read_from_its_ini(tmp_path, monkeypatch):
    monkeypatch.delenv(i18n.OVERRIDE_VARIABLE, raising=False)
    assert i18n.mo2_language_setting(tmp_path) is None
    _ini(tmp_path, "[General]\ngameName=Skyrim\nlanguage=de\n\n[Settings]\nstyle=x\nlanguage=ru\n")
    assert i18n.mo2_language_setting(tmp_path) == "ru"
    assert i18n.apply_mo2_language(tmp_path) == "ru"
    _ini(tmp_path, "[Settings]\nlanguage=en\n")
    assert i18n.apply_mo2_language(tmp_path) == "en"
    # Empty (or no key): MO2 then uses the system's first UI language.
    _ini(tmp_path, "[Settings]\nlanguage=\n")
    assert i18n.apply_mo2_language(tmp_path, ["ru-RU", "en-US"]) == "ru"
    _ini(tmp_path, "[Settings]\nstyle=x\n")
    assert i18n.apply_mo2_language(tmp_path, ["en-US"]) == "en"
    # No ini anywhere is not "unreadable": MO2 with no ini has no language setting, so the system's language decides.
    assert i18n.apply_mo2_language(tmp_path / "missing", ["ru-RU"]) == "ru"
    assert i18n.apply_mo2_language(tmp_path / "missing", ["en-US"]) == "en"


def test_the_override_variable_wins(tmp_path, monkeypatch):
    _ini(tmp_path, "[Settings]\nlanguage=ru\n")
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, "en")
    assert i18n.apply_mo2_language(tmp_path) == "en"
