"""Reader-facing conflict review behaviour. Use the hidden gallery Qt fixture."""
from pathlib import Path

import pytest

from test_record_conflicts import profile, stat


def test_review_modes_and_empty_states(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    state = profile(tmp_path, [('Base.esm', stat(b'Original', b'old.nif')),
                               ('Earlier.esp', stat(b'White', b'old.nif')),
                               ('Last.esp', stat(b'Gray', b'old.nif'))])
    parent = QWidget()
    view = DuplicateDialog(parent, lambda **kw: state, deep=True)
    view._thread.join(4)
    view._poll()
    assert view._quick is None and view.list.count() == 1
    text = view.details.toPlainText()
    assert 'Last.esp loads last' in text and 'Gray' in text and 'Earlier.esp' in text
    assert 'EDID' not in text and 'STAT' not in text
    view.technical.click()
    assert 'EDID' in view.details.toPlainText() and 'Original' in view.details.toPlainText()
    view.technical.click()
    view.kind.setCurrentIndex(view.kind.findData('changes'))
    assert view.count.text() == '1 / 1'
    view.kind.setCurrentIndex(view.kind.findData('places'))
    assert view.count.text() == '0 / 1' and not view.show_choice.isEnabled()
    assert 'Clear the search' in view.details.toPlainText()
    view.kind.setCurrentIndex(0)
    assert view.details.toPlainText() == text
    view.close()
    state['ordered'].pop()
    empty = DuplicateDialog(parent, lambda **kw: state, deep=True)
    empty._thread.join(4)
    empty._poll()
    assert 'No shared edits' in empty.status.text() and not empty.technical.isEnabled()
    assert not empty.show_choice.isEnabled()
    empty.close()
    Path(state['ordered'][1][2]).write_bytes(b'invalid')
    error = DuplicateDialog(parent, lambda **kw: state, deep=True)
    error._thread.join(4)
    error._poll()
    assert 'earlier.esp' in error.status.text().lower() or 'earlier.esp' in error.list.item(0).text().lower()
    assert 'No shared edits' not in error.status.text() and error.rescan_button.isVisibleTo(error)
    error.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


@pytest.mark.parametrize('domain, expected', [('skyrimspecialedition', True), ('fallout4', False), ('', False)])
def test_cross_patches_direct_entry_is_cheap_and_game_specific(companion_qt, tmp_path, domain, expected):
    from PyQt6.QtWidgets import QPushButton
    from fomod_logger_support.core import EventStore
    app, Window, qtenv = companion_qt
    db = tmp_path / 'events.sqlite3'
    with EventStore(db):
        pass
    called = []
    window = Window(db, game=lambda: {'nexus_domain': domain}, duplicate_snapshot=lambda **kw: called.append(kw))
    window.refresh(force=True)
    def direct():
        return [w for i in range(window.cross_list.count()) if isinstance(w := window.cross_list.itemAt(i).widget(), QPushButton)
                and w.objectName() == 'reviewPluginConflicts']
    assert bool(direct()) == expected and not called
    window.history_action.setChecked(True)
    assert not direct() and not called
    window.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_same_length_lists_show_actual_differences(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.core.record_conflicts import Record, compare_records
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    state = profile(tmp_path, [('Base.esm', stat(b'Base', b'b.nif')),
                               ('Earlier.esp', stat(b'B', b'b.nif')),
                               ('Last.esp', stat(b'C', b'b.nif'))])
    parent = QWidget()
    view = DuplicateDialog(parent, lambda **kw: state, deep=True)
    view._thread.join(4)
    key = ('base.esm', 321, 'LVLI')
    names = ['base.esm', 'earlier.esp', 'last.esp']
    common = (1, ('base.esm', 10), 1)
    records = [Record(name, key, {'LVLO': (common, (4, ('base.esm', n), 1))}, True)
               for name, n in zip(names, [11, 12, 13])]
    row, = compare_records(records, names)
    row.update(combined=False, reverted=[])
    view._result = {'data': {'records': [row], 'cells': [], 'errors': [], 'limited': False}}
    view._poll()
    text = view.details.toPlainText()
    assert 'Only in final list (Last.esp)' in text and '00000D' in text
    assert 'Only in earlier list (Earlier.esp)' in text and '00000C' in text
    assert '00000A' not in text
    view.technical.click()
    assert '00000A' in view.details.toPlainText() and 'Only in final list' in view.details.toPlainText()
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_disabled_copy_is_distinct_from_a_shadowed_file(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    providers = []
    for name in ['One', 'Two']:
        folder = tmp_path / name
        folder.mkdir()
        (folder / 'Shared.esp').write_bytes(b'Same plugin')
        providers.append(dict(name=name, path=str(folder), active=[], origins={'shared.esp': 'Two'}))
    parent = QWidget()
    view = DuplicateDialog(parent, lambda: dict(providers=providers, record_format_supported=False))
    view._thread.join(4)
    view._poll()
    text = view._row_items[0].text(0)
    assert 'Plugin disabled' in text and 'Another copy takes priority' in text
    assert 'MO2 uses this copy' not in text and not view.show_choice.isEnabled()
    assert 'not supported' in view.status.text() and 'SHA-256' not in text
    view.technical.click()
    assert 'SHA-256' in view._row_items[0].text(0)
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()
