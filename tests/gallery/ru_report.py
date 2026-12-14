"""The window and its dialogs in real Russian: pictures, and every defect Russian has that English does not.

    python tests/gallery/ru_report.py --out <picture folder> --work <scratch folder> [--md <RESULTS.md>]
                                      [--scenarios a,b] [--themes sayngwyn,light,dark] [--scales 1.0,1.25,1.5]

Every scenario is opened twice, once in English and once in Russian (locale/ru.json), at each size, and the gallery's
contrast, cut-off and overlap checks run on both (the content check holds English words, so it is left out). The
Compare choices dialog (every comparison of ``compare_choices``), "Which option installed...?", the scan dialog (running,
finished, stopped, with and without FOMOD Plus) and the main window's "unrecorded mods" line are done the same way.
A defect that only the Russian run has (the same widget or tree cell fails there and not in English) is listed in the
markdown file with the Russian and the English text. Pictures (PNG only, scale 1.0, sayngwyn theme, wide size) go to
``--out``; the scratch folder holds the databases and the raw results and is the caller's to delete.

Scales other than 1.0 are drawn by separate processes started with QT_SCALE_FACTOR, as render.py does.
No window is shown: pictures come from QWidget.grab().
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, so `gallery` imports

from gallery import checks, languages, qtenv, scenarios  # noqa: E402

PICTURE_THEME = "sayngwyn"
BIG = ("huge", "plain_many", "history_huge")       # drawn in the first theme only (seconds per draw)
DIALOG_SIZE = (900, 640)


class _Scanner:
    """What the window's scan hint and More menu ask of the plugin's scanner."""

    def __init__(self, count: int = 7):
        self._count = count

    def count(self) -> int:
        return self._count

    def start(self, _progress, _done):
        return None

    def cancel(self) -> None:
        pass


def _dialog_cases(env, window, scenario, database, themes_ok: bool):
    """(name, builder) for the dialogs of one scenario: builder() -> dialog, laid out and not shown."""

    from fomod_logger_support.scan import ScanSummary
    from fomod_logger_support.viewer.scan_dialog import ScanDialog

    cases = []
    for index, spec in enumerate(scenario.compare):
        cases.append((f"compare-{index}-{spec['kind']}{'-identical' if spec.get('identical') else ''}",
                      lambda spec=spec: checks.open_compare(env, window, scenario, spec)))
    if scenario.name in ("file_search", "plain_search"):
        cases.append((f"origin-{scenario.name}", lambda: _origin(env, window, scenario)))
    if scenario.name == "typical":
        for plus in (False, True):
            tag = "plus" if plus else "full"
            cases.append((f"scan-running-{tag}", lambda plus=plus: _scan(env, window, plus, "running", ScanDialog, ScanSummary)))
        cases.append(("scan-done-plus", lambda: _scan(env, window, True, "done", ScanDialog, ScanSummary)))
        cases.append(("scan-problems-plus", lambda: _scan(env, window, True, "problems", ScanDialog, ScanSummary)))
        cases.append(("scan-stopped-full", lambda: _scan(env, window, False, "stopped", ScanDialog, ScanSummary)))
    return cases


def _origin(env, window, scenario):
    dialog = window.which_option(scenario.query)
    env.settle(dialog)
    return dialog


def _scan(env, window, plus: bool, state: str, ScanDialog, ScanSummary):
    dialog = ScanDialog(window, _Scanner(), None, plus=plus)
    dialog.show()          # off the desktop (WA_DontShowOnScreen), as the window shows it before the scan reports
    env.settle(dialog)
    dialog.running = state == "running"
    if state == "running":
        dialog._progress(3, 12, "Majestic Mountains")
    else:
        problems = (["Old Core: the archive could not be opened", "Texture Pack: no download archive found",
                     "Skyrim Reborn: the archive is damaged", "Water Fix: the archive is damaged",
                     "Sky Fix: the archive is damaged", "Road Fix: the archive is damaged"]
                    if state == "problems" else [])
        summary = ScanSummary(total=12, rebuilt=5, names_only=2, plain=3, failed=len(problems) and 2 or 0,
                              skipped=0 if problems else 2, cancelled=state == "stopped", problems=problems)
        dialog._done(summary)
    env.settle(dialog)
    return dialog


def _paired(env, scenario, database, theme, width, height, label, make, picture):
    """Open ``make`` in English and in Russian, run the layout checks on both, and return the record."""

    runs = {}
    for code in ("en", "ru"):
        with languages.language(code):
            subject, closer = make()
            try:
                found = languages.layout_checks(env, subject, folds=label[0] == "window")
                snap = languages.snapshot(env, subject)
                if code == "ru" and picture is not None:
                    subject.grab().save(str(picture), "PNG", 0)
            finally:
                closer()
            runs[code] = (found, snap)
    return runs


def _record(runs, **where) -> dict:
    (ru_found, ru_snap), (en_found, en_snap) = runs["ru"], runs["en"]
    flat = lambda found: [f for kind in found.values() for f in kind]   # noqa: E731
    en_keys = {(f.kind, f.severity, languages.identity(f.widget, en_snap)) for f in flat(en_found)}
    new = []
    for finding in flat(ru_found):
        ident = languages.identity(finding.widget, ru_snap)
        if (finding.kind, finding.severity, ident) in en_keys:
            continue
        new.append({**asdict(finding), "ident": [list(p) for p in ident],
                    "ru": [languages.text_of(p, ru_snap) for p in ident],
                    "en": [languages.text_of(p, en_snap) for p in ident]})
    count = lambda found, severity: sum(1 for f in flat(found) if f.severity == severity)   # noqa: E731
    elided = lambda found: [f.detail for f in flat(found) if f.kind == "note" and f.widget == "tree column 0"]   # noqa: E731
    return {**where, "ru_elided": elided(ru_found), "en_elided": elided(en_found),
            "ru_fail": count(ru_found, "FAIL"), "en_fail": count(en_found, "FAIL"),
            "ru_note": count(ru_found, "NOTE"), "en_note": count(en_found, "NOTE"), "russian_only": new}


# ---------- worker: one process, one scale ----------

def _worker(args: argparse.Namespace) -> int:
    window_module = qtenv.load()
    if window_module is None:
        print("PyQt6 from MO2 isn't available (set FOMOD_LOGGER_MO2_ROOT)", file=sys.stderr)
        return 2
    env = checks.Env(window_module)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    sizes = [size for size in checks.SIZES if size[3] == args.scale]
    pictures = args.scale == 1.0 and not args.no_pictures
    for name in args.scenarios:
        scenario = scenarios.build(name)
        database = Path(args.db) / name / "logger.sqlite3"
        for theme in args.themes:
            if name in BIG and theme != args.themes[0]:
                continue
            for size_name, width, height, _scale in sizes:
                picture = out / f"ru__{name}.png" if pictures and theme == PICTURE_THEME and size_name == "wide" else None

                def make(width=width, height=height, theme=theme):
                    window = env.open(database, scenario, theme, width, height)
                    return window, window.deleteLater

                runs = _paired(env, scenario, database, theme, width, height, ("window",), make, picture)
                records.append(_record(runs, scenario=name, theme=theme, size=size_name, scale=args.scale,
                                       subject="window"))
                env.Qt.QCoreApplication.processEvents()
            # The dialogs of this scenario, at the first size of this scale.
            size_name, width, height, _scale = sizes[0]
            names = [case[0] for case in _cases_for(env, scenario, database, theme, width, height)]
            for case_name in names:
                picture = out / f"ru-dialog__{case_name}.png" if pictures and theme == PICTURE_THEME else None

                def make_dialog(case_name=case_name, width=width, height=height, theme=theme):
                    window = env.open(database, scenario, theme, width, height)
                    cases = dict(_dialog_cases(env, window, scenario, database, True))
                    dialog = cases[case_name]()

                    def close():
                        dialog.close()
                        window.deleteLater()
                    return dialog, close

                runs = _paired(env, scenario, database, theme, width, height, ("dialog",), make_dialog, picture)
                records.append(_record(runs, scenario=name, theme=theme, size=case_name, scale=args.scale,
                                       subject="dialog"))
                env.Qt.QCoreApplication.processEvents()
        if name == "typical":
            for theme in args.themes:
                size_name, width, height, _scale = sizes[0]
                picture = out / "ru__scan-hint.png" if pictures and theme == PICTURE_THEME else None

                def make_hint(width=width, height=height, theme=theme):
                    window = env.open(database, scenario, theme, width, height, scanner=_Scanner())
                    window._update_scan_hint()
                    env.settle(window)
                    return window, window.deleteLater

                runs = _paired(env, scenario, database, theme, width, height, ("window",), make_hint, picture)
                records.append(_record(runs, scenario=name, theme=theme, size="scan-hint", scale=args.scale,
                                       subject="window"))
    stray = qtenv.desktop_windows()
    if stray:
        print("WINDOWS ON THE DESKTOP: " + repr(stray), file=sys.stderr)
        os._exit(3)
    Path(args.results).write_text(json.dumps(records), encoding="utf-8")
    sys.stdout.flush()
    os._exit(0)


def _cases_for(env, scenario, database, theme, width, height):
    """The dialog names of a scenario (built on a throwaway window)."""

    window = env.open(database, scenario, theme, width, height)
    try:
        return [(name, None) for name, _builder in _dialog_cases(env, window, scenario, database, True)]
    finally:
        window.deleteLater()


# ---------- the markdown ----------

def _markdown(records: list[dict], scales: list[float], themes: list[str]) -> str:
    total_ru = sum(r["ru_fail"] for r in records)
    total_en = sum(r["en_fail"] for r in records)
    only = [(r, item) for r in records for item in r["russian_only"] if item["severity"] == "FAIL"]
    groups: dict[tuple, dict] = {}
    for record, item in only:
        ru = " / ".join(t for t in item["ru"] if t) or item["widget"]
        en = " / ".join(t for t in item["en"] if t) or ""
        classes = " / ".join(f"{p[1]}#{p[2]}" if p[0] == "w" else (f"tree column {p[1]}" if p[0] == "row" else p[1])
                             for p in map(tuple, item["ident"]))
        key = (item["kind"], classes, ru, en)
        entry = groups.setdefault(key, {"detail": item["detail"], "where": {}, "count": 0})
        entry["count"] += 1
        entry["where"].setdefault(f"{record['scenario']} {record['size']}", set()).add(f"{record['theme']}@{record['scale']}")
    lines = ["# Russian gallery results", "",
             f"Checked {time.strftime('%Y-%m-%d %H:%M')}: every scenario, themes {', '.join(themes)} (the large lists in the "
             f"first only), scales {', '.join(str(s) for s in scales)}, plus the Compare choices, origin and scan dialogs, in "
             "English and in Russian (locale/ru.json). Checks: contrast, cut-off text, overlapping widgets.", "",
             f"- Pictures checked: {len(records)}",
             f"- Failing findings in English: {total_en}",
             f"- Failing findings in Russian: {total_ru}",
             f"- Russian-only (same widget or tree cell fine in English): {len(only)} findings, {len(groups)} distinct widgets "
             "or cells", ""]
    if not groups:
        lines += ["No widget is clipped, cut off or overlapping in Russian that is not also so in English.", ""]
    else:
        lines += ["| Check | Widget | Russian | English | Detail | Where |", "|---|---|---|---|---|---|"]
        for (kind, classes, ru, en), entry in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
            where = "; ".join(f"{k} ({', '.join(sorted(v))})" for k, v in sorted(entry["where"].items()))
            cell = lambda text: text.replace("|", "\\|").replace("\n", " ")   # noqa: E731
            lines.append(f"| {kind} | {cell(classes)} | {cell(ru)} | {cell(en)} | {cell(entry['detail'])} | "
                         f"{cell(where)} |")
        lines.append("")
    lines += _elided_section(records)
    return "\n".join(lines) + "\n"


def _elided_section(records: list[dict]) -> list[str]:
    """Qt elides a long name in the tree's first column with "..." by design (the gallery reports it as a note, not a
    defect). Listed here: where Russian elides more names than English, with the worst one."""

    number = re.compile(r"^(\d+) names are elided .*worst '(.*)' is (\d+)px too wide")
    rows = []
    for r in records:
        ru = number.match(r["ru_elided"][0]) if r["ru_elided"] else None
        en = number.match(r["en_elided"][0]) if r["en_elided"] else None
        ru_n, en_n = (int(ru.group(1)) if ru else 0), (int(en.group(1)) if en else 0)
        if ru is not None and ru_n > en_n:
            rows.append((r["scenario"], r["size"], r["theme"], r["scale"], en_n, ru_n, ru.group(2), ru.group(3)))
    lines = ["", "## Names elided in the tree's first column (a note, not a defect)", "",
             "Qt shortens a name that does not fit column 0 with \"...\" by design. Where Russian shortens more names "
             "than English (same scenario, theme, size and scale):", ""]
    if not rows:
        return lines + ["None.", ""]
    lines += ["| Scenario | Size | Theme @ scale | English | Russian | Worst Russian name (px too wide) |", "|---|---|---|---|---|---|"]
    for scenario, size, theme, scale, en_n, ru_n, worst, px in rows:
        lines.append(f"| {scenario} | {size} | {theme}@{scale} | {en_n} | {ru_n} | {worst} ({px}) |")
    return lines + [""]


# ---------- orchestrator ----------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="folder for the PNG pictures")
    parser.add_argument("--work", help="scratch folder (databases, raw results); delete afterwards")
    parser.add_argument("--md", help="where to write the results markdown")
    parser.add_argument("--scenarios", default=",".join(scenarios.SCENARIOS))
    parser.add_argument("--themes", default="sayngwyn,light,dark")
    parser.add_argument("--scales", default="1.0,1.25,1.5")
    parser.add_argument("--no-pictures", action="store_true")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--scale", type=float, default=1.0, help=argparse.SUPPRESS)
    parser.add_argument("--db", help=argparse.SUPPRESS)
    parser.add_argument("--results", help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.scenarios = [s for s in args.scenarios.split(",") if s]
    args.themes = [t for t in args.themes.split(",") if t]
    if args.worker:
        return _worker(args)
    if qtenv.load() is None:
        print("PyQt6 from MO2 isn't available (set FOMOD_LOGGER_MO2_ROOT)", file=sys.stderr)
        return 2
    if not args.work:
        parser.error("--work is required")
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    for name in args.scenarios:
        if not (work / "db" / name).is_dir():
            scenarios.materialize(scenarios.build(name), work / "db" / name)
    records: list[dict] = []
    scales = [float(s) for s in args.scales.split(",") if s]
    for scale in scales:
        environment = dict(os.environ)
        if scale == 1.0:
            environment.pop("QT_SCALE_FACTOR", None)
        else:
            environment["QT_SCALE_FACTOR"] = str(scale)
        result = work / f"results_{scale}.json"
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", "--scale", str(scale),
                   "--out", args.out, "--db", str(work / "db"), "--results", str(result),
                   "--scenarios", ",".join(args.scenarios), "--themes", ",".join(args.themes)]
        if args.no_pictures:
            command.append("--no-pictures")
        print(f"scale {scale} ...", flush=True)
        done = subprocess.run(command, env=environment)
        if done.returncode or not result.is_file():
            print(f"the scale {scale} process failed ({done.returncode})", file=sys.stderr)
            return done.returncode or 1
        records += json.loads(result.read_text(encoding="utf-8"))
    (work / "records.json").write_text(json.dumps(records), encoding="utf-8")
    text = _markdown(records, scales, args.themes)
    if args.md:
        Path(args.md).write_text(text, encoding="utf-8")
    print(text)
    print(f"done in {time.perf_counter() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
