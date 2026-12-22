"""The duplicate patch check's sections and the mods a player leaves out of it."""
from __future__ import annotations

import json
import os
import struct

import pytest

from fomod_logger_support.core import duplicate_exclusions as exclusions
from fomod_logger_support.core.duplicate_patches import ScanCancelled, scan


def make(tmp_path, mods, origins, active=None, order=None):
    """Snapshot providers for ``{mod: {file: bytes}}``; ``origins`` maps a file name to MO2's winning mod."""
    lowered = {name.casefold(): winner for name, winner in origins.items()}
    active = [name.casefold() for name in (origins if active is None else active)]
    providers = []
    for mod in order or sorted(mods, key=str.casefold):
        folder = tmp_path / mod
        folder.mkdir(exist_ok=True)
        for name, data in mods[mod].items():
            (folder / name).write_bytes(data)
        providers.append({'name': mod, 'path': str(folder), 'origins': lowered, 'active': active, 'base': ['skyrim.esm'],
                          'record_format_supported': True})
    return providers


def pairs(rows):
    return [tuple((item['mod'], item['file']) for item in row['files']) for row in rows]


def test_same_name_copies_are_overwritten_copies_and_not_matches(tmp_path):
    providers = make(tmp_path, {'Source': {'Shared.esp': b'x'}, 'Output': {'SHARED.ESP': b'x'}},
                     {'shared.esp': 'Output'})
    result = scan(providers)
    assert result['priority'] == [] and result['other'] == []
    [row] = result['copies']
    assert (row['winner'], row['listed'], row['active'], row['content']) == ('Output', True, True, 'same')
    assert [item['mod'] for item in row['files']] == ['Output', 'Source']      # the winner first


def test_modified_bytes_are_never_called_identical(tmp_path):
    providers = make(tmp_path, {'Source': {'Shared.esp': b'before'}, 'Output': {'Shared.esp': b'after'}},
                     {'shared.esp': 'Output'})
    result = scan(providers)
    assert result['copies'] == result['priority'] == result['other'] == result['identical'] == []


def test_identical_copies_under_a_different_winner(tmp_path):
    providers = make(tmp_path, {'A': {'S.esp': b'old'}, 'B': {'S.esp': b'old'}, 'C': {'S.esp': b'new'}}, {'s.esp': 'C'})
    [row] = scan(providers)['copies']
    assert (row['winner'], row['listed'], row['content']) == ('C', False, 'different')
    assert [item['status'] for item in row['files']] == ['shadowed', 'shadowed']


@pytest.mark.parametrize('origin', ['', 'data', 'Somewhere Else'])
def test_unknown_priority_is_not_called_harmless(tmp_path, origin):
    providers = make(tmp_path, {'A': {'S.esp': b'x'}, 'B': {'S.esp': b'x'}}, {'s.esp': origin})
    result = scan(providers)
    assert result['copies'] == [] and result['priority'] == []
    [row] = result['other']
    assert row['why'] == 'unknown' and [item['status'] for item in row['files']] == ['unknown', 'unknown']


def test_overwrite_is_a_known_winner(tmp_path):
    providers = make(tmp_path, {'A': {'S.esp': b'x'}, 'B': {'S.esp': b'x'}}, {'s.esp': 'Overwrite'})
    result = scan(providers)
    [row] = result['copies']
    assert (row['winner'], row['listed'], row['content']) == ('Overwrite', False, 'unread')
    assert result['other'] == []


def test_two_names_in_use_are_the_first_section(tmp_path):
    providers = make(tmp_path, {'A': {'One.esp': b'x'}, 'B': {'Two.esp': b'x'}}, {'one.esp': 'A', 'two.esp': 'B'})
    result = scan(providers)
    assert pairs(result['priority']) == [(('A', 'One.esp'), ('B', 'Two.esp'))]
    assert result['other'] == result['copies'] == []


def test_disabled_and_overwritten_names_stay_apart(tmp_path):
    providers = make(tmp_path, {'A': {'One.esp': b'x'}, 'B': {'Two.esp': b'x'}, 'C': {'Three.esp': b'x'},
                                'D': {'Three.esp': b'y'}},
                     {'one.esp': 'A', 'two.esp': 'B', 'three.esp': 'D'}, active=['one.esp', 'three.esp'])
    result = scan(providers)
    assert result['priority'] == []
    assert sorted(row['why'] for row in result['other']) == ['disabled', 'overwritten']


def test_mixed_group_lists_every_name_once_and_no_pair_explosion(tmp_path):
    mods = {'A': {'One.esp': b'x', 'Also.esp': b'x'}, 'B': {'Two.esp': b'x'}, 'C': {'Three.esp': b'x'},
            'D': {'One.esp': b'x'}, 'E': {'Off.esp': b'x'}}
    origins = {'one.esp': 'A', 'also.esp': 'A', 'two.esp': 'B', 'three.esp': 'C', 'off.esp': 'E'}
    result = scan(make(tmp_path, mods, origins, active=['one.esp', 'also.esp', 'two.esp', 'three.esp']))
    shown = {item['file'] for row in result['priority'] for item in row['files']}
    assert shown == {'One.esp', 'Also.esp', 'Two.esp', 'Three.esp'}
    assert len(result['priority']) <= 3
    assert all(len({item['mod'] for item in row['files']}) == 2 for row in result['priority'])
    assert [row['why'] for row in result['other']] == ['disabled']
    assert [row['file'] for row in result['copies']] == ['One.esp']


def test_two_identical_plugins_of_one_mod_that_both_load_are_reported(tmp_path):
    providers = make(tmp_path, {'A': {'One.esp': b'x', 'Two.esp': b'x'}}, {'one.esp': 'A', 'two.esp': 'A'})
    result = scan(providers)
    assert pairs(result['priority']) == [(('A', 'One.esp'), ('A', 'Two.esp'))]
    assert result['priority'][0]['why'] == 'both' and result['other'] == result['copies'] == []


def test_one_mod_stays_reported_when_another_mod_has_an_overwritten_copy(tmp_path):
    mods = {'A': {'One.esp': b'x', 'Two.esp': b'x'}, 'B': {'Two.esp': b'x'}}
    result = scan(make(tmp_path, mods, {'one.esp': 'A', 'two.esp': 'A'}))
    assert pairs(result['priority']) == [(('A', 'One.esp'), ('A', 'Two.esp'))] and result['other'] == []
    [row] = result['copies']
    assert (row['file'], row['winner'], [item['mod'] for item in row['files']]) == ('Two.esp', 'A', ['A', 'B'])
    without_b = scan(make(tmp_path, mods, {'one.esp': 'A', 'two.esp': 'A'}), excluded=['B'])
    assert len(without_b['priority']) == 1 and without_b['copies'] == []
    assert scan(make(tmp_path, mods, {'one.esp': 'A', 'two.esp': 'A'}), excluded=['A'])['priority'] == []


@pytest.mark.parametrize('origins, active', [
    ({'one.esp': 'A', 'two.esp': 'A'}, ['one.esp']),                 # one of the two is off
    ({'one.esp': 'A', 'two.esp': 'A'}, []),                          # both are off
    ({'one.esp': 'A', 'two.esp': ''}, ['one.esp', 'two.esp']),       # MO2 gives no answer for one
    ({'one.esp': 'A', 'two.esp': 'Overwrite'}, ['one.esp', 'two.esp'])])  # one is overwritten
def test_one_mod_adds_nothing_unless_both_names_load(tmp_path, origins, active):
    result = scan(make(tmp_path, {'A': {'One.esp': b'x', 'Two.esp': b'x'}}, origins, active=active))
    assert result['priority'] == result['other'] == result['copies'] == []


def test_one_file_is_never_a_duplicate(tmp_path):
    result = scan(make(tmp_path, {'A': {'One.esp': b'x'}}, {'one.esp': 'A'}))
    assert result['priority'] == result['other'] == result['copies'] == result['identical'] == []


def test_many_names_of_one_mod_give_fewer_rows_than_names(tmp_path):
    names = [f'N{n:03}.esp' for n in range(40)]
    result = scan(make(tmp_path, {'A': {name: b'x' for name in names}}, {name.lower(): 'A' for name in names}))
    assert len(result['priority']) == 39
    assert {item['file'] for row in result['priority'] for item in row['files']} == set(names)


def test_one_mods_loading_names_and_another_mods_disabled_copy(tmp_path):
    mods = {'A': {'One.esp': b'x', 'Two.esp': b'x'}, 'B': {'Three.esp': b'x'}}
    origins = {'one.esp': 'A', 'two.esp': 'A', 'three.esp': 'B'}
    result = scan(make(tmp_path, mods, origins, active=['one.esp', 'two.esp']))
    assert pairs(result['priority']) == [(('A', 'One.esp'), ('A', 'Two.esp'))]
    assert [row['why'] for row in result['other']] == ['disabled']


def test_order_does_not_depend_on_how_mo2_lists_mods(tmp_path):
    mods = {m: {f'{m}{n}.esp': bytes([n]) for n in range(4)} for m in ('alpha', 'Beta', 'gamma')}
    origins = {name: mod for mod, files in mods.items() for name in files}
    one = scan(make(tmp_path, mods, origins))
    two = scan(make(tmp_path, mods, origins, order=['gamma', 'alpha', 'Beta']))
    assert pairs(one['priority']) == pairs(two['priority']) and len(one['priority']) == 8


def test_five_hundred_copies_do_not_crowd_out_real_matches(tmp_path):
    def patch(forms):
        masters = ['Skyrim.esm', 'QAA.esp', 'QAB.esp']
        fields = b''.join(b'MAST' + struct.pack('<H', len(n) + 1) + n.encode() + b'\0' for n in masters)
        head = lambda kind, size, form=0: struct.pack('<4sIII8s', kind, size, 0, form, b'\0' * 8)
        records = b''.join(head(b'STAT', 0, form) for form in forms)
        return head(b'TES4', len(fields)) + fields + head(b'GRUP', 24 + len(records)) + records

    many = {f'Copy {n:03}.esp': b'%d' % n for n in range(600)}
    mods = {'A': dict(many), 'B': dict(many), 'C': {'One.esp': b'same'}, 'D': {'Two.esp': b'same'},
            'E': {'Snow Patch.esp': patch([0x01000880])}, 'F': {'Fog Patch.esp': patch([0x01000880, 0x02000881])}}
    origins = {name: 'B' for name in many}
    origins.update({'one.esp': 'C', 'two.esp': 'D', 'snow patch.esp': 'E', 'fog patch.esp': 'F'})
    result = scan(make(tmp_path, mods, origins))
    assert len(result['copies']) == 600 and len(result['priority']) == 1 and len(result['overlaps']) == 1
    assert result['other'] == []


def test_hundreds_of_providers_of_one_file_stay_one_row(tmp_path):
    mods = {f'M{n:03}': {'S.esp': b'x', f'N{n:03}.esp': b'x'} for n in range(300)}
    origins = {f'n{n:03}.esp': f'M{n:03}' for n in range(300)}
    origins['s.esp'] = 'M299'
    result = scan(make(tmp_path, mods, origins))
    assert len(result['copies']) == 1 and len(result['copies'][0]['files']) == 300
    assert len(result['priority']) == 300      # 301 names, fewer rows than names


def test_excluding_a_mod_removes_its_results_without_inventing_a_winner(tmp_path):
    mods = {'Source': {'S.esp': b'x'}, 'Output': {'S.esp': b'x'}, 'Other': {'T.esp': b'x'}}
    providers = make(tmp_path, mods, {'s.esp': 'Output', 't.esp': 'Other'})
    assert len(scan(providers)['priority']) == 1
    result = scan(providers, excluded=['output'])
    assert result['copies'] == [] and result['priority'] == []
    [row] = result['other']                     # Source's copy is still overwritten, by the mod left out
    assert row['why'] == 'overwritten' and {item['mod'] for item in row['files']} == {'Source', 'Other'}
    assert not result['all_excluded']
    assert scan(providers, excluded=['Output', 'Source', 'Other'])['all_excluded']


def test_excluded_winner_keeps_the_copy_statement_true(tmp_path):
    mods = {'A': {'S.esp': b'x'}, 'B': {'S.esp': b'x'}, 'C': {'S.esp': b'x'}}
    [row] = scan(make(tmp_path, mods, {'s.esp': 'C'}), excluded=['C'])['copies']
    assert (row['winner'], row['listed'], row['content']) == ('C', False, 'same')


def test_an_excluded_mod_reports_no_read_errors(tmp_path):
    providers = make(tmp_path, {'A': {'S.esp': b'x'}}, {'s.esp': 'A'})
    providers.append(dict(providers[0], name='Gone', path=str(tmp_path / 'missing')))
    assert scan(providers)['errors'] and not scan(providers, excluded=['gone'])['errors']


def test_cancel_with_exclusions(tmp_path):
    providers = make(tmp_path, {'A': {'S.esp': b'x'}}, {'s.esp': 'A'})
    with pytest.raises(ScanCancelled):
        scan(providers, lambda: True, excluded=['A'])


# --- the saved list -------------------------------------------------------------------------------------------------

def test_exclusions_are_per_instance_and_profile_and_persist(tmp_path):
    path = tmp_path / exclusions.FILE_NAME
    first = exclusions.profile_key('i1', r'C:\x\profiles\Default')
    assert first == 'i1/default' and exclusions.profile_key('i1', '') is None and exclusions.profile_key('', 'x') is None
    assert exclusions.excluded(path, first) == ([], exclusions.OK)
    exclusions.change(path, first, add=('Zeta', 'alpha'))
    exclusions.change(path, first, add=('ALPHA',))
    assert exclusions.excluded(path, first)[0] == ['ALPHA', 'Zeta']
    for other in (exclusions.profile_key('i1', 'Second'), exclusions.profile_key('i2', 'Default')):
        assert exclusions.excluded(path, other)[0] == []
    exclusions.change(path, first, remove=('alpha', 'zeta'))
    assert exclusions.excluded(path, first)[0] == []
    assert json.loads(path.read_text(encoding='utf-8'))['profiles'] == {}


@pytest.mark.parametrize('content', [b'', b'{', b'[]', b'{"version": 1}', b'{"version": 1, "profiles": []}',
                                     b'{"version": 1, "profiles": {"k": "A"}}',
                                     b'{"version": 1, "profiles": {"k": [1]}}', b'\xff\xfe'])
def test_a_damaged_list_excludes_nothing_and_is_kept(tmp_path, content):
    path = tmp_path / exclusions.FILE_NAME
    path.write_bytes(content)
    assert exclusions.excluded(path, 'k') == ([], exclusions.DAMAGED)
    exclusions.change(path, 'k', add=('A',))
    assert exclusions.excluded(path, 'k') == (['A'], exclusions.OK)
    assert (tmp_path / 'duplicate_exclusions.damaged-1.json').read_bytes() == content


def test_a_newer_or_unreadable_list_is_left_alone(tmp_path):
    path = tmp_path / exclusions.FILE_NAME
    path.write_text('{"version": 2, "profiles": {"k": ["A"]}}', encoding='utf-8')
    before = path.read_bytes()
    assert exclusions.excluded(path, 'k') == ([], exclusions.BLOCKED)
    with pytest.raises(exclusions.ExclusionError):
        exclusions.change(path, 'k', add=('B',))
    assert path.read_bytes() == before
    folder = tmp_path / 'folder'
    (folder / exclusions.FILE_NAME).mkdir(parents=True)       # a folder where the file should be: cannot be opened
    assert exclusions.excluded(folder / exclusions.FILE_NAME, 'k')[1] == exclusions.BLOCKED
    with pytest.raises(exclusions.ExclusionError):
        exclusions.change(folder / exclusions.FILE_NAME, 'k', add=('B',))


def test_a_failed_save_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / exclusions.FILE_NAME
    exclusions.change(path, 'k', add=('A',))
    before = path.read_bytes()
    monkeypatch.setattr(os, 'replace', lambda *a: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(exclusions.ExclusionError):
        exclusions.change(path, 'k', add=('B',))
    assert path.read_bytes() == before


# --- the window -----------------------------------------------------------------------------------------------------

@pytest.fixture
def window(companion_qt, tmp_path):
    """A duplicate check over three mods: one overwritten copy, one pair in use, and a data folder for exclusions."""
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog

    app, _, qtenv = companion_qt
    mods = {'Source': {'S.esp': b'x'}, 'Output': {'S.esp': b'x'}, 'Other': {'T.esp': b'x'}}
    providers = make(tmp_path, mods, {'s.esp': 'Output', 't.esp': 'Other'})
    state = {'instance_id': 'i' * 64, 'profile': str(tmp_path / 'profiles' / 'Default'), 'providers': providers,
             'installed': ['Source', 'Output', 'Other', 'Switched Off'], 'record_format_supported': True}
    parent = QWidget()
    parent._database = tmp_path / 'data' / 'fomod_logger.sqlite3'
    opened = []

    def finish(view):
        view._thread.join(10)
        view._poll()
        return view

    def open_view():
        view = DuplicateDialog(parent, lambda: dict(state))
        opened.append(view)
        return finish(view)

    yield open_view, finish, state, parent._database.parent / exclusions.FILE_NAME
    for view in opened:
        view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def headings(view):
    return [view.tree.topLevelItem(n).text(0) for n in range(view.tree.topLevelItemCount())]


def test_sections_and_wording(window):
    open_view, *_ = window
    view = open_view()
    assert headings(view) == ['Identical plugins that can load together (1)', 'Overwritten copies (1)']
    assert view.tree.topLevelItem(0).isExpanded() and not view.tree.topLevelItem(1).isExpanded()
    in_use, copies = (item.text(0) for item in view._row_items)
    assert 'Both plugins are enabled and their files are identical. Check whether you need both.' in in_use
    assert 'MO2 uses the copy from Output. The other copy won’t load separately.' in copies
    assert view.status.text().startswith('Matches to check: 1.')
    assert view._current_row() == 0 and view.exclude_button.isEnabled() and view.manage_button.isEnabled()
    view.tree.setCurrentItem(view.tree.topLevelItem(0))             # a heading is not a result
    assert view._current_row() == -1 and not view.exclude_button.isEnabled() and not view.show_first.isEnabled()


def test_a_one_mod_result_never_speaks_of_two_mods(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog

    app, _, qtenv = companion_qt
    mods = {'Pack': {'One.esp': b'x', 'Two.esp': b'x'}, 'C': {'C.esp': b'y'}, 'D': {'D.esp': b'y'}}
    providers = make(tmp_path, mods, {'one.esp': 'Pack', 'two.esp': 'Pack', 'c.esp': 'C', 'd.esp': 'D'})
    state = {'instance_id': 'i' * 64, 'profile': str(tmp_path / 'profiles' / 'Default'), 'providers': providers,
             'installed': list(mods), 'record_format_supported': True}
    shown = []

    class Parent(QWidget):
        _database = tmp_path / 'data' / 'fomod_logger.sqlite3'
        snapshot = type('S', (), {'events': [{'event_id': 'e1', 'mod': {'name': 'Pack'},
                                             'instance': {'id': 'i' * 64}}]})()

        def navigate(self, event_id):
            shown.append(event_id)
            return True

    parent = Parent()
    view = DuplicateDialog(parent, lambda: dict(state))
    view._thread.join(10)
    view._poll()
    assert 'Check what else a mod provides before removing it.' in view.intro.text()
    own = next(i for i, row in enumerate(view._rows) if 'One.esp' in row['overview'])
    two = next(i for i, row in enumerate(view._rows) if 'C.esp' in row['overview'])
    view.tree.setCurrentItem(view._row_items[two])
    assert view.show_first.text() == 'Show first mod' and not view.show_second.isHidden()
    view.tree.setCurrentItem(view._row_items[own])
    assert view.show_first.text() == 'Show mod' and view.show_second.isHidden()
    assert view.exclude_button.toolTip() == 'Leave this mod out of this check only.'
    view._choose_exclusion()
    ask = view._exclude_dialog
    assert [ask.mods.item(n).text() for n in range(ask.mods.count())] == ['Pack']
    assert ask.mods.accessibleName() == 'Mod to leave out:'
    ask.accept()
    view._thread.join(10)
    view._poll()
    assert view._excluded == ['Pack'] and not any('One.esp' in row['overview'] for row in view._rows)
    assert view._restore(['Pack']) is None
    view.rescan()
    view._thread.join(10)
    view._poll()
    view.tree.setCurrentItem(view._row_items[next(i for i, r in enumerate(view._rows) if 'One.esp' in r['overview'])])
    view.show_first.click()
    assert shown == ['e1']
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()


def test_exclude_persists_and_restores(window):
    open_view, finish, state, path = window
    view = open_view()
    view._exclude('Other')
    finish(view)
    assert headings(view) == ['Overwritten copies (1)']
    assert view.status.text() == ('Nothing to check in this quick scan. Identical copies that MO2 overwrites are listed '
                                  'under Overwritten copies. 1 mod is excluded from this check.')
    assert view.manage_button.text() == 'Manage exclusions… (1)'
    again = open_view()                                             # a new window, as after a restart
    assert again._excluded == ['Other'] and headings(again) == ['Overwritten copies (1)']
    assert again._restore(['Other']) is None
    again.rescan()
    finish(again)
    assert headings(again)[0].startswith('Identical plugins that can load together')
    assert again.manage_button.text() == 'Manage exclusions…'


def test_excluding_everything_says_so_and_can_be_undone(window):
    open_view, finish, state, path = window
    view = open_view()
    for name in ('Source', 'Output', 'Other'):
        view._exclude(name)
        finish(view)
    assert not view._rows and not headings(view)
    assert view.status.text().startswith('Every enabled mod with plugins is excluded from this check.')
    assert '3 mods are excluded from this check.' in view.status.text()
    assert view.manage_button.isEnabled() and not view.exclude_button.isEnabled()


def test_a_profile_switch_excludes_nothing_and_has_its_own_list(window):
    open_view, finish, state, path = window
    view = open_view()
    state['profile'] = state['profile'].replace('Default', 'Second')
    view._exclude('Other')
    assert not path.exists() and 'Nothing was excluded' in view.status.text()
    assert 'Nothing was restored' in view._restore(['Other'])
    view.rescan()
    finish(view)
    view._exclude('Other')
    finish(view)
    state['profile'] = state['profile'].replace('Second', 'Default')
    assert open_view()._excluded == []


def test_a_failed_save_is_reported(window, monkeypatch):
    open_view, finish, state, path = window
    view = open_view()

    def refuse(*args, **kwargs):
        raise exclusions.ExclusionError('no')

    monkeypatch.setattr(exclusions, 'change', refuse)
    view._exclude('Other')
    assert view.status.text() == 'The exclusion could not be saved. Nothing changed.' and view._excluded == []
    assert view._restore(['Other']) == 'The list could not be saved. Nothing was restored.'


def test_a_damaged_list_shows_everything_and_says_so(window):
    open_view, finish, state, path = window
    path.parent.mkdir(parents=True)
    path.write_text('nonsense', encoding='utf-8')
    view = open_view()
    assert len(view._rows) == 2
    assert 'The exclusion list could not be read, so nothing is excluded.' in view.status.text()


def test_the_dialogs_name_the_mod_the_profile_and_missing_mods(window):
    open_view, finish, state, path = window
    view = open_view()
    view._choose_exclusion()
    ask = view._exclude_dialog
    assert [ask.mods.item(n).text() for n in range(ask.mods.count())] == ['Output', 'Other']
    assert ask.accept_button.text() == 'Exclude “Output”'
    ask.mods.setCurrentRow(1)
    assert ask.accept_button.text() == 'Exclude “Other”'
    ask.reject()
    assert view._excluded == []
    view._choose_exclusion()
    view._exclude_dialog.mods.setCurrentRow(1)
    view._exclude_dialog.accept()
    finish(view)
    assert view._excluded == ['Other']
    key = exclusions.profile_key(state['instance_id'], state['profile'])
    exclusions.change(path, key, add=('Switched Off', 'Renamed Away'))
    view.rescan()
    finish(view)
    view._manage_exclusions()
    manage = view._manage_dialog
    assert [manage.mods.item(n).text() for n in range(manage.mods.count())] == [
        'Other', 'Renamed Away (not installed under this name)', 'Switched Off (not enabled in this profile)']
    manage.mods.setCurrentRow(0)
    manage.restore()
    manage.reject()
    finish(view)
    assert view._excluded == ['Renamed Away', 'Switched Off']


def test_truncated_sections_say_so(companion_qt, tmp_path):
    from PyQt6.QtWidgets import QWidget
    from fomod_logger_support.viewer.duplicate_dialog import DuplicateDialog

    app, _, qtenv = companion_qt
    many = {f'Copy {n:03}.esp': b'%d' % n for n in range(501)}
    providers = make(tmp_path, {'A': dict(many), 'B': dict(many), 'C': {'One.esp': b'z'}, 'D': {'Two.esp': b'z'}},
                     {**{name: 'B' for name in many}, 'one.esp': 'C', 'two.esp': 'D'})
    view = DuplicateDialog(QWidget(), lambda: {'providers': providers, 'record_format_supported': True})
    view._thread.join(10)
    view._poll()
    assert headings(view) == ['Identical plugins that can load together (1)',
                              'Overwritten copies (first 500 of 501)']
    assert 'Only the first 500 results in each section are shown.' in view.status.text()
    assert view.exclude_button.isHidden() and view.manage_button.isHidden()      # no data folder, no list
    view.close()
    app.processEvents()
    assert not qtenv.desktop_windows()
