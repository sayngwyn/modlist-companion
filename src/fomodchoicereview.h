#ifndef FOMODCHOICEREVIEW_H
#define FOMODCHOICEREVIEW_H

#include "fomodpreviouschoices.h"

#include <QString>
#include <QStringList>

#include <vector>

// Choosing an earlier install by hand and laying its choices beside the installer on
// screen. Nothing here changes anything: the dialog applies only what validatePlan()
// accepts. Qt Core only, so it is testable alone. The matching rules are those of
// python/fomod_logger_support/core/saved_choices.py.

namespace FomodLogger
{

enum class GroupRule
{
  AtMostOne,
  ExactlyOne,
  AtLeastOne,
  Any,
  All
};

/** An option of the installer on screen, in logging order. */
struct CurrentOption
{
  OptionPath path;
  GroupRule rule = GroupRule::Any;
  int group      = 0;      // options of one group share this number
  bool shown     = false;  // on the page on screen now: ticked and blocked are known
  bool ticked    = false;  // shown pages: ticked; later pages: likely ticked by default
  bool blocked   = false;  // shown pages only: required or not usable right now
};

/** The installer's kind of one option, as things stand. */
enum class OptionKind
{
  Required,
  Recommended,
  Optional,
  CouldBeUsable,
  NotUsable
};

/**
 * What the installer ticks in a group when it shows the page, before the user touches
 * it: in a group that needs a pick it chooses one itself. Mirrors the defaults in
 * FomodInstallerDialog::updateFlags() and its page display.
 */
std::vector<bool> defaultTicks(GroupRule rule, const std::vector<OptionKind>& kinds);

enum class MatchStatus
{
  Exact,
  Renamed,
  Gone,
  New
};

struct ReviewRow
{
  MatchStatus status = MatchStatus::New;
  bool hasPrevious   = false;
  OptionPath previous;
  bool picked    = false;  // was it ticked last time
  int suggestion = -1;     // index into the current options, -1 for none
  int mapped     = -1;     // what the screen starts with: -1 is "keep current"
};

/**
 * One row per choice the user made last time (skipped steps and forced or blocked
 * options were not choices), then the options that are new. An option left unticked
 * gets a row only where the installer would tick it. Only exact matches of a record
 * that may be trusted (the user's own install) start out mapped.
 */
std::vector<ReviewRow> buildReview(const PreviousInstall& previous,
                                   const std::vector<CurrentOption>& current);

enum class PlanProblem
{
  SameTarget,      // two earlier choices point at one option
  OnlyOne,         // two options of a pick-one group would be ticked
  Blocked,         // the installer requires or blocks the option right now
  NeedsOne,        // a pick-at-least-one group would be left empty
  Unknown          // a mapping outside the list
};

struct Problem
{
  PlanProblem kind = PlanProblem::Unknown;
  int target       = -1;  // index into the current options
};

struct PlannedChoice
{
  int target  = -1;
  bool picked = false;
};

struct Plan
{
  std::vector<PlannedChoice> choices;
  std::vector<Problem> problems;  // any problem means nothing may be applied
  std::vector<int> changedRows;   // rows matched to something other than themselves
};

/** @param mapped one entry per row: the current option chosen for it, or -1. */
Plan validatePlan(const std::vector<ReviewRow>& rows, const std::vector<int>& mapped,
                  const std::vector<CurrentOption>& current);

/** What a listed install has in common with this one, best first. */
struct RankedInstall
{
  int index        = 0;  // into the list given to rankInstalls()
  bool sameName    = false;
  bool sameArchive = false;
  bool sameNexus   = false;
  int shared       = 0;  // option names also in the current installer
  int total        = 0;  // options in the current installer
};

std::vector<RankedInstall> rankInstalls(const std::vector<PreviousInstall>& installs,
                                        const PreviousQuery& query,
                                        const std::vector<CurrentOption>& current);

/** 0..1, how alike two labels are (longest common subsequence, case folded). */
double labelSimilarity(const QString& a, const QString& b);

}  // namespace FomodLogger

#endif  // FOMODCHOICEREVIEW_H
