"""The scenario gallery in real Russian (locale/ru.json): contrast, cut-off text and overlaps, as test_gallery.py runs them.

Every scenario is laid out in Russian at the wide and the narrow size (sayngwyn theme), and the Compare choices dialog
(each comparison), "Which option installed...?", the scan dialog and the "unrecorded mods" line are checked too. The
content check is left out (it compares English words). ``tests/gallery/ru_report.py`` runs the same in English and
Russian at every theme and scale, draws the pictures and lists what only Russian breaks. Like test_gallery.py these
need MO2's bundled PyQt6 and are skipped without it; no window is shown.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, so `gallery` imports

from gallery import checks, languages, qtenv, ru_report, scenarios  # noqa: E402
from fomod_logger_support import i18n  # noqa: E402

NAMES = list(scenarios.SCENARIOS)
SIZES = (("wide", 1500, 760), ("narrow", 900, 700))
COMPARE = scenarios.build("compare_choices").compare


@pytest.fixture(scope="module")
def env():
    window_module = qtenv.load()
    if window_module is None:
        pytest.skip("needs MO2's bundled PyQt6 (set FOMOD_LOGGER_MO2_ROOT)")
    environment = checks.Env(window_module)
    yield environment
    environment.restore()


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    root = tmp_path_factory.mktemp("gallery_ru")
    built: dict[str, tuple[scenarios.Scenario, Path]] = {}

    def get(name: str) -> tuple[scenarios.Scenario, Path]:
        if name not in built:
            scenario = scenarios.build(name)
            built[name] = (scenario, scenarios.materialize(scenario, root / name))
        return built[name]

    return get


def _fails(found: dict[str, list[checks.Finding]]) -> list[str]:
    return [f.line() for findings in found.values() for f, _count in checks.grouped(findings)
            if f.severity == "FAIL"]


@pytest.mark.parametrize("size,width,height", SIZES)
@pytest.mark.parametrize("name", NAMES)
def test_the_window_fits_in_russian(env, library, name, size, width, height):
    scenario, database = library(name)
    with languages.russian():
        assert i18n.language() == "ru"
        window = env.open(database, scenario, "sayngwyn", width, height)
        try:
            lines = _fails(languages.layout_checks(env, window))
        finally:
            window.deleteLater()
    assert not lines, f"{name}/{size} in Russian:\n" + "\n".join(lines[:12])


def _dialog_names(env, library, scenario_name: str) -> list[str]:
    scenario, database = library(scenario_name)
    window = env.open(database, scenario, "sayngwyn", 1500, 760)
    try:
        return [name for name, _builder in ru_report._dialog_cases(env, window, scenario, database, True)]
    finally:
        window.deleteLater()


def _dialog_params():
    # (scenario, case): known without Qt, so the parametrization needs no application.
    cases = [("compare_choices", f"compare-{index}-{spec['kind']}{'-identical' if spec.get('identical') else ''}")
             for index, spec in enumerate(COMPARE)]
    cases += [("file_search", "origin-file_search"), ("plain_search", "origin-plain_search")]
    cases += [("typical", name) for name in ("scan-running-full", "scan-running-plus", "scan-done-plus",
                                             "scan-problems-plus", "scan-stopped-full")]
    return cases


@pytest.mark.parametrize("scenario_name,case", _dialog_params())
def test_the_dialogs_fit_in_russian(env, library, scenario_name, case):
    scenario, database = library(scenario_name)
    with languages.russian():
        window = env.open(database, scenario, "sayngwyn", 1500, 760)
        try:
            built = dict(ru_report._dialog_cases(env, window, scenario, database, True))
            dialog = built[case]()
            try:
                lines = _fails(languages.layout_checks(env, dialog, folds=False))
            finally:
                dialog.close()
        finally:
            window.deleteLater()
    assert not lines, f"{case} in Russian:\n" + "\n".join(lines[:12])


def test_the_unrecorded_mods_line_fits_in_russian(env, library):
    scenario, database = library("typical")
    with languages.russian():
        window = env.open(database, scenario, "sayngwyn", 900, 700, scanner=ru_report._Scanner())
        try:
            window._update_scan_hint()
            env.settle(window)
            assert window.scan_hint.isVisibleTo(window)
            lines = _fails(languages.layout_checks(env, window))
        finally:
            window.deleteLater()
    assert not lines, "\n".join(lines[:12])


def test_the_scan_dialog_grows_for_a_long_result_in_english_too(env, library):
    scenario, database = library("typical")
    with languages.language("en"):
        window = env.open(database, scenario, "sayngwyn", 1500, 760)
        try:
            dialog = dict(ru_report._dialog_cases(env, window, scenario, database, True))["scan-problems-plus"]()
            assert not _fails(languages.layout_checks(env, dialog, folds=False))
            dialog.close()
        finally:
            window.deleteLater()


def test_no_gallery_window_reached_the_desktop():
    assert qtenv.desktop_windows() == []


def test_the_russian_check_notices_a_planted_cutoff(env, library):
    scenario, database = library("typical")
    with languages.russian():
        window = env.open(database, scenario, "sayngwyn", 1500, 760)
        try:
            assert not _fails(languages.layout_checks(env, window))
            window.missed_chip.setFixedWidth(20)
            env.settle(window)
            assert any(f.kind == "cutoff" and f.severity == "FAIL" for f in checks.cutoff(env, window))
        finally:
            window.deleteLater()
