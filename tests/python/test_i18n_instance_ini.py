"""Where MO2's ModOrganizer.ini is: found the way MO2 finds it, so a non-portable instance's language is read too."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / "python"))

from fomod_logger_support import i18n  # noqa: E402

RUSSIAN_SYSTEM = ["ru-RU", "en-US"]
ENGLISH_SYSTEM = ["en-US", "ru-RU"]


@pytest.fixture(autouse=True)
def _english_after(monkeypatch):
    monkeypatch.delenv(i18n.OVERRIDE_VARIABLE, raising=False)
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def _ini(folder: Path, language: str | None, data: bytes | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    ini = folder / "ModOrganizer.ini"
    ini.write_bytes(data if data is not None else f"[Settings]\nlanguage={language}\n".encode("utf-8"))
    return ini


def _layout(tmp_path: Path):
    """A fake machine: MO2's folder, the AppData root, and an unrelated base folder (none holds an ini yet)."""

    app = tmp_path / "MO2 program"
    local = tmp_path / "AppData" / "Local" / "ModOrganizer"
    base = tmp_path / "Games" / "Skyrim base"
    for folder in (app, local, base):
        folder.mkdir(parents=True)
    return app, local, base


def _apply(base, system=(), *, app="", name="", roots=(), profile=None, data=""):
    return i18n.apply_mo2_language(
        base, system, profile, app_dir=str(app), instance_reader=lambda: name, local_roots=[str(r) for r in roots],
        data_path=str(data))


def test_a_non_portable_instance_is_read_from_appdata_not_from_the_base_folder(tmp_path):
    app, local, base = _layout(tmp_path)
    _ini(local / "Skyrim", "ru")
    assert not (app / "portable.txt").exists() and not (base / "ModOrganizer.ini").exists()
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    assert i18n.language() == "ru"
    assert i18n.find_mo2_ini(base, None, app_dir=str(app), instance_reader=lambda: "Skyrim",
                             local_roots=[str(local)]) == local / "Skyrim" / "ModOrganizer.ini"
    # The same machine, English: the AppData ini decides, not the Russian system.
    _ini(local / "Skyrim", "en")
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local]) == "en"


def test_portable_txt_beside_the_exe_wins_over_a_global_instance_name(tmp_path):
    app, local, base = _layout(tmp_path)
    (app / "portable.txt").write_text("", encoding="utf-8")
    _ini(app, "ru")
    _ini(local / "Skyrim", "en")
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    candidates = i18n.mo2_ini_candidates(
        base, None, app_dir=str(app), instance_reader=lambda: "Skyrim", local_roots=[str(local)])
    assert candidates[0] == app / "ModOrganizer.ini"


def test_an_empty_instance_name_uses_the_ini_beside_the_exe(tmp_path):
    app, local, base = _layout(tmp_path)
    _ini(app, "ru")                                    # no portable.txt, no name: MO2 treats it as the portable one
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="", roots=[local]) == "ru"
    _ini(local / "Other", "en")                        # an instance nobody selected is never read
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="", roots=[local]) == "ru"


def test_the_base_folder_still_works_as_before(tmp_path):
    app, local, base = _layout(tmp_path)
    _ini(base, "ru")
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="", roots=[local]) == "ru"
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Missing", roots=[local]) == "ru"    # a name with no ini behind it
    assert _apply(base, ENGLISH_SYSTEM) == "ru"                                            # nothing else known at all


def test_the_profile_folders_instance_is_the_last_fallback(tmp_path):
    app, local, base = _layout(tmp_path)
    instance = tmp_path / "Elsewhere" / "Instance"
    _ini(instance, "ru")
    profile = instance / "profiles" / "Default"
    profile.mkdir(parents=True)
    assert _apply(base, ENGLISH_SYSTEM, app=app, roots=[local], profile=profile) == "ru"
    _ini(base, "en")                                   # an earlier candidate wins
    assert _apply(base, RUSSIAN_SYSTEM, app=app, roots=[local], profile=profile) == "en"


def test_no_ini_anywhere_follows_the_system_language_like_mo2_with_no_setting(tmp_path):
    app, local, base = _layout(tmp_path)
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "en"
    assert _apply(base, [], app=app, name="Skyrim", roots=[local]) == "en"
    assert _apply(base, ["fr-FR"], app=app, name="Skyrim", roots=[local]) == "en"
    assert i18n.mo2_language_for_instance(base, None, app_dir=str(app), instance_reader=lambda: "Skyrim",
                                          local_roots=[str(local)]) == ""
    # The environment override still wins over everything.
    import os
    os.environ[i18n.OVERRIDE_VARIABLE] = "en"
    try:
        assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local]) == "en"
    finally:
        del os.environ[i18n.OVERRIDE_VARIABLE]


def test_an_ini_that_is_found_but_cannot_be_read_still_gives_english(tmp_path):
    app, local, base = _layout(tmp_path)
    for garbage in (b"\xff\xfe\x00", b"\xfe\xff\xd8"):                       # UTF-16 with a BOM stays strict
        _ini(local / "Skyrim", None, garbage)
        assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local]) == "en", garbage
    _ini(local / "Skyrim", None, b"\xef\xbb\xbf[Settings]\r\nlanguage=ru_RU\r\n")   # BOM text is read as before
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    _ini(local / "Skyrim", None, b"[Settings]\nlanguage=en\nlanguage=ru\n")        # the last value wins
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    _ini(local / "Skyrim", None, b"[Settings]\nlanguage=\n")                       # empty: the system's language
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "en"


def test_an_instance_started_with_i_reads_its_own_base_folder_not_the_last_chosen_instance(tmp_path):
    # MO2 started for instance B (-i or a moshortcut) never writes CurrentInstance, which still names A.
    app, local, base = _layout(tmp_path)
    _ini(base, "en")                                  # B: the running instance's own folder (the default base folder)
    _ini(local / "A", "ru")                           # A: the last instance chosen
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="A", roots=[local]) == "en"
    candidates = i18n.mo2_ini_candidates(
        base, None, app_dir=str(app), instance_reader=lambda: "A", local_roots=[str(local)])
    assert candidates.index(base / "ModOrganizer.ini") < candidates.index(local / "A" / "ModOrganizer.ini")


def test_a_base_folder_elsewhere_still_finds_the_instance_through_the_user_wide_name(tmp_path):
    # The reported case: base_directory is an unrelated folder with no ini, the ini is under AppData.
    app, local, base = _layout(tmp_path)
    _ini(local / "Skyrim", "ru")
    assert not (base / "ModOrganizer.ini").exists()
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"


def test_portable_txt_beats_both_the_base_folder_and_the_user_wide_name(tmp_path):
    app, local, base = _layout(tmp_path)
    (app / "portable.txt").write_text("", encoding="utf-8")
    _ini(app, "ru")
    _ini(base, "en")
    _ini(local / "Skyrim", "en")
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local]) == "ru"


def test_the_finder_never_raises_on_a_failing_reader_or_odd_arguments(tmp_path):
    app, local, base = _layout(tmp_path)
    _ini(base, "ru")

    def failing() -> str:
        raise RuntimeError("QSettings is not available")

    assert _apply_with(base, instance_reader=failing, app_dir=str(app), local_roots=[str(local)]) == "ru"
    assert i18n.mo2_ini_candidates(base, app_dir=str(app), instance_reader=failing, local_roots=[str(local)]) == [
        base / "ModOrganizer.ini", app / "ModOrganizer.ini"]
    # Odd values everywhere: nothing raises, nothing is found, the system language decides.
    i18n.find_mo2_ini(object(), object(), app_dir=object(), instance_reader=lambda: object(), local_roots=object(),
                      data_path=object())
    assert i18n.apply_mo2_language(None, RUSSIAN_SYSTEM, None, app_dir="", instance_reader=failing,
                                   local_roots=[]) == "ru"
    assert i18n.apply_mo2_language(object(), object(), object(), app_dir=None) in ("en", "ru")
    assert i18n.mo2_ini_candidates(None, None, app_dir="", instance_reader=lambda: None, local_roots=[]) == []


def test_mo2s_own_data_path_ini_is_read_first_and_beats_every_other_candidate(tmp_path):
    # MO2 sets the Qt property "dataPath" to the running instance's folder, however it was started.
    app, local, base = _layout(tmp_path)
    instance = local / "McSmoke"
    (app / "portable.txt").write_text("", encoding="utf-8")
    _ini(app, "en")                                   # portable.txt's ini
    _ini(base, "en")                                  # the base folder's
    _ini(local / "Other", "en")                       # CurrentInstance's
    _ini(instance, "ru")                              # MO2's own
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Other", roots=[local], data=instance) == "ru"
    candidates = i18n.mo2_ini_candidates(
        base, None, app_dir=str(app), instance_reader=lambda: "Other", local_roots=[str(local)], data_path=str(instance))
    assert candidates[0] == instance / "ModOrganizer.ini"
    assert candidates[1:] == [app / "ModOrganizer.ini", base / "ModOrganizer.ini", local / "Other" / "ModOrganizer.ini"]
    _ini(instance, "en")                              # and English from it stays English on a Russian system
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Other", roots=[local], data=instance) == "en"


def test_a_custom_base_folder_with_i_and_no_current_instance_reads_the_data_path_ini(tmp_path):
    # The case the fallbacks cannot see: base_directory elsewhere with no ini, -i start, CurrentInstance empty.
    app, local, base = _layout(tmp_path)
    instance = local / "McSmoke"
    _ini(instance, "ru")
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="", roots=[local]) == "en"           # without it: no ini, system
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="", roots=[local], data=instance) == "ru"


def test_a_data_path_without_an_ini_falls_through_to_the_old_order(tmp_path):
    app, local, base = _layout(tmp_path)
    instance = local / "McSmoke"
    instance.mkdir()
    assert not (instance / "ModOrganizer.ini").exists()
    _ini(local / "Skyrim", "ru")
    assert _apply(base, ENGLISH_SYSTEM, app=app, name="Skyrim", roots=[local], data=instance) == "ru"
    _ini(base, "en")                                  # the base folder's ini still goes before CurrentInstance's
    assert _apply(base, RUSSIAN_SYSTEM, app=app, name="Skyrim", roots=[local], data=instance) == "en"
    # A missing, empty or blank value is skipped and adds no candidate.
    for data in ("", "   "):
        assert i18n.mo2_ini_candidates(base, None, app_dir=str(app), instance_reader=lambda: "", local_roots=[],
                                       data_path=data) == [base / "ModOrganizer.ini", app / "ModOrganizer.ini"]


def test_the_data_path_reader_is_used_by_default_and_never_raises(monkeypatch, tmp_path):
    app, local, base = _layout(tmp_path)
    instance = local / "McSmoke"
    _ini(instance, "ru")
    monkeypatch.setattr(i18n, "_default_data_path", lambda: str(instance))
    assert i18n.apply_mo2_language(base, ENGLISH_SYSTEM, None, app_dir="", instance_reader=lambda: "",
                                   local_roots=[]) == "ru"

    def failing() -> str:
        raise RuntimeError("no Qt")

    monkeypatch.setattr(i18n, "_default_data_path", failing)
    assert i18n.mo2_ini_candidates(base, app_dir="", instance_reader=lambda: "", local_roots=[]) == [
        base / "ModOrganizer.ini"]


def test_the_real_data_path_reader_gives_text_for_every_kind_of_property(monkeypatch):
    monkeypatch.undo()          # the conftest replaced it for the suite; this is the real one
    QtCore = pytest.importorskip("PyQt6.QtCore")
    assert isinstance(i18n._default_data_path(), str)
    existing = QtCore.QCoreApplication.instance()
    application = existing or QtCore.QCoreApplication([])
    old = application.property("dataPath")
    try:
        application.setProperty("dataPath", "C:/some/instance")
        assert i18n._default_data_path() == "C:/some/instance"
        application.setProperty("dataPath", "  ")
        assert i18n._default_data_path() == ""
        application.setProperty("dataPath", 12)
        assert i18n._default_data_path() == ""
    finally:
        application.setProperty("dataPath", old)
        if existing is None:        # leave no application behind: other tests create their own
            del application
            import gc
            gc.collect()


def _apply_with(base, **lookup):
    return i18n.apply_mo2_language(base, ENGLISH_SYSTEM, None, **lookup)


def test_the_default_readers_never_raise_and_return_plain_values(monkeypatch):
    monkeypatch.undo()          # the conftest replaced them for the suite; these are the real ones
    assert isinstance(i18n._default_app_dir(), str)
    assert isinstance(i18n._default_instance_name(), str)
    roots = i18n._default_local_roots()
    assert isinstance(roots, list) and all(isinstance(root, str) for root in roots)
    monkeypatch.setenv("LOCALAPPDATA", str(Path("C:/fake local")))
    assert str(Path("C:/fake local") / "ModOrganizer") in i18n._default_local_roots()
