#include "fomodpreviousdialogs.h"

#include "fomodinstallertext.h"

#include <QComboBox>
#include <QDialogButtonBox>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

#include <algorithm>
#include <initializer_list>

using namespace FomodLogger;

namespace
{

QString filled(const char* english, const std::initializer_list<std::pair<const char*, QString>>& values)
{
  QString text = installerText(english);
  for (const auto& [name, value] : values) {
    text.replace(QLatin1Char('{') + QLatin1String(name) + QLatin1Char('}'), value);
  }
  return text;
}

QString whereOf(const OptionPath& path)
{
  return std::get<0>(path) + QStringLiteral(" / ") + std::get<1>(path);
}

QTableWidget* makeTable(const QStringList& headers, const QString& name, QWidget* parent)
{
  auto* table = new QTableWidget(0, static_cast<int>(headers.size()), parent);
  table->setObjectName(name);
  table->setHorizontalHeaderLabels(headers);
  table->verticalHeader()->setVisible(false);
  table->setEditTriggers(QAbstractItemView::NoEditTriggers);
  table->setSelectionBehavior(QAbstractItemView::SelectRows);
  table->setSelectionMode(QAbstractItemView::SingleSelection);
  table->setTabKeyNavigation(false);
  table->setWordWrap(true);
  table->horizontalHeader()->setStretchLastSection(true);
  return table;
}

QTableWidgetItem* cell(const QString& text)
{
  auto* item = new QTableWidgetItem(text);
  item->setToolTip(Qt::convertFromPlainText(text));
  return item;
}

QString problemText(const Problem& problem, const std::vector<CurrentOption>& current)
{
  if (problem.target < 0 || problem.target >= static_cast<int>(current.size())) {
    return installerText("A choice points to an option that is not there.");
  }
  const OptionPath& path = current[problem.target].path;
  const QString name     = std::get<2>(path);
  const QString group    = std::get<1>(path);
  switch (problem.kind) {
  case PlanProblem::SameTarget:
    return filled("Two earlier choices point to the same option: {name}", {{"name", name}});
  case PlanProblem::OnlyOne:
    return filled("Only one option can be picked in \"{group}\".", {{"group", group}});
  case PlanProblem::Blocked:
    return filled("The installer requires or blocks \"{name}\" right now.", {{"name", name}});
  case PlanProblem::NeedsOne:
    return filled("\"{group}\" needs at least one option.", {{"group", group}});
  case PlanProblem::Unknown:
    break;
  }
  return installerText("A choice points to an option that is not there.");
}

}  // namespace

FindInstallDialog::FindInstallDialog(std::vector<PreviousInstall> installs,
                                     const std::vector<RankedInstall>& ranked,
                                     QWidget* parent)
    : QDialog(parent), m_Installs(std::move(installs))
{
  setWindowTitle(installerText("Find previous installation"));
  setSizeGripEnabled(true);
  auto* layout = new QVBoxLayout(this);

  auto* intro = new QLabel(installerText("Only installs recorded in this MO2 instance are "
                                         "listed, closest first. Nothing is selected for "
                                         "you."),
                           this);
  intro->setWordWrap(true);
  layout->addWidget(intro);

  m_Filter = new QLineEdit(this);
  m_Filter->setObjectName(QStringLiteral("searchEdit"));
  m_Filter->setPlaceholderText(installerText("Search mods, versions, archives or choices"));
  m_Filter->setAccessibleName(m_Filter->placeholderText());
  m_Filter->setClearButtonEnabled(true);
  layout->addWidget(m_Filter);

  m_Table = makeTable({installerText("Mod"), installerText("Version"),
                       installerText("Archive"), installerText("Installed"),
                       installerText("Choices"), installerText("Why it is listed")},
                      QStringLiteral("installTable"), this);
  layout->addWidget(m_Table, 1);

  const QLocale locale = installerLocale();
  for (const RankedInstall& row : ranked) {
    const PreviousInstall& install = m_Installs.at(row.index);
    QStringList picked;
    for (const auto& [path, option] : install.options) {
      if (option.selected && option.stepVisible) {
        picked.append(std::get<2>(path));
      }
    }
    QStringList reasons;
    if (install.imported) {
      reasons.append(installerText("Imported"));
    } else if (install.guessed) {
      reasons.append(installerText("Rebuilt from the archive"));
    }
    if (row.sameName) {
      reasons.append(installerText("Same mod name"));
    }
    if (row.sameArchive) {
      reasons.append(installerText("Same archive file"));
    }
    if (row.sameNexus) {
      reasons.append(installerText("Same Nexus page"));
    }
    reasons.append(filled("{shared} of {total} options in common",
                          {{"shared", locale.toString(row.shared)},
                           {"total", locale.toString(row.total)}}));
    const QString when =
        locale.toString(install.completedAt.toLocalTime(), QLocale::ShortFormat);
    const int at = m_Table->rowCount();
    m_Table->insertRow(at);
    m_Table->setItem(at, 0, cell(install.modName));
    m_Table->setItem(at, 1, cell(install.version));
    m_Table->setItem(at, 2, cell(install.archive));
    m_Table->setItem(at, 3, cell(when));
    QTableWidgetItem* choices =
        cell(filled("{n} picked", {{"n", locale.toString(picked.size())}}));
    choices->setToolTip(Qt::convertFromPlainText(picked.mid(0, 30).join(QLatin1Char('\n'))));
    m_Table->setItem(at, 4, choices);
    m_Table->setItem(at, 5, cell(reasons.join(QStringLiteral(" · "))));
    m_Rows.push_back(row.index);
    m_Search.push_back((install.modName + QLatin1Char('\n') + install.version +
                        QLatin1Char('\n') + install.archive + QLatin1Char('\n') +
                        picked.join(QLatin1Char('\n')))
                           .toCaseFolded());
  }
  m_Table->resizeColumnsToContents();
  for (int column = 0; column < 3; ++column) {
    m_Table->setColumnWidth(column, std::min(m_Table->columnWidth(column), 260));
  }

  auto* empty = new QLabel(installerText("No installs were found."), this);
  empty->setObjectName(QStringLiteral("emptyLabel"));
  empty->setVisible(m_Table->rowCount() == 0);
  layout->addWidget(empty);

  auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, this);
  m_Review = buttons->addButton(installerText("Review previous choices"),
                                QDialogButtonBox::AcceptRole);
  m_Review->setObjectName(QStringLiteral("reviewBtn"));
  m_Review->setDefault(true);
  buttons->button(QDialogButtonBox::Cancel)->setText(installerText("Cancel"));
  layout->addWidget(buttons);

  connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
  connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
  connect(m_Filter, &QLineEdit::textChanged, this,
          [this](const QString& text) { filter(text); });
  connect(m_Table, &QTableWidget::itemSelectionChanged, this, [this]() { updateButton(); });
  connect(m_Table, &QTableWidget::itemDoubleClicked, this, [this]() {
    if (m_Review->isEnabled()) {
      accept();
    }
  });
  updateButton();
  resize(960, 520);
}

const PreviousInstall* FindInstallDialog::chosen() const
{
  const QList<QTableWidgetItem*> selected = m_Table->selectedItems();
  if (selected.isEmpty() || m_Table->isRowHidden(selected.first()->row())) {
    return nullptr;
  }
  return &m_Installs.at(m_Rows.at(selected.first()->row()));
}

void FindInstallDialog::filter(const QString& text)
{
  const QString wanted = text.trimmed().toCaseFolded();
  for (int row = 0; row < m_Table->rowCount(); ++row) {
    m_Table->setRowHidden(row, !wanted.isEmpty() && !m_Search.at(row).contains(wanted));
  }
  if (chosen() == nullptr) {
    m_Table->clearSelection();
  }
  updateButton();
}

void FindInstallDialog::updateButton()
{
  m_Review->setEnabled(chosen() != nullptr);
}

ReviewChoicesDialog::ReviewChoicesDialog(const PreviousInstall& previous,
                                         std::vector<CurrentOption> current,
                                         QWidget* parent)
    : QDialog(parent), m_Current(std::move(current))
{
  setWindowTitle(installerText("Review previous choices"));
  setSizeGripEnabled(true);
  ask = [this](const QString& title, const QString& text) {
    QMessageBox box(QMessageBox::Question, title, text,
                    QMessageBox::Yes | QMessageBox::No, this);
    box.setTextFormat(Qt::PlainText);
    box.setDefaultButton(QMessageBox::No);
    return box.exec() == QMessageBox::Yes;
  };
  tell = [this](const QString& title, const QString& text) {
    QMessageBox box(QMessageBox::Warning, title, text, QMessageBox::Ok, this);
    box.setTextFormat(Qt::PlainText);
    box.exec();
  };
  m_Rows = buildReview(previous, m_Current);

  auto* layout = new QVBoxLayout(this);
  QString explain =
      previous.imported || previous.guessed
          ? installerText("This record was imported or rebuilt, so nothing is filled in "
                          "for you.")
          : installerText("Only exact matches are filled in.");
  explain += QLatin1Char(' ') +
             installerText("Choices are applied page by page. Anything the installer "
                           "hides, blocks or requires stays as the installer decides.");
  auto* intro = new QLabel(explain, this);
  intro->setWordWrap(true);
  layout->addWidget(intro);

  m_Table = makeTable({installerText("Previous choice"), installerText("Current choice"),
                       installerText("Status"), installerText("Page and group")},
                      QStringLiteral("reviewTable"), this);
  layout->addWidget(m_Table, 1);

  for (const ReviewRow& row : m_Rows) {
    const int at = m_Table->rowCount();
    m_Table->insertRow(at);
    const OptionPath& where =
        row.hasPrevious ? row.previous : m_Current.at(row.suggestion).path;
    QString was = QStringLiteral("—");
    if (row.hasPrevious) {
      was = row.picked ? std::get<2>(row.previous)
                       : filled("{name} (was not ticked)",
                                {{"name", std::get<2>(row.previous)}});
    }
    QString status;
    switch (row.status) {
    case MatchStatus::Exact:
      status = installerText("Exact match");
      break;
    case MatchStatus::Renamed:
      status = installerText("Possible rename");
      break;
    case MatchStatus::Gone:
      status = installerText("No longer available");
      break;
    case MatchStatus::New:
      status = installerText("New option");
      break;
    }
    m_Table->setItem(at, 0, cell(was));
    m_Table->setItem(at, 2, cell(status));
    m_Table->setItem(at, 3, cell(whereOf(where)));
    if (!row.hasPrevious) {
      m_Table->setItem(at, 1, cell(std::get<2>(where)));
      m_Combos.push_back(nullptr);
      continue;
    }

    // Offered targets: the suggestion, then the rest of that page and group, then of
    // that page, then everything when the page itself is gone.
    const OptionPath& near =
        row.suggestion >= 0 ? m_Current.at(row.suggestion).path : row.previous;
    std::vector<int> targets;
    const auto offer = [&](const std::function<bool(const OptionPath&)>& fits) {
      for (int i = 0; i < static_cast<int>(m_Current.size()); ++i) {
        if (fits(m_Current[i].path) &&
            std::find(targets.begin(), targets.end(), i) == targets.end()) {
          targets.push_back(i);
        }
      }
    };
    if (row.suggestion >= 0) {
      targets.push_back(row.suggestion);
    }
    offer([&](const OptionPath& path) {
      return std::get<0>(path) == std::get<0>(near) && std::get<1>(path) == std::get<1>(near);
    });
    offer([&](const OptionPath& path) { return std::get<0>(path) == std::get<0>(near); });
    if (targets.empty()) {
      offer([](const OptionPath&) { return true; });
    }

    auto* combo = new QComboBox(m_Table);
    combo->setAccessibleName(installerText("Current choice") + QStringLiteral(": ") + was);
    combo->setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
    combo->setMinimumContentsLength(24);
    combo->setFocusPolicy(Qt::StrongFocus);
    combo->addItem(installerText("Keep current"), -1);
    for (const int target : targets) {
      const OptionPath& path = m_Current[target].path;
      QString label          = describe(target);
      if (std::get<0>(path) != std::get<0>(where) || std::get<1>(path) != std::get<1>(where)) {
        label += QStringLiteral("  [") + whereOf(path) + QLatin1Char(']');
      }
      combo->addItem(label, target);
    }
    combo->setCurrentIndex(std::max(0, combo->findData(row.mapped)));
    m_Table->setCellWidget(at, 1, combo);
    m_Combos.push_back(combo);
  }
  m_Table->setColumnWidth(0, 260);
  m_Table->setColumnWidth(1, 300);
  m_Table->setColumnWidth(2, 150);
  m_Table->resizeRowsToContents();

  auto* buttons = new QDialogButtonBox(QDialogButtonBox::Cancel, this);
  buttons->button(QDialogButtonBox::Cancel)->setText(installerText("Cancel"));
  QPushButton* exact = buttons->addButton(installerText("Use all exact matches"),
                                          QDialogButtonBox::ResetRole);
  exact->setObjectName(QStringLiteral("exactBtn"));
  exact->setAutoDefault(false);
  QPushButton* keep = buttons->addButton(installerText("Keep all current"),
                                         QDialogButtonBox::ResetRole);
  keep->setObjectName(QStringLiteral("keepBtn"));
  keep->setAutoDefault(false);
  QPushButton* apply =
      buttons->addButton(installerText("Apply choices"), QDialogButtonBox::AcceptRole);
  apply->setObjectName(QStringLiteral("applyBtn"));
  apply->setDefault(true);
  layout->addWidget(buttons);

  connect(buttons, &QDialogButtonBox::accepted, this, [this]() { accept(); });
  connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
  connect(exact, &QPushButton::clicked, this, [this]() {
    for (std::size_t r = 0; r < m_Rows.size(); ++r) {
      if (m_Combos[r] != nullptr && m_Rows[r].status == MatchStatus::Exact) {
        m_Combos[r]->setCurrentIndex(
            std::max(0, m_Combos[r]->findData(m_Rows[r].suggestion)));
      }
    }
  });
  connect(keep, &QPushButton::clicked, this, [this]() {
    for (QComboBox* combo : m_Combos) {
      if (combo != nullptr) {
        combo->setCurrentIndex(0);
      }
    }
  });
  resize(1040, 600);
}

std::vector<int> ReviewChoicesDialog::mapping() const
{
  std::vector<int> mapped;
  for (const QComboBox* combo : m_Combos) {
    mapped.push_back(combo == nullptr ? -1 : combo->currentData().toInt());
  }
  return mapped;
}

QString ReviewChoicesDialog::describe(int option) const
{
  return std::get<2>(m_Current.at(option).path);
}

void ReviewChoicesDialog::accept()
{
  m_Plan                        = {};
  const std::vector<int> mapped = mapping();
  Plan plan                     = validatePlan(m_Rows, mapped, m_Current);
  if (!plan.problems.empty()) {
    QStringList lines;
    for (const Problem& problem : plan.problems) {
      lines.append(problemText(problem, m_Current));
    }
    lines.removeDuplicates();
    tell(installerText("Review previous choices"),
         installerText("These choices can't be applied together. Nothing was changed.") +
             QStringLiteral("\n\n") + lines.mid(0, 12).join(QLatin1Char('\n')));
    return;
  }
  if (plan.choices.empty()) {
    tell(installerText("Review previous choices"),
         installerText("Nothing to apply: every choice is set to Keep current."));
    return;
  }
  if (!plan.changedRows.empty()) {
    QStringList lines;
    for (const int r : plan.changedRows) {
      lines.append(std::get<2>(m_Rows[r].previous) + QStringLiteral(" → ") +
                   describe(mapped[r]));
    }
    QString list = lines.mid(0, 15).join(QLatin1Char('\n'));
    if (lines.size() > 15) {
      list += QStringLiteral("\n…");
    }
    if (!ask(installerText("Confirm changed choices"),
             installerText("These earlier choices were matched to a different option. "
                           "Apply them?") +
                 QStringLiteral("\n\n") + list)) {
      return;
    }
  }
  m_Plan = std::move(plan);
  QDialog::accept();
}
