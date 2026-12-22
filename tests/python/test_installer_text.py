"""The installer's translatable text (C++) and the translators' list of it (installer_text.py) stay in step."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from fomod_logger_support import installer_text
from fomod_logger_support.i18n import SUPPORTED

SOURCE = Path(__file__).resolve().parents[2]
LOCALES = SOURCE / "python" / "fomod_logger_support" / "locale"
# installerText("a" "b") and filled("a" "b", ...): one or more adjacent literals.
_CALL = re.compile(r'\b(?:installerText|filled)\(\s*((?:"(?:[^"\\\n]|\\.)*"\s*)+)')
_PLACEHOLDER = re.compile(r"\{[a-z]+\}")


def native_texts() -> set[str]:
    found = set()
    for path in sorted((SOURCE / "src").glob("*.cpp")):
        for match in _CALL.finditer(path.read_text(encoding="utf-8")):
            found.add("".join(ast.literal_eval(part) for part in re.findall(r'"(?:[^"\\\n]|\\.)*"', match.group(1))))
    return found


def test_every_installer_text_is_listed_and_nothing_else():
    assert len(installer_text.INSTALLER_TEXTS) == len(set(installer_text.INSTALLER_TEXTS))
    assert set(installer_text.INSTALLER_TEXTS) == native_texts()


@pytest.mark.parametrize("language", [code for code in SUPPORTED if code != "en"])
def test_every_language_has_every_installer_text_with_its_placeholders(language):
    data = json.loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))
    translated = {entry["source"]: entry["translation"] for entry in data["messages"]
                  if entry.get("context") == "installer"}
    assert set(translated) == native_texts()
    for source, translation in translated.items():
        assert translation.strip()
        assert sorted(_PLACEHOLDER.findall(translation)) == sorted(_PLACEHOLDER.findall(source)), source
