"""The title of an automatic patch for several mods: English is the stored label, today's text."""

from __future__ import annotations

from fomod_logger_support import i18n
from fomod_logger_support.core.missed_patches import find_missed_patches, item_label

from test_missed_patches import grass_patches_event, load_order


def test_an_automatic_patch_for_two_or_more_mods_is_worded_with_commas():
    automatic = [{"id": "conditional:0", "installed": False, "plugins": ["GP - Both.esp"],
                  "masters": ["Village.esp", "Bridges.esp", "Roads.esp"], "detects": []}]
    option = {"name": "Nothing", "plugins": [], "detects": []}
    [item] = find_missed_patches([grass_patches_event(village_option=option, automatic=automatic)],
                                 load_order("Village.esp", "Bridges.esp", "Roads.esp"))["missed"]
    assert len(item["needs"]) == 3 and item["automatic"] is True and item["label_kind"] == "automatic_patch"
    expected = "Automatic patch for " + ", ".join(item["needs"])
    assert item["label"] == expected                      # what the stored English label says
    assert item_label(item) == expected                   # and what the window shows in English: the same text
    assert item_label({"label_kind": "automatic_patch", "needs": ["A.esp", "B.esp"], "label": "x"}) == \
        "Automatic patch for A.esp, B.esp"
    assert item_label({"label_kind": "automatic_patch", "needs": ["A.esp"], "label": "x"}) == \
        "Automatic patch for A.esp"


def test_the_russian_title_keeps_the_comma_list():
    item = {"label_kind": "automatic_patch", "needs": ["A.esp", "B.esp"], "label": "x"}
    i18n.set_language("ru")
    try:
        text = item_label(item, i18n.trf)
        assert "A.esp, B.esp" in text and "Automatic" not in text
    finally:
        i18n.set_language("en")
