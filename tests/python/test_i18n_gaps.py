"""Russian-only gaps found in review: a stored English "A program", and plural forms of a fraction."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / "python"))

from fomod_logger_support import i18n  # noqa: E402
from fomod_logger_support.core import history  # noqa: E402
from fomod_logger_support.history_tracker import program_name  # noqa: E402


@pytest.fixture(autouse=True)
def _english_after():
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def _entry(subject: str) -> dict:
    return {"subject": subject, "at": "2026-08-26T12:00:00+00:00", "ended_at": "2026-08-26T12:10:00+00:00",
            "exit_code": 0}


def test_an_unnamed_program_is_worded_at_display_and_stored_in_english():
    assert program_name("") == history.UNKNOWN_PROGRAM == "A program"          # storage stays English
    english = history.run_text(_entry("A program"), lambda moment: moment, i18n.trf)
    assert english.startswith("A program ran")
    i18n.set_language("ru")
    i18n.use_translations(lambda source, context, form: "PROGRAM" if source == "A program" else None)
    assert history.run_text(_entry("A program"), lambda moment: moment, i18n.trf).startswith("PROGRAM ")
    assert history.run_text(_entry(""), lambda moment: moment, i18n.trf).startswith("PROGRAM ")
    assert history.run_text(_entry("LOOT"), lambda moment: moment, i18n.trf).startswith("LOOT ")   # a real name stays


def test_a_fraction_takes_the_many_form_in_russian_and_english_is_unchanged():
    i18n.set_language("ru")
    for count, form in ((1.5, "many"), (2.5, "many"), (21.5, "many"), (-1.5, "many"), (1.0, "one"), (2.0, "few"),
                        (21.0, "one"), (5.0, "many"), (float("nan"), "many"), (float("inf"), "many"), (1, "one"),
                        ("3", "few")):
        assert i18n.plural_form(count) == form, count     # type: ignore[arg-type]
    i18n.set_language("en")
    assert [i18n.plural_form(count) for count in (0, 1, 2, 21)] == ["other", "one", "other", "other"]
    assert i18n.plural_form(1.5) == "one"        # untouched: English has always read int(count)
