from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any


UPDATE_NAME_PATTERN = re.compile(r"^update_1\.(\d+)\.(\d+)_(alpha|beta|voll)\.zip$", re.IGNORECASE)
PROTECTED_PREFIXES = (
    "backups/",
    "chat_history/",
    "database/",
    "input/",
    "logs/",
    "updates/",
    "__pycache__/",
)
BLOCKED_PREFIXES = (
    "runtime/python/",
)


def log(root: Path, message: str) -> None:
    log_dir = root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    with (log_dir / "update.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")


def process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_process_exit(pid: int, timeout_seconds: int = 90) -> None:
    deadline = time.time() + timeout_seconds
    while process_alive(pid) and time.time() < deadline:
        time.sleep(0.5)


def version_from_package_name(package: Path) -> str:
    match = UPDATE_NAME_PATTERN.match(package.name)
    if not match:
        return "1.0.0-beta"
    version_number, hotfix, tag = match.groups()
    return f"1.{int(version_number)}.{int(hotfix)}-{tag.lower()}"


def normalize_payload_name(member_name: str) -> str | None:
    name = member_name.replace("\\", "/").strip()
    if not name or name.endswith("/") or name == "manifest.json" or name.startswith("__MACOSX/"):
        return None
    if name.startswith("payload/"):
        name = name[len("payload/") :]
    name = name.lstrip("/")
    if not name:
        return None
    parts = Path(name).parts
    if any(part == ".." for part in parts):
        raise ValueError(f"Unsicherer Update-Pfad: {member_name}")
    normalized = "/".join(parts)
    lowered = normalized.lower()
    if lowered.startswith(PROTECTED_PREFIXES):
        raise ValueError(f"Geschützter Datenordner darf nicht überschrieben werden: {normalized}")
    if lowered.startswith(BLOCKED_PREFIXES):
        raise ValueError(f"Dieser Laufzeitordner darf nicht per Update ersetzt werden: {normalized}")
    return normalized


def read_manifest(package: Path) -> dict[str, Any]:
    with zipfile.ZipFile(package) as archive:
        if "manifest.json" not in archive.namelist():
            return {}
        return json.loads(archive.read("manifest.json").decode("utf-8"))


def collect_update_files(package: Path) -> list[tuple[zipfile.ZipInfo, str]]:
    if not UPDATE_NAME_PATTERN.match(package.name):
        raise ValueError("Dateiname passt nicht zum Schema update_1.x.y_tag.zip.")

    files: list[tuple[zipfile.ZipInfo, str]] = []
    with zipfile.ZipFile(package) as archive:
        corrupt = archive.testzip()
        if corrupt:
            raise ValueError(f"ZIP ist beschädigt: {corrupt}")
        for info in archive.infolist():
            rel_name = normalize_payload_name(info.filename)
            if rel_name is None:
                continue
            files.append((info, rel_name))
    if not files:
        raise ValueError("Keine installierbaren Dateien im Update gefunden.")
    return files


def copy_with_retry(source: Path, target: Path, attempts: int = 12) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            shutil.copy2(source, target)
            return
        except Exception as exc:
            last_error = exc
            time.sleep(0.75)
    if last_error:
        raise last_error


def target_for_update_file(app_root: Path, rel_name: str) -> Path:
    if rel_name.lower() == "agent.exe" and app_root.name.lower() == "rwa":
        return app_root.parent / "Agent.exe"
    return app_root / rel_name


def backup_targets(app_root: Path, data_root: Path, rel_paths: list[str]) -> Path:
    backup_root = data_root / "backups" / f"update_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    for rel_name in rel_paths:
        source = target_for_update_file(app_root, rel_name)
        if not source.exists() or not source.is_file():
            continue
        target = backup_root / rel_name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return backup_root


def restore_backup(app_root: Path, backup_root: Path) -> None:
    if not backup_root.exists():
        return
    for source in backup_root.rglob("*"):
        if not source.is_file():
            continue
        rel_name = source.relative_to(backup_root)
        target = target_for_update_file(app_root, rel_name.as_posix())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def extract_update(package: Path, files: list[tuple[zipfile.ZipInfo, str]]) -> Path:
    temp_root = Path(tempfile.mkdtemp(prefix="mein_agent_update_"))
    with zipfile.ZipFile(package) as archive:
        for info, rel_name in files:
            target = temp_root / rel_name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
    return temp_root


def apply_update(app_root: Path, data_root: Path, package: Path) -> None:
    manifest = read_manifest(package)
    files = collect_update_files(package)
    rel_paths = [rel_name for _, rel_name in files]
    backup_root = backup_targets(app_root, data_root, rel_paths)
    temp_root = extract_update(package, files)
    try:
        for rel_name in rel_paths:
            copy_with_retry(temp_root / rel_name, target_for_update_file(app_root, rel_name))
        version = str(manifest.get("version") or version_from_package_name(package))
        (app_root / "version.json").write_text(
            json.dumps(
                {
                    "version": version,
                    "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
                    "package": package.name,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        log(data_root, f"Update installiert: {package.name} ({len(rel_paths)} Dateien)")
    except Exception:
        restore_backup(app_root, backup_root)
        raise
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


def restart_agent(app_root: Path) -> None:
    agent_exe = app_root.parent / "Agent.exe" if app_root.name.lower() == "rwa" else app_root / "Agent.exe"
    if agent_exe.exists():
        subprocess.Popen([str(agent_exe)], cwd=str(agent_exe.parent), close_fds=True)
        return

    pythonw = app_root / "runtime" / "python" / "pythonw.exe"
    python_exe = pythonw if pythonw.exists() else Path(sys.executable)
    subprocess.Popen([str(python_exe), str(app_root / "desktop_app.py")], cwd=str(app_root), close_fds=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline-Updater für den Lehrmittel Agent.")
    parser.add_argument("--root", required=True, help="Programmordner, im Release normalerweise der Ordner rwa.")
    parser.add_argument("--data-root", help="Datenordner für Logs und Backups.")
    parser.add_argument("--package", required=True)
    parser.add_argument("--pid", type=int, default=0)
    parser.add_argument("--restart", action="store_true")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    data_root = Path(args.data_root).resolve() if args.data_root else root
    package = Path(args.package).resolve()

    try:
        log(data_root, f"Update gestartet: {package.name}")
        wait_for_process_exit(args.pid)
        apply_update(root, data_root, package)
        if args.restart:
            restart_agent(root)
        return 0
    except Exception as exc:
        log(data_root, f"Update fehlgeschlagen: {exc}")
        if args.restart:
            restart_agent(root)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
