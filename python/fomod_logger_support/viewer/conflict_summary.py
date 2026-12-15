"""Plain-language summaries for the selected fields in a record comparison."""
from __future__ import annotations

from ..i18n import tr, trf


def summarize(row: dict, names: dict[str, str]) -> dict:
    """Summarize one inspect_profile/compare_records row without interpreting intent.

    `changes` contains (field, earlier plugin, earlier value, last value) only
    for known fields. Raw values are left intact for the caller to display.
    """
    chain = row.get('chain', [])
    plugins = [record.plugin for record in chain]
    winner = row.get('winner') or ''
    status = row.get('classification', 'unknown')
    ambiguous = (status == 'unknown' or not row.get('baseline') or not chain
                 or len(plugins) != len(set(plugins)) or plugins[-1] != winner)
    partial = bool(row.get('partial'))
    changes = []
    reverted = bool(row.get('reverted'))
    if not ambiguous and (status == 'competing' or reverted):
        for field, info in row.get('fields', {}).items():
            if info.get('classification') == 'unknown':
                continue
            values = info.get('values', [])
            # Presence matters: None can itself be a known, valid reference.
            if len(values) != len(chain) or not values or values[-1][0] != winner:
                continue
            last = values[-1][1]
            baseline = info['baseline']
            for plugin, value in values[:-1]:
                if plugin != row['baseline'] and value != baseline and value != last:
                    changes.append((field, plugin, value, last))

    if ambiguous:
        return {'title': tr('Review incomplete comparison'),
                'reason': tr('There isn’t enough information to tell which changes take effect.'),
                'review': True, 'changes': []}

    plugin = names.get(winner, winner)
    if status == 'competing':
        title = tr('Review different values')
        reason = trf('{plugin} loads last and replaces an earlier value.', plugin=plugin)
    elif reverted:
        title = tr('Review restored values')
        reason = trf('{plugin} loads last and restores an original value.', plugin=plugin)
    elif row.get('combined'):
        title = tr('Changes carried forward')
        reason = trf('{plugin} loads last and keeps changes from several plugins in the fields checked.', plugin=plugin)
    elif status == 'same_value':
        title = tr('Matching changes')
        reason = trf('{plugin} loads last. The plugins agree on the changes shown.', plugin=plugin)
    elif status == 'disjoint':
        title = tr('Different parts changed')
        reason = trf('{plugin} loads last. These plugins changed different fields.', plugin=plugin)
    else:
        title = tr('No competing changes found')
        reason = trf('{plugin} loads last. No competing edits were found in the fields checked.', plugin=plugin)
    if partial:
        reason += ' ' + tr('Some parts could not be compared.')
    return {'title': title, 'reason': reason,
            'review': partial or status == 'competing' or reverted, 'changes': changes}
