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


def scan(providers: list[dict[str, Any]], cancelled: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """Scan snapshots {name, path, origins}; return identical files, overlaps and unreadable files.

    Origins maps plugin filename (casefolded) to MO2's winning mod name. Files that
    change during either read are excluded. No changes are made to installations.
    """
    files = []
    errors = []
    retained = 0
    for provider in providers:
        if cancelled():
            raise ScanCancelled()
        root = Path(provider['path'])
        try:
            entries = list(root.iterdir())
        except OSError:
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
                if winning and active and 'patch' in path.stem.casefold() and provider.get('record_format_supported', False):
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
                                         else 'shadowed' if origin else 'unknown'),
                              'active': active, 'hash': digest.hexdigest(), 'records': records, 'masters': masters,
                              'base': set(provider.get('base', []))})
                if record_error:
                    errors.append(str(path))
            except OSError:
                errors.append(str(path))
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for item in files:
        by_hash[item['hash']].append(item)
    identical = [items for items in by_hash.values() if len({i['mod'].casefold() for i in items}) > 1]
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
        return {'identical': identical, 'overlaps': overlaps, 'errors': errors, 'limited': limited}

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
