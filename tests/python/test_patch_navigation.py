"""Integration between active patch results, recorded install choices and the viewer."""
from test_compare_choices import _event, _opt, _tree, A_ID
from fomod_logger_support.core import EventStore


def record(day=1, **kwargs):
    picked = dict(_opt("Same", True), files=[dict(source="opt/A.esp", destination="A.esp",
                                                   resolved="A.esp", kind="file", order=0)])
    steps = _tree(("Page", [("Group", [dict(_opt("Same", True), files=[])])]),
                  ("Page", [("Group", [_opt("Same"), picked])]))
    return _event(steps, name="Provider", archive="Archive.zip", day=day, **kwargs)


def snapshot():
    return dict(providers=[dict(name="Provider", path="mod", origins={"a.esp": "Provider"},
                                active={"a.esp"}, base=[])],
                archives={"Provider": "archive.zip"}, instance_id=A_ID, profile="one")


def test_current_provider_only_and_recheck_after_install(tmp_path, companion_qt):
    from fomod_logger_support.viewer.duplicate_dialog import _choices_for
    db = tmp_path / "history.sqlite3"
    first = record()
    with EventStore(db) as store:
        store.ingest(first)

    def links(**changes):
        stamp = {**snapshot(), **changes}
        return _choices_for(db, stamp, {"A.esp"}, lambda: False)

    match, = links()["a.esp"]
    assert match['event_id'] == first['event_id']
    assert match['option_id'] == 'step:1/group:0/option:1'
    assert not links(archives={"Provider": "different.zip"})
    assert not links(instance_id="9" * 64)
    assert not links(providers=[dict(origins={"a.esp": "Other"}, active={"a.esp"})])
    assert not links(providers=[dict(origins={"a.esp": "Provider"}, active=set())])
    later = record(day=2)
    with EventStore(db) as store:
        store.ingest(later)
    assert links()['a.esp'][0]['event_id'] == later['event_id']
    with EventStore(db) as store:
        assert store.set_hidden(later['event_id'], True)
    assert not links()
    with EventStore(db) as store:
        assert store.set_hidden(later['event_id'], False)
        store.rename_mod(A_ID, "Provider", "Renamed")
    assert not links()
    renamed = dict(archives={"Renamed": "archive.zip"},
                   providers=[dict(origins={"a.esp": "Renamed"}, active={"a.esp"})])
    assert links(**renamed)["a.esp"][0]["event_id"] == later["event_id"]
    with EventStore(db) as store:
        assert store.mark_removed(A_ID, "Renamed", "2026-10-01T00:00:00+00:00")
    assert not links(**renamed)
    assert not links()


def test_old_choice_is_not_opened_after_rescan_or_reinstall(tmp_path, companion_qt):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog, _choices_for
    app, _, qtenv = companion_qt
    db = tmp_path / "history.sqlite3"
    with EventStore(db) as store:
        store.ingest(record())
    state = snapshot()
    calls = []

    class Viewer(QWidget):
        _database = db

        def _show_patch_choice(self, *args):
            calls.append(args)
            return True

    parent = Viewer()
    dialog = DuplicateDialog(parent, lambda: state.copy())
    dialog._thread.join(5)
    dialog._poll()
    dialog._attribution = _choices_for(db, state, {"A.esp"}, lambda: False)
    dialog._rows = [{"links": dialog._links(["a.esp"])}]
    dialog._selection_changed(0)
    assert dialog.show_choice.isEnabled()
    state["profile"] = "different"
    dialog.show_choice.click()
    assert not dialog.show_choice.isEnabled() and not calls
    state["profile"] = "one"
    dialog._selection_changed(0)
    with EventStore(db) as store:
        store.ingest(record(day=2))
    dialog.show_choice.click()
    assert not dialog.show_choice.isEnabled() and not calls
    dialog.close()
    app.processEvents()
    assert not qtenv.desktop_windows()
