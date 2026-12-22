#include "fomodchoicereview.h"

#include <algorithm>
#include <map>
#include <set>

namespace FomodLogger
{

namespace
{

using Label = std::tuple<QString, QString, QString>;  // step, group, option

constexpr double kSimilar = 0.6;

Label labelOf(const OptionPath& path)
{
  return Label(std::get<0>(path), std::get<1>(path), std::get<2>(path));
}

bool isRadio(GroupRule rule)
{
  return rule == GroupRule::AtMostOne || rule == GroupRule::ExactlyOne;
}

}  // namespace

double labelSimilarity(const QString& a, const QString& b)
{
  const QString x = a.toCaseFolded().left(300);
  const QString y = b.toCaseFolded().left(300);
  if (x.isEmpty() || y.isEmpty()) {
    return 0.0;
  }
  std::vector<int> row(y.size() + 1, 0);
  for (const QChar c : x) {
    int diagonal = 0;
    for (qsizetype j = 1; j <= y.size(); ++j) {
      const int above = row[j];
      row[j]          = c == y[j - 1] ? diagonal + 1 : std::max(above, row[j - 1]);
      diagonal        = above;
    }
  }
  return 2.0 * row[y.size()] / static_cast<double>(x.size() + y.size());
}

std::vector<bool> defaultTicks(GroupRule rule, const std::vector<OptionKind>& kinds)
{
  std::vector<bool> ticks(kinds.size(), rule == GroupRule::All);
  if (rule == GroupRule::All || kinds.empty()) {
    return ticks;
  }
  const bool mustSelectOne =
      rule == GroupRule::ExactlyOne || rule == GroupRule::AtLeastOne;
  // Radio buttons: ticking one unticks the others.
  const bool radio = rule == GroupRule::ExactlyOne || rule == GroupRule::AtMostOne;
  const auto tick  = [&ticks, radio](std::size_t i) {
    if (radio) {
      std::fill(ticks.begin(), ticks.end(), false);
    }
    ticks[i] = true;
  };

  bool any          = false;
  int firstOptional = -1;
  int firstCouldBe  = -1;
  for (std::size_t i = 0; i < kinds.size(); ++i) {
    switch (kinds[i]) {
    case OptionKind::Required:
      tick(i);
      break;
    case OptionKind::Recommended:
      if (!any || !mustSelectOne) {
        tick(i);
      }
      break;
    case OptionKind::Optional:
      if (firstOptional < 0) {
        firstOptional = static_cast<int>(i);
      }
      break;
    case OptionKind::CouldBeUsable:
      if (firstCouldBe < 0) {
        firstCouldBe = static_cast<int>(i);
      }
      break;
    case OptionKind::NotUsable:
      break;
    }
    any = any || ticks[i];
  }
  if (!any && mustSelectOne) {
    tick(static_cast<std::size_t>(firstOptional >= 0  ? firstOptional
                                  : firstCouldBe >= 0 ? firstCouldBe
                                                      : 0));
  }
  return ticks;
}

std::vector<ReviewRow> buildReview(const PreviousInstall& previous,
                                   const std::vector<CurrentOption>& current)
{
  std::map<Label, int> oldCopies, newCopies;
  for (const auto& [path, option] : previous.options) {
    ++oldCopies[labelOf(path)];
  }
  std::map<OptionPath, int> byPath;
  for (int i = 0; i < static_cast<int>(current.size()); ++i) {
    ++newCopies[labelOf(current[i].path)];
    byPath.emplace(current[i].path, i);
  }

  // Exact: same page, group and name, listed as often on both sides.
  std::map<OptionPath, int> match;
  std::set<int> used;
  for (const auto& [path, option] : previous.options) {
    const auto found = byPath.find(path);
    if (found != byPath.end() && oldCopies[labelOf(path)] == newCopies[labelOf(path)]) {
      match.emplace(path, found->second);
      used.insert(found->second);
    }
  }

  // Everything else is a guess: a reworded label in the same group, or the same label
  // that moved (or whose repeated copies cannot be told apart). Best scores first.
  struct Guess
  {
    double score;
    OptionPath path;
    int target;
  };
  std::vector<Guess> guesses;
  for (const auto& [path, option] : previous.options) {
    if (match.count(path) != 0) {
      continue;
    }
    for (int i = 0; i < static_cast<int>(current.size()); ++i) {
      if (used.count(i) != 0) {
        continue;
      }
      const OptionPath& now = current[i].path;
      const bool sameGroup  = std::get<0>(now) == std::get<0>(path) &&
                             std::get<1>(now) == std::get<1>(path);
      const bool sameName = std::get<2>(now).compare(std::get<2>(path),
                                                     Qt::CaseInsensitive) == 0;
      double score = 0.0;
      if (sameName) {
        score = sameGroup ? 3.0 : 2.0;
        score += std::get<3>(now) == std::get<3>(path) ? 0.1 : 0.0;
      } else if (sameGroup) {
        const double alike = labelSimilarity(std::get<2>(path), std::get<2>(now));
        score              = alike >= kSimilar ? alike : 0.0;
      }
      if (score > 0.0) {
        guesses.push_back({score, path, i});
      }
    }
  }
  std::stable_sort(guesses.begin(), guesses.end(),
                   [](const Guess& a, const Guess& b) { return a.score > b.score; });
  std::map<OptionPath, int> guessed;
  for (const Guess& guess : guesses) {
    if (guessed.count(guess.path) == 0 && used.count(guess.target) == 0) {
      guessed.emplace(guess.path, guess.target);
      used.insert(guess.target);
    }
  }

  const bool trusted = !previous.imported && !previous.guessed;
  std::vector<ReviewRow> rows;
  const auto add = [&](const OptionPath& path, const PreviousOption& option) {
    if (!option.stepVisible || !option.enabled) {
      return;
    }
    ReviewRow row;
    row.hasPrevious = true;
    row.previous    = path;
    row.picked      = option.selected;
    if (const auto exact = match.find(path); exact != match.end()) {
      row.status     = MatchStatus::Exact;
      row.suggestion = exact->second;
    } else if (const auto near = guessed.find(path); near != guessed.end()) {
      row.status     = MatchStatus::Renamed;
      row.suggestion = near->second;
    } else {
      row.status = MatchStatus::Gone;
    }
    if (!row.picked &&
        !(row.status == MatchStatus::Exact && current[row.suggestion].ticked)) {
      return;
    }
    row.mapped = trusted && row.status == MatchStatus::Exact ? row.suggestion : -1;
    rows.push_back(row);
  };

  // In the installer's order, then what only the earlier install had.
  std::map<int, OptionPath> ordered;
  for (const auto& [path, target] : match) {
    ordered.emplace(target, path);
  }
  for (const auto& [path, target] : guessed) {
    ordered.emplace(target, path);
  }
  for (const auto& [target, path] : ordered) {
    add(path, previous.options.at(path));
  }
  for (const auto& [path, option] : previous.options) {
    if (match.count(path) == 0 && guessed.count(path) == 0) {
      add(path, option);
    }
  }
  for (int i = 0; i < static_cast<int>(current.size()); ++i) {
    if (used.count(i) == 0 && previous.options.count(current[i].path) == 0) {
      ReviewRow row;
      row.status     = MatchStatus::New;
      row.suggestion = i;
      rows.push_back(row);
    }
  }
  return rows;
}

Plan validatePlan(const std::vector<ReviewRow>& rows, const std::vector<int>& mapped,
                  const std::vector<CurrentOption>& current)
{
  Plan plan;
  const int count = static_cast<int>(current.size());
  if (mapped.size() != rows.size()) {
    plan.problems.push_back({PlanProblem::Unknown, -1});
    return plan;
  }
  std::map<int, bool> wanted;
  for (int r = 0; r < static_cast<int>(rows.size()); ++r) {
    const int target = mapped[r];
    if (target == -1 || !rows[r].hasPrevious) {
      continue;
    }
    if (target < 0 || target >= count) {
      plan.problems.push_back({PlanProblem::Unknown, -1});
      continue;
    }
    if (!wanted.emplace(target, rows[r].picked).second) {
      plan.problems.push_back({PlanProblem::SameTarget, target});
      continue;
    }
    plan.choices.push_back({target, rows[r].picked});
    if (rows[r].status != MatchStatus::Exact || target != rows[r].suggestion) {
      plan.changedRows.push_back(r);
    }
  }

  std::map<int, int> ticks;  // pick-one groups: options the plan ticks
  for (const PlannedChoice& choice : plan.choices) {
    const CurrentOption& option = current[choice.target];
    if (option.shown && option.blocked && option.ticked != choice.picked) {
      plan.problems.push_back({PlanProblem::Blocked, choice.target});
    }
    if (choice.picked && isRadio(option.rule) && ++ticks[option.group] == 2) {
      plan.problems.push_back({PlanProblem::OnlyOne, choice.target});
    }
  }

  // "At least one" can only be judged where the current ticks are known.
  std::map<int, std::pair<int, int>> atLeast;  // group -> (ticked after, a target)
  for (const PlannedChoice& choice : plan.choices) {
    const CurrentOption& option = current[choice.target];
    if (option.shown && option.rule == GroupRule::AtLeastOne) {
      atLeast.emplace(option.group, std::make_pair(0, choice.target));
    }
  }
  for (int i = 0; i < count; ++i) {
    const auto group = atLeast.find(current[i].group);
    if (group != atLeast.end()) {
      const auto chosen = wanted.find(i);
      const bool after  = chosen != wanted.end() && !current[i].blocked
                              ? chosen->second
                              : current[i].ticked;
      group->second.first += after ? 1 : 0;
    }
  }
  for (const auto& [group, state] : atLeast) {
    if (state.first == 0) {
      plan.problems.push_back({PlanProblem::NeedsOne, state.second});
    }
  }
  if (!plan.problems.empty()) {
    plan.choices.clear();
  }
  return plan;
}

std::vector<RankedInstall> rankInstalls(const std::vector<PreviousInstall>& installs,
                                        const PreviousQuery& query,
                                        const std::vector<CurrentOption>& current)
{
  std::map<QString, int> wanted;
  for (const CurrentOption& option : current) {
    ++wanted[std::get<2>(option.path).toCaseFolded()];
  }
  const QString archive =
      query.archiveFileName.section(QLatin1Char('/'), -1).section(QLatin1Char('\\'), -1);

  std::vector<RankedInstall> ranked;
  for (int i = 0; i < static_cast<int>(installs.size()); ++i) {
    const PreviousInstall& install = installs[i];
    if (query.instanceId.isEmpty() || install.instanceId != query.instanceId ||
        install.options.empty()) {
      continue;
    }
    RankedInstall row;
    row.index    = i;
    row.total    = static_cast<int>(current.size());
    row.sameName = !install.modName.isEmpty() &&
                   query.modNames.contains(install.modName, Qt::CaseInsensitive);
    row.sameArchive = !archive.isEmpty() &&
                      archive.compare(install.archive, Qt::CaseInsensitive) == 0;
    row.sameNexus = query.nexusId > 0 && install.nexusId == query.nexusId;
    std::map<QString, int> offered;
    for (const auto& [path, option] : install.options) {
      ++offered[std::get<2>(path).toCaseFolded()];
    }
    for (const auto& [name, times] : offered) {
      if (const auto found = wanted.find(name); found != wanted.end()) {
        row.shared += std::min(times, found->second);
      }
    }
    ranked.push_back(row);
  }
  std::stable_sort(ranked.begin(), ranked.end(),
                   [&](const RankedInstall& a, const RankedInstall& b) {
                     const PreviousInstall& x = installs[a.index];
                     const PreviousInstall& y = installs[b.index];
                     return std::make_tuple(a.sameName, a.sameArchive, a.sameNexus,
                                            a.shared, x.completedAt, x.eventId) >
                            std::make_tuple(b.sameName, b.sameArchive, b.sameNexus,
                                            b.shared, y.completedAt, y.eventId);
                   });
  return ranked;
}

}  // namespace FomodLogger
