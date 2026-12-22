// Test of "Find previous installation" without MO2: the matching rules, the all-or-nothing
// check, the language lookup and the two screens themselves. Nothing is put on the
// desktop. Build with -DFOMOD_LOGGER_BUILD_NATIVE_TESTS=ON (target previous_dialogs_test).
// It exits 0 when everything passes; with a folder as argument it also saves pictures of
// the screens there, and with a locale folder and a code as well, in that language.

#include "fomodchoicereview.h"
#include "fomodinstallertext.h"
#include "fomodpreviousdialogs.h"

#include <QApplication>
#include <QComboBox>
#include <QDir>
#include <QFile>
#include <QLineEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QTemporaryDir>

#include <cstdio>

using namespace FomodLogger;

namespace
{

int failures = 0;

void check(bool condition, const char* expression, int line)
{
  if (!condition) {
    ++failures;
    std::fprintf(stderr, "FAILED line %d: %s\n", line, expression);
  }
}
#define CHECK(expression) check(static_cast<bool>(expression), #expression, __LINE__)

const QString kInstance(64, QLatin1Char('a'));
const QString kOtherInstance(64, QLatin1Char('b'));

OptionPath path(const QString& group, const QString& name, int n = 0,
                const QString& step = QStringLiteral("Patches"))
{
  return OptionPath(step, group, name, n);
}

PreviousInstall install(const QString& mod,
                        std::initializer_list<std::pair<OptionPath, PreviousOption>> options)
{
  PreviousInstall out;
  out.eventId     = mod;
  out.instanceId  = kInstance;
  out.modName     = mod;
  out.archive     = mod + QStringLiteral(".7z");
  out.version     = QStringLiteral("1.0");
  out.completedAt = QDateTime::fromString(QStringLiteral("2026-01-02T10:00:00Z"), Qt::ISODate);
  for (const auto& [key, value] : options) {
    out.options.emplace(key, value);
  }
  return out;
}

CurrentOption option(const OptionPath& p, int group = 0, GroupRule rule = GroupRule::Any)
{
  CurrentOption out;
  out.path  = p;
  out.group = group;
  out.rule  = rule;
  return out;
}

const PreviousOption kPicked{true, true, true};
const PreviousOption kNot{false, true, true};
const PreviousOption kForced{true, false, true};
const PreviousOption kHidden{true, true, false};

const ReviewRow* rowFor(const std::vector<ReviewRow>& rows, const QString& previousName)
{
  for (const ReviewRow& row : rows) {
    if (row.hasPrevious && std::get<2>(row.previous) == previousName) {
      return &row;
    }
  }
  return nullptr;
}

bool has(const Plan& plan, PlanProblem kind)
{
  for (const Problem& problem : plan.problems) {
    if (problem.kind == kind) {
      return true;
    }
  }
  return false;
}

void testReview()
{
  const PreviousInstall previous = install(
      QStringLiteral("Hub"),
      {{path("A", "Town"), kPicked},
       {path("A", "Harbor Patch"), kPicked},
       {path("A", "Gone thing entirely"), kPicked},
       {path("A", "Declined"), kNot},
       {path("A", "Not offered either way"), kNot},
       {path("A", "Forced"), kForced},
       {path("A", "Skipped"), kHidden},
       {path("B", "Moved"), kPicked}});
  std::vector<CurrentOption> current{
      option(path("A", "New thing")),          // 0
      option(path("A", "Harbor Patch v2")),    // 1
      option(path("A", "Town")),               // 2
      option(path("A", "Declined")),           // 3
      option(path("A", "Not offered either way")),  // 4
      option(path("A", "Forced")),             // 5
      option(path("A", "Skipped")),            // 6
      option(path("C", "Moved"), 1),           // 7
  };
  current[3].ticked = true;  // the installer would tick what was declined last time
  const auto rows   = buildReview(previous, current);

  const ReviewRow* town = rowFor(rows, QStringLiteral("Town"));
  CHECK(town && town->status == MatchStatus::Exact && town->mapped == 2 && town->picked);
  const ReviewRow* harbor = rowFor(rows, QStringLiteral("Harbor Patch"));
  CHECK(harbor && harbor->status == MatchStatus::Renamed && harbor->suggestion == 1 &&
        harbor->mapped == -1);  // a guess is never filled in
  const ReviewRow* gone = rowFor(rows, QStringLiteral("Gone thing entirely"));
  CHECK(gone && gone->status == MatchStatus::Gone && gone->mapped == -1);
  const ReviewRow* declined = rowFor(rows, QStringLiteral("Declined"));
  CHECK(declined && !declined->picked && declined->mapped == 3);
  CHECK(!rowFor(rows, QStringLiteral("Not offered either way")));
  CHECK(!rowFor(rows, QStringLiteral("Forced")));
  CHECK(!rowFor(rows, QStringLiteral("Skipped")));
  const ReviewRow* moved = rowFor(rows, QStringLiteral("Moved"));
  CHECK(moved && moved->status == MatchStatus::Renamed && moved->suggestion == 7 &&
        moved->mapped == -1);
  int added = 0;
  for (const ReviewRow& row : rows) {
    added += row.status == MatchStatus::New ? 1 : 0;
  }
  CHECK(added == 1);  // "New thing" only

  for (const bool imported : {true, false}) {
    PreviousInstall doubtful = previous;
    doubtful.imported        = imported;
    doubtful.guessed         = !imported;
    for (const ReviewRow& row : buildReview(doubtful, current)) {
      CHECK(row.mapped == -1);
    }
  }

  // The same label twice: matched by occurrence only while both sides list it as often.
  const PreviousInstall twice = install(
      QStringLiteral("Twice"), {{path("A", "Same", 0), kNot}, {path("A", "Same", 1), kPicked}});
  const auto both = buildReview(
      twice, {option(path("A", "Same", 0)), option(path("A", "Same", 1))});
  CHECK(rowFor(both, QStringLiteral("Same"))->mapped == 1);
  const auto thrice = buildReview(
      twice, {option(path("A", "Same", 0)), option(path("A", "Same", 1)),
              option(path("A", "Same", 2))});
  for (const ReviewRow& row : thrice) {
    CHECK(row.mapped == -1);
  }

  // The installer lists things in another order: names decide, not positions.
  const auto reordered =
      buildReview(previous, {option(path("A", "Town")), option(path("A", "New thing"))});
  CHECK(rowFor(reordered, QStringLiteral("Town"))->mapped == 0);
}

void testPlan()
{
  const PreviousInstall previous = install(
      QStringLiteral("Hub"), {{path("R", "One"), kPicked}, {path("R", "Old two"), kPicked},
                              {path("L", "Only"), kNot}});
  std::vector<CurrentOption> current{
      option(path("R", "One"), 0, GroupRule::ExactlyOne),
      option(path("R", "Two"), 0, GroupRule::ExactlyOne),
      option(path("L", "Only"), 1, GroupRule::AtLeastOne),
  };
  current[2].ticked = true;
  current[2].shown  = true;
  const auto rows   = buildReview(previous, current);
  std::vector<int> mapped(rows.size(), -1);
  const auto set = [&](const QString& name, int target) {
    for (std::size_t r = 0; r < rows.size(); ++r) {
      if (rows[r].hasPrevious && std::get<2>(rows[r].previous) == name) {
        mapped[r] = target;
        return;
      }
    }
    CHECK(false);
  };

  set(QStringLiteral("One"), 0);
  Plan plan = validatePlan(rows, mapped, current);
  CHECK(plan.problems.empty() && plan.choices.size() == 1 && plan.changedRows.empty());

  set(QStringLiteral("Old two"), 1);
  plan = validatePlan(rows, mapped, current);
  CHECK(has(plan, PlanProblem::OnlyOne) && plan.choices.empty());  // nothing partial

  set(QStringLiteral("Old two"), 0);
  plan = validatePlan(rows, mapped, current);
  CHECK(has(plan, PlanProblem::SameTarget) && plan.choices.empty());

  set(QStringLiteral("One"), -1);
  set(QStringLiteral("Old two"), 1);
  plan = validatePlan(rows, mapped, current);
  CHECK(plan.problems.empty() && plan.changedRows.size() == 1);  // to be confirmed

  set(QStringLiteral("Only"), 2);
  plan = validatePlan(rows, mapped, current);
  CHECK(has(plan, PlanProblem::NeedsOne) && plan.choices.empty());

  current[1].shown   = true;
  current[1].blocked = true;
  set(QStringLiteral("Only"), -1);
  plan = validatePlan(rows, mapped, current);
  CHECK(has(plan, PlanProblem::Blocked) && plan.choices.empty());

  mapped[0] = 99;
  CHECK(has(validatePlan(rows, mapped, current), PlanProblem::Unknown));
  CHECK(has(validatePlan(rows, {}, current), PlanProblem::Unknown));
}

void testDefaultTicks()
{
  using K          = OptionKind;
  const auto ticks = [](GroupRule rule, const std::vector<K>& kinds) {
    std::vector<int> out;
    const std::vector<bool> on = defaultTicks(rule, kinds);
    for (std::size_t i = 0; i < on.size(); ++i) {
      if (on[i]) {
        out.push_back(static_cast<int>(i));
      }
    }
    return out;
  };
  using V = std::vector<int>;
  // A group that needs a pick gets one even when nothing is recommended.
  CHECK(ticks(GroupRule::AtLeastOne, {K::Optional, K::Optional}) == V({0}));
  CHECK(ticks(GroupRule::ExactlyOne, {K::NotUsable, K::Optional}) == V({1}));
  CHECK(ticks(GroupRule::ExactlyOne, {K::NotUsable, K::CouldBeUsable}) == V({1}));
  CHECK(ticks(GroupRule::ExactlyOne, {K::NotUsable, K::NotUsable}) == V({0}));
  CHECK(ticks(GroupRule::AtLeastOne, {K::Optional, K::Recommended}) == V({1}));
  CHECK(ticks(GroupRule::ExactlyOne, {K::Optional, K::Recommended, K::Recommended}) == V({1}));
  CHECK(ticks(GroupRule::AtMostOne, {K::Recommended, K::Recommended}) == V({1}));
  CHECK(ticks(GroupRule::Any, {K::Recommended, K::Optional, K::Required}) == V({0, 2}));
  CHECK(ticks(GroupRule::Any, {K::Optional, K::Optional}) == V());
  CHECK(ticks(GroupRule::AtMostOne, {K::Optional}) == V());
  CHECK(ticks(GroupRule::All, {K::Optional, K::NotUsable}) == V({0, 1}));
  CHECK(ticks(GroupRule::Any, {}) == V());
}

void testRanking()
{
  PreviousInstall named = install(QStringLiteral("Hub"), {{path("A", "Town"), kPicked}});
  PreviousInstall similar =
      install(QStringLiteral("Other"), {{path("A", "Town"), kPicked}, {path("A", "Sea"), kNot}});
  PreviousInstall unrelated = install(QStringLiteral("Armor"), {{path("A", "Iron"), kPicked}});
  PreviousInstall archived = install(QStringLiteral("Renamed"), {{path("A", "Iron"), kPicked}});
  archived.archive         = QStringLiteral("hub.7z");
  PreviousInstall elsewhere = named;
  elsewhere.instanceId      = kOtherInstance;
  PreviousQuery query;
  query.instanceId      = kInstance;
  query.modNames        = {QStringLiteral("hub")};
  query.archiveFileName = QStringLiteral("C:/downloads/HUB.7z");
  const std::vector<PreviousInstall> installs{unrelated, similar, archived, elsewhere, named};
  const auto ranked =
      rankInstalls(installs, query, {option(path("A", "Town")), option(path("A", "Sea"))});
  CHECK(ranked.size() == 4);  // the other instance is not listed
  CHECK(ranked[0].index == 4 && ranked[0].sameName);
  CHECK(ranked[1].index == 2 && ranked[1].sameArchive);
  CHECK(ranked[2].index == 1 && ranked[2].shared == 2 && ranked[2].total == 2);
  CHECK(ranked[3].index == 0 && ranked[3].shared == 0);
}

QByteArray record(const QString& instance, const QString& mod, const char* source)
{
  return QStringLiteral(
             R"({"schema_version":1,"event_id":"%1","completed_at":"2026-01-02T10:00:00Z",)"
             R"("instance":{"id":"%2"},"mod":{"name":"%1","version":"2.0","nexus_id":7},)"
             R"("source":{"archive":"x.7z"%3},"steps":[{"name":"S","visible":true,)"
             R"("groups":[{"name":"G","options":[{"name":"O","selected":true}]}]}]})")
      .arg(mod, instance, QString::fromLatin1(source))
      .toUtf8();
}

void testListing()
{
  QTemporaryDir folder;
  const QDir data(folder.path());
  data.mkpath(kEventsFolder);
  const auto write = [&](const QString& name, const QByteArray& bytes) {
    QFile file(data.filePath(QString(kEventsFolder) + QLatin1Char('/') + name));
    CHECK(file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size());
  };
  write(QStringLiteral("own.json"), record(kInstance, QStringLiteral("own"), ""));
  write(QStringLiteral("built.json"),
        record(kInstance, QStringLiteral("built"), ",\"reconstructed\":true"));
  write(QStringLiteral("far.json"), record(kOtherInstance, QStringLiteral("far"), ""));
  write(QStringLiteral("bad.json"), QByteArray("{") + kInstance.toUtf8());
  const auto found = listInstalls(folder.path(), kInstance);
  CHECK(found.size() == 2);
  for (const PreviousInstall& each : found) {
    CHECK(each.version == QStringLiteral("2.0") && each.nexusId == 7);
    CHECK(each.guessed == (each.modName == QStringLiteral("built")));
  }
  CHECK(listInstalls(folder.path(), QString()).empty());
}

void testLanguage()
{
  CHECK(normalizeLanguage(QStringLiteral("ru_RU")) == QStringLiteral("ru"));
  CHECK(normalizeLanguage(QStringLiteral("zh-Hant")) == QStringLiteral("zh_TW"));
  CHECK(normalizeLanguage(QStringLiteral("zh_CN")) == QStringLiteral("zh_CN"));
  CHECK(normalizeLanguage(QStringLiteral("pt_PT")) == QStringLiteral("en"));
  CHECK(normalizeLanguage(QStringLiteral("pt")) == QStringLiteral("pt_BR"));
  CHECK(normalizeLanguage(QStringLiteral("de_DE.UTF-8")) == QStringLiteral("de"));
  CHECK(normalizeLanguage(QString()) == QStringLiteral("en"));
  QTemporaryDir folder;
  QFile ini(QDir(folder.path()).filePath(QStringLiteral("ModOrganizer.ini")));
  CHECK(ini.open(QIODevice::WriteOnly) && ini.write("[Settings]\nlanguage=ko_KR\n") > 0);
  ini.close();
  CHECK(mo2Language({ini.fileName()}, {QStringLiteral("de")}) == QStringLiteral("ko"));
  CHECK(mo2Language({QStringLiteral("nowhere.ini")}, {QStringLiteral("de")}) ==
        QStringLiteral("de"));
  QFile locale(QDir(folder.path()).filePath(QStringLiteral("de.json")));
  CHECK(locale.open(QIODevice::WriteOnly));
  locale.write(R"({"messages":[{"source":"Cancel","context":"installer","translation":"Abbrechen"},)"
               R"({"source":"Mod","translation":"wrong context"},)"
               R"({"source":"{n} picked","context":"installer","translation":"no placeholder"}]})");
  locale.close();
  loadInstallerText(folder.path(), QStringLiteral("de"));
  CHECK(installerText("Cancel") == QStringLiteral("Abbrechen"));
  CHECK(installerText("Mod") == QStringLiteral("Mod"));
  CHECK(installerText("{n} picked") == QStringLiteral("{n} picked"));
  loadInstallerText(folder.path(), QStringLiteral("it"));  // no file
  CHECK(installerText("Cancel") == QStringLiteral("Cancel"));
  loadInstallerText(folder.path(), QStringLiteral("en"));
}

template <typename T> T* child(QWidget& dialog, const char* name)
{
  T* found = dialog.findChild<T*>(QLatin1String(name));
  CHECK(found != nullptr);
  return found;
}

struct Screen
{
  PreviousInstall previous = install(
      QStringLiteral("Tamriel Patch Hub"),
      {{path("Towns", "Coldhaven"), kPicked},
       {path("Towns", "Olenveld"), kPicked},
       {path("Towns", "Old Harbor"), kPicked},
       {path("Towns", "Removed town"), kPicked}});
  std::vector<CurrentOption> current{
      option(path("Towns", "Coldhaven")), option(path("Towns", "Olenveld")),
      option(path("Towns", "Old Harbor - Remade")), option(path("Towns", "Brand new town"))};
};

int rowOf(QTableWidget* table, const QString& text)
{
  for (int row = 0; row < table->rowCount(); ++row) {
    if (table->item(row, 0) != nullptr && table->item(row, 0)->text() == text) {
      return row;
    }
  }
  CHECK(false);
  return 0;
}

QComboBox* comboAt(QTableWidget* table, const QString& previousName)
{
  return qobject_cast<QComboBox*>(table->cellWidget(rowOf(table, previousName), 1));
}

void save(QWidget& widget, const QString& folder, const QString& name)
{
  if (folder.isEmpty()) {
    return;
  }
  widget.setAttribute(Qt::WA_DontShowOnScreen);
  widget.show();
  QApplication::processEvents();
  CHECK(widget.grab().save(QDir(folder).filePath(name)));
  widget.hide();
}

void testScreens(const QString& pictures, const QString& suffix)
{
  Screen screen;
  {
    PreviousInstall second = install(QStringLiteral("Some armor"), {{path("A", "Iron"), kPicked}});
    PreviousQuery query;
    query.instanceId = kInstance;
    query.modNames   = {QStringLiteral("Tamriel Patch Hub (renamed)")};
    const std::vector<PreviousInstall> installs{second, screen.previous};
    FindInstallDialog find(installs, rankInstalls(installs, query, screen.current));
    auto* table  = child<QTableWidget>(find, "installTable");
    auto* review = child<QPushButton>(find, "reviewBtn");
    CHECK(table->rowCount() == 2 && table->item(0, 0)->text() == screen.previous.modName);
    CHECK(find.chosen() == nullptr && !review->isEnabled());  // nothing preselected
    save(find, pictures, QStringLiteral("find%1.png").arg(suffix));
    table->selectRow(0);
    CHECK(review->isEnabled() && find.chosen()->modName == screen.previous.modName);
    child<QLineEdit>(find, "searchEdit")->setText(QStringLiteral("armor"));
    CHECK(table->isRowHidden(0) && !table->isRowHidden(1));
    CHECK(find.chosen() == nullptr && !review->isEnabled());
    child<QLineEdit>(find, "searchEdit")->setText(QStringLiteral("olenveld"));
    CHECK(!table->isRowHidden(0) && table->isRowHidden(1));
  }
  {
    ReviewChoicesDialog review(screen.previous, screen.current);
    int asked = 0, told = 0;
    bool answer = false;
    review.ask  = [&](const QString&, const QString&) { ++asked; return answer; };
    review.tell = [&](const QString&, const QString&) { ++told; };
    auto* table = child<QTableWidget>(review, "reviewTable");
    CHECK(table->rowCount() == 5);
    CHECK(comboAt(table, "Coldhaven")->currentData().toInt() == 0);
    CHECK(comboAt(table, "Old Harbor")->currentData().toInt() == -1);
    save(review, pictures, QStringLiteral("review%1.png").arg(suffix));

    // A renamed choice confirmed by hand has to be confirmed again on applying.
    comboAt(table, "Old Harbor")->setCurrentIndex(1);
    review.accept();
    CHECK(asked == 1 && review.result() != QDialog::Accepted && review.plan().choices.empty());

    // Two earlier choices on one option: refused as a whole.
    comboAt(table, "Removed town")
        ->setCurrentIndex(comboAt(table, "Removed town")->findData(0));
    review.accept();
    CHECK(told == 1 && asked == 1 && review.plan().choices.empty());

    child<QPushButton>(review, "keepBtn")->click();
    review.accept();
    CHECK(told == 2 && review.result() != QDialog::Accepted);  // nothing to apply

    child<QPushButton>(review, "exactBtn")->click();
    CHECK(comboAt(table, "Coldhaven")->currentData().toInt() == 0);
    comboAt(table, "Old Harbor")->setCurrentIndex(1);
    answer = true;
    review.accept();
    CHECK(asked == 2 && review.result() == QDialog::Accepted);
    CHECK(review.plan().choices.size() == 3 && review.plan().changedRows.size() == 1);
  }
  {
    ReviewChoicesDialog review(screen.previous, screen.current);
    review.reject();
    CHECK(review.plan().choices.empty());  // cancel changes nothing
  }
  {
    PreviousInstall imported = screen.previous;
    imported.imported        = true;
    ReviewChoicesDialog review(imported, screen.current);
    for (const QComboBox* combo : review.findChildren<QComboBox*>()) {
      CHECK(combo->currentData().toInt() == -1);
    }
  }
}

}  // namespace

int main(int argc, char** argv)
{
  QApplication application(argc, argv);
  const QStringList arguments = application.arguments();
  testReview();
  testPlan();
  testDefaultTicks();
  testRanking();
  testListing();
  testLanguage();
  testScreens(QString(), QString());
  if (arguments.size() > 3) {
    loadInstallerText(arguments[2], arguments[3]);
  }
  if (arguments.size() > 1) {
    testScreens(arguments[1],
                arguments.size() > 3 ? QStringLiteral("-") + arguments[3] : QString());
  }
  if (failures != 0) {
    std::fprintf(stderr, "%d check(s) failed\n", failures);
    return 1;
  }
  std::printf("all checks passed\n");
  return 0;
}
