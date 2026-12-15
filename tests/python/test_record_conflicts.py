import struct
import zlib
from pathlib import Path

import pytest

from fomod_logger_support.core.record_conflicts import (Limits, ScanCancelled, ScanError,
                                                        compare_records, inspect_profile, iter_plugin)


def sub(sig, data):
    return sig + struct.pack('<H', len(data)) + data


def rec(sig, form, data, flags=0):
    return struct.pack('<4sIII8s', sig, len(data), flags, form, b'\0' * 8) + data


def plugin(path, masters, records):
    head = b''.join(sub(b'MAST', m.encode() + b'\0') for m in masters)
    group = b'GRUP' + struct.pack('<I', 24 + len(records)) + b'STAT' + bytes(12) + records
    path.write_bytes(rec(b'TES4', 0, head) + group)


def stat(edid, model):
    return sub(b'EDID', edid + b'\0') + sub(b'MODL', model + b'\0')


def chain(tmp_path, values):
    records = []
    names = []
    for i, (name, fields) in enumerate(values):
        path = tmp_path / name
        plugin(path, [] if not i else ['Base.esm'], rec(b'STAT', 0x880, fields))
        records.extend(iter_plugin(path))
        names.append(name)
    return compare_records(records, names)[0]


def test_competing_same_disjoint_and_later_combination(tmp_path):
    result = chain(tmp_path, [('Base.esm', stat(b'Rock', b'rock.nif')),
        ('A.esp', stat(b'Round', b'rock.nif')), ('B.esp', stat(b'Square', b'rock.nif')),
        ('C.esp', stat(b'Round', b'light.nif'))])
    assert result['winner'] == 'c.esp'
    assert result['classification'] == 'competing'
    assert result['fields']['EDID']['classification'] == 'competing'
    assert result['fields']['EDID']['winning_value'] == b'Round'
    assert result['fields']['MODL']['winning_value'] == b'light.nif'
    same = chain(tmp_path, [('Base.esm', stat(b'Rock', b'rock.nif')),
        ('A.esp', stat(b'Round', b'rock.nif')), ('B.esp', stat(b'Round', b'rock.nif'))])
    assert same['fields']['EDID']['classification'] == 'same_value'
    separate = chain(tmp_path, [('Base.esm', stat(b'Rock', b'rock.nif')),
        ('A.esp', stat(b'Round', b'rock.nif')), ('B.esp', stat(b'Rock', b'light.nif'))])
    assert separate['classification'] == 'disjoint'
    assert separate['fields']['EDID']['winning_value'] == b'Rock'  # later override forwarded base


def test_missing_partial_unscanned_and_duplicate_are_unknown(tmp_path):
    result = chain(tmp_path, [('Base.esm', stat(b'Rock', b'rock.nif')),
                              ('A.esp', sub(b'EDID', b'Round\0'))])
    assert result['classification'] == 'unknown' and result['partial']
    assert result['fields']['MODL']['classification'] == 'unknown'
    chain_records = result['chain']
    assert compare_records(chain_records, ['Base.esm', 'A.esp'], complete=False)[0]['classification'] == 'unknown'
    assert compare_records(chain_records + chain_records[:1], ['Base.esm', 'A.esp'])[0]['classification'] == 'unknown'
    assert compare_records(chain_records[1:], ['Base.esm', 'A.esp'])[0]['classification'] == 'unknown'


def test_compression_groups_cell_filters_and_master_resolution(tmp_path):
    path = tmp_path / 'A.esp'
    payload = stat(b'Test', b'model.nif')
    compressed = struct.pack('<I', len(payload)) + zlib.compress(payload)
    cell = sub(b'EDID', b'Exterior\0') + sub(b'XCLC', struct.pack('<ii', -4, 21))
    plugin(path, ['Base.esm'], rec(b'STAT', 0x880, compressed, 0x40000) + rec(b'CELL', 0x01000900, cell))
    data = list(iter_plugin(path))
    assert data[0].key == ('base.esm', 0x880, 'STAT') and data[0].fields['MODL'] == b'model.nif'
    assert data[1].key == ('a.esp', 0x900, 'CELL') and data[1].fields['XCLC'] == (-4, 21)
    assert data[1].context[0][1] == b'STAT'
    assert [r.key[2] for r in iter_plugin(path, record_types={'CELL'})] == ['CELL']
    assert len(list(iter_plugin(path, target_keys={data[0].key}))) == 1


def test_malformed_limits_and_cancellation(tmp_path):
    path = tmp_path / 'broken.esp'
    plugin(path, [], rec(b'STAT', 0x880, b'broken', 0x40000))
    with pytest.raises(ScanError):
        list(iter_plugin(path))
    plugin(path, [], rec(b'STAT', 0x880, sub(b'EDID', b'a\0')))
    with pytest.raises(ScanError):
        list(iter_plugin(path, limits=Limits(max_records=0)))
    with pytest.raises(ScanCancelled):
        list(iter_plugin(path, cancelled=lambda: True))
    with pytest.raises(ScanCancelled):
        compare_records(list(iter_plugin(path)), ['broken.esp'], cancelled=lambda: True)
    content = path.read_bytes()
    path.write_bytes(content[:-1])
    with pytest.raises(ScanError):
        list(iter_plugin(path))


def test_repeated_unsupported_and_unknown_fields(tmp_path):
    path = tmp_path / 'base.esm'
    data = stat(b'Rock', b'rock.nif') + sub(b'EDID', b'again\0') + sub(b'FULL', b'localized')
    plugin(path, [], rec(b'STAT', 0x880, data))
    record = list(iter_plugin(path))[0]
    assert record.unknown_fields and 'EDID' not in record.fields
    assert compare_records([record], ['base.esm'])[0]['partial']


def profile(tmp_path, values):
    order = []
    for i, (name, fields) in enumerate(values):
        path = tmp_path / name
        plugin(path, [] if not i else ['Base.esm'], rec(b'STAT', 0x880, fields))
        order.append((i, name, str(path)))
    return dict(ordered=order, base=['base.esm'], providers=[])


def test_profile_reports_forwarded_changes_rollback_and_missing_files(tmp_path):
    snap = profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif')),
                             ('First.esp', stat(b'Stone', b'a.nif')),
                             ('Second.esp', stat(b'Rock', b'b.nif'))])
    row, = inspect_profile(snap)['records']
    assert row['reverted'] == ['EDID'] and not row['combined']
    last = tmp_path / 'Together.esp'
    plugin(last, ['Base.esm'], rec(b'STAT', 0x880, stat(b'Stone', b'b.nif')))
    snap['ordered'].append((3, last.name, str(last)))
    row, = inspect_profile(snap)['records']
    assert row['combined'] and not row['reverted'] and row['winner'] == 'together.esp'
    plugin(last, ['Base.esm'], rec(b'STAT', 0x880, stat(b'Gravel', b'b.nif')))
    row, = inspect_profile(snap)['records']
    assert not row['combined'] and row['classification'] == 'competing'
    last.write_bytes(last.read_bytes()[:-1])
    failed = inspect_profile(snap)
    assert failed['errors'] == ['together.esp'] and not failed['complete']
    row, = failed['records']       # First/Second are still compared, but nothing is claimed about a winner
    assert row['winner'] is None and row['classification'] == 'unknown' and row['incomplete']
    with pytest.raises(ScanCancelled):
        inspect_profile(snap, lambda: True)


def test_profile_detects_shared_cell_from_child_groups_and_remaps_formids(tmp_path):
    snap = {'ordered': [], 'base': []}
    for i, (name, masters, index) in enumerate([('Base.esm', [], 0), ('First.esp', ['Base.esm'], 0),
                                               ('Last.esp', ['First.esp', 'Base.esm'], 1)]):
        path = tmp_path / name
        start = index << 24
        fields = sub(b'NAME', struct.pack('<I', start + 0x888)) + sub(b'DATA', struct.pack('<6f', i, 1, 2, 3, 4, 5))
        obj = rec(b'REFR', start + 0x877, fields)
        cell = rec(b'CELL', 0x810, sub(b'XCLC', struct.pack('<iiI', -5, 77, 0))) if not i else b''
        plugin(path, masters, cell + struct.pack('<4sIII8x', b'GRUP', 24 + len(obj), start + 0x810, 6) + obj)
        snap['ordered'].append((i, name, str(path)))
    out = inspect_profile(snap)
    assert out['cells'] == [{'key': ('base.esm', 0x810, 'CELL'), 'fields': {'XCLC': (-5, 77)},
                             'members': ['first.esp', 'last.esp']}]
    row, = out['records']
    assert row['fields']['NAME']['classification'] == 'unchanged'
    assert row['fields']['DATA']['classification'] == 'competing'
    snap['ordered'].pop(1)
    out = inspect_profile(snap)
    assert out['errors'] == ['last.esp'] and out['failures'][0]['reason'] == 'masters'
    assert out['failures'][0]['missing'] == ['First.esp'] and out['failures'][0]['later'] == []


def test_record_window_filters_and_checks_current_order(tmp_path, companion_qt):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog
    app, _, qtenv = companion_qt
    snap = profile(tmp_path, [('Base.esm', stat(b'Rock', b'a.nif')),
                              ('First.esp', stat(b'Stone', b'a.nif')),
                              ('Second.esp', stat(b'Peak', b'b.nif'))])
    parent = QWidget()
    dialog = DuplicateDialog(parent, lambda **kw: snap.copy(), deep=True)
    dialog._thread.join(5)
    dialog._poll()
    assert dialog.list.count() == 1 and 'Review different values' in dialog.list.item(0).text()
    assert 'Second.esp' in dialog.details.toPlainText()
    dialog.search.setText('absent')
    assert dialog.list.item(0).isHidden()
    dialog.search.setText('stone')
    assert not dialog.list.item(0).isHidden() and 'Peak' in dialog.details.toPlainText()
    dialog.close()
    other = DuplicateDialog(parent, lambda **kw: snap.copy(), deep=True)
    other._thread.join(5)
    snap['ordered'] = snap['ordered'][::-1]
    other._poll()
    assert other.list.count() == 0 and 'changed' in other.status.text()
    other.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_game_record_exceptions_are_narrow(tmp_path):
    path = tmp_path / 'Skyrim.esm'
    records = rec(b'GMST', 0x0123C00E, b'') + rec(b'NPC_', 0x890, sub(b'EDID', b'Example\0'))
    plugin(path, [], records)
    actor, = iter_plugin(path)
    assert actor.key == ('skyrim.esm', 0x890, 'NPC_')
    assert compare_records([actor], [path.name])[0]['classification'] == 'unknown'
    other = tmp_path / 'Other.esm'
    plugin(other, [], records)
    with pytest.raises(ScanError):
        list(iter_plugin(other))


def test_equipment_and_npc_fields_with_remapped_references(tmp_path):
    for signature, payload, expected in [
        (b'WEAP', sub(b'DATA', struct.pack('<IfH', 123, 3.5, 18)) + sub(b'MODL', b'mesh.nif\0'),
         {'DATA.value': 123, 'DATA.weight': 3.5, 'DATA.damage': 18, 'MODL': b'mesh.nif'}),
        (b'ARMO', sub(b'DATA', struct.pack('<If', 77, 6.25)) + sub(b'MOD2', b'body.nif\0'),
         {'DATA.value': 77, 'DATA.weight': 6.25, 'MOD2': b'body.nif'})]:
        path = tmp_path / (signature.decode() + '.esp')
        plugin(path, [], rec(signature, 0x900, payload))
        item, = iter_plugin(path)
        assert item.fields == expected and item.unknown_fields
    one, two = tmp_path / 'one.esp', tmp_path / 'two.esp'
    plugin(one, ['Base.esm', 'Other.esm'], rec(b'NPC_', 0x880, sub(b'RNAM', struct.pack('<I', 0x01000123))))
    plugin(two, ['Other.esm', 'Base.esm'], rec(b'NPC_', 0x01000880, sub(b'RNAM', struct.pack('<I', 0x00000123))))
    first, = iter_plugin(one)
    second, = iter_plugin(two)
    assert first.key == second.key and first.fields['RNAM'] == second.fields['RNAM'] == ('other.esm', 0x123)
    plugin(one, ['Base.esm'], rec(b'NPC_', 0x880, sub(b'RNAM', struct.pack('<I', 0x02000123))))
    first, = iter_plugin(one)
    assert 'RNAM' not in first.fields and first.unknown_fields


def test_leveled_entries_remap_multisets_duplicates_and_invalid_data(tmp_path):
    def entry(level, form, count=1):
        return sub(b'LVLO', struct.pack('<H2xIH2x', level, form, count))
    for kind in (b'LVLI', b'LVLN', b'LVSP'):
        one, two = tmp_path / 'one.esp', tmp_path / 'two.esp'
        first_entries = entry(1, 0x01000123) + entry(10, 0x456, 2) + entry(1, 0x01000123)
        second_entries = entry(1, 0x123) + entry(1, 0x123) + entry(10, 0x01000456, 2)
        plugin(one, ['Base.esm', 'Other.esm'], rec(kind, 0x880, sub(b'LLCT', b'\x03') + first_entries))
        plugin(two, ['Other.esm', 'Base.esm'], rec(kind, 0x01000880, sub(b'LLCT', b'\x03') + second_entries))
        a, = iter_plugin(one)
        b, = iter_plugin(two)
        assert a.fields['LVLO'] == b.fields['LVLO'] and len(a.fields['LVLO']) == 3
        assert a.unknown_fields and b.unknown_fields
        for bad in (sub(b'LLCT', b'\x02') + first_entries,
                    sub(b'LLCT', b'\x03') + first_entries + sub(b'COED', bytes(12)),
                    sub(b'LLCT', b'\x01') + entry(1, 0x03000123),
                    sub(b'LLCT', b'\x01') + sub(b'LVLO', bytes(11))):
            plugin(one, ['Base.esm', 'Other.esm'], rec(kind, 0x880, bad))
            item, = iter_plugin(one)
            assert 'LVLO' not in item.fields and item.unknown_fields


def test_equipment_field_conflicts_and_invalid_values(tmp_path):
    records = []
    for name, damage in [('base.esm', 10), ('a.esp', 12), ('b.esp', 14)]:
        path = tmp_path / name
        plugin(path, [] if name == 'base.esm' else ['base.esm'],
               rec(b'WEAP', 0x880, sub(b'DATA', struct.pack('<IfH', 100, 1.0, damage))))
        records.extend(iter_plugin(path))
    result, = compare_records(records, ['base.esm', 'a.esp', 'b.esp'])
    assert result['fields']['DATA.damage']['classification'] == 'competing'
    assert result['fields']['DATA.weight']['classification'] == 'unchanged'
    assert result['fields']['DATA.damage']['winning_value'] == 14 and result['partial']
    path = tmp_path / 'bad.esp'
    for data in (struct.pack('<IfH', 100, float('nan'), 10), b'broken',
                 struct.pack('<IfH', 100, 1.0, 10)):
        payload = sub(b'DATA', data)
        if len(data) == 10 and data == struct.pack('<IfH', 100, 1.0, 10):
            payload += sub(b'DATA', data)
        plugin(path, [], rec(b'WEAP', 0x880, payload))
        item, = iter_plugin(path)
        assert not any(name.startswith('DATA.') for name in item.fields) and item.unknown_fields


def test_leveled_conflicts_and_missing_evidence(tmp_path):
    def leveled(ids):
        return sub(b'LLCT', bytes([len(ids)])) + b''.join(
            sub(b'LVLO', struct.pack('<H2xIH2x', 1, form, 1)) for form in ids)
    records = []
    for name, ids in [('base.esm', [0x100]), ('a.esp', [0x100, 0x101]),
                      ('b.esp', [0x100, 0x102]), ('c.esp', [0x100, 0x101, 0x102])]:
        path = tmp_path / name
        plugin(path, [] if name == 'base.esm' else ['base.esm'], rec(b'LVLI', 0x880, leveled(ids)))
        records.extend(iter_plugin(path))
    result, = compare_records(records, ['base.esm', 'a.esp', 'b.esp', 'c.esp'])
    assert result['fields']['LVLO']['classification'] == 'competing'
    assert len(result['fields']['LVLO']['winning_value']) == 3 and result['partial']
    path = tmp_path / 'c.esp'
    plugin(path, ['base.esm'], rec(b'LVLI', 0x880, leveled([0x100]) + sub(b'COED', bytes(12))))
    records[-1:] = list(iter_plugin(path))
    result, = compare_records(records, ['base.esm', 'a.esp', 'b.esp', 'c.esp'])
    assert result['fields']['LVLO']['classification'] == 'unknown'
    assert result['fields']['LVLO']['winning_value'] is None
