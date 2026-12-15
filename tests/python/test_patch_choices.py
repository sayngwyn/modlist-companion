"""Pure coverage for attribution of live root plugin winners."""

from copy import deepcopy

from fomod_logger_support.core.patch_choices import PatchChoiceIndex


def event(*, reconstructed=False):
    return {
        "event_id": "event-1", "instance": {"id": "instance-1"}, "mod": {"name": "Winner"},
        "source": {"archive": "Winner.zip", "reconstructed": reconstructed},
        "steps": [{"name": "Patches", "visible": True, "groups": [{"name": "Compatibility", "options": [
            {"id": "option-1", "name": "Picked", "selected": True,
             "files": [{"kind": "file", "resolved": "Patch.esp", "source": "a", "order": 1}],
             "plugins": ["Patch.esp"]},
            {"id": "option-2", "name": "Skipped", "selected": False,
             "files": [{"kind": "file", "resolved": "Patch.esp", "source": "b", "order": 2}]},
        ]}]}],
    }


def find(events, plugin="Patch.esp", instance="instance-1", mod="Winner", archive="Winner.zip"):
    return PatchChoiceIndex(events).lookup(instance, mod, plugin, archive)


def test_exact_current_option_and_reconstructed_metadata():
    for reconstructed in (False, True):
        result = find([event(reconstructed=reconstructed)], plugin="pAtCh.ESP", mod="WINNER")
        assert result["status"] == "matched"
        assert result["candidates"] == [{"event_id": "event-1", "step": "Patches", "group": "Compatibility",
                                         "option": "Picked", "option_id": "option-1", "kind": "option",
                                         "evidence": "exact_file", "overwritten": False}]
        assert ("reconstructed" in result["flags"]) is reconstructed


def test_scoping_requires_one_current_record_and_matching_known_archive():
    record = event()
    assert find([record], instance="other")["status"] == "unavailable"
    assert find([record], mod="Win")["status"] == "unavailable"
    assert find([record], archive="older.zip")["flags"] == ["archive_mismatch"]
    assert find([record], archive="")["status"] == "unavailable"
    assert find([record, deepcopy(record)])["flags"] == ["duplicate_events"]
    record["removed_at"] = "2026-12-14"
    assert find([record])["status"] == "unavailable"


def test_exact_root_filename_only_and_no_unpicked_or_names_only_guesses():
    record = event()
    option = record["steps"][0]["groups"][0]["options"][0]
    option["files"][0]["resolved"] = "subdir/Patch.esp"
    option["plugins"] = []
    assert find([record])["status"] == "no_match"
    assert find([record], plugin="subdir/Patch.esp")["status"] == "unavailable"
    option["files"] = []
    option["name"] = "Patch.esp"
    assert find([record])["status"] == "no_match"
    option["selected"] = False
    option["plugins"] = ["Patch.esp"]
    assert find([record])["status"] == "no_match"


def test_legacy_plugin_evidence_and_unknown_contenders_are_not_claimed_as_exact():
    record = event(reconstructed=True)
    option = record["steps"][0]["groups"][0]["options"][0]
    del option["files"]
    result = find([record])
    assert result["status"] == "ambiguous"
    assert result["candidates"][0]["evidence"] == "listed_plugin"
    assert "incomplete_files" in result["flags"]
    option["files"] = []
    option["files_truncated"] = True
    assert find([record])["status"] == "ambiguous"
    option["files_truncated"] = False
    option["files"] = [{"kind": "file", "resolved": "subdir/Patch.esp", "order": 1}]
    assert find([record])["candidates"][0]["evidence"] == "listed_plugin"


def test_names_only_selected_option_makes_other_evidence_incomplete():
    record = event()
    record["steps"][0]["groups"][0]["options"].append({"id": "unknown", "name": "Mystery", "selected": True})
    assert "incomplete_files" in find([record])["flags"]


def test_multiple_picked_entries_root_folder_and_merge_expose_uncertainty():
    record = event()
    options = record["steps"][0]["groups"][0]["options"]
    options[1]["selected"] = True
    answer = find([record])
    assert answer["status"] == "ambiguous" and len(answer["candidates"]) == 2
    assert {c["overwritten"] for c in answer["candidates"]} == {True, False}
    options[1]["files"] = [{"kind": "folder", "resolved": "", "source": "folder", "order": 2}]
    assert "root_folder" in find([record])["flags"]
    record["source"]["reinstallation"] = True
    assert "possible_merge" in find([record])["flags"]


def test_automatic_and_required_are_not_described_as_options():
    record = event()
    record["steps"] = []
    record["required_files"] = {"files": [{"kind": "file", "resolved": "Patch.esp", "order": 1}]}
    assert find([record])["candidates"][0]["kind"] == "required"
    del record["required_files"]
    record["automatic_installs"] = [{"id": "conditional:0", "installed": True,
                                     "files": [{"kind": "file", "resolved": "Patch.esp", "order": 1}]}]
    assert find([record])["candidates"][0]["kind"] == "automatic"


def test_index_reused_without_rebuilding_for_each_plugin():
    index = PatchChoiceIndex([event()])
    index.lookup("instance-1", "Winner", "Patch.esp", "Winner.zip")
    first = index._indexes[("instance-1", "winner")]
    index.lookup("instance-1", "Winner", "Other.esp", "Winner.zip")
    assert index._indexes[("instance-1", "winner")] is first
