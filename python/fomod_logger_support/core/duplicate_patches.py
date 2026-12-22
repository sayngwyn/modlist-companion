"""On-demand, read-only inspection of enabled mods' root plugin files.

Inputs are plain snapshots made on MO2's main thread. No MO2 objects cross threads.
"""
from __future__ import annotations

import hashlib
import os
import struct
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable


class ScanCancelled(Exception):
    pass


def _records(path: Path, cancelled: Callable[[], bool]) -> tuple[set[str], set[tuple[str, int, str]]]:
    """Read foreign FormIDs from the 24-byte TES4 record format; never decompress data.

    Unknown/truncated formats raise ValueError rather than producing speculative matches.
    """
    found: set[tuple[str, int, str]] = set()
    with path.open('rb') as stream:
        header = stream.read(24)
        if len(header) != 24 or header[:4] != b'TES4':
            raise ValueError('unsupported plugin header')
        size = struct.unpack_from('<I', header, 4)[0]
        if size > 64 * 1024 * 1024:
            raise ValueError('invalid plugin header size')
        data = stream.read(size)
        if len(data) != size:
            raise ValueError('truncated plugin header')
        masters = []
        pos = 0
        while pos < len(data):
            if pos + 6 > len(data):
                raise ValueError('truncated header field')
            kind, length = struct.unpack_from('<4sH', data, pos)
            pos += 6
            if pos + length > len(data):
                raise ValueError('truncated header field')
            if kind == b'MAST':
                # Preserve non-UTF-8 bytes instead of collapsing distinct names to U+FFFD.
                masters.append(data[pos:pos + length].rstrip(b'\0').decode('latin-1').casefold())
            pos += length
        end = path.stat().st_size
        # Groups can nest. Bound every child by its enclosing group.
        limits = [end]
        while stream.tell() < end:
            if cancelled():
                raise ScanCancelled()
            offset = stream.tell()
            while len(limits) > 1 and offset == limits[-1]:
                limits.pop()
            if offset + 24 > limits[-1]:
                raise ValueError('truncated record')
            head = stream.read(24)
            if len(head) != 24:
                raise ValueError('truncated record header')
            kind, length = struct.unpack_from('<4sI', head)
            if kind == b'GRUP':
                group_end = offset + length
                if length < 24 or group_end > limits[-1]:
                    raise ValueError('invalid group')
                limits.append(group_end)
                continue
            if offset + 24 + length > limits[-1]:
                raise ValueError('invalid record size')
            form = struct.unpack_from('<I', head, 12)[0]
            index, number = form >> 24, form & 0xffffff
            if index < len(masters) and number and kind.replace(b'_', b'X').isalnum():
                found.add((masters[index], number, kind.decode('ascii', 'replace')))
                if len(found) > 100_000:
                    raise ValueError('record limit exceeded')
            stream.seek(length, os.SEEK_CUR)
        if any(limit != end for limit in limits):
            raise ValueError('truncated group')
    return set(masters), found


def _sort_key(item: dict) -> tuple[str, str]:
    return item['file'].casefold(), item['mod'].casefold()


def _identical_rows(files: list[dict], everything: list[dict], known: set[str],
                    cancelled: Callable[[], bool]) -> dict[str, list[dict]]:
    """Sort files with identical bytes into what they mean for the player.

    ``files`` are the ones to report (excluded mods left out); ``everything`` also holds the excluded ones, so a
    statement about MO2's winner stays true when the winner's mod is excluded. ``known`` holds the casefolded origin
    names that are a real answer from MO2.

    * ``priority``: different file names that are both in use right now, from one mod or several.
    * ``copies``: one file name in several mods, where MO2 says which one it uses.
    * ``other``: every other identical match (unknown priority, a disabled plugin, an overwritten copy).

    The number of rows grows with the number of files, never with the number of pairs.
    """
    priority: list[dict] = []
    other: list[dict] = []
    copies: list[dict] = []
    winners = {(item['file'].casefold(), item['mod'].casefold()): item for item in everything}
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for item in files:
        by_hash[item['hash']].append(item)
    for digest, group in by_hash.items():
        if cancelled():
            raise ScanCancelled()
        if len(group) < 2:
            continue
        by_name: dict[str, list[dict]] = defaultdict(list)
        for item in sorted(group, key=_sort_key):
            by_name[item['file'].casefold()].append(item)
        active: list[dict] = []      # one per file name: the copy MO2 loads
        idle: list[dict] = []        # one per file name that is not loading from this group
        for name, same in by_name.items():
            origin = same[0]['origin']
            winner = next((item for item in same if item['mod'].casefold() == origin.casefold()), None)
            if origin.casefold() not in known:
                if len(same) > 1:
                    other.append({'files': same, 'why': 'unknown'})
                idle.append(same[0])
                continue
            if winner is not None:
                (active if winner['active'] else idle).append(winner)
                state = 'same'
                same = [winner] + [item for item in same if item is not winner]
            else:
                actual = winners.get((name, origin.casefold()))
                state = 'unread' if actual is None else 'same' if actual['hash'] == digest else 'different'
                idle.append(same[0])
            if len(same) > 1:
                copies.append({'file': same[0]['file'], 'files': same, 'winner': origin, 'content': state,
                               'listed': winner is not None, 'active': same[0]['active']})
        _pair_names(active, idle, priority, other)      # one mod alone only ever gives rows for loading names
    for rows in (priority, other, copies):
        rows.sort(key=lambda row: [_sort_key(item) for item in row['files'][:2]])
    return {'priority': priority, 'other': other, 'copies': copies}


def _pair_names(active: list[dict], idle: list[dict], priority: list[dict], other: list[dict]) -> None:
    """Pair identical files that have different names, so a group of n names gives fewer than n rows and every name
    still shows up.

    Names that load together pair with each other, from one mod or several (another mod's file is the preferred
    partner). A name that isn't loading is only paired with another mod's file: one mod shipping a spare copy that is
    off or overwritten is not worth a row.
    """
    loading = sorted(active, key=_sort_key)
    ordered = loading + sorted(idle, key=_sort_key)
    seen: set[frozenset[int]] = set()

    def partners(pool: list[dict]) -> Callable[[dict], dict]:
        # The two possible partners are looked up once, so a large group stays linear.
        first = pool[0]
        away = next((item for item in pool if item['mod'].casefold() != first['mod'].casefold()), None)

        def pick(item: dict) -> dict:
            if item['mod'].casefold() != first['mod'].casefold():
                return first
            return away if away is not None else pool[1] if item is first else first

        return pick

    def add(rows: list[dict], item: dict, partner: dict, why: str) -> None:
        key = frozenset((id(item), id(partner)))
        if key not in seen:
            seen.add(key)
            rows.append({'files': sorted((item, partner), key=_sort_key), 'why': why})

    if len(loading) > 1:
        pick = partners(loading)
        for item in loading:
            add(priority, item, pick(item), 'both')
    if len(ordered) > 1:
        pick = partners(ordered)
        for item in ordered[len(loading):]:
            partner = pick(item)
            if partner['mod'].casefold() == item['mod'].casefold():
                continue
            statuses = {item['status'], partner['status']}
            add(other, item, partner,
                'unknown' if 'unknown' in statuses else 'overwritten' if 'shadowed' in statuses else 'disabled')


def scan(providers: list[dict[str, Any]], cancelled: Callable[[], bool] = lambda: False,
         excluded: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """Scan snapshots {name, path, origins}; return identical files, overlaps and unreadable files.

    Origins maps plugin filename (casefolded) to MO2's winning mod name. Files that
    change during either read are excluded. No changes are made to installations.

    ``excluded`` names mods the player has left out of this check. Their files are still hashed, only so that what is
    said about MO2's winner stays true; they appear in no result, and their read errors are not reported.
    """
    skipped = {name.casefold() for name in excluded}
    files = []
    errors = []
    retained = 0
    known = {'overwrite'} | {provider['name'].casefold() for provider in providers}
    for provider in providers:
        if cancelled():
            raise ScanCancelled()
        root = Path(provider['path'])
        left_out = provider['name'].casefold() in skipped
        try:
            entries = sorted(root.iterdir(), key=lambda entry: entry.name.casefold())
        except OSError:
            if not left_out:
                errors.append(str(root))
            continue
        for path in entries:
            if cancelled():
                raise ScanCancelled()
            if path.suffix.casefold() not in ('.esp', '.esm', '.esl') or not path.is_file():
                continue
            try:
                before = path.stat()
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    while chunk := stream.read(1024 * 1024):
                        if cancelled():
                            raise ScanCancelled()
                        digest.update(chunk)
                origin = provider.get('origins', {}).get(path.name.casefold(), '')
                winning = origin.casefold() == provider['name'].casefold()
                active = path.name.casefold() in provider.get('active', [])
                records, masters = set(), set()
                record_error = False
                if (winning and active and not left_out and 'patch' in path.stem.casefold()
                        and provider.get('record_format_supported', False)):
                    try:
                        masters, records = _records(path, cancelled)
                    except (OSError, ValueError, struct.error):
                        record_error = True
                if retained + len(records) > 500_000:
                    records = set()
                    record_error = True
                retained += len(records)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise OSError('file changed during scan')
                files.append({'mod': provider['name'], 'file': path.name, 'path': str(path),
                              'status': ('winning' if winning
                                         else 'shadowed' if origin.casefold() in known else 'unknown'),
                              'origin': origin, 'left_out': left_out,
                              'active': active, 'hash': digest.hexdigest(), 'records': records, 'masters': masters,
                              'base': set(provider.get('base', []))})
                if record_error:
                    errors.append(str(path))
            except OSError:
                if not left_out:
                    errors.append(str(path))
    everything, files = files, [item for item in files if not item['left_out']]
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for item in files:
        by_hash[item['hash']].append(item)
    identical = [items for items in by_hash.values() if len({i['mod'].casefold() for i in items}) > 1]
    rows = _identical_rows(files, everything, known, cancelled)
    modded = {item['mod'].casefold() for item in everything}
    all_left_out = bool(modded) and modded <= skipped
    # An inverted index avoids comparing every pair of files in large modlists.
    by_record: dict[tuple, list[int]] = defaultdict(list)
    for index, item in enumerate(files):
        if cancelled():
            raise ScanCancelled()
        for record in sorted(item['records']):
            by_record[record].append(index)
    pairs: dict[tuple[int, int], list[tuple]] = defaultdict(list)
    def results(limited: bool) -> dict[str, Any]:
        overlaps = [{'files': [files[a], files[b]], 'records': records}
                    for (a, b), records in sorted(pairs.items())]
        return {'identical': identical, 'overlaps': overlaps, 'errors': errors, 'limited': limited,
                'all_excluded': all_left_out, **rows}

    for record, indexes in by_record.items():
        if cancelled():
            raise ScanCancelled()
        for pos, left in enumerate(indexes):
            if cancelled():
                raise ScanCancelled()
            for right in indexes[pos + 1:]:
                a, b = files[left], files[right]
                common = (a['masters'] & b['masters']) - (a['base'] | b['base'])
                independent = a['file'].casefold() not in b['masters'] and b['file'].casefold() not in a['masters']
                if (a['mod'].casefold() != b['mod'].casefold() and a['hash'] != b['hash']
                        and independent and len(common) >= 2 and record[0] in common):
                    key = (left, right)
                    if key not in pairs and len(pairs) >= 20_000:
                        return results(True)
                    if not pairs[key]:
                        pairs[key].append(record)
    return results(False)
