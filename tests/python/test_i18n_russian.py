"""The Russian translation file (locale/ru.json): complete, placeholder-safe, right plural forms through tr/trn/trf."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
SUPPORT = SOURCE / "python" / "fomod_logger_support"
sys.path.insert(0, str(SOURCE / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fomod_logger_support import i18n  # noqa: E402
import i18n_catalog  # noqa: E402

FORMS = ("one", "few", "many")


def _catalog() -> dict[tuple[str, str], dict]:
    data = json.loads(i18n_catalog.CATALOG.read_text(encoding="utf-8"))
    return {(entry.get("context", ""), entry["source"]): entry for entry in data["messages"]}


def _russian() -> dict[tuple[str, str], object]:
    data = json.loads((SUPPORT / "locale" / "ru.json").read_bytes().decode("utf-8"))
    return {(message.get("context", ""), message["source"]): message["translation"] for message in data["messages"]}


@pytest.fixture(autouse=True)
def _english_after():
    yield
    i18n.use_translations(None)
    i18n.set_language("en")


def test_the_file_is_utf8_without_a_bom():
    raw = (SUPPORT / "locale" / "ru.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    raw.decode("utf-8")


def test_every_catalog_entry_has_a_russian_translation_and_nothing_else_is_there():
    catalog, russian = _catalog(), _russian()
    assert sorted(set(catalog) - set(russian)) == []
    assert sorted(set(russian) - set(catalog)) == []
    data = json.loads((SUPPORT / "locale" / "ru.json").read_text(encoding="utf-8"))
    assert len(data["messages"]) == len(russian) == len(catalog)     # no entry twice


def test_plain_entries_are_text_and_plural_entries_have_one_few_many():
    catalog, russian = _catalog(), _russian()
    for key, entry in catalog.items():
        translation = russian[key]
        if "plural" in entry:
            assert isinstance(translation, dict), key
            assert set(translation) == set(FORMS), key
            assert all(isinstance(text, str) and text.strip() for text in translation.values()), key
        else:
            assert isinstance(translation, str) and translation.strip(), key


def test_every_translation_keeps_its_placeholders_exactly():
    catalog, russian = _catalog(), _russian()
    bad = []
    for key, entry in catalog.items():
        wanted = entry.get("placeholders", [])
        translation = russian[key]
        for form, text in ([(f, translation[f]) for f in FORMS] if isinstance(translation, dict)
                           else [("", translation)]):
            if i18n_catalog.placeholders(text) != wanted:           # type: ignore[arg-type]
                bad.append((key, form, wanted, i18n_catalog.placeholders(text)))   # type: ignore[arg-type]
    assert bad == []


def test_every_translation_formats_with_its_placeholders():
    catalog, russian = _catalog(), _russian()
    for key, entry in catalog.items():
        names = {item.strip("{}").split(":")[0].split("!")[0] for item in entry.get("placeholders", [])}
        values = {name: 1234 for name in names if name}
        translation = russian[key]
        for text in (translation.values() if isinstance(translation, dict) else [translation]):   # type: ignore[union-attr]
            text.format(**values)                                   # type: ignore[union-attr]


def test_the_real_file_is_what_set_language_loads():
    i18n.set_language("ru")
    catalog, russian = _catalog(), _russian()
    for key, entry in catalog.items():
        context, source = key
        translation = russian[key]
        if "plural" in entry:
            assert isinstance(translation, dict)
            for form in FORMS:
                assert i18n._lookup(source, context, form) == translation[form], (key, form)
        else:
            assert i18n.tr(source, context) == translation


def _plural_entries() -> list[tuple[str, str, str, dict]]:
    return [(context, source, entry["plural"], entry) for (context, source), entry in _catalog().items()
            if "plural" in entry]


def test_plural_forms_by_count_through_trn_for_every_plural_entry():
    expected = {0: "many", 1: "one", 2: "few", 3: "few", 4: "few", 5: "many", 11: "many", 12: "many", 14: "many",
                21: "one", 22: "few", 25: "many", 101: "one", 111: "many", 1234: "few"}
    i18n.set_language("ru")
    russian = _russian()
    assert _plural_entries()
    for context, source, plural, entry in _plural_entries():
        names = {item.strip("{}").split(":")[0].split("!")[0] for item in entry.get("placeholders", [])}
        values = {name: 7 for name in names if name and name != "n"}
        for count, form in expected.items():
            want = russian[(context, source)][form].format(**{"n": count, **values})   # type: ignore[index]
            if "{n:,}" in source:
                want = russian[(context, source)][form].format(**{"n": i18n._Number(count), **values})   # type: ignore[index]
            assert i18n.trn(count, source, plural, context, **values) == want, (source, count)


def test_representative_counts_read_right_in_russian():
    i18n.set_language("ru")
    catalog, russian = _catalog(), _russian()
    sample = next(key for key, entry in catalog.items() if "plural" in entry and entry.get("placeholders") == ["{n}"]
                  and len({russian[key][form] for form in FORMS}) == 3)           # type: ignore[index]
    context, source = sample
    plural = catalog[sample]["plural"]
    forms = russian[sample]
    for count, form in ((1, "one"), (2, "few"), (5, "many"), (11, "many"), (21, "one"), (22, "few"), (25, "many")):
        assert i18n.trn(count, source, plural, context) == forms[form].format(n=count)         # type: ignore[index]
    # 1234 has the last digit 4: the "few" form, with the Russian thousands separator when the entry asks for one.
    assert i18n.trn(1234, source, plural, context) == forms["few"].format(n=1234)               # type: ignore[index]


def test_trf_formats_values_and_the_thousands_separator_the_russian_way():
    i18n.set_language("ru")
    catalog = _catalog()
    key = next(key for key, entry in catalog.items()
               if "plural" not in entry and entry.get("placeholders") == ["{count:,}"])
    context, source = key
    text = i18n.trf(source, context, count=1234)
    assert "1 234" in text or "1 234" in text, text
    assert "{" not in text
    # Every plain entry formats through trf with its own placeholders and leaves no brace behind.
    for (context, source), entry in catalog.items():
        if "plural" in entry:
            continue
        names = {item.strip("{}").split(":")[0].split("!")[0] for item in entry.get("placeholders", [])}
        out = i18n.trf(source, context, **{name: 5 for name in names if name})
        assert "{" not in out and "}" not in out, (source, out)


def test_a_few_known_wordings():
    # The wording of the first entries (unchanged from the test file that came before the full translation).
    i18n.set_language("ru")
    assert i18n.tr("Modlist Companion encountered a runtime error") == "В работе Modlist Companion произошла ошибка"
    assert i18n.trf("New patches available for {mods}", mods="X") == "Доступны новые патчи для X"
    assert i18n.tr("{names} and {last}", "a list of names") == "{names} и {last}"
    assert i18n.tr("Open the Modlist Companion window when MO2 starts") == \
        "Открывать окно Modlist Companion при запуске MO2"


def test_counters_read_naturally_in_russian_for_1_2_5_11_21_22():
    i18n.set_language("ru")
    cases = [
        (("{n} removed", "{n} removed", "options removed from an installer"), "Удалено: {n}"),
        (("{n} renamed", "{n} renamed", "options renamed in an installer"), "Переименовано: {n}"),
        (("−{n} unpicked", "−{n} unpicked", "options unpicked"), "Не выбрано: {n}"),
    ]
    for (one, other, context), want in cases:
        for count in (1, 2, 5, 11, 21, 22):
            assert i18n.trn(count, one, other, context) == want.format(n=count), (one, count)
    added = {1: "+1 новый вариант", 2: "+2 новых варианта", 5: "+5 новых вариантов", 11: "+11 новых вариантов",
             21: "+21 новый вариант", 22: "+22 новых варианта"}
    for count, text in added.items():
        assert i18n.trn(count, "+{n} new", "+{n} new", "new options") == text
    off = {1: "1 плагин отключён", 2: "2 плагина отключено", 5: "5 плагинов отключено", 11: "11 плагинов отключено",
           21: "21 плагин отключён", 22: "22 плагина отключено"}
    for count, text in off.items():
        assert i18n.trn(count, "{n} plugin switched off", "{n} plugins switched off") == text


def test_new_review_texts_have_both_languages_and_the_right_plural_forms():
    i18n.set_language("ru")
    assert i18n.tr("Scan again") == "Проверить снова" and i18n.tr("No logged installer") == "Нет записанного установщика"
    for count, text in ((1, "Ещё 1 плагин не удалось проверить"), (2, "Ещё 2 плагина не удалось проверить"),
                        (5, "Ещё 5 плагинов не удалось проверить"), (11, "Ещё 11 плагинов не удалось проверить"),
                        (21, "Ещё 21 плагин не удалось проверить"), (22, "Ещё 22 плагина не удалось проверить")):
        assert i18n.trn(count, "{n} more plugin could not be checked", "{n} more plugins could not be checked") == text
    i18n.set_language("en")
    assert i18n.trn(1, "{n} more plugin could not be checked", "{n} more plugins could not be checked") == "1 more plugin could not be checked"
