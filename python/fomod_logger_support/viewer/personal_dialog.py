"""Personal choices dialog; archive work stays off the UI thread."""
from __future__ import annotations

from pathlib import Path
import re
from threading import Event
from typing import cast

from PyQt6.QtCore import QCoreApplication, QThread, Qt
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
                             QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout)

from ..archive import personal, sevenzip
from ..core import personal_choices
from ..i18n import tr, trf
from . import model


class _ArchiveJob(QThread):
    def __init__(self, operation, path, mod_root, option_key, fingerprint, dll):
        super().__init__()
        self.operation, self.path, self.mod_root = operation, path, mod_root
        self.option_key, self.fingerprint, self.dll = option_key, fingerprint, dll
        self.cancel_event = Event()
        self.result = None
        self.error = None

    def run(self):
        try:
            if self.operation == "load":
                self.result = personal.list_options(self.path, sevenzip_dll=self.dll, cancel=self.cancel_event)
            else:
                self.result = personal.compare_option(self.path, self.mod_root, self.option_key, self.fingerprint,
                                                      sevenzip_dll=self.dll, cancel=self.cancel_event)
        except Exception as error:
            self.error = error


class PersonalDialog(QDialog):
    def __init__(self, database: Path, event: dict, profile: str, archive_path: Path | None,
                 mod_root: Path | None, parent=None):
        super().__init__(parent)
        self.database, self.install_event, self.profile = Path(database), event, profile
        self.archive_path = Path(archive_path) if archive_path else None
        self.mod_root = Path(mod_root) if mod_root else None
        self._job = None
        self._close_pending = False
        self._fingerprint = None
        self._options = {}
        self._showing_comparison = False
        data = personal_choices.load(self.database, event["event_id"], profile)
        self._rows = {(r["fingerprint"], r["key"]): dict(r) for r in data["options"]}
        self.setWindowTitle(" · ".join((tr("My choices"), event["mod"]["name"], profile)))
        self.resize(860, 720)
        layout = QVBoxLayout(self)
        heading = QLabel()
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setText(trf("Mod: {mod} · Profile: {profile} · Record: {date}", mod=event["mod"]["name"], profile=profile, date=model.format_date(event["completed_at"])))
        heading.setWordWrap(True)
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        layout.addWidget(heading)
        info = QLabel(tr("Your notes are separate from installer records. Blank fields and Unknown mean you haven't recorded a choice."))
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addWidget(QLabel(tr("What I remember")))
        self.remembered = QPlainTextEdit(data["remembered"])
        self.remembered.setMaximumHeight(70)
        layout.addWidget(self.remembered)
        layout.addWidget(QLabel(tr("For next time")))
        self.next_time = QPlainTextEdit(data["next_time"])
        self.next_time.setMaximumHeight(70)
        layout.addWidget(self.next_time)
        buttons = QHBoxLayout()
        self.choose = QPushButton(tr("Choose archive…"))
        self.choose.clicked.connect(self._choose_archive)
        self.load_button = QPushButton(tr("Load options"))
        self.load_button.clicked.connect(self._load_options)
        self.compare = QPushButton(tr("Compare files"))
        self.compare.clicked.connect(self._compare)
        for b in (self.choose, self.load_button, self.compare):
            buttons.addWidget(b)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.path_label = QLabel()
        self.path_label.setTextFormat(Qt.TextFormat.PlainText)
        self.path_label.setWordWrap(True)
        layout.addWidget(self.path_label)
        self.scope = QLabel(tr("Loaded options belong to the selected archive. Saved entries from other archives are also shown."))
        self.scope.setWordWrap(True)
        layout.addWidget(self.scope)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Archive and option"), tr("What I remember"), tr("For next time")])
        self.table.horizontalHeader().setMinimumSectionSize(132)
        self.table.horizontalHeader().setStretchLastSection(False)
        for column in (1, 2):
            self.table.horizontalHeader().setSectionResizeMode(column, self.table.horizontalHeader().ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, self.table.horizontalHeader().ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.table, 1)
        self.status = QPlainTextEdit(tr("File comparison checks the current mod folder only. It cannot establish past choices."))
        self.status.setReadOnly(True)
        self.status.setMinimumHeight(120)
        self.status.setMaximumHeight(180)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(tr("Save"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self._show_path()
        self._render()

    def _show_path(self):
        self.path_label.setText(trf("Candidate archive: {path}", path=str(self.archive_path)) if self.archive_path else tr("No archive selected."))
        self.load_button.setEnabled(self.archive_path is not None and self._job is None)
        self.compare.setEnabled(self._fingerprint is not None and self.mod_root is not None and self._job is None)

    def _choose_archive(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose an archive"), str(self.archive_path or ""), tr("Archives (*.zip *.7z *.rar);;All files (*)"))
        if path:
            self._showing_comparison = False
            self._rows = {identity: row for identity, row in self._rows.items()
                          if row["remembered"] != "unknown" or row["next_time"] != "unknown"}
            self.archive_path = Path(path)
            self.status.setPlainText(tr("Archive changed. Load its options to compare them."))
            self._fingerprint = None
            self._options = {}
            self._show_path()
            self._render()

    @staticmethod
    def _option_label(item):
        context = item.get("context")
        if context is None:
            # Old records contain only the text shown when they were saved.
            return item["label"]
        positions = re.fullmatch(r"step:(\d+)/group:(\d+)/option:(\d+)", item["key"])
        numbers = tuple(int(n) + 1 for n in positions.groups()) if positions else (0, 0, 0)
        label = trf("{step} (step {step_number}) · {group} (group {group_number}) · {option} (option {option_number})", step=context["step"], group=context["group"], option=context["option"], step_number=numbers[0], group_number=numbers[1], option_number=numbers[2])
        if context["destination"]:
            label += "\n" + trf("Example destination: {path}", path=context["destination"])
        return label[:4000]

    def _render(self):
        self.table.setRowCount(0)
        for (fingerprint, key), item in self._rows.items():
            row = self.table.rowCount()
            self.table.insertRow(row)
            source = tr("Loaded archive") if fingerprint == self._fingerprint else tr("Saved entry")
            label = QTableWidgetItem(trf("{source}\n{option}", source=source, option=self._option_label(item)))
            label.setToolTip(trf("Archive fingerprint: {fingerprint}\nOption reference: {key}", fingerprint=fingerprint, key=key))
            label.setData(Qt.ItemDataRole.UserRole, (fingerprint, key))
            self.table.setItem(row, 0, label)
            for col, field in ((1, "remembered"), (2, "next_time")):
                combo = QComboBox()
                states = ((tr("Unknown"), "unknown"), (tr("Picked"), "picked"), (tr("Skipped"), "skipped")) if field == "remembered" else ((tr("Undecided"), "unknown"), (tr("Pick"), "picked"), (tr("Skip"), "skipped"))
                for text, value in states:
                    combo.addItem(text, value)
                combo.setCurrentIndex(combo.findData(item[field]))
                combo.currentIndexChanged.connect(lambda _i, c=combo, r=item, f=field: r.__setitem__(f, c.currentData()))
                self.table.setCellWidget(row, col, combo)
        self.table.resizeRowsToContents()
        self.table.setEnabled(self._job is None)

    def _start(self, operation, key=""):
        self._showing_comparison = False
        dll = sevenzip.find_sevenzip_dll(QCoreApplication.applicationDirPath())
        self._job = _ArchiveJob(operation, self.archive_path, self.mod_root, key, self._fingerprint, dll)
        self.table.setEnabled(False)
        self.choose.setEnabled(False)
        self.load_button.setEnabled(False)
        self.compare.setEnabled(False)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(False)
        self.status.setPlainText(tr("Reading the archive…"))
        self._job.finished.connect(self._completed)
        self._job.start()

    def _load_options(self):
        if self.archive_path and self._job is None:
            self._start("load")

    def _selection_changed(self):
        if self._showing_comparison:
            self._showing_comparison = False
            self.status.setPlainText(tr("Selection changed. Compare files to check this option."))

    def _compare(self):
        selected = self.table.currentRow()
        item = self.table.item(selected, 0) if selected >= 0 else None
        identity = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not identity or identity[0] != self._fingerprint or identity[1] not in self._options:
            self.status.setPlainText(tr("Select an option from the current archive first."))
            return
        self._comparison_label = self._option_label(self._rows[identity])
        self._start("compare", identity[1])

    def _completed(self):
        job = self._job
        self._job = None
        self.table.setEnabled(True)
        self.choose.setEnabled(True)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(True)
        if self._close_pending:
            job.deleteLater()
            super().reject()
            return
        if job.error:
            code = getattr(job.error, "code", "")
            if code == "changed_archive":
                self._fingerprint = None
                self._options = {}
                self.status.setPlainText(tr("The archive changed. Load its options again before comparing files."))
                self._render()
            elif code in ("too_big", "timeout"):
                self.status.setPlainText(tr("The archive exceeds the comparison limits or took too long. No conclusion was made."))
            else:
                self.status.setPlainText(tr("Couldn't read the archive or compare files. Check that the archive and mod folder are available, then try again."))
        elif job.operation == "load" and len(set((job.result.fingerprint, o.key) for o in job.result.options) | {identity for identity, row in self._rows.items() if row["remembered"] != "unknown" or row["next_time"] != "unknown"}) > 500:
            self._fingerprint = None
            self._options = {}
            self.status.setPlainText(tr("Too many options to display here. Your saved notes are still available."))
            self._render()
        elif job.operation == "load":
            self._rows = {identity: row for identity, row in self._rows.items()
                          if row["remembered"] != "unknown" or row["next_time"] != "unknown"}
            self._fingerprint = job.result.fingerprint
            self._options = {o.key: o for o in job.result.options}
            for option in job.result.options:
                identity = (self._fingerprint, option.key)
                context = {"step": option.step[:4000], "group": option.group[:4000],
                           "option": option.name[:4000],
                           "destination": ((option.files[0].destination or option.files[0].source)[:4000]
                                           if option.files else "")}
                row = self._rows.setdefault(identity, {"fingerprint": identity[0], "key": identity[1],
                                                       "label": option.name[:4000], "remembered": "unknown",
                                                       "next_time": "unknown"})
                # Refresh old-format labels only after matching the full archive fingerprint.
                row["context"] = context
            self._render()
            self.status.setPlainText(tr("Archive options loaded. These do not establish what was offered or chosen during installation."))
        else:
            comparison = cast(personal.Comparison, job.result)
            labels = {"exact": tr("Matches"), "missing": tr("Missing", "file absent from current mod folder"), "different": tr("Different"), "unchecked": tr("Not checked")}
            lines = [trf("Compared: {option}", option=self._comparison_label), tr("Current mod folder and selected archive. This does not establish past choices.")]
            lines.extend(trf("{status} — Mod: {destination}\n  Archive: {source}", status=labels.get(f.status, tr("Not checked")), destination=f.destination, source=f.source) for f in comparison.files[:500])
            if comparison.unchecked:
                lines.append(tr("Some files could not be checked, including files over the size limit. Their result is unknown."))
            if len(comparison.files) > 500:
                lines.append(tr("Only the first 500 file results are shown."))
            self.status.setPlainText("\n".join(lines) if comparison.files else tr("No files could be compared for this option."))
            self._showing_comparison = True
        self._show_path()
        job.deleteLater()

    def _save(self):
        try:
            personal_choices.save(self.database, self.install_event["event_id"], self.profile, self.remembered.toPlainText(),
                                  self.next_time.toPlainText(), list(self._rows.values()))
        except Exception as error:
            QMessageBox.warning(self, tr("My choices"), trf("Couldn't save your choices: {error}", error=str(error)))
            return
        super().accept()

    def reject(self):
        if self._job is not None:
            self._close_pending = True
            self._job.cancel_event.set()
            self.status.setPlainText(tr("Stopping archive work…"))
            return
        super().reject()

    def closeEvent(self, event):
        if self._job is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
