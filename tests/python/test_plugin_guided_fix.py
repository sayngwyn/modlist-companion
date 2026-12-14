"""The guided fix hands the window the installed mods' names joined in the user's language; English is unchanged."""

from __future__ import annotations

import pytest

from fomod_logger_support import i18n

from test_plugin_contract import _FakeWindow, _alert_plugin, _base, _look, _with_village


@pytest.fixture(autouse=True)
def _english_after():
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def _fix_with_two_mods(tmp_path, monkeypatch, name):
    from test_patch_alerts import VILLAGE_OPTION

    _module, plugin, _folders = _alert_plugin(tmp_path, monkeypatch, name)
    windows: list = []
    plugin._create_window = lambda: windows.append(_FakeWindow()) or windows[-1]
    _look(plugin, _base())
    _look(plugin, _with_village(), _base()[0])
    assert plugin.activeProblems() == [100]
    group = plugin._alert_groups[0]
    group["mods"], group["mod_name"] = ["Bridges", "Village"], "Bridges and Village"    # a patch for two mods
    return plugin, windows, VILLAGE_OPTION


def test_english_names_two_mods_with_and(tmp_path, monkeypatch):
    plugin, windows, option = _fix_with_two_mods(tmp_path, monkeypatch, "guided_two_en")
    plugin.startGuidedFix(100)
    assert [entry[1:] for entry in windows[0].highlighted] == [(option, "Bridges and Village")]


def test_russian_names_two_mods_through_the_translation_layer(tmp_path, monkeypatch):
    plugin, windows, option = _fix_with_two_mods(tmp_path, monkeypatch, "guided_two_ru")
    i18n.set_language("ru")
    i18n.use_translations(lambda source, context, form: "{names} и {last}"
                          if (source, context) == ("{names} and {last}", "a list of names") else None)
    plugin.startGuidedFix(100)
    assert [entry[1:] for entry in windows[0].highlighted] == [(option, "Bridges и Village")]
