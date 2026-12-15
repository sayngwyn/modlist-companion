"""Window integration. The viewer must never reuse a stale mod's files."""
from copy import deepcopy
import uuid

import pytest

from fomod_logger_support.core.storage import EventStore


@pytest.mark.parametrize("current", [True, False])
def test_personal_dialog_event_scope(companion_qt, tmp_path, installation_event, monkeypatch, current):
    _, window_type, _ = companion_qt
    from fomod_logger_support.viewer import personal_dialog

    db = tmp_path / "log.sqlite3"
    original = deepcopy(installation_event)
    event_id = original["event_id"]
    instance = original["instance"]["id"]
    with EventStore(db) as store:
        store.ingest(original)
    paths = (tmp_path / "mod.zip", tmp_path / "installed")
    window = window_type(db, instance_id=lambda: instance, current_profile=lambda: "Gaming",
                         personal_paths=lambda name: paths)
    window.refresh()
    assert window.navigate(event_id)
    assert not window.personal_button.isHidden()
    assert window.reinstall_button.isHidden()
    seen = []

    class Probe(personal_dialog.PersonalDialog):
        def __init__(self, database, event, profile, archive, root, parent):
            super().__init__(database, event, profile, archive, root, parent)
            seen.append((database, event["event_id"], profile, archive, root))

        def exec(self):
            self.reject()
            return 0

    monkeypatch.setattr(personal_dialog, "PersonalDialog", Probe)
    if not current:
        newer = deepcopy(original)
        newer.update(event_id=str(uuid.uuid4()), completed_at="2099-01-01T00:00:00Z")
        with EventStore(db) as store:
            store.ingest(newer)
    window.personal_button.click()
    assert seen == [(db, event_id, "Gaming", *(paths if current else (None, None)))]
    with EventStore(db) as store:
        assert store.event(event_id)["steps"] == original["steps"]
    window.close()


def test_other_instance_does_not_offer_my_choices(companion_qt, tmp_path, installation_event):
    _, window_type, _ = companion_qt
    db = tmp_path / "events.sqlite3"
    with EventStore(db) as store:
        store.ingest(installation_event)
    window = window_type(db, instance_id=lambda: "other", current_profile=lambda: "Default")
    window.refresh()
    assert not window._personal_here(installation_event)
    window.close()


def test_switching_mods_opens_selected_record_and_paths(companion_qt, tmp_path, installation_event, monkeypatch):
    _, window_type, _ = companion_qt
    from fomod_logger_support.viewer import personal_dialog

    first = deepcopy(installation_event)
    second = deepcopy(first)
    second['event_id'] = str(uuid.uuid4())
    second['mod']['name'] = 'Other mod'
    db = tmp_path / 'events.sqlite3'
    with EventStore(db) as store:
        store.ingest(first)
        store.ingest(second)
    seen = []

    class Probe(personal_dialog.PersonalDialog):
        def __init__(self, database, event, profile, archive, root, parent):
            super().__init__(database, event, profile, archive, root, parent)
            seen.append((event['event_id'], profile, archive, root))

        def exec(self):
            self.reject()
            return 0

    monkeypatch.setattr(personal_dialog, 'PersonalDialog', Probe)
    window = window_type(db, instance_id=lambda: first['instance']['id'], current_profile=lambda: 'Gaming',
                         personal_paths=lambda name: (tmp_path / (name + '.zip'), tmp_path / name))
    window.refresh()
    for event in (first, second, first):
        assert window.navigate(event['event_id'])
        window.personal_button.click()
    assert seen == [(event['event_id'], 'Gaming', tmp_path / (event['mod']['name'] + '.zip'),
                     tmp_path / event['mod']['name']) for event in (first, second, first)]
    window.close()
