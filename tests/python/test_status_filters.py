"""The colored totals at the top of the window as filters, and "Installers only".

The rules live in ``viewer.model`` as plain functions (tested first, with no Qt); the window tests then click the real
chips and the toggle. Like the other window tests they borrow MO2's PyQt6 (see test_viewer.py) and show nothing.
"""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from fomod_logger_support.core.storage import EventStore
from fomod_logger_support.viewer import model

from test_plain_records import plain_event
from test_viewer import _open_all, qt  # noqa: F401 - qt is the module's fixture


# ---------- model, no Qt ----------

def _event(event_id: str, name: str = "Mod", *, plain: bool = False) -> dict:
    return {"event_id": event_id, "mod": {"name": name}, "kind": "plain" if plain else "installer"}


def _snapshot() -> model.Snapshot:
    events = [_event("a", "Missed"), _event("b", "Broken"), _event("c", "Off"), _event("d", "Reminder"),
              _event("e", "Plain", plain=True), _event("f", "Plain with a reminder", plain=True), _event("g", "Quiet")]
    missed = [{"event_id": "a", "option_id": "o1", "state": "missing"},
              {"event_id": "a", "option_id": "o2"},                          # no state means "missing"
              {"event_id": "b", "option_id": "o1", "state": "missing-masters"},
              {"event_id": "c", "option_id": "o1", "state": "needs-disabled"},
              {"event_id": "c", "option_id": "o2", "state": "patch-disabled"},
              {"event_id": "e", "option_id": "", "state": "missing-masters"}]
    reviews = [{"event_id": "d", "option_id": "o1", "state": "pending"},      # a reminder on one option
               {"event_id": "f", "option_id": "", "state": "pending"},        # a whole-mod reminder
               {"event_id": "x", "option_id": "o1", "state": "pending",       # set on an earlier install of "g"
                "latest_event": {"event_id": "g"}, "latest_option_id": "o1"},
               {"event_id": "a", "option_id": "o1", "state": "dismissed"}]    # settled: no revisit
    return model.Snapshot(events=events, missed=missed, reviews=reviews)


def _ids(snapshot: model.Snapshot, **state) -> list[str]:
    return [event["event_id"] for event in model.visible_events(snapshot, model.ViewState(**state))]


def test_nothing_is_hidden_without_a_filter():
    snapshot = _snapshot()
    assert model.visible_events(snapshot, model.ViewState()) is snapshot.events
    assert not model.filtering(model.ViewState())


@pytest.mark.parametrize("chip, expected", [
    ("missed", ["a"]),
    ("masters", ["b", "e"]),
    ("off", ["c"]),
    ("revisit", ["d", "f", "g"]),       # any pending reminder on the install counts, not only a whole-mod one
])
def test_each_chip_keeps_only_the_mods_with_that_status(chip, expected):
    assert _ids(_snapshot(), status=chip) == expected


def test_a_settled_reminder_is_not_a_revisit_and_the_other_states_are_not_missed():
    index = model.status_index(_snapshot())
    assert index["a"] == {"missed"}                  # the dismissed reminder on its option adds nothing
    assert index["c"] == {"off"}                     # needs-disabled and patch-disabled are both "switched off"
    assert index["g"] == {"revisit"}


def test_the_counts_match_the_totals_the_chips_show():
    assert model.status_counts(_snapshot()) == {"missed": 2, "masters": 2, "off": 2, "revisit": 3}


def test_installers_only_hides_the_mods_without_installer_options():
    assert _ids(_snapshot(), installers_only=True) == ["a", "b", "c", "d", "g"]


def test_installers_only_and_a_chip_work_together_and_search_results_are_narrowed_too():
    assert _ids(_snapshot(), status="masters", installers_only=True) == ["b"]
    assert _ids(_snapshot(), status="revisit", installers_only=True) == ["d", "g"]
    # The search happens when the snapshot is loaded, so whatever it found is what the filters narrow.
    searched = _snapshot()
    searched.events = [event for event in searched.events if event["event_id"] in ("b", "e", "g")]
    assert _ids(searched, status="masters") == ["b", "e"]
    assert _ids(searched, status="masters", installers_only=True) == ["b"]


def test_clearing_the_filters_shows_everything_again():
    snapshot = _snapshot()
    state = model.ViewState(status="off", installers_only=True)
    assert len(model.visible_events(snapshot, state)) == 1
    state.status, state.installers_only = "", False
    assert model.visible_events(snapshot, state) == snapshot.events


def test_the_count_says_showing_n_of_m_only_while_a_filter_is_on():
    snapshot = _snapshot()
    assert model.summary(snapshot, model.ViewState())[0] == "7 mods logged"
    state = model.ViewState(status="missed")
    assert model.summary(snapshot, state, 1)[0] == "Showing 1 of 7 mods"
    assert model.summary(snapshot, model.ViewState(installers_only=True), 5)[0] == "Showing 5 of 7 mods"
    assert model.summary(snapshot, model.ViewState(view="history", status="off"), 1)[0] == \
        "Showing 1 of 7 installs in history"
    # The chip's own sentence is unchanged.
    assert model.summary(snapshot, state, 1)[2] == "2 possible missed patches"


def test_an_empty_result_explains_itself_and_how_to_undo_it():
    snapshot = model.Snapshot(events=[_event("a"), _event("b")])
    assert model.empty_filter_message(snapshot, model.ViewState()) == ""
    assert model.empty_filter_message(snapshot, model.ViewState(status="missed")) == \
        "No mods with possible missed patches. Click the chip again to show all."
    assert model.empty_filter_message(snapshot, model.ViewState(status="masters")) == \
        "No mods with plugins that can't load. Click the chip again to show all."
    assert model.empty_filter_message(snapshot, model.ViewState(status="off")) == \
        "No mods with plugins switched off. Click the chip again to show all."
    assert model.empty_filter_message(snapshot, model.ViewState(status="revisit")) == \
        "No mods to revisit. Click the chip again to show all."
    plain = model.Snapshot(events=[_event("a", plain=True), _event("b", plain=True)])
    assert model.empty_filter_message(plain, model.ViewState(installers_only=True)) == model.PLAIN_ONLY_MESSAGE
    # A chip and Installers only together: both are named, with the two ways to see more.
    assert model.empty_filter_message(snapshot, model.ViewState(status="missed", installers_only=True)) == (
        "No mods with possible missed patches among the installers shown. "
        "Turn off Installers only or click the chip again to show more.")
    assert model.empty_filter_message(snapshot, model.ViewState(status="revisit", installers_only=True)) == (
        "No mods to revisit among the installers shown. "
        "Turn off Installers only or click the chip again to show more.")
    assert model.empty_filter_message(plain, model.ViewState(status="off", installers_only=True)).startswith(
        "No mods with plugins switched off among the installers shown.")
    # Nothing found at all (an empty list or a search with no hits) is not the filter's doing.
    assert model.empty_filter_message(model.Snapshot(), model.ViewState(status="missed")) == ""


def test_the_plain_count_says_hidden_while_installers_only_hides_them():
    snapshot = _snapshot()
    assert model.summary(snapshot, model.ViewState())[1] == ["2 without installer options", "3 to revisit"]
    assert model.summary(snapshot, model.ViewState(installers_only=True), 5)[1] == [
        "2 without installer options hidden", "3 to revisit"]


def test_a_filter_is_stale_when_its_count_is_zero_unless_the_read_failed():
    quiet = model.Snapshot(events=[_event("a")], missed_available=True)
    for chip in model.STATUS_FILTERS:
        assert model.stale_status(quiet, model.ViewState(status=chip)), chip
    assert not model.stale_status(quiet, model.ViewState())
    # A status that has something is not stale.
    assert not model.stale_status(_snapshot_with_data(), model.ViewState(status="missed"))
    # The read failed: nothing is known, so nothing is cleared.
    broken = model.Snapshot(error="OperationalError: database is locked", missed_available=True)
    assert not any(model.stale_status(broken, model.ViewState(status=chip)) for chip in model.STATUS_FILTERS)
    # The load order was not read: the three patch chips are hidden, so those filters are stale too (a stuck filter
    # has no chip to click it off); the reminder count never needed the load order.
    unread = model.Snapshot(events=[_event("a")], missed_available=False)
    assert all(model.stale_status(unread, model.ViewState(status=chip)) for chip in model.STATUS_FILTERS)


def _snapshot_with_data() -> model.Snapshot:
    snapshot = _snapshot()
    snapshot.missed_available = True
    return snapshot


# ---------- the window ----------

def _fomod(base: dict, number: int, name: str, *, skipped: dict | None = None, picked: dict | None = None) -> dict:
    event = deepcopy(base)
    event["event_id"] = f"{number:08d}-1111-4111-8111-111111111111"
    event["completed_at"] = f"2026-08-26T12:0{number}:00+00:00"
    event["mod"]["name"] = name
    first, second = event["steps"][0]["groups"][0]["options"][0], event["steps"][0]["groups"][1]["options"][0]
    first.update(picked or {})
    second.update(skipped or {})
    return event


@pytest.fixture
def world(qt, tmp_path, installation_event):
    """Five installs: a missed patch, a plugin that can't load, a switched-off plugin, a quiet mod with a reminder
    on one option, and a mod from a plain zip."""

    missed = _fomod(installation_event, 1, "Missed Mod", skipped={
        "name": "Village patch", "plugins": ["Village Patch.esp"], "masters": ["Village.esp"], "detects": []})
    off = _fomod(installation_event, 2, "Off Mod", skipped={
        "name": "Dead patch", "plugins": ["Dead Patch.esp"], "masters": ["Dead.esp"], "detects": []})
    broken = _fomod(installation_event, 3, "Broken Mod", picked={
        "name": "Broken", "plugins": ["Broken Patch.esp"], "detects": []})
    quiet = _fomod(installation_event, 4, "Quiet Mod")
    lantern = plain_event(tmp_path, "Lantern")
    database = tmp_path / "filters.sqlite3"
    with EventStore(database) as store:
        for event in (missed, off, broken, quiet, lantern):
            store.ingest(event)
    order = {"instance_id": missed["instance"]["id"], "active_plugins": ["Village.esp"], "base_plugins": [],
             "mods": [], "unchecked_plugins": ["Broken Patch.esp"],
             "plugin_masters": {"Broken Patch.esp": ["Nowhere.esp"]}, "disabled_mod_plugins": {"Dead.esp": "Dead Mod"}}
    settings = tmp_path / "settings.json"
    window = qt.LoggerWindow(database, load_order=lambda: order, geometry_file=settings)
    window.refresh()
    window.apply_reminder(quiet["event_id"], quiet["steps"][0]["groups"][0]["options"][0]["id"], "save", "later",
                          "pending")
    yield window, settings, qt
    window.deleteLater()


def _names(window) -> list[str]:
    return sorted(item.text(0) for item in window._items() if item.parent() is None)


ALL = ["Broken Mod", "Lantern", "Missed Mod", "Off Mod", "Quiet Mod"]


def test_the_four_totals_are_checkable_chips_with_a_pointing_hand_a_tooltip_and_the_keyboard(world):
    window, _settings, qt = world
    chips = {"missed": window.missed_chip, "masters": window.masters_chip, "off": window.off_chip,
             "revisit": window.revisit_chip}
    words = {"missed": "possible missed patches", "masters": "plugins that can't load",
             "off": "plugins switched off", "revisit": "reminders to revisit"}
    for kind, chip in chips.items():
        assert chip.isVisibleTo(window), kind
        assert chip.isCheckable() and not chip.isChecked()
        assert chip.cursor().shape() == qt.Qt.CursorShape.PointingHandCursor
        assert chip.focusPolicy() == qt.Qt.FocusPolicy.StrongFocus
        assert chip.toolTip() == f"Show only mods with {words[kind]}. Click again to show all."
    assert window.missed_chip.toolTip() == "Show only mods with possible missed patches. Click again to show all."
    # The plain summary is not a filter.
    assert not isinstance(window.summary_label, qt.QToolButton)
    assert _names(window) == ALL


@pytest.mark.parametrize("chip, expected", [
    ("missed_chip", ["Missed Mod"]), ("masters_chip", ["Broken Mod"]), ("off_chip", ["Off Mod"]),
    ("revisit_chip", ["Quiet Mod"]),
])
def test_clicking_a_chip_shows_only_those_mods_and_clicking_it_again_shows_all(world, chip, expected):
    window, _settings, _qt = world
    button = getattr(window, chip)
    button.click()
    assert button.isChecked() and _names(window) == expected
    assert window.summary_label.text().startswith(f"Showing {len(expected)} of 5 mods")
    button.click()
    assert not button.isChecked() and _names(window) == ALL
    assert window.summary_label.text().startswith("5 mods logged")


def test_one_chip_at_a_time_clicking_another_switches(world):
    window, _settings, _qt = world
    window.missed_chip.click()
    window.off_chip.click()
    assert [window.missed_chip.isChecked(), window.off_chip.isChecked()] == [False, True]
    assert _names(window) == ["Off Mod"]
    window.revisit_chip.click()
    assert [c.isChecked() for c in window.filter_chips.values()] == [False, False, False, True]
    assert _names(window) == ["Quiet Mod"]


def test_space_and_enter_press_a_focused_chip(world):
    window, _settings, qt = world
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent

    for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
        before = window.state.status
        qt.QApplication.sendEvent(window.masters_chip, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
        qt.QApplication.sendEvent(window.masters_chip, QKeyEvent(QEvent.Type.KeyRelease, key, Qt.KeyboardModifier.NoModifier))
        assert window.state.status == ("" if before == "masters" else "masters"), key


def test_installers_only_hides_plain_mods_and_remembers_the_choice(world, tmp_path):
    window, settings, qt = world
    assert not window.installers_only.isChecked() and "Lantern" in _names(window)    # off by default
    assert window.installers_only.text() == "Installers only"
    assert window.installers_only.toolTip() == "Hide mods installed without installer options (plain zips and folders)"
    window.installers_only.click()
    assert _names(window) == [name for name in ALL if name != "Lantern"]
    assert window.summary_label.text().startswith("Showing 4 of 5 mods")
    assert json.loads(settings.read_text(encoding="utf-8"))["installers_only"] is True
    # A new window (the next start of MO2) opens with it on.
    again = qt.LoggerWindow(window._database, load_order=window._load_order, geometry_file=settings)
    again.refresh()
    assert again.installers_only.isChecked() and "Lantern" not in _names(again)
    again.installers_only.click()
    assert json.loads(settings.read_text(encoding="utf-8"))["installers_only"] is False
    again.deleteLater()


def test_a_damaged_saved_choice_means_off(world, tmp_path):
    window, settings, qt = world
    settings.write_text(json.dumps({"installers_only": "yes"}), encoding="utf-8")
    again = qt.LoggerWindow(window._database, load_order=window._load_order, geometry_file=settings)
    again.refresh()
    assert not again.installers_only.isChecked() and "Lantern" in _names(again)
    again.deleteLater()


def test_a_chip_and_installers_only_and_the_search_narrow_together(world):
    window, _settings, _qt = world
    window.installers_only.click()
    window.masters_chip.click()
    assert _names(window) == ["Broken Mod"]
    window.search.setText("broken")
    window._search_timer.stop()
    window._apply_search()
    assert _names(window) == ["Broken Mod"]
    window.search.setText("lantern")
    window._search_timer.stop()
    window._apply_search()
    # The search finds only a plain mod, and "Installers only" hides it; the row names both filters.
    assert _names(window) == ["No mods with plugins that can't load among the installers shown. "
                              "Turn off Installers only or click the chip again to show more."]
    window.search.setText("")
    window._apply_search()
    window.masters_chip.click()
    window.installers_only.click()
    assert _names(window) == ALL


def test_a_filter_with_nothing_left_says_so_in_a_plain_row(world):
    window, _settings, _qt = world
    window.missed_chip.click()
    window.search.setText("lantern")
    window._search_timer.stop()
    window._apply_search()
    [row] = window._items()
    assert row.text(0) == "No mods with possible missed patches. Click the chip again to show all."
    window.search.setText("")
    window._apply_search()
    window.missed_chip.click()
    assert _names(window) == ALL


def test_installers_only_over_a_list_of_plain_mods_says_so(qt, tmp_path):
    database = tmp_path / "plain.sqlite3"
    with EventStore(database) as store:
        store.ingest(plain_event(tmp_path, "Lantern"))
    window = qt.LoggerWindow(database)
    window.refresh()
    window.installers_only.click()
    [row] = window._items()
    assert row.text(0) == "Every mod here was installed without installer options."
    window.deleteLater()


def test_the_row_says_reminder_set_for_a_reminder_on_one_option_too(world):
    window, _settings, _qt = world
    rows = {item.text(0): item.text(1) for item in window._items() if item.parent() is None}
    assert "Reminder set" in rows["Quiet Mod"]                     # the reminder is on one option, not the mod
    assert "Reminder set" not in rows["Missed Mod"]
    window.revisit_chip.click()
    assert sorted(item.text(0) for item in window._items() if item.parent() is None
                  and "Reminder set" in item.text(1)) == _names(window) == ["Quiet Mod"]   # the filter and the row agree


def test_a_filter_is_not_cleared_while_the_database_read_failed(world):
    window, _settings, _qt = world
    window.missed_chip.click()
    window.snapshot.error = "OperationalError: database is locked"
    window.snapshot.missed = []
    window._render()
    assert window.state.status == "missed" and window.missed_chip.isChecked()
    window.snapshot.error = ""
    window.snapshot.missed_available = True         # read, and really nothing: now it lets go
    window._render()
    assert window.state.status == "" and not window.missed_chip.isChecked()


@pytest.mark.parametrize("chip", ["missed", "masters", "off"])
def test_a_patch_filter_does_not_stick_when_the_load_order_stops_being_read(world, chip):
    """The stuck state: a patch chip is on, then MO2's load order can't be read (missed_available goes false). The
    three patch chips are hidden with no load order, so the filter would have no chip to click it off, and the empty
    list would still say "Click the chip again". The filter lets go and the whole list comes back."""

    window, _settings, _qt = world
    window.filter_chips[chip].click()
    assert window.state.status == chip and _names(window) != ALL
    window._load_order = lambda: None               # what the plugin hands over when it could not read the list
    window.refresh(force=True)
    assert not window.snapshot.missed_available
    assert not window.filter_chips[chip].isVisibleTo(window)
    assert window.state.status == "" and not window.filter_chips[chip].isChecked()
    assert _names(window) == ALL
    assert "Click the chip again" not in model.empty_filter_message(window.snapshot, window.state)


def test_a_filter_never_outlives_its_chip(world):
    """Whatever hides a status chip, the filter behind it is off after the redraw."""

    window, _settings, _qt = world
    window._load_order = lambda: None
    window.refresh(force=True)
    for chip in model.STATUS_FILTERS:
        window._set_status_filter(chip)
        window._render()
        shown = window.filter_chips[chip].isVisibleTo(window)
        assert shown or window.state.status == "", chip
        if not shown:
            assert not window.filter_chips[chip].isChecked(), chip


def test_a_chip_whose_status_is_gone_lets_go_of_its_filter(world):
    window, _settings, _qt = world
    window.missed_chip.click()
    assert _names(window) == ["Missed Mod"]
    window.snapshot.missed = [item for item in window.snapshot.missed if item.get("state", "missing") != "missing"]
    window._render()
    assert window.state.status == "" and not window.missed_chip.isChecked() and _names(window) == ALL


def test_show_on_a_card_lifts_the_filter_that_hides_the_mod(world):
    window, settings, _qt = world
    window.installers_only.click()
    window.missed_chip.click()
    quiet = next(e["event_id"] for e in window.snapshot.events if e["mod"]["name"] == "Quiet Mod")
    assert window.navigate(quiet)
    assert window.state.status == "" and "Quiet Mod" in _names(window)
    assert window.state.installers_only                       # it was not what hid the mod
    lantern = next(e["event_id"] for e in window.snapshot.events if e["mod"]["name"] == "Lantern")
    assert window.navigate(lantern)
    assert not window.state.installers_only and "Lantern" in _names(window)
    # The button and the saved choice agree: lifting it for a "Show" is saved like a click.
    assert not window.installers_only.isChecked()
    assert json.loads(settings.read_text(encoding="utf-8"))["installers_only"] is False


def test_the_filter_marks_are_in_the_tree_signature(world):
    window, _settings, _qt = world
    before = window._tree_signature()
    window.off_chip.click()
    assert window._tree_signature() != before
    window.off_chip.click()
    assert window._tree_signature() == before
    window.installers_only.click()
    assert window._tree_signature() != before


def test_the_selected_chip_is_solid_and_readable_in_every_theme(world):
    """The selected look is a solid fill of the chip's color with black or white text at the theme's contrast."""

    from fomod_logger_support.viewer import theme

    window, _settings, qt = world
    for mode in theme.MODES:
        window.set_theme_mode(mode)
        sheet = window.styleSheet()
        for kind in model.STATUS_FILTERS:
            assert f'QToolButton#chipFilter[kind="{kind}"]:checked' in sheet, (mode, kind)
        tokens = window._tokens
        for colour in (tokens.missed, tokens.masters, tokens.off, tokens.mark):
            fill, text = theme.solid_fill(colour)
            assert theme.contrast_ratio(fill, text) >= theme.MIN_CONTRAST, (mode, colour.name())
            assert fill.name() in sheet and text.name() in sheet
