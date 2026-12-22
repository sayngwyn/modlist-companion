"""Make uibase.lib for a new native build prefix from MO2 2.5.2's own uibase.dll (docs/BUILD_CONTRACT.md).

usage: python -I make_uibase_import_library.py --uibase-dll <MO2>/uibase.dll --msvc-bin <.../bin/Hostx64/x64>
       --output <new folder>

Copies the DLL, reads its export table, writes uibase.def (DATA for every export outside an executable section, no
ordinals, so the plugin imports by name), runs MSVC lib.exe, checks the library against the DLL with dumpbin, and
writes provenance.json with the hashes. Nothing outside the output folder is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

# uibase.dll of the official MO2 2.5.2 release.
EXPECTED_DLL_SHA256 = "e2b468c7115dcb14a234a469551d8fdd68063d4901b132d7608c1c2a07867503"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exports(data: bytes) -> list[tuple[str, bool]]:
    """[(name, is_code)] from a PE32+ x64 file; refuses forwarded or unnamed exports."""

    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", data, pe + 4)[0] != 0x8664:
        raise ValueError("not an x64 PE file")
    count, optional_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    optional = pe + 24
    if struct.unpack_from("<H", data, optional)[0] != 0x20B:
        raise ValueError("not a PE32+ file")
    export_rva, export_size = struct.unpack_from("<II", data, optional + 112)
    sections = []
    for index in range(count):
        at = optional + optional_size + 40 * index
        size, rva, raw_size, raw = struct.unpack_from("<IIII", data, at + 8)
        executable = bool(struct.unpack_from("<I", data, at + 36)[0] & 0x20000000)
        sections.append((rva, max(size, raw_size), raw, executable))

    def locate(rva: int) -> tuple[int, bool]:
        for start, size, raw, executable in sections:
            if start <= rva < start + size:
                return raw + rva - start, executable
        raise ValueError(f"address outside every section: {rva:#x}")

    at = locate(export_rva)[0]
    functions, names = struct.unpack_from("<II", data, at + 20)
    function_rva, name_rva, ordinal_rva = struct.unpack_from("<III", data, at + 28)
    named = {}
    for index in range(names):
        pointer = struct.unpack_from("<I", data, locate(name_rva)[0] + 4 * index)[0]
        start = locate(pointer)[0]
        name = data[start:data.index(b"\0", start)].decode("ascii")
        named[struct.unpack_from("<H", data, locate(ordinal_rva)[0] + 2 * index)[0]] = name
    found = []
    for index in range(functions):
        rva = struct.unpack_from("<I", data, locate(function_rva)[0] + 4 * index)[0]
        if not rva:
            continue
        if export_rva <= rva < export_rva + export_size or index not in named:
            raise ValueError(f"forwarded or unnamed export at position {index}")
        found.append((named[index], locate(rva)[1]))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="Make uibase.lib from MO2 2.5.2's uibase.dll.")
    parser.add_argument("--uibase-dll", type=Path, required=True)
    parser.add_argument("--msvc-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    dll = out / "uibase.dll"
    shutil.copyfile(args.uibase_dll, dll)
    if sha256(dll) != EXPECTED_DLL_SHA256:
        raise SystemExit(f"uibase.dll is not MO2 2.5.2's: {sha256(dll)}")

    def run(program: str, *arguments: str) -> str:
        return subprocess.run([str(args.msvc_bin / program), "/nologo", *arguments], check=True,
                              capture_output=True, text=True, cwd=out).stdout

    table = exports(dll.read_bytes())
    lines = ["LIBRARY uibase.dll", "EXPORTS", *(f"  {name}" + ("" if code else " DATA") for name, code in table)]
    (out / "uibase.def").write_text("\n".join(lines) + "\n", encoding="ascii")
    run("lib.exe", "/def:uibase.def", "/machine:x64", "/out:uibase.lib", "/Brepro")

    listed = {parts[3] for parts in (line.split() for line in run("dumpbin.exe", "/exports", "uibase.dll").splitlines())
              if len(parts) >= 4 and parts[0].isdigit() and all(c in "0123456789ABCDEF" for c in parts[2])}
    if listed != {name for name, _ in table}:
        raise SystemExit("dumpbin and the export table differ")
    records: dict[str, tuple[str, str, str]] = {}
    current: dict[str, str] = {}
    for line in run("dumpbin.exe", "/headers", "uibase.lib").splitlines():
        key, _, value = line.strip().partition(":")
        if key.strip() in ("Type", "Name type", "Ordinal", "Hint", "Symbol name", "DLL name"):
            current[key.strip()] = value.strip()
            if key.strip() in ("Ordinal", "Hint"):
                records[current["Symbol name"].split(" ")[0]] = (current["DLL name"], current["Type"],
                                                                 current["Name type"])
    wrong = [name for name, code in table
             if records.get(name) != ("uibase.dll", "code" if code else "data", "name")]
    if wrong or len(records) != len(table):
        raise SystemExit(f"the library does not match the DLL: {wrong[:3]}")

    report = {"uibase_dll_sha256": sha256(dll), "uibase_lib_sha256": sha256(out / "uibase.lib"),
              "uibase_def_sha256": sha256(out / "uibase.def"), "exports": len(table),
              "data_exports": sum(not code for _, code in table)}
    (out / "provenance.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
