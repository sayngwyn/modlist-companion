from __future__ import annotations

import os
from copy import deepcopy

# The suite asserts English text: whatever MO2 instance a test's fake organizer points at, the plugin reads English
# (the translation layer's own tests clear this where they read MO2's setting).
os.environ["MODLIST_COMPANION_LANGUAGE"] = "en"

import pytest


@pytest.fixture(autouse=True)
def _no_real_mo2_instance(monkeypatch):
    """The language finder asks Qt for MO2's folder and its user-wide instance name: never let a test see this
    machine's real MO2 (tests that look at the finder pass their own values)."""

    import sys
    from pathlib import Path

    package_root = str(Path(__file__).resolve().parents[2] / "python")
    if package_root not in sys.path:
        sys.path.insert(0, package_root)
    from fomod_logger_support import i18n

    monkeypatch.setattr(i18n, "_default_data_path", lambda: "")
    monkeypatch.setattr(i18n, "_default_app_dir", lambda: "")
    monkeypatch.setattr(i18n, "_default_instance_name", lambda: "")
    monkeypatch.setattr(i18n, "_default_local_roots", lambda: [])
    yield


@pytest.fixture
def installation_event() -> dict:
    return {
        "schema_version": 1,
        "event_id": "11111111-1111-4111-8111-111111111111",
        "started_at": "2026-08-26T12:00:00+00:00",
        "completed_at": "2026-08-26T12:01:00+00:00",
        "instance": {"id": "a" * 64, "label": "MO2 Test"},
        "source": {"archive": "fixture.zip", "reinstallation": False},
        "mod": {"name": "Fixture Mod", "version": "1.0", "nexus_id": 170511},
        "installer": {
            "name": "FOMOD Logger Native Installer",
            "version": "1.0.0",
            "upstream_commit": "fc263f2d923c704b4853c11ed4f8b8cf3920f30d",
        },
        "steps": [
            {
                "id": "step:0",
                "name": "Main",
                "visible": True,
                "groups": [
                    {
                        "id": "step:0/group:0",
                        "name": "First group",
                        "type": "SelectExactlyOne",
                        "options": [
                            {
                                "id": "step:0/group:0/option:0",
                                "name": "Shared label",
                                "selected": True,
                                "enabled": True,
                            }
                        ],
                    },
                    {
                        "id": "step:0/group:1",
                        "name": "Second group",
                        "type": "SelectAny",
                        "options": [
                            {
                                "id": "step:0/group:1/option:0",
                                "name": "Shared label",
                                "selected": False,
                                "enabled": True,
                            }
                        ],
                    },
                ],
            }
        ],
    }


@pytest.fixture
def clone_event(installation_event):
    def clone() -> dict:
        return deepcopy(installation_event)

    return clone


@pytest.fixture(scope="module")
def companion_qt():
    """Boot the bundled Qt through the gallery helper before constructing any widgets."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from gallery import qtenv

    if qtenv.load() is None:
        pytest.skip("needs MO2's bundled PyQt6 (set FOMOD_LOGGER_MO2_ROOT)")
    from PyQt6.QtWidgets import QApplication
    from fomod_logger_support.viewer.window import LoggerWindow

    yield QApplication.instance(), LoggerWindow, qtenv
    assert not qtenv.desktop_windows()
