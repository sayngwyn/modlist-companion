"""Conservative, read-only Skyrim SE override-chain field comparison.

A caller must discard *all* records yielded for a file if iteration raises, and
mark results unknown when any active plugin could not be scanned. The caller
must pass only the active winning provider of each filename. These routines do
not infer intent, dependencies, localized strings or complete record equality.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from collections import defaultdict
from typing import Callable, Generator, Iterable
import math
import os
import stat as stat_module
import struct
import time
import zlib


class ScanError(ValueError):
    """The file cannot be used as complete evidence."""


class ScanCancelled(Exception):
    pass


class FatalScanError(ScanError):
    """Stops the whole review (a limit that covers every plugin); a single unreadable file is never fatal."""


class MasterError(ScanError):
    """The plugin's masters are not all loaded before it. ``masters`` holds the names, as the file spells them,
    that were not found earlier in the load order."""

    def __init__(self, masters: list[str]):
        super().__init__('missing or out-of-order master')
        self.masters = list(masters)


class UnreadableError(ScanError):
    """The operating system refused or lost the file; ``missing`` is True when it is simply not there."""

    def __init__(self, message: str, missing: bool = False):
        super().__init__(message)
        self.missing = missing


class FileChangedError(ScanError):
    """The file was modified while it was being read, so nothing read from it can be trusted."""


class TooLargeError(ScanError):
    """The file is bigger or slower than the review's safety limits allow."""


@dataclass(frozen=True)
class Limits:
    max_file_bytes: int = 2 * 1024 * 1024 * 1024
    max_record_bytes: int = 16 * 1024 * 1024
    max_records: int = 2_000_000
    max_group_depth: int = 64
    seconds: float = 30.0


@dataclass(frozen=True)
class Record:
    plugin: str
    key: tuple[str, int, str]
    fields: dict[str, object]
    unknown_fields: bool
    context: tuple[tuple[int, bytes], ...] = field(default_factory=tuple)
    group_refs: tuple[tuple[int, str, int], ...] = field(default_factory=tuple)


# Only fields whose payload is a single, non-localized string or fixed scalar.
# Additional types may be identified for navigation, but are not compared.
_STRING_FIELDS = {b'STAT': {b'EDID', b'MODL'}, b'CELL': {b'EDID'}, b'WRLD': {b'EDID'},
                  b'WEAP': {b'EDID', b'MODL'}, b'ARMO': {b'EDID', b'MOD2', b'MOD4'},
                  b'NPC_': {b'EDID'}, b'LVLI': {b'EDID'}, b'LVLN': {b'EDID'}, b'LVSP': {b'EDID'}}
_LEVELED = {b'LVLI', b'LVLN', b'LVSP'}
_NPC_REFS = {b'RNAM', b'TPLT', b'CNAM', b'VTCK'}


def iter_plugin(path: Path | str, plugin_name: str | None = None, *,
                limits: Limits = Limits(), cancelled: Callable[[], bool] = lambda: False,
                headers_only: bool = False, validate_only: bool = False, predecessors: set[str] | None = None,
                record_types: set[str] | None = None,
                target_keys: set[tuple[str, int, str]] | None = None) -> Generator[Record, None, None]:
    """Yield records in file order; errors invalidate the entire file's output.

    Names must be unique plugin filenames. Master-relative indices are resolved
    against TES4 MAST entries; light-plugin indices are still file-local here.
    Group context contains raw (group type, four-byte label) pairs for callers.
    Filters are a union: records matching either are read; with neither, read all.
    Skipped payloads are not validated, so completeness only covers requested records.
    """
    name = (plugin_name or Path(path).name).casefold()
    started = time.monotonic()

    def check() -> None:
        if cancelled():
            raise ScanCancelled()
        if time.monotonic() - started > limits.seconds:
            raise TooLargeError('time limit exceeded')

    def read_exact(stream, size: int) -> bytes:
        check()
        data = stream.read(size)
        if len(data) != size:
            raise ScanError('truncated data')
        return data

    def subfields(data: bytes):
        pos = 0
        extended = None
        while pos < len(data):
            check()
            if pos + 6 > len(data):
                raise ScanError('truncated subrecord header')
            kind, size = struct.unpack_from('<4sH', data, pos)
            pos += 6
            if kind == b'XXXX':
                if extended is not None or size != 4 or pos + 4 > len(data):
                    raise ScanError('invalid extended subrecord')
                extended = struct.unpack_from('<I', data, pos)[0]
                pos += 4
                continue
            if extended is not None:
                size, extended = extended, None
            if size > len(data) - pos:
                raise ScanError('truncated subrecord')
            yield kind, data[pos:pos + size]
            pos += size
        if extended is not None:
            raise ScanError('orphan extended subrecord')

    try:
        with Path(path).open('rb') as stream:
            before = os.fstat(stream.fileno())
            end = before.st_size
            if end > limits.max_file_bytes:
                raise TooLargeError('file size limit exceeded')
            head = read_exact(stream, 24)
            kind, size, flags = struct.unpack_from('<4sII', head)
            if kind != b'TES4' or size > limits.max_record_bytes or size > end - 24:
                raise ScanError('unsupported TES4 header')
            if flags & 0x00040000:
                raise ScanError('compressed TES4 header')
            masters = []
            master_spelling = []
            for field_kind, value in subfields(read_exact(stream, size)):
                if field_kind == b'MAST':
                    if not value.endswith(b'\0') or not value[:-1] or b'\0' in value[:-1]:
                        raise ScanError('invalid master name')
                    master_spelling.append(value[:-1].decode('latin-1'))
                    masters.append(master_spelling[-1].casefold())
            if len(masters) > 254 or len(set(masters)) != len(masters) or name in masters:
                raise ScanError('invalid master list')
            if predecessors is not None and not predecessors.issuperset(masters):
                raise MasterError([spelled for spelled, folded in zip(master_spelling, masters)
                                   if folded not in predecessors])
            if validate_only:
                return      # the TES4 header and its masters are valid; no record or group is read
            groups: list[tuple[int, int, bytes]] = []
            count = 0
            while stream.tell() < end:
                check()
                offset = stream.tell()
                while groups and offset == groups[-1][0]:
                    groups.pop()
                boundary = groups[-1][0] if groups else end
                if offset + 24 > boundary:
                    raise ScanError('truncated record header')
                head = read_exact(stream, 24)
                kind, size = struct.unpack_from('<4sI', head)
                if kind == b'GRUP':
                    if size < 24 or offset + size > boundary or len(groups) >= limits.max_group_depth:
                        raise ScanError('invalid group')
                    groups.append((offset + size, struct.unpack_from('<i', head, 12)[0], head[8:12]))
                    continue
                if size > limits.max_record_bytes or offset + 24 + size > boundary:
                    raise ScanError('invalid record size')
                if not all(48 <= c <= 57 or 65 <= c <= 90 or c == 95 for c in kind):
                    raise ScanError('invalid record signature')
                flags, form = struct.unpack_from('<II', head, 8)
                idx, object_id = form >> 24, form & 0xffffff
                # Skyrim SE 1.6.1170 ships a GMST with an index outside the
                # file's master list. Never map that orphan to a real record.
                if name == 'skyrim.esm' and not masters and kind == b'GMST' and form == 0x0123C00E:
                    stream.seek(size, os.SEEK_CUR)
                    continue
                if idx > len(masters) or not object_id:
                    raise ScanError('invalid record FormID')
                origin = masters[idx] if idx < len(masters) else name
                count += 1
                if count > limits.max_records:
                    raise TooLargeError('record limit exceeded')
                key = (origin, object_id, kind.decode('ascii'))
                if ((record_types is not None or target_keys is not None)
                        and (not record_types or key[2] not in record_types)
                        and (not target_keys or key not in target_keys)):
                    stream.seek(size, os.SEEK_CUR)
                    continue
                refs = []
                for _, group_type, label in groups:
                    if group_type in (1, 6, 7, 8, 9, 10):
                        raw = struct.unpack('<I', label)[0]
                        group_index, group_id = raw >> 24, raw & 0xffffff
                        if group_index <= len(masters) and group_id:
                            refs.append((group_type, masters[group_index] if group_index < len(masters) else name, group_id))
                        else:
                            raise ScanError("invalid group reference")
                if headers_only:
                    stream.seek(size, os.SEEK_CUR)
                    yield Record(name, key, {}, True, (), tuple(refs))
                    continue
                data = read_exact(stream, size)
                if flags & 0x00040000:
                    if len(data) < 4:
                        raise ScanError('invalid compressed record')
                    expected = struct.unpack_from('<I', data)[0]
                    if expected > limits.max_record_bytes:
                        raise TooLargeError('decompressed size limit exceeded')
                    dec = zlib.decompressobj()
                    try:
                        unpacked = dec.decompress(data[4:], expected + 1)
                    except zlib.error as exc:
                        raise ScanError('invalid compressed record') from exc
                    if len(unpacked) != expected or not dec.eof or dec.unused_data or dec.unconsumed_tail:
                        raise ScanError('invalid compressed size or stream')
                    data = unpacked
                known: dict[str, object] = {}
                seen = set()
                # New record types retain partial coverage even if their known
                # fields happen to be the only ones present in a fixture.
                partial = bool(flags & 0x20) or kind not in (b'STAT', b'CELL', b'WRLD')
                entries = []
                entry_count = None
                invalid_entries = False

                def reference(raw: int):
                    if not raw:
                        return None
                    index, number = raw >> 24, raw & 0xffffff
                    if index > len(masters) or not number:
                        raise ValueError('invalid field FormID')
                    return (masters[index] if index < len(masters) else name, number)

                for field_kind, value in subfields(data):
                    if kind in _LEVELED and field_kind in (b'LLCT', b'LVLO', b'COED'):
                        if field_kind == b'COED':
                            invalid_entries = True  # per-entry metadata is not interpreted
                        elif field_kind == b'LLCT':
                            if entry_count is not None or len(value) != 1:
                                invalid_entries = True
                            else:
                                entry_count = value[0]
                        elif len(value) != 12 or value[2:4] != b'\0\0' or value[10:12] != b'\0\0':
                            invalid_entries = True
                        else:
                            level, form_id, count_value = struct.unpack('<H2xIH2x', value)
                            try:
                                target = reference(form_id)
                                if target is None:
                                    raise ValueError('null entry')
                                entries.append((level, target, count_value))
                            except ValueError:
                                invalid_entries = True
                        continue
                    supported = field_kind in _STRING_FIELDS.get(kind, set()) or (kind == b'CELL' and field_kind == b'XCLC')
                    if kind in _LEVELED and field_kind in (b'LVLD', b'LVLF'):
                        supported = True
                    if kind == b'NPC_' and field_kind in _NPC_REFS:
                        supported = True
                    if kind in (b'WEAP', b'ARMO') and field_kind == b'DATA':
                        supported = True
                    if kind in (b'REFR', b'ACHR'):
                        supported = field_kind in (b'NAME', b'DATA', b'XSCL', b'EDID')
                    if not supported:
                        partial = True
                        continue
                    label = field_kind.decode('ascii')
                    if label in seen:
                        known.pop(label, None)
                        if kind in (b'WEAP', b'ARMO') and field_kind == b'DATA':
                            for component in ('DATA.value', 'DATA.weight', 'DATA.damage'):
                                known.pop(component, None)
                        partial = True
                        continue
                    seen.add(label)
                    if field_kind == b'XCLC':
                        if len(value) not in (8, 12):
                            partial = True
                            continue
                        known[label] = struct.unpack_from('<ii', value)
                        partial |= len(value) == 12
                    elif kind in (b'WEAP', b'ARMO') and field_kind == b'DATA':
                        expected = 10 if kind == b'WEAP' else 8
                        if len(value) != expected:
                            partial = True
                            continue
                        cost, weight = struct.unpack_from('<If', value)
                        if not math.isfinite(weight):
                            partial = True
                            continue
                        known['DATA.value'] = cost
                        known['DATA.weight'] = weight
                        if kind == b'WEAP':
                            known['DATA.damage'] = struct.unpack_from('<H', value, 8)[0]
                    elif kind in _LEVELED and field_kind in (b'LVLD', b'LVLF'):
                        if len(value) != 1:
                            partial = True
                        else:
                            known[label] = value[0]
                    elif kind == b'NPC_' and field_kind in _NPC_REFS:
                        if len(value) != 4:
                            partial = True
                            continue
                        try:
                            known[label] = reference(struct.unpack('<I', value)[0])
                        except ValueError:
                            partial = True
                    elif field_kind == b'NAME':
                        if len(value) != 4:
                            partial = True
                            continue
                        form_id, = struct.unpack('<I', value)
                        index = form_id >> 24
                        if index > len(masters) or not (form_id & 0xffffff):
                            partial = True
                            continue
                        known[label] = (masters[index] if index < len(masters) else name, form_id & 0xffffff)
                    elif field_kind in (b'DATA', b'XSCL'):
                        size_needed = 24 if field_kind == b'DATA' else 4
                        if len(value) != size_needed:
                            partial = True
                            continue
                        numbers = struct.unpack('<6f' if size_needed == 24 else '<f', value)
                        if not all(map(math.isfinite, numbers)):
                            partial = True
                            continue
                        known[label] = numbers
                    elif len(value) > 2048 or not value.endswith(b'\0') or b'\0' in value[:-1]:
                        partial = True
                    else:
                        # Byte-preserving comparison avoids guessing a code page.
                        known[label] = value[:-1]
                if kind in _LEVELED:
                    if not invalid_entries and entry_count is not None and entry_count == len(entries):
                        # Multiplicity is significant. Ordering semantics remain
                        # uninspected, so every leveled result remains partial.
                        known['LVLO'] = tuple(sorted(entries))
                    else:
                        partial = True
                if flags & 0x20:
                    known.clear()
                yield Record(name, key, known, partial,
                             tuple((g[1], g[2]) for g in groups), tuple(refs))
            if groups and any(group[0] != end for group in groups):
                raise ScanError('truncated group')
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise FileChangedError('file changed during scan')
    except OSError as exc:
        raise UnreadableError(str(exc), isinstance(exc, FileNotFoundError)) from exc
    except struct.error as exc:
        raise ScanError(str(exc)) from exc


def compare_records(records: Iterable[Record], active_order: Iterable[str], *,
                    complete: bool = True, cancelled: Callable[[], bool] = lambda: False) -> list[dict]:
    """Compare supported fields to original definitions in supplied load order.

    Results are scoped to known fields, never a claim that entire records match.
    Set complete=False if an active file is missing or failed; classifications
    then become unknown. Duplicate records in one plugin also invalidate a chain.
    """
    order = [name.casefold() for name in active_order]
    if len(order) != len(set(order)):
        raise ValueError('duplicate active plugin')
    priority = {name: i for i, name in enumerate(order)}
    chains: dict[tuple[str, int, str], list[Record]] = defaultdict(list)
    for record in records:
        if cancelled():
            raise ScanCancelled()
        if record.plugin not in priority:
            raise ValueError('record is not from an active plugin')
        chains[record.key].append(record)
    results = []
    for key, chain in chains.items():
        if cancelled():
            raise ScanCancelled()
        chain.sort(key=lambda r: priority[r.plugin])
        base = next((r for r in chain if r.plugin == key[0]), None)
        duplicates = len({r.plugin for r in chain}) != len(chain)
        valid = complete and base is not None and chain[0] is base and not duplicates
        fields = {}
        if base:
            for name, baseline in base.fields.items():
                values = [(r.plugin, r.fields[name]) for r in chain if name in r.fields]
                missing = len(values) != len(chain)
                edits = [(plugin, value) for plugin, value in values if value != baseline]
                distinct = set(value for _, value in edits)
                classification = ('unknown' if not valid or missing else
                                  'competing' if len(distinct) > 1 else
                                  'same_value' if len(edits) > 1 else
                                  'changed' if edits else 'unchanged')
                fields[name] = {'baseline': baseline, 'values': values, 'edits': edits,
                                'classification': classification,
                                'winning_value': chain[-1].fields.get(name)}
        extra_fields = bool(base and any(set(r.fields) - set(base.fields) for r in chain))
        affected = [name for name, details in fields.items() if details['edits']]
        status = ('unknown' if not valid or not fields else 'competing' if any(v['classification'] == 'competing' for v in fields.values())
                  else 'unknown' if extra_fields or any(v['classification'] == 'unknown' for v in fields.values())
                  else 'disjoint' if len(affected) > 1 and len({p for n in affected for p, _ in fields[n]['edits']}) > 1 else
                  'same_value' if any(v['classification'] == 'same_value' for v in fields.values())
                  else 'unknown' if any(r.unknown_fields for r in chain)
                  else 'no_competition_observed')
        results.append({'key': key, 'winner': chain[-1].plugin, 'baseline': base.plugin if base else None,
                        'chain': chain, 'fields': fields, 'classification': status,
                        'partial': not valid or extra_fields or any(r.unknown_fields for r in chain) or
                                   any(v['classification'] == 'unknown' for v in fields.values())})
    return results


def _failure(name: str, exc: Exception, order: dict[str, int], display: dict[str, str]) -> dict:
    """Why one plugin could not be used, as plain data (``reason`` is a code; the window words it).

    not_found / unreadable: the operating system could not open it. masters: a master it needs is not active
    (``missing``) or loads after it (``later``). changed / too_large: the file changed or exceeded a limit.
    unsupported: damaged, truncated or a format this review does not read."""

    info: dict = {'file': display.get(name, name), 'key': name, 'reason': 'unsupported', 'detail': str(exc)}
    if isinstance(exc, MasterError):
        info.update(reason='masters',
                    missing=[m for m in exc.masters if m.casefold() not in order],
                    later=[display.get(m.casefold(), m) for m in exc.masters
                           if m.casefold() in order and order[m.casefold()] > order.get(name, -1)])
    elif isinstance(exc, UnreadableError):
        info['reason'] = 'not_found' if exc.missing else 'unreadable'
    elif isinstance(exc, OSError):
        info['reason'] = 'not_found' if isinstance(exc, FileNotFoundError) else 'unreadable'
    elif isinstance(exc, FileChangedError):
        info['reason'] = 'changed'
    elif isinstance(exc, TooLargeError):
        info['reason'] = 'too_large'
    return info


# Only overlapping non-game edits are candidates. Vanilla records supply context
# when needed, without retaining the game's entire record database.
def inspect_profile(snapshot: dict, cancelled: Callable[[], bool] = lambda: False, *,
                    max_keys: int = 300_000, max_results: int = 2000) -> dict:
    """Compare the active plugins' records.

    One unreadable plugin never hides the others. Every file that could not be read completely is listed in
    ``failures`` (nothing read from it is used) and the result says ``complete: False``. Rows are then
    observations about the plugins that were read: ``winner`` is None and every classification is unknown,
    because a plugin that could not be read may load later or change the same record."""

    ordered = snapshot['ordered']
    files = {name.casefold(): Path(path) for _, name, path in ordered}
    if len(files) != len(ordered) or not files:
        raise FatalScanError('invalid active plugin list')
    display = {name.casefold(): name for _, name, _ in ordered}
    order = {name: index for index, name in enumerate(files)}
    game = set(snapshot['base'])
    failures: dict[str, dict] = {}
    header_only: list[str] = []      # game files whose header was validated but whose records were not read
    counts: dict[tuple, int] = {}
    cells: dict[tuple, list[str]] = defaultdict(list)
    stamps = {}
    start = time.monotonic()

    def stop():
        if cancelled():
            raise ScanCancelled()
        if time.monotonic() - start > 120:
            raise FatalScanError('review time limit exceeded')
        return False

    def stamp(path):
        st = path.stat()
        return st.st_size, st.st_mtime_ns

    def fail(name: str, exc: Exception) -> None:
        failures.setdefault(name, _failure(name, exc, order, display))

    # An active plugin whose file is missing is reported, never skipped (game files included).
    for name, path in files.items():
        stop()
        try:
            if not stat_module.S_ISREG(path.stat().st_mode):
                raise UnreadableError('the plugin path is not a file', True)
        except (FileNotFoundError, NotADirectoryError):
            fail(name, UnreadableError('the plugin file is not on disk', True))
        except OSError as exc:        # access denied, a bad path, a locked share: not the same as "missing"
            fail(name, UnreadableError(str(exc)))
        except UnreadableError as exc:
            fail(name, exc)

    seen: set[str] = set()
    links = 0
    for name, path in files.items():
        stop()
        if name not in game and name not in failures:
            keys, places = set(), set()
            try:
                stamps[name] = stamp(path)
                for record in iter_plugin(path, name, headers_only=True, predecessors=seen, cancelled=stop):
                    origin, _, kind = record.key
                    if origin != name:
                        keys.add(record.key)
                        if kind == 'CELL':
                            places.add(record.key)
                    for group, master, number in record.group_refs:
                        if group in (6, 8, 9, 10) and master != name:
                            places.add((master, number, 'CELL'))
                    if len(keys) + len(places) > max_keys:
                        raise TooLargeError('index limit exceeded')
            except FatalScanError:
                raise
            except (OSError, ScanError) as exc:
                fail(name, exc)
            else:
                for key in keys:
                    counts[key] = counts.get(key, 0) + 1
                for key in places:
                    cells[key].append(name)
                links += len(places)
                if len(counts) + links > max_keys:
                    raise FatalScanError('index limit exceeded')
        seen.add(name)

    candidates = sorted(k for k, count in counts.items() if count >= 2)
    shared = sorted(k for k, members in cells.items() if len(members) >= 2)
    targets = set(candidates[:max_results] + shared[:max_results])
    data: list[Record] = []
    seen.clear()
    need_game = any(key[0] in game for key in targets)
    for name, path in files.items():
        stop()
        if targets and name not in failures and (name not in game or need_game):
            batch = []
            try:
                if name not in stamps:
                    stamps[name] = stamp(path)
                for record in iter_plugin(path, name, target_keys=targets, predecessors=seen, cancelled=stop):
                    batch.append(record)
                    if len(data) + len(batch) > 20000:
                        raise FatalScanError('record budget exceeded')
            except FatalScanError:
                raise
            except (OSError, ScanError) as exc:
                fail(name, exc)
            else:
                data.extend(batch)
        elif name in game and name not in failures:
            # Game files are read for records only when something needs them. Even then each one's header is
            # validated here (a bounded read), so a damaged game file is never counted as checked.
            probe = iter_plugin(path, name, predecessors=seen, cancelled=stop, validate_only=True)
            try:
                stamps[name] = stamp(path)       # watched by the same final change check as every other file
                next(probe, None)
            except FatalScanError:
                raise
            except (OSError, ScanError) as exc:
                fail(name, exc)
            else:
                header_only.append(display.get(name, name))
            finally:
                probe.close()
        seen.add(name)
    for name, expected in stamps.items():
        stop()
        if name in failures:
            continue
        try:
            changed = stamp(files[name]) != expected
        except OSError as exc:
            fail(name, exc)
        else:
            if changed:
                fail(name, FileChangedError('file changed during scan'))
    header_only = [shown for shown in header_only if shown.casefold() not in failures]
    complete = not failures
    if failures:
        # Nothing read from a failed file may be used, even if it was read before the failure showed up.
        data = [record for record in data if record.plugin not in failures]
    results = {r['key']: r for r in compare_records(data, files, complete=complete, cancelled=stop)}
    overlaps = []
    for key in candidates[:max_results]:
        stop()
        item = results.get(key)
        if item is None:
            continue
        if failures and sum(1 for r in item['chain'] if r.plugin != key[0] and r.plugin not in game) < 2:
            continue    # the second editing plugin could not be read: there is nothing left to compare
        # Independent edits are not necessarily preserved by the last plugin.
        # Report a combined result only when distinct earlier contributors are
        # needed to account for all supported changes carried by the winner.
        fields = item['fields']
        edited = [field for field in fields.values() if field['edits']]
        earlier = [{p for p, v in field['edits'] if p != item['winner'] and v == field['winning_value']}
                   for field in edited]
        item['combined'] = (item['classification'] == 'disjoint' and len(earlier) > 1
                            and all(earlier) and not set.intersection(*earlier))
        item['reverted'] = [field for field, details in fields.items()
                            if details['classification'] != 'unknown' and details['edits']
                            and details['winning_value'] == details['baseline']]
        if not complete:
            item['incomplete'] = True
            item['winner'] = None       # an unread plugin could load after this chain
            for details in fields.values():
                details.pop('winning_value', None)     # the values read stay; none is called the final one
        overlaps.append(item)
    overlaps.sort(key=lambda item: (item['classification'] != 'competing', not item['reverted']))
    locations = []
    for key in shared[:max_results]:
        members = [name for name in cells[key] if name not in failures]
        if len(members) < 2:
            continue
        chain = results.get(key, {}).get('chain', [])
        place = {'key': key, 'members': members, 'fields': chain[-1].fields if chain else {}}
        if not complete:
            place['incomplete'] = True
        locations.append(place)
    return {'errors': sorted(failures), 'failures': sorted(failures.values(), key=lambda f: order[f['key']]),
            'records': overlaps, 'cells': locations, 'complete': complete,
            'checked': len(files) - len(failures), 'total': len(files), 'header_only': header_only,
            'records_read': len(files) - len(failures) - len(header_only),
            'limited': max(len(candidates), len(shared)) > max_results}
