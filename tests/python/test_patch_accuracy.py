from pathlib import Path

from fomod_logger_support.core.missed_patches import find_missed_patches

I = 'instance'


def option(name, n, *, masters=(), detects=(), selected=False, files=(), plugins=None):
    return {'id': str(n), 'name': name, 'selected': selected, 'enabled': True,
            'plugins': [f'patch{n}.esp'] if plugins is None else plugins,
            'masters': list(masters), 'detects': list(detects), 'files': list(files)}


def event(name, options, *, instance=I, group='SelectAny', ident=None):
    return {'event_id': ident or name, 'instance': {'id': instance}, 'mod': {'name': name},
            'source': {}, 'installer': {'name': 'FOMOD Logger Native Installer'},
            'steps': [{'id': 's', 'name': 'Patches', 'visible': True, 'groups': [
                {'id': 'g', 'name': 'Patches', 'type': group, 'options': options}]}]}


def order(*active, mods=()):
    return {'instance_id': I, 'active_plugins': list(active), 'base_plugins': ['Skyrim.esm'],
            'mods': list(mods)}


def names(items):
    return [item['label'] for item in items]


def test_name_only_is_suggestion_and_review_applies():
    e = event('Hub', [option('Embers XD Torch', 1, plugins=[]),
                      option('Kittytail Embers XD Torch', 2, plugins=[])])
    result = find_missed_patches([e], order('Embers XD.esp'))
    assert result['missed'] == []
    assert names(result['suggestions']) == ['Embers XD Torch', 'Kittytail Embers XD Torch']
    assert {x['confidence_reason'] for x in result['suggestions']} == {'name'}
    result = find_missed_patches([e], order('Embers XD.esp'),
                                 [{'event_id': 'Hub', 'option_id': '1', 'state': 'dismissed'}])
    assert names(result['suggestions']) == ['Kittytail Embers XD Torch']


def test_shared_hub_masters_and_specific_detection():
    rows = [option(label, n, masters=['Lumina.esp']) for n, label in enumerate(['Paintings', 'Banners', 'Torches'])]
    rows += [option('Specific', 4, masters=['Lumina.esp', 'Other.esp']),
             option('Detected', 5, masters=['Lumina.esp'], detects=['Special.esp'])]
    result = find_missed_patches([event('Hub', rows)], order('Lumina.esp', 'Other.esp', 'Special.esp'))
    assert names(result['suggestions']) == ['Banners', 'Paintings', 'Torches']
    assert {x['confidence_reason'] for x in result['suggestions']} == {'shared'}
    assert set(names(result['missed'])) == {'Specific', 'Detected'}


def test_exclusive_none_same_evidence_and_dismissal_still_ambiguous():
    rows = [option('None', 0, selected=True, plugins=[]), option('Variant A', 1, detects=['Target.esp']),
            option('Variant B', 2, detects=['Target.esp']), option('Different', 3, detects=['Other.esp'])]
    e = event('Hub', rows, group='SelectExactlyOne')
    result = find_missed_patches([e], order('Target.esp', 'Other.esp'),
                                 [{'event_id': 'Hub', 'option_id': '1', 'state': 'dismissed'}])
    assert names(result['suggestions']) == ['Variant B']
    assert result['suggestions'][0]['confidence_reason'] == 'variant'
    assert names(result['missed']) == ['Different']
    rows[0]['selected'] = False
    rows[1]['selected'] = True
    assert find_missed_patches([e], order('Target.esp', 'Other.esp'))['missed'] == []


def provider_case(tmp_path):
    root = tmp_path / 'provider'
    root.mkdir()
    (root / 'component.bin').write_bytes(b'x')
    f = {'kind': 'file', 'source': 'torch.bin', 'destination': 'component.bin'}
    provider = event('Embers', [option('Torch Addon', 0, selected=True, files=[f], plugins=[])])
    hub = event('Hub', [option('Embers Torch Addon', 1, plugins=[])])
    snapshot = order('Embers.esp', mods=['Embers'])
    snapshot.update(plugin_origins={'Embers.esp': 'Embers'}, mod_roots={'Embers': str(root)})
    return provider, hub, snapshot, f


def test_unique_native_selection_and_file_strengthens_name(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    result = find_missed_patches(iter([p, h]), o)
    assert names(result['missed']) == ['Embers Torch Addon']
    assert result['suggestions'] == []
    (Path(o['mod_roots']['Embers']) / 'component.bin').unlink()
    assert names(find_missed_patches([p, h], o)['suggestions']) == ['Embers Torch Addon']


def test_scans_cross_instance_shared_destination_and_traversal_are_unknown(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    p['source']['reconstructed'] = True
    assert find_missed_patches([p, h], o)['suggestions']
    p['source'].clear()
    p['instance']['id'] = 'another'
    assert find_missed_patches(iter([p, h]), o)['suggestions']
    p['instance']['id'] = I
    p['steps'][0]['groups'][0]['options'].append(option('Other', 2, files=[dict(f)], plugins=[]))
    assert find_missed_patches([p, h], o)['suggestions']
    p['steps'][0]['groups'][0]['options'].pop()
    f['destination'] = '../component.bin'
    assert find_missed_patches([p, h], o)['suggestions']


def test_distinct_false_positive_matches_are_not_promoted(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    h['steps'][0]['groups'][0]['options'].append(option('Embers Torch Addon Other Author', 2, plugins=[]))
    r = find_missed_patches([p, h], o)
    assert r['missed'] == [] and len(r['suggestions']) == 2


def test_specific_active_disabled_hidden_and_large_list():
    rows = [option('Real', 0, detects=['Target.esp']), option('Already', 1, detects=['Target.esp'])]
    rows[1]['plugins'] = ['activepatch.esp']
    e = event('Hub', rows)
    o = order('Target.esp', 'activepatch.esp', *(f'Other{i}.esp' for i in range(3000)))
    assert names(find_missed_patches([e], o)['missed']) == ['Real']
    o['active_plugins'].remove('Target.esp')
    o['unchecked_plugins'] = ['Target.esp']
    assert find_missed_patches([e], o)['missed'][0]['state'] == 'needs-disabled'
    e['steps'][0]['visible'] = False
    assert find_missed_patches([e], order('Target.esp'))['missed'][0]['kind'] == 'detects'
    rows[0]['detects'] = []
    rows[0]['masters'] = ['Target.esp']
    assert 'Real' not in names(find_missed_patches([e], order('Target.esp'))['missed'])



def test_two_exclusive_name_variants_are_suggestions():
    rows = [option('Embers XD Torch', 0, plugins=[]), option("Kittytail Embers XD Torch", 1, plugins=[])]
    r = find_missed_patches([event('Hub', rows, group='SelectAtMostOne')], order('Embers XD.esp'))
    assert r['missed'] == [] and len(r['suggestions']) == 2
    assert {x['confidence_reason'] for x in r['suggestions']} == {'variant'}


def test_folder_and_conditional_shared_destination_cannot_prove_component(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    p['automatic_installs'] = [{'id': 'auto', 'installed': True, 'plugins': [], 'detects': [],
                                'files': [{'kind': 'folder', 'source': 'alternative', 'destination': ''}]}]
    assert find_missed_patches([p, h], o)['suggestions']


def test_provider_absence_and_disabled_mod_never_prove_component(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    assert find_missed_patches([h], o)['suggestions']
    o['mods'] = []
    assert find_missed_patches([p, h], o)['suggestions']


def test_name_only_disabled_candidate_stays_out_of_alerts():
    row = option('Village textures', 1, plugins=['patch.esp'])
    del row['masters']
    o = order('Village.esp')
    o['unchecked_plugins'] = ['patch.esp']
    r = find_missed_patches([event('Hub', [row])], o)
    assert r['missed'] == []
    assert r['suggestions'][0]['state'] == 'missing'
    assert r['suggestions'][0]['disabled'][0]['plugin'] == 'patch.esp'


def test_rooted_windows_destination_is_not_component_proof(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    f['destination'] = r'\component.bin'
    assert find_missed_patches([p, h], o)['suggestions']


def test_uncertain_keys_include_dismissed_and_already_active_candidates():
    rows = [option('Village textures', 1, plugins=[]), option('Village extra', 2, plugins=['present.esp'])]
    del rows[1]['masters']
    r = find_missed_patches([event('Hub', rows)], order('Village.esp', 'present.esp'),
                            [{'event_id': 'Hub', 'option_id': '1', 'state': 'dismissed'}])
    assert r['suggestions'] == []
    assert r['uncertain_keys'] == {('Hub', '1'), ('Hub', '2')}


def test_component_verified_only_with_unambiguous_native_proof(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    r = find_missed_patches([p, h], o)
    assert r['missed'][0]['component_verified'] is True
    assert ('Hub', '1') not in r['uncertain_keys']
    p['source'].update(reconstructed=True, reconstruction_notes=["picks come from FOMOD Plus's saved choices"])
    p['installer']['name'] = 'Modlist Companion (reconstructed from archive)'
    r = find_missed_patches([p, h], o)
    assert r['suggestions'] and 'component_verified' not in r['suggestions'][0]
    assert ('Hub', '1') in r['uncertain_keys']


def test_required_file_overlap_prevents_false_component_proof(tmp_path):
    p, h, o, f = provider_case(tmp_path)
    p['required_files'] = {'files': [dict(f)]}
    assert find_missed_patches([p, h], o)['suggestions']


def test_repeated_candidates_share_file_check_and_keep_explicit_match(tmp_path, monkeypatch):
    from fomod_logger_support.core import missed_patches as detector
    p, h, o, f = provider_case(tmp_path)
    h['steps'][0]['groups'][0]['options'] = [option(f'Embers Torch Addon {i}', i, plugins=[])
                                             for i in range(1000)]
    h['steps'][0]['groups'][0]['options'].append(option('Explicit', 1001, detects=['Embers.esp']))
    calls = []
    real = detector._safe_file
    def checked(root, destination):
        calls.append((root, destination))
        return real(root, destination)
    monkeypatch.setattr(detector, '_safe_file', checked)
    r = find_missed_patches([p, h], o)
    assert len(calls) == 1
    assert len(r['suggestions']) == 1000
    assert names(r['missed']) == ['Explicit']


def test_plus_only_promotes_an_explicit_live_pick_with_its_unique_file(tmp_path):
    provider, hub, snapshot, _ = provider_case(tmp_path)
    provider["installer"]["name"] = "Modlist Companion (reconstructed from archive)"
    picked = provider["steps"][0]["groups"][0]["options"][0]
    picked["id"] = "step:0/group:0/option:0"
    src = provider["source"]
    src["reconstructed"] = True
    def result():
        return find_missed_patches([provider, hub], snapshot)
    assert result()["suggestions"]
    src["plus_explicit_ids"] = ["step:0/group:0/option:1"]
    assert result()["suggestions"]  # inferred or forced
    src["plus_explicit_ids"] = [picked["id"]]
    assert result()["missed"][0]["component_verified"]
    src["scanned"] = True
    assert result()["suggestions"]
    src.pop("scanned")
    (Path(snapshot["mod_roots"]["Embers"]) / "component.bin").unlink()
    assert result()["suggestions"]


def test_same_label_on_hidden_alternative_page_cannot_trigger_a_second_patch():
    # ERM: a base choice hides one of two pages, but both mention the same snow patch.
    snow = 'Simplicity of Snow.esp'
    visible = option('Snow patch', 1, masters=[snow])
    hidden = option('Snow patch', 2, detects=[snow])
    e = event('Hub', [visible])
    step = event('Hub', [hidden])['steps'][0]
    step.update(id='other', visible=False)
    e['steps'].append(step)
    for chosen in (False, True):
        visible['selected'] = chosen
        if chosen:
            visible.pop('masters')  # native and Plus only read masters for skipped options
        r = find_missed_patches([e], order(snow))
        assert [i['option_id'] for i in r['missed']] == ([] if chosen else ['1'])
        assert [(i['option_id'], i['confidence_reason']) for i in r['suggestions']] == [('2', 'variant')]
    # A distinct, explicitly detected option can still become available on reinstall.
    hidden['name'] = 'Different patch'
    assert names(find_missed_patches([e], order(snow))['missed']) == ['Different patch']
