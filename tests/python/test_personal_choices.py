from copy import deepcopy
import pytest
from fomod_logger_support.core import personal_choices as choices
from fomod_logger_support.core.storage import EventStore


def database(tmp_path, event):
    db = tmp_path / 'test.sqlite3'
    with EventStore(db) as store:
        store.ingest(event)
    return db


def row(fingerprint='a' * 64, key='step:0/group:0/option:0', remembered='picked', next_time='unknown'):
    return dict(fingerprint=fingerprint, key=key, label='Step · Group · Shared', remembered=remembered, next_time=next_time)


def test_scoped_persistence_and_independent_states(tmp_path, installation_event):
    db = database(tmp_path, installation_event)
    event_id = installation_event['event_id']
    before = deepcopy(installation_event)
    choices.save(db, event_id, 'one', 'I remember blue', 'Try red', [row(), row('b' * 64, next_time='skipped')])
    choices.save(db, event_id, 'two', 'Other profile', '', [])
    saved = choices.load(db, event_id, 'one')
    assert (saved['remembered'], saved['next_time']) == ('I remember blue', 'Try red')
    assert [(r['fingerprint'], r['remembered'], r['next_time']) for r in saved['options']] == [('a' * 64, 'picked', 'unknown'), ('b' * 64, 'picked', 'skipped')]
    assert choices.load(db, event_id, 'two')['remembered'] == 'Other profile'
    with EventStore(db) as store:
        assert store.event(event_id)['steps'] == before['steps']
        assert store.reviews() == []
    choices.save(db, event_id, 'one', '', '', [row(remembered='unknown')])
    assert choices.load(db, event_id, 'one')['options'] == []
    assert choices.load(db, event_id, 'two')['remembered'] == 'Other profile'


def test_refuse_bad_rows_without_changing_saved_data(tmp_path, installation_event):
    db = database(tmp_path, installation_event)
    eid = installation_event['event_id']
    choices.save(db, eid, 'one', 'kept', '', [row()])
    with pytest.raises(ValueError):
        choices.save(db, eid, 'one', 'lost', '', [row('bad')])
    with pytest.raises(ValueError):
        choices.save(db, eid, 'one', 'lost', '', [row(), row()])
    assert choices.load(db, eid, 'one')['remembered'] == 'kept'
    with pytest.raises(ValueError):
        choices.save(db, 'missing', 'one', '', '', [])


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / 'missing.sqlite3'
    with pytest.raises(Exception):
        choices.load(path, 'missing', '')
    assert not path.exists()


@pytest.fixture
def no_modal_errors(companion_qt, monkeypatch):
    # A save error must fail the test, never wait forever for a hidden message box.
    from PyQt6.QtWidgets import QMessageBox

    def fail(_parent, title, message, *args):
        pytest.fail(f"{title}: {message}")

    monkeypatch.setattr(QMessageBox, "warning", fail)


@pytest.mark.usefixtures("no_modal_errors")
def test_dialog_cancel_reopen_archive_scopes_and_comparison(tmp_path, installation_event, companion_qt, monkeypatch):
    import os
    import time
    from pathlib import Path
    from types import SimpleNamespace as NS
    from fomod_logger_support.viewer import personal_dialog as ui

    app, _, qtenv = companion_qt
    db = database(tmp_path, installation_event)
    eid = installation_event['event_id']
    archive_a, archive_b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    archive_a.write_bytes(b'a')
    archive_b.write_bytes(b'b')
    def fake_list(path, **kwargs):
        fp = ('a' if path == archive_a else 'b') * 64
        return NS(fingerprint=fp, options=(NS(key='step:0/group:0/option:0', step='One', group='Group', name='Shared', files=()),))
    def fake_compare(path, mod_root, key, fingerprint, **kwargs):
        return NS(files=(NS(source='a/file', destination='file', status='exact', reason=''),), unchecked=0)
    monkeypatch.setattr(ui.personal, 'list_options', fake_list)
    monkeypatch.setattr(ui.personal, 'compare_option', fake_compare)
    def wait(dialog):
        deadline = time.monotonic() + 5
        while dialog._job is not None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert dialog._job is None
    dialog = ui.PersonalDialog(db, installation_event, 'one', archive_a, tmp_path)
    dialog.show()
    dialog.remembered.setPlainText('Saved recollection')
    dialog.next_time.setPlainText('Future plan')
    dialog._load_options()
    wait(dialog)
    dialog.table.cellWidget(0, 1).setCurrentIndex(1)
    dialog.table.cellWidget(0, 2).setCurrentIndex(2)
    dialog.table.selectRow(0)
    dialog._compare()
    wait(dialog)
    assert 'Matches' in dialog.status.toPlainText()
    assert dialog.table.cellWidget(0, 1).currentData() == 'picked'
    report = os.environ.get('PERSONAL_DIALOG_FRAMES')
    if report:
        output = Path(report)
        output.mkdir(parents=True, exist_ok=True)
        app.processEvents()
        assert dialog.grab().save(str(output / 'personal-current.png'))
    dialog._save()
    data = choices.load(db, eid, 'one')
    assert data['options'][0]['remembered'] == 'picked'
    assert data['options'][0]['next_time'] == 'skipped'
    reopened = ui.PersonalDialog(db, installation_event, 'one', archive_b, tmp_path)
    reopened.show()
    assert reopened.table.rowCount() == 1
    assert 'Saved entry' in reopened.table.item(0, 0).text()
    reopened._load_options()
    wait(reopened)
    assert reopened.table.rowCount() == 2
    assert reopened.table.cellWidget(0, 1).currentData() == 'picked'
    assert reopened.table.cellWidget(1, 1).currentData() == 'unknown'
    reopened.remembered.setPlainText('Discarded edit')
    if report:
        app.processEvents()
        assert reopened.grab().save(str(output / 'personal-changed.png'))
    reopened.reject()
    assert choices.load(db, eid, 'one')['remembered'] == 'Saved recollection'
    assert not qtenv.desktop_windows()


def test_cancel_waits_for_worker_and_discards_edits(tmp_path, installation_event, companion_qt, monkeypatch):
    import time
    from fomod_logger_support.viewer import personal_dialog as ui
    app, _, qtenv = companion_qt
    db = database(tmp_path, installation_event)
    path = tmp_path / 'a.zip'
    path.write_bytes(b'a')
    def fake_list(path, *, cancel, **kwargs):
        while not cancel.is_set():
            time.sleep(.01)
        raise RuntimeError('cancelled')
    monkeypatch.setattr(ui.personal, 'list_options', fake_list)
    dialog = ui.PersonalDialog(db, installation_event, 'one', path, None)
    dialog.show()
    dialog.remembered.setPlainText('Not saved')
    dialog._load_options()
    job = dialog._job
    dialog.reject()
    assert job.cancel_event.is_set()
    deadline = time.monotonic() + 5
    while dialog._job is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert dialog._job is None
    assert not job.isRunning()
    assert choices.load(db, installation_event['event_id'], 'one')['remembered'] == ''
    assert not qtenv.desktop_windows()


@pytest.mark.usefixtures("no_modal_errors")
def test_dialog_real_archive_replacement_never_rebinds(tmp_path, installation_event, companion_qt):
    import time
    from test_personal_archive import make_archive
    from fomod_logger_support.viewer import personal_dialog as ui
    app, _, _ = companion_qt
    db = database(tmp_path, installation_event)
    archive = make_archive(tmp_path / 'candidate.zip')
    folder = tmp_path / 'mod'
    (folder / 'textures').mkdir(parents=True)
    (folder / 'textures' / 'a.txt').write_bytes(b'a')
    dialog = ui.PersonalDialog(db, installation_event, 'one', archive, folder)
    def wait():
        until = time.monotonic() + 10
        while dialog._job is not None and time.monotonic() < until:
            app.processEvents()
            time.sleep(.01)
        assert dialog._job is None
    dialog._load_options()
    wait()
    assert dialog.table.rowCount() == 3
    assert 'Example destination:' in dialog.table.item(0, 0).text()
    dialog.table.cellWidget(0, 1).setCurrentIndex(1)
    dialog.table.selectRow(0)
    dialog._compare()
    wait()
    assert 'Matches' in dialog.status.toPlainText()
    assert 'Archive: a.txt' in dialog.status.toPlainText()
    dialog.table.selectRow(1)
    assert 'Selection changed' in dialog.status.toPlainText()
    assert 'Matches' not in dialog.status.toPlainText()
    dialog._compare()
    wait()
    assert 'Compared:' in dialog.status.toPlainText()
    assert '(option 2)' in dialog.status.toPlainText()
    make_archive(archive, entries={'a.txt': b'replacement'})
    dialog._compare()
    wait()
    assert 'archive changed' in dialog.status.toPlainText()
    assert dialog.table.cellWidget(0, 1).currentData() == 'picked'
    dialog._load_options()
    wait()
    assert dialog.table.rowCount() == 4
    dialog.table.selectRow(0)
    dialog._compare()
    assert 'Select an option from the current archive first' in dialog.status.toPlainText()
    assert sorted(dialog.table.cellWidget(i, 1).currentData() for i in range(4)) == ['picked', 'unknown', 'unknown', 'unknown']
    dialog._save()
    assert len(choices.load(db, installation_event['event_id'], 'one')['options']) == 1


def test_new_context_and_legacy_records_survive_save(tmp_path, installation_event):
    db = database(tmp_path, installation_event)
    eid = installation_event['event_id']
    old = row()
    new = row('b' * 64)
    new['context'] = {'step': 'Page', 'group': 'Group', 'option': 'Shared', 'destination': 'textures/a.txt'}
    choices.save(db, eid, 'one', 'note', 'plan', [old, new])
    loaded = choices.load(db, eid, 'one')
    assert loaded['options'] == [old, new]
    choices.save(db, eid, 'one', loaded['remembered'], loaded['next_time'], loaded['options'])
    assert choices.load(db, eid, 'one')['options'] == [old, new]
    bad = dict(new, context={'step': 'broken'})
    with pytest.raises(ValueError):
        choices.save(db, eid, 'one', '', '', [bad])
    assert choices.load(db, eid, 'one')['options'] == [old, new]


def test_dialog_reopens_in_new_language_and_keeps_legacy_notes(tmp_path, installation_event, companion_qt, monkeypatch):
    import time
    from types import SimpleNamespace as NS
    from fomod_logger_support import i18n
    from fomod_logger_support.viewer import personal_dialog as ui
    app, _, _ = companion_qt
    db = database(tmp_path, installation_event)
    eid = installation_event['event_id']
    archive = tmp_path / 'archive.zip'
    archive.write_bytes(b'archive')
    def fake_list(path, **kwargs):
        return NS(fingerprint='a' * 64, options=(NS(key='step:0/group:0/option:0', step='Page', group='Group', name='Shared', files=(NS(destination='textures/a.txt', source='a.txt'),)),))
    monkeypatch.setattr(ui.personal, 'list_options', fake_list)
    try:
        i18n.set_language('en')
        choices.save(db, eid, 'one', 'old recollection', 'old plan', [row()])
        first = ui.PersonalDialog(db, installation_event, 'one', archive, None)
        assert 'Step · Group · Shared' in first.table.item(0, 0).text()
        first._load_options()
        until = time.monotonic() + 5
        while first._job is not None and time.monotonic() < until:
            app.processEvents()
            time.sleep(.01)
        assert first._job is None
        assert first.table.cellWidget(0, 1).currentData() == 'picked'
        first._save()
        saved = choices.load(db, eid, 'one')
        assert saved['options'][0]['context']['destination'] == 'textures/a.txt'
        i18n.set_language('ru')
        reopened = ui.PersonalDialog(db, installation_event, 'one', None, None)
        text = reopened.table.item(0, 0).text()
        assert '(шаг 1)' in text and '(группа 1)' in text and 'textures/a.txt' in text
        assert reopened.table.cellWidget(0, 1).currentData() == 'picked'
        assert reopened.remembered.toPlainText() == 'old recollection'
        assert reopened.next_time.toPlainText() == 'old plan'
        reopened.reject()
    finally:
        i18n.set_language('en')
