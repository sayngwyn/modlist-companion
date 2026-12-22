"""Mods the player left out of the duplicate patch check, per MO2 instance and profile.

A small JSON file in the plugin's own data folder. Reading it never raises, and anything wrong with it means "nothing is
excluded", so a problem can only ever show more results, never hide one. A file that can't be understood is kept under
another name before a new one is written; one that can't be opened, or that a newer version wrote, is left alone.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

FILE_NAME = 'duplicate_exclusions.json'
_VERSION = 1

OK, DAMAGED, BLOCKED = 'ok', 'damaged', 'blocked'


class ExclusionError(Exception):
    """The list could not be changed; nothing on disk was changed."""


def profile_key(instance_id: object, profile: object) -> str | None:
    """The key of one profile of one instance, or None when MO2 gave no usable answer."""
    name = Path(str(profile or '')).name
    return f'{instance_id}/{name.casefold()}' if instance_id and name else None


def _read(path: Path) -> tuple[dict[str, list[str]], str]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}, OK
    except OSError:
        return {}, BLOCKED
    try:
        data = json.loads(raw.decode('utf-8'))
        version = data['version']
        if type(version) is int and version > _VERSION:
            return {}, BLOCKED
        profiles = data['profiles']
        if version != _VERSION or not isinstance(profiles, dict) or not all(
                isinstance(names, list) and all(isinstance(name, str) and name for name in names)
                for names in profiles.values()):
            return {}, DAMAGED
        return {str(key): list(names) for key, names in profiles.items()}, OK
    except (ValueError, KeyError, TypeError, RecursionError):
        return {}, DAMAGED


def excluded(path: Path, key: str) -> tuple[list[str], str]:
    """The excluded mod names for this profile, and whether the file is fine, damaged or blocked."""
    profiles, state = _read(path)
    return sorted(profiles.get(key, []), key=str.casefold), state


def _keep_damaged(path: Path) -> None:
    number = 1
    while (spare := path.with_name(f'{path.stem}.damaged-{number}{path.suffix}')).exists():
        number += 1
    os.replace(path, spare)


def change(path: Path, key: str, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()) -> list[str]:
    """Add and remove mod names for one profile and return its list. Raises ExclusionError if it can't be saved."""
    profiles, state = _read(path)
    if state == BLOCKED:
        raise ExclusionError('the list cannot be read')
    gone = {name.casefold() for name in (*remove, *add)}
    names = [name for name in profiles.get(key, []) if name.casefold() not in gone]
    names.extend({name.casefold(): name for name in add}.values())
    names.sort(key=str.casefold)
    if names:
        profiles[key] = names
    else:
        profiles.pop(key, None)
    temporary = path.with_name(path.name + '.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps({'version': _VERSION, 'profiles': profiles}, ensure_ascii=False, indent=1),
                             encoding='utf-8')
        if state == DAMAGED:
            _keep_damaged(path)
        os.replace(temporary, path)
    except OSError as error:
        raise ExclusionError('the list cannot be saved') from error
    return names
