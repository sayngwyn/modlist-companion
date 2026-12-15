from pathlib import Path
import threading
import zipfile

import pytest

from fomod_logger_support.archive import personal
from fomod_logger_support.archive.sevenzip import ArchiveError


def make_archive(path, *, entries=None, extra=''):
    xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<config><moduleName>Example</moduleName><installSteps order="Explicit"><installStep name="Page">
<optionalFileGroups><group name="Group" type="SelectAny"><plugins order="Explicit">
<plugin name="Shared"><description/><files>
<file source="a.txt" destination="textures/a.txt"/>
<file source="b.txt" destination="textures/b.txt"/>
<file source="c.txt" destination="textures/c.txt"/>{extra}
</files></plugin><plugin name="Shared"><description/><files><file source="b.txt" destination="textures/other.txt"/></files></plugin>
<plugin name="Flag"><description/><conditionFlags><flag name="season">winter</flag></conditionFlags></plugin>
</plugins></group></optionalFileGroups></installStep></installSteps></config>'''.encode()
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('fomod/ModuleConfig.xml', xml)
        for n, data in (entries or {'a.txt': b'a', 'b.txt': b'b', 'c.txt': b'c'}).items():
            z.writestr(n, data)
    return path


def test_options_and_mixed_comparison(tmp_path):
    archive = make_archive(tmp_path/'example.zip')
    mod = tmp_path/'mod'; (mod/'textures').mkdir(parents=True)
    (mod/'textures/a.txt').write_bytes(b'a')
    (mod/'textures/b.txt').write_bytes(b'changed')
    listing = personal.list_options(archive)
    assert len(listing.fingerprint) == 64
    a, b, flag = listing.options
    assert a.name == b.name == 'Shared' and a.key != b.key
    assert (a.step, a.group) == ('Page', 'Group')
    assert len(flag.files) == 0
    result = personal.compare_option(archive, mod, a.key, listing.fingerprint)
    assert (result.exact,result.different,result.missing,result.unchecked)==(1,1,1,0)
    assert [r.status for r in result.files] == ['exact','different','missing']
    assert personal.compare_option(archive,mod,flag.key,listing.fingerprint).files == ()


def test_unsafe_and_duplicate_destinations_are_unchecked(tmp_path):
    archive=make_archive(tmp_path/'a.zip', extra='<file source="a.txt" destination="textures/a.txt"/><file source="a.txt" destination="Data/../bad.txt"/><file source="a.txt" destination="CON"/>')
    mod=tmp_path/'mod'; mod.mkdir()
    listing=personal.list_options(archive)
    result=personal.compare_option(archive,mod,listing.options[0].key,listing.fingerprint)
    assert result.files[0].reason == 'ambiguous_destination'
    assert result.files[3].reason == 'ambiguous_destination'
    assert [r.reason for r in result.files[-2:]] == ['unsafe_path','unsafe_path']


def test_changed_missing_and_cancelled(tmp_path):
    archive=make_archive(tmp_path/'a.zip'); mod=tmp_path/'mod'; mod.mkdir()
    listing=personal.list_options(archive)
    make_archive(archive,entries={'a.txt':b'changed'})
    with pytest.raises(personal.PersonalArchiveError, match='changed_archive'):
        personal.compare_option(archive,mod,listing.options[0].key,listing.fingerprint)
    token=threading.Event(); token.set()
    with pytest.raises(personal.PersonalArchiveError, match='cancelled'):
        personal.list_options(archive,cancel=token)
    with pytest.raises(personal.PersonalArchiveError, match='missing_archive'):
        personal.list_options(tmp_path/'missing.zip')


def test_duplicate_archive_names_and_malformed(tmp_path):
    archive=make_archive(tmp_path/'a.zip')
    with zipfile.ZipFile(archive,'a') as z:
        z.writestr('A.TXT',b'collision')
    with pytest.raises(personal.PersonalArchiveError, match='ambiguous_archive'):
        personal.list_options(archive)
    bad=tmp_path/'bad.zip'; bad.write_bytes(b'bad')
    with pytest.raises(ArchiveError):
        personal.list_options(bad)


def test_linked_target_is_unchecked(tmp_path):
    archive=make_archive(tmp_path/'a.zip'); listing=personal.list_options(archive)
    mod=tmp_path/'mod'; mod.mkdir(); outside=tmp_path/'outside'; outside.mkdir()
    try:
        (mod/'textures').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('symlinks unavailable')
    result=personal.compare_option(archive,mod,listing.options[0].key,listing.fingerprint)
    assert all(x.status == 'unchecked' and x.reason == 'link' for x in result.files)


def test_folder_mapping_and_aliases(tmp_path):
    archive = make_archive(tmp_path/'folder.zip', entries={'a.txt':b'a','b.txt':b'b','c.txt':b'c','bundle/nested/file.txt':b'folder'}, extra='<folder source="bundle" destination="Data/folder"/><file source="a.txt" destination="name. "/>')
    listing=personal.list_options(archive)
    mod=tmp_path/'mod'; (mod/'folder/nested').mkdir(parents=True)
    (mod/'folder/nested/file.txt').write_bytes(b'folder')
    result=personal.compare_option(archive,mod,listing.options[0].key,listing.fingerprint)
    assert any(x.destination=='folder/nested/file.txt' and x.status=='exact' for x in result.files)
    assert result.files[-1].reason == 'unsafe_path'


def test_7z_and_encrypted_7z(tmp_path):
    from archive_fixtures import make_7z
    from fomod_logger_support.archive.sevenzip import ArchiveEncryptedError
    import os
    dll = Path(os.environ.get('FOMOD_LOGGER_MO2_ROOT', '')) / 'dlls' / '7z.dll'
    if not dll.is_file():
        pytest.skip('MO2 7z.dll unavailable')
    source=make_archive(tmp_path/'fixture.zip')
    with zipfile.ZipFile(source) as z:
        entries=[(n,z.read(n)) for n in z.namelist()]
    archive=make_7z(tmp_path/'fixture.7z',entries)
    listing=personal.list_options(archive,sevenzip_dll=dll)
    mod=tmp_path/'mod'; (mod/'textures').mkdir(parents=True)
    (mod/'textures/a.txt').write_bytes(b'a')
    result=personal.compare_option(archive,mod,listing.options[0].key,listing.fingerprint,sevenzip_dll=dll)
    assert (result.exact,result.missing)==(1,2)
    encrypted=make_7z(tmp_path/'encrypted.7z',entries,encrypt_header=True)
    with pytest.raises(ArchiveEncryptedError):
        personal.list_options(encrypted,sevenzip_dll=dll)


def test_file_and_archive_budgets(tmp_path,monkeypatch):
    archive=make_archive(tmp_path/'a.zip'); listing=personal.list_options(archive)
    mod=tmp_path/'mod'; mod.mkdir()
    monkeypatch.setattr(personal,'MAX_FILE_BYTES',1)
    # File a still fits; a larger archive member becomes unchecked instead of read.
    archive2=make_archive(tmp_path/'b.zip',entries={'a.txt':b'aa','b.txt':b'b','c.txt':b'c'})
    # XML also needs a larger entry budget; list first, then constrain the comparison.
    monkeypatch.setattr(personal,'MAX_FILE_BYTES',8*1024*1024)
    listing=personal.list_options(archive2)
    monkeypatch.setattr(personal,'MAX_TOTAL_BYTES',1)
    # Limits apply to config as well: fail closed, not an incomplete positive.
    with pytest.raises(ArchiveError):
        personal.compare_option(archive2,mod,listing.options[0].key,listing.fingerprint)

def test_reparse_directory_never_counts_as_a_match(tmp_path, monkeypatch):
    from types import SimpleNamespace

    archive = make_archive(tmp_path / "links.zip")
    listing = personal.list_options(archive)
    root = tmp_path / "mod"
    folder = root / "textures"
    folder.mkdir(parents=True)
    real_lstat = personal.os.lstat

    def reparse(path, *args, **kwargs):
        value = real_lstat(path, *args, **kwargs)
        if path == folder:
            return SimpleNamespace(st_mode=value.st_mode, st_file_attributes=0x400)
        return value

    monkeypatch.setattr(personal.os, "lstat", reparse)
    result = personal.compare_option(archive, root, listing.options[0].key, listing.fingerprint)
    assert result.files and all(f.status == "unchecked" and f.reason == "link" for f in result.files)
