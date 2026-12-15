import json
from copy import deepcopy
import zipfile
from dataclasses import replace

import pytest

from fomod_logger_support.plus.jobs import RebuildJob, run_job
from fomod_logger_support.core.storage import EventStore, EventValidationError, validate_event
from fomod_logger_support.core.export_choices import build_choices_file
from fomod_logger_support.core.file_origin import sources_of
from fomod_logger_support.core.import_choices import _own_keys

RECORDS = [
    {"steps": [{"name": "Main", "groups": [{"name": "Choice", "plugins": ["Shared"], "deselected": []}]}]},
    {"steps": [{"name": "Main", "groups": [{"name": "Choice", "plugins": ["Blue"], "deselected": []}]}]},
    {"steps": [{"name": "Grass", "groups": [{"name": "Height", "plugins": ["Tall", "Windy"], "deselected": []}]}]},
]


def job(saved, name='Fixture'):
    return RebuildJob('a'*64, 'Test', name, '', 0, 'replacement.zip', saved, 'digest',
                      '2026-12-14T12:00:00Z', 'scan')


def test_scanned_plus_records_are_original_labels_not_archive_claims():
    for record in RECORDS:
        result = run_job(job(json.dumps(record)))
        assert result.mode == 'names-only'
        assert result.event['source']['saved_plus_record'] == record
        assert result.event['steps'] == []
        assert sources_of(result.event) == []
        assert build_choices_file([result.event])['mods'] == []


def test_old_scan_is_safely_projected_without_changing_stored_evidence(tmp_path, installation_event):
    event = deepcopy(installation_event)
    event['source'].update(scanned=True, reconstructed=True)
    event['steps'][0]['groups'][0]['options'][0]['files'] = [
        {'source':'blue.txt', 'destination':'revised.txt', 'resolved':'revised.txt', 'priority':0, 'kind':'file'}]
    with EventStore(tmp_path / 'events.sqlite3') as store:
        store.ingest(event)
        actual = store.event(event['event_id'])
        assert actual['steps'] == []
        assert 'saved_plus_record' not in actual['source']
        assert sources_of(actual) == []
        assert build_choices_file([actual])['mods'] == []
        raw = json.loads(store._connection.execute('SELECT raw_json FROM events').fetchone()[0])
        assert raw == event


def test_observed_installer_event_is_unchanged(tmp_path, installation_event):
    with EventStore(tmp_path / 'events.sqlite3') as store:
        store.ingest(installation_event)
        actual = store.event(installation_event['event_id'])
        assert actual['steps'] == installation_event['steps']
        assert len(build_choices_file([actual])['mods']) == 1


def test_invalid_saved_plus_record_is_rejected(installation_event):
    installation_event['source']['saved_plus_record'] = {'steps': [{'groups': [{'plugins': 'wrong'}]}]}
    with pytest.raises(EventValidationError, match='saved_plus_record'):
        validate_event(installation_event)


@pytest.mark.parametrize(('options', 'saved_name', 'expected'), [
    (['Shared', 'Shared'], 'Shared', 'names-only'),
    (['Tall', 'Short'], 'Windy', 'names-only'),
    (['Tall', 'Short'], 'Tall', 'rebuilt'),
])
def test_observed_plus_install_uses_only_unambiguous_labels(tmp_path, options, saved_name, expected):
    archive = tmp_path / 'fixture.zip'
    plugins = ''.join(f'<plugin name="{name}"><files><file source="{n}.txt" destination="{n}.txt"/></files></plugin>'
                      for n, name in enumerate(options))
    xml = ('<config><moduleName>Fixture</moduleName><installSteps><installStep name="Main">'
           '<optionalFileGroups><group name="Choice" type="SelectAny"><plugins>' + plugins +
           '</plugins></group></optionalFileGroups></installStep></installSteps></config>')
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('fomod/ModuleConfig.xml', xml)
        z.writestr('0.txt', 'zero')
        z.writestr('1.txt', 'one')
    record = {'steps': [{'name':'Main', 'groups':[{'name':'Choice', 'plugins':[saved_name], 'deselected':[]}]}]}
    result = run_job(replace(job(json.dumps(record)), kind='install', archive_path=str(archive)))
    assert result.mode == expected
    if expected == 'names-only':
        assert result.event['source']['saved_plus_record'] == record
        assert result.event['steps'] == []
        assert result.warnings
    else:
        assert any(o['selected'] for step in result.event['steps'] for group in step['groups'] for o in group['options'])


def test_old_live_duplicate_stays_unverified_after_projection(tmp_path, installation_event):
    event = deepcopy(installation_event)
    event['source']['reconstructed'] = True
    options = event['steps'][0]['groups'][0]['options']
    duplicate = dict(options[0], id='step:0/group:0/option:1', selected=False)
    options.append(duplicate)
    with EventStore(tmp_path / 'events.sqlite3') as store:
        store.ingest(event)
        actual = store.event(event['event_id'])
        assert actual['steps'] == []
        assert actual['source']['unverified_plus'] is True
        assert build_choices_file([actual])['mods'] == []


def test_viewer_shows_saved_labels_without_option_checks(companion_qt, tmp_path):
    _app, window_type, qtenv = companion_qt
    event = run_job(job(json.dumps(RECORDS[2]))).event
    database = tmp_path / 'events.sqlite3'
    with EventStore(database) as store:
        store.ingest(event)
    window = window_type(database)
    window.refresh()
    window._toggle_all()
    items = list(window._items())
    texts = [item.text(0) for item in items]
    assert 'Tall' in texts and 'Windy' in texts
    assert not any(text.startswith(('✓', '○')) for text in texts)
    assert any('archive used at install is unknown' in text and
               'cannot be matched to options or files' in text for text in texts)
    assert any(item.text(1) == 'Saved as selected' for item in items)
    window.close()
    window.deleteLater()
    assert not qtenv.desktop_windows()


def test_unverified_scans_are_not_own_previous_choices(tmp_path):
    event = run_job(job(json.dumps(RECORDS[0]))).event
    with EventStore(tmp_path / 'events.sqlite3') as store:
        store.ingest(event)
        assert _own_keys(store, event['instance']['id']) == (set(), set())
