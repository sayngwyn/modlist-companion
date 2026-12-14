"""MO2's language setting: what ModOrganizer.ini holds, in every spelling, and what follows from it."""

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


def _ini_bytes(folder: Path, data: bytes) -> Path:
    (folder / "ModOrganizer.ini").write_bytes(data)
    return folder


@pytest.mark.parametrize("data,expected", [
    (b"[Settings]\nlanguage=ru\n", "ru"),
    (b"[Settings]\nlanguage=ru_RU\n", "ru"),
    (b"[Settings]\nlanguage=ru-RU\n", "ru"),
    (b"[Settings]\nlanguage=ru.UTF-8\n", "ru"),
    (b"[Settings]\nLanguage=RU_ru\n", "ru"),
    (b"[settings]\r\nlanguage=\"ru\"\r\n", "ru"),
    (b"[Settings]\nlanguage=en\n", "en"),
    (b"[Settings]\nlanguage=de\n", "en"),
    (b"[Settings]\nlanguage=rus\n", "en"),
])
def test_the_language_value_decides_whatever_the_system_says(tmp_path, data, expected):
    for system in (RUSSIAN_SYSTEM, ENGLISH_SYSTEM, []):
        assert i18n.apply_mo2_language(_ini_bytes(tmp_path, data), system) == expected, system


@pytest.mark.parametrize("data", [
    b"[Settings]\nlanguage=\n",                 # empty
    b"[Settings]\nstyle=x\n",                   # no language key
    b"[General]\ngameName=Skyrim\n",            # no [Settings] section
    b"",                                        # an empty file
])
def test_an_empty_or_missing_language_follows_the_system_like_mo2_does(tmp_path, data):
    folder = _ini_bytes(tmp_path, data)
    assert i18n.mo2_language_setting(folder) == ""
    assert i18n.apply_mo2_language(folder, RUSSIAN_SYSTEM) == "ru"
    assert i18n.apply_mo2_language(folder, ["RU"]) == "ru"
    assert i18n.apply_mo2_language(folder, ENGLISH_SYSTEM) == "en"
    assert i18n.apply_mo2_language(folder, ["de-DE"]) == "en"
    assert i18n.apply_mo2_language(folder, []) == "en"


def test_a_bom_or_utf16_ini_is_read_not_mistaken_for_empty(tmp_path):
    text = "[General]\ngamePath=C:/Games\n\n[Settings]\nlanguage={}\n"
    variants = {
        "utf-8 BOM": lambda value: b"\xef\xbb\xbf" + text.format(value).encode("utf-8"),
        "utf-16 LE BOM": lambda value: b"\xff\xfe" + text.format(value).encode("utf-16-le"),
        "utf-16 BE BOM": lambda value: b"\xfe\xff" + text.format(value).encode("utf-16-be"),
    }
    for name, make in variants.items():
        folder = _ini_bytes(tmp_path, make("ru_RU"))
        assert i18n.mo2_language_setting(folder) == "ru_RU", name
        assert i18n.apply_mo2_language(folder, ENGLISH_SYSTEM) == "ru", name
        folder = _ini_bytes(tmp_path, make("en"))          # a decoded "en" must not fall through to the system's
        assert i18n.mo2_language_setting(folder) == "en", name
        assert i18n.apply_mo2_language(folder, RUSSIAN_SYSTEM) == "en", name


def test_an_unreadable_or_undecodable_ini_gives_english_even_with_a_russian_system(tmp_path):
    assert i18n.mo2_language_setting(tmp_path) is None                      # no file: unknown to this one-folder reader
    for garbage in (b"\xff\xfe\x00", b"\xfe\xff\xd8"):                      # UTF-16 with a BOM stays strict
        folder = _ini_bytes(tmp_path, garbage)
        assert i18n.mo2_language_setting(folder) is None, garbage
        assert i18n.apply_mo2_language(folder, RUSSIAN_SYSTEM) == "en", garbage
    (tmp_path / "ModOrganizer.ini").unlink()
    (tmp_path / "ModOrganizer.ini").mkdir()                                 # a folder where the file should be: no file
    assert i18n.apply_mo2_language(tmp_path, RUSSIAN_SYSTEM) == "ru"        # (v1.0.7: no ini at all follows the system)


def test_a_non_utf8_byte_elsewhere_in_the_ini_does_not_hide_the_language(tmp_path):
    ansi = b"[General]\npath=C:/Jos\xe9\n\n[Settings]\nlanguage=ru\n"      # a path saved in an ANSI code page
    folder = _ini_bytes(tmp_path, ansi)
    assert i18n.mo2_language_setting(folder) == "ru"
    assert i18n.apply_mo2_language(folder, ENGLISH_SYSTEM) == "ru"
    folder = _ini_bytes(tmp_path, ansi.replace(b"language=ru", b"language=en"))
    assert i18n.apply_mo2_language(folder, RUSSIAN_SYSTEM) == "en"
    # Bytes that are not text at all, no BOM, and no language key: no value, so the system's language decides.
    folder = _ini_bytes(tmp_path, b"\x80\x81\x82\xfa not text \xc3\x28")
    assert i18n.mo2_language_setting(folder) == ""
    # No ini at all (v1.0.7): MO2 would have no setting, so the system's language decides.
    assert i18n.apply_mo2_language(tmp_path / "missing", RUSSIAN_SYSTEM) == "ru"
    assert i18n.apply_mo2_language(tmp_path / "missing", ENGLISH_SYSTEM) == "en"


def test_a_repeated_key_or_section_takes_the_last_value_as_qsettings_does(tmp_path):
    folder = _ini_bytes(tmp_path, b"[Settings]\nlanguage=en\nlanguage=ru\n")
    assert i18n.mo2_language_setting(folder) == "ru"
    assert i18n.apply_mo2_language(folder, ENGLISH_SYSTEM) == "ru"
    folder = _ini_bytes(tmp_path, b"[Settings]\nlanguage=en\n[General]\nx=1\n[Settings]\nlanguage=ru\n")
    assert i18n.mo2_language_setting(folder) == "ru"
    folder = _ini_bytes(tmp_path, b"[Settings]\nlanguage=ru\nlanguage=en\n")
    assert i18n.apply_mo2_language(folder, RUSSIAN_SYSTEM) == "en"
    folder = _ini_bytes(tmp_path, b"[Settings]\nlanguage=ru\nlanguage=\n")      # the last one is empty: the system
    assert i18n.mo2_language_setting(folder) == ""


def test_the_override_variable_still_wins_over_the_ini_and_the_system(tmp_path, monkeypatch):
    folder = _ini_bytes(tmp_path, b"[Settings]\nlanguage=en\n")
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, "ru")
    assert i18n.apply_mo2_language(folder, ENGLISH_SYSTEM) == "ru"
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, "en")
    assert i18n.apply_mo2_language(_ini_bytes(tmp_path, b"[Settings]\nlanguage=ru\n"), RUSSIAN_SYSTEM) == "en"
