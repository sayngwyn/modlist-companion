"""Conservative links from a live winning plugin to current installer choices.

Build once per current-event snapshot, then query many plugin winners. The caller
must provide the MO2 instance, winning mod and that mod's current archive name.
No archive content identity or merge history can be established here.
"""

from __future__ import annotations

from typing import Any, Iterable

from .file_origin import FileIndex, sources_of


def _name(value: Any) -> str:
    return value.casefold() if isinstance(value, str) else ""


def _archive(value: Any) -> str:
    return _name(value.replace("\\", "/").rsplit("/", 1)[-1]) if isinstance(value, str) else ""


class PatchChoiceIndex:
    """Index *current*, non-removed events, e.g. EventStore.latest(include_hidden=True).

    Rebuild when the store changes. Duplicate records for a mod are rejected;
    this class does not decide which historical record is current. Hidden current
    records can be used if the calling UI permits them.
    """

    def __init__(self, current_events: Iterable[dict[str, Any]]):
        self._events: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._indexes: dict[tuple[str, str], FileIndex] = {}
        self._sources: dict[tuple[str, str], list] = {}
        for event in current_events:
            instance = event.get("instance", {}).get("id", "")
            mod = _name(event.get("mod", {}).get("name"))
            if isinstance(instance, str) and instance and mod:
                self._events.setdefault((instance, mod), []).append(event)

    def lookup(self, instance_id: str, mod_name: str, plugin: str, archive: str) -> dict[str, Any]:
        """Return status, candidates, and uncertainty flags for a root plugin filename.

        status is unavailable, no_match, matched or ambiguous. Candidates carry
        event_id, step, group, option, option_id, kind, evidence and overwritten.
        Evidence describes recorded installer metadata, never a content hash.
        """
        def result(status: str, *, candidates: list[dict[str, Any]] | None = None,
                   flags: list[str] | None = None) -> dict[str, Any]:
            return {"status": status, "candidates": candidates or [], "flags": flags or []}

        if (not instance_id or not _name(mod_name) or not isinstance(plugin, str) or not plugin
                or "/" in plugin or "\\" in plugin or not _archive(archive)):
            return result("unavailable", flags=["invalid_input"])
        key = (instance_id, _name(mod_name))
        events = self._events.get(key, [])
        if len(events) != 1:
            return result("unavailable", flags=["duplicate_events" if events else "no_current_event"])
        event = events[0]
        source = event.get("source", {})
        if not event.get("event_id") or event.get("removed_at"):
            return result("unavailable", flags=["invalid_event"])
        if not _archive(source.get("archive")) or _archive(source.get("archive")) != _archive(archive):
            return result("unavailable", flags=["archive_mismatch"])
        if key not in self._indexes:
            self._indexes[key] = FileIndex([event])
            self._sources[key] = sources_of(event)
        answer = self._indexes[key].lookup(plugin)
        flags = []
        if source.get("reconstructed") is True:
            flags.append("reconstructed")
        if source.get("reinstallation") is True:
            flags.append("possible_merge")
        # Missing or cut files in any picked source could hide a competing writer.
        sources = self._sources[key]
        options = (option for step in event.get("steps", []) if step.get("visible") is not False
                   for group in step.get("groups", []) for option in group.get("options", [])
                   if option.get("selected") is True)
        if (any(s.picked and (s.truncated or not s.recorded) for s in sources)
                or any("files" not in option or option.get("files_truncated") is True for option in options)):
            flags.append("incomplete_files")
        if any(s.picked and any(e.folder and not e.key for e in s.entries) for s in sources):
            flags.append("root_folder")
        candidates = []
        for match in answer["matches"]:
            if not match["picked"] or match["page_skipped"] or match["how"] not in ("file", "plugin"):
                continue
            # A bare search in FileIndex also finds names in subdirectories;
            # MO2's plugin list is for the root filename only.
            if match["how"] == "file" and match["path"].replace("\\", "/").strip("/").casefold() != plugin.casefold():
                continue
            candidates.append({
                "event_id": match["event_id"], "step": match["step"], "group": match["group"],
                "option": match["option"], "option_id": match["option_id"],
                "kind": "required" if match["required"] else "automatic" if match["automatic"] else "option",
                "evidence": "exact_file" if match["how"] == "file" else "listed_plugin",
                "overwritten": bool(match["overwritten_by"]),
            })
        # FileIndex suppresses an option's plugin match if it finds a file of
        # that basename anywhere, including a different subdirectory. Restore
        # the explicit plugin evidence when the root file did not match.
        seen = {(c["kind"], c["option_id"]) for c in candidates}
        for s in sources:
            kind = "required" if s.required else "automatic" if s.automatic else "option"
            if (s.picked and s.visible and (kind, s.option_id) not in seen
                    and any(_name(p) == _name(plugin) for p in s.plugins)):
                candidates.append({"event_id": event["event_id"], "step": s.step, "group": s.group,
                                   "option": s.name, "option_id": s.option_id, "kind": kind,
                                   "evidence": "listed_plugin", "overwritten": False})
                seen.add((kind, s.option_id))
        if not candidates:
            return result("no_match", flags=flags)
        # Multiple picked entries, incomplete metadata or a merge do not prove
        # which option produced the bytes MO2 currently exposes.
        uncertain = len(candidates) > 1 or any(flag in flags for flag in
                                                 ("incomplete_files", "possible_merge", "root_folder"))
        return result("ambiguous" if uncertain else "matched", candidates=candidates, flags=flags)
