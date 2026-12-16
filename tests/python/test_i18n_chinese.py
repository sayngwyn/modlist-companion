'''Chinese support of the translation layer: language codes, plurals, numbers, dates and the zh_CN / zh_TW files.'''

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

SOURCE = Path(__file__).resolve().parents[2]
SUPPORT = SOURCE / 'python' / 'fomod_logger_support'
sys.path.insert(0, str(SOURCE / 'python'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fomod_logger_support import i18n  # noqa: E402
import i18n_catalog  # noqa: E402

CODES = ('zh_CN', 'zh_TW')
WEEK = ('星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日')
# Nothing of this machine's MO2 install may leak into a lookup of the ini.
ISOLATED: dict[str, Any] = {'data_path': '', 'app_dir': '', 'instance_reader': lambda: '', 'local_roots': []}
LIKELY_TRADITIONAL = ('AU', 'BN', 'GF', 'PF', 'HK', 'ID', 'MO', 'PA', 'PH', 'SR', 'TW', 'TH', 'GB', 'US', 'VN')

SIMPLIFIED = [
    'zh', 'ZH', ' zh ', 'zh-CN', 'zh_CN', 'ZH-cn', 'zh-SG', 'zh_MY', 'zh-Hans', 'zh_hans', 'zh-Hans-CN', 'zh-Hans-TW',
    'zh-Hans-HK', 'zh-Hans-US', 'zh-CN.UTF-8', 'zh_CN.GB18030', 'zh_CN@modifier', 'zh_CN.UTF-8@modifier', 'zh.UTF-8',
    'zh-DE', 'zh-CA', 'zh-JP', 'zh-FR', 'zh-KR',
]
TRADITIONAL = [
    'zh-TW', 'zh_TW', 'ZH-tw', 'zh-HK', 'zh-MO', 'zh-Hant', 'zh_hant', 'zh-Hant-TW', 'zh-Hant-CN', 'zh-Hant-SG',
    'zh-Hant-HK', 'zh_TW.UTF-8', 'zh_TW.Big5', 'zh_HK.UTF-8@modifier', 'zh-Hant.UTF-8', ' zh_TW ',
] + [f'zh-{region}' for region in LIKELY_TRADITIONAL] + [f'zh_{region.lower()}' for region in LIKELY_TRADITIONAL]
INVALID = [
    '', ' ', 'zh-', 'zh_', '-zh', 'zh--CN', 'zh-CN-', 'zh-foo', 'zh-C', 'zh-CNN', 'zh-CN-extra', 'zh-Hans-Hant',
    'zh-Hans-CN-x', 'zh_Hant_TW_x', 'zh-1234', 'zh-12', 'zhx', 'zh CN', 'zh-CN\x00', 'zh-\uff23\uff2e',
    'zh-\u0661\u0662\u0663', 'zh-Latn', 'zh-Latn-CN', 'zh-Cyrl', 'zh-Hani', 'zh-Bopo', 'chinese', 'hans', 'hant',
    'cn', 'tw', 'z', 'x-zh', 'zh-cmn-Hans',
]
RUSSIAN = ['ru', 'ru_RU', 'ru-RU', 'RU', ' ru ', 'ru_RU.UTF-8', 'ru.UTF-8', 'ru@modifier', 'Ru-Latn']
ENGLISH = ['en', 'EN', 'en_US', 'en-GB', 'en_US.UTF-8', 'nl', 'uk', 'fr', 'rus', 'ukr', 'fr_FR']
NOT_TEXT: list[Any] = [None, 3, 1.5, b'zh-CN', ['zh'], object()]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.delenv(i18n.OVERRIDE_VARIABLE, raising=False)
    yield
    i18n.use_translations(None)
    i18n.set_language('en')


@pytest.fixture
def locale_dir(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / 'locale'
    folder.mkdir()
    monkeypatch.setattr(i18n, 'LOCALE_DIR', folder)
    return folder


def _write(folder: Path, code: str, messages: list[dict[str, Any]]) -> None:
    text = json.dumps({'language': code, 'messages': messages}, ensure_ascii=False)
    (folder / f'{code}.json').write_bytes(text.encode('utf-8'))


def _ini(folder: Path, text: str) -> None:
    (folder / 'ModOrganizer.ini').write_text(text, encoding='utf-8')


# ---------- language codes ----------

def test_supported_codes():
    assert i18n.SUPPORTED == ('en', 'ru', 'zh_CN', 'zh_TW', 'es', 'pt_BR', 'de', 'ja', 'ko', 'it')


@pytest.mark.parametrize('code', SIMPLIFIED)
def test_simplified_tags(code):
    assert i18n.normalize(code) == 'zh_CN'


@pytest.mark.parametrize('code', TRADITIONAL)
def test_traditional_tags(code):
    assert i18n.normalize(code) == 'zh_TW'


@pytest.mark.parametrize('code', INVALID)
def test_malformed_or_unsupported_chinese_tags_are_english(code):
    assert i18n.normalize(code) == 'en'


@pytest.mark.parametrize('code', NOT_TEXT)
def test_input_that_is_not_text_is_english(code):
    assert i18n.normalize(code) == 'en'


@pytest.mark.parametrize('code', RUSSIAN)
def test_russian_normalization_is_unchanged(code):
    assert i18n.normalize(code) == 'ru'


@pytest.mark.parametrize('code', ENGLISH)
def test_english_and_other_languages_are_unchanged(code):
    assert i18n.normalize(code) == 'en'


def test_an_explicit_script_beats_the_region():
    assert i18n.normalize('zh-Hans-TW') == 'zh_CN'
    assert i18n.normalize('zh-Hans-HK') == 'zh_CN'
    assert i18n.normalize('zh-Hant-CN') == 'zh_TW'
    assert i18n.normalize('zh-Hant-SG') == 'zh_TW'


@pytest.mark.parametrize('code', SIMPLIFIED + TRADITIONAL + INVALID + RUSSIAN + ENGLISH + NOT_TEXT)
def test_normalizing_twice_changes_nothing(code):
    once = i18n.normalize(code)
    assert once in i18n.SUPPORTED
    assert i18n.normalize(once) == once


@pytest.mark.parametrize('code', i18n.SUPPORTED)
def test_every_supported_code_maps_to_itself(code):
    assert i18n.normalize(code) == code


@pytest.mark.parametrize('code, expected', [
    ('zh-Hant', 'zh_TW'), ('zh_CN.UTF-8', 'zh_CN'), ('zh-Latn', 'en'), ('ru-RU', 'ru'), ('de', 'de'), (None, 'en'),
    ('zh_TW', 'zh_TW')])
def test_set_language_returns_the_normalized_code(code, expected):
    assert i18n.set_language(code) == expected
    assert i18n.language() == expected
    assert i18n.set_language(i18n.language()) == expected


# ---------- switching scripts and the file per script ----------

def test_each_script_reads_only_its_own_file(locale_dir):
    _write(locale_dir, 'zh_CN', [
        {'source': 'Open', 'context': 'menu', 'translation': 'CN open'},
        {'source': 'Only simplified', 'translation': 'CN only'}])
    _write(locale_dir, 'zh_TW', [
        {'source': 'Open', 'context': 'menu', 'translation': 'TW open'},
        {'source': 'Only traditional', 'translation': 'TW only'}])
    for tag, code, mark in (('zh-CN', 'zh_CN', 'CN'), ('zh-Hant', 'zh_TW', 'TW'), ('zh', 'zh_CN', 'CN'),
                            ('zh-HK', 'zh_TW', 'TW'), ('zh-Hans-TW', 'zh_CN', 'CN'), ('zh-Hant-CN', 'zh_TW', 'TW'),
                            ('zh_TW.UTF-8', 'zh_TW', 'TW')):
        assert i18n.set_language(tag) == code
        assert i18n.tr('Open', 'menu') == f'{mark} open'
        assert i18n.tr('Open') == 'Open'                       # the context is part of the key
        own = 'Only simplified' if mark == 'CN' else 'Only traditional'
        other = 'Only traditional' if mark == 'CN' else 'Only simplified'
        assert i18n.tr(own) == f'{mark} only'
        assert i18n.tr(other) == other                         # no cross-script fallback
    assert i18n.set_language('en') == 'en'
    assert i18n.tr('Open', 'menu') == 'Open'
    assert i18n.tr('Only simplified') == 'Only simplified'


def test_a_missing_script_file_gives_english_and_never_the_other_script(locale_dir):
    _write(locale_dir, 'zh_TW', [{'source': 'Open', 'translation': 'TW open'}])
    assert i18n.set_language('zh-CN') == 'zh_CN'
    assert i18n.tr('Open') == 'Open'
    assert i18n.set_language('zh-TW') == 'zh_TW'
    assert i18n.tr('Open') == 'TW open'
    assert i18n.set_language('zh-Hans') == 'zh_CN'
    assert i18n.tr('Open') == 'Open'


def test_a_bad_chinese_file_gives_english(locale_dir):
    (locale_dir / 'zh_CN.json').write_text('{not json', encoding='utf-8')
    (locale_dir / 'zh_TW.json').write_bytes(b'\xef\xbb\xbf{"language": "zh_TW", "messages": []}')
    for code in CODES:
        assert i18n.set_language(code) == code
        assert i18n.tr('Open') == 'Open'
        assert i18n.trn(2, '{n} mod', '{n} mods') == '2 mods'


def test_existing_key_is_exact_and_missing_entries_fall_back_to_english(locale_dir):
    _write(locale_dir, 'zh_CN', [{'source': 'Open', 'context': 'menu', 'translation': 'CN open'}])
    i18n.set_language('zh_CN')
    assert i18n.tr('Open', 'menu') == 'CN open'
    assert i18n.tr('Open', 'other context') == 'Open'
    assert i18n.tr('Open ') == 'Open '
    assert i18n.tr('') == ''
    assert i18n.trf('Missing {name}', name='A') == 'Missing A'


# ---------- counts and numbers ----------

def test_chinese_has_the_single_category_other():
    for code in CODES:
        i18n.set_language(code)
        for count in (0, 1, 2, 5, 11, 21, 101, 1234, -1, 1.5):
            assert i18n.plural_form(count) == 'other', count
        assert i18n.plural_form('x') == 'other'       # type: ignore[arg-type]
    i18n.set_language('ru')
    assert [i18n.plural_form(count) for count in (1, 2, 5)] == ['one', 'few', 'many']
    i18n.set_language('en')
    assert [i18n.plural_form(count) for count in (1, 2)] == ['one', 'other']


def test_counts_use_the_other_text_for_every_count_including_one(locale_dir):
    _write(locale_dir, 'zh_CN', [{'source': '{n:,} mod', 'translation': {'other': 'CN {n:,} mod'}}])
    i18n.set_language('zh-CN')
    assert i18n.trn(1, '{n:,} mod', '{n:,} mods') == 'CN 1 mod'
    assert i18n.trn(0, '{n:,} mod', '{n:,} mods') == 'CN 0 mod'
    assert i18n.trn(2, '{n:,} mod', '{n:,} mods') == 'CN 2 mod'
    text = i18n.trn(1234, '{n:,} mod', '{n:,} mods')
    assert text == 'CN 1,234 mod'
    assert '\u00a0' not in text


def test_a_chinese_plural_entry_without_other_gives_the_english_forms(locale_dir):
    _write(locale_dir, 'zh_TW', [
        {'source': '{n} mod', 'translation': {'one': 'A {n}', 'few': 'B {n}', 'many': 'C {n}'}},
        {'source': '{n} file', 'translation': 'plain text'}])
    i18n.set_language('zh_TW')
    assert i18n.trn(1, '{n} mod', '{n} mods') == '1 mod'
    assert i18n.trn(5, '{n} mod', '{n} mods') == '5 mods'
    assert i18n.trn(1, '{n} file', '{n} files') == '1 file'      # a text for a plural key is not a plural form
    assert i18n.trn(3, '{n} none', '{n} nones') == '3 nones'
    assert i18n.tr('{n} mod') == '{n} mod'                        # a plural entry is not a plain text


def test_the_lookup_asks_the_hook_for_other_only():
    seen: list[tuple[str, str, str]] = []

    def hook(source: str, context: str, form: str) -> str | None:
        seen.append((source, context, form))
        return '{n:,} x'

    i18n.use_translations(hook)
    for code in CODES:
        seen.clear()
        i18n.set_language(code)
        assert i18n.trn(1, '{n:,} mod', '{n:,} mods', 'ctx') == '1 x'
        assert i18n.trn(1500, '{n:,} mod', '{n:,} mods', 'ctx') == '1,500 x'
        assert seen == [('{n:,} mod', 'ctx', 'other')] * 2
    i18n.set_language('ru')
    assert i18n.trn(1500, '{n:,} mod', '{n:,} mods', 'ctx').replace('\u00a0', ' ') == '1 500 x'
    i18n.set_language('en')
    assert i18n.trn(1500, '{n:,} mod', '{n:,} mods') == '1,500 mods'


def test_chinese_numbers_keep_the_comma_and_only_russian_uses_a_space(locale_dir):
    _write(locale_dir, 'zh_CN', [{'source': 'Showing {shown:,} of {count:,}', 'translation': 'S {shown:,}/{count:,}'},
                                 {'source': 'Broken {x}', 'translation': '{missing} {'}])
    i18n.set_language('zh_CN')
    assert i18n.trf('Showing {shown:,} of {count:,}', shown=1500, count=2000) == 'S 1,500/2,000'
    assert i18n.trf('Broken {x}', x=3) == 'Broken 3'
    for code in CODES:
        i18n.set_language(code)
        assert i18n.fmt_number(1234567) == '1,234,567'
        assert i18n.fmt_number(1234) == '1,234'
        assert i18n.fmt_number(999) == '999' and i18n.fmt_number(0) == '0' and i18n.fmt_number(-12345) == '-12,345'
    i18n.set_language('ru')
    russian = i18n.fmt_number(12345)
    assert ',' not in russian and russian.replace('\u00a0', ' ') == '12 345'
    i18n.set_language('en')
    assert i18n.fmt_number(12345) == '12,345'


# ---------- dates ----------

MONDAY = datetime(2026, 1, 5, 14, 5)
SUNDAY = datetime(2026, 12, 13, 9, 3)


@pytest.mark.parametrize('code', CODES)
def test_chinese_dates(code):
    i18n.set_language(code)
    assert i18n.fmt_date(MONDAY, 'clock') == '14:05'
    assert i18n.fmt_date(MONDAY, 'short') == '1月5日'
    assert i18n.fmt_date(MONDAY, 'date') == '2026年1月5日'
    assert i18n.fmt_date(MONDAY, 'day') == '2026年1月5日 星期一'
    assert i18n.fmt_date(MONDAY, 'date_time') == '2026年1月5日 14:05'
    assert i18n.fmt_date(SUNDAY, 'clock') == '09:03'
    assert i18n.fmt_date(SUNDAY, 'short') == '12月13日'
    assert i18n.fmt_date(SUNDAY, 'date') == '2026年12月13日'
    assert i18n.fmt_date(SUNDAY, 'day') == '2026年12月13日 星期日'
    assert i18n.fmt_date(SUNDAY, 'date_time') == '2026年12月13日 09:03'
    midnight = datetime(2026, 3, 1, 0, 0)
    assert i18n.fmt_date(midnight, 'clock') == '00:00'
    assert i18n.fmt_date(midnight, 'date_time') == '2026年3月1日 00:00'
    assert i18n.fmt_date(midnight, 'short') == '3月1日'


@pytest.mark.parametrize('code', CODES)
def test_every_weekday_name(code):
    i18n.set_language(code)
    for offset, name in enumerate(WEEK):
        moment = MONDAY + timedelta(days=offset)
        assert i18n.fmt_date(moment, 'day') == f'{moment.year}年{moment.month}月{moment.day}日 {name}'


@pytest.mark.parametrize('code', CODES)
def test_plain_dates_work_without_a_clock(code):
    i18n.set_language(code)
    assert i18n.fmt_date(date(2026, 1, 5), 'date') == '2026年1月5日'
    assert i18n.fmt_date(date(2026, 1, 5), 'day') == '2026年1月5日 星期一'
    assert i18n.fmt_date(date(2026, 1, 5), 'clock') is None
    assert i18n.fmt_date(date(2026, 1, 5), 'date_time') is None


@pytest.mark.parametrize('code', CODES + ('ru',))
def test_unknown_style_gives_none(code):
    i18n.set_language(code)
    for style in ('', 'weekday', 'DATE', 'Date', 'date ', None, 5):
        assert i18n.fmt_date(MONDAY, style) is None, style       # type: ignore[arg-type]


@pytest.mark.parametrize('code', CODES)
def test_bad_input_gives_none(code):
    i18n.set_language(code)
    for moment in (None, '2026-01-05', 5, 1.5, object(), []):
        for style in ('clock', 'short', 'date', 'day', 'date_time'):
            assert i18n.fmt_date(moment, style) is None, (moment, style)

    def make(year=2026, month=1, day=1, hour=1, minute=1, weekday=3):
        return SimpleNamespace(year=year, month=month, day=day, hour=hour, minute=minute, weekday=lambda: weekday)

    for moment in (make(month=13), make(day=0), make(year='2026'), make(day=1.5)):
        for style in ('short', 'date', 'day', 'date_time'):
            assert i18n.fmt_date(moment, style) is None, (moment.month, moment.day, style)

    for moment in (make(hour=24), make(minute=60), make(hour=1.5), make(hour=-1)):
        for style in ('clock', 'date_time'):
            assert i18n.fmt_date(moment, style) is None, (moment.hour, moment.minute, style)
        assert i18n.fmt_date(moment, 'day') == '2026年1月1日 星期四'
        assert i18n.fmt_date(moment, 'date') == '2026年1月1日'
        assert i18n.fmt_date(moment, 'short') == '1月1日'

    weekend = make(weekday=7)
    assert i18n.fmt_date(weekend, 'day') is None
    assert i18n.fmt_date(weekend, 'date_time') == '2026年1月1日 01:01'
    assert i18n.fmt_date(weekend, 'date') == '2026年1月1日'


def test_dates_follow_the_language_in_use():
    assert i18n.fmt_date(MONDAY, 'date') is None
    i18n.set_language('zh-CN')
    assert i18n.fmt_date(MONDAY, 'date') == '2026年1月5日'
    i18n.set_language('ru')
    russian = i18n.fmt_date(MONDAY, 'date')
    assert russian is not None and '年' not in russian and russian != '2026年1月5日'
    assert i18n.fmt_date(MONDAY, 'clock') == '14:05'
    i18n.set_language('zh-Hant')
    assert i18n.fmt_date(MONDAY, 'clock') == '14:05' and i18n.fmt_date(SUNDAY, 'clock') == '09:03'
    i18n.set_language('en')
    assert i18n.fmt_date(MONDAY, 'date') is None


# ---------- MO2 setting, system language, override ----------

@pytest.mark.parametrize('setting, expected', [
    ('zh_CN', 'zh_CN'), ('zh-TW', 'zh_TW'), ('zh-Hans', 'zh_CN'), ('zh-Hant-TW', 'zh_TW'), ('zh', 'zh_CN'),
    ('zh_HK', 'zh_TW'), ('zh-Latn', 'en'), ('zh-', 'en'), ('ru', 'ru'), ('ru_RU', 'ru'), ('en', 'en'), ('de', 'de')])
def test_the_mo2_setting_picks_the_language(tmp_path, setting, expected):
    _ini(tmp_path, f'[General]\nlanguage=de\n\n[Settings]\nlanguage={setting}\n')
    assert i18n.apply_mo2_language(tmp_path, ['ru-RU'], **ISOLATED) == expected
    assert i18n.language() == expected


def test_a_quoted_chinese_setting_is_read(tmp_path):
    _ini(tmp_path, '[Settings]\nlanguage="zh_TW"\n')
    assert i18n.apply_mo2_language(tmp_path, **ISOLATED) == 'zh_TW'


@pytest.mark.parametrize('system, expected', [
    (['zh-Hans-CN', 'en'], 'zh_CN'), (['zh-Hant-TW'], 'zh_TW'), (['zh-HK', 'ru'], 'zh_TW'), (['zh_CN'], 'zh_CN'),
    (['zh-SG'], 'zh_CN'), (['zh-Latn'], 'en'), (['en-US', 'zh-CN'], 'en'), (['de', 'zh-CN'], 'de'),
    (['', 'zh-CN'], 'en'), ([], 'en'), (('zh-TW',), 'zh_TW')])
def test_an_empty_setting_uses_the_first_system_language(tmp_path, system, expected):
    _ini(tmp_path, '[Settings]\nlanguage=\n')
    assert i18n.apply_mo2_language(tmp_path, system, **ISOLATED) == expected
    _ini(tmp_path, '[Settings]\nstyle=x\n')                 # no key at all is the same
    assert i18n.apply_mo2_language(tmp_path, system, **ISOLATED) == expected


def test_no_ini_uses_the_system_language(tmp_path):
    assert i18n.apply_mo2_language(tmp_path / 'missing', ['zh-Hant-TW'], **ISOLATED) == 'zh_TW'
    assert i18n.apply_mo2_language(tmp_path / 'missing', ['zh-CN'], **ISOLATED) == 'zh_CN'
    assert i18n.apply_mo2_language(tmp_path / 'missing', ['en-US'], **ISOLATED) == 'en'


def test_an_unreadable_ini_is_english_whatever_the_system_says(tmp_path):
    (tmp_path / 'ModOrganizer.ini').write_bytes(b'\xff\xfe\x00')       # a UTF-16 BOM and a truncated character
    assert i18n.apply_mo2_language(tmp_path, ['zh-CN'], **ISOLATED) == 'en'
    assert i18n.resolve_language(None, ['zh-CN']) == 'en'


def test_resolve_language_directly():
    assert i18n.resolve_language('zh-HK', ['ru']) == 'zh_TW'
    assert i18n.resolve_language('zh-Hans', ['zh-TW']) == 'zh_CN'
    assert i18n.resolve_language('', ['zh-TW', 'en']) == 'zh_TW'
    assert i18n.resolve_language('', []) == 'en'
    assert i18n.resolve_language('', ()) == 'en'
    assert i18n.resolve_language('', ['ru-RU']) == 'ru'
    assert i18n.resolve_language('zh-Latn', ['zh-CN']) == 'en'


def test_the_override_variable_wins_for_chinese(tmp_path, monkeypatch):
    _ini(tmp_path, '[Settings]\nlanguage=ru\n')
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, 'zh-TW')
    assert i18n.apply_mo2_language(tmp_path, ['en-US'], **ISOLATED) == 'zh_TW'
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, 'zh-Hans')
    _ini(tmp_path, '[Settings]\nlanguage=zh_TW\n')
    assert i18n.apply_mo2_language(tmp_path, **ISOLATED) == 'zh_CN'
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, 'zh-Latn')
    _ini(tmp_path, '[Settings]\nlanguage=zh_CN\n')
    assert i18n.apply_mo2_language(tmp_path, **ISOLATED) == 'en'
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, 'en')
    assert i18n.apply_mo2_language(tmp_path, ['zh-CN'], **ISOLATED) == 'en'
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, '   ')            # blank: the setting decides
    assert i18n.apply_mo2_language(tmp_path, **ISOLATED) == 'zh_CN'
    monkeypatch.setenv(i18n.OVERRIDE_VARIABLE, 'zh_CN')
    assert i18n.apply_mo2_language(tmp_path / 'missing', ['ru'], **ISOLATED) == 'zh_CN'


# ---------- the real translation files ----------

def _raw(code: str) -> bytes:
    return (SUPPORT / 'locale' / f'{code}.json').read_bytes()


def _data(code: str) -> dict[str, Any]:
    return json.loads(_raw(code).decode('utf-8'))


def _catalog() -> dict[tuple[str, str], dict[str, Any]]:
    data = json.loads(i18n_catalog.CATALOG.read_text(encoding='utf-8'))
    return {(entry.get('context', ''), entry['source']): entry for entry in data['messages']}


def _key(message: dict[str, Any]) -> tuple[str, str]:
    return (message.get('context', ''), message['source'])


def _translations(code: str) -> dict[tuple[str, str], Any]:
    return {_key(message): message['translation'] for message in _data(code)['messages']}


def _values(entry: dict[str, Any]) -> dict[str, int]:
    names = {item.strip('{}').split(':')[0].split('!')[0] for item in entry.get('placeholders', [])}
    return {name: 1234 for name in names if name}


def _texts(translation: Any) -> list[str]:
    return list(translation.values()) if isinstance(translation, dict) else [translation]


def _duplicate_names(raw: bytes) -> list[str]:
    found: list[str] = []

    def hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        names = [name for name, _value in pairs]
        found.extend(sorted({name for name in names if names.count(name) > 1}))
        return dict(pairs)

    json.loads(raw.decode('utf-8'), object_pairs_hook=hook)
    return found


@pytest.mark.parametrize('code', CODES)
def test_the_file_is_utf8_without_a_bom(code):
    raw = _raw(code)
    assert not raw.startswith(b'\xef\xbb\xbf')
    assert not raw.startswith((b'\xff\xfe', b'\xfe\xff'))
    raw.decode('utf-8')


@pytest.mark.parametrize('code', CODES)
def test_the_file_has_the_agreed_shape(code):
    data = _data(code)
    assert isinstance(data, dict) and set(data) == {'language', 'messages'}
    assert data['language'] == code
    assert isinstance(data['messages'], list) and data['messages']
    for message in data['messages']:
        assert isinstance(message, dict), message
        assert {'source', 'translation'} <= set(message) <= {'source', 'context', 'translation', 'plural'}, set(message)
        assert isinstance(message['source'], str) and message['source'].strip(), message['source']
        assert isinstance(message.get('context', ''), str), message['source']


@pytest.mark.parametrize('code', CODES)
def test_no_object_key_and_no_entry_is_repeated(code):
    assert _duplicate_names(_raw(code)) == []
    keys = [_key(message) for message in _data(code)['messages']]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize('code', CODES)
def test_the_keys_are_exactly_the_catalog_keys(code):
    catalog, translations = _catalog(), _translations(code)
    assert sorted(set(catalog) - set(translations)) == []
    assert sorted(set(translations) - set(catalog)) == []
    for message in _data(code)['messages']:
        if 'plural' in message:
            assert message['plural'] == catalog[_key(message)].get('plural'), _key(message)


@pytest.mark.parametrize('code', CODES)
def test_plain_entries_are_text_and_plural_entries_have_other_only(code):
    catalog, translations = _catalog(), _translations(code)
    assert any('plural' in entry for entry in catalog.values())
    for key, entry in catalog.items():
        translation = translations[key]
        if 'plural' in entry:
            assert isinstance(translation, dict), key
            assert set(translation) == {'other'}, key
            assert isinstance(translation['other'], str) and translation['other'].strip(), key
        else:
            assert isinstance(translation, str) and translation.strip(), key


@pytest.mark.parametrize('code', CODES)
def test_every_translation_keeps_its_placeholders_exactly(code):
    catalog, translations = _catalog(), _translations(code)
    bad = []
    for key, entry in catalog.items():
        wanted = entry.get('placeholders', [])
        for text in _texts(translations[key]):
            if i18n_catalog.placeholders(text) != wanted:
                bad.append((key, wanted, i18n_catalog.placeholders(text)))
    assert bad == []


@pytest.mark.parametrize('code', CODES)
def test_every_translation_formats_without_any_fallback(code):
    catalog, translations = _catalog(), _translations(code)
    for key, entry in catalog.items():
        values = _values(entry)
        for text in _texts(translations[key]):
            assert isinstance(text.format(**values), str), key        # raises on a bad template


@pytest.mark.parametrize('code', CODES)
def test_the_loader_reads_the_file_directly(code):
    loaded = i18n._load(code)
    expected = _translations(code)
    assert loaded == expected
    assert len(loaded) == len(_data(code)['messages'])


@pytest.mark.parametrize('code', CODES)
def test_set_language_serves_the_file_through_tr_trf_and_trn(code):
    assert i18n.set_language(code) == code
    catalog, translations = _catalog(), _translations(code)
    for key, entry in catalog.items():
        context, source = key
        translation = translations[key]
        values = _values(entry)
        if 'plural' in entry:
            text = translation['other']
            assert i18n._lookup(source, context, 'other') == text, key
            plain = {name: value for name, value in values.items() if name != 'n'}
            for count in (0, 1, 2, 5, 1234):
                assert i18n.trn(count, source, entry['plural'], context, **plain) == \
                    text.format(n=count, **plain), (key, count)
        else:
            assert i18n.tr(source, context) == translation, key
            assert i18n.trf(source, context, **values) == translation.format(**values), key


def test_switching_between_the_real_files_never_mixes_them():
    catalog = _catalog()
    plain = {code: {key: text for key, text in _translations(code).items() if 'plural' not in catalog[key]}
             for code in CODES}
    for tag in ('zh_CN', 'zh-Hant', 'zh-Hans', 'zh-HK', 'zh_CN', 'en', 'zh_TW', 'ru', 'zh-SG'):
        code = i18n.set_language(tag)
        for (context, source), text in plain['zh_CN'].items():
            if code in CODES:
                assert i18n.tr(source, context) == plain[code][(context, source)], (tag, source)
            elif code == 'en':
                assert i18n.tr(source, context) == source
        assert i18n.language() == i18n.normalize(tag)
