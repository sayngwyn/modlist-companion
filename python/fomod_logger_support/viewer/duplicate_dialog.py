"""Explicit, cancellable plugin-file review; MO2 is only accessed by the caller."""
from __future__ import annotations

from collections import Counter

import threading
from typing import Any, Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout)

from ..core import EventStore
from ..core.patch_choices import PatchChoiceIndex
from ..core.duplicate_patches import ScanCancelled, scan
from ..core.record_conflicts import ScanCancelled as ReviewCancelled, inspect_profile
from ..i18n import tr, trf
from .conflict_summary import summarize


def _signature(snapshot: dict) -> tuple:
    # MO2's origin and enabled-plugin maps are shared across all providers.
    # Compare them once, rather than once for every installed mod.
    providers = snapshot['providers']
    first = providers[0] if providers else {}
    return (snapshot.get('instance_id'), snapshot.get('profile'), snapshot.get('record_format_supported'),
            snapshot.get('archives'), snapshot.get('ordered'), snapshot.get('base'), first.get('origins'), first.get('active'), first.get('base'),
            [(mod['name'], mod['path']) for mod in providers])


def _choices_for(database, stamp, plugins, cancelled):
    """Read only the current installs of the winning providers in these results."""
    if not database or not plugins or not stamp.get('instance_id') or not stamp.get('archives'):
        return {}
    first = (stamp['providers'] or [{}])[0]
    instance = stamp['instance_id']
    by_mod: dict[str, set[str]] = {}
    for plugin in plugins:
        key = plugin.casefold()
        mod = first['origins'].get(key)
        if key in first['active'] and stamp['archives'].get(mod):
            by_mod.setdefault(mod, set()).add(plugin)
    links = {}
    if not by_mod:
        return links
    with EventStore(database) as store:
        for mod, files in by_mod.items():
            if cancelled():
                raise ReviewCancelled()
            event = store.newest_for_mod(instance, mod)
            if not event or event.get('hidden') or event.get('removed_at'):
                continue
            index = PatchChoiceIndex([event])
            for plugin in sorted(files):
                answer = index.lookup(instance, mod, plugin, stamp['archives'][mod])
                found = []
                for candidate in answer['candidates']:
                    if candidate['kind'] != 'option' or candidate['overwritten'] or not candidate['option_id']:
                        continue
                    found.append(dict(candidate, plugin=plugin, mod=mod, flags=answer['flags'],
                                      ambiguous=answer['status'] == 'ambiguous'))
                if found:
                    links[plugin.casefold()] = found
    return links


def _result_plugins(result, deep, stamp):
    if deep:
        wanted = {record.plugin for row in result['records'] for record in row['chain']}
        wanted.update(p for cell in result['cells'] for p in cell['members'])
        return {n for _, n, _ in stamp['ordered'] if n.casefold() in wanted}
    files = [item for group in result['identical'] for item in group]
    files.extend(item for row in result['overlaps'] for item in row['files'])
    return {item['file'] for item in files if item['active'] and item['status'] == 'winning'}


class DuplicateDialog(QDialog):
    def __init__(self, parent, snapshot: Callable[..., dict | None], *, deep=False):
        super().__init__(parent)
        self._deep = deep
        self._quick = parent if deep and isinstance(parent, DuplicateDialog) else None
        self._viewer: Any = getattr(parent, '_viewer', parent) if deep else parent
        self._database = getattr(self._viewer, '_database', None)
        self._attribution: dict[str, list] = {}
        self.setWindowTitle(tr('Review plugin conflicts') if deep else tr('Check for duplicate patches'))
        self.resize(770, 570)
        self._snapshot = snapshot
        self._cancel = threading.Event()
        self._result: dict[str, Any] = {}
        self._rows: list[dict] = []
        self._requested_key = None
        self._stamp: dict | None = None
        layout = QVBoxLayout(self)
        if deep:
            self.resize(860, 700)
            note = QLabel(tr('Select a result to see which plugin loads last and which values it changes. A difference may be intentional.'))
        else:
            note = QLabel(tr('This scan looks for identical plugin files and patches that edit the same record. Keep both mods installed until you know what else they provide.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.status = QLabel(tr('Checking active plugins and their load order…') if deep else tr('Checking installed plugins…'))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        if deep:
            filters = QHBoxLayout()
            self.kind = QComboBox()
            self.kind.setAccessibleName(tr('Filter by result'))
            self.kind.setEnabled(False)
            for key, label in [('all', tr('All results')), ('changes', tr('Different or restored values')),
                               ('unknown', tr('Incomplete comparisons')), ('places', tr('Shared locations'))]:
                self.kind.addItem(label, key)
            filters.addWidget(self.kind)
            self.search = QLineEdit()
            self.search.setPlaceholderText(tr('Search plugins, choices, values or IDs'))
            self.search.setClearButtonEnabled(True)
            self.search.setEnabled(False)
            self.search.textChanged.connect(self._filter)
            self.kind.currentIndexChanged.connect(lambda: self._filter(self.search.text()))
            filters.addWidget(self.search, 1)
            self.count = QLabel()
            filters.addWidget(self.count)
            layout.addLayout(filters)
        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.setSpacing(4)
        layout.addWidget(self.list, 1)
        self.technical = QCheckBox(tr('Show technical details'))
        self.technical.setEnabled(False)
        self.technical.toggled.connect(self._show_details)
        if deep:
            self.details = QPlainTextEdit()
            self.details.setAccessibleName(tr('Comparison details'))
            self.details.setReadOnly(True)
            layout.addWidget(self.details, 1)
        links = QHBoxLayout()
        links.addWidget(QLabel(tr('Installer choice')))
        self.choices = QComboBox()
        self.choices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.choices.setMinimumContentsLength(18)
        self.choices.setAccessibleName(tr('Recorded installer choices'))
        self.show_choice = QPushButton(tr('Show installer choice'))
        self.show_choice.clicked.connect(self._show_choice)
        links.addWidget(self.choices, 1)
        links.addWidget(self.show_choice)
        layout.addLayout(links)
        self.choice_note = QLabel()
        self.choice_note.setWordWrap(True)
        self.choice_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.choice_note)
        self.choices.currentIndexChanged.connect(self._explain_choice)
        controls = QHBoxLayout()
        controls.addWidget(self.technical)
        self.show_first = QPushButton(tr('Show first mod'))
        self.show_second = QPushButton(tr('Show second mod'))
        self.show_first.clicked.connect(lambda: self._show_mod(0))
        self.show_second.clicked.connect(lambda: self._show_mod(1))
        self.list.currentRowChanged.connect(self._selection_changed)
        self._selection_changed(-1)
        self.show_first.setVisible(not deep)
        self.show_second.setVisible(not deep)
        self.inspect_button = QPushButton(tr('Review plugin conflicts…'))
        self.inspect_button.clicked.connect(self._open_records)
        self.inspect_button.hide()
        self.inspect_button.setEnabled(False)
        layout.addWidget(self.inspect_button)
        controls.addWidget(self.show_first)
        controls.addWidget(self.show_second)
        controls.addStretch(1)
        self.stop_button = QPushButton(tr('Cancel scan'))
        self.stop_button.clicked.connect(self._cancel.set)
        controls.addWidget(self.stop_button)
        close = QPushButton(tr('Close'))
        close.clicked.connect(self.close)
        controls.addWidget(close)
        layout.addLayout(controls)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)
        try:
            self._stamp = snapshot(deep=True) if deep else snapshot()
            if self._stamp is None:
                raise ValueError('MO2 list unavailable')
            self.inspect_button.setVisible(not deep and bool(self._stamp.get('can_inspect')))
            initial = self._stamp
            database = self._database
            def work():
                try:
                    data = (inspect_profile(initial, self._cancel.is_set) if deep
                            else scan(initial['providers'], self._cancel.is_set))
                    try:
                        plugins = _result_plugins(data, deep, initial)
                        data['links'] = _choices_for(database, initial, plugins, self._cancel.is_set)
                    except ReviewCancelled:
                        raise
                    except Exception:
                        # Preserve independent plugin results if the installation history is unavailable.
                        data['link_error'] = True
                    self._result = {'data': data}
                except (ScanCancelled, ReviewCancelled):
                    self._result = {'cancelled': True}
                except Exception as exc:
                    self._result = {'error': str(exc)}
            self._thread = threading.Thread(target=work, daemon=True)
            self._thread.start()
            self._timer.start()
        except Exception:
            self.status.setText(tr('The current MO2 profile could not be read. Try again after MO2 finishes refreshing.'))
            self.stop_button.setEnabled(False)

    def _selection_changed(self, row: int):
        self.choices.clear()
        options = self._rows[row].get('links', []) if row >= 0 else []
        for title, link in options:
            path = ' › '.join(p for p in (link['step'], link['group'], link['option']) if p)
            self.choices.addItem(f"{link['plugin']} · {path}", link)
            self.choices.setItemData(self.choices.count() - 1, title, Qt.ItemDataRole.ToolTipRole)
        if not options:
            self.choices.addItem(tr('Installer history unavailable.') if getattr(self, '_link_error', False)
                                 else tr('No matching installer choice recorded.'))
        self.choices.setEnabled(bool(options))
        self.show_choice.setEnabled(bool(options))
        self.technical.setEnabled(row >= 0)
        if self._deep:
            self._show_details()
            return
        self.show_first.setEnabled(row >= 0)
        self.show_second.setEnabled(row >= 0)

    def _show_details(self):
        if not self._deep:
            key = 'technical' if self.technical.isChecked() else 'overview'
            for index, row in enumerate(self._rows):
                self.list.item(index).setText(row[key])
            return
        index = self.list.currentRow()
        if index < 0:
            self.details.clear()
            return
        row = self._rows[index]
        text = row['overview']
        if self.technical.isChecked():
            text += '\n\n' + row['text']
        self.details.setPlainText(text)
        self.details.verticalScrollBar().setValue(0)

    def _explain_choice(self):
        link = self.choices.currentData()
        notes = []
        self.choices.setToolTip(self.choices.currentData(Qt.ItemDataRole.ToolTipRole) or '')
        if link:
            if 'reconstructed' in link['flags']:
                notes.append(tr('Companion rebuilt this match from the archive and saved choices.'))
            if link['ambiguous'] or link['evidence'] != 'exact_file':
                notes.append(tr('This option may have supplied the plugin. Check the installer before changing it.'))
            else:
                notes.append(tr('This choice lists the plugin’s file path. Opening it only shows your saved selection.'))
        if link and self.choices.fontMetrics().horizontalAdvance(self.choices.currentText()) > self.choices.width() - 38:
            notes.insert(0, self.choices.currentText() + '\n')
        self.choice_note.setText(' '.join(notes))
        self.choice_note.setVisible(bool(notes))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, 'choice_note'):
            self._explain_choice()

    def _poll(self):
        if not self._result:
            return
        self._timer.stop()
        self.stop_button.hide()
        if self._cancel.is_set() or self._result.get('cancelled'):
            self.status.setText(tr('Scan cancelled.'))
            return
        if self._result.get('error'):
            self.status.setText(tr('The scan stopped before it could verify the results. Wait for MO2 to finish refreshing and try again.') + ' ' + self._result['error'])
            return
        try:
            current = self._snapshot(deep=True) if self._deep else self._snapshot()
        except Exception:
            current = None
        if current is None or self._stamp is None or _signature(current) != _signature(self._stamp):
            self.status.setText(tr('The profile or enabled mods changed during the scan. Close this window and scan again.'))
            return
        self.inspect_button.setEnabled(True)
        result = self._result.pop('data')
        self._attribution = result.get('links', {})
        self._link_error = result.get('link_error', False)
        if self._deep:
            self._records(result)
            return
        truncated = False
        for group in result['identical']:
            # A group can contain more than two providers; expose every pair for navigation.
            for index, first in enumerate(group):
                for second in group[index + 1:]:
                    if first['mod'].casefold() != second['mod'].casefold():
                        if len(self._rows) >= 500:
                            truncated = True
                            break
                        self._add(tr('Identical plugin files (SHA-256)'), first, second, '')
                if truncated:
                    break
            if len(self._rows) >= 500:
                break
        for overlap in result['overlaps']:
            if len(self._rows) >= 500:
                truncated = True
                break
            record = overlap['records'][0]
            evidence = trf('Shared record: {master} / {record_type} / {form_id}', master=record[0],
                           record_type=record[2], form_id=f'{record[1]:06X}')
            shared = sorted((overlap['files'][0]['masters'] & overlap['files'][1]['masters'])
                            - (overlap['files'][0]['base'] | overlap['files'][1]['base']))
            evidence += '\n' + trf('Shared non-game masters: {masters}', masters=', '.join(shared))
            self._add(tr('Patches that edit the same record'), overlap['files'][0], overlap['files'][1], evidence, record)
        if self._rows:
            self.list.setCurrentRow(0)
        if result['errors']:
            self.status.setText(trf('Partial scan. Some files could not be read. Check the file paths in MO2. Results shown: {count}.', count=len(self._rows)))
        elif self._rows:
            self.status.setText(trf('Matches to check: {count}. A match alone does not mean a patch is broken.', count=len(self._rows)))
        else:
            self.status.setText(tr('No matches in this quick scan. Other plugins may still change the same values.'))
        if not (self._stamp or {}).get('record_format_supported'):
            self.status.setText(self.status.text() + ' ' + tr('Record overlap checks are not supported for this game.'))
        if truncated or result.get('limited'):
            self.status.setText(self.status.text() + ' ' + tr('Only the first 500 results are shown.'))
        if result['errors']:
            self.status.setToolTip('\n'.join(result['errors']))
            self.status.setText(self.status.text() + ' ' + str(result['errors'][0]))

    def _add(self, title, first, second, evidence, record=None):
        def line(item):
            status = (tr('MO2 uses this copy') if item['active'] else tr('Plugin disabled')) if item['status'] == 'winning' else (tr('Another copy takes priority') if item['status'] == 'shadowed' else tr('Could not tell which copy MO2 uses'))
            return trf('{mod} — {file} ({status})', mod=item['mod'], file=item['file'], status=status)
        links = self._links([f['file'].casefold() for f in (first, second)
                             if f['active'] and f['status'] == 'winning'])
        text = '\n'.join(part for part in (title, line(first), line(second), evidence) if part)
        if not evidence:
            headline = tr('Identical plugin files')
            hint = tr('The plugin files are identical. Other files in these mods may differ.')
        else:
            headline = title
            hint = (tr('Select Review plugin conflicts to compare their changes.')
                    if (self._stamp or {}).get('can_inspect') else tr('These patches may change different values.'))
        overview = '\n'.join((headline, line(first), line(second), hint))
        self._rows.append({'links': links, 'files': [{'mod': first['mod']}, {'mod': second['mod']}],
                           'technical': text, 'overview': overview, 'key': record})
        self.list.addItem(overview)
        self.list.item(self.list.count() - 1).setToolTip(text)

    def _open_records(self):
        self._review = DuplicateDialog(self, self._snapshot, deep=True)
        selected = self.list.currentRow()
        if selected >= 0:
            self._review._requested_key = self._rows[selected].get('key')
        self._review.open()

    def _filter(self, text: str):
        query = text.strip().casefold()
        kind = self.kind.currentData()
        matches = []
        for index, row in enumerate(self._rows):
            match = (kind == 'all' or kind == row['category']) and query in row['search']
            self.list.item(index).setHidden(not match)
            if match:
                matches.append(index)
        self.count.setText(f'{len(matches)} / {len(self._rows)}')
        self.list.setCurrentRow(matches[0] if matches else -1)
        if not matches and self._rows:
            self.details.setPlainText(tr('No results match these filters. Clear the search and select All results.'))

    def _records(self, result):
        if result['errors']:
            self.status.setText(trf('Could not verify the load order. Check these plugins and their masters in MO2: {files}',
                                    files=', '.join(result['errors'][:5])))
            return
        names = {name.casefold(): name for _, name, _ in (self._stamp or {})['ordered']}

        def value(v):
            if isinstance(v, bytes):
                return v.decode('utf8', 'backslashreplace')
            if v is None:
                return tr('None')
            if isinstance(v, tuple) and v and isinstance(v[0], str):
                return f'{names.get(v[0], v[0])} / {v[1]:06X}'
            return str(v)

        types = {'WEAP': tr('Weapon'), 'ARMO': tr('Armor'), 'NPC_': tr('Character'),
                 'LVLI': tr('Item list'), 'LVLN': tr('Character list'), 'LVSP': tr('Spell list'),
                 'STAT': tr('Static object'), 'CELL': tr('Location'), 'WRLD': tr('World'),
                 'REFR': tr('Placed object'), 'ACHR': tr('Placed character')}

        def add(key, label, lines, plugins, overview, category, editor):
            links = self._links(plugins)
            if links:
                lines.extend(['', tr('Recorded installer choices')])
                lines.extend(title for title, _ in links)
            identity = f'{names.get(key[0], key[0])} / {key[2]} / {key[1]:06X}'
            subject = types.get(key[2], key[2])
            display = value(editor) if editor else identity
            title = f'{label}   ·   {subject}   ·   {display}'
            detail = '\n'.join([identity, *lines])
            text = '\n'.join(overview)
            self._rows.append({'links': links, 'key': key, 'text': detail, 'overview': text, 'category': category,
                               'search': (title + '\n' + text + '\n' + detail).casefold()})
            self.list.addItem(title)
            self.list.item(self.list.count() - 1).setToolTip(identity)

        fields = {'DATA.value': tr('Value'), 'DATA.weight': tr('Weight'), 'DATA.damage': tr('Damage'),
                  'RNAM': tr('Race'), 'TPLT': tr('Template'), 'CNAM': tr('Class'), 'VTCK': tr('Voice type'),
                  'LVLO': tr('List entries'), 'LVLD': tr('Chance of nothing'), 'LVLF': tr('List flags')}
        fields.update({'EDID': tr('Editor ID'), 'XCLC': tr('Map coordinates'), 'NAME': tr('Base object'),
                       'MODL': tr('Model'), 'MOD2': tr('Male model'), 'MOD4': tr('Female model'),
                       'DATA': tr('Position and rotation'), 'XSCL': tr('Scale')})

        def compact(field, v):
            if field != 'LVLO':
                return value(v)
            if not v:
                return tr('Empty list')
            if len(v) == 1:
                level, ref, count = v[0]
                return trf('Level {level} · {item} × {count}', level=level, item=value(ref), count=count)
            return trf('List entries: {count}', count=len(v))

        for row in result['records']:
            summary = summarize(row, names)
            label = summary['title']
            category = ('unknown' if row['classification'] == 'unknown' else
                        'changes' if summary['changes'] else 'other')
            overview = [summary['reason']]
            if category == 'unknown':
                overview.append(tr('Check the plugin descriptions and requirements before making changes.'))
            elif summary['changes'] and all(c[0] == 'EDID' for c in summary['changes']):
                overview.append(tr('An editor ID is an internal name. A new name alone tells you nothing about how the object looks in game.'))
            elif summary['changes']:
                overview.append(tr('Check whether the final value is the one you want before changing your load order.'))
            else:
                overview.append(tr('This result alone is no reason to remove a patch.'))
            lines = []
            if row['baseline'] is None:
                lines.append(tr('Original record unavailable.'))
            if row['reverted']:
                lines.append(trf('Restored to the original value: {fields}', fields=', '.join(row['reverted'])))
            if row['key'][2] in ('LVLI', 'LVLN', 'LVSP'):
                lines.append(tr('List entries are compared by level, item and count. Order is ignored.'))
                overview.append(tr('List order is ignored. Show technical details to compare the entries.'))
            if row['partial']:
                lines.append(tr('Some fields could not be compared.'))
            if category != 'unknown':
                lines.append(trf('Last in load order: {plugin}', plugin=names[row['winner']]))
            for field, earlier, old, last in summary['changes']:
                if field == 'LVLO' and (len(last) > 1 or len(old) > 1):
                    # Compare multiplicities so two equally long lists never look identical just by count.
                    for entries, plugin, caption in [(Counter(last) - Counter(old), row['winner'], tr('Only in final list')),
                                                     (Counter(old) - Counter(last), earlier, tr('Only in earlier list'))]:
                        if entries:
                            overview.extend(['', f'{caption} ({names[plugin]})'])
                            for entry, copies in entries.items():
                                line = compact(field, (entry,))
                                overview.append(line if copies == 1 else f'{line}  × {copies}')
                    continue
                overview.extend(['', fields.get(field, field),
                                 trf('Final   {value}   ({plugin})', value=compact(field, last), plugin=names[row['winner']]),
                                 trf('Earlier   {value}   ({plugin})', value=compact(field, old), plugin=names[earlier])])
            if not summary['changes']:
                overview.extend(['', tr('Plugins in load order')])
                overview.extend(names[record.plugin] for record in row['chain'])
            origins = ((self._stamp or {}).get('providers') or [{}])[0].get('origins', {})
            if any(info['edits'] for info in row['fields'].values()):
                lines.append(tr('* Differs from the original record.'))
            for record in row['chain']:
                mod = origins.get(record.plugin, '')
                lines.append('\n' + names[record.plugin] + (f'  ({mod})' if mod else ''))
                for field, v in record.fields.items():
                    info = row['fields'].get(field)
                    changed = info and v != info['baseline']
                    key = f'{fields[field]} ({field})' if field in fields else field
                    if field == 'LVLO':
                        shown = '\n'.join('        ' + trf('Level {level} · {item} × {count}',
                                          level=level, item=value(ref), count=count) for level, ref, count in v)
                        shown = '\n' + shown if shown else tr('Empty list')
                    else:
                        shown = value(v)
                    lines.append(f"    {'* ' if changed else ''}{key} = {shown}")
            editor = next((r.fields.get('EDID') for r in row['chain'] if r.fields.get('EDID')), None)
            add(row['key'], label, lines, [r.plugin for r in row['chain']], overview, category, editor)
        for cell in result['cells']:
            lines = [tr('These plugins edit the same cell or its contents. They may affect different objects.')]
            lines.extend(f'{field} = {value(v)}' for field, v in cell['fields'].items())
            lines.extend([''] + [names[n] for n in cell['members']])
            overview = [tr('These plugins edit the same area. They may change different objects.'),
                        tr('Check the location in game if something looks wrong.'), '']
            if 'XCLC' in cell['fields']:
                overview.append(trf('Map coordinates: {coords}', coords=value(cell['fields']['XCLC'])))
            overview.extend(names[n] for n in cell['members'])
            add(cell['key'], tr('Shared location'), lines, cell['members'], overview, 'places', cell['fields'].get('EDID'))
        if self._rows:
            self.status.setText(trf('Only selected fields were checked. Records with different or restored values: {changed}.',
                                    changed=sum(r['category'] == 'changes' for r in self._rows)))
        else:
            self.status.setText(tr('No shared edits found in the records checked. This scan cannot rule out other conflicts.'))
        if result['limited']:
            self.status.setText(self.status.text() + ' ' + tr('Result limit reached. Some matches are omitted.'))
        self.kind.setEnabled(bool(self._rows))
        self.search.setEnabled(bool(self._rows))
        self._filter(self.search.text())
        if self._requested_key:
            for index, item in enumerate(self._rows):
                if item['key'] == self._requested_key:
                    self.list.setCurrentRow(index)
                    self.list.scrollToItem(self.list.item(index))
                    break

    def _links(self, plugins):
        found = []
        for plugin in dict.fromkeys(plugins):
            for link in self._attribution.get(plugin, []):
                evidence = [tr('File path') if link['evidence'] == 'exact_file' else tr('Plugin listed')]
                if 'reconstructed' in link['flags']:
                    evidence.append(tr('Reconstructed'))
                if link['ambiguous']:
                    evidence.append(tr('Possible match'))
                path = ' › '.join(p for p in (link['step'], link['group'], link['option']) if p)
                title = f"{link['plugin']} · {path}  ({', '.join(evidence)})"
                found.append((title, link))
        return found

    def _show_choice(self):
        link = self.choices.currentData()
        if not link or self._stamp is None:
            return
        try:
            current = self._snapshot(deep=True) if self._deep else self._snapshot()
            if current and _signature(current) == _signature(self._stamp):
                verified = _choices_for(self._database, current, {link['plugin']}, self._cancel.is_set)
                if link in verified.get(link['plugin'].casefold(), []):
                    if self._viewer._show_patch_choice(current['instance_id'], link['event_id'], link['option_id']):
                        self.close()
                        if self._quick is not None:
                            self._quick.close()
                        return
        except Exception:
            pass
        self.show_choice.setEnabled(False)
        self.status.setText(tr('The current installer choice could not be verified. Close this window and scan again.'))

    def _show_mod(self, index):
        row = self.list.currentRow()
        if row < 0 or row >= len(self._rows):
            return
        name = self._rows[row]['files'][index]['mod']
        parent: Any = self.parent()
        event = next((event for event in parent.snapshot.events
                      if event['mod']['name'].casefold() == name.casefold()
                      and event['instance']['id'] == (self._stamp or {}).get('instance_id')), None)
        if event and parent.navigate(event['event_id']):
            self.close()
        else:
            self.status.setText(trf('“{mod}” is not in the current list. Clear filters or scan existing mods to review its installer record.', mod=name))

    def reject(self):
        self._cancel.set()
        self._timer.stop()
        super().reject()

    def closeEvent(self, event):  # noqa: N802
        self._cancel.set()
        self._timer.stop()
        super().closeEvent(event)
