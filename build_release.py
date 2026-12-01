from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT.parent / "KI_Agent_Release"
RWA_FILES = [
    ".gitignore",
    "AgentLauncher.cs",
    "IngestLauncher.cs",
    "README.md",
    "agent.py",
    "app_core.py",
    "build_release.py",
    "build_single_exe.py",
    "build_update.py",
    "config.yaml",
    "desktop_app.py",
    "ingest.exe",
    "ingest.py",
    "requirements.txt",
    "run_agent.cmd",
    "run_ingest.cmd",
    "SingleAgentExtractor.cs",
    "updater.py",
    "version.json",
]
RWA_DIRS = [
    "models",
    "runtime",
    "ui_assets",
    "vendor",
]
DATA_DIRS = [
    "database",
]


def copy_file(source: Path, target: Path) -> None:
    if not source.exists() or not source.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def copy_dir(source: Path, target: Path) -> None:
    if not source.exists() or not source.is_dir():
        return
    if target.exists():
        shutil.rmtree(target)
    ignored = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmp", "*.log")
    target.mkdir(parents=True, exist_ok=True)
    for item in source.rglob("*"):
        rel_name = item.relative_to(source)
        if any(pattern in item.name for pattern in ("__pycache__",)):
            continue
        if ignored(source, [str(rel_name)]):
            continue
        destination = target / rel_name
        if item.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            copy_file(item, destination)


def build_release(output_dir: Path, clean: bool = True) -> Path:
    output_dir = output_dir.resolve()
    if clean and output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    rwa_dir = output_dir / "rwa"
    rwa_dir.mkdir(parents=True, exist_ok=True)

    copy_file(ROOT / "Agent.exe", output_dir / "Agent.exe")
    for file_name in RWA_FILES:
        copy_file(ROOT / file_name, rwa_dir / file_name)
    for dir_name in RWA_DIRS:
        copy_dir(ROOT / dir_name, rwa_dir / dir_name)
    for dir_name in DATA_DIRS:
        copy_dir(ROOT / dir_name, output_dir / dir_name)

    return output_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Erstellt den Release-Ordner fuer den Offline Lehrmittel Agent.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Zielordner fuer den Release")
    parser.add_argument("--no-clean", action="store_true", help="Zielordner nicht vorher loeschen")
    args = parser.parse_args()

    output = build_release(Path(args.output), clean=not args.no_clean)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
