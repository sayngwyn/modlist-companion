"""Resolve a live MO2 mod's own recorded download, without guessing."""

from pathlib import Path


def reinstall(organizer, name: str, expected_archive: str) -> str:
    """Start MO2's installer, returning an error key or an empty string.

    installMod owns the replace/merge decision and may return a deleted Qt
    wrapper after a refresh. Never inspect its return value.
    """
    try:
        mods = organizer.modList()
        matches = [str(n) for n in mods.allMods() if str(n).casefold() == name.casefold()]
        if len(matches) != 1 or matches[0] != name or name.casefold().endswith('_separator'):
            return 'mod'
        mod = mods.getMod(name)
        if mod is None:
            return 'mod'
        folder = Path(str(mod.absolutePath())).resolve()
        if not folder.is_dir() or folder.parent != Path(str(organizer.modsPath())).resolve():
            return 'mod'
        recorded = str(mod.installationFile() or '').strip()
        if (not recorded or not expected_archive or
                Path(recorded.replace('\\', '/')).name.casefold() !=
                Path(expected_archive.replace('\\', '/')).name.casefold()):
            return 'archive'
        path = Path(recorded)
        if not path.is_absolute():
            if path.name != recorded or recorded in ('.', '..'):
                return 'archive'
            path = Path(str(organizer.downloadsPath())) / recorded
        if not path.is_file():
            return 'archive'
        # Release the potentially invalidated mod object before MO2 refreshes.
        del mod
        organizer.installMod(str(path), name)
        return ''
    except Exception:
        return 'error'
