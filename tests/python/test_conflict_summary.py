from fomod_logger_support import i18n
from fomod_logger_support.core.record_conflicts import Record, compare_records
from fomod_logger_support.viewer.conflict_summary import summarize


NAMES = {'base.esm': 'Base.esm', 'a.esp': 'A.esp', 'b.esp': 'B.esp', 'c.esp': 'C.esp'}
KEY = ('base.esm', 0x123, 'STAT')


def row(*values, partial=False):
    names = list(NAMES)[:len(values)]
    records = [Record(name, KEY, fields, partial) for name, fields in zip(names, values)]
    result, = compare_records(records, names)
    result['combined'] = False
    result['reverted'] = [field for field, detail in result['fields'].items()
                          if detail['classification'] != 'unknown' and detail['edits']
                          and detail['winning_value'] == detail['baseline']]
    return result


def test_competing_and_restored_changes_use_actual_winner():
    item = row({'EDID': b'base'}, {'EDID': b'one'}, {'EDID': b'two'}, {'EDID': b'one'})
    summary = summarize(item, NAMES)
    assert summary['title'] == 'Review different values' and summary['review']
    assert summary['changes'] == [('EDID', 'b.esp', b'two', b'one')]
    assert 'C.esp' in summary['reason']
    item = row({'EDID': b'base'}, {'EDID': b'one'}, {'EDID': b'base'})
    summary = summarize(item, NAMES)
    assert summary['title'] == 'Review restored values'
    assert summary['changes'] == [('EDID', 'a.esp', b'one', b'base')]


def test_incomplete_or_ambiguous_never_invents_earlier_changes():
    item = row({'EDID': b'base'}, {'EDID': b'one'}, {})
    summary = summarize(item, NAMES)
    assert summary['review'] and not summary['changes'] and 'B.esp' not in summary['reason']
    item = row({'EDID': b'base'}, {'EDID': b'one'}, {'EDID': b'two'}, partial=True)
    summary = summarize(item, NAMES)
    assert summary['review'] and 'Some parts could not be compared.' in summary['reason']
    assert summary['changes'] == [('EDID', 'a.esp', b'one', b'two')]
    item['chain'].append(item['chain'][-1])
    summary = summarize(item, NAMES)
    assert summary['review'] and summary['changes'] == [] and 'B.esp' not in summary['reason']
    item = row({'EDID': b'base'}, {'EDID': b'one'}, {'EDID': b'two'})
    item['baseline'] = None
    assert summarize(item, NAMES)['title'] == 'Review incomplete comparison'


def test_matching_disjoint_combined_and_no_competition():
    same = row({'EDID': b'base'}, {'EDID': b'one'}, {'EDID': b'one'})
    assert summarize(same, NAMES)['title'] == 'Matching changes'
    disjoint = row({'EDID': b'base', 'MODL': b'base'}, {'EDID': b'one', 'MODL': b'base'},
                   {'EDID': b'one', 'MODL': b'two'})
    assert summarize(disjoint, NAMES)['title'] == 'Different parts changed'
    disjoint['combined'] = True
    assert summarize(disjoint, NAMES)['title'] == 'Changes carried forward'
    plain = row({'EDID': b'base'}, {'EDID': b'base'}, {'EDID': b'base'})
    summary = summarize(plain, NAMES)
    assert summary['title'] == 'No competing changes found' and not summary['review']
    assert 'B.esp' in summary['reason'] and summary['changes'] == []


def test_none_is_a_real_value_and_translation_uses_literals():
    item = row({'RNAM': ('base.esm', 1)}, {'RNAM': ('base.esm', 2)}, {'RNAM': None})
    result = summarize(item, NAMES)
    assert result['changes'] == [('RNAM', 'a.esp', ('base.esm', 2), None)]
    i18n.set_language('ru')
    i18n.use_translations(lambda source, context, form: 'translated' if source == 'Review different values' else None)
    try:
        assert summarize(item, NAMES)['title'] == 'translated'
    finally:
        i18n.use_translations(None)
        i18n.set_language('en')
