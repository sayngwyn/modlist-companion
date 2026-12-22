"""Finding an earlier install's choices and laying them beside the current ones, for reference.

Nothing is applied or changed here. The user picks one recorded install from the same MO2 instance (the list is
only ranked, nothing is preselected), and each option is then marked: an exact match (same page, group and name,
listed as often on both sides), a possible rename (paired by the rules Compare choices uses and labelled alike, or
a repeated label whose copies can't be told apart), no longer available, or new.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any, Iterable

from .installer_changes import compare_events
from .reviews import option_walk

EXACT, RENAMED, GONE, NEW = "exact", "renamed", "gone", "new"
PICKED, NOT_PICKED, SKIPPED, FORCED = "picked", "not-picked", "skipped", "forced"
_SIMILAR = 0.6


def _fold(value: Any) -> str:
    return str(value or "").casefold()


def _archive(event: dict[str, Any]) -> str:
    return _fold(str((event.get("source") or {}).get("archive") or "").replace("\\", "/").rsplit("/", 1)[-1])


def _nexus(event: dict[str, Any]) -> int:
    value = (event.get("mod") or {}).get("nexus_id")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _when(event: dict[str, Any]) -> float:
    try:
        return datetime.fromisoformat(str(event.get("completed_at", "")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _names(event: dict[str, Any]) -> Counter:
    return Counter(_fold(option.get("name")) for step in event.get("steps", []) for group in step.get("groups", [])
                   for option in group.get("options", []))


def find_candidates(events: Iterable[dict[str, Any]], instance_id: str,
                    target: dict[str, Any]) -> list[dict[str, Any]]:
    """Every other recorded installer run in this instance, best guesses first. Each row has the record, how many
    options were picked, and why it is ranked where it is: ``reasons`` holds "name", "archive" and "nexus";
    ``shared`` of ``total`` is how many of the current installer's option names it also has."""

    if not instance_id:
        return []
    wanted = _names(target)
    total = sum(wanted.values())
    name, archive, nexus = _fold(target.get("mod", {}).get("name")), _archive(target), _nexus(target)
    found = []
    for event in events:
        if (event.get("instance", {}).get("id") != instance_id or event.get("kind") == "plain"
                or event.get("event_id") == target.get("event_id")):
            continue
        offered = _names(event)
        if not offered:
            continue
        reasons = [reason for reason, hit in (("name", _fold(event.get("mod", {}).get("name")) == name and name),
                                              ("archive", _archive(event) == archive and archive),
                                              ("nexus", _nexus(event) == nexus and nexus)) if hit]
        picked = sum(option.get("selected") is True for step in event.get("steps", [])
                     for group in step.get("groups", []) for option in group.get("options", []))
        found.append({"event": event, "picked": picked, "reasons": reasons,
                      "shared": sum((offered & wanted).values()), "total": total})
    found.sort(key=lambda row: ("name" in row["reasons"], "archive" in row["reasons"], "nexus" in row["reasons"],
                                row["shared"] / total if total else 0.0, _when(row["event"]),
                                str(row["event"].get("event_id", ""))), reverse=True)
    return found


def _alike(before: str, after: str) -> bool:
    """Two labels close enough to be one reworded."""

    return SequenceMatcher(None, _fold(before), _fold(after)).ratio() >= _SIMILAR


def _value(step: dict[str, Any], option: dict[str, Any]) -> str:
    if step.get("visible") is False:
        return SKIPPED
    if option.get("enabled") is False:
        return FORCED                    # required or not usable: the installer decided, not the user
    return PICKED if option.get("selected") is True else NOT_PICKED


def review(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """The two installs option by option, grouped by page and group in the current installer's order (what only the
    previous one had follows in its own group). Neither record is changed."""

    old = {path: (step, group, option) for step, group, option, path in option_walk(previous)}
    new = {path: (step, group, option) for step, group, option, path in option_walk(current)}
    old_copies, new_copies = Counter(path[:3] for path in old), Counter(path[:3] for path in new)
    # Compare choices also pairs unrelated labels that swapped places; here that would claim too much.
    partner = {now: was for was, now in compare_events(previous, current, pairs=True)["matched"]
               if was in old and now in new and _alike(was[2], now[2])}
    pages: dict[str, dict[str, list[dict[str, Any]]]] = {}
    counts = {EXACT: 0, RENAMED: 0, GONE: 0, NEW: 0}

    def add(step, group, row) -> None:
        counts[row["status"]] += 1
        pages.setdefault(step.get("name", ""), {}).setdefault(group.get("name", ""), []).append(row)

    for path, (step, group, option) in new.items():
        row = {"current_name": option.get("name", ""), "current": _value(step, option),
               "previous_name": "", "previous": "", "previous_where": None, "status": NEW}
        was = partner.get(path)
        if was is not None:
            was_step, _was_group, was_option = old[was]
            alone = old_copies[was[:3]] == new_copies[path[:3]] == 1
            row.update(previous_name=was_option.get("name", ""), previous=_value(was_step, was_option),
                       status=EXACT if was == path and alone else RENAMED)
            if was[:2] != path[:2]:
                row["previous_where"] = (was[0], was[1])
        add(step, group, row)
    paired = set(partner.values())
    for path, (step, group, option) in old.items():
        if path not in paired:
            add(step, group, {"current_name": "", "current": "", "previous_name": option.get("name", ""),
                              "previous": _value(step, option), "previous_where": None, "status": GONE})
    return {"pages": [{"name": page, "groups": [{"name": name, "rows": rows} for name, rows in groups.items()]}
                      for page, groups in pages.items()], "counts": counts}
