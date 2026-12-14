"""The gallery in Russian: the real translation (locale/ru.json) instead of the «» marker test.

``russian()`` switches the translation layer for the windows built inside it (a window reads its text when it is
built, so open the window inside the block). ``layout_checks`` is the gallery's contrast, cut-off and overlap checks
without the content check, which compares with English texts. ``snapshot`` records a window's texts so a finding made
in Russian can be matched to the same widget in the English run (``ru_report.py``).
"""

from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))

from fomod_logger_support import i18n  # noqa: E402

from . import checks  # noqa: E402


@contextlib.contextmanager
def language(code: str):
    """The translation layer in ``code`` ("en" or "ru") inside the block; English again after it."""

    i18n.use_translations(None)
    i18n.set_language(code)
    try:
        yield
    finally:
        i18n.use_translations(None)
        i18n.set_language("en")


def russian():
    return language("ru")


def layout_checks(env: checks.Env, window, *, folds: bool = True) -> dict[str, list[checks.Finding]]:
    """contrast, cutoff and overlap, as ``checks.run_all`` runs them (the content check holds English words)."""

    if folds:
        env.expand_folds(window)
    return {"contrast": checks.contrast(env, window), "cutoff": checks.cutoff(env, window),
            "overlap": checks.overlap(env, window)}


def snapshot(env: checks.Env, window) -> dict:
    """The window's text widgets (class, object name, description, text) and tree rows (text of each column), in the
    order the checks walk them, so the same position in the English and the Russian run is the same widget."""

    widgets = [(type(w).__name__, w.objectName(), checks._describe(w), (w.text() or "")) for w in
               checks.text_widgets(env, window)]
    tree = checks.active_tree(window)
    rows = ([[item.text(column) for column in range(tree.columnCount())] for item in checks._tree_items(window)]
            if tree is not None else [])
    return {"widgets": widgets, "rows": rows}


_PART = re.compile(r"^(\w+)(?:#(\w+))? '")
_TREE = re.compile(r"^tree column (\d+) '")


def identity(widget: str, snap: dict) -> tuple:
    """A finding's ``widget`` text as a position that does not depend on the language: ("w", class, object name,
    ordinal among the widgets of that class and object name) for each widget named, ("row", column, row number) for a
    tree cell; anything else as the text itself."""

    parts = []
    for part in widget.split(" / "):
        tree = _TREE.match(part)
        if tree:
            column, text = int(tree.group(1)), part[tree.end():-1]
            for number, row in enumerate(snap["rows"]):
                if column < len(row) and row[column][:48] == text:
                    parts.append(("row", column, number))
                    break
            else:
                parts.append(("text", part))
            continue
        found = _PART.match(part)
        if not found:
            parts.append(("text", part))
            continue
        same = [w for w in snap["widgets"] if w[0] == found.group(1) and w[1] == (found.group(2) or "")]
        for ordinal, w in enumerate(same):
            if w[2] == part:
                parts.append(("w", w[0], w[1], ordinal))
                break
        else:
            parts.append(("text", part))
    return tuple(parts)


def text_of(part: tuple, snap: dict) -> str:
    """The text a position (see ``identity``) holds in ``snap``, or "" when it is not there."""

    if part[0] == "w":
        same = [w for w in snap["widgets"] if w[0] == part[1] and w[1] == part[2]]
        return same[part[3]][3] if part[3] < len(same) else ""
    if part[0] == "row":
        return snap["rows"][part[2]][part[1]] if part[2] < len(snap["rows"]) else ""
    return part[1]
