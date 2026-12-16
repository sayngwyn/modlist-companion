"""Contract for v1.3.0 MO2 locales. Exercise the real files through every public formatter."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from collections import Counter

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from fomod_logger_support import i18n  # noqa: E402

CODES = ("es", "pt_BR", "de", "it", "ja", "ko")
EAST = ("ja", "ko", "zh_CN", "zh_TW")
SEPS = {"de": ".", "it": ".", "pt_BR": ".", "es": "\u202f", "ru": "\u00a0"}


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.delenv(i18n.OVERRIDE_VARIABLE, raising=False)
    i18n.use_translations(None)
    yield
    i18n.set_language("en")


@pytest.mark.parametrize("code,examples", [
    ("de", "de-DE de_AT DE-ch de_Latn_DE"),
    ("it", "it_IT it-CH IT"),
    ("es", "es es_ES ES-mx es-419 es-Latn-419"),
    ("pt_BR", "pt pt_BR pt-br pt_Latn_BR pt_BR.UTF-8"),
    ("ko", "ko ko_KR KO-kore-KR"),
    ("ja", "ja ja_JP ja-Jpan-JP JA_JP.utf8"),
    ("en", "pt-PT pt-AO pt-BRA es_ de--DE de_Cyrl it-1234-ja ja-Hans ko-Jpan"),
])
def test_mo2_and_system_tags(tmp_path, code, examples, monkeypatch):
    for raw in examples.split():
        assert i18n.normalize(raw) == code
        assert i18n.normalize(code) == code
        assert i18n.resolve_language("", [raw]) == code
        assert i18n.resolve_language(None, [raw]) == "en"
        (tmp_path / "ModOrganizer.ini").write_text("[Settings]\nlanguage=" + raw + "\n", encoding="utf8")
        assert i18n.apply_mo2_language(tmp_path, ["ru"], app_dir="", data_path="",
                                       instance_reader=lambda: "", local_roots=[]) == code
        assert i18n.resolve_language(raw, ["ru"]) == code
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, "zh-TW")
    assert i18n.resolve_language(code) == "zh_TW"


@pytest.mark.parametrize("lang,short,day", [
    ("de", "05.01.", "Montag, 05.01.2026"), ("it", "05/01", "lunedì, 05/01/2026"),
    ("es", "05/01", "lunes, 05/01/2026"), ("pt_BR", "05/01", "segunda-feira, 05/01/2026"),
    ("ja", "1月5日", "2026年1月5日 (月曜日)"), ("ko", "1월 5일", "2026년 1월 5일 (월요일)"),
])
def test_local_values(lang, short, day):
    i18n.set_language(lang)
    moment = datetime(2026, 1, 5, 3, 4)
    assert i18n.fmt_date(moment, "short") == short
    assert i18n.fmt_date(moment, "day") == day
    assert i18n.fmt_date(moment, "clock") == "03:04"
    assert i18n.fmt_date(moment, "date_time") == str(i18n.fmt_date(moment, "date")) + " 03:04"
    assert i18n.fmt_date(None, "date") is None
    assert i18n.fmt_date(moment, "bogus") is None
    assert i18n.fmt_number(1234567) == SEPS.get(lang, ",").join(["1", "234", "567"])
    for n in (0, 1, 2, 11, 21, -1, 1000000):
        singular = (abs(n) == 1 or (lang == "pt_BR" and n == 0)) and lang not in EAST
        assert i18n.plural_form(n) == ("one" if singular else "other")


def unique(pairs):
    assert len(pairs) == len(dict(pairs))
    return dict(pairs)


@pytest.mark.parametrize("code", (*CODES, "zh_CN", "zh_TW"))
def test_entire_catalog(code):
    base = i18n.LOCALE_DIR
    catalog = json.loads((base / "catalog.json").read_text(encoding="utf-8"))["messages"]
    raw = (base / (code + ".json")).read_text(encoding="utf8")
    data = json.loads(raw, object_pairs_hook=unique)
    assert data["language"] == code
    assert i18n.set_language(code) == code
    assert len(catalog) == len(data["messages"]) == len(i18n._catalog)
    for msg in catalog:
        src, ctx = msg["source"], msg.get("context", "")
        entry = i18n._catalog[ctx, src]
        plural = "plural" in msg
        if plural:
            assert set(entry) == ({"other"} if code in EAST else {"one", "other"}), src
        else:
            assert isinstance(entry, str) and i18n.tr(src, ctx) == entry
        tokens = Counter(re.findall(r"\{[^}]+\}", src))
        args = {token[1:-1].split(":")[0].split("!")[0]: 1234 for token in tokens}
        for n in (0, 1, 2, 101, 1234) if plural else (0,):
            text = entry[i18n.plural_form(n)] if plural else entry
            assert text.strip() and "\ufffd" not in text and "\x00" not in text
            assert Counter(re.findall(r"\{[^}]+\}", text)) == tokens, src
            assert text.count("\n") == src.count("\n"), src
            if plural:
                args.pop("n", None)
                result = i18n.trn(n, src, msg["plural"], ctx, **args)
                values = dict(args, n=n)
            else:
                result = i18n.trf(src, ctx, **args)
                values = args
            expected = text.format(**values)
            for token in tokens:
                if token.endswith(":,}"):
                    value = values[token[1:-3]]
                    expected = expected.replace(f"{value:,}", i18n.fmt_number(value))
            assert result == expected, (code, src, result, expected)
