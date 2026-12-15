"""The deep plugin review keeps what it could verify when one active plugin cannot be used, says why, and can rescan."""
import struct
from pathlib import Path

from test_record_conflicts import plugin, profile, rec, stat, sub

from fomod_logger_support.core.record_conflicts import inspect_profile


def healthy(tmp_path):
    return profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif')),
                              ('First.esp', stat(b'Stone', b'a.nif')),
                              ('Second.esp', stat(b'Peak', b'b.nif'))])


def add(snap, tmp_path, name, masters, fields=None):
    fields = fields or stat(b'Extra', b'x.nif')
    path = tmp_path / name
    plugin(path, masters, rec(b'STAT', 0x880, fields))
    snap['ordered'].append((len(snap['ordered']), name, str(path)))
    return path


def test_healthy_control_is_complete_and_names_a_winner(tmp_path):
    out = inspect_profile(healthy(tmp_path))
    assert out['complete'] and out['failures'] == [] and out['errors'] == []
    assert out['records'][0]['winner'] == 'second.esp' and 'incomplete' not in out['records'][0]
    assert (out['checked'], out['total']) == (3, 3)


def test_one_damaged_plugin_keeps_the_other_comparisons_without_a_winner(tmp_path):
    snap = healthy(tmp_path)
    bad = add(snap, tmp_path, 'Broken.esp', ['Base.esm'], stat(b'Zed', b'a.nif'))
    bad.write_bytes(bad.read_bytes()[:-3])
    out = inspect_profile(snap)
    assert not out['complete'] and out['errors'] == ['broken.esp']
    failure, = out['failures']
    assert failure['file'] == 'Broken.esp' and failure['reason'] == 'unsupported'
    row, = out['records']
    assert row['winner'] is None and row['classification'] == 'unknown' and row['incomplete']
    assert all(r.plugin != 'broken.esp' for r in row['chain'])        # nothing from the failed file is used
    assert (out['checked'], out['total']) == (3, 4)


def test_reasons_are_specific_per_file(tmp_path):
    snap = healthy(tmp_path)
    add(snap, tmp_path, 'NeedsGhost.esp', ['Base.esm', 'Ghost.esp'])               # master not active
    add(snap, tmp_path, 'Early.esp', ['Base.esm', 'Late.esp'])                      # master loads later
    add(snap, tmp_path, 'Late.esp', ['Base.esm'])
    snap['ordered'].append((len(snap['ordered']), 'Gone.esp', str(tmp_path / 'Gone.esp')))   # not on disk
    folder = tmp_path / 'Folder.esp'
    folder.mkdir()
    snap['ordered'].append((len(snap['ordered']), 'Folder.esp', str(folder)))       # not a file
    by_name = {f['file']: f for f in inspect_profile(snap)['failures']}
    assert by_name['NeedsGhost.esp']['reason'] == 'masters' and by_name['NeedsGhost.esp']['missing'] == ['Ghost.esp']
    assert by_name['Early.esp']['missing'] == [] and by_name['Early.esp']['later'] == ['Late.esp']
    assert by_name['Gone.esp']['reason'] == 'not_found' and by_name['Folder.esp']['reason'] == 'not_found'
    assert 'Late.esp' not in by_name and 'First.esp' not in by_name


def test_disable_then_rescan_clears_the_failure(tmp_path):
    snap = healthy(tmp_path)
    add(snap, tmp_path, 'NeedsGhost.esp', ['Base.esm', 'Ghost.esp'])
    assert not inspect_profile(snap)['complete']
    snap['ordered'].pop()
    out = inspect_profile(snap)
    assert out['complete'] and out['failures'] == [] and out['records'][0]['winner'] == 'second.esp'


def test_changed_file_is_a_failure_not_a_result(tmp_path, monkeypatch):
    import os
    from fomod_logger_support.core import record_conflicts
    snap = healthy(tmp_path)
    target = Path(snap['ordered'][2][2])
    real = record_conflicts.iter_plugin

    def touching(path, name, **kw):
        yield from real(path, name, **kw)
        if name == 'second.esp' and kw.get('target_keys'):       # a tool rewrites the file after it was read
            os.utime(target, ns=(1_700_000_000_000_000_000,) * 2)
    monkeypatch.setattr(record_conflicts, 'iter_plugin', touching)
    out = inspect_profile(snap)
    assert {f['file']: f['reason'] for f in out['failures']} == {'Second.esp': 'changed'}
    assert not out['complete'] and all(row['winner'] is None for row in out['records'])
    assert all(r.plugin != 'second.esp' for row in out['records'] for r in row['chain'])


def test_many_failures_stay_readable_in_the_dialog(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog, _FAILURE_ROWS
    app, _, qtenv = companion_qt
    snap = healthy(tmp_path)
    for index in range(_FAILURE_ROWS + 25):
        add(snap, tmp_path, f'Need{index:03}.esp', ['Base.esm', 'Ghost.esp'])
    parent = QWidget()
    view = DuplicateDialog(parent, lambda **kw: snap, deep=True)
    view._thread.join(10)
    view._poll()
    assert view.list.count() <= _FAILURE_ROWS + 2 and 'could not be checked' in view.status.text()
    assert 'winner' not in view.status.text().lower() and 'No shared edits' not in view.status.text()
    last = view.list.item(_FAILURE_ROWS).text()
    assert '25 more plugins' in last
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_dialog_lists_failed_file_and_rescan_clears_stale_warning(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    snap = healthy(tmp_path)
    add(snap, tmp_path, 'AMatterOfTime.esp', ['Base.esm', 'Ghost.esp'])
    live = {'state': snap}
    parent = QWidget()
    view = DuplicateDialog(parent, lambda **kw: dict(live['state'], ordered=list(live['state']['ordered'])), deep=True)
    view._thread.join(5)
    view._poll()
    first = view.list.item(0).text()
    assert 'AMatterOfTime.esp' in first and 'master' in first.lower()
    assert view.kind.isEnabled() and view.rescan_button.isVisibleTo(view)
    view.list.setCurrentRow(0)
    text = view.details.toPlainText()
    assert 'Ghost.esp' in text and 'Scan again' in text
    assert not view.show_choice.isVisibleTo(view) and not view.choices.isVisibleTo(view)
    assert 'Last in load order' not in text
    assert 'winner' not in view.status.text().lower() and 'loads last' in view.status.text()
    view.kind.setCurrentIndex(view.kind.findData('failed'))
    assert view.count.text().startswith('1 /')
    # The player disables the mod, then scans again: the warning goes away and the healthy result returns.
    live['state'] = dict(snap, ordered=snap['ordered'][:-1])
    view.rescan()
    assert view.status.text().startswith('Checking') and view.list.count() == 0 and not view.rescan_button.isVisibleTo(view)
    view._thread.join(5)
    view._poll()
    assert 'AMatterOfTime' not in view.status.text() and all('AMatterOfTime' not in view.list.item(i).text()
                                                           for i in range(view.list.count()))
    assert view.kind.currentData() == 'all' and view.list.count() == 1 and 'Second.esp' in view.details.toPlainText()
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_rescan_after_cancel_ignores_the_old_worker(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    snap = healthy(tmp_path)
    view = DuplicateDialog(QWidget(), lambda **kw: dict(snap, ordered=list(snap['ordered'])), deep=True)
    view._thread.join(5)
    old_cancel = view._cancel
    view.rescan()
    assert old_cancel.is_set() and view._cancel is not old_cancel and not view._cancel.is_set()
    view._thread.join(5)
    view._poll()
    assert view.list.count() == 1 and view.rescan_button.isVisibleTo(view)
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def _bad_game_file(tmp_path, with_conflict):
    snap = healthy(tmp_path) if with_conflict else profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif'))])
    snap['base'] = ['skyrim.esm']
    path = tmp_path / 'Skyrim.esm'
    path.write_bytes(b'bad')
    snap['ordered'].insert(0, (-1, 'Skyrim.esm', str(path)))
    return snap


def test_a_damaged_game_file_is_never_counted_as_checked(tmp_path):
    for with_conflict in (False, True):
        out = inspect_profile(_bad_game_file(tmp_path, with_conflict))
        assert not out['complete'] and [f['file'] for f in out['failures']] == ['Skyrim.esm']
        assert out['checked'] == out['total'] - 1
        assert all(row['winner'] is None for row in out['records'])
    ok = profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif'))])
    ok['base'] = ['base.esm']
    out = inspect_profile(ok)
    assert out['complete'] and out['header_only'] == ['Base.esm']      # opened and validated, records not read
    needed = healthy(tmp_path)                                         # here its records are needed and read
    needed['base'] = ['base.esm']
    assert inspect_profile(needed)['header_only'] == []


def test_missing_and_inaccessible_files_are_not_conflated(tmp_path, monkeypatch):
    snap = healthy(tmp_path)
    locked = Path(snap['ordered'][1][2])
    real = Path.stat

    def stat_(self, *args, **kw):
        if self == locked:
            raise PermissionError(13, 'Access is denied')
        return real(self, *args, **kw)
    monkeypatch.setattr(Path, 'stat', stat_)
    snap['ordered'].append((9, 'Gone.esp', str(tmp_path / 'Gone.esp')))
    reasons = {f['file']: f['reason'] for f in inspect_profile(snap)['failures']}
    assert reasons == {'First.esp': 'unreadable', 'Gone.esp': 'not_found'}


def test_incomplete_rows_carry_no_final_value_and_healthy_rows_do(tmp_path):
    good = inspect_profile(healthy(tmp_path))['records'][0]
    assert all('winning_value' in field for field in good['fields'].values())
    snap = healthy(tmp_path)
    add(snap, tmp_path, 'Ghosted.esp', ['Base.esm', 'Ghost.esp'])
    row, = inspect_profile(snap)['records']
    assert row['winner'] is None
    assert all('winning_value' not in field for field in row['fields'].values())
    assert any(field['values'] for field in row['fields'].values())      # what each plugin has is still there


def test_failure_advice_never_tells_the_player_to_disable_reinstall_or_move(companion_qt):
    from fomod_logger_support import i18n
    from fomod_logger_support.viewer.duplicate_dialog import _failure_text
    cases = [{'file': 'A.esp', 'reason': r, 'missing': ['Ghost.esp'], 'later': ['Late.esp']}
             for r in ('not_found', 'unreadable', 'masters', 'changed', 'too_large', 'unsupported')]
    try:
        for language, banned in (('en', ('disable ', 'reinstall', 'move ', 'remove')),
                                 ('ru', ('отключи', 'переустанов', 'перемест', 'удали'))):
            i18n.set_language(language)
            for info in cases:
                for text in _failure_text(info):
                    assert not any(word in text.lower() for word in banned), (language, info['reason'], text)
            todo = _failure_text(cases[-1])[2]
            assert ('requirements' in todo or 'требования' in todo) and 'MO2' in todo
    finally:
        i18n.set_language('en')


def test_unexpected_and_empty_errors_show_generic_text_and_a_retry_works(companion_qt, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.core.record_conflicts import FatalScanError
    from fomod_logger_support.viewer import duplicate_dialog as module
    app, _, qtenv = companion_qt
    snap = healthy(tmp_path)
    real = module.inspect_profile
    failure = {'exc': RuntimeError('')}

    def flaky(*args, **kw):
        if failure['exc']:
            raise failure['exc']
        return real(*args, **kw)
    monkeypatch.setattr(module, 'inspect_profile', flaky)
    view = module.DuplicateDialog(QWidget(), lambda **kw: dict(snap, ordered=list(snap['ordered'])), deep=True)
    view._thread.join(5)
    view._poll()                                           # an empty message used to fall through to pop('data')
    assert 'stopped unexpectedly' in view.status.text() and view.rescan_button.isVisibleTo(view)
    failure['exc'] = RuntimeError('C:/Users/someone/secret/Plugin.esp exploded')
    view.rescan()
    view._thread.join(5)
    view._poll()
    assert 'secret' not in view.status.text() and 'someone' not in view.status.text()
    assert 'stopped unexpectedly' in view.status.text()
    failure['exc'] = FatalScanError('review time limit exceeded')
    view.rescan()
    view._thread.join(5)
    view._poll()
    assert 'time limit' in view.status.text() and view.list.count() == 0
    failure['exc'] = None
    view.rescan()
    view._thread.join(5)
    view._poll()
    assert view.list.count() == 1 and 'stopped' not in view.status.text()
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_non_failure_row_text_makes_no_winner_claim_in_either_language(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support import i18n
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    snap = healthy(tmp_path)
    add(snap, tmp_path, 'Ghosted.esp', ['Base.esm', 'Ghost.esp'])
    try:
        for language in ('en', 'ru'):
            i18n.set_language(language)
            view = DuplicateDialog(QWidget(), lambda **kw: dict(snap, ordered=list(snap['ordered'])), deep=True)
            view._thread.join(5)
            view._poll()
            index = next(i for i, row in enumerate(view._rows) if row['category'] != 'failed')
            view.list.setCurrentRow(index)
            for technical in (False, True):
                view.technical.setChecked(technical)
                text = view.details.toPlainText()
                for claim in ('loads last', 'Last in load order', 'Final ', 'загружается последним', 'Последний в порядке'):
                    assert claim not in text, (language, technical, claim)
            view.close()
    finally:
        i18n.set_language('en')
    app.processEvents()
    assert not qtenv.desktop_windows()


def _game_snapshot(tmp_path, blocks=b''):
    snap = healthy(tmp_path)
    snap['base'] = ['skyrim.esm']
    game = tmp_path / 'Skyrim.esm'
    game.write_bytes(rec(b'TES4', 0, b'') + blocks)
    snap['ordered'].insert(0, (-1, 'Skyrim.esm', str(game)))
    return snap, game


def test_the_game_file_header_check_is_really_bounded(tmp_path, monkeypatch):
    empty = b'GRUP' + struct.pack('<I', 24) + b'STAT' + bytes(12)
    skipped = rec(b'GMST', 0x0123C00E, b'')
    native = Path.open
    for label, blocks in (('plain', b''), ('empty groups', empty * 4096), ('skipped records', skipped * 4096)):
        snap, game = _game_snapshot(tmp_path, blocks)
        counts = []

        class Counting:
            def __init__(self, raw):
                self.raw = raw

            def __enter__(self):
                self.raw.__enter__()
                return self

            def __exit__(self, *args):
                return self.raw.__exit__(*args)

            def __getattr__(self, key):
                return getattr(self.raw, key)

            def read(self, *args):
                data = self.raw.read(*args)
                counts.append(len(data))
                return data

        def observed(path, *args, _game=game, **kw):
            raw = native(path, *args, **kw)
            return Counting(raw) if path == _game else raw
        monkeypatch.setattr(Path, 'open', observed)
        out = inspect_profile(snap)
        monkeypatch.undo()
        assert out['complete'] and out['header_only'] == ['Skyrim.esm'], label
        assert sum(counts) <= 24 and len(counts) <= 2, (label, sum(counts), len(counts))   # the 24-byte header only
        assert out['records_read'] == out['checked'] - 1       # header-only files are counted apart from read ones


def test_a_game_file_replaced_after_its_header_check_is_a_failure_not_a_pass(tmp_path, monkeypatch):
    snap, game = _game_snapshot(tmp_path)
    clean = inspect_profile(snap)
    assert clean['complete'] and clean['records'][0]['winner'] == 'second.esp'      # unchanged control
    native = Path.open
    done, opened = [], []

    def replacing(path, *args, **kw):
        if path.name.lower() == 'first.esp':
            opened.append(1)
            if len(opened) == 2 and not done:          # First.esp's second open comes after Skyrim.esm was probed
                with native(game, 'wb') as handle:
                    handle.write(b'bad')
                done.append(1)
        return native(path, *args, **kw)
    monkeypatch.setattr(Path, 'open', replacing)
    out = inspect_profile(snap)
    assert done and not out['complete'] and out['header_only'] == []
    assert [(f['file'], f['reason']) for f in out['failures']] == [('Skyrim.esm', 'changed')]
    row, = out['records']
    assert row['winner'] is None and all('winning_value' not in f for f in row['fields'].values())


def test_a_game_file_that_disappears_after_its_header_check_is_a_failure(tmp_path, monkeypatch):
    snap, game = _game_snapshot(tmp_path)
    native = Path.open
    done, opened = [], []

    def removing(path, *args, **kw):
        if path.name.lower() == 'first.esp':
            opened.append(1)
            if len(opened) == 2 and not done:
                game.unlink()
                done.append(1)
        return native(path, *args, **kw)
    monkeypatch.setattr(Path, 'open', removing)
    out = inspect_profile(snap)
    assert done and not out['complete'] and out['header_only'] == []
    assert [(f['file'], f['reason']) for f in out['failures']] == [('Skyrim.esm', 'not_found')]


def test_the_load_order_helper_shows_only_when_a_complete_scan_supports_it(companion_qt, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support import i18n
    from fomod_logger_support.viewer import duplicate_dialog as module
    app, _, qtenv = companion_qt
    healthy_snap = healthy(tmp_path)
    broken = healthy(tmp_path)
    add(broken, tmp_path, 'Ghosted.esp', ['Base.esm', 'Ghost.esp'])
    empty = profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif'))])
    live = {'state': broken}
    wording = {'en': 'Select a result to see which plugin loads last', 'ru': None}
    try:
        for language in ('en', 'ru'):
            i18n.set_language(language)
            sentence = i18n.tr('Select a result to see which plugin loads last and which values it changes. A difference may be intentional.')
            if language == 'ru':
                assert sentence != wording['en'] and 'Выберите' in sentence
            view = module.DuplicateDialog(QWidget(), lambda **kw: dict(live['state'], ordered=list(live['state']['ordered'])), deep=True)
            assert not view.intro.isVisibleTo(view)                      # pending scan
            view._thread.join(5)
            view._poll()
            assert not view.intro.isVisibleTo(view) and view.list.count() >= 1       # partial: the status says the opposite
            live['state'] = healthy_snap
            view.rescan()
            assert not view.intro.isVisibleTo(view)                      # pending again
            view._thread.join(5)
            view._poll()
            assert view.intro.isVisibleTo(view) and view.intro.text() == sentence     # healthy retry with a definite result
            assert view.rescan_button.isVisibleTo(view) and view.kind.isEnabled() and view.search.isEnabled()
            live['state'] = empty
            view.rescan()
            view._thread.join(5)
            view._poll()
            assert not view.intro.isVisibleTo(view) and view.list.count() == 0 and not view.kind.isEnabled()     # empty
            real = module.inspect_profile
            monkeypatch.setattr(module, 'inspect_profile', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('')))
            view.rescan()
            view._thread.join(5)
            view._poll()
            assert not view.intro.isVisibleTo(view) and view.rescan_button.isVisibleTo(view)         # failed scan
            monkeypatch.setattr(module, 'inspect_profile', real)
            live['state'] = healthy_snap
            view.rescan()
            view._cancel.set()
            view._thread.join(5)
            view._poll()
            assert not view.intro.isVisibleTo(view)                      # cancelled
            view.rescan()
            view._thread.join(5)
            view._poll()
            assert view.intro.isVisibleTo(view)                          # and back again
            view.close()
            live['state'] = broken
    finally:
        i18n.set_language('en')
    quick = module.DuplicateDialog(QWidget(), lambda: dict(providers=[], record_format_supported=False))
    assert quick.intro.isVisibleTo(quick)                                # Quick is left alone
    quick.close()
    app.processEvents()
    assert not qtenv.desktop_windows()
