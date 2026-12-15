"""Read-only, bounded archive browsing and optional current-folder byte comparison.

Comparisons describe bytes at one path now. They never establish historical choices,
conditions, installation provenance, or why a file is absent or different.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .rebuild import load_archive_fomod
from .sevenzip import Limits, open_archive

MAX_ARCHIVE_BYTES = 2 * 1024**3
MAX_FILE_BYTES = 8 * 1024**2
MAX_TOTAL_BYTES = 64 * 1024**2
MAX_FILES = 512
MAX_OPTIONS = 10000
TIMEOUT = 30.0


class PersonalArchiveError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FileSpec:
    source: str
    destination: str
    kind: str
    unsafe: bool = False


@dataclass(frozen=True)
class OptionRef:
    key: str
    step: str
    group: str
    name: str
    files: tuple[FileSpec, ...]


@dataclass(frozen=True)
class ArchiveOptions:
    fingerprint: str
    options: tuple[OptionRef, ...]


@dataclass(frozen=True)
class FileComparison:
    source: str
    destination: str
    status: str
    reason: str = ''


@dataclass(frozen=True)
class Comparison:
    files: tuple[FileComparison, ...]
    exact: int
    missing: int
    different: int
    unchecked: int


def _check(deadline, cancel):
    if cancel is not None and cancel.is_set():
        raise PersonalArchiveError('cancelled')
    if time.monotonic() > deadline:
        raise PersonalArchiveError('timeout')


def _safe(raw, *, empty=False):
    raw = raw.replace('\\', '/')
    if raw == '' and empty:
        return ''
    if not raw or raw.startswith('/') or ':' in raw:
        return None
    parts = raw.split('/')
    reserved = re.compile(r'^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?$', re.I)
    for p in parts:
        if (not p or p in ('.', '..') or p[-1] in ' .'
                or reserved.match(p) or re.search(r'~[0-9]+(?:\.|$)', p)
                or any(ord(c) < 32 or c in '<>"|?*' for c in p)):
            return None
    return '/'.join(parts)


def _no_links(path: Path):
    """Reject any existing symlink or Windows reparse point along the absolute path."""
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        try:
            st = os.lstat(part)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
            raise PersonalArchiveError('link')


def _fingerprint(path, deadline, cancel):
    path = Path(path)
    _check(deadline, cancel)
    _no_links(path)
    try:
        before = path.stat()
        if not stat.S_ISREG(before.st_mode):
            raise PersonalArchiveError('missing_archive')
        if before.st_size > MAX_ARCHIVE_BYTES:
            raise PersonalArchiveError('too_big')
        h = hashlib.sha256()
        with path.open('rb') as f:
            while True:
                _check(deadline, cancel)
                block = f.read(1024 * 1024)
                if not block:
                    break
                h.update(block)
        after = path.stat()
        _no_links(path)
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise PersonalArchiveError('changed_archive')
        return h.hexdigest()
    except OSError as exc:
        raise PersonalArchiveError('missing_archive') from exc


def _load(path, dll, cancel, deadline):
    _check(deadline, cancel)
    limits = Limits(max_entry_bytes=MAX_FILE_BYTES, max_total_bytes=MAX_TOTAL_BYTES,
                    max_decoded_bytes=256 * 1024**2, timeout_seconds=max(0.01, deadline-time.monotonic()),
                    max_entries=50000, cancel=cancel)
    archive = open_archive(path, sevenzip_dll=dll, limits=limits)
    try:
        # The shared archive index resolves collisions to the last member: refuse that ambiguity.
        keys = [e.path.casefold() for e in archive.entries if not e.is_dir]
        if len(keys) != len(set(keys)) or archive.skipped_unsafe:
            raise PersonalArchiveError('ambiguous_archive')
        if any(_safe(e.path.rstrip('/')) is None for e in archive.entries):
            raise PersonalArchiveError('unsafe_archive')
        loaded = load_archive_fomod(archive)
        if loaded.config.truncated:
            raise PersonalArchiveError('too_big')
        options = []
        for step in loaded.config.display_steps():
            for group in step.groups:
                for option in group.options:
                    key = f'step:{step.index}/group:{group.index}/option:{option.index}'
                    files = tuple(FileSpec(f.source, f.resolved, f.kind, f.escapes or _safe(f.source.rstrip('/\\')) is None or _safe(f.destination.rstrip('/\\'), empty=True) is None) for f in option.files)
                    options.append(OptionRef(key, step.name, group.name, option.name, files))
                    if len(options) > MAX_OPTIONS:
                        raise PersonalArchiveError('too_big')
        return archive, loaded, tuple(options)
    except BaseException:
        archive.close()
        raise


def list_options(archive_path, *, sevenzip_dll=None, cancel=None):
    deadline = time.monotonic()+TIMEOUT
    digest = _fingerprint(archive_path, deadline, cancel)
    archive, _, options = _load(archive_path, sevenzip_dll, cancel, deadline)
    archive.close()
    if _fingerprint(archive_path, deadline, cancel) != digest:
        raise PersonalArchiveError('changed_archive')
    return ArchiveOptions(digest, options)


def _target(root, relative, deadline, cancel):
    """Resolve each component case-insensitively, rejecting ambiguity and reparse points."""
    current = root
    _no_links(current)
    for name in relative.split('/'):
        _check(deadline, cancel)
        try:
            with os.scandir(current) as scan:
                found = []
                for i, entry in enumerate(scan):
                    if i >= 50000:
                        raise PersonalArchiveError('too_big')
                    if entry.name.casefold() == name.casefold():
                        found.append(entry)
            if not found:
                return None
            if len(found) != 1:
                raise PersonalArchiveError('ambiguous_path')
            current = Path(found[0].path)
            _no_links(current)
        except (FileNotFoundError, NotADirectoryError):
            return None
    return current


def compare_option(archive_path, mod_dir, option_key, fingerprint, *, sevenzip_dll=None, cancel=None):
    deadline = time.monotonic()+TIMEOUT
    if _fingerprint(archive_path, deadline, cancel) != fingerprint:
        raise PersonalArchiveError('changed_archive')
    root = Path(mod_dir).absolute()
    _no_links(root)
    if not root.is_dir():
        raise PersonalArchiveError('missing_mod')
    archive, loaded, options = _load(archive_path, sevenzip_dll, cancel, deadline)
    try:
        option = next((o for o in options if o.key == option_key), None)
        if option is None:
            raise PersonalArchiveError('missing_option')
        candidates = []
        for item in option.files:
            _check(deadline, cancel)
            if item.unsafe:
                candidates.append((item.source, item.destination, 'unsafe_path'))
                continue
            source = _safe(item.source.rstrip('/\\'))
            destination = _safe(item.destination.rstrip('/'), empty=item.kind == 'folder')
            if source is None or destination is None:
                candidates.append((item.source, item.destination, 'unsafe_path'))
                continue
            full = '/'.join(x for x in (loaded.base, source) if x)
            if item.kind == 'folder':
                matches = [e.path for e in archive.files() if e.path.casefold().startswith(full.casefold()+'/')]
                if not matches:
                    candidates.append((full, destination, 'missing_source'))
                for src in matches:
                    suffix = src[len(full)+1:]
                    candidates.append((src, '/'.join(x for x in (destination, suffix) if x), ''))
            else:
                candidates.append((full, destination, ''))
            if len(candidates) > MAX_FILES:
                raise PersonalArchiveError('too_big')
        duplicates = Counter(d.casefold() for _,d,reason in candidates if not reason)
        results = []
        total = 0
        for source, dest, reason in candidates:
            _check(deadline, cancel)
            if not reason and (_safe(source) is None or _safe(dest) is None):
                reason = 'unsafe_path'
            if not reason and duplicates[dest.casefold()] > 1:
                reason = 'ambiguous_destination'
            if reason:
                results.append(FileComparison(source, dest, 'unchecked', reason)); continue
            entry = archive.find(source)
            if entry is None or entry.is_dir:
                results.append(FileComparison(source, dest, 'unchecked', 'missing_source')); continue
            total += entry.size
            if entry.size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                results.append(FileComparison(source, dest, 'unchecked', 'too_big')); continue
            read = archive.read([source])
            if source not in read.data:
                error = read.errors.get(source)
                results.append(FileComparison(source, dest, 'unchecked', getattr(error, 'code', 'unreadable_source'))); continue
            try:
                target = _target(root, dest, deadline, cancel)
                if target is None:
                    results.append(FileComparison(source,dest,'missing')); continue
                if not target.is_file():
                    results.append(FileComparison(source,dest,'unchecked','not_file')); continue
                before = target.stat()
                if before.st_size > MAX_FILE_BYTES:
                    results.append(FileComparison(source,dest,'unchecked','too_big')); continue
                _no_links(target)
                with target.open('rb') as f:
                    data = f.read(MAX_FILE_BYTES+1)
                _no_links(target)
                after = target.stat()
                if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino) or len(data) != after.st_size:
                    results.append(FileComparison(source,dest,'unchecked','changed_target')); continue
                results.append(FileComparison(source,dest,'exact' if data == read.data[source] else 'different'))
            except PersonalArchiveError as exc:
                if exc.code in ('cancelled','timeout'):
                    raise
                results.append(FileComparison(source,dest,'unchecked',exc.code))
            except OSError:
                results.append(FileComparison(source,dest,'unchecked','unreadable_target'))
        if _fingerprint(archive_path, deadline, cancel) != fingerprint:
            raise PersonalArchiveError('changed_archive')
        counts = Counter(r.status for r in results)
        return Comparison(tuple(results), *(counts[k] for k in ('exact','missing','different','unchecked')))
    finally:
        archive.close()
