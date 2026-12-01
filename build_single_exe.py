from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE = ROOT.parent / "KI_Agent_Release"
DEFAULT_OUTPUT = ROOT.parent / "Agent_Portable_Single.exe"
MAGIC = b"MEIN_AGENT_SINGLE_PAYLOAD_V1"
SKIP_NAMES = {"__pycache__"}
SKIP_SUFFIXES = {".pyc", ".tmp", ".log"}


def csc_path() -> Path:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    candidates = [
        windir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
        windir / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("csc.exe wurde nicht gefunden.")


def compression_mode(value: str) -> int:
    if value == "deflated":
        return zipfile.ZIP_DEFLATED
    return zipfile.ZIP_STORED


def source_files(source: Path) -> list[Path]:
    files: list[Path] = []
    for path in source.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(source).parts
        if any(part in SKIP_NAMES for part in rel_parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        files.append(path)
    return sorted(files, key=lambda item: item.relative_to(source).as_posix().lower())


def total_source_size(source: Path) -> int:
    return sum(path.stat().st_size for path in source_files(source))


def compile_stub(output: Path) -> None:
    refs_dir = csc_path().parent
    command = [
        str(csc_path()),
        "/nologo",
        "/target:winexe",
        f"/out:{output}",
        f"/reference:{refs_dir / 'System.IO.Compression.dll'}",
        f"/reference:{refs_dir / 'System.IO.Compression.FileSystem.dll'}",
        "/reference:System.Windows.Forms.dll",
        str(ROOT / "SingleAgentExtractor.cs"),
    ]
    subprocess.run(command, cwd=str(ROOT), check=True)


def ensure_space(output: Path, needed_bytes: int, reclaim_bytes: int = 0) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(output.parent).free + reclaim_bytes
    reserve = 256 * 1024 * 1024
    if free < needed_bytes + reserve:
        raise OSError(
            f"Nicht genug Speicherplatz fuer die Single-EXE. "
            f"Frei: {free / 1024 / 1024:.0f} MB, benoetigt: {(needed_bytes + reserve) / 1024 / 1024:.0f} MB."
        )


def build_single_exe(source: Path, output: Path, compression: str, skip_space_check: bool = False) -> Path:
    source = source.resolve()
    output = output.resolve()
    if not (source / "Agent.exe").exists() or not (source / "rwa").exists():
        raise FileNotFoundError("Der Quellordner muss Agent.exe und den Ordner rwa enthalten.")

    existing_output_size = output.stat().st_size if output.exists() else 0
    if not skip_space_check:
        ensure_space(output, total_source_size(source), existing_output_size)

    temp_dir = Path(tempfile.mkdtemp(prefix="agent_single_build_"))
    stub = temp_dir / "SingleAgentStub.exe"
    try:
        compile_stub(stub)
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        shutil.copy2(stub, output)

        payload_offset = output.stat().st_size
        with zipfile.ZipFile(output, "a", compression=compression_mode(compression), allowZip64=True) as archive:
            for path in source_files(source):
                archive.write(path, path.relative_to(source).as_posix())
        payload_end = output.stat().st_size
        payload_length = payload_end - payload_offset

        with output.open("ab") as handle:
            handle.write(MAGIC)
            handle.write(struct.pack("<q", payload_offset))
            handle.write(struct.pack("<q", payload_length))

        return output
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Baut eine einzelne portable Agent-EXE mit eingebettetem Release.")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE), help="Release-Ordner mit Agent.exe, database und rwa")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Zielpfad der Single-EXE")
    parser.add_argument("--compression", choices=["stored", "deflated"], default="stored")
    parser.add_argument("--skip-space-check", action="store_true")
    args = parser.parse_args()

    result = build_single_exe(
        source=Path(args.source),
        output=Path(args.output),
        compression=args.compression,
        skip_space_check=args.skip_space_check,
    )
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
