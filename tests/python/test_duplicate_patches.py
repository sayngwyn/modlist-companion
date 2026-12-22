import struct

import pytest

from fomod_logger_support.core.duplicate_patches import ScanCancelled, scan


def plugin(masters, ids):
    fields = b''.join(b'MAST' + struct.pack('<H', len(name) + 1) + name.encode() + b'\0' for name in masters)
    def header(kind, size, form=0):
        return struct.pack('<4sIII8s', kind, size, 0, form, b'\0' * 8)
    records = b''.join(header(b'STAT', 0, form) for form in ids)
    return header(b'TES4', len(fields)) + fields + header(b'GRUP', 24 + len(records)) + records


def test_scan_finds_identical_and_conservative_overlap(tmp_path):
    names = ['A', 'B', 'C', 'D', 'E', 'F']
    roots = {name: tmp_path / name for name in names}
    for root in roots.values():
        root.mkdir()
    masters = ['Skyrim.esm', 'QAA.esp', 'QAB.esp']
    data = plugin(masters, [0x01000880])
    (roots['A'] / 'Shared Patch.esp').write_bytes(data)
    (roots['B'] / 'Shared Patch.esp').write_bytes(data)
    (roots['C'] / 'Snow Patch.esp').write_bytes(data)
    (roots['D'] / 'Fog Patch.esp').write_bytes(plugin(masters, [0x01000880, 0x02000881]))
    (roots['E'] / 'Disjoint Patch.esp').write_bytes(plugin(masters, [0x01000999]))
    (roots['F'] / 'Ordinary.esp').write_bytes(plugin(masters, [0x01000880, 0x02000882]))
    origins = {'shared patch.esp': 'B', 'snow patch.esp': 'C', 'fog patch.esp': 'D',
               'disjoint patch.esp': 'E', 'ordinary.esp': 'F'}
    active = list(origins)
    providers = [{'name': name, 'path': str(root), 'origins': origins, 'active': active,
                  'base': ['skyrim.esm'], 'record_format_supported': True} for name, root in roots.items()]
    result = scan(providers)
    assert any({x['mod'] for x in group} == {'A', 'B', 'C'} for group in result['identical'])
    shared = next(x for group in result['identical'] for x in group if x['mod'] == 'A')
    assert shared['status'] == 'shadowed'
    assert {frozenset(x['mod'] for x in pair['files']) for pair in result['overlaps']} == {
        frozenset(('B', 'D')), frozenset(('C', 'D'))}
    assert result['overlaps'][0]['records'][0] == ('qaa.esp', 0x880, 'STAT')
    providers[3]['active'] = []
    assert all('D' not in {x['mod'] for x in pair['files']} for pair in scan(providers)['overlaps'])


def test_dependencies_and_shared_masters_alone_do_not_match(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir(); b.mkdir()
    (a / 'A Patch.esp').write_bytes(plugin(['Skyrim.esm', 'One.esp', 'Two.esp'], [0x01000880]))
    (b / 'B Patch.esp').write_bytes(plugin(['Skyrim.esm', 'One.esp', 'Two.esp', 'A Patch.esp'], [0x01000880]))
    origins = {'a patch.esp': 'a', 'b patch.esp': 'b'}
    providers = [{'name': name, 'path': str(path), 'origins': origins, 'active': list(origins),
                  'base': ['skyrim.esm'], 'record_format_supported': True} for name, path in [('a', a), ('b', b)]]
    assert scan(providers)['overlaps'] == []
    (b / 'B Patch.esp').write_bytes(plugin(['Skyrim.esm', 'One.esp', 'Two.esp'], [0x01000999]))
    assert scan(providers)['overlaps'] == []


def test_cancellation_and_unreadable_record_data(tmp_path):
    (tmp_path / 'Broken Patch.esp').write_bytes(b'not a plugin')
    provider = {'name': 'a', 'path': str(tmp_path), 'origins': {'broken patch.esp': 'a'},
                'active': ['broken patch.esp'], 'record_format_supported': True}
    assert scan([provider])['errors'] == [str(tmp_path / 'Broken Patch.esp')]
    with pytest.raises(ScanCancelled):
        scan([provider], lambda: True)


def test_dialog_reports_results_and_rejects_changed_profile(tmp_path, companion_qt):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog

    app, _, qtenv = companion_qt
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir(); b.mkdir()
    (a / 'same.esp').write_bytes(b'same')
    (b / 'same.esp').write_bytes(b'same')
    origin = {'same.esp': 'b'}
    state = {'profile': 'one', 'record_format_supported': True,
             'providers': [{'name': name, 'path': str(path), 'origins': origin, 'active': ['same.esp']}
                           for name, path in [('a', a), ('b', b)]]}
    parent = QWidget()
    dialog = DuplicateDialog(parent, lambda: state.copy())
    dialog._thread.join(5)
    dialog._poll()
    assert len(dialog._rows) == 1
    assert 'Another copy takes priority' in dialog._row_items[0].text(0)
    assert 'MO2 uses this copy' in dialog._row_items[0].text(0)
    dialog.close()

    dialog = DuplicateDialog(parent, lambda: state.copy())
    dialog._thread.join(5)
    state['profile'] = 'two'
    dialog._poll()
    assert not dialog._rows and not dialog.tree.topLevelItemCount()
    assert 'changed during the scan' in dialog.status.text()
    dialog.close()
    app.processEvents()
    assert not qtenv.desktop_windows()
