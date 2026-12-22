"""Find previous installation: ranking, instance isolation, the four statuses, and the reference-only dialog."""

from __future__ import annotations

import os
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from fomod_logger_support.core import saved_choices as sc

A_ID, B_ID = "a" * 64, "b" * 64


def _event(steps, *, event_id, mod="Town Patches", instance=A_ID, archive="town-1.7z", nexus=10, version="1.0",
           day=1):
    """steps: [(page, [(group, [(option, picked)])], visible)]"""

    built = []
    for s, (page, groups, *visible) in enumerate(steps):
        shown = visible[0] if visible else True
        built.append({"id": f"step:{s}", "name": page, "visible": shown, "groups": [
            {"id": f"step:{s}/group:{g}", "name": group, "type": "SelectAny", "options": [
                {"id": f"step:{s}/group:{g}/option:{o}", "name": name, "selected": bool(picked and shown),
                 "enabled": True} for o, (name, picked) in enumerate(options)]}
            for g, (group, options) in enumerate(groups)]})
    return {"event_id": event_id, "instance": {"id": instance, "label": "List"},
            "mod": {"name": mod, "version": version, "nexus_id": nexus}, "source": {"archive": archive},
            "completed_at": f"2026-01-{day:02d}T12:00:00Z", "steps": built}


PAGE = [("Towns", [("Patches", [("Alpha", True), ("Beta", False), ("Gamma", True)])])]


def test_candidates_are_ranked_and_never_leave_the_instance():
    target = _event(PAGE, event_id="now", day=20)
    same = _event(PAGE, event_id="same", day=2)
    renamed_mod = _event(PAGE, event_id="renamed", mod="Town Patches Old", archive="old.7z", day=3)
    unrelated = _event([("P", [("G", [("Zed", True)])])], event_id="other", mod="Other", archive="o.7z", nexus=99, day=9)
    elsewhere = _event(PAGE, event_id="elsewhere", instance=B_ID, day=19)
    plain = {**_event(PAGE, event_id="plain"), "kind": "plain"}
    found = sc.find_candidates([unrelated, plain, elsewhere, renamed_mod, target, same], A_ID, target)
    assert [row["event"]["event_id"] for row in found] == ["same", "renamed", "other"]
    assert found[0]["reasons"] == ["name", "archive", "nexus"] and found[0]["picked"] == 2
    assert (found[1]["reasons"], found[1]["shared"], found[1]["total"]) == (["nexus"], 3, 3)
    assert (found[2]["reasons"], found[2]["shared"]) == ([], 0)
    assert sc.find_candidates([same], "", target) == []


def _rows(result):
    return {(row["current_name"] or row["previous_name"]): row for page in result["pages"]
            for group in page["groups"] for row in group["rows"]}


def test_review_marks_exact_renamed_gone_and_new_without_changing_either_record():
    old = _event([("Towns", [("Patches", [("Alpha", True), ("Old name patch", True), ("Delta", True)])])],
                 event_id="old")
    new = _event([("Towns", [("Patches", [("Alpha", False), ("Old name patch (SE)", False)])]),
                  ("Extra", [("More", [("Epsilon", False)])])], event_id="new")
    before = deepcopy((old, new))
    rows = _rows(sc.review(old, new))
    assert (old, new) == before
    assert (rows["Alpha"]["status"], rows["Alpha"]["previous"], rows["Alpha"]["current"]) == (
        sc.EXACT, sc.PICKED, sc.NOT_PICKED)
    assert rows["Old name patch (SE)"]["status"] == sc.RENAMED
    assert rows["Old name patch (SE)"]["previous_name"] == "Old name patch"
    assert rows["Delta"]["status"] == sc.GONE and rows["Delta"]["current"] == ""
    assert rows["Epsilon"]["status"] == sc.NEW and rows["Epsilon"]["previous"] == ""


def test_unrelated_labels_in_the_same_place_are_gone_and_new_not_renamed():
    old = _event([("P", [("G", [("Alpha", True), ("Dropped Patch", True)])])], event_id="old")
    new = _event([("P", [("G", [("Alpha", True), ("Brand New Patch", False)])])], event_id="new")
    rows = _rows(sc.review(old, new))
    assert (rows["Dropped Patch"]["status"], rows["Brand New Patch"]["status"]) == (sc.GONE, sc.NEW)


def test_a_moved_option_is_a_possible_rename_and_says_where_it_was():
    old = _event([("Towns", [("Patches", [("Alpha", True)])])], event_id="old")
    new = _event([("Cities", [("Patches", [("Alpha", True)])])], event_id="new")
    row = _rows(sc.review(old, new))["Alpha"]
    assert row["status"] == sc.RENAMED and row["previous_where"] == ("Towns", "Patches")


def test_repeated_labels_are_never_called_exact_when_the_copies_differ():
    old = _event([("P", [("G", [("Patch", True), ("Patch", False)])])], event_id="old")
    new = _event([("P", [("G", [("Patch", False)])])], event_id="new")
    result = sc.review(old, new)
    assert result["counts"][sc.EXACT] == 0 and result["counts"][sc.GONE] == 1


def test_skipped_pages_and_forced_options_are_not_called_picks():
    old = _event([("P", [("G", [("Alpha", True)])], False)], event_id="old")
    new = _event([("P", [("G", [("Alpha", True)])])], event_id="new")
    new["steps"][0]["groups"][0]["options"][0]["enabled"] = False
    row = _rows(sc.review(old, new))["Alpha"]
    assert (row["previous"], row["current"]) == (sc.SKIPPED, sc.FORCED)


def test_a_large_history_stays_quick():
    import time

    steps = [("P", [("G", [(f"Patch {n}", n % 2 == 0) for n in range(200)])])]
    target = _event(steps, event_id="now")
    events = [_event(steps, event_id=str(n), mod=f"Mod {n % 50}") for n in range(2000)]
    started = time.perf_counter()
    assert len(sc.find_candidates(events, A_ID, target)) == 2000
    assert time.perf_counter() - started < 10


_DEFAULT_MO2 = Path(__file__).resolve().parents[3] / "MO2-Skyrim-Logger"


@pytest.fixture(scope="module")
def dialog_type():
    mo2 = Path(os.environ.get("FOMOD_LOGGER_MO2_ROOT", _DEFAULT_MO2))
    libs = mo2 / "plugins" / "plugin_python" / "libs"
    if sys.version_info[:2] != (3, 12) or not (libs / "PyQt6" / "QtWidgets.pyd").is_file():
        pytest.skip("needs MO2's bundled PyQt6 (set FOMOD_LOGGER_MO2_ROOT)")
    os.add_dll_directory(str(mo2))
    os.add_dll_directory(str(mo2 / "dlls"))
    os.environ.setdefault("QT_PLUGIN_PATH", str(mo2))
    sys.path.append(str(libs))
    from PyQt6.QtWidgets import QApplication, QWidget

    app = QApplication.instance() or QApplication(["fomod-logger-tests"])
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from gallery import qtenv

    qtenv.keep_off_screen(app)
    from fomod_logger_support.viewer.saved_dialog import PreviousInstallDialog

    parent = QWidget()
    yield lambda source: PreviousInstallDialog(parent, source)
    sys.path.remove(str(libs))


def test_dialog_preselects_nothing_filters_and_reviews_the_chosen_record(dialog_type):
    target = _event(PAGE, event_id="now", day=20)
    older = _event(PAGE, event_id="older", archive="town-old.7z", version="0.9", day=2)
    dialog = dialog_type(lambda: {"events": [target, older], "instance": A_ID, "target": target})
    assert dialog.table.topLevelItemCount() == 1
    assert dialog.table.selectedItems() == [] and not dialog.review_button.isEnabled() and dialog.result is None
    dialog.search.setText("nothing like it")
    assert dialog.table.topLevelItem(0).isHidden()
    dialog.search.setText("town-old")
    dialog.table.setCurrentItem(dialog.table.topLevelItem(0))
    assert dialog.review_button.isEnabled() and "Same mod name" in dialog.why.text()
    dialog.review_button.click()
    assert dialog.pages.currentIndex() == 1 and dialog.result["counts"][sc.EXACT] == 3
    option = dialog.tree.topLevelItem(0).child(0).child(0)
    assert [option.text(column) for column in range(4)] == ["Alpha", "Picked", "Picked", "Exact match"]
    dialog.back_button.click()
    assert dialog.pages.currentIndex() == 0
    dialog.close()


def test_dialog_says_so_when_there_is_no_other_record(dialog_type):
    target = _event(PAGE, event_id="now")
    dialog = dialog_type(lambda: {"events": [target], "instance": A_ID, "target": target})
    assert dialog.table.topLevelItemCount() == 0 and "No other installation" in dialog.heading.text()
    dialog.close()
