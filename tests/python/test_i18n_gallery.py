"""The window in Russian mode with a fake, complete translation: every wrapped string comes back as «...».

What this proves: for every gallery scenario (the main page: the list, the side panel's cards and folds, the menus,
the row tooltips, the window title; the history page: its filters, days, entries, tooltips and opened groups; and
the Compare choices dialog for each of the scenario's comparisons, its tree opened), no English text that reaches
the screen bypasses the translation layer, apart from data (mod, page, group, option, plugin and file names, notes,
versions, program names) and brand words. What it does not prove: the exports (English in v1 on purpose), text shown
only after a click (message boxes, file dialogs, the reminder dialog, the scan dialog, the file-origin dialog), and
English words that happen to also appear in a scenario's data (they are taken for data). Like test_gallery.py it
needs MO2's bundled PyQt6.

It also checks the DANGER list (codes that look like words): none of them is ever a catalog entry.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, so `gallery` imports

from gallery import checks, qtenv, scenarios  # noqa: E402
from fomod_logger_support import i18n  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "python" / "fomod_logger_support" / "locale" / "catalog.json"

NAMES = list(scenarios.SCENARIOS)
COMPARE = scenarios.build("compare_choices").compare

BRAND = {"Modlist", "Companion", "FOMOD", "Plus", "MO2", "Nexus", "sayngwyn", "Skyrim", "SE", "esp", "esm", "esl",
         "dds", "nif", "bsa", "ba2", "pex", "json", "html", "md", "txt", "xml", "Data", "ID"}

# Codes that look like words but are logic (INVENTORY section 2 A and B): never a catalog entry.
DANGER = ("SelectAny", "SelectAll", "SelectAtLeastOne", "SelectAtMostOne", "SelectExactlyOne", "Required", "Optional",
          "Recommended", "NotUsable", "CouldBeUsable", "Ascending", "Descending", "Explicit", "Active", "Inactive",
          "Missing", "Or", "And", "fomod", "plain", "install", "scan", "file", "folder", "pending", "resolved",
          "dismissed", "missing", "patch-disabled", "needs-disabled", "missing-masters", "picked-disabled", "detects",
          "masters", "name", "picked", "off", "faint", "new", "mark", "none", "all", "mixed", "only-a", "only-b",
          "picked-a", "picked-b", "skipped-a", "skipped-b", "instances", "copies", "installs", "information",
          "warning", "question", "mod_installed", "program_run", "unchecked", "mod_disabled", "on")

_ELIDED = re.compile(r"\S*…\S*")          # a name cut short to fit ("Address-Librar…s-129385-11.zip")
_MARKED = re.compile(r"«[^«»]*»")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’]+")


def _fake(source: str, context: str, form: str) -> str:
    return f"«{source}»"


def _data_words(scenario: scenarios.Scenario) -> set[str]:
    words: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, str):
            words.update(_WORD.findall(value))
        elif isinstance(value, dict):
            for key, item in value.items():
                walk(key)
                walk(item)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                walk(item)
        elif dataclasses.is_dataclass(value) and not isinstance(value, type):
            for field in dataclasses.fields(value):
                walk(getattr(value, field.name))

    walk(scenario)
    return words


def _texts(env: checks.Env, window) -> list[tuple[str, str]]:
    """Every text a window (or dialog) offers: (where, text)."""

    W = env.W
    found: list[tuple[str, str]] = [("title", window.windowTitle())]
    for widget in window.findChildren(W.QWidget):
        name = f"{type(widget).__name__}#{widget.objectName()}"
        if widget.toolTip():
            found.append((name + " tooltip", widget.toolTip()))
        if widget.accessibleName():
            found.append((name + " name", widget.accessibleName()))
        if not widget.isVisibleTo(window):
            continue
        if isinstance(widget, (W.QLabel, W.QAbstractButton)):
            found.append((name, widget.text()))
        if isinstance(widget, W.QLineEdit):
            found.append((name + " placeholder", widget.placeholderText()))
        if isinstance(widget, W.QComboBox):
            found.extend((name + " item", widget.itemText(index)) for index in range(widget.count()))
        if isinstance(widget, W.QMenu):
            found.extend((name + " action", action.text()) for action in widget.actions())
    for button in window.findChildren(W.QToolButton):
        menu = button.menu()
        if menu is not None:
            found.extend(("menu " + button.objectName(), action.text()) for action in menu.actions())

    def rows(item) -> None:
        for column in range(item.columnCount()):
            found.append(("row", item.text(column)))
            found.append(("row tooltip", item.toolTip(column)))
        for index in range(item.childCount()):
            rows(item.child(index))

    for tree in window.findChildren(W.QTreeWidget):
        header = tree.headerItem()
        if header is not None:
            found.extend(("header", header.text(column)) for column in range(header.columnCount()))
        for index in range(tree.topLevelItemCount()):
            rows(tree.topLevelItem(index))
    return found


def _english_left(text: str, allowed: set[str]) -> list[str]:
    bare = text.replace("\u200b", "")       # the window's soft breaks inside long names
    while True:                             # a translation holds others (a sentence with a list in it)
        inner = _MARKED.sub(" ", bare)
        if inner == bare:
            break
        bare = inner
    bare = _ELIDED.sub(" ", bare)
    return [word for word in _WORD.findall(bare) if word not in allowed and word.strip("'’") not in allowed]


@pytest.fixture(scope="module")
def env():
    window_module = qtenv.load()
    if window_module is None:
        pytest.skip("needs MO2's bundled PyQt6 (set FOMOD_LOGGER_MO2_ROOT)")
    environment = checks.Env(window_module)
    yield environment
    environment.restore()


@pytest.fixture()
def russian():
    i18n.use_translations(_fake)
    i18n.set_language("ru")
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def _check(env: checks.Env, widget, scenario: scenarios.Scenario, what: str) -> None:
    allowed = BRAND | _data_words(scenario)
    texts = _texts(env, widget)
    left = sorted({(where, text) for where, text in texts if text and _english_left(text, allowed)})
    assert not left, f"{what}: {len(left)} texts with English outside «»:\n" + "\n".join(
        f"  {where}: {text!r}" for where, text in left[:25])
    assert any("«" in text for _where, text in texts)   # the fake translation was in use


@pytest.mark.parametrize("name", NAMES)
def test_no_unwrapped_english_reaches_the_window(env, russian, tmp_path, name):
    scenario = scenarios.build(name)
    database = scenarios.materialize(scenario, tmp_path / name)
    window = env.open(database, scenario, "sayngwyn", 1500, 760)
    try:
        if scenario.page == "history":
            window.history.open_groups()
            env.settle(window)
        else:
            env.expand_folds(window)
        _check(env, window, scenario, name)
    finally:
        window.deleteLater()


@pytest.mark.parametrize("index", range(len(COMPARE)))
def test_no_unwrapped_english_reaches_the_compare_dialog(env, russian, tmp_path, index):
    scenario = scenarios.build("compare_choices")
    database = scenarios.materialize(scenario, tmp_path / "compare")
    window = env.open(database, scenario, "sayngwyn", 1500, 760)
    try:
        for identical in (False, True):       # both the differences only and everything
            dialog = checks.open_compare(env, window, scenario, {**COMPARE[index], "identical": identical})
            _check(env, dialog, scenario, f"compare {index} ({COMPARE[index]['kind']}), identical={identical}")
    finally:
        window.deleteLater()


def test_the_check_notices_unwrapped_english():
    allowed = {"Skyrim"}
    assert _english_left("«Show» Skyrim", allowed) == []
    assert _english_left("«Show» Skyrim and more", allowed) == ["and", "more"]


def test_danger_words_are_never_catalog_entries():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    # A code word may be a catalog entry only as a display word with its own context (``tr("folder", "a file row is
    # a folder")``), never bare, so no translation of it can meet the code where it is compared.
    bare = [entry["source"] for entry in catalog["messages"]
            if (entry["source"] in DANGER or entry.get("plural") in DANGER) and not entry.get("context")]
    assert not bare
    # And nothing from the archive reader, the FOMOD Plus rebuild or the stored-record code is in the catalog.
    places = [place for entry in catalog["messages"] for place in entry["where"]]
    # (These core modules hold display sentences only as trf/trn calls on what their callers hand in, English by
    # default; storage and the stored-record code hold none.)
    files = {place.split(":")[0] for place in places}
    assert not [f for f in files if f.startswith(("fomod_logger_support/archive/", "fomod_logger_support/plus/"))]
    assert {f for f in files if f.startswith("fomod_logger_support/core/")} <= {
        f"fomod_logger_support/core/{name}.py" for name in
        ("patch_alerts", "missed_patches", "compare_choices", "file_origin", "history", "import_choices")}
