"""Find previous installation: pick an earlier record from this MO2 instance and read its choices beside the
current ones. Reference only: nothing is installed, selected or written."""

from __future__ import annotations

from typing import Any, Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFrame, QHeaderView, QLineEdit, QPushButton, QStackedWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..core import saved_choices as sc
from ..i18n import N_, fmt_number, language, tr, tr_known, trf
from .compare_dialog import _day, _label

_ROLE = Qt.ItemDataRole.UserRole
_STATUS = {sc.EXACT: N_("Exact match"), sc.RENAMED: N_("Possible rename"), sc.GONE: N_("No longer available"),
           sc.NEW: N_("New option")}
_VALUES = {sc.PICKED: N_("Picked"), sc.NOT_PICKED: N_("Not picked"), sc.SKIPPED: N_("Page skipped"),
           sc.FORCED: N_("Set by the installer")}


def _archive_name(event: dict[str, Any]) -> str:
    return str((event.get("source") or {}).get("archive") or "").replace("\\", "/").rsplit("/", 1)[-1]


def _reason_text(row: dict[str, Any]) -> str:
    words = {"name": tr("Same mod name"), "archive": tr("Same archive"), "nexus": tr("Same Nexus ID")}
    parts = [words[reason] for reason in row["reasons"]]
    parts.append(trf("{shared} of {total} option names match", shared=fmt_number(row["shared"]),
                     total=fmt_number(row["total"])))
    return " · ".join(parts)


def _table(headers: list[str], name: str) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setObjectName(name)
    tree.setColumnCount(len(headers))
    tree.setHeaderLabels(headers)
    tree.setAccessibleName(headers[0])
    tree.setAlternatingRowColors(True)
    tree.setFrameShape(QFrame.Shape.NoFrame)
    header = tree.header()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for column in range(1, len(headers)):
        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
    return tree


class PreviousInstallDialog(QDialog):
    """``source()`` returns {"events": [...], "instance": id, "target": the mod's current record or None}."""

    def __init__(self, parent: QWidget, source: Callable[[], dict[str, Any]]):
        super().__init__(parent)
        self.setWindowTitle(tr("Find previous installation"))
        self.setObjectName("previousInstallDialog")
        self._source = source
        self._target: dict[str, Any] | None = None
        self._rows: list[dict[str, Any]] = []
        self.result: dict[str, Any] | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        self.heading = _label("", "hint")
        layout.addWidget(self.heading)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)

        find = QWidget()
        find_layout = QVBoxLayout(find)
        find_layout.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search by mod, version or archive"))
        self.search.setClearButtonEnabled(True)
        find_layout.addWidget(self.search)
        self.table = _table([tr("Mod", "the label before a picker of mods"), tr("Version"), tr("Archive"),
                             tr("Installed"), tr("Choices")], "previousInstalls")
        self.table.setRootIsDecorated(False)
        find_layout.addWidget(self.table, 1)
        self.why = _label("", "hint")
        find_layout.addWidget(self.why)
        self.pages.addWidget(find)

        compare = QWidget()
        compare_layout = QVBoxLayout(compare)
        compare_layout.setContentsMargins(0, 0, 0, 0)
        compare_layout.addWidget(_label(tr("For reference only: nothing here changes your mod. To use these choices, "
                                           "reinstall the mod and pick them in the installer."), "hint"))
        self.tree = _table([tr("Page · group · option"), tr("Previous choice"), tr("Current choice"),
                            tr("Status")], "previousChoices")
        for column in (1, 2, 3):      # as wide as their words, so the option names keep the rest
            self.tree.header().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        compare_layout.addWidget(self.tree, 1)
        self.pages.addWidget(compare)

        buttons = QDialogButtonBox()
        self.review_button = QPushButton(tr("Review previous choices"))
        self.review_button.setObjectName("action")
        self.review_button.setAutoDefault(False)
        self.back_button = QPushButton(tr("Back to the list"))
        self.back_button.setObjectName("tool")
        self.back_button.setAutoDefault(False)
        buttons.addButton(self.review_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(self.back_button, QDialogButtonBox.ButtonRole.ActionRole)
        close = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        close.setObjectName("tool")
        close.setAutoDefault(False)
        if language() != "en":
            close.setText(tr("Close", "a button"))
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        self.resize(900, 560)
        self.setPalette(parent.palette())

        self.search.textChanged.connect(self._filter)
        self.table.itemSelectionChanged.connect(self._selected)
        self.table.itemActivated.connect(lambda *_: self._review())
        self.review_button.clicked.connect(self._review)
        self.back_button.clicked.connect(self._back)
        self.reload()

    def retheme(self) -> None:
        self.setPalette(self.parentWidget().palette())

    def reload(self) -> None:
        """Read the records again; nothing is preselected."""

        data = self._source()
        self._target = data.get("target")
        self._rows = (sc.find_candidates(data["events"], data["instance"], self._target)
                      if self._target is not None else [])
        self.result = None
        self.table.clear()
        for index, row in enumerate(self._rows):
            event = row["event"]
            item = QTreeWidgetItem([event.get("mod", {}).get("name", ""), event.get("mod", {}).get("version", ""),
                                    _archive_name(event), _day(event.get("completed_at")),
                                    fmt_number(row["picked"])])
            item.setData(0, _ROLE, index)
            why = _reason_text(row)
            for column in range(5):
                item.setToolTip(column, why)
            self.table.addTopLevelItem(item)
        for column, width in ((1, 80), (2, 240), (3, 110), (4, 70)):
            self.table.setColumnWidth(column, width)
        name = self._target.get("mod", {}).get("name", "") if self._target is not None else ""
        if self._rows:
            self.heading.setText(trf("Earlier installs in this MO2 instance, best guesses for “{mod}” first. "
                                     "Pick one.", mod=name))
        else:
            self.heading.setText(tr("No other installation is recorded in this MO2 instance."))
        self.search.clear()
        self._back()

    def _filter(self, text: str) -> None:
        needle = text.casefold().strip()
        for position in range(self.table.topLevelItemCount()):
            item = self.table.topLevelItem(position)
            item.setHidden(bool(needle) and not any(needle in item.text(column).casefold() for column in range(3)))
        self._selected()

    def _chosen(self) -> dict[str, Any] | None:
        chosen = [item for item in self.table.selectedItems() if not item.isHidden()]
        return self._rows[chosen[0].data(0, _ROLE)] if chosen else None

    def _selected(self) -> None:
        row = self._chosen()
        self.why.setText(_reason_text(row) if row else "")
        self.review_button.setEnabled(row is not None and self.pages.currentIndex() == 0)

    def _back(self) -> None:
        self.pages.setCurrentIndex(0)
        self.back_button.setVisible(False)
        self.review_button.setVisible(True)
        self._selected()

    def _review(self) -> None:
        row = self._chosen()
        if row is None or self._target is None:
            return
        self.result = sc.review(row["event"], self._target)
        self.tree.clear()
        for page in self.result["pages"]:
            page_item = QTreeWidgetItem([page["name"]])
            self.tree.addTopLevelItem(page_item)
            for group in page["groups"]:
                group_item = QTreeWidgetItem([group["name"]])
                page_item.addChild(group_item)
                for entry in group["rows"]:
                    group_item.addChild(self._entry(entry))
        self.tree.expandAll()
        self.pages.setCurrentIndex(1)
        self.back_button.setVisible(True)
        self.review_button.setVisible(False)

    @staticmethod
    def _entry(entry: dict[str, Any]) -> QTreeWidgetItem:
        previous = tr_known(_VALUES[entry["previous"]]) if entry["previous"] else "—"
        if entry["previous_name"] and entry["previous_name"] != entry["current_name"] and entry["current_name"]:
            previous = f"{previous} · {entry['previous_name']}"
        current = tr_known(_VALUES[entry["current"]]) if entry["current"] else "—"
        item = QTreeWidgetItem([entry["current_name"] or entry["previous_name"], previous, current,
                                tr_known(_STATUS[entry["status"]])])
        item.setToolTip(0, item.text(0))
        if entry["previous_where"]:
            was = " · ".join(entry["previous_where"])
            for column in range(4):
                item.setToolTip(column, trf("Was under: {place}", place=was))
        return item
