"""A settings-file choice standing in for a plugin patch (and the other way round): what counts, and what must
never be hidden. The shapes follow real "ESP or SkyPatcher" patch installers."""

from __future__ import annotations

from pathlib import Path

import pytest

from fomod_logger_support.core.missed_patches import find_missed_patches
from fomod_logger_support.core.replacements import author_statement, evaluate

INSTANCE = "a" * 64
REPLACES = "Entirely replaces the ESP patch."


def _ini(target: str, source: str | None = None) -> dict:
    destination = f"SKSE\\Plugins\\Skypatcher\\location\\{target}.ini"
    return {"kind": "file", "source": source or f"sky\\{target}.ini", "destination": destination,
            "resolved": destination.replace("\\", "/")}


def _esp(index: int, name: str, targets: list[str], *, selected: bool = False, plugin: str | None = None) -> dict:
    return {"id": f"step:0/group:0/option:{index}", "name": name, "selected": selected, "enabled": True,
            "plugins": [plugin or f"Patch - {name}.esp"], "detects": [*targets, "Framework.esp"], "files": []}


def _sky(index: int, name: str, targets: list[str], *, selected: bool = False, description: str | None = REPLACES,
         files: list[dict] | None = None) -> dict:
    option = {"id": f"step:0/group:0/option:{index}", "name": name, "selected": selected, "enabled": True,
              "plugins": [], "detects": [], "files": files if files is not None else [_ini(t) for t in targets]}
    if description is not None:
        option["description"] = description
    return option


def _filler(count: int = 3) -> list[dict]:
    """Other patches for the same framework, so it reads as the installer's framework rather than a target."""

    return [_esp(50 + n, f"Elsewhere {n}", [f"Elsewhere{n}.esp"]) for n in range(count)]


def _event(options: list[dict], *, visible: bool = True, installer: str = "FOMOD Logger Native Installer",
           source: dict | None = None, group_type: str = "SelectAny", event_id: str = "1") -> dict:
    return {"event_id": event_id, "instance": {"id": INSTANCE}, "source": source or {},
            "installer": {"name": installer}, "mod": {"name": "Hub"},
            "steps": [{"id": "step:0", "name": "Patches", "visible": visible, "groups": [
                {"id": "step:0/group:0", "name": "Towns", "type": group_type, "options": options}]}]}


def _order(tmp_path: Path, event: dict, *, targets=("Town.esp",), tool: bool = True, files: bool = True,
           unchecked=()) -> dict:
    mod = tmp_path / "Hub"
    mod.mkdir(exist_ok=True)
    picked_plugins = []
    for option in event["steps"][0]["groups"][0]["options"]:
        if option["selected"]:
            picked_plugins += option["plugins"]
            if files:
                for entry in option["files"]:
                    path = mod.joinpath(*entry["destination"].split("\\"))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"x")
    roots, mods = {"Hub": str(mod)}, ["Hub"]
    if tool:
        dll = tmp_path / "Tool" / "SKSE" / "Plugins" / "SkyPatcher.dll"
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"x")
        roots["Tool"], mods = str(tmp_path / "Tool"), ["Hub", "Tool"]
    active = ["Framework.esp", *targets, *[p for p in picked_plugins if p not in unchecked]]
    return {"instance_id": INSTANCE, "active_plugins": active, "base_plugins": [], "mods": mods, "mod_roots": roots,
            "plugin_origins": {}, "unchecked_plugins": list(unchecked), "plugin_masters": {},
            "disabled_mod_plugins": {}}


def _listed(result: dict) -> tuple[dict[str, str], dict[str, str]]:
    return ({i["label"]: i["state"] for i in result["missed"]},
            {i["label"]: i.get("confidence_reason", "") for i in result["suggestions"]})


def _sky_picked(**change) -> list[dict]:
    return [_esp(0, "Town", ["Town.esp"]), _sky(1, "Town - Skypatcher", ["Town.esp"], selected=True, **change),
            *_filler()]


def test_picked_settings_file_that_says_it_replaces_the_patch_satisfies_it(tmp_path):
    event = _event(_sky_picked())
    result = find_missed_patches([event], _order(tmp_path, event))
    assert _listed(result) == ({}, {})
    assert result["replaced"] == [{"event_id": "1", "option_id": "step:0/group:0/option:0"}]
    assert ("1", "step:0/group:0/option:0") in result["uncertain_keys"]


def test_picked_patch_satisfies_the_settings_file_that_says_it_replaces_it(tmp_path):
    event = _event([_esp(0, "Town", ["Town.esp"], selected=True), _sky(1, "Town - Skypatcher", ["Town.esp"]),
                    *_filler()])
    order = _order(tmp_path, event)
    order["mods"].append("Town")     # the name match that lists the settings-file option
    assert _listed(find_missed_patches([event], order)) == ({}, {})


def test_a_genuine_miss_beside_a_satisfied_one_is_still_reported(tmp_path):
    event = _event([*_sky_picked(), _esp(5, "Harbor", ["Harbor.esp"])])
    result = find_missed_patches([event], _order(tmp_path, event, targets=("Town.esp", "Harbor.esp")))
    assert _listed(result) == ({"Harbor": "missing"}, {})


def test_neither_picked_still_reports_the_patch(tmp_path):
    event = _event([_esp(0, "Town", ["Town.esp"]), _sky(1, "Town - Skypatcher", ["Town.esp"]), *_filler()])
    assert _listed(find_missed_patches([event], _order(tmp_path, event)))[0] == {"Town": "missing"}


@pytest.mark.parametrize("description", [None, "", "Adds the town to the map.", "Заменяет ESP-патч."])
def test_without_the_authors_words_the_link_is_only_a_question(tmp_path, description):
    event = _event(_sky_picked(description=description))
    assert _listed(find_missed_patches([event], _order(tmp_path, event))) == ({}, {"Town": "variant"})


@pytest.mark.parametrize("description", [
    "Does not replace the ESP patch.", "Partially replaces the ESP patch.", "Use it with the ESP patch.",
    "Entirely replaces the ESP patch, but you also need the ESP.", "Doesn't replace the plugin.",
    "Requires the ESP patch.", "Adds the parts the ESP patch is missing, use both.",
])
def test_words_that_limit_or_deny_it_leave_the_miss(tmp_path, description):
    event = _event(_sky_picked(description=description))
    assert _listed(find_missed_patches([event], _order(tmp_path, event))) == ({"Town": "missing"}, {})


def test_one_choice_can_replace_several_patches_only_when_it_says_so(tmp_path):
    for words, expected in (("Entirely replaces the ESP patches.", ({}, {})),
                            (REPLACES, ({}, {"Town": "variant", "Harbor": "variant"}))):
        event = _event([_esp(0, "Town", ["Town.esp"]), _esp(1, "Harbor", ["Harbor.esp"]),
                        _sky(2, "All - Skypatcher", ["Town.esp", "Harbor.esp"], selected=True, description=words),
                        *_filler()])
        order = _order(tmp_path, event, targets=("Town.esp", "Harbor.esp"))
        assert _listed(find_missed_patches([event], order)) == expected


def test_two_settings_files_or_two_patches_for_one_target_stay_questions(tmp_path):
    rivals = _event([*_sky_picked(), _sky(6, "Town other", ["Town.esp"], files=[_ini("Town.esp", "other\\a.ini")])])
    assert "Town" in _listed(find_missed_patches([rivals], _order(tmp_path, rivals)))[1]
    twins = _event([*_sky_picked(), _esp(6, "Town lite", ["Town.esp"])])
    assert set(_listed(find_missed_patches([twins], _order(tmp_path, twins)))[1]) == {"Town", "Town lite"}


def test_the_same_file_from_two_sources_proves_nothing(tmp_path):
    event = _event([*_sky_picked(), _sky(6, "Town other", ["Town.esp"], selected=True,
                                         files=[_ini("Town.esp", "other\\a.ini")])])
    assert _listed(find_missed_patches([event], _order(tmp_path, event)))[0] == {"Town": "missing"}


def test_similar_names_and_a_shared_target_are_not_evidence(tmp_path):
    event = _event(_sky_picked(files=[_ini("Other.esp")]))
    assert _listed(find_missed_patches([event], _order(tmp_path, event)))[0] == {"Town": "missing"}
    blank = _event(_sky_picked(files=[]))
    assert _listed(find_missed_patches([blank], _order(tmp_path, blank)))[0] == {"Town": "missing"}


def test_a_patch_for_two_mods_is_not_replaced_by_a_file_for_one(tmp_path):
    event = _event([_esp(0, "Town", ["Town.esp", "Harbor.esp"]),
                    _sky(1, "Town - Skypatcher", ["Town.esp"], selected=True), *_filler()])
    order = _order(tmp_path, event, targets=("Town.esp", "Harbor.esp"))
    assert _listed(find_missed_patches([event], order))[0] == {"Town": "missing"}


def test_a_missing_file_hidden_page_or_second_record_keeps_the_miss(tmp_path):
    event = _event(_sky_picked())
    order = _order(tmp_path, event, files=False)
    assert _listed(find_missed_patches([event], order))[0] == {"Town": "missing"}
    order = _order(tmp_path, event)
    other = _event([], event_id="2")
    assert _listed(find_missed_patches([event, other], order))[0] == {"Town": "missing"}
    hidden = _event(_sky_picked(), visible=False)
    # A page that was never shown is listed as before; nothing on it is treated as replaced.
    result = find_missed_patches([hidden], _order(tmp_path, hidden))
    assert _listed(result)[0] == {"Town": "missing"} and result["replaced"] == []


def test_without_the_tool_that_reads_the_file_it_is_a_question(tmp_path):
    event = _event(_sky_picked())
    assert _listed(find_missed_patches([event], _order(tmp_path, event, tool=False))) == ({}, {"Town": "variant"})


@pytest.mark.parametrize("installer, source", [
    ("Modlist Companion (reconstructed from archive)", {"reconstructed": True}),
    ("FOMOD Logger Native Installer", {"scanned": True}),
])
def test_picks_nobody_saw_made_are_only_a_question(tmp_path, installer, source):
    event = _event(_sky_picked(), installer=installer, source=source)
    assert _listed(find_missed_patches([event], _order(tmp_path, event))) == ({}, {"Town": "variant"})


def test_choices_plus_saved_during_the_install_count(tmp_path):
    source = {"reconstructed": True, "plus_explicit_ids": ["step:0/group:0/option:1"]}
    event = _event(_sky_picked(), installer="Modlist Companion (reconstructed from archive)", source=source)
    assert _listed(find_missed_patches([event], _order(tmp_path, event))) == ({}, {})
    source["plus_explicit_ids"] = ["step:0/group:0/option:9"]
    assert _listed(find_missed_patches([event], _order(tmp_path, event)))[0] == {"Town": "missing"}


def test_a_switched_off_patch_and_an_open_reminder_are_still_reported(tmp_path):
    event = _event(_sky_picked())
    order = _order(tmp_path, event)
    order["unchecked_plugins"] = ["Patch - Town.esp"]
    assert _listed(find_missed_patches([event], order))[0] == {"Town": "patch-disabled"}
    review = {"event_id": "1", "option_id": "step:0/group:0/option:0", "state": "pending"}
    result = find_missed_patches([event], _order(tmp_path, event), [review])
    assert [(i["label"], i["reminder"]) for i in result["missed"]] == [("Town", True)]


@pytest.mark.parametrize("text, expected", [
    (REPLACES, "one"), ("Entirely replaces the ESP patches.", "many"), ("Replaces the plugin", "one"),
    ("This option completely replaces the original ESP patch!", "one"), ("", ""), ("A new town.", ""),
    ("Replaces the textures.", ""), ("Partially replaces the ESP patch.", "qualified"),
    ("Never replaces the ESP.", "qualified"), ("Entirely replaces the ESP patch for Skyrim.", ""),
])
def test_author_statement(text, expected):
    assert author_statement(text) == expected


def _satisfied(event: dict, needs: str = "step:0/group:0/option:0", *, loader=True, active=("town.esp",)) -> str:
    return evaluate(event, {needs: {"town.esp"}}, active={*active, "patch - town.esp"}, file_there=lambda _d: True,
                    loader_there=lambda _dll: loader).get(needs, "")


@pytest.mark.parametrize("destination", [
    "Mystery/Town.esp.ini",                                     # a tool this module does not know
    "Town.esp.ini",
    "SKSE/Plugins/SkyPatcher/Town.esp.ini",                     # SkyPatcher does not read its own folder
    "SKSE/Plugins/SkyPatcher/location/Town.esp.yaml",           # nor this kind of file
    "SKSE/Plugins/SkyPatcherExtra/location/Town.esp.ini",
])
def test_a_file_no_known_tool_reads_proves_nothing_either_way(destination):
    entry = {"kind": "file", "source": "a.ini", "destination": destination, "resolved": destination}
    patch = {"id": "e", "name": "Town", "plugins": ["Patch.esp"], "detects": ["Town.esp"], "selected": False}
    settings = {"id": "i", "name": "Town file", "selected": True, "files": [entry], "description": REPLACES}
    event = {"steps": [{"visible": True, "groups": [{"options": [patch, settings]}]}]}
    for loader in (False, True):
        assert _satisfied(event, "e", loader=loader) == "uncertain"
    patch["selected"], settings["selected"] = True, False
    assert _satisfied(event, "i", active=("town.esp", "patch.esp")) == "uncertain"


def _other_way(*options: dict) -> dict:
    """The plugin patch picked, the settings-file version of it skipped."""

    return _event([_esp(0, "Town", ["Town.esp"], selected=True), _sky(1, "Town - Skypatcher", ["Town.esp"]),
                   *options, *_filler()])


def test_the_picked_patch_covers_the_file_only_when_nothing_else_could_be_meant():
    skipped = "step:0/group:0/option:1"
    assert _satisfied(_other_way(), skipped) == "satisfied"
    assert _satisfied(_other_way(), skipped, loader=False) == "satisfied"     # nothing of the file has to be read
    second_patch = _esp(6, "Town lite", ["Town.esp"])
    assert _satisfied(_other_way(second_patch), skipped) == "uncertain"
    assert _satisfied(_other_way({**second_patch, "selected": True}), skipped,
                      active=("town.esp", "patch - town lite.esp")) == "uncertain"
    assert _satisfied(_other_way({**second_patch, "enabled": False}), skipped) == "uncertain"   # blocked, still there
    other_file = _sky(7, "Town again", ["Town.esp"], files=[_ini("Town.esp", "other\\a.ini")])
    assert _satisfied(_other_way(other_file), skipped) == "uncertain"


def test_a_picked_patch_for_a_second_mod_or_a_switched_off_one_does_not_cover_the_file():
    skipped = "step:0/group:0/option:1"
    wider = _event([_esp(0, "Town and Harbor", ["Town.esp", "Harbor.esp"], selected=True, plugin="Patch - Town.esp"),
                    _sky(1, "Town - Skypatcher", ["Town.esp"]), *_filler()])
    assert _satisfied(wider, skipped) == "uncertain"
    off = _other_way()
    assert evaluate(off, {skipped: {"town.esp"}}, active={"town.esp"}, file_there=lambda _d: True,
                    loader_there=lambda _dll: True) == {}
    hidden = _other_way()
    hidden["steps"][0]["visible"] = False
    assert _satisfied(hidden, skipped) == ""


@pytest.mark.parametrize("description", ["Does not replace the ESP patch.", "Partially replaces the ESP patch.",
                                         "Also replaces the ESP patch.", None])
def test_without_a_plain_claim_a_picked_patch_covers_nothing(description):
    event = _event([_esp(0, "Town", ["Town.esp"], selected=True),
                    _sky(1, "Town - Skypatcher", ["Town.esp"], description=description), *_filler()])
    assert _satisfied(event, "step:0/group:0/option:1") == ""


def test_a_mod_that_a_few_options_share_is_not_the_installers_framework():
    """Three patches also need one other mod, out of many: a patch for two mods is still not replaced by one file."""

    shared = [_esp(20 + n, f"Extra {n}", [f"Extra{n}.esp", "Harbor.esp"]) for n in range(2)]
    event = _event([_esp(0, "Town", ["Town.esp", "Harbor.esp"]),
                    _sky(1, "Town - Skypatcher", ["Town.esp"], selected=True), *shared, *_filler(8)])
    assert evaluate(event, {"step:0/group:0/option:0": {"town.esp", "harbor.esp"}}, active=set(),
                    file_there=lambda _d: True, loader_there=lambda _dll: True) == {}
