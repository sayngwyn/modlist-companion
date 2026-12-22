"""One installer choice that stands in for another: a plugin patch and a settings-file version of the same patch.

Some installers offer a patch twice, as a plugin and as a settings file named after the plugin it changes
(``Some Mod.esp.ini``, read by SkyPatcher and similar tools). Picking one can make the other unnecessary, but
neither the names nor the shared target plugin shows that on their own. A skipped choice is only treated as
covered when every link holds:

* both choices are in the same installer group, on a page that was shown;
* the settings file the one choice writes is named after the very plugin the other patch is for;
* what was picked is still there (the settings file in the mod's folder, or the patch plugin switched on);
* the settings file is of a kind a known tool reads (a SkyPatcher .ini in one of its folders), and that tool is in
  the list when the settings file is what was picked;
* nothing else in the group could be the one meant, and no patch involved is for a second mod as well;
* the author's description of the settings-file choice plainly says it replaces the plugin patch.

A settings-file link without the author's words is only worth a question (an uncertain match). Words that limit or
deny the link ("also", "partly", "not") leave the missed patch as it was. Author text is evidence of what the
author meant, nothing more: no file contents are compared.
"""

from __future__ import annotations

import re
from typing import Any, Callable

SATISFIED, UNCERTAIN = "satisfied", "uncertain"

_PLUGIN = r"(?:esp|esm|esl|plugin)s?"
# The whole description, so that nothing before or after it can turn the meaning round.
_REPLACES = re.compile(
    rf"(?:this (?:option |patch |version )?)?(?:(?:entirely|completely|fully) )?replaces (?:the )?"
    rf"(?:(?:regular|original|standard) )?{_PLUGIN}(?:[- ](?P<noun>patch(?:es)?|version|file))?"
    rf"(?: (?:entirely|completely|fully))?")
_ABOUT_PATCHES = re.compile(r"\b(?:esp|esm|esl|plugin|patch)", re.IGNORECASE)
_QUALIFIES = re.compile(
    r"\b(?:not|no|never|neither|nor|partial(?:ly)?|partly|part of|some|most|also|addition(?:al(?:ly)?)?|add-?on|"
    r"together|alongside|along with|both|as well|requires?|needs?|needed|use (?:it )?with|with the|except|"
    r"only|unless|if|but)\b|n['’]t\b", re.IGNORECASE)
_SETTINGS_FILE = re.compile(r"(?P<plugin>.+\.es[pml])\.(?:ini|json|toml|yaml|yml)", re.IGNORECASE)
# SkyPatcher reads .ini files from the folders below its own, not from that folder itself.
_SKYPATCHER = re.compile(r"(?P<extender>skse|f4se)\\plugins\\skypatcher\\(?:[^\\]+\\)+[^\\]+\.ini", re.IGNORECASE)
# The installer's framework rather than one patch's target: a plugin that this many differently named options and at
# least half of its plugin patches depend on.
_COMMON = 3


def author_statement(description: str) -> str:
    """What the author's text says about replacing a plugin patch: "one" (says it does), "many" (says it does,
    for several patches), "qualified" (mentions patches with words that limit or deny it) or "" (says nothing
    about it, including blank text and other languages)."""

    text = " ".join(str(description or "").split()).casefold().rstrip(" .!")
    if not text:
        return ""
    found = _REPLACES.fullmatch(text)
    if found:
        plural = found.group("noun") == "patches" or bool(re.search(r"\b(?:esps|esms|esls|plugins)\b", text))
        return "many" if plural else "one"
    if _ABOUT_PATCHES.search(text) and _QUALIFIES.search(text):
        return "qualified"
    return ""


def _destination(entry: dict[str, Any]) -> str:
    """Where a recorded file entry lands, relative to the mod folder."""

    path = str(entry.get("resolved") or entry.get("destination") or "").replace("/", "\\").strip("\\")
    return path[5:] if path.casefold().startswith("data\\") else path


def settings_files(option: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """{plugin name, folded: [(destination, source)]} for the files an option writes that are named after a
    plugin. Folder entries are not looked into: the record does not say what was in them."""

    found: dict[str, list[tuple[str, str]]] = {}
    for entry in option.get("files", []) or []:
        if entry.get("kind") != "file" or entry.get("escapes"):
            continue
        destination = _destination(entry)
        match = _SETTINGS_FILE.fullmatch(destination.rsplit("\\", 1)[-1])
        if match:
            found.setdefault(match.group("plugin").casefold(), []).append(
                (destination, str(entry.get("source", "")).replace("/", "\\").strip("\\").casefold()))
    return found


def loader_of(destination: str) -> str:
    """The script-extender plugin that reads a settings file at ``destination``, for the tools this module knows;
    else ""."""

    found = _SKYPATCHER.fullmatch(destination)
    return f"{found.group('extender')}\\Plugins\\SkyPatcher.dll" if found else ""


def _is_settings_choice(option: dict[str, Any]) -> bool:
    return not option.get("plugins") and bool(settings_files(option))


def _depends_on(option: dict[str, Any]) -> set[str]:
    return {str(n).casefold() for n in [*(option.get("detects") or []), *(option.get("masters") or [])]}


def evaluate(event: dict[str, Any], needs_of: dict[str, set[str]], *, active: set[str],
             file_there: Callable[[str], bool], loader_there: Callable[[str], bool]) -> dict[str, str]:
    """{skipped option id: SATISFIED or UNCERTAIN}.

    ``needs_of`` gives, for each skipped option that would otherwise be listed, the plugins (folded) it was
    listed for. ``active`` is the folded load order, ``file_there(destination)`` says whether the installed mod
    still has that file and ``loader_there(dll)`` whether a mod in use has that script-extender plugin."""

    every = [o for s in event.get("steps", []) for g in s.get("groups", []) for o in g.get("options", [])]
    labels: dict[str, set[str]] = {}
    for option in every:
        for name in _depends_on(option):
            labels.setdefault(name, set()).add(str(option.get("name", "")).casefold())
    patching = [_depends_on(o) for o in every if o.get("plugins")]
    common = {name for name, found in labels.items()
              if len(found) >= _COMMON and 2 * sum(name in needs for needs in patching) >= len(patching)}
    # The same file written from different sources: what is in the mod cannot be told apart.
    sources: dict[str, set[str]] = {}
    for option in every:
        if option.get("selected"):
            for entries in settings_files(option).values():
                for destination, source in entries:
                    sources.setdefault(destination.casefold(), set()).add(source)

    def present(option: dict[str, Any], plugin: str) -> bool:
        entries = settings_files(option).get(plugin, [])
        return bool(entries) and all(
            len(sources.get(d.casefold(), ())) <= 1 and file_there(d) for d, _ in entries)

    def recognized(option: dict[str, Any], plugin: str) -> bool:
        entries = settings_files(option).get(plugin, [])
        return bool(entries) and all(loader_of(d) for d, _ in entries)

    def readable(option: dict[str, Any], plugin: str) -> bool:
        return recognized(option, plugin) and all(
            loader_there(loader_of(d)) for d, _ in settings_files(option).get(plugin, []))

    result: dict[str, str] = {}
    for step in event.get("steps", []):
        if not step.get("visible"):
            continue
        for group in step.get("groups", []):
            options = group.get("options", [])
            picked = [o for o in options if o.get("selected")]
            if not picked:
                continue
            for skip in options:
                if skip.get("selected") or skip.get("id") not in needs_of:
                    continue
                if skip.get("plugins"):
                    verdict = _picked_settings(skip, needs_of[skip["id"]], options, picked, common, present,
                                               readable)
                else:
                    verdict = _picked_plugin(skip, options, picked, common, active, recognized)
                if verdict:
                    result[skip["id"]] = verdict
    return result


def _picked_settings(skip, needs: set[str], options, picked, common: set[str], present, readable) -> str:
    """A settings-file choice was picked and the plugin patch for the same plugin skipped."""

    covering = []
    for option in picked:
        if not _is_settings_choice(option):
            continue
        targets = needs & set(settings_files(option))
        # Anything the patch needs besides what the file is named after must be the installer's framework: a patch
        # for two mods is not replaced by a file for one of them.
        if targets and needs - targets <= common:
            covering.append((option, targets))
    if len(covering) != 1:
        return ""
    choice, targets = covering[0]
    said = author_statement(choice.get("description", ""))
    if said == "qualified" or not all(present(choice, plugin) for plugin in targets):
        return ""
    written = set(settings_files(choice))
    patches = [o for o in options if o.get("plugins")]
    # Another choice writing for the same plugin, or a second plugin patch for it: no telling which one is meant.
    rivals = any(o is not choice and _is_settings_choice(o) and targets & set(settings_files(o)) for o in options)
    twins = any(o is not skip and targets & _depends_on(o) for o in patches)
    several = sum(bool(written & _depends_on(o)) for o in patches) > 1
    if (said and not rivals and not twins and (said == "many" or not several)
            and all(readable(choice, plugin) for plugin in targets)):
        return SATISFIED
    return UNCERTAIN


def _picked_plugin(skip, options, picked, common: set[str], active: set[str], recognized) -> str:
    """The plugin patch was picked and is switched on; the settings-file version of it was skipped. Nothing of the
    skipped file has to be read, so its tool need not be in the list, but it has to be a kind of file we know."""

    if not _is_settings_choice(skip) or author_statement(skip.get("description", "")) not in ("one", "many"):
        return ""
    targets = set(settings_files(skip))
    patches = [o for o in options if o.get("plugins")]
    covering = [o for o in picked if o.get("plugins") and targets & _depends_on(o)
                and all(str(p).casefold() in active for p in o["plugins"])]
    if not targets <= set().union(*(_depends_on(o) for o in covering)):
        return ""
    several = len(covering) > 1 and author_statement(skip.get("description", "")) != "many"
    twins = any(sum(target in _depends_on(o) for o in patches) != 1 for target in targets)
    rivals = any(o is not skip and _is_settings_choice(o) and targets & set(settings_files(o)) for o in options)
    wider = any(_depends_on(o) - targets - common for o in covering)
    unknown = not all(recognized(skip, target) for target in targets)
    return UNCERTAIN if several or twins or rivals or wider or unknown else SATISFIED
