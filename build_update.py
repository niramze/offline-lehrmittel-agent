from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DEFAULT_FILES = [
    ".gitignore",
    "Agent.exe",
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
]
EXCLUDED_PREFIXES = (
    "backups/",
    "chat_history/",
    "database/",
    "input/",
    "logs/",
    "models/",
    "updates/",
    "vendor/",
    "__pycache__/",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_rel_path(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def should_include(path: Path) -> bool:
    rel_name = normalize_rel_path(path).lower()
    return not rel_name.startswith(EXCLUDED_PREFIXES)


def collect_files(extra_files: list[str]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for item in DEFAULT_FILES + extra_files:
        path = (ROOT / item).resolve()
        if not path.exists() or not path.is_file() or not should_include(path):
            continue
        rel_name = normalize_rel_path(path)
        if rel_name in seen:
            continue
        result.append(path)
        seen.add(rel_name)
    return result


def build_update(version_number: int, hotfix: int, tag: str, extra_files: list[str]) -> Path:
    if tag not in {"alpha", "beta", "voll"}:
        raise ValueError("Tag muss alpha, beta oder voll sein.")

    output_dir = ROOT / "updates"
    output_dir.mkdir(parents=True, exist_ok=True)
    version = f"1.{version_number}.{hotfix}-{tag}"
    package_name = f"update_1.{version_number}.{hotfix}_{tag}.zip"
    package_path = output_dir / package_name
    files = collect_files(extra_files)

    manifest_files = []
    for path in files:
        rel_name = normalize_rel_path(path)
        manifest_files.append(
            {
                "path": rel_name,
                "size": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )

    manifest = {
        "schema_version": 1,
        "name": package_name,
        "version": version,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "files": manifest_files,
    }

    with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for path in files:
            archive.write(path, f"payload/{normalize_rel_path(path)}")

    return package_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Erstellt ein Offline-Update-ZIP für den Lehrmittel Agent.")
    parser.add_argument("version_number", type=int, help="Mittlere Versionsnummer, z. B. 0 für update_1.0.x")
    parser.add_argument("hotfix", type=int, help="Unterversion/Hotfix, z. B. 2 für update_1.x.2")
    parser.add_argument("tag", choices=["alpha", "beta", "voll"], help="Update-Tag")
    parser.add_argument("--file", action="append", default=[], help="Zusätzliche Datei relativ zum Projektordner")
    args = parser.parse_args()

    package = build_update(args.version_number, args.hotfix, args.tag, args.file)
    print(package)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
