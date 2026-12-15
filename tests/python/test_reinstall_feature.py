from copy import deepcopy

import pytest

from fomod_logger_support.reinstall import reinstall
from fomod_logger_support.core.storage import EventStore


class Mod:
    def __init__(self, folder, archive):
        self.folder, self.archive = folder, archive

    def absolutePath(self):
        return str(self.folder)

    def installationFile(self):
        return self.archive


class Organizer:
    def __init__(self, root):
        self.root = root
        self.mods = root / 'mods'
        self.downloads = root / 'downloads'
        self.mods.mkdir()
        self.downloads.mkdir()
        folder = self.mods / 'Fixture Mod'
        folder.mkdir()
        self.mod = Mod(folder, 'fixture.zip')
        (self.downloads / 'fixture.zip').write_bytes(b'archive')
        self.names = ['Fixture Mod']
        self.calls = []

    def modList(self): return self
    def modsPath(self): return str(self.mods)
    def downloadsPath(self): return str(self.downloads)
    def allMods(self): return self.names
    def getMod(self, name): return self.mod
    def installMod(self, path, name):
        self.calls.append((path, name))
        # Simulate Plus invalidating the returned wrapper during refresh.
        class Invalid:
            def __getattribute__(self, name): raise AssertionError('stale wrapper touched')
        return Invalid()


def test_live_recorded_archive_and_name_are_forwarded(tmp_path):
    mo = Organizer(tmp_path)
    assert reinstall(mo, 'Fixture Mod', 'fixture.zip') == ''
    assert mo.calls == [(str(mo.downloads / 'fixture.zip'), 'Fixture Mod')]


@pytest.mark.parametrize('fault', ['removed', 'duplicate', 'foreign', 'missing', 'different', 'relative'])
def test_unreliable_or_stale_mod_never_opens_installer(tmp_path, fault):
    mo = Organizer(tmp_path)
    if fault == 'removed': mo.names = []
    if fault == 'duplicate': mo.names.append('fixture mod')
    if fault == 'foreign': mo.mod.folder = tmp_path
    if fault == 'missing': (mo.downloads / 'fixture.zip').unlink()
    if fault == 'different': mo.mod.archive = 'other.zip'
    if fault == 'relative': mo.mod.archive = '../fixture.zip'
    assert reinstall(mo, 'Fixture Mod', 'fixture.zip') in ('mod', 'archive')
    assert not mo.calls


def test_viewer_confirmation_guards_and_stale_record(tmp_path, installation_event, companion_qt, monkeypatch):
    app, Window, qtenv = companion_qt
    from PyQt6.QtWidgets import QMessageBox
    database = tmp_path / 'events.sqlite3'
    with EventStore(database) as store:
        store.ingest(installation_event)
    calls, notices = [], []
    window = Window(database, instance_id=lambda: 'a' * 64, reinstall=lambda n, a: calls.append((n, a)) or '')
    monkeypatch.setattr(window, '_tell', lambda kind, text: notices.append(text))
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.No)
    window._reinstall_mod('Fixture Mod')
    assert not calls
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Yes)
    window._reinstall_mod('Fixture Mod')
    assert calls == [('Fixture Mod', 'fixture.zip')]
    window.state.instance = 'b' * 64
    window._reinstall_mod('Fixture Mod')
    window.state.instance = ''
    window.state.view = 'history'
    window._reinstall_mod('Fixture Mod')
    window.state.view = 'current'
    newer = deepcopy(installation_event)
    newer['event_id'] = '22222222-2222-4222-8222-222222222222'
    newer['completed_at'] = '2026-08-27T12:01:00+00:00'
    with EventStore(database) as store:
        store.ingest(newer)
    window._reinstall_event(installation_event['event_id'])
    assert len(calls) == 1 and len(notices) == 3
    assert not qtenv.desktop_windows()
    window.close()


def test_viewer_selection_and_context_survive_redraw(tmp_path, installation_event, companion_qt, monkeypatch):
    app, Window, qtenv = companion_qt
    from PyQt6.QtWidgets import QMenu
    from PyQt6.QtCore import QPoint
    database = tmp_path / 'events.sqlite3'
    with EventStore(database) as store:
        store.ingest(installation_event)
    window = Window(database, instance_id=lambda: 'a' * 64, reinstall=lambda n, a: '')
    window.refresh(force=True)
    item = window.tree.topLevelItem(0)
    window.tree.setCurrentItem(item)
    assert window.reinstall_button.property('event_id') == installation_event['event_id']
    labels = []
    monkeypatch.setattr(QMenu, 'exec', lambda menu, pos: labels.extend(a.text() for a in menu.actions()))
    monkeypatch.setattr(window.tree, 'itemAt', lambda pos: item)
    window._context_menu(QPoint())
    assert 'Reinstall…' in labels
    window._render_tree()
    assert window.tree.currentItem().data(0, 256)[1] == installation_event['event_id']
    assert window.reinstall_button.property('event_id') == installation_event['event_id']
    assert not qtenv.desktop_windows()
    window.close()


def test_missed_card_targets_the_installer_not_the_detected_mod(tmp_path, installation_event, companion_qt, monkeypatch):
    app, Window, qtenv = companion_qt
    from PyQt6.QtWidgets import QMessageBox, QPushButton

    event = deepcopy(installation_event)
    skipped = event["steps"][0]["groups"][1]["options"][0]
    skipped.update(name="Village patch", plugins=["GP - Village.esp"], masters=["Village.esp"], detects=[])
    order = {"instance_id": event["instance"]["id"], "active_plugins": ["Village.esp"],
             "base_plugins": [], "mods": []}
    database = tmp_path / "events.sqlite3"
    with EventStore(database) as store:
        store.ingest(event)
    calls = []
    window = Window(database, instance_id=lambda: order["instance_id"], load_order=lambda: order,
                    reinstall=lambda mod, archive: calls.append((mod, archive)) or "")
    window.refresh(force=True)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    button, = [b for b in window.missed_box.findChildren(QPushButton) if b.text() == "Reinstall…" and b.isVisibleTo(window)]
    button.click()
    app.processEvents()
    assert calls == [("Fixture Mod", "fixture.zip")]
    assert not qtenv.desktop_windows()
    window.close()
