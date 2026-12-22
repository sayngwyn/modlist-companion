"""Explicit, cancellable plugin-file review; MO2 is only accessed by the caller."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import threading
from typing import Any, Callable

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QPlainTextEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from ..core import EventStore
from ..core import duplicate_exclusions as exclusions
from ..core.patch_choices import PatchChoiceIndex
from ..core.duplicate_patches import ScanCancelled, scan
from ..core.record_conflicts import FatalScanError, ScanCancelled as ReviewCancelled, inspect_profile
from ..i18n import tr, trf, trn
from .conflict_summary import summarize

_FAILURE_ROWS = 200     # more unreadable plugins than this are summarized in one last row
_SECTION_ROWS = 500     # per section of the duplicate check, so one kind of result never crowds out another
_COPY_LINES = 6         # a match with more copies than this lists these and counts the rest


def _list_names(names, limit=8):
    shown = ', '.join(names[:limit])
    return shown if len(names) <= limit else trf('{names} and {count} more', 'a list of names cut short',
                                                   names=shown, count=len(names) - limit)


def _failure_text(info: dict) -> tuple[str, str, str]:
    """(short reason, what happened, what to do) for one plugin the review could not read."""
    plugin, reason = info['file'], info['reason']
    if reason == 'not_found':
        return (tr('file not found'),
                tr('MO2 lists this plugin as active, but its file is not on disk.'),
                tr('Check in MO2 that the mod that provides it is installed and enabled. Then choose Scan again.'))
    if reason == 'unreadable':
        return (tr('file could not be opened'),
                tr('Windows did not let Modlist Companion open this plugin file.'),
                tr('Check that no other program has the file locked and that you can read it. Then choose Scan again.'))
    if reason == 'masters':
        missing, later = info.get('missing', []), info.get('later', [])
        what, todo = [], []
        if missing:
            what.append(trn(len(missing), '{plugin} needs a master that is not active: {masters}.',
                            '{plugin} needs masters that are not active: {masters}.',
                            plugin=plugin, masters=_list_names(missing)))
        if later:
            what.append(trn(len(later), '{plugin} needs a master that loads after it: {masters}.',
                            '{plugin} needs masters that load after it: {masters}.',
                            plugin=plugin, masters=_list_names(later)))
        short = (tr('missing and misordered masters') if missing and later else
                 tr('master not active') if missing else tr('master loads after it'))
        return short, ' '.join(what), tr('Check this mod’s requirements and MO2’s warnings before changing anything. '
                                         'Other plugins or saves may depend on it. Then choose Scan again.')
    if reason == 'changed':
        return (tr('changed while it was read'),
                tr('The file changed while it was being read, so none of it was used.'),
                tr('Wait for any tool that is writing plugins to finish. Then choose Scan again.'))
    if reason == 'too_large':
        return (tr('too large to review'),
                tr('This plugin is larger or slower to read than the review safely allows, so it was skipped.'),
                tr('The other plugins were still checked.'))
    return (tr('damaged or unsupported file'),
            tr('Modlist Companion could not read this file. It may be damaged or cut short, or this review may not support its format.'),
            tr('Check the file, this mod’s requirements and MO2’s warnings before changing anything. '
               'Other plugins or saves may depend on it. Then choose Scan again.'))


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
    files = [item for key in ('priority', 'other', 'copies', 'overlaps') for row in result[key] for item in row['files']]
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
            note = QLabel(tr('This scan looks for identical plugin files and patches that edit the same record. Check what else a mod provides before removing it.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.intro = note
        if deep:
            note.hide()      # shown only once a finished scan has a result that this sentence is true of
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
                               ('unknown', tr('Incomplete comparisons')), ('places', tr('Shared locations')),
                               ('failed', tr('Files not checked'))]:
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
        # The quick check shows sections (a tree); the record review shows one filtered list.
        self._row_items: list[QTreeWidgetItem] = []
        self._copies_expanded = False
        self._copies_header: QTreeWidgetItem | None = None
        self._excluded: list[str] = []
        self._exclusion_state = exclusions.OK
        self._exclusion_file = (Path(self._database).parent / exclusions.FILE_NAME
                                if self._database and not deep else None)
        if deep:
            self.list = QListWidget()
            self.list.setAlternatingRowColors(True)
            self.list.setSpacing(4)
            layout.addWidget(self.list, 1)
        else:
            self.tree = QTreeWidget()
            self.tree.setObjectName('duplicates')
            self.tree.setAccessibleName(tr('Duplicate patch check results'))
            self.tree.setHeaderHidden(True)
            self.tree.setAlternatingRowColors(True)
            self.tree.setUniformRowHeights(False)
            self.tree.setWordWrap(True)
            self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)
            self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.tree.setIndentation(16)
            layout.addWidget(self.tree, 1)
        self.technical = QCheckBox(tr('Show technical details'))
        self.technical.setEnabled(False)
        self.technical.toggled.connect(self._show_details)
        if deep:
            self.details = QPlainTextEdit()
            self.details.setAccessibleName(tr('Comparison details'))
            self.details.setReadOnly(True)
            layout.addWidget(self.details, 1)
        links = QHBoxLayout()
        self._choice_label = QLabel(tr('Installer choice'))
        links.addWidget(self._choice_label)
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
        if not deep:
            exclude_row = QHBoxLayout()
            self.exclude_button = QPushButton(tr('Exclude mod…'))
            self.exclude_button.setToolTip(tr('Leave one of these mods out of this check only.'))
            self.exclude_button.clicked.connect(self._choose_exclusion)
            self.manage_button = QPushButton(tr('Manage exclusions…'))
            self.manage_button.clicked.connect(self._manage_exclusions)
            for button in (self.exclude_button, self.manage_button):
                button.setVisible(self._exclusion_file is not None)
                button.setEnabled(False)
                exclude_row.addWidget(button)
            exclude_row.addStretch(1)
            layout.addLayout(exclude_row)
        controls = QHBoxLayout()
        controls.addWidget(self.technical)
        self.show_first = QPushButton(tr('Show first mod'))
        self.show_second = QPushButton(tr('Show second mod'))
        self.show_first.clicked.connect(lambda: self._show_mod(0))
        self.show_second.clicked.connect(lambda: self._show_mod(1))
        if deep:
            self.list.currentRowChanged.connect(self._selection_changed)
        else:
            self.tree.currentItemChanged.connect(lambda *_: self._selection_changed(self._current_row()))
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
        self.stop_button.clicked.connect(lambda: self._cancel.set())
        controls.addWidget(self.stop_button)
        self.rescan_button = QPushButton(tr('Scan again'))
        self.rescan_button.setToolTip(tr('Read the current MO2 profile again and check it from scratch.'))
        self.rescan_button.clicked.connect(self.rescan)
        self.rescan_button.hide()
        controls.addWidget(self.rescan_button)
        close = QPushButton(tr('Close'))
        close.clicked.connect(self.close)
        controls.addWidget(close)
        layout.addLayout(controls)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._poll)
        self._run = 0
        self._start_scan()

    @property
    def scanning(self) -> bool:
        return self._timer.isActive()

    def _start_scan(self):
        """Copy the current MO2 state and check it on a worker thread. A scan that is replaced by Scan again can
        finish later, but its result is dropped."""
        deep = self._deep
        self._run += 1
        run = self._run
        cancel = self._cancel = threading.Event()
        self._result = {}
        self.stop_button.setEnabled(True)
        self.stop_button.show()
        self.rescan_button.hide()
        if not deep:
            self.manage_button.setEnabled(False)
        try:
            self._stamp = self._snapshot(deep=True) if deep else self._snapshot()
            if self._stamp is None:
                raise ValueError('MO2 list unavailable')
            self.inspect_button.setVisible(not deep and bool(self._stamp.get('can_inspect')))
            self.inspect_button.setEnabled(False)
            initial = self._stamp
            database = self._database
            if not deep:
                self._read_exclusions()
            excluded = tuple(self._excluded)

            def work():
                try:
                    data = (inspect_profile(initial, cancel.is_set) if deep
                            else scan(initial['providers'], cancel.is_set, excluded))
                    try:
                        plugins = _result_plugins(data, deep, initial)
                        data['links'] = _choices_for(database, initial, plugins, cancel.is_set)
                    except ReviewCancelled:
                        raise
                    except Exception:
                        # Preserve independent plugin results if the installation history is unavailable.
                        data['link_error'] = True
                    outcome = {'data': data}
                except (ScanCancelled, ReviewCancelled):
                    outcome = {'cancelled': True}
                except Exception as exc:
                    # Only the review's own limit messages are shown; anything else may carry file paths.
                    outcome = {'error': str(exc) if isinstance(exc, FatalScanError) else ''}
                if run == self._run:
                    self._result = outcome
            self._thread = threading.Thread(target=work, daemon=True)
            self._thread.start()
            self._timer.start()
        except Exception:
            self.status.setText(tr('The current MO2 profile could not be read. Try again after MO2 finishes refreshing.'))
            self.stop_button.setEnabled(False)
            self.rescan_button.show()

    def rescan(self):
        """Throw away what is shown and check the profile as MO2 has it now."""
        self._cancel.set()
        self._timer.stop()
        self._rows = []
        self._attribution = {}
        self._link_error = False
        self._requested_key = None
        if self._deep:
            self.list.clear()
        else:
            if self._copies_header is not None:
                self._copies_expanded = self._copies_header.isExpanded()
            self._copies_header = None
            self._row_items = []
            self.tree.clear()
        self.status.setToolTip('')
        if self._deep:
            self.intro.hide()
        self.status.setText(tr('Checking active plugins and their load order…') if self._deep
                            else tr('Checking installed plugins…'))
        self.technical.setChecked(False)
        if self._deep:
            self.details.clear()
            self.kind.setEnabled(False)
            self.search.setEnabled(False)
            self.search.clear()
            self.kind.setCurrentIndex(0)
            self.count.clear()
        self._selection_changed(-1)
        self._start_scan()

    def _current_row(self) -> int:
        """The index into the rows of what is selected, or -1 (nothing, or a section heading)."""
        if self._deep:
            return self.list.currentRow()
        item = self.tree.currentItem()
        index = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        return index if isinstance(index, int) else -1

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
        if self._deep:
            # Nothing to open for a result without a recorded installer choice (or when nothing is selected).
            for widget in (self._choice_label, self.choices, self.show_choice):
                widget.setVisible(bool(options))
            self.choice_note.setVisible(bool(options) and bool(self.choice_note.text()))
        # The quick check switches every row at once, so it needs results, not a selection.
        self.technical.setEnabled(row >= 0 if self._deep else bool(self._rows))
        if self._deep:
            self._show_details()
            return
        # A result can be two plugins of one mod: then there is one mod to show or leave out.
        one_mod = row >= 0 and len({entry['mod'].casefold() for entry in self._rows[row].get('files', ())}) == 1
        self.show_first.setText(tr('Show mod') if one_mod else tr('Show first mod'))
        self.show_first.setEnabled(row >= 0)
        self.show_second.setVisible(not one_mod)
        self.show_second.setEnabled(row >= 0 and not one_mod)
        if hasattr(self, 'exclude_button'):
            self.exclude_button.setToolTip(tr('Leave this mod out of this check only.') if one_mod
                                           else tr('Leave one of these mods out of this check only.'))
            self.exclude_button.setEnabled(row >= 0 and self._exclusion_file is not None)

    def _show_details(self):
        if not self._deep:
            key = 'technical' if self.technical.isChecked() else 'overview'
            for item, row in zip(self._row_items, self._rows):
                item.setText(0, row[key])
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
        self.rescan_button.show()
        self.status.setToolTip('')
        if self._deep:
            self.intro.hide()
        if not self._deep:
            self.manage_button.setEnabled(self._exclusion_file is not None)
        if self._cancel.is_set() or self._result.get('cancelled'):
            self.status.setText(tr('Scan cancelled.'))
            return
        if 'error' in self._result or 'data' not in self._result:
            reasons = {'review time limit exceeded': tr('The review ran past its time limit.'),
                       'index limit exceeded': tr('The active plugins hold more records than the review can compare at once.'),
                       'record budget exceeded': tr('The active plugins hold more records than the review can compare at once.'),
                       'invalid active plugin list': tr('MO2 did not give a usable list of active plugins.')}
            why = reasons.get(str(self._result.get('error', '')), tr('The scan stopped unexpectedly.'))
            self.status.setText(tr('The scan stopped before it could verify the results. Wait for MO2 to finish refreshing and try again.')
                                + ' ' + why)
            return
        try:
            current = self._snapshot(deep=True) if self._deep else self._snapshot()
        except Exception:
            current = None
        if current is None or self._stamp is None or _signature(current) != _signature(self._stamp):
            self.status.setText(tr('The profile or enabled mods changed during the scan. Choose Scan again.'))
            return
        self.inspect_button.setEnabled(True)
        result = self._result.pop('data')
        self._attribution = result.get('links', {})
        self._link_error = result.get('link_error', False)
        if self._deep:
            self._records(result)
            return
        self._show_sections(result)

    def _show_sections(self, result):
        sections = (('priority', tr('Identical plugins that can load together'), self._add_identical),
                    ('overlaps', tr('Patches that edit the same record'), self._add_overlap),
                    ('other', tr('Other identical files'), self._add_identical),
                    ('copies', tr('Overwritten copies'), self._add_copies))
        truncated = False
        first = None
        for key, title, add in sections:
            found = result[key]
            if not found:
                continue
            shown = found[:_SECTION_ROWS]
            more = key == 'overlaps' and result.get('limited')
            if len(found) > len(shown) or more:
                truncated = True
                heading = (trf('{title} (first {shown} of more than {count})', title=title, shown=len(shown),
                               count=len(found)) if more else
                           trf('{title} (first {shown} of {count})', title=title, shown=len(shown), count=len(found)))
            else:
                heading = trf('{title} ({count})', 'a results section heading', title=title, count=len(found))
            header = QTreeWidgetItem([heading])
            header.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font = self.tree.font()
            font.setBold(True)
            header.setFont(0, font)
            self.tree.addTopLevelItem(header)
            for row in shown:
                child = add(header, row)
                if key != 'copies' and first is None:
                    first = child
            if key == 'copies':
                self._copies_header = header
                header.setExpanded(self._copies_expanded)
            else:
                header.setExpanded(True)
        if first is not None:
            self.tree.setCurrentItem(first)
        self._selection_changed(self._current_row())
        self.status.setText(self._summary(result, truncated))
        if result['errors']:
            self.status.setToolTip('\n'.join(result['errors']))

    def _summary(self, result, truncated: bool) -> str:
        count = len(result['priority']) + len(result['overlaps']) + len(result['other'])
        if result['errors']:
            text = trf('Partial scan. Some files could not be read. Check the file paths in MO2. Results shown: {count}.',
                       count=len(self._rows))
        elif count:
            text = trf('Matches to check: {count}. A match alone does not mean a patch is broken.', count=count)
        elif result['all_excluded']:
            text = tr('Every enabled mod with plugins is excluded from this check. Open Manage exclusions to bring one back.')
        elif result['copies']:
            text = tr('Nothing to check in this quick scan. Identical copies that MO2 overwrites are listed under '
                      'Overwritten copies.')
        else:
            text = tr('No matches in this quick scan. Other plugins may still change the same values.')
        if not (self._stamp or {}).get('record_format_supported'):
            text += ' ' + tr('Record overlap checks are not supported for this game.')
        if truncated:
            text += ' ' + tr('Only the first 500 results in each section are shown.')
        if self._excluded:
            text += ' ' + trn(len(self._excluded), '{n} mod is excluded from this check.',
                              '{n} mods are excluded from this check.')
        if self._exclusion_state != exclusions.OK:
            text += ' ' + tr('The exclusion list could not be read, so nothing is excluded.')
        if result['errors']:
            text += ' ' + str(result['errors'][0])
        return text

    def _line(self, item) -> str:
        if item['status'] == 'winning':
            status = tr('MO2 uses this copy') if item['active'] else tr('Plugin disabled')
        else:
            status = (tr('Another copy takes priority') if item['status'] == 'shadowed'
                      else tr('Could not tell which copy MO2 uses'))
        return trf('{mod} — {file} ({status})', mod=item['mod'], file=item['file'], status=status)

    def _lines(self, files) -> list[str]:
        lines = [self._line(item) for item in files[:_COPY_LINES]]
        if len(files) > _COPY_LINES:
            rest = len(files) - _COPY_LINES
            lines.append(trn(rest, 'and {n} more copy', 'and {n} more copies'))
        return lines

    def _add(self, header, files, technical, overview, key=None):
        links = self._links(list(dict.fromkeys(item['file'].casefold() for item in files
                                               if item['active'] and item['status'] == 'winning')))
        item = QTreeWidgetItem([overview])
        item.setData(0, Qt.ItemDataRole.UserRole, len(self._rows))
        item.setToolTip(0, technical)
        header.addChild(item)
        self._row_items.append(item)
        self._rows.append({'links': links, 'files': [{'mod': entry['mod']} for entry in files],
                           'technical': technical, 'overview': overview, 'key': key})
        return item

    def _add_identical(self, header, row):
        files, why = row['files'], row['why']
        hint = {'both': tr('Both plugins are enabled and their files are identical. Check whether you need both.'),
                'unknown': tr('Companion couldn’t tell which copy MO2 uses. Check these mods’ priority in MO2.'),
                'overwritten': tr('At least one of these copies is overwritten, so they don’t load together.'),
                'disabled': tr('At least one of these plugins is disabled, so they don’t load together now.')}[why]
        technical = '\n'.join([tr('Identical plugin files (SHA-256)'), *(self._line(item) for item in files)])
        overview = '\n'.join([*self._lines(files), hint])       # the section heading already says identical
        return self._add(header, files, technical, overview)

    def _add_copies(self, header, row):
        files = row['files']
        winner = 'Overwrite' if row['winner'].casefold() == 'overwrite' else row['winner']
        if row['listed'] and row['active'] and len(files) == 2:
            hint = trf('MO2 uses the copy from {mod}. The other copy won’t load separately.', mod=winner)
        elif row['listed'] and row['active']:       # no number shown, so two sentences rather than plural forms
            hint = trf('MO2 uses the copy from {mod}. The other copies won’t load separately.', mod=winner)
        elif row['listed']:
            hint = trf('MO2 would use the copy from {mod}, but the plugin is disabled.', mod=winner)
        elif row['content'] == 'different':
            hint = trf('MO2 uses a different file from {mod}. These identical copies are overwritten.', mod=winner)
        else:
            hint = trf('MO2 uses the copy from {mod}. These identical copies are overwritten.', mod=winner)
        technical = '\n'.join([tr('Identical plugin files (SHA-256)'), *(self._line(item) for item in files)])
        overview = '\n'.join([row['file'], *self._lines(files), hint])
        return self._add(header, files, technical, overview)

    def _add_overlap(self, header, overlap):
        files = overlap['files']
        record = overlap['records'][0]
        evidence = trf('Shared record: {master} / {record_type} / {form_id}', master=record[0],
                       record_type=record[2], form_id=f'{record[1]:06X}')
        shared = sorted((files[0]['masters'] & files[1]['masters']) - (files[0]['base'] | files[1]['base']))
        evidence += '\n' + trf('Shared non-game masters: {masters}', masters=', '.join(shared))
        title = tr('Patches that edit the same record')
        hint = (tr('Select Review plugin conflicts to compare their changes.')
                if (self._stamp or {}).get('can_inspect') else tr('These patches may change different values.'))
        lines = [self._line(item) for item in files]
        return self._add(header, files, '\n'.join([title, *lines, evidence]), '\n'.join([*lines, hint]), record)

    # --- exclusions ----------------------------------------------------------------------------------------------
    def _profile_key(self, stamp) -> str | None:
        return exclusions.profile_key((stamp or {}).get('instance_id'), (stamp or {}).get('profile'))

    def _read_exclusions(self):
        key = self._profile_key(self._stamp)
        if self._exclusion_file is not None and key:
            self._excluded, self._exclusion_state = exclusions.excluded(self._exclusion_file, key)
        else:
            self._excluded, self._exclusion_state = [], exclusions.OK
        self.manage_button.setText(trf('Manage exclusions… ({count})', count=len(self._excluded))
                                   if self._excluded else tr('Manage exclusions…'))

    def _profile_name(self) -> str:
        return Path(str((self._stamp or {}).get('profile') or '')).name

    def _current_state(self):
        try:
            return self._snapshot()
        except Exception:
            return None

    def _choose_exclusion(self):
        row = self._current_row()
        if row < 0:
            return
        names = list(dict.fromkeys(entry['mod'] for entry in self._rows[row]['files']))
        self._exclude_dialog = ExcludeDialog(self, names, self._profile_name())
        self._exclude_dialog.accepted.connect(lambda: self._exclude(self._exclude_dialog.chosen()))
        self._exclude_dialog.open()

    def _exclude(self, name: str):
        key = self._profile_key(self._stamp)
        current = self._current_state()
        if (current is None or self._stamp is None or key is None or self._exclusion_file is None
                or _signature(current) != _signature(self._stamp)):
            self.status.setText(tr('The profile or enabled mods changed. Nothing was excluded. Choose Scan again.'))
            return
        try:
            exclusions.change(self._exclusion_file, key, add=(name,))
        except exclusions.ExclusionError:
            self.status.setText(tr('The exclusion could not be saved. Nothing changed.'))
            return
        self.rescan()

    def _manage_exclusions(self):
        current = self._current_state()
        enabled = {mod['name'].casefold() for mod in (current or {}).get('providers', [])}
        installed = {name.casefold() for name in (current or {}).get('installed', [])}
        self._manage_dialog = ManageExclusionsDialog(self, self._excluded, enabled, installed, self._profile_name())
        self._manage_dialog.open()

    def _restore(self, names: list[str]) -> str | None:
        """Bring mods back into the check. Returns what went wrong, in words, or None."""
        key = self._profile_key(self._stamp)
        current = self._current_state()
        if current is None or key is None or self._exclusion_file is None or self._profile_key(current) != key:
            return tr('The profile changed. Nothing was restored. Close this window and choose Scan again.')
        try:
            exclusions.change(self._exclusion_file, key, remove=tuple(names))
        except exclusions.ExclusionError:
            return tr('The list could not be saved. Nothing was restored.')
        return None

    def _open_records(self):
        self._review = DuplicateDialog(self, self._snapshot, deep=True)
        selected = self._current_row()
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
        failures = result.get('failures')
        if failures is None and result.get('errors'):
            failures = [{'file': name, 'key': name.casefold(), 'reason': 'unsupported', 'detail': ''}
                        for name in result['errors']]
        failures = failures or []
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

        def add_failure(info):
            short, what, todo = _failure_text(info)
            title = '⚠ ' + trf('{file} — {reason}', file=info['file'], reason=short)
            overview = [what, todo, '', tr('Comparisons for the other plugins do not show whether this plugin changes the same records.')]
            detail = [info['file']]
            if info.get('detail'):
                detail.append(trf('Technical detail: {detail}', detail=info['detail']))
            self._rows.append({'links': [], 'key': None, 'text': '\n'.join(detail), 'overview': '\n'.join(overview),
                               'category': 'failed',
                               'search': '\n'.join([title, what, todo, *detail]).casefold()})
            self.list.addItem(title)
            self.list.item(self.list.count() - 1).setToolTip(what)

        for info in failures[:_FAILURE_ROWS]:
            add_failure(info)
        if len(failures) > _FAILURE_ROWS:
            rest = failures[_FAILURE_ROWS:]
            title = '⚠ ' + trn(len(rest), '{n} more plugin could not be checked', '{n} more plugins could not be checked')
            listing = '\n'.join(f"{info['file']} — {_failure_text(info)[0]}" for info in rest)
            self._rows.append({'links': [], 'key': None, 'text': listing, 'overview': listing, 'category': 'failed',
                               'search': (title + '\n' + listing).casefold()})
            self.list.addItem(title)
        incomplete = tr('A plugin that could not be read may change this result.')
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
            if row.get('incomplete'):
                overview.extend(['', incomplete])
                lines.append(incomplete)
            if not summary['changes']:
                overview.extend(['', tr('Plugins that were read, in load order') if row.get('incomplete')
                                 else tr('Plugins in load order')])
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
            if cell.get('incomplete'):
                overview.extend(['', incomplete])
                lines.append(incomplete)
            add(cell['key'], tr('Shared location'), lines, cell['members'], overview, 'places', cell['fields'].get('EDID'))
        found = sum(row['category'] != 'failed' for row in self._rows)
        if failures:
            # Never a word about a winner or about "no conflicts": the unread plugins could change either.
            coverage = trn(len(failures), '{n} active plugin could not be checked. The results below cover only the plugins that were read. They do not show which plugin loads last, and any conflicts with the unread plugin are not shown.',
                           '{n} active plugins could not be checked. The results below cover only the plugins that were read. They do not show which plugin loads last, and any conflicts with the unread plugins are not shown.')
            coverage += ' ' + (trf('Comparisons from the plugins that were read: {count}.', count=found) if found
                               else tr('Nothing could be compared among the plugins that were read.'))
            self.status.setText(coverage)
            self.status.setToolTip('\n'.join(info['file'] for info in failures))
        elif self._rows:
            self.status.setText(trf('Only selected fields were checked. Records with different or restored values: {changed}.',
                                    changed=sum(r['category'] == 'changes' for r in self._rows)))
        else:
            self.status.setText(tr('No shared edits found in the records checked. This scan cannot rule out other conflicts.'))
        if result['limited']:
            self.status.setText(self.status.text() + ' ' + tr('Result limit reached. Some matches are omitted.'))
        self.kind.setEnabled(bool(self._rows))
        self.search.setEnabled(bool(self._rows))
        # "Select a result to see which plugin loads last" is only true of a complete scan with such a result.
        self.intro.setVisible(not failures and any(row['category'] in ('changes', 'other') for row in self._rows))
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
        row = self._current_row()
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


class ExcludeDialog(QDialog):
    """Which of the selected result's mods to leave out, saying exactly what that does."""

    def __init__(self, parent, names: list[str], profile: str):
        super().__init__(parent)
        self.setWindowTitle(tr('Exclude a mod from this check'))
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        prompt = tr('Choose the mod to leave out:') if len(names) > 1 else tr('Mod to leave out:')
        label = QLabel(prompt)
        layout.addWidget(label)
        self.mods = QListWidget()
        self.mods.setAccessibleName(prompt)
        self.mods.addItems(names)
        label.setBuddy(self.mods)
        layout.addWidget(self.mods)
        note = QLabel(trf('Only the duplicate patch check skips it, and only in the profile “{profile}”. Your mods, '
                          'plugins and load order don’t change. You can bring it back under Manage exclusions.',
                          profile=profile))
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.accept_button = QPushButton()
        self.accept_button.clicked.connect(self.accept)
        cancel = QPushButton(tr('Cancel'))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(self.accept_button)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)
        self.mods.currentTextChanged.connect(self._name_button)
        self.mods.setCurrentRow(0)

    def _name_button(self, name: str):
        # The button names the mod; a very long name is cut in the middle and stays whole in the list above.
        shown = self.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 260)
        self.accept_button.setText(trf('Exclude “{mod}”', mod=shown.replace('&', '&&')))
        self.accept_button.setEnabled(bool(name))

    def chosen(self) -> str:
        item = self.mods.currentItem()
        return item.text() if item is not None else ''


class ManageExclusionsDialog(QDialog):
    """The mods this profile leaves out of the duplicate check, and the way to bring them back."""

    def __init__(self, owner: DuplicateDialog, names: list[str], enabled: set[str], installed: set[str], profile: str):
        super().__init__(owner)
        self._owner = owner
        self._changed = False
        self.setWindowTitle(tr('Manage exclusions'))
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        heading = QLabel(trf('Left out of the duplicate patch check in the profile “{profile}”:', profile=profile))
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.mods = QListWidget()
        self.mods.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.mods.setAccessibleName(tr('Excluded mods'))
        for name in names:
            key = name.casefold()
            text = (name if key in enabled else
                    trf('{mod} (not enabled in this profile)', mod=name) if key in installed else
                    trf('{mod} (not installed under this name)', mod=name))
            self.mods.addItem(text)
            self.mods.item(self.mods.count() - 1).setData(Qt.ItemDataRole.UserRole, name)
        layout.addWidget(self.mods)
        self.note = QLabel(tr('No mods are excluded.'))
        self.note.setWordWrap(True)
        self.note.setVisible(not names)
        layout.addWidget(self.note)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.restore_button = QPushButton(tr('Restore selected'))
        self.restore_button.clicked.connect(self.restore)
        close = QPushButton(tr('Close'))
        close.clicked.connect(self.reject)
        buttons.addWidget(self.restore_button)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.mods.itemSelectionChanged.connect(lambda: self.restore_button.setEnabled(bool(self.mods.selectedItems())))
        self.restore_button.setEnabled(False)
        if names:
            self.mods.setCurrentRow(0)
        self.finished.connect(lambda _: self._owner.rescan() if self._changed else None)

    def restore(self):
        items = self.mods.selectedItems()
        if not items:
            return
        problem = self._owner._restore([item.data(Qt.ItemDataRole.UserRole) for item in items])
        if problem:
            self.note.setText(problem)
            self.note.show()
            return
        self._changed = True
        for item in items:
            self.mods.takeItem(self.mods.row(item))
        if not self.mods.count():
            self.note.setText(tr('No mods are excluded.'))
            self.note.show()
